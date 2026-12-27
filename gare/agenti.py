"""Gli agenti degli uffici (compito 10): UN SOLO posto dove sono definiti.

Ogni agente è una funzione del sistema. Per aggiungerne uno (es. gli agenti di Email quando il reparto arriva) basta
una riga qui, con una regola di stato già esistente o una nuova in cruscotto_dati.stati_agenti; pannello e scena 3D
leggono questa configurazione e non cambiano.

    ufficio      edificio del campus in cui lavora (le chiavi di cruscotto_dati.stati_reparti)
    regola       come si calcola lo stato (cruscotto_dati.REGOLE_AGENTI)
    pagina       scheda del cruscotto aperta dal pulsante del pannello (None = nessuna)
    personaggio  indice del personaggio in vetrina/modelli/catalogo.json
    spesa        compiti di chiamate_api da sommare nella spesa API (vuoto = la funzione non usa API)
    attivo       False = visibile ma grigio e non cliccabile ("in arrivo")
"""
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Agente:
    chiave: str
    ufficio: str
    nome: str
    funzione: str
    regola: str
    pagina: str | None
    personaggio: int
    spesa: tuple[str, ...] = ()
    attivo: bool = True

    def come_dict(self) -> dict:
        d = asdict(self)
        d["spesa"] = list(self.spesa)
        return d


AGENTI: tuple[Agente, ...] = (
    Agente("ricercatore", "gare", "Ricercatore", "ricerca su TED e filtro", "ricerca", "Riepilogo", 0),
    Agente("valutatore", "gare", "Valutatore", "valutazione rapida col modello locale", "triage", "Risultati", 1),
    Agente("raccoglitore", "gare", "Raccoglitore", "documenti di gara dai portali pubblici", "raccolta", "Riepilogo", 3),
    Agente("lettore", "schede", "Lettore", "scheda del disciplinare", "scheda", "Risultati", 2,
           spesa=("scheda_disciplinare",)),
    Agente("verificatore", "schede", "Verificatore", "requisiti dello studio", "requisiti", "Risultati", 3),
    Agente("relatore", "schede", "Relatore", "sintesi dei requisiti", "sintesi", "Risultati", 0, spesa=("sintesi",)),
    Agente("archivista", "scadenziario", "Archivista", "decisioni", "decisioni", "Risultati", 1),
    Agente("segretario", "scadenziario", "Segretario", "scadenze", "scadenze", "Scadenziario", 2),
    # compito 17, blocco 3: l'Archivio dello studio (documenti, campi, scadenze), tutto in locale
    Agente("bibliotecario", "archivio_studio", "Bibliotecario", "documenti dello studio e ricerca", "studio_indice",
           None, 2),
    Agente("estrattore", "archivio_studio", "Estrattore", "campi proposti dal modello locale", "studio_estrazione",
           None, 1),
    Agente("custode", "archivio_studio", "Custode delle scadenze", "DURC, polizze, iscrizioni", "studio_scadenze",
           None, 0),
    # compito 17, blocco 4: l'Ufficio Redazione (bozze in DOCX, solo codice e dati confermati)
    Agente("compilatore", "redazione", "Compilatore della domanda", "domanda e dichiarazioni", "redazione", None, 3),
    Agente("dgue", "redazione", "Compilatore del DGUE", "DGUE, parti II-VI", "redazione", None, 1),
    Agente("economica", "redazione", "Contabile dell'offerta", "garanzia e offerta economica", "redazione", None, 2),
    Agente("tecnica", "redazione", "Progettista dell'offerta", "struttura dell'offerta tecnica", "redazione", None, 0),
    Agente("lettura", "email", "Lettura", "lettura delle email", "in_arrivo", None, 3, attivo=False),
    Agente("scrittura", "email", "Scrittura", "bozze delle risposte", "in_arrivo", None, 0, attivo=False),
    Agente("invio", "email", "Invio", "invio delle email", "in_arrivo", None, 1, attivo=False),
)

# uffici in cui si entra (Contabilità resta chiusa: nessun interno)
UFFICI = {"gare": "Gare", "schede": "Schede", "scadenziario": "Scadenziario",
          "archivio_studio": "Archivio dello studio", "redazione": "Ufficio Redazione", "email": "Email"}


def per_chiave(chiave: str) -> Agente | None:
    return next((a for a in AGENTI if a.chiave == chiave), None)
