"""Die Kopie von konzept_lesen im Marketing-Bereich muss byte-gleich zur Quelle im Rowboat-Bereich bleiben."""
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[4]
QUELLE = WURZEL / "spaces" / "rowboat" / "deploy" / "headless" / "auftraege" / "konzept_lesen.py"
KOPIE = WURZEL / "spaces" / "marketing" / "workers" / "konzept_lesen.py"


def test_kopie_byte_gleich():
    assert QUELLE.is_file(), QUELLE
    assert KOPIE.is_file(), KOPIE
    assert KOPIE.read_bytes() == QUELLE.read_bytes()


def test_kopie_ist_importierbar():
    from spaces.marketing.workers import konzept_lesen

    assert konzept_lesen.KONZEPT_BLOCK_ID == "rowboat-konzept"
    assert konzept_lesen.BLOCK_MAX == 20_000
    assert konzept_lesen.utf16_laenge("a\U0001F600") == 3
