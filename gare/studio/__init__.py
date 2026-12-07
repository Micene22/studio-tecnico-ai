"""Archivio dello studio, il «second brain» (compito 17, blocco 3).

I documenti dello studio (visura, CV, albi, certificati di servizio, bilanci, polizze, DURC, firme e loghi) restano
SOLO su questo PC: file in dati/studio/<categoria>/, indice in dati/studio/indice.db (sqlite della libreria standard).
Niente Supabase, niente API esterne; l'AI è solo quella locale (LM Studio). I CV contengono dati personali: il loro
testo non va mai nei log.
"""
