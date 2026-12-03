"""Modulo Streamlit della decisione (Partecipo / Scarto / Da approfondire), separato per poterlo testare con AppTest.

Regole nate dal collaudo del 30/11/2026:
- nessuna decisione preselezionata: si registra solo con una scelta esplicita;
- dopo un errore (es. Scarto senza motivo) la scelta dell'utente RESTA com'era: niente ritorno a "Partecipo";
- il modulo dice in evidenza a quale gara si riferisce, anche nel pulsante;
- dopo il salvataggio si ridisegna la pagina (st.rerun) con i widget vuoti per la decisione successiva.
"""
from collections.abc import Callable

import streamlit as st

from gare import decisioni


def _chiave(id_procedura: str) -> str:
    giro = st.session_state.get(f"giro_decisione_{id_procedura}", 0)
    return f"dec_{id_procedura}_{giro}"


def modulo_decisione(*, fonte: str, id_procedura: str, bando_id: int, id_fonte: str, descrizione_gara: str,
                     scadenza, attuale: decisioni.Decisione | None,
                     registra: Callable[[decisioni.Decisione], object],
                     dopo_salvataggio: Callable[[], None] = lambda: None) -> None:
    st.markdown(f"**Decisione per {id_fonte}** · {descrizione_gara[:90]}")
    if attuale:
        quando = f"{attuale.creato.astimezone():%d/%m/%Y %H:%M}" if attuale.creato else ""
        st.markdown(f"Attuale: **{attuale.etichetta}** · {attuale.chi} {quando}"
                    + (f" · _{attuale.nota}_" if attuale.nota else ""))
    else:
        st.caption("Nessuna decisione finora.")

    chiave = _chiave(id_procedura)
    with st.form(f"form_{chiave}", clear_on_submit=False, border=True):
        scelta = st.radio("Decisione", list(decisioni.DECISIONI), index=None, horizontal=True,
                          format_func=decisioni.DECISIONI.get, key=f"{chiave}_scelta")
        motivo = st.selectbox("Motivo dello scarto (solo per Scarto)", list(decisioni.MOTIVI_SCARTO), index=None,
                              format_func=decisioni.MOTIVI_SCARTO.get, placeholder="Scegli un motivo",
                              key=f"{chiave}_motivo")
        nota = st.text_input("Nota", placeholder="facoltativa (obbligatoria con «Altro»)", key=f"{chiave}_nota")
        inviato = st.form_submit_button(f"Registra la decisione per {id_fonte}", type="primary", width="stretch")

    messaggio = st.session_state.pop(f"msg_decisione_{id_procedura}", None)
    if inviato:
        if scelta is None:
            st.error("Scegli una decisione: Partecipo, Scarto o Da approfondire.")
            return
        try:
            # si valida QUI, prima di salvare: il modulo non si fida di chi riceve la decisione
            registra(decisioni.valida(decisioni.Decisione(fonte, id_procedura, bando_id, scelta,
                                                          motivo if scelta == "scarto" else None, nota or "",
                                                          decisioni.nome_utente(), scadenza)))
        except decisioni.DecisioneNonValida as e:
            st.error(str(e))  # i valori scelti restano: si corregge e si registra
            return
        except Exception as e:
            st.error(f"Decisione non salvata: {type(e).__name__}. Riprova.")
            return
        st.session_state[f"giro_decisione_{id_procedura}"] = st.session_state.get(
            f"giro_decisione_{id_procedura}", 0) + 1  # widget nuovi e vuoti per la prossima decisione
        st.session_state[f"msg_decisione_{id_procedura}"] = f"Registrato per {id_fonte}: {decisioni.DECISIONI[scelta]}"
        dopo_salvataggio()
        st.rerun()
    if messaggio:
        st.success(messaggio)
