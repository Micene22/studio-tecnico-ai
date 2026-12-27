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
                                 ("GET", "/api/fascicolo?id=a"), ("GET", "/api/luoghi"), ("GET", "/api/giro"), ("GET", "/api/raccoglitore"), ("POST", "/api/giro/avvia"), ("POST", "/api/decisione"), ("POST", "/api/chiave"),
                                 ("POST", "/api/impostazioni"), ("GET", "/api/log"), ("GET", "/api/gare"), ("GET", "/api/modelli_locali"),
                                 ("GET", "/api/sintesi"), ("POST", "/api/sintesi"), ("POST", "/api/coda/rifai"),
                                 ("GET", "/api/ricerca"), ("POST", "/api/ricerca"), ("POST", "/api/raccoglitore/riprova"),
                                 ("GET", "/api/documenti?id=a"), ("POST", "/api/documenti?id=a&nome=x.pdf"),
                                 ("POST", "/api/documenti/fine"), ("GET", "/api/da_associare"), ("POST", "/api/da_associare"),
                                 ("GET", "/api/profilo"), ("POST", "/api/profilo"),
                                 ("GET", "/api/checklist?id=a"), ("POST", "/api/checklist"),
                                 ("GET", "/api/fascicolo/zip?id=a"),
                                 ("GET", "/api/studio"), ("POST", "/api/studio?categoria=altro&nome=x.pdf"),
                                 ("GET", "/api/studio/cerca?q=prova"), ("GET", "/api/studio/file?id=1"),
                                 ("GET", "/api/studio/proposte?id=1"), ("POST", "/api/studio/estrai"),
                                 ("POST", "/api/studio/decidi"), ("GET", "/api/studio/profilo"),
                                 ("POST", "/api/studio/profilo"), ("GET", "/api/studio/scadenze"),
                                 ("POST", "/api/studio/scadenze"), ("GET", "/api/redazione"),
                                 ("POST", "/api/redazione"), ("GET", "/api/redazione/file?id=x&file=y")]:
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
    assert client.get("/api/studio/file?id=1", headers={"host": host}).status_code == 403


@pytest.mark.parametrize("host", ["localhost:8502", "127.0.0.1:8501", "[::1]:8502"])
def test_host_locali_ammessi(client, host):
    assert client.get("/api/stato", headers={"host": host}).status_code == 200


@pytest.mark.parametrize("origine", ["https://evil.example", "http://localhost.evil.example", "null",
                                     "file://", "http://192.168.1.10:8502"])
def test_origine_di_altri_siti_403(client, origine):
    assert client.get("/api/stato", headers={"origin": origine}).status_code == 403
    assert client.post("/api/decisione", headers={"origin": origine}, json={}).status_code == 403
    assert client.get("/api/studio/file?id=1", headers={"origin": origine}).status_code == 403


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


def test_giro_bloccato_in_demo(client):
    """Compito 13: in demo l'avvio a mano risponde 403, anche con la conferma, e lo stato dice «non disponibile»."""
    assert client.get("/api/giro").status_code == 403
    assert client.post("/api/giro/avvia", json={"conferma": True}).status_code == 403
    assert client.get("/api/stato").json()["giro"]["disponibile"] is False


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
    monkeypatch.setattr(api, "sintesi_precedenti", lambda *_: [])
    f = client.get("/api/fascicolo", params={"id": "a"}).json()
    assert f["id_procedura"] == "a" and f["scheda"] is None and f["requisiti"] is None
    assert f["decisioni_possibili"] == decisioni.DECISIONI and "fuori_zona" in f["motivi_scarto"]
    assert f["lotti"][0]["importo"] == "200.000,00 €"
    assert f["sintesi_precedenti"] == [] and f["sintesi"] is None


def test_zip_del_fascicolo(client, monkeypatch):
    """Compito 17, blocco 2: lo ZIP passa da protetta come risposta binaria, con l'indice e senza cache."""
    import io
    import zipfile

    from gare import decisioni

    monkeypatch.setattr(decisioni, "storico", lambda *_: [])
    monkeypatch.setattr(dati, "leggi_versioni", lambda *_: [])
    monkeypatch.setattr(api, "sintesi_precedenti", lambda *_: [])
    r = client.get("/api/fascicolo/zip", params={"id": "a"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert r.headers["cache-control"] == "no-store" and "attachment" in r.headers["content-disposition"]
    nomi = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert nomi[0] == "00_Indice.pdf" and "05_Checklist.pdf" in nomi and "02_Scheda.pdf" not in nomi
    assert client.get("/api/fascicolo/zip", params={"id": "non-c-e"}).status_code == 404


def test_zip_della_demo_data_della_demo_e_documenti_copiati(client, monkeypatch, tmp_path):
    """Compito 17, blocco 2 (ritocco PM): nella demo «creato il» usa la data della demo (ora attuale), i documenti
    vengono da demo/documenti/<id>/ e mai dalle cartelle vere."""
    import io
    import zipfile
    from datetime import date

    import pypdf

    from gare import decisioni, demo

    monkeypatch.setattr(decisioni, "storico", lambda *_: [])
    monkeypatch.setattr(dati, "leggi_versioni", lambda *_: [])
    monkeypatch.setattr(api, "sintesi_precedenti", lambda *_: [])
    monkeypatch.setenv("MODALITA_DEMO", "1")
    monkeypatch.setattr(demo, "data_demo", lambda *_: date(2026, 12, 1))
    monkeypatch.setattr(demo, "DOCUMENTI_DEMO", tmp_path / "documenti")
    monkeypatch.setattr(demo, "PRODOTTI_DEMO", tmp_path / "prodotti")
    (tmp_path / "documenti" / "a").mkdir(parents=True)
    (tmp_path / "documenti" / "a" / "Disciplinare.pdf").write_bytes(b"%PDF-1.4 PROVA")
    z = zipfile.ZipFile(io.BytesIO(client.get("/api/fascicolo/zip", params={"id": "a"}).content))
    assert "01_Documenti_di_gara/Disciplinare.pdf" in z.namelist() and "LEGGIMI.txt" in z.namelist()
    assert z.getinfo("00_Indice.pdf").date_time[:3] == (2026, 12, 1)
    testo = pypdf.PdfReader(io.BytesIO(z.read("00_Indice.pdf"))).pages[0].extract_text()
    assert "creato il 01/12/2026" in testo and "DATI DI DEMO" in testo
    assert client.get("/api/fascicolo", params={"id": "a"}).json()["contenuto_zip"]["documenti"][0]["nome"] == "Disciplinare.pdf"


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


# ---------------------------------------------------------------- Fase 3: Bacheca, Calendario, Cantiere, eventi

from datetime import datetime, timezone  # noqa: E402

from gare import scadenziario as scad  # noqa: E402
from gare.decisioni import Decisione  # noqa: E402


def decisione(id_procedura, scelta, creato, motivo=None):
    return Decisione("TED", id_procedura, 1, scelta, motivo, "", "Titolare", None, creato=creato)


def dati_luoghi():
    gare = [gara("a", scadenza=date(2026, 12, 5)), gara("b", scadenza=date(2026, 12, 20)), gara("c", passa=False),
            gara("d", scadenza=date(2026, 11, 28)), gara("e", scadenza=date(2026, 12, 2))]
    t = lambda g, h: datetime(2026, 11, g, h, tzinfo=timezone.utc)  # noqa: E731
    decisioni = {"a": decisione("a", "partecipo", t(28, 9)), "b": decisione("b", "da_approfondire", t(29, 9)),
                 "c": decisione("c", "scarto", t(30, 9), "importo"), "d": decisione("d", "partecipo", t(27, 9)),
                 "e": decisione("e", "partecipo", t(26, 9))}
    schede = {"a": {"bando_id": 1, "creato": datetime(2026, 12, 1, 21, tzinfo=timezone.utc),
                    "calcoli": {"totale_lavori": 7_500_000.0}},
              "b": {"bando_id": 1, "creato": datetime(2026, 12, 3, 9, tzinfo=timezone.utc), "calcoli": {}}}
    d = {"gare": gare, "decisioni": decisioni, "schede": schede, "oggi": OGGI, "ultima": ULTIMA, "spesa": None}
    d["scadenze"] = scad.costruisci(gare, decisioni, schede)
    return d


def test_bacheca_con_gli_stessi_numeri_del_riepilogo():
    d = dati_luoghi()
    b = api.bacheca(d, [{"nome": "Database", "colore": "verde", "testo": "ok"}])
    r = dati.riepiloga(d["gare"], d["ultima"], d["oggi"])
    assert b["gare"] == {"totale": r.totale, "passano": r.passano, "pertinenti": r.pertinenti,
                         "non_pertinenti": r.non_pertinenti, "da_valutare": r.da_valutare,
                         "scadono_7_giorni": r.scadono_7_giorni}
    assert b["ricerca"]["nuovi"] == ULTIMA.nuovi and b["ricerca"]["trovati"] == ULTIMA.trovati
    assert b["decisioni"]["conta"] == {"partecipo": 3, "scarto": 1, "da_approfondire": 1}
    assert b["decisioni"]["da_decidere"] == len(dati.gare_da_decidere(d["gare"], d["decisioni"], OGGI))
    assert [x["id_fonte"] for x in b["decisioni"]["ultime"]] == ["c", "b", "a", "d"]       # le 4 più recenti
    assert b["decisioni"]["ultime"][0]["etichetta"] == "Scarto (importo)" and b["spesa"] is None


def test_calendario_come_lo_scadenziario_con_i_colori():
    d = dati_luoghi()
    c = api.calendario(d)
    assert [(x["id_fonte"], x["data"]) for x in c["scadenze"]] == [(s.id_fonte, s.data.isoformat()) for s in d["scadenze"]]
    urgenze = {x["id_fonte"]: x["urgenza"] for x in c["scadenze"]}
    assert urgenze == {"a": "ambra", "b": "normale", "d": "passata", "e": "rossa"}     # rosso < 3 gg, ambra < 7
    assert "c" not in urgenze                                                            # scartata: niente scadenze


@pytest.mark.parametrize("lavori,atteso", [(None, 1), (0, 1), (999_999, 1), (1_000_000, 2), (7_500_000, 3),
                                           (20_000_000, 4), (43_588_954.97, 4)])
def test_scaglioni_di_gru_e_ponteggi(lavori, atteso):
    assert api.scaglione(lavori) == atteso


def test_cantiere_un_lotto_per_ogni_partecipo_con_la_fase():
    c = api.cantiere(dati_luoghi())["lotti"]
    assert [x["id_fonte"] for x in c] == ["d", "e", "a"]                                 # solo Partecipo, per scadenza
    fasi = {x["id_fonte"]: (x["fase"], x["fase_nome"], x["scaglione"]) for x in c}
    assert fasi == {"a": ("chiusura", "in chiusura", 3), "e": ("chiusura", "in chiusura", 1),
                    "d": ("presentata", "offerta presentata?", 1)}
    assert api.fase_cantiere(8) == "preparazione" and api.fase_cantiere(7) == "chiusura" and api.fase_cantiere(None) == "preparazione"
    assert next(x for x in c if x["id_fonte"] == "a")["lavori"] == "7.500.000,00 €"


def test_cantiere_vuoto_senza_partecipo():
    d = dati_luoghi()
    d["decisioni"] = {}
    assert api.cantiere(d) == {"lotti": []}


def test_eventi_dai_dati_veri_mai_dopo_oggi():
    d = dati_luoghi()
    creati = {1: datetime(2026, 11, 30, 8, tzinfo=timezone.utc)}                          # tutte le gare finte hanno id 1
    e = api.eventi(d, creati)
    testi = [x["testo"] for x in e]
    assert testi[0] == "Scheda pronta a"                                                 # 01/12 21:00 UTC, la più recente
    assert "Scheda pronta b" not in testi                                                # 03/12: dopo la data della demo
    assert "Scarto (importo) · c" in testi and "Nuovo bando a · Lazio · 200 k€" in testi
    assert [x["quando"] for x in e] == sorted((x["quando"] for x in e), reverse=True)


def test_importo_breve():
    assert (api.importo_breve(1_168_173), api.importo_breve(528_353), api.importo_breve(None)) == ("1,17 M€", "528 k€", "—")


def test_luoghi_via_api(client, monkeypatch):
    monkeypatch.setattr(api, "servizi", lambda: [])
    monkeypatch.setattr(api, "_creati_bandi", lambda *_: {})
    r = client.get("/api/luoghi")
    assert r.status_code == 200 and set(r.json()) == {"bacheca", "calendario", "cantiere", "eventi", "archivio"}
    assert r.json()["bacheca"]["ricerca"]["nuovi"] == 12                                 # come la barra e la Home


# ---------------------------------------------------------------- Fase 3: piazzamento dei lotti del Cantiere

def _costanti_luoghi():
    """Legge da vetrina/scena.js e luoghi.js le posizioni dei lotti e degli edifici (stessi numeri del 3D)."""
    import math
    import re
    from pathlib import Path
    vetrina = Path(__file__).parent.parent / "vetrina"
    scena = (vetrina / "scena.js").read_text(encoding="utf-8")
    luoghi = (vetrina / "luoghi.js").read_text(encoding="utf-8")
    numero = r"(-?[\d.]+)"
    da_schermo = lambda u, v: ((float(u) + float(v)) * math.sqrt(0.5), (float(v) - float(u)) * math.sqrt(0.5))
    lotti = [(float(x), float(z)) for x, z in re.findall(
        rf"\[{numero}, {numero}\]", re.search(r"export const CANTIERE = \[(.*?)\]\.map", scena).group(1))]
    edifici = {k: da_schermo(u, v) for k, u, v in re.findall(rf"(\w+): \{{ pos: daSchermo\({numero}, {numero}\)", scena)}
    luoghi_fissi = {k: da_schermo(u, v) for k, u, v in re.findall(
        rf"export const (PODIO|BACHECA|CALENDARIO|ARCHIVIO) = daSchermo\({numero}, {numero}\)", scena)}
    altri = re.search(rf"CARTELLO_ALTRI = new THREE.Vector3\({numero}, 0, {numero}\)", scena).groups()
    scala = float(re.search(rf"SCALA_LOTTO = {numero};", scena).group(1))
    lato = float(re.search(rf"LATO_LOTTO = {numero};", scena).group(1))
    base, passo = map(float, re.search(rf"braccio = {numero} \+ s \* {numero}", luoghi).groups())
    gru = tuple(map(float, re.search(rf"gru.position.set\({numero}, 0, {numero}\)", luoghi).groups()))
    mezzo_lato = float(re.search(r"const MEZZO_LATO = (\d+)", (vetrina / "mondo.js").read_text(encoding="utf-8")).group(1))
    return dict(lotti=lotti, edifici=edifici, fissi=luoghi_fissi, altri=tuple(map(float, altri)), scala=scala, lato=lato,
                braccio=(base + 4 * passo) * scala, gru=(gru[0] * scala, gru[1] * scala), strada=mezzo_lato - 1.5)


def test_cantiere_quattro_lotti_senza_sovrapposizioni():
    import math
    c = _costanti_luoghi()
    lotti, lato = c["lotti"], c["lato"] * c["scala"]
    assert len(lotti) == 4 and len(c["edifici"]) == 7 and len(c["fissi"]) == 4
    for i, (x, z) in enumerate(lotti):
        # dentro l'anello stradale (bordo interno della strada) e lontano da edifici, Podio, Bacheca, Calendario
        assert abs(x) + lato / 2 <= c["strada"] and abs(z) + lato / 2 <= c["strada"], (x, z)
        for nome, (ex, ez) in c["edifici"].items():
            assert math.dist((x, z), (ex, ez)) >= lato / 2 * math.sqrt(2) + 3.2, nome   # 3.2: ingombro di un edificio
        assert math.dist((x, z), c["fissi"]["PODIO"]) >= lato / 2 * math.sqrt(2) + 5.4
        for nome in ("BACHECA", "CALENDARIO", "ARCHIVIO"):
            assert math.dist((x, z), c["fissi"][nome]) >= lato / 2 * math.sqrt(2) + 1.7, nome
        assert math.dist((x, z), c["altri"]) >= lato / 2 * math.sqrt(2) + 0.7
        for (x2, z2) in lotti[i + 1:]:
            # i recinti non si toccano e la gru (anche con il braccio più lungo, scaglione 4) non arriva all'altra gru
            assert max(abs(x - x2), abs(z - z2)) > lato
            assert math.dist((x + c["gru"][0], z + c["gru"][1]), (x2 + c["gru"][0], z2 + c["gru"][1])) > c["braccio"]
    # compito 16: lo schedario dell'Archivio sta davanti alla torre Gare, fuori dagli edifici e dagli altri luoghi
    archivio = c["fissi"]["ARCHIVIO"]
    for nome, e in c["edifici"].items():
        assert math.dist(archivio, e) >= 3.2 + 0.8, nome
    assert math.dist(archivio, c["edifici"]["gare"]) < 5                       # vicino alla sua torre
    for nome in ("PODIO", "BACHECA", "CALENDARIO"):
        assert math.dist(archivio, c["fissi"][nome]) >= {"PODIO": 5.4}.get(nome, 2.4) + 1.3, nome
    # la gru sta all'angolo esterno, verso la strada (z positivo)
    assert c["gru"][1] > 0 and abs(c["gru"][0]) > lato / 4
