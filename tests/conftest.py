import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))  # rende importabile il pacchetto 'gare'
sys.path.insert(0, str(Path(__file__).parent))  # e gli aiuti dei test (pdf_prova)

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def segreti_isolati(tmp_path, monkeypatch):
    """Nessun test tocca la chiave vera: file dei segreti temporaneo e nessun Gestore credenziali reale."""
    from gare import segreti

    monkeypatch.setattr(segreti, "FILE_SEGRETI", tmp_path / "segreti.json")
    monkeypatch.setattr(segreti, "_keyring", lambda: None)
