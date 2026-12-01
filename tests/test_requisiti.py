"""Compito 5: requisiti dello studio contro quelli della gara, casi costruiti a mano sul profilo fittizio del PM."""
from pathlib import Path

import pytest

from gare import requisiti as rq
from gare.curriculum import Curriculum, categoria_prestazione
from gare.scheda_gara import SchedaGara
from test_scheda import dato, fonte, scheda_dict

PROFILO = Path(__file__).parent.parent.parent / "collaudo" / "profilo_demo_studio.toml"
CV = Curriculum.da_file(PROFILO)
EQ = rq.Equivalenze.da_file()
ANNO = 2026


def servizio(tipo, id_opera, importo, numero=2, periodo=10, prestazioni=None, citazione="x"):
    return {"tipo": tipo, "id_opera": id_opera, "coefficiente": None, "importo_richiesto": importo,
            "numero_servizi": numero, "periodo_anni": periodo, "prestazioni_ammesse": prestazioni,
            "fonte": fonte(2, citazione)}


def scheda(servizi=(), fatturato=None, periodo="migliori tre esercizi degli ultimi cinque", personale=None,
           unico=None, ammessi=None, regola=None, giovane=None, abilitazioni=()):
    s = scheda_dict()
    s["requisiti"] = [{"lotto": None, "fatturato_globale": dato(fatturato, fonte(1, "x") if fatturato else None),
                       "fatturato_periodo": dato(periodo, fonte(1, "x")), "servizi": list(servizi),
                       "unico_servizio_ammesso": dato(unico, fonte(1, "x") if unico is not None else None),
                       "personale": dato(personale, fonte(1, "x") if personale else None)}]
    s["requisiti_generali"] = {
        "giovane_professionista": dato(giovane, fonte(1, "x") if giovane is not None else None),
        "iscrizioni_abilitazioni": [{"testo": t, "fonte": fonte(1, "x")} for t in abilitazioni],
        "raggruppamenti_ammessi": dato(ammessi, fonte(1, "x") if ammessi is not None else None),
        "regola_equivalenza": dato(regola, fonte(1, "x") if regola else None),
        "regola_servizi_in_raggruppamento": dato()}
    return SchedaGara.model_validate(s)


def unico_esito(sch):
    [lotto] = rq.confronta(sch, CV, ANNO, EQ)
    return lotto


# ---------------------------------------------------------------- profilo

def test_profilo_del_pm_letto_con_le_prestazioni_normalizzate():
    assert CV.fatturato[2025] == 640_000 and CV.organico.tecnici == 9 and len(CV.servizi) == 8  # 4+2+2+1 giovane
    s03 = next(s for s in CV.servizi if s.codice == "S.03")
    assert s03.importo_utile == pytest.approx(1_380_000)  # 2.300.000 × 0,6
    assert s03.categorie_prestazione == {"progettazione", "direzione_lavori"}
    assert categoria_prestazione("CSE") == "cse" and categoria_prestazione("PFTE") == "progettazione"


# ---------------------------------------------------------------- equivalenze

def test_equivalenze_stessa_categoria_g_pari_o_superiore_ia_ib_da_verificare():
    assert EQ.confronta("E.22", "E.20") == "equivalente"      # 1,55 ≥ 0,95
    assert EQ.confronta("E.20", "E.22") == "no"               # 0,95 < 1,55
    assert EQ.confronta("E.20", "S.03") == "no"               # altra categoria
    assert EQ.confronta("IA.02", "IB.08") == "da_verificare"  # impianti IA/IB tenuti separati
    assert EQ.confronta("V.03", "V.02") == "equivalente"      # l'esempio dei chiarimenti citato dal PM


# ---------------------------------------------------------------- fatturato

def test_fatturato_migliori_tre_dei_cinque_esercizi_chiusi():
    [e] = unico_esito(scheda(fatturato=1_700_000)).esiti
    assert e.stato == rq.SODDISFATTO and e.disponibile == 1_750_000  # 640 + 590 + 520 (2021-2025)
    [e] = unico_esito(scheda(fatturato=1_900_000)).esiti
    assert e.stato == rq.NON_SODDISFATTO and e.mancante == 150_000
    assert "150.000,00 €" in e.serve_a_un_mandante


def test_fatturato_media_e_periodo_non_interpretabile():
    [e] = unico_esito(scheda(fatturato=550_000, periodo="media annua dei migliori tre esercizi degli ultimi cinque")).esiti
    assert e.stato == rq.SODDISFATTO and e.disponibile == pytest.approx(583_333.33, abs=1)
    [e] = unico_esito(scheda(fatturato=100_000, periodo="nel triennio di riferimento")).esiti
    assert e.stato == rq.DA_VERIFICARE  # dato non interpretabile: mai "non soddisfatto"


# ---------------------------------------------------------------- servizi

def test_servizi_di_punta_soddisfatti_con_equivalenza_e_nota():
    [e] = unico_esito(scheda([servizio("di_punta", "E.20", 1_800_000)])).esiti
    # migliori 2 in E.20 o equivalenti (stessa categoria, G ≥ 0,95): E.08 1.850.000 (G 0,95, altra destinazione)
    # ed E.20 1.250.000 → 3.100.000. L'E.22 (640.000 in quota) resta fuori dai migliori 2.
    assert e.stato == rq.SODDISFATTO and e.disponibile == pytest.approx(3_100_000)
    assert any("equivalenza (E.08 → E.20)" in n and "stessa destinazione" in n for n in e.note)


def test_servizi_mancanti_con_cifra_per_il_mandante():
    [e] = unico_esito(scheda([servizio("analoghi", "S.03", 2_000_000)])).esiti
    assert e.stato == rq.NON_SODDISFATTO and e.mancante == pytest.approx(620_000)  # 2.000.000 − 1.380.000
    assert e.serve_a_un_mandante == "servono 620.000,00 € di servizi in S.03"


def test_impianti_ib_coperti_solo_da_ia_restano_da_verificare():
    [e] = unico_esito(scheda([servizio("analoghi", "IB.08", 500_000)])).esiti
    assert e.stato == rq.DA_VERIFICARE  # IA.02 / IA.03 servirebbero, ma IA e IB sono tenuti separati


def test_regola_propria_del_disciplinare_equivalenti_da_verificare():
    sch = scheda([servizio("di_punta", "E.20", 1_800_000)], regola="solo servizi nello stesso ID")
    [e] = unico_esito(sch).esiti
    assert e.stato == rq.DA_VERIFICARE  # con la sola E.20 (1.250.000) non basta: l'E.22 va verificato sul disciplinare


def test_prestazioni_ammesse_dal_disciplinare():
    # solo DL: in E.20 c'è DL (2025, 1.250.000); E.22 era solo progettazione esecutiva -> escluso
    [e] = unico_esito(scheda([servizio("analoghi", "E.20", 1_000_000, prestazioni=["direzione lavori"])])).esiti
    assert e.stato == rq.SODDISFATTO and e.disponibile == pytest.approx(1_250_000)
    [e] = unico_esito(scheda([servizio("analoghi", "E.22", 500_000, prestazioni=["direzione lavori"])])).esiti
    assert e.stato == rq.NON_SODDISFATTO


def test_periodo_e_anno_al_limite():
    # D.04 del 2019: escluso con 5 anni (limite 2021), al limite esatto con 7 anni (2019) -> da verificare
    [e] = unico_esito(scheda([servizio("analoghi", "D.04", 1_000_000, periodo=5)])).esiti
    assert e.stato == rq.NON_SODDISFATTO
    [e] = unico_esito(scheda([servizio("analoghi", "D.04", 1_000_000, periodo=7)])).esiti
    assert e.stato == rq.DA_VERIFICARE


def test_un_solo_servizio_di_punta_e_unico_ammesso():
    # V.02/V.03: lo studio ha solo il collaudo V.02 del 2023 (3.400.000)
    [e] = unico_esito(scheda([servizio("di_punta", "V.02", 1_000_000)])).esiti
    assert e.stato == rq.DA_VERIFICARE  # ne servono 2: verificare se è ammesso un unico servizio
    [e] = unico_esito(scheda([servizio("di_punta", "V.02", 1_000_000)], unico=True)).esiti
    assert e.stato == rq.SODDISFATTO


def test_dato_mancante_nella_scheda():
    [e] = unico_esito(scheda([servizio("analoghi", None, None)])).esiti
    assert e.stato == rq.DA_VERIFICARE


# ---------------------------------------------------------------- personale, abilitazioni, esito

def test_personale_e_abilitazioni_per_parole_chiave():
    lotto = unico_esito(scheda(personale="almeno 5 unità di personale tecnico",
                               abilitazioni=["requisiti di cui all'art. 98 del D.Lgs. 81/2008",
                                             "professionista antincendio iscritto negli elenchi del Ministero dell'interno",
                                             "tecnico competente in acustica"]))
    stati = {e.requisito.split(":")[0]: e.stato for e in lotto.esiti}
    assert stati["Personale"] == rq.SODDISFATTO
    acustica = next(e for e in lotto.esiti if "acustica" in e.requisito)
    assert acustica.stato == rq.DA_VERIFICARE  # mai "non soddisfatto" su una corrispondenza incerta
    assert sum(e.stato == rq.SODDISFATTO for e in lotto.esiti if e.requisito.startswith("Abilitazione")) == 2


def test_esito_complessivo_posso_raggruppamento_non_posso():
    assert unico_esito(scheda([servizio("di_punta", "E.20", 1_800_000)], fatturato=1_700_000)).esito == "posso"
    rtp = unico_esito(scheda([servizio("analoghi", "S.03", 2_000_000)], fatturato=1_700_000, giovane=True))
    assert rtp.esito == "raggruppamento" and "620.000,00 € di servizi in S.03" in rtp.testo
    assert any("giovane professionista" in c for c in rtp.condizioni)
    assert any("mandataria" in c for c in rtp.condizioni)
    vietato = unico_esito(scheda([servizio("analoghi", "S.03", 2_000_000)], ammessi=False))
    assert vietato.esito == "non_posso"
    dubbio = unico_esito(scheda([servizio("analoghi", "IB.08", 500_000)]))
    assert dubbio.esito == "da_verificare" and "1 requisiti da verificare" in dubbio.testo


def test_righe_del_curriculum_usate_nel_file_di_collaudo():
    from gare.valuta_requisiti import in_markdown
    lotto = unico_esito(scheda([servizio("di_punta", "E.20", 1_800_000)], fatturato=1_700_000))
    fatt, serv = lotto.esiti
    assert fatt.servizi_usati == ["fatturato 2023: 520.000,00 €", "fatturato 2024: 590.000,00 €",
                                  "fatturato 2025: 640.000,00 €"]
    assert any("E.08 · Adeguamento sismico" in r and "anno 2024" in r and "quota 1" in r for r in serv.servizi_usati)
    testo = in_markdown("1-2026", "Gara", "profilo_demo_studio.toml", [lotto])
    assert "**Righe del curriculum usate**" in testo and "Comune di Esempio Centro" in testo


# ---------------------------------------------------------------- correzioni dal collaudo del PM (01/12/2026)

@pytest.mark.parametrize("testo", ["5", "almeno n. 5 (cinque) unità", "n. 5 unità di personale tecnico",
                                   "almeno 5 (cinque) tecnici"])
def test_personale_numero_da_solo_o_scritto_per_esteso(testo):
    [e] = unico_esito(scheda(personale=testo)).esiti
    assert e.stato == rq.SODDISFATTO and e.richiesto == 5 and e.disponibile == 9


def test_registro_imprese_cciaa_soa_mai_verdi():
    for testo in ["Iscrizione nel registro delle imprese tenuto dalla Camera di commercio industria, artigianato e agricoltura",
                  "Iscrizione alla CCIAA", "Attestazione SOA per progettazione e costruzione", "Iscrizione nella white list"]:
        e = rq.confronta_abilitazione(testo, CV)
        assert e.stato == rq.DA_VERIFICARE, testo


def test_corrispondenza_generica_mai_verde_albo_specifico_si():
    assert rq.confronta_abilitazione("Iscrizione", CV).stato == rq.DA_VERIFICARE
    assert rq.confronta_abilitazione("Abilitazione all'esercizio", CV).stato == rq.DA_VERIFICARE
    assert rq.confronta_abilitazione("Iscrizione all'albo degli ingegneri", CV).stato == rq.SODDISFATTO
    assert rq.confronta_abilitazione("Iscrizione all'albo dei periti industriali", CV).stato == rq.DA_VERIFICARE
    assert rq.confronta_abilitazione("Iscrizione agli albi professionali previsti per l'esercizio dell'attività",
                                     CV).stato == rq.SODDISFATTO


def test_servizio_unico_ammesso_detto_nel_dettaglio():
    [e] = unico_esito(scheda([servizio("di_punta", "E.20", 1_800_000)], unico=True)).esiti
    assert e.stato == rq.SODDISFATTO and e.dettaglio.startswith("servizio unico ammesso")
    assert e.disponibile == pytest.approx(1_850_000) and len(e.servizi_usati) == 1


def test_scheda_di_qualita_ridotta_mai_un_posso_pulito():
    sch = scheda([servizio("di_punta", "E.20", 1_800_000)], fatturato=1_700_000)
    [piena] = rq.confronta(sch, CV, ANNO, EQ)
    [ridotta] = rq.confronta(sch, CV, ANNO, EQ, qualita="ridotta")
    assert piena.esito == "posso" and piena.testo == "Posso partecipare"
    assert ridotta.esito == "da_verificare"
    assert ridotta.testo == ("Posso partecipare (scheda di qualità ridotta: requisiti forse incompleti, "
                             "rifare con il modello principale)")
    rtp = rq.confronta(scheda([servizio("analoghi", "S.03", 2_000_000)]), CV, ANNO, EQ, qualita="ridotta")[0]
    assert rtp.esito == "raggruppamento" and rtp.condizioni[0].startswith("scheda di qualità ridotta")


# ---------------------------------------------------------------- correzioni dal collaudo su 766723 e 771601

REGOLA_771601 = ("sono ritenute idonee a comprovare i requisiti qualora siano riferite a opere aventi un grado di "
                 "complessità almeno pari a quello della ID")
CIASCUNO_766723 = "Ciascun servizio dichiarato dovrà avere un importo lavori almeno pari a € 5.000.000"


def test_requisito_senza_id_caso_piu_favorevole_non_basta_rosso():
    # 766723 lotto 1: DL o progettazione, nessun ID. Somma di tutti i servizi ammessi (V.02 collaudo escluso):
    # 1,85 + 1,38 + 0,98 + 0,64 + 1,25 + 0,64 + 2,1 = 8,84 M < 13,83 M
    req = servizio("analoghi", None, 13_831_646.5, prestazioni=["direttore dei lavori", "progettista"])
    [e] = unico_esito(scheda([req])).esiti
    assert e.stato == rq.NON_SODDISFATTO and e.disponibile == pytest.approx(8_840_000)
    assert e.mancante == pytest.approx(4_991_646.5) and "caso più favorevole" in e.dettaglio
    assert e.serve_a_un_mandante == "servono 4.991.646,50 € di servizi"
    # lotto 2, CSP/CSE: E.08 + IA.03 + E.20 = 3,74 M
    [e] = unico_esito(scheda([servizio("analoghi", None, 13_831_646.5, prestazioni=["CSP", "CSE"])])).esiti
    assert e.stato == rq.NON_SODDISFATTO and e.disponibile == pytest.approx(3_740_000)


def test_requisito_senza_id_che_puo_bastare_resta_da_verificare():
    [e] = unico_esito(scheda([servizio("analoghi", None, 5_000_000, prestazioni=["direzione lavori"])])).esiti
    assert e.stato == rq.DA_VERIFICARE and "ID opere non indicato" in e.dettaglio


def test_di_punta_ciascun_servizio_nessuno_raggiunge_la_soglia_rosso():
    req = servizio("di_punta", None, 5_000_000, prestazioni=["direttore dei lavori", "progettista"],
                   citazione=CIASCUNO_766723)
    [e] = unico_esito(scheda([req])).esiti
    assert e.stato == rq.NON_SODDISFATTO and e.disponibile == pytest.approx(2_100_000)  # D.04, il migliore
    assert e.serve_a_un_mandante == "serve un servizio da almeno 5.000.000,00 € (nessuno nel profilo)"
    # soglia 2 M: un solo servizio la raggiunge (D.04) e ne servono 2 -> da verificare, non rosso
    req = servizio("di_punta", None, 2_000_000, prestazioni=["direttore dei lavori"], citazione=CIASCUNO_766723)
    [e] = unico_esito(scheda([req])).esiti
    assert e.stato == rq.DA_VERIFICARE


def test_di_punta_con_id_pochi_servizi_troppo_piccoli_rosso():
    # D.04: un solo servizio (2.100.000) e soglia 3.000.000: nemmeno con un unico servizio basterebbe
    [e] = unico_esito(scheda([servizio("di_punta", "D.04", 3_000_000)])).esiti
    assert e.stato == rq.NON_SODDISFATTO


def test_regola_del_disciplinare_grado_almeno_pari_e_la_regola_generale():
    assert rq.regola_generale(REGOLA_771601)
    assert not rq.regola_generale(REGOLA_771601 + ", purché della medesima destinazione funzionale")
    assert not rq.regola_generale("solo servizi nello stesso ID")
    [e] = unico_esito(scheda([servizio("di_punta", "E.20", 1_800_000)], regola=REGOLA_771601)).esiti
    assert e.stato == rq.SODDISFATTO
    assert any("equivalenza (E.08 → E.20)" in n and "regola del disciplinare: grado almeno pari" in n for n in e.note)
    restrittiva = REGOLA_771601 + " e della medesima destinazione funzionale"
    [e] = unico_esito(scheda([servizio("di_punta", "E.20", 1_800_000)], regola=restrittiva)).esiti
    assert e.stato == rq.DA_VERIFICARE


def test_prestazioni_scritte_come_figure_professionali():
    assert categoria_prestazione("direttore dei lavori") == "direzione_lavori"
    assert categoria_prestazione("progettista") == "progettazione"
