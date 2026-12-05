"""Rete «educata» del Raccoglitore (compito 14): solo pagine pubbliche, robots.txt, una richiesta alla volta per sito
con una pausa, timeout, nome client generico (nessun dato dell'utente), limiti di dimensione.

Nessun login, SPID, CAPTCHA o accettazione di condizioni al posto dell'utente: se una pagina li chiede si alza
AccessoRiservato e la gara passa a «documenti da caricare a mano».
"""
import re
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

# Nome client onesto. Non siamo un crawler AI e non raccogliamo dati per addestramento: scarichiamo i documenti pubblici
# di singole gare per uso interno. Per questo rientriamo nelle regole di «User-agent: *» anche dove robots.txt vieta i
# crawler AI per nome (es. TuttoGare, 05/12/2026: decisione del PM). Regola: se un sito vieta «*» o questo nome, ci
# fermiamo (lo fa consentito(), a ogni richiesta). Mai cambiare nome per aggirare un divieto.
NOME_CLIENT = "GestionaleGare/1.0 (raccolta di documenti di gara pubblici; uso interno)"
REDIRECT_MASSIMI = 5
PAUSA_MASSIMA_ROBOTS = 30.0      # Crawl-delay rispettato fino a 30 s (compito 15: TuttoGare chiede 5 s)


class ErroreRaccolta(Exception):
    """Errore che ferma la raccolta di una gara (con il motivo da mostrare)."""


class AccessoRiservato(ErroreRaccolta):
    """Il portale chiede login, SPID, CAPTCHA o l'accettazione di condizioni: si carica a mano."""


class VietatoDaRobots(ErroreRaccolta):
    pass


class TroppoGrande(ErroreRaccolta):
    pass


@dataclass
class Limiti:
    pausa_s: float = 3.0                 # tra due richieste allo stesso sito
    timeout_s: float = 30.0
    pagina_max: int = 5 * 2**20          # HTML
    file_max: int = 60 * 2**20           # un PDF o uno ZIP
    gara_max: int = 250 * 2**20          # tutto quello che si scarica per una gara
    file_per_gara: int = 40


@dataclass
class Risposta:
    url: str                             # finale, dopo i redirect
    stato: int
    tipo: str                            # content-type
    contenuto: bytes
    nome_file: str | None = None         # da Content-Disposition

    @property
    def testo(self) -> str:
        m = re.search(r"charset=([\w-]+)", self.tipo or "")
        try:
            return self.contenuto.decode(m.group(1) if m else "utf-8", errors="replace")
        except LookupError:
            return self.contenuto.decode("utf-8", errors="replace")


# segni forti: la pagina stessa chiede una password, un CAPTCHA o di accettare condizioni -> ci si ferma subito
_SEGNI_BLOCCO = re.compile(
    r"<input[^>]+type=[\"']?password|g-recaptcha|hcaptcha|cf-turnstile|captcha|"
    r"accett[ao](re)? (le |i )?(condizioni|termini)|dichiar[ao] di accettare", re.IGNORECASE)
# segni deboli: un link "Accedi con SPID" in testata non vieta la pagina; conta solo se poi non si trova niente
_SEGNI_ACCESSO = re.compile(r"\bSPID\b|\bCIE\b|effettua(re)? (il )?(login|accesso)|area riservata|"
                            r"per scaricare.{0,60}(registra|accedi|login)", re.IGNORECASE | re.DOTALL)


def _breve(m) -> str | None:
    return None if m is None else re.sub(r"\s+", " ", m.group(0))[:60]


def chiede_accesso(html: str) -> str | None:
    """Il motivo, se la pagina chiede una password, un CAPTCHA o l'accettazione di condizioni."""
    return _breve(_SEGNI_BLOCCO.search(html))


def cenni_di_accesso(html: str) -> str | None:
    """Cenni a login/SPID/area riservata (da usare solo se nella pagina non c'è nessun documento)."""
    return _breve(_SEGNI_ACCESSO.search(html))


@dataclass
class Rete:
    client: httpx.Client | None = None
    limiti: Limiti = field(default_factory=Limiti)
    dormi: callable = time.sleep
    orologio: callable = time.monotonic
    _robots: dict = field(default_factory=dict)
    _ultima: dict = field(default_factory=dict)
    scaricati: int = 0                   # byte di questa gara (azzerati da nuova_gara)
    file_scaricati: int = 0

    def __post_init__(self):
        if self.client is None:
            self.client = httpx.Client(timeout=self.limiti.timeout_s, follow_redirects=False,
                                       headers={"User-Agent": NOME_CLIENT, "Accept-Language": "it,en;q=0.5"})

    def nuova_gara(self):
        self.scaricati = self.file_scaricati = 0

    # ---------------------------------------------------------------- robots.txt e pause
    def _pausa(self, host: str) -> float:
        """La pausa tra due richieste: la nostra (3 s) o il Crawl-delay del robots.txt, se più lungo (al massimo 30 s)."""
        pausa = self.limiti.pausa_s
        for base, regole in self._robots.items():
            if urlsplit(base).netloc == host:
                try:
                    ritardo = regole.crawl_delay(NOME_CLIENT)
                except (AttributeError, TypeError):
                    ritardo = None
                if ritardo:
                    pausa = max(pausa, min(float(ritardo), PAUSA_MASSIMA_ROBOTS))
        return pausa

    def _attendi(self, host: str):
        ultima = self._ultima.get(host)
        if ultima is not None:
            resta = self._pausa(host) - (self.orologio() - ultima)
            if resta > 0:
                self.dormi(resta)
        self._ultima[host] = self.orologio()

    def consentito(self, url: str) -> bool:
        """RFC 9309: robots.txt assente (4xx) = tutto consentito; irraggiungibile (5xx, rete) = niente."""
        parti = urlsplit(url)
        base = f"{parti.scheme}://{parti.netloc}"
        if base not in self._robots:
            regole = RobotFileParser()
            self._attendi(parti.netloc)
            try:
                r = self.client.get(base + "/robots.txt")
                if r.status_code >= 500:
                    regole.disallow_all = True
                elif r.status_code >= 400:
                    regole.allow_all = True
                else:
                    regole.parse(r.text[:500_000].splitlines())
            except httpx.HTTPError:
                regole.disallow_all = True
            self._robots[base] = regole
        return self._robots[base].can_fetch(NOME_CLIENT, url)

    # ---------------------------------------------------------------- richieste
    def _richiesta(self, url: str, massimo: int, json_post: dict | None = None) -> Risposta:
        for _ in range(REDIRECT_MASSIMI + 1):
            if urlsplit(url).scheme not in ("http", "https"):
                raise ErroreRaccolta(f"indirizzo non web: {url[:80]}")
            if not self.consentito(url):
                raise VietatoDaRobots(f"robots.txt del sito non consente {urlsplit(url).path[:60]}")
            self._attendi(urlsplit(url).netloc)
            try:
                metodo = "GET" if json_post is None else "POST"
                with self.client.stream(metodo, url, json=json_post) as r:
                    if r.is_redirect and "location" in r.headers:
                        if json_post is not None:          # un POST rimandato altrove non si ripete
                            raise AccessoRiservato("il portale rimanda altrove la richiesta dei dati del bando")
                        url = urljoin(url, r.headers["location"])
                        if re.search(r"login|signin|sso|spid|auth", urlsplit(url).path, re.IGNORECASE):
                            raise AccessoRiservato(f"il portale rimanda alla pagina di accesso ({urlsplit(url).path[:50]})")
                        continue
                    dichiarati = int(r.headers.get("content-length") or 0)
                    if dichiarati > massimo:
                        raise TroppoGrande(f"file di {dichiarati // 2**20} MB, oltre il limite")
                    pezzi, letti = [], 0
                    for pezzo in r.iter_bytes():
                        letti += len(pezzo)
                        if letti > massimo:
                            raise TroppoGrande(f"file oltre {massimo // 2**20} MB")
                        pezzi.append(pezzo)
                    if r.status_code in (401, 403):
                        raise AccessoRiservato(f"il portale risponde {r.status_code}: accesso riservato")
                    if r.status_code >= 400:
                        raise ErroreRaccolta(f"il portale risponde {r.status_code}")
                    nome = None
                    m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", r.headers.get("content-disposition", ""))
                    if m:
                        nome = httpx.URL("http://x/" + m.group(1)).path.rsplit("/", 1)[-1]
                    return Risposta(str(r.url), r.status_code, r.headers.get("content-type", ""), b"".join(pezzi), nome)
            except httpx.TimeoutException as e:
                raise ErroreRaccolta(f"il portale non risponde (timeout): {urlsplit(url).netloc}") from e
            except httpx.HTTPError as e:
                raise ErroreRaccolta(f"errore di rete: {type(e).__name__}") from e
        raise ErroreRaccolta("troppi rimandi (redirect)")

    def pagina(self, url: str) -> Risposta:
        r = self._richiesta(url, self.limiti.pagina_max)
        if "html" in (r.tipo or "") and (motivo := chiede_accesso(r.testo)):
            raise AccessoRiservato(f"la pagina chiede l'accesso ({motivo})")
        return r

    def dati_json(self, url: str, corpo: dict):
        """POST JSON di sola lettura alle API pubbliche che la pagina stessa chiama (es. Regione Lazio): stesse regole
        di robots.txt, pause e limiti delle pagine. Restituisce il JSON letto (ErroreRaccolta se non è JSON)."""
        import json
        r = self._richiesta(url, self.limiti.pagina_max, json_post=corpo)
        try:
            return json.loads(r.contenuto.decode("utf-8", errors="replace"))
        except ValueError as e:
            raise ErroreRaccolta("il portale non ha risposto con dati JSON") from e

    def scarica(self, url: str) -> Risposta:
        if self.file_scaricati >= self.limiti.file_per_gara:
            raise TroppoGrande(f"oltre {self.limiti.file_per_gara} file per questa gara")
        resta = self.limiti.gara_max - self.scaricati
        r = self._richiesta(url, min(self.limiti.file_max, max(0, resta)))
        self.scaricati += len(r.contenuto)
        self.file_scaricati += 1
        return r
