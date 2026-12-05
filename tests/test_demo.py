"""Compito 8: modalità demo (nessuna chiamata esterna) e dati demo stabili. Nessuna rete, nessun database."""
import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from gare import carica_demo as cd
from gare import demo

BASE = Path(__file__).parent.parent


@pytest.fixture
def in_demo(monkeypatch):
    monkeypatch.setenv("MODALITA_DEMO", "1")


def test_interruttore_della_modalita_demo(monkeypatch):
    assert not demo.attiva()
    for valore in ("1", "si", "true", "ON"):
        monkeypatch.setenv("MODALITA_DEMO", valore)
        assert demo.attiva()
    monkeypatch.setenv("MODALITA_DEMO", "0")
    assert not demo.attiva()


def test_in_demo_nessuna_chiamata_esterna(in_demo):
    from gare.fonti import ted
    from gare.llm_api import ClientGemini, ConfigGemini
    from gare.ricerca_fondo import Ricerca
    from gare.triage import Configurazione, Valutatore

    with pytest.raises(demo.VietatoInDemo, match="Gemini"):
        ClientGemini(ConfigGemini("AIza" + "x" * 35, "gemini-finto", 0, 1000, False))
    with pytest.raises(demo.VietatoInDemo, match="TED"):
        ted.cerca(["712"], giorni=1)
    with pytest.raises(demo.VietatoInDemo):
        Ricerca(comando=["non-deve-partire"]).avvia(1)
    with pytest.raises(demo.VietatoInDemo):
        Valutatore(Configurazione.da_env())


def test_pianificatore_spento_in_demo(in_demo, capsys):
    from gare import pianificatore

    pianificatore.main()
    assert "Modalità demo" in capsys.readouterr().out


def test_profilo_fittizio_in_demo(in_demo):
    from gare.cruscotto_dati import carica_profilo
    from gare.valuta_requisiti import profilo_predefinito

    profilo, nome = carica_profilo()
    assert nome == "profilo_demo_studio.toml" and "Demo" in profilo.nome
    assert profilo_predefinito() == demo.PROFILO_DEMO


def test_data_della_demo_fissa(tmp_path):
    assert demo.data_demo() == date(2026, 12, 1)
    assert demo.data_demo(tmp_path / "manca.json") == date.today()


def test_conversione_delle_righe_andata_e_ritorno():
    assert cd.a_json(datetime(2026, 12, 1, 10, 15)) == "2026-12-01T10:15:00"
    assert cd.a_json([Decimal("260665.01")]) == ["260665.01"]
    assert cd.da_json("2026-12-21", "date") == date(2026, 12, 21)
    assert cd.da_json(["260665.01"], "_numeric") == [Decimal("260665.01")]
    assert cd.da_json(["71200000"], "_text") == ["71200000"]          # i CPV restano testo
    assert cd.da_json({"a": 1}, "jsonb").obj == {"a": 1}
    assert cd.da_json(None, "date") is None


def test_la_demo_non_tocca_mai_lo_schema_public():
    with pytest.raises(ValueError, match="public"):
        cd.carica(conn=None, dati={"tabelle": {}}, schema="public")


def test_dati_demo_puliti_e_coerenti():
    dati = json.loads((BASE / "demo" / "dati_demo.json").read_text(encoding="utf-8"))
    t = dati["tabelle"]
    assert {b["id_fonte"] for b in t["bandi"]} >= set(cd.GARE)
    assert all(d["chi"] == "Demo" for d in t["decisioni"])
    assert all((d["decisione"] == "scarto") == (d["motivo_scarto"] is not None) for d in t["decisioni"])
    ids_bandi = {b["id"] for b in t["bandi"]}
    assert all(s["bando_id"] in ids_bandi for s in t["schede_gara"])
    assert {s["qualita"] for s in t["schede_gara"]} == {"piena"}
    testo = json.dumps(dati, ensure_ascii=False).lower()
    for vietato in ("paolo", "caldovino", "aiza", "gmail", "password"):
        assert vietato not in testo
    assert "documenti" not in t   # i testi dei PDF non si esportano


def test_cruscotto_in_demo_senza_database_e_senza_pulsanti_che_spendono(in_demo, monkeypatch):
    from streamlit.testing.v1 import AppTest

    from gare import db

    def nessun_database(*_, **__):
        raise db.DatabaseNonDisponibile("database di prova assente")

    monkeypatch.setattr(db, "connetti", nessun_database)
    app = AppTest.from_file(str(BASE / "cruscotto.py"), default_timeout=30).run()
    assert not app.exception
    pagina = " ".join(m.value for m in app.markdown)
    assert demo.BANNER in pagina and "01/12/2026" in pagina
    assert "##### Chiavi API" not in pagina and "Modalità demo" in pagina
    cerca = next(b for b in app.button if b.label == "Cerca gare ora")
    assert cerca.disabled
    assert not any(b.label in ("Verifica", "Salva", "Rifai con il modello principale") for b in app.button)


def test_ordine_delle_date_trovata_scheda_decisione():
    """Per ogni gara della demo: trovata → triage → scheda → sintesi → decisione, mai al contrario, e niente dopo la
    fine del giorno della demo (vale anche per ogni export futuro: lo controlla questo test sul file esportato)."""
    dati = json.loads((BASE / "demo" / "dati_demo.json").read_text(encoding="utf-8"))
    t = dati["tabelle"]
    passi = cd.passi_gara(t)
    bandi = {b["id"]: b for b in t["bandi"]}
    schede = {s["id"]: s for s in t["schede_gara"]}
    q = datetime.fromisoformat
    for x in t["valutazioni_triage"] + t["schede_gara"]:
        assert q(x["creato"]) >= passi[bandi[x["bando_id"]]["id_procedura"]]["trovata"]
        assert q(x["creato"]) >= q(bandi[x["bando_id"]]["creato"])
    for x in t["sintesi_requisiti"]:
        assert q(x["creato"]) >= q(schede[x["scheda_id"]]["creato"])
    limite = cd.fine_della_demo(dati["data_demo"])
    for d in t["decisioni"]:
        assert q(d["creato"]) > passi[d["id_procedura"]]["ultimo"], d["id_procedura"]
    tutte = [v for tab in t.values() for r in tab for k, v in r.items() if k in ("creato", "iniziata", "finita") and v]
    assert max(q(v) for v in tutte) <= limite


def test_allinea_decisioni_dopo_l_ultimo_passo_ed_entro_il_giorno():
    tab = {"bandi": [{"id": 1, "id_procedura": "P", "creato": "2026-12-01T08:00:00+00:00"}],
           "valutazioni_triage": [], "sintesi_requisiti": [],
           "schede_gara": [{"id": 7, "bando_id": 1, "creato": "2026-12-01T20:10:30+00:00"}],
           "decisioni": [{"id_procedura": "P", "creato": "2026-11-28T10:00:00+01:00"}]}
    dati = {"data_demo": "2026-12-01", "tabelle": tab}
    cd.allinea_decisioni(dati)
    assert tab["decisioni"][0]["creato"] == "2026-12-01T20:15:00+00:00"
    tab["schede_gara"][0]["creato"] = "2026-12-01T22:58:00+00:00"     # 23:58 in Italia: +5 minuti va oltre
    with pytest.raises(ValueError, match="fine del giorno"):
        cd.allinea_decisioni(dati)
