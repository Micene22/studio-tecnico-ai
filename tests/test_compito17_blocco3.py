"""Compito 17, blocco 3: archivio dello studio (second brain). Punto c: indice locale e caricamento.
Tutto con documenti di PROVA generati qui; l'embedding è finto (nessuna rete, nessun LM Studio)."""
import io
import re
import zipfile
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pytest
from fpdf import FPDF
from PIL import Image

from gare import gioco_api as api
from gare.raccoglitore.file_sicuri import FileRifiutato
from gare.studio import archivio as arc
from gare.studio.archivio import ArchivioStudio, EmbeddingNonDisponibile
from gare.studio.indice import Indice, apri, pezzi_di
from tests.test_compito17_p7m_v4 import firmato


# Data di creazione fissa: fpdf2 scrive l'ora al secondo, e due PDF uguali generati a cavallo di un secondo
# avrebbero hash diversi (il controllo dei doppioni falliva a caso nella suite completa).
DATA_FISSA = datetime(2026, 1, 1, tzinfo=timezone.utc)


def pdf(*pagine: str) -> bytes:
    d = FPDF()
    d.set_creation_date(DATA_FISSA)
    d.set_font("Helvetica", size=11)
    for testo in pagine:
        d.add_page()
        d.multi_cell(0, 6, testo, new_x="LMARGIN", new_y="NEXT")
        d.multi_cell(0, 6, "Documento di PROVA generato per i test dell'archivio dello studio.", new_x="LMARGIN", new_y="NEXT")
    return bytes(d.output())


def scansione() -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (300, 400), "white").save(b, "PNG")
    d = FPDF()
    d.set_creation_date(DATA_FISSA)
    d.add_page()
    d.image(io.BytesIO(b.getvalue()), x=10, y=10, w=150)
    return bytes(d.output())


def png() -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (40, 20), "navy").save(b, "PNG")
    return b.getvalue()


def docx(testo: str, macro: bool = False) -> bytes:
    b = io.BytesIO()
    tipo = "application/vnd.ms-word.document.macroEnabled.main+xml" if macro else \
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("[Content_Types].xml", f'<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
                   f'package/2006/content-types"><Override PartName="/word/document.xml" ContentType="{tipo}"/></Types>')
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/'
                   f'2006/main"><w:body><w:p><w:r><w:t>{testo}</w:t></w:r></w:p>'
                   '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Cella di PROVA</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
                   '</w:body></w:document>')
        if macro:
            z.writestr("word/vbaProject.bin", b"x")
    return b.getvalue()


class EmbedderFinto:
    """Vettori dalle parole (sacchetto di parole su 64 posizioni): parole uguali, vettori vicini."""
    modello = "embedding-finto"

    def __init__(self, spento=False):
        self.spento, self.chiamate = spento, 0

    def vettori(self, testi, domanda=False):
        self.chiamate += 1
        if self.spento:
            raise EmbeddingNonDisponibile("LM Studio non risponde per gli embedding (prova)")
        uscita = []
        for t in testi:
            v = np.zeros(64, dtype=np.float32)
            for p in t.lower().split():
                v[hash(p.strip(".,:;")) % 64] += 1
            uscita.append(v.tolist())
        return uscita


@pytest.fixture
def archivio(tmp_path):
    return ArchivioStudio(tmp_path / "studio", EmbedderFinto())


# ---------------------------------------------------------------- indice

def test_migrazioni_una_volta_sola(tmp_path):
    conn = apri(tmp_path / "i.db")
    conn.close()
    conn = apri(tmp_path / "i.db")                                  # riaperto: nessun errore, stessa versione
    assert conn.execute("PRAGMA user_version").fetchone()[0] >= 1


def test_pezzi_tagliati_a_fine_riga():
    testo = "\n".join(f"riga di PROVA numero {n}" for n in range(200))
    pezzi = pezzi_di(testo, 300)
    assert all(len(p) <= 300 for p in pezzi) and all(p.endswith(tuple("0123456789")) for p in pezzi)
    assert " ".join(pezzi).split() == testo.split()
    assert pezzi_di("   ") == [] and pezzi_di("x" * 50) == ["x" * 50]


def test_pagine_ricomposte_e_ricerca_per_parole(tmp_path):
    ind = Indice(apri(tmp_path / "i.db"))
    doc = ind.aggiungi(categoria="polizze", nome="polizza.pdf", percorso="polizze/polizza.pdf", h="h1", byte=10,
                       tipo="pdf", stato="indicizzato", pagine=["Massimale per sinistro 2.500.000,00", "Scadenza 31/12/2099"])
    assert ind.pagine(doc) == ["Massimale per sinistro 2.500.000,00", "Scadenza 31/12/2099"]
    [r] = ind.cerca("massimale sinistro")
    assert (r.nome, r.pagina, r.come) == ("polizza.pdf", 1, "parole") and "«Massimale»" in r.frase
    assert [x.pagina for x in ind.cerca("scadenza inesistente")] == [2]            # poi basta una parola
    assert ind.cerca("?!") == [] and ind.cerca('"; DROP TABLE pezzi; --') == []    # niente sintassi FTS dall'utente


# ---------------------------------------------------------------- caricamento

def test_pdf_indicizzato_con_vettori_e_ricerca(archivio, monkeypatch):
    from gare.studio import indice

    monkeypatch.setattr(indice, "SOGLIA_SIGNIFICATO", 0.0)          # la soglia vera è tarata su nomic, non sul finto
    e = archivio.carica("polizze", pdf("Polizza RC professionale di PROVA", "Massimale per sinistro euro 2.500.000"),
                        "Polizza.pdf")
    [s] = e.salvati
    assert s["stato"] == "indicizzato" and (archivio.radice / "polizze" / "Polizza.pdf").exists()
    assert archivio.indice.conteggi() == {"pezzi": 2, "con_vettore": 2}
    risultati, come = archivio.cerca("massimale sinistro")
    assert come == "parole e significato" and risultati[0].pagina == 2 and risultati[0].come == "entrambi"


def test_scansione_senza_testo_niente_estrazione(archivio):
    [s] = archivio.carica("durc", scansione(), "durc.pdf").salvati
    assert s["stato"] == "scansione" and "a mano" in s["nota"]
    assert archivio.indice.conteggi()["pezzi"] == 0


def test_docx_e_macro(archivio):
    [s] = archivio.carica("cv", docx("Curriculum di PROVA"), "cv.docx").salvati
    assert s["stato"] == "indicizzato" and archivio.indice.pagine(s["id"]) == ["Curriculum di PROVA\nCella di PROVA"]
    assert arc.testo_docx(docx("")) == ["Cella di PROVA"]
    with pytest.raises(FileRifiutato, match="macro"):
        archivio.carica("cv", docx("x", macro=True), "cv.docm")


def test_immagini_solo_in_firme_e_loghi(archivio):
    [s] = archivio.carica("firme_loghi", png(), "logo.png").salvati
    assert s["stato"] == "solo_file" and archivio.indice.documento(s["id"])["tipo"] == "png"
    with pytest.raises(FileRifiutato, match="non è un PDF"):
        archivio.carica("visura", png(), "visura.png")
    with pytest.raises(FileRifiutato, match="immagine PNG/JPG"):
        archivio.carica("firme_loghi", b"GIF89a finto", "x.gif")


def test_categoria_doppioni_vuoti_e_limiti(archivio, monkeypatch):
    with pytest.raises(FileRifiutato, match="categoria"):
        archivio.carica("segreti", pdf("x"), "x.pdf")
    with pytest.raises(FileRifiutato, match="vuoto"):
        archivio.carica("altro", b"", "x.pdf")
    archivio.carica("visura", pdf("Visura di PROVA"), "visura.pdf")
    e = archivio.carica("altro", pdf("Visura di PROVA"), "copia.pdf")
    assert e.salvati == [] and "già in archivio come visura.pdf" in e.gia_presenti[0]
    archivio.carica("visura", pdf("Altra visura di PROVA"), "visura.pdf")             # stesso nome, altro file
    assert sorted(p.name for p in (archivio.radice / "visura").iterdir()) == ["visura.pdf", "visura_2.pdf"]
    monkeypatch.setattr(arc, "LIMITE_FILE", 10)
    with pytest.raises(FileRifiutato, match="oltre il limite"):
        archivio.carica("altro", pdf("grande"), "grande.pdf")


def test_p7m_originale_e_estratto_e_zip(archivio):
    e = archivio.carica("durc", firmato(pdf("DURC di PROVA firmato")), "durc.pdf.p7m")
    originale, estratto = e.salvati
    assert originale["stato"] == "solo_file" and "originale firmato: firma non verificata" in originale["nota"]
    assert estratto["nome"] == "durc.pdf" and estratto["stato"] == "indicizzato" and "firma non verificata" in estratto["nota"]
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("a/certificato.pdf", pdf("Certificato di PROVA"))
        f.writestr("note.txt", "x")
    e = archivio.carica("certificati", z.getvalue(), "certificati.zip")
    assert [s["nome"] for s in e.salvati] == ["certificato.pdf"] and "note.txt" in e.scartati[0]


def test_lm_studio_spento_ricerca_per_parole_e_vettori_dopo(tmp_path):
    spento = EmbedderFinto(spento=True)
    a = ArchivioStudio(tmp_path / "studio", spento)
    e = a.carica("altro", pdf("Documento di PROVA sulle polizze"), "doc.pdf")
    assert "solo per parole" in e.avvisi[0] and a.indice.conteggi()["con_vettore"] == 0
    risultati, come = a.cerca("polizze")
    assert come == "parole" and risultati[0].nome == "doc.pdf"
    spento.spento = False
    assert a.indicizza_vettori() == 1 and a.indice.conteggi()["con_vettore"] == 1


def test_percorso_solo_dentro_l_archivio(archivio):
    [s] = archivio.carica("altro", pdf("x di PROVA"), "x.pdf").salvati
    assert archivio.percorso(s["id"]).name == "x.pdf"
    with archivio.indice.conn:
        archivio.indice.conn.execute("UPDATE documenti SET percorso = '../../fuori.pdf' WHERE id = ?", (s["id"],))
    with pytest.raises(FileRifiutato, match="percorso"):
        archivio.percorso(s["id"])
    with pytest.raises(FileRifiutato, match="non trovato"):
        archivio.percorso(999)


def test_in_demo_niente_embedding(tmp_path, monkeypatch):
    monkeypatch.setenv("MODALITA_DEMO", "1")
    finto = EmbedderFinto()
    a = ArchivioStudio(tmp_path / "studio", finto)
    a.carica("altro", pdf("Documento FITTIZIO"), "doc.pdf")
    a.cerca("documento")
    assert finto.chiamate == 0
    with pytest.raises(Exception, match="demo"):
        arc.Embedder().vettori(["x"])


# ---------------------------------------------------------------- API

@pytest.fixture
def radice(tmp_path, monkeypatch):
    monkeypatch.setattr(arc, "radice_predefinita", lambda: tmp_path / "studio")
    monkeypatch.setattr(arc, "Embedder", EmbedderFinto)
    return tmp_path / "studio"


def chiedi(metodo="GET", **parametri):
    return SimpleNamespace(method=metodo, query_params=parametri)


def test_api_carica_elenca_cerca_e_apre(radice):
    r = api.api_studio_dati(chiedi("POST", categoria="polizze", nome="Polizza.pdf"), pdf("Massimale di PROVA"))
    assert r["messaggio"] == "Polizza.pdf: 1 documento salvato"
    [d] = r["documenti"]
    assert d["categoria"] == "polizze" and d["stato"] == "indicizzato" and "testo" not in d
    assert next(c for c in r["categorie"] if c["chiave"] == "polizze")["documenti"] == 1
    trovati = api.api_studio_cerca_dati(chiedi(q="massimale"), None)
    assert trovati["risultati"][0]["documento_id"] == d["id"] and trovati["risultati"][0]["pagina"] == 1
    risposta = api.api_studio_file_dati(chiedi(id=str(d["id"])))
    assert risposta.media_type == "application/pdf" and risposta.headers["content-disposition"].startswith("inline")
    with pytest.raises(api.RichiestaNonValida) as e:
        api.api_studio_file_dati(chiedi(id="999"))
    assert e.value.stato == 404
    with pytest.raises(api.RichiestaNonValida, match="due caratteri"):
        api.api_studio_cerca_dati(chiedi(q=" x "), None)
    with pytest.raises(api.RichiestaNonValida, match="File rifiutato"):
        api.api_studio_dati(chiedi("POST", categoria="nessuna", nome="x.pdf"), pdf("x"))


def test_api_scansione_lo_dice(radice):
    r = api.api_studio_dati(chiedi("POST", categoria="durc", nome="durc.pdf"), scansione())
    assert "scansione senza testo" in r["messaggio"]


def test_api_caricamento_spento_in_demo(radice, monkeypatch):
    monkeypatch.setenv("MODALITA_DEMO", "1")
    with pytest.raises(api.RichiestaNonValida) as e:
        api.api_studio_dati(chiedi("POST", categoria="altro", nome="x.pdf"), pdf("x"))
    assert e.value.stato == 403
    assert api.api_studio_dati(chiedi(), {})["demo"] is True


def test_rotte_dell_archivio_protette():
    codice = (api.CARTELLA_PROGETTO / "gestionale.py").read_text(encoding="utf-8")
    for nome in ("api_studio", "api_studio_cerca", "api_studio_file"):
        assert re.search(rf"api\.{nome}[,)]", codice) and getattr(api, nome).__wrapped__ is getattr(api, nome + "_dati")
    assert "/demo/studio/" in (api.CARTELLA_PROGETTO / ".gitignore").read_text(encoding="utf-8")


def test_pdf_di_prova_con_data_fissa():
    """Il test dei doppioni falliva a caso: fpdf2 metteva l'ora di creazione. Ora i PDF di prova hanno una data fissa."""
    for b in (pdf("Visura di PROVA"), scansione()):
        assert re.findall(rb"CreationDate \(D:(\d+)", b) == [b"20260101000000"]
