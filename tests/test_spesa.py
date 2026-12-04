"""Tetti di spesa per periodo, confini di giorno/settimana/mese in ora italiana, impostazioni locali vs .env."""
import json
from datetime import datetime, timezone

import pytest

from gare import cruscotto_dati as dati
from gare import impostazioni
from gare.costi import FUSO, Tetti, controlla_tetti, inizi_periodi, prezzo_modello

# ---------------------------------------------------------------- periodi


def test_inizi_dei_periodi_in_ora_italiana():
    # mercoledì 3 dicembre 2026, 15:20 a Roma
    inizi = inizi_periodi(datetime(2026, 12, 3, 15, 20, tzinfo=FUSO))
    assert inizi["giorno"] == datetime(2026, 12, 3, 0, 0, tzinfo=FUSO)
    assert inizi["settimana"] == datetime(2026, 11, 30, 0, 0, tzinfo=FUSO)  # lunedì
    assert inizi["mese"] == datetime(2026, 12, 1, 0, 0, tzinfo=FUSO)


def test_mezzanotte_italiana_non_e_mezzanotte_utc():
    # 30/11 ore 23:30 UTC = 1/12 ore 00:30 a Roma: è già il nuovo giorno, la nuova settimana? (no: martedì) e il nuovo mese
    inizi = inizi_periodi(datetime(2026, 11, 30, 23, 30, tzinfo=timezone.utc))
    assert inizi["giorno"] == datetime(2026, 12, 1, 0, 0, tzinfo=FUSO)
    assert inizi["mese"] == datetime(2026, 12, 1, 0, 0, tzinfo=FUSO)
    assert inizi["settimana"] == datetime(2026, 11, 30, 0, 0, tzinfo=FUSO)


def test_lunedi_e_primo_del_mese():
    lunedi = inizi_periodi(datetime(2026, 11, 30, 0, 0, tzinfo=FUSO))  # lunedì 30 novembre, mezzanotte
    assert lunedi["settimana"] == lunedi["giorno"] == datetime(2026, 11, 30, tzinfo=FUSO)
    domenica = inizi_periodi(datetime(2026, 11, 29, 23, 59, tzinfo=FUSO))
    assert domenica["settimana"] == datetime(2026, 11, 23, tzinfo=FUSO)
    assert domenica["mese"] == datetime(2026, 11, 1, tzinfo=FUSO)


def test_cambio_dell_ora_legale():
    # domenica 29 marzo 2026: ora legale. L'inizio del giorno resta mezzanotte (UTC+1), non le 01:00
    inizi = inizi_periodi(datetime(2026, 3, 29, 12, 0, tzinfo=FUSO))
    assert inizi["giorno"].utcoffset().total_seconds() == 3600
    assert inizi["giorno"].hour == 0


# ---------------------------------------------------------------- tetti

TETTI = Tetti(giorno=1.0, settimana=5.0, mese=None, cambio_usd_eur=0.9, piano="pagamento")


def test_vale_il_tetto_piu_stretto_che_scatta():
    spese = {"giorno": 0.95, "settimana": 2.0, "mese": 50.0}
    controllo = controlla_tetti(spese, 0.10, TETTI)
    assert controllo.stato == "blocco" and "giornaliero" in controllo.messaggio
    # il mese non ha tetto: anche 50 € non bloccano
    assert controlla_tetti({"giorno": 0.0, "settimana": 0.0, "mese": 50.0}, 0.1, TETTI).stato == "ok"


def test_piano_gratuito_il_tetto_superato_avvisa_e_non_blocca():
    gratuito = Tetti(giorno=1.0, settimana=5.0, mese=None, cambio_usd_eur=0.9, piano="gratuito")
    controllo = controlla_tetti({"giorno": 0.95, "settimana": 2.0, "mese": 0.0}, 0.10, gratuito)
    assert controllo.stato == "avviso" and "non bloccano" in controllo.messaggio and "giornaliero" in controllo.messaggio


def test_avviso_all_80_per_cento_del_settimanale():
    controllo = controlla_tetti({"giorno": 0.0, "settimana": 3.9, "mese": 0.0}, 0.2, TETTI)
    assert controllo.stato == "avviso" and "settimanale" in controllo.messaggio


def test_nessun_tetto_nessun_blocco():
    libero = Tetti(None, None, None, 0.9)
    assert controlla_tetti({"giorno": 1000.0, "settimana": 1000.0, "mese": 1000.0}, 100.0, libero).stato == "ok"


# ---------------------------------------------------------------- impostazioni locali

@pytest.fixture
def ambiente(monkeypatch):
    for nome in ("SPESA_API_MENSILE_MAX_EUR", "CAMBIO_USD_EUR", "GEMINI_PIANO_PAGAMENTO"):
        monkeypatch.setenv(nome, "")
    return monkeypatch


def test_predefiniti_piano_gratuito_e_cambio_da_aggiornare(tmp_path, ambiente):
    imp = impostazioni.carica(tmp_path / "manca.json")
    assert imp.piano == "gratuito" and not imp.piano_pagamento
    assert imp.cambio_usd_eur == 0.92 and imp.cambio_da_aggiornare
    assert (imp.tetto_giorno_eur, imp.tetto_settimana_eur, imp.tetto_mese_eur) == (None, None, None)


def test_il_env_e_solo_il_valore_di_partenza(tmp_path, ambiente):
    ambiente.setenv("SPESA_API_MENSILE_MAX_EUR", "20")
    ambiente.setenv("CAMBIO_USD_EUR", "0,95")
    imp = impostazioni.carica(tmp_path / "manca.json")
    assert imp.tetto_mese_eur == 20 and imp.cambio_usd_eur == 0.95 and imp.origini["tetto_mese_eur"] == ".env"
    assert not imp.cambio_da_aggiornare


def test_le_impostazioni_hanno_la_precedenza_anche_quando_tolgono_un_tetto(tmp_path, ambiente):
    ambiente.setenv("SPESA_API_MENSILE_MAX_EUR", "20")
    ambiente.setenv("GEMINI_PIANO_PAGAMENTO", "true")
    file = tmp_path / "impostazioni.json"
    impostazioni.salva(impostazioni.Impostazioni(tetto_giorno_eur=1.5, tetto_mese_eur=None, piano="gratuito",
                                                 cambio_usd_eur=0.93), file)
    imp = impostazioni.carica(file)
    assert imp.tetto_mese_eur is None and imp.origini["tetto_mese_eur"] == "impostazioni"  # tolto dal cruscotto
    assert imp.tetto_giorno_eur == 1.5 and imp.piano == "gratuito" and imp.cambio_usd_eur == 0.93
    assert json.loads(file.read_text(encoding="utf-8"))["piano"] == "gratuito"


def test_valori_non_validi_rifiutati_e_file_rovinato(tmp_path, ambiente):
    with pytest.raises(ValueError):
        impostazioni.salva(impostazioni.Impostazioni(piano="premium"), tmp_path / "x.json")
    with pytest.raises(ValueError):
        impostazioni.salva(impostazioni.Impostazioni(tetto_giorno_eur=-1), tmp_path / "x.json")
    rovinato = tmp_path / "rovinato.json"
    rovinato.write_text("{non json", encoding="utf-8")
    assert impostazioni.carica(rovinato).piano == "gratuito"


def test_piano_gratuito_blocca_i_riservati(tmp_path, ambiente, monkeypatch):
    from gare import segreti
    from gare.llm_api import ConfigGemini

    monkeypatch.setattr(segreti, "leggi_chiave", lambda f="gemini": segreti.Chiave("AIza" + "x" * 35, "file"))
    file = tmp_path / "impostazioni.json"
    monkeypatch.setattr(impostazioni, "FILE_IMPOSTAZIONI", file)
    impostazioni.salva(impostazioni.Impostazioni(piano="gratuito"), file)
    assert ConfigGemini.da_env().piano_pagamento is False
    impostazioni.salva(impostazioni.Impostazioni(piano="pagamento"), file)
    assert ConfigGemini.da_env().piano_pagamento is True


# ---------------------------------------------------------------- cruscotto

class ConnChiamate:
    """Finta tabella chiamate_api: (creato, costo_eur). Risponde alle query di leggi_spesa."""
    def __init__(self, chiamate):
        self.chiamate, self.risposta = chiamate, None

    def execute(self, sql, parametri=()):
        if "to_regclass" in sql:
            self.risposta = ("chiamate_api",)
        else:
            dopo = [c for t, c in self.chiamate if t >= parametri[0]]
            self.risposta = (sum(dopo),) if "SUM(costo_eur), 0) FROM" in sql else (len(dopo), 0, 0, 0.0)
        return self

    def fetchone(self):
        return self.risposta


CHIAMATE_DEMO = [(datetime(2026, 11, 30, 11, tzinfo=FUSO), 0.30), (datetime(2026, 12, 1, 10, tzinfo=FUSO), 0.347)]


def test_spesa_della_demo_dalla_data_della_demo(monkeypatch):
    """Demo al 01/12/2026 (martedì): oggi e mese = solo il 1/12; la settimana parte da lunedì 30/11, quindi qui è più
    del mese. Nella demo la data reale non conta più (prima «oggi» risultava 0 e la settimana partiva dal lunedì reale)."""
    from gare import demo

    monkeypatch.setenv("MODALITA_DEMO", "1")
    monkeypatch.setattr(demo, "data_demo", lambda *_: datetime(2026, 12, 1).date())
    s = dati.leggi_spesa(ConnChiamate(CHIAMATE_DEMO), impostazioni.Impostazioni())
    assert s.spese_eur == {"giorno": pytest.approx(0.347), "settimana": pytest.approx(0.647), "mese": pytest.approx(0.347)}
    assert s.uso_giorno["chiamate"] == 1
    monkeypatch.setenv("MODALITA_DEMO", "")
    assert dati.ora_della_spesa() is None                                   # uso reale: la data di oggi


@pytest.mark.parametrize("giorno", range(1, 32))
def test_periodi_coerenti_tutto_dicembre(giorno):
    """Oggi <= settimana e oggi <= mese sempre; settimana <= mese quando la settimana comincia nel mese."""
    ora = datetime(2026, 12, giorno, 18, tzinfo=FUSO)
    chiamate = [(datetime(2026, 11, 25, 9, tzinfo=FUSO), 1.0)] + [
        (datetime(2026, 12, g, 9, tzinfo=FUSO), 0.1) for g in range(1, giorno + 1)]
    s = dati.leggi_spesa(ConnChiamate(chiamate), impostazioni.Impostazioni(), ora=ora)
    p = s.spese_eur
    assert p["giorno"] <= p["settimana"] and p["giorno"] <= p["mese"]
    if inizi_periodi(ora)["settimana"] >= inizi_periodi(ora)["mese"]:
        assert p["settimana"] <= p["mese"]

def test_quote_e_stati_della_spesa():
    s = dati.Spesa({"giorno": 0.9, "settimana": 1.0, "mese": 2.0}, {}, {"giorno": 1.0, "settimana": 1.0, "mese": None},
                   "gratuito", 0.92, True)
    assert s.stato("giorno") == "oltre l'80%" and s.stato("settimana") == "superato"
    assert s.stato("mese") == "nessun tetto" and s.quota("mese") is None


def test_limiti_del_piano_gratuito_con_fonte_e_data():
    """Valori letti dal PM nella pagina Rate limit di AI Studio dell'account, 30/11/2026."""
    limiti = prezzo_modello("gemini-3.8-flash").gratuito
    assert (limiti.richieste_al_minuto, limiti.token_al_minuto, limiti.richieste_al_giorno) == (5, 250_000, 20)
    assert limiti.verificato == "2026-11-30" and "AI Studio" in limiti.fonte


def test_prezzo_che_cambia_a_una_data():
    """gemini-3.8-flash: 0,75/3,75 $ fino al 31/12/2026, 1,50/7,50 $ dal 1/1/2027 (listino del 30/11/2026)."""
    from datetime import date
    dicembre = prezzo_modello("gemini-3.8-flash", oggi=date(2026, 12, 31))
    assert (dicembre.usd_ingresso, dicembre.usd_uscita) == (0.75, 3.75) and dicembre.verificato == "2026-11-30"
    gennaio = prezzo_modello("gemini-3.8-flash", oggi=date(2027, 1, 1))
    assert (gennaio.usd_ingresso, gennaio.usd_uscita) == (1.50, 7.50)


def test_modelli_senza_limiti_restano_non_verificati_e_pro_non_disponibile():
    from gare.costi import limiti_gratuiti
    ignoto = limiti_gratuiti("gemini-3.7-flash")  # non riportato nella pagina letta
    assert not ignoto.noti and ignoto.token_al_minuto is None and not ignoto.non_disponibile
    assert limiti_gratuiti("gemini-3.1-pro").non_disponibile
    assert not limiti_gratuiti("gemini-3.5-flash-lite").non_disponibile
    assert "non disponibile col piano gratuito" in dati.descrivi_prezzo("gemini-2.5-pro")


def test_contatori_dei_limiti_con_avviso_all_80_per_cento():
    from gare.costi import limiti_gratuiti
    uso = {"richieste_oggi": 17, "richieste_minuto": 1, "token_minuto": 260_000, "ultimo_429": None}
    k = {c.nome: c for c in dati.contatori_limiti(uso, limiti_gratuiti("gemini-3.8-flash"))}
    assert k["Richieste oggi"].stato == "oltre l'80%"            # 17 / 20
    assert k["Richieste nell'ultimo minuto"].stato == "ok"        # 1 / 5
    assert k["Token nell'ultimo minuto"].stato == "raggiunto"     # 260k / 250k
    ignoti = dati.contatori_limiti(uso, limiti_gratuiti("gemini-3.7-flash"))
    assert all(c.stato == "limite non verificato" for c in ignoti)


def test_429_recente_mostrato_come_limite_di_google():
    ora = datetime(2026, 11, 30, 12, 0, tzinfo=FUSO)
    assert dati.limite_google_recente({"ultimo_429": datetime(2026, 11, 30, 11, 30, tzinfo=FUSO)}, ora)
    assert not dati.limite_google_recente({"ultimo_429": datetime(2026, 11, 30, 9, 0, tzinfo=FUSO)}, ora)
    assert not dati.limite_google_recente({"ultimo_429": None}, ora)


# ---------------------------------------------------------------- modello Gemini

def test_modello_scelto_dal_cruscotto_vince_sul_env(tmp_path, ambiente):
    ambiente.setenv("GEMINI_MODEL", "gemini-3.8-flash")
    file = tmp_path / "impostazioni.json"
    assert impostazioni.carica(file).modello_gemini == "gemini-3.8-flash"  # dal .env
    impostazioni.salva(impostazioni.Impostazioni(modello_gemini="gemini-3.5-flash-lite"), file)
    imp = impostazioni.carica(file)
    assert imp.modello_gemini == "gemini-3.5-flash-lite" and imp.origini["modello_gemini"] == "impostazioni"
    # salvare senza modello non lo cancella dal .env: torna quello del .env
    impostazioni.salva(impostazioni.Impostazioni(), file)
    assert impostazioni.carica(file).modello_gemini == "gemini-3.8-flash"
    assert "modello_gemini" not in json.loads(file.read_text(encoding="utf-8"))


def test_cambio_salvato_vuoto_torna_al_predefinito(tmp_path, ambiente):
    file = tmp_path / "impostazioni.json"
    file.write_text(json.dumps({"cambio_usd_eur": None, "piano": "premium"}), encoding="utf-8")
    imp = impostazioni.carica(file)
    assert imp.cambio_usd_eur == 0.92 and imp.cambio_da_aggiornare and imp.piano == "gratuito"


def test_elenco_dei_modelli_per_la_tendina():
    nomi = ["gemini-2.5-flash", "gemini-2.5-flash-image", "gemini-3.5-flash-lite", "gemini-3.8-flash",
            "gemini-3.1-flash-image", "gemini-omni-flash-preview", "gemini-3.7-flash", "text-embedding-004",
            "gemini-3.5-pro", "gemini-3.6-flash"]
    assert dati.modelli_per_scheda(nomi) == ["gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash",
                                             "gemini-3.5-pro", "gemini-3.5-flash-lite", "gemini-2.5-flash"]


def test_prezzo_accanto_alla_tendina():
    assert dati.descrivi_prezzo("gemini-3.8-flash").startswith("0,75 $ / 3,75 $ per milione di token")
    assert dati.descrivi_prezzo("gemini-2.5-flash") == "prezzo da verificare"
    assert "non in prezzi_modelli.toml" in dati.descrivi_prezzo("gemini-9-flash")
