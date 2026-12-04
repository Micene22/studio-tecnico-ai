"""Pannello di un agente (compito 10): scritto una volta sola, si configura con gare/agenti.py.

Si apre col clic su un agente nell'ufficio 3D (o nella vista 2D). Mostra solo dati già calcolati da
cruscotto_dati.stati_agenti; il pulsante apre la pagina esistente del cruscotto (nessuna pagina nuova).
"""
import streamlit as st

from gare.agenti import UFFICI, Agente
from gare.cruscotto_dati import NOMI_STATI, StatoAgente

COLORI = {"lavoro": "#3f9e6e", "attesa": "#d9a03f", "errore": "#c8553d", "fermo": "#8d99a6", "in_arrivo": "#b9bec4"}


def _euro(v: float) -> str:
    return f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def pannello_agente(agente: Agente, stato: StatoAgente, apri_pagina=None, chiudi=None) -> None:
    """apri_pagina(nome_scheda) e chiudi() sono callback della pagina (così il pannello si prova con AppTest)."""
    colore = COLORI[stato.stato]
    with st.container(border=True, key=f"pannello_{agente.chiave}"):
        st.markdown(f"<div style='border-left:4px solid {colore};padding-left:0.6rem'>"
                    f"<b style='font-size:1.1rem'>{agente.nome}</b> · {agente.funzione} "
                    f"<span style='color:#6b7782'>· ufficio {UFFICI.get(agente.ufficio, agente.ufficio)}</span><br>"
                    f"<span style='color:{colore};font-weight:600'>● {NOMI_STATI[stato.stato]}</span> — {stato.motivo}"
                    "</div>", unsafe_allow_html=True)
        if not agente.attivo:
            st.caption("Funzione in arrivo: non ancora attiva.")
            return
        c1, c2 = st.columns([3, 2], gap="medium")
        with c1:
            st.markdown("**Ultimo lavoro**")
            quando = f"{stato.quando.astimezone():%d/%m/%Y %H:%M}" if stato.quando else "—"
            st.markdown(f"{stato.ultimo_lavoro or '—'}  \n<small>{quando}"
                        + (f" · esito: {stato.esito}" if stato.esito else "") + "</small>", unsafe_allow_html=True)
            st.markdown("**Ultimi errori**")
            if stato.errori:
                st.markdown("\n".join(f"- {e}" for e in stato.errori))
            else:
                st.caption("Nessun errore registrato.")
        with c2:
            st.markdown("**Modello**")
            if stato.ridotta:
                st.warning(f"{stato.modello} · qualità ridotta (modello di ripiego): da rifare", icon="⚠️")
            else:
                st.markdown(stato.modello or "—")
            if stato.spesa is not None:
                st.markdown("**Spesa API**")
                st.markdown(f"{stato.spesa['chiamate']} chiamate · {_euro(stato.spesa['costo_eur'])} in tutto · "
                            f"{_euro(stato.spesa['mese_eur'])} questo mese  \n"
                            "<small>costo equivalente a pagamento (0 € reali col piano gratuito)</small>",
                            unsafe_allow_html=True)
        b1, b2 = st.columns([2, 1])
        if agente.pagina and b1.button(f"Apri «{agente.pagina}»", key=f"apri_{agente.chiave}", type="primary",
                                       width="stretch"):
            apri_pagina and apri_pagina(agente.pagina)
        if b2.button("Chiudi", key=f"chiudi_{agente.chiave}", width="stretch"):
            chiudi and chiudi()
