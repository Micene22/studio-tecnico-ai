"""Sintesi motivata: niente numeri nuovi rispetto agli esiti calcolati. Modello simulato, nessuna API."""
import json

from gare import requisiti as rq
from gare.llm_api import ErroreAPI, RispostaLLM
from gare.sintesi import controlla_numeri, dati_per_sintesi, scrivi_sintesi, valori
from test_requisiti import scheda, servizio, unico_esito


class ModelloFinto:
    modello = "gemini-finto"

    def __init__(self, testo=None, errore=None):
        self.testo, self.errore, self.richieste = testo, errore, []

    def genera(self, istruzioni, testo, schema):
        self.richieste.append(testo)
        if self.errore:
            raise self.errore
        return RispostaLLM(json.dumps({"sintesi": self.testo}), 1000, 120, 0, "gemini-finto")


def esiti_rtp():
    return [unico_esito(scheda([servizio("analoghi", "S.03", 2_000_000)], fatturato=1_700_000, giovane=True))]


def test_valori_letti_all_italiana_e_all_inglese():
    assert valori("servono 620.000,00 € e 0,40 volte") == {620000.0, 0.4}
    assert 2000000.0 in valori("2000000.0") and 1.15 in valori("1.15")


def test_sintesi_con_soli_numeri_degli_esiti_accettata():
    testo = ("Si può partecipare solo in raggruppamento: in S.03 lo studio ha 1.380.000 € di servizi su 2.000.000 € "
             "richiesti, servono 620.000 € da un mandante. Fatturato soddisfatto. Serve un giovane professionista.")
    esito = scrivi_sintesi(ModelloFinto(testo), "Gara di prova", esiti_rtp())
    assert esito.stato == "ok" and esito.numeri_non_trovati == []


def test_sintesi_con_un_numero_inventato_scartata():
    testo = "Servono circa 750.000 € da un mandante in S.03."  # 750.000 non è negli esiti
    esito = scrivi_sintesi(ModelloFinto(testo), "Gara di prova", esiti_rtp())
    assert esito.stato == "scartata" and esito.numeri_non_trovati == ["750.000"]


def test_il_modello_riceve_solo_gli_esiti_calcolati():
    modello = ModelloFinto("Esito da verificare.")
    scrivi_sintesi(modello, "Gara di prova", esiti_rtp())
    materiale = json.loads(modello.richieste[0])
    assert materiale["lotti"][0]["esito"].startswith("Solo in raggruppamento")
    assert any(r["requisito"] == "Servizi analoghi S.03" and r["mancante"] == "620.000,00 €"
               and r["richiesto"] == "2.000.000,00 €" for r in materiale["lotti"][0]["requisiti"])


def test_errore_api_nessun_crash():
    esito = scrivi_sintesi(ModelloFinto(errore=ErroreAPI("HTTP 503")), "Gara", esiti_rtp())
    assert esito.stato == "errore" and "503" in esito.errore


def test_controllo_numeri_ammette_i_conteggi_semplici():
    materiale = dati_per_sintesi("Gara", esiti_rtp())
    assert controlla_numeri("Su 2 lotti, 1 requisito manca.", materiale).ok


def test_un_numero_troncato_non_passa_per_somiglianza():
    materiale = dati_per_sintesi("Gara", esiti_rtp())  # contiene 620.000,00 € (mancante)
    assert not controlla_numeri("Servono 620 € in S.03.", materiale).ok


def test_importi_all_italiana_nel_materiale_e_accettati_dal_controllo():
    esiti = [unico_esito(scheda([servizio("analoghi", None, 13_831_646.5, prestazioni=["CSP", "CSE"])],
                                personale="5"))]
    materiale = dati_per_sintesi("Gara", esiti)
    assert "13.831.646,50 €" in materiale and "13831646.5" not in materiale
    personale = next(r for r in json.loads(materiale)["lotti"][0]["requisiti"] if r["requisito"] == "Personale")
    assert personale["richiesto"] == "5"                     # un numero di persone, non euro
    sintesi = ("Servono 13.831.646,50 € di servizi in CSP/CSE: lo studio ne ha 3.740.000,00 €, "
               "mancano 10.091.646,50 €.")
    assert controlla_numeri(sintesi, materiale).ok
