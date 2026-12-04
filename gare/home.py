"""Home 3D del cruscotto (compiti 9 e 10): il campus in Three.js come componente Streamlit.

I file (pagina, scena, Three.js, modelli) stanno in CodeMVP/vetrina/ e li serve Streamlit stesso
(components.declare_component con path): nessun CDN, nessun server in più, funziona offline.
Il clic su un edificio entra nel suo ufficio (in JavaScript); il clic su un agente torna a Python come
{"agente", "n", "t"} e sotto la scena si apre il suo pannello (gare/pannello_agente.py).
Gli stati di reparti e agenti li calcola gare/cruscotto_dati (testato senza database).
"""
import streamlit as st
import streamlit.components.v1 as components

from gare.agenti import AGENTI, per_chiave
from gare.percorsi import CARTELLA_PROGETTO

CARTELLA_VETRINA = CARTELLA_PROGETTO / "vetrina"
SCHEDE = ("Home", "Riepilogo", "Risultati", "Scadenziario")
CHIAVE_SCHEDE = "scheda_attiva"      # st.tabs con key: si può aprire una scheda da codice
CHIAVE_VETRINA = "vetrina"
_DA_APRIRE = "_vetrina_da_aprire"
_ULTIMO_CLIC = "_vetrina_ultimo_clic"
CHIAVE_AGENTE = "agente_scelto"
ALTEZZA = 560

_campus = components.declare_component("campus", path=str(CARTELLA_VETRINA))


def agente_dal_clic(valore, ultimo) -> tuple[bool, str | None]:
    """(clic nuovo?, agente scelto). {"agente": None} = uscita dall'ufficio (il pannello si chiude);
    gli agenti "in arrivo" o sconosciuti non aprono niente."""
    if not isinstance(valore, dict) or "agente" not in valore or (valore.get("n"), valore.get("t")) == ultimo:
        return False, None
    if valore["agente"] is None:
        return True, None
    agente = per_chiave(valore["agente"]) if isinstance(valore["agente"], str) else None
    if agente is None or not agente.attivo:
        return False, None
    return True, agente.chiave


def apri_scheda_richiesta() -> None:
    """Da chiamare PRIMA di st.tabs: se il pannello di un agente ha chiesto una scheda, la seleziona."""
    if scheda := st.session_state.pop(_DA_APRIRE, None):
        st.session_state[CHIAVE_SCHEDE] = scheda


def apri_scheda(scheda: str) -> None:
    """Pulsante del pannello: apre la pagina esistente (riesegue tutta l'app, anche da dentro il frammento)."""
    if scheda in SCHEDE[1:]:
        st.session_state[_DA_APRIRE] = scheda
        st.rerun(scope="app")


def chiudi_pannello() -> None:
    st.session_state.pop(CHIAVE_AGENTE, None)
    st.rerun(scope="fragment")


def campus(reparti: list, stati: dict, forza_2d: bool = False) -> str | None:
    """Disegna campus e uffici; restituisce la chiave dell'agente scelto (pannello da mostrare) o None."""
    agenti = [{"chiave": a.chiave, "ufficio": a.ufficio, "nome": a.nome, "funzione": a.funzione, "attivo": a.attivo,
               "personaggio": a.personaggio, "stato": stati[a.chiave].stato, "motivo": stati[a.chiave].motivo}
              for a in AGENTI if a.chiave in stati]
    valore = _campus(reparti=[r.come_dict() for r in reparti], agenti=agenti, scelto=st.session_state.get(CHIAVE_AGENTE),
                     forza_2d=forza_2d, key=CHIAVE_VETRINA, default=None, height=ALTEZZA)
    nuovo, chiave = agente_dal_clic(valore, st.session_state.get(_ULTIMO_CLIC))
    if nuovo:
        st.session_state[_ULTIMO_CLIC] = (valore.get("n"), valore.get("t"))
        if chiave:
            st.session_state[CHIAVE_AGENTE] = chiave
        else:
            st.session_state.pop(CHIAVE_AGENTE, None)
        st.rerun(scope="fragment")      # la scena riceve subito l'agente scelto (evidenziato anche nel 2D)
    return st.session_state.get(CHIAVE_AGENTE)
