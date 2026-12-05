"""Compito 13: pulsante «Avvia ora». Lucchetto condiviso con il pianificatore, conferma, 403 in demo, eventi.
Nessun giro reale: il lancio di PowerShell è sempre simulato."""
import json
import os
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from gare import automazione
from gare import avvio_manuale as am
from gare import gioco_api as api

BASE = Path(__file__).parent.parent


@pytest.fixture
def vero(monkeypatch):
    monkeypatch.setenv("MODALITA_DEMO", "")


class Lancio:
    """Finto Popen: conta i lanci, nessun processo vero."""
    def __init__(self):
        self.volte = 0

    def __call__(self):
        self.volte += 1
        return SimpleNamespace(pid=os.getpid())     # PID vivo: il lucchetto resta valido


# ---------------------------------------------------------------- lucchetto

def test_due_avvii_ne_parte_uno(tmp_path, vero):
    blocco, lancio = tmp_path / "giro.lock", Lancio()
    assert am.avvia(lancio, blocco) == os.getpid()
    with pytest.raises(am.AvvioNonPossibile, match="in corso"):
        am.avvia(lancio, blocco)
    assert lancio.volte == 1 and am.giro_in_corso(blocco)


def test_due_clic_contemporanei_ne_parte_uno(tmp_path, vero):
    blocco, lancio, esiti = tmp_path / "giro.lock", Lancio(), []

    def clic():
        try:
            esiti.append(am.avvia(lancio, blocco))
        except am.AvvioNonPossibile:
            esiti.append(None)

    fili = [threading.Thread(target=clic) for _ in range(8)]
    for f in fili:
        f.start()
    for f in fili:
        f.join()
    assert lancio.volte == 1 and esiti.count(None) == 7


def test_giro_del_pianificatore_in_corso_blocca_il_pulsante(tmp_path, vero):
    """Stesso file di giro.ps1: se il giro pianificato ha il lucchetto con un PID vivo, l'avvio a mano non parte."""
    blocco, lancio = tmp_path / "giro.lock", Lancio()
    blocco.write_text("4242", encoding="ascii")
    with pytest.raises(am.AvvioNonPossibile):
        am.avvia(lancio, blocco, vivo=lambda pid: pid == 4242)
    assert lancio.volte == 0


def test_lucchetto_di_un_giro_interrotto_si_sostituisce(tmp_path, vero):
    blocco, lancio = tmp_path / "giro.lock", Lancio()
    blocco.write_text("999999", encoding="ascii")                 # processo che non c'è più
    assert am.avvia(lancio, blocco, vivo=lambda pid: pid == os.getpid()) == os.getpid()
    assert lancio.volte == 1 and blocco.read_text(encoding="ascii") == str(os.getpid())


def test_lucchetto_piu_vecchio_di_6_ore_non_conta(tmp_path):
    blocco = tmp_path / "giro.lock"
    blocco.write_text(str(os.getpid()), encoding="ascii")
    assert am.giro_in_corso(blocco)
    assert not am.giro_in_corso(blocco, ora=datetime.now() + timedelta(hours=7))


def test_se_powershell_non_parte_il_lucchetto_si_libera(tmp_path, vero):
    blocco = tmp_path / "giro.lock"

    def rotto():
        raise OSError("powershell.exe non trovato")

    with pytest.raises(OSError):
        am.avvia(rotto, blocco)
    assert not blocco.exists()


def test_pid_vivo():
    assert am.pid_vivo(os.getpid()) and not am.pid_vivo(0) and not am.pid_vivo(-1)


# ---------------------------------------------------------------- demo, conferma, API

def test_in_demo_non_parte(tmp_path, monkeypatch):
    monkeypatch.setenv("MODALITA_DEMO", "1")
    lancio = Lancio()
    with pytest.raises(am.AvvioNonPossibile, match="demo"):
        am.avvia(lancio, tmp_path / "giro.lock")
    assert lancio.volte == 0 and not (tmp_path / "giro.lock").exists()
    assert api.stato_giro() == {"disponibile": False, "in_corso": False, "passo": None, "ultimo": None}
    with pytest.raises(api.RichiestaNonValida) as e:
        api.api_avvia_giro_dati(None, {"conferma": True})
    assert e.value.stato == 403


def test_senza_conferma_non_parte(vero, monkeypatch):
    lanci = []
    monkeypatch.setattr(am, "avvia", lambda: lanci.append(1) or 1234)
    for corpo in ({}, {"conferma": False}, {"conferma": "sì"}):
        with pytest.raises(api.RichiestaNonValida, match="conferma") as e:
            api.api_avvia_giro_dati(None, corpo)
        assert e.value.stato == 400
    assert lanci == []
    assert api.api_avvia_giro_dati(None, {"conferma": True})["avviato"] is True and lanci == [1]


def test_giro_in_corso_409(vero, monkeypatch):
    def occupato():
        raise am.AvvioNonPossibile("Giro in corso: aspetta che finisca")

    monkeypatch.setattr(am, "avvia", occupato)
    with pytest.raises(api.RichiestaNonValida) as e:
        api.api_avvia_giro_dati(None, {"conferma": True})
    assert e.value.stato == 409


def test_conferma_con_coda_e_tetti_residui():
    spesa = SimpleNamespace(piano="pagamento", tetti={"giorno": 1.0, "settimana": None, "mese": 5.0},
                            spese_eur={"giorno": 0.4, "settimana": 0.9, "mese": 5.2})
    c = api.conferma_giro(3, spesa)
    assert c["coda"] == 3 and c["residui"] == {"giorno": 0.6, "settimana": None, "mese": 0.0}
    assert c["tetti_superati"] == ["mese"] and "si fermerà" in c["avviso"]
    assert api.conferma_giro(0, SimpleNamespace(piano="pagamento", tetti={"mese": 5.0}, spese_eur={"mese": 1.0}))["avviso"] is None


# ---------------------------------------------------------------- avanzamento ed eventi

def test_avanzamento_dal_file_di_giro_ps1(tmp_path):
    blocco, corso = tmp_path / "giro.lock", tmp_path / "giro_in_corso.json"
    assert am.leggi_avanzamento(corso, blocco) is None                       # nessun giro
    blocco.write_text(str(os.getpid()), encoding="ascii")
    corso.write_text("﻿" + json.dumps({"giro": "manuale", "modo": "manuale", "inizio": "2026-12-05T10:00:00",
                                            "passo": "coda_schede", "ora": "2026-12-05T10:05:00"}), encoding="utf-8")
    a = am.leggi_avanzamento(corso, blocco)
    assert (a.giro, a.passo, a.ora) == ("manuale", "coda_schede", datetime(2026, 12, 5, 10, 5))


def test_ultimo_giro_manuale_letto_con_il_modo(tmp_path):
    (tmp_path / "ultimo_giro_manuale.json").write_text(json.dumps(
        {"giro": "manuale", "modo": "manuale", "inizio": "2026-12-05T10:00:00", "fine": "2026-12-05T10:20:00",
         "esito": "errori", "passi": {"ricerca": 0, "coda_schede": 1}, "log": "x"}), encoding="utf-8-sig")
    (tmp_path / "ultimo_giro_sera.json").write_text(json.dumps(
        {"giro": "sera", "inizio": "2026-12-04T22:00:00", "fine": "2026-12-04T22:30:00", "esito": "ok",
         "passi": {}, "log": "x"}), encoding="utf-8")
    giri = automazione.leggi_ultimi_giri(tmp_path)
    assert giri["manuale"].modo == "manuale" and giri["sera"].modo == "automatico"


def test_eventi_del_giro(vero):
    d = {"oggi": date(2026, 12, 5), "gare": [], "schede": {}, "decisioni": {},
         "ultima": SimpleNamespace(finita=datetime(2026, 12, 5, 10, 3), trovati=40, nuovi=6, errore=None)}
    giri = {"manuale": automazione.UltimoGiro("manuale", datetime(2026, 12, 5, 9), datetime(2026, 12, 5, 9, 40),
                                              "errori", {"ricerca": 0, "coda_schede": 1}, "x", "manuale"),
            "sera": automazione.UltimoGiro("sera", datetime(2026, 12, 4, 22), datetime(2026, 12, 4, 22, 30), "ok",
                                           {"coda_schede": 0}, "x")}
    avanz = am.Avanzamento("manuale", "manuale", datetime(2026, 12, 5, 10), "coda_schede", datetime(2026, 12, 5, 10, 5))
    testi = [e["testo"] for e in api.eventi(d, {}, giri=giri, avanzamento=avanz)]
    assert testi == ["Giro manuale (Avvia ora) in corso · coda delle schede", "Ricerca TED: 40 trovati, 6 nuovi",
                     "Giro manuale (Avvia ora) finito · errori (coda_schede)", "Giro della sera finito · ok"]


def test_giro_ps1_ha_il_giro_manuale_e_il_lucchetto_condiviso():
    testo = (BASE / "automazione" / "giro.ps1").read_text(encoding="utf-8-sig")
    assert "'mattina', 'sera', 'manuale'" in testo and "[switch]$BloccoPreso" in testo
    assert "(Test-Path $Blocco) -and -not $BloccoPreso" in testo and "giro_in_corso.json" in testo
    assert "Remove-Item $InCorso" in testo and "modo   = $Modo" in testo
    assert am.FILE_BLOCCO.name == "giro.lock" and am.FILE_BLOCCO.parent == automazione.CARTELLA_LOGS


# ---------------------------------------------------------------- vista classica (AppTest del solo pulsante)

def _pagina_pulsante():
    from gare.pannello_giro import pulsante_avvia_ora
    pulsante_avvia_ora()


@pytest.fixture
def giro_finto(monkeypatch, vero):
    lanci = []
    stato = {"in_corso": False}
    monkeypatch.setattr(api, "stato_giro", lambda: {"disponibile": True, "in_corso": stato["in_corso"],
                                                     "passo": {"nome": "coda delle schede"} if stato["in_corso"] else None,
                                                     "ultimo": None})
    monkeypatch.setattr(api, "api_giro_dati", lambda: {"conferma": api.conferma_giro(
        4, SimpleNamespace(piano="gratuito", tetti={"giorno": 1.0, "mese": None}, spese_eur={"giorno": 0.25, "mese": 2.0}))})
    monkeypatch.setattr(am, "avvia", lambda: lanci.append(1) or 1234)
    return lanci, stato


def test_vista_classica_chiede_conferma_prima_di_partire(giro_finto):
    from streamlit.testing.v1 import AppTest

    lanci, _ = giro_finto
    app = AppTest.from_function(_pagina_pulsante, default_timeout=30).run()
    assert [b.label for b in app.button] == ["▶️ Avvia ora"]
    app.button[0].click().run()                                   # primo clic: solo la conferma
    assert lanci == [] and "Schede in coda: **4**" in app.info[0].value and "giorno: 0.75 €" in app.info[0].value
    assert [b.label for b in app.button] == ["Avvia il giro", "Annulla"]
    app.button[1].click().run()                                   # annulla: non parte
    assert lanci == [] and [b.label for b in app.button] == ["▶️ Avvia ora"]
    app.button[0].click().run()
    app.button[0].click().run()                                   # conferma: parte una volta
    assert lanci == [1] and "Giro avviato" in app.success[0].value


def test_vista_classica_pulsante_disattivato_durante_un_giro(giro_finto):
    from streamlit.testing.v1 import AppTest

    lanci, stato = giro_finto
    stato["in_corso"] = True
    app = AppTest.from_function(_pagina_pulsante, default_timeout=30).run()
    assert [(b.label, b.disabled) for b in app.button] == [("⏳ giro in corso", True)] and lanci == []


# ---------------------------------------------------------------- compito 15: numeri e riquadro di fine giro

def test_numeri_del_giro_dalla_finestra_del_giro():
    from datetime import datetime

    from gare import cruscotto_dati as dati

    class C:
        def __init__(self):
            self.sql = []

        def execute(self, sql, p=None):
            self.sql.append((sql, p))
            if "to_regclass" in sql:
                r = ("x",)
            elif "FROM esecuzioni" in sql:
                r = (2, 41)
            elif "FROM schede_gara" in sql:
                r = (1, 1)
            elif "FROM chiamate_api" in sql:
                r = (0.1234,)
            else:
                r = None
            righe = [("scaricati", 1), ("da_caricare_a_mano", 3)] if "FROM raccolte" in sql else []
            return type("R", (), {"fetchone": lambda s: r, "fetchall": lambda s: righe})()

    c = C()
    n = dati.numeri_giro(c, datetime(2026, 1, 1, 13, 0), datetime(2026, 1, 1, 13, 20))
    assert n == {"bandi_nuovi": 2, "trovati": 41, "raccolte": {"scaricati": 1, "da_caricare_a_mano": 3},
                 "schede_fatte": 1, "schede_da_fare": 1, "spesa_eur": 0.1234}
    assert all(p[0].tzinfo is not None for s, p in c.sql if "BETWEEN" in s)          # finestra con il fuso
    assert dati.righe_numeri_giro(n) == ["Bandi nuovi: 2 (su 41 trovati su TED)",
                                         "Documenti raccolti: 1 gara · da caricare a mano: 3",
                                         "Schede fatte: 1 · rimaste da fare: 1", "Spesa del giro: 0,12 €"]


def test_numeri_del_giro_con_lo_scarto_degli_orologi():
    """Giro manuale del 5/12 (16:40:32-16:45:13 sul PC): la seconda scheda il database la registra 1 s dopo la fine
    del giro. Con il margine si contano tutte e due; la gara solo messa in coda non è una raccolta (test_raccoglitore)."""
    from datetime import datetime, timedelta

    from gare import cruscotto_dati as dati

    inizio, fine = datetime(2000, 1, 1, 16, 40, 32).astimezone(), datetime(2000, 1, 1, 16, 45, 13).astimezone()
    schede = [fine - timedelta(minutes=2), fine + timedelta(seconds=1, milliseconds=180)]   # orari di PROVA

    class C:
        def execute(self, sql, p=None):
            if "to_regclass" in sql:
                r = ("x",)
            elif "FROM schede_gara" in sql:
                r = (sum(p[0] <= s <= p[1] for s in schede), 0)
            else:
                r = (0, 0)
            return type("R", (), {"fetchone": lambda s: r, "fetchall": lambda s: []})()

    n = dati.numeri_giro(C(), inizio, fine)
    assert n["schede_fatte"] == 2
    assert dati.MARGINE_OROLOGI <= timedelta(minutes=5)                             # mai righe di un altro giro


def test_riquadro_fine_giro_nella_vista_classica():
    from streamlit.testing.v1 import AppTest

    def app():
        from datetime import datetime, timedelta

        from gare.pannello_giro import riquadro_fine_giro
        ora = datetime.now().astimezone()
        u = {"giro": "manuale", "esito": "ok", "fine": (ora - timedelta(minutes=1)).isoformat(),
             "numeri": {"righe": ["Bandi nuovi: 0 (PROVA)"]}}
        riquadro_fine_giro(u)
        riquadro_fine_giro(u | {"esito": "errore", "numeri": None})
        riquadro_fine_giro(u | {"fine": (ora - timedelta(hours=30)).isoformat()})     # vecchio: niente
        riquadro_fine_giro(None)

    at = AppTest.from_function(app).run()
    assert not at.exception
    assert len(at.success) == 1 and "Giro manuale (Avvia ora) finito" in at.success[0].value
    assert "Bandi nuovi: 0 (PROVA)" in at.success[0].value
    assert len(at.error) == 1 and "con errori" in at.error[0].value and "non si leggono" in at.error[0].value
