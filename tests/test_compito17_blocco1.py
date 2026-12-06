"""Compito 17, blocco 1: checklist della Domanda dalla scheda del disciplinare. Niente rete, database finto."""
import re
from contextlib import contextmanager
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from gare import checklist as ck
from gare import gioco_api as api

OGGI = date(2026, 12, 6)
FONTE = {"documento": "A", "pagina": 12, "citazione": "frase di PROVA"}


def gara(scadenza=date(2026, 12, 20), id_=7):
    return SimpleNamespace(id_procedura="p1", id_fonte="000001-2099", titolo="Gara di PROVA", id=id_, scadenza=scadenza)


def scheda(**sc):
    base = {"offerta": {"valore": "2026-12-20 12:00", "fonte": FONTE}, "chiarimenti": {"valore": None, "fonte": None},
            "chiarimenti_relativo": {"giorni_prima_offerta": 10, "fonte": FONTE | {"pagina": 3}},
            "sopralluogo_obbligatorio": {"valore": True, "fonte": FONTE | {"pagina": 5}},
            "sopralluogo_entro": {"valore": None, "fonte": None}, "sopralluogo_relativo": {"giorni_prima_offerta": None}}
    return {"bando_id": 7, "calcoli": {"chiarimenti_calcolata": "2026-12-10"},
            "scheda": {"scadenze": base | sc, "documenti_richiesti": [
                {"testo": "DGUE compilato", "fonte": FONTE}, {"testo": "  dgue   COMPILATO ", "fonte": FONTE},
                {"testo": "PassOE", "fonte": None}, {"testo": "", "fonte": None}]}}


def test_voci_dalla_scheda_con_le_date_dello_scadenziario():
    voci = {v.chiave: v for v in ck.voci_della_gara(gara(), scheda())}
    assert list(voci)[:3] == ["scadenza:chiarimenti", "scadenza:sopralluogo", "scadenza:offerta"]
    ch = voci["scadenza:chiarimenti"]
    assert ch.scadenza == date(2026, 12, 10) and "p. 3" in ch.origine and "calcolata dal codice" in ch.origine
    so = voci["scadenza:sopralluogo"]                      # obbligatorio ma senza data: voce con l'avviso
    assert so.scadenza is None and "data non trovata" in so.avviso_data
    of = voci["scadenza:offerta"]
    assert (of.scadenza, of.ora, of.origine) == (date(2026, 12, 20), "12:00", "scheda, doc. A p. 12")
    documenti = [v for v in voci.values() if v.tipo == "documento"]
    assert [v.testo for v in documenti] == ["Preparare: DGUE compilato", "Preparare: PassOE"]       # doppioni e vuoti fuori
    assert all(v.scadenza == date(2026, 12, 20) for v in documenti)
    assert voci[ck.chiave_documento("DGUE compilato")].citazione == "frase di PROVA"


def test_senza_scheda_solo_l_offerta_da_ted_e_niente_sopralluogo_se_non_obbligatorio():
    [v] = ck.voci_della_gara(gara(), None)
    assert (v.chiave, v.scadenza, v.origine) == ("scadenza:offerta", date(2026, 12, 20), "TED")
    voci = ck.voci_della_gara(gara(), scheda(sopralluogo_obbligatorio={"valore": False, "fonte": None}))
    assert "scadenza:sopralluogo" not in {v.chiave for v in voci}


def test_rettifica_dopo_la_scheda_vale_la_data_ted():
    v = next(v for v in ck.voci_della_gara(gara(date(2026, 12, 27), id_=8), scheda()) if v.chiave == "scadenza:offerta")
    assert v.scadenza == date(2026, 12, 27) and v.origine.startswith("TED")


def riga(chiave, fatto=False, **altro):
    return {"chiave": chiave, "fatto": fatto, "nota": "", "testo": None, "scadenza": None, "tolta": False,
            "chi": "Titolare", "creato": datetime(2026, 12, 6, 10)} | altro


def test_stato_dall_ultima_riga_e_voci_a_mano():
    righe = [riga("scadenza:offerta", True), riga("scadenza:offerta", False, nota="rifare"),
             riga("mano:aa", testo="Ritirare la polizza (PROVA)", scadenza=date(2026, 12, 9)), riga("mano:aa", True),
             riga("mano:bb", testo="Tolta"), riga("mano:bb", tolta=True),
             riga("doc:000000000000", True),                   # spuntata, non più nella scheda: va in fondo
             riga("doc:000000000001", False)]                  # né spunta né nota: si ignora
    voci = ck.applica(ck.voci_della_gara(gara(), None), righe)
    assert [(v.chiave, v.fatto, v.nota) for v in voci] == [("scadenza:offerta", False, "rifare"), ("mano:aa", True, ""),
                                                         ("doc:000000000000", True, "")]
    assert voci[2].tipo == "precedente" and voci[2].testo
    assert voci[1].testo == "Ritirare la polizza (PROVA)" and voci[1].scadenza == date(2026, 12, 9)


def test_urgenze_avvisi_e_riassunto():
    voci = [ck.Voce("mano:a", "a", "mano", date(2026, 12, 7)), ck.Voce("mano:b", "b", "mano", date(2026, 12, 13)),
            ck.Voce("mano:c", "c", "mano", date(2026, 12, 14)), ck.Voce("mano:d", "d", "mano", date(2026, 12, 5)),
            ck.Voce("mano:e", "e", "mano", date(2026, 12, 7), fatto=True), ck.Voce("mano:f", "f", "mano")]
    assert [v.urgenza(OGGI) for v in voci] == ["rossa", "ambra", "normale", "passata", None, None]
    assert [v.chiave for v in ck.avvisi(voci, OGGI)] == ["mano:a", "mano:b"]
    assert ck.riassunto(voci, OGGI) == {"totale": 6, "fatte": 1, "urgenti": 2, "rosse": 1,
                                         "precedenti": 0}


def test_avvisi_solo_per_le_gare_in_partecipo():
    gare = [gara(date(2026, 12, 8)), SimpleNamespace(id_procedura="p2", id_fonte="000002-2099", titolo="Altra (PROVA)",
                                                     id=9, scadenza=date(2026, 12, 8))]
    decisioni = {"p1": SimpleNamespace(decisione="partecipo"), "p2": SimpleNamespace(decisione="da_approfondire")}
    [c] = ck.tutte(gare, decisioni, {}, {})
    assert c.id_procedura == "p1" and [v.chiave for v in ck.avvisi(c.voci, OGGI)] == ["scadenza:offerta"]
    d = {"oggi": OGGI, "checklist": [c]}
    [a] = api.avvisi_checklist(d)
    assert a["urgenza"] == "rossa" and a["giorni"] == 2 and a["testo"] == "Presentare l'offerta"


VOCI = [ck.Voce("scadenza:offerta", "Presentare l'offerta", "scadenza"), ck.Voce("mano:aa", "A mano", "mano"),
        ck.Voce("doc:000000000001", "Preparare: DGUE vecchio", "precedente", fatto=True, nota="fatto (PROVA)")]


@pytest.mark.parametrize("corpo, parola", [
    ({"azione": "spunta", "chiave": "scadenza:offerta", "fatto": "sì"}, "vero o falso"),
    ({"azione": "spunta", "chiave": "doc:000000000001", "fatto": True}, "non trovata"),     # le precedenti non si spuntano
    ({"azione": "ricollega", "chiave": "scadenza:offerta", "verso": "mano:aa"}, "scheda precedente"),
    ({"azione": "ricollega", "chiave": "doc:000000000001", "verso": "doc:000000000001"}, "Scegli una voce"),
    ({"azione": "ricollega", "chiave": "doc:000000000001"}, "Scegli una voce"),
    ({"azione": "archivia", "chiave": "mano:aa"}, "scheda precedente"),
    ({"azione": "spunta", "chiave": "doc:123456789abc", "fatto": True}, "non trovata"),
    ({"azione": "spunta", "chiave": "'; DROP TABLE checklist; --", "fatto": True}, "non trovata"),
    ({"azione": "togli", "chiave": "scadenza:offerta"}, "non si tolgono"),
    ({"azione": "aggiungi", "testo": "   "}, "obbligatorio"),
    ({"azione": "aggiungi", "testo": "x" * 301}, "al massimo"),
    ({"azione": "aggiungi", "testo": "x", "scadenza": "06/12/2026"}, "data non valida"),
    ({"azione": "aggiungi", "testo": "x", "scadenza": "2035-01-01"}, "intervallo"),
    ({"azione": "boh"}, "non trovata"),
])
def test_modifiche_non_valide(corpo, parola):
    with pytest.raises(ck.VoceNonValida, match=parola):
        ck.modifica(corpo, VOCI, OGGI)


def test_modifiche_valide():
    [r] = ck.modifica({"azione": "spunta", "chiave": "scadenza:offerta", "fatto": True, "nota": "  inviata  PEC "},
                      VOCI, OGGI)
    assert r == {"chiave": "scadenza:offerta", "fatto": True, "nota": "inviata PEC", "testo": "Presentare l'offerta",
                 "scadenza": None, "tolta": False}                       # il testo resta, se la scheda cambia
    [n] = ck.modifica({"azione": "aggiungi", "testo": "Polizza", "scadenza": "2026-12-10"}, VOCI, OGGI)
    assert re.fullmatch(r"mano:[0-9a-f]{12}", n["chiave"]) and n["scadenza"] == date(2026, 12, 10)
    assert ck.modifica({"azione": "togli", "chiave": "mano:aa"}, VOCI, OGGI)[0]["tolta"] is True
    assert ck.modifica({"azione": "spunta", "chiave": "mano:aa", "fatto": True}, VOCI, OGGI)[0]["testo"] is None


def test_migrazione_solo_righe_nuove_e_chiavi_controllate():
    sql = (api.CARTELLA_PROGETTO / "migrazioni" / "012_checklist.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE checklist" in sql and "ROW LEVEL SECURITY" in sql and "chiave ~ '^(scadenza|doc|mano)" in sql
    for chiave in ("scadenza:offerta", ck.chiave_documento("DGUE"), "mano:0a1b2c3d4e5f"):
        assert ck.CHIAVE.fullmatch(chiave)


# ---------------------------------------------------------------- API con un database finto

class Conn:
    def __init__(self):
        self.righe = []
        self.sql = []

    def execute(self, sql, parametri=()):
        self.sql.append(sql)
        if sql.startswith("SELECT to_regclass"):
            return SimpleNamespace(fetchone=lambda: ("checklist",))
        if sql.startswith("INSERT INTO checklist"):
            self.righe.append(parametri)
            return SimpleNamespace()
        if "FROM checklist" in sql:
            return SimpleNamespace(fetchall=lambda: [(p[1], p[2], p[3], p[4], p[5], p[6], p[7], p[8],
                                                       datetime(2026, 12, 6, 10, i)) for i, p in enumerate(self.righe)])
        raise AssertionError(sql)

    def commit(self):
        pass


@pytest.fixture
def finto(monkeypatch):
    conn = Conn()

    @contextmanager
    def connetti(*_, **__):
        yield conn

    monkeypatch.setattr(api.db, "connetti", connetti)
    monkeypatch.setattr(api.db, "applica_migrazioni", lambda c: [])
    monkeypatch.setattr(api.dati, "leggi_gare", lambda c: [gara()])
    monkeypatch.setattr(api.dati, "leggi_schede_ultime", lambda c: {"p1": scheda()})
    monkeypatch.setattr(api.dec, "storico", lambda c, f, i: [SimpleNamespace(decisione="partecipo")])
    monkeypatch.setattr(api.dec, "nome_utente", lambda: "Titolare")
    monkeypatch.setattr(api, "oggi", lambda: OGGI)
    return conn


def test_api_spunta_e_aggiungi(finto):
    post = SimpleNamespace(method="POST")
    r = api.api_checklist_dati(post, {"id_procedura": "p1", "chiave": "scadenza:offerta", "fatto": True})
    assert next(v for v in r["voci"] if v["chiave"] == "scadenza:offerta")["fatto"] is True
    assert r["partecipo"] and r["con_scheda"] and r["riassunto"]["fatte"] == 1
    r = api.api_checklist_dati(post, {"id_procedura": "p1", "azione": "aggiungi", "testo": "Polizza (PROVA)"})
    assert r["voci"][-1]["testo"] == "Polizza (PROVA)" and r["voci"][-1]["tipo"] == "mano"
    assert [p[2] for p in finto.righe][0] == "scadenza:offerta" and all(p[0] == "TED" for p in finto.righe)
    with pytest.raises(api.RichiestaNonValida, match="non trovata"):
        api.api_checklist_dati(post, {"id_procedura": "p1", "chiave": "mano:ffffffffffff", "fatto": True})
    with pytest.raises(api.RichiestaNonValida):
        api.api_checklist_dati(post, {"id_procedura": "non-esiste", "chiave": "scadenza:offerta", "fatto": True})
    r = api.api_checklist_dati(SimpleNamespace(method="GET", query_params={"id": "p1"}), {})
    assert r["riassunto"]["totale"] == 6 and r["riassunto"]["precedenti"] == 0
    assert not any(s.startswith(("UPDATE", "DELETE")) for s in finto.sql)          # mai modifiche o cancellazioni


def test_rotta_protetta():
    codice = (api.CARTELLA_PROGETTO / "gestionale.py").read_text(encoding="utf-8")
    assert 'Route("/api/checklist", api.api_checklist, methods=["GET", "POST"])' in codice
    assert api.api_checklist.__wrapped__ is api.api_checklist_dati


# ---------------------------------------------------------------- scheda rifatta: niente spunte che spariscono

def test_scheda_rifatta_le_spunte_restano_in_dalla_scheda_precedente():
    vecchia = scheda()
    k_dgue = ck.chiave_documento("DGUE compilato")
    righe = [riga(k_dgue, True, testo="Preparare: DGUE compilato", nota="caricato (PROVA)"),
             riga(ck.chiave_documento("PassOE"), False, testo="Preparare: PassOE"),          # né spunta né nota: si perde
             riga("scadenza:sopralluogo", True, testo="Fare il sopralluogo obbligatorio")]
    assert all(v.tipo != "precedente" for v in ck.applica(ck.voci_della_gara(gara(), vecchia), righe))
    nuova = scheda(sopralluogo_obbligatorio={"valore": False, "fonte": None})
    nuova["scheda"]["documenti_richiesti"] = [{"testo": "DGUE in formato elettronico", "fonte": FONTE}]
    voci = ck.applica(ck.voci_della_gara(gara(), nuova), righe)
    prec = {v.chiave: v for v in voci if v.tipo == "precedente"}
    assert set(prec) == {k_dgue, "scadenza:sopralluogo"}
    assert prec[k_dgue].testo == "Preparare: DGUE compilato" and prec[k_dgue].fatto and prec[k_dgue].nota == "caricato (PROVA)"
    assert prec["scadenza:sopralluogo"].testo == "Fare il sopralluogo obbligatorio"
    assert voci[-2:] == [v for v in voci if v.tipo == "precedente"]                  # in fondo
    assert ck.riassunto(voci, OGGI)["precedenti"] == 2 and ck.riassunto(voci, OGGI)["totale"] == len(voci) - 2
    assert not any(v.tipo == "precedente" for v in ck.avvisi(voci, OGGI))

    # ricollegare: la voce nuova prende spunta e nota, la vecchia esce (la riga resta, archiviata)
    nuova_dgue = ck.chiave_documento("DGUE in formato elettronico")
    righe_nuove = ck.modifica({"azione": "ricollega", "chiave": k_dgue, "verso": nuova_dgue}, voci, OGGI)
    assert [r["chiave"] for r in righe_nuove] == [nuova_dgue, k_dgue]
    assert righe_nuove[0]["fatto"] and righe_nuove[0]["nota"] == "caricato (PROVA)" and righe_nuove[1]["tolta"]
    righe += [riga(**r) for r in righe_nuove]
    voci = ck.applica(ck.voci_della_gara(gara(), nuova), righe)
    assert next(v for v in voci if v.chiave == nuova_dgue).fatto
    assert [v.chiave for v in voci if v.tipo == "precedente"] == ["scadenza:sopralluogo"]

    # archiviare
    righe += [riga(**r) for r in ck.modifica({"azione": "archivia", "chiave": "scadenza:sopralluogo"}, voci, OGGI)]
    assert not [v for v in ck.applica(ck.voci_della_gara(gara(), nuova), righe) if v.tipo == "precedente"]
    # se la scheda torna a riportarla, la voce ritrova spunta e nota
    tornata = ck.applica(ck.voci_della_gara(gara(), vecchia), righe)
    assert next(v for v in tornata if v.chiave == "scadenza:sopralluogo").fatto


@pytest.mark.parametrize("valore, attesa", [
    ("1% dell'importo (PROVA)", True), ("non richiesta", False), ("Non è richiesta", False), (None, False)])
def test_garanzia_provvisoria_dal_campo_garanzie(valore, attesa):
    s = scheda()
    s["scheda"]["garanzie"] = {"provvisoria": {"valore": valore, "fonte": FONTE}}
    testi = [v.testo for v in ck.voci_della_gara(gara(), s)]
    assert any(t.startswith("Preparare: Garanzia provvisoria") for t in testi) is attesa
    s["scheda"]["documenti_richiesti"].append({"testo": "Cauzione provvisoria", "fonte": FONTE})     # c'è già: niente doppione
    assert not any(t.startswith("Preparare: Garanzia provvisoria") for t in (v.testo for v in ck.voci_della_gara(gara(), s)))
