-- 010 – Raccoglitore (compito 14): documenti di gara scaricati dai portali pubblici, una raccolta per versione del bando.
-- I file stanno in dati/documenti/<id_fonte>/ (fuori da git); qui l'esito, il motivo e l'elenco dei file con l'hash.

CREATE TABLE raccolte (
    id            bigint  GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    bando_id      bigint  NOT NULL UNIQUE REFERENCES bandi (id),
    piattaforma   text    NOT NULL,
    link          text    NOT NULL DEFAULT '',
    stato         text    NOT NULL CHECK (stato IN ('scaricati', 'da_controllare', 'da_caricare_a_mano', 'errore')),
    motivo        text    NOT NULL DEFAULT '',
    file          jsonb   NOT NULL DEFAULT '[]',     -- [{nome, hash, byte, ruolo, origine}]
    disciplinare  text,                              -- nome del file riconosciuto come disciplinare
    avvisi        jsonb   NOT NULL DEFAULT '[]',
    tentativi     integer NOT NULL DEFAULT 1,
    coda_id       bigint  REFERENCES coda_schede (id),
    creato        timestamptz NOT NULL DEFAULT now(),
    aggiornato    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX raccolte_aggiornato ON raccolte (aggiornato DESC);

ALTER TABLE raccolte ENABLE ROW LEVEL SECURITY;
