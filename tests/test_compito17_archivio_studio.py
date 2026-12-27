"""Compito 17, blocco 3, punto f: edificio «Archivio dello studio», i tre agenti, il pannello nel gioco, la demo.
Documenti FITTIZI in cartelle temporanee: l'archivio vero e quello della demo non si toccano."""
import re
from datetime import date
from pathlib import Path

import pytest

from gare import cruscotto_dati as dati
from gare.agenti import AGENTI, UFFICI
from gare.studio import demo_studio
from gare.studio.archivio import ArchivioStudio
from gare.studio.estrazione import Estrattore
from gare.studio.riassunto import riassunto, vuoto

OGGI = date(2026, 12, 7)
VETRINA = Path(__file__).resolve().parents[1] / "vetrina"


@pytest.fixture(scope="module")
def archivio_demo(tmp_path_factory):
    radice = tmp_path_factory.mktemp("demo") / "studio"
    demo_studio.prepara(radice, OGGI)
    return radice


def agenti_studio(studio):
    agenti = [a for a in AGENTI if a.ufficio == "archivio_studio"]
    return dati.stati_agenti(agenti, dati.DatiAgenti(), [], None, {}, {}, [], OGGI, esiti_requisiti=({}, []),
                             studio=studio)


# ---------------------------------------------------------------- demo

def test_demo_documenti_fittizi_e_proposte_verificate(archivio_demo):
    a = ArchivioStudio(archivio_demo)
    documenti = a.indice.documenti()
    assert len(documenti) == 8 and all("FITTIZI" in d["nome"] for d in documenti)
    assert sum(d["categoria"] == "cv" for d in documenti) == 3
    e = Estrattore(a.indice)
    for d in documenti:
        testo = "\n".join(a.indice.pagine(d["id"]))
        assert "DOCUMENTO FITTIZIO" in testo
        for c in e.campi(d["id"])["campi"]:
            if c["valore"] is not None:
                assert c["verificata"], (d["nome"], c["campo"])       # citazioni prese dal testo: tutte verificate
    visura = next(d for d in documenti if d["categoria"] == "visura")
    campi = {c["campo"]: c["deciso"] for c in e.campi(visura["id"])["campi"]}
    assert campi["partita_iva"] == "00000000000" and campi["pec"].endswith(".invalid")


def test_demo_si_prepara_una_volta_sola(archivio_demo):
    prima = (archivio_demo / "indice.db").stat().st_mtime_ns
    assert "già pronto" in demo_studio.prepara(archivio_demo, OGGI)
    assert (archivio_demo / "indice.db").stat().st_mtime_ns == prima


def test_demo_mostra_ogni_stato(archivio_demo):
    r = riassunto(OGGI, 30, archivio_demo)
    assert r["documenti"] == 8 and r["estratti"] == 8 and r["da_decidere"] > 0
    assert r["avvisi"] == 2 and r["rosse"] == 1 and r["prossima"]["tipo"] == "durc"     # DURC a 6 giorni, polizza a 25
    assert r["modello_estrazione"] == demo_studio.MODELLO_DEMO


def test_cv_solo_nell_archivio_della_demo():
    from gare.demo import CARTELLA_DEMO

    assert demo_studio.CARTELLA_STUDIO_DEMO == CARTELLA_DEMO / "studio" / "v2"
    gitignore = (Path(__file__).resolve().parents[1] / ".gitignore").read_text(encoding="utf-8")
    assert "/demo/studio/" in gitignore and re.search(r"^/?dati/?$|^/dati/", gitignore, re.M)


# ---------------------------------------------------------------- riassunto, reparto, agenti

def test_senza_archivio_niente_file_e_reparto_fermo(tmp_path):
    r = riassunto(OGGI, 30, tmp_path / "studio")
    assert r == vuoto() and not (tmp_path / "studio").exists()
    rep = dati.reparto_archivio_studio(r)
    assert rep.stato == "fermo" and rep.etichette == ["0 documenti"]


def test_archivio_illeggibile_errore_senza_contenuto(tmp_path):
    (tmp_path / "studio").mkdir()
    (tmp_path / "studio" / "indice.db").write_bytes(b"non sqlite " * 200)
    r = riassunto(OGGI, 30, tmp_path / "studio")
    assert r["esiste"] and "non leggibile" in r["errore"]
    assert dati.reparto_archivio_studio(r).stato == "errore"
    assert {s.stato for s in agenti_studio(r).values()} == {"errore"}


def test_reparto_e_agenti_della_demo(archivio_demo):
    r = riassunto(OGGI, 30, archivio_demo)
    rep = dati.reparto_archivio_studio(r)
    assert rep.stato == "attesa" and "entro 7 giorni" in rep.motivo and rep.etichette == ["8 documenti", "2 scadenze"]
    s = agenti_studio(r)
    assert set(s) == {"bibliotecario", "estrattore", "custode"}
    assert s["estrattore"].stato == "attesa" and "da confermare" in s["estrattore"].motivo
    assert "mai le API" in s["estrattore"].modello
    assert s["custode"].stato == "attesa" and "entro 7 giorni" in s["custode"].motivo
    assert "prossima: DURC" in s["custode"].ultimo_lavoro
    # stessi dati fuori dalla demo: pezzi senza vettore → il Bibliotecario aspetta LM Studio
    assert s["bibliotecario"].stato == "attesa" and "senza vettore" in s["bibliotecario"].motivo
    for x in s.values():                                             # mai il testo dei documenti nei pannelli
        assert "STUDIO ASSOCIATO DEMO" not in f"{x.motivo} {x.ultimo_lavoro} {x.errori}"


def test_in_demo_nessun_riferimento_a_lm_studio(archivio_demo, monkeypatch):
    """PM: in demo uno stato che aspetta LM Studio non si risolve mai. Il Bibliotecario è «pronto» per parole."""
    monkeypatch.setenv("MODALITA_DEMO", "1")
    s = agenti_studio(riassunto(OGGI, 30, archivio_demo))
    b = s["bibliotecario"]
    assert b.stato == "fermo" and b.motivo == "Pronto: 8 documenti fittizi, ricerca per parole"
    for x in s.values():
        assert "LM Studio" not in f"{x.motivo} {x.ultimo_lavoro} {x.errori} {x.modello}"
        assert "vettore" not in x.motivo
    js = (VETRINA / "gioco.js").read_text(encoding="utf-8")
    assert "nella demo si cerca per parole" in js
    assert 'r.come === "parole" && !stato.demo' in js


def test_estrazione_non_riuscita_attesa_con_errore(tmp_path):
    from gare.studio.estrazione import EstrazioneNonPossibile
    from tests.test_compito17_blocco3 import EmbedderFinto, pdf

    class Spento:
        modello = "qwen/qwen3-4b-2507"

        def estrai(self, categoria, testo):
            raise EstrazioneNonPossibile("LM Studio non risponde (ConnectError)")

    a = ArchivioStudio(tmp_path / "studio", EmbedderFinto())
    doc = a.carica("polizze", pdf("Polizza FITTIZIA"), "p.pdf").salvati[0]["id"]
    with pytest.raises(EstrazioneNonPossibile):
        Estrattore(a.indice, Spento()).estrai(doc)
    s = agenti_studio(riassunto(OGGI, 30, tmp_path / "studio"))["estrattore"]
    assert s.stato == "attesa" and "LM Studio spento" in s.motivo and "LM Studio non risponde" in s.errori[0]


def test_agenti_dell_archivio_configurati():
    assert UFFICI["archivio_studio"] == "Archivio dello studio"
    assert [a.nome for a in AGENTI if a.ufficio == "archivio_studio"] == ["Bibliotecario", "Estrattore",
                                                                          "Custode delle scadenze"]


# ---------------------------------------------------------------- vetrina

def test_edificio_nel_campus_e_pannello_nel_gioco():
    scena = (VETRINA / "scena.js").read_text(encoding="utf-8")
    assert re.search(r'archivio_studio: \{ pos: daSchermo\(12\.6, -1\.4\), forma: "schedario" \}', scena)
    assert 'forma === "schedario"' in scena
    gioco = (VETRINA / "gioco.js").read_text(encoding="utf-8")
    for funzione in ("apriArchivioStudio", "studioDocumenti", "studioCerca", "studioCampi", "studioProfilo", "studioScadenze"):
        assert f"function {funzione}(" in gioco
    assert 'a.ufficio === "archivio_studio"' in gioco


def test_file_aperto_col_token_nell_intestazione_mai_nell_indirizzo():
    gioco = (VETRINA / "gioco.js").read_text(encoding="utf-8")
    corpo = gioco[gioco.index("async function apriFileStudio"):gioco.index("function studioDocumenti")]
    assert '"X-Gestionale-Token": TOKEN' in corpo and "createObjectURL" in corpo and "#page=" in corpo
    assert not re.search(r"/api/studio/file\?[^`]*TOKEN", corpo) and "token=" not in corpo.lower()
    assert "<iframe" not in gioco
