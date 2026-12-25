"""Werkzeug ``erinnern``: passende Abschnitte aus FREIGEGEBENEN Ordnern, nachsortiert, mit Quelle.

Gedacht fuer Agenten, die vor einer Arbeit nachsehen, was es schon gibt und was schon gemacht wurde.
Anders als ``wissen_suchen`` liefert es den Text des Abschnitts (nicht nur einen Auszug), mehrere
Abschnitte je Notiz und nur Notizen aus den freigegebenen Ordnern. Ohne Freigabe antwortet es mit
einem Fehler: der Index enthaelt auch Kundennotizen, und die gehen nie an fremde Agenten.

Ist das Einbetten gestoert, kommen Stichwort-Treffer aus denselben Ordnern. Faellt der
Nachsortierer aus oder reicht die Zeit nicht, bleibt die Reihenfolge der Suche und ein Hinweis
sagt das.

Freigegeben ist eine Notiz nur, wenn auch ihr wirklicher Ort (Verweise aufgeloest) in einem
freigegebenen Ordner liegt: ein Verweis aus ``Doku/`` auf eine Kundennotiz liefert nichts.

Achtung beim Anschluss fremder Agenten: der MCP-Endpunkt des Dienstes traegt auch ``wissen_suchen``
(ohne Filter). Fremde Agenten duerfen nur ueber ein Zwischenstueck angebunden werden, das allein
``erinnern`` durchlaesst.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path, PurePosixPath

from .einbetten import Einbetter, EingabeAbgelehnt, PcNichtErreichbar
from .index import WissensIndex
from .indexer import bestand_scannen
from .lokal import Nachsortierer, nachsortieren
from .suche import (GESAMT_FRIST_S, HINWEIS_OFFEN, HINWEIS_UNVOLLSTAENDIG, MIN_STICHWORT_S,
                    SORTIER_FRIST_S, STICHWORT_ERGAENZUNG, _hinweise, _stichwort)

log = logging.getLogger(__name__)

KEIN_ORDNER = "kein Ordner freigegeben (ERINNERN_ORDNER ist leer)"
BEREICH_UNGUELTIG = "bereich ist kein Ordner unter knowledge/ (z. B. Doku/Spaces)"
HINWEIS_NUR_STICHWORT = "Bedeutungssuche gerade nicht möglich – das sind Treffer der Stichwortsuche."
HINWEIS_FRAGE_ABGELEHNT = ("Bedeutungssuche für diese Frage nicht möglich (das Modell lehnt den Text ab)"
                           " – das sind Treffer der Stichwortsuche.")
HINWEIS_UNSORTIERT = ("Nachsortieren gerade nicht oder nur teilweise möglich – die Reihenfolge stammt"
                      " aus der einfachen Suche.")

VORGABE_ANZAHL = 3
MAX_ANZAHL = 10


def _ordner(roh: str) -> str:
    """``knowledge/Doku`` oder ``\\Doku\\`` -> ``Doku/``; leer, wenn nichts Brauchbares uebrig bleibt."""
    teile = [t for t in roh.strip().replace("\\", "/").split("/") if t]
    if teile[:1] == ["knowledge"]:
        teile = teile[1:]
    if not teile or any(t in (".", "..") for t in teile):
        return ""
    return "/".join(teile) + "/"


def ordner_liste(roh: str) -> tuple[str, ...]:
    """Freigegebene Ordner aus einer kommagetrennten Angabe, relativ zu ``knowledge/``."""
    aus: list[str] = []
    for teil in (roh or "").split(","):
        ordner = _ordner(teil)
        if ordner and ordner not in aus:
            aus.append(ordner)
    return tuple(aus)


def _schneiden(text: str, max_zeichen: int) -> str:
    text = text.strip()
    return text if len(text) <= max_zeichen else text[: max_zeichen - 1].rstrip() + "…"


def erinnern(frage: str, anzahl: int, index: WissensIndex, wurzel: Path, einbetter: Einbetter,
             nachsortierer: Nachsortierer | None, ordner: tuple[str, ...], bereich: str = "",
             kandidaten: int = 20, max_zeichen: int = 1500) -> dict:
    start = time.monotonic()
    frage = (frage or "").strip()
    if not frage:
        return {"fehler": "frage fehlt"}
    if not ordner:
        return {"fehler": KEIN_ORDNER}
    try:
        anzahl = int(anzahl)
    except (TypeError, ValueError):
        anzahl = VORGABE_ANZAHL
    anzahl = max(1, min(MAX_ANZAHL, anzahl))
    grenze = _ordner(bereich or "")
    if (bereich or "").strip() and not grenze:
        return {"fehler": BEREICH_UNGUELTIG}

    def frei(rel: str) -> bool:
        return rel.startswith(ordner) and (not grenze or rel.startswith(grenze))

    try:
        wurzel_echt = wurzel.resolve()
    except OSError:
        wurzel_echt = wurzel

    def wirklich_frei(rel: str) -> bool:
        """Auch der wirkliche Ort der Datei muss freigegeben sein (Verweise aufgeloest)."""
        try:
            echt = (wurzel / rel).resolve().relative_to(wurzel_echt).as_posix()
        except (OSError, ValueError):
            return False
        return echt == rel or frei(echt)

    bestand = bestand_scannen(wurzel)
    erlaubt = {rel for rel in bestand if frei(rel) and wirklich_frei(rel)}
    # Der Stand zaehlt nur die freigegebenen Notizen: auch Zahlen ueber Kundennotizen gehen nicht hinaus.
    dateien = index.dateien()
    aktuell = {p for p in erlaubt if p in dateien and dateien[p].status == "fertig"
               and bestand.get(p) == (dateien[p].groesse, dateien[p].mtime)}
    fehlerhaft = sum(1 for p in erlaubt if p in dateien and dateien[p].status == "fehler")
    stand = {"fertig": len(aktuell), "offen": len(erlaubt) - len(aktuell) - fehlerhaft, "fehler": fehlerhaft}

    def frist() -> float:
        return max(start + GESAMT_FRIST_S, time.monotonic() + MIN_STICHWORT_S)

    def aus_stichwort(treffer: list[dict]) -> list[dict]:
        return [{"pfad": t["pfad"], "titel": t["titel"], "abschnitt": t["abschnitt"], "text": t["auszug"],
                 "punkte": t["punkte"], "quelle": "stichwort"} for t in treffer]

    vektor: list[float] | None = None
    rueckfall = HINWEIS_NUR_STICHWORT
    if aktuell:
        try:
            vektor = einbetter.frage(frage)
        except PcNichtErreichbar as exc:
            log.info("erinnern: Einbetten nicht moeglich (%s), Stichwortsuche", exc)
        except EingabeAbgelehnt as exc:
            log.info("erinnern: Frage abgelehnt (%s), Stichwortsuche", exc)
            rueckfall = HINWEIS_FRAGE_ABGELEHNT
    if vektor is None:
        treffer, vollstaendig = _stichwort(wurzel, frage, anzahl, erlaubt, frist())
        return {"modus": "stichwort",
                "hinweis": _hinweise(rueckfall, None if vollstaendig else HINWEIS_UNVOLLSTAENDIG),
                "abschnitte": aus_stichwort(treffer), "stand": stand}

    # ``aktuell`` wie in wissen_suchen: nur Dateien, deren eingebettete Fassung der Datei auf der Platte
    # entspricht.
    gefunden = index.suchen_abschnitte(vektor, max(anzahl, kandidaten), erlaubt=aktuell.__contains__)
    inhalte = [t.text.split("\n\n", 1)[1] if "\n\n" in t.text else t.text for t in gefunden]
    sortiert = True
    folge = list(range(len(gefunden)))
    if nachsortierer is not None and len(gefunden) > 1:
        # Bewertet wird der Text samt Kopfzeile "Titel / Ordner / Ueberschrift": der Titel traegt Bedeutung.
        folge, sortiert = nachsortieren(nachsortierer, frage, [t.text for t in gefunden],
                                        frist=start + SORTIER_FRIST_S)
    abschnitte = [{"pfad": f"knowledge/{gefunden[k].pfad}", "titel": PurePosixPath(gefunden[k].pfad).stem,
                   "abschnitt": gefunden[k].ueberschrift, "text": _schneiden(inhalte[k], max_zeichen),
                   "punkte": round(gefunden[k].punkte, 4), "quelle": "bedeutung"} for k in folge[:anzahl]]

    offen = erlaubt - aktuell
    hinweis_offen = None
    if offen:
        ergaenzung, vollstaendig = _stichwort(wurzel, frage, STICHWORT_ERGAENZUNG, offen, frist())
        abschnitte += aus_stichwort(ergaenzung)
        hinweis_offen = _hinweise(HINWEIS_OFFEN.format(n=len(offen)),
                                  None if vollstaendig else HINWEIS_UNVOLLSTAENDIG)
    return {"modus": "bedeutung",
            "hinweis": _hinweise(None if sortiert else HINWEIS_UNSORTIERT, hinweis_offen),
            "abschnitte": abschnitte, "stand": stand}
