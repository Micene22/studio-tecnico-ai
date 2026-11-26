# MVP Gare

Agente che cerca ogni giorno le gare di servizi di ingegneria e architettura, le filtra sul profilo dello studio,
le valuta e prepara la documentazione. L'AI propone, la persona decide, firma e invia.

Stesso metodo dell'agente per la finanza agevolata: **l'LLM legge e compila schede strutturate, il codice calcola
e filtra, la persona approva**.

## Stato

| Passo | Stato |
|---|---|
| Fonte TED (Search API v3, senza chiave, con nuovi tentativi in caso di 429) | ✅ |
| Profilo dello studio (TOML) e filtro in codice (CPV, regione, importo per lotto, scadenza) | ✅ |
| Router dei modelli locale/API per profilo hardware (solo la decisione) | ✅ |
| Salvataggio su Supabase (Postgres): nessun doppione, rettifiche come nuove versioni della procedura, log delle esecuzioni | ✅ codice e test (collaudo sul database da fare) |
| Valutazione rapida con il modello locale (LM Studio, client compatibile OpenAI) | ⏳ |
| Scheda del disciplinare (output strutturato con le pagine citate) via API | ⏳ |
| Confronto dei requisiti con il profilo, punteggio, approvazione (LangGraph `interrupt`) | ⏳ |
| Cruscotto (Streamlit provvisorio), esecuzione programmata alle 6:00 | ⏳ |
| Gare sotto soglia (PVL ANAC) | ❓ nessuna API ufficiale: da decidere |

## Avvio

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy profilo_studio.example.toml profilo_studio.toml   # poi adattalo
.venv\Scripts\python -m gare.cerca --giorni 7           # --tutti mostra anche gli scartati, con il motivo
.venv\Scripts\python -m gare.cerca --giorni 7 --salva   # salva su Supabase (serve DB_PASSWORD in .env)
.venv\Scripts\python -m pytest -q
```

## Struttura

```
gare/
  modelli.py      Bando (qualsiasi fonte) e ProfiloStudio
  fonti/ted.py    client TED: query, pagine, conversione degli avvisi in Bando
  filtro.py       filtro in codice, con il motivo di ogni scarto
  router_llm.py   quale modello (locale o API) per ogni compito e profilo hardware
  cerca.py        ricerca da terminale (--salva per il database)
  db.py           connessione, migrazioni, salvataggio di bandi, esiti e log delle esecuzioni
migrazioni/      file SQL numerati, applicati in ordine una volta sola (non si modificano: se ne aggiunge uno nuovo)
tests/            pytest; dati/ted_esempio.json sono risposte TED reali salvate
```

## Database e rettifiche

- `bandi` ha un record per ogni avviso (chiave unica `fonte + id_fonte`): rilanciare la ricerca non crea doppioni,
  e se un avviso torna con dati diversi la riga si aggiorna (impronta del contenuto).
- Su TED una **rettifica** è un avviso nuovo, sempre `cn-standard`, con lo stesso `procedure-identifier`
  e `change-notice-version-identifier` che punta all'avviso modificato (esempio reale in `tests/dati/ted_rettifica.json`:
  proroga della scadenza dal 7 al 14 dicembre). Si salva come riga nuova: lo storico resta.
- Il bando da mostrare è l'**ultima versione** della procedura (vista `bandi_correnti`); il filtro lavora solo su quella,
  così un bando scartato per "poco tempo" torna a passare dopo una proroga.
- `esecuzioni` registra ogni ricerca (trovati, nuovi, rettifiche, aggiornati, errore); `esiti_filtro` l'esito per esecuzione.
- RLS attivo su tutte le tabelle: l'API pubblica di Supabase non le vede; il backend si collega come proprietario.
