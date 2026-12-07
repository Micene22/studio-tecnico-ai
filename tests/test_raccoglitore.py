"""Compito 14: Raccoglitore. Portali simulati con httpx.MockTransport (nessuna rete), ZIP malevoli, robots.txt,
login/CAPTCHA, riconoscimento del disciplinare, deduplica, salvataggio e coda. In demo non scarica niente."""
import io
import json
import stat
import zipfile
from contextlib import nullcontext
from types import SimpleNamespace
from pathlib import Path

import httpx
import pytest

from gare.raccoglitore import archivio, disciplinare, portali
from gare.raccoglitore.file_sicuri import (Cartella, FileRifiutato, LimitiZip, nome_sicuro, tipo_dal_contenuto,
                                           voci_zip)
from gare.raccoglitore.raccolta import raccogli
from gare.raccoglitore.rete import (NOME_CLIENT, AccessoRiservato, Limiti, Rete, TroppoGrande, VietatoDaRobots,
                                    chiede_accesso)
from pdf_prova import scrivi_pdf

BASE = Path(__file__).parent.parent


def pdf(tmp_path, nome, *pagine) -> bytes:
    return scrivi_pdf(tmp_path / f"_{nome}", list(pagine) or ["Testo di prova abbastanza lungo per una pagina."]).read_bytes()


def zip_di(voci: dict[str, bytes]) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, dati in voci.items():
            z.writestr(nome, dati)
    return b.getvalue()


class Portale:
    """Sito simulato: percorso -> (stato, content-type, corpo, intestazioni). Registra le richieste."""

    def __init__(self, pagine: dict, robots: str | int = "User-agent: *\nAllow: /\n"):
        self.pagine, self.robots, self.richieste = pagine, robots, []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.richieste.append(req)
        if req.url.path == "/robots.txt":
            if isinstance(self.robots, int):
                return httpx.Response(self.robots)
            return httpx.Response(200, text=self.robots)
        chiave = req.url.path + (("?" + req.url.query.decode()) if req.url.query else "")
        voce = self.pagine.get(chiave) or self.pagine.get(req.url.path)
        if voce is None:
            return httpx.Response(404, text="non trovato")
        stato, tipo, corpo, *extra = voce
        intest = {"content-type": tipo, **(extra[0] if extra else {})}
        return httpx.Response(stato, content=corpo if isinstance(corpo, bytes) else corpo.encode(), headers=intest)


def rete_per(portale: Portale, **limiti) -> tuple[Rete, list]:
    pause = []
    client = httpx.Client(transport=httpx.MockTransport(portale), headers={"User-Agent": NOME_CLIENT})
    return Rete(client=client, limiti=Limiti(**limiti), dormi=pause.append), pause


def html(*link: tuple[str, str], extra: str = "") -> str:
    return "<html><body><h1>Gara</h1>" + "".join(f'<a href="{h}">{t}</a>' for h, t in link) + extra + "</body></html>"


# ---------------------------------------------------------------- rete educata

def test_robots_txt_che_vieta_ferma_tutto(tmp_path):
    p = Portale({"/gara/1": (200, "text/html", html())}, robots="User-agent: *\nDisallow: /\n")
    rete, _ = rete_per(p)
    e = raccogli("1-2026", ["https://portale.it/gara/1"], rete, Cartella("1-2026", tmp_path))
    assert e.stato == "da_caricare_a_mano" and "robots.txt" in e.motivo
    assert [r.url.path for r in p.richieste] == ["/robots.txt"]          # la pagina non si apre


def test_robots_non_leggibile_vale_come_divieto_e_assente_come_permesso():
    for codice, consentito in ((503, False), (404, True)):
        rete, _ = rete_per(Portale({}, robots=codice))
        assert rete.consentito("https://x.it/gara/1") is consentito


def test_nome_client_generico_e_una_pausa_tra_richieste_allo_stesso_sito(tmp_path):
    p = Portale({"/gara/1": (200, "text/html", html(("/doc/disciplinare.pdf", "Disciplinare"))),
                 "/doc/disciplinare.pdf": (200, "application/pdf", pdf(tmp_path, "d"))})
    rete, pause = rete_per(p, pausa_s=3.0)
    rete.orologio = lambda: 0.0                                           # richieste «istantanee»: serve la pausa
    raccogli("1-2026", ["https://portale.it/gara/1"], rete, Cartella("1-2026", tmp_path))
    assert {r.headers["user-agent"] for r in p.richieste} == {NOME_CLIENT}
    assert "@" not in NOME_CLIENT and len(pause) == len(p.richieste) - 1 and all(s == 3.0 for s in pause)


def test_login_captcha_e_condizioni_si_fermano():
    for pagina in ('<form><input type="password" name="pw"></form>', '<div class="g-recaptcha"></div>',
                   "Per proseguire accetta le condizioni d'uso"):
        assert chiede_accesso(pagina)
    assert chiede_accesso('<a href="/login">Accedi con SPID</a> <h1>Gara</h1>') is None   # testata con SPID: no


def test_pagina_con_login_va_a_mano(tmp_path):
    p = Portale({"/gara/1": (200, "text/html", '<form><input type="password"></form>')})
    e = raccogli("1-2026", ["https://portale.it/gara/1"], rete_per(p)[0], Cartella("1-2026", tmp_path))
    assert e.stato == "da_caricare_a_mano" and "accesso" in e.motivo and e.link == "https://portale.it/gara/1"


def test_rimando_alla_pagina_di_login_va_a_mano(tmp_path):
    p = Portale({"/gara/1": (302, "text/html", "", {"location": "/sso/login?next=/gara/1"})})
    e = raccogli("1-2026", ["https://portale.it/gara/1"], rete_per(p)[0], Cartella("1-2026", tmp_path))
    assert e.stato == "da_caricare_a_mano" and "accesso" in e.motivo


def test_documenti_dietro_login_con_spid_in_pagina_vanno_a_mano(tmp_path):
    p = Portale({"/gara/1": (200, "text/html", html(("/doc/disciplinare.pdf", "Disciplinare"),
                                                     extra="Accedi con SPID per scaricare")),
                 "/doc/disciplinare.pdf": (403, "text/html", "vietato")})
    e = raccogli("1-2026", ["https://portale.it/gara/1"], rete_per(p)[0], Cartella("1-2026", tmp_path))
    assert e.stato == "da_caricare_a_mano" and "accesso" in e.motivo


def test_limite_di_dimensione_per_file_anche_senza_content_length(tmp_path):
    grande = b"%PDF-1.4\n" + b"0" * 5000
    p = Portale({"/a.pdf": (200, "application/pdf", grande)})
    rete, _ = rete_per(p, file_max=1000)
    with pytest.raises(TroppoGrande):
        rete.scarica("https://portale.it/a.pdf")


def test_limite_per_gara_e_numero_di_file(tmp_path):
    p = Portale({f"/{i}.pdf": (200, "application/pdf", b"%PDF-1.4\n" + b"x" * 600) for i in range(5)})
    rete, _ = rete_per(p, gara_max=1500, file_per_gara=10)
    rete.scarica("https://portale.it/0.pdf")
    rete.scarica("https://portale.it/1.pdf")
    with pytest.raises(TroppoGrande):
        rete.scarica("https://portale.it/2.pdf")
    rete2, _ = rete_per(p, file_per_gara=1)
    rete2.scarica("https://portale.it/0.pdf")
    with pytest.raises(TroppoGrande, match="file per questa gara"):
        rete2.scarica("https://portale.it/1.pdf")


def test_indirizzi_non_web_rifiutati():
    rete, _ = rete_per(Portale({}))
    for u in ("file:///C:/Windows/win.ini", "ftp://x.it/a.pdf"):
        with pytest.raises(Exception):
            rete.scarica(u)


# ---------------------------------------------------------------- file sicuri

def test_tipo_dal_contenuto_non_dall_estensione(tmp_path):
    assert tipo_dal_contenuto(pdf(tmp_path, "a")) == "pdf"
    assert tipo_dal_contenuto(zip_di({"a.txt": b"x"})) == "zip"
    assert tipo_dal_contenuto(b"MZ\x90\x00 eseguibile") is None
    p = Portale({"/gara/1": (200, "text/html", html(("/disciplinare.pdf", "Disciplinare"))),
                 "/disciplinare.pdf": (200, "application/pdf", b"MZ\x90\x00 finto pdf")})
    e = raccogli("1-2026", ["https://portale.it/gara/1"], rete_per(p)[0], Cartella("1-2026", tmp_path))
    assert e.file == [] and e.stato == "da_caricare_a_mano" and any("non è un PDF, uno ZIP" in a for a in e.avvisi)
    assert not (tmp_path / "1-2026").exists() or not any((tmp_path / "1-2026").iterdir())


@pytest.mark.parametrize("nome", ["../fuori.pdf", "a/../../fuori.pdf", "/assoluto.pdf", "C:/Windows/x.pdf",
                                  "..\\fuori.pdf"])
def test_zip_con_percorsi_fuori_cartella_rifiutato(tmp_path, nome):
    with pytest.raises(FileRifiutato, match="fuori cartella"):
        list(voci_zip(zip_di({nome: pdf(tmp_path, "a")})))


def test_zip_con_collegamento_simbolico_rifiutato(tmp_path):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        info = zipfile.ZipInfo("link.pdf")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(info, "/etc/passwd")
    with pytest.raises(FileRifiutato, match="collegamento"):
        list(voci_zip(b.getvalue()))


def test_bomba_zip_rifiutata():
    bomba = zip_di({"bomba.pdf": b"%PDF-1.4\n" + b"\x00" * (20 * 2**20)})      # 20 MB di zeri, pochi KB compressi
    with pytest.raises(FileRifiutato, match="bomba"):
        list(voci_zip(bomba))
    with pytest.raises(FileRifiutato):
        list(voci_zip(zip_di({f"{i}.pdf": b"%PDF-1.4\n" + b"a" * 100 for i in range(5)}),
                      LimitiZip(estratto_max=300, rapporto_max=10**6)))


def test_zip_con_troppi_file_e_zip_annidati(tmp_path):
    with pytest.raises(FileRifiutato, match="file"):
        list(voci_zip(zip_di({f"{i}.txt": b"x" for i in range(6)}), LimitiZip(file_max=5)))
    dentro = zip_di({"dentro.zip": zip_di({"x.pdf": pdf(tmp_path, "x")})})
    with pytest.raises(FileRifiutato, match="profondo"):
        list(voci_zip(zip_di({"livello1.zip": dentro})))


def test_zip_buono_estrae_solo_i_pdf(tmp_path):
    z = zip_di({"Documentazione/Disciplinare_di_gara.pdf": pdf(tmp_path, "d"),
                "Documentazione/setup.exe": b"MZ\x90\x00", "leggimi.txt": b"ciao",
                "Allegati.zip": zip_di({"Capitolato.pdf": pdf(tmp_path, "c")})})
    scarti = []
    nomi = [n for n, *_ in voci_zip(z, scarti=scarti)]
    assert nomi == ["Documentazione/Disciplinare_di_gara.pdf", "Allegati.zip/Capitolato.pdf"]
    assert [s.split(":")[0] for s in scarti] == ["Documentazione/setup.exe", "leggimi.txt"]      # ogni voce scartata si annota


def test_nomi_sicuri_e_deduplica(tmp_path):
    assert nome_sicuro("../../a b<>.pdf") == "a b_.pdf" and nome_sicuro("CON.pdf") == "_CON.pdf"
    assert nome_sicuro("") == "documento" and len(nome_sicuro("x" * 400 + ".pdf")) <= 120
    c = Cartella("825318-2026", tmp_path)
    dati = pdf(tmp_path, "a")
    primo = c.salva(dati, "Disciplinare.pdf", "u1")
    secondo = c.salva(dati, "copia.pdf", "u2")
    assert primo.nuovo and not secondo.nuovo and secondo.percorso == primo.percorso
    c2 = Cartella("825318-2026", tmp_path)                           # giro dopo: il file c'è già sul disco
    assert not c2.salva(dati, "altro.pdf", "u3").nuovo
    assert [p.name for p in (tmp_path / "825318-2026").iterdir()] == ["Disciplinare.pdf"]
    assert c.salva(pdf(tmp_path, "b", "altro testo diverso per la seconda prova"), "Disciplinare.pdf", "u").nome \
        == "Disciplinare_2.pdf"


# ---------------------------------------------------------------- disciplinare

@pytest.mark.parametrize("nome,ruolo", [
    ("Disciplinare_di_gara.pdf", "disciplinare"), ("DISCIPLINARE GARA firmato.pdf", "disciplinare"),
    ("Lettera d'invito.pdf", "disciplinare"), ("Allegato 1 al disciplinare - DGUE.pdf", "altro"),
    ("Modello_istanza_disciplinare.pdf", "altro"), ("Capitolato speciale d'appalto.pdf", "capitolato"),
    ("CSA.pdf", "capitolato"), ("Planimetria.pdf", "altro")])
def test_ruolo_dal_nome(nome, ruolo):
    assert disciplinare.ruolo_dal_nome(nome) == ruolo


def test_disciplinare_dalla_prima_pagina_o_da_controllare():
    testi = {"doc1.pdf": "COMUNE DI X\nDISCIPLINARE DI GARA\nProcedura aperta per servizi di ingegneria",
             "doc2.pdf": "Allegato 2 al disciplinare di gara - Dichiarazione", "doc3.pdf": "Relazione tecnica"}
    file = [{"nome": n} for n in testi]
    assert disciplinare.scegli(file, lambda f: testi[f["nome"]]) == ("doc1.pdf", "riconosciuto dalla prima pagina")
    nome, motivo = disciplinare.scegli(file[1:], lambda f: testi[f["nome"]])
    assert nome is None and "nessun" in motivo
    due = [{"nome": "Disciplinare.pdf"}, {"nome": "Disciplinare_rettificato.pdf"}]
    nome, motivo = disciplinare.scegli(due, lambda f: "testo senza titolo")
    assert nome is None and "più file" in motivo


# ---------------------------------------------------------------- portali simulati

def test_tuttogare_pagina_pubblica_con_zip(tmp_path):
    zip_doc = zip_di({"Disciplinare di gara.pdf": pdf(tmp_path, "d", "DISCIPLINARE DI GARA\nServizi tecnici"),
                      "Capitolato tecnico.pdf": pdf(tmp_path, "c"), "Planimetria.dwg": b"AC1032"})
    p = Portale({"/gare/dettaglio.php?codice=67": (200, "text/html; charset=utf-8", html(
                    ("/documenti/download.php?id=11", "Documentazione di gara (zip)"),
                    ("/privacy.pdf", "Informativa privacy cookie"), ("/manuale.php", "Manuale piattaforma"))),
                 "/documenti/download.php?id=11": (200, "application/octet-stream", zip_doc,
                                                   {"content-disposition": 'attachment; filename="documenti.zip"'})})
    rete, _ = rete_per(p)
    e = raccogli("1-2026", ["https://cittametropolitanacagliari.tuttogare.it/gare/dettaglio.php?codice=67"], rete,
                 Cartella("1-2026", tmp_path))
    assert e.piattaforma == "TuttoGare" and e.stato == "scaricati" and e.disciplinare == "Disciplinare di gara.pdf"
    assert sorted((f["nome"], f["ruolo"]) for f in e.file) == [("Capitolato tecnico.pdf", "capitolato"),
                                                                ("Disciplinare di gara.pdf", "disciplinare")]
    assert "/privacy.pdf" not in [r.url.path for r in p.richieste]
    assert sorted(x.name for x in (tmp_path / "1-2026").iterdir()) == ["Capitolato tecnico.pdf",
                                                                        "Disciplinare di gara.pdf"]


def test_tendering_segue_la_scheda_documentazione(tmp_path):
    base = "/tendering/tenders/045399-2026/view"
    p = Portale({f"{base}/detail/1": (200, "text/html", html((f"{base}/documents", "Documentazione"),
                                                             ("/cookie", "Cookie"))),
                 f"{base}/documents": (200, "text/html", html(("/tendering/download/9", "Disciplinare.pdf"),
                                                              ("/tendering/download/10", "Allegato A - DGUE.pdf"))),
                 "/tendering/download/9": (200, "application/pdf", pdf(tmp_path, "d")),
                 "/tendering/download/10": (200, "application/pdf", pdf(tmp_path, "a", "DGUE allegato al bando"))})
    e = raccogli("2-2026", [f"https://start.toscana.it{base}/detail/1"], rete_per(p)[0], Cartella("2-2026", tmp_path))
    assert e.piattaforma.startswith("Tendering") and e.stato == "scaricati" and e.disciplinare == "Disciplinare.pdf"


def test_link_diretto_al_pdf(tmp_path):
    p = Portale({"/albo/bando_123.pdf": (200, "application/pdf", pdf(tmp_path, "d", "DISCIPLINARE DI GARA\nx"))})
    e = raccogli("3-2026", ["https://ente.it/albo/bando_123.pdf"], rete_per(p)[0], Cartella("3-2026", tmp_path))
    assert e.stato == "scaricati" and e.disciplinare == "bando_123.pdf" and "prima pagina" in e.motivo


def test_disciplinare_non_chiaro_va_da_controllare(tmp_path):
    p = Portale({"/gara/1": (200, "text/html", html(("/a.pdf", "Documento 1"), ("/b.pdf", "Documento 2"))),
                 "/a.pdf": (200, "application/pdf", pdf(tmp_path, "a", "Relazione")),
                 "/b.pdf": (200, "application/pdf", pdf(tmp_path, "b", "Elenco prezzi"))})
    e = raccogli("4-2026", ["https://ente.it/gara/1"], rete_per(p)[0], Cartella("4-2026", tmp_path))
    assert e.stato == "da_controllare" and e.disciplinare is None and len(e.file) == 2


def test_portali_non_supportati_e_home_generica_senza_richieste(tmp_path):
    for url in ("https://ingate.invitalia.it/esop/guest/go/opportunity/detail?opportunityId=20443",
                "https://www.sintel.regione.lombardia.it", "https://app.albofornitori.it/alboeproc/albo_acquanovara",
                "https://www.acquistinretepa.it/opencms/opencms/"):
        p = Portale({})
        e = raccogli("5-2026", [url], rete_per(p)[0], Cartella("5-2026", tmp_path))
        assert e.stato == "da_caricare_a_mano" and p.richieste == [], url
    p = Portale({})
    e = raccogli("6-2026", ["https://comune.esempio.it/"], rete_per(p)[0], Cartella("6-2026", tmp_path))
    assert e.stato == "da_caricare_a_mano" and "home" in e.motivo and p.richieste == []


def test_maggioli_solo_se_il_robots_del_sito_lo_consente(tmp_path):
    robots_atac = ("User-agent: *\nDisallow: /\n\nUser-agent: googlebot\nAllow: /PortaleAppalti/it/procedure/codice/*\n")
    url = "https://atac.maggiolicloud.it/PortaleAppalti/it/procedure/codice/G22581"
    p = Portale({"/PortaleAppalti/it/procedure/codice/G22581": (200, "text/html", html())}, robots=robots_atac)
    e = raccogli("784663-2026", [url], rete_per(p)[0], Cartella("784663-2026", tmp_path))
    assert e.piattaforma == "Maggioli PortaleAppalti" and e.stato == "da_caricare_a_mano" and "robots" in e.motivo
    url2 = "https://portaleappalti.comune.palermo.it/PortaleAppalti/it/procedure/codice/G05920"
    pagina = html(("/PortaleAppalti/it/ppgare?actionPath=/ExtStr2/do/FrontEnd/DocDig/downloadDocumentoPubblico.action"
                   "&id=5", "Disciplinare di gara"))
    p2 = Portale({"/PortaleAppalti/it/procedure/codice/G05920": (200, "text/html", pagina),
                  "/PortaleAppalti/it/ppgare": (200, "application/pdf", pdf(tmp_path, "d"),
                                                {"content-disposition": 'attachment; filename="Disciplinare.pdf"'})})
    e2 = raccogli("9-2026", [url2], rete_per(p2)[0], Cartella("9-2026", tmp_path))
    assert e2.stato == "scaricati" and e2.disciplinare == "Disciplinare.pdf"


def test_portale_che_non_risponde_e_errore_da_riprovare(tmp_path):
    def rotto(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        raise httpx.ConnectTimeout("timeout")
    rete = Rete(client=httpx.Client(transport=httpx.MockTransport(rotto)), dormi=lambda s: None)
    e = raccogli("7-2026", ["https://ente.it/gara/7"], rete, Cartella("7-2026", tmp_path))
    assert e.stato == "errore" and "timeout" in e.motivo


def test_piattaforme_per_le_percentuali():
    assert portali.nome_piattaforma("https://fcc.tuttogare.it/gare/dettaglio.php?codice=2580") == "TuttoGare"
    assert portali.nome_piattaforma("https://suaterreufita.traspare.com") == "Traspare"
    assert portali.nome_piattaforma("https://trasparenza.aci.it/x/55740/a.html").startswith("Siti degli enti")
    assert portali.nome_piattaforma("") == "(nessun link)"
    rac = [{"piattaforma": "TuttoGare", "stato": s} for s in ("scaricati", "da_controllare", "errore", "da_caricare_a_mano")]
    assert archivio.copertura(rac) == [{"piattaforma": "TuttoGare", "gare": 4, "documenti": 2, "a_mano": 1,
                                        "errori": 1, "percentuale": 50}]


# ---------------------------------------------------------------- archivio e coda (connessione finta)

class Conn:
    def __init__(self):
        self.sql = []

    def transaction(self):
        return nullcontext()

    def execute(self, sql, params=None):
        self.sql.append((sql, params))
        ritorno = [len(self.sql)]
        return type("R", (), {"fetchone": lambda s: ritorno, "fetchall": lambda s: []})()


def test_salva_mette_in_coda_disciplinare_e_capitolato(tmp_path):
    from gare.documenti import leggi_pdf

    p = Portale({"/gara/1": (200, "text/html", html(("/Disciplinare.pdf", "Disciplinare"), ("/Capitolato.pdf", "CSA"),
                                                    ("/Tavola.pdf", "Tavola"))),
                 "/Disciplinare.pdf": (200, "application/pdf", pdf(tmp_path, "d", "DISCIPLINARE DI GARA " * 5)),
                 "/Capitolato.pdf": (200, "application/pdf", pdf(tmp_path, "c", "Capitolato speciale " * 5)),
                 "/Tavola.pdf": (200, "application/pdf", pdf(tmp_path, "t", "Tavola grafica di progetto " * 5))})
    e = raccogli("8-2026", ["https://ente.it/gara/1"], rete_per(p)[0], Cartella("8-2026", tmp_path))
    conn = Conn()
    assert archivio.salva(conn, 42, e, leggi_pdf) is not None
    testi = [s for s, _ in conn.sql]
    assert sum("INSERT INTO documenti" in s for s in testi) == 2 and any("INSERT INTO coda_schede" in s for s in testi)
    ultimo = conn.sql[-1][1]
    assert "INSERT INTO raccolte" in testi[-1] and ultimo[3] == "scaricati"
    assert "percorso" not in json.loads(ultimo[5])[0]


def test_da_caricare_a_mano_non_mette_in_coda():
    from gare.raccoglitore.raccolta import EsitoRaccolta

    conn = Conn()
    e = EsitoRaccolta("9-2026", "Sintel (Lombardia)", "https://www.sintel.regione.lombardia.it").a_mano("non supportato")
    assert archivio.salva(conn, 1, e) is None
    assert [s for s, _ in conn.sql if "coda_schede" in s or "documenti" in s] == []


def test_in_demo_non_scarica_niente(monkeypatch, capsys):
    import sys

    from gare.raccoglitore import __main__ as principale
    from gare.raccoglitore import rete

    monkeypatch.setenv("MODALITA_DEMO", "1")
    monkeypatch.setattr(sys, "argv", ["raccoglitore"])
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: None)
    monkeypatch.setattr(rete.httpx, "Client", lambda *a, **k: pytest.fail("in demo nessuna connessione"))
    principale.main()
    assert "non scarica niente" in capsys.readouterr().out


def test_giro_ps1_lancia_il_raccoglitore_prima_della_coda_e_dati_fuori_da_git():
    testo = (BASE / "automazione" / "giro.ps1").read_text(encoding="utf-8-sig")
    assert testo.index("'gare.raccoglitore'") < testo.index("'gare.coda_schede'")
    assert "Scrivi-Passo 'raccoglitore'" in testo
    assert "/dati/" in (BASE / ".gitignore").read_text(encoding="utf-8").splitlines()     # solo la radice: tests/dati resta in git
    assert (BASE / "migrazioni" / "010_raccolte.sql").exists()


# ---------------------------------------------------------------- agente, Da leggere, eventi, API

def _raccolta(stato, bando_id=1, id_fonte="A-1", **kw):
    from datetime import datetime, timezone
    return {"bando_id": bando_id, "id_fonte": id_fonte, "titolo": "Gara", "piattaforma": "TuttoGare",
            "link": "https://x.tuttogare.it/gare/dettaglio.php?codice=1", "stato": stato, "motivo": "motivo di prova",
            "file": [], "disciplinare": None, "avvisi": [], "tentativi": 1,
            "aggiornato": datetime(2026, 12, 1, 7, tzinfo=timezone.utc)} | kw


def test_stato_dell_agente_raccoglitore():
    from test_agenti import stati_agenti
    from test_home import gara, giro

    from gare import cruscotto_dati as dati
    from gare.agenti import per_chiave

    assert per_chiave("raccoglitore").ufficio == "gare"
    assert stati_agenti()["raccoglitore"].stato == "fermo"
    d = dati.DatiAgenti(raccolte=[_raccolta("da_caricare_a_mano"), _raccolta("scaricati", 2, "B-1")])
    s = stati_agenti(d, gare=[gara("A-1")])["raccoglitore"]
    assert s.stato == "attesa" and "1 gara" in s.motivo and "2 gare viste, 1 con i documenti, 1 a mano" in s.ultimo_lavoro
    assert stati_agenti(d, giro_in_corso="manuale")["raccoglitore"].stato == "lavoro"
    errore = stati_agenti(d, giri={"mattina": giro("mattina", 2, raccoglitore=1)})["raccoglitore"]
    assert errore.stato == "errore"


def test_da_leggere_con_documenti_da_caricare_a_mano_e_link():
    from test_home import OGGI, gara

    from gare import gioco_api as api

    g = gara("A-1")
    d = {"oggi": OGGI, "gare": [g], "schede": {}, "decisioni": {}, "raccolte": {1: _raccolta("da_caricare_a_mano")}}
    carta = api.podio(d)["da_leggere"][0]
    assert carta["cartello"] == "documenti da caricare a mano"
    assert carta["raccolta"]["link"].startswith("https://") and carta["raccolta"]["motivo"] == "motivo di prova"
    assert api.raccolta_breve(_raccolta("errore", link="javascript:alert(1)"))["link"] is None


def test_eventi_del_raccoglitore():
    from test_home import OGGI, gara

    from gare import gioco_api as api

    d = {"oggi": OGGI, "gare": [gara("A-1")], "schede": {}, "decisioni": {}, "ultima": None,
         "raccolte": {1: _raccolta("da_caricare_a_mano")}}
    e = api.eventi(d, {})
    assert [(x["tipo"], x["testo"]) for x in e] == [("a_mano", "Documenti da caricare a mano A-1")]


def test_api_raccoglitore_in_demo_vuota(monkeypatch):
    from gare import gioco_api as api

    monkeypatch.setenv("MODALITA_DEMO", "1")
    assert api.api_raccoglitore_dati() == {"demo": True, "copertura": [], "scaricate": [], "bloccate": [],
                                           "ultimo_giro": None}


def test_in_demo_nessun_dato_di_giro_dai_log_reali(monkeypatch):
    """Demo: ultimo giro, giro in corso ed eventi di giro non leggono mai logs/ (lì ci sono i giri veri)."""
    from gare import automazione, avvio_manuale
    from gare import gioco_api as api

    monkeypatch.setenv("MODALITA_DEMO", "1")
    vietato = lambda *a, **k: pytest.fail("in demo non si leggono i log dei giri")  # noqa: E731
    for modulo, nome in ((automazione, "leggi_ultimi_giri"), (automazione, "leggi_stato_pianificatore"),
                         (automazione, "avviso_mattina"), (avvio_manuale, "leggi_avanzamento"),
                         (avvio_manuale, "giro_in_corso")):
        monkeypatch.setattr(modulo, nome, vietato)
    assert api._vivi() == {}
    assert api.api_raccoglitore_dati()["ultimo_giro"] is None
    assert api.stato_giro() == {"disponibile": False, "in_corso": False, "passo": None, "ultimo": None}
    from test_home import OGGI, gara
    d = {"oggi": OGGI, "gare": [gara("A-1")], "schede": {}, "decisioni": {}, "ultima": None, "raccolte": {}}
    assert [e for e in api.eventi(d, {}) if e["tipo"] in ("giro", "in_corso")] == []


def test_cartello_a_mano_nascosto_se_la_gara_ha_documenti_o_scheda():
    from test_home import OGGI, gara

    from gare import gioco_api as api
    from gare.raccoglitore.archivio import ancora_a_mano

    assert ancora_a_mano(_raccolta("da_caricare_a_mano")) and ancora_a_mano(_raccolta("da_controllare"))
    assert not ancora_a_mano(_raccolta("da_caricare_a_mano"), ha_scheda=True)
    assert not ancora_a_mano(_raccolta("da_caricare_a_mano", documenti_caricati=True))
    assert not ancora_a_mano(_raccolta("scaricati")) and not ancora_a_mano(None)
    g = gara("A-1")
    caricati = {"oggi": OGGI, "gare": [g], "schede": {}, "decisioni": {},
                "raccolte": {1: _raccolta("da_caricare_a_mano", documenti_caricati=True)}}
    carta = api.podio(caricati)["da_leggere"][0]
    assert carta["cartello"] == "scheda da fare" and "raccolta" not in carta
    profilo = SimpleNamespace(importo_min=40_000, importo_max=1_500_000)
    scheda = {"bando_id": 1, "modello": "m", "versione_prompt": "v1", "non_verificate": 0, "calcoli": {}, "qualita": "piena"}
    f = api.fascicolo(g, scheda, [], [], OGGI, profilo, _raccolta("da_caricare_a_mano"))
    assert f["raccolta"] is None                                   # come la 795324: ha la scheda
    assert api.fascicolo(g, None, [], [], OGGI, profilo, _raccolta("da_caricare_a_mano"))["raccolta"]["stato"] \
        == "da_caricare_a_mano"
    s = __import__("test_agenti").stati_agenti(
        __import__("gare.cruscotto_dati", fromlist=["x"]).DatiAgenti(raccolte=[_raccolta("da_caricare_a_mano")]),
        gare=[g], schede={"A-1": {}})["raccoglitore"]
    assert s.stato == "fermo"


def test_caso_reale_aci_nomi_dal_link_e_niente_pagine_generiche_del_sito(tmp_path):
    """Prova reale 795337 (05/12/2026): nomi hash dal server, nome vero nel testo del link; link del sito a pagine
    generiche («Atti di carattere generale») da NON seguire."""
    gara = "/aci/informatica/page/10/details/55740/lav0105l26.html"
    hash_ = {"content-disposition": 'attachment; filename="5ae8c772a7e20065701b43acaa64c2cc.pdf"'}
    p = Portale({gara: (200, "text/html", html(
                    ("/aci/informatica/page/580/atti-e-documenti-generali.html", "Atti e documenti di carattere generale"),
                    ("/aci/informatica/download/169584.html", "AMM01_0_Disciplinare di gara 1925.pdf AMM01_0_Disciplinare"),
                    ("/aci/informatica/download/169585.html", "AVVISO N_1_Chiarimenti_LAV0105L26.pdf AVVISO"))),
                 "/aci/informatica/page/580/atti-e-documenti-generali.html": (200, "text/html", html(
                    ("/media/Obiettivi.pdf", "Obiettivi strategici"))),
                 "/aci/informatica/download/169584.html": (200, "application/pdf", pdf(tmp_path, "d"), hash_),
                 "/aci/informatica/download/169585.html": (200, "application/pdf", pdf(tmp_path, "c", "Chiarimenti"),
                                                           hash_)})
    e = raccogli("795337-2026", ["https://trasparenza.aci.it" + gara], rete_per(p)[0], Cartella("795337-2026", tmp_path))
    assert e.stato == "scaricati" and e.disciplinare == "AMM01_0_Disciplinare di gara 1925.pdf"
    assert "/aci/informatica/page/580/atti-e-documenti-generali.html" not in [r.url.path for r in p.richieste]
    assert portali.codici_gara("https://trasparenza.aci.it" + gara) == {"55740", "lav0105l26"}


def test_pagina_senza_link_ai_documenti_dice_del_javascript(tmp_path):
    p = Portale({"/dettaglio-bando": (200, "text/html", "<script>var baseUrlAllegati='';</script><h1>Bando</h1>")})
    e = raccogli("826901-2026", ["https://centraleacquisti.regione.lazio.it/dettaglio-bando?id_doc=17340808"],
                 rete_per(p)[0], Cartella("826901-2026", tmp_path))
    assert e.stato == "da_caricare_a_mano" and "JavaScript" in e.motivo


# ---------------------------------------------------------------- Regione Lazio: API pubblica della pagina (simulata)

class Lazio:
    """Centrale Acquisti (API JSON in POST) + stella (allegati). Risposta simulata con la struttura letta dal codice
    della pagina: un'unica chiave, output.BANDO_GARA_PORTALE.SECTIONS, voci ALLEGATO {TECNICAL_VALUE, FILENAME}."""

    def __init__(self, tmp_path, robots_stella=404):
        self.richieste, self.corpi, self.robots_stella = [], [], robots_stella
        self.pdf = {"DISC*1": pdf(tmp_path, "d", "DISCIPLINARE DI GARA\nServizi tecnici"),
                    "CSA*2": pdf(tmp_path, "c", "Capitolato speciale")}

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.richieste.append(req)
        host = req.url.host
        if req.url.path == "/robots.txt":
            if host.startswith("stella"):
                return httpx.Response(self.robots_stella, text="User-agent: *\nDisallow: /\n")
            return httpx.Response(200, text="User-Agent: *\nDisallow:\n")
        if req.url.path.endswith("/feed/getXmlDocument"):
            self.corpi.append(json.loads(req.content))
            return httpx.Response(200, json={"dettaglio": {"output": {"BANDO_GARA_PORTALE": {"SECTIONS": {
                "DOCUMENTAZIONE": {"ROWS": [
                    {"DESCRIZIONE": {"content": "Disciplinare di gara"},
                     "ALLEGATO": {"TECNICAL_VALUE": "DISC*1", "FILENAME": "Disciplinare.pdf"}},
                    {"DESCRIZIONE": {"content": "Capitolato"},
                     "ALLEGATO": {"TECNICAL_VALUE": "CSA*2", "FILENAME": "Capitolato speciale.pdf"}}]},
                "AVVISI": [{"SIGN_ATTACH": {"TECNICAL_VALUE": "DISC*1", "FILENAME": "Disciplinare.pdf"}}]}}}}})
        if req.url.path.endswith("DisplayAttach.ASP"):
            valore = req.url.params["TECHVALUE"]
            return httpx.Response(200, content=self.pdf[valore], headers={"content-type": "application/octet-stream"})
        return httpx.Response(200, text="<html><script>var baseUrlAllegati='';</script></html>")


URL_LAZIO = ("https://centraleacquisti.regione.lazio.it/bandi-e-strumenti-di-acquisto/dettaglio-bando"
             "?tipo_doc=BANDO_GARA_PORTALE&id_doc=17340808")


def test_lazio_allegati_dall_api_della_pagina(tmp_path):
    from gare.raccoglitore import lazio

    sito = Lazio(tmp_path)
    rete = Rete(client=httpx.Client(transport=httpx.MockTransport(sito)), dormi=lambda s: None)
    e = raccogli("826901-2026", [URL_LAZIO], rete, Cartella("826901-2026", tmp_path))
    assert e.stato == "scaricati" and e.disciplinare == "Disciplinare.pdf"
    assert sorted(f["nome"] for f in e.file) == ["Capitolato speciale.pdf", "Disciplinare.pdf"]
    assert sito.corpi == [{"idDoc": "17340808", "typeDoc": "BANDO_GARA_PORTALE", "ml_xslt": "", "params": ""}]
    metodi = [(r.method, r.url.path) for r in sito.richieste if r.url.path != "/robots.txt"]
    assert metodi[0] == ("POST", "/o/centrale-acquisti-service-rest/feed/getXmlDocument")
    assert all(m == "GET" for m, _ in metodi[1:]) and len(metodi) == 3        # niente pagina HTML, 2 allegati
    assert lazio.escape_js("a b*c/é") == "a%20b*c/%E9"
    assert lazio.url_allegato("X*1").endswith("TECHVALUE=X*1&FORMAT=I%2CN")


def test_lazio_rispetta_il_robots_di_stella(tmp_path):
    sito = Lazio(tmp_path, robots_stella=200)                    # se stella vietasse: niente download, a mano
    rete = Rete(client=httpx.Client(transport=httpx.MockTransport(sito)), dormi=lambda s: None)
    e = raccogli("826901-2026", [URL_LAZIO], rete, Cartella("826901-2026", tmp_path))
    assert e.stato == "da_caricare_a_mano" and e.file == []
    assert not any(r.url.path.endswith("DisplayAttach.ASP") for r in sito.richieste)


def test_lazio_api_cambiata_torna_a_mano(tmp_path):
    def rotto(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        if req.method == "POST":
            return httpx.Response(200, text="<html>pagina di errore</html>")
        return httpx.Response(200, text="<html><h1>Bando</h1></html>")
    rete = Rete(client=httpx.Client(transport=httpx.MockTransport(rotto)), dormi=lambda s: None)
    e = raccogli("826901-2026", [URL_LAZIO], rete, Cartella("826901-2026", tmp_path))
    assert e.stato == "da_caricare_a_mano" and "JavaScript" in e.motivo and e.file == []
    assert any("API del portale" in a for a in e.avvisi)


# ---------------------------------------------------------------- compito 15: raccolte mai messe in coda (795337)

class ConnSenzaCoda(Conn):
    def __init__(self, righe):
        super().__init__()
        self.righe = righe

    def execute(self, sql, params=None):
        r = super().execute(sql, params)
        if "r.coda_id IS NULL" in sql:
            righe = self.righe
            return type("R", (), {"fetchone": lambda s: None, "fetchall": lambda s: righe})()
        return r


def test_gara_raccolta_senza_coda_va_in_coda_al_giro_dopo(tmp_path):
    from gare.documenti import leggi_pdf

    cartella = Cartella("795337-2026", tmp_path)
    cartella.salva(pdf(tmp_path, "d", "DISCIPLINARE DI GARA " * 5), "AMM01_0_Disciplinare di gara.pdf", "x")
    cartella.salva(pdf(tmp_path, "f", "Fascicolo unico " * 5), "Fascicolo.pdf", "x")
    file = [{"nome": "AMM01_0_Disciplinare di gara.pdf", "ruolo": "disciplinare"}, {"nome": "Fascicolo.pdf", "ruolo": "altro"}]
    conn = ConnSenzaCoda([(7, "795337-2026", file), (8, "800000-2026", [{"nome": "sparito.pdf", "ruolo": "disciplinare"}])])
    fatti = archivio.accoda_raccolte_senza_coda(conn, leggi_pdf=leggi_pdf, radice=tmp_path)
    assert fatti[0] == ("795337-2026", "scheda in coda")
    assert fatti[1][0] == "800000-2026" and "non più nella cartella" in fatti[1][1]
    testi = [s for s, _ in conn.sql]
    assert sum("INSERT INTO documenti" in s for s in testi) == 1               # solo il disciplinare, non «altro»
    assert any("INSERT INTO coda_schede" in s for s in testi)
    assert any("UPDATE raccolte SET coda_id" in s and p[1] == 7 for s, p in conn.sql)
    # 5/12: la sola messa in coda non è una raccolta del giro (il riquadro di fine giro conta da «aggiornato»)
    assert not any("UPDATE raccolte" in s and "aggiornato" in s for s in testi)
    sql = archivio._SQL_SENZA_CODA
    assert "schede_gara" in sql and "'scarto'" in sql and "scadenza >=" in sql and "FROM documenti" in sql


# ---------------------------------------------------------------- compito 15: gare a mano ritentate

def test_gare_a_mano_ritentate_se_cambia_il_modulo_o_una_volta_al_giorno():
    from datetime import date, datetime, timezone

    oggi, ieri = date(2026, 12, 6), datetime(2026, 12, 5, 13, 0, tzinfo=timezone.utc)
    adesso = datetime.now(timezone.utc)
    js = "nessun link a documenti PDF o ZIP nella pagina pubblica della gara (se il portale li carica in JavaScript…)"
    regionali = "Piattaforme regionali (Intercenter, Lazio, EmPULIA, SardegnaCAT)"
    # 826901: era «regionali», ora il link è del modulo Lazio → si ritenta subito, anche se aggiornata oggi
    assert archivio.va_ritentata(regionali, js, adesso, [URL_LAZIO], oggi).startswith("nuovo modulo")
    # stesso modulo: una volta al giorno
    tg = "https://appalti.comune.laquila.it/gare/id12345-dettaglio"
    from gare.raccoglitore.portali import portale_per
    nome_tg = portale_per(tg).nome
    assert archivio.va_ritentata(nome_tg, js, ieri, [tg], oggi) == "nuovo tentativo del giorno"
    assert archivio.va_ritentata(nome_tg, js, datetime.combine(oggi, datetime.min.time()).astimezone(), [tg], oggi) is None
    # robots.txt, accesso riservato, portali non supportati: niente nuove richieste (finché il modulo non cambia)
    assert archivio.va_ritentata(nome_tg, "il sito non consente la raccolta automatica (robots.txt): x", ieri, [tg], oggi) is None
    assert archivio.va_ritentata(nome_tg, "serve l'accesso al portale: login", ieri, [tg], oggi) is None
    sintel = "https://www.sintel.regione.lombardia.it/eprocdata/x"
    assert archivio.va_ritentata("Sintel (Lombardia)", js, ieri, [sintel], oggi) is None
    assert archivio.va_ritentata(nome_tg, js, ieri, [], oggi) is None


def test_ritentativi_con_tetto_e_prima_i_moduli_nuovi():
    from datetime import date, datetime, timezone

    ieri = datetime(2026, 12, 5, 13, 0, tzinfo=timezone.utc)
    js = "nessun link a documenti PDF o ZIP nella pagina pubblica della gara"
    tg = "https://ente.it/gara/{}"
    righe = [(i, f"{i}-2026", [tg.format(i)], None, "Generico (link diretti e pagine pubbliche)", js, ieri) for i in range(15)]
    righe.append((99, "826901-2026", [URL_LAZIO], None, "Piattaforme regionali (Intercenter, Lazio, EmPULIA, SardegnaCAT)",
                  js, datetime.now(timezone.utc)))

    class C(Conn):
        def execute(self, sql, params=None):
            return type("R", (), {"fetchall": lambda s: righe})()

    gare = archivio.da_ritentare(C(), date(2026, 12, 6))
    assert len(gare) == archivio.RITENTATIVI_PER_GIRO and gare[0]["id_fonte"] == "826901-2026"
    sql = archivio._SQL_A_MANO
    assert "'da_caricare_a_mano'" in sql and "scadenza >=" in sql and "'scarto'" in sql and "FROM documenti" in sql


# ---------------------------------------------------------------- compito 15: TuttoGare 843350 (rimando alla home)

ROBOTS_TUTTOGARE = ("User-agent: ClaudeBot\nUser-agent: GPTBot\nDisallow: /\n\n"
                    "User-agent: *\nDisallow:\nCrawl-delay: 5\n")
RIMANDO_HOME = "<meta http-equiv='refresh' content='0;URL=/index.php' />"        # la risposta vera (56 byte)


def test_tuttogare_rimando_alla_home_non_e_javascript(tmp_path):
    p = Portale({"/gare/dettaglio.php": (200, "text/html", RIMANDO_HOME)}, robots=ROBOTS_TUTTOGARE)
    e = raccogli("843350-2026", ["https://comunelaquila.tuttogare.it/gare/dettaglio.php?codice=1056"], rete_per(p)[0],
                 Cartella("843350-2026", tmp_path))
    assert e.piattaforma == "TuttoGare" and e.stato == "da_caricare_a_mano"
    assert "rimanda alla home" in e.motivo and "JavaScript" not in e.motivo
    assert [r.url.path for r in p.richieste] == ["/robots.txt", "/gare/dettaglio.php"]       # la home non si apre


def test_rimando_a_una_pagina_della_gara_si_segue(tmp_path):
    p = Portale({"/gare/dettaglio.php": (200, "text/html", "<meta http-equiv=\"refresh\" content=\"0; url=/gare/id1056-dettaglio\">"),
                 "/gare/id1056-dettaglio": (200, "text/html", html(("/documenti/1?download", "Disciplinare di gara.pdf"))),
                 "/documenti/1": (200, "application/pdf", pdf(tmp_path, "d", "DISCIPLINARE DI GARA " * 5))},
                robots=ROBOTS_TUTTOGARE)
    rete, pause = rete_per(p)
    e = raccogli("843350-2026", ["https://comunelaquila.tuttogare.it/gare/dettaglio.php?codice=1056"], rete,
                 Cartella("843350-2026", tmp_path))
    assert e.stato == "scaricati" and e.disciplinare == "Disciplinare di gara.pdf"
    assert pause and all(x == pytest.approx(5, abs=0.5) for x in pause)            # Crawl-delay: 5 rispettato


def test_crawl_delay_con_un_tetto():
    p = Portale({}, robots="User-agent: *\nCrawl-delay: 600\n")
    rete, _ = rete_per(p)
    rete.consentito("https://lento.it/x")
    assert rete._pausa("lento.it") == 30.0
    rete2, _ = rete_per(Portale({}, robots="User-agent: *\nDisallow:\n"))
    rete2.consentito("https://svelto.it/x")
    assert rete2._pausa("svelto.it") == 3.0
