"""Esecuzione automatica SENZA modifiche al sistema (compito 7): pianificatore interno, recupero dei giri saltati,
stato per il cruscotto, avviso delle 26 ore, script dentro la cartella del progetto."""
import json
import re
from datetime import datetime
from pathlib import Path

import pytest

from gare import automazione as au
from gare import pianificatore as pf

BASE = Path(__file__).parent.parent


def giro(nome, inizio, esito="ok"):
    return au.UltimoGiro(nome, inizio, inizio, esito, {}, "")


# ---------------------------------------------------------------- quale giro fare

def test_giro_del_mattino_alle_6_e_recupero_se_saltato():
    ieri = {"mattina": giro("mattina", datetime(2026, 12, 1, 6, 0))}
    assert pf.giro_da_fare(datetime(2026, 12, 2, 5, 59), ieri, {}) is None        # prima delle 6
    assert pf.giro_da_fare(datetime(2026, 12, 2, 6, 0), ieri, {}) == "mattina"
    assert pf.giro_da_fare(datetime(2026, 12, 2, 10, 30), ieri, {}) == "mattina"  # PC acceso alle 10: recupero
    assert pf.giro_da_fare(datetime(2026, 12, 2, 10, 30), {}, {}) == "mattina"    # mai fatto


def test_una_volta_al_giorno_anche_se_finito_con_errori():
    oggi = {"mattina": giro("mattina", datetime(2026, 12, 2, 6, 1), esito="errori")}
    assert pf.giro_da_fare(datetime(2026, 12, 2, 9, 0), oggi, {}) is None


def test_sera_dopo_le_22_e_mattino_ha_la_precedenza():
    fatti = {"mattina": giro("mattina", datetime(2026, 12, 2, 6, 0))}
    assert pf.giro_da_fare(datetime(2026, 12, 2, 21, 59), fatti, {}) is None
    assert pf.giro_da_fare(datetime(2026, 12, 2, 22, 0), fatti, {}) == "sera"
    assert pf.giro_da_fare(datetime(2026, 12, 2, 22, 30), {}, {}) == "mattina"   # prima il mattino mancante


def test_tentativo_senza_riepilogo_si_riprova_dopo_un_ora():
    tentativi = {"mattina": datetime(2026, 12, 2, 6, 0)}
    assert pf.giro_da_fare(datetime(2026, 12, 2, 6, 30), {}, tentativi) is None
    assert pf.giro_da_fare(datetime(2026, 12, 2, 7, 1), {}, tentativi) == "mattina"


def test_prossimo_giro_per_il_cruscotto():
    fatti = {"mattina": giro("mattina", datetime(2026, 12, 2, 6, 0))}
    assert pf.prossimo_giro(datetime(2026, 12, 2, 9, 0), fatti) == ("sera", datetime(2026, 12, 2, 22, 0))
    fatti["sera"] = giro("sera", datetime(2026, 12, 2, 22, 0))
    assert pf.prossimo_giro(datetime(2026, 12, 2, 23, 0), fatti) == ("mattina", datetime(2026, 12, 3, 6, 0))
    assert pf.prossimo_giro(datetime(2026, 12, 2, 9, 0), {}) == ("mattina", datetime(2026, 12, 2, 9, 0))  # in ritardo


# ---------------------------------------------------------------- stato per il cruscotto

def test_stato_del_pianificatore_dal_battito(tmp_path):
    f = tmp_path / "pianificatore.json"
    ora = datetime(2026, 12, 2, 9, 0)
    assert not au.leggi_stato_pianificatore(f, ora).attivo                       # file assente: non attivo
    pf.Stato(1, datetime(2026, 12, 2, 8, 0), datetime(2026, 12, 2, 8, 59), None, "sera",
             datetime(2026, 12, 2, 22, 0)).salva(f)
    s = au.leggi_stato_pianificatore(f, ora)
    assert s.attivo and s.prossimo == "sera" and s.prossimo_alle == datetime(2026, 12, 2, 22, 0)
    assert not au.leggi_stato_pianificatore(f, datetime(2026, 12, 2, 9, 5)).attivo   # finestra chiusa: battito fermo


def test_ultimi_giri_dai_file_json(tmp_path):
    (tmp_path / "ultimo_giro_sera.json").write_text(json.dumps(
        {"giro": "sera", "inizio": "2026-12-01T22:00:03", "fine": "2026-12-01T22:41:10", "esito": "ok",
         "passi": {"coda_schede": 0}, "log": "x"}), encoding="utf-8-sig")  # PowerShell scrive con BOM
    (tmp_path / "ultimo_giro_mattina.json").write_text("{rovinato", encoding="utf-8")
    giri = au.leggi_ultimi_giri(tmp_path)
    assert list(giri) == ["sera"] and giri["sera"].esito == "ok" and giri["sera"].passi == {"coda_schede": 0}


def test_avviso_se_il_mattino_manca_da_piu_di_26_ore():
    ora = datetime(2026, 12, 3, 9, 0)
    assert au.avviso_mattina({"mattina": giro("mattina", datetime(2026, 12, 3, 6, 0))}, ora) is None
    assert au.avviso_mattina({"mattina": giro("mattina", datetime(2026, 12, 2, 7, 1))}, ora) is None
    testo = au.avviso_mattina({"mattina": giro("mattina", datetime(2026, 12, 2, 6, 0))}, ora)
    assert testo and "27 ore" in testo and "Avvia_gestionale.bat" in testo
    assert "mai eseguito" in au.avviso_mattina({}, ora)


# ---------------------------------------------------------------- nessuna modifica al sistema

def test_nessun_comando_che_modifica_il_sistema():
    """Regola di progetto: niente Utilità di pianificazione, registro, servizi, avvio automatico, variabili di sistema."""
    vietati = re.compile(r"schtasks|Register-ScheduledTask|ScheduledTask|New-Service|sc\.exe|reg add|"
                         r"HKCU:|HKLM:|setx|SetEnvironmentVariable|\\Startup\\|shell:startup|Set-ExecutionPolicy",
                         re.IGNORECASE)
    file = [p for p in BASE.rglob("*") if p.suffix in (".py", ".ps1", ".bat") and ".venv" not in p.parts
            and p.name != "test_automazione.py"]
    trovati = [f"{p.relative_to(BASE)}: {m.group(0)}" for p in file
               for m in vietati.finditer(p.read_text(encoding="utf-8-sig", errors="ignore"))]
    assert trovati == []
    assert not (BASE / "automazione" / "installa_pianificazione.ps1").exists()


def test_script_dentro_la_cartella_del_progetto():
    giro_ps1 = (BASE / "automazione" / "giro.ps1").read_text(encoding="utf-8-sig")
    assert "'mattina', 'sera'" in giro_ps1 and "giro.lock" in giro_ps1 and "AddDays(-$GiorniLog)" in giro_ps1
    assert ".venv\\Scripts\\python.exe" in giro_ps1 and "Split-Path -Parent $PSScriptRoot" in giro_ps1
    assert (BASE / "automazione" / "giro.ps1").read_bytes().startswith(b"\xef\xbb\xbf")   # PowerShell 5.1 e UTF-8
    bat = (BASE / "Avvia_gestionale.bat").read_bytes()
    assert b"\r\n" in bat and bat.isascii()
    testo = bat.decode("ascii")
    assert 'cd /d "%~dp0"' in testo and "-m gare.pianificatore" in testo and "streamlit run gestionale.py" in testo
    assert "--server.address localhost" in testo and "http://localhost:8501/gioco" in testo      # compito 12
    demo = (BASE / "Avvia_demo.bat").read_bytes()
    assert b"\r\n" in demo and demo.isascii()
    demo = demo.decode("ascii")
    assert "set MODALITA_DEMO=1" in demo and "streamlit run gestionale.py" in demo and "--server.port 8502" in demo
    assert "http://localhost:8502/gioco" in demo and "gare.pianificatore" not in demo


# ---------------------------------------------------------------- compito 15: niente seconda copia del modello

def _modello_caricato(elenco: str, modello: str) -> bool:
    import re
    import shutil
    import subprocess

    ps = shutil.which("powershell") or shutil.which("powershell.exe")
    if ps is None:
        pytest.skip("serve PowerShell")
    testo = (BASE / "automazione" / "giro.ps1").read_text(encoding="utf-8-sig")
    funzione = re.search(r"function Modello-Caricato.*?\n}\n", testo, re.S).group(0)
    script = funzione + f"\nif (Modello-Caricato @'\n{elenco}\n'@ '{modello}') {{ 'SI' }} else {{ 'NO' }}\n"
    import base64
    codificato = base64.b64encode(script.encode("utf-16-le")).decode()
    r = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-EncodedCommand", codificato], capture_output=True,
                       text=True, timeout=60)
    return r.stdout.strip().splitlines()[-1] == "SI"


def test_modello_gia_caricato_si_riusa():
    m = "qwen/qwen3-4b-2507"
    assert _modello_caricato('[{"identifier": "qwen/qwen3-4b-2507", "modelKey": "qwen/qwen3-4b-2507"}]', m)
    assert _modello_caricato('[{"identifier": "qwen/qwen3-4b-2507:2", "modelKey": "altro"}]', m)
    assert not _modello_caricato("[]", m)
    assert not _modello_caricato('[{"identifier": "qwen/qwen3-8b", "modelKey": "qwen/qwen3-8b"}]', m)
    assert not _modello_caricato("non è json", m)
    giro = (BASE / "automazione" / "giro.ps1").read_text(encoding="utf-8-sig")
    assert giro.index("ps --json") < giro.index("load $modello")
