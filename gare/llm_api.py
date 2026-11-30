"""Client per i modelli via API (Gemini, SDK google-genai), dietro un'interfaccia minima che nei test si simula.

- Output strutturato: response_mime_type JSON + response_json_schema.
- Budget di ragionamento da .env (GEMINI_BUDGET_RAGIONAMENTO): i token di ragionamento si pagano come uscita.
- 429 (limite al minuto, frequente sul piano gratuito con testi lunghi) e 5xx: nuovi tentativi con attesa
  crescente, poi errore chiaro.
- Difesa in più: con GEMINI_PIANO_PAGAMENTO=false nessun documento riservato va alle API (sul piano gratuito
  Google può usare i dati inviati). Il router manda comunque i riservati in locale.
"""
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dotenv import load_dotenv

ATTESE_SECONDI = (15, 30, 60, 120)   # 5 tentativi in tutto, circa 4 minuti al massimo
CODICI_DA_RIPROVARE = {429, 500, 502, 503, 504}


class ErroreAPI(Exception):
    """Errore della chiamata, con un messaggio per la persona."""


class RiservatoSuPianoGratuito(Exception):
    """Documento riservato e chiave sul piano gratuito: non si manda."""


@dataclass
class RispostaLLM:
    testo: str
    token_ingresso: int
    token_uscita: int           # solo la risposta
    token_ragionamento: int     # pensiero ("thinking"), pagato come uscita


class ClientLLM(Protocol):
    modello: str

    def conta_token(self, istruzioni: str, testo: str) -> int: ...
    def genera(self, istruzioni: str, testo: str, schema: dict) -> RispostaLLM: ...


@dataclass
class ConfigGemini:
    api_key: str
    modello: str
    budget_ragionamento: int
    max_token_uscita: int
    piano_pagamento: bool

    @classmethod
    def da_env(cls) -> "ConfigGemini":
        from gare import impostazioni
        from gare.segreti import leggi_chiave

        load_dotenv(Path(__file__).parent.parent / ".env")
        chiave = leggi_chiave("gemini")
        imp = impostazioni.carica()
        modello = imp.modello_gemini or ""  # dal cruscotto, altrimenti GEMINI_MODEL del .env
        if chiave is None:
            raise ErroreAPI("Manca la chiave di Gemini: inseriscila dal cruscotto (pannello Chiavi API), "
                            "che la salva nel Gestore credenziali di Windows.")
        chiave = chiave.valore
        if not modello:
            raise ErroreAPI("GEMINI_MODEL è vuoto in CodeMVP/.env.")
        return cls(
            api_key=chiave,
            modello=modello,
            budget_ragionamento=int(os.getenv("GEMINI_BUDGET_RAGIONAMENTO", "4096")),
            max_token_uscita=int(os.getenv("GEMINI_MAX_TOKEN_USCITA", "32768")),
            piano_pagamento=imp.piano_pagamento,  # dal cruscotto (precedenza sul .env)
        )


def controlla_riservatezza(riservato: bool, piano_pagamento: bool) -> None:
    if riservato and not piano_pagamento:
        raise RiservatoSuPianoGratuito(
            "Documento riservato: con GEMINI_PIANO_PAGAMENTO=false non si manda alle API "
            "(sul piano gratuito Google può usare i dati inviati).")


class ClientGemini:
    """attese=() = una sola chiamata, nessun nuovo tentativo: da usare quando la quota giornaliera è quasi finita.

    ATTENZIONE: Google conta nella quota giornaliera anche le richieste fallite (verificato il 30/11/2026: 17
    risposte 503 = 17 richieste in AI Studio). Ogni tentativo fallito resta in tentativi_falliti, così chi
    chiama lo registra in chiamate_api e il contatore locale torna con AI Studio.
    """

    def __init__(self, config: ConfigGemini, attese: tuple[float, ...] = ATTESE_SECONDI):
        from google import genai

        self.config = config
        self.modello = config.modello
        self.attese = attese
        self.tentativi_falliti: list[str] = []
        self._client = genai.Client(api_key=config.api_key)

    def _con_tentativi(self, chiamata):
        from google.genai import errors

        self.tentativi_falliti = []
        for tentativo, attesa in enumerate((*self.attese, None), start=1):
            try:
                return chiamata()
            except errors.APIError as e:
                motivo = ("limite di Google raggiunto (richieste o token)" if e.code == 429
                          else "modello sovraccarico" if e.code == 503 else "errore del servizio")
                errore = f"Gemini: {motivo} (HTTP {e.code}) al tentativo {tentativo}: {str(e)[:300]}"
                if e.code not in CODICI_DA_RIPROVARE or attesa is None:
                    raise ErroreAPI(errore) from e
                self.tentativi_falliti.append(errore)
                time.sleep(attesa)

    def conta_token(self, istruzioni: str, testo: str) -> int:
        risposta = self._con_tentativi(
            lambda: self._client.models.count_tokens(model=self.modello, contents=istruzioni + "\n\n" + testo))
        return risposta.total_tokens

    def genera(self, istruzioni: str, testo: str, schema: dict) -> RispostaLLM:
        from google.genai import types

        # i modelli 2.5 regolano il ragionamento col budget di token; i 3.x accettano budget e livello
        # (prova del 30/11/2026 su gemini-3.6-flash e gemini-3.5-flash-lite: entrambi accettati)
        config = types.GenerateContentConfig(
            system_instruction=istruzioni,
            temperature=0,
            response_mime_type="application/json",
            response_json_schema=schema,
            max_output_tokens=self.config.max_token_uscita,
            thinking_config=types.ThinkingConfig(thinking_budget=self.config.budget_ragionamento),
        )
        risposta = self._con_tentativi(
            lambda: self._client.models.generate_content(model=self.modello, contents=testo, config=config))
        uso = risposta.usage_metadata
        return RispostaLLM(
            testo=risposta.text or "",
            token_ingresso=uso.prompt_token_count or 0,
            token_uscita=uso.candidates_token_count or 0,
            token_ragionamento=uso.thoughts_token_count or 0,
        )

    def elenca_modelli(self) -> list[str]:
        """Per scegliere il modello: quelli che supportano generateContent."""
        return sorted(m.name.removeprefix("models/") for m in self._client.models.list()
                      if "generateContent" in (m.supported_actions or []))
