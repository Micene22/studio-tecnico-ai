-- 008 – Schede affidabili col piano gratuito (compito 6): qualità della scheda e coda delle schede da fare.

-- Qualità: 'ridotta' = prodotta da un modello di ripiego (Flash Lite); va rifatta col modello principale appena si può
ALTER TABLE schede_gara ADD COLUMN qualita text NOT NULL DEFAULT 'piena' CHECK (qualita IN ('piena', 'ridotta'));
UPDATE schede_gara SET qualita = 'ridotta' WHERE modello LIKE '%flash-lite%';

-- Coda: una scheda da fare per un bando, con i documenti già caricati (il testo è in documenti: niente PDF da rileggere)
CREATE TABLE coda_schede (
    id              bigint  GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    bando_id        bigint  NOT NULL REFERENCES bandi (id),
    documenti_ids   bigint[] NOT NULL,                 -- nell'ordine: Documento A, B, ...
    stato           text    NOT NULL DEFAULT 'in_attesa' CHECK (stato IN ('in_attesa', 'fatta', 'annullata')),
    motivo          text    NOT NULL DEFAULT '',       -- es. 'rifare con il modello principale'
    qualita         text    CHECK (qualita IN ('piena', 'ridotta')),   -- della scheda ottenuta
    scheda_id       bigint  REFERENCES schede_gara (id),
    tentativi       integer NOT NULL DEFAULT 0,
    ultimo_errore   text,
    creato          timestamptz NOT NULL DEFAULT now(),
    aggiornato      timestamptz NOT NULL DEFAULT now()
);
-- una sola richiesta aperta per bando e documenti
CREATE UNIQUE INDEX coda_schede_una_aperta ON coda_schede (bando_id, documenti_ids) WHERE stato = 'in_attesa';

ALTER TABLE coda_schede ENABLE ROW LEVEL SECURITY;
