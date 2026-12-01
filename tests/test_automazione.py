"""Esecuzione automatica (compito 7): lettura delle attività, ultimi giri, avviso delle 26 ore, script PowerShell."""
import json
from datetime import datetime
from pathlib import Path

from gare import automazione as au

BASE = Path(__file__).parent.parent


def test_attivita_lette_dal_json_di_powershell():
    uno = au.leggi_attivita_json(json.dumps({"nome": "GestionaleING – sera", "stato": "Ready",
                                             "prossima": "2026-12-02T22:00:00", "ultima": "", "risultato": 267011}))
    assert len(uno) == 1 and uno[0].giro == "sera" and uno[0].prossima == datetime(2026, 12, 2, 22) and uno[0].ultima is None
    due = au.leggi_attivita_json(json.dumps([{"nome": "GestionaleING – mattina", "stato": "Ready", "prossima": "",
                                              "ultima": "2026-12-02T06:00:01", "risultato": 0},
                                             {"nome": "GestionaleING – sera", "stato": "Running"}]))
    assert [a.giro for a in due] == ["mattina", "sera"] and due[0].risultato == 0
    assert au.leggi_attivita_json("") == []
    assert au.Attivita("GestionaleING - mattina", "Ready", None, None, None).giro == "mattina"  # trattino normale


def test_ultimi_giri_dai_file_json(tmp_path):
    (tmp_path / "ultimo_giro_sera.json").write_text(json.dumps(
        {"giro": "sera", "inizio": "2026-12-01T22:00:03", "fine": "2026-12-01T22:41:10", "esito": "ok",
         "passi": {"coda_schede": 0}, "log": "x"}), encoding="utf-8-sig")  # PowerShell scrive con BOM
    (tmp_path / "ultimo_giro_mattina.json").write_text("{rovinato", encoding="utf-8")
    giri = au.leggi_ultimi_giri(tmp_path)
    assert list(giri) == ["sera"] and giri["sera"].esito == "ok" and giri["sera"].passi == {"coda_schede": 0}


def test_avviso_se_il_mattino_manca_da_piu_di_26_ore():
    def giro(inizio):
        return {"mattina": au.UltimoGiro("mattina", inizio, inizio, "ok", {}, "")}
    ora = datetime(2026, 12, 3, 9, 0)
    assert au.avviso_mattina(giro(datetime(2026, 12, 3, 6, 0)), ora) is None
    assert au.avviso_mattina(giro(datetime(2026, 12, 2, 7, 1)), ora) is None          # 25 ore e 59 minuti
    testo = au.avviso_mattina(giro(datetime(2026, 12, 2, 6, 0)), ora)                 # 27 ore
    assert testo and "27 ore" in testo
    assert "mai eseguito" in au.avviso_mattina({}, ora)


def test_script_powershell_coerenti_con_le_regole():
    giro = (BASE / "automazione" / "giro.ps1").read_text(encoding="utf-8-sig")
    installa = (BASE / "automazione" / "installa_pianificazione.ps1").read_text(encoding="utf-8-sig")
    assert "'mattina', 'sera'" in giro and "giro.lock" in giro and "AddDays(-$GiorniLog)" in giro
    assert ".venv\\Scripts\\python.exe" in giro and "gare.coda_schede" in giro and "'--salva', '--valuta'" in giro
    assert "-LogonType Interactive" in installa and "-RunLevel Limited" in installa       # niente password, niente admin
    assert "-StartWhenAvailable" in installa and "WakeToRun = $false" in installa
    assert "'06:00'" in installa and "'22:00'" in installa
    for nome in ("giro.ps1", "installa_pianificazione.ps1", "disinstalla_pianificazione.ps1"):
        assert (BASE / "automazione" / nome).read_bytes().startswith(b"\xef\xbb\xbf")  # BOM: PowerShell 5.1 legge l'UTF-8
