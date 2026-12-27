"""Compito 9: Home 3D (gli uffici del compito 10 sono in test_agenti.py). Stati dei reparti (funzioni pure), clic dalla vetrina, file della vetrina, AppTest della Home.

Nessuna rete, nessun database: la parte WebGL si collauda a mano nel browser.
"""
import json
import re
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

import pytest

from gare import cruscotto_dati as dati
from gare import home
from gare.automazione import UltimoGiro
from gare.decisioni import Decisione
from gare.scadenziario import Scadenza

BASE = Path(__file__).parent.parent
OGGI = date(2026, 12, 1)


def gara(id_fonte, passa=True, triage="valutato", pertinente=True, scadenza=date(2026, 12, 20)):
    return dati.Gara(id=1, id_fonte=id_fonte, titolo=f"Gara {id_fonte}", stazione_appaltante="Comune",
                     regioni=["Lazio"], importi_lotti=[200_000.0], scadenza=scadenza, url_avviso="",
                     url_documenti=[], rettifica_di="", id_procedura=id_fonte, regioni_stazione=[],
                     citta_stazione="", passa=passa, triage_stato=triage, pertinente=pertinente)


def scadenza(giorni, tipo="offerta"):
    return Scadenza("A-1", "A-1", "Gara A", tipo, date.fromordinal(OGGI.toordinal() + giorni), None, "TED", "partecipo")


def giro(nome, ore_fa, **passi):
    inizio = datetime(2026, 12, 1, 12 - ore_fa)
    return UltimoGiro(nome, inizio, inizio, "ok" if all(v == 0 for v in passi.values()) else "errore", passi, "")


ULTIMA = dati.UltimaRicerca(iniziata=datetime(2026, 12, 1, 6), finita=datetime(2026, 12, 1, 6, 5), trovati=40,
                            nuovi=12, rettifiche=1)


def per_chiave(reparti):
    return {r.chiave: r for r in reparti}


def stati(**kw):
    base = dict(gare=[], ultima=ULTIMA, decisioni={}, schede={}, scadenze=[], oggi=OGGI)
    base.update(kw)
    return per_chiave(dati.stati_reparti(base.pop("gare"), base.pop("ultima"), base.pop("decisioni"),
                                         base.pop("schede"), base.pop("scadenze"), base.pop("oggi"), **base))


# ---------------------------------------------------------------- stati dei reparti

def test_cinque_reparti_due_in_arrivo_non_cliccabili():
    r = dati.stati_reparti([], None, {}, {}, [], OGGI)
    assert [x.chiave for x in r] == ["gare", "schede", "scadenziario", "archivio_studio", "redazione", "email", "contabilita"]
    assert {x.chiave: x.scheda for x in r} == {"gare": "Riepilogo", "schede": "Risultati", "scadenziario": "Scadenziario",
                                               "archivio_studio": None, "redazione": None, "email": None, "contabilita": None}
    assert all(x.stato in dati.STATI_REPARTO for x in r)
    assert [x.stato for x in r[5:]] == ["in_arrivo", "in_arrivo"]
    assert r[3].stato == "fermo" and r[3].motivo.startswith("Archivio vuoto")      # compito 17: solo nel gioco


def test_sistema_fermo_nessun_reparto_al_lavoro():
    r = stati()
    assert [r[k].stato for k in ("gare", "schede", "scadenziario")] == ["fermo", "fermo", "fermo"]
    assert r["gare"].etichette == ["12 bandi nuovi", "0 da decidere"]


def test_gare_in_attesa_con_decisioni_da_prendere_e_numeri_come_il_riepilogo():
    gare = [gara("a"), gara("b"), gara("c", pertinente=False), gara("d", passa=False, triage=None),
            gara("e", scadenza=date(2026, 11, 20)), gara("f")]
    decisioni = {"f": Decisione("TED", "f", 1, "partecipo")}
    r = stati(gare=gare, decisioni=decisioni)["gare"]
    assert r.stato == "attesa" and r.motivo == "Gare da decidere"
    assert r.etichette == ["12 bandi nuovi", "2 da decidere"]     # scadute, scartate, non pertinenti e decise no
    riepilogo = dati.riepiloga(gare, ULTIMA, OGGI)
    assert f"Passano il filtro: {riepilogo.passano} su {riepilogo.totale}" in r.dettaglio
    assert f"Pertinenti per il modello: {riepilogo.pertinenti}" in r.dettaglio


def test_gare_al_lavoro_solo_con_ricerca_o_giro_del_mattino_in_corso():
    assert stati(ricerca_in_corso=True)["gare"].stato == "lavoro"
    assert stati(giro_in_corso="mattina")["gare"].stato == "lavoro"
    assert stati(giro_in_corso="sera")["gare"].stato == "fermo"       # la sera non cerca su TED


def test_gare_in_errore_prima_di_tutto():
    con_errore = dati.UltimaRicerca(iniziata=datetime(2026, 12, 1, 6), errore="TED non risponde")
    assert stati(ultima=con_errore, ricerca_in_corso=True)["gare"].stato == "errore"
    giri = {"mattina": giro("mattina", 5, lm_studio=0, ricerca=1, coda_schede=0)}
    r = stati(giri=giri)["gare"]
    assert r.stato == "errore" and "mattina" in r.motivo
    r = stati(avviso_mattina="Il giro del mattino manca da 30 ore")["gare"]
    assert r.stato == "errore" and "30 ore" in r.motivo


def test_conta_solo_il_giro_piu_recente():
    giri = {"mattina": giro("mattina", 8, ricerca=0, coda_schede=1), "sera": giro("sera", 2, coda_schede=0)}
    assert stati(giri=giri)["schede"].stato == "fermo"               # la sera ha rifatto la coda senza errori
    giri["sera"] = giro("sera", 2, coda_schede=3)
    assert stati(giri=giri)["schede"].stato == "errore"


def test_schede_in_coda_in_attesa_e_al_lavoro_durante_un_giro():
    schede = {"a": {"qualita": "piena"}, "b": {"qualita": "piena"}}
    r = stati(schede=schede, coda_schede=3)["schede"]
    assert (r.stato, r.etichette) == ("attesa", ["2 schede pronte", "3 in coda"])
    assert stati(schede=schede)["schede"].etichette == ["2 schede pronte"]
    assert stati(schede={"a": {"qualita": "ridotta"}})["schede"].stato == "attesa"   # da rifare
    assert stati(coda_schede=3, giro_in_corso="sera")["schede"].stato == "lavoro"


def test_scadenziario_ambra_solo_con_scadenze_vicine_come_i_colori_della_tabella():
    r = stati(scadenze=[scadenza(10), scadenza(30)])["scadenziario"]
    assert (r.stato, r.etichette) == ("fermo", ["prossima 11/12"])
    r = stati(scadenze=[scadenza(-2), scadenza(2, "chiarimenti"), scadenza(10)])["scadenziario"]
    assert r.stato == "attesa" and r.etichette == ["prossima 03/12", "1 urgente"]
    assert any("Chiarimenti di A-1 il 03/12/2026" in d for d in r.dettaglio)
    assert stati(scadenze=[])["scadenziario"].etichette == ["nessuna scadenza"]
    assert stati(proroghe=["una"])["scadenziario"].stato == "attesa"


def test_reparto_per_la_vetrina_in_json():
    r = stati()["gare"].come_dict()
    assert set(r) == {"chiave", "nome", "stato", "etichette", "dettaglio", "scheda", "motivo"}
    json.dumps(r)


def test_coda_schede_senza_migrazione_008():
    class Conn:
        def __init__(self, tabella):
            self.tabella, self.ultima = tabella, None

        def execute(self, sql, *_):
            self.ultima = sql
            return self

        def fetchone(self):
            return (self.tabella,) if "to_regclass" in self.ultima else (4,)

    assert dati.leggi_coda_schede(Conn(None)) == 0
    assert dati.leggi_coda_schede(Conn("coda_schede")) == 4


# ---------------------------------------------------------------- file della vetrina: tutto locale

def test_vetrina_senza_cdn_e_import_map_verso_file_presenti():
    cartella = BASE / "vetrina"
    pagina = (cartella / "index.html").read_text(encoding="utf-8")
    mappa = json.loads(re.search(r'<script type="importmap">(.*?)</script>', pagina, re.S).group(1))["imports"]
    assert (cartella / mappa["three"]).is_file()
    for f in ("loaders/GLTFLoader.js", "controls/OrbitControls.js", "utils/SkeletonUtils.js",
              "utils/BufferGeometryUtils.js"):
        assert (cartella / mappa["three/addons/"] / f).is_file()
    for f in list(cartella.glob("*.js")) + list(cartella.glob("*.html")) + list(cartella.glob("*.css")):
        testo = f.read_text(encoding="utf-8")
        assert not re.search(r"(import|src=|href=|fetch\().{0,20}https?://", testo), f"risorsa remota in {f.name}"
    assert "0.187.0" in (cartella / "vendor" / "VERSIONE.md").read_text(encoding="utf-8")


def test_catalogo_dei_modelli_e_licenze():
    cartella = BASE / "vetrina" / "modelli"
    catalogo = json.loads((cartella / "catalogo.json").read_text(encoding="utf-8"))
    licenze = (cartella / "LICENZE.md").read_text(encoding="utf-8")
    assert "schede" not in catalogo["edifici"]          # il tempio Schede resta fatto in codice
    usati = {v["file"] for v in catalogo["edifici"].values()} | set(catalogo["personaggi"]["file"]) |         {a["file"] for a in catalogo.get("arredi", [])} | {v for v in catalogo["mobili"].values() if isinstance(v, str)} |         {v for v in catalogo["strade"].values() if isinstance(v, str)} | set(catalogo["auto"]["file"])
    assert 3 <= len(catalogo["personaggi"]["file"]) <= 5
    for f in usati:                                     # ogni modello usato c'è ed è elencato con la licenza
        assert (cartella / f).is_file() and f"`{f}`" in licenze
    presenti = {f.relative_to(cartella).as_posix() for f in cartella.rglob("*.glb")}
    assert presenti == usati, "modelli non usati (o mancanti) nella cartella"
    for f in presenti | {f.relative_to(cartella).as_posix() for f in cartella.rglob("*.png")}:
        assert f"`{f}`" in licenze and "CC0" in licenze
    assert sum(f.stat().st_size for f in cartella.rglob("*") if f.is_file()) < 30 * 1024 * 1024
    mobili = [f for f in cartella.glob("mobili/*.glb")]                 # compito 10: Furniture Kit, sotto 5 MB
    assert mobili and sum(f.stat().st_size for f in mobili) < 5 * 1024 * 1024
    assert "Furniture Kit 2.0" in licenze


# ---------------------------------------------------------------- AppTest: la Home è la prima pagina

class ConnFinta:
    def execute(self, *_, **__):
        return self

    def fetchone(self):
        return (1,)

    def fetchall(self):                 # compito 17: checklist senza righe
        return []


def applica_database_finto(monkeypatch) -> None:
    """Database finto per la Home e per l'API della vista 3D (anche con scope di modulo)."""
    from gare import db, decisioni

    @contextmanager
    def connetti(*_, **__):
        yield ConnFinta()

    monkeypatch.setenv("MODALITA_DEMO", "1")
    monkeypatch.setattr(db, "connetti", connetti)
    monkeypatch.setattr(dati, "leggi_gare", lambda _: [gara("a"), gara("b", scadenza=date(2026, 12, 3))])
    monkeypatch.setattr(dati, "leggi_ultima_ricerca", lambda _: ULTIMA)
    monkeypatch.setattr(dati, "leggi_spesa", lambda *_: None)
    monkeypatch.setattr(dati, "leggi_uso_modello", lambda *_: None)
    monkeypatch.setattr(dati, "leggi_schede_ultime", lambda _: {})
    monkeypatch.setattr(dati, "leggi_coda_schede", lambda _: 2)
    monkeypatch.setattr(dati, "leggi_dati_agenti", lambda *_: dati.DatiAgenti())
    monkeypatch.setattr(decisioni, "correnti", lambda _: {})


@pytest.fixture
def database_finto(monkeypatch):
    import streamlit as st

    applica_database_finto(monkeypatch)
    st.cache_resource.clear()
    yield
    st.cache_resource.clear()


def test_home_prima_pagina_con_gli_stati(database_finto):
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(BASE / "cruscotto.py"), default_timeout=30).run()
    assert not app.exception
    assert [t.label for t in app.tabs] == list(home.SCHEDE)
    didascalie = " ".join(c.value for c in app.caption)
    assert "**Gare**: in attesa (12 bandi nuovi, 2 da decidere)" in didascalie
    assert "**Schede**: in attesa (0 schede pronte, 2 in coda)" in didascalie
    assert "**Email**: in arrivo" in didascalie and "Clic su un edificio" in didascalie


def test_pulsante_del_pannello_apre_la_scheda(database_finto):
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(BASE / "cruscotto.py"), default_timeout=30).run()
    app.session_state["_vetrina_da_aprire"] = "Scadenziario"      # quello che lascia home.apri_scheda
    app.run()
    assert not app.exception
    assert app.session_state[home.CHIAVE_SCHEDE] == "Scadenziario"
