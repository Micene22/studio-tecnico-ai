-- 009 – Nome predefinito di chi registra una decisione: non più un nome di persona.
-- Il nome vero si imposta con NOME_UTENTE nel .env (gare/decisioni.py). Le righe già scritte non si toccano.

ALTER TABLE decisioni ALTER COLUMN chi SET DEFAULT 'Titolare';
