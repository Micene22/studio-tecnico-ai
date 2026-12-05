"""Compito 16, blocco 2: Archivio (A1-A4), Calendario a elenco e proroghe (C3-C4), «Vai a» del Raccoglitore,
tendina dei modelli di LM Studio. Dati finti, nessuna rete."""
import json
from dataclasses import replace
from datetime import date

import pytest
from test_gioco import LottoFinto, OGGI
from test_home import gara

from gare import gioco_api as api
from gare import scadenziario as scad
from gare.decisioni import Decisione
from gare.gioco_api import RichiestaNonValida


def g(id_, n, giorni=20, **k):
    return replace(gara(id_, scadenza=None if giorni is None else date.fromordinal(OGGI.toordinal() + giorni), **k), id=n)


@pytest.fixture
def archivio_finto(monkeypatch):
    esiti = {"A": "posso"}
    monkeypatch.setattr(api, "esiti_gara", lambda s, _g: [LottoFinto(esiti[s["_id"]])] if s["_id"] in esiti else None)
    gare = [g("A", 1, 20), g("B", 2, 10), g("C", 3, passa=False), g("D", 4, -2),
            replace(g("E", 5, 40), titolo="Caserma Villani (PROVA)", stazione_appaltante="Provveditorato di PROVA",
                    regioni=["Campania"]),
            replace(g("F", 6, 5, triage="da_valutare"), regioni=["Veneto"])]
    gare[2] = replace(gare[2], motivi_scarto=["importo fuori fascia"])
    d = {"gare": gare, "decisioni": {}, "oggi": OGGI, "schede": {"A": {"_id": "A", "bando_id": 1}},
         "raccolte": {2: {"stato": "da_caricare_a_mano", "motivo": "portale con login (PROVA)", "link": "https://esempio.invalid",
                          "file": [], "disciplinare": None}}, "profilo": None}
    return d


def chiama(d, **q):
    filtro, criteri, cerca, pagina = api.criteri_archivio({k: str(v) for k, v in q.items()})
    return api.archivio(d, filtro, criteri, cerca, pagina)


def ids(a):
    return sorted(r["id_fonte"] for r in a["righe"])


# ---------------------------------------------------------------- A1-A2: tutte le gare e i filtri principali

def test_archivio_conteggi_e_filtri(archivio_finto):
    a = chiama(archivio_finto)
    assert a["conta"] == {"tutte": 6, "passano": 5, "da_leggere": 3, "a_mano": 1, "fuori_gara": 2, "scadute": 1}
    assert ids(a) == ["A", "B", "C", "D", "E", "F"]
    assert ids(chiama(archivio_finto, filtro="passano")) == ["A", "B", "D", "E", "F"]
    assert ids(chiama(archivio_finto, filtro="da_leggere")) == ["B", "E", "F"]          # come il tabellone del Podio
    assert ids(chiama(archivio_finto, filtro="a_mano")) == ["B"]                        # «Vai a» del Raccoglitore
    assert ids(chiama(archivio_finto, filtro="fuori_gara")) == ["C", "D"]               # scadute + fuori filtro
    assert ids(chiama(archivio_finto, filtro="scadute")) == ["D"]


def test_archivio_righe_con_categoria_esito_e_motivi(archivio_finto):
    righe = {r["id_fonte"]: r for r in chiama(archivio_finto)["righe"]}
    assert righe["A"]["categoria"] == "classifica" and righe["A"]["esito"] == "posso"
    assert righe["B"]["categoria"] == "da_leggere" and righe["B"]["raccolta"]["nome"] == "documenti da caricare a mano"
    assert righe["C"]["categoria"] == "fuori_filtro" and righe["C"]["motivo"] == "importo fuori fascia"
    assert righe["D"]["categoria"] == "scadute"


# ---------------------------------------------------------------- A3-A4: filtri come Risultati e ricerca libera

def test_archivio_filtri_come_risultati(archivio_finto):
    assert ids(chiama(archivio_finto, giudizi="da valutare")) == ["F"]
    assert ids(chiama(archivio_finto, regioni="Campania")) == ["E"]
    assert ids(chiama(archivio_finto, entro=7)) == ["F"]                # «entro N giorni»: le scadute no
    assert ids(chiama(archivio_finto, filtro="passano", entro=14)) == ["B", "F"]
    assert ids(chiama(archivio_finto, filtro="scadute", entro=30)) == []


def test_archivio_tutte_ordine_a_gruppi_e_filtro_singolo_per_scadenza(archivio_finto):
    # A in classifica (scade tra 20 gg); Da leggere F (5), B (10, a mano), E (40); fuori gara D (scaduta), C (scartata)
    righe = chiama(archivio_finto)["righe"]
    assert [r["id_fonte"] for r in righe] == ["A", "F", "B", "E", "D", "C"]
    assert [r["categoria"] for r in righe][-2:] == ["scadute", "fuori_filtro"]          # in grigio nel gioco
    assert [r["id_fonte"] for r in chiama(archivio_finto, filtro="passano")["righe"]] == ["D", "F", "B", "A", "E"]


@pytest.mark.parametrize("cerca, attese", [("villani", ["E"]), ("PROVVEDITORATO", ["E"]), ("  caserma   villani ", ["E"]),
                                            ("gara d", ["D"]), ("nessuna", [])])
def test_archivio_ricerca_libera(archivio_finto, cerca, attese):
    assert ids(chiama(archivio_finto, q=cerca)) == attese


def test_archivio_cinquanta_per_pagina(archivio_finto):
    d = archivio_finto | {"gare": [g(f"G{i:03}", 100 + i, 30) for i in range(120)], "schede": {}, "raccolte": {}}
    a = chiama(d)
    assert a["totale"] == 120 and len(a["righe"]) == 50 and a["pagina"] == 0
    assert len(chiama(d, pagina=2)["righe"]) == 20
    assert chiama(d, pagina=99)["pagina"] == 2                       # oltre l'ultima: l'ultima


@pytest.mark.parametrize("q", [{"filtro": "tutto"}, {"giudizi": "bello"}, {"entro": "8"}, {"pagina": "uno"}])
def test_archivio_parametri_non_validi(q):
    with pytest.raises(RichiestaNonValida):
        api.criteri_archivio(q)


def test_archivio_parametri_limitati():
    _, criteri, cerca, pagina = api.criteri_archivio({"q": "x" * 500, "regioni": ",".join(["R" * 200] * 50), "pagina": "-3"})
    assert len(cerca) == 100 and len(criteri.regioni) == 30 and all(len(r) == 60 for r in criteri.regioni) and pagina == 0


# ---------------------------------------------------------------- Raccoglitore → Archivio, da caricare a mano

def test_vai_a_del_raccoglitore_porta_all_archivio():
    assert api.LUOGO_DELL_AGENTE["raccoglitore"] == ("archivio", "a_mano")
    js = (api.CARTELLA_PROGETTO / "vetrina" / "gioco.js").read_text(encoding="utf-8")
    assert 'apriArchivio({ filtro: filtro || "tutte" })' in js


# ---------------------------------------------------------------- C3-C4: proroghe in Calendario e Bacheca

def test_proroghe_con_il_fascicolo():
    gare = [replace(gara("P-1"), scadenza=date(2026, 12, 30))]
    decisioni = {"P-1": Decisione("TED", "P-1", 1, "partecipo", None, "", "Titolare", date(2026, 12, 20))}
    d = {"gare": gare, "decisioni": decisioni, "schede": {}, "oggi": OGGI}
    d["proroghe"] = scad.proroghe(gare, decisioni)
    d["scadenze"] = scad.costruisci(gare, decisioni, {})
    c = api.calendario(d)
    assert c["proroghe"] == [{"testo": d["proroghe"][0].testo, "id_fonte": "P-1", "titolo": "Gara P-1", "id_procedura": "P-1"}]
    assert "prorogata" in c["proroghe"][0]["testo"]


# ---------------------------------------------------------------- tendina dei modelli locali

def test_modelli_locali_solo_llm_validi():
    elenco = [{"type": "llm", "modelKey": "qwen/qwen3-4b-2507"}, {"type": "embedding", "modelKey": "nomic/embed"},
              {"type": "llm", "modelKey": "prova/modello-8b"}, {"type": "llm", "modelKey": "../non valido"}]
    m = api.modelli_locali(esegui=lambda: json.dumps(elenco))
    assert m == {"disponibile": True, "modelli": ["prova/modello-8b", "qwen/qwen3-4b-2507"], "avviso": None}


@pytest.mark.parametrize("uscita", ["", "non è json", "[]", json.dumps([{"type": "embedding", "modelKey": "x"}])])
def test_modelli_locali_senza_risposta_resta_il_testo_libero(uscita):
    m = api.modelli_locali(esegui=lambda: uscita)
    assert m["disponibile"] is False and m["modelli"] == [] and m["avviso"]


def test_modelli_locali_se_lms_si_blocca():
    def lento():
        import subprocess
        raise subprocess.TimeoutExpired("lms", 15)
    assert api.modelli_locali(esegui=lento)["disponibile"] is False


def test_modelli_locali_spenti_in_demo(monkeypatch):
    monkeypatch.setenv("MODALITA_DEMO", "1")
    with pytest.raises(RichiestaNonValida) as e:
        api.api_modelli_locali_dati()
    assert e.value.stato == 403


def test_archivio_riusa_i_dati_per_15_secondi_e_il_timbro_li_rinnova(monkeypatch):
    letture = []
    monkeypatch.setattr(api, "_leggi_tutto", lambda: letture.append(1) or {"n": len(letture)})
    monkeypatch.setitem(api._DATI_ARCHIVIO, "dati", None)
    ora = [1000.0]
    monkeypatch.setattr(api.orologio, "monotonic", lambda: ora[0])
    assert api.dati_archivio() == {"n": 1} and api.dati_archivio() == {"n": 1}
    ora[0] += api.SECONDI_ARCHIVIO + 1
    assert api.dati_archivio() == {"n": 2}
    codice = (api.CARTELLA_PROGETTO / "gare" / "gioco_api.py").read_text(encoding="utf-8")
    timbro = codice[codice.index("def api_decisione_dati"):codice.index("def _ora_locale")]
    assert '_DATI_ARCHIVIO["dati"] = None' in timbro
