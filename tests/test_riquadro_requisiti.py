"""Riquadro Requisiti del cruscotto con AppTest: esito in testa, semafori, cosa serve al mandante, scheda v1."""
from streamlit.testing.v1 import AppTest


def app(versione):
    from datetime import date
    from pathlib import Path

    from gare.riquadro_requisiti import riquadro_requisiti
    from test_requisiti import scheda, servizio

    s = scheda([servizio("analoghi", "S.03", 2_000_000)], fatturato=1_700_000, giovane=True)
    profilo = Path(__file__).parent.parent.parent / "collaudo" / "profilo_demo_studio.toml" \
        if "__file__" in dir() else None
    riquadro_requisiti({"versione_prompt": versione, "scheda": s.model_dump(), "data_pubblicazione": date(2026, 11, 20),
                        "sintesi": None}, date(2026, 11, 30), profilo)


def test_riquadro_con_esito_semafori_e_mandante():
    at = AppTest.from_function(app, args=("scheda_v2",))
    at.run()
    assert not at.exception, at.exception
    assert any("Solo in raggruppamento" in w.value for w in at.warning)
    testo = " ".join(m.value for m in at.markdown)
    assert "🔴 **Servizi analoghi S.03**" in testo and "servono 620.000,00 € di servizi in S.03" in testo
    assert "🟢 **Fatturato globale**" in testo
    assert any("giovane professionista" in c.value for c in at.caption)


def test_scheda_v1_chiede_la_v2():
    at = AppTest.from_function(app, args=("scheda_v1",))
    at.run()
    assert not at.exception
    assert any("scheda v2" in c.value for c in at.caption)
