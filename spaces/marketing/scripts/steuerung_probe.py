"""Probe der Video-Steuerung: was die Werkbank das Modell je Buendel fragt, immer zum selben erfundenen Testkonzept
(steuerung_testkonzept.json).

    python -m spaces.marketing.scripts.steuerung_probe --ziel <Ordner>

Das ist der Trockenlauf: er schreibt je Buendel die fertigen Prompts und eine uebersicht.md, fragt kein Modell und
braucht keinen Dienst.

    python -m spaces.marketing.scripts.steuerung_probe --ziel <Ordner> --echt

NUR AUF DAS WORT DES BETREIBERS: Jeder Lauf mit --echt braucht vier Anfragen an sein Abo (je Buendel eine, die ersten
drei Szenen) und legt die Texte nebeneinander in probetexte.md. Gefragt wird ueber die Modell-Tuer der Werkbank
(werkbank_arbeiter.shim_fragen, :8154). Die Tuer selbst bucht jede Anfrage auf die Tagesgrenze der Werkbank und lehnt
ab, wenn sie erreicht ist; wie viel heute noch frei ist, weiss dieses Skript nicht. Beim ersten Fehler hoert es auf,
ohne zweiten Versuch.

Die Prompts entstehen mit den Funktionen des Werkbank-Arbeiters, aber ohne Stilprofil einer Marke und ohne die Bild-
und Code-Ordner dieses Rechners: verglichen werden nur die Buendel.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from spaces.marketing.claw import video_texte, video_vorgabe
from spaces.marketing.claw.video_kontext import Dokument, Kontext
from spaces.marketing.claw.video_steuerung import BUENDEL, MARKE_BUENDEL, SCHLUESSEL, aufloesen
from spaces.marketing.workers import werkbank_arbeiter

TESTKONZEPT = Path(__file__).with_name("steuerung_testkonzept.json")
PROBETEXTE = "probetexte.md"
SZENEN = 3                      # so viele Szenen schreibt das Modell je Buendel, vom Anfang des Konzepts
ZAUN = "~~~~"                   # die Prompts enthalten selbst Ueberschriften und ```

BUENDEL_NAMEN = {"bisher": "wie bisher", "fortbildung": "Fortbildung", "entscheider": "Entscheider",
                 "jung_locker": "jung und locker"}
WERT_NAMEN = {
    "laie": "Laie", "praktiker": "Praktiker", "fachperson": "Fachperson",
    "neugier": "neugierig machen", "entscheiden": "beim Entscheiden helfen", "lernen": "etwas beibringen",
    "handeln": "zu einem nächsten Schritt führen",
    "locker": "locker", "freundlich_sachlich": "freundlich und sachlich", "nuechtern": "nüchtern",
    "du": "du", "sie": "Sie",
    "keiner": "keiner", "leicht": "leicht", "deutlich": "deutlich",
    "ruhig": "ruhig", "mittel": "mittel", "aufregend": "aufregend",
    "erklaerung": "Erklärung", "fallgeschichte": "Fallgeschichte", "frage_antwort": "Frage und Antwort",
    "schritt_fuer_schritt": "Schritt für Schritt",
    "unterlagen": "aus den Unterlagen, Quelle wird meist nicht genannt",
    "quelle_nennen": "aus den Unterlagen, Quelle wird genannt",
}


def testkonzept() -> dict:
    """Der Datenblock des Testkonzepts, dazu die erfundenen `unterlagen` (Material fuer die Belege)."""
    return json.loads(TESTKONZEPT.read_text(encoding="utf-8"))


def eingabe(test: dict, mit_konzept: bool) -> dict:
    """Die Eingabe eines Auftrags, wie sie aus einem Konzept entsteht: die Beschreibung ist Kernaussage und
    Abschluss."""
    v = test["video"]
    e = {"thema": v["thema"], "beschreibung": f"{v['kernaussage']}\n\n{v['abschluss']}", "minuten": v["minuten"],
         "zielgruppe": v["zielgruppe"]}
    return {**e, "konzept": v} if mit_konzept else e


def kontext(test: dict) -> Kontext:
    return Kontext([Dokument(u["name"], u["text"], "rowboat") for u in test["unterlagen"]])


def _szenen(test: dict) -> tuple[dict, list[dict]]:
    """(Gliederung aus dem Konzept, alle ihre Szenen)."""
    gliederung = video_texte.gliederung_aus_konzept(eingabe(test, mit_konzept=True))
    if gliederung is None:
        raise SystemExit(f"{TESTKONZEPT.name}: Konzept nicht verwertbar")
    return gliederung, video_texte.szenen_liste(gliederung)


def prompts(test: dict, buendel: str) -> dict[str, tuple[str, str]]:
    """{"gliederung": (system, nutzer) ohne Konzept, "szenen": (system, nutzer) mit dem Testkonzept}, so wie der
    Arbeiter fragt, wenn die Marke dieses Buendel gewaehlt hat."""
    steuerung = aufloesen(None, {MARKE_BUENDEL: buendel})
    brief = (werkbank_arbeiter._brief() if steuerung is None
             else video_vorgabe.schreibvorgabe(steuerung, test["video"]["zielgruppe"]))
    aufbau = "" if steuerung is None else video_vorgabe.aufbau(steuerung)
    mit, ktx = eingabe(test, mit_konzept=True), kontext(test)
    gliederung, szenen = _szenen(test)
    keine = frozenset()         # nie die Ordner dieses Rechners in den Prompt
    return {
        "gliederung": video_texte.gliederung_prompt(eingabe(test, mit_konzept=False), ktx, brief, aufbau=aufbau),
        "szenen": video_texte.szenen_prompt(mit, gliederung, szenen[:SZENEN], ktx, brief,
                                            video_texte.ziel_woerter(mit, len(szenen)),
                                            bild_ordner=keine, code_ordner=keine),
    }


def _prompt_datei(name: str, buendel: str, system: str, nutzer: str) -> str:
    return (f"# {name.capitalize()}, Bündel „{BUENDEL_NAMEN[buendel]}“\n\n"
            f"## Teil 1: Regeln und Schreibvorgabe (System)\n\n{ZAUN}text\n{system}\n{ZAUN}\n\n"
            f"## Teil 2: Auftrag und Material (Nutzertext)\n\n{ZAUN}text\n{nutzer}\n{ZAUN}\n")


def _tabelle(kopf: list[str], zeilen: list[list[str]]) -> str:
    def zeile(zellen: list[str]) -> str:
        return "| " + " | ".join(" ".join(z.split()).replace("|", "\\|") for z in zellen) + " |"
    return "\n".join([zeile(kopf), "|" + " --- |" * len(kopf), *(zeile(z) for z in zeilen)])


def uebersicht() -> str:
    """uebersicht.md: was in den Ordnern liegt und welche Einstellungen jedes Buendel hat."""
    ordner = "\n".join(f"- `{b}`: Bündel „{BUENDEL_NAMEN[b]}“" for b in BUENDEL)
    werte = [[video_vorgabe.NAMEN[s], *(WERT_NAMEN[satz[s]] if satz else "wie heute" for satz in BUENDEL.values())]
             for s in SCHLUESSEL]
    return f"""# Probe der Video-Vorgaben

Ein Bündel ist ein fertiger Satz von acht Einstellungen für Ton und Aufbau eines Videos. Diese Probe zeigt, was die
Werkbank dem Modell je Bündel schreibt. Thema, Material und Szenen sind überall gleich, nur die Einstellungen ändern
sich. Das Testkonzept zur Schichtübergabe ist erfunden, auch der Fall und die Zahlen darin.

## Die Ordner

{ordner}

In jedem Ordner liegen zwei Dateien:

- `gliederung.md`: die Anfrage für den Plan eines Videos, wenn es noch kein Konzept gibt.
- `szenen.md`: die Anfrage für die Texte der ersten drei Szenen aus dem Testkonzept.

Beide Dateien haben zwei Teile. Teil 1 sind die Regeln für das Modell. Dort steht am Ende unter „Für dieses Video“, was
die Einstellungen bewirken (bei „wie bisher“ gibt es diesen Abschnitt nicht). Teil 2 ist der Auftrag mit dem Material.
In `szenen.md` ist Teil 2 bei allen Bündeln gleich.

## Die Einstellungen

{_tabelle(["Einstellung", *(BUENDEL_NAMEN[b] for b in BUENDEL)], werte)}

„Wie bisher“ hat keine eigenen Einstellungen: Die Werkbank schreibt dann genau wie heute.

## Fertige Texte zum Vergleichen

Die Dateien in den Ordnern sind nur die Anfragen, keine Videotexte. Die Texte kommen in `{PROBETEXTE}`. Diese Datei
schreibt erst ein echter Lauf mit dem Modell (`--echt`). Er braucht vier Anfragen an das Abo und das Wort des
Betreibers.
"""


def _schreiben(pfad: Path, text: str) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(text, encoding="utf-8", newline="\n")


def _probetexte(test: dict, texte: dict[str, dict[int, str]], roh: str = "") -> str:
    """probetexte.md: je Szene eine Zeile, je Buendel eine Spalte. `roh` ist eine Antwort, in der Szenen fehlen (oder
    alle: nicht lesbar); sie steht unveraendert unter der Tabelle."""
    def zelle(buendel: str, nr: int) -> str:
        if buendel not in texte:
            return "(kein Text)"
        return texte[buendel].get(nr, "(fehlt in der Antwort)")
    zeilen = [[f"{s['nr']}. {s['kurz']}", *(zelle(b, s["nr"]) for b in BUENDEL)] for s in _szenen(test)[1][:SZENEN]]
    return ("# Probetexte je Bündel\n\nDie ersten drei Szenen zum selben erfundenen Testkonzept. Es sind erste "
            "Fassungen: Die Prüfungen der Werkbank (Belege, Zahlen, Länge) liefen hier nicht.\n\n"
            + _tabelle(["Szene", *(BUENDEL_NAMEN[b] for b in BUENDEL)], zeilen) + "\n"
            + (f"\n## Rohe Antwort, in der Szenen fehlen\n\n{ZAUN}text\n{roh}\n{ZAUN}\n" if roh else ""))


def _echt(ziel: Path, test: dict, fragen_je_buendel: dict[str, tuple[str, str]]) -> int:
    """Je Buendel eine Frage; nach jeder Antwort wird gespeichert, beim ersten Fehler ist Schluss."""
    from spaces.marketing.workers.werkbank_arbeiter import BudgetErschoepft, LlmFehler, shim_fragen
    print("Jetzt folgen vier Anfragen an das Abo, eine je Bündel. Sie zählen auf die Tagesgrenze der Werkbank.")
    texte: dict[str, dict[int, str]] = {}
    fertig = 0
    for buendel, (system, nutzer) in fragen_je_buendel.items():
        try:
            antwort = shim_fragen(system, nutzer)
        except BudgetErschoepft:
            fehler = "Die Tagesgrenze der Werkbank ist erreicht."
        except LlmFehler as e:
            fehler = f"Die Modell-Tür der Werkbank antwortet nicht richtig ({e})."
        else:
            gelesen = {s["nr"]: s["sprechtext"] for s in video_texte.szenen_lesen(antwort) or []}
            fehlen = [str(nr) for nr in range(1, SZENEN + 1) if nr not in gelesen]
            fehler = ("Die Antwort war nicht lesbar." if not gelesen
                      else f"In der Antwort fehlt Szene {', '.join(fehlen)}." if fehlen else "")
            if gelesen:
                texte[buendel] = gelesen
            _schreiben(ziel / PROBETEXTE, _probetexte(test, texte, antwort if fehlen else ""))
        if fehler:
            print(f"Abgebrochen bei „{BUENDEL_NAMEN[buendel]}“: {fehler} Fertige Bündel: {fertig} von "
                  f"{len(BUENDEL)}. Ein neuer Lauf in einen anderen Ordner fragt wieder alle vier.", file=sys.stderr)
            return 1
        fertig += 1
        print(f"{BUENDEL_NAMEN[buendel]}: fertig")
    print(f"Die Texte stehen in {ziel / PROBETEXTE}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Prompts der Werkbank je Bündel der Video-Vorgaben (Trockenlauf).")
    p.add_argument("--ziel", required=True, type=Path, help="Ordner für die Dateien")
    p.add_argument("--echt", action="store_true",
                   help="fragt das Modell: vier Anfragen an das Abo je Lauf, nur auf das Wort des Betreibers")
    a = p.parse_args(argv)
    if a.echt and (a.ziel / PROBETEXTE).exists():
        print(f"{a.ziel / PROBETEXTE} gibt es schon. Nimm einen anderen Ordner, damit die Texte erhalten bleiben.",
              file=sys.stderr)
        return 2
    test = testkonzept()
    alle = {b: prompts(test, b) for b in BUENDEL}
    for buendel, paare in alle.items():
        for name, (system, nutzer) in paare.items():
            _schreiben(a.ziel / buendel / f"{name}.md", _prompt_datei(name, buendel, system, nutzer))
    _schreiben(a.ziel / "uebersicht.md", uebersicht())
    print(f"{2 * len(BUENDEL) + 1} Dateien geschrieben: {a.ziel}")
    return _echt(a.ziel, test, {b: paare["szenen"] for b, paare in alle.items()}) if a.echt else 0


if __name__ == "__main__":
    raise SystemExit(main())
