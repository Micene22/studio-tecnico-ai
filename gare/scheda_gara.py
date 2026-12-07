"""SchedaGara: cosa l'LLM estrae dal disciplinare. Ogni dato porta la sua fonte (documento, pagina, citazione).

Le descrizioni dei campi sono istruzioni per il modello: diventano lo schema JSON dell'output strutturato.
Regola: dato assente nel testo -> valore null. Mai inventare. I totali e i confronti li fa il codice (calcoli.py).
"""
from typing import Literal

from pydantic import BaseModel, Field

_NULL = "null se il dato non è nel testo: non dedurlo e non inventarlo"


class Fonte(BaseModel):
    documento: str = Field(description="lettera del documento, come nel segnaposto [Documento X – Pagina N]")
    pagina: int = Field(description="numero N del segnaposto [Documento X – Pagina N] della pagina che contiene il dato")
    citazione: str = Field(description="frase copiata ALLA LETTERA dalla pagina, che contiene il dato; al massimo 25 parole")


class Testo(BaseModel):
    valore: str | None = Field(description=f"il dato, in breve; {_NULL}")
    fonte: Fonte | None = Field(description="null solo se valore è null")


class Numero(BaseModel):
    valore: float | None = Field(description=f"numero senza separatori delle migliaia (1234567.89); {_NULL}")
    fonte: Fonte | None = Field(description="null solo se valore è null")


class SiNo(BaseModel):
    valore: bool | None = Field(description=f"true/false; {_NULL}")
    fonte: Fonte | None = Field(description="null solo se valore è null")


class Data(BaseModel):
    valore: str | None = Field(description=f"data 'AAAA-MM-GG' oppure data e ora 'AAAA-MM-GG HH:MM'; {_NULL}")
    fonte: Fonte | None = Field(description="null solo se valore è null")


class Voce(BaseModel):
    testo: str = Field(description="in una frase")
    fonte: Fonte


class VoceImporto(BaseModel):
    descrizione: str = Field(description="es. 'attività di supporto (indagini e rilievi)', 'opzione di proroga', 'rinnovo'")
    importo: float | None = Field(description="euro, come scritto nel testo")
    fonte: Fonte


class Lotto(BaseModel):
    numero: str = Field(description="es. '1'; '1' se la gara non è divisa in lotti")
    descrizione: str | None
    importo_servizio: Numero = Field(
        description="importo a base di gara del SERVIZIO (corrispettivo/onorario), in euro, al netto di IVA e oneri. "
                    "NON l'importo dei lavori. Senza le voci accessorie elencate a parte")
    voci_accessorie: list[VoceImporto] = Field(
        description="importi scritti A PARTE rispetto al corrispettivo principale: attività di supporto, indagini, "
                    "opzioni, rinnovi, proroghe. Lista vuota se non ce ne sono")
    cig: Testo


class IdOpera(BaseModel):
    lotto: str | None = Field(description="numero del lotto; null se la gara ha un solo lotto")
    codice: str = Field(description="ID opere del DM 17/06/2016, es. 'E.20', 'S.03', 'IA.02', 'V.02'")
    categoria: str | None = Field(description="es. 'Edilizia', 'Strutture', 'Impianti', 'Infrastrutture per la mobilità'")
    destinazione: str | None = Field(description="destinazione funzionale dell'opera, come scritta nel testo")
    grado_complessita: float | None = Field(description="grado di complessità G, es. 0.95")
    importo_lavori: float | None = Field(description="importo delle OPERE (lavori) per questo ID, in euro. NON l'onorario")
    fonte: Fonte


class ServizioRichiesto(BaseModel):
    tipo: Literal["analoghi", "di_punta"] = Field(
        description="'analoghi' = elenco di servizi svolti nel periodo; 'di_punta' = due (o più) servizi singoli")
    id_opera: str | None = Field(description="ID opere a cui si riferisce, es. 'E.20'")
    coefficiente: float | None = Field(description="volte l'importo dei lavori dell'ID, es. 1 oppure 0.40; null se non indicato")
    importo_richiesto: float | None = Field(description="importo minimo in euro SE scritto nel testo; non calcolarlo")
    numero_servizi: int | None = Field(description="per i servizi di punta: quanti servizi (di solito 2)")
    periodo_anni: int | None = Field(description="anni di riferimento, es. 10")
    prestazioni_ammesse: list[str] | None = Field(
        description="SOLO se il testo limita le prestazioni valide per questo requisito (es. ['direzione lavori']); "
                    "null se valgono tutti i servizi di ingegneria e architettura sull'ID")
    fonte: Fonte


class RequisitiLotto(BaseModel):
    """Requisiti di capacità di UN lotto. Gara senza lotti, o requisiti uguali per tutti: un solo elemento con lotto null."""
    lotto: str | None = Field(description="numero del lotto; null se la gara ha un solo lotto o i requisiti valgono per tutti")
    fatturato_globale: Numero = Field(description="fatturato globale minimo per servizi di ingegneria e architettura, euro")
    fatturato_periodo: Testo = Field(description="periodo del fatturato, es. 'migliori tre esercizi degli ultimi cinque'")
    servizi: list[ServizioRichiesto] = Field(description="servizi analoghi e di punta DI QUESTO LOTTO, uno per ID opere e tipo")
    unico_servizio_ammesso: SiNo = Field(
        description="true se il testo ammette, in luogo dei due servizi di punta, un unico servizio di pari importo complessivo")
    personale: Testo = Field(description="organico o numero minimo di unità richiesto per questo lotto")


class RequisitiGenerali(BaseModel):
    giovane_professionista: SiNo = Field(description="obbligo di un giovane professionista nel raggruppamento")
    iscrizioni_abilitazioni: list[Voce] = Field(description="albi, abilitazioni, certificazioni richieste (es. CSE, antincendio)")
    raggruppamenti_ammessi: SiNo = Field(
        description="false SOLO se il testo vieta i raggruppamenti temporanei; true se li ammette; null se non ne parla")
    regola_equivalenza: Testo = Field(
        description="regola del disciplinare su quali ID opere / gradi di complessità sono validi per i requisiti "
                    "(es. 'sono ammessi servizi di pari o superiore grado di complessità nella stessa categoria'); "
                    "null se il testo non ne parla")
    regola_servizi_in_raggruppamento: Testo = Field(
        description="come si contano i servizi svolti in raggruppamento (es. 'per la quota di esecuzione', "
                    "'importo pieno per la mandataria'); null se il testo non ne parla")


class SubCriterio(BaseModel):
    codice: str | None = Field(description="es. 'A.1'")
    descrizione: str
    punti: float | None
    tipo: Literal["discrezionale", "quantitativo", "tabellare"] | None
    fonte: Fonte


class Valutazione(BaseModel):
    punti_tecnica: Numero = Field(description="punteggio massimo dell'offerta tecnica")
    punti_economica: Numero = Field(description="punteggio massimo dell'offerta economica (ed eventualmente tempo)")
    subcriteri: list[SubCriterio] = Field(description="criteri e sub-criteri dell'offerta tecnica, con i punti")
    riparametrazione: SiNo
    soglia_sbarramento: Numero = Field(description="punteggio tecnico minimo per non essere esclusi")


class TermineRelativo(BaseModel):
    """Un termine scritto rispetto alla scadenza dell'offerta ('almeno 10 giorni prima'): la data la calcola il codice."""
    giorni_prima_offerta: int | None = Field(description="numero di giorni PRIMA della scadenza dell'offerta, come scritto")
    fonte: Fonte | None = Field(description="null solo se giorni_prima_offerta è null")


class Scadenze(BaseModel):
    offerta: Data = Field(description="termine di presentazione delle offerte")
    chiarimenti: Data = Field(description="termine per le richieste di chiarimento SE scritto come data; altrimenti null")
    chiarimenti_relativo: TermineRelativo = Field(
        description="se il termine dei chiarimenti è scritto in giorni prima della scadenza dell'offerta. NON calcolare la data")
    sopralluogo_obbligatorio: SiNo
    sopralluogo_entro: Data = Field(description="termine del sopralluogo SE scritto come data; altrimenti null")
    sopralluogo_relativo: TermineRelativo = Field(
        description="se il termine del sopralluogo è scritto in giorni prima della scadenza dell'offerta. NON calcolare la data")


class Garanzie(BaseModel):
    provvisoria: Testo = Field(description="garanzia provvisoria: importo o percentuale, oppure 'non richiesta' se il testo lo dice")
    definitiva: Testo
    polizza_professionale: Testo


class Adempimento(BaseModel):
    """Scheda v4: un adempimento richiesto per partecipare (serve alla checklist)."""
    tipo: Literal["passoe", "contributo_anac", "firma_digitale"]
    testo: str = Field(description="in breve, con l'importo se scritto (es. 'contributo ANAC di 35 euro')")
    fonte: Fonte          # niente campo «importo»: con lui il modello di ripiego rifiutava lo schema (too many states)


class PuntoAttenzione(BaseModel):
    categoria: Literal["penali", "divieti", "subappalto", "avvalimento", "esclusione", "altro"]
    testo: str = Field(description="in una frase")
    fonte: Fonte


class SchedaGara(BaseModel):
    oggetto: Testo
    stazione_appaltante: Testo
    cup: Testo
    procedura: Testo = Field(description="es. 'procedura aperta'")
    criterio_aggiudicazione: Testo = Field(description="es. 'offerta economicamente più vantaggiosa' o 'minor prezzo'")
    lotti: list[Lotto]
    id_opere: list[IdOpera] = Field(description="tutte le righe della tabella delle categorie/ID opere")
    requisiti: list[RequisitiLotto] = Field(
        description="requisiti di capacità PER LOTTO: un elemento per ogni lotto che ha requisiti propri")
    requisiti_generali: RequisitiGenerali
    valutazione: Valutazione
    scadenze: Scadenze
    garanzie: Garanzie
    documenti_richiesti: list[Voce] = Field(description="documenti da presentare (DGUE, dichiarazioni, PassOE, ...)")
    punti_attenzione: list[PuntoAttenzione] = Field(description="clausole insidiose: penali, divieti, subappalto, esclusioni")
    adempimenti: list[Adempimento] = Field(default_factory=list, description="PassOE, contributo ANAC, firma digitale: "
                                           "solo quelli richiesti")   # scheda v4; vuoto nelle v2 e v3


def schema_json() -> dict:
    """Schema JSON per l'output strutturato, con i riferimenti ($ref) espansi: più compatibile con Gemini."""
    schema = SchedaGara.model_json_schema()
    definizioni = schema.pop("$defs", {})

    def espandi(nodo):
        if isinstance(nodo, dict):
            if "$ref" in nodo:
                nome = nodo["$ref"].split("/")[-1]
                altro = {k: v for k, v in nodo.items() if k != "$ref"}
                return espandi({**definizioni[nome], **altro})
            return {k: espandi(v) for k, v in nodo.items() if k != "title"}
        if isinstance(nodo, list):
            return [espandi(v) for v in nodo]
        return nodo

    risultato = espandi(schema)
    risultato.setdefault("required", []).append("adempimenti")      # per Gemini sempre (anche vuoto); v2 e v3 senza
    return risultato


def tutte_le_fonti(nodo, percorso: str = "") -> list[tuple[str, object, Fonte | None]]:
    """(percorso del campo, valore, fonte) per ogni dato della scheda che ha un valore."""
    risultati = []
    if isinstance(nodo, TermineRelativo):
        if nodo.giorni_prima_offerta is not None:
            risultati.append((percorso, nodo.giorni_prima_offerta, nodo.fonte))
        return risultati
    if isinstance(nodo, (Testo, Numero, SiNo, Data)):
        if nodo.valore is not None:
            risultati.append((percorso, nodo.valore, nodo.fonte))
        return risultati
    if isinstance(nodo, BaseModel):
        campi = type(nodo).model_fields
        if "fonte" in campi and isinstance(getattr(nodo, "fonte"), Fonte):
            sintesi = {k: v for k, v in nodo.model_dump(exclude={"fonte"}).items() if v is not None}
            risultati.append((percorso, sintesi, nodo.fonte))
        for nome in campi:
            if nome != "fonte":
                risultati += tutte_le_fonti(getattr(nodo, nome), f"{percorso}.{nome}" if percorso else nome)
        return risultati
    if isinstance(nodo, list):
        for i, v in enumerate(nodo):
            risultati += tutte_le_fonti(v, f"{percorso}[{i}]")
    return risultati
