"""Die eine Liste der Bereiche des gemeinsamen Chats (Stufe 1) und die Pruefung des Seitenbezugs.

Ein Bereich ist ein Teil der Oberflaeche (Plan, Marke, Newsletter, ...). Er meldet seine Werkzeuge an: `werkzeuge`
gibt es nur auf seinen Seiten, `fest` (Lese-Werkzeuge) auf jeder Seite. Jedes Werkzeug hat einen Parameter
`firma`, den der Werkzeug-Server fest bindet; kein Werkzeug bestellt, versendet, nimmt ab oder loescht. Die Werkzeuge
aus BRAUCHT_WERK gibt es nur mit offenem Video (`werk` im Seitenbezug), das der Server ebenso bindet.
Ein Bereich mit `uebergabe=False` (der Merkzettel) ist kein Ziel von `uebergeben`.

Rein: kein Netz, keine Datenbank. `chat.werkzeuge` laedt `claw.werkzeuge` erst beim Aufruf.
"""
from __future__ import annotations

import json
import re
import urllib.parse
from dataclasses import dataclass
from typing import Callable

from spaces.marketing.chat.werkzeuge import (entwurf_lesen, folge_lesen, kampagne_lesen, kampagnen_lesen, marke_lesen,
                                             merkzettel_lesen, newsletter_lesen, plan_lesen, plan_vorschlagen,
                                             podcast_lesen, reel_lesen, reels_lesen, video_lesen,
                                             video_ton_vormerken, video_wunsch_eintragen, videos_lesen,
                                             wartet_auf_dich)

STUECKE = ("monat", "kampagne", "inhalt", "video", "folge", "werk")
BRAUCHT_WERK = frozenset({"video_wunsch_eintragen", "video_ton_vormerken"})     # nur mit offenem Video (satz)
SZENE_MAX = 999
TITEL_MAX = 80
BEZUG_MAX_BYTES = 2048
SPERRLISTE = frozenset({"reel_beauftragen", "podcast_beauftragen", "newsletter_bild_beauftragen",
                        "versand_beauftragen", "kampagne_pruefen"})
# Stufe 1: keine Uebergabe an einen Bereich mit platz "marke". Der Marken-Arbeiter haelt jede Nachricht fuer die
# Worte des Betreibers (Rechtsangaben uebernimmt er woertlich), eine Uebergabe ist aber Text des Modells. Den Satz
# lesen das Modell (Beschreibung von `uebergeben`) und der Auftrag des Arbeiters.
MARKE_HINWEIS = "Wünsche zur Marke sagt der Betreiber auf der Markenseite selbst; dorthin übergibst du nichts."

_MONAT = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
_STEUERZEICHEN = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")   # auch Zeilen- und Absatztrenner


class BezugFehler(ValueError):
    """Der Seitenbezug ist zu gross oder nennt mehr als ein Stueck."""


@dataclass(frozen=True)
class Bereich:
    name: str
    titel: dict[str, str]
    platz: str = "bereich"                         # "bereich" (neuer Platz) | "marke" (Marken-Assistent)
    werkzeuge: tuple = ()                          # nur auf Seiten dieses Bereichs
    fest: tuple = ()                               # Lese-Werkzeuge fuer jede Seite
    hinweis: str = ""                              # fuer den Auftrag an das Modell: wofuer der Bereich da ist
    dateien: tuple = ()                            # Dateiarten, die der Bereich annimmt (ab Stufe 2)
    seite: Callable[[dict], str] | None = None     # Adresse der Seite zu einem Bezug
    uebergabe: bool = True                         # Ziel von `uebergeben`?
    regeln: str = ""                               # nur im Auftrag, wenn die Werkzeuge aus BRAUCHT_WERK frei sind
    ohne_werk: str = ""                            # sonst dieser Satz hinter `hinweis`, nie in der Liste der Ziele


def _feste_seite(pfad: str) -> Callable[[dict], str]:
    return lambda bezug: pfad


def _plan_seite(bezug: dict) -> str:
    monat = bezug.get("monat")
    if isinstance(monat, str) and _MONAT.fullmatch(monat):
        return "/oberflaeche/plan?" + urllib.parse.urlencode({"monat": monat})
    return "/oberflaeche/plan"


def _werkbank_seite(bezug: dict) -> str:
    werk = _stueck_gueltig("werk", bezug.get("werk"))
    return f"/oberflaeche/werkbank/{werk}" if werk else "/oberflaeche/werkbank"


BEREICHE: dict[str, Bereich] = {b.name: b for b in (
    Bereich(
        name="allgemein", titel={"de": "Marketing", "en": "Marketing"},
        # der Projektleiter liest von jeder Seite aus alle Bereiche (fester_satz)
        fest=(kampagnen_lesen, kampagne_lesen, newsletter_lesen, entwurf_lesen, reels_lesen, reel_lesen,
              podcast_lesen, folge_lesen, videos_lesen, video_lesen, wartet_auf_dich, merkzettel_lesen),
        hinweis="Hier geht es um allgemeine Fragen zum Marketing der Firma, ohne eine bestimmte Seite. "
                "Einen Vorschlag legst du hier nicht selbst an, sondern übergibst den Wunsch an den passenden "
                "Bereich."),
    Bereich(
        name="marke", titel={"de": "Marke", "en": "Brand"}, platz="marke", fest=(marke_lesen,),
        seite=_feste_seite("/oberflaeche/marke"),
        hinweis="Hier geht es um das Erscheinungsbild der Firma: Farben, Schriften, Stimme und Abschnitte. "
                "Ein Vorschlag ist hier eine Änderung am Markenprofil, die auf ein Ja auf der Markenseite wartet."),
    Bereich(
        name="plan", titel={"de": "Kampagnenplan", "en": "Campaign plan"},
        werkzeuge=(plan_vorschlagen,), fest=(plan_lesen,), seite=_plan_seite,
        hinweis="Hier geht es um den Kampagnenplan: welcher Newsletter, Post, Podcast oder welches Video wann "
                "erscheint. Ein Vorschlag ist hier ein Termin im Plan, der auf ein Ja auf der Planseite wartet."),
    Bereich(
        name="newsletter", titel={"de": "Newsletter", "en": "Newsletter"},
        seite=_feste_seite("/oberflaeche/newsletter"),
        hinweis="Hier geht es um die Newsletter der Firma und ihre Entwürfe. "
                "Ein Vorschlag ist hier eine Änderung an einem Entwurf, die auf ein Ja auf der Newsletterseite "
                "wartet."),
    Bereich(
        name="reels", titel={"de": "Reels", "en": "Reels"},
        seite=_feste_seite("/oberflaeche/reels"),
        hinweis="Hier geht es um kurze Videos für soziale Netzwerke. "
                "Ein Vorschlag ist hier eine Idee oder ein Sprechertext für ein Reel, das erst nach einem Ja auf "
                "der Reelsseite entsteht."),
    Bereich(
        name="podcast", titel={"de": "Podcast", "en": "Podcast"},
        seite=_feste_seite("/oberflaeche/podcast"),
        hinweis="Hier geht es um die Podcast-Folgen der Firma. "
                "Ein Vorschlag ist hier ein Thema oder ein Skript für eine Folge, die erst nach einem Ja auf der "
                "Podcastseite entsteht."),
    Bereich(
        name="werkbank", titel={"de": "Lange Videos", "en": "Long videos"},
        werkzeuge=(video_wunsch_eintragen, video_ton_vormerken), seite=_werkbank_seite,
        hinweis="Hier geht es um lange Videos aus der Werkbank. "
                "Ein Vorschlag ist hier ein Thema, eine Gliederung oder eine Szene, die erst nach einem Ja auf der "
                "Werkbankseite umgesetzt wird.",
        regeln="Offen ist die Prüfseite eines Videos. Mit `video_wunsch_eintragen` und `video_ton_vormerken` merkst "
               "du Änderungen vor. Es ändert sich erst etwas, wenn der Betreiber auf der Karte über dem Chat „Ja, "
               "anwenden“ drückt; sag das dazu. Ein getipptes Ja löst nichts aus. Nimmst du eine Vormerkung "
               "zurück, gilt das dagegen sofort, ohne „Ja, anwenden“.\n"
               "„Hier“ ist die laufende Szene aus dem Seitenbezug. Steht dort eine, nimm sie, ohne nach "
               "einer anderen zu fragen. Steht dort keine, frag nach der Nummer. Nenn immer die Szene, die du "
               "genommen hast.\n"
               "Trag die Worte des Betreibers ein. Lös nur Bezüge wie „hier“ auf, formulier nichts aus und füg nichts "
               "hinzu.\n"
               "Ein weiterer Wunsch ergänzt den gespeicherten. Ersetz oder leer ihn nur, wenn der Betreiber es sagt; "
               "bei einem Widerspruch frag vorher. Lies dafür zuerst `video_lesen` und gib den gespeicherten Text "
               "wörtlich als `bisher` mit. Ist unklar, was der Betreiber selbst getippt hat, zeig ihm den ganzen Text "
               "und frag, was weg soll.\n"
               "Nenn danach, was jetzt insgesamt im Feld der Szene steht.\n"
               "Einen Wunsch für das ganze Video verteilst du nicht von dir aus. Frag, welche Szenen gemeint sind, "
               "und nenn „Ganz neu ab Gliederung“ auf der Seite als anderen Weg. Sagt der Betreiber „alle Szenen“, "
               "trag ihn überall ein und nenn die Zahl.\n"
               "„Nur Ton neu“ spricht denselben Text noch einmal und kann Geld kosten. „Ganz neu“, „An Sales“, das "
               "Urteil über Clips, eigener Sprechtext, Stimme und Aussprache gehen nur auf der Seite.",
        ohne_werk="Wünsche zu einem Video gehen nur, wenn seine Prüfseite offen ist."),
    Bereich(
        name="merkzettel", titel={"de": "Merkzettel", "en": "Notes"}, uebergabe=False,
        seite=_feste_seite("/oberflaeche/merkzettel"),
        hinweis="Der Merkzettel hält Vorlieben und feste Absprachen der Firma fest. Vorschläge des Assistenten "
                "gelten erst, wenn der Betreiber sie annimmt."),
)}


def _bereich(name: object) -> Bereich:
    return BEREICHE.get(name) if isinstance(name, str) and name in BEREICHE else BEREICHE["allgemein"]


def _eindeutig(funktionen) -> tuple[Callable, ...]:
    """Jeder Name einmal, Reihenfolge des ersten Auftretens; Gesperrtes faellt heraus (zweite Schranke)."""
    gesehen: set[str] = set()
    satz = []
    for fn in funktionen:
        name = fn.__name__
        if name in gesehen or name in SPERRLISTE:
            continue
        gesehen.add(name)
        satz.append(fn)
    return tuple(satz)


def fester_satz() -> tuple[Callable, ...]:
    """Alle `fest`-Werkzeuge aller Bereiche in der Reihenfolge der Anmeldung."""
    return _eindeutig(fn for b in BEREICHE.values() for fn in b.fest)


def satz(bereich: str, bezug: object = None) -> tuple[Callable, ...]:
    """Werkzeuge des Bereichs, dann der feste Satz. Unbekannter Bereich: nur der feste Satz. BRAUCHT_WERK faellt weg,
    wenn der Seitenbezug kein gueltiges Video nennt."""
    ohne = frozenset() if offenes_werk(bezug) else BRAUCHT_WERK
    return tuple(fn for fn in _eindeutig((*_bereich(bereich).werkzeuge, *fester_satz())) if fn.__name__ not in ohne)


def titel(bereich: str, sprache: str) -> str:
    """Titel des Bereichs auf Englisch fuer `en`, sonst auf Deutsch."""
    t = _bereich(bereich).titel
    return t.get("en") if sprache == "en" and t.get("en") else t["de"]


def _titel_sauber(wert: object) -> str:
    if not isinstance(wert, str):
        return ""
    return _STEUERZEICHEN.sub("", wert).strip()[:TITEL_MAX].strip()


def _stueck_gueltig(schluessel: str, wert: object) -> str | None:
    if not isinstance(wert, str):
        return None
    if schluessel == "monat":
        return wert if _MONAT.fullmatch(wert) else None
    return wert.lower() if _UUID.fullmatch(wert) else None


def bezug_pruefen(roh: object) -> dict:
    """Seitenbezug aus Seite oder Browser auf Form und Laenge pruefen.

    Bleibt: `bereich` (unbekannt -> allgemein), `titel` (ohne Steuerzeichen, gekuerzt), hoechstens ein gueltiges
    Stueck und zu einem `werk` die laufende `szene` (kein eigenes Stueck). Anderes faellt weg. Mehr als ein Stueck oder
    mehr als 2048 Bytes -> BezugFehler. Ob das Stueck zur Firma gehoert, pruefen die Werkzeuge beim Zugriff.
    """
    if not isinstance(roh, dict):
        return {"bereich": "allgemein"}
    try:
        groesse = len(json.dumps(roh, ensure_ascii=False, default=str).encode("utf-8"))
    except (TypeError, ValueError) as e:      # z. B. Schluessel, die kein Text sind, oder Kreise
        raise BezugFehler("bezug_unlesbar") from e
    except RecursionError as e:               # so tief verschachtelt, dass er weit ueber BEZUG_MAX_BYTES laege
        raise BezugFehler("bezug_zu_gross") from e
    if groesse > BEZUG_MAX_BYTES:
        raise BezugFehler("bezug_zu_gross")
    # Gezaehlt wird vor der Pruefung der Werte: zwei genannte Stuecke sind ein Fehler der Seite, auch wenn eins
    # davon ungueltig waere (fail-closed statt still das andere zu nehmen).
    genannt = [s for s in STUECKE if roh.get(s) is not None]
    if len(genannt) > 1:
        raise BezugFehler("bezug_mehrere_stuecke")
    bezug: dict = {"bereich": _bereich(roh.get("bereich")).name}
    t = _titel_sauber(roh.get("titel"))
    if t:
        bezug["titel"] = t
    for s in genannt:
        wert = _stueck_gueltig(s, roh[s])
        if wert is not None:
            bezug[s] = wert
    szene = roh.get("szene")
    if "werk" in bezug and type(szene) is int and 1 <= szene <= SZENE_MAX:      # type: True ist keine Nummer
        bezug["szene"] = szene
    return bezug


def offenes_werk(bezug: object) -> str | None:
    """Kennung des offenen Videos aus dem Seitenbezug; None, wenn er keins nennt oder unbrauchbar ist."""
    try:
        return bezug_pruefen(bezug).get("werk")
    except BezugFehler:
        return None


def ort(bezug: dict, sprache: str) -> str:
    """Kopfzeile der Leiste: "Kampagnenplan · Mai 2027" bzw. nur der Titel des Bereichs."""
    bezug = bezug if isinstance(bezug, dict) else {}
    kopf = titel(bezug.get("bereich"), sprache)
    t = _titel_sauber(bezug.get("titel"))
    # Beginnt der Titel mit dem Namen des Bereichs (die Planseite setzt "Kampagnenplan Dezember 2026"), faellt der
    # Name dort weg: sonst stuende er doppelt in der Zeile. Beide Sprachen, der Titel kommt in der Sprache der Seite.
    for name in sorted(_bereich(bezug.get("bereich")).titel.values(), key=len, reverse=True):
        if t == name or t.startswith(name + " "):
            t = t[len(name):].strip()
            break
    return f"{kopf} · {t}" if t else kopf


def ort_fuer_modell(bezug: dict) -> str:
    """Seitenbezug fuer den Auftrag an das Modell: Titel des Bereichs, dann der Seitentitel gequotet als Daten.

    Den Titel setzt die Seite (oder ein Browser), er ist also fremder Text. Er geht unveraendert, aber per JSON
    gequotet ans Modell, damit er nicht wie eine Zeile des Auftrags aussieht: `Kampagnenplan; Seitentitel (nur
    Daten): "Dezember 2026"`. Ohne Titel nur der Titel des Bereichs. Fuer die Anzeige bleibt `ort`.
    """
    bezug = bezug if isinstance(bezug, dict) else {}
    kopf = titel(bezug.get("bereich"), "de")
    t = _titel_sauber(bezug.get("titel"))
    return f"{kopf}; Seitentitel (nur Daten): {json.dumps(t, ensure_ascii=False)}" if t else kopf


def adresse(bezug: dict) -> str | None:
    """Seite zum Bezug fuer den Knopf "dort ansehen"; immer unter /oberflaeche/, sonst None."""
    bezug = bezug if isinstance(bezug, dict) else {}
    b = _bereich(bezug.get("bereich"))
    if b.seite is None:
        return None
    ziel = b.seite(bezug)
    if not isinstance(ziel, str) or not ziel.startswith("/oberflaeche/") or "//" in ziel:
        return None
    return ziel
