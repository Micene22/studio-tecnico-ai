"""Costo delle chiamate alle API e tetto di spesa mensile.

- Prezzi in prezzi_modelli.toml (USD per milione di token), non nel codice.
- Costo in USD (come fattura Google) e in EUR con il cambio fisso CAMBIO_USD_EUR di .env.
- Tetto mensile in EUR (SPESA_API_MENSILE_MAX_EUR): avviso all'80%, BLOCCO se la chiamata lo farebbe superare.
  Si sblocca solo alzando il tetto in .env.
"""
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

FILE_PREZZI = Path(__file__).parent.parent / "prezzi_modelli.toml"
SOGLIA_AVVISO = 0.8


class ConfigurazioneCosti(Exception):
    """Prezzo, tetto o cambio mancanti: niente chiamata finché non si sistemano."""


@dataclass
class Prezzo:
    usd_ingresso: float
    usd_uscita: float
    soglia_token: int | None = None
    usd_ingresso_oltre: float | None = None
    usd_uscita_oltre: float | None = None
    verificato: str = ""


def prezzo_modello(modello: str, file: Path = FILE_PREZZI) -> Prezzo:
    with open(file, "rb") as f:
        modelli = tomllib.load(f).get("modelli", {})
    if modello not in modelli:
        raise ConfigurazioneCosti(f"Il modello '{modello}' non ha un prezzo in {file.name}: aggiungilo dal listino "
                                  "ufficiale prima di usarlo")
    return Prezzo(**modelli[modello])


def costo_usd(prezzo: Prezzo, token_ingresso: int, token_uscita: int) -> float:
    """token_uscita comprende i token di ragionamento."""
    oltre = prezzo.soglia_token is not None and token_ingresso > prezzo.soglia_token
    p_in = prezzo.usd_ingresso_oltre if oltre and prezzo.usd_ingresso_oltre is not None else prezzo.usd_ingresso
    p_out = prezzo.usd_uscita_oltre if oltre and prezzo.usd_uscita_oltre is not None else prezzo.usd_uscita
    return (token_ingresso * p_in + token_uscita * p_out) / 1_000_000


@dataclass
class Tetto:
    tetto_eur: float
    cambio_usd_eur: float

    @classmethod
    def da_env(cls) -> "Tetto":
        load_dotenv(Path(__file__).parent.parent / ".env")
        valori = {}
        for nome in ("SPESA_API_MENSILE_MAX_EUR", "CAMBIO_USD_EUR"):
            testo = os.getenv(nome, "").strip().replace(",", ".")
            try:
                valori[nome] = float(testo)
            except ValueError:
                raise ConfigurazioneCosti(f"{nome} mancante o non numerico in CodeMVP/.env (vedi .env.example)") from None
            if valori[nome] <= 0:
                raise ConfigurazioneCosti(f"{nome} deve essere maggiore di zero")
        return cls(valori["SPESA_API_MENSILE_MAX_EUR"], valori["CAMBIO_USD_EUR"])

    def in_eur(self, usd: float) -> float:
        return usd * self.cambio_usd_eur


@dataclass
class ControlloTetto:
    stato: str          # 'ok' | 'avviso' | 'blocco'
    messaggio: str


def controlla_tetto(spesa_mese_eur: float, preventivo_eur: float, tetto: Tetto) -> ControlloTetto:
    dopo = spesa_mese_eur + preventivo_eur
    situazione = (f"spesa del mese {spesa_mese_eur:.2f} €, questa chiamata fino a {preventivo_eur:.2f} €, "
                  f"tetto {tetto.tetto_eur:.2f} €")
    if dopo > tetto.tetto_eur:
        return ControlloTetto("blocco", f"Tetto di spesa mensile raggiunto: {situazione}. Nessuna chiamata. "
                                        "Per continuare alza SPESA_API_MENSILE_MAX_EUR in CodeMVP/.env.")
    if dopo >= SOGLIA_AVVISO * tetto.tetto_eur:
        return ControlloTetto("avviso", f"Attenzione: oltre l'80% del tetto mensile ({situazione}).")
    return ControlloTetto("ok", situazione)
