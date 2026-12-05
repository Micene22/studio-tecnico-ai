"""Valutazione rapida: LLM simulato con httpx.MockTransport, nessuna chiamata di rete."""
import json
from pathlib import Path

import httpx
import pytest

from gare.collaudo_triage import Giudizio, confronta, leggi_giudizi, stampa_tabella
from gare.fonti.ted import converti
from gare.modelli import Bando
from gare.triage import (
    MAX_TOKEN_USCITA, VERSIONE_PROMPT, Configurazione, Valutatore, carica_prompt,
    valuta_e_salva,
)
from gare.triage import testo_bando as costruisci_testo  # alias: pytest raccoglierebbe i nomi "test..."

SORVEGLIANZA = converti(json.loads(
    (Path(__file__).parent / "dati" / "ted_805671.json").read_text(encoding="utf-8"))["notices"][0])


def config(profilo="standard", modello="qwen/qwen3-4b-2507") -> Configurazione:
    return Configurazione(url="http://lmstudio.finto/v1", modello=modello, profilo_hardware=profilo)


def risposta_llm(contenuto: str, finish="stop", token=38) -> httpx.Response:
    return httpx.Response(200, json={
        "choices": [{"message": {"content": contenuto}, "finish_reason": finish}],
        "usage": {"completion_tokens": token},
    })


NON_PERTINENTE = json.dumps({"pertinente": False, "motivo": "Sorveglianza sanitaria, servizio medico",
                             "confidenza": "alta"})


class LLMFinto:
    """Restituisce in ordine le risposte date e registra le richieste ricevute."""

    def __init__(self, *risposte):
        self.risposte = list(risposte)
        self.richieste: list[dict] = []

    def __call__(self, richiesta: httpx.Request) -> httpx.Response:
        self.richieste.append(json.loads(richiesta.content))
        risposta = self.risposte.pop(0) if len(self.risposte) > 1 else self.risposte[0]
        if isinstance(risposta, Exception):
            raise risposta
        return risposta

    def valutatore(self, **kw) -> Valutatore:
        return Valutatore(config(**kw), client=httpx.Client(transport=httpx.MockTransport(self)))


# ---------------------------------------------------------------- prompt e richiesta

def test_il_prompt_sta_in_un_file_versionato():
    testo = carica_prompt(VERSIONE_PROMPT)
    assert "sorveglianza sanitaria" in testo.lower() and "25 parole" in testo


def test_testo_del_bando_senza_descrizione_ripetuta():
    testo = costruisci_testo(SORVEGLIANZA)
    assert testo.startswith("TITOLO: PROCEDURA APERTA") and "SORVEGLIANZA SANITARIA" in testo
    assert "DESCRIZIONE" not in testo  # su questo avviso la descrizione ripete il titolo
    assert "CPV: 71317200" in testo
    lungo = Bando(fonte="TED", id_fonte="1", titolo="t", descrizione="x" * 5000)
    assert len(costruisci_testo(lungo)) < 2200


def test_richiesta_json_schema_strict_temperatura_zero_e_tetto_di_token():
    llm = LLMFinto(risposta_llm(NON_PERTINENTE))
    llm.valutatore().valuta(SORVEGLIANZA)
    [corpo] = llm.richieste
    assert corpo["model"] == "qwen/qwen3-4b-2507" and corpo["temperature"] == 0
    assert corpo["max_tokens"] == MAX_TOKEN_USCITA
    assert corpo["response_format"]["type"] == "json_schema"
    assert corpo["response_format"]["json_schema"]["strict"] is True
    assert corpo["messages"][0]["content"] == carica_prompt()


# ---------------------------------------------------------------- esiti

def test_risposta_valida_registra_modello_prompt_tempo_e_token():
    esito = LLMFinto(risposta_llm(NON_PERTINENTE)).valutatore().valuta(SORVEGLIANZA)
    assert esito.stato == "valutato" and esito.valutazione.pertinente is False
    assert esito.valutazione.confidenza == "alta"
    assert esito.modello == "qwen/qwen3-4b-2507" and esito.versione_prompt == VERSIONE_PROMPT
    assert esito.tentativi == 1 and esito.token_uscita == 38 and esito.secondi >= 0


def test_risposta_non_valida_un_nuovo_tentativo_poi_ok():
    llm = LLMFinto(risposta_llm('{"pertinente": "forse"}'), risposta_llm(NON_PERTINENTE))
    esito = llm.valutatore().valuta(SORVEGLIANZA)
    assert esito.stato == "valutato" and esito.tentativi == 2 and len(llm.richieste) == 2


@pytest.mark.parametrize("cattiva", [
    risposta_llm("non è json"),
    risposta_llm(json.dumps({"pertinente": True, "motivo": "ok ok", "confidenza": "altissima"})),
    risposta_llm('{"pertinente": false, "motivo": "Sorveglianza', finish="length", token=160),
    httpx.Response(500, text="errore interno"),
])
def test_due_risposte_non_valide_restano_da_valutare_senza_crash(cattiva):
    llm = LLMFinto(cattiva)
    esito = llm.valutatore().valuta(SORVEGLIANZA)
    assert esito.stato == "da_valutare" and esito.valutazione is None
    assert "2 tentativi" in esito.errore and len(llm.richieste) == 2


def test_lm_studio_spento_tutti_da_valutare_senza_insistere_e_senza_api():
    llm = LLMFinto(httpx.ConnectError("connessione rifiutata"))
    bandi = [SORVEGLIANZA.model_copy(update={"id_fonte": f"{i}-2026"}) for i in range(10)]
    esiti = llm.valutatore().valuta_tutti(bandi)
    assert all(e.stato == "da_valutare" and "LM Studio non risponde" in e.errore for e in esiti)
    assert len(llm.richieste) <= 4  # al massimo le richieste già partite in parallelo


def test_profilo_senza_modello_locale_resta_da_valutare():
    llm = LLMFinto(risposta_llm(NON_PERTINENTE))
    esito = llm.valutatore(profilo="solo_api").valuta(SORVEGLIANZA)
    assert esito.stato == "da_valutare" and "API" in esito.errore and llm.richieste == []


def test_modello_non_configurato():
    esito = LLMFinto(risposta_llm(NON_PERTINENTE)).valutatore(modello="").valuta(SORVEGLIANZA)
    assert esito.stato == "da_valutare" and "modello locale non impostato" in esito.errore


# ---------------------------------------------------------------- niente doppie valutazioni

class ArchivioValutazioni:
    def __init__(self):
        self.salvate: list[tuple] = []

    def valutazione_esistente(self, bando_id, modello, versione_prompt):
        for _, b, esito in self.salvate:
            if (b, esito.modello, esito.versione_prompt, esito.stato) == (bando_id, modello, versione_prompt, "valutato"):
                return esito
        return None

    def salva_valutazione(self, id_esecuzione, bando_id, esito):
        self.salvate.append((id_esecuzione, bando_id, esito))


def test_bando_gia_valutato_con_stesso_modello_e_prompt_non_si_rivaluta():
    archivio, llm = ArchivioValutazioni(), LLMFinto(risposta_llm(NON_PERTINENTE))
    bandi = [(SORVEGLIANZA, 1), (SORVEGLIANZA.model_copy(update={"id_fonte": "2-2026"}), 2)]

    primo = valuta_e_salva(archivio, llm.valutatore(), bandi, id_esecuzione=1)
    assert (primo.nuove, primo.gia_fatte) == (2, 0) and len(llm.richieste) == 2

    secondo = valuta_e_salva(archivio, llm.valutatore(), bandi, id_esecuzione=2)
    assert (secondo.nuove, secondo.gia_fatte) == (0, 2) and len(llm.richieste) == 2  # nessuna chiamata nuova

    altro_modello = valuta_e_salva(archivio, llm.valutatore(modello="altro"), bandi, id_esecuzione=3)
    assert altro_modello.nuove == 2


def test_i_da_valutare_si_riprovano_alla_volta_successiva():
    archivio = ArchivioValutazioni()
    valuta_e_salva(archivio, LLMFinto(httpx.ConnectError("spento")).valutatore(), [(SORVEGLIANZA, 1)], 1)
    assert archivio.salvate[0][2].stato == "da_valutare"
    poi = valuta_e_salva(archivio, LLMFinto(risposta_llm(NON_PERTINENTE)).valutatore(), [(SORVEGLIANZA, 1)], 2)
    assert poi.nuove == 1


def test_migrazione_002_separata_dalla_001():
    from gare.db import file_migrazioni
    nomi = [p.name for p in file_migrazioni()]
    assert nomi[:2] == ["001_tabelle_iniziali.sql", "002_valutazioni_triage.sql"]
    sql = file_migrazioni()[1].read_text(encoding="utf-8")
    for colonna in ["modello", "versione_prompt", "secondi"]:
        assert colonna in sql
    assert "valutazioni_triage" not in file_migrazioni()[0].read_text(encoding="utf-8")


# ---------------------------------------------------------------- collaudo

def test_collaudo_legge_il_csv_e_conta_accordi_e_disaccordi(tmp_path, capsys):
    csv = tmp_path / "giudizi.csv"
    csv.write_text("id_fonte;giudizio;note\n805671-2026;no;sorveglianza\n1-2026;sì;\n9-2026;si;manca su TED\n",
                   encoding="utf-8")
    giudizi = leggi_giudizi(csv)
    assert giudizi[0] == Giudizio("805671-2026", False, "sorveglianza") and giudizi[1].pertinente

    altro = SORVEGLIANZA.model_copy(update={"id_fonte": "1-2026"})
    righe = confronta(giudizi, [SORVEGLIANZA, altro], LLMFinto(risposta_llm(NON_PERTINENTE)).valutatore())
    assert [r.accordo for r in righe] == [True, False, False]  # 1-2026: disaccordo; 9-2026: non trovato

    assert stampa_tabella(righe, obiettivo=18) == 1
    uscita = capsys.readouterr().out
    assert "Accordo: 1/3" in uscita and "NON superato" in uscita and "bando non trovato" in uscita


def test_collaudo_giudizio_non_valido(tmp_path):
    csv = tmp_path / "giudizi.csv"
    csv.write_text("id_fonte;giudizio\n1-2026;forse\n", encoding="utf-8")
    with pytest.raises(ValueError, match="riga 2"):
        leggi_giudizi(csv)
