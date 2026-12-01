"""Riquadro "Requisiti dello studio" del dettaglio gara (compito 5), separato per poterlo provare con AppTest."""
from datetime import date
from pathlib import Path

import streamlit as st

from gare.curriculum import Curriculum
from gare.requisiti import Equivalenze, confronta
from gare.scheda import VERSIONI_CON_LOTTI
from gare.scheda_gara import SchedaGara
from gare.valuta_requisiti import impronta_file, profilo_predefinito

SEMAFORO = {"soddisfatto": "🟢", "non_soddisfatto": "🔴", "da_verificare": "🟡"}
COLORE_ESITO = {"posso": st.success, "raggruppamento": st.warning, "non_posso": st.error, "da_verificare": st.info}


def riquadro_requisiti(dati_scheda: dict, oggi: date, profilo: Path | None = None):
    """Requisiti dello studio contro quelli della gara (compito 5): esito e sintesi in testa, semaforo per requisito."""
    st.markdown("**Requisiti dello studio**")
    if dati_scheda.get("versione_prompt") not in VERSIONI_CON_LOTTI:
        st.caption("Servono i requisiti per lotto della scheda v2: rifare la scheda con `python -m gare.scheda`.")
        return
    try:
        percorso = profilo or profilo_predefinito()
        cv = Curriculum.da_file(percorso)
        anno = (dati_scheda.get("data_pubblicazione") or oggi).year
        esiti = confronta(SchedaGara.model_validate(dati_scheda["scheda"]), cv, anno, Equivalenze.da_file(),
                          qualita=dati_scheda.get("qualita") or "piena")
    except Exception as e:  # il cruscotto non deve mai mostrare un traceback
        st.error(f"Confronto non riuscito: {type(e).__name__}: {e}")
        return
    st.caption(f"Profilo: {percorso.name} · regole di equivalenza da verificare (equivalenze_opere.toml)")
    sintesi = dati_scheda.get("sintesi")
    if sintesi and sintesi["stato"] == "ok":
        aggiornata = sintesi["impronta"] == impronta_file(percorso)
        st.markdown(f"> {sintesi['testo']}" + ("" if aggiornata else "\n\n_(sintesi fatta con un profilo diverso)_"))
    elif sintesi and sintesi["stato"] == "scartata":
        st.caption("Sintesi scartata: conteneva numeri non presenti negli esiti. Valgono gli esiti qui sotto.")
    for lotto in esiti:
        COLORE_ESITO[lotto.esito](f"**{'Lotto ' + lotto.lotto if lotto.lotto else 'Gara'}: {lotto.testo}**")
        for c in lotto.condizioni:
            st.caption(f"• {c}")
        righe = []
        for x in lotto.esiti:
            riga = f"- {SEMAFORO[x.stato]} **{x.requisito}** — {x.dettaglio}"
            if x.serve_a_un_mandante:
                riga += f" · _{x.serve_a_un_mandante}_"
            righe.append(riga)
            righe += [f"    - {n}" for n in x.note]
        st.markdown("\n".join(righe))


