"""Echter Code auf der Folie (26.11.2026). Ein Schritt mit der Vorlage `code` nennt nur die STELLE
(`quelle: {"datei": "src/x.py", "von": 84, "bis": 93}`); die Zeilen liest die Werkbank am PC selbst aus der Datei.
So steht auf einer Code-Folie nie Code, den das Modell sich ausgedacht hat.

Gelesen wird nur aus erlaubten Code-Ordnern: WERKBANK_CODE_WURZELN = "name=C:/pfad;name2=D:/pfad" (leer = keine,
dann gibt es keine Code-Folien). `datei` ist relativ zu einem der Ordner, wahlweise mit dessen Namen davor
("la_fungus_search/src/x.py"). Nichts ausserhalb der Ordner, keine Verweise nach oben, keine versteckten Dateien
(.env, .git), nur Textdateien bis 400 KB. Fehler sind kurze deutsche Saetze fuer die Nachfrage beim Modell.

`erlaubt` (Video-Setup je Marke, 16.12.2026) schraenkt die Ordner auf diese Namen ein: None = alle wie bisher, eine
leere Menge = keiner. Ein Name, den der Rechner nicht kennt, zaehlt nicht. Verglichen werden ganze Namen; jede andere
Form als set, frozenset, list oder tuple (auch eine Zeichenkette) heisst keiner (video_bild.erlaubte_namen)."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.video_bild import ORDNER_MUSTER, erlaubte_namen

LOG = logging.getLogger("video_code")

DATEI_MAX_BYTES = 400_000
KUERZEL = "…"
_gewarnt: set[str] = set()      # Namen gegen das Muster, schon einmal im Protokoll


def wurzeln(erlaubt: frozenset[str] | None = None) -> dict[str, Path]:
    """{Name: Ordner} aus WERKBANK_CODE_WURZELN; nur vorhandene Ordner, mit `erlaubt` nur diese Namen (ganze
    Namen, siehe video_bild.erlaubte_namen)."""
    menge = erlaubte_namen(erlaubt)
    aus: dict[str, Path] = {}
    for teil in os.environ.get("WERKBANK_CODE_WURZELN", "").split(";"):
        name, _, pfad = teil.partition("=")
        name, pfad = name.strip(), pfad.strip()
        if name and pfad and (menge is None or name in menge) and Path(pfad).is_dir():
            aus[name] = Path(pfad).resolve()
    return aus


def namen() -> list[str]:
    """Sortierte Namen der Code-Ordner nach ORDNER_MUSTER (zum Melden, nie Pfade). Ein Name gegen das Muster faellt
    weg und steht einmal je Prozess im Protokoll, gekuerzt und ohne Pfad."""
    gut = []
    for name in wurzeln():
        if ORDNER_MUSTER.fullmatch(name):
            gut.append(name)
        elif name not in _gewarnt:
            _gewarnt.add(name)
            LOG.warning("Code-Ordner %r passt nicht zum Muster und wird nicht gemeldet", name[:30])
    return sorted(gut)


def erlaubt(erlaubt: frozenset[str] | None = None) -> bool:
    return bool(wurzeln(erlaubt))


def _finden(datei: str, erlaubt: frozenset[str] | None = None) -> tuple[Path, str] | None:
    """(Datei, Anzeigename) in einem erlaubten Ordner, sonst None."""
    sauber = datei.replace("\\", "/").strip().lstrip("/")
    teile = [t for t in sauber.split("/") if t]
    if not teile or any(t in ("..", ".") or t.startswith(".") for t in teile) or ":" in sauber:
        return None
    for name, wurzel in wurzeln(erlaubt).items():
        for rel in ([teile[1:]] if teile[0] == name and len(teile) > 1 else []) + [teile]:
            kandidat = wurzel.joinpath(*rel).resolve()
            if wurzel in kandidat.parents and kandidat.is_file():
                return kandidat, "/".join(rel)
    return None


def zeilen_lesen(datei: str, von: int, bis: int,
                 erlaubt: frozenset[str] | None = None) -> tuple[list[str], str] | str:
    """(Zeilen von..bis, Anzeigename) oder ein Fehlersatz."""
    if any(isinstance(x, bool) or not isinstance(x, int) for x in (von, bis)) or von < 1 or bis < von:
        return "code: quelle braucht von und bis als Zeilennummern (von höchstens bis)"
    hoechstens = video_slides.CODE_ZEILEN_MAX
    if bis - von + 1 > hoechstens or bis - von + 1 < video_slides.CODE_ZEILEN_MIN:
        return f"code: eine Code-Folie zeigt {video_slides.CODE_ZEILEN_MIN} bis {hoechstens} Zeilen"
    gefunden = _finden(datei, erlaubt) if isinstance(datei, str) else None
    if gefunden is None:
        return "code: die Datei gibt es in den erlaubten Code-Ordnern nicht"
    pfad, anzeige = gefunden
    try:
        if pfad.stat().st_size > DATEI_MAX_BYTES:
            return "code: die Datei ist zu gross"
        alle = pfad.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return "code: die Datei lässt sich nicht als Text lesen"
    if bis > len(alle):
        return f"code: die Datei hat nur {len(alle)} Zeilen"
    grenze = video_slides.CODE_ZEILE_MAX
    zeilen = [z.expandtabs(4).rstrip() for z in alle[von - 1:bis]]
    zeilen = [z if len(z) <= grenze else z[:grenze - 1] + KUERZEL for z in zeilen]
    if not any(z.strip() for z in zeilen):
        return "code: die genannten Zeilen sind leer"
    return zeilen, anzeige


def aufloesen(szene: dict, erlaubt: frozenset[str] | None = None) -> list[str]:
    """Fuellt in jedem Code-Schritt der Szene `zeilen`, `ab_zeile` und `datei` aus der Datei (an Ort und Stelle).
    Gibt Fehlersaetze zurueck; leer = gut. Ein Code-Schritt ohne `quelle` ist ein Fehler: Code kommt nur aus der Datei."""
    bild = szene.get("bild") if isinstance(szene, dict) else None
    schritte = bild.get("schritte") if isinstance(bild, dict) else None
    fehler: list[str] = []
    for i, st in enumerate(schritte if isinstance(schritte, list) else [], 1):
        if not isinstance(st, dict) or st.get("vorlage") != "code":
            continue
        if not wurzeln(erlaubt):          # der Parameter `erlaubt` verdeckt hier die Funktion gleichen Namens
            fehler.append(f"Schritt {i}: Code-Folien sind nicht eingerichtet. Nimm eine andere Vorlage.")
            continue
        q = st.get("quelle")
        if not isinstance(q, dict):
            fehler.append(f"Schritt {i}: code braucht quelle mit datei, von und bis. Schreibe keinen Code selbst.")
            continue
        ergebnis = zeilen_lesen(q.get("datei"), q.get("von"), q.get("bis"), erlaubt)
        if isinstance(ergebnis, str):
            fehler.append(f"Schritt {i}: {ergebnis}")
            continue
        zeilen, anzeige = ergebnis
        # video_slides._felder legt ein Unterobjekt `felder` ueber die flachen Felder: dort stuende erfundener Code
        # ueber den gelesenen Zeilen. Darum hier herausnehmen; `markiert` darf von dort kommen.
        nested = st.get("felder") if isinstance(st.get("felder"), dict) else {}
        roh = nested.get("markiert", st.get("markiert"))
        markiert = roh if isinstance(roh, list) else []
        for feld in ("zeilen", "ab_zeile", "datei", "markiert"):
            nested.pop(feld, None)
        st["zeilen"], st["ab_zeile"] = zeilen, q["von"]
        st["datei"] = f"{anzeige}:{q['von']}-{q['bis']}"[-video_slides.CODE_DATEI_MAX:]
        st["markiert"] = [m for m in markiert if isinstance(m, int) and not isinstance(m, bool) and 0 <= m < len(zeilen)]
    return fehler
