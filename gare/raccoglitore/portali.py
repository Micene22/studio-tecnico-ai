"""Moduli per tipo di portale (compito 14). Un motore comune legge la pagina della gara, trova i link ai documenti
e segue al massimo qualche pagina «documentazione» della stessa gara; ogni modulo aggiunge i suoi indizi.

Moduli decisi con il PM dopo la misura della copertura (collaudo/compito14/COPERTURA_E_CANALI.md):
generico (link diretti e pagine pubbliche), TuttoGare, Tendering (START Toscana, Alto Adige), piattaforme regionali,
Maggioli PortaleAppalti solo dove il robots.txt del singolo sito lo consente (il controllo è sempre quello di Rete).
Nessun modulo per Sintel, Consip, Net4market, Jaggaer ESOP: la gara va subito «da caricare a mano».

Gli indizi dei moduli non sono stati provati su pagine reali (la prova reale era autorizzata solo sulle 3 gare di
prova, i cui portali vietano la raccolta): da verificare alla prima gara vera di ciascun portale.
"""
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

ESTENSIONI_DOC = re.compile(r"\.(pdf|zip)(\?|#|$)", re.IGNORECASE)
PAROLE_DOC = re.compile(r"disciplinare|capitolato|allegat|documentazione|bando|modulistica|elaborat|progett|"
                        r"lettera d.?invito|scaric|download", re.IGNORECASE)
PAROLE_SCARTO = re.compile(r"privacy|cookie|accessibilit|note legali|manuale|guida|faq|istruzioni.{0,20}piattaforma|"
                           r"registrazione|logout|login|spid|area riservata", re.IGNORECASE)


@dataclass
class Link:
    url: str
    testo: str


class _Lettore(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.link: list[Link] = []
        self._corrente: dict | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self._corrente = {"href": a["href"], "testo": [a.get("title") or "", a.get("download") or ""]}
        elif tag == "base" and a.get("href"):
            self.base = a["href"]

    def handle_data(self, data):
        if self._corrente is not None:
            self._corrente["testo"].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._corrente is not None:
            testo = re.sub(r"\s+", " ", " ".join(self._corrente["testo"])).strip()
            self.link.append(Link(self._corrente["href"].strip(), testo))
            self._corrente = None


def leggi_link(html: str, url_pagina: str) -> list[Link]:
    p = _Lettore()
    try:
        p.feed(html)
        p.close()
    except Exception:            # HTML rotto: si tiene quello letto fin lì
        pass
    base = getattr(p, "base", url_pagina)
    visti, risultato = set(), []
    for l in p.link:
        if l.url.lower().startswith(("javascript:", "mailto:", "tel:", "#")):
            continue
        assoluto = urljoin(urljoin(url_pagina, base), l.url).split("#", 1)[0]
        if urlsplit(assoluto).scheme in ("http", "https") and assoluto not in visti:
            visti.add(assoluto)
            risultato.append(Link(assoluto, l.testo))
    return risultato


@dataclass
class Portale:
    nome: str
    host: re.Pattern | None = None           # riconoscimento dall'indirizzo
    percorso: re.Pattern | None = None
    supportato: bool = True
    doc: re.Pattern | None = None            # indirizzi che sono documenti (oltre a .pdf/.zip)
    pagine: re.Pattern | None = None         # pagine della stessa gara da aprire (es. la scheda «documentazione»)
    nota: str = ""
    api: object = None                       # api(rete, url) -> [Link]: per i portali che caricano gli allegati in JS

    def riconosce(self, url: str) -> bool:
        p = urlsplit(url)
        return bool((self.host is None or self.host.search(p.netloc.lower()))
                    and (self.percorso is None or self.percorso.search(p.path + "?" + p.query)))

    def e_documento(self, l: Link) -> bool:
        if PAROLE_SCARTO.search(l.testo) or PAROLE_SCARTO.search(urlsplit(l.url).path.rsplit("/", 1)[-1]):
            return False
        if ESTENSIONI_DOC.search(urlsplit(l.url).path) or ESTENSIONI_DOC.search(l.testo):
            return True
        return bool(self.doc and self.doc.search(l.url))

    def da_seguire(self, l: Link, pagina: str, codici: set[str] = frozenset()) -> bool:
        """Solo pagine della STESSA gara: stesso sito, indizio del modulo e un codice della gara nell'indirizzo
        (prova reale ACI: senza il codice si finiva in «Atti di carattere generale» del sito)."""
        if self.pagine is None or urlsplit(l.url).netloc != urlsplit(pagina).netloc:
            return False
        if not codici or not any(c in l.url.lower() for c in codici):
            return False
        return bool(self.pagine.search(l.url)) and not PAROLE_SCARTO.search(l.testo)


def _api_lazio(rete, url: str) -> list:
    from gare.raccoglitore import lazio          # import qui: lazio usa Link di questo modulo
    return lazio.link_documenti(rete, url)


r = re.compile
PORTALI: list[Portale] = [
    # non supportati (decisione del PM): robots.txt che vieta, home generica o login
    Portale("Sintel (Lombardia)", host=r(r"sintel\.regione\.lombardia\.it|ariaspa\.it"), supportato=False,
            nota="Sintel: il link di TED porta alla ricerca del portale, non alla gara"),
    Portale("Consip acquistinretepa", host=r(r"acquistinretepa\.it"), supportato=False,
            nota="acquistinretepa: robots.txt che vieta o pagina generica, documenti dietro accesso"),
    Portale("Net4market (albofornitori)", host=r(r"albofornitori\.it|net4market"), supportato=False,
            nota="Net4market: robots.txt non leggibile (vale come divieto)"),
    Portale("Jaggaer ESOP", host=r(r"jaggaer\.com"), supportato=False, nota="Jaggaer: raccolta non prevista"),
    Portale("Jaggaer ESOP", percorso=r(r"^/esop/"), supportato=False,
            nota="ESOP (Invitalia, Giubileo): robots.txt vieta /esop"),
    # supportati
    Portale("Maggioli PortaleAppalti", percorso=r(r"/PortaleAppalti/"),
            doc=r(r"downloadDocumento|DocDig|/Download|getDocumento", re.I),
            pagine=r(r"/PortaleAppalti/.*(view\.action|documentazione|codice=)", re.I),
            nota="solo dove il robots.txt del singolo sito lo consente"),
    Portale("TuttoGare", host=r(r"tuttogare\.it|asmecomm\.it"), percorso=r(r"gare/|documenti|allegati|download"),
            doc=r(r"download|allegat|documenti/.*\?|scarica", re.I), pagine=r(r"gare/dettaglio\.php|/gare/id\d+", re.I)),
    Portale("Tendering (START Toscana, Alto Adige)", host=r(r"start\.toscana\.it|bandi-altoadige\.it|"
                                                          r"ausschreibungen-suedtirol\.it"),
            doc=r(r"/download|/attachment|/file/", re.I), pagine=r(r"/tendering/tenders/[^/]+/view/", re.I)),
    Portale("Piattaforme regionali (Intercenter, Lazio, EmPULIA, SardegnaCAT)",
            host=r(r"centraleacquisti\.regione\.lazio\.it"), percorso=r(r"dettaglio-bando.*id_doc=\d+"),
            api=_api_lazio,
            nota="Regione Lazio: allegati letti dall'API pubblica della pagina (gare/raccoglitore/lazio.py)"),
    Portale("Piattaforme regionali (Intercenter, Lazio, EmPULIA, SardegnaCAT)",
            host=r(r"intercenter\.regione\.emilia-romagna\.it|centraleacquisti\.regione\.lazio\.it|empulia\.it|"
                   r"sardegnacat\.regione\.sardegna\.it"),
            doc=r(r"download|allegat|getfile|attach|DisplayDoc|scarica", re.I),
            pagine=r(r"dettaglio|DettaglioProcedura|trovabando|documentazione", re.I)),
]
GENERICO = Portale("Generico (link diretti e pagine pubbliche)", doc=r(r"download|allegat|scarica|getfile|attach", re.I),
                   pagine=r(r"documentazione|allegati|documenti", re.I))


def codici_gara(url: str) -> set[str]:
    """Pezzi dell'indirizzo che identificano la gara: parti del percorso o valori con una cifra, di almeno 4 caratteri
    (es. 55740, lav0105l26, 045399-2026, g05920, 17340808)."""
    p = urlsplit(url)
    pezzi = [s.rsplit(".", 1)[0] for s in p.path.split("/")] + [v for _, _, v in
                                                                  (x.partition("=") for x in p.query.split("&"))]
    return {s.lower() for s in pezzi if len(s) >= 4 and re.search(r"\d", s) and not re.fullmatch(r"(19|20)\d\d", s)}


def portale_per(url: str) -> Portale:
    for p in PORTALI:
        if p.riconosce(url):
            return p
    return GENERICO


def nome_piattaforma(url: str) -> str:
    """Per le percentuali del pannello: stessa suddivisione del rapporto sulla copertura."""
    if not url:
        return "(nessun link)"
    p = portale_per(url)
    if p is not GENERICO:
        return p.nome
    h, percorso = urlsplit(url).netloc.lower(), urlsplit(url).path
    if "traspare.com" in h:
        return "Traspare"
    if "acquistitelematici" in h:
        return "Acquisti telematici"
    if "trasparenza" in h or "trasparente" in percorso or h.startswith(("comune.", "www.comune.", "www.provincia.")):
        return "Siti degli enti / amministrazione trasparente"
    return "Altro"


def pagina_generica(url: str) -> bool:
    """Home, ricerca o elenco: da qui non si arriva alla gara (ANAC: link non regolare)."""
    p = urlsplit(url)
    pq = p.path + ("?" + p.query if p.query else "")
    return (p.path in ("", "/") or not re.search(r"\d", pq)
            or bool(re.search(r"search|/home|dashboard|opencms/opencms/?$|bandi-di-gara-e-contratti|atti-fase|bandi-sua",
                              pq, re.IGNORECASE)))
