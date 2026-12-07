"""Scadenze dei documenti dello studio (compito 17, blocco 3, punto e): DURC, polizze, iscrizioni, visure.

- Dai campi CONFERMATI (punto d1): DURC (scadenza della validità; più DURC: conta il più recente) e polizze
  (scadenza; una per numero di polizza, conta la più recente di ciascuna).
- A mano: iscrizioni con scadenza (white list, elenchi, antincendio, certificazioni), visure (data + 6 mesi), e i
  documenti scansionati, che non hanno campi estratti. Una scadenza a mano non si cancella: si chiude (rinnovo),
  con chi e quando.
- Avviso entro la soglia delle Impostazioni (30 giorni per partenza): rossa entro 7 giorni, ambra entro la soglia.
Tutto nell'indice locale (dati/studio): niente va su Supabase o alle API.
"""
from dataclasses import dataclass
from datetime import date, datetime

from gare.studio.estrazione import Estrattore

TIPI = {"durc": "DURC", "polizza": "Polizza", "iscrizione": "Iscrizione", "visura": "Visura", "altro": "Altro"}
TIPI_A_MANO = ("durc", "polizza", "iscrizione", "visura", "altro")
GIORNI_ROSSA = 7

MIGRAZIONE = """
CREATE TABLE scadenze_manuali (
    id           INTEGER PRIMARY KEY,
    tipo         TEXT NOT NULL CHECK (tipo IN ('durc', 'polizza', 'iscrizione', 'visura', 'altro')),
    descrizione  TEXT NOT NULL,
    data         TEXT NOT NULL,              -- AAAA-MM-GG
    documento_id INTEGER REFERENCES documenti (id),
    chi          TEXT NOT NULL,
    creata       TEXT NOT NULL,
    chiusa       TEXT,                       -- quando è stata chiusa (rinnovo): niente si cancella
    chiusa_da    TEXT,
    nota         TEXT NOT NULL DEFAULT ''
);
"""


class ScadenzaNonValida(ValueError):
    pass


@dataclass
class ScadenzaStudio:
    tipo: str
    descrizione: str
    data: date
    origine: str                    # 'documento' | 'a mano'
    documento_id: int | None = None
    documento: str | None = None
    manuale_id: int | None = None

    def giorni(self, oggi: date) -> int:
        return (self.data - oggi).days

    def urgenza(self, oggi: date, soglia: int) -> str:
        """'passata' | 'rossa' (entro 7 giorni) | 'ambra' (entro la soglia) | 'normale'."""
        g = self.giorni(oggi)
        if g < 0:
            return "passata"
        return "rossa" if g <= min(GIORNI_ROSSA, soglia) else "ambra" if g <= soglia else "normale"

    def in_dict(self, oggi: date, soglia: int) -> dict:
        return {"tipo": self.tipo, "tipo_nome": TIPI[self.tipo], "descrizione": self.descrizione,
                "data": self.data.isoformat(), "giorni": self.giorni(oggi), "urgenza": self.urgenza(oggi, soglia),
                "origine": self.origine, "documento_id": self.documento_id, "documento": self.documento,
                "manuale_id": self.manuale_id}


def prepara(conn) -> None:
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'scadenze_manuali'").fetchone() is None:
        with conn:
            conn.executescript(MIGRAZIONE)


class Scadenziario:
    def __init__(self, estrattore: Estrattore):
        self.estrattore, self.indice, self.conn = estrattore, estrattore.indice, estrattore.conn
        prepara(self.conn)

    # ------------------------------------------------------------ dai documenti

    def _decisi(self, doc_id: int) -> dict:
        return {c["campo"]: c["deciso"] for c in self.estrattore.campi(doc_id)["campi"]
                if c["stato"] in ("confermata", "modificata") and c["deciso"] is not None}

    def dai_documenti(self) -> list[ScadenzaStudio]:
        durc, polizze = [], {}
        for d in self.indice.documenti():
            if d["stato"] != "indicizzato" or d["categoria"] not in ("durc", "polizze"):
                continue
            decisi = self._decisi(d["id"])
            if not decisi.get("scadenza"):
                continue
            fine = date.fromisoformat(decisi["scadenza"])
            if d["categoria"] == "durc":
                esito = f" ({decisi['esito']})" if decisi.get("esito") else ""
                durc.append(ScadenzaStudio("durc", f"DURC{esito}", fine, "documento", d["id"], d["nome"]))
            else:
                numero = str(decisi.get("numero") or d["nome"])
                nome = " ".join(x for x in ("Polizza", decisi.get("compagnia"), f"n. {decisi['numero']}"
                                            if decisi.get("numero") else None) if x)
                s = ScadenzaStudio("polizza", nome, fine, "documento", d["id"], d["nome"])
                if numero not in polizze or polizze[numero].data < fine:
                    polizze[numero] = s                     # la stessa polizza rinnovata: conta l'ultima
        uscita = list(polizze.values())
        if durc:
            uscita.append(max(durc, key=lambda s: s.data))  # il DURC più recente sostituisce i precedenti
        return uscita

    def scansioni_senza_data(self) -> list[dict]:
        """DURC e polizze scansionati senza una scadenza a mano collegata: da inserire a mano."""
        collegati = {r[0] for r in self.conn.execute(
            "SELECT documento_id FROM scadenze_manuali WHERE documento_id IS NOT NULL AND chiusa IS NULL")}
        return [{"documento_id": d["id"], "documento": d["nome"], "categoria": d["categoria"]}
                for d in self.indice.documenti()
                if d["stato"] == "scansione" and d["categoria"] in ("durc", "polizze") and d["id"] not in collegati]

    # ------------------------------------------------------------ a mano

    def a_mano(self, anche_chiuse: bool = False) -> list[dict]:
        sql = "SELECT * FROM scadenze_manuali" + ("" if anche_chiuse else " WHERE chiusa IS NULL") + " ORDER BY data, id"
        return [dict(r) for r in self.conn.execute(sql)]

    def aggiungi(self, tipo: str, descrizione: str, data: str, chi: str, documento_id: int | None = None,
                 adesso: datetime | None = None) -> int:
        if tipo not in TIPI_A_MANO:
            raise ScadenzaNonValida(f"tipo non valido (validi: {', '.join(TIPI_A_MANO)})")
        descrizione = " ".join(str(descrizione or "").split())[:200]
        if not descrizione:
            raise ScadenzaNonValida("descrizione obbligatoria (es. «Iscrizione white list Prefettura»)")
        try:
            giorno = date.fromisoformat(str(data))
        except ValueError as e:
            raise ScadenzaNonValida("data non valida (AAAA-MM-GG)") from e
        if documento_id is not None and self.indice.documento(documento_id) is None:
            raise ScadenzaNonValida("documento non trovato")
        with self.conn:
            return self.conn.execute(
                "INSERT INTO scadenze_manuali (tipo, descrizione, data, documento_id, chi, creata) VALUES (?, ?, ?, ?, ?, ?)",
                (tipo, descrizione, giorno.isoformat(), documento_id, str(chi)[:80],
                 (adesso or datetime.now()).isoformat(timespec="seconds"))).lastrowid

    def chiudi(self, manuale_id: int, chi: str, nota: str = "", adesso: datetime | None = None) -> None:
        r = self.conn.execute("SELECT chiusa FROM scadenze_manuali WHERE id = ?", (manuale_id,)).fetchone()
        if r is None:
            raise ScadenzaNonValida("scadenza non trovata")
        if r["chiusa"]:
            raise ScadenzaNonValida("scadenza già chiusa")
        with self.conn:
            self.conn.execute("UPDATE scadenze_manuali SET chiusa = ?, chiusa_da = ?, nota = ? WHERE id = ?",
                              ((adesso or datetime.now()).isoformat(timespec="seconds"), str(chi)[:80],
                               " ".join(str(nota or "").split())[:200], manuale_id))

    # ------------------------------------------------------------ insieme

    def tutte(self) -> list[ScadenzaStudio]:
        nomi = {d["id"]: d["nome"] for d in self.indice.documenti()}
        manuali = [ScadenzaStudio(r["tipo"], r["descrizione"], date.fromisoformat(r["data"]), "a mano",
                                  r["documento_id"], nomi.get(r["documento_id"]), r["id"]) for r in self.a_mano()]
        return sorted(self.dai_documenti() + manuali, key=lambda s: (s.data, s.descrizione))

    def quadro(self, oggi: date, soglia: int) -> dict:
        tutte = [s.in_dict(oggi, soglia) for s in self.tutte()]
        return {"oggi": oggi.isoformat(), "soglia": soglia, "tipi": TIPI, "scadenze": tutte,
                "avvisi": [s for s in tutte if s["urgenza"] != "normale"],
                "da_inserire": self.scansioni_senza_data(), "chiuse": [r for r in self.a_mano(True) if r["chiusa"]]}
