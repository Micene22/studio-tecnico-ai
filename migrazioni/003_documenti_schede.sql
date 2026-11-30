-- 003 – Documenti di gara caricati a mano, schede del disciplinare, chiamate alle API con il costo.

-- Un PDF caricato per un bando (versione): il testo per pagina resta, per rifare le verifiche senza il file
CREATE TABLE documenti (
    id            bigint  GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    bando_id      bigint  NOT NULL REFERENCES bandi (id),
    nome_file     text    NOT NULL,
    hash          text    NOT NULL,                  -- SHA-256 del file
    pagine        integer NOT NULL,
    caratteri     integer NOT NULL,
    testo_pagine  jsonb   NOT NULL,                  -- ["testo pagina 1", "testo pagina 2", ...]
    riservato     boolean NOT NULL DEFAULT false,    -- i riservati non vanno alle API sul piano gratuito
    caricato      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (bando_id, hash)
);

-- Ogni chiamata alle API, riuscita o no: da qui la spesa del mese per il tetto
CREATE TABLE chiamate_api (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    compito            text    NOT NULL,             -- es. 'scheda_disciplinare'
    modello            text    NOT NULL,
    versione_prompt    text    NOT NULL,
    bando_id           bigint  REFERENCES bandi (id),
    token_ingresso     integer NOT NULL DEFAULT 0,
    token_uscita       integer NOT NULL DEFAULT 0,
    token_ragionamento integer NOT NULL DEFAULT 0,
    costo_usd          numeric(12, 6) NOT NULL DEFAULT 0,
    costo_eur          numeric(12, 6) NOT NULL DEFAULT 0,
    cambio_usd_eur     numeric(10, 6) NOT NULL,
    secondi            numeric(8, 2)  NOT NULL DEFAULT 0,
    esito              text    NOT NULL CHECK (esito IN ('ok', 'errore')),
    errore             text,
    creato             timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX chiamate_api_creato ON chiamate_api (creato);

-- La scheda di un bando costruita da un insieme di documenti, con un modello e una versione del prompt
CREATE TABLE schede_gara (
    id                       bigint  GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    bando_id                 bigint  NOT NULL REFERENCES bandi (id),
    chiave_documenti         text    NOT NULL,       -- hash dei documenti, ordinati e uniti con '+'
    modello                  text    NOT NULL,
    versione_prompt          text    NOT NULL,
    stato                    text    NOT NULL CHECK (stato IN ('completa', 'da_fare', 'sostituita')),
    scheda                   jsonb,                  -- SchedaGara (NULL se da_fare)
    calcoli                  jsonb,                  -- totali e controlli fatti dal codice
    verifiche                jsonb,                  -- esito del controllo di ogni citazione
    citazioni_non_verificate integer,
    chiamata_id              bigint  REFERENCES chiamate_api (id),
    errore                   text,                   -- perché è rimasta da fare (tetto, API, risposta non valida)
    creato                   timestamptz NOT NULL DEFAULT now()
);
-- Stessi documenti, modello e prompt: una sola scheda valida (ricaricare gli stessi file non rifà la chiamata)
CREATE UNIQUE INDEX schede_gara_una_completa
    ON schede_gara (bando_id, chiave_documenti, modello, versione_prompt) WHERE stato = 'completa';
CREATE INDEX schede_gara_bando ON schede_gara (bando_id);

ALTER TABLE documenti    ENABLE ROW LEVEL SECURITY;
ALTER TABLE chiamate_api ENABLE ROW LEVEL SECURITY;
ALTER TABLE schede_gara  ENABLE ROW LEVEL SECURITY;
