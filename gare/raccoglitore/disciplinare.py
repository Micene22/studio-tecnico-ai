"""Quale dei file scaricati è il disciplinare: prima dal nome, poi dal testo della prima pagina.
Se non è chiaro (nessuno o più di uno) non si tira a indovinare: la gara va «da controllare".
Nelle procedure negoziate il ruolo del disciplinare lo fa la lettera di invito: vale come disciplinare.
"""
import re
import unicodedata

_ESCLUSI = re.compile(r"allegat|modell|modul|dgue|schema|istanz|domanda|fac.?simile|chiariment|faq|quesit|"
                      r"verbal|avviso|offerta|dichiaraz|patto|integrit|tracciabil|privacy|informativa|estratto",
                      re.IGNORECASE)
_NOME_DISCIPLINARE = re.compile(r"disciplinare|lettera.?(d.?)?invito|lett.?invito", re.IGNORECASE)
_NOME_CAPITOLATO = re.compile(r"capitolat|\bcsa\b|cap.?speciale|prestazional", re.IGNORECASE)
_TITOLO = re.compile(r"(?<!\bal )(?<!\bdel )(?<!\bnel )\b(disciplinare\s+(di\s+gara|della\s+procedura|telematico|"
                     r"di\s+procedura)|lettera\s+(d['’]\s*|di\s+)invito)\b", re.IGNORECASE)


def _pulito(testo: str) -> str:
    testo = unicodedata.normalize("NFKC", testo or "")
    return re.sub(r"\s+", " ", testo)


def ruolo_dal_nome(nome: str) -> str:
    """'disciplinare' | 'capitolato' | 'altro'."""
    base = re.sub(r"[_\-.]+", " ", nome.rsplit("/", 1)[-1])
    if _NOME_DISCIPLINARE.search(base) and not _ESCLUSI.search(base):
        return "disciplinare"
    if _NOME_CAPITOLATO.search(base) and not _ESCLUSI.search(base):
        return "capitolato"
    return "altro"


def disciplinare_dal_testo(prima_pagina: str) -> bool:
    """Il titolo della prima pagina dice «Disciplinare di gara» (non «Allegato … al disciplinare»)."""
    inizio = _pulito(prima_pagina)[:2500]
    if re.search(r"^\W*(allegato|modello|mod\.)\b", inizio, re.IGNORECASE):
        return False
    return bool(_TITOLO.search(inizio))


def scegli(file: list[dict], prima_pagina) -> tuple[str | None, str]:
    """file: [{"nome": ...}]; prima_pagina(f) -> testo. Restituisce (nome del disciplinare | None, motivo)."""
    per_nome = [f for f in file if ruolo_dal_nome(f["nome"]) == "disciplinare"]
    if len(per_nome) == 1:
        return per_nome[0]["nome"], "riconosciuto dal nome"
    candidati = per_nome or file
    per_testo = [f for f in candidati if disciplinare_dal_testo(prima_pagina(f))]
    if len(per_testo) == 1:
        return per_testo[0]["nome"], ("riconosciuto dalla prima pagina" if not per_nome
                                      else "più file con il nome del disciplinare: scelto dalla prima pagina")
    if not per_testo and not per_nome:
        return None, "nessun file sembra il disciplinare"
    nomi = ", ".join(f["nome"] for f in (per_testo or per_nome)[:4])
    return None, f"più file sembrano il disciplinare ({nomi})"
