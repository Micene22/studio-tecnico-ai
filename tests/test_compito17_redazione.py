"""Compito 17, blocco 4: Ufficio Redazione. Bozze in DOCX dai soli dati confermati. Nessuna rete, database o AI."""
import io
import json
import re
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from docx import Document

from gare import cruscotto_dati as dati
from gare import demo
from gare import gioco_api as api
from gare.agenti import AGENTI
from gare.redazione import contesto, demo_bozze, prodotti
from gare.redazione.documento import BOZZA, DA_DICHIARARE, VUOTO, Bozza
from gare.studio import demo_studio

BASE = Path(__file__).resolve().parents[1]
QUANDO = datetime(2026, 12, 1, 9)


def leggi(dati_docx: bytes) -> tuple[Document, str]:
    d = Document(io.BytesIO(dati_docx))
    return d, "\n".join([p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])


def da_controllare(d) -> list[str]:
    testi = [(p.style.name, p.text) for p in d.paragraphs]
    inizio = next(i for i, (_, t) in enumerate(testi) if t == "Campi da controllare")
    righe = []
    for stile, testo in testi[inizio + 1:]:
        if stile != "List Bullet":
            break
        righe.append(testo)
    return righe


def valori(d) -> dict:
    return {r.cells[0].text: (r.cells[1].text, r.cells[-1].text) for t in d.tables for r in t.rows if len(r.cells) >= 2}


@pytest.fixture(scope="module")
def radice_studio(tmp_path_factory):
    r = tmp_path_factory.mktemp("demo") / "studio"
    demo_studio.prepara(r, date(2026, 12, 1))
    return r


@pytest.fixture
def ctx(radice_studio, monkeypatch):
    monkeypatch.setenv("MODALITA_DEMO", "1")
    gara, scheda = demo_bozze.gara_e_scheda(json.loads(demo.FILE_DATI.read_text(encoding="utf-8")))
    return contesto.costruisci(gara, scheda, QUANDO, contesto.leggi_studio(date(2026, 12, 1), radice=radice_studio))


@pytest.fixture
def senza_studio(ctx):
    """La stessa gara, senza profilo né archivio: niente di confermato sullo studio."""
    ctx.studio = contesto.Studio()
    return ctx


# ---------------------------------------------------------------- regole di tutte le bozze

@pytest.mark.parametrize("tipo", list(prodotti.TIPI))
def test_ogni_bozza_ha_scritta_su_ogni_pagina_ed_elenco_dei_campi(ctx, tipo):
    d, testo = leggi(prodotti.TIPI[tipo].crea(ctx))
    for s in d.sections:                                  # intestazione e piè di pagina valgono per ogni pagina
        assert not s.different_first_page_header_footer
        assert BOZZA in s.header.paragraphs[0].text and BOZZA in s.footer.paragraphs[0].text
    assert not d.settings.odd_and_even_pages_header_footer
    assert "Traccia interna" in testo and "studio, persone e documenti sono fittizi" in testo
    assert len(da_controllare(d)) >= 2


@pytest.mark.parametrize("tipo", list(prodotti.TIPI))
def test_senza_dati_confermati_niente_di_inventato(senza_studio, tipo):
    d, testo = leggi(prodotti.TIPI[tipo].crea(senza_studio))
    v = valori(d)
    if "Ragione sociale" in v:
        assert v["Ragione sociale"] == (VUOTO, "da compilare")
        assert any("Ragione sociale (manca)" in x for x in da_controllare(d))
    for finto in ("STUDIO ASSOCIATO DEMO", "Anna Demo", "DEMO-0001", "640.000"):
        assert finto not in testo


def test_caratteri_vietati_non_rompono_il_docx():
    b = Bozza("Prova", {"id_fonte": "1-2026"}, "x", QUANDO)
    b.campi("S", [("A", "uno\x00\x0bdue", "f"), ("B", "", "")])
    d, testo = leggi(b.byte())
    assert "unodue" in testo and da_controllare(d) == ["S: B (manca)"]


# ---------------------------------------------------------------- 4a: domanda e dichiarazioni

def test_domanda_dai_dati_confermati(ctx):
    d, testo = leggi(prodotti.TIPI["domanda"].crea(ctx))
    v = valori(d)
    assert v["CIG"] == ("BDC444FC58", "scheda, doc. A p. 1")
    assert v["Scadenza dell'offerta"][0] == "21/12/2026 ore 12:00"
    assert v["Ragione sociale"][0] == "STUDIO ASSOCIATO DEMO INGEGNERIA E ARCHITETTURA"
    assert "Visura_FITTIZIA" in v["Ragione sociale"][1]
    assert "Anna Demo" in testo and "modulo della stazione appaltante" in testo
    assert any("Giovane professionista" in x for x in da_controllare(d))
    assert "Il DURC scade il 07/12/2026, prima dell'offerta (21/12/2026): rinnovare" in da_controllare(d)
    assert not any("polizza scade" in x for x in da_controllare(d))          # 26/12: dopo l'offerta


def test_dichiarazioni_mai_presunte(ctx):
    d, testo = leggi(prodotti.TIPI["dichiarazioni"].crea(ctx))
    risposte = [r.cells[1].text for t in d.tables if t.rows[0].cells[0].text == "Dichiarazione" for r in t.rows[1:]]
    assert len(risposte) >= 8 and all(DA_DICHIARARE in x and "☐ Sì   ☐ No" in x for x in risposte)
    assert "☒" not in testo and "☑" not in testo
    assert valori(d)["Massimale per sinistro"][0] == "1.500.000,00 €"


def test_solo_i_campi_confermati_dell_archivio(tmp_path, monkeypatch):
    """Un campo proposto dal modello ma non deciso non entra mai in una bozza."""
    monkeypatch.setenv("MODALITA_DEMO", "1")
    voce = next(x for x in demo_studio.documenti(date(2026, 12, 1)) if x["categoria"] == "visura")
    monkeypatch.setattr(demo_studio, "documenti", lambda oggi: [voce | {"da_decidere": ["partita_iva"]}])
    demo_studio.prepara(tmp_path / "s", date(2026, 12, 1))
    s = contesto.leggi_studio(date(2026, 12, 1), radice=tmp_path / "s")
    assert s.anagrafica["ragione_sociale"] and "partita_iva" not in s.anagrafica


def test_mai_il_curriculum_di_esempio(tmp_path, monkeypatch):
    monkeypatch.delenv("MODALITA_DEMO", raising=False)
    s = contesto.leggi_studio(date(2026, 12, 1), file=tmp_path / "manca.toml", radice=tmp_path / "archivio")
    assert not (s.servizi or s.anagrafica or s.organico) and "profilo dello studio" in s.avvisi[0]
    assert not (tmp_path / "archivio").exists()                       # leggere non crea l'archivio


def test_documento_scaduto_segnalato(radice_studio, monkeypatch):
    monkeypatch.setenv("MODALITA_DEMO", "1")
    s = contesto.leggi_studio(date(2027, 6, 1), radice=radice_studio)
    assert len(s.avvisi) == 2 and all("scaduta o scaduto" in x for x in s.avvisi)


# ---------------------------------------------------------------- 4b: DGUE

def test_dgue_parti_e_dati_confermati(ctx):
    d, testo = leggi(prodotti.TIPI["dgue"].crea(ctx))
    titoli = [p.text for p in d.paragraphs if p.style.name.startswith("Heading")]
    for parte in ("II", "III", "IV", "V", "VI"):
        assert any(t.startswith(f"Parte {parte} - ") for t in titoli), parte
    v = valori(d)
    assert v["Fatturato 2025"] == ("640.000,00 €", "profilo dello studio")
    assert v["Fatturato globale".lower()][0] == "255.665,01 €"            # quello richiesto dal disciplinare
    assert v["Copertura assicurativa: massimale"][0] == "1.500.000,00 €"
    assert v["Geologi"][0] == "0"                                         # zero è un dato, non un campo vuoto
    assert "Comune di Esempio Nord" in testo and "Non si compila" in testo


def test_dgue_motivi_di_esclusione_mai_presunti(ctx):
    """Anche con il DURC regolare in archivio le risposte restano vuote, una per una, e finiscono nell'elenco."""
    from gare.redazione import dgue

    d, testo = leggi(prodotti.TIPI["dgue"].crea(ctx))
    risposte = {r.cells[0].text: r.cells[1].text for t in d.tables if t.rows[0].cells[0].text == "Dichiarazione" for r in t.rows[1:]}
    for motivo in dgue.PENALI + dgue.IMPOSTE + dgue.PROFESSIONALI + dgue.NAZIONALI:
        assert risposte[motivo] == f"☐ Sì   ☐ No   ({DA_DICHIARARE})"
    assert len(risposte) == len(set(risposte)) and all(DA_DICHIARARE in x for x in risposte.values())
    assert "Non sostituisce la dichiarazione" in testo
    for lettera, n in zip("ABCD", (dgue.PENALI, dgue.IMPOSTE, dgue.PROFESSIONALI, dgue.NAZIONALI)):
        assert f"Parte III {lettera}: {len(n)} risposte da dichiarare" in da_controllare(d)


# ---------------------------------------------------------------- 4c: garanzia e offerta economica

def _scheda(testo, *basi, accessorie=()):
    f = {"documento": "A", "pagina": 1, "citazione": "x"}
    return {"garanzie": {"provvisoria": {"valore": testo, "fonte": f}},
            "lotti": [{"numero": str(i), "importo_servizio": {"valore": b, "fonte": f}, "voci_accessorie": list(accessorie)}
                      for i, b in enumerate(basi, 1)]}


@pytest.mark.parametrize("testo, base, atteso", [
    ("2% dell'importo a base di gara", 100000.0, "2000.00"),
    ("pari al 2 per cento", 255665.01, "5113.30"),                    # 5113,3002
    ("1,5% dell'importo", 333.33, "5.00"),                            # 4,99995 si arrotonda al centesimo
    ("2% dell'importo, pari a € 2.000,00", 100000.0, "2000.00"),       # il conto torna con il disciplinare
])
def test_garanzia_calcolata(testo, base, atteso):
    from decimal import Decimal

    from gare.redazione.economica import garanzia
    [x] = garanzia(_scheda(testo, base))["lotti"]
    assert x["importo"] == Decimal(atteso) and not x["perche"]


@pytest.mark.parametrize("testo, base, motivo", [
    ("secondo l'art. 106 del Codice", 100000.0, "percentuale non leggibile"),
    ("2% o 1% per le microimprese", 100000.0, "percentuale non leggibile"),   # due percentuali: non si sceglie
    ("2% dell'importo", None, "base non leggibile"),
    ("2% dell'importo, pari a € 1.800,00", 100000.0, "controllare la base"),
])
def test_garanzia_senza_dati_certi_resta_vuota(testo, base, motivo):
    from gare.redazione.economica import garanzia
    [x] = garanzia(_scheda(testo, base))["lotti"]
    assert x["importo"] is None and motivo in x["perche"]


def test_garanzia_a_piu_lotti_del_disciplinare_vero():
    """Gara della demo a tre lotti: 1% della base non dà gli importi scritti nel disciplinare. Si segnala, non si sceglie."""
    from gare.redazione.economica import garanzia

    schede = json.loads(demo.FILE_DATI.read_text(encoding="utf-8"))["tabelle"]["schede_gara"]
    g = garanzia(next(s for s in schede if s["id"] == 28)["scheda"])
    assert [str(x["indicato"]) for x in g["lotti"]] == ["18100.00", "27960.00", "4400.00"]
    assert [str(x["calcolato"]) for x in g["lotti"]] == ["21800.00", "48060.00", "8800.00"]
    assert all(x["importo"] is None and "il disciplinare indica" in x["perche"] for x in g["lotti"])


def test_garanzia_non_richiesta_o_assente():
    from gare.redazione.economica import garanzia
    assert garanzia(_scheda("non richiesta", 1000.0))["stato"] == "non_richiesta"
    assert garanzia(_scheda("La garanzia non è richiesta", 1000.0))["stato"] == "non_richiesta"
    assert garanzia(_scheda(None, 1000.0))["stato"] == "manca"
    assert garanzia({})["stato"] == "manca"


def test_ribasso_solo_della_persona(ctx):
    d, testo = leggi(prodotti.TIPI["economica"].crea(ctx))
    v, elenco = valori(d), da_controllare(d)
    for campo in ("Ribasso in cifre (%)", "Ribasso in lettere", "Costi della manodopera", "Oneri aziendali per la sicurezza"):
        assert v[campo] == (VUOTO, "da compilare") and f"Offerta economica: {campo} (manca)" in elenco
    assert v["Importo del servizio a base di gara"][0] == "255.665,01 €"
    assert "La garanzia provvisoria non è richiesta" in testo
    for altra in set(prodotti.TIPI) - {"economica"}:                  # il ribasso non esce dal suo documento
        assert "Ribasso in" not in leggi(prodotti.TIPI[altra].crea(ctx))[1]


# ---------------------------------------------------------------- 4d: struttura dell'offerta tecnica

def test_un_capitolo_per_criterio_con_punti_e_pagina(ctx):
    d, testo = leggi(prodotti.TIPI["tecnica"].crea(ctx))
    criteri = ctx.scheda["valutazione"]["subcriteri"]
    capitoli = [p.text for p in d.paragraphs if p.style.name == "Heading 2"]
    assert len(criteri) == 15 and [c.split()[0] for c in capitoli[:15]] == [x["codice"] for x in criteri]
    assert testo.count("p. 28") >= 30                                  # pagina in tabella e in ogni capitolo
    assert testo.count(f"Testo: {VUOTO}") == 15                       # nessun testo scritto dal programma
    assert "Capitoli da scrivere: 15" in da_controllare(d) and not any("somma dei punti" in x for x in da_controllare(d))


def test_struttura_senza_criteri_o_con_criteri_mancanti(ctx):
    ctx.scheda["valutazione"]["subcriteri"].pop()
    assert any("somma dei punti è 69" in x for x in da_controllare(leggi(prodotti.TIPI["tecnica"].crea(ctx))[0]))
    ctx.scheda["valutazione"] = None
    d, _ = leggi(prodotti.TIPI["tecnica"].crea(ctx))
    assert "Criteri: Criteri di valutazione (manca)" in da_controllare(d)


@pytest.mark.parametrize("tipo, testo, parola", [
    ("tabellare", "Possesso di certificazione ISO 9001", "Certificato"),
    ("discrezionale", "Professionalità e competenze del gruppo di lavoro", "Organigramma"),
    ("discrezionale", "Offerta di gestione informativa", "capitolato informativo"),
    ("discrezionale", "Un criterio mai visto", "con le parole del disciplinare"),
])
def test_scaletta_del_criterio(tipo, testo, parola):
    from gare.redazione.tecnica import scaletta
    assert any(parola in r for r in scaletta({"tipo": tipo, "descrizione": testo}))


# ---------------------------------------------------------------- versioni e file

def test_rigenerare_non_sovrascrive(ctx, tmp_path):
    primi = prodotti.crea(ctx, base=tmp_path)
    d = prodotti.cartella(ctx.gara["id_fonte"], tmp_path)
    prima = {p.name: p.read_bytes() for p in d.iterdir()}
    (d / primi[0]).write_bytes(b"corretta a mano")
    secondi = prodotti.crea(ctx, base=tmp_path)
    assert all(x.endswith("_v1.docx") for x in primi) and all(x.endswith("_v2.docx") for x in secondi)
    assert (d / primi[0]).read_bytes() == b"corretta a mano"
    assert all((d / n).read_bytes() == b for n, b in prima.items() if n != primi[0])
    assert prodotti.elenco(ctx.gara["id_fonte"], tmp_path)[0]["versione"] == 2


def test_file_solo_dall_elenco(ctx, tmp_path):
    [nome] = prodotti.crea(ctx, ["domanda"], base=tmp_path)
    (tmp_path / "segreto.docx").write_bytes(b"x")
    assert prodotti.percorso_file(ctx.gara["id_fonte"], nome, tmp_path).exists()
    for brutto in ("../segreto.docx", "..\\segreto.docx", "", "Domanda_di_partecipazione_v9.docx"):
        with pytest.raises(prodotti.BozzaNonPossibile):
            prodotti.percorso_file(ctx.gara["id_fonte"], brutto, tmp_path)
    with pytest.raises(prodotti.BozzaNonPossibile):
        prodotti.crea(ctx, ["contratto"], base=tmp_path)


def test_bozze_della_demo_una_volta_sola(tmp_path, radice_studio, monkeypatch):
    monkeypatch.delenv("MODALITA_DEMO", raising=False)
    assert "Domanda_di_partecipazione_v1.docx" in demo_bozze.prepara(tmp_path, radice_studio)
    assert "già pronte" in demo_bozze.prepara(tmp_path, radice_studio)
    bozze = prodotti.elenco("795324-2026", tmp_path)
    assert len(bozze) == len(prodotti.TIPI) and {x["creato"] for x in bozze} == {f"{demo.data_demo()}T09:00:00"}
    import os
    assert "MODALITA_DEMO" not in os.environ
    assert "/demo/prodotti/" in (BASE / ".gitignore").read_text(encoding="utf-8")


# ---------------------------------------------------------------- API, stati, gioco

class _Conn:
    def __enter__(self): return self
    def __exit__(self, *a): return False


@pytest.fixture
def finta_api(monkeypatch, tmp_path, ctx):
    g = SimpleNamespace(id_procedura="p1", id_fonte="1-2026", titolo="Gara di PROVA", stazione_appaltante="Ente di PROVA",
                        scadenza=date(2026, 12, 21))
    timbro = SimpleNamespace(decisione="partecipo")
    st = SimpleNamespace(gara=g, timbro=timbro, schede={"p1": {"scheda": ctx.scheda, "calcoli": ctx.calcoli}})
    monkeypatch.setenv("MODALITA_DEMO", "0")
    monkeypatch.setattr(api.db, "connetti", lambda *a, **k: _Conn())
    monkeypatch.setattr(api.dati, "leggi_gare", lambda c: [g])
    monkeypatch.setattr(api.dati, "leggi_schede_ultime", lambda c: st.schede)
    monkeypatch.setattr(api.dec, "storico", lambda c, f, i: [timbro])
    monkeypatch.setattr(api.dec, "correnti", lambda c: {"p1": timbro})
    monkeypatch.setattr(prodotti, "radice", lambda: tmp_path / "prodotti")
    monkeypatch.setattr(contesto, "leggi_studio", lambda oggi, **k: contesto.Studio())
    return st


def chiedi(metodo="GET", **q):
    return SimpleNamespace(method=metodo, query_params=q)


def test_api_prepara_elenca_e_scarica(finta_api):
    assert api.api_redazione_dati(chiedi(), {})["gare"][0]["bozze"] == []
    r = api.api_redazione_dati(chiedi("POST"), {"id_procedura": "p1"})
    assert len(r["nuovi"]) == len(prodotti.TIPI) == len(r["bozze"]) and r["perche_no"] is None
    f = api.api_redazione_file_dati(chiedi(id="p1", file=r["nuovi"][0]))
    assert f.body[:2] == b"PK" and f.headers["x-content-type-options"] == "nosniff"
    with pytest.raises(api.RichiestaNonValida) as e:
        api.api_redazione_file_dati(chiedi(id="p1", file="../x.docx"))
    assert e.value.stato == 404


def test_api_rifiuta_senza_partecipo_senza_scheda_e_in_demo(finta_api, monkeypatch):
    finta_api.timbro.decisione = "scarto"
    with pytest.raises(api.RichiestaNonValida, match="Partecipo") as e:
        api.api_redazione_dati(chiedi("POST"), {"id_procedura": "p1"})
    assert e.value.stato == 409
    finta_api.timbro.decisione = "partecipo"
    finta_api.schede.clear()
    with pytest.raises(api.RichiestaNonValida, match="scheda"):
        api.api_redazione_dati(chiedi("POST"), {"id_procedura": "p1"})
    monkeypatch.setenv("MODALITA_DEMO", "1")
    with pytest.raises(api.RichiestaNonValida) as e:
        api.api_redazione_dati(chiedi("POST"), {"id_procedura": "p1"})
    assert e.value.stato == 403
    assert not prodotti.radice().exists()


def test_stati_di_edificio_e_agenti(finta_api):
    correnti = {"p1": finta_api.timbro}
    prima = prodotti.riassunto([finta_api.gara], correnti, finta_api.schede)
    assert dati.reparto_redazione(prima).stato == "attesa"
    api.api_redazione_dati(chiedi("POST"), {"id_procedura": "p1"})
    dopo = prodotti.riassunto([finta_api.gara], correnti, finta_api.schede)
    rep = dati.reparto_redazione(dopo)
    assert rep.stato == "fermo" and rep.motivo == "Bozze pronte da controllare"
    agenti = [a for a in AGENTI if a.ufficio == "redazione"]
    assert {t.agente for t in prodotti.TIPI.values()} == {a.chiave for a in agenti}
    s = dati.stati_agenti(agenti, dati.DatiAgenti(), [], None, {}, {}, [], date(2026, 12, 1), esiti_requisiti=({}, []),
                          redazione=dopo)
    assert all(x.stato == "fermo" and "nessun modello" in x.modello for x in s.values())


def test_redazione_tutta_in_locale():
    """Bozze e dati dello studio: nessuna API, nessun database, nessun modello nei moduli della redazione."""
    for p in (BASE / "gare" / "redazione").glob("*.py"):
        codice = p.read_text(encoding="utf-8")
        assert not re.search(r"import (httpx|requests|psycopg)|llm_api|google|gare\.db\b|from gare import .*\bdb\b", codice), p.name


# ---------------------------------------------------------------- la demo dal bando allo ZIP

def test_demo_dal_bando_allo_zip_con_tutte_le_bozze(tmp_path, radice_studio, monkeypatch):
    """La gara della demo con «Partecipo», dai dati della demo: fascicolo, bozze già pronte, ZIP con indice e LEGGIMI."""
    import zipfile

    from gare.decisioni import Decisione

    monkeypatch.setenv("MODALITA_DEMO", "1")
    monkeypatch.setattr(demo, "PRODOTTI_DEMO", tmp_path)
    demo_bozze.prepara(tmp_path, radice_studio)
    finta, scheda = demo_bozze.gara_e_scheda(json.loads(demo.FILE_DATI.read_text(encoding="utf-8")))
    idp = finta["id_procedura"]
    scadenza = datetime.fromisoformat(str(finta["scadenza"])[:10]).date()
    g = dati.Gara(1, finta["id_fonte"], finta["titolo"], finta["stazione"], [], [255665.01], scadenza, "", [], "", idp, [], "", True)
    dati_scheda = scheda | {"bando_id": 1, "modello": "prova", "versione_prompt": "v2", "creato": QUANDO, "scheda_id": 31,
                            "data_pubblicazione": None, "sintesi": None}
    monkeypatch.setattr(api.db, "connetti", lambda *a, **k: _Conn())
    for modulo, nome, valore in ((api.dati, "leggi_gare", [g]), (api.dati, "leggi_schede_ultime", {idp: dati_scheda}),
                                 (api.dec, "storico", [Decisione("TED", idp, 1, "partecipo")]), (api.dati, "leggi_versioni", []),
                                 (api.dati, "leggi_dati_agenti", dati.DatiAgenti()), (api, "sintesi_precedenti", []),
                                 (api.ck, "leggi", {})):
        monkeypatch.setattr(modulo, nome, lambda *a, _v=valore, **k: _v)
    f, _ = api.fascicolo_completo(idp)
    assert "già pronte" in f["redazione"]["perche_no"] and len(f["redazione"]["bozze"]) == len(prodotti.TIPI)
    z = zipfile.ZipFile(io.BytesIO(api.api_fascicolo_zip_dati(chiedi(id=idp)).body))
    nomi = [n.split("/", 1)[-1] if "/" in n and not n.startswith("0") else n for n in z.namelist()]
    for t in prodotti.TIPI.values():
        [nome] = [n for n in z.namelist() if n.endswith(f"06_Prodotti/{t.file}_v1.docx")]
        assert BOZZA in leggi(z.read(nome))[0].sections[0].header.paragraphs[0].text
    assert any(n.endswith("LEGGIMI.txt") for n in nomi) and any(n.endswith("02_Scheda.pdf") for n in nomi)
