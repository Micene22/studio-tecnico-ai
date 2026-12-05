"""Pannello del Raccoglitore nel Riepilogo (compito 14): copertura per piattaforma, documenti scaricati,
gare bloccate con il motivo e il link per caricarle a mano, ultimo giro. Solo lettura."""
import streamlit as st

from gare.cruscotto_dati import NOMI_RACCOLTA
from gare.raccoglitore.archivio import copertura


def mostra_raccoglitore(raccolte: list[dict], demo: bool = False, ultimo_passo: str | None = None) -> None:
    st.markdown("##### Raccoglitore dei documenti")
    if demo:
        st.markdown("Nella demo il Raccoglitore non scarica niente.")
        return
    st.caption("Solo pagine pubbliche: robots.txt rispettato, una richiesta alla volta per sito, niente login, SPID "
               "o CAPTCHA. Dove non si può, la gara resta da caricare a mano con il link.")
    if ultimo_passo:
        st.markdown(ultimo_passo)
    if not raccolte:
        st.info("Nessuna raccolta ancora: parte con il giro del mattino o con «Avvia ora».")
        return
    righe = copertura(raccolte)
    tot = {k: sum(r[k] for r in righe) for k in ("gare", "documenti", "a_mano", "errori")}
    st.markdown(f"**{tot['documenti']} {'gara' if tot['documenti'] == 1 else 'gare'} su {tot['gare']}** con i documenti raccolti "
                f"({round(100 * tot['documenti'] / tot['gare'])}%) · {tot['a_mano']} da caricare a mano · "
                f"{tot['errori']} da riprovare")
    st.dataframe([{"Piattaforma": r["piattaforma"], "Gare": r["gare"], "Con documenti": r["documenti"],
                   "A mano": r["a_mano"], "Errori": r["errori"], "Raccolte": f"{r['percentuale']}%"} for r in righe],
                 hide_index=True, width="stretch", key="copertura_raccoglitore")
    bloccate = [r for r in raccolte if r["stato"] in ("da_caricare_a_mano", "da_controllare", "errore")]
    scaricate = [r for r in raccolte if r["stato"] == "scaricati"]
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        st.markdown(f"**Gare bloccate e perché** ({len(bloccate)})")
        for r in bloccate[:15]:
            link = f" · [apri il portale]({r['link']})" if r["link"].startswith(("http://", "https://")) else ""
            st.markdown(f"- **{r['id_fonte']}** · {NOMI_RACCOLTA[r['stato']]}: {r['motivo']}{link}")
        if not bloccate:
            st.caption("Nessuna.")
    with c2:
        st.markdown(f"**Documenti scaricati** ({len(scaricate)} {'gara' if len(scaricate) == 1 else 'gare'})")
        for r in scaricate[:15]:
            nomi = ", ".join(f["nome"] for f in r["file"][:4]) + (f" e altri {len(r['file']) - 4}" if len(r["file"]) > 4 else "")
            st.markdown(f"- **{r['id_fonte']}** · disciplinare: {r['disciplinare']}  \n  <small>{nomi}</small>",
                        unsafe_allow_html=True)
        if not scaricate:
            st.caption("Nessuna.")
