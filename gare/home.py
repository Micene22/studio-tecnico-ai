"""Home 3D del cruscotto (compito 9): il campus in Three.js come componente Streamlit.

I file (pagina, scena, Three.js, modelli) stanno in CodeMVP/vetrina/ e li serve Streamlit stesso
(components.declare_component con path): nessun CDN, nessun server in più, funziona offline.
Il clic su un edificio torna a Python come {"scheda", "n", "t"}: la pagina apre la scheda del cruscotto.
Gli stati dei reparti li calcola gare/cruscotto_dati.stati_reparti (testato senza database).
"""
import streamlit as st
import streamlit.components.v1 as components

from gare.percorsi import CARTELLA_PROGETTO

CARTELLA_VETRINA = CARTELLA_PROGETTO / "vetrina"
SCHEDE = ("Home", "Riepilogo", "Risultati", "Scadenziario")
CHIAVE_SCHEDE = "scheda_attiva"      # st.tabs con key: si può aprire una scheda da codice
CHIAVE_VETRINA = "vetrina"
_DA_APRIRE = "_vetrina_da_aprire"
_ULTIMO_CLIC = "_vetrina_ultimo_clic"
ALTEZZA = 560

_campus = components.declare_component("campus", path=str(CARTELLA_VETRINA))


def scheda_dal_clic(valore, ultimo) -> str | None:
    """La scheda da aprire se il valore del componente è un clic nuovo e valido, altrimenti None."""
    if not isinstance(valore, dict) or valore.get("scheda") not in SCHEDE[1:]:
        return None
    if (valore.get("n"), valore.get("t")) == ultimo:
        return None
    return valore["scheda"]


def apri_scheda_richiesta() -> None:
    """Da chiamare PRIMA di st.tabs: se la Home ha chiesto una scheda, la seleziona."""
    if scheda := st.session_state.pop(_DA_APRIRE, None):
        st.session_state[CHIAVE_SCHEDE] = scheda


def campus(reparti: list, forza_2d: bool = False) -> None:
    """Disegna il campus e gestisce il clic (anche dentro un frammento: riesegue tutta la pagina)."""
    valore = _campus(reparti=[r.come_dict() for r in reparti], forza_2d=forza_2d, key=CHIAVE_VETRINA,
                     default=None, height=ALTEZZA)
    if scheda := scheda_dal_clic(valore, st.session_state.get(_ULTIMO_CLIC)):
        st.session_state[_ULTIMO_CLIC] = (valore.get("n"), valore.get("t"))
        st.session_state[_DA_APRIRE] = scheda
        st.rerun(scope="app")
