-- 012 – Checklist della Domanda (compito 17, blocco 1). Le voci che vengono dalla scheda (documenti richiesti, offerta,
-- chiarimenti, sopralluogo) NON si salvano: si ricavano ogni volta dalla scheda. Qui si salvano solo le spunte, le note
-- e le voci aggiunte a mano. Come per le decisioni non si cancella mai nulla: ogni modifica è una riga nuova e lo stato
-- di una voce è la sua ultima riga. Solo dati della gara (pubblici): i dati dello studio restano sul PC.

CREATE TABLE checklist (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fonte         text    NOT NULL,
    id_procedura  text    NOT NULL,
    chiave        text    NOT NULL,           -- 'scadenza:offerta', 'doc:<impronta del testo>', 'mano:<numero>'
    fatto         boolean NOT NULL DEFAULT false,
    nota          text    NOT NULL DEFAULT '',
    testo         text,                       -- voci a mano; per le altre il testo di quel momento (se la scheda cambia)
    scadenza      date,                       -- solo per le voci a mano (facoltativa)
    tolta         boolean NOT NULL DEFAULT false,   -- voce a mano tolta, o «dalla scheda precedente» archiviata
    chi           text    NOT NULL DEFAULT 'Titolare',
    creato        timestamptz NOT NULL DEFAULT now(),
    CHECK (chiave ~ '^(scadenza|doc|mano):[a-z0-9_]+$')
);
CREATE INDEX checklist_procedura ON checklist (fonte, id_procedura, chiave, creato DESC);

ALTER TABLE checklist ENABLE ROW LEVEL SECURITY;
