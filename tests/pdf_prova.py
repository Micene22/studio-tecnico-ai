"""Piccolo scrittore di PDF per i test: pagine di testo (Helvetica), nessuna dipendenza.

Una pagina con testo vuoto simula una pagina scansionata (solo immagine, nessun testo estraibile).
"""
from pathlib import Path


def _stringa_pdf(riga: str) -> bytes:
    testo = riga.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"({testo})".encode("cp1252")


def scrivi_pdf(percorso: Path, pagine: list[str]) -> Path:
    oggetti: list[bytes] = []
    n_pagine = len(pagine)
    id_pagine = [4 + 2 * i for i in range(n_pagine)]
    oggetti.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    oggetti.append(f"<< /Type /Pages /Kids [{' '.join(f'{i} 0 R' for i in id_pagine)}] /Count {n_pagine} >>".encode())
    oggetti.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    for i, testo in enumerate(pagine):
        flusso = b""
        if testo:
            flusso = b"BT /F1 10 Tf 40 800 Td 13 TL " + b" ".join(
                _stringa_pdf(r) + b" Tj T*" for r in testo.split("\n")) + b" ET"
        oggetti.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                       f"/Resources << /Font << /F1 3 0 R >> >> /Contents {id_pagine[i] + 1} 0 R >>".encode())
        oggetti.append(f"<< /Length {len(flusso)} >>\nstream\n".encode() + flusso + b"\nendstream")

    corpo = b"%PDF-1.4\n"
    posizioni = []
    for n, ogg in enumerate(oggetti, start=1):
        posizioni.append(len(corpo))
        corpo += f"{n} 0 obj\n".encode() + ogg + b"\nendobj\n"
    xref = len(corpo)
    corpo += f"xref\n0 {len(oggetti) + 1}\n0000000000 65535 f \n".encode()
    corpo += b"".join(f"{p:010d} 00000 n \n".encode() for p in posizioni)
    corpo += f"trailer\n<< /Size {len(oggetti) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    percorso.write_bytes(corpo)
    return percorso
