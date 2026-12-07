"""Impostazioni locali del cruscotto (.cruscotto/impostazioni.json, escluso da git).

Precedenza: file delle impostazioni -> .env (solo valore di partenza) -> predefinito.
Un campo presente nel file vale anche se è null ("nessun tetto"): così si può togliere un tetto messo nel .env.
Niente segreti qui: la chiave API sta in .cruscotto/segreti.json e la gestisce solo gare/segreti.py.
"""
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from dotenv import load_dotenv

CARTELLA_PROGETTO = Path(__file__).parent.parent
FILE_IMPOSTAZIONI = CARTELLA_PROGETTO / ".cruscotto" / "impostazioni.json"
CAMBIO_PREDEFINITO = 0.92   # da aggiornare: valore indicativo USD -> EUR
PIANI = ("gratuito", "pagamento")
QUALITA_GRAFICA = ("alta", "bassa")   # vista 3D (compito 12): bassa = niente filtri, ombre ridotte

GIORNI_AVVISO_STUDIO = 30      # compito 17, decisione del PM: avviso a 30 giorni, modificabile in Impostazioni
GIORNI_AVVISO_MASSIMO = 365


@dataclass
class Impostazioni:
    tetto_giorno_eur: float | None = None
    tetto_settimana_eur: float | None = None
    tetto_mese_eur: float | None = None
    piano: str = "gratuito"
    cambio_usd_eur: float = CAMBIO_PREDEFINITO
    modello_gemini: str | None = None   # scelto dal cruscotto; se manca vale GEMINI_MODEL del .env
    qualita_grafica: str = "alta"       # vista 3D: "alta" | "bassa"
    profilo_hardware: str = "standard"  # compito 16: dal gioco (prima solo PROFILO_HARDWARE del .env)
    modello_locale: str = ""            # compito 16: modello di LM Studio (prima solo MODELLO_LOCALE del .env)
    giorni_avviso_studio: int = GIORNI_AVVISO_STUDIO  # compito 17: avviso per DURC, polizze, iscrizioni in scadenza
    origini: dict[str, str] = field(default_factory=dict)  # campo -> 'impostazioni' | '.env' | 'predefinito'

    @property
    def piano_pagamento(self) -> bool:
        return self.piano == "pagamento"

    @property
    def cambio_da_aggiornare(self) -> bool:
        return self.origini.get("cambio_usd_eur") == "predefinito"


def _numero(testo: str | None) -> float | None:
    if testo is None or not str(testo).strip():
        return None
    try:
        valore = float(str(testo).strip().replace(",", "."))
    except ValueError:
        return None
    return valore if valore > 0 else None


def carica(file: Path | None = None) -> Impostazioni:
    file = file or FILE_IMPOSTAZIONI
    load_dotenv(CARTELLA_PROGETTO / ".env")
    dal_file: dict = {}
    if file.exists():
        try:
            dal_file = json.loads(file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            dal_file = {}  # file rovinato: si riparte da .env e predefiniti, il prossimo Salva lo riscrive

    dal_env = {
        "tetto_mese_eur": _numero(os.getenv("SPESA_API_MENSILE_MAX_EUR")),
        "cambio_usd_eur": _numero(os.getenv("CAMBIO_USD_EUR")),
        "modello_gemini": os.getenv("GEMINI_MODEL", "").strip() or None,
        "profilo_hardware": os.getenv("PROFILO_HARDWARE", "").strip() or None,
        "modello_locale": os.getenv("MODELLO_LOCALE", "").strip() or None,
        "piano": ("pagamento" if os.getenv("GEMINI_PIANO_PAGAMENTO", "").strip().lower() in {"true", "1", "si", "sì"}
                  else None),
    }
    imp, origini = Impostazioni(), {}
    for nome in ("tetto_giorno_eur", "tetto_settimana_eur", "tetto_mese_eur", "piano", "cambio_usd_eur",
                 "modello_gemini"):
        valore = dal_file.get(nome)
        if nome == "piano":
            valore = valore if valore in PIANI else None
        elif nome == "modello_gemini":
            valore = (str(valore).strip() or None) if valore else None
        elif valore is not None:
            valore = _numero(valore)
        # un tetto salvato vuoto vale ("nessun tetto"); piano, cambio e modello vuoti passano a .env o predefinito
        salvato = nome in dal_file and (valore is not None or nome.startswith("tetto_"))
        if salvato:
            setattr(imp, nome, valore)
            origini[nome] = "impostazioni"
        elif dal_env.get(nome) is not None:
            setattr(imp, nome, dal_env[nome])
            origini[nome] = ".env"
        else:
            origini[nome] = "predefinito"
    giorni = dal_file.get("giorni_avviso_studio")
    if isinstance(giorni, int) and not isinstance(giorni, bool) and 1 <= giorni <= GIORNI_AVVISO_MASSIMO:
        imp.giorni_avviso_studio = giorni                    # valore rovinato nel file: vale il predefinito
    if dal_file.get("qualita_grafica") in QUALITA_GRAFICA:
        imp.qualita_grafica = dal_file["qualita_grafica"]
    for nome in ("profilo_hardware", "modello_locale"):     # file -> .env -> predefinito
        valore = str(dal_file.get(nome) or "").strip()
        if nome == "profilo_hardware" and valore and valore not in profili_hardware():
            valore = ""                                      # valore rovinato nel file: vale il .env
        if valore:
            setattr(imp, nome, valore)
            origini[nome] = "impostazioni"
        elif dal_env.get(nome):
            setattr(imp, nome, dal_env[nome])
            origini[nome] = ".env"
        else:
            origini[nome] = "predefinito"
    imp.origini = origini
    return imp


def profili_hardware() -> tuple[str, ...]:
    from gare.router_llm import PROFILI
    return tuple(PROFILI)


MODELLO_LOCALE_VALIDO = re.compile(r"^[\w][\w.\-/:@]{0,120}$")


def salva(imp: Impostazioni, file: Path | None = None) -> None:
    file = file or FILE_IMPOSTAZIONI
    if imp.profilo_hardware not in profili_hardware():
        raise ValueError(f"profilo hardware non valido: {imp.profilo_hardware} (validi: {', '.join(profili_hardware())})")
    if imp.modello_locale and not MODELLO_LOCALE_VALIDO.match(imp.modello_locale):
        raise ValueError("nome del modello locale non valido (es. qwen/qwen3-4b-2507)")
    if imp.piano not in PIANI:
        raise ValueError(f"piano non valido: {imp.piano}")
    if imp.qualita_grafica not in QUALITA_GRAFICA:
        raise ValueError(f"qualità grafica non valida: {imp.qualita_grafica}")
    if (not isinstance(imp.giorni_avviso_studio, int) or isinstance(imp.giorni_avviso_studio, bool)
            or not 1 <= imp.giorni_avviso_studio <= GIORNI_AVVISO_MASSIMO):
        raise ValueError(f"giorni di avviso per le scadenze dello studio: da 1 a {GIORNI_AVVISO_MASSIMO}")
    if imp.cambio_usd_eur is None or imp.cambio_usd_eur <= 0:
        raise ValueError("il cambio USD -> EUR deve essere maggiore di zero")
    for nome in ("tetto_giorno_eur", "tetto_settimana_eur", "tetto_mese_eur"):
        valore = getattr(imp, nome)
        if valore is not None and valore <= 0:
            raise ValueError("un tetto deve essere maggiore di zero (vuoto = nessun tetto)")
    dati = {k: v for k, v in asdict(imp).items() if k != "origini"}
    if not dati.get("modello_gemini"):
        dati.pop("modello_gemini", None)  # nessuna scelta: vale GEMINI_MODEL del .env
    for nome in ("profilo_hardware", "modello_locale"):     # salvati solo se scelti qui (non si copia il .env)
        if imp.origini.get(nome) in (".env", "predefinito"):
            dati.pop(nome, None)
    file.parent.mkdir(exist_ok=True)
    file.write_text(json.dumps(dati, indent=2, ensure_ascii=False), encoding="utf-8")
