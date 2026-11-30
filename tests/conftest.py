import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))  # rende importabile il pacchetto 'gare'
sys.path.insert(0, str(Path(__file__).parent))  # e gli aiuti dei test (pdf_prova)
