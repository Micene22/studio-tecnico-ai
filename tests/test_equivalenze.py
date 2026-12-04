"""File delle equivalenze tra ID opere: struttura, fonte e controllo incrociato con i G scritti nei disciplinari."""
import json
import tomllib
from pathlib import Path

import pytest

BASE = Path(__file__).parent.parent
EQUIVALENZE = tomllib.loads((BASE / "equivalenze_opere.toml").read_text(encoding="utf-8"))
DAI_DISCIPLINARI = json.loads((Path(__file__).parent / "dati" / "g_dai_disciplinari.json").read_text(encoding="utf-8"))


def test_regola_con_fonte_e_stato_da_verificare():
    regola = EQUIVALENZE["regola"]
    assert regola["fonte"].startswith("Linee guida ANAC n. 1 (principio della complessità almeno pari; non vincolanti "
                                      "col D.Lgs. 36/2023: prevale il disciplinare)")
    assert "tavola Z-1" in regola["fonte"] and "II.12" not in regola["fonte"]
    assert regola["stato"].startswith("da verificare")
    assert ["IA", "IB"] in regola["categorie_da_verificare_tra_loro"]


def test_tutti_gli_id_della_tavola_z1():
    attesi = ([f"E.{n:02d}" for n in range(1, 23)] + [f"S.{n:02d}" for n in range(1, 7)]
              + [f"IA.{n:02d}" for n in range(1, 5)] + [f"IB.{n:02d}" for n in range(4, 13)]
              + [f"V.{n:02d}" for n in range(1, 4)] + [f"D.{n:02d}" for n in range(1, 6)]
              + [f"T.{n:02d}" for n in range(1, 4)] + [f"P.{n:02d}" for n in range(1, 7)]
              + [f"U.{n:02d}" for n in range(1, 4)])
    assert sorted(EQUIVALENZE["id"]) == sorted(attesi)
    assert all(0 < v["G"] <= 2 for v in EQUIVALENZE["id"].values())


@pytest.mark.parametrize("codice", sorted(DAI_DISCIPLINARI))
def test_g_del_file_uguale_a_quello_scritto_nei_disciplinari(codice):
    """Controllo incrociato: i disciplinari reali del collaudo (795324, 766723, 771601) scrivono il G accanto all'ID."""
    letti = {x["G"] for x in DAI_DISCIPLINARI[codice]}
    assert letti == {EQUIVALENZE["id"][codice]["G"]}, (
        f"{codice}: nel file {EQUIVALENZE['id'][codice]['G']}, nei disciplinari {sorted(letti)} "
        f"({DAI_DISCIPLINARI[codice]})")
