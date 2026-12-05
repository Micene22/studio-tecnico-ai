-- 011 – Sintesi ibrida (compito 16, B4). Le frasi di Gemini (con i segnaposti) dipendono solo dalla scheda pubblica:
-- si salvano qui e il testo finale si compone in codice con gli esiti del curriculum di oggi. Per queste righe
-- impronta_profilo resta vuota (il curriculum non è coinvolto). problemi: perché la parte di Gemini è stata scartata.

ALTER TABLE sintesi_requisiti ADD COLUMN frasi jsonb;
ALTER TABLE sintesi_requisiti ADD COLUMN problemi text[] NOT NULL DEFAULT '{}';
