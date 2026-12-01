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
| Valutazione rapida con il modello locale (LM Studio, client compatibile OpenAI) | ✅ codice e test (collaudo sui 20 bandi da fare) |
| Scheda del disciplinare (output strutturato con le pagine citate) via API | 🟡 parziale: codice e test, manca la prova reale |
| Confronto dei requisiti con il profilo, punteggio, approvazione (LangGraph `interrupt`) | ⏳ |
| Cruscotto Streamlit (riepilogo, chiavi API, risultati) | ✅ |
| Esecuzione programmata alle 6:00 | ⏳ |
| Gare sotto soglia (PVL ANAC) | ❓ nessuna API ufficiale: da decidere |

## Avvio

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy profilo_studio.example.toml profilo_studio.toml   # poi adattalo
.venv\Scripts\python -m gare.cerca --giorni 7           # --tutti mostra anche gli scartati, con il motivo
.venv\Scripts\python -m gare.cerca --giorni 7 --salva   # salva su Supabase (serve DB_PASSWORD in .env)
.venv\Scripts\python -m gare.cerca --giorni 7 --salva --valuta   # + valutazione rapida con LM Studio
.venv\Scripts\python -m gare.collaudo_triage collaudo\triage_esempio.csv   # modello contro giudizio di Paolo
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
  triage.py       valutazione rapida: pertinente sì/no, motivo, confidenza (modello locale via router)
  prompt/         prompt versionati (triage_v1.txt): la versione si salva con ogni valutazione
  collaudo_triage.py  confronto con il giudizio di Paolo su bandi reali (CSV id_fonte;giudizio;note)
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

## Valutazione rapida (triage)

- Solo sui bandi che passano il filtro in codice. Modello scelto dal router (compito `TRIAGE`): con il profilo
  `standard` è il modello locale di LM Studio (`LLM_LOCALE_URL`, `MODELLO_LOCALE` in `.env`).
- Output `{pertinente, motivo, confidenza}` con `response_format` json_schema strict, temperatura 0, al massimo
  160 token in uscita (una risposta normale ne usa ~40), poi validazione Pydantic. Risposta non valida: un nuovo
  tentativo, poi "da valutare" con l'errore. 4 richieste in parallelo.
- LM Studio spento: tutti "da valutare", **nessun passaggio automatico alle API**. Si riprovano alla ricerca successiva.
- Tabella `valutazioni_triage` (migrazione 002): modello, versione del prompt, secondi, tentativi, token, errore.
  Un bando già valutato con lo stesso modello e la stessa versione del prompt non si rivaluta.
- Per cambiare il prompt si crea `triage_v2.txt` e si aggiorna `VERSIONE_PROMPT`: i bandi verranno rivalutati.

## Cruscotto

```powershell
.venv\Scripts\python -m streamlit run cruscotto.py --server.address localhost --server.port 8501
```

Solo in locale, senza login (configurazione "cruscotto" in `.claude/launch.json`). Tre aree:
- **Riepilogo**: stato di database, LM Studio, chiave Gemini e profilo hardware; ultima ricerca; conteggi delle gare;
  spesa API del mese rispetto al tetto; pulsante **Cerca gare ora** (la stessa ricerca di `cerca --salva --valuta`,
  in un processo separato: la pagina resta usabile e mostra l'avanzamento).
- **Chiavi API** (a destra): la chiave di Gemini si salva, si verifica e si elimina dalla pagina. Sta nel file
  `.cruscotto/segreti.json` dentro il progetto (escluso da git, si cancella con la cartella), mai in `.env`, nel codice,
  nei log o nel database. La legge e la scrive solo `gare/segreti.py`: file, poi la variabile d'ambiente del processo
  `GOOGLE_API_KEY` (per i server). Una chiave rimasta nel Gestore credenziali di Windows (versione precedente) viene
  spostata nel file e cancellata da lì al primo avvio.
- **Risultati**: ultima versione di ogni procedura con esito del filtro e giudizio del modello; filtri; dettaglio al clic
  con lotti in fascia, versioni (rettifiche) e link a TED e ai documenti.

La logica sta in `gare/cruscotto_dati.py`, `gare/segreti.py`, `gare/ricerca_fondo.py` (testati); `cruscotto.py` li chiama soltanto.

## Schede col piano gratuito (coda)

```powershell
.venv\Scripts\python -m gare.coda_schede --aggiungi 795324-2026 disciplinare.pdf   # carica i PDF e mette in coda
.venv\Scripts\python -m gare.coda_schede                                           # elabora la coda (fino a ~1 ora)
.venv\Scripts\python -m gare.coda_schede --elenco                                  # coda e richieste usate oggi
```

- Prima i modelli Flash (3.6, poi 3.8), una richiesta per scheda e per modello a ogni giro; se sono sovraccarichi
  (503) attese di 5, 10 e 20 minuti, entro un'ora. Su 429 (quota) quel modello si ferma per la giornata.
- Mai oltre 15 richieste su 20 al giorno per modello, contando anche i 503 (Google li conta). Il giorno della quota
  comincia a mezzanotte del Pacifico, cioè alle 09:00 in Italia.
- Poi Flash Lite come ripiego: la scheda è marcata **qualità ridotta** e nel cruscotto c'è il pulsante
  "Rifai con il modello principale". Una scheda Flash sostituisce quella ridotta per gli stessi documenti.
- Le citazioni abbreviate con "..." si verificano pezzo per pezzo ("verificata (abbreviata)").
- I file per il collaudo (`scheda_<id>.md`, `requisiti_<id>.md`) vanno sempre in `GestionaleING/collaudo/`.

## Avvio del gestionale ed esecuzione automatica

Doppio clic su **`Avvia_gestionale.bat`** (nella cartella `CodeMVP`): apre il cruscotto su http://localhost:8501 e
avvia il pianificatore interno dei giri. Tutto gira dentro quella finestra: **chiudendola si ferma tutto**.
Nessuna modifica al sistema: niente Utilità di pianificazione, servizi, registro, avvio automatico o variabili di sistema.

- **Giro del mattino** (06:00): LM Studio (`lms server start`, `lms load <MODELLO_LOCALE> --gpu max -y`), ricerca TED
  di 7 giorni con salvataggio e valutazione rapida, poi la coda delle schede.
- **Giro della sera** (22:00): solo la coda delle schede (la sera i modelli Flash rispondono meglio).
- **Recupero**: se il giro del mattino di oggi non c'è (gestionale aperto dopo le 6), parte appena si apre; lo stesso
  per la sera dopo le 22. Un giro fallito si riprova al massimo una volta l'ora.
- Un giro alla volta (`logs/giro.lock`); log giornalieri in `logs/giro_<AAAAMMGG>_<giro>.log` (cancellati dopo 30
  giorni); riepilogo in `logs/ultimo_giro_<giro>.json`; stato del pianificatore in `logs/pianificatore.json`.
- Nel cruscotto, riquadro "Esecuzione automatica": pianificatore attivo o no, prossimo giro, ultimi giri con l'esito,
  avviso rosso se il giro del mattino manca da più di 26 ore.
- Un giro a mano: `powershell -ExecutionPolicy Bypass -File automazione\giro.ps1 -Giro sera` (il Bypass vale solo
  per quel processo).

## Come cancellare tutto

1. Chiudere la finestra del gestionale e cancellare la cartella **`GestionaleING`**: dentro ci sono codice, ambiente
   Python (`.venv`), impostazioni e chiave API (`.cruscotto/`), log (`logs/`), PDF e file di collaudo.
2. Fuori dalla cartella restano solo:
   - il **progetto Supabase** (database, Irlanda): si elimina dalla dashboard di Supabase;
   - i **modelli di LM Studio** in `%USERPROFILE%\.lmstudio` (se Paolo non li usa per altro), e LM Studio stesso;
   - la **cache di pip** in `%LOCALAPPDATA%\pip\cache` (pacchetti scaricati per creare `.venv`, comune a tutti i
     progetti Python: si può svuotare con `pip cache purge`).
3. Docker Desktop e WSL, attivati all'inizio del progetto per un tentativo poi abbandonato, li gestisce Paolo con il PM.
