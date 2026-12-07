"""Il riassunto dell'archivio dello studio per l'edificio del campus e i suoi tre agenti (compito 17, blocco 3, f).

Solo numeri e nomi dei file: mai il testo dei documenti (i CV hanno dati personali). Se l'archivio non c'è non lo crea;
se non si legge, lo dice e il campus resta intatto.
"""
from datetime import date

from gare.studio import archivio as arc


def vuoto() -> dict:
    return {"esiste": False, "errore": None, "documenti": 0, "indicizzati": 0, "scansioni": 0, "solo_file": 0,
            "pezzi": 0, "con_vettore": 0, "ultimo_caricamento": None, "ultimo_documento": None,
            "estratti": 0, "da_estrarre": 0, "da_decidere": 0, "ultima_estrazione": None, "errori_estrazione": [],
            "modello_estrazione": None, "scadenze": 0, "avvisi": 0, "rosse": 0, "da_inserire": 0, "prossima": None,
            "soglia": None}


def riassunto(oggi: date, soglia: int, radice=None) -> dict:
    r = vuoto()
    radice = radice or arc.radice_predefinita()
    if not (radice / "indice.db").exists():
        return r
    try:
        from gare.studio.estrazione import CAMPI, Estrattore
        from gare.studio.scadenze import Scadenziario

        a = arc.ArchivioStudio(radice)
        e = Estrattore(a.indice)
        documenti = a.indice.documenti()
        conteggi = a.indice.conteggi()
        r.update(esiste=True, documenti=len(documenti), pezzi=conteggi["pezzi"], con_vettore=conteggi["con_vettore"],
                 indicizzati=sum(d["stato"] == "indicizzato" for d in documenti),
                 scansioni=sum(d["stato"] == "scansione" for d in documenti),
                 solo_file=sum(d["stato"] == "solo_file" for d in documenti))
        if documenti:
            u = max(documenti, key=lambda d: d["caricato"])
            r.update(ultimo_caricamento=u["caricato"], ultimo_documento=u["nome"])
        for d in documenti:
            if d["stato"] != "indicizzato" or d["categoria"] not in CAMPI:
                continue
            c = e.campi(d["id"])
            if c["modello"]:
                r["estratti"] += 1
                r["da_decidere"] += c["da_decidere"]
            else:
                r["da_estrarre"] += 1
        u = e.conn.execute("SELECT e.*, d.nome FROM estrazioni e JOIN documenti d ON d.id = e.documento_id "
                           "ORDER BY e.id DESC LIMIT 1").fetchone()
        if u:
            r.update(ultima_estrazione={"documento": u["nome"], "esito": u["esito"], "quando": u["creato"],
                                        "secondi": u["secondi"]}, modello_estrazione=u["modello"])
        r["errori_estrazione"] = [f"{x['creato'][:16].replace('T', ' ')} · {x['nome']}: {x['errore']}" for x in e.conn.execute(
            "SELECT e.creato, e.errore, d.nome FROM estrazioni e JOIN documenti d ON d.id = e.documento_id "
            "WHERE e.esito = 'errore' ORDER BY e.id DESC LIMIT 3")]
        q = Scadenziario(e).quadro(oggi, soglia)
        future = [s for s in q["scadenze"] if s["giorni"] >= 0]
        r.update(scadenze=len(q["scadenze"]), avvisi=len(q["avvisi"]),
                 rosse=sum(s["urgenza"] in ("rossa", "passata") for s in q["avvisi"]), da_inserire=len(q["da_inserire"]),
                 prossima=future[0] if future else None, soglia=soglia)
    except Exception as ex:                                       # indice rovinato o bloccato: mai il contenuto
        return vuoto() | {"esiste": True, "errore": f"archivio dello studio non leggibile ({type(ex).__name__})"}
    return r
