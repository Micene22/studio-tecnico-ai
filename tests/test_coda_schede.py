"""Coda delle schede col piano gratuito: attese lunghe, quota giornaliera, 429, ripiego con qualità ridotta."""
from datetime import datetime
from zoneinfo import ZoneInfo

from gare.coda_schede import Piano, Tentativo, classifica, elabora, inizio_giorno_quota

ROMA = ZoneInfo("Europe/Rome")


class Mondo:
    """Modelli finti con risposte programmate, orologio finto, quota contata come farebbe chiamate_api."""

    def __init__(self, risposte: dict[str, list[str]], gia_usate: dict[str, int] | None = None):
        self.risposte = {m: list(v) for m, v in risposte.items()}
        self.usate = dict(gia_usate or {})
        self.chiamate: list[tuple[str, str, str]] = []
        self.dormito: list[int] = []
        self.orologio = 0.0
        self.aggiornamenti: list[tuple[str, dict]] = []

    def prova(self, elemento, modello, qualita):
        self.chiamate.append((elemento["id_fonte"], modello, qualita))
        self.usate[modello] = self.usate.get(modello, 0) + 1  # anche i 503 contano
        esito = self.risposte[modello].pop(0) if len(self.risposte[modello]) > 1 else self.risposte[modello][0]
        return Tentativo(esito, f"HTTP {esito}" if esito != "ok" else "", scheda_id=1 if esito == "ok" else None)

    def dormi(self, secondi):
        self.dormito.append(int(secondi))
        self.orologio += secondi

    def aggiorna(self, elemento, **campi):
        self.aggiornamenti.append((elemento["id_fonte"], campi))

    def esegui(self, elementi, piano=None):
        return elabora(elementi, self.prova, lambda m: self.usate.get(m, 0), piano or Piano(), self.aggiorna,
                       dormi=self.dormi, adesso=lambda: self.orologio)


UNA = [{"id": 1, "id_fonte": "795324-2026", "documenti_ids": [1]}]


def test_flash_al_primo_giro_qualita_piena_senza_attese():
    m = Mondo({"gemini-3.6-flash": ["ok"], "gemini-3.8-flash": ["ok"], "gemini-3.5-flash-lite": ["ok"]})
    r = m.esegui(UNA)
    assert r.piene == ["795324-2026"] and m.dormito == []
    assert m.chiamate == [("795324-2026", "gemini-3.6-flash", "piena")]
    assert ("795324-2026", {"stato": "fatta", "qualita": "piena", "scheda_id": 1}) in m.aggiornamenti


def test_503_attese_lunghe_poi_flash_risponde():
    m = Mondo({"gemini-3.6-flash": ["503", "503", "ok"], "gemini-3.8-flash": ["503", "503", "ok"],
               "gemini-3.5-flash-lite": ["ok"]})
    r = m.esegui(UNA)
    assert r.piene == ["795324-2026"] and r.ridotte == []
    assert m.dormito == [5 * 60, 10 * 60]  # 5 e 10 minuti tra i giri


def test_flash_sempre_in_503_entro_un_ora_poi_ripiego_qualita_ridotta():
    m = Mondo({"gemini-3.6-flash": ["503"], "gemini-3.8-flash": ["503"], "gemini-3.5-flash-lite": ["ok"]})
    r = m.esegui(UNA)
    assert m.dormito == [300, 600, 1200]           # 35 minuti in tutto, entro l'ora
    assert r.ridotte == ["795324-2026"]
    assert m.chiamate[-1] == ("795324-2026", "gemini-3.5-flash-lite", "ridotta")
    assert sum(1 for c in m.chiamate if c[1] == "gemini-3.6-flash") == 4   # una per giro


def test_mai_oltre_un_ora_di_attese():
    piano = Piano(attese_minuti=[30, 40], durata_massima_minuti=60)
    m = Mondo({"gemini-3.6-flash": ["503"], "gemini-3.8-flash": ["503"], "gemini-3.5-flash-lite": ["503"]})
    r = m.esegui(UNA, piano)
    assert m.dormito == [30 * 60]                   # 30 + 40 supererebbe l'ora
    assert r.restano == ["795324-2026"]


def test_429_ferma_il_modello_e_si_passa_al_successivo():
    m = Mondo({"gemini-3.6-flash": ["429"], "gemini-3.8-flash": ["503", "ok"], "gemini-3.5-flash-lite": ["ok"]})
    r = m.esegui(UNA)
    assert r.piene == ["795324-2026"]
    assert [c[1] for c in m.chiamate] == ["gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.8-flash"]


def test_tetto_prudente_di_15_richieste_al_giorno_per_modello():
    m = Mondo({"gemini-3.6-flash": ["ok"], "gemini-3.8-flash": ["ok"], "gemini-3.5-flash-lite": ["ok"]},
              gia_usate={"gemini-3.6-flash": 15})
    r = m.esegui(UNA)
    assert all(c[1] != "gemini-3.6-flash" for c in m.chiamate)
    assert r.piene == ["795324-2026"] and m.chiamate[0][1] == "gemini-3.8-flash"


def test_i_503_contano_nella_quota_e_fermano_al_tetto():
    m = Mondo({"gemini-3.6-flash": ["503"], "gemini-3.8-flash": ["503"], "gemini-3.5-flash-lite": ["ok"]},
              gia_usate={"gemini-3.6-flash": 13, "gemini-3.8-flash": 14})
    m.esegui(UNA)
    assert sum(1 for c in m.chiamate if c[1] == "gemini-3.6-flash") == 2   # 13 + 2 = 15
    assert sum(1 for c in m.chiamate if c[1] == "gemini-3.8-flash") == 1   # 14 + 1 = 15


def test_piu_schede_e_errore_inatteso_non_ferma_la_coda():
    elementi = [{"id": 1, "id_fonte": "a", "documenti_ids": [1]}, {"id": 2, "id_fonte": "b", "documenti_ids": [2]}]
    m = Mondo({"gemini-3.6-flash": ["ok"], "gemini-3.8-flash": ["ok"], "gemini-3.5-flash-lite": ["ok"]})
    originale = m.prova

    def prova(elemento, modello, qualita):
        if elemento["id_fonte"] == "a" and modello == "gemini-3.6-flash":
            raise ValueError("documento rovinato")
        return originale(elemento, modello, qualita)
    m.prova = prova
    r = m.esegui(elementi)
    assert sorted(r.piene) == ["a", "b"]


def test_classifica_gli_esiti_della_scheda():
    class E:
        def __init__(self, stato, messaggio=""):
            self.stato, self.messaggio = stato, messaggio
    assert classifica(E("completa")).esito == "ok" and classifica(E("gia_presente")).esito == "ok"
    assert classifica(E("da_fare", "Gemini x: modello sovraccarico (HTTP 503)")).esito == "503"
    assert classifica(E("da_fare", "limite di Google raggiunto (HTTP 429)")).esito == "429"
    assert classifica(E("da_fare", "Tetto di spesa raggiunto")).esito == "errore"


def test_giorno_della_quota_dalle_9_italiane():
    assert inizio_giorno_quota(datetime(2026, 12, 1, 10, 0, tzinfo=ROMA)).astimezone(ROMA).hour == 9
    prima = inizio_giorno_quota(datetime(2026, 12, 1, 8, 30, tzinfo=ROMA)).astimezone(ROMA)
    assert (prima.day, prima.hour) == (30, 9)   # alle 8:30 vale ancora il giorno iniziato ieri alle 9


# ---------------------------------------------------------------- regola della sonda (PM, 01/12/2026)

from datetime import date  # noqa: E402

TRE = [{"id": 1, "id_fonte": "795324-2026", "scadenza": date(2026, 12, 21), "caratteri": 120_000, "qualita": "ridotta"},
       {"id": 2, "id_fonte": "766723-2026", "scadenza": date(2026, 12, 4), "caratteri": 180_000, "qualita": None},
       {"id": 3, "id_fonte": "771601-2026", "scadenza": date(2026, 12, 10), "caratteri": 280_000, "qualita": "ridotta"}]


def tre():
    return [dict(e) for e in TRE]


def test_giro_a_vuoto_costa_due_richieste_invece_di_sei():
    m = Mondo({"gemini-3.6-flash": ["503"], "gemini-3.8-flash": ["503"], "gemini-3.5-flash-lite": ["ok"]})
    m.esegui(tre())
    flash = [c for c in m.chiamate if c[2] == "piena"]
    assert len(flash) == 8                           # 4 giri × 2 modelli × 1 sonda
    assert {c[0] for c in flash} == {"766723-2026"}  # la sonda è la gara che scade prima (04/12)


def test_sonda_riuscita_poi_le_altre_in_ordine_fino_al_primo_503():
    m = Mondo({"gemini-3.6-flash": ["ok", "503"], "gemini-3.8-flash": ["ok"], "gemini-3.5-flash-lite": ["ok"]})
    r = m.esegui(tre())
    assert [c[:2] for c in m.chiamate] == [("766723-2026", "gemini-3.6-flash"),   # sonda: scade il 4/12
                                           ("771601-2026", "gemini-3.6-flash"),   # 503: ci si ferma col 3.6
                                           ("771601-2026", "gemini-3.8-flash"),   # sonda del 3.8
                                           ("795324-2026", "gemini-3.8-flash")]
    assert sorted(r.piene) == ["766723-2026", "771601-2026", "795324-2026"] and m.dormito == []


def test_a_parita_di_scadenza_prima_la_scheda_piu_piccola():
    elementi = [{"id": 1, "id_fonte": "grande", "scadenza": date(2026, 12, 10), "caratteri": 300_000},
                {"id": 2, "id_fonte": "piccola", "scadenza": date(2026, 12, 10), "caratteri": 50_000}]
    m = Mondo({"gemini-3.6-flash": ["503"], "gemini-3.8-flash": ["503"], "gemini-3.5-flash-lite": ["503"]})
    m.esegui(elementi, Piano(attese_minuti=[]))
    assert m.chiamate[0][0] == "piccola"


def test_le_ridotte_restano_in_coda_per_il_flash_e_non_rifanno_il_lite():
    m = Mondo({"gemini-3.6-flash": ["503"], "gemini-3.8-flash": ["503"], "gemini-3.5-flash-lite": ["ok"]})
    r = m.esegui(tre(), Piano(attese_minuti=[]))
    lite = [c[0] for c in m.chiamate if c[1] == "gemini-3.5-flash-lite"]
    assert lite == ["766723-2026"]                       # solo chi non ha ancora nessuna scheda
    assert r.ridotte == ["766723-2026"]
    assert sorted(r.restano) == ["766723-2026", "771601-2026", "795324-2026"]   # tutte restano in coda per il Flash
    assert not any(campi.get("stato") == "fatta" for _, campi in m.aggiornamenti)
