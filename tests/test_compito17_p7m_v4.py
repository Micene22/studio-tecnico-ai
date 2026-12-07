"""Compito 17, passo dopo il blocco 2: .p7m (busta CMS firmata) e prompt della scheda v4 (PassOE, contributo ANAC,
firma digitale). Buste generate qui, con una chiave e un certificato di PROVA: nessuna rete, nessun database vero."""
import base64
import datetime as dt
import io
import zipfile

import pytest
from asn1crypto import cms
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID

from gare import checklist as ck
from gare import scheda
from gare.raccoglitore import caricamento as car
from gare.raccoglitore import raccolta as rac
from gare.raccoglitore.file_sicuri import (Cartella, FileRifiutato, LimitiZip, espandi, estrai_p7m, tipo_dal_contenuto,
                                           voci_zip)
from gare.raccoglitore.portali import ESTENSIONI_DOC
from gare.scheda_gara import SchedaGara, schema_json

PDF = b"%PDF-1.4\n% disciplinare di PROVA firmato\n"


def _certificato():
    chiave = ec.generate_private_key(ec.SECP256R1())
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Firmatario di PROVA")])
    cert = (x509.CertificateBuilder().subject_name(nome).issuer_name(nome).public_key(chiave.public_key())
            .serial_number(1).not_valid_before(dt.datetime(2099, 1, 1)).not_valid_after(dt.datetime(2099, 12, 31))
            .sign(chiave, hashes.SHA256()))
    return cert, chiave


CERT, CHIAVE = _certificato()


def firmato(dati: bytes, staccata: bool = False) -> bytes:
    """Una busta .p7m vera (CAdES semplice), come quelle delle stazioni appaltanti."""
    opzioni = [pkcs7.PKCS7Options.Binary] + ([pkcs7.PKCS7Options.DetachedSignature] if staccata else [])
    return (pkcs7.PKCS7SignatureBuilder().set_data(dati).add_signer(CERT, CHIAVE, hashes.SHA256())
            .sign(serialization.Encoding.DER, opzioni))


def zip_con(voci):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nome, dati in voci:
            z.writestr(zipfile.ZipInfo(nome, (2099, 1, 1, 0, 0, 0)), dati)
    return b.getvalue()


@pytest.fixture
def cartella(tmp_path):
    return Cartella("PROVA-2099", tmp_path)


# ---------------------------------------------------------------- .p7m

def test_busta_riconosciuta_ed_estratta():
    busta = firmato(PDF)
    assert PDF[:5] in busta[:1024]                                  # dentro c'è «%PDF-»: prima si guarda la busta
    assert tipo_dal_contenuto(busta) == "p7m" and estrai_p7m(busta) == PDF
    b64 = base64.encodebytes(busta)                                 # alcuni enti la mandano in base64
    assert tipo_dal_contenuto(b64) == "p7m" and estrai_p7m(b64) == PDF
    pem = b"-----BEGIN PKCS7-----\n" + b64 + b"-----END PKCS7-----\n"
    assert estrai_p7m(pem) == PDF
    assert tipo_dal_contenuto(PDF) == "pdf"


@pytest.mark.parametrize("dati, parola", [
    (firmato(PDF, staccata=True), "firma staccata"),
    (b"\x30\x82\x00\x10" + bytes.fromhex("06092a864886f70d010702") + b"rotta", "illeggibile"),
    (cms.ContentInfo({"content_type": "data", "content": b"x"}).dump(), "non è una busta"),
])
def test_buste_non_valide(dati, parola):
    with pytest.raises(FileRifiutato, match=parola):
        estrai_p7m(dati)


def test_espandi_salva_originale_ed_estratto_con_la_nota():
    pezzi = espandi(firmato(PDF), "Disciplinare.pdf.p7m")
    assert [(n, nota) for n, _, nota in pezzi] == [
        ("Disciplinare.pdf.p7m", "originale firmato: firma non verificata"),
        ("Disciplinare.pdf", "estratto da Disciplinare.pdf.p7m: firma non verificata")]
    doppia = espandi(firmato(firmato(PDF)), "Modello.pdf.p7m.p7m")       # busta dentro busta
    assert [n for n, *_ in doppia] == ["Modello.pdf.p7m.p7m", "Modello.pdf"] and doppia[1][1] == PDF
    archivio = espandi(firmato(zip_con([("a.pdf", PDF), ("b.txt", b"x")])), "Allegati.zip.p7m", scarti=(s := []))
    assert [n for n, *_ in archivio] == ["Allegati.zip.p7m", "Allegati.zip/a.pdf"] and "b.txt" in s[0]
    assert "firma non verificata" in archivio[1][2]
    with pytest.raises(FileRifiutato, match="troppe buste"):
        espandi(firmato(firmato(firmato(firmato(PDF)))), "x.p7m")


def test_caricamento_a_mano_e_disciplinare_estratto(cartella):
    nomi = car.salva_file(cartella, firmato(PDF), "Disciplinare di gara.pdf.p7m")
    assert nomi == ["Disciplinare di gara.pdf.p7m", "Disciplinare di gara.pdf"]
    file = {f["nome"]: f for f in car.file_della_cartella(cartella)}
    assert file["Disciplinare di gara.pdf.p7m"]["firma"] == "originale firmato: firma non verificata"
    assert file["Disciplinare di gara.pdf"]["firma"] == "estratto da Disciplinare di gara.pdf.p7m: firma non verificata"
    # il PDF estratto va in scheda come gli altri: è lui il disciplinare, non la busta
    assert car.riconosci(list(file.values()), prima_pagina=lambda f: "") == ("Disciplinare di gara.pdf", "riconosciuto dal nome")
    with pytest.raises(FileRifiutato, match="firma staccata"):
        car.salva_file(cartella, firmato(PDF, staccata=True), "staccata.pdf.p7m")


def test_raccoglitore_p7m_link_e_avvisi_delle_voci_scartate(cartella):
    assert ESTENSIONI_DOC.search("/doc/Disciplinare.pdf.p7m") and ESTENSIONI_DOC.search("/doc/x.P7M?scarica=1")
    esito = rac.EsitoRaccolta("PROVA-2099", "prova", "https://esempio.invalid")
    rac._salva(esito, cartella, firmato(PDF), "Disciplinare.pdf.p7m", "https://esempio.invalid/d.p7m", LimitiZip())
    rac._salva(esito, cartella, zip_con([("Capitolato.pdf.p7m", firmato(PDF + b"c")), ("vecchio.doc", b"\xd0\xcf\x11\xe0"),
                                         ("staccata.p7m", firmato(PDF, staccata=True))]),
               "tutto.zip", "https://esempio.invalid/t.zip", LimitiZip())
    nomi = [f["nome"] for f in esito.file]
    assert nomi == ["Disciplinare.pdf.p7m", "Disciplinare.pdf", "Capitolato.pdf.p7m", "Capitolato.pdf"]
    assert "firma non verificata" in esito.file[1]["origine"]
    assert any("vecchio.doc" in a and "ignorato" in a for a in esito.avvisi)
    assert any("staccata.p7m" in a and "firma staccata" in a for a in esito.avvisi)
    assert [n for n, *_ in voci_zip(zip_con([("x.pdf.p7m", firmato(PDF))]))] == ["x.pdf.p7m", "x.pdf"]


# ---------------------------------------------------------------- scheda v4: adempimenti

FONTE = {"documento": "A", "pagina": 7, "citazione": "frase di PROVA"}


def test_prompt_v4_attivo_e_schede_vecchie_valide():
    assert scheda.VERSIONE_PROMPT == "scheda_v4" and "scheda_v3" in scheda.VERSIONI_CON_LOTTI
    testo = scheda.carica_prompt()
    assert "ADEMPIMENTI" in testo and "PassOE" in testo and "contributo all'ANAC" in testo and "firmati" in testo
    s = schema_json()
    voce = s["properties"]["adempimenti"]["items"]
    assert "adempimenti" in s["required"] and voce["properties"]["tipo"]["enum"] == ["passoe", "contributo_anac", "firma_digitale"]
    assert "importo" not in voce["properties"]          # col campo «importo» il modello di ripiego rifiutava lo schema
    assert "anyOf" not in str(s["properties"]["adempimenti"])[:40]
    assert "adempimenti" not in SchedaGara.model_json_schema().get("required", [])   # le v2 e v3 si leggono ancora
    assert SchedaGara.model_fields["adempimenti"].default_factory() == []


def _scheda(adempimenti, documenti=()):
    return {"scheda": {"scadenze": {"offerta": {"valore": "2099-01-20 12:00", "fonte": FONTE}},
                       "documenti_richiesti": [{"testo": t, "fonte": FONTE} for t in documenti],
                       **({"adempimenti": adempimenti} if adempimenti is not None else {})}}


class GaraFinta:
    id_procedura, id_fonte, scadenza, rettifiche = "p1", "PROVA-2099", None, []


def ad(tipo, testo):
    return {"tipo": tipo, "testo": testo, "fonte": FONTE}


@pytest.mark.parametrize("adempimenti, attese", [
    ([ad("passoe", "PassOE"), ad("contributo_anac", "contributo di 35 euro (PROVA)"),
      ad("firma_digitale", "firma digitale del legale rappresentante")],
     ["Generare il PassOE (FVOE)", "Pagare il contributo ANAC: contributo di 35 euro (PROVA)",
      "Firmare i documenti: firma digitale del legale rappresentante"]),
    ([], []),
    ([ad("contributo_anac", ""), ad("contributo_anac", "doppione"), ad("altro", "x")], ["Pagare il contributo ANAC"]),
    ([ad("contributo_anac", "Contributo ANAC di 165,00 euro (PROVA)")], ["Pagare il contributo ANAC di 165,00 euro (PROVA)"]),
    (None, []),                                                               # scheda v3: nessuna voce nuova
])
def test_voci_degli_adempimenti(monkeypatch, adempimenti, attese):
    monkeypatch.setattr(ck.scad, "date_della_gara", lambda g, d: {"offerta": (None, None, "scheda")})
    voci = ck.voci_della_gara(GaraFinta(), _scheda(adempimenti))
    nuove = [v for v in voci if v.chiave in ("doc:passoe", "doc:contributo_anac", "doc:firma_digitale")]
    assert [v.testo for v in nuove] == attese
    assert all(v.origine.startswith("scheda") and v.citazione for v in nuove)


def test_niente_doppioni_con_i_documenti_richiesti(monkeypatch):
    monkeypatch.setattr(ck.scad, "date_della_gara", lambda g, d: {"offerta": (None, None, "scheda")})
    adempimenti = [ad("passoe", "PassOE"), ad("contributo_anac", ""), ad("firma_digitale", "firma digitale")]
    voci = ck.voci_della_gara(GaraFinta(), _scheda(adempimenti, ["PassOE rilasciato dal sistema AVCpass",
                                                                 "Ricevuta del pagamento del contributo a favore dell'ANAC",
                                                                 "Domanda firmata digitalmente", "DGUE di PROVA"]))
    testi = [v.testo for v in voci]
    assert "Preparare: DGUE di PROVA" in testi
    assert not any("AVCpass" in t or "favore dell'ANAC" in t or "firmata digitalmente" in t for t in testi)
    assert {v.chiave for v in voci} >= {"doc:passoe", "doc:contributo_anac", "doc:firma_digitale"}


def test_nota_della_firma_nell_indice_dello_zip(tmp_path):
    from gare import fascicolo_zip as fz
    from tests.test_compito17_blocco2 import QUANDO, fascicolo, leggi_testo_pdf

    car.salva_file(Cartella("PROVA-2099", tmp_path), firmato(PDF), "Disciplinare.pdf.p7m")
    docs = sorted((tmp_path / "PROVA-2099").iterdir())
    voci = fz.voci_fascicolo(fascicolo(con_scheda=False), None, {"voci": []}, docs, [], QUANDO, demo=False)
    indice = leggi_testo_pdf(fz.pdf_indice(fascicolo(con_scheda=False), voci, [], QUANDO, demo=False)).replace("\n", " ")
    assert "originale firmato: firma non verificata" in indice
    assert "estratto da Disciplinare.pdf.p7m: firma non verificata" in indice


def test_passoe_solo_se_nominato_il_fvoe_da_solo_non_basta(monkeypatch):
    """Decisione del PM (07/12): la 826901 v4 aveva classificato come «passoe» la verifica della stazione appaltante."""
    monkeypatch.setattr(ck.scad, "date_della_gara", lambda g, d: {"offerta": (None, None, "scheda")})
    fvoe = {"tipo": "passoe", "testo": "Verifica del possesso dei requisiti tramite il Fascicolo Virtuale dell'Operatore "
            "Economico (FVOE)", "fonte": {"documento": "A", "pagina": 14, "citazione": "La stazione appaltante verifica il "
            "possesso dei requisiti di ordine generale accedendo al fascicolo virtuale dell’operatore economico (di seguito: FVOE)."}}
    chiavi = lambda adempimenti: [v.chiave for v in ck.voci_della_gara(GaraFinta(), _scheda(adempimenti)) if v.chiave == "doc:passoe"]
    assert chiavi([fvoe]) == []
    assert chiavi([fvoe, ad("passoe", "Acquisire il PassOE dal servizio FVOE")]) == ["doc:passoe"]   # il primo valido
    con_citazione = dict(fvoe, fonte={"documento": "A", "pagina": 3, "citazione": "il concorrente genera il PASSOE"})
    assert chiavi([con_citazione]) == ["doc:passoe"]
    assert chiavi([ad("passoe", "Registrazione al sistema AVCpass")]) == ["doc:passoe"]
