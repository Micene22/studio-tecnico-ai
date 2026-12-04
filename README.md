# Gestionale gare per studi di ingegneria e architettura

Un agente che ogni mattina cerca le gare pubbliche di servizi di ingegneria e architettura, scarta quelle fuori
profilo, legge il disciplinare delle gare interessanti e dice allo studio se ha i requisiti per partecipare,
da solo o in raggruppamento. **L'AI propone, il codice calcola, la persona decide.**

![Home 3D del cruscotto in modalità demo: il campus dei reparti](docs/img/00_home.png)

## La Home 3D

La prima pagina del cruscotto è un piccolo campus isometrico in Three.js: ogni edificio è un reparto e i colori sono
gli stati veri letti dal database e dai log dei giri, gli stessi numeri del Riepilogo.

| Reparto | Stato | Clic |
|---|---|---|
| **Gare** (ricerca e triage) | verde con una ricerca o il giro del mattino in corso; ambra con gare da decidere o da valutare; rosso se l'ultima ricerca o il giro sono falliti, o se il giro del mattino manca da oltre 26 ore | Riepilogo |
| **Schede** (lettura dei disciplinari) | verde durante un giro; ambra con schede in coda o di qualità ridotta; rosso se la coda è fallita nell'ultimo giro | Risultati |
| **Scadenziario** | ambra con scadenze a meno di 7 giorni o proroghe da vedere | Scadenziario |
| **Email**, **Contabilità** | grigi, "in arrivo" | — |

Sopra ogni edificio un'etichetta con uno o due numeri; passando col mouse un riquadro con il dettaglio. I personaggi
camminano tra gli edifici **solo quando un reparto lavora davvero** e aspettano davanti alla porta quando è in
attesa: niente movimento finto. Lo stato si rilegge ogni 20 secondi senza ricaricare la scena.

- **Tutto in locale**: la pagina (`vetrina/`) la serve Streamlit stesso come componente; Three.js 0.187.0 è copiato in
  `vetrina/vendor/` (versione e sha256 in `VERSIONE.md`). Nessun CDN: funziona offline.
- **Modelli**: l'edificio Schede (il tempio con le colonne), il terreno, gli alberi e le nuvole sono fatti in codice; gli
  altri edifici vengono dal City Kit (Commercial) e i personaggi dai Mini Characters di **Kenney** (licenza CC0, elenco
  in `vetrina/modelli/LICENZE.md`). I colori dei kit sono rifatti in codice con la nostra palette (`vetrina/colori.js`).
- **Ripiego**: se un modello manca si usa la forma fatta in codice; senza WebGL, una Home 2D con gli stessi numeri e
  gli stessi clic.

## Il problema

Uno studio tecnico passa ore ogni settimana a scorrere avvisi di gara, aprire disciplinari di 60-100 pagine e
controllare a mano fatturato, servizi analoghi e servizi di punta per ID opera (DM 17/06/2016). Quasi tutte le gare
lette si rivelano fuori portata; quelle buone sfuggono quando il lavoro corre. Un errore costa caro in entrambe le
direzioni: una gara persa è un incarico perso, un "sì" sbagliato è un'offerta preparata per niente.

## Architettura

```mermaid
flowchart LR
    TED["TED<br/>Search API v3"] --> F["Filtro in codice<br/>CPV · regione · importo per lotto · scadenza"]
    F --> T["Triage locale<br/>Qwen3 4B su LM Studio<br/>pertinente sì/no"]
    T --> S["Scheda del disciplinare<br/>Gemini Flash via API<br/>output strutturato con citazioni"]
    S --> V["Citazioni verificate<br/>sul testo del PDF<br/>(codice)"]
    V --> R["Requisiti in codice<br/>contro il profilo dello studio<br/>🟢 🟡 🔴"]
    R --> D["Decisione della persona<br/>Partecipo · Da approfondire · Scarto"]
    D --> SC["Scadenziario<br/>chiarimenti · sopralluogo · offerta"]
```

Tutto finisce su Postgres (Supabase): ogni avviso con le sue rettifiche, ogni esito del filtro, ogni chiamata alle
API con token e costo, ogni scheda, ogni decisione con lo storico. Il cruscotto è Streamlit, solo in locale.

| Passo | Chi lo fa | Perché |
|---|---|---|
| Ricerca e filtro | codice | regole certe (CPV, regioni, fascia d'importo per lotto, giorni alla scadenza): nessun motivo di usare un modello |
| Triage | modello locale (4B, GPU da 12 GB) | decine di avvisi al giorno, testo breve: gratis, in casa, veloce |
| Scheda del disciplinare | modello via API (Gemini Flash) | 60-100 pagine, tabelle, lotti: serve un modello grande; output con schema Pydantic |
| Verifica delle citazioni | codice | ogni dato della scheda porta pagina e frase: il codice la cerca nel PDF |
| Calcoli e requisiti | codice | somme, coefficienti, equivalenze tra ID opere, periodi: mai affidati al modello |
| Sintesi in italiano | modello via API | solo riformulazione: un controllo scarta la sintesi se contiene un numero che non è negli esiti calcolati |
| Decisione | persona | firma, responsabilità, conoscenza dello studio |

## Le scelte di progetto

- **L'AI propone, il codice calcola, la persona decide.** Il modello legge e compila schede strutturate; ogni numero
  che conta (base di gara, fatturato richiesto, somme dei servizi, mancanti) lo calcola il codice, con test.
- **Locale dove basta, API dove serve.** Il triage gira su un modello da 4B in LM Studio; il router (`router_llm.py`)
  sceglie locale o API per compito e per profilo hardware (`solo_api`, `base`, `standard`, `dati_in_casa`).
  Se LM Studio è spento i bandi restano "da valutare": nessun passaggio automatico alle API.
- **Controlli contro i dati inventati.** Ogni dato della scheda ha documento, pagina e citazione letterale; il codice
  verifica la citazione sul testo estratto dal PDF (anche le citazioni abbreviate con "...", pezzo per pezzo) e
  mette in evidenza quelle non trovate. La sintesi finale viene scartata se contiene un numero assente dagli esiti.
- **"Da verificare" invece di falsi verdi.** Il semaforo è verde solo quando il codice è sicuro. Un'equivalenza tra
  ID opere incerta, una prestazione non riconosciuta, un anno al limite del periodo o una scheda fatta con un
  modello di ripiego danno 🟡. Il 🔴 arriva solo quando nemmeno l'interpretazione più favorevole basta, e indica
  quanto manca ("servono 4.991.646,50 € di servizi"): è la cifra da chiedere a un mandante.
- **Piano gratuito, con coda e sonda.** Le schede usano il piano gratuito di Gemini (20 richieste al giorno per
  modello, 503 frequenti, e Google conta anche le richieste fallite). Per questo c'è una coda con attese crescenti,
  un tetto prudente di 15 richieste al giorno e una "sonda": per ogni modello prima una sola scheda, la più urgente; se va, le altre una alla volta fino al primo 503. Se
  serve si ripiega su Flash Lite, con la scheda marcata "qualità ridotta" e da rifare. I documenti riservati non
  vanno mai alle API sul piano gratuito. Ogni chiamata è registrata con il costo equivalente a pagamento.
- **Nessuna modifica al sistema.** Niente Utilità di pianificazione, servizi, registro, PATH o avvio automatico:
  i giri delle 06:00 e delle 22:00 li fa un pianificatore interno che vive nella finestra di `Avvia_gestionale.bat`.
  La chiave API sta in un file del progetto escluso da git. Cancellando la cartella si cancella tutto.
- **Storico, mai cancellazioni.** Le rettifiche TED sono nuove versioni della stessa procedura; una decisione
  cambiata è una riga nuova; il cruscotto segnala le proroghe arrivate dopo una decisione.

## I numeri dei collaudi

Collaudi fatti su gare reali, con i giudizi e i controlli fatti a mano da una persona sui documenti originali.

| Collaudo | Risultato |
|---|---|
| Triage locale (Qwen3 4B) su 20 avvisi reali giudicati a mano | 9/9 gare pertinenti trovate, **0 falsi negativi**; 15/20 in accordo, i 5 errori sono tutti falsi positivi (li ferma la persona). Criterio scelto: nessuna gara buona persa |
| Schede del disciplinare (Gemini 3.6 Flash) su 3 disciplinari reali | **30/30 dati corretti** rispetto al PDF, **0 inventati**; citazioni verificate in codice; 50-95 secondi e 0,08-0,15 € equivalenti per scheda (0 € reali col piano gratuito) |
| Requisiti dello studio su 3 gare (6 lotti) | numeri ricontrollati a mano requisito per requisito (fatturato, servizi analoghi e di punta, mancanti) |
| Test automatici | 270 test pytest, senza rete né modelli (risposte TED reali salvate, modelli simulati) |

## Le schermate

| | |
|---|---|
| ![Riepilogo](docs/img/01_riepilogo.png) | ![Risultati](docs/img/02_risultati.png) |
| Stato dei servizi, ultima ricerca, decisioni, spesa API | Gare filtrate con giudizio del modello e decisione |
| ![Scheda e requisiti](docs/img/03_scheda_e_requisiti.png) | ![Requisiti in raggruppamento](docs/img/04_requisiti_raggruppamento.png) |
| Scheda del disciplinare, sintesi e semaforo dei requisiti | Lotti per cui serve un raggruppamento, con il mancante |

| ![Decisione](docs/img/05_decisione.png) | ![Scadenziario](docs/img/06_scadenziario.png) |
| Decisione della persona, con lo storico | Scadenze di chiarimenti, sopralluogo e offerta |

## Avvio

Serve Python 3.12 e un database Postgres (Supabase va bene: Connect → Session pooler).

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env                                # DATABASE_URL e DB_PASSWORD
copy profilo_studio.example.toml profilo_studio.toml  # poi adattalo allo studio
```

### Demo (senza API, senza TED, senza modello locale)

```powershell
.venv\Scripts\python -m gare.carica_demo   # crea lo schema "demo" e lo riempie da demo/dati_demo.json
Avvia_demo.bat                              # vista 3D su http://localhost:8502/gioco con MODALITA_DEMO=1
```

La demo usa uno schema dedicato (`demo`) dello stesso database: i dati veri in `public` non si toccano. Contiene
13 avvisi TED reali (pubblici) di fine novembre 2026, le schede fatte con Gemini Flash, le sintesi, uno studio
fittizio (`demo/profilo_demo_studio.toml`) e qualche decisione di esempio. La data è fissata al 01/12/2026, quindi
scadenze e giorni mancanti sono sempre gli stessi. In modalità demo ogni chiamata esterna è bloccata nel codice
(`gare/demo.py`): niente Gemini, niente TED, niente LM Studio, niente giri automatici, nessun pulsante che spenda
quota. Ricaricando lo schema si torna ai dati di partenza.

### Uso reale

Doppio clic su **`Avvia_gestionale.bat`**: apre la vista 3D (http://localhost:8501/gioco) e il pianificatore dei
giri (06:00 ricerca, triage e schede; 22:00 solo schede; il giro saltato parte appena si apre). Chiudendo la
finestra si ferma tutto. La vista classica resta su http://localhost:8501 (pulsante «Vista classica» nella barra).
Un solo server (`gestionale.py`, con `st.App`) serve la vista classica, la pagina 3D e la sua API locale, protetta
da token di sessione e controllo di Host e Origin. La chiave di Gemini si inserisce dal cruscotto o dall'icona
«Chiavi» della vista 3D e resta solo in `.cruscotto/segreti.json`.

```powershell
.venv\Scripts\python -m gare.cerca --giorni 7 --salva --valuta          # ricerca, filtro e triage a mano
.venv\Scripts\python -m gare.coda_schede --aggiungi 795324-2026 disciplinare.pdf
.venv\Scripts\python -m gare.coda_schede                                # elabora la coda delle schede
.venv\Scripts\python -m gare.valuta_requisiti 795324-2026 --sintesi     # requisiti e sintesi da terminale
```

### Test

```powershell
.venv\Scripts\python -m pytest -q
```

## Come cancellare tutto

1. Chiudere la finestra del gestionale e cancellare la cartella del progetto: dentro ci sono codice, ambiente Python
   (`.venv`), impostazioni e chiave API (`.cruscotto/`), log (`logs/`) e dati demo.
2. Nel database: `DROP SCHEMA demo CASCADE;` per la demo; per i dati veri, eliminare il progetto Supabase.
3. Fuori dalla cartella restano solo, se installati: LM Studio con i suoi modelli (`%USERPROFILE%\.lmstudio`) e la
   cache di pip (`pip cache purge`). Nessuna attività pianificata, servizio, voce di registro o variabile di sistema.

---

## Dettagli tecnici

### Struttura

```
gare/
  fonti/ted.py        client TED: query, pagine, conversione degli avvisi (eForms) in Bando
  filtro.py           filtro in codice, con il motivo di ogni scarto (e gli avvisi che non scartano)
  router_llm.py       quale modello (locale o API) per ogni compito e profilo hardware
  triage.py           valutazione rapida: pertinente sì/no, motivo, confidenza (json_schema strict)
  documenti.py        testo dei PDF per pagina e verifica delle citazioni
  scheda_gara.py      schema Pydantic della scheda (requisiti per lotto, termini, voci accessorie)
  scheda.py           scheda del disciplinare via API; calcoli.py: totali e controlli in codice
  coda_schede.py      coda col piano gratuito: attese, sonda, tetto giornaliero, ripiego
  curriculum.py       curriculum dello studio (fatturato, organico, servizi svolti per ID opera)
  requisiti.py        confronto dei requisiti: fatturato, servizi analoghi e di punta, equivalenze, personale
  sintesi.py          sintesi in italiano con il controllo dei numeri
  decisioni.py        decisioni della persona con lo storico; scadenziario.py: scadenze e proroghe
  pianificatore.py    giri automatici dentro la finestra del gestionale (nessuna modifica al sistema)
  segreti.py          la chiave API: file del progetto, mai nel codice, nei log o nel database
  demo.py, carica_demo.py   modalità demo e dati demo stabili
  home.py             Home 3D: componente Streamlit e clic sugli edifici (stati in cruscotto_dati.stati_reparti)
  prompt/             prompt versionati (la versione si salva con ogni risultato)
vetrina/              Home 3D: index.html, scena.js (Three.js), colori.js, ripiego 2D, vendor/ e modelli/ (CC0)
migrazioni/           file SQL numerati, applicati in ordine una volta sola
equivalenze_opere.toml  equivalenze tra ID opere: stessa categoria, grado G ≥ (Linee guida ANAC n. 1, non vincolanti:
                        prevale il disciplinare; ID e gradi dalla tavola Z-1 del DM 17/06/2016)
prezzi_modelli.toml   prezzi e limiti del piano gratuito, con la data di verifica
tests/                pytest; dati/ contiene risposte TED reali salvate
```

### Database e rettifiche

- `bandi` ha un record per ogni avviso (chiave unica `fonte + id_fonte`): rilanciare la ricerca non crea doppioni,
  e se un avviso torna con dati diversi la riga si aggiorna (impronta del contenuto).
- Su TED una **rettifica** è un avviso nuovo con lo stesso `procedure-identifier` e
  `change-notice-version-identifier` che punta all'avviso modificato (esempio reale in `tests/dati/ted_rettifica.json`).
  Si salva come riga nuova; il bando mostrato è l'ultima versione (vista `bandi_correnti`), così un bando scartato
  per "poco tempo" torna a passare dopo una proroga.
- RLS attivo su tutte le tabelle: l'API pubblica di Supabase non le vede; il backend si collega come proprietario.

### Triage

- Solo sui bandi che passano il filtro. Output `{pertinente, motivo, confidenza}` con `response_format` json_schema
  strict, temperatura 0, al massimo 160 token; poi validazione Pydantic. Risposta non valida: un nuovo tentativo,
  poi "da valutare". Un bando già valutato con lo stesso modello e la stessa versione del prompt non si rivaluta.

### Schede col piano gratuito

- Prima i modelli Flash, una richiesta per scheda e per modello a ogni giro; sui 503 attese di 5, 10 e 20 minuti
  entro un'ora; su 429 quel modello si ferma per la giornata. Mai oltre 15 richieste su 20 al giorno per modello,
  contando anche i 503. Il giorno della quota comincia a mezzanotte del Pacifico (09:00 in Italia).
- Flash Lite come ripiego: scheda di **qualità ridotta**, mai un "Posso partecipare" pulito, pulsante
  "Rifai con il modello principale".

### Requisiti

- Servizi analoghi: somma dei servizi nel periodo (10 anni se non indicato) per l'ID richiesto o equivalente,
  pesati per la quota dello studio nei raggruppamenti; servizi di punta: i migliori N, o il servizio unico se ammesso,
  o ciascun servizio sopra soglia quando il disciplinare lo chiede.
- Requisito senza ID opera: si valuta il caso più favorevole (tutti i servizi con le prestazioni ammesse); se non
  basta nemmeno così è 🔴, altrimenti 🟡.
- Regola del disciplinare sulle equivalenze: "grado di complessità almeno pari" senza restrizioni coincide con la
  regola generale (🟢 con nota); con restrizioni (stessa destinazione, stesso ID) le equivalenze restano 🟡.

---

## In English (summary)

An agent for Italian engineering and architecture firms: every morning it searches public tenders on TED, filters
them in code against the firm's profile (CPV, regions, lot value, deadline), runs a quick relevance check with a
local 4B model (LM Studio), reads the tender specifications with Gemini Flash into a structured, page-cited form
whose citations are verified against the PDF text in code, and then computes in code whether the firm meets the
requirements (turnover, similar works by DM 17/06/2016 category, key projects), alone or in a joint bid, with the
exact shortfall. A person makes and records the decision; deadlines go to a schedule. Design principles: the AI
proposes, code calculates, the person decides; "to be verified" rather than false greens; free API tier handled
with a queue and daily caps; no changes to the operating system. Tested on real tenders: 0 relevant tenders
missed by triage, 30/30 specification data points correct with 0 invented, 270 automated tests. The home page is an isometric 3D
campus (Three.js, served locally, CC0 Kenney models recoloured in code) where each building is a department showing
its real status from the database. A demo mode
(`gare.carica_demo` + `Avvia_demo.bat`) runs on stable sample data with every external call blocked.
