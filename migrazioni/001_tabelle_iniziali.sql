-- 001 – Tabelle iniziali: esecuzioni, bandi (con le versioni), esiti del filtro.
-- Si applica una sola volta (vedi gare/db.py, tabella schema_migrazioni). Non modificare: per cambiare, nuovo file 002_...

-- Log di ogni ricerca
CREATE TABLE esecuzioni (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    iniziata    timestamptz NOT NULL DEFAULT now(),
    finita      timestamptz,
    fonte       text        NOT NULL,
    parametri   jsonb       NOT NULL DEFAULT '{}',   -- es. giorni, profilo
    trovati     integer,                             -- avvisi scaricati dalla fonte
    nuovi       integer,                             -- procedure mai viste prima
    rettifiche  integer,                             -- nuove versioni di procedure già note
    aggiornati  integer,                             -- stesso avviso, dati cambiati
    errore      text                                 -- NULL se è andata bene
);

-- Un record per ogni avviso: le rettifiche sono righe nuove, lo storico non si cancella
CREATE TABLE bandi (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fonte               text    NOT NULL,
    id_fonte            text    NOT NULL,
    id_procedura        text    NOT NULL,            -- comune a tutte le versioni (TED: procedure-identifier)
    rettifica_di        text    NOT NULL DEFAULT '', -- avviso modificato da questa versione
    motivo_modifica     text    NOT NULL DEFAULT '',
    data_pubblicazione  date,
    titolo              text    NOT NULL,
    descrizione         text    NOT NULL DEFAULT '',
    stazione_appaltante text    NOT NULL DEFAULT '',
    cpv                 text[]  NOT NULL DEFAULT '{}',
    regioni             text[]  NOT NULL DEFAULT '{}',
    importi_lotti       numeric[] NOT NULL DEFAULT '{}',
    scadenza            date,
    tipo_procedura      text    NOT NULL DEFAULT '',
    url_avviso          text    NOT NULL DEFAULT '',
    url_documenti       text[]  NOT NULL DEFAULT '{}',
    impronta            text    NOT NULL,            -- hash del contenuto: capisce se l'avviso è cambiato
    creato              timestamptz NOT NULL DEFAULT now(),
    aggiornato          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (fonte, id_fonte)
);
CREATE INDEX bandi_procedura ON bandi (fonte, id_procedura);
CREATE INDEX bandi_scadenza ON bandi (scadenza);

-- Esito del filtro per ogni esecuzione (storico: si vede quando un bando è passato o è stato scartato)
CREATE TABLE esiti_filtro (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    esecuzione_id bigint  NOT NULL REFERENCES esecuzioni (id),
    bando_id      bigint  NOT NULL REFERENCES bandi (id),
    passa         boolean NOT NULL,
    motivi        text[]  NOT NULL DEFAULT '{}',
    UNIQUE (esecuzione_id, bando_id)
);

-- Supabase espone lo schema public via API con la chiave anonima: senza RLS chiunque con quella chiave
-- leggerebbe e scriverebbe. Con RLS attivo e nessuna policy l'API non vede nulla; il backend si collega
-- come proprietario delle tabelle e non è toccato.
ALTER TABLE esecuzioni   ENABLE ROW LEVEL SECURITY;
ALTER TABLE bandi        ENABLE ROW LEVEL SECURITY;
ALTER TABLE esiti_filtro ENABLE ROW LEVEL SECURITY;

-- Il bando da mostrare è l'ultima versione della procedura
CREATE VIEW bandi_correnti WITH (security_invoker = true) AS
SELECT DISTINCT ON (fonte, id_procedura) *
FROM bandi
ORDER BY fonte, id_procedura, data_pubblicazione DESC NULLS LAST, id_fonte DESC;
