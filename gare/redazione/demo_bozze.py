"""Le bozze della DEMO: la gara della demo con «Partecipo», lo «Studio Associato Demo», documenti fittizi.
Si leggono i dati della demo (demo/dati_demo.json) senza database né AI. Rilanciare non riscrive: se un tipo di bozza
c'è già si salta, così arrivano solo i tipi nuovi."""
import json
import os
from datetime import datetime, time
from pathlib import Path

from gare import demo
from gare.redazione import contesto, prodotti


def gara_e_scheda(dati: dict) -> tuple[dict, dict]:
    t = dati["tabelle"]
    decisione = next(d for d in t["decisioni"] if d["decisione"] == "partecipo")
    versioni = {b["id"]: b for b in t["bandi"] if b["id_procedura"] == decisione["id_procedura"]}
    b = versioni[max(versioni)]
    s = max((x for x in t["schede_gara"] if x["bando_id"] in versioni and x["stato"] == "completa"), key=lambda x: x["id"])
    gara = {"id_fonte": b["id_fonte"], "id_procedura": b["id_procedura"], "titolo": b["titolo"],
            "stazione": b["stazione_appaltante"], "scadenza": b["scadenza"]}
    return gara, {"scheda": s["scheda"], "calcoli": s["calcoli"], "qualita": s["qualita"],
                  "non_verificate": s["citazioni_non_verificate"]}


def _data_della_demo(id_fonte: str, quando: datetime, base: Path | None) -> None:
    """La data dei file è quella della demo: il gioco la mostra come «ultimo lavoro» dell'agente."""
    for x in prodotti.elenco(id_fonte, base):
        os.utime(prodotti.percorso_file(id_fonte, x["file"], base), (quando.timestamp(),) * 2)


def prepara(base: Path | None = None, radice_studio: Path | None = None) -> str:
    prima = os.environ.get("MODALITA_DEMO")
    os.environ["MODALITA_DEMO"] = "1"                 # profilo, archivio e scritte della demo, mai quelli veri
    try:
        gara, scheda = gara_e_scheda(json.loads(demo.FILE_DATI.read_text(encoding="utf-8")))
        presenti = {x["tipo"] for x in prodotti.elenco(gara["id_fonte"], base)}
        mancano = [t for t in prodotti.TIPI if t not in presenti]
        quando = datetime.combine(demo.data_demo(), time(9, 0))
        if not mancano:
            _data_della_demo(gara["id_fonte"], quando, base)
            return f"Bozze della demo già pronte per {gara['id_fonte']}"
        studio = contesto.leggi_studio(quando.date(), radice=radice_studio)
        nuovi = prodotti.crea(contesto.costruisci(gara, scheda, quando, studio), mancano, base=base)
        _data_della_demo(gara["id_fonte"], quando, base)
        return f"Bozze della demo per {gara['id_fonte']}: {', '.join(nuovi)}"
    finally:
        if prima is None:
            os.environ.pop("MODALITA_DEMO")
        else:
            os.environ["MODALITA_DEMO"] = prima
