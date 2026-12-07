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
            "SELECT scheda, calcoli, verifiche, id FROM schede_gara WHERE bando_id = %s AND chiave_documenti = %s"
            " AND modello = %s AND versione_prompt = %s AND stato = 'completa'",
            (bando_id, chiave, modello, versione_prompt),
        ).fetchone()
        if riga is None:
            return None
        return {"scheda": SchedaGara.model_validate(riga[0]), "calcoli": Calcoli.model_validate(riga[1]),
                "verifiche": [Verifica(**v) for v in riga[2]], "id": riga[3]}

    def ultima_scheda(self, bando_id: int, chiave: str, versioni: tuple[str, ...] | None = None) -> dict | None:
        """L'ultima scheda completa per questi documenti, con il costo della sua chiamata (per --riverifica)."""
        r = self.conn.execute(
            "SELECT s.id, s.modello, s.scheda, c.token_ingresso, c.token_uscita, c.token_ragionamento, c.costo_usd,"
            " c.costo_eur, c.secondi FROM schede_gara s LEFT JOIN chiamate_api c ON c.id = s.chiamata_id"
            " WHERE s.bando_id = %s AND s.chiave_documenti = %s AND s.stato = 'completa'"
            " AND (%s::text[] IS NULL OR s.versione_prompt = ANY(%s)) ORDER BY s.id DESC LIMIT 1",
            (bando_id, chiave, list(versioni) if versioni else None, list(versioni) if versioni else None)).fetchone()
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
                     chiamata_id: int | None = None, errore: str | None = None, qualita: str = "piena") -> int:
        non_verificate = sum(v.stato not in VERIFICATE for v in verifiche) if verifiche is not None else None
        return self.conn.execute(
            "INSERT INTO schede_gara (bando_id, chiave_documenti, modello, versione_prompt, stato, scheda, calcoli,"
            " verifiche, citazioni_non_verificate, chiamata_id, errore, qualita)"
            " VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s, %s, %s) RETURNING id",
            (bando_id, chiave, modello, versione_prompt, stato,
             scheda.model_dump_json() if scheda else None,
             calcoli.model_dump_json() if calcoli else None,
             _json([asdict(v) for v in verifiche]) if verifiche is not None else None,
             non_verificate, chiamata_id, errore, qualita),
        ).fetchone()[0]

    def chiudi_tentativi_superati(self, bando_id: int, scheda_id: int) -> int:
        """Una scheda completa chiude i tentativi falliti ('da_fare') più vecchi della stessa gara, anche quelli
        su versioni precedenti del bando: diventano 'sostituita' e restano nello storico."""
        return self.conn.execute(
            "UPDATE schede_gara SET stato = 'sostituita' WHERE stato = 'da_fare' AND id < %s AND bando_id IN ("
            " SELECT b.id FROM bandi b JOIN bandi c ON c.id_procedura = b.id_procedura WHERE c.id = %s"
            " UNION SELECT %s)", (scheda_id, bando_id, bando_id)).rowcount

    def sostituisci_ridotte(self, bando_id: int, chiave: str) -> int:
        """Una scheda di qualità piena sostituisce quelle ridotte per gli stessi documenti (restano nello storico)."""
        return self.conn.execute(
            "UPDATE schede_gara SET stato = 'sostituita' WHERE bando_id = %s AND chiave_documenti = %s"
            " AND stato = 'completa' AND qualita = 'ridotta'", (bando_id, chiave)).rowcount

    # ------------------------------------------------------------ coda delle schede (migrazione 008)

    def documenti_per_id(self, ids: list[int]) -> list[Documento]:
        """Documenti già caricati, nell'ordine dato (A, B, ...), ricostruiti dal testo salvato."""
        righe = {r[0]: r for r in self.conn.execute(
            "SELECT id, nome_file, hash, testo_pagine, riservato FROM documenti WHERE id = ANY(%s)", (ids,)).fetchall()}
        return [Documento(lettera=chr(ord("A") + i), nome=righe[d][1], hash=righe[d][2], pagine=list(righe[d][3]),
                          riservato=righe[d][4]) for i, d in enumerate(ids) if d in righe]

    def documenti_della_scheda(self, bando_id: int, chiave: str) -> list[int]:
        """Gli id dei documenti di una scheda, dall'impronta: nell'ordine in cui erano stati caricati."""
        hash_ = chiave.split("+")
        righe = self.conn.execute("SELECT id, hash FROM documenti WHERE bando_id = %s AND hash = ANY(%s) ORDER BY id",
                                  (bando_id, hash_)).fetchall()
        return [r[0] for r in righe]

    def accoda(self, bando_id: int, documenti_ids: list[int], motivo: str = "") -> int | None:
        """Mette in coda; None se c'è già una richiesta aperta per gli stessi documenti."""
        r = self.conn.execute(
            "INSERT INTO coda_schede (bando_id, documenti_ids, motivo) VALUES (%s, %s, %s)"
            " ON CONFLICT (bando_id, documenti_ids) WHERE stato = 'in_attesa' DO NOTHING RETURNING id",
            (bando_id, documenti_ids, motivo)).fetchone()
        return r[0] if r else None

    def in_coda(self) -> list[dict]:
        righe = self.conn.execute(
            "SELECT q.id, q.bando_id, b.id_fonte, q.documenti_ids, q.motivo, q.tentativi, b.scadenza, q.qualita,"
            " (SELECT COALESCE(SUM(d.caratteri), 0) FROM documenti d WHERE d.id = ANY(q.documenti_ids))"
            " FROM coda_schede q JOIN bandi b ON b.id = q.bando_id WHERE q.stato = 'in_attesa' ORDER BY q.creato"
        ).fetchall()
        return [{"id": r[0], "bando_id": r[1], "id_fonte": r[2], "documenti_ids": list(r[3]), "motivo": r[4],
                 "tentativi": r[5], "scadenza": r[6], "qualita": r[7], "caratteri": int(r[8])} for r in righe]

    def aggiorna_coda(self, coda_id: int, *, stato: str | None = None, qualita: str | None = None,
                      scheda_id: int | None = None, errore: str | None = None, tentativo: bool = False) -> None:
        self.conn.execute(
            "UPDATE coda_schede SET stato = COALESCE(%s, stato), qualita = COALESCE(%s, qualita),"
            " scheda_id = COALESCE(%s, scheda_id), ultimo_errore = COALESCE(%s, ultimo_errore),"
            " tentativi = tentativi + %s, aggiornato = now() WHERE id = %s",
            (stato, qualita, scheda_id, errore, 1 if tentativo else 0, coda_id))

    def richieste_dal(self, modello: str, inizio) -> int:
        """Richieste registrate per un modello da un istante (anche quelle fallite: Google le conta)."""
        return self.conn.execute("SELECT COUNT(*) FROM chiamate_api WHERE modello = %s AND creato >= %s",
                                 (modello, inizio)).fetchone()[0]

    def ultima_scheda_id(self, bando_id: int, chiave: str, modello: str) -> int | None:
        r = self.conn.execute("SELECT id FROM schede_gara WHERE bando_id = %s AND chiave_documenti = %s AND modello = %s"
                              " AND stato = 'completa' ORDER BY id DESC LIMIT 1", (bando_id, chiave, modello)).fetchone()
        return r[0] if r else None
