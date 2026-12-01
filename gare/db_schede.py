"""Archivio Postgres per documenti, schede del disciplinare e chiamate alle API (migrazione 003)."""
import json
from dataclasses import asdict

from gare.calcoli import Calcoli
from gare.costi import Tetti
from gare.documenti import VERIFICATE, Documento
from gare.scheda_gara import SchedaGara


def _json(valore) -> str:
    return json.dumps(valore, ensure_ascii=False, default=str)


class ArchivioSchede:
    def __init__(self, conn):
        self.conn = conn

    def transazione(self):
        return self.conn.transaction()

    def bando_corrente(self, id_fonte: str) -> tuple[int, str] | None:
        """(id, id_fonte) dell'ultima versione della procedura a cui appartiene id_fonte."""
        riga = self.conn.execute(
            "SELECT c.id, c.id_fonte FROM bandi b JOIN bandi_correnti c"
            " ON c.fonte = b.fonte AND c.id_procedura = b.id_procedura WHERE b.id_fonte = %s", (id_fonte,),
        ).fetchone()
        return (riga[0], riga[1]) if riga else None

    def titolo_bando(self, bando_id: int) -> str:
        riga = self.conn.execute("SELECT titolo FROM bandi WHERE id = %s", (bando_id,)).fetchone()
        return riga[0] if riga else ""

    def salva_documento(self, bando_id: int, doc: Documento) -> int:
        return self.conn.execute(
            "INSERT INTO documenti (bando_id, nome_file, hash, pagine, caratteri, testo_pagine, riservato)"
            " VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s)"
            " ON CONFLICT (bando_id, hash) DO UPDATE SET nome_file = EXCLUDED.nome_file,"
            " riservato = documenti.riservato OR EXCLUDED.riservato RETURNING id",
            (bando_id, doc.nome, doc.hash, len(doc.pagine), doc.caratteri, _json(doc.pagine), doc.riservato),
        ).fetchone()[0]

    def scheda_esistente(self, bando_id: int, chiave: str, modello: str, versione_prompt: str) -> dict | None:
        from gare.scheda import Verifica

        riga = self.conn.execute(
            "SELECT scheda, calcoli, verifiche FROM schede_gara WHERE bando_id = %s AND chiave_documenti = %s"
            " AND modello = %s AND versione_prompt = %s AND stato = 'completa'",
            (bando_id, chiave, modello, versione_prompt),
        ).fetchone()
        if riga is None:
            return None
        return {"scheda": SchedaGara.model_validate(riga[0]), "calcoli": Calcoli.model_validate(riga[1]),
                "verifiche": [Verifica(**v) for v in riga[2]]}

    def ultima_scheda(self, bando_id: int, chiave: str, versione_prompt: str | None = None) -> dict | None:
        """L'ultima scheda completa per questi documenti, con il costo della sua chiamata (per --riverifica)."""
        r = self.conn.execute(
            "SELECT s.id, s.modello, s.scheda, c.token_ingresso, c.token_uscita, c.token_ragionamento, c.costo_usd,"
            " c.costo_eur, c.secondi FROM schede_gara s LEFT JOIN chiamate_api c ON c.id = s.chiamata_id"
            " WHERE s.bando_id = %s AND s.chiave_documenti = %s AND s.stato = 'completa'"
            " AND (%s::text IS NULL OR s.versione_prompt = %s) ORDER BY s.id DESC LIMIT 1",
            (bando_id, chiave, versione_prompt, versione_prompt)).fetchone()
        if r is None:
            return None
        return {"id": r[0], "modello": r[1], "scheda": SchedaGara.model_validate(r[2]),
                "costo": [r[3] or 0, r[4] or 0, r[5] or 0, float(r[6] or 0), float(r[7] or 0), float(r[8] or 0)]}

    def aggiorna_verifiche(self, scheda_id: int, calcoli: Calcoli, verifiche) -> None:
        self.conn.execute(
            "UPDATE schede_gara SET calcoli = %s::jsonb, verifiche = %s::jsonb, citazioni_non_verificate = %s"
            " WHERE id = %s",
            (calcoli.model_dump_json(), _json([asdict(v) for v in verifiche]),
             sum(v.stato not in VERIFICATE for v in verifiche), scheda_id))

    def sostituisci_schede(self, bando_id: int, chiave: str, modello: str, versione_prompt: str) -> None:
        """Con --forza la scheda precedente resta nello storico come 'sostituita'."""
        self.conn.execute(
            "UPDATE schede_gara SET stato = 'sostituita' WHERE bando_id = %s AND chiave_documenti = %s"
            " AND modello = %s AND versione_prompt = %s AND stato = 'completa'",
            (bando_id, chiave, modello, versione_prompt),
        )

    def spese_periodi(self, inizi: dict) -> dict[str, float]:
        """Costo equivalente in EUR per periodo (giorno, settimana, mese), dagli inizi in ora italiana."""
        return {periodo: float(self.conn.execute(
            "SELECT COALESCE(SUM(costo_eur), 0) FROM chiamate_api WHERE creato >= %s", (inizio,)).fetchone()[0])
            for periodo, inizio in inizi.items()}

    def uso_modello(self, modello: str, inizio_giorno, ora) -> dict:
        """Per i limiti del piano gratuito: richieste di oggi, richieste e token nell'ultimo minuto, ultimo 429."""
        r = self.conn.execute(
            "SELECT COUNT(*) FILTER (WHERE creato >= %s),"
            " COUNT(*) FILTER (WHERE creato >= %s - interval '1 minute'),"
            " COALESCE(SUM(token_ingresso) FILTER (WHERE creato >= %s - interval '1 minute'), 0),"
            " MAX(creato) FILTER (WHERE errore LIKE '%%HTTP 429%%')"
            " FROM chiamate_api WHERE modello = %s", (inizio_giorno, ora, ora, modello)).fetchone()
        return {"richieste_oggi": r[0], "richieste_minuto": r[1], "token_minuto": int(r[2]), "ultimo_429": r[3]}

    def uso_dal(self, inizio) -> dict:
        """Chiamate e token da un istante (per l'uso del giorno e i limiti del piano gratuito)."""
        r = self.conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(token_ingresso), 0), COALESCE(SUM(token_uscita + token_ragionamento), 0),"
            " COALESCE(SUM(costo_eur) FILTER (WHERE piano = 'pagamento'), 0)"
            " FROM chiamate_api WHERE creato >= %s", (inizio,)).fetchone()
        return {"chiamate": r[0], "token_ingresso": int(r[1]), "token_uscita": int(r[2]), "costo_reale_eur": float(r[3])}

    def registra_chiamata(self, compito: str, modello: str, versione_prompt: str, bando_id: int | None,
                          token_ingresso: int, token_uscita: int, token_ragionamento: int, costo_usd: float,
                          tetti: Tetti, secondi: float, esito: str, errore: str | None) -> int:
        return self.conn.execute(
            "INSERT INTO chiamate_api (compito, modello, versione_prompt, bando_id, token_ingresso, token_uscita,"
            " token_ragionamento, costo_usd, costo_eur, cambio_usd_eur, secondi, esito, errore, piano)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (compito, modello, versione_prompt, bando_id, token_ingresso, token_uscita, token_ragionamento,
             costo_usd, tetti.in_eur(costo_usd), tetti.cambio_usd_eur, secondi, esito, errore, tetti.piano),
        ).fetchone()[0]

    def salva_scheda(self, bando_id: int, chiave: str, modello: str, versione_prompt: str, stato: str, *,
                     scheda: SchedaGara | None = None, calcoli: Calcoli | None = None, verifiche=None,
                     chiamata_id: int | None = None, errore: str | None = None) -> int:
        non_verificate = sum(v.stato not in VERIFICATE for v in verifiche) if verifiche is not None else None
        return self.conn.execute(
            "INSERT INTO schede_gara (bando_id, chiave_documenti, modello, versione_prompt, stato, scheda, calcoli,"
            " verifiche, citazioni_non_verificate, chiamata_id, errore)"
            " VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s, %s) RETURNING id",
            (bando_id, chiave, modello, versione_prompt, stato,
             scheda.model_dump_json() if scheda else None,
             calcoli.model_dump_json() if calcoli else None,
             _json([asdict(v) for v in verifiche]) if verifiche is not None else None,
             non_verificate, chiamata_id, errore),
        ).fetchone()[0]
