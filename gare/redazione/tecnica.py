"""4d: offerta tecnica, solo la struttura. Un capitolo per ogni criterio della scheda, con i punti, la pagina del
disciplinare e una scaletta di cosa scrivere. La scaletta sono domande fisse, scelte dal codice sulle parole del criterio:
nessun testo generato, nessun modello."""
import re

from gare.redazione.contesto import Contesto, fonte, valore
from gare.redazione.documento import VUOTO, Bozza
from gare.redazione.domanda import TRACCIA, dati_gara, nuova

GENERICA = ["Che cosa chiede il criterio, con le parole del disciplinare", "Che cosa propone lo studio, in concreto",
            "Come lo dimostra: esempi, numeri, tabelle, schemi", "Qual è il vantaggio per la stazione appaltante"]
# (parole nel criterio, scaletta): vale la prima riga che corrisponde
SCALETTE = [
    (r"parit[àa]|genere|conciliazione", ["Misure già adottate dallo studio, con le prove", "Impegni per questo servizio: chi, che cosa, entro quando",
                                         "Come si controlla che gli impegni siano rispettati"]),
    (r"gestione informativa|\bbim\b|modello informativo|cobie|openbim", [
        "Punti del capitolato informativo a cui si risponde, uno per uno", "Ruoli della gestione informativa e persone",
        "Software, hardware e formati di scambio", "Ambiente di condivisione dei dati e controlli sui modelli",
        "Che cosa resta alla stazione appaltante a fine servizio"]),
    (r"criteri ambientali|\bcam\b|ambiental|sostenib|energetic", ["Criteri ambientali che si migliorano, uno per uno", "Soluzione proposta e risultato atteso",
                                                                  "Come si verifica il risultato (calcoli, schede, certificati)"]),
    (r"manutenzione|ciclo di vita|costo globale", ["Scelte che riducono i costi di gestione", "Confronto fra le alternative, con le ipotesi del calcolo",
                                                   "Piano di manutenzione e durata attesa"]),
    (r"gruppo di (?:lavoro|progettazione)|profili|curricul|organigramma", [
        "Organigramma: chi fa che cosa", "Per ogni persona: titolo, albo, esperienza attinente", "Come si coordinano le discipline",
        "Sostituzioni e continuità"]),
    (r"servizi (?:svolti|analoghi|affini)|esperienza|professionalit", [
        "Servizi scelti e perché sono affini all'opera", "Per ogni servizio: committente, importo, ID opera, prestazioni, periodo",
        "Risultati e soluzioni riutilizzabili qui", "Certificati di buona esecuzione da allegare"]),
    (r"metodolog|organizzazione del servizio|modalit[àa] di (?:esecuzione|svolgimento)|cronoprogramma|tempi", [
        "Fasi del servizio, con attività e risultati di ogni fase", "Controlli di qualità: chi, quando, su che cosa",
        "Risorse, attrezzature e strumenti", "Rapporti con la stazione appaltante e gli enti", "Tempi e rischi, con le contromisure"]),
]
TABELLARE = ["Punteggio fisso se il requisito c'è: conta la prova o l'impegno, non la descrizione", "Certificato, documento o dichiarazione da allegare, valido alla scadenza dell'offerta",
             "In raggruppamento: chi deve possederlo secondo il disciplinare"]


def scaletta(criterio: dict) -> list[str]:
    if str(criterio.get("tipo") or "").lower().startswith(("tabellar", "on/off", "on-off")):
        return TABELLARE
    testo = str(criterio.get("descrizione") or "").lower()
    return next((righe for parole, righe in SCALETTE if re.search(parole, testo)), GENERICA)


def _punti(v) -> str:
    return "" if v is None else f"{v:g}".replace(".", ",")


def struttura_tecnica(c: Contesto) -> bytes:
    b = nuova(c, "Offerta tecnica - struttura", TRACCIA)
    b.nota("Solo la struttura: i testi li scrive la persona. La scaletta è una traccia fissa del programma, non viene dal disciplinare.")
    b.titolo("La gara")
    dati_gara(b, c)
    v = c.scheda.get("valutazione") or {}
    criteri = v.get("subcriteri") or []
    b.titolo("I punteggi")
    soglia = c.s("valutazione", "soglia_sbarramento")
    b.campi("Punteggi", [c.riga("Punti dell'offerta tecnica", "valutazione", "punti_tecnica", forma=_punti)]
            + ([c.riga("Soglia di sbarramento", "valutazione", "soglia_sbarramento", forma=_punti)] if valore(soglia) is not None else []))
    b.segnala("Offerta tecnica: controllare sul disciplinare i limiti di pagine, formato e allegati (non sono nella scheda)")
    if not criteri:
        b.campi("Criteri", [("Criteri di valutazione", None, "")])
        b.firma()
        return b.byte()
    totale, attesi = sum(x.get("punti") or 0 for x in criteri), valore(c.s("valutazione", "punti_tecnica"))
    if any(x.get("punti") is None for x in criteri):
        b.segnala("Criteri: per alcuni mancano i punti, controllare sul disciplinare")
    elif attesi is not None and abs(totale - attesi) > 0.01:
        b.segnala(f"Criteri: la somma dei punti è {_punti(totale)}, il disciplinare ne indica {_punti(attesi)}. Forse manca un criterio")
    b.tabella(["Criterio", "Descrizione", "Punti", "Tipo", "Da dove viene"],
              [[x.get("codice"), x.get("descrizione"), _punti(x.get("punti")) or VUOTO, x.get("tipo"), fonte(x)] for x in criteri])
    b.nota("Prima i criteri che valgono di più: " + ", ".join(
        f"{x.get('codice')} ({_punti(x.get('punti'))})" for x in sorted(criteri, key=lambda x: -(x.get("punti") or 0))[:5]) + ".")
    b.titolo("I capitoli")
    for x in criteri:
        b.titolo(f"{x.get('codice') or ''} {x.get('descrizione') or ''}".strip(), 2)
        b.nota(f"Punti: {_punti(x.get('punti')) or 'da controllare'} · {x.get('tipo') or 'tipo non indicato'} · {fonte(x)}")
        b.punti(scaletta(x))
        b.testo(f"Testo: {VUOTO}")
    b.segnala(f"Capitoli da scrivere: {len(criteri)}")
    b.firma()
    return b.byte()
