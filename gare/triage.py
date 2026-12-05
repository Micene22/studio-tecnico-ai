"""Valutazione rapida (triage): il bando è pertinente per uno studio tecnico? Su titolo e descrizione.

- Il modello si sceglie con il router (compito TRIAGE). Profilo 'standard' -> modello locale (LM Studio).
- Output strutturato: response_format json_schema strict, poi validazione Pydantic.
  Risposta non valida -> 1 nuovo tentativo, poi stato 'da_valutare' con l'errore. Mai un crash.
- LM Studio spento -> 'da_valutare'. NON si passa alle API in automatico (decisione del PM).
- Il prompt sta in gare/prompt/<versione>.txt: la versione fa parte del risultato salvato.
"""
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError

from gare.modelli import Bando
from gare.router_llm import Compito, Dove, scegli

CARTELLA_PROMPT = Path(__file__).parent / "prompt"
VERSIONE_PROMPT = "triage_v1"
MAX_TOKEN_USCITA = 160      # una risposta normale ne usa ~40: il tetto ferma le risposte che divagano
MAX_CARATTERI_DESCRIZIONE = 2000
PARALLELE = 4               # richieste contemporanee (LM Studio è configurato per 4)


class Valutazione(BaseModel):
    pertinente: bool
    motivo: str = Field(min_length=3, max_length=300, description="una frase, massimo ~25 parole")
    confidenza: Literal["alta", "media", "bassa"]


SCHEMA = {
    "type": "object",
    "properties": {
        "pertinente": {"type": "boolean"},
        "motivo": {"type": "string", "maxLength": 200},
        "confidenza": {"type": "string", "enum": ["alta", "media", "bassa"]},
    },
    "required": ["pertinente", "motivo", "confidenza"],
    "additionalProperties": False,
}


@dataclass
class EsitoTriage:
    stato: Literal["valutato", "da_valutare"]
    modello: str
    versione_prompt: str
    valutazione: Valutazione | None = None
    errore: str | None = None
    secondi: float = 0.0
    tentativi: int = 0
    token_uscita: int | None = None


@dataclass
class Configurazione:
    url: str
    modello: str
    profilo_hardware: str
    versione_prompt: str = VERSIONE_PROMPT
    timeout: float = 120.0

    @classmethod
    def da_env(cls) -> "Configurazione":
        from gare import impostazioni

        load_dotenv(Path(__file__).parent.parent / ".env")
        imp = impostazioni.carica()
        return cls(
            url=os.getenv("LLM_LOCALE_URL", "http://localhost:1234/v1").rstrip("/"),
            modello=imp.modello_locale,                        # compito 16: impostazioni (poi .env)
            profilo_hardware=imp.profilo_hardware,
        )


def carica_prompt(versione: str = VERSIONE_PROMPT) -> str:
    return (CARTELLA_PROMPT / f"{versione}.txt").read_text(encoding="utf-8")


def testo_bando(bando: Bando) -> str:
    """Quello che il modello legge: titolo, descrizione (accorciata), stazione appaltante, CPV."""
    descrizione = bando.descrizione
    if descrizione.strip() == bando.titolo.strip():
        descrizione = ""  # su TED spesso la descrizione ripete il titolo: inutile pagarla due volte
    if len(descrizione) > MAX_CARATTERI_DESCRIZIONE:
        descrizione = descrizione[:MAX_CARATTERI_DESCRIZIONE] + " […]"
    righe = [f"TITOLO: {bando.titolo}"]
    if descrizione:
        righe.append(f"DESCRIZIONE: {descrizione}")
    righe.append(f"STAZIONE APPALTANTE: {bando.stazione_appaltante or 'n.d.'}")
    righe.append(f"CPV: {', '.join(bando.cpv) or 'n.d.'}")
    return "\n".join(righe)


class LocaleNonRaggiungibile(Exception):
    """LM Studio spento o irraggiungibile: inutile riprovare con gli altri bandi."""


class Valutatore:
    def __init__(self, config: Configurazione, client: httpx.Client | None = None):
        from gare.demo import vieta
        vieta("la valutazione con il modello locale")
        self.config = config
        self.prompt = carica_prompt(config.versione_prompt)
        self.client = client or httpx.Client(timeout=config.timeout)
        self.dove = scegli(Compito.TRIAGE, config.profilo_hardware)

    def _esito(self, **campi) -> EsitoTriage:
        return EsitoTriage(modello=self.config.modello, versione_prompt=self.config.versione_prompt, **campi)

    def _chiedi(self, bando: Bando) -> tuple[Valutazione, int | None]:
        corpo = {
            "model": self.config.modello,
            "temperature": 0,
            "max_tokens": MAX_TOKEN_USCITA,
            "messages": [
                {"role": "system", "content": self.prompt},
                {"role": "user", "content": testo_bando(bando)},
            ],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "triage", "strict": True, "schema": SCHEMA}},
        }
        try:
            risposta = self.client.post(f"{self.config.url}/chat/completions", json=corpo)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise LocaleNonRaggiungibile(f"LM Studio non risponde su {self.config.url} ({type(e).__name__})") from e
        risposta.raise_for_status()
        dati = risposta.json()
        scelta = dati["choices"][0]
        if scelta.get("finish_reason") == "length":
            raise ValueError(f"risposta troncata a {MAX_TOKEN_USCITA} token")
        token = (dati.get("usage") or {}).get("completion_tokens")
        return Valutazione.model_validate_json(scelta["message"]["content"]), token

    def valuta(self, bando: Bando) -> EsitoTriage:
        """Un bando. Solleva LocaleNonRaggiungibile se il server è spento (lo gestisce valuta_tutti)."""
        if self.dove != Dove.LOCALE:
            return self._esito(stato="da_valutare",
                               errore=f"profilo '{self.config.profilo_hardware}': triage via API non ancora collegato")
        if not self.config.modello:
            return self._esito(stato="da_valutare", errore="modello locale non impostato (⚙️ Impostazioni)")
        inizio = time.perf_counter()
        errore = None
        for tentativo in (1, 2):
            try:
                valutazione, token = self._chiedi(bando)
                return self._esito(stato="valutato", valutazione=valutazione, tentativi=tentativo,
                                   token_uscita=token, secondi=round(time.perf_counter() - inizio, 2))
            except LocaleNonRaggiungibile:
                raise
            except (ValidationError, ValueError, KeyError, IndexError, TypeError, json.JSONDecodeError,
                    httpx.HTTPError) as e:
                errore = f"{type(e).__name__}: {str(e).strip().splitlines()[0] if str(e).strip() else ''}"[:500]
        return self._esito(stato="da_valutare", errore=f"risposta non valida dopo 2 tentativi ({errore})",
                           tentativi=2, secondi=round(time.perf_counter() - inizio, 2))

    def valuta_tutti(self, bandi: list[Bando]) -> list[EsitoTriage]:
        """Tutti i bandi, in parallelo. Se LM Studio è spento i restanti restano 'da_valutare' senza aspettare."""
        spento: list[str] = []

        def uno(bando: Bando) -> EsitoTriage:
            if spento:
                return self._esito(stato="da_valutare", errore=spento[0])
            try:
                return self.valuta(bando)
            except LocaleNonRaggiungibile as e:
                spento.append(str(e))
                return self._esito(stato="da_valutare", errore=str(e))

        with ThreadPoolExecutor(max_workers=PARALLELE) as esecutore:
            return list(esecutore.map(uno, bandi))


def descrivi(esito: EsitoTriage) -> str:
    """Una riga per il terminale."""
    if esito.stato != "valutato":
        return f"AI: da valutare – {esito.errore}"
    v = esito.valutazione
    giudizio = "pertinente" if v.pertinente else "NON pertinente"
    return f"AI: {giudizio} (confidenza {v.confidenza}) – {v.motivo}"


@dataclass
class RisultatoTriage:
    esiti: dict[str, EsitoTriage] = field(default_factory=dict)  # id_fonte -> esito
    nuove: int = 0          # valutate in questa esecuzione
    gia_fatte: int = 0      # stesso modello e stessa versione del prompt: riprese dal database
    da_valutare: int = 0    # LM Studio spento o risposta non valida
    secondi: float = 0.0    # tempo di modello delle valutazioni nuove


def valuta_e_salva(archivio, valutatore: Valutatore, bandi_ids: list[tuple[Bando, int]],
                   id_esecuzione: int | None) -> RisultatoTriage:
    """Valuta i bandi (già filtrati in codice) non ancora valutati con questo modello e prompt, e salva.

    `bandi_ids` sono coppie (bando, id nella tabella bandi). Con archivio=None valuta tutto e non salva.
    """
    modello, versione = valutatore.config.modello, valutatore.config.versione_prompt
    risultato = RisultatoTriage()
    da_fare: list[tuple[Bando, int]] = []
    for bando, bando_id in bandi_ids:
        esistente = archivio.valutazione_esistente(bando_id, modello, versione) if archivio else None
        if esistente is not None:
            risultato.esiti[bando.id_fonte] = esistente
            risultato.gia_fatte += 1
        else:
            da_fare.append((bando, bando_id))

    for (bando, bando_id), esito in zip(da_fare, valutatore.valuta_tutti([b for b, _ in da_fare])):
        if archivio:
            archivio.salva_valutazione(id_esecuzione, bando_id, esito)
        risultato.esiti[bando.id_fonte] = esito
        risultato.secondi += esito.secondi
        if esito.stato == "valutato":
            risultato.nuove += 1
        else:
            risultato.da_valutare += 1
    return risultato
