-- 004 – Sede della stazione appaltante: serve per la regione quando il luogo di esecuzione su TED è solo 'ITA'.

ALTER TABLE bandi ADD COLUMN regioni_stazione text[] NOT NULL DEFAULT '{}';
ALTER TABLE bandi ADD COLUMN citta_stazione   text   NOT NULL DEFAULT '';

-- La vista è stata creata con SELECT *: in Postgres le colonne di una vista si fissano alla creazione,
-- quindi va ricreata per vedere le colonne nuove (che finiscono in fondo, come richiede OR REPLACE).
CREATE OR REPLACE VIEW bandi_correnti WITH (security_invoker = true) AS
SELECT DISTINCT ON (fonte, id_procedura) *
FROM bandi
ORDER BY fonte, id_procedura, data_pubblicazione DESC NULLS LAST, id_fonte DESC;
