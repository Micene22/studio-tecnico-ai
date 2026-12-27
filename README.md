# Gestionale gare per studi di ingegneria e architettura

Un agente che ogni mattina cerca le gare pubbliche di servizi di ingegneria e architettura, scarta quelle fuori
profilo, raccoglie i documenti di gara dalle pagine pubbliche, legge il disciplinare delle gare interessanti e dice
allo studio se ha i requisiti per partecipare, da solo o in raggruppamento. Per le gare scelte prepara la checklist
dei documenti con le scadenze e raccoglie tutto il fascicolo in un unico archivio.
**L'AI propone, il codice calcola, la persona decide.**

![Vista 3D in modalità demo: il campus dei reparti, il podio delle gare e la bacheca](docs/img/07_gioco_bacheca.jpg)

> Codice pubblicato solo da leggere: tutti i diritti riservati (vedi [LICENSE](LICENSE)). Le schermate sono della
> modalità demo, con uno studio fittizio e avvisi TED pubblici.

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
    T --> RA["Raccoglitore<br/>documenti dalle pagine pubbliche<br/>PDF · ZIP · DOCX · XLSX · P7M"]
    RA --> S["Scheda del disciplinare<br/>Gemini Flash via API<br/>output strutturato con citazioni"]
    S --> V["Citazioni verificate<br/>sul testo del PDF<br/>(codice)"]
    V --> R["Requisiti in codice<br/>contro il profilo dello studio<br/>🟢 🟡 🔴"]
    R --> D["Decisione della persona<br/>Partecipo · Da approfondire · Scarto"]
    D --> RE["Ufficio Redazione<br/>bozze DOCX dai dati confermati<br/>BOZZA - NON INVIARE"]
    RE --> Z
    D --> SC["Scadenziario e checklist<br/>chiarimenti · sopralluogo · offerta · documenti"]
    SC --> Z["Fascicolo ZIP<br/>con indice e impronte"]
```

Tutto finisce su Postgres (Supabase): ogni avviso con le sue rettifiche, ogni esito del filtro, ogni raccolta di
documenti, ogni chiamata alle API con token e costo, ogni scheda, ogni decisione e ogni spunta della checklist con lo
storico. Il gestionale gira solo in locale: un server Streamlit che serve anche la vista 3D e la sua API.

| Passo | Chi lo fa | Perché |
|---|---|---|
| Ricerca e filtro | codice | regole certe (CPV, regioni, fascia d'importo per lotto, giorni alla scadenza): nessun motivo di usare un modello |
| Triage | modello locale (4B, GPU da 12 GB) | decine di avvisi al giorno, testo breve: gratis, in casa, veloce |
| Raccolta dei documenti | codice | solo pagine pubbliche, robots.txt rispettato; login, SPID o CAPTCHA: la gara passa a «da caricare a mano» |
| Scheda del disciplinare | modello via API (Gemini Flash) | 60-100 pagine, tabelle, lotti: serve un modello grande; output con schema Pydantic |
| Verifica delle citazioni | codice | ogni dato della scheda porta pagina e frase: il codice la cerca nel PDF |
| Calcoli e requisiti | codice | somme, coefficienti, equivalenze tra ID opere, periodi: mai affidati al modello |
| Sintesi in italiano | modello via API, ibrida | il modello vede solo i requisiti pubblici della gara e scrive frasi con segnaposti; i numeri dello studio li mette il codice |
| Checklist e fascicolo | codice | date calcolate dalla scheda e da TED, voci a mano, ZIP con indice e SHA-256 |
| Archivio dello studio | codice + modello locale | visure, CV, certificati, polizze: il modello locale propone i campi, la persona li conferma; tutto resta sul PC |
| Bozze della Domanda | codice | domanda, dichiarazioni, DGUE, garanzia e offerta, struttura della tecnica: solo dati confermati, quello che manca resta vuoto e segnalato |
| Decisione | persona | firma, responsabilità, conoscenza dello studio |

## La vista 3D

L'interfaccia principale (`/gioco`) è un piccolo campus isometrico in Three.js: ogni edificio è un reparto e i colori
sono gli stati veri letti dal database e dai log dei giri, gli stessi numeri della vista classica.

- **Reparti:** Gare (ricerca e triage), Schede (lettura dei disciplinari), Scadenziario, Archivio dello studio (documenti e
  campi da confermare) e Ufficio Redazione (bozze della Domanda); Email e Contabilità restano grigi, "in arrivo". Dentro ogni edificio un ufficio con un agente per funzione: lavora alla scrivania solo
  quando quella funzione lavora davvero, aspetta in piedi quando è ferma, mostra un "!" quando è in errore.
- **Podio:** le tre gare migliori su oro, argento e bronzo, con il tabellone delle altre e quello «da leggere».
- **Bacheca, Calendario, Cantiere e Archivio:** il riepilogo dei giri con gli avvisi, le scadenze in arrivo, un lotto
  in costruzione per ogni gara in Partecipo, l'archivio di tutte le gare con ricerca e filtri.
- **Fascicolo della gara:** si apre con un clic e ha le schede Gara, Scheda, Requisiti, Checklist, Sintesi, Versioni e
  Fascicolo. Da qui si decide, si caricano documenti, si spunta la checklist, si preparano le bozze e si scarica lo ZIP.
- **Pannelli:** agenti e log dei giri, chiave e modelli, impostazioni e tetti di spesa, profilo dello studio e
  curriculum (con controllo campo per campo e copia del file precedente), pulsante «Avvia ora».
- **Tutto in locale:** Three.js 0.187.0 è copiato in `vetrina/vendor/` (versione e sha256 in `VERSIONE.md`), nessun CDN.
  I modelli vengono dai kit CC0 di **Kenney** (elenco in `vetrina/modelli/LICENZE.md`), ricolorati in codice; il
  resto (tempio delle Schede, gru, ponteggi, terreno) è fatto in codice. Senza WebGL c'è un ripiego 2D.
- **Protezioni dell'API locale:** token di sessione nella pagina, controllo di Host e Origin, azioni che spendono
  quota solo con conferma.

La vista classica (Streamlit) resta su `/` con le stesse funzioni in forma di tabelle.

| | |
|---|---|
| ![Checklist](docs/img/08_gioco_checklist.jpg) | ![Fascicolo ZIP](docs/img/09_gioco_fascicolo_zip.jpg) |
| Checklist della gara: documenti e scadenze dalla scheda, con la pagina di origine | Fascicolo completo in uno ZIP, con indice in PDF |

## Le scelte di progetto

- **L'AI propone, il codice calcola, la persona decide.** Il modello legge e compila schede strutturate; ogni numero
  che conta (base di gara, fatturato richiesto, somme dei servizi, mancanti, date della checklist) lo calcola il
  codice, con test.
- **Locale dove basta, API dove serve.** Il triage gira su un modello da 4B in LM Studio; il router (`router_llm.py`)
  sceglie locale o API per compito e per profilo hardware (`solo_api`, `base`, `standard`, `dati_in_casa`).
  Se LM Studio è spento i bandi restano "da valutare": nessun passaggio automatico alle API.
- **I dati dello studio non escono.** Curriculum e profilo dello studio non vanno mai alle API esterne: la sintesi è
  ibrida (il modello scrive frasi con segnaposti partendo dai requisiti pubblici, il codice inserisce i numeri e
  scarta la risposta se aggiunge requisiti o numeri). I documenti riservati (presi dietro un login) si salvano ma non
  vanno alle API sul piano gratuito e non hanno la scheda automatica.
- **Controlli contro i dati inventati.** Ogni dato della scheda ha documento, pagina e citazione letterale; il codice
  verifica la citazione sul testo estratto dal PDF (anche le citazioni abbreviate con "...", pezzo per pezzo) e
  mette in evidenza quelle non trovate.
- **"Da verificare" invece di falsi verdi.** Il semaforo è verde solo quando il codice è sicuro. Un'equivalenza tra
  ID opere incerta, una prestazione non riconosciuta, un anno al limite del periodo o una scheda fatta con un
  modello di ripiego danno 🟡. Il 🔴 arriva solo quando nemmeno l'interpretazione più favorevole basta, e indica
  quanto manca ("servono 4.991.646,50 € di servizi"): è la cifra da chiedere a un mandante.
- **Bozze che non si possono scambiare per documenti pronti.** Ogni pagina porta «BOZZA - NON INVIARE» e ogni documento
  si apre con «Campi da controllare». Le dichiarazioni sui motivi di esclusione restano «da dichiarare», il ribasso lo
  scrive solo la persona. La garanzia provvisoria si calcola con la percentuale e la base della scheda; se il conto non
  torna con l'importo del disciplinare, il campo resta vuoto. Rigenerare crea una versione nuova. Il modello della
  stazione appaltante, se c'è, resta com'è nel fascicolo: le bozze sono una traccia interna.
- **Raccoglitore educato.** Solo pagine pubbliche, una richiesta alla volta per sito, robots.txt rispettato, nome
  client generico. Moduli per i portali più comuni (generico, TuttoGare, Tendering, piattaforme regionali, Regione
  Lazio). I file si riconoscono dal contenuto, non dall'estensione: Word ed Excel con macro si rifiutano, gli ZIP
  hanno limiti di dimensione e di rapporto di compressione (uno ZIP dentro uno ZIP si apre per un solo livello), le
  buste `.p7m` si aprono e il documento estratto porta la nota «firma non verificata»: il programma non verifica le
  firme digitali.
- **Piano gratuito, con coda e sonda.** Le schede usano il piano gratuito di Gemini (pochi tentativi al giorno per
  modello, 503 frequenti, e Google conta anche le richieste fallite). Per questo c'è una coda con attese crescenti,
  un tetto prudente al giorno e una "sonda": per ogni modello prima una sola scheda, la più urgente; se va, le altre
  una alla volta fino al primo 503. Se serve si ripiega su Flash Lite, con la scheda marcata "qualità ridotta" e da
  rifare. Ogni chiamata è registrata con il costo equivalente a pagamento.
- **Nessuna modifica al sistema.** Niente Utilità di pianificazione, servizi, registro, PATH o avvio automatico:
  i giri delle 06:00 e delle 22:00 li fa un pianificatore interno che vive nella finestra di `Avvia_gestionale.bat`.
  La chiave API sta in un file del progetto escluso da git. Cancellando la cartella si cancella tutto.
- **Storico, mai cancellazioni.** Le rettifiche TED sono nuove versioni della stessa procedura; una decisione
  cambiata è una riga nuova; una scheda rifatta lascia la precedente come "sostituita"; le spunte della checklist
  hanno chi e quando. Il gestionale segnala le proroghe arrivate dopo una decisione.

## I numeri dei collaudi

Collaudi fatti su gare reali, con i giudizi e i controlli fatti a mano da una persona sui documenti originali.

| Collaudo | Risultato |
|---|---|
| Triage locale (Qwen3 4B) su 20 avvisi reali giudicati a mano | 9/9 gare pertinenti trovate, **0 falsi negativi**; 15/20 in accordo, i 5 errori sono tutti falsi positivi (li ferma la persona). Criterio scelto: nessuna gara buona persa |
| Schede del disciplinare (Gemini 3.6 Flash) su 3 disciplinari reali | **30/30 dati corretti** rispetto al PDF, **0 inventati**; citazioni verificate in codice; 50-95 secondi e 0,08-0,15 € equivalenti per scheda (0 € reali col piano gratuito) |
| Requisiti dello studio su 3 gare (6 lotti) | numeri ricontrollati a mano requisito per requisito (fatturato, servizi analoghi e di punta, mancanti) |
| Test automatici | 846 test pytest, senza rete né modelli (risposte TED reali salvate, modelli e portali simulati, firme `.p7m` generate nel test con un certificato di prova) |

## Sviluppi futuri

- **Domanda e dichiarazioni:** compilare i campi dei moduli PDF della stazione appaltante (anche in sovrapposizione) e
  un foglio di compilazione.
- **DGUE:** esportazione in XML ESPD.
- **Garanzia:** riduzioni per certificazioni e casi particolari.
- **Offerta tecnica:** testi proposti dal modello locale, con il confronto fra 4B e 8B.
- **Reparti Email e Contabilità.**

## La vista classica

| | |
|---|---|
| ![Riepilogo](docs/img/01_riepilogo.png) | ![Risultati](docs/img/02_risultati.png) |
| Stato dei servizi, ultima ricerca, decisioni, spesa API | Gare filtrate con giudizio del modello e decisione |
| ![Scheda e requisiti](docs/img/03_scheda_e_requisiti.png) | ![Requisiti in raggruppamento](docs/img/04_requisiti_raggruppamento.png) |
| Scheda del disciplinare, sintesi e semaforo dei requisiti | Lotti per cui serve un raggruppamento, con il mancante |
| ![Decisione](docs/img/05_decisione.png) | ![Scadenziario](docs/img/06_scadenziario.png) |
| Decisione della persona, con lo storico | Scadenze di chiarimenti, sopralluogo e offerta |

## Avvio

Serve Windows, Python 3.12 e un database Postgres (Supabase va bene: Connect → Session pooler). Le tabelle si
creano da sole al primo avvio dei comandi (migrazioni in `migrazioni/`, applicate una volta sola).

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env                                # DATABASE_URL e DB_PASSWORD
copy profilo_studio.example.toml profilo_studio.toml  # poi si completa dal pannello «Studio» della vista 3D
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
quota. Le copie dei documenti di gara della demo (`demo/documenti/`, decine di MB) non sono nel repository: senza,
il fascicolo ZIP della demo lo dice nell'indice. Ricaricando lo schema si torna ai dati di partenza.

### Uso reale

Doppio clic su **`Avvia_gestionale.bat`**: apre la vista 3D (http://localhost:8501/gioco) e il pianificatore dei
giri (06:00 ricerca, triage, raccolta e schede; 22:00 solo schede; il giro saltato parte appena si apre). Chiudendo la
finestra si ferma tutto. La vista classica resta su http://localhost:8501 (pulsante «Vista classica» nella barra).
La chiave di Gemini si inserisce dall'icona «Chiavi» della vista 3D e resta solo in `.cruscotto/segreti.json`.

```powershell
.venv\Scripts\python -m gare.cerca --giorni 7 --salva --valuta          # ricerca, filtro e triage a mano
.venv\Scripts\python -m gare.raccoglitore                               # raccolta dei documenti delle gare nuove
.venv\Scripts\python -m gare.coda_schede                                # elabora la coda delle schede
.venv\Scripts\python -m gare.valuta_requisiti 795324-2026 --sintesi     # requisiti e sintesi da terminale
```

### Test

```powershell
.venv\Scripts\python -m pytest -q
```

## Come cancellare tutto

1. Chiudere la finestra del gestionale e cancellare la cartella del progetto: dentro ci sono codice, ambiente Python
   (`.venv`), impostazioni e chiave API (`.cruscotto/`), profilo dello studio, documenti scaricati (`dati/`), log
   (`logs/`) e dati demo.
2. Nel database: `DROP SCHEMA demo CASCADE;` per la demo; per i dati veri, eliminare il progetto Supabase.
3. Fuori dalla cartella restano solo, se installati: LM Studio con i suoi modelli (`%USERPROFILE%\.lmstudio`) e la
   cache di pip (`pip cache purge`). Nessuna attività pianificata, servizio, voce di registro o variabile di sistema.

---

## Dettagli tecnici

### Struttura

```
gestionale.py         un solo server: vista classica (/), vista 3D (/gioco) e la sua API (/api/...)
cruscotto.py          pagine della vista classica (Streamlit)
gare/
  fonti/ted.py        client TED: query, pagine, conversione degli avvisi (eForms) in Bando
  filtro.py           filtro in codice, con il motivo di ogni scarto (e gli avvisi che non scartano)
  router_llm.py       quale modello (locale o API) per ogni compito e profilo hardware
  triage.py           valutazione rapida: pertinente sì/no, motivo, confidenza (json_schema strict)
  raccoglitore/       raccolta dei documenti: rete educata, moduli per portale, file controllati dal contenuto,
                      ZIP e buste .p7m, riconoscimento del disciplinare
  documenti.py        testo dei PDF per pagina e verifica delle citazioni
  scheda_gara.py      schema Pydantic della scheda (requisiti per lotto, termini, adempimenti, voci accessorie)
  scheda.py           scheda del disciplinare via API; calcoli.py: totali e controlli in codice
  coda_schede.py      coda col piano gratuito: attese, sonda, tetto giornaliero, ripiego
  curriculum.py       curriculum dello studio (fatturato, organico, servizi svolti per ID opera)
  profilo_studio.py   profilo e curriculum scritti dalla vista 3D, con controllo e copia del precedente
  requisiti.py        confronto dei requisiti: fatturato, servizi analoghi e di punta, equivalenze, personale
  sintesi.py, sintesi_ibrida.py   sintesi in italiano con il controllo dei numeri; ibrida senza dati dello studio
  decisioni.py        decisioni della persona con lo storico; scadenziario.py: scadenze e proroghe
  checklist.py        checklist della domanda: voci dalla scheda, voci a mano, spunte con chi e quando
  fascicolo_zip.py    fascicolo della gara in ZIP: documenti, scheda, requisiti, decisioni, checklist, indice
  studio/             archivio dello studio, solo in locale: indice, ricerca, campi proposti e confermati, scadenze
  redazione/          Ufficio Redazione: bozze DOCX di domanda, dichiarazioni, DGUE, garanzia e offerta, tecnica
  gioco_api.py        API della vista 3D (stesse funzioni della vista classica, rotte protette)
  agenti.py           gli agenti degli uffici, definiti in un solo posto
  pianificatore.py    giri automatici dentro la finestra del gestionale (nessuna modifica al sistema)
  avvio_manuale.py    pulsante «Avvia ora», con lo stesso lucchetto del pianificatore
  segreti.py          la chiave API: file del progetto, mai nel codice, nei log o nel database
  impostazioni.py     impostazioni locali (tetti di spesa, piano, modelli), escluse da git
  demo.py, carica_demo.py   modalità demo e dati demo stabili
  prompt/             prompt versionati (la versione si salva con ogni risultato)
vetrina/              vista 3D: gioco.html/js, scena, mondo, podio, luoghi, uffici; vendor/ e modelli/ (CC0)
migrazioni/           file SQL numerati, applicati in ordine una volta sola
equivalenze_opere.toml  equivalenze tra ID opere: stessa categoria, grado G ≥ (Linee guida ANAC n. 1, non vincolanti:
                        prevale il disciplinare; ID e gradi dalla tavola Z-1 del DM 17/06/2016)
prezzi_modelli.toml   prezzi e limiti del piano gratuito, con la data di verifica
tests/                pytest; dati/ contiene risposte TED reali salvate e risposte di prova dell'API
```

### Database e rettifiche

- `bandi` ha un record per ogni avviso (chiave unica `fonte + id_fonte`): rilanciare la ricerca non crea doppioni,
  e se un avviso torna con dati diversi la riga si aggiorna (impronta del contenuto).
- Su TED una **rettifica** è un avviso nuovo con lo stesso `procedure-identifier` e
  `change-notice-version-identifier` che punta all'avviso modificato (esempio reale in `tests/dati/ted_rettifica.json`).
  Si salva come riga nuova; il bando mostrato è l'ultima versione (vista `bandi_correnti`), così un bando scartato
  per "poco tempo" torna a passare dopo una proroga. Se una rettifica sposta la data dell'offerta dopo la scheda,
  scadenziario e checklist usano la data di TED.
- RLS attivo su tutte le tabelle: l'API pubblica di Supabase non le vede; il backend si collega come proprietario.

### Triage

- Solo sui bandi che passano il filtro. Output `{pertinente, motivo, confidenza}` con `response_format` json_schema
  strict, temperatura 0, al massimo 160 token; poi validazione Pydantic. Risposta non valida: un nuovo tentativo,
  poi "da valutare". Un bando già valutato con lo stesso modello e la stessa versione del prompt non si rivaluta.

### Schede col piano gratuito

- Prima i modelli Flash, una richiesta per scheda e per modello a ogni giro; sui 503 attese crescenti entro un'ora;
  su 429 quel modello si ferma per la giornata. Il tetto giornaliero conta anche i 503. Il giorno della quota
  comincia a mezzanotte del Pacifico (09:00 in Italia).
- Flash Lite come ripiego: scheda di **qualità ridotta**, mai un "Posso partecipare" pulito, pulsante
  "Rifai con il modello principale". Una scheda completa chiude i tentativi falliti precedenti della stessa gara.
- Lo schema della scheda è tenuto piccolo di proposito: il servizio rifiuta gli schemi con troppe alternative
  ("too many states"), e il modello di ripiego ha il limite più basso. Per questo gli adempimenti (PassOE, contributo
  ANAC, firma digitale) sono un elenco di voci `{tipo, testo, fonte}` e l'importo del contributo sta nel testo.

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

An agent for Italian engineering and architecture firms. Every morning it searches public tenders on TED, filters
them in code against the firm's profile (CPV, regions, lot value, deadline), runs a quick relevance check with a
local 4B model (LM Studio), and collects the tender documents from public pages only (robots.txt respected, no
logins; files checked by content, ZIP and signed `.p7m` envelopes opened). It reads the tender specifications with
Gemini Flash into a structured, page-cited form whose citations are verified against the PDF text in code, then
computes in code whether the firm meets the requirements (turnover, similar works by DM 17/06/2016 category, key
projects), alone or in a joint bid, with the exact shortfall. The firm's CV and profile never leave the machine: the
written summary is hybrid, with the model writing placeholders and code filling in the numbers. A person makes and
records the decision; deadlines go to a schedule and a document checklist, and the whole tender file can be
downloaded as a ZIP with a PDF index and SHA-256 fingerprints. The main interface is an isometric 3D campus
(Three.js, served locally, CC0 Kenney models recoloured in code) where each building is a department showing its
real status. Design principles: the AI proposes, code calculates, the person decides; "to be verified" rather than
false greens; free API tier handled with a queue and daily caps; no changes to the operating system. Tested on real
tenders: 0 relevant tenders missed by triage, 30/30 specification data points correct with 0 invented, 846
automated tests. A demo mode (`gare.carica_demo` + `Avvia_demo.bat`) runs on stable sample data with every external
call blocked. Source available for reading only: all rights reserved.
