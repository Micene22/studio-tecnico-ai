-- 006 – Decisioni della persona sulle gare (Partecipo / Scarto / Da approfondire), con lo storico.
-- La decisione è sulla PROCEDURA (resta valida anche se arriva una rettifica). Non si cancella mai nulla:
-- cambiare idea = una riga nuova; la decisione corrente è l'ultima.

CREATE TABLE decisioni (
    id                      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fonte                   text    NOT NULL,
    id_procedura            text    NOT NULL,
    bando_id                bigint  NOT NULL REFERENCES bandi (id),   -- la versione vista quando si è deciso
    decisione               text    NOT NULL CHECK (decisione IN ('partecipo', 'scarto', 'da_approfondire')),
    motivo_scarto           text    CHECK (motivo_scarto IN
                                ('fuori_zona', 'importo', 'requisiti', 'non_pertinente', 'tempi', 'altro')),
    nota                    text    NOT NULL DEFAULT '',
    chi                     text    NOT NULL DEFAULT 'Paolo',
    scadenza_alla_decisione date,                                     -- per accorgersi delle proroghe successive
    creato                  timestamptz NOT NULL DEFAULT now(),
    -- dati strutturati per il futuro classificatore: lo scarto ha sempre un motivo, le altre decisioni no
    CHECK ((decisione = 'scarto') = (motivo_scarto IS NOT NULL))
);
CREATE INDEX decisioni_procedura ON decisioni (fonte, id_procedura, creato DESC);

ALTER TABLE decisioni ENABLE ROW LEVEL SECURITY;
