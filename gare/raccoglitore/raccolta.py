"""Raccolta dei documenti di UNA gara: dal link di TED (BT-15) ai PDF salvati in dati/documenti/<id_gara>/.
Niente database qui (lo fa archivio.py): così si prova tutto con portali simulati e senza rete.

Stati:
  scaricati            documenti salvati e disciplinare riconosciuto: si mette in coda la scheda
  da_controllare       documenti salvati ma disciplinare non chiaro (o scansione): decide la persona
  da_caricare_a_mano   portale non supportato, robots.txt, login/SPID/CAPTCHA, link alla home, niente documenti
  errore               rete o portale in errore: si riprova al giro dopo (al massimo 3 volte)
"""
import re
from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit

from gare.raccoglitore import disciplinare
from gare.raccoglitore.file_sicuri import ESTENSIONI, Cartella, FileRifiutato, LimitiZip, tipo_dal_contenuto, tipo_file, voci_zip
from gare.raccoglitore.portali import ESTENSIONI_DOC, codici_gara, leggi_link, pagina_generica, portale_per
from gare.raccoglitore.rete import (AccessoRiservato, ErroreRaccolta, Rete, TroppoGrande, VietatoDaRobots,
                                    cenni_di_accesso)

PAGINE_PER_GARA = 6
LINK_PER_GARA = 3                 # TED può dare più link (uno per lotto): si guardano i primi
STATI = ("scaricati", "da_controllare", "da_caricare_a_mano", "errore")


@dataclass
class EsitoRaccolta:
    id_fonte: str
    piattaforma: str
    link: str
    stato: str = "errore"
    motivo: str = ""
    file: list[dict] = field(default_factory=list)      # nome, hash, byte, ruolo, origine
    disciplinare: str | None = None
    avvisi: list[str] = field(default_factory=list)

    def a_mano(self, motivo: str) -> "EsitoRaccolta":
        self.stato, self.motivo = "da_caricare_a_mano", motivo
        return self


_NOME_NEL_TESTO = re.compile(r"[^\\/]*?\.(pdf|zip)\b", re.IGNORECASE)
_NOME_CIFRATO = re.compile(r"^[0-9a-f]{16,}\.(pdf|zip)$|^(download|file|documento|getfile)\b", re.IGNORECASE)


def _nome_dal_link(url: str, testo: str, dal_server: str | None = None) -> str:
    """Il nome più parlante: quello del server, se non è un codice (hash); altrimenti il nome scritto nel testo del link
    (prova reale ACI: il server dà «5ae8c7….pdf», il link dice «AMM01_0_Disciplinare di gara 1925.pdf»)."""
    if dal_server and not _NOME_CIFRATO.search(dal_server):
        return dal_server
    if testo and (m := _NOME_NEL_TESTO.search(testo.strip())):
        return m.group(0).strip()
    ultimo = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
    if ESTENSIONI_DOC.search(ultimo) and not _NOME_CIFRATO.search(ultimo):
        return ultimo
    return (testo or dal_server or ultimo or "documento")[:100]


_META_REFRESH = re.compile(r"""<meta[^>]+http-equiv\s*=\s*["']?refresh["']?[^>]*content\s*=\s*["']?\s*\d*\s*;?\s*url\s*=\s*([^"'>\s]+)""",
                           re.IGNORECASE)


def meta_refresh(testo: str, base: str) -> str | None:
    """Il «rimando» di una pagina con <meta http-equiv="refresh" content="0;URL=...">, come indirizzo completo."""
    from urllib.parse import urljoin

    m = _META_REFRESH.search(testo[:20_000])
    return urljoin(base, m.group(1).strip()) if m else None


def prima_pagina_pdf(percorso) -> str:
    """Solo il testo della prima pagina (pypdf, nessun programma esterno). Stringa vuota se non si legge."""
    try:
        from pypdf import PdfReader
        lettore = PdfReader(str(percorso))
        if lettore.is_encrypted:
            lettore.decrypt("")
        return (lettore.pages[0].extract_text() or "") if lettore.pages else ""
    except Exception:
        return ""


def raccogli(id_fonte: str, link: list[str], rete: Rete, cartella: Cartella | None = None,
             limiti_zip: LimitiZip = LimitiZip(), prima_pagina=prima_pagina_pdf) -> EsitoRaccolta:
    from gare.raccoglitore.portali import nome_piattaforma

    link = [u for u in (link or []) if u][:LINK_PER_GARA]
    esito = EsitoRaccolta(id_fonte, nome_piattaforma(link[0] if link else ""), link[0] if link else "")
    if not link:
        return esito.a_mano("nessun link ai documenti nell'avviso")
    cartella = cartella or Cartella(id_fonte)
    rete.nuova_gara()
    portale = portale_per(link[0])
    if not portale.supportato:
        return esito.a_mano(f"portale senza raccolta automatica ({portale.nota})")

    da_scaricare: dict[str, str] = {}       # url -> testo del link
    codici = set().union(*(codici_gara(u) for u in link))
    coda, viste, cenni, motivo_accesso, rimandi_home = [], set(), None, None, []
    for u in link:
        if ESTENSIONI_DOC.search(urlsplit(u).path) or (portale.doc and portale.doc.search(u)):
            da_scaricare.setdefault(u, "")
        elif pagina_generica(u):
            esito.avvisi.append(f"link alla home o alla ricerca del portale: {u[:80]}")
        else:
            coda.append(u)
    if not coda and not da_scaricare:
        return esito.a_mano("il link porta alla home o alla ricerca del portale, non alla gara")

    try:
        if portale.api is not None:                  # allegati dall'API pubblica che la pagina chiama in JavaScript
            for u in list(coda):
                try:
                    trovati = portale.api(rete, u)
                except (VietatoDaRobots, AccessoRiservato):
                    raise
                except ErroreRaccolta as e:            # API cambiata o giù: si prova la pagina, come senza modulo
                    esito.avvisi.append(f"API del portale non utilizzabile ({e}): letta la pagina")
                    trovati = []
                for l in trovati:
                    da_scaricare.setdefault(l.url, l.testo)
                if trovati:
                    coda.remove(u)
        while coda and len(viste) < PAGINE_PER_GARA:
            url = coda.pop(0)
            if url in viste:
                continue
            viste.add(url)
            r = rete.pagina(url)
            tipo = tipo_dal_contenuto(r.contenuto)
            if tipo:                                   # il «link alla pagina» era già un file
                da_scaricare.pop(url, None)
                _salva(esito, cartella, r.contenuto, _nome_dal_link(r.url, "", r.nome_file), r.url, limiti_zip)
                continue
            testo = r.testo
            cenni = cenni or cenni_di_accesso(testo)
            if (rimando := meta_refresh(testo, r.url)) and rimando not in viste:
                if pagina_generica(rimando):       # compito 15 (843350 TuttoGare): la pagina della gara rimanda alla home
                    rimandi_home.append(url)
                else:
                    coda.insert(0, rimando)
                continue
            for l in leggi_link(testo, r.url):
                if portale.e_documento(l):
                    da_scaricare.setdefault(l.url, l.testo)
                elif portale.da_seguire(l, r.url, codici) and l.url not in viste:
                    coda.append(l.url)
    except VietatoDaRobots as e:
        return esito.a_mano(f"il sito non consente la raccolta automatica (robots.txt): {e}")
    except AccessoRiservato as e:
        return esito.a_mano(f"serve l'accesso al portale: {e}")
    except ErroreRaccolta as e:
        if not da_scaricare:
            esito.stato, esito.motivo = "errore", str(e)
            return esito

    for url, testo in da_scaricare.items():
        try:
            r = rete.scarica(url)
        except AccessoRiservato as e:
            motivo_accesso = str(e)
            continue
        except TroppoGrande as e:
            esito.avvisi.append(f"{_nome_dal_link(url, testo)}: {e}")
            if "per questa gara" in str(e) or rete.scaricati >= rete.limiti.gara_max:
                break
            continue
        except ErroreRaccolta as e:
            esito.avvisi.append(f"{_nome_dal_link(url, testo)}: {e}")
            continue
        _salva(esito, cartella, r.contenuto, _nome_dal_link(r.url, testo, r.nome_file), r.url, limiti_zip)

    if not esito.file:
        if motivo_accesso or cenni:
            return esito.a_mano(f"serve l'accesso al portale per i documenti ({motivo_accesso or cenni})")
        if rimandi_home and not da_scaricare:
            return esito.a_mano("la pagina della gara rimanda alla home del portale: la gara non è visibile senza "
                                "accesso oppure il link dell'avviso non è più valido")
        if esito.avvisi and all("non risponde" in a or "errore di rete" in a for a in esito.avvisi):
            esito.stato, esito.motivo = "errore", esito.avvisi[0]
            return esito
        return esito.a_mano("nessun link a documenti PDF o ZIP nella pagina pubblica della gara (se il portale li "
                            "carica in JavaScript il Raccoglitore non li vede: non esegue script)")

    pdf = [f for f in esito.file if f["nome"].lower().endswith(".pdf")]     # DOCX e XLSX: solo conservati, mai in scheda
    nome, perche = disciplinare.scegli(pdf, lambda f: prima_pagina(f["percorso"])) if pdf else (None, "nessun PDF")
    for f in esito.file:
        f["ruolo"] = "disciplinare" if f["nome"] == nome else disciplinare.ruolo_dal_nome(f["nome"])
        if (f["ruolo"] == "disciplinare" and f["nome"] != nome) or f not in pdf:
            f["ruolo"] = "altro"
    esito.disciplinare = nome
    if nome:
        esito.stato, esito.motivo = "scaricati", f"{len(esito.file)} documenti, disciplinare {perche}"
    else:
        esito.stato, esito.motivo = "da_controllare", f"{len(esito.file)} documenti scaricati, ma {perche}"
    return esito


def _salva(esito: EsitoRaccolta, cartella: Cartella, dati: bytes, nome: str, origine: str, limiti_zip: LimitiZip):
    scarti = []
    try:
        tipo = tipo_file(dati, limiti_zip)
        if tipo in ESTENSIONI:
            voci = [(nome, dati)]
        elif tipo == "zip":
            voci = list(voci_zip(dati, limiti_zip, scarti=scarti))
            if not voci:
                esito.avvisi.append(f"{nome}: archivio senza PDF, DOCX o XLSX")
        else:
            esito.avvisi.append(f"{nome}: non è un PDF, uno ZIP, un DOCX o un XLSX, ignorato")
            return
    except FileRifiutato as e:
        esito.avvisi.append(f"{nome}: rifiutato ({e})")
        return
    esito.avvisi += [f"{nome}: {x}" for x in scarti]
    for nome_voce, contenuto in voci:
        f = cartella.salva(contenuto, nome_voce, origine if tipo != "zip" else f"{origine} → {nome_voce}")
        if not any(x["hash"] == f.hash for x in esito.file):
            esito.file.append({"nome": f.nome, "hash": f.hash, "byte": f.byte, "origine": f.origine,
                               "percorso": f.percorso, "ruolo": "altro"})
