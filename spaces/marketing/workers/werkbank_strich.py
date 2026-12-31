"""Strich-Reel in der Werkbank (31.12.2026): Schalter, Grenzen und der Weg vom Auftrag zu Gliederung und Szenen.

Das Strich-Reel ist eine Form des Kurzvideos und laeuft auf demselben Weg: ``eingabe.kurzvideo`` traegt dann
``{"form": "strich", "strich": <Auftragsdatei>, "pfad", "name", "marke"?}``. Gliederung und Szenen entstehen wie bei der
Kurzform ohne Modell und gehen ueber dieselbe Route. Ein Strich-Reel hat genau zwei Szenen, die beiden Teile des Films
(``strichfilm.teilung``). Ihr Bildplan nennt nur die Vorlage ``avatar``, weil die Datenbank einen Bildplan verlangt;
gezeichnet wird allein aus der Auftragsdatei.

Umgebung am PC: ``WERKBANK_STRICH`` = "1" schaltet die Form ein (Vorgabe aus), ``WERKBANK_STRICH_ZEICHEN`` ist die
Hoechstzahl gesprochener Zeichen je Reel, ``WERKBANK_STRICH_TAG`` die Hoechstzahl der Reels, die an einem Tag gesprochen
werden. Dazu gelten ``WERKBANK_ELEVENLABS_TAG`` (jede Rolle zaehlt wie eine Szene) und die Tagesgrenze in Sales."""
from __future__ import annotations

import os
import re

from spaces.marketing.workers import strich_lesen, strichfilm
from spaces.marketing.workers.video_stimme import Tageszaehler
from spaces.marketing.workers.werkbank_kurzform import (BILDART, KURZ_WORTE, STUFE, UEBERGABE_FELDER, Kurzform,
                                                        KurzformFehler)

FORM = "strich"
AN_ENV, ZEICHEN_ENV, TAG_ENV = "WERKBANK_STRICH", "WERKBANK_STRICH_ZEICHEN", "WERKBANK_STRICH_TAG"
TAG_VORGABE = 2
SATZ_AUS = "Strich-Reels sind an der Werkbank noch nicht eingeschaltet. Das Reel wartet."
SATZ_TAG = "Die Tagesgrenze für Strich-Reels ist erreicht ({n} heute). Das Reel wartet bis morgen."
SATZ_WEG = "Strich-Reels brauchen die bezahlte Stimme auf dem direkten Weg. Das Reel wartet."
SATZ_SCHLUESSEL = "Der Sprech-Rechner findet den Zugang zur bezahlten Stimme nicht. Das Reel wartet."
SATZ_TEXT = "Der Text dieser Szene passt nicht zum Konzept. Ändere das Konzept und gib es neu in Auftrag."


def ist_strich(kurzvideo) -> bool:
    return isinstance(kurzvideo, dict) and kurzvideo.get("form") == FORM


def an() -> bool:
    return os.environ.get(AN_ENV, "").strip() == "1"


def _ganz(name: str, vorgabe: int) -> int:
    """Ganze Zahl ab 0 aus der Umgebung; leer heisst Vorgabe, ein ungueltiger Wert 0 (dann entsteht nichts)."""
    roh = os.environ.get(name, "").strip()
    if not roh:
        return vorgabe
    return int(roh) if re.fullmatch(r"[0-9]{1,6}", roh) else 0


def zeichen_max() -> int:
    return min(_ganz(ZEICHEN_ENV, strich_lesen.ZEICHEN_VORGABE), strich_lesen.ZEICHEN_HOECHST)


def tagesgrenze() -> int:
    return _ganz(TAG_ENV, TAG_VORGABE)


def zaehler() -> Tageszaehler:
    """Eigener Zaehler neben dem der Stimme: eine Zeile je Reel, das zu sprechen begonnen wurde."""
    return Tageszaehler(Tageszaehler().ordner().with_name("strich_tag"))


def auftrag(kurzvideo: dict) -> dict:
    """Die gepruefte Auftragsdatei; KurzformFehler mit dem ersten Fund."""
    for feld in kurzvideo:
        if feld not in ("form", FORM, *UEBERGABE_FELDER):
            raise KurzformFehler(f'Unbekanntes Feld "{str(feld)[:30]}" im Strich-Reel.')
    fehler = strich_lesen.pruefen(kurzvideo.get(FORM), zeichen_max())
    if fehler:
        raise KurzformFehler(fehler[0])
    return kurzvideo[FORM]


def _vorgabe(a: dict) -> tuple[list[dict], list[dict]]:
    """Was die Pruefseite je Teil zeigt: Kopfzeile, hoechstens drei Gruppen von Sketchen, Schlusstafel. Damit hat jeder
    Teil zwei bis vier Punkte, wie es die Datenbank verlangt."""
    k, nr = strichfilm.teilung(a), 0
    aus = []
    for teil, sketche in enumerate((a["sketche"][:k], a["sketche"][k:])):
        gruppen = min(3, len(sketche))
        texte = [strichfilm.dialog([s for i, s in enumerate(sketche) if i * gruppen // len(sketche) == g])
                 for g in range(gruppen)]
        if teil == 0:
            texte.insert(0, f"Kopfzeile: {a['titel']}")
        else:
            s = a["schluss"]
            texte.append("Schlusstafel: " + " ".join(f"{s['gross']} {s['danach']} {s['frage']} {s['klein']}".split()))
        punkte = []
        for t in texte:
            nr += 1
            punkte.append({"nr": nr, "sagt": t, "bild": "avatar"})
        aus.append(punkte)
    return aus[0], aus[1]


def kurzform(kurzvideo: dict) -> Kurzform:
    """Gliederung und die zwei Szenen; KurzformFehler, wenn der Auftrag nicht gueltig ist."""
    a = auftrag(kurzvideo)
    szenen = [{"kurz": " ".join(text.split()[:KURZ_WORTE]), "sprechtext": text,
               "bild": {"schritte": [{"vorlage": "avatar", "ab_satz": 0}, {"vorlage": "avatar", "ab_satz": 1}]},
               "vorgabe": vorgabe} for text, vorgabe in zip(strichfilm.sprechtexte(a), _vorgabe(a))]
    gliederung = {"titel": a.get("thema") or a["titel"], "hook": strich_lesen.zeilen(a)[0][1],
                  "stufen": [{"name": STUFE, "szenen": [{"kurz": s["kurz"], "bildart": BILDART} for s in szenen]}],
                  "fehlt": []}
    return Kurzform(gliederung=gliederung, szenen=szenen, fehlend=0)
