-- 002 – Valutazione rapida (triage) dei bandi che passano il filtro.
-- Una riga per ogni tentativo di valutazione: anche i 'da_valutare' restano, con l'errore.

CREATE TABLE valutazioni_triage (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    bando_id        bigint  NOT NULL REFERENCES bandi (id),
    esecuzione_id   bigint  REFERENCES esecuzioni (id),          -- NULL se lanciata fuori da una ricerca
    stato           text    NOT NULL CHECK (stato IN ('valutato', 'da_valutare')),
    pertinente      boolean,                                     -- NULL se da_valutare
    motivo          text,
    confidenza      text    CHECK (confidenza IN ('alta', 'media', 'bassa')),
    modello         text    NOT NULL,
    versione_prompt text    NOT NULL,
    secondi         numeric(8, 2) NOT NULL DEFAULT 0,
    tentativi       integer NOT NULL DEFAULT 0,
    token_uscita    integer,
    errore          text,
    creato          timestamptz NOT NULL DEFAULT now(),
    CHECK ((stato = 'valutato') = (pertinente IS NOT NULL AND confidenza IS NOT NULL))
);

-- Stesso bando, stesso modello, stessa versione del prompt: una sola valutazione riuscita
CREATE UNIQUE INDEX valutazioni_triage_una_riuscita
    ON valutazioni_triage (bando_id, modello, versione_prompt) WHERE stato = 'valutato';
CREATE INDEX valutazioni_triage_bando ON valutazioni_triage (bando_id);

ALTER TABLE valutazioni_triage ENABLE ROW LEVEL SECURITY;
