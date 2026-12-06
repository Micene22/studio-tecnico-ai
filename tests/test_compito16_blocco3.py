"""Compito 16, blocco 3: tetti di spesa col piano gratuito e a pagamento (decisione di Paolo, 05/12/2026).
Col piano gratuito i tetti in euro sono solo informativi; frenano i limiti veri del piano. A pagamento i tetti bloccano."""
from types import SimpleNamespace

import pytest
from test_coda_schede import Mondo

from gare import gioco_api as api
from gare.coda_schede import Piano
from gare.costi import Tetti, controlla_tetti

TRE = [{"id": i, "id_fonte": f"PROVA-{i}", "documenti_ids": [i]} for i in (1, 2, 3)]


# ---------------------------------------------------------------- tetti in euro

@pytest.mark.parametrize("piano, atteso", [("gratuito", "avviso"), ("pagamento", "blocco")])
def test_tetto_superato_blocca_solo_a_pagamento(piano, atteso):
    tetti = Tetti(giorno=0.10, settimana=None, mese=None, cambio_usd_eur=0.9, piano=piano)
    c = controlla_tetti({"giorno": 0.09}, 0.05, tetti)
    assert c.stato == atteso
    assert ("non bloccano" in c.messaggio) == (piano == "gratuito")


@pytest.mark.parametrize("piano", ["gratuito", "pagamento"])
def test_conferma_del_giro_dice_se_il_tetto_ferma_le_schede(piano):
    spesa = SimpleNamespace(piano=piano, tetti={"giorno": 1.0, "settimana": None, "mese": None},
                            spese_eur={"giorno": 1.2, "settimana": 1.2, "mese": 1.2})
    c = api.conferma_giro(2, spesa)
    assert c["tetti_superati"] == ["giorno"] and c["gratuito"] == (piano == "gratuito")
    if piano == "gratuito":
        assert "solo un'informazione" in c["avviso"] and "si fermerà" not in c["avviso"]
    else:
        assert "si fermerà prima delle schede" in c["avviso"]


@pytest.mark.parametrize("piano, stato", [("gratuito", "superato (solo informativo)"), ("pagamento", "superato")])
def test_stati_della_spesa(piano, stato):
    spesa = SimpleNamespace(piano=piano, spese_eur={"giorno": 2.0, "mese": 0.5},
                            stato=lambda k: {"giorno": "superato", "mese": "ok"}[k])
    assert api.stati_spesa(spesa) == {"giorno": stato, "mese": "ok"}


def test_avviso_sulla_fatturazione_col_piano_gratuito():
    assert api.AVVISO_FATTURAZIONE == ("Piano gratuito: nessun addebito. Attenzione: se sul progetto Google è attiva la "
                                       "fatturazione, le chiamate si pagano davvero e i tetti vanno riattivati scegliendo "
                                       "'a pagamento'.")
    codice = (api.CARTELLA_PROGETTO / "gare" / "gioco_api.py").read_text(encoding="utf-8")
    assert '"avviso_piano": AVVISO_FATTURAZIONE if spesa.piano == "gratuito" else None' in codice
    js = (api.CARTELLA_PROGETTO / "vetrina" / "gioco.js").read_text(encoding="utf-8")
    assert "s.avviso_piano" in js and "Spesa equivalente" in js


# ---------------------------------------------------------------- limiti veri del piano gratuito nella coda

def test_tetto_delle_richieste_dai_limiti_veri():
    p = Piano(limiti_rpd={"gemini-3.6-flash": 20, "gemini-3.5-flash-lite": 500})
    assert p.tetto("gemini-3.6-flash") == 15 and p.tetto("gemini-3.5-flash-lite") == 375
    assert p.tetto("gemini-sconosciuto") == 15                       # limiti non verificati: prudente
    assert Piano(piano="pagamento", limiti_rpd={"gemini-3.6-flash": 20}).tetto("gemini-3.6-flash") is None


def test_gratuito_la_coda_si_ferma_al_limite_e_riprende_al_giro_dopo():
    m = Mondo({"gemini-3.6-flash": ["ok"], "gemini-3.8-flash": ["ok"], "gemini-3.5-flash-lite": ["ok"]})
    m.usate = {"gemini-3.6-flash": 14, "gemini-3.8-flash": 15, "gemini-3.5-flash-lite": 375}
    piano = Piano(attese_minuti=[], limiti_rpd={"gemini-3.6-flash": 20, "gemini-3.8-flash": 20,
                                                "gemini-3.5-flash-lite": 500})
    r = m.esegui([dict(e) for e in TRE], piano)
    assert r.piene == ["PROVA-1"] and r.restano == ["PROVA-2", "PROVA-3"]
    assert set(r.limiti) == {"gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"}
    assert any("limite del piano gratuito raggiunto" in x and "riprende al prossimo giro" in x for x in r.righe)


def test_pagamento_nessun_limite_prudente_sulle_richieste():
    m = Mondo({"gemini-3.6-flash": ["ok"], "gemini-3.8-flash": ["ok"], "gemini-3.5-flash-lite": ["ok"]})
    m.usate = {"gemini-3.6-flash": 40}
    r = m.esegui([dict(e) for e in TRE], Piano(piano="pagamento", attese_minuti=[], limiti_rpd={"gemini-3.6-flash": 20}))
    assert r.piene == ["PROVA-1", "PROVA-2", "PROVA-3"] and r.limiti == []


def test_429_ferma_il_modello_con_un_messaggio_chiaro():
    m = Mondo({"gemini-3.6-flash": ["429"], "gemini-3.8-flash": ["429"], "gemini-3.5-flash-lite": ["429"]})
    r = m.esegui([dict(e) for e in TRE], Piano(attese_minuti=[]))
    assert r.restano == ["PROVA-1", "PROVA-2", "PROVA-3"]
    assert any("limite di Google raggiunto (429)" in x for x in r.righe)


# ================================================================ B4: sintesi ibrida
import json

from test_requisiti import CV, scheda, servizio, unico_esito

from gare import sintesi_ibrida as si
from gare.llm_api import ErroreAPI, RispostaLLM

SCHEDA = scheda([servizio("analoghi", "S.03", 2_000_000)], fatturato=1_700_000, giovane=True)
SCHEDA_DICT = SCHEDA.model_dump(mode="json")


def nomi():
    return si.nomi_requisiti(SCHEDA_DICT, 2026)


def risposta_buona():
    return {"frasi": [{"requisito": n, "frase": f"(PROVA) {n}: la gara chiede {{richiesto}}, lo studio ha {{disponibile}}: {{esito}}."}
                      for n in nomi()],
            "punti_attenzione": ["(PROVA) In raggruppamento serve un giovane professionista."]}


class GeminiFinto:
    modello = "gemini-3.6-flash"

    def __init__(self, risposta=None, errore=None):
        self.risposta, self.errore, self.ricevuto = risposta, errore, []

    def genera(self, istruzioni, testo, schema):
        self.ricevuto.append(testo)
        if self.errore:
            raise self.errore
        return RispostaLLM(json.dumps(self.risposta), 900, 300, 0, self.modello)


def test_i_nomi_dipendono_solo_dalla_scheda():
    assert nomi() == [x.requisito for x in unico_esito(SCHEDA).esiti]


def test_a_gemini_parte_solo_la_scheda_mai_il_curriculum():
    g = GeminiFinto(risposta_buona())
    si.chiedi_frasi(g, "Gara (PROVA)", SCHEDA_DICT, nomi())
    [testo] = g.ricevuto
    assert set(json.loads(testo)) == {"titolo", "requisiti", "requisiti_generali", "nomi_requisiti"}
    for s in CV.servizi:                                     # nessuna riga del curriculum
        assert s.descrizione not in testo
    for anno, v in CV.fatturato.items():
        assert f"{v:g}" not in testo and str(int(v)) not in testo


def test_risposta_conforme_accettata():
    e = si.chiedi_frasi(GeminiFinto(risposta_buona()), "Gara", SCHEDA_DICT, nomi())
    assert e.stato == "ok" and set(e.frasi) == set(nomi()) and e.problemi == [] and e.token_ingresso == 900


@pytest.mark.parametrize("guasta, parola", [
    (lambda r: r["frasi"].pop(), "requisiti mancanti"),
    (lambda r: r["frasi"].append({"requisito": "Requisito inventato", "frase": "{esito}"}), "requisiti inventati"),
    (lambda r: r["frasi"][0].update(frase="Serve {importo}: {esito}"), "segnaposti non ammessi"),
    (lambda r: r["frasi"][0].update(frase="Servono 750.000 €: {esito}"), "numeri scritti da Gemini"),
    (lambda r: r["frasi"][0].update(frase="Requisito della gara"), "manca {esito}"),
    (lambda r: r["frasi"][0].update(frase="graffa sola { : {esito}"), "parentesi graffe"),
    (lambda r: r["punti_attenzione"].append("Entro 10 giorni"), "punto di attenzione con numeri"),
    (lambda r: r.update(punti_attenzione=["a", "b", "c", "d", "e"]), "punti di attenzione non validi"),
    (lambda r: r.pop("frasi"), "risposta senza frasi"),
])
def test_regole_violate_la_parte_di_gemini_si_scarta(guasta, parola):
    r = risposta_buona()
    guasta(r)
    e = si.chiedi_frasi(GeminiFinto(r), "Gara", SCHEDA_DICT, nomi())
    assert e.stato == "scartata" and e.frasi == {} and any(parola in p for p in e.problemi)


def test_errore_di_rete_nessun_crash():
    e = si.chiedi_frasi(GeminiFinto(errore=ErroreAPI("HTTP 503")), "Gara", SCHEDA_DICT, nomi())
    assert e.stato == "errore" and "503" in e.errore


def test_il_codice_riempie_i_valori_e_scrive_la_conclusione():
    esito = unico_esito(SCHEDA)
    e = si.chiedi_frasi(GeminiFinto(risposta_buona()), "Gara", SCHEDA_DICT, nomi())
    testo = si.componi([esito], e.frasi, e.punti)
    s03 = next(x for x in esito.esiti if x.requisito == "Servizi analoghi S.03")
    assert f"la gara chiede 2.000.000,00 €, lo studio ha {si._valore(s03, s03.disponibile)}: non soddisfatto" in testo
    assert "{" not in testo and "Punti di attenzione dal disciplinare" in testo
    assert testo.splitlines()[-1].startswith("Conclusione: solo in raggruppamento")
    assert "Non soddisfatti: Servizi analoghi S.03." in testo and "elencate sopra" not in testo


def test_conclusione_795324_si_regge_da_sola_con_le_tre_equivalenze():
    from gare.requisiti import EsitoLotto, EsitoRequisito
    nota = "qualificato per equivalenza ({}): verificare che il disciplinare non richieda la stessa destinazione"
    r = lambda nome, *note: EsitoRequisito(nome, None, "soddisfatto", note=[nota.format(n) for n in note])
    lotto = EsitoLotto(None, [r("Fatturato globale"), r("Servizi analoghi E.20", "E.08 → E.20", "E.22 → E.20"),
                              r("Servizi analoghi IA.02", "IA.03 → IA.02"), r("Servizi di punta E.20", "E.08 → E.20")],
                       "posso", "Posso partecipare",
                       ["in raggruppamento serve un giovane professionista (requisito della gara)"])
    assert si.conclusione([lotto]) == (
        "posso partecipare, a queste condizioni: in raggruppamento serve un giovane professionista (requisito della gara)."
        " Da verificare: " + nota.format("E.08 → E.20") + " (Servizi analoghi E.20, Servizi di punta E.20); "
        + nota.format("E.22 → E.20") + " (Servizi analoghi E.20); " + nota.format("IA.03 → IA.02")
        + " (Servizi analoghi IA.02).")
    assert si.componi([lotto], None, None).splitlines()[-1].startswith("Conclusione: posso partecipare, a queste condizioni:")


def test_senza_gemini_restano_esiti_e_conclusione_del_codice():
    testo = si.componi([unico_esito(SCHEDA)], None, None)
    assert "• Servizi analoghi S.03: non soddisfatto." in testo and "Punti di attenzione" not in testo
    assert "Conclusione:" in testo and "(PROVA)" not in testo


def test_fascicolo_compone_con_gli_esiti_di_oggi():
    lotti = [unico_esito(SCHEDA)]
    r = risposta_buona()
    ok = api.sintesi_fascicolo({"stato": "ok", "versione_prompt": si.VERSIONE_PROMPT,
                                "frasi": {"frasi": {f["requisito"]: f["frase"] for f in r["frasi"]},
                                          "punti": r["punti_attenzione"]}}, lotti)
    assert ok["con_gemini"] and "(PROVA)" in ok["testo"] and "curriculum non parte" in ok["nota"]
    scartata = api.sintesi_fascicolo({"stato": "scartata", "versione_prompt": si.VERSIONE_PROMPT, "frasi": None,
                                      "problemi": ["requisiti inventati: X"]}, lotti)
    assert not scartata["con_gemini"] and "scartate" in scartata["avviso"] and "(PROVA)" not in scartata["testo"]
    vecchia = api.sintesi_fascicolo({"stato": "ok", "versione_prompt": "sintesi_v1", "testo": "vecchia"}, lotti)
    assert "vecchia" not in vecchia["testo"] and vecchia["avviso"] is None
    assert api.sintesi_fascicolo(None, lotti)["testo"].startswith("Gara: ")


# ---------------------------------------------------------------- controlli prima della chiamata

class ArchivioFinto:
    def __init__(self, spese=None, richieste=0):
        self.spese, self.richieste = spese or {}, richieste

    def spese_periodi(self, _inizi):
        return self.spese

    def richieste_dal(self, _modello, _inizio):
        return self.richieste


def imp(piano="gratuito", profilo="standard", giorno=None):
    return SimpleNamespace(piano=piano, profilo_hardware=profilo, tetto_giorno_eur=giorno, tetto_settimana_eur=None,
                           tetto_mese_eur=None, cambio_usd_eur=0.9)


def test_controlli_gratuito_tetto_superato_solo_informativo():
    c = si.controlli(ArchivioFinto({"giorno": 5.0}, richieste=3), imp(giorno=0.01), "gemini-3.6-flash", 30_000)
    assert c["tetti"] == "avviso" and c["limite"] == {"usate": 3, "massimo": 20} and c["preventivo_eur"] > 0   # manuale: 100%


def test_controlli_gratuito_limite_del_piano_ferma():
    si.controlli(ArchivioFinto(richieste=19), imp(), "gemini-3.6-flash", 30_000)      # oltre il 75% dei giri: si può
    with pytest.raises(si.SintesiNonPossibile, match="Limite del piano gratuito raggiunto"):
        si.controlli(ArchivioFinto(richieste=20), imp(), "gemini-3.6-flash", 30_000)


def test_giri_al_75_per_cento_azioni_manuali_al_100():
    p = Piano(limiti_rpd={"gemini-3.6-flash": 20})
    assert p.tetto("gemini-3.6-flash") == 15 and p.tetto("gemini-3.6-flash", quota=1.0) == 20


def test_controlli_pagamento_il_tetto_blocca():
    with pytest.raises(si.SintesiNonPossibile, match="Tetto di spesa raggiunto"):
        si.controlli(ArchivioFinto({"giorno": 5.0}), imp("pagamento", giorno=0.01), "gemini-3.6-flash", 30_000)
    c = si.controlli(ArchivioFinto(richieste=99), imp("pagamento"), "gemini-3.6-flash", 30_000)
    assert c["limite"] is None and c["tetti"] == "ok"


def test_controlli_tutto_in_locale_niente_api():
    with pytest.raises(si.SintesiNonPossibile, match="tutto in locale"):
        si.controlli(ArchivioFinto(), imp(profilo="dati_in_casa"), "gemini-3.6-flash", 30_000)


# ================================================================ B5, E5, E7: azioni con conferma

POST = SimpleNamespace(method="POST", query_params={})


@pytest.mark.parametrize("funzione", [api.api_sintesi_dati, api.api_rifai_scheda_dati, api.api_ricerca_dati,
                                      api.api_riprova_raccolta_dati])
def test_azioni_spente_in_demo(monkeypatch, funzione):
    monkeypatch.setenv("MODALITA_DEMO", "1")
    with pytest.raises(api.RichiestaNonValida) as e:
        funzione(POST, {"id_procedura": "X", "conferma": True, "giorni": 7})
    assert e.value.stato == 403


@pytest.mark.parametrize("funzione", [api.api_sintesi_dati, api.api_rifai_scheda_dati, api.api_ricerca_dati,
                                      api.api_riprova_raccolta_dati])
def test_azioni_senza_conferma_rifiutate_prima_del_database(monkeypatch, funzione):
    monkeypatch.setattr(api.db, "connetti", lambda: pytest.fail("non doveva aprire il database"))
    with pytest.raises(api.RichiestaNonValida, match="conferma"):
        funzione(POST, {"id_procedura": "X", "giorni": 7})


@pytest.mark.parametrize("giorni", [0, 91, "7", 7.5, True, None])
def test_cerca_ora_giorni_validati(monkeypatch, giorni):
    from gare import ricerca_fondo
    monkeypatch.setattr(ricerca_fondo.RICERCA, "avvia", lambda *a, **k: pytest.fail("non doveva partire"))
    with pytest.raises(api.RichiestaNonValida, match="da 1 a 90"):
        api.api_ricerca_dati(POST, {"giorni": giorni, "conferma": True})


def test_cerca_ora_parte_una_volta_e_mai_durante_un_giro(monkeypatch):
    from gare import ricerca_fondo
    partite = []
    monkeypatch.setattr(api.avvio_manuale, "giro_in_corso", lambda: False)
    monkeypatch.setattr(ricerca_fondo.RICERCA, "avvia", lambda giorni: partite.append(giorni) or len(partite) == 1)
    assert api.api_ricerca_dati(POST, {"giorni": 30, "conferma": True})["ok"] and partite == [30]
    with pytest.raises(api.RichiestaNonValida, match="già una ricerca") as e:
        api.api_ricerca_dati(POST, {"giorni": 30, "conferma": True})
    assert e.value.stato == 409
    monkeypatch.setattr(api.avvio_manuale, "giro_in_corso", lambda: True)
    with pytest.raises(api.RichiestaNonValida, match="giro in corso"):
        api.api_ricerca_dati(POST, {"giorni": 30, "conferma": True})


def test_le_nuove_rotte_sono_protette():
    import gestionale
    rotte = {r.path: r for r in gestionale.app._routes} if hasattr(gestionale.app, "_routes") else None
    codice = (api.CARTELLA_PROGETTO / "gestionale.py").read_text(encoding="utf-8")
    for nome in ("api_sintesi", "api_rifai_scheda", "api_ricerca", "api_riprova_raccolta"):
        assert f"api.{nome}," in codice
        assert getattr(api, nome).__wrapped__ is getattr(api, nome + "_dati")      # passa da protetta()
    assert rotte is None or "/api/sintesi" in rotte


def test_cruscotto_e_gioco_condividono_la_ricerca():
    codice = (api.CARTELLA_PROGETTO / "cruscotto.py").read_text(encoding="utf-8")
    assert "return RICERCA" in codice


def test_sintesi_v1_restano_in_versioni():
    from datetime import datetime
    domande = []

    class Conn:
        def execute(self, sql, parametri=None):
            domande.append((sql, parametri))
            righe = [("x",)] if "to_regclass" in sql else [(datetime(2026, 1, 1, 9), "ok", "Testo di PROVA", "modello-PROVA")]
            return SimpleNamespace(fetchone=lambda: righe[0], fetchall=lambda: righe)

    assert api.sintesi_precedenti(Conn(), "P-1") == [{"quando": "2026-01-01T09:00:00", "stato": "ok",
                                                      "testo": "Testo di PROVA", "modello": "modello-PROVA"}]
    sql, parametri = domande[-1]
    assert "versione_prompt = 'sintesi_v1'" in sql and parametri == ("P-1",) and "DELETE" not in sql.upper()
    js = (api.CARTELLA_PROGETTO / "vetrina" / "gioco.js").read_text(encoding="utf-8")
    assert "f.sintesi_precedenti?.length" in js


def test_nomi_interi_e_frasi_salvate_con_i_nomi_troncati():
    from gare.requisiti import EsitoLotto, EsitoRequisito
    lungo = "Abilitazione: Certificazione ai sensi della norma UNI 11337-7:2018 o equivalente per il BIM Manager (PROVA)"
    x = EsitoRequisito(lungo, None, "soddisfatto")
    assert si.frase_per({lungo[:94]: "(PROVA) {esito}"}, lungo) == "(PROVA) {esito}"     # chiave troncata a 80+14
    assert si.frase_per({"Personale": "x"}, lungo) is None
    lotto = EsitoLotto(None, [x], "posso", "Posso partecipare", [])
    assert lungo in si.componi([lotto], None, None)
    sch = scheda(abilitazioni=["Laurea magistrale in geologia, abilitazione all'esercizio della professione e iscrizione "
                               "all'albo dei geologi (PROVA, testo lungo oltre ottanta caratteri)"])
    assert any(n.endswith("(PROVA, testo lungo oltre ottanta caratteri)") for n in si.nomi_requisiti(
        sch.model_dump(mode="json"), 2026))
