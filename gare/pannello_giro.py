"""Vista classica: pulsante «Avvia ora» con la conferma (compito 13). La stessa logica del /gioco (gioco_api)."""
from datetime import datetime, timedelta

import streamlit as st

from gare import avvio_manuale, gioco_api


def pulsante_avvia_ora():
    """Compito 13: il giro completo a mano, con conferma (schede in coda e tetti residui). Stesso lucchetto del
    pianificatore: se un giro è in corso il pulsante è disattivato. Mai nella demo (lì la funzione non si chiama)."""
    stato = gioco_api.stato_giro()
    if stato["in_corso"]:
        passo = stato["passo"]["nome"] if stato["passo"] else ""
        st.button("⏳ giro in corso", disabled=True, help=f"Passo: {passo}" if passo else None)
        return
    riquadro_fine_giro(stato["ultimo"])
    if not st.session_state.get("conferma_giro"):
        if st.button("▶️ Avvia ora", help="Ricerca TED, filtro, valutazione rapida e coda delle schede, come alle 06:00"):
            st.session_state["conferma_giro"] = True
            st.rerun()
        if (msg := st.session_state.pop("msg_giro", None)):
            (st.success if msg[0] == "ok" else st.error)(msg[1])
        return
    c = gioco_api.api_giro_dati()["conferma"]
    residui = ", ".join(f"{k}: {'nessun tetto' if v is None else f'{v:.2f} €'}" for k, v in c["residui"].items())
    st.info(f"Avviare ora il giro? Schede in coda: **{c['coda']}**. Resta dei tetti: {residui}.", icon="▶️")
    if c["avviso"]:
        st.warning(c["avviso"])
    si, no = st.columns(2)
    if si.button("Avvia il giro", type="primary"):
        try:
            avvio_manuale.avvia()
            st.session_state["msg_giro"] = ("ok", "Giro avviato in background: l'avanzamento è nella vista 3D (/gioco).")
        except avvio_manuale.AvvioNonPossibile as e:
            st.session_state["msg_giro"] = ("errore", str(e))
        st.session_state["conferma_giro"] = False
        st.rerun()
    if no.button("Annulla"):
        st.session_state["conferma_giro"] = False
        st.rerun()


def riquadro_fine_giro(u: dict | None, ora: datetime | None = None) -> None:
    """Compito 15: esito e numeri dell'ultimo giro, per le 24 ore dopo la fine (come il riquadro del /gioco)."""
    if not u or not u.get("fine"):
        return
    fine = datetime.fromisoformat(u["fine"])
    if (ora or datetime.now(fine.tzinfo)) - fine > timedelta(hours=24):
        return
    ok = u["esito"] == "ok"
    nome = gioco_api.NOMI_GIRO.get(u["giro"], u["giro"])
    righe = (u.get("numeri") or {}).get("righe") or ["I numeri del giro non si leggono adesso (database non raggiungibile)."]
    a_capo = "  \n"                                   # a capo in Markdown
    testo = (f"**Giro {nome} finito{'' if ok else ' con errori'}** · {fine:%d/%m %H:%M}" + a_capo
             + a_capo.join(righe) + ("" if ok else a_capo + "Dettagli e log nella sezione Esecuzione."))
    (st.success if ok else st.error)(testo, icon="✅" if ok else "⚠️")
