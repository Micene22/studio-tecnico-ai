"""Il DOCX delle bozze: intestazione «BOZZA - NON INVIARE» su ogni pagina, tabelle etichetta/valore/fonte e, in testa,
l'elenco «Campi da controllare», riempito da solo con ogni campo rimasto vuoto."""
import io
import re
from datetime import datetime

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt, RGBColor

BOZZA = "BOZZA - NON INVIARE"
VUOTO = "________________"
DA_DICHIARARE = "da dichiarare"
ROSSO, GRIGIO = RGBColor(0xB0, 0x2A, 0x2A), RGBColor(0x66, 0x66, 0x66)
_CONTROLLO = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")      # vietati nell'XML del DOCX


def _t(v) -> str:
    return _CONTROLLO.sub("", str(v if v is not None else ""))


class Bozza:
    def __init__(self, titolo: str, gara: dict, traccia: str, quando: datetime, demo: bool = False):
        self.controllare: list[str] = []
        self.d = d = Document()
        d.core_properties.title, d.core_properties.author = f"{BOZZA} · {titolo}", "Gestionale gare"
        d.core_properties.created = d.core_properties.modified = quando.replace(tzinfo=None)
        d.styles["Normal"].font.name, d.styles["Normal"].font.size = "Calibri", Pt(10.5)
        s = d.sections[0]
        s.page_width, s.page_height = Cm(21), Cm(29.7)
        s.left_margin = s.right_margin = Cm(2)
        self._riga_fissa(s.header.paragraphs[0], BOZZA + (" · DATI DI DEMO" if demo else ""), 12, ROSSO)
        self._riga_fissa(s.footer.paragraphs[0], f"{BOZZA} · {gara['id_fonte']} · {titolo} · {quando:%d/%m/%Y %H:%M}", 8, GRIGIO)
        d.add_heading(titolo, 0)
        self.nota(traccia, forte=True)
        if demo:
            self.nota("Dati di demo: studio, persone e documenti sono fittizi.", forte=True)
        d.add_heading("Campi da controllare", 1)
        self._segnaposto = d.add_paragraph()          # l'elenco si scrive alla fine, qui

    @staticmethod
    def _riga_fissa(p, testo, punti, colore):
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(_t(testo))
        r.bold, r.font.size, r.font.color.rgb = True, Pt(punti), colore

    def segnala(self, testo: str) -> None:
        if testo not in self.controllare:
            self.controllare.append(testo)

    def titolo(self, testo: str, livello: int = 1) -> None:
        self.d.add_heading(_t(testo), livello)

    def testo(self, testo: str) -> None:
        self.d.add_paragraph(_t(testo))

    def nota(self, testo: str, forte: bool = False) -> None:
        r = self.d.add_paragraph().add_run(_t(testo))
        r.italic, r.bold = not forte, forte
        if not forte:
            r.font.size, r.font.color.rgb = Pt(9), GRIGIO

    def punti(self, righe: list[str]) -> None:
        for r in righe:
            self.d.add_paragraph(_t(r), style="List Bullet")

    def tabella(self, testate: list[str], righe: list[list]) -> None:
        t = self.d.add_table(rows=1, cols=len(testate))
        t.style = "Table Grid"
        for c, x in zip(t.rows[0].cells, testate):
            c.paragraphs[0].add_run(_t(x)).bold = True
        for riga in righe:
            for c, x in zip(t.add_row().cells, riga):
                c.text = _t(x)
        self.d.add_paragraph()

    def campi(self, sezione: str, righe: list[tuple]) -> None:
        """righe: (etichetta, valore, fonte). Valore vuoto: resta vuoto nel documento e va in «Campi da controllare»."""
        uscita = []
        for etichetta, valore, fonte in righe:
            manca = valore in (None, "", [])
            if manca:
                self.segnala(f"{sezione}: {etichetta} (manca)")
            uscita.append([etichetta, VUOTO if manca else valore, "da compilare" if manca else fonte or ""])
        self.tabella(["Campo", "Valore", "Da dove viene"], uscita)

    def dichiarazioni(self, sezione: str, righe: list[str]) -> None:
        """Mai presunte: ogni riga resta «da dichiarare», con le caselle vuote, finché la persona non le compila."""
        self.tabella(["Dichiarazione", "Risposta"], [[r, f"☐ Sì   ☐ No   ({DA_DICHIARARE})"] for r in righe])
        self.segnala(f"{sezione}: {len(righe)} {'risposta' if len(righe) == 1 else 'risposte'} {DA_DICHIARARE}")

    def firma(self) -> None:
        self.titolo("Luogo, data e firma", 2)
        self.tabella(["Luogo e data", "Firma"], [[VUOTO, VUOTO]])
        self.segnala("Luogo, data e firma: li mette la persona sul documento definitivo")

    def byte(self) -> bytes:
        righe = self.controllare or ["Nessun campo vuoto: rileggere comunque tutto."]
        for i, r in enumerate(righe):
            p = self._segnaposto if i == len(righe) - 1 else self._segnaposto.insert_paragraph_before()
            p.style = self.d.styles["List Bullet"]
            p.add_run(_t(r))
        buf = io.BytesIO()
        self.d.save(buf)
        return buf.getvalue()
