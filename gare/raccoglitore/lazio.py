"""Regione Lazio, Centrale Acquisti (centraleacquisti.regione.lazio.it): la pagina «dettaglio-bando» è un componente
Angular che carica i dati del bando in JavaScript. Il Raccoglitore non esegue script: chiama la stessa API pubblica
che chiama la pagina (letta dal suo codice il 05/12/2026, file «bando-gara-dettaglio-angular-elements»):

  POST /o/centrale-acquisti-service-rest/feed/getXmlDocument   {"idDoc", "typeDoc", "ml_xslt": "", "params": ""}
  -> JSON con un'unica chiave; dentro output.BANDO_GARA_PORTALE.SECTIONS, con voci ALLEGATO / SIGN_ATTACH
     {TECNICAL_VALUE, FILENAME} e DESCRIZIONE.content
  allegato: https://stella.regione.lazio.it/application/CTL_Library/functions/field/DisplayAttach.ASP
            ?OPERATION=DISPLAY&FIELD=Allegato&PATH=%2E%2E%2F&TECHVALUE=<escape(TECNICAL_VALUE)>&FORMAT=I%2CN

robots.txt (05/12/2026): centraleacquisti «Disallow:» vuoto (tutto consentito); stella senza robots.txt (404 =
consentito). Il controllo resta comunque quello di Rete a ogni richiesta.
È un'API interna della pagina, non documentata: se cambia, la gara torna «da caricare a mano» con il motivo.
"""
from urllib.parse import parse_qs, urlsplit

from gare.raccoglitore.portali import Link

API = "https://centraleacquisti.regione.lazio.it/o/centrale-acquisti-service-rest/feed/getXmlDocument"
BASE_ALLEGATI = "https://stella.regione.lazio.it"
CHIAVI_ALLEGATO = ("ALLEGATO", "SIGN_ATTACH")


def escape_js(testo: str) -> str:
    """Come escape() di JavaScript, usato dalla pagina per TECHVALUE (lascia @*_+-./ e lettere e cifre)."""
    return "".join(c if ord(c) < 128 and (c.isalnum() or c in "@*_+-./") else
                   (f"%{ord(c):02X}" if ord(c) < 256 else f"%u{ord(c):04X}") for c in testo)


def url_allegato(valore_tecnico: str) -> str:
    return (f"{BASE_ALLEGATI}/application/CTL_Library/functions/field/DisplayAttach.ASP?OPERATION=DISPLAY"
            f"&FIELD=Allegato&PATH=%2E%2E%2F&TECHVALUE={escape_js(valore_tecnico)}&FORMAT=I%2CN")


def _testo(v) -> str:
    if isinstance(v, dict):
        return str(v.get("content") or v.get("desc") or "")
    return "" if v is None else str(v)


def allegati(dati) -> list[Link]:
    """Tutte le voci ALLEGATO / SIGN_ATTACH della risposta, ovunque siano nelle sezioni (struttura non documentata)."""
    trovati, visti = [], set()

    def visita(nodo):
        if isinstance(nodo, dict):
            for chiave in CHIAVI_ALLEGATO:
                a = nodo.get(chiave)
                if isinstance(a, dict) and a.get("TECNICAL_VALUE") and a["TECNICAL_VALUE"] not in visti:
                    visti.add(a["TECNICAL_VALUE"])
                    nome = str(a.get("FILENAME") or "")
                    descrizione = _testo(nodo.get("DESCRIZIONE")) or _testo(a.get("desc"))
                    trovati.append(Link(url_allegato(str(a["TECNICAL_VALUE"])), f"{nome} {descrizione}".strip()))
            for v in nodo.values():
                visita(v)
        elif isinstance(nodo, list):
            for v in nodo:
                visita(v)

    visita(dati)
    return trovati


def link_documenti(rete, url: str) -> list[Link]:
    """Dal link di TED (dettaglio-bando?tipo_doc=…&id_doc=…) ai link degli allegati, con una sola chiamata all'API."""
    q = parse_qs(urlsplit(url).query)
    id_doc, tipo = (q.get("id_doc") or [""])[0], (q.get("tipo_doc") or ["BANDO_GARA_PORTALE"])[0]
    if not id_doc.isdigit():
        return []
    risposta = rete.dati_json(API, {"idDoc": id_doc, "typeDoc": tipo, "ml_xslt": "", "params": ""})
    if isinstance(risposta, dict) and len(risposta) == 1:      # come la pagina: si prende l'unica chiave
        risposta = next(iter(risposta.values()))
    return allegati(risposta)

