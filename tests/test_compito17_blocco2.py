"""Compito 17, blocco 2: DOCX e XLSX conservati (macro rifiutate), fascicolo completo in uno ZIP con 00_Indice.pdf.
File finti, nessuna rete, nessun database vero."""
import hashlib
import io
import zipfile
from datetime import datetime
from pathlib import Path

import pypdf
import pytest

from gare import fascicolo_zip as fz
from gare.raccoglitore import caricamento as car
from gare.raccoglitore import raccolta as rac
from gare.raccoglitore.file_sicuri import Cartella, FileRifiutato, LimitiZip, tipo_file, ufficio, voci_zip
from gare.raccoglitore.portali import ESTENSIONI_DOC

PDF = b"%PDF-1.4\n% documento di PROVA\n"
QUANDO = datetime(2099, 1, 2, 10, 30)
TIPI_DOCX = (b'<?xml version="1.0"?><Types><Override PartName="/word/document.xml" ContentType="application/'
             b'vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
TIPI_DOCM = TIPI_DOCX.replace(b"officedocument.wordprocessingml.document.main", b"ms-word.document.macroEnabled.main")


def zip_con(voci, compressione=zipfile.ZIP_DEFLATED):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", compressione) as z:
        for nome, dati in voci:
            z.writestr(zipfile.ZipInfo(nome, (2099, 1, 1, 0, 0, 0)), dati, compressione)    # stessi byte ogni volta
    return b.getvalue()


def docx(testo="PROVA", altre=(), tipi=TIPI_DOCX):
    return zip_con([("[Content_Types].xml", tipi), ("word/document.xml", f"<w:document>{testo}</w:document>"),
                    *altre])


def xlsx(altre=()):
    return zip_con([("[Content_Types].xml", b"<Types/>"), ("xl/workbook.xml", b"<workbook/>"), *altre])


@pytest.fixture
def cartella(tmp_path):
    return Cartella("PROVA-2099", tmp_path)


# ---------------------------------------------------------------- DOCX e XLSX: dal contenuto, mai con macro

def test_office_riconosciuto_dal_contenuto():
    assert ufficio(docx()) == "docx" and ufficio(xlsx()) == "xlsx"
    assert tipo_file(docx()) == "docx" and tipo_file(PDF) == "pdf"
    assert tipo_file(zip_con([("a.pdf", PDF)])) == "zip"                         # uno ZIP qualunque si apre
    pptx = zip_con([("[Content_Types].xml", b"<Types/>"), ("ppt/presentation.xml", b"<p/>")])
    assert ufficio(pptx) is None                                                  # altri Office: ignorati
    assert ufficio(PDF) is None


@pytest.mark.parametrize("dati, parola", [
    (docx(altre=[("word/vbaProject.bin", b"\x00VBA")]), "Word con macro"),
    (docx(tipi=TIPI_DOCM), "Word con macro"),                                     # .docm rinominato .docx
    (xlsx([("xl/vbaProject.bin", b"\x00VBA")]), "Excel con macro"),
    (xlsx([("xl/macrosheets/sheet1.xml", b"<xm/>")]), "Excel con macro"),        # macro di Excel 4
    (docx(altre=[("word/activeX/activeX1.xml", b"<ax/>")]), "Word con macro"),
    (docx(altre=[("../fuori.xml", b"x")]), "fuori cartella"),                     # stessi controlli degli ZIP
    (docx(altre=[("word/media/grande.bin", b"0" * 3_000_000)]), "bomba"),
])
def test_office_rifiutati(dati, parola):
    with pytest.raises(FileRifiutato, match=parola):
        tipo_file(dati)


def test_caricamento_a_mano_tiene_docx_e_xlsx(cartella):
    assert car.salva_file(cartella, docx(), "Modello A - Domanda.docx") == ["Modello A - Domanda.docx"]
    assert car.salva_file(cartella, xlsx(), "offerta.pdf") == ["offerta.pdf.xlsx"]           # conta il contenuto
    with pytest.raises(FileRifiutato, match="macro"):
        car.salva_file(cartella, docx(tipi=TIPI_DOCM), "modello.docx")
    scarti = []
    nomi = car.salva_file(cartella, zip_con([("Disciplinare.pdf", PDF + b"d"), ("Modello B.docx", docx("B")),
                                             ("Macro.docm", docx("M", tipi=TIPI_DOCM)), ("vecchio.doc", b"\xd0\xcf\x11\xe0")]),
                          "documenti.zip", scarti=scarti)
    assert nomi == ["Disciplinare.pdf", "Modello B.docx"]
    assert scarti and "Macro.docm" in scarti[0] and "macro" in scarti[0]
    assert car.salva_file(cartella, docx(), "copia.docx") == ["Modello A - Domanda.docx"]     # stesso hash: niente doppioni

    file = car.file_della_cartella(cartella)
    assert {f["nome"]: f["tipo"] for f in file} == {"Disciplinare.pdf": "pdf", "Modello A - Domanda.docx": "docx",
                                                     "Modello B.docx": "docx", "offerta.pdf.xlsx": "xlsx"}
    # il disciplinare si cerca solo tra i PDF; DOCX e XLSX restano «altro» e non vanno in scheda
    assert car.riconosci(file, prima_pagina=lambda f: "") == ("Disciplinare.pdf", "riconosciuto dal nome")
    with pytest.raises(FileRifiutato, match="tra i PDF"):
        car.riconosci(file, scelto="Modello B.docx")
    esito = car.esito_caricamento("PROVA-2099", file, None, None, prima_pagina=lambda f: "")
    assert {f["nome"]: f["ruolo"] for f in esito.file}["Modello A - Domanda.docx"] == "altro"


def test_raccoglitore_salva_docx_e_annota_le_macro(cartella):
    esito = rac.EsitoRaccolta("PROVA-2099", "prova", "https://esempio.invalid")
    rac._salva(esito, cartella, docx(), "Capitolato tecnico.docx", "https://esempio.invalid/c.docx", LimitiZip())
    rac._salva(esito, cartella, docx(tipi=TIPI_DOCM), "Disciplinare.docm", "https://esempio.invalid/d.docm", LimitiZip())
    rac._salva(esito, cartella, zip_con([("dentro/Macro.xlsm", xlsx([("xl/vbaProject.bin", b"v")]))]), "tutto.zip",
               "https://esempio.invalid/t.zip", LimitiZip())
    assert [f["nome"] for f in esito.file] == ["Capitolato tecnico.docx"]
    assert any("Disciplinare.docm" in a and "macro" in a for a in esito.avvisi)
    assert any("tutto.zip" in a and "Macro.xlsm" in a for a in esito.avvisi)
    assert ESTENSIONI_DOC.search("/allegati/Modello_A.docx") and ESTENSIONI_DOC.search("/x/tabella.XLSX")
    assert not ESTENSIONI_DOC.search("/x/modello.docm")


def test_voci_zip_office_dentro_zip_e_profondita():
    voci = list(voci_zip(zip_con([("a/Modello.docx", docx()), ("b.pdf", PDF)])))
    assert [n for n, *_ in voci] == ["a/Modello.docx", "b.pdf"]
    annidato = zip_con([("interno.zip", zip_con([("x.pdf", PDF)])), ("Modello.docx", docx())])
    assert [n for n, *_ in voci_zip(annidato)] == ["interno.zip/x.pdf", "Modello.docx"]


# ---------------------------------------------------------------- ZIP del fascicolo

def fascicolo(con_scheda=True):
    f = {"id_fonte": "PROVA-2099", "titolo": "Gara di PROVA con l'€ e le «virgolette»", "stazione": "Stazione di PROVA",
         "scadenza": "20/01/2099 (18 giorni)",
         "scheda": None, "requisiti": None,
         "storico": [{"etichetta": "Partecipo", "chi": "Titolare", "nota": "nota di PROVA", "quando": "2099-01-01T09:00:00+00:00"}]}
    if con_scheda:
        f["scheda"] = {"info": "modello di PROVA", "ridotta": False, "righe": ["Base di gara: 1,00 € (PROVA)"],
                       "evidenza": [], "altri": ["voce da verificare (PROVA)"]}
        f["requisiti"] = {"lotti": [{"lotto": None, "testo": "Posso partecipare (PROVA)", "condizioni": [],
                                     "requisiti": [{"stato": "soddisfatto", "requisito": "Fatturato", "dettaglio": "1 su 2",
                                                    "mandante": "", "note": "nota singola"}]}]}
    return f


SCHEDA = {"scheda": {"cup": {"valore": "CUP-PROVA", "fonte": {"documento": "A", "pagina": 1, "citazione": "CUP PROVA"}},
                     "scadenze": {"sopralluogo_relativo": {"giorni_prima_offerta": None, "fonte": None},
                                  "offerta": {"valore": "2099-01-20 12:00", "fonte": None}},
                     "documenti_richiesti": [{"testo": "DGUE di PROVA", "fonte": {"documento": "A", "pagina": 3}}],
                     "garanzie": {"provvisoria": {"valore": None, "fonte": None}}}}
CHECKLIST = {"riassunto": {"totale": 1, "fatte": 1, "precedenti": 1},
             "voci": [{"chiave": "scadenza:offerta", "testo": "Presentare l'offerta", "tipo": "scadenza",
                       "scadenza": "2099-01-20", "ora": "12:00", "origine": "scheda, doc. A p. 3", "avviso_data": "",
                       "fatto": True, "nota": "fatto (PROVA)", "chi": "Titolare"},
                      {"chiave": "doc:000000000001", "testo": "Preparare: vecchio (PROVA)", "tipo": "precedente",
                       "scadenza": None, "fatto": True, "nota": "", "chi": "Titolare"}]}


def leggi_testo_pdf(dati: bytes) -> str:
    return "\n".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(dati)).pages)


def test_righe_della_scheda_con_fonte_e_senza_campi_vuoti():
    righe = list(fz.righe_scheda(SCHEDA["scheda"]))
    testi = [t for _, t, _ in righe]
    assert (0, "Cup: CUP-PROVA", "doc. A p. 1 «CUP PROVA»") in righe
    assert "Offerta: 2099-01-20 12:00" in testi and not any("Sopralluogo" in t for t in testi)
    assert any("Testo: DGUE di PROVA" in t for t in testi) and not any("Provvisoria" in t for t in testi)


def test_zip_completo_con_indice_e_impronte(tmp_path):
    documenti = tmp_path / "doc"
    documenti.mkdir()
    (documenti / "Disciplinare.pdf").write_bytes(PDF)
    (documenti / "Modello A.docx").write_bytes(docx())
    (documenti / "leggimi.txt").write_bytes(b"non si include")                     # solo PDF, DOCX, XLSX
    prodotti = tmp_path / "prod"
    prodotti.mkdir()
    (prodotti / "Bozza.pdf").write_bytes(PDF + b"bozza")
    docs = sorted(p for p in documenti.iterdir() if p.suffix != ".txt")
    voci = fz.voci_fascicolo(fascicolo(), SCHEDA, CHECKLIST, docs, [prodotti / "Bozza.pdf"], QUANDO, demo=False)
    z = zipfile.ZipFile(io.BytesIO(fz.zip_fascicolo(voci, QUANDO)))
    assert z.namelist() == ["00_Indice.pdf", "01_Documenti_di_gara/Disciplinare.pdf", "01_Documenti_di_gara/Modello A.docx",
                            "02_Scheda.pdf", "03_Requisiti.pdf", "04_Decisioni.pdf", "05_Checklist.pdf",
                            "06_Prodotti/Bozza.pdf"]
    assert z.read("01_Documenti_di_gara/Modello A.docx") == docx()
    indice = leggi_testo_pdf(z.read("00_Indice.pdf")).replace("\n", " ")
    for nome in z.namelist()[1:]:
        assert nome in indice and hashlib.sha256(z.read(nome)).hexdigest() in indice
    assert "DEMO" not in indice and "Non incluso" not in indice
    checklist = leggi_testo_pdf(z.read("05_Checklist.pdf"))
    assert "[x] Presentare l'offerta" in checklist and "20/01/2099 ore 12:00" in checklist
    assert "Dalla scheda precedente" in checklist and "fatto (PROVA)" in checklist
    assert "dati dello studio" in leggi_testo_pdf(z.read("03_Requisiti.pdf"))
    assert "Partecipo" in leggi_testo_pdf(z.read("04_Decisioni.pdf"))


def test_zip_della_demo_ha_il_leggimi_e_dice_cosa_manca():
    voci = fz.voci_fascicolo(fascicolo(con_scheda=False), None, {"voci": []}, [], [], QUANDO, demo=True)
    z = zipfile.ZipFile(io.BytesIO(fz.zip_fascicolo(voci, QUANDO)))
    assert z.namelist() == ["00_Indice.pdf", "04_Decisioni.pdf", "LEGGIMI.txt"]
    assert "dati di demo" in z.read("LEGGIMI.txt").decode()
    indice = leggi_testo_pdf(z.read("00_Indice.pdf"))
    assert "DATI DI DEMO" in indice and "Scheda: non ancora fatta" in indice and "nessuna copia per questa gara della demo" in indice


def test_nomi_doppi_e_cartelle_della_gara(tmp_path):
    uno, due = tmp_path / "uno", tmp_path / "due"
    for d in (uno, due):
        d.mkdir()
        (d / "Modello.pdf").write_bytes(PDF + d.name.encode())
    voci = fz.voci_fascicolo(fascicolo(False), None, None, [uno / "Modello.pdf", due / "Modello.pdf"], [], QUANDO, False)
    nomi = [v.percorso for v in voci]
    assert nomi[1:3] == ["01_Documenti_di_gara/Modello.pdf", "01_Documenti_di_gara/Modello_2.pdf"]
    assert "Modello_2.pdf" in leggi_testo_pdf(voci[0].dati)                               # l'indice ha i nomi definitivi
    # file_della_gara: solo i file della cartella della gara, niente sottocartelle né tipi estranei
    c = Cartella("PROVA-2099", tmp_path / "documenti")
    c.percorso.mkdir(parents=True)
    (c.percorso / "a.pdf").write_bytes(PDF)
    (c.percorso / "b.exe").write_bytes(b"MZ")
    (c.percorso / "sotto").mkdir()
    documenti, prodotti = fz.file_della_gara("PROVA-2099", tmp_path / "documenti", tmp_path / "prodotti")
    assert [p.name for p in documenti] == ["a.pdf"] and prodotti == []
    assert fz.nome_zip("PROVA-2099") == "Fascicolo_PROVA-2099.zip"


def test_pdf_senza_caratteri_ttf(monkeypatch):
    """Senza DejaVu né Arial si usa Helvetica: i caratteri fuori dal latin-1 si sostituiscono, niente errori."""
    monkeypatch.setattr(fz, "_FONT_TTF", [(Path("Z:/non/esiste.ttf"), Path("Z:/non/esiste.ttf"))])
    p = fz.Pdf("Prova", "PROVA")
    assert not p.unicode
    p.paragrafo("€ 1,00 — «PROVA» → ok ☑")
    assert "EUR 1,00 - «PROVA» -> ok [x]" in leggi_testo_pdf(p.pdf())


def test_carica_demo_copia_i_documenti_delle_gare_demo(tmp_path):
    from gare.carica_demo import copia_documenti

    origine, dest = tmp_path / "documenti", tmp_path / "demo"
    for id_fonte, nomi in (("111-2099", ["Disciplinare.pdf", "Modello.docx", "nota.txt"]), ("999-2099", ["altra.pdf"])):
        (origine / id_fonte).mkdir(parents=True)
        for n in nomi:
            (origine / id_fonte / n).write_bytes(PDF + n.encode())
    dati = {"tabelle": {"bandi": [{"id_fonte": "111-2099"}, {"id_fonte": "222-2099"}]}}       # 999: non è della demo
    assert copia_documenti(dati, origine, dest) == {"111-2099": 2}
    assert sorted(p.name for p in (dest / "111-2099").iterdir()) == ["Disciplinare.pdf", "Modello.docx"]
    assert not (dest / "999-2099").exists() and (origine / "111-2099" / "Disciplinare.pdf").exists()   # solo copia
    assert copia_documenti(dati, origine, dest) == {"111-2099": 0}                                     # già presenti
