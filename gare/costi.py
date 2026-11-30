"""Costo delle chiamate alle API e tetti di spesa per giorno, settimana e mese.

- Prezzi in prezzi_modelli.toml (USD per milione di token), non nel codice.
- Costo in USD (come fattura Google) e in EUR con il cambio delle impostazioni del cruscotto.
- Piano gratuito: il costo reale è 0 €, ma si registra e si mostra il costo EQUIVALENTE a pagamento.
  I tetti si applicano al costo equivalente: così funzionano anche se la chiave passasse a pagamento.
- Periodi in ora italiana: giorno dalle 00:00, settimana dal lunedì, mese di calendario.
- Per ogni periodo con un tetto: avviso all'80%, BLOCCO se la chiamata lo farebbe superare.
  Vale il tetto più stretto che scatta. Si sblocca alzando o togliendo il tetto dal cruscotto.
  Col piano GRATUITO i tetti avvisano soltanto, non bloccano (costo reale 0 €).
"""
import tomllib
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

FILE_PREZZI = Path(__file__).parent.parent / "prezzi_modelli.toml"
SOGLIA_AVVISO = 0.8
FUSO = ZoneInfo("Europe/Rome")
PERIODI = ("giorno", "settimana", "mese")
NOMI_PERIODI = {"giorno": "giornaliero", "settimana": "settimanale", "mese": "mensile"}


class ConfigurazioneCosti(Exception):
    """Prezzo mancante: niente chiamata finché non si aggiunge."""


@dataclass
class LimitiGratuiti:
    """Limiti del piano gratuito. None = non verificato: il cruscotto lo dice. 0 = modello non disponibile."""
    richieste_al_minuto: int | None = None
    richieste_al_giorno: int | None = None
    token_al_minuto: int | None = None
    verificato: str = ""
    fonte: str = ""

    @property
    def noti(self) -> bool:
        return bool(self.verificato)

    @property
    def non_disponibile(self) -> bool:
        """Limite 0 = il modello non si può usare col piano gratuito."""
        return self.noti and 0 in (self.richieste_al_minuto, self.richieste_al_giorno, self.token_al_minuto)


def limiti_gratuiti(modello: str, file: Path = FILE_PREZZI) -> LimitiGratuiti:
    """Dalla sezione [limiti_gratuiti] di prezzi_modelli.toml; vuoti se il modello non c'è."""
    with open(file, "rb") as f:
        dati = tomllib.load(f).get("limiti_gratuiti", {})
    return LimitiGratuiti(**dati.get(modello, {}))


@dataclass
class Prezzo:
    usd_ingresso: float
    usd_uscita: float
    soglia_token: int | None = None
    usd_ingresso_oltre: float | None = None
    usd_uscita_oltre: float | None = None
    verificato: str = ""
    fonte: str = ""
    nota: str = ""
    gratuito: LimitiGratuiti = field(default_factory=LimitiGratuiti)


def prezzo_modello(modello: str, file: Path = FILE_PREZZI, oggi: date | None = None) -> Prezzo:
    """Il prezzo valido oggi: le [[...variazioni]] con 'dal' <= oggi sostituiscono i prezzi base (l'ultima vince)."""
    oggi = oggi or datetime.now(FUSO).date()
    with open(file, "rb") as f:
        modelli = tomllib.load(f).get("modelli", {})
    if modello not in modelli:
        raise ConfigurazioneCosti(f"Il modello '{modello}' non ha un prezzo in {file.name}: aggiungilo dal listino "
                                  "ufficiale prima di usarlo")
    dati = dict(modelli[modello])
    dati.pop("gratuito", None)  # i limiti stanno in [limiti_gratuiti]
    gratuito = limiti_gratuiti(modello, file)
    variazioni = sorted(dati.pop("variazioni", []), key=lambda v: v["dal"])
    for v in variazioni:
        if v["dal"] <= oggi:
            dati.update({k: val for k, val in v.items() if k != "dal"})
    return Prezzo(**dati, gratuito=gratuito)


def costo_usd(prezzo: Prezzo, token_ingresso: int, token_uscita: int) -> float:
    """token_uscita comprende i token di ragionamento."""
    oltre = prezzo.soglia_token is not None and token_ingresso > prezzo.soglia_token
    p_in = prezzo.usd_ingresso_oltre if oltre and prezzo.usd_ingresso_oltre is not None else prezzo.usd_ingresso
    p_out = prezzo.usd_uscita_oltre if oltre and prezzo.usd_uscita_oltre is not None else prezzo.usd_uscita
    return (token_ingresso * p_in + token_uscita * p_out) / 1_000_000


def inizi_periodi(ora: datetime | None = None) -> dict[str, datetime]:
    """Inizio di giorno, settimana (lunedì) e mese in ora italiana, come datetime con fuso."""
    ora = (ora or datetime.now(FUSO)).astimezone(FUSO)
    giorno = ora.replace(hour=0, minute=0, second=0, microsecond=0)
    return {
        "giorno": giorno,
        "settimana": giorno - timedelta(days=giorno.weekday()),
        "mese": giorno.replace(day=1),
    }


@dataclass
class Tetti:
    giorno: float | None
    settimana: float | None
    mese: float | None
    cambio_usd_eur: float
    piano: str = "gratuito"

    @classmethod
    def da_impostazioni(cls, imp) -> "Tetti":
        return cls(imp.tetto_giorno_eur, imp.tetto_settimana_eur, imp.tetto_mese_eur, imp.cambio_usd_eur, imp.piano)

    def in_eur(self, usd: float) -> float:
        return usd * self.cambio_usd_eur

    def tetto(self, periodo: str) -> float | None:
        return getattr(self, periodo)


@dataclass
class ControlloTetto:
    stato: str          # 'ok' | 'avviso' | 'blocco'
    messaggio: str


def controlla_tetti(spese_eur: dict[str, float], preventivo_eur: float, tetti: Tetti) -> ControlloTetto:
    """spese_eur: speso finora per periodo (costo equivalente). Vale il tetto più stretto che scatta."""
    blocchi, avvisi = [], []
    for periodo in PERIODI:
        tetto = tetti.tetto(periodo)
        if tetto is None:
            continue
        speso = spese_eur.get(periodo, 0.0)
        dopo = speso + preventivo_eur
        frase = (f"tetto {NOMI_PERIODI[periodo]} {tetto:.2f} €: speso {speso:.2f} €, "
                 f"questa chiamata fino a {preventivo_eur:.2f} €")
        if dopo > tetto:
            blocchi.append((tetto - speso, frase))
        elif dopo >= SOGLIA_AVVISO * tetto:
            avvisi.append(frase)
    if blocchi:
        _, frase = min(blocchi)  # il più stretto: quello con meno margine
        if tetti.piano == "gratuito":
            # col piano gratuito non si spende nulla: bloccare fermerebbe il lavoro senza risparmiare
            return ControlloTetto("avviso", f"Tetto superato ({frase}), ma col piano gratuito i tetti avvisano "
                                            "e non bloccano: costo reale 0 €.")
        return ControlloTetto("blocco", f"Tetto di spesa raggiunto ({frase}). Nessuna chiamata. "
                                        "Per continuare alza o togli il tetto dal cruscotto (Spesa API).")
    if avvisi:
        return ControlloTetto("avviso", "Attenzione, oltre l'80%: " + "; ".join(avvisi) + ".")
    return ControlloTetto("ok", "Entro i tetti di spesa.")
