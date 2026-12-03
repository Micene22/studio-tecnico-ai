"""Compito 4: decisione della persona, storico, scadenziario con urgenza, avviso di proroga. Senza database."""
from datetime import date, datetime

import pytest

from gare import cruscotto_dati as dati
from gare import decisioni as dec
from gare import scadenziario as sc

OGGI = date(2026, 11, 30)


def gara(id_fonte, scadenza=date(2026, 12, 20), id_bando=1, procedura=None):
    return dati.Gara(id=id_bando, id_fonte=id_fonte, titolo=f"Gara {id_fonte}", stazione_appaltante="Comune",
                     regioni=["Lazio"], importi_lotti=[100_000.0], scadenza=scadenza, url_avviso="", url_documenti=[],
                     rettifica_di="", id_procedura=procedura or f"p-{id_fonte}", regioni_stazione=[],
                     citta_stazione="", passa=True)


def decisione(procedura, scelta, motivo=None, scadenza=None, nota=""):
    return dec.Decisione("TED", procedura, 1, scelta, motivo, nota, "Titolare", scadenza)


# ---------------------------------------------------------------- decisioni

def test_scarto_richiede_un_motivo_strutturato():
    with pytest.raises(dec.DecisioneNonValida, match="motivo"):
        dec.valida(decisione("p", "scarto"))
    with pytest.raises(dec.DecisioneNonValida, match="nota"):
        dec.valida(decisione("p", "scarto", "altro"))
    assert dec.valida(decisione("p", "scarto", "altro", nota="  troppo lontana  ")).nota == "troppo lontana"
    assert dec.valida(decisione("p", "scarto", "requisiti")).etichetta == "Scarto (requisiti)"


def test_motivo_solo_per_lo_scarto_e_decisioni_note():
    with pytest.raises(dec.DecisioneNonValida):
        dec.valida(decisione("p", "partecipo", "importo"))
    with pytest.raises(dec.DecisioneNonValida):
        dec.valida(decisione("p", "forse"))
    assert dec.valida(decisione("p", "da_approfondire")).etichetta == "Da approfondire"


class ConnFinta:
    """Tabella decisioni in memoria: registra() e storico()/correnti() con le stesse regole dell'SQL."""

    def __init__(self):
        self.righe = []

    def execute(self, sql, parametri=None):
        if sql.startswith("SELECT to_regclass"):
            return Risultato([("decisioni",)])
        if sql.startswith("INSERT INTO decisioni"):
            n = len(self.righe) + 1
            self.righe.append((n, *parametri[:8], datetime(2026, 11, 30, 10, n)))
            return Risultato([(n,)])
        if "DISTINCT ON" in sql:
            ultime = {}
            for r in sorted(self.righe, key=lambda r: (r[9], r[0])):
                ultime[(r[1], r[2])] = r
            return Risultato(list(ultime.values()))
        fonte, procedura = parametri
        return Risultato(sorted([r for r in self.righe if (r[1], r[2]) == (fonte, procedura)],
                                key=lambda r: (r[9], r[0]), reverse=True))


class Risultato:
    def __init__(self, righe):
        self.righe = righe

    def fetchone(self):
        return self.righe[0] if self.righe else None

    def fetchall(self):
        return self.righe


def test_cambiare_decisione_tiene_lo_storico():
    conn = ConnFinta()
    dec.registra(conn, decisione("p1", "da_approfondire"))
    dec.registra(conn, decisione("p1", "partecipo", nota="requisiti ok"))
    dec.registra(conn, decisione("p2", "scarto", "fuori_zona"))
    storia = dec.storico(conn, "TED", "p1")
    assert [d.decisione for d in storia] == ["partecipo", "da_approfondire"]  # dalla più recente
    correnti = dec.correnti(conn)
    assert correnti["p1"].decisione == "partecipo" and correnti["p2"].motivo_scarto == "fuori_zona"
    assert len(conn.righe) == 3  # nessuna cancellazione


# ---------------------------------------------------------------- scadenziario

SCHEDA = {"scadenze": {"offerta": {"valore": "2026-12-21 12:00"}, "chiarimenti": {"valore": None},
                       "sopralluogo_entro": {"valore": "2026-12-01"}}}
CALCOLI = {"chiarimenti_calcolata": "2026-12-11"}


def test_scadenze_dalla_scheda_con_i_termini_calcolati_e_dalla_ted():
    gare = [gara("795324-2026", date(2026, 12, 21)), gara("766723-2026", date(2026, 12, 4)), gara("scartata")]
    decisioni = {"p-795324-2026": decisione("p-795324-2026", "partecipo"),
                 "p-766723-2026": decisione("p-766723-2026", "da_approfondire"),
                 "p-scartata": decisione("p-scartata", "scarto", "importo")}
    schede = {"p-795324-2026": {"bando_id": 1, "scheda": SCHEDA, "calcoli": CALCOLI}}
    elenco = sc.costruisci(gare, decisioni, schede)
    righe = [(s.id_fonte, s.tipo, s.data, s.origine) for s in elenco]
    assert righe == [
        ("795324-2026", "sopralluogo", date(2026, 12, 1), "scheda"),
        ("766723-2026", "offerta", date(2026, 12, 4), "TED"),           # niente scheda: scadenza TED
        ("795324-2026", "chiarimenti", date(2026, 12, 11), "scheda (calcolata)"),
        ("795324-2026", "offerta", date(2026, 12, 21), "scheda"),
    ]
    assert elenco[-1].ora == "12:00"
    assert all(s.id_fonte != "scartata" for s in elenco)  # gli scarti non entrano


def test_urgenza_e_scadenze_passate():
    def s(giorno):
        return sc.Scadenza("x", "p", "t", "offerta", giorno, None, "TED", "partecipo")
    assert s(date(2026, 12, 2)).urgenza(OGGI) == "rossa"      # 2 giorni
    assert s(date(2026, 12, 3)).urgenza(OGGI) == "ambra"      # 3 giorni
    assert s(date(2026, 12, 6)).urgenza(OGGI) == "ambra"      # 6 giorni
    assert s(date(2026, 12, 7)).urgenza(OGGI) == "normale"    # 7 giorni
    assert s(date(2026, 11, 29)).urgenza(OGGI) == "passata"
    elenco = [s(date(2026, 11, 29)), s(date(2026, 12, 7))]
    assert len(sc.visibili(elenco, OGGI)) == 1 and len(sc.visibili(elenco, OGGI, anche_passate=True)) == 2
    assert sc.prossima(elenco, OGGI).data == date(2026, 12, 7)


def test_rettifica_dopo_la_scheda_vince_la_data_ted():
    g = gara("800344-2026", date(2026, 12, 14), id_bando=2)  # versione nuova (rettifica)
    schede = {g.id_procedura: {"bando_id": 1, "scheda": {"scadenze": {"offerta": {"valore": "2026-12-07"}}},
                               "calcoli": {}}}
    [offerta] = sc.costruisci([g], {g.id_procedura: decisione(g.id_procedura, "partecipo")}, schede)
    assert offerta.data == date(2026, 12, 14) and "rettifica" in offerta.origine


def test_rettifica_simulata_fa_comparire_l_avviso_di_proroga():
    """Decisione presa quando la scadenza era il 7/12; poi la rettifica la porta al 14/12."""
    g = gara("800344-2026", date(2026, 12, 14), procedura="p")
    decisioni = {"p": decisione("p", "partecipo", scadenza=date(2026, 12, 7))}
    [proroga] = sc.proroghe([g], decisioni)
    assert proroga.testo == "Scadenza prorogata dal 07/12/2026 al 14/12/2026"
    # nessun avviso se la scadenza non è cambiata o se la gara non è in Partecipo
    assert sc.proroghe([gara("x", date(2026, 12, 7), procedura="p")], decisioni) == []
    assert sc.proroghe([g], {"p": decisione("p", "da_approfondire", scadenza=date(2026, 12, 7))}) == []


# ---------------------------------------------------------------- avviso della scheda nel dettaglio

def test_avviso_requisiti_solo_per_un_lotto_in_evidenza():
    scheda = {"calcoli": {"da_verificare": ["Requisiti indicati solo per il lotto 1 su 3 lotti: verificare gli altri",
                                            "Somma dei sub-criteri = 85"]}}
    evidenza, altri = dati.avvisi_scheda(scheda)
    assert evidenza == ["Requisiti indicati solo per il lotto 1 su 3 lotti: verificare gli altri"]
    assert altri == ["Somma dei sub-criteri = 85"]
    assert dati.avvisi_scheda(None) == ([], [])


def test_chi_registra_dal_env_altrimenti_titolare(monkeypatch):
    monkeypatch.setenv("NOME_UTENTE", "")
    assert dec.nome_utente() == "Titolare"
    assert dec.valida(dec.Decisione("TED", "p", 1, "partecipo")).chi == "Titolare"
    monkeypatch.setenv("NOME_UTENTE", "  Ing. Rossi ")
    assert dec.valida(dec.Decisione("TED", "p", 1, "partecipo")).chi == "Ing. Rossi"
    assert dec.valida(dec.Decisione("TED", "p", 1, "partecipo", chi="Demo")).chi == "Demo"


def test_migrazione_009_cambia_solo_il_predefinito():
    from pathlib import Path
    sql = (Path(__file__).parent.parent / "migrazioni" / "009_chi_predefinito.sql").read_text(encoding="utf-8")
    assert "SET DEFAULT 'Titolare'" in sql and "UPDATE" not in sql.upper()
