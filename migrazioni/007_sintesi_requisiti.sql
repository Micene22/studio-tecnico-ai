-- 007 – Sintesi motivata dei requisiti (compito 5). Gli esiti si ricalcolano in codice; la sintesi costa una
-- chiamata alle API, quindi si conserva. Mai cancellare: una nuova sintesi è una riga nuova.

CREATE TABLE sintesi_requisiti (
    id                  bigint  GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    scheda_id           bigint  NOT NULL REFERENCES schede_gara (id),
    profilo             text    NOT NULL,                -- nome del file del profilo usato
    impronta_profilo    text    NOT NULL,                -- hash del profilo: se cambia, la sintesi è vecchia
    stato               text    NOT NULL CHECK (stato IN ('ok', 'scartata', 'errore')),
    testo               text    NOT NULL DEFAULT '',
    numeri_non_trovati  text[]  NOT NULL DEFAULT '{}',
    errore              text,
    modello             text    NOT NULL,
    versione_prompt     text    NOT NULL,
    chiamata_id         bigint  REFERENCES chiamate_api (id),
    creato              timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX sintesi_requisiti_scheda ON sintesi_requisiti (scheda_id, creato DESC);

ALTER TABLE sintesi_requisiti ENABLE ROW LEVEL SECURITY;
