"""Salvataggio: niente doppioni, rettifiche come nuove versioni, log delle esecuzioni, errori chiari.

Nessun database: la logica gira su un archivio in memoria con le stesse operazioni di ArchivioPostgres.
L'SQL vero si prova al collaudo con `python -m gare.cerca --giorni 7 --salva`.
"""
import contextlib
import sys
from datetime import date

import pytest

from gare import cerca, db
from gare.db import Conteggi, DatabaseNonDisponibile, impronta, registra_ricerca, salva_bandi
from gare.filtro import filtra
from gare.modelli import Bando, ProfiloStudio, ultime_versioni


class ArchivioMemoria:
    def __init__(self):
        self.bandi: dict[tuple[str, str], dict] = {}  # (fonte, id_fonte) -> riga
        self.esecuzioni: dict[int, dict] = {}
        self.esiti: list[tuple] = []

    def transazione(self):
        return contextlib.nullcontext()

    def procedura_nota(self, bando):
        return any(r["procedura"] == bando.chiave_procedura and k[1] != bando.id_fonte
                   for k, r in self.bandi.items())

    def scrivi_bando(self, bando, impronta):
        chiave = (bando.fonte, bando.id_fonte)
        riga = self.bandi.get(chiave)
        if riga is None:
            self.bandi[chiave] = {"id": len(self.bandi) + 1, "procedura": bando.chiave_procedura,
                                  "impronta": impronta, "bando": bando}
            return self.bandi[chiave]["id"], "inserito"
        if riga["impronta"] == impronta:
            return riga["id"], "invariato"
        riga.update(impronta=impronta, bando=bando)
        return riga["id"], "aggiornato"

    def apri_esecuzione(self, fonte, parametri):
        id_es = len(self.esecuzioni) + 1
        self.esecuzioni[id_es] = {"fonte": fonte, "parametri": parametri}
        return id_es

    def chiudi_esecuzione(self, id_esecuzione, trovati=None, conteggi=None, errore=None):
        self.esecuzioni[id_esecuzione].update(trovati=trovati, conteggi=conteggi, errore=errore, finita=True)

    def salva_esiti(self, id_esecuzione, esiti, ids):
        self.esiti += [(id_esecuzione, ids[e.bando.id_fonte], e.passa) for e in esiti]


def bando(id_fonte, procedura="", **campi) -> Bando:
    base = dict(fonte="TED", id_fonte=id_fonte, titolo=f"Bando {id_fonte}", id_procedura=procedura,
                cpv=["71320000"], scadenza=date(2027, 1, 31), data_pubblicazione=date(2026, 11, 20))
    return Bando(**(base | campi))


# ---------------------------------------------------------------- doppioni e versioni

def test_seconda_esecuzione_uguale_non_crea_nuovi_bandi():
    archivio = ArchivioMemoria()
    bandi = [bando("1-2026", "p1"), bando("2-2026", "p2"), bando("3-2026")]
    primo, _ = salva_bandi(archivio, bandi)
    secondo, _ = salva_bandi(archivio, bandi)
    assert primo == Conteggi(nuovi=3)
    assert secondo == Conteggi(invariati=3)
    assert len(archivio.bandi) == 3


def test_stesso_avviso_con_dati_cambiati_si_aggiorna():
    archivio = ArchivioMemoria()
    salva_bandi(archivio, [bando("1-2026", "p1")])
    conteggi, _ = salva_bandi(archivio, [bando("1-2026", "p1", titolo="Titolo corretto")])
    assert conteggi == Conteggi(aggiornati=1)
    assert archivio.bandi[("TED", "1-2026")]["bando"].titolo == "Titolo corretto"


def test_rettifica_successiva_si_aggiunge_e_lo_storico_resta():
    archivio = ArchivioMemoria()
    salva_bandi(archivio, [bando("1-2026", "p1")])
    rettifica = bando("9-2026", "p1", rettifica_di="1-2026", scadenza=date(2027, 2, 28),
                      data_pubblicazione=date(2026, 11, 25))
    conteggi, _ = salva_bandi(archivio, [rettifica])
    assert conteggi == Conteggi(rettifiche=1)
    assert set(archivio.bandi) == {("TED", "1-2026"), ("TED", "9-2026")}  # nessuna cancellazione


def test_originale_e_rettifica_insieme_contano_una_procedura_nuova_in_qualsiasi_ordine():
    originale = bando("1-2026", "p1", data_pubblicazione=date(2026, 11, 10))
    rettifica = bando("9-2026", "p1", rettifica_di="1-2026", data_pubblicazione=date(2026, 11, 25))
    conteggi, _ = salva_bandi(ArchivioMemoria(), [rettifica, originale])
    assert conteggi == Conteggi(nuovi=1, rettifiche=1)


def test_l_impronta_cambia_se_cambia_la_scadenza():
    assert impronta(bando("1-2026")) == impronta(bando("1-2026"))
    assert impronta(bando("1-2026")) != impronta(bando("1-2026", scadenza=date(2027, 3, 1)))


# ---------------------------------------------------------------- esecuzioni

PROFILO = ProfiloStudio(nome="Test", cpv=["713"])


def correnti(bandi):
    return filtra(ultime_versioni(bandi), PROFILO, date(2026, 11, 26))


def test_esecuzione_registrata_con_conteggi_ed_esiti_dell_ultima_versione():
    archivio = ArchivioMemoria()
    bandi = [bando("1-2026", "p1", data_pubblicazione=date(2026, 11, 10)),
             bando("9-2026", "p1", rettifica_di="1-2026"), bando("2-2026", "p2")]
    ricerca = registra_ricerca(archivio, lambda: bandi, correnti, "TED", {"giorni": 7})
    esiti, conteggi = ricerca.esiti, ricerca.conteggi
    es = archivio.esecuzioni[1]
    assert es["trovati"] == 3 and es["errore"] is None and es["finita"]
    assert conteggi == Conteggi(nuovi=2, rettifiche=1)
    assert sorted(e.bando.id_fonte for e in esiti) == ["2-2026", "9-2026"]
    assert len(archivio.esiti) == 2  # un esito per procedura, sulla versione corrente
    assert ricerca.id_esecuzione == 1 and set(ricerca.ids) == {"1-2026", "9-2026", "2-2026"}

    conteggi = registra_ricerca(archivio, lambda: bandi, correnti, "TED", {"giorni": 7}).conteggi
    assert conteggi.nuovi == 0 and archivio.esecuzioni[2]["conteggi"].nuovi == 0


def test_errore_della_fonte_resta_nel_log_e_viene_rilanciato():
    archivio = ArchivioMemoria()

    def scarica():
        raise RuntimeError("TED: troppe richieste (429)")

    with pytest.raises(RuntimeError):
        registra_ricerca(archivio, scarica, correnti, "TED", {})
    assert "429" in archivio.esecuzioni[1]["errore"]
    assert archivio.bandi == {}


# ---------------------------------------------------------------- connessione

def test_password_vuota_messaggio_chiaro(monkeypatch):
    monkeypatch.setenv("DB_PASSWORD", "")
    with pytest.raises(DatabaseNonDisponibile, match="DB_PASSWORD è vuota"):
        db.connetti(url="postgresql://utente@host:5432/postgres")


def test_url_mancante_messaggio_chiaro():
    with pytest.raises(DatabaseNonDisponibile, match="DATABASE_URL mancante"):
        db.connetti(url="", password="x")


def test_database_che_non_risponde_messaggio_chiaro(monkeypatch):
    import psycopg

    def rifiuta(*a, **k):
        raise psycopg.OperationalError("connection timeout expired")

    monkeypatch.setattr(psycopg, "connect", rifiuta)
    with pytest.raises(DatabaseNonDisponibile, match="non risponde.*connection timeout expired"):
        db.connetti(url="postgresql://utente@host:5432/postgres", password="segreta")


def test_cerca_salva_senza_password_esce_con_messaggio_e_senza_traceback(monkeypatch, capsys):
    monkeypatch.setenv("DB_PASSWORD", "")
    monkeypatch.setattr(sys, "argv", ["cerca", "--salva", "--profilo", "profilo_studio.example.toml"])
    monkeypatch.chdir(db.CARTELLA_PROGETTO)
    monkeypatch.setattr(cerca.ted, "cerca", lambda *a, **k: pytest.fail("TED non va chiamato senza database"))
    with pytest.raises(SystemExit) as uscita:
        cerca.main()
    assert uscita.value.code == 2
    assert "ERRORE database: DB_PASSWORD è vuota" in capsys.readouterr().err


# ---------------------------------------------------------------- migrazioni

class ConnMigrazioni:
    """Finta connessione: registra l'SQL eseguito, conosce solo schema_migrazioni."""

    def __init__(self, gia_fatte):
        self.gia_fatte = list(gia_fatte)
        self.eseguito: list[str] = []

    def transaction(self):
        return contextlib.nullcontext()

    def execute(self, sql, parametri=None):
        self.eseguito.append(sql)
        if sql.startswith("INSERT INTO schema_migrazioni"):
            self.gia_fatte.append(parametri[0])
        righe = [(n,) for n in self.gia_fatte] if sql.startswith("SELECT nome") else []
        return type("Risultato", (), {"fetchall": lambda self: righe})()


def test_migrazioni_in_ordine_e_una_volta_sola(tmp_path):
    for nome in ["002_secondo.sql", "001_primo.sql", "appunti.sql"]:
        (tmp_path / nome).write_text(f"-- {nome}", encoding="utf-8")
    assert [p.name for p in db.file_migrazioni(tmp_path)] == ["001_primo.sql", "002_secondo.sql"]

    conn = ConnMigrazioni(gia_fatte=["001_primo.sql"])
    assert db.applica_migrazioni(conn, tmp_path) == ["002_secondo.sql"]
    assert db.applica_migrazioni(conn, tmp_path) == []
    assert "-- 001_primo.sql" not in conn.eseguito


def test_la_migrazione_del_repository_crea_le_tabelle_richieste():
    [prima, *_] = db.file_migrazioni()
    sql = prima.read_text(encoding="utf-8")
    for tabella in ["esecuzioni", "bandi", "esiti_filtro"]:
        assert f"CREATE TABLE {tabella}" in sql
    assert "UNIQUE (fonte, id_fonte)" in sql
