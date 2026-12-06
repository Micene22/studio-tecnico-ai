"""Compito 16, blocco 5: profilo dello studio dal gioco (G1 ricerca, G2 curriculum). File temporanei, niente rete."""
import tomllib
from datetime import date
from types import SimpleNamespace

import pytest

from gare import gioco_api as api
from gare import profilo_studio as ps
from gare.curriculum import Curriculum
from gare.modelli import ProfiloStudio

OGGI = date(2026, 12, 6)


@pytest.fixture
def cartella(tmp_path):
    return tmp_path / "profilo_studio.toml", tmp_path / "copie"


def esempio():
    return ps.leggi(ps.FILE_ESEMPIO, ps.FILE_ESEMPIO)


def test_senza_file_ricerca_dall_esempio_ma_curriculum_vuoto(cartella):
    d = ps.leggi(cartella[0])
    assert d["origine"] == "nessuno" and d["ricerca"]["nome"] == "" and d["ricerca"]["cpv"]
    assert d["curriculum"]["servizi"] == [] and d["curriculum"]["fatturato"] == []        # mai i dati inventati


def test_prima_la_ricerca_poi_il_curriculum_e_rilettura_identica(cartella):
    f, copie = cartella
    with pytest.raises(ps.ProfiloNonValido, match="Prima salva il profilo di ricerca"):
        ps.salva("curriculum", esempio()["curriculum"], f, copie, OGGI)
    assert not f.exists()
    assert ps.salva("ricerca", esempio()["ricerca"] | {"nome": "Studio PROVA"}, f, copie, OGGI)["copia"] is None
    ps.salva("curriculum", esempio()["curriculum"], f, copie, OGGI)
    cv, ex = Curriculum.da_file(f), Curriculum.da_file(ps.FILE_ESEMPIO)
    assert (cv.servizi, cv.fatturato, cv.organico) == (ex.servizi, ex.fatturato, ex.organico)
    p = ProfiloStudio.da_file(f)
    assert p.nome == "Studio PROVA" and p.cpv == ProfiloStudio.da_file(ps.FILE_ESEMPIO).cpv
    # la ricerca salvata dopo non tocca il curriculum
    ps.salva("ricerca", esempio()["ricerca"] | {"nome": "Studio PROVA 2", "importo_max": None}, f, copie, OGGI)
    assert Curriculum.da_file(f).servizi == ex.servizi and ProfiloStudio.da_file(f).importo_max is None
    assert len(list(copie.iterdir())) == 2                                         # una copia per salvataggio


def test_chiavi_aggiunte_a_mano_si_conservano(cartella):
    f, copie = cartella
    f.write_text('nome = "X"\ncpv = ["712"]\nnota_mia = "tienila"\n[extra]\nvalore = 3\n', encoding="utf-8")
    ps.salva("ricerca", {"nome": "Studio PROVA", "cpv": ["7124"]}, f, copie, OGGI)
    d = tomllib.loads(f.read_text(encoding="utf-8"))
    assert d["nota_mia"] == "tienila" and d["extra"] == {"valore": 3} and d["cpv"] == ["7124"]
    assert "nome = \"X\"" in next(copie.iterdir()).read_text(encoding="utf-8")        # il precedente è copiato


def test_file_rovinato_si_vede_e_si_riscrive_con_copia(cartella):
    f, copie = cartella
    f.write_text("nome = [rotto", encoding="utf-8")
    assert ps.leggi(f)["origine"] == "rovinato"
    ps.salva("ricerca", {"nome": "Studio PROVA", "cpv": ["712"]}, f, copie, OGGI)
    assert ProfiloStudio.da_file(f).nome == "Studio PROVA"
    assert next(copie.iterdir()).read_text(encoding="utf-8") == "nome = [rotto"


def test_errori_della_ricerca_tutti_insieme():
    with pytest.raises(ps.ProfiloNonValido) as e:
        ps.valida_ricerca({"nome": " ", "cpv": ["71", "abc"], "regioni": ["Lazio", "Padania"],
                           "importo_min": 5, "importo_max": 1, "giorni_minimi_scadenza": 200})
    testo = " | ".join(e.value.errori)
    for atteso in ("Nome dello studio: obbligatorio", "CPV «71»", "CPV «abc»", "Padania", "almeno pari al minimo",
                   "Giorni minimi"):
        assert atteso in testo
    assert "Lazio" not in testo
    assert ps.valida_ricerca({"nome": "S", "cpv": "712, 7124", "importo_min": "40000"})["cpv"] == ["712", "7124"]


@pytest.mark.parametrize("servizio, parola", [
    ({"id_opera": "Z.99"}, "tavola Z-1"),
    ({"anno": 2030}, "anno di conclusione"),
    ({"anno": 2024, "data_fine": "2023-05-01"}, "non è nell'anno"),
    ({"data_fine": "2027-01-01", "anno": 2027}, "anno di conclusione"),
    ({"data_fine": "01/05/2024"}, "data di fine non valida"),
    ({"importo_lavori": 0}, "importo dei lavori"),
    ({"importo_lavori": "1.850.000"}, "senza punti delle migliaia"),
    ({"quota": 1.5}, "quota"),
    ({"quota": 0}, "maggiore di zero"),
])
def test_servizio_non_valido(servizio, parola):
    base = {"id_opera": "E.08", "anno": 2024, "importo_lavori": 100000, "prestazioni": ["PFTE"], "quota": 1}
    with pytest.raises(ps.ProfiloNonValido) as e:
        ps.valida_curriculum({"servizi": [base, base | servizio]}, OGGI)
    assert any(x.startswith("Servizio 2") and parola in x for x in e.value.errori), e.value.errori


def test_curriculum_pulito_e_avvisi():
    cv, avvisi = ps.valida_curriculum({
        "fatturato": [{"anno": 2024, "importo": 100}, {"anno": "2025", "importo": "200,5"}],
        "organico": {"ingegneri": 2, "abilitazioni": "CSP\n\nCSP\nAntincendio"},
        "servizi": [{"id_opera": " e.08 ", "anno": 2024, "data_fine": "2024-03-01", "importo_lavori": 5e5,
                     "prestazioni": "PFTE, rilievo", "quota": 0.6}]}, OGGI)
    assert cv["fatturato"] == {2024: 100, 2025: 200.5}
    assert cv["organico"]["abilitazioni"] == ["CSP", "Antincendio"] and cv["organico"]["architetti"] == 0
    s = cv["servizi"][0]
    assert s["id_opera"] == "E.08" and s["data_fine"] == date(2024, 3, 1) and s["prestazioni"] == ["PFTE", "rilievo"]
    assert len(avvisi) == 1 and "rilievo" in avvisi[0]
    with pytest.raises(ps.ProfiloNonValido, match="c'è già"):
        ps.valida_curriculum({"fatturato": [{"anno": 2024, "importo": 1}, {"anno": 2024, "importo": 2}]}, OGGI)


def test_testi_strani_restano_testi(cartella):
    f, copie = cartella
    nome = 'Studio "PROVA" \\ [[servizi]]\nnome = "x"'
    ps.salva("ricerca", {"nome": nome, "cpv": ["712"]}, f, copie, OGGI)
    assert ProfiloStudio.da_file(f).nome == " ".join(nome.split())
    assert "servizi" not in tomllib.loads(f.read_text(encoding="utf-8"))


def test_senza_servizi_il_profilo_resta_incompleto(cartella, monkeypatch):
    from gare import valuta_requisiti as vr
    f, copie = cartella
    ps.salva("ricerca", {"nome": "Studio PROVA", "cpv": ["712"]}, f, copie, OGGI)
    assert "curriculum" in vr.errore_profilo(f)
    ps.salva("curriculum", {"servizi": [{"id_opera": "E.08", "anno": 2024, "importo_lavori": 1e5}]}, f, copie, OGGI)
    assert vr.errore_profilo(f) is None


# ---------------------------------------------------------------- API

POST = SimpleNamespace(method="POST")
GET = SimpleNamespace(method="GET")


def test_demo_si_vede_ma_non_si_salva(monkeypatch):
    monkeypatch.setenv("MODALITA_DEMO", "1")
    d = api.api_profilo_dati(GET, {})
    assert d["sola_lettura"] and d["origine"] == "demo" and d["curriculum"]["servizi"]
    assert "Lazio" in d["regioni"] and "E.08" in d["codici_opera"]
    with pytest.raises(api.RichiestaNonValida) as e:
        api.api_profilo_dati(POST, {"parte": "ricerca", "dati": {}})
    assert e.value.stato == 403


def test_api_salva_e_risponde_con_gli_errori(monkeypatch, tmp_path):
    monkeypatch.delenv("MODALITA_DEMO", raising=False)
    f = tmp_path / "profilo_studio.toml"
    monkeypatch.setattr(ps, "FILE_PROFILO", f)
    monkeypatch.setattr(ps, "CARTELLA_COPIE", tmp_path / "copie")
    monkeypatch.setattr(ps.salva, "__defaults__", (f, tmp_path / "copie", None))
    monkeypatch.setattr(ps.leggi, "__defaults__", (f, ps.FILE_ESEMPIO))
    with pytest.raises(api.RichiestaNonValida, match="parte"):
        api.api_profilo_dati(POST, {"parte": "tutto"})
    with pytest.raises(api.RichiestaNonValida, match="Non salvato: .*CPV"):
        api.api_profilo_dati(POST, {"parte": "ricerca", "dati": {"nome": "S", "cpv": ["1"]}})
    assert not f.exists()
    r = api.api_profilo_dati(POST, {"parte": "ricerca", "dati": {"nome": "Studio PROVA", "cpv": ["712"]}})
    assert "salvato" in r["messaggio"] and r["origine"] == "file" and "curriculum" in r["stato"]


def test_rotta_protetta_con_json_piu_grande():
    codice = (api.CARTELLA_PROGETTO / "gestionale.py").read_text(encoding="utf-8")
    assert 'Route("/api/profilo", api.api_profilo, methods=["GET", "POST"])' in codice
    assert api.api_profilo.__wrapped__ is api.api_profilo_dati
    assert "api_profilo = protetta(api_profilo_dati, massimo_json=512 * 1024)" in (
        api.CARTELLA_PROGETTO / "gare" / "gioco_api.py").read_text(encoding="utf-8")


def test_profilo_mai_verso_le_api_esterne():
    """Il modulo non importa client LLM né rete."""
    testo = (api.CARTELLA_PROGETTO / "gare" / "profilo_studio.py").read_text(encoding="utf-8")
    for vietato in ("llm_api", "requests", "httpx", "urllib", "genai"):
        assert vietato not in testo
