"""Archivio Postgres per documenti, schede del disciplinare e chiamate alle API (migrazione 003)."""
import json
from dataclasses import asdict

from gare.calcoli import Calcoli
from gare.costi import Tetto
from gare.documenti import Documento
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

    def sostituisci_schede(self, bando_id: int, chiave: str, modello: str, versione_prompt: str) -> None:
        """Con --forza la scheda precedente resta nello storico come 'sostituita'."""
        self.conn.execute(
            "UPDATE schede_gara SET stato = 'sostituita' WHERE bando_id = %s AND chiave_documenti = %s"
            " AND modello = %s AND versione_prompt = %s AND stato = 'completa'",
            (bando_id, chiave, modello, versione_prompt),
        )

    def spesa_mese_eur(self) -> float:
        riga = self.conn.execute(
            "SELECT COALESCE(SUM(costo_eur), 0) FROM chiamate_api WHERE creato >= date_trunc('month', now())"
        ).fetchone()
        return float(riga[0])

    def registra_chiamata(self, compito: str, modello: str, versione_prompt: str, bando_id: int | None,
                          token_ingresso: int, token_uscita: int, token_ragionamento: int, costo_usd: float,
                          tetto: Tetto, secondi: float, esito: str, errore: str | None) -> int:
        return self.conn.execute(
            "INSERT INTO chiamate_api (compito, modello, versione_prompt, bando_id, token_ingresso, token_uscita,"
            " token_ragionamento, costo_usd, costo_eur, cambio_usd_eur, secondi, esito, errore)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (compito, modello, versione_prompt, bando_id, token_ingresso, token_uscita, token_ragionamento,
             costo_usd, tetto.in_eur(costo_usd), tetto.cambio_usd_eur, secondi, esito, errore),
        ).fetchone()[0]

    def salva_scheda(self, bando_id: int, chiave: str, modello: str, versione_prompt: str, stato: str, *,
                     scheda: SchedaGara | None = None, calcoli: Calcoli | None = None, verifiche=None,
                     chiamata_id: int | None = None, errore: str | None = None) -> int:
        non_verificate = sum(v.stato != "verificata" for v in verifiche) if verifiche is not None else None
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
