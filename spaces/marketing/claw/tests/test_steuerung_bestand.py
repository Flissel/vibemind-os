"""Vergleichstexte der Werkbank vor der Konzept-Steuerung (27.12.2026): ohne gesetzten Wert bleiben Schreibvorgabe,
Prompts und HTML der Szene byte-gleich zu ad4bcb33. steuerung_bestand_golden.json haelt je Fall SHA-256, bei Texten
fuer das Modell dazu den vollen Text (damit eine Abweichung lesbar ist), bei HTML nur die Pruefsumme.

Seit dem 28.12.2026 steht das Material der Prompts im Zaun (`video_texte._material_text`). Die Golden-Datei haelt
weiter den Stand davor: Die Prompt-Faelle muessen ihr ausserhalb des Materialblocks Zeichen fuer Zeichen gleichen.

Die Faelle haengen nicht vom Rechner ab: `texte` leert jede Variable WERKBANK_* und zeigt die Ablage der Stilprofile
und die Firmenordner auf leere Testordner. Zeilenenden spielen keine Rolle: Vorlagen und Golden werden als Text
gelesen (\\r\\n wird dabei zu \\n).

Die Golden-Datei entsteht nur von Hand, und nur aus einem Stand, der als Vergleich gelten soll:
    python -m spaces.marketing.claw.tests.test_steuerung_bestand --schreiben
"""
import copy
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from spaces.marketing.claw import stil_werkbank, stilprofil, video_mund, video_texte
from spaces.marketing.claw.tests.slide_hilfen import SAETZE_1_2_3, S, szene
from spaces.marketing.claw.video_kontext import Dokument, Kontext
from spaces.marketing.claw.video_slides import komposition, zeitplan
from spaces.marketing.workers import werkbank_arbeiter as wa

GOLDEN = Path(__file__).parent / "steuerung_bestand_golden.json"
WISSEN_ENV = "ROWBOAT_WISSEN_ORDNER"             # markenwissen.wurzel: Firmenordner mit Marke.md
MANDANT = "firma-a"
FAELLE = ("brief", "brief_mit_stil", "gliederung_ohne_konzept", "gliederung_mit_konzept", "gliederung_mit_wunsch",
          "gliederung_konzept_wunsch", "szenen_ohne_konzept", "szenen_mit_konzept", "szenen_zurueckgegeben",
          "komposition_quer", "komposition_erklaer")
NUR_SUMME = ("komposition_quer", "komposition_erklaer")
UNVERAENDERT = ("brief", "brief_mit_stil", "komposition_quer", "komposition_erklaer")
PROMPTS = tuple(name for name in FAELLE if name not in UNVERAENDERT)

BRIEF = "Schreibe kurz und klar.\n\nJeder Satz hat genau eine Aussage."
KONTEXT = Kontext([Dokument("Marke.md", "Die Muster GmbH spart Teams 30 % Zeit.", "marke"),
                   Dokument("Schulungen/Angebot", "Preis 2.400 EUR, 4 Termine.", "rowboat")], [])
EINGABE = {"thema": "Schulung für Teams", "beschreibung": "Wir zeigen den Ablauf mit 12 Teilnehmern.", "minuten": 8,
           "zielgruppe": "Teams im Büro"}
KONZEPT = {
    "thema": "Schulung in drei Schritten", "zielgruppe": "Teams im Büro", "minuten": 8,
    "hook": "Drei Schritte, ein Ziel.", "kernaussage": "Wer übt, wird besser.", "abschluss": "Jetzt anfangen.",
    "auftrag": "", "pfad": "x", "name": "Muster-Konzept",
    "stufen": [{"name": f"Stufe {s}", "szenen": [
        {"kurz": f"Szene {s}.{i}", "bildart": ("slide", "avatar_slide", "avatar_gross", "clip")[i],
         "notiz": f"Notiz zu {s}.{i}" if i % 2 else ""} for i in range(4)]} for s in (1, 2, 3)]}
GLIEDERUNG = {"titel": "Schulung für Teams", "hook": "Drei Schritte, ein Ziel.", "fehlt": [], "stufen": [
    {"name": "Einstieg", "szenen": [{"kurz": f"Punkt {i}", "bildart": "slide", "quellen": ["auftrag"]}
                                    for i in range(1, 5)]},
    {"name": "Grenzen", "szenen": [{"kurz": f"Punkt {i}", "bildart": "avatar_slide", "quellen": ["Marke.md"]}
                                   for i in range(5, 9)]}]}
STILPROFIL = {"fassung": 1, "teile": {"unterlage-a.pdf": {
    "folien": {}, "fakten": [],
    "ton": {"beschreibung": "Nahbar und direkt, duzt die Leser.",
            "saetze": ["Wir packen das gemeinsam an, Schritt für Schritt.", "Bei uns zählt jeder Handgriff im Alltag."]},
    "hooks": ["Was wäre, wenn dein Montag ganz anders beginnt?"]}}}
BELEGE = [{"aussage": "Die Schulung kostet 2.400 EUR.", "quelle": "Schulungen/Angebot"},
          {"aussage": "Teams sparen 30 % Zeit.", "quelle": "Marke.md"}]
MARKE = {"akzent": "#E8A33D", "schrift_anzeige": "", "schrift_text": "", "logo": ""}
# die Figur "tux" liegt im Repository (video_werkbank/figuren)
ERKLAER = {"firma": "Muster GmbH", "titel": "Schulung für Teams", "stufe": "Der erste Schritt", "stufe_nr": 2,
           "stufen": 4, "figur": "tux", "figur_name": "Figur", "figur_gross": True}


def _umgebung(mp: pytest.MonkeyPatch, ordner: Path) -> None:
    """Nichts vom Rechner: keine WERKBANK_*-Variable, leere Firmenordner, nur das Stilprofil von firma-a."""
    for name in [n for n in os.environ if n.upper().startswith("WERKBANK_")]:
        mp.delenv(name)
    stil, wissen = ordner / "stil", ordner / "wissen"
    (stil / MANDANT).mkdir(parents=True, exist_ok=True)
    wissen.mkdir(exist_ok=True)
    (stil / MANDANT / stilprofil.DATEI).write_text(json.dumps(STILPROFIL), encoding="utf-8")
    mp.setenv(stilprofil.ENV, str(stil))
    mp.setenv(WISSEN_ENV, str(wissen))


def _html(sz: dict, schritte: list[dict], erklaer: dict | None = None, mund: str = "") -> str:
    plan = zeitplan({"schritte": schritte}, SAETZE_1_2_3, 6.0)
    return komposition({**sz, "belege": BELEGE}, plan, MARKE, "ton.wav", 6.0, erklaer=erklaer, mund_css=mund)


def _alle() -> dict[str, str | list[str]]:
    c = SimpleNamespace(brief=wa._brief)
    mit_konzept = {**EINGABE, "von": "rowboat", "konzept": copy.deepcopy(KONZEPT)}
    aus_konzept = video_texte.gliederung_aus_konzept(mit_konzept)
    zurueck = video_texte.szenen_liste(aus_konzept)[:3]
    zurueck[1] = {**zurueck[1], "wunsch": "Kürzer und mit einem Beispiel", "rueckgabe_von": "Auftraggeber",
                  "sprechtext": "Das ist der alte Text.", "bild": {"schritte": [S("titel", 0), S("stichpunkte", 1)]}}

    def gliederung(eingabe, *rest):
        return list(video_texte.gliederung_prompt(eingabe, KONTEXT, BRIEF, *rest))

    def szenen(eingabe, g, zeilen):
        ziel = video_texte.ziel_woerter(eingabe, len(video_texte.szenen_liste(g)))
        return list(video_texte.szenen_prompt(eingabe, g, zeilen, KONTEXT, BRIEF, ziel))

    return {
        "brief": wa._brief(),
        "brief_mit_stil": wa._brief_mit_stil(c, {"mandant": MANDANT, "eingabe": EINGABE}),
        "gliederung_ohne_konzept": gliederung(EINGABE),
        "gliederung_mit_konzept": gliederung(mit_konzept),
        "gliederung_mit_wunsch": gliederung(EINGABE, "Kürzer", GLIEDERUNG),
        "gliederung_konzept_wunsch": gliederung(mit_konzept, "Kürzer", aus_konzept, 1),
        "szenen_ohne_konzept": szenen(EINGABE, GLIEDERUNG, video_texte.szenen_liste(GLIEDERUNG)[:3]),
        "szenen_mit_konzept": szenen(mit_konzept, aus_konzept, video_texte.szenen_liste(aus_konzept)[:3]),
        "szenen_zurueckgegeben": szenen(mit_konzept, aus_konzept, zurueck),
        "komposition_quer": _html(szene(nr=1), [S("titel", 0), S("stichpunkte", 1), S("zahl", 2)]),
        "komposition_erklaer": _html(szene(nr=2), [S("titel", 0), S("zitat", 1), S("vergleich", 2)], ERKLAER,
                                     video_mund.keyframes([(0.0, 0), (0.5, 2), (1.0, 1), (2.5, 0)], 6.0)),
    }


def texte(ordner: Path) -> dict[str, str | list[str]]:
    """Alle Faelle in der festen Umgebung: Text, bei Prompts [system, nutzer]."""
    with pytest.MonkeyPatch.context() as mp:
        _umgebung(mp, ordner)
        return _alle()


def _summe(wert: str | list[str]) -> str:
    roh = wert if isinstance(wert, str) else json.dumps(wert, ensure_ascii=False)
    return hashlib.sha256(roh.encode("utf-8")).hexdigest()


def _eintrag(name: str, wert: str | list[str]) -> dict:
    return {"sha256": _summe(wert), **({} if name in NUR_SUMME else {"text": wert})}


def _golden() -> dict:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def heute(tmp_path_factory):
    return texte(tmp_path_factory.mktemp("bestand"))


def test_golden_hat_genau_die_faelle(heute):
    assert tuple(heute) == FAELLE and tuple(_golden()) == FAELLE


@pytest.mark.parametrize("name", UNVERAENDERT)
def test_ohne_steuerung_byte_gleich(heute, name):
    soll = _golden()[name]
    if name not in NUR_SUMME:
        assert heute[name] == soll["text"]              # zuerst der Text: pytest zeigt die Stelle
    assert _summe(heute[name]) == soll["sha256"]


@pytest.mark.parametrize("name", PROMPTS)
def test_maskierung_aendert_nur_den_materialblock(heute, name):
    system, nutzer = heute[name]
    alt_system, alt_nutzer = _golden()[name]["text"]
    neu, alt = video_texte._material_text(KONTEXT), video_texte._dokumente_text(KONTEXT)
    assert system == alt_system and nutzer.count(neu) == 1
    assert nutzer.replace(neu, alt) == alt_nutzer


def test_faelle_treffen_was_sie_pruefen(heute):
    """Schutz gegen leere Vergleiche: Stil, Konzept, Rueckgabe, Laengenziel und Rahmen kommen wirklich vor."""
    assert heute["brief_mit_stil"].startswith(heute["brief"] + "\n\n## Ton der Firma")
    assert all(t in heute["brief_mit_stil"] for t in ("Nahbar und direkt", "Schritt für Schritt", "dein Montag"))
    assert video_texte.KONZEPT_BEGINN not in heute["gliederung_ohne_konzept"][1]
    assert video_texte.RANGFOLGE_ZUERST in heute["gliederung_mit_konzept"][1]
    assert "# Wunsch des Auftraggebers" in heute["gliederung_mit_wunsch"][1]
    assert video_texte.RANGFOLGE_SPAETER in heute["gliederung_konzept_wunsch"][1]
    assert "ZURÜCKGEGEBEN von Auftraggeber" in heute["szenen_zurueckgegeben"][1]
    assert all("Länge: Jede Szene hat etwa" in heute[n][1] for n in FAELLE if n.startswith("szenen_"))
    assert 'class="kopfzeile"' in heute["komposition_erklaer"] and "figur_zu.png" in heute["komposition_erklaer"]
    assert 'class="kopfzeile"' not in heute["komposition_quer"]


def test_unabhaengig_von_der_umgebung(heute, tmp_path, monkeypatch):
    """Ein eingerichteter Rechner (Bild- und Code-Ordner, Erklaer-Rahmen, Stilprofil, Marke.md) aendert nichts."""
    ordner = tmp_path / "rechner"
    for teil in ("bilder", "code", f"stil/{MANDANT}", f"wissen/{MANDANT}"):
        (ordner / teil).mkdir(parents=True)
    (ordner / "bilder" / "start.png").write_bytes(b"\x89PNG")
    (ordner / "stil" / MANDANT / stilprofil.DATEI).write_text(
        json.dumps({"fassung": 1, "teile": {"b.pdf": {"ton": {"beschreibung": "Ganz anders."}}}}), encoding="utf-8")
    (ordner / "wissen" / MANDANT / "Marke.md").write_text("---\nvideo_ton: locker\n---\n", encoding="utf-8")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"app={ordner / 'bilder'}")
    monkeypatch.setenv("WERKBANK_CODE_WURZELN", f"code={ordner / 'code'}")
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN", f"*={MANDANT}|Muster GmbH||{MANDANT}")
    monkeypatch.setenv("WERKBANK_FIGUR", "druide")
    monkeypatch.setenv(stilprofil.ENV, str(ordner / "stil"))
    monkeypatch.setenv(WISSEN_ENV, str(ordner / "wissen"))
    assert "Ganz anders." in stil_werkbank.schreibvorgabe(MANDANT)          # die Umgebung wirkt ausserhalb von texte
    assert "app/start.png" in video_texte.szenen_prompt(EINGABE, GLIEDERUNG, [], KONTEXT, BRIEF)[1]
    assert texte(tmp_path / "fest") == heute
    assert os.environ["WERKBANK_FIGUR"] == "druide"                          # und bleibt danach, wie sie war


def _schreiben() -> None:
    with tempfile.TemporaryDirectory() as ordner:
        neu = {name: _eintrag(name, wert) for name, wert in texte(Path(ordner)).items()}
    GOLDEN.write_text(json.dumps(neu, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{GOLDEN.name}: {len(neu)} Faelle geschrieben")


if __name__ == "__main__":
    if sys.argv[1:] != ["--schreiben"]:
        sys.exit("Aufruf: python -m spaces.marketing.claw.tests.test_steuerung_bestand --schreiben")
    _schreiben()
