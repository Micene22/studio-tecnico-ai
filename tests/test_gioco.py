"""Compito 12: vista 3D a tutto schermo servita da gestionale.py (st.App) accanto alla vista classica.

TestClient di Starlette (nessuna rete: il database è finto, come in test_home). La parte WebGL la collauda il PM.
Un test per ogni protezione dell'API: token, Host, Origin, niente CORS, chiave solo in scrittura.
"""
from dataclasses import dataclass, field
from datetime import date

import pytest
from starlette.testclient import TestClient
from test_home import ULTIMA, applica_database_finto, gara

from gare import cruscotto_dati as dati
from gare import gioco_api as api

OGGI = date(2026, 12, 1)


@pytest.fixture(scope="module")
def client():
    """Un solo avvio di st.App per tutto il file: riavviarlo nello stesso processo si blocca (limite di Streamlit)."""
    import gestionale

    with pytest.MonkeyPatch.context() as mp:
        applica_database_finto(mp)
        mp.setattr(dati, "leggi_totale_chiamate", lambda _: {"chiamate": 0, "costo_eur": 0.0})
        with TestClient(gestionale.app, base_url="http://localhost:8502") as c:
            c.headers[api.INTESTAZIONE_TOKEN] = api.TOKEN
            yield c


@pytest.fixture(autouse=True)
def demo(monkeypatch):
    monkeypatch.setenv("MODALITA_DEMO", "1")      # conftest la spegne prima di ogni test


# ---------------------------------------------------------------- server unico

def test_un_solo_server_vista_classica_gioco_e_api(client):
    assert client.get("/").status_code == 200                                   # vista classica (Streamlit)
    pagina = client.get("/gioco")
    assert pagina.status_code == 200 and '<base href="/gioco/">' in pagina.text
    js = client.get("/gioco/scena.js")
    assert js.headers["content-type"].startswith("application/javascript") and js.headers["cache-control"] == "no-cache"
    assert client.get("/gioco/modelli/mobili/desk.glb").status_code == 200


def test_la_pagina_porta_il_token_di_sessione(client):
    pagina = client.get("/gioco")
    assert f'<meta name="token" content="{api.TOKEN}">' in pagina.text and "__TOKEN__" not in pagina.text
    assert pagina.headers["cache-control"] == "no-store" and pagina.headers["x-frame-options"] == "DENY"


def test_api_stato_con_gli_stessi_numeri_della_home(client):
    s = client.get("/api/stato").json()
    assert s["demo"] is True and s["oggi"] == "2026-12-01"
    gare = {r["chiave"]: r for r in s["reparti"]}["gare"]
    assert gare["etichette"] == ["12 bandi nuovi", "2 da decidere"]             # come la didascalia della Home
    assert s["barra"]["bandi_nuovi"] == 12 and s["barra"]["da_decidere"] == 2   # stessi numeri nella barra
    assert {a["chiave"] for a in s["agenti"]} >= {"ricercatore", "lettore", "invio"}


@pytest.mark.parametrize("percorso", ["/gioco/../.env", "/gioco/%2e%2e/.env", "/gioco/..%2f.env"])
def test_nessun_file_fuori_da_vetrina(client, percorso):
    r = client.get(percorso)
    assert "DATABASE_URL" not in r.text and "DB_PASSWORD" not in r.text


# ---------------------------------------------------------------- protezioni (una per una)

@pytest.mark.parametrize("token", [None, "", "sbagliato", api.TOKEN[:-1]])
def test_senza_token_giusto_401(client, token):
    del client.headers[api.INTESTAZIONE_TOKEN]          # un secondo TestClient di st.App si bloccherebbe
    try:
        if token is not None:
            client.headers[api.INTESTAZIONE_TOKEN] = token
        for metodo, percorso in [("GET", "/api/stato"), ("GET", "/api/podio"), ("GET", "/api/menu"),
                                 ("GET", "/api/fascicolo?id=a"), ("POST", "/api/decisione"), ("POST", "/api/chiave"),
                                 ("POST", "/api/impostazioni")]:
            r = client.request(metodo, percorso, json={} if metodo == "POST" else None)
            assert r.status_code == 401, (metodo, percorso)
            assert "reparti" not in r.text
    finally:
        client.headers[api.INTESTAZIONE_TOKEN] = api.TOKEN


@pytest.mark.parametrize("host", ["evil.example", "localhost.evil.example", "192.168.1.10:8502", "attacker:8502"])
def test_host_non_locale_403(client, host):
    """Contro il DNS rebinding: anche col token giusto, un Host diverso da localhost è rifiutato."""
    assert client.get("/api/stato", headers={"host": host}).status_code == 403
    assert client.get("/gioco", headers={"host": host}).status_code == 403


@pytest.mark.parametrize("host", ["localhost:8502", "127.0.0.1:8501", "[::1]:8502"])
def test_host_locali_ammessi(client, host):
    assert client.get("/api/stato", headers={"host": host}).status_code == 200


@pytest.mark.parametrize("origine", ["https://evil.example", "http://localhost.evil.example", "null",
                                     "file://", "http://192.168.1.10:8502"])
def test_origine_di_altri_siti_403(client, origine):
    assert client.get("/api/stato", headers={"origin": origine}).status_code == 403
    assert client.post("/api/decisione", headers={"origin": origine}, json={}).status_code == 403


def test_origine_locale_ammessa(client):
    assert client.get("/api/stato", headers={"origin": "http://localhost:8502"}).status_code == 200


def test_nessun_cors(client):
    r = client.get("/api/stato", headers={"origin": "http://localhost:8502"})
    assert not [k for k in r.headers if k.lower().startswith("access-control-")]
    preflight = client.options("/api/decisione", headers={"origin": "https://evil.example",
                                                          "access-control-request-method": "POST"})
    assert preflight.status_code in (403, 405)
    assert not [k for k in preflight.headers if k.lower().startswith("access-control-")]
    assert r.headers["cache-control"] == "no-store"


def test_corpo_troppo_grande_o_non_json(client):
    assert client.post("/api/decisione", content=b"x" * (api.MASSIMO_CORPO + 1)).status_code == 413
    assert client.post("/api/decisione", content=b"non json").status_code == 400
    assert client.post("/api/decisione", json=[1, 2]).status_code == 400


def test_chiave_mai_restituita(monkeypatch):
    """Solo «impostata sì/no» e le ultime 4 cifre: mai la chiave intera, in nessuna risposta."""
    from gare import segreti

    chiave = "AIzaSyFINTA-0123456789abcdefghijklmnWXYZ"
    monkeypatch.setenv("MODALITA_DEMO", "")
    monkeypatch.setattr(segreti, "leggi_chiave", lambda: segreti.Chiave(chiave, "segreti.json"))
    s = api.stato_chiave()
    assert s == {"demo": False, "impostata": True, "ultime4": "WXYZ", "origine": "segreti.json"}
    assert chiave not in str(s) and chiave[:-4] not in str(s)


def test_chiave_salvata_e_risposta_mascherata(monkeypatch):
    from gare import segreti

    salvate = []
    monkeypatch.setenv("MODALITA_DEMO", "")
    monkeypatch.setattr(segreti, "salva_chiave", salvate.append)
    monkeypatch.setattr(segreti, "leggi_chiave", lambda: segreti.Chiave(salvate[-1], "segreti.json"))
    r = api.api_chiave_dati(None, {"chiave": "AIzaSyNUOVA-chiave-di-prova-1234"})
    assert salvate == ["AIzaSyNUOVA-chiave-di-prova-1234"]
    assert r["ultime4"] == "1234" and "AIzaSyNUOVA" not in str(r)


def test_chiave_e_impostazioni_bloccate_in_demo(client):
    assert client.post("/api/chiave", json={"chiave": "AIzaSyQUALSIASI"}).status_code == 403
    assert client.post("/api/impostazioni", json={"qualita_grafica": "bassa"}).status_code == 403
    menu = client.get("/api/menu").json()
    assert menu["chiave"] == {"demo": True, "impostata": False, "ultime4": None, "origine": None}


def test_menu_in_demo(client):
    m = client.get("/api/menu").json()
    assert m["demo"] is True and m["info_demo"] and m["esecuzione"]["spenta"] is True
    assert {s["nome"] for s in m["servizi"]} >= {"Database"}
    assert m["impostazioni"]["qualita_grafica"] in ("alta", "bassa")


# ---------------------------------------------------------------- podio

@dataclass
class LottoFinto:
    esito: str
    lotto: str = "1"
    testo: str = ""
    condizioni: list = field(default_factory=list)
    esiti: list = field(default_factory=list)


def dati_podio(esiti: dict, gare: list, schede=None):
    """esiti: id_procedura -> esito (o None = scheda senza requisiti per lotto)."""
    return {"gare": gare, "decisioni": {}, "oggi": OGGI,
            "schede": schede if schede is not None else {k: {"bando_id": 1} for k in esiti}}


@pytest.fixture
def esiti_finti(monkeypatch):
    tabella = {}

    def esiti(scheda, _giorno):
        e = tabella.get(scheda.get("_id"))
        return None if e is None else [LottoFinto(x) for x in ([e] if isinstance(e, str) else e)]

    monkeypatch.setattr(api, "esiti_gara", esiti)
    return tabella


def con_scheda(esiti_finti, *righe):
    """righe: (id, esito, giorni) -> gare e schede con l'esito indicato."""
    gare, schede = [], {}
    for id_, esito, giorni in righe:
        gare.append(gara(id_, scadenza=None if giorni is None else date.fromordinal(OGGI.toordinal() + giorni)))
        if esito is not False:
            schede[id_] = {"_id": id_, "bando_id": 1}
            esiti_finti[id_] = esito
    return dati_podio({}, gare, schede)


def test_chiave_classifica():
    assert api.chiave_classifica("posso", 30) < api.chiave_classifica("da_verificare", 8)
    assert api.chiave_classifica("posso", 8) < api.chiave_classifica("posso", 30)       # scadenza utile più vicina
    assert api.chiave_classifica("posso", 30) < api.chiave_classifica("posso", 3)       # meno di 7 giorni: dopo
    assert api.chiave_classifica("posso", 3) < api.chiave_classifica("posso", None)


def test_podio_ordine_degli_esiti(esiti_finti):
    p = api.podio(con_scheda(esiti_finti, ("np", "non_posso", 10), ("rag", "raggruppamento", 10),
                             ("dv", "da_verificare", 10), ("ok", "posso", 40)))
    assert [c["id_procedura"] for c in p["podio"]] == ["ok", "dv", "rag"]
    assert [c["id_procedura"] for c in p["fila"]] == ["np"]
    assert p["podio"][0]["esito_nome"] == "Posso"


def test_podio_a_parita_la_scadenza_utile_piu_vicina(esiti_finti):
    p = api.podio(con_scheda(esiti_finti, ("lontana", "posso", 60), ("vicina", "posso", 9),
                             ("troppo_vicina", "posso", 3), ("senza_data", "posso", None)))
    assert [c["id_procedura"] for c in p["podio"] + p["fila"]] == ["vicina", "lontana", "troppo_vicina", "senza_data"]


def test_podio_usa_il_lotto_migliore(esiti_finti):
    p = api.podio(con_scheda(esiti_finti, ("a", ["non_posso", "posso"], 20), ("b", "da_verificare", 20)))
    assert [c["id_procedura"] for c in p["podio"]] == ["a", "b"]


def test_gara_a_tre_lotti_miglior_esito_tra_i_lotti_in_fascia(monkeypatch):
    """3 lotti: il lotto 1 (fuori fascia) sarebbe «Posso», ma contano solo 2 e 3 (in fascia): vince il lotto 3."""
    from gare.modelli import ProfiloStudio

    g = gara("tre")
    g.importi_lotti = [5_000_000.0, 200_000.0, 300_000.0]
    profilo = ProfiloStudio(nome="Studio", cpv=["71"], importo_min=100_000, importo_max=1_000_000)
    monkeypatch.setattr(api, "esiti_gara", lambda *_: [LottoFinto("posso", "1"), LottoFinto("non_posso", "2"),
                                                       LottoFinto("raggruppamento", "3")])
    d = dati_podio({"tre": None}, [g]) | {"profilo": profilo}
    carta = api.podio(d)["podio"][0]
    assert (carta["esito"], carta["lotto"], carta["lotti"]) == ("raggruppamento", "3", 3)
    assert api.podio(dati_podio({"tre": None}, [g]))["podio"][0]["esito"] == "posso"     # senza profilo: tutti i lotti


def test_gara_a_piu_lotti_scartata_dal_filtro_resta_fuori_gara(esiti_finti):
    """Come 771601 nella demo: requisiti calcolati sui 3 lotti, ma la regione è fuori zona → «Fuori gara»."""
    d = con_scheda(esiti_finti, ("lomb", ["raggruppamento"] * 3, 9))
    d["gare"][0].passa = False
    d["gare"][0].motivi_scarto = ["Regione fuori zona (Lombardia)"]
    p = api.podio(d)
    assert p["podio"] == p["da_leggere"] == []
    assert p["fuori_filtro"][0]["motivo"] == "Regione fuori zona (Lombardia)"


def test_senza_esito_in_da_leggere_non_nel_podio(esiti_finti):
    d = con_scheda(esiti_finti, ("ok", "posso", 20), ("senza", False, 15), ("vecchia", None, 12))
    p = api.podio(d)
    assert [c["id_procedura"] for c in p["podio"]] == ["ok"] and p["fila"] == []
    assert {c["id_procedura"]: c["cartello"] for c in p["da_leggere"]} == {"vecchia": "scheda da rifare",
                                                                           "senza": "scheda da fare"}


def test_fuori_filtro_e_scadute_a_parte(esiti_finti):
    d = con_scheda(esiti_finti, ("ok", "posso", 20), ("scaduta", "posso", -2))
    d["gare"].append(gara("fuori", passa=False))
    d["gare"][-1].motivi_scarto = ["Fuori zona"]
    p = api.podio(d)
    assert [c["id_procedura"] for c in p["podio"]] == ["ok"]
    assert [c["id_procedura"] for c in p["scadute"]] == ["scaduta"]
    assert p["fuori_filtro"][0]["id_procedura"] == "fuori" and p["fuori_filtro"][0]["motivo"] == "Fuori zona"


def test_un_confronto_rotto_non_ferma_il_podio(monkeypatch):
    def rotto(*_):
        raise KeyError("x")

    monkeypatch.setattr(api, "esiti_gara", rotto)
    p = api.podio(dati_podio({"a": None}, [gara("a")]))
    assert p["podio"] == [] and p["da_leggere"][0]["errore"].startswith("KeyError")


def test_podio_via_api(client):
    p = client.get("/api/podio").json()     # database finto: nessuna scheda, quindi tutte «da leggere»
    assert p["podio"] == [] and {c["id_procedura"] for c in p["da_leggere"]} == {"a", "b"}
    assert all(c["cartello"] == "scheda da fare" for c in p["da_leggere"])


def test_da_decidere_della_barra_come_la_vista_classica():
    gare = [gara("a"), gara("b", scadenza=date(2026, 12, 3)), gara("c", passa=False)]
    d = {"gare": gare, "decisioni": {}, "oggi": OGGI, "ultima": ULTIMA, "schede": {}, "spesa": None,
         "scadenze": [], "proroghe": []}
    b = api.barra(d)
    assert b["da_decidere"] == len(dati.gare_da_decidere(gare, {}, OGGI))
    assert b["bandi_nuovi"] == ULTIMA.nuovi and b["spesa_mese_eur"] is None


# ---------------------------------------------------------------- fascicolo e timbro

def test_fascicolo_senza_scheda(client, monkeypatch):
    from gare import decisioni

    monkeypatch.setattr(decisioni, "storico", lambda *_: [])
    monkeypatch.setattr(dati, "leggi_versioni", lambda *_: [])
    f = client.get("/api/fascicolo", params={"id": "a"}).json()
    assert f["id_procedura"] == "a" and f["scheda"] is None and f["requisiti"] is None
    assert f["decisioni_possibili"] == decisioni.DECISIONI and "fuori_zona" in f["motivi_scarto"]
    assert f["lotti"][0]["importo"] == "200.000,00 €"


def test_fascicolo_gara_inesistente_404(client):
    assert client.get("/api/fascicolo", params={"id": "non-c-e"}).status_code == 404


def test_timbro_registra_come_la_vista_classica(client, monkeypatch):
    from gare import decisioni

    registrate = []
    monkeypatch.setattr(decisioni, "registra", lambda _conn, d: registrate.append(d) or 1)
    r = client.post("/api/decisione", json={"id_procedura": "a", "decisione": "scarto",
                                            "motivo_scarto": "importo", "nota": "troppo piccola"})
    assert r.status_code == 200 and r.json()["ok"] is True
    d = registrate[0]
    assert (d.fonte, d.id_procedura, d.decisione, d.motivo_scarto, d.nota) == ("TED", "a", "scarto", "importo",
                                                                               "troppo piccola")


@pytest.mark.parametrize("corpo", [{"id_procedura": "a", "decisione": "boh"},
                                   {"id_procedura": "a", "decisione": "scarto"},            # manca il motivo
                                   {"id_procedura": "a", "decisione": "scarto", "motivo_scarto": "altro"}])
def test_timbro_non_valido_400(client, monkeypatch, corpo):
    from gare import decisioni

    monkeypatch.setattr(decisioni, "registra", lambda *_: pytest.fail("non doveva registrare"))
    assert client.post("/api/decisione", json=corpo).status_code == 400


# ---------------------------------------------------------------- impostazioni: qualità grafica

def test_qualita_grafica_salvata(tmp_path):
    from dataclasses import replace

    from gare import impostazioni as imp

    file = tmp_path / "impostazioni.json"
    assert imp.carica(file).qualita_grafica == "alta"
    imp.salva(replace(imp.carica(file), qualita_grafica="bassa"), file)
    assert imp.carica(file).qualita_grafica == "bassa"
    with pytest.raises(ValueError):
        imp.salva(replace(imp.carica(file), qualita_grafica="ultra"), file)
