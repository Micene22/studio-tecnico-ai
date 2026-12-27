"""Compito 15, punto 1: /gioco aperto in MODALITÀ REALE (demo=false, «Avvia ora» disponibile) con l'API simulata.
Il test fallisce a qualunque errore in console, eccezione JavaScript o chiamata a una /api non prevista.

Nessuna rete esterna e nessun database: un piccolo server locale serve vetrina/ e risponde a /api con i file di
tests/dati/gioco_reale/ (dati della demo portati in modalità reale). Il browser è Edge headless via CDP; se Edge
non c'è il test si salta. Nessun giro parte: la POST di /api/giro/avvia risponde il server finto.
"""
import asyncio
import json
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import pytest

CARTELLA = Path(__file__).resolve().parent.parent
DATI = Path(__file__).parent / "dati" / "gioco_reale"
EDGE = next((p for p in (Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
                         Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")) if p.exists()), None)
TOKEN = "token-di-prova"

websockets = pytest.importorskip("websockets")
uvicorn = pytest.importorskip("uvicorn")
pytestmark = pytest.mark.skipif(EDGE is None, reason="serve Microsoft Edge per aprire /gioco")


def _porta_libera() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def giro_finito_di_prova() -> dict:
    """Ultimo giro finito da poco (il riquadro di fine giro vale 24 ore): valori evidentemente di prova."""
    from datetime import datetime, timedelta

    ora = datetime.now().astimezone()
    righe = ["Bandi nuovi: 0 (PROVA)", "Documenti raccolti: 0 gare (PROVA) · da caricare a mano: 0",
             "Schede fatte: 0 (PROVA)", "Spesa del giro: 0,00 € (PROVA)"]
    return {"giro": "manuale", "modo": "manuale", "esito": "ok", "inizio": (ora - timedelta(minutes=3)).isoformat(),
            "fine": (ora - timedelta(minutes=1)).isoformat(), "passi": {}, "numeri": {"righe": righe}}


def redazione_di_prova(versioni: int = 1) -> dict:
    """Compito 17, blocco 4: le bozze di una gara; ogni POST ne aggiunge una versione, le vecchie restano."""
    bozze = [{"tipo": t, "nome": n, "file": f"{t}_PROVA_v{v}.docx", "versione": v, "byte": 1, "creato": "2026-12-01T09:00:00"}
             for t, n in (("domanda", "Domanda di PROVA"), ("dgue", "DGUE di PROVA")) for v in range(versioni, 0, -1)]
    return {"id_procedura": "98adc4b0-1cec-42d0-9204-acb29a66e2fc", "id_fonte": "795324-2026", "titolo": "Gara di PROVA",
            "perche_no": None, "bozze": bozze, "tipi": {}, "demo": False}


def _app(chiamate: list, sconosciute: list, giro_finito: bool = False, corpi: list | None = None):
    corpi = [] if corpi is None else corpi
    from starlette.applications import Starlette
    from starlette.responses import HTMLResponse, JSONResponse, Response
    from starlette.routing import Mount, Route
    from starlette.staticfiles import StaticFiles

    versioni = [1]
    ultimo = giro_finito_di_prova()             # uno solo: orari nuovi a ogni richiesta sembrerebbero un altro giro

    def leggi(nome):
        return json.loads((DATI / f"{nome}.json").read_text(encoding="utf-8"))

    async def pagina(_r):
        html = (CARTELLA / "vetrina" / "gioco.html").read_text(encoding="utf-8").replace("__TOKEN__", TOKEN)
        return HTMLResponse(html)

    async def api(r):
        nome = r.url.path.removeprefix("/api/")
        chiamate.append((r.method, nome))
        if r.headers.get("x-gestionale-token") != TOKEN:
            sconosciute.append(f"senza token: {nome}")
            return JSONResponse({"errore": "token"}, status_code=401)
        if nome == "redazione/file":                                                                # 17, blocco 4
            corpi.append(dict(r.query_params))
            return Response(b"PK" + bytes([5, 6]) + bytes(18), media_type="application/zip")
        if nome == "redazione":
            if r.method == "POST":
                corpi.append(await r.json())
                versioni[0] += 1
                return JSONResponse(redazione_di_prova(versioni[0]) | {"messaggio": "PROVA: bozze non salvate"})
            return JSONResponse({"demo": False, "gare": [redazione_di_prova(versioni[0])]})
        if nome == "fascicolo/zip":                                                                 # 17, blocco 2
            return Response(b"PK" + bytes([5, 6]) + bytes(18), media_type="application/zip")
        if nome == "giro/avvia":
            return JSONResponse({"avviato": True, "pid": 0, "messaggio": "PROVA: nessun giro vero"})
        if nome == "decisione" or nome == "chiave" or nome == "impostazioni":
            return JSONResponse({"ok": True, "messaggio": "PROVA: non salvato"})
        if r.method == "POST" and nome in ("sintesi", "coda/rifai", "ricerca", "raccoglitore/riprova"):   # blocco 3
            return JSONResponse({"ok": True, "stato": "ok", "messaggio": f"PROVA: {nome} non eseguito", "problemi": []})
        if r.method == "POST" and nome in ("documenti/fine", "da_associare"):                       # blocco 4
            return JSONResponse({"ok": True, "stato": "scaricati", "messaggio": f"PROVA: {nome} non eseguito"})
        if r.method == "POST" and nome == "checklist":                                              # 17, blocco 1
            corpi.append(await r.json())
            c = leggi("fascicolo")["checklist"]
            c["voci"][2]["fatto"] = True
            return JSONResponse(c)
        if r.method == "POST" and nome == "profilo":                                                # blocco 5
            corpi.append(await r.json())
            return JSONResponse(leggi("profilo") | {"messaggio": "PROVA: profilo non salvato", "avvisi": []})
        if r.method == "POST" and nome == "documenti":
            corpi.append(await r.body())
            return JSONResponse(leggi("documenti") | {"messaggio": "PROVA: file non salvato"})
        if (DATI / f"{nome}.json").exists():
            d = leggi(nome)
            if giro_finito and nome in ("stato", "giro"):
                (d["giro"] if nome == "stato" else d)["ultimo"] = ultimo
            if giro_finito and nome == "podio":                 # 5/12: tre gare sul podio, carte da non sovrapporre
                d["podio"] = [d["podio"][0]] + [d["podio"][0] | {"posto": n, "id_procedura": f"prova-{n}",
                                                                  "titolo": f"Gara di PROVA numero {n} con un titolo lungo"}
                                                 for n in (2, 3)]
            if nome == "gare":                                  # la fixture è una sola: il filtro lo rimanda il server
                d["filtro"] = r.query_params.get("filtro") or "tutte"
            if nome == "fascicolo":                             # compito 17, blocco 4
                d["redazione"] = redazione_di_prova(versioni[0])
            if nome == "stato":
                d["agenti"].append(d["agenti"][0] | {"chiave": "dgue", "ufficio": "redazione", "nome": "Compilatore di PROVA"})
            if nome in ("stato", "fascicolo"):                  # compito 16: manca il profilo vero → avviso fisso
                d["curriculum_esempio"] = giro_finito
            return JSONResponse(d)
        sconosciute.append(nome)
        return JSONResponse({"errore": f"api non prevista nel test: {nome}"}, status_code=404)

    async def favicon(_r):                      # il server vero la serve (Streamlit)
        return Response(status_code=204)

    return Starlette(routes=[Route("/gioco", pagina), Route("/favicon.ico", favicon), Route("/api/{p:path}", api, methods=["GET", "POST"]),
                             Mount("/gioco", StaticFiles(directory=CARTELLA / "vetrina"))])


class _Server(uvicorn.Server):
    def install_signal_handlers(self):
        pass


async def _apri_gioco(url: str, porta_cdp: int, profilo: str, giro_finito: bool = False) -> tuple[list, dict]:
    errori = []
    edge = subprocess.Popen([str(EDGE), "--headless=new", f"--remote-debugging-port={porta_cdp}",
                             f"--user-data-dir={profilo}", "--no-first-run", "--enable-unsafe-swiftshader",
                             "--ignore-gpu-blocklist", "--window-size=1600,900", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                pagine = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{porta_cdp}/json").read())
                break
            except OSError:
                await asyncio.sleep(0.5)
        else:
            pytest.fail("Edge headless non risponde")
        ws_url = next(p["webSocketDebuggerUrl"] for p in pagine if p["type"] == "page")
        async with websockets.connect(ws_url, max_size=80_000_000) as ws:
            n = 0

            async def cdp(metodo, **parametri):
                nonlocal n
                n += 1
                mio = n
                await ws.send(json.dumps({"id": mio, "method": metodo, "params": parametri}))
                while True:
                    m = json.loads(await asyncio.wait_for(ws.recv(), 60))
                    tipo = m.get("method")
                    if tipo == "Runtime.exceptionThrown":
                        d = m["params"]["exceptionDetails"]
                        errori.append("eccezione: " + str(d.get("exception", {}).get("description") or d.get("text")))
                    elif tipo == "Runtime.consoleAPICalled" and m["params"]["type"] in ("error", "assert"):
                        errori.append("console: " + " ".join(str(a.get("value", a.get("description")))
                                                             for a in m["params"]["args"]))
                    elif tipo == "Log.entryAdded" and m["params"]["entry"]["level"] == "error":
                        e = m["params"]["entry"]
                        errori.append(f"log: {e.get('text')} {e.get('url', '')}")
                    if m.get("id") == mio:
                        return m.get("result", {})

            async def js(codice):
                r = await cdp("Runtime.evaluate", expression=codice, returnByValue=True, awaitPromise=True)
                if "exceptionDetails" in r:
                    errori.append("nel test: " + str(r["exceptionDetails"].get("exception", {}).get("description")))
                return r.get("result", {}).get("value")

            async def attendi(condizione, secondi=60):
                for _ in range(int(secondi * 4)):
                    if await js(condizione):
                        return True
                    await asyncio.sleep(0.25)
                return False

            await cdp("Runtime.enable")
            await cdp("Log.enable")
            await cdp("Page.enable")
            await cdp("Page.navigate", url=url)
            pronta = await attendi("!!window.gioco && !document.getElementById('caricamento')", 90)
            await asyncio.sleep(2)
            esito = {"pronta": pronta}
            if pronta and giro_finito:
                esito["fine_giro"] = await js("document.querySelector('#fine-giro')?.innerText || ''")
                await js("document.querySelector('#fine-giro .ho-visto').click()")
                esito["chiuso"] = await js("!document.querySelector('#fine-giro')")
                await js("gioco.api('/api/stato')")
                for p in ("esecuzione", "impostazioni"):          # 5/12: dopo «Ho visto» il riquadro non torna
                    await js(f"document.querySelector('[data-pannello={p}]').click()")
                    await asyncio.sleep(0.8)
                esito["ricomparso"] = await js("!!document.querySelector('#fine-giro')")
                esito["sborda"] = await js("""(() => { const p = document.querySelector('#pannello .corpo');
                  return !!p && p.scrollWidth > p.clientWidth + 1; })()""")
            if pronta and giro_finito:
                esito["carte_podio"] = await js("""(() => {
                  const r = [...document.querySelectorAll('.carta-podio')].map((e) => e.getBoundingClientRect());
                  const sovrapposte = r.some((a, i) => r.some((b, j) => i < j && a.left < b.right && b.left < a.right
                                                                          && a.top < b.bottom && b.top < a.bottom));
                  return {quante: r.length, sovrapposte};
                })()""")
                await js("gioco.apriBacheca()")
                await asyncio.sleep(1.5)
                esito["avviso_bacheca"] = await js("!!document.querySelector('#pannello .avviso-cv')")
            if pronta:
                esito["avvia_visibile"] = await js("!document.querySelector('#avvia-ora').hidden")
                await js("document.querySelector('#avvia-ora').click()")
                esito["conferma"] = await attendi("!!document.querySelector('.conferma-giro')", 10)
                if esito["conferma"]:
                    await js("document.querySelector('.conferma-giro').click()")
                    await asyncio.sleep(1)
                await js("gioco.apriAgente({agente: 'raccoglitore'})")
                await asyncio.sleep(1)
                for p in ("impostazioni", "spesa", "chiavi", "esecuzione"):
                    await js(f"document.querySelector('[data-pannello={p}]').click()")
                    await asyncio.sleep(0.6)
                await js("gioco.apriFascicolo('98adc4b0-1cec-42d0-9204-acb29a66e2fc')")
                await asyncio.sleep(1.5)
                esito["fascicolo"] = await js("!!document.querySelector('#fascicolo:not([hidden])')")
                await js("document.querySelector('#fascicolo [data-k=requisiti]').click()")
                await asyncio.sleep(0.5)
                esito["avviso_fascicolo"] = await js("!!document.querySelector('#fascicolo .avviso-cv')")
                esito["log"] = await js("document.querySelectorAll('pre.log').length")
                # compito 16, blocco 2: Archivio, Calendario a elenco, tendina dei modelli, «Vai a» del Raccoglitore
                await js("document.querySelector('#fascicolo .chiudi')?.click()")
                await js("document.querySelector('[data-vai=archivio]').click()")
                esito["archivio"] = await attendi("document.querySelectorAll('.risultati-archivio .voce').length > 0", 10)
                await js("document.querySelector('.chip-filtro[data-f=da_leggere]').click()")
                await asyncio.sleep(0.8)
                esito["chip"] = await js("document.querySelector('.chip-filtro.scelto')?.dataset.f")
                await js("gioco.luoghi.apriCalendario()")
                await asyncio.sleep(1.5)
                await js("document.querySelector('.vista-calendario [data-v=elenco]').click()")
                await asyncio.sleep(0.5)
                esito["elenco"] = await js("document.querySelectorAll('.elenco-scadenze tr[data-id]').length")
                esito["proroga"] = await js("!!document.querySelector('#pannello .proroga')")
                await js("document.querySelector('[data-pannello=impostazioni]').click()")
                esito["tendina"] = await attendi("!!document.querySelector('select[name=modello_locale]')", 10)
                await js("gioco.apriAgente({agente: 'raccoglitore'})")
                await asyncio.sleep(1)
                esito["vai_a"] = await js("document.querySelector('[data-vai-luogo]')?.innerText || ''")
                # la risposta dell'Archivio arriva quando nel pannello c'è già altro: nessun errore, nessuna larghezza rimasta
                await js("gioco.apriArchivio(); document.querySelector('[data-pannello=spesa]').click()")
                await asyncio.sleep(1.5)
                esito["largo_rimasto"] = await js("document.querySelector('#pannello').classList.contains('largo')")
                # compito 16, blocco 3: azioni con conferma nel fascicolo e «Cerca ora» del Ricercatore
                await js("gioco.apriFascicolo('98adc4b0-1cec-42d0-9204-acb29a66e2fc')")
                await asyncio.sleep(1.5)
                await js("document.querySelector('#fascicolo [data-k=sintesi]').click()")
                await asyncio.sleep(0.3)
                esito["sintesi"] = await js("document.querySelector('#fascicolo .sintesi')?.innerText || ''")
                await js("document.querySelector('#fascicolo [data-azione=sintesi] button').click()")
                esito["conferma_sintesi"] = await attendi(
                    "(document.querySelector('#fascicolo .conferma-azione')?.innerText || '').includes('curriculum resta qui')", 10)
                await js("document.querySelector('#fascicolo .conferma-azione .si').click()")
                await asyncio.sleep(2)
                esito["dopo_sintesi"] = await js("document.querySelector('#fascicolo [data-k=sintesi]')?.classList.contains('attiva')")
                for scheda, azione in (("scheda", "rifai_scheda"), ("gara", "riprova_raccolta")):
                    await js(f"document.querySelector('#fascicolo [data-k={scheda}]').click()")
                    await asyncio.sleep(0.3)
                    await js(f"document.querySelector('#fascicolo [data-azione={azione}] button').click()")
                    await asyncio.sleep(0.3)
                    await js("document.querySelector('#fascicolo .conferma-azione .si').click()")
                    await asyncio.sleep(0.8)
                    esito[azione] = await js(f"document.querySelector('#fascicolo [data-azione={azione}]')?.innerText || ''")
                # compito 16, blocco 4: documenti caricati a mano (D2) e cartella da associare (D3)
                await js("document.querySelector('#fascicolo [data-k=gara]').click()")
                esito["documenti"] = await attendi("document.querySelectorAll('.documenti-gara input[name=disciplinare]').length === 2", 10)
                await js("""(() => { const dt = new DataTransfer(); dt.items.add(new File(['%PDF-1.4 PROVA'], 'prova.pdf'));
                    const i = document.querySelector('.documenti-gara input[type=file]'); i.files = dt.files;
                    i.dispatchEvent(new Event('change')); })()""")
                esito["caricato"] = await attendi("(document.querySelector('#avviso')?.innerText || '').includes('file non salvato')", 10)
                await asyncio.sleep(0.5)
                await js("document.querySelector('.documenti-gara .fine-documenti').click()")
                esito["fine"] = await attendi("(document.querySelector('#avviso')?.innerText || '').includes('documenti/fine')", 10)
                await asyncio.sleep(1)
                await js("document.querySelector('#fascicolo .chiudi')?.click()")
                await js("gioco.apriAgente({agente: 'raccoglitore'})")
                esito["da_associare"] = await attendi("document.querySelectorAll('.elenco-associare li').length === 2", 10)
                esito["proposta"] = await js("document.querySelector('.elenco-associare select')?.value || ''")
                await js("document.querySelector('.elenco-associare .associa').click()")
                esito["associato"] = await attendi("(document.querySelector('#avviso')?.innerText || '').includes('da_associare')", 10)
                await js("document.querySelector('#fascicolo .chiudi')?.click()")
                # compito 17, blocco 1: checklist nel fascicolo e avvisi in Bacheca
                await js("gioco.apriBacheca()")
                esito["avvisi_checklist"] = await attendi("document.querySelectorAll('.avvisi-checklist li').length === 2", 10)
                await js("document.querySelector('[data-checklist]').click()")
                esito["checklist"] = await attendi("document.querySelectorAll('#fascicolo .checklist:not(.precedenti) li').length === 6"
                                                   " && document.querySelectorAll('#fascicolo .checklist.precedenti li').length === 1", 10)
                await js("document.querySelectorAll('#fascicolo .checklist:not(.precedenti) input[type=checkbox]')[2].click()")
                esito["spuntata"] = await attendi("document.querySelectorAll('#fascicolo .checklist:not(.precedenti) li.fatta').length === 2", 10)
                await js("const s = document.querySelector('#fascicolo .checklist.precedenti select.verso');"
                         " s.value = 'doc:0123456789ab'; document.querySelector('#fascicolo .checklist.precedenti .ricollega').click()")
                esito["ricollegata"] = await attendi("document.querySelectorAll('#fascicolo .checklist li').length > 0", 10)
                # compito 17, blocco 2: scheda Fascicolo e «Scarica ZIP» (il clic sul link si intercetta: niente file sul disco)
                await js("document.querySelector('#fascicolo .schede-fascicolo [data-k=zip]').click()")
                esito["zip"] = await attendi("document.querySelectorAll('#fascicolo .contenuto-zip li').length === 7"
                                             " && document.querySelectorAll('#fascicolo .contenuto-zip li.manca').length === 1", 10)
                await js("window.scaricato = null; HTMLAnchorElement.prototype.click = function () { window.scaricato = this.download; };"
                         " document.querySelector('#fascicolo .scarica-zip').click()")
                esito["scaricato"] = await attendi("window.scaricato === 'Fascicolo_795324-2026.zip'", 10)
                # compito 17, blocco 4: le bozze, dal fascicolo e dagli agenti dell'Ufficio Redazione
                await js("document.querySelector('#fascicolo [data-bozza]').click()")
                esito["bozza"] = await attendi("window.scaricato === 'domanda_PROVA_v1.docx'", 10)
                await js("document.querySelector('#fascicolo .prepara-bozze').click()")
                esito["nuova_versione"] = await attendi(
                    "document.querySelector('#fascicolo:not([hidden]) [data-bozza]')?.dataset.bozza === 'domanda_PROVA_v2.docx'"
                    " && document.querySelectorAll('#fascicolo details [data-bozza]').length === 2", 10)
                await js("gioco.apriAgente({agente: 'dgue'})")
                esito["redazione"] = await attendi("document.querySelectorAll('#pannello .gara-redazione > div > .elenco-bozze li').length === 2", 10)
                await js("document.querySelector('#pannello .chiudi')?.click()")
                await js("document.querySelector('#fascicolo .chiudi')?.click()")
                # compito 16, blocco 5: 🏢 Studio, ricerca e curriculum
                await js("document.querySelector('[data-pannello=studio]').click()")
                esito["studio"] = await attendi("document.querySelectorAll('.griglia-regioni input:checked').length === 2", 10)
                await js("document.querySelector('.corpo-studio form button.primario').click()")
                esito["salva_ricerca"] = await attendi("(document.querySelector('#avviso')?.innerText || '').includes('profilo non salvato')", 10)
                await asyncio.sleep(0.5)
                await js("document.querySelector('.schede-studio [data-s=curriculum]').click()")
                await asyncio.sleep(0.5)
                await js("document.querySelector('.aggiungi-servizio').click()")
                esito["servizi"] = await js("document.querySelectorAll('.curriculum .servizio').length")
                await js("""(() => { const s = [...document.querySelectorAll('.curriculum .servizio')].pop();
                    s.querySelector('[name=id_opera]').value = 'S.03'; s.querySelector('[name=anno]').value = '2025';
                    s.querySelector('[name=importo_lavori]').value = '300000'; s.querySelector('[name=quota]').value = '60';
                    s.querySelector('[name=prestazioni]').value = 'esecutivo, DL';
                    document.querySelector('.curriculum button.primario').click(); })()""")
                await asyncio.sleep(1)
                await js("document.querySelector('#pannello .chiudi')?.click()")
                await js("gioco.apriAgente({agente: 'ricercatore'})")
                await asyncio.sleep(0.5)
                await js("document.querySelector('.avvia-ricerca').click()")
                esito["cerca_ora"] = await attendi(
                    "(document.querySelector('.avanzamento-ricerca')?.innerText || '').includes('Ricerca di prova conclusa')", 10)
                await cdp("Runtime.evaluate", expression="1")          # raccoglie gli ultimi messaggi
        return errori, esito
    finally:
        edge.terminate()
        try:
            edge.wait(10)
        except subprocess.TimeoutExpired:
            edge.kill()


@pytest.mark.parametrize("giro_finito", [False, True], ids=["senza_giri", "giro_appena_finito"])
def test_gioco_in_modalita_reale_senza_errori_in_console(giro_finito):
    chiamate, sconosciute = [], []
    porta = _porta_libera()
    corpi = []
    server = _Server(uvicorn.Config(_app(chiamate, sconosciute, giro_finito, corpi), host="127.0.0.1", port=porta, log_level="warning"))
    filo = threading.Thread(target=server.run, daemon=True)
    filo.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    try:
        with tempfile.TemporaryDirectory() as profilo:
            errori, esito = asyncio.run(_apri_gioco(f"http://127.0.0.1:{porta}/gioco", _porta_libera(), profilo,
                                                     giro_finito))
    finally:
        server.should_exit = True
        filo.join(10)
    assert errori == [], "errori nel browser:\n" + "\n".join(errori)
    assert sconosciute == []
    assert esito["pronta"], "la pagina non ha finito di caricarsi"
    assert esito["avviso_fascicolo"] is giro_finito          # avviso solo se manca il profilo vero
    assert esito["archivio"] and esito["chip"] == "da_leggere"
    assert esito["elenco"] > 0 and esito["proroga"] and esito["tendina"]
    assert "Archivio" in esito["vai_a"] and "Da caricare a mano" in esito["vai_a"]
    assert esito["largo_rimasto"] is False
    assert "(PROVA)" in esito["sintesi"] and esito["conferma_sintesi"] and esito["dopo_sintesi"]
    assert "PROVA: coda/rifai" in esito["rifai_scheda"] and "PROVA: raccoglitore/riprova" in esito["riprova_raccolta"]
    assert esito["cerca_ora"]
    assert esito["documenti"] and esito["caricato"] and esito["fine"] and [c for c in corpi if isinstance(c, bytes)] == [b"%PDF-1.4 PROVA"]
    assert esito["da_associare"] and esito["proposta"] == "98adc4b0-1cec-42d0-9204-acb29a66e2fc" and esito["associato"]
    assert ("POST", "documenti/fine") in chiamate and ("POST", "da_associare") in chiamate
    assert esito["avvisi_checklist"] and esito["checklist"] and esito["spuntata"]
    assert esito["zip"] and esito["scaricato"] and ("GET", "fascicolo/zip") in chiamate
    assert {"id_procedura": "98adc4b0-1cec-42d0-9204-acb29a66e2fc", "azione": "spunta", "chiave": "scadenza:offerta",
            "fatto": True, "nota": ""} in corpi
    assert {"id_procedura": "98adc4b0-1cec-42d0-9204-acb29a66e2fc", "azione": "ricollega", "chiave": "doc:fedcba987654",
            "verso": "doc:0123456789ab"} in corpi
    assert esito["bozza"] and esito["nuova_versione"] and esito["redazione"]
    assert {"id_procedura": "98adc4b0-1cec-42d0-9204-acb29a66e2fc"} in corpi
    assert {"id": "98adc4b0-1cec-42d0-9204-acb29a66e2fc", "file": "domanda_PROVA_v1.docx"} in corpi
    assert esito["studio"] and esito["salva_ricerca"] and esito["servizi"] == 2
    profili = [c for c in corpi if isinstance(c, dict) and "parte" in c]
    assert [c["parte"] for c in profili] == ["ricerca", "curriculum"]
    assert profili[0]["dati"]["regioni"] == ["Lazio", "Molise"] and profili[0]["dati"]["importo_max"] is None
    nuovo = profili[1]["dati"]["servizi"][1]
    assert nuovo == {"id_opera": "S.03", "descrizione": "", "committente": "", "anno": 2025, "data_fine": None,
                     "importo_lavori": 300000, "prestazioni": ["esecutivo", "DL"], "quota": 0.6}
    assert ("POST", "ricerca") in chiamate and ("GET", "sintesi") in chiamate
    if giro_finito:
        assert esito["carte_podio"] == {"quante": 3, "sovrapposte": False}
        assert esito["avviso_bacheca"]
    assert esito["avvia_visibile"] and esito["conferma"], "«Avvia ora» non risponde in modalità reale"
    assert ("POST", "giro/avvia") in chiamate
    assert {"stato", "podio", "luoghi", "giro", "menu", "raccoglitore", "fascicolo"} <= {n for _, n in chiamate}
    if giro_finito:                     # compito 15, punto 2: riepilogo evidente che resta finché non si chiude
        assert "Giro manuale (Avvia ora) finito" in esito["fine_giro"] and "Bandi nuovi" in esito["fine_giro"]
        assert esito["chiuso"] and not esito["ricomparso"]
        assert not esito["sborda"], "il pannello Impostazioni esce dai bordi"
