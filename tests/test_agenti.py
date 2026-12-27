"""Compito 10: uffici e agenti per funzione. Configurazione, stato di ogni agente (funzioni pure), clic dalla vetrina,
pannello con AppTest. Nessuna rete, nessun database: la scena 3D degli uffici si collauda a mano nel browser.
"""
import json
from datetime import date, datetime, timezone

import pytest
from test_home import BASE, OGGI, ULTIMA, database_finto, gara, giro, scadenza  # noqa: F401 (fixture)

from gare import cruscotto_dati as dati
from gare import home
from gare.agenti import AGENTI, UFFICI, Agente, per_chiave
from gare.decisioni import Decisione

QUANDO = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)


def stati_agenti(dati_agenti=None, **kw):
    base = dict(gare=[], ultima=ULTIMA, decisioni={}, schede={}, scadenze=[], oggi=OGGI,
                esiti_requisiti=({"posso": 0, "raggruppamento": 0, "non_posso": 0, "da_verificare": 0}, []))
    base.update(kw)
    return dati.stati_agenti(AGENTI, dati_agenti or dati.DatiAgenti(), base.pop("gare"), base.pop("ultima"),
                             base.pop("decisioni"), base.pop("schede"), base.pop("scadenze"), base.pop("oggi"), **base)


# ---------------------------------------------------------------- configurazione: un solo posto, tutto coerente

def test_configurazione_degli_agenti_valida():
    catalogo = json.loads((BASE / "vetrina" / "modelli" / "catalogo.json").read_text(encoding="utf-8"))
    chiavi = [a.chiave for a in AGENTI]
    assert len(chiavi) == len(set(chiavi))
    for a in AGENTI:
        assert a.regola in dati.REGOLE_AGENTI
        assert a.ufficio in UFFICI and a.ufficio != "contabilita"          # Contabilità chiusa: nessun agente
        assert a.pagina is None or a.pagina in home.SCHEDE[1:]              # ogni pagina esiste
        assert 0 <= a.personaggio < len(catalogo["personaggi"]["file"])
        # compito 17: gli agenti dell'Archivio dello studio vivono solo nel gioco (nessuna pagina della vista classica)
        if a.ufficio == "archivio_studio":
            assert a.attivo and a.pagina is None and a.regola.startswith("studio_")
        elif a.ufficio == "redazione":
            assert a.attivo and a.pagina is None and a.regola == "redazione"
        else:
            assert (a.pagina is None) == (not a.attivo) == (a.regola == "in_arrivo")
    assert {a.ufficio for a in AGENTI} == set(UFFICI)                       # ogni ufficio ha i suoi agenti
    assert [a.nome for a in AGENTI if a.ufficio == "email"] == ["Lettura", "Scrittura", "Invio"]
    assert {a.chiave for a in AGENTI if a.spesa} == {"lettore", "relatore"}
    assert per_chiave("lettore").ufficio == "schede" and per_chiave("nessuno") is None


def test_ogni_regola_e_usata_e_ogni_agente_ha_uno_stato():
    s = stati_agenti()
    assert set(s) == {a.chiave for a in AGENTI}
    assert {a.regola for a in AGENTI} == set(dati.REGOLE_AGENTI)
    assert all(v.stato in dati.STATI_REPARTO for v in s.values())
    assert [s[k].stato for k in ("lettura", "scrittura", "invio")] == ["in_arrivo"] * 3


# ---------------------------------------------------------------- stati per agente dai dati

def test_sistema_fermo_nessun_agente_al_lavoro():
    s = stati_agenti()
    assert all(v.stato in ("fermo", "in_arrivo") for v in s.values())


def test_ricercatore_e_valutatore_al_lavoro_solo_con_una_ricerca_in_corso():
    s = stati_agenti(ricerca_in_corso=True)
    assert s["ricercatore"].stato == s["valutatore"].stato == "lavoro"
    assert s["lettore"].stato == "fermo"                                    # gli altri non si muovono per finta
    assert stati_agenti(giro_in_corso="mattina")["ricercatore"].stato == "lavoro"


def test_ricercatore_in_errore_e_ultimo_lavoro_con_i_numeri():
    da = dati.DatiAgenti(esaminati=20, passati=4, errori_ricerca=[(QUANDO, "TED non risponde")])
    s = stati_agenti(da, ultima=dati.UltimaRicerca(iniziata=QUANDO, trovati=20, nuovi=5, rettifiche=1, errore="timeout"))
    r = s["ricercatore"]
    assert r.stato == "errore" and "timeout" in r.motivo
    assert r.ultimo_lavoro.startswith("20 bandi letti, 4 passati il filtro · 20 avvisi da TED, 5 nuovi")
    assert r.esito == "errore" and r.quando == QUANDO
    assert len(r.errori) == 1 and "TED non risponde" in r.errori[0]
    assert stati_agenti(giri={"mattina": giro("mattina", 2, ricerca=1)})["ricercatore"].stato == "errore"


def test_valutatore_in_attesa_con_bandi_da_valutare():
    s = stati_agenti(gare=[gara("a", triage="da_valutare", pertinente=None), gara("b")])
    assert s["valutatore"].stato == "attesa" and s["valutatore"].motivo.startswith("1 bando da valutare")


def test_lettore_spesa_modello_e_qualita_ridotta():
    da = dati.DatiAgenti(scheda_ultima={"creato": QUANDO, "modello": "gemini-flash-lite", "qualita": "ridotta",
                                        "id_fonte": "123-2026"},
                         spesa={"scheda_disciplinare": {"chiamate": 6, "costo_eur": 0.61, "mese_eur": 0.2},
                                "sintesi": {"chiamate": 4, "costo_eur": 0.05, "mese_eur": 0.05}})
    schede = {"P1": {"qualita": "ridotta", "creato": QUANDO}}
    s = stati_agenti(da, schede=schede)
    l = s["lettore"]
    assert l.stato == "attesa" and "qualità ridotta" in l.motivo
    assert l.ridotta and l.modello == "gemini-flash-lite"
    assert l.spesa == {"chiamate": 6, "costo_eur": 0.61, "mese_eur": 0.2}
    assert s["relatore"].spesa["chiamate"] == 4
    assert s["ricercatore"].spesa is None and s["verificatore"].spesa is None   # niente API, niente spesa
    assert stati_agenti(da, coda_schede=3)["lettore"].motivo == "3 schede in coda"
    assert stati_agenti(da, giro_in_corso="pomeriggio")["lettore"].stato == "lavoro"
    assert stati_agenti(da, giri={"sera": giro("sera", 1, coda_schede=1)})["lettore"].stato == "errore"


def test_verificatore_conta_i_lotti_come_il_riquadro_requisiti():
    esiti = ({"posso": 1, "raggruppamento": 5, "non_posso": 0, "da_verificare": 2}, [])
    s = stati_agenti(esiti_requisiti=esiti, schede={"a": {}, "b": {}}, gare=[gara("a")])
    v = s["verificatore"]
    assert v.ultimo_lavoro == "2 schede verificate, 8 lotti: 1 posso, 5 in raggruppamento, 0 non posso, 2 da verificare"
    assert v.stato == "attesa"                                              # "a" ha i requisiti e nessuna decisione
    rotto = stati_agenti(esiti_requisiti=(esiti[0], ["b: ValueError: x"]))["verificatore"]
    assert rotto.stato == "errore" and rotto.errori == ["b: ValueError: x"]


def test_relatore_errore_sull_ultima_sintesi():
    da = dati.DatiAgenti(sintesi_ultima={"creato": QUANDO, "stato": "errore", "modello": "gemini", "id_fonte": "9-2026"},
                         sintesi_conteggi={"ok": 2, "errore": 1})
    r = stati_agenti(da)["relatore"]
    assert r.stato == "errore"
    assert r.ultimo_lavoro == "Sintesi di 9-2026: errore · 2 valide, 0 scartate, 1 non riuscite"


def test_archivista_e_segretario_come_scadenziario_e_decisioni():
    dec = {"a": Decisione("TED", "a", 1, "partecipo", creato=QUANDO)}
    s = stati_agenti(gare=[gara("a"), gara("b")], decisioni=dec, scadenze=[scadenza(3), scadenza(20)])
    assert s["archivista"].stato == "attesa" and s["archivista"].motivo == "1 gara da decidere"
    assert "1 partecipo, 0 da approfondire, 0 scartate" in s["archivista"].ultimo_lavoro
    assert s["segretario"].stato == "attesa" and s["segretario"].motivo == "1 scadenza a meno di 7 giorni"
    assert s["segretario"].ultimo_lavoro.startswith("2 scadenze in arrivo, prossima:")
    assert stati_agenti(scadenze=[scadenza(30)])["segretario"].stato == "fermo"


def test_leggi_dati_agenti_con_un_database_finto():
    class Conn:
        def execute(self, sql, p=()):
            self.sql = sql
            return self

        def fetchone(self):
            return ("coda_schede",)

        def fetchall(self):
            s = self.sql
            if s.startswith("SELECT id FROM esecuzioni"):
                return [(7,)]
            if "FROM esiti_filtro" in s:
                return [(20, 4)]
            if "FILTER (WHERE stato = 'valutato')" in s:
                return [(4, 3)]
            if "GROUP BY compito" in s:
                return [("scheda_disciplinare", 6, 0.6, 0.2)]
            if "FROM sintesi_requisiti GROUP BY stato" in s:
                return [("ok", 2)]
            return []

    d = dati.leggi_dati_agenti(Conn(), ora=QUANDO)
    assert (d.esaminati, d.passati, d.triage_valutati, d.triage_pertinenti) == (20, 4, 4, 3)
    assert d.spesa == {"scheda_disciplinare": {"chiamate": 6, "costo_eur": 0.6, "mese_eur": 0.2}}
    assert d.sintesi_conteggi == {"ok": 2} and d.scheda_ultima is None


# ---------------------------------------------------------------- clic dalla vetrina

def test_clic_su_un_agente_dalla_vetrina():
    assert home.agente_dal_clic({"agente": "lettore", "n": 1, "t": 5}, None) == (True, "lettore")
    assert home.agente_dal_clic({"agente": "lettore", "n": 1, "t": 5}, (1, 5)) == (False, None)   # già gestito
    assert home.agente_dal_clic({"agente": None, "n": 2, "t": 6}, None) == (True, None)          # uscita: chiude
    assert home.agente_dal_clic({"agente": "invio", "n": 3, "t": 7}, None) == (False, None)      # in arrivo
    assert home.agente_dal_clic({"agente": "boh", "n": 3, "t": 7}, None) == (False, None)
    assert home.agente_dal_clic({"scheda": "Risultati", "n": 3, "t": 7}, None) == (False, None)  # vecchio formato
    assert home.agente_dal_clic(None, None) == (False, None)


def test_file_degli_uffici_e_ripiego_2d():
    cartella = BASE / "vetrina"
    scena = (cartella / "scena.js").read_text(encoding="utf-8")
    ripiego = (cartella / "ripiego.js").read_text(encoding="utf-8")
    pagina = (cartella / "index.html").read_text(encoding="utf-8")
    assert 'from "./ufficio.js"' in scena and "← Campus" in pagina
    assert "data-agente" in ripiego and "Ufficio chiuso" in ripiego      # 2D: uffici come elenco di agenti
    assert "args.agenti" in pagina


# ---------------------------------------------------------------- pannello: scritto una volta, configurato per agente

def _app_pannello(chiave, **stato):
    from streamlit.testing.v1 import AppTest

    def script(chiave, stato):
        import streamlit as st

        from gare.agenti import per_chiave
        from gare.cruscotto_dati import StatoAgente
        from gare.pannello_agente import pannello_agente

        def apri(scheda):
            st.session_state["aperta"] = scheda

        def chiudi():
            st.session_state["chiuso"] = True

        pannello_agente(per_chiave(chiave), StatoAgente(chiave, **stato), apri_pagina=apri, chiudi=chiudi)

    return AppTest.from_function(script, args=(chiave, stato), default_timeout=20).run()


def test_pannello_con_spesa_modello_ridotto_errori_e_pulsante():
    app = _app_pannello("lettore", stato="attesa", motivo="1 scheda di qualità ridotta da rifare",
                        ultimo_lavoro="Scheda di 123-2026 (qualità ridotta)", quando=QUANDO, esito="completa",
                        errori=["01/12 10:00 · gemini: 429"], modello="gemini-flash-lite", ridotta=True,
                        spesa={"chiamate": 6, "costo_eur": 0.609, "mese_eur": 0.2})
    assert not app.exception
    testo = " ".join(m.value for m in app.markdown)
    assert "Lettore" in testo and "scheda del disciplinare" in testo and "in attesa" in testo
    assert "Scheda di 123-2026 (qualità ridotta)" in testo and "01/12/2026" in testo and "esito: completa" in testo
    assert "gemini: 429" in testo
    assert "6 chiamate · 0,61 € in tutto · 0,20 € questo mese" in testo
    assert "qualità ridotta" in app.warning[0].value
    app.button(key="apri_lettore").click().run()
    assert app.session_state["aperta"] == "Risultati"
    app.button(key="chiudi_lettore").click().run()
    assert app.session_state["chiuso"] is True


def test_pannello_senza_api_e_agente_in_arrivo():
    app = _app_pannello("segretario", stato="fermo", motivo="Nessuna scadenza vicina", ultimo_lavoro="4 scadenze in arrivo",
                        modello="nessun modello: date dalla scheda o da TED")
    assert not app.exception
    testo = " ".join(m.value for m in app.markdown)
    assert "Spesa API" not in testo and not app.warning
    assert "Nessun errore registrato." in [c.value for c in app.caption]
    assert app.button(key="apri_segretario").label == "Apri «Scadenziario»"
    grigio = _app_pannello("invio", stato="in_arrivo", motivo="Funzione non ancora attiva")
    assert not grigio.exception and not grigio.button
    assert "Funzione in arrivo: non ancora attiva." in [c.value for c in grigio.caption]


def test_home_con_agente_scelto_mostra_il_pannello(database_finto):
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(BASE / "cruscotto.py"), default_timeout=30).run()
    assert not app.exception
    app.session_state[home.CHIAVE_AGENTE] = "ricercatore"           # quello che lascia home.campus dopo il clic
    app.run()
    assert not app.exception
    testo = " ".join(m.value for m in app.markdown)
    # stessi numeri del Riepilogo (ULTIMA: 40 avvisi, 12 nuovi, 1 rettifica)
    assert "Ricercatore" in testo and "40 avvisi da TED, 12 nuovi, 1 rettifiche" in testo
    app.button(key="apri_ricercatore").click().run()
    assert not app.exception
    assert app.session_state[home.CHIAVE_SCHEDE] == "Riepilogo"


@pytest.mark.parametrize("chiave", [a.chiave for a in AGENTI if a.attivo])
def test_ogni_agente_attivo_ha_il_pannello_nella_home(database_finto, chiave):
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(BASE / "cruscotto.py"), default_timeout=30)
    app.session_state[home.CHIAVE_AGENTE] = chiave
    app.run()
    assert not app.exception
    agente: Agente = per_chiave(chiave)
    if agente.pagina is None:                    # Archivio dello studio: il pannello c'è, il pulsante no (solo nel gioco)
        assert not [b for b in app.button if b.key == f"apri_{chiave}"]
        return
    assert app.button(key=f"apri_{chiave}").label == f"Apri «{agente.pagina}»"
