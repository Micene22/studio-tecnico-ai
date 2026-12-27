"""Avvio del gestionale (compito 12): un solo server, una sola porta.

    /        vista classica (le pagine Streamlit di cruscotto.py)
    /gioco   la vista 3D a tutto schermo (file in vetrina/, nessun CDN)
    /api/... i dati della vista 3D, con le stesse funzioni di gare/

Si avvia con: python -m streamlit run gestionale.py (vedi Avvia_gestionale.bat e Avvia_demo.bat).
"""
from pathlib import Path

import streamlit as st
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from gare import gioco_api as api

CARTELLA = Path(__file__).parent


class FileVetrina(StaticFiles):
    """I file della vetrina si riconvalidano a ogni apertura (ETag, risposta 304): mai moduli vecchi dopo un aggiornamento."""

    def file_response(self, *args, **kwargs):
        risposta = super().file_response(*args, **kwargs)
        risposta.headers["Cache-Control"] = "no-cache"
        return risposta

app = st.App(
    CARTELLA / "cruscotto.py",
    routes=[
        Route("/gioco", api.pagina_gioco),               # con il token di sessione dentro
        Route("/api/stato", api.api_stato),
        Route("/api/podio", api.api_podio),
        Route("/api/gare", api.api_gare),
        Route("/api/modelli_locali", api.api_modelli_locali),
        Route("/api/fascicolo", api.api_fascicolo),
        Route("/api/fascicolo/zip", api.api_fascicolo_zip),
        Route("/api/decisione", api.api_decisione, methods=["POST"]),
        Route("/api/menu", api.api_menu),
        Route("/api/luoghi", api.api_luoghi),
        Route("/api/giro", api.api_giro),
        Route("/api/raccoglitore", api.api_raccoglitore),
        Route("/api/log", api.api_log),
        Route("/api/giro/avvia", api.api_avvia_giro, methods=["POST"]),
        Route("/api/chiave", api.api_chiave, methods=["POST"]),
        Route("/api/impostazioni", api.api_impostazioni, methods=["POST"]),
        Route("/api/profilo", api.api_profilo, methods=["GET", "POST"]),
        Route("/api/checklist", api.api_checklist, methods=["GET", "POST"]),
        Route("/api/sintesi", api.api_sintesi, methods=["GET", "POST"]),
        Route("/api/coda/rifai", api.api_rifai_scheda, methods=["POST"]),
        Route("/api/ricerca", api.api_ricerca, methods=["GET", "POST"]),
        Route("/api/raccoglitore/riprova", api.api_riprova_raccolta, methods=["POST"]),
        Route("/api/documenti", api.api_documenti, methods=["GET", "POST"]),
        Route("/api/documenti/fine", api.api_documenti_fine, methods=["POST"]),
        Route("/api/da_associare", api.api_da_associare, methods=["GET", "POST"]),
        Route("/api/studio", api.api_studio, methods=["GET", "POST"]),
        Route("/api/studio/cerca", api.api_studio_cerca),
        Route("/api/studio/file", api.api_studio_file),
        Route("/api/studio/proposte", api.api_studio_proposte),
        Route("/api/studio/estrai", api.api_studio_estrai, methods=["POST"]),
        Route("/api/studio/decidi", api.api_studio_decidi, methods=["POST"]),
        Route("/api/studio/profilo", api.api_studio_profilo, methods=["GET", "POST"]),
        Route("/api/studio/scadenze", api.api_studio_scadenze, methods=["GET", "POST"]),
        Route("/api/redazione", api.api_redazione, methods=["GET", "POST"]),
        Route("/api/redazione/file", api.api_redazione_file),
        Mount("/gioco", FileVetrina(directory=CARTELLA / "vetrina", html=False), name="gioco"),
    ],
)
