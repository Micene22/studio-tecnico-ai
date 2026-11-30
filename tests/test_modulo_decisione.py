"""Modulo della decisione nel cruscotto, provato con AppTest di Streamlit (nessun database).

Riproduce il bug del collaudo del 30/11/2026: Scarto senza motivo -> errore -> la scelta tornava su "Partecipo"
-> scelto il motivo e registrato -> veniva salvato PARTECIPO.
"""
from streamlit.testing.v1 import AppTest


def app():
    import streamlit as st

    from gare.modulo_decisione import modulo_decisione

    salvate = st.session_state.setdefault("salvate", [])
    modulo_decisione(fonte="TED", id_procedura="p-795324", bando_id=1, id_fonte="795324-2026",
                     descrizione_gara="Provveditorato Campania – Progettazione caserma", scadenza=None, attuale=None,
                     registra=lambda d: salvate.append((d.decisione, d.motivo_scarto, d.nota)))


def avvia() -> AppTest:
    at = AppTest.from_function(app)
    at.run()
    assert not at.exception
    return at


def test_nessuna_decisione_preselezionata_e_gara_indicata():
    at = avvia()
    assert at.radio[0].value is None and at.selectbox[0].value is None
    assert "795324-2026" in at.markdown[0].value
    assert at.button[0].label == "Registra la decisione per 795324-2026"
    at.button[0].click().run()
    assert at.error[0].value.startswith("Scegli una decisione")
    assert at.session_state["salvate"] == []


def test_dopo_l_errore_la_scelta_resta_e_si_salva_lo_scarto():
    at = avvia()
    at.radio[0].set_value("scarto")
    at.button[0].click().run()
    assert "serve un motivo" in at.error[0].value
    assert at.radio[0].value == "scarto"            # NON torna su Partecipo
    assert at.session_state["salvate"] == []

    at.selectbox[0].set_value("requisiti")
    at.text_input[0].set_value("Collaudo")
    at.button[0].click().run()
    assert not at.exception
    assert at.session_state["salvate"] == [("scarto", "requisiti", "Collaudo")]
    assert any("Registrato per 795324-2026: Scarto" in s.value for s in at.success)
    assert at.radio[0].value is None                # modulo nuovo e vuoto per la decisione successiva


def test_partecipo_non_porta_con_se_il_motivo():
    at = avvia()
    at.radio[0].set_value("partecipo")
    at.selectbox[0].set_value("importo")
    at.button[0].click().run()
    assert at.session_state["salvate"] == [("partecipo", None, "")]
