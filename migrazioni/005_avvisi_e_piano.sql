-- 005 – Avvisi del filtro (non scartano, es. sede fuori zona) e piano delle chiamate alle API.

-- Esiti del filtro: oltre ai motivi di scarto, gli avvisi da guardare
ALTER TABLE esiti_filtro ADD COLUMN avvisi text[] NOT NULL DEFAULT '{}';

-- Piano della chiave usata. Col piano gratuito il costo reale è 0 €: costo_usd e costo_eur restano il costo
-- EQUIVALENTE a pagamento (prezzi_modelli.toml), così si vede comunque quanto costerebbe.
ALTER TABLE chiamate_api ADD COLUMN piano text NOT NULL DEFAULT 'gratuito'
    CHECK (piano IN ('gratuito', 'pagamento'));
