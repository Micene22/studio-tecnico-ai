"""Compito 16, blocco 4: documenti caricati a mano (D2), cartella da associare (D3), nomi interi dei requisiti.
File finti, nessuna rete, nessun database vero."""
import asyncio
import io
import zipfile
from datetime import date
from types import SimpleNamespace

import pytest

from gare import gioco_api as api
from gare.raccoglitore import archivio as arc
from gare.raccoglitore import caricamento as car
from gare.raccoglitore.file_sicuri import Cartella, FileRifiutato

PDF = b"%PDF-1.4\n% documento di PROVA\n"


def pdf(testo="x"):
    return PDF + testo.encode()


def zip_con(voci):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nome, dati in voci:
            z.writestr(nome, dati)
    return b.getvalue()


@pytest.fixture
def cartella(tmp_path):
    return Cartella("PROVA-2026", tmp_path)


# ---------------------------------------------------------------- D2: stessi controlli del Raccoglitore

def test_pdf_e_zip_salvati_solo_i_pdf(cartella):
    assert car.salva_file(cartella, pdf("a"), "Disciplinare di gara.pdf") == ["Disciplinare di gara.pdf"]
    nomi = car.salva_file(cartella, zip_con([("capitolato.pdf", pdf("b")), ("leggimi.txt", b"testo"),
                                             ("modello.docx", zip_con([("word/document.xml", b"<w/>")]))]), "documenti.zip")
    assert nomi == ["capitolato.pdf"]
    assert sorted(p.name for p in cartella.percorso.iterdir()) == ["Disciplinare di gara.pdf", "capitolato.pdf"]
    assert car.salva_file(cartella, pdf("a"), "copia.pdf") == ["Disciplinare di gara.pdf"]       # stesso hash: niente doppioni


@pytest.mark.parametrize("dati, nome, parola", [
    (b"MZ\x90\x00 eseguibile", "disciplinare.pdf", "non è un PDF"),            # il nome non basta
    (b"<html>login</html>", "documento.pdf", "non è un PDF"),
    (zip_con([("leggimi.txt", b"x")]), "vuoto.zip", "senza PDF"),
    (zip_con([("../fuori.pdf", PDF)]), "cattivo.zip", "fuori cartella"),
])
def test_file_rifiutati(cartella, dati, nome, parola):
    with pytest.raises(FileRifiutato, match=parola):
        car.salva_file(cartella, dati, nome)
    assert not cartella.percorso.exists() or not any(cartella.percorso.iterdir())


def test_limiti_a_file_e_a_gara(cartella, monkeypatch):
    monkeypatch.setattr(car, "LIMITE_FILE", 100)
    with pytest.raises(FileRifiutato, match="a file"):
        car.salva_file(cartella, pdf("x" * 200), "grande.pdf")
    monkeypatch.setattr(car, "LIMITE_FILE", 10_000)
    monkeypatch.setattr(car, "LIMITE_GARA", 150)
    car.salva_file(cartella, pdf("a" * 60), "uno.pdf")
    with pytest.raises(FileRifiutato, match="supererebbe"):
        car.salva_file(cartella, pdf("b" * 100), "due.pdf")


def test_nome_del_file_ripulito(cartella):
    [nome] = car.salva_file(cartella, pdf(), "..\\..\\Windows\\system32\\CON.pdf")
    assert nome == "_CON.pdf" and (cartella.percorso / nome).exists()


# ---------------------------------------------------------------- D2: disciplinare riconosciuto o scelto, poi coda

def test_disciplinare_dal_nome_va_in_coda(cartella):
    car.salva_file(cartella, pdf("a"), "Disciplinare.pdf")
    car.salva_file(cartella, pdf("b"), "Capitolato speciale.pdf")
    e = car.esito_caricamento("PROVA-2026", car.file_della_cartella(cartella), None, {"link": "https://esempio.invalid"},
                              prima_pagina=lambda f: "")
    assert e.stato == "scaricati" and e.disciplinare == "Disciplinare.pdf" and e.link == "https://esempio.invalid"
    assert {f["nome"]: f["ruolo"] for f in e.file} == {"Disciplinare.pdf": "disciplinare", "Capitolato speciale.pdf": "capitolato"}
    assert e.piattaforma == "Caricamento a mano"


def test_senza_disciplinare_riconosciuto_lo_sceglie_la_persona(cartella):
    car.salva_file(cartella, pdf("a"), "documento1.pdf")
    car.salva_file(cartella, pdf("b"), "documento2.pdf")
    file = car.file_della_cartella(cartella)
    e = car.esito_caricamento("PROVA-2026", file, None, None, prima_pagina=lambda f: "")
    assert e.stato == "da_controllare" and "sceglilo" in e.motivo
    e = car.esito_caricamento("PROVA-2026", car.file_della_cartella(cartella), "documento2.pdf", None, prima_pagina=lambda f: "")
    assert e.stato == "scaricati" and e.disciplinare == "documento2.pdf" and "scelto a mano" in e.motivo
    with pytest.raises(FileRifiutato):
        car.esito_caricamento("PROVA-2026", car.file_della_cartella(cartella), "../altro.pdf", None)


@pytest.mark.parametrize("riservato", [False, True])
def test_riservato_arriva_ai_documenti_in_coda(tmp_path, riservato):
    letti = []

    class Archivio:
        def salva_documento(self, bando_id, d):
            return 1

        def accoda(self, bando_id, ids, motivo):
            return 9

    def leggi_pdf(percorso, lettera, riservato=False):
        letti.append(riservato)
        return SimpleNamespace()

    file = [{"nome": "d.pdf", "ruolo": "disciplinare", "percorso": tmp_path / "d.pdf"}]
    assert arc._accoda_documenti(Archivio(), 1, file, leggi_pdf, riservato) == (None if riservato else 9)
    assert letti == [riservato]                          # salvati comunque, segnati riservati


def test_riservato_mai_scheda_automatica():
    """Il riservato va sempre in locale e la scheda in locale non si fa: niente coda, e il fascicolo lo dice."""
    from gare.router_llm import Compito, Dove, scegli
    assert all(scegli(c, p, riservato=True) == Dove.LOCALE for c in Compito for p in ("base", "standard", "dati_in_casa"))
    js = (api.CARTELLA_PROGETTO / "vetrina" / "gioco.js").read_text(encoding="utf-8")
    assert js.index("nessuna scheda automatica") < js.index("Riconosci e metti in coda")


# ---------------------------------------------------------------- D3: proposta della gara, associazione solo col clic

GARE = [SimpleNamespace(id_procedura="p1", id_fonte="795324-2026", titolo="Caserma Villani: progettazione sismica (PROVA)"),
        SimpleNamespace(id_procedura="p2", id_fonte="771601-2026", titolo="Accordo quadro servizi di architettura e ingegneria"),
        SimpleNamespace(id_procedura="p3", id_fonte="826901-2026", titolo="Servizi di ingegneria e architettura")]


@pytest.mark.parametrize("nome, testo, attesa, perche", [
    ("795324-2026_disciplinare.pdf", "", "p1", "nel nome"),
    ("disciplinare.pdf", "Avviso TED n. 771601-2026 del ...", "p2", "nella prima pagina"),
    ("documento.pdf", "CIG B12345ABCD", "p3", "CIG"),
    ("documento.pdf", "Disciplinare: progettazione sismica della caserma Villani", "p1", "titolo"),
])
def test_proposta_della_gara(nome, testo, attesa, perche):
    p = car.proponi(nome, testo, GARE, {"p3": {"B12345ABCD"}})
    assert p.id_procedura == attesa and perche in p.perche


@pytest.mark.parametrize("nome, testo", [("documento.pdf", ""), ("servizi.pdf", "servizi"),
                                         ("accordo.pdf", "accordo quadro servizi di architettura e ingegneria"),  # due gare al 100%
                                         ("999999-2026.pdf", "")])
def test_nessuna_proposta_se_incerta(nome, testo):
    assert car.proponi(nome, testo, GARE, {}) is None


def test_zip_non_compresso_con_un_pdf_e_uno_zip():
    from gare.raccoglitore.file_sicuri import tipo_dal_contenuto
    assert tipo_dal_contenuto(zip_con([("a.pdf", PDF)])) == "zip" and tipo_dal_contenuto(PDF) == "pdf"


def test_cig_dalle_schede():
    schede = {"p1": {"scheda": {"lotti": [{"cig": {"valore": "b12345abcd"}}, {"cig": {"valore": None}}]}}, "p2": {"scheda": None}}
    assert car.cig_delle_schede(schede) == {"p1": {"B12345ABCD"}, "p2": set()}


def test_elenco_da_associare_e_spostamento(tmp_path):
    (tmp_path / "795324-2026_disciplinare.pdf").write_bytes(pdf())
    (tmp_path / "foto.jpg").write_bytes(b"\xff\xd8\xff")
    (tmp_path / "sotto").mkdir()
    voci = {v["nome"]: v for v in car.elenco_da_associare(GARE, {}, tmp_path)}
    assert set(voci) == {"795324-2026_disciplinare.pdf", "foto.jpg"}
    assert voci["795324-2026_disciplinare.pdf"]["proposta"]["id_fonte"] == "795324-2026"
    assert voci["foto.jpg"]["proposta"] is None and "non è un PDF" in voci["foto.jpg"]["avviso"]
    with pytest.raises(FileRifiutato):
        car.file_da_associare("../gare/gioco_api.py", tmp_path)
    with pytest.raises(FileRifiutato):
        car.file_da_associare("sotto", tmp_path)
    p = car.file_da_associare("795324-2026_disciplinare.pdf", tmp_path)
    dest = car.sposta_in_associati(p, "795324-2026")
    assert not p.exists() and dest.exists() and dest.parent.name == "associati"        # spostato, mai cancellato


# ---------------------------------------------------------------- API: protette, spente in demo, file a pezzi

POST = SimpleNamespace(method="POST", query_params={"id": "X", "nome": "a.pdf"})


@pytest.mark.parametrize("funzione", [api.api_documenti_dati, api.api_documenti_fine_dati, api.api_da_associare_dati])
def test_spente_in_demo(monkeypatch, funzione):
    monkeypatch.setenv("MODALITA_DEMO", "1")
    with pytest.raises(api.RichiestaNonValida) as e:
        funzione(POST, {"id_procedura": "X", "conferma": True})
    assert e.value.stato == 403


@pytest.mark.parametrize("funzione", [api.api_documenti_fine_dati, api.api_da_associare_dati])
def test_associare_e_mettere_in_coda_vogliono_la_conferma(monkeypatch, funzione):
    monkeypatch.setattr(api.db, "connetti", lambda: pytest.fail("non doveva aprire il database"))
    with pytest.raises(api.RichiestaNonValida, match="conferma"):
        funzione(POST, {"id_procedura": "X", "nome": "a.pdf"})


class RichiestaFinta:
    def __init__(self, pezzi, lunghezza=None):
        self.pezzi = pezzi
        self.headers = {} if lunghezza is None else {"content-length": str(lunghezza)}

    async def stream(self):
        for p in self.pezzi:
            yield p


def test_file_letto_a_pezzi_con_il_massimo():
    assert asyncio.run(api._corpo_file(RichiestaFinta([b"ab", b"cd"]), 10)) == b"abcd"
    assert asyncio.run(api._corpo_file(RichiestaFinta([b"x" * 6, b"x" * 6]), 10)) is None       # senza content-length
    assert asyncio.run(api._corpo_file(RichiestaFinta([b"x"], lunghezza=11), 10)) is None


def test_rotte_protette_e_limite_di_60_mb():
    codice = (api.CARTELLA_PROGETTO / "gestionale.py").read_text(encoding="utf-8")
    for nome in ("api_documenti", "api_documenti_fine", "api_da_associare"):
        assert f"api.{nome}," in codice and getattr(api, nome).__wrapped__ is getattr(api, nome + "_dati")
    assert car.LIMITE_FILE == 60 * 2**20 and car.LIMITE_GARA == 250 * 2**20
    assert "api_documenti = protetta(api_documenti_dati, corpo_file=60 * 2**20)" in (
        api.CARTELLA_PROGETTO / "gare" / "gioco_api.py").read_text(encoding="utf-8")


def test_documenti_della_gara(tmp_path):
    g = SimpleNamespace(id_fonte="PROVA-2026", id=1)
    c = Cartella("PROVA-2026", tmp_path)
    car.salva_file(c, pdf("a"), "Disciplinare.pdf")
    d = api.documenti_gara(g, {"file": []}, radice=tmp_path)
    assert d["proposto"] == "Disciplinare.pdf" and d["file"][0]["origine"] == "caricato a mano"
    assert d["limite_file_mb"] == 60 and d["limite_gara_mb"] == 250
