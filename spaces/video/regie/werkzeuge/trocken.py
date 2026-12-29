"""Der Trockenlauf: ein ganzer Lauf ohne Modell. Beide Rollen spielt dieses Modul mit Mustertexten.

Es spricht mit demselben Werkzeug-Server wie Hermes, als Kindprozess ueber stdio und mit derselben Umgebung. So laufen
Annahme, Pruefungen, Bau und Bericht genauso wie im echten Lauf, nur steht in den Texten nichts. Die Texte richten sich
nach dem Bauplan, ohne ihn nach der Gliederung, enthalten keine Zahl und behaupten nichts. Der Pruefer gibt genau eine
Szene einmal zurueck, damit auch das Nachbessern mitlaeuft.

In einem Lauf mit Fachquellen gibt es dazu je Quelle eine Musteraussage mit einer echten Stelle aus der Datei, und jede
Szene nennt eine davon als Beleg.

Ein Bildfilm hat so wenige Szenen, wie er haben darf. Seine Bilder nimmt er der Reihe nach aus dem Bestand, und die
Einblendungen wechseln so, dass jede Art einmal gezeichnet wird, auch keine. Duerfte der Lauf bestellen, haben drei
Szenen ein Motiv als Text, die letzte davon als Bildpaar; statt bestellter Bilder kommen Muster (``medien``).

Gesprochen wird dabei nie: Ein Lauf mit Stimme ist ein ``LaufFehler``.
"""

from __future__ import annotations

import copy
import itertools
import json
import math
import os
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from types import TracebackType
from typing import Any

from spaces.marketing.claw import video_bild, video_code, video_texte
from spaces.marketing.claw.video_kontext import Kontext
from spaces.video.regie.skills.grenzen import SZENEN_MIN

from . import bildfilm, mischung, server
from .aussagen import WORTLAUT_MAX, WORTLAUT_MIN, normal, stellen_in
from .befund import NACHBESSERN, NICHT_GEPRUEFT, OHNE_SKILL
from .heim import _umgebung  # privat dort: Der Server soll genau das sehen, was er auch von Hermes bekommt
from .lauf import AUSSAGEN, GLIEDERUNG, KONZEPT, SZENEN, Lauf, LaufFehler, kann_bestellen
from .sitzung import Sitzung
from .texte import SZENEN_JE_ABGABE, clip_szenen, mit_figur
from .vorgaben import WURZEL, eingabe, erlaubte_ordner, material, vorgaben

ZEITLIMIT_S = 300.0
SERVER_LOG_DATEI = "trocken-server.log"
DATEIEN_MAX = 2000                  # so viele Dateien sieht sich die Suche nach Code je Ordner hoechstens an
WORTLAUT_MUSTER_MAX, FUNDSTELLE_MUSTER_MAX = WORTLAUT_MAX, 80      # Zeichen der Stellen in der Musterliste
ANFAENGE_MAX = 500                  # ab so vielen Woertern sucht die Musterliste hoechstens nach einer Stelle

NUR_STUMM = "Ein Trockenlauf ist immer stumm, dieser Lauf ist mit Stimme angelegt."

# Je Vorlage ihre Felder; bildschirm und code brauchen dazu eine echte Datei (``_felder``)
MUSTER: dict[str, dict[str, Any]] = {
    "titel": {"zeile": "Trockenlauf", "unterzeile": "Mustertext ohne Aussage"},
    "stichpunkte": {"ueberschrift": "Muster einer Liste", "punkte": ["Erster Punkt", "Zweiter Punkt"]},
    "zahl": {"zahl": "Eins", "einheit": "Muster", "erklaerung": "Hier steht später eine belegte Zahl"},
    "zitat": {"zitat": "So sieht ein Zitat aus.", "von": "Mustertext"},
    "vergleich": {"links": {"titel": "Vorher", "punkte": ["Muster links"]},
                  "rechts": {"titel": "Nachher", "punkte": ["Muster rechts"]}},
    "agenda": {"punkte": ["Erster Teil", "Zweiter Teil", "Dritter Teil"], "aktiv": 1},
    "ausgaenge": {"ueberschrift": "Muster der Verweise", "tiefer": "Ein Beispiel", "seitlich": "Der nächste Baustein",
                  "zurueck": "Zum Hauptvideo"},
}
# Ohne Bauplan im Wechsel: Nachbarn verschieden, zusammen genug verschiedene Vorlagen
_FOLGEN = (("titel", "stichpunkte"), ("zahl", "vergleich"), ("zitat", "titel"))
_WOERTER = ("dieser Mustersatz steht nur zur Probe da damit der Ablauf einmal ganz durchläuft und jede Folie ihre Zeit "
            "bekommt").split()

# Im Bildfilm gibt es keine Folien. Die Wortreihe steht in dieser Reihenfolge in jedem Satz ab zehn Woertern.
_WOERTER_BILD = ("dieser Mustersatz steht nur zur Probe da damit der Ablauf einmal ganz durchläuft und jedes Bild "
                 "seine Zeit bekommt").split()
_TITEL_BILD = {"art": "titel", "titel": MUSTER["titel"]["zeile"], "unterzeile": MUSTER["titel"]["unterzeile"]}
# nach dem Titel im Wechsel, ab Szene 2
_EINBLENDUNGEN: tuple[dict[str, Any] | None, ...] = (
    {"art": "wortreihe", "ab_satz": 0, "woerter": ["Mustersatz", "Probe", "Ablauf"]},
    {"art": "tafel", "ab_satz": 0, "ueberschrift": MUSTER["stichpunkte"]["ueberschrift"],
     "punkte": MUSTER["stichpunkte"]["punkte"]}, None)
# Nur in einem Lauf, der bestellen kann: Diese Szenen haben ein Motiv als Text, das Bildpaar beginnt mit dem Bild davor
_SZENEN_TEXT, _SZENE_PAAR = (1, 3, 4), 4
_BILDPAAR = {"bewegung": "bildpaar", "bezug_auf_szene": _SZENE_PAAR - 1,
             "paar": {"form": "erscheinen", "ab_satz": 1, "stellen": 2, "folge": "links"}}
_SAETZE_BILD = 4                    # einer fuer die Ueberschrift der Tafel, je einer fuer ihre Punkte


# --- Werkzeug-Server ---------------------------------------------------------------------------------------------------


class _Server:
    """Der Werkzeug-Server einer Rolle als Kindprozess; ``rufen`` ist ein Werkzeugaufruf."""

    def __init__(self, lauf: Lauf, rolle: str) -> None:
        self._fehler = lauf.pfad(SERVER_LOG_DATEI).open("ab")     # eine volle Pipe hielte den Server an
        flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        try:
            self._kind = subprocess.Popen([sys.executable, "-m", server.__name__], cwd=WURZEL,
                                          env=_umgebung(rolle, lauf, os.environ), stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE, stderr=self._fehler, **flags)
        except OSError as ausnahme:
            self._fehler.close()
            raise LaufFehler("Der Werkzeug-Server ließ sich nicht starten.") from ausnahme
        self._frist = threading.Timer(ZEITLIMIT_S, self._kind.kill)      # danach endet jedes Lesen mit nichts
        self._frist.daemon = True
        self._frist.start()
        self.aufrufe = 0

    def __enter__(self) -> _Server:
        return self

    def __exit__(self, art: type[BaseException] | None, wert: BaseException | None, spur: TracebackType | None) -> None:
        self._frist.cancel()
        try:
            self._kind.communicate(timeout=10)      # schliesst die Eingabe, dann endet der Server von selbst
        except (OSError, subprocess.TimeoutExpired):
            self._kind.kill()
            self._kind.communicate()
        finally:
            self._fehler.close()

    def rufen(self, werkzeug: str, **angaben: Any) -> dict[str, Any]:
        """Die Antwort des Werkzeugs; ``LaufFehler``, wenn es sie nicht gibt oder das Werkzeug ablehnt."""
        self.aufrufe += 1
        anfrage = {"jsonrpc": "2.0", "id": self.aufrufe, "method": "tools/call",
                   "params": {"name": werkzeug, "arguments": angaben}}
        try:
            daten = json.loads(self._fragen(anfrage)["result"]["content"][-1]["text"])
        except (OSError, ValueError, KeyError) as ausnahme:
            raise LaufFehler("Der Werkzeug-Server antwortet nicht.") from ausnahme
        satz = _ablehnung(daten)
        if satz is not None:
            raise LaufFehler(f"Der Trockenlauf kommt nicht weiter: {satz}")
        return daten

    def _fragen(self, anfrage: dict[str, Any]) -> dict[str, Any]:
        assert self._kind.stdin is not None and self._kind.stdout is not None
        self._kind.stdin.write(json.dumps(anfrage).encode("ascii") + b"\n")
        self._kind.stdin.flush()
        return json.loads(self._kind.stdout.readline())


def _ablehnung(daten: dict[str, Any]) -> str | None:
    """Der erste Satz einer Antwort, die nichts annimmt. ``abgelehnt`` ist bei Szenen ein Objekt je Nummer."""
    abgelehnt = daten.get("abgelehnt")
    if isinstance(abgelehnt, dict):
        return next((f"Szene {nr}: {saetze[0]}" for nr, saetze in abgelehnt.items()), None)
    return abgelehnt[0] if abgelehnt else daten.get("angehalten") or daten.get("fehler")


# --- Mustertexte -------------------------------------------------------------------------------------------------------


def _sprechtext(woerter: int, saetze: int, muster: list[str] = _WOERTER) -> str:
    """``saetze`` Saetze mit zusammen genau ``woerter`` Woertern, jeder vom Anfang des Musters."""
    fertig = []
    for i in range(saetze):
        anzahl = woerter // saetze + (1 if i < woerter % saetze else 0)
        satz = " ".join(muster[n % len(muster)] for n in range(anzahl))
        fertig.append(satz[0].upper() + satz[1:] + ".")
    return " ".join(fertig)


def _code_stellen(erlaubt: frozenset[str] | None) -> Iterator[str]:
    for name, wurzel in video_code.wurzeln(erlaubt).items():
        gesehen = 0
        for ordner, unterordner, dateien in os.walk(wurzel):
            unterordner[:] = sorted(u for u in unterordner if not u.startswith("."))
            for datei in sorted(dateien):
                yield f"{name}/{(Path(ordner) / datei).relative_to(wurzel).as_posix()}"
                gesehen += 1
            if gesehen >= DATEIEN_MAX:
                break


def _felder(vorlage: str, bild_ordner: frozenset[str] | None, code_ordner: frozenset[str] | None) -> dict[str, Any]:
    """Die Felder eines Musterschritts; Bild und Code sind echte Dateien aus den erlaubten Ordnern."""
    if vorlage == "bildschirm":
        bilder = video_bild.liste(bild_ordner)
        if not bilder:
            raise LaufFehler("Der Bauplan verlangt eine Folie mit Bild, aber die Marke hat hier kein Bild.")
        return {"datei": bilder[0], "unterschrift": "Muster eines Bildes"}
    if vorlage == "code":
        for datei in _code_stellen(code_ordner):
            if not isinstance(video_code.zeilen_lesen(datei, 1, 2, code_ordner), str):
                return {"ueberschrift": "Muster einer Codestelle", "quelle": {"datei": datei, "von": 1, "bis": 2}}
        raise LaufFehler("Der Bauplan verlangt eine Folie mit Code, aber die Marke hat hier keine Datei dafür.")
    if vorlage not in MUSTER:
        raise LaufFehler(f"Für die Folie {vorlage} hat der Trockenlauf keinen Mustertext.")
    return copy.deepcopy(MUSTER[vorlage])


def _schnitte(woerter: list[str], minimum: int, maximum: int) -> Iterator[str]:
    """Die ersten Woerter als Stelle mit ``minimum`` bis ``maximum`` Zeichen, die laengste zuerst."""
    enden = itertools.accumulate(len(wort) + 1 for wort in woerter[:maximum])
    for anzahl in reversed([anzahl for anzahl, ende in enumerate(enden, 1) if minimum < ende <= maximum + 1]):
        yield " ".join(woerter[:anzahl])


def _stelle(name: str, woerter: list[str], steht_da: Callable[[str], bool], minimum: int, maximum: int) -> str:
    """Eine Stelle aus ganzen Woertern, die auch die Pruefung der Aussagenliste nimmt, moeglichst vom Anfang und
    moeglichst lang. Eine Wortgrenze kann mitten in einer Zahlenangabe wie "10 000" liegen, darum entscheidet
    ``steht_da``. ``LaufFehler``, wenn sich keine findet."""
    for ab in range(min(len(woerter), ANFAENGE_MAX)):
        if steht_da(" ".join(woerter[ab:])):            # sonst beginnt hier keine Stelle, wo immer sie endet
            for stelle in _schnitte(woerter[ab:], minimum, maximum):
                if steht_da(stelle):
                    return stelle
    raise LaufFehler(f"Aus {name} lässt sich keine Musterstelle abschreiben: Der Trockenlauf findet dort keine "
                     f"{minimum} bis {maximum} Zeichen aus ganzen Wörtern und Zahlenangaben.")


def _musteraussage(name: str, text: str) -> dict[str, str]:
    woerter, steht_da = normal(text).split(" "), stellen_in(text)
    return {"aussage": "Hier steht später eine Aussage.", "quelle": name,
            "fundstelle": _stelle(name, woerter, steht_da, 1, FUNDSTELLE_MUSTER_MAX),
            "wortlaut": _stelle(name, woerter, steht_da, WORTLAUT_MIN, WORTLAUT_MUSTER_MAX), "art": "direkt"}


def _aussagen(unterlagen: Kontext) -> dict[str, Any]:
    """Die Musterliste: ein Lernziel und je Quelle eine Aussage ohne Inhalt, belegt mit einer Stelle moeglichst vom
    Anfang."""
    return {"lernziele": ["Hier steht später ein Lernziel."],
            "aussagen": [_musteraussage(quelle.name, quelle.text) for quelle in unterlagen.dokumente]}


def _szene(nr: int, bildart: str, platz: dict[str, Any] | None, ziel: int, daten: dict[str, Any],
           aussage: int | None = None) -> dict[str, Any]:
    """Eine Szene ohne Aussage und ohne Zahl; mit Bauplan passt sie auf ihren ``platz``, sonst hat sie ``ziel``
    Woerter. ``aussage`` ist die Nummer der Musteraussage, die sie belegt, nur in einem Lauf mit Fachquellen."""
    folien = _FOLGEN[(nr - 1) % len(_FOLGEN)] if platz is None else platz["folien"]
    if platz is not None:
        ziel = (platz["woerter"]["min"] + platz["woerter"]["max"]) // 2
    ordner = erlaubte_ordner(daten["bild_ordner"]), erlaubte_ordner(daten["code_ordner"])
    saetze = max(4, len(folien), math.ceil(ziel / mischung.CLIP_WOERTER_MAX))       # jeder kurz genug fuer einen Clip
    return {"nr": nr, "sprechtext": _sprechtext(ziel, saetze), "bildart": bildart,
            "bild": {"schritte": [{"vorlage": folie, "ab_satz": i} | _felder(folie, *ordner)
                                  for i, folie in enumerate(folien)]},
            "uebergang": "schnitt" if platz is None else platz["uebergang"],
            "belege": [] if aussage is None else [{"nr": aussage}], "ohne_sachaussage": aussage is None,
            "aendert_text": True}


def _bildszene(nr: int, ziel: int, bestand: list[dict[str, Any]], aussage: int | None = None, *,
               bestellen: bool = False) -> dict[str, Any]:
    """Wie ``_szene`` fuer den Bildfilm. Das Bild folgt allein aus der Nummer: So zeigen zwei Nachbarinnen nie
    dasselbe, zwei Bilder wechseln sich streng ab, und eine zurueckgegebene Szene behaelt ihres. Ohne Bestand ist jedes
    Motiv ein Text. ``bestellen``: Der Lauf duerfte es, dann sind die Motive aus ``_SZENEN_TEXT`` Texte."""
    einblendung = _TITEL_BILD if nr == 1 else _EINBLENDUNGEN[(nr - 2) % len(_EINBLENDUNGEN)]
    paar = _BILDPAAR if bestellen and nr == _SZENE_PAAR else {}
    if not bestand or bestellen and nr in _SZENEN_TEXT:
        motiv = {"text": f"two small tools now lie on the workbench, sample {nr}" if paar else
                 f"an empty workbench in soft daylight, sample {nr}"}
    else:
        motiv = {"bestand": bestand[(nr - 1) % len(bestand)]["name"]}
    return {"nr": nr, "sprechtext": _sprechtext(ziel, _SAETZE_BILD, _WOERTER_BILD),
            "belege": [] if aussage is None else [{"nr": aussage}], "ohne_sachaussage": aussage is None,
            "aendert_text": True,
            "bildplan": {"motiv": motiv, "bewegung": bildfilm.BEWEGUNGEN[0], "einblendung": einblendung} | paar}


def _einschuebe(szene: dict[str, Any], *, mit_figur: bool, clip: bool) -> list[dict[str, Any]]:
    """Das erste Muster, das die Regeln erlauben: ab Satz 0 ein Clip, wenn er darf, sonst ein Bild, danach ein bis zwei
    weitere Einschuebe mit Folien dazwischen. In jeder zweiten Szene ist einer davon die Figur, gern der letzte."""
    anzahl = len(video_texte.saetze(szene["sprechtext"]))
    stellen = [wo for zahl in (2, 3) for wo in itertools.combinations(range(anzahl), zahl)
               if wo[0] == 0 and all(b - a > 1 for a, b in itertools.pairwise(wo))]
    figuren = [True, False] if mit_figur and szene["nr"] % 2 == 0 else [False]
    einschuebe: list[dict[str, Any]] = []
    for als_clip, mit, wo in itertools.product([True, False] if clip else [False], figuren, stellen):
        for figur in reversed(wo[1:]) if mit else (None,):
            einschuebe = [_einschub(szene["nr"], ab, "figur" if ab == figur else
                                    "clip" if als_clip and ab == 0 else "bild") for ab in wo]
            if not mischung.pruefen(szene | {"mischung": einschuebe}, mit_figur=mit_figur, clip_erlaubt=clip):
                return einschuebe
    return einschuebe


def _einschub(nr: int, ab: int, art: str) -> dict[str, Any]:
    if art == "figur":
        return {"ab_satz": ab, "art": art, "schlagwort": "Muster der Figur"}
    bewegung = {"bewegung": "the light moves slowly"} if art == "clip" else {}
    return {"ab_satz": ab, "art": art, "schlagwort": "Muster eines Bildes",
            "motiv": f"an empty workshop table in soft daylight, sample {nr}-{ab}"} | bewegung


def _aufbau(bauplan: dict[str, Any] | None, machart: str, **felder: Any) -> dict[str, Any]:
    """Eine Stufe mit so vielen Szenen und den Bildarten, die der Bauplan verlangt. Im Bildfilm setzt die Bildart das
    Programm."""
    if machart == "bild":
        szenen = [{"kurz": "Mustertext ohne Aussage"} for _ in range(bildfilm.grenzen(machart).szenen[0])]
    else:
        arten = ["slide"] * SZENEN_MIN if bauplan is None else [platz["bildart"] for platz in bauplan["szenen"]]
        szenen = [{"kurz": "Mustertext ohne Aussage", "bildart": art} for art in arten]
    return {"hook": "Hier steht später der erste Satz.", "stufen": [{"name": "Mustertext", "szenen": szenen}]} | felder


# --- Rollen ------------------------------------------------------------------------------------------------------------


def pruefen(lauf: Lauf) -> None:
    """``LaufFehler``, wenn dieser Lauf nicht trocken laufen darf."""
    if lauf.daten.stimme != "stumm":
        raise LaufFehler(NUR_STUMM)


def sitzung(lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
    """Spielt eine Sitzung der Rolle mit hoechstens ``max_turns`` Werkzeugaufrufen. Gezaehlt wird nichts, denn kein
    Modell hat geantwortet. Lehnt der Server einen Mustertext ab, ist das der ``abbruch``."""
    pruefen(lauf)
    try:
        with _Server(lauf, rolle) as kind:
            (_regie if rolle == "regie" else _pruefer)(lauf, kind, max_turns)
    except LaufFehler as fehler:
        return Sitzung(0, "", str(fehler))
    return Sitzung(0, "Trockenlauf", None)


def _regie(lauf: Lauf, kind: _Server, max_turns: int) -> None:
    machart = lauf.daten.machart
    while kind.aufrufe + 2 <= max_turns:            # eine Runde ist Lesen und Abgeben
        auftrag = kind.rufen("auftrag_lesen")
        bauplan, eingaben = auftrag["bauplan"], eingabe(lauf)
        if auftrag["schritt"] == AUSSAGEN:
            kind.rufen("aussagen_abgeben", liste=_aussagen(material(lauf)))
            return                                  # das Konzept schreibt auch im echten Lauf eine neue Sitzung
        if auftrag["schritt"] == KONZEPT:
            kind.rufen("konzept_abgeben", konzept=_aufbau(
                bauplan, machart, thema=eingaben["thema"], kernaussage="Hier steht später die Kernaussage.",
                abschluss="Hier steht später der Abschluss."))
        elif auftrag["schritt"] == GLIEDERUNG:      # das Konzept des Betreibers passt nicht zum Bauplan
            kind.rufen("gliederung_abgeben", gliederung=_aufbau(bauplan, machart, titel=eingaben["thema"], fehlt=[]))
        elif auftrag["schritt"] == SZENEN:
            plaetze = {} if bauplan is None else {platz["nr"]: platz for platz in bauplan["szenen"]}
            anzahl = len(auftrag["szenen"])
            ziel = (bildfilm.ziel_woerter(lauf.daten.minuten, anzahl) if machart == "bild"
                    else video_texte.ziel_woerter(eingaben, anzahl) or video_texte.WOERTER_MIN)
            offen = [szene for szene in auftrag["szenen"] if "bildart" in szene][:SZENEN_JE_ABGABE]
            daten = vorgaben(lauf)
            aussagen = len(lauf.stand()["aussagen"]["aussagen"]) if lauf.daten.fachquellen else 0
            szenen = []
            for szene in offen:
                nr = szene["nr"]
                aussage = (nr - 1) % aussagen + 1 if aussagen else None
                szenen.append(_bildszene(nr, ziel, daten["bestand"], aussage,
                                         bestellen=kann_bestellen(lauf.daten)) if machart == "bild"
                              else _szene(nr, szene["bildart"], plaetze.get(nr), ziel, daten, aussage))
            if lauf.daten.mischung:
                erlaubt = clip_szenen(daten)
                mit_clip = (range(1, len(auftrag["szenen"]) + 1) if erlaubt is None else erlaubt)[:mischung.CLIPS_MAX]
                for szene in szenen:
                    szene["mischung"] = _einschuebe(szene, mit_figur=mit_figur(daten), clip=szene["nr"] in mit_clip)
            kind.rufen("szenen_abgeben", szenen=szenen)
        else:
            return


def _pruefer(lauf: Lauf, kind: _Server, max_turns: int) -> None:
    stoff = kind.rufen("pruefstoff_lesen")
    zurueck = 2 if stoff["befunde"] is None else None       # genau eine Szene, und nur im ersten Befund
    szenen = [{"nr": szene["nr"], "urteil": NACHBESSERN if szene["nr"] == zurueck else "gut",
               "grund": "Trockenlauf: Diese Szene wird einmal neu geschrieben." if szene["nr"] == zurueck else ""}
              for szene in stoff["szenen"]]
    kind.rufen("befund_abgeben", befund={
        "konzept": "getroffen", "skill": OHNE_SKILL if stoff["skill"] is None else "getroffen",
        "aussehen": NICHT_GEPRUEFT, "szenen": szenen, "offen": ["Trockenlauf: Kein Modell hat geprüft."],
        "lehren": []})
