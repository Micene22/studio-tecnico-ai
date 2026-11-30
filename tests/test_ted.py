"""Conversione degli avvisi TED, su risposte reali salvate (nessuna chiamata di rete)."""
import json
from datetime import date
from pathlib import Path

from gare.fonti.ted import converti, costruisci_query

AVVISI = {
    a["publication-number"]: a
    for a in json.loads((Path(__file__).parent / "dati" / "ted_esempio.json").read_text(encoding="utf-8"))["notices"]
}


def test_avviso_con_un_lotto():
    b = converti(AVVISI["801138-2026"])
    assert b.fonte == "TED"
    assert b.titolo.startswith("Procedura aperta affidamento servizi tecnici")
    assert "«" in b.titolo  # le entità HTML (&#171;) sono decodificate
    assert b.stazione_appaltante == "Federazione dei Comuni del Camposampierese"
    assert b.cpv == ["71356000"]
    assert b.regioni == ["Veneto"]
    assert b.importi_lotti == [600000.0]
    assert b.scadenza == date(2026, 12, 18)
    assert b.url_documenti  # link alla piattaforma con i documenti di gara


def test_avviso_con_piu_lotti_tiene_un_importo_per_lotto():
    b = converti(AVVISI["795337-2026"])
    assert len(b.importi_lotti) == 6
    assert b.importo_totale == sum(b.importi_lotti)


def test_campi_mancanti_non_rompono_la_conversione():
    b = converti({"publication-number": "1-2026"})
    assert b.titolo == ""
    assert b.importi_lotti == [] and b.importo_totale is None
    assert b.scadenza is None and b.regioni == []


def test_query_converte_i_prefissi_cpv_in_codici_a_8_cifre():
    q = costruisci_query(["712", "7124"], date(2026, 11, 1))
    assert "classification-cpv IN (71200000 71240000)" in q
    assert "notice-type IN (cn-standard)" in q
    assert "publication-date>=20261101" in q


def test_sede_della_stazione_appaltante_quando_il_luogo_e_solo_italia():
    """Fixture reale: 825951-2026 Provincia di Bergamo e 813274-2026 Acqua Novara VCO, luogo di esecuzione 'ITA'."""
    from gare.filtro import valuta
    from gare.modelli import ProfiloStudio

    avvisi = {a["publication-number"]: a for a in json.loads(
        (Path(__file__).parent / "dati" / "ted_sede_stazione.json").read_text(encoding="utf-8"))["notices"]}
    bergamo = converti(avvisi["825951-2026"])
    assert bergamo.regioni == [] and bergamo.regioni_stazione == ["Lombardia"] and bergamo.citta_stazione == "Bergamo"
    assert bergamo.regioni_effettive == (["Lombardia"], "sede")
    assert converti(avvisi["813274-2026"]).regioni_stazione == ["Piemonte"]

    profilo = ProfiloStudio(nome="t", cpv=["71"], regioni=["Lazio", "Campania"])
    # regione presa dalla sede: NON si scarta (zero gare perse), si segnala soltanto
    esito = valuta(bergamo, profilo, date(2026, 11, 30))
    assert esito.passa and esito.motivi == []
    assert esito.avvisi == ["Sede fuori zona (Lombardia): verificare il luogo dei lavori"]
    # luogo di esecuzione fuori zona: si scarta come prima
    in_veneto = bergamo.model_copy(update={"regioni": ["Veneto"]})
    assert "Regione fuori zona (Veneto)" in valuta(in_veneto, profilo, date(2026, 11, 30)).motivi
    # sede ignota: non si scarta, decide la persona
    ignota = bergamo.model_copy(update={"regioni_stazione": []})
    assert not any("Regione" in m for m in valuta(ignota, profilo, date(2026, 11, 30)).motivi)
