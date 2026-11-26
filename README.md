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
| Salvataggio su Postgres, nessun doppione tra un giorno e l'altro | ⏳ |
| Valutazione rapida con il modello locale (Ollama) | ⏳ |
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
.venv\Scripts\python -m pytest -q
```

## Struttura

```
gare/
  modelli.py      Bando (qualsiasi fonte) e ProfiloStudio
  fonti/ted.py    client TED: query, pagine, conversione degli avvisi in Bando
  filtro.py       filtro in codice, con il motivo di ogni scarto
  router_llm.py   quale modello (locale o API) per ogni compito e profilo hardware
  cerca.py        ricerca da terminale
tests/            pytest; dati/ted_esempio.json sono risposte TED reali salvate
```
