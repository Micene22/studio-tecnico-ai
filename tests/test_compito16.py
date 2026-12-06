"""Compito 16, blocco 1: log dei giri, azioni sulla chiave, profilo hardware e modello locale nelle impostazioni,
curriculum di esempio (avviso) e protezione della sintesi (il curriculum vero non va mai alle API esterne).

Niente rete: la verifica della chiave usa una funzione finta, i file stanno in tmp_path.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from gare import gioco_api as api
from gare import impostazioni as imp
from gare import segreti
from gare import valuta_requisiti as vr
from gare.gioco_api import RichiestaNonValida

BASE = Path(__file__).parent.parent
CHIAVE_FINTA = "AIzaSyFINTA-chiave-di-PROVA-0123456789"


@pytest.fixture
def impostazioni_isolate(tmp_path, monkeypatch):
    """File delle impostazioni in tmp_path e .env ignorato (contano solo le variabili messe dal test)."""
    file = tmp_path / "impostazioni.json"
    monkeypatch.setattr(imp, "FILE_IMPOSTAZIONI", file)
    monkeypatch.setattr(imp, "load_dotenv", lambda *_a, **_k: None)
    for nome in ("PROFILO_HARDWARE", "MODELLO_LOCALE", "GEMINI_MODEL", "GEMINI_PIANO_PAGAMENTO"):
        monkeypatch.delenv(nome, raising=False)
    return file


# ---------------------------------------------------------------- E3: log dei giri

def richiesta(file=None):
    return SimpleNamespace(query_params={} if file is None else {"file": file})


@pytest.fixture
def cartella_log(tmp_path):
    c = tmp_path / "logs"
    c.mkdir()
    vecchio = c / "giro_20000101_mattina.log"
    vecchio.write_text("riga (PROVA)\n", encoding="utf-8-sig")
    nuovo = c / "giro_20000102_sera.log"
    nuovo.write_text("inizio (PROVA)\n\x1b[32mverde (PROVA)\x1b[0m\nLoading 10%\nLoading 50%\nLoading 100%\n"
                     "ERRORE di PROVA\n\n----\nfine (PROVA)\r\n", encoding="utf-8-sig")
    os.utime(vecchio, (1, 1))
    (c / "pianificatore.json").write_text("{}", encoding="utf-8")       # non è un log dei giri
    (c / "giro_x.log").write_text("nome non valido", encoding="utf-8")
    return c


def test_log_elenco_solo_giri_dal_piu_recente(cartella_log):
    assert api.elenco_log(cartella_log) == ["giro_20000102_sera.log", "giro_20000101_mattina.log"]


def test_log_righe_pulite_ed_errori(cartella_log):
    r = api.api_log_dati(richiesta(), None, cartella_log)
    assert r["nome"] == "giro_20000102_sera.log"
    assert r["righe"] == ["inizio (PROVA)", "verde (PROVA)", "Loading 100%", "ERRORE di PROVA", "fine (PROVA)"]
    assert r["errori"] == [3]


def test_log_scelto_dall_elenco(cartella_log):
    assert api.api_log_dati(richiesta("giro_20000101_mattina.log"), None, cartella_log)["righe"] == ["riga (PROVA)"]


@pytest.mark.parametrize("nome", ["../.env", "pianificatore.json", "giro_x.log", "giro_20000103_sera.log",
                                  "..\\giro_20000101_mattina.log"])
def test_log_fuori_elenco_404(cartella_log, nome):
    with pytest.raises(RichiestaNonValida) as e:
        api.api_log_dati(richiesta(nome), None, cartella_log)
    assert e.value.stato == 404


def test_log_senza_cartella(tmp_path):
    assert api.api_log_dati(richiesta(), None, tmp_path / "manca") == {"file": [], "nome": None, "righe": [], "errori": []}


def test_log_bloccati_in_demo(cartella_log, monkeypatch):
    monkeypatch.setenv("MODALITA_DEMO", "1")
    with pytest.raises(RichiestaNonValida) as e:
        api.api_log_dati(richiesta(), None, cartella_log)
    assert e.value.stato == 403


def test_log_solo_le_ultime_righe():
    assert api.righe_log("\n".join(f"riga {i}" for i in range(1000)), 3) == ["riga 997", "riga 998", "riga 999"]


# ---------------------------------------------------------------- F2-F4: verifica, elimina, modello

@pytest.fixture
def chiave_salvata(impostazioni_isolate):
    segreti.salva_chiave(CHIAVE_FINTA)
    api._MODELLI_DELLA_CHIAVE.clear()
    yield
    api._MODELLI_DELLA_CHIAVE.clear()


def verifica_finta(ok=True):
    modelli = ["gemini-9.9-flash", "gemini-9.9-flash-lite", "gemini-9.9-embedding", "altro-modello"]
    return lambda chiave: (ok, "risposta di PROVA", modelli if ok else [])


def test_verifica_elenca_solo_i_modelli_adatti(chiave_salvata):
    r = api.api_chiave_dati(None, {"azione": "verifica"}, verifica=verifica_finta())
    assert r["verifica"]["ok"] and [m["nome"] for m in r["verifica"]["modelli"]] == ["gemini-9.9-flash",
                                                                                     "gemini-9.9-flash-lite"]
    assert CHIAVE_FINTA not in json.dumps(r)


def test_verifica_fallita_nessun_modello(chiave_salvata):
    r = api.api_chiave_dati(None, {"azione": "verifica"}, verifica=verifica_finta(ok=False))
    assert r["verifica"] == {"ok": False, "messaggio": "risposta di PROVA", "modelli": []}


def test_modello_solo_dopo_la_verifica(chiave_salvata, impostazioni_isolate):
    with pytest.raises(RichiestaNonValida):
        api.api_chiave_dati(None, {"azione": "modello", "modello": "gemini-9.9-flash"})
    api.api_chiave_dati(None, {"azione": "verifica"}, verifica=verifica_finta())
    with pytest.raises(RichiestaNonValida):
        api.api_chiave_dati(None, {"azione": "modello", "modello": "gemini-9.9-embedding"})   # non adatto
    assert api.api_chiave_dati(None, {"azione": "modello", "modello": "gemini-9.9-flash"})["modello"] == "gemini-9.9-flash"
    assert imp.carica().modello_gemini == "gemini-9.9-flash" and imp.carica().origini["modello_gemini"] == "impostazioni"


def test_elimina_serve_la_conferma(chiave_salvata):
    for corpo in ({"azione": "elimina"}, {"azione": "elimina", "conferma": "true"}, {"azione": "elimina", "conferma": 1}):
        with pytest.raises(RichiestaNonValida):
            api.api_chiave_dati(None, corpo)
    assert segreti.leggi_chiave() is not None
    api.api_chiave_dati(None, {"azione": "verifica"}, verifica=verifica_finta())
    r = api.api_chiave_dati(None, {"azione": "elimina", "conferma": True})
    assert r["impostata"] is False and segreti.leggi_chiave() is None and api._MODELLI_DELLA_CHIAVE == {}


def test_elimina_non_tocca_la_variabile_d_ambiente(impostazioni_isolate, monkeypatch):
    monkeypatch.setattr(segreti, "leggi_chiave", lambda: segreti.Chiave(CHIAVE_FINTA, "ambiente"))
    monkeypatch.setattr(segreti, "elimina_chiave", lambda *_: pytest.fail("non doveva eliminare"))
    with pytest.raises(RichiestaNonValida, match="variabile d'ambiente"):
        api.api_chiave_dati(None, {"azione": "elimina", "conferma": True})


def test_azioni_senza_chiave_e_azione_sconosciuta(impostazioni_isolate):
    with pytest.raises(RichiestaNonValida, match="Nessuna chiave"):
        api.api_chiave_dati(None, {"azione": "verifica"}, verifica=verifica_finta())
    segreti.salva_chiave(CHIAVE_FINTA)
    with pytest.raises(RichiestaNonValida, match="Azione non valida"):
        api.api_chiave_dati(None, {"azione": "cancella-tutto"})


def test_azioni_chiave_bloccate_in_demo(monkeypatch):
    monkeypatch.setenv("MODALITA_DEMO", "1")
    for azione in ("verifica", "elimina", "modello"):
        with pytest.raises(RichiestaNonValida) as e:
            api.api_chiave_dati(None, {"azione": azione, "conferma": True}, verifica=verifica_finta())
        assert e.value.stato == 403


# ---------------------------------------------------------------- F7: limiti del piano gratuito

def test_limiti_solo_con_piano_gratuito_e_modello(impostazioni_isolate):
    assert api.limiti_piano_gratuito(None, imp.Impostazioni(piano="pagamento", modello_gemini="gemini-9.9-flash")) is None
    assert api.limiti_piano_gratuito(None, imp.Impostazioni(piano="gratuito", modello_gemini=None)) is None


# ---------------------------------------------------------------- F9: profilo hardware e modello locale

def test_profilo_e_modello_locale_precedenza(impostazioni_isolate, monkeypatch):
    i = imp.carica()
    assert (i.profilo_hardware, i.modello_locale) == ("standard", "")
    assert i.origini["profilo_hardware"] == i.origini["modello_locale"] == "predefinito"
    monkeypatch.setenv("PROFILO_HARDWARE", "base")
    monkeypatch.setenv("MODELLO_LOCALE", "prova/modello-env")
    i = imp.carica()
    assert (i.profilo_hardware, i.modello_locale) == ("base", "prova/modello-env") and i.origini["modello_locale"] == ".env"
    impostazioni_isolate.write_text(json.dumps({"profilo_hardware": "solo_api", "modello_locale": "prova/modello-file"}),
                                    encoding="utf-8")
    i = imp.carica()
    assert (i.profilo_hardware, i.modello_locale) == ("solo_api", "prova/modello-file")
    assert i.origini["profilo_hardware"] == "impostazioni"


def test_profilo_rovinato_nel_file_vale_il_env(impostazioni_isolate, monkeypatch):
    monkeypatch.setenv("PROFILO_HARDWARE", "base")
    impostazioni_isolate.write_text(json.dumps({"profilo_hardware": "turbo"}), encoding="utf-8")
    assert imp.carica().profilo_hardware == "base"


def test_salva_non_copia_il_env_nel_file(impostazioni_isolate, monkeypatch):
    from dataclasses import replace
    monkeypatch.setenv("MODELLO_LOCALE", "prova/modello-env")
    imp.salva(replace(imp.carica(), qualita_grafica="bassa"))
    salvato = json.loads(impostazioni_isolate.read_text(encoding="utf-8"))
    assert "modello_locale" not in salvato and "profilo_hardware" not in salvato


@pytest.mark.parametrize("campo, valore", [("profilo_hardware", "turbo"), ("modello_locale", "../../x"),
                                           ("modello_locale", "a b"), ("modello_locale", "x" * 200)])
def test_salva_rifiuta_valori_non_validi(impostazioni_isolate, campo, valore):
    from dataclasses import replace
    with pytest.raises(ValueError):
        imp.salva(replace(imp.carica(), **{campo: valore}))


def test_impostazioni_dal_gioco(impostazioni_isolate, monkeypatch):
    monkeypatch.setattr(api, "api_menu_dati", lambda *_: {"impostazioni": {"ok": True}})
    api.api_impostazioni_dati(None, {"profilo_hardware": "base", "modello_locale": " prova/qwen-di-prova "})
    i = imp.carica()
    assert (i.profilo_hardware, i.modello_locale) == ("base", "prova/qwen-di-prova")
    assert i.origini["modello_locale"] == "impostazioni"
    with pytest.raises(RichiestaNonValida):
        api.api_impostazioni_dati(None, {"profilo_hardware": "turbo"})
    assert imp.carica().profilo_hardware == "base"


def test_i_lettori_usano_le_impostazioni(impostazioni_isolate, monkeypatch):
    from gare.triage import Configurazione
    impostazioni_isolate.write_text(json.dumps({"profilo_hardware": "base", "modello_locale": "prova/qwen-di-prova"}),
                                    encoding="utf-8")
    c = Configurazione.da_env()
    assert (c.modello, c.profilo_hardware) == ("prova/qwen-di-prova", "base")


def _leggi_impostazione(radice: Path, chiave: str) -> str:
    ps = shutil.which("powershell") or shutil.which("powershell.exe")
    if ps is None:
        pytest.skip("serve PowerShell")
    import base64
    testo = (BASE / "automazione" / "giro.ps1").read_text(encoding="utf-8-sig")
    funzione = re.search(r"function Leggi-Impostazione.*?\n}\n", testo, re.S).group(0)
    script = f"$Radice = '{radice}'\n{funzione}\n$v = Leggi-Impostazione '{chiave}'; if ($v) {{ \"=$v\" }} else {{ 'NULLA' }}\n"
    r = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-EncodedCommand",
                        base64.b64encode(script.encode("utf-16-le")).decode()], capture_output=True, text=True, timeout=60)
    return r.stdout.strip().splitlines()[-1]


def test_giro_legge_il_modello_dalle_impostazioni(tmp_path):
    assert _leggi_impostazione(tmp_path, "modello_locale") == "NULLA"                    # niente file
    (tmp_path / ".cruscotto").mkdir()
    file = tmp_path / ".cruscotto" / "impostazioni.json"
    file.write_text("non è json", encoding="utf-8")
    assert _leggi_impostazione(tmp_path, "modello_locale") == "NULLA"                    # file rovinato: vale il .env
    file.write_text(json.dumps({"modello_locale": "prova/qwen-di-prova"}), encoding="utf-8")
    assert _leggi_impostazione(tmp_path, "modello_locale") == "=prova/qwen-di-prova"
    giro = (BASE / "automazione" / "giro.ps1").read_text(encoding="utf-8-sig")
    assert giro.index("Leggi-Impostazione 'modello_locale'") < giro.index("Leggi-Env 'MODELLO_LOCALE'")


# ---------------------------------------------------------------- curriculum di esempio e sintesi

@pytest.fixture
def progetto(tmp_path, monkeypatch):
    """Cartella di progetto finta: l'esempio è quello vero, profilo_studio.toml si crea nei test."""
    esempio = tmp_path / "profilo_studio.example.toml"
    esempio.write_text((BASE / "profilo_studio.example.toml").read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(vr, "CARTELLA_PROGETTO", tmp_path)
    monkeypatch.setattr(vr, "PROFILO_ESEMPIO", esempio)
    return tmp_path


def test_l_esempio_e_un_profilo_completo():
    assert vr.errore_profilo(BASE / "profilo_studio.example.toml") is None


def test_senza_profilo_vero_curriculum_di_esempio(progetto):
    assert vr.profilo_predefinito() == vr.PROFILO_ESEMPIO and vr.curriculum_di_esempio()


@pytest.mark.parametrize("contenuto, perche", [("questo non è toml = = =", "non valido"),
                                               ('nome = "Studio di PROVA"\n', "")])
def test_profilo_vero_non_valido_resta_l_esempio(progetto, contenuto, perche):
    (progetto / "profilo_studio.toml").write_text(contenuto, encoding="utf-8")
    assert vr.errore_profilo(progetto / "profilo_studio.toml") is not None
    assert vr.curriculum_di_esempio()


def test_profilo_vero_valido_niente_avviso(progetto):
    vero = progetto / "profilo_studio.toml"
    vero.write_text(vr.PROFILO_ESEMPIO.read_text(encoding="utf-8"), encoding="utf-8")
    assert vr.profilo_predefinito() == vero and not vr.curriculum_di_esempio()
    assert not vr.profilo_fittizio(vero)


def test_in_demo_niente_avviso(monkeypatch):
    monkeypatch.setenv("MODALITA_DEMO", "1")
    from gare import demo
    assert vr.profilo_predefinito() == demo.PROFILO_DEMO and not vr.curriculum_di_esempio()
    assert vr.profilo_fittizio(demo.PROFILO_DEMO)


def test_avviso_nello_stato_e_nel_gioco(monkeypatch):
    monkeypatch.setattr(vr, "avviso_curriculum", lambda: "incompleto")
    assert api.curriculum_esempio() == "incompleto"
    js = (BASE / "vetrina" / "gioco.js").read_text(encoding="utf-8")
    assert "Curriculum di esempio: gli esiti non sono quelli del tuo studio. Inseriscilo in 🏢 Studio." in js
    assert "Curriculum incompleto: gli esiti dei requisiti non sono affidabili. Completalo in 🏢 Studio." in js
    assert "AVVISO_CV(stato?.curriculum_esempio)" in js and js.count("AVVISO_CV(f.curriculum_esempio)") == 2


ESEMPIO_TESTO = (BASE / "profilo_studio.example.toml").read_text(encoding="utf-8")


@pytest.mark.parametrize("contenuto, atteso", [
    (None, "esempio"),                                                         # nessun file
    ("questo non è toml = = =", "esempio"),                                    # rovinato
    ('nome = "Studio di PROVA"\n', "esempio"),                                 # senza la ricerca
    ('nome = "Studio di PROVA"\ncpv = ["712"]\n', "incompleto"),               # solo la ricerca (dal pannello Studio)
    (ESEMPIO_TESTO.split("[fatturato]")[0] + ESEMPIO_TESTO[ESEMPIO_TESTO.index("[organico]"):], "incompleto"),  # niente fatturato
    (ESEMPIO_TESTO.split("[[servizi]]")[0], "incompleto"),                     # niente servizi
    (ESEMPIO_TESTO, None),                                                     # completo
])
def test_avviso_curriculum_anche_se_il_file_esiste(progetto, contenuto, atteso):
    """Ritocco del PM: l'avviso non sparisce solo perché profilo_studio.toml esiste; senza fatturato o servizi gli
    esiti diventerebbero «Non posso» e sembrerebbero veri."""
    if contenuto is not None:
        (progetto / "profilo_studio.toml").write_text(contenuto, encoding="utf-8")
    assert vr.avviso_curriculum() == atteso
    # l'esempio si usa SOLO nel caso «esempio»: col file vero, anche incompleto, mai i dati inventati
    attesa = vr.PROFILO_ESEMPIO if atteso == "esempio" else progetto / "profilo_studio.toml"
    assert vr.profilo_predefinito() == attesa
