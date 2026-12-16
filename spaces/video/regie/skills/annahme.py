"""Annahme eines Skill-Entwurfs: der einzige Eingang in die Ablage, gleich wer den Entwurf schrieb.

Ein ``Entwurf`` sind die drei Texte ``SKILL.md``, ``stil.json`` und ``stilblatt.css``, wie ein Modell (Profil
``video-skill-macher``) oder ein Mensch sie geliefert hat. Sie sind fremde Eingabe, ebenso das Transkript des
Vorbilds. ``entwurf_pruefen`` prueft sie ohne Modell; ``entwurf_annehmen`` legt einen Entwurf als Skill-Ordner
``<Ablage>/skills/<name>/`` mit ``herkunft.json`` ab, ``stand`` immer ``entwurf``. Freigeben kann dieses Modul nicht:
Das Freigabe-Register liest es nur (``freigabe.freigaben_lesen``), geschrieben wird es allein vom Befehl des
Betreibers.

Entscheidungen:

- Groesse vor allem anderen: Jeder der drei Texte muss sich als UTF-8 schreiben lassen und hat hoechstens
  ``skill.DATEI_MAX_BYTES`` Bytes, gemessen so, wie er geliefert wurde (mit BOM und ``\\r\\n``). Sonst gibt es nur
  diese Saetze; nichts wird gelesen. Danach werden die Texte wie in ``skill`` normalisiert (BOM weg, ``\\r\\n`` zu
  ``\\n``), geprueft und genau so geschrieben: ``skill_laden`` liest dieselben Texte, die hier geprueft wurden.
- Woertlich: Woerter sind ``re.findall(r"\\w+", …)`` ueber dem gefalteten Text (NFKC, ohne Formatzeichen der
  Kategorie Cf, ``casefold``, ä/ö/ü zu ae/oe/ue; ``_woerter``), auf beiden Seiten gleich. Verboten ist jede Folge von
  ``WOERTLICH_MAX + 1`` Woertern, die genau so im Transkript steht. Eine Stelle ist ein zusammenhaengendes Stueck
  aus sich ueberlappenden solchen Folgen und zaehlt einmal, mit dem Index ihres ersten Worts. Geprueft werden
  ``SKILL.md``, jeder Text in ``stil.json`` einzeln (Schluessel und Werte; ist das JSON kaputt, der ganze Text) und
  ``stilblatt.css``. Die Folgen des Transkripts werden je Pruefung einmal in eine Menge gelegt.
- Kein Satz wiederholt Text aus dem Transkript: Ein Satz einer Pruefung, der selbst eine verbotene Folge traegt (die
  Pruefungen zeigen gekuerzte Stuecke des Entwurfs), wird durch einen Satz ohne dieses Stueck ersetzt. Eigene Saetze
  nennen nur Dateien, Zahlen und Pfade aus festen Namen.
- Messwerte: Ohne Messung traegt kein Wert ``gemessen``. Mit Messung tragen die fuenf Werte in ``TEMPO_MESSWERTE``
  und, wenn die Messung Anteile hat, ``aufbau.abschnitte`` die Herkunft ``gemessen`` und gleichen der Messung auf
  ``MESS_TOLERANZ``; jeder andere Wert mit ``gemessen`` ist ein Fehler. Abweichende Zahlen werden abgelehnt, nie
  still ersetzt.
- Ablegen, ganz oder gar nicht: Die vier Dateien entstehen in einem Nachbarordner ``skills/.<name>.neu-…`` (ein
  Punkt vorn erfuellt ``NAME`` nie, ``skills()`` laedt ihn also nie). Ein alter Ordner gleichen Namens wird beiseite
  gerueckt (``.<name>.alt-…``), der neue an seine Stelle gesetzt, der alte dann geloescht: Alte Zusatzdateien
  ueberleben nicht. Ausserhalb von ``<Ablage>/skills/`` wird nichts geschrieben; ist ``skills`` oder
  ``skills/<name>`` eine Verknuepfung oder keine Ordner, wird abgelehnt. Unmittelbar vor dem Umsetzen wird das
  Register noch einmal gelesen. ``skills/`` entsteht erst beim Schreiben; nach jeder Ablehnung ist die Ablage, wie
  sie war. Scheitert das Umsetzen und kommt der alte Ordner nicht zurueck, nennt der Satz den Nachbarordner, in dem
  er liegt (relativ zu ``skills/``).
- Letzter Versuch: Ein Entwurf mit Fehlern wird mit ``grund`` abgelegt und ist damit nie ladbar
  (``skill.ENTWURF_MIT_GRUND``), auch wenn sein Inhalt jede Pruefung von ``skill_laden`` bestuende. Eine Datei, die
  an Groesse oder Kodierung scheiterte, wird leer abgelegt; von ihrem Inhalt wird nichts geschrieben.
- Ungueltiges UTF-8 in einer Datei des Ordners bleibt beim Lesen als Surrogat stehen (``surrogateescape``) und wird
  mit ``<datei>: ist kein gültiges UTF-8.`` abgelehnt; kein spaeterer Schritt wirft daran.
- Angaben des Aufrufers (Name, Vorbild, Mandant, Datum) werden vor jedem Pfad geprueft. Sind sie falsch, wird auch im
  letzten Versuch nichts geschrieben, und kein Satz wiederholt sie.
- Transkript und Messung reicht kein Aufrufer herein: ``entwurf_annehmen`` liest sie zum genannten Vorbild aus dem
  Katalog der Ablage (``katalog.messen.gemessen_lesen``). Ein Vorbild, das nicht gemessen ist oder kein Transkript
  hat, laesst nichts schreiben; so kann niemand die Woertlich-Pruefung mit einem leeren Transkript umgehen.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
import shutil
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from spaces.video.regie.katalog.eintrag import KatalogFehler
from spaces.video.regie.katalog.messen import gemessen_lesen

from .ablage import ablage, katalog_ordner, skills_ordner
from .freigabe import FreigabeFehler, freigaben_lesen
from .grenzen import ALLGEMEIN, GESPERRTE_NAMEN, KUERZEL, MANDANT, NAME
from .skill import DATEI_MAX_BYTES, _gemessene_stellen, _json_lesen, _text, herkunft_pruefen, skill_md_pruefen
from .stil import stil_pruefen
from .stilblatt import kontrast_pruefen, stilblatt_pruefen

WOERTLICH_MAX = 7
MESS_TOLERANZ = 0.005
GRUND_MAX = 1000                     # herkunft.schema.json: grund maxLength
TEMPO_MESSWERTE: dict[str, tuple[str, ...]] = {          # Pfad in stil.json -> Schluessel in der Messung
    "tempo.szene_s.mittel": ("szene_s", "mittel"),
    "tempo.szene_s.min": ("szene_s", "min"),
    "tempo.szene_s.max": ("szene_s", "max"),
    "tempo.schnitte_je_minute": ("schnitte_je_minute",),
    "tempo.woerter_je_minute": ("woerter_je_minute",),
}
ABSCHNITTE = "aufbau.abschnitte"
_WORT = re.compile(r"\w+")
_PFAD_SICHER = re.compile(r"[a-z0-9_]{1,40}(?:\.[a-z0-9_]{1,40}|\[[0-9]{1,4}\])*")
_PFAD_MAX = 80
_ZAHL_MAX = 24
_GLEITKOMMA_SPIEL = 1e-9


@dataclass(frozen=True)
class Entwurf:
    """Die drei Texte eines Entwurfs, so wie sie geliefert wurden."""

    skill_md: str
    stil_json: str
    stilblatt: str


@dataclass(frozen=True)
class Annahme:
    """Ergebnis von ``entwurf_annehmen``: ``angenommen`` nur ohne Fehler; ``ordner`` ist der abgelegte Skill-Ordner
    (auch ein abgelehnter aus dem letzten Versuch) oder ``None``, wenn nichts geschrieben wurde."""

    angenommen: bool
    fehler: list[str]
    ordner: Path | None


# --- Entwurf lesen ------------------------------------------------------------------------------


def _roh_lesen(ordner: Path, datei: str, vorhanden: set[str]) -> str:
    """Eine Datei des Entwurfs als Text, nur als echte Datei in genau dieser Schreibweise, sonst ``""``. Gelesen
    werden hoechstens ``DATEI_MAX_BYTES + 1`` Bytes, dekodiert als UTF-8 mit ``surrogateescape`` und ohne BOM zu
    entfernen: Ungueltige Bytes bleiben als Ersatz-Surrogate stehen und ``_form`` lehnt sie ab; ein Text aus einer zu
    grossen Datei hat wieder mehr als ``DATEI_MAX_BYTES`` Bytes und wird abgelehnt, nie gekuerzt angenommen."""
    if datei not in vorhanden:
        return ""
    pfad = ordner / datei
    try:
        if pfad.is_symlink() or not pfad.is_file():
            return ""
        with pfad.open("rb") as strom:
            daten = strom.read(DATEI_MAX_BYTES + 1)
    except OSError:
        return ""
    return daten.decode("utf-8", errors="surrogateescape")


def entwurf_aus_ordner(ordner: Path) -> Entwurf:
    """Den Entwurf aus ``SKILL.md``, ``stil.json`` und ``stilblatt.css`` in ``ordner``; eine fehlende (oder nicht
    lesbare) Datei ist ``""``. Wirft nie."""
    ordner = Path(ordner)
    try:
        vorhanden = {eintrag.name for eintrag in ordner.iterdir()} if ordner.is_dir() else set()
    except OSError:
        vorhanden = set()
    return Entwurf(skill_md=_roh_lesen(ordner, "SKILL.md", vorhanden),
                   stil_json=_roh_lesen(ordner, "stil.json", vorhanden),
                   stilblatt=_roh_lesen(ordner, "stilblatt.css", vorhanden))


# --- woertlich ----------------------------------------------------------------------------------


_FALTEN = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"})


def _woerter(text: str) -> list[str]:
    """Woerter fuer den Vergleich, auf beiden Seiten gleich gefaltet: NFKC, Formatzeichen (Kategorie Cf: Nullbreite,
    weiches Trennzeichen) entfernt, ``casefold`` (ß zu ss), ä/ö/ü zu ae/oe/ue."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(z for z in text if unicodedata.category(z) != "Cf")
    return _WORT.findall(text.casefold().translate(_FALTEN))


def _laenge(grenze: int) -> int:
    if isinstance(grenze, bool) or not isinstance(grenze, int) or grenze < 0:
        raise ValueError("grenze muss eine ganze Zahl ab 0 sein.")
    return grenze + 1


def _folgen(transkript: str, laenge: int) -> frozenset[tuple[str, ...]]:
    """Alle Folgen von ``laenge`` Woertern des Transkripts, einmal gerechnet."""
    woerter = _woerter(transkript)
    return frozenset(tuple(woerter[i:i + laenge]) for i in range(len(woerter) - laenge + 1))


def _stellen(text: str, folgen: frozenset[tuple[str, ...]], laenge: int) -> list[int]:
    if not folgen:
        return []
    woerter = _woerter(text)
    stellen: list[int] = []
    ende = 0                                  # erstes Wort hinter der letzten gefundenen Folge
    for i in range(len(woerter) - laenge + 1):
        if tuple(woerter[i:i + laenge]) in folgen:
            if not stellen or i >= ende:
                stellen.append(i)
            ende = i + laenge
    return stellen


def woertliche_stellen(text: str, transkript: str, grenze: int = WOERTLICH_MAX) -> list[int]:
    """Indizes (Wort ab 0) der Stellen in ``text``, an denen ``grenze + 1`` oder mehr Woerter genau so im
    ``transkript`` stehen; ueberlappende Folgen bilden eine Stelle. Siehe Moduldoku."""
    laenge = _laenge(grenze)
    return _stellen(text, _folgen(transkript, laenge), laenge)


def _texte_in(daten: object) -> list[str]:
    """Alle Texte (Schluessel und Werte) eines gelesenen JSON, in der Reihenfolge des Dokuments."""
    texte: list[str] = []
    offen: list[object] = [daten]
    while offen:
        knoten = offen.pop()
        if isinstance(knoten, str):
            texte.append(knoten)
        elif isinstance(knoten, dict):
            for schluessel, wert in reversed(list(knoten.items())):
                offen += [wert, schluessel]
        elif isinstance(knoten, list):
            offen += reversed(knoten)
    return texte


def _woertlich_satz(datei: str, texte: list[str], folgen: frozenset[tuple[str, ...]], laenge: int) -> list[str]:
    anzahl, erste = 0, None
    for text in texte:
        stellen = _stellen(text, folgen, laenge)
        if stellen and erste is None:
            erste = stellen[0]
        anzahl += len(stellen)
    if not anzahl:
        return []
    return [f"{datei} übernimmt {anzahl} Stellen mit {laenge} oder mehr Wörtern wörtlich aus dem Transkript "
            f"(erste ab Wort {erste})."]


def _ohne_transkript(saetze: list[str], folgen: frozenset[tuple[str, ...]], laenge: int) -> list[str]:
    """Saetze, die selbst eine verbotene Folge tragen, ohne das Stueck: nur Datei und Hinweis."""
    sauber: list[str] = []
    for satz in saetze:
        if _stellen(satz, folgen, laenge):
            datei = ("SKILL.md" if satz.startswith("SKILL.md") else
                     "stil.json" if satz.startswith(("stil.json", "Bauplan")) else
                     "herkunft.json" if satz.startswith("herkunft.json") else "stilblatt.css")
            satz = (f"{datei}: Ein Satz der Prüfung wird nicht gezeigt, weil er Text aus dem Transkript "
                    "wiederholen würde.")
        sauber.append(satz)
    return list(dict.fromkeys(sauber))


# --- Messwerte ----------------------------------------------------------------------------------


def _knoten(daten: object, schluessel: tuple[str, ...]) -> object:
    for teil in schluessel:
        if not isinstance(daten, dict):
            return None
        daten = daten.get(teil)
    return daten


def _zahl(wert: object) -> float | None:
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        return None
    try:
        zahl = float(wert)
    except OverflowError:
        return None
    return zahl if math.isfinite(zahl) else None


def _zahl_text(wert: object) -> str:
    """Eine Zahl, die ``_zahl`` angenommen hat, fuer einen Satz: wie geschrieben, sehr lange Zahlen gekuerzt."""
    text = repr(wert)
    zahl = _zahl(wert)
    return text if len(text) <= _ZAHL_MAX or zahl is None else f"{zahl:.6g}"


def _pfad(pfad: str) -> str:
    """Ein Pfad aus ``_gemessene_stellen`` fuer einen Satz: nur, wenn er aus festen, harmlosen Teilen besteht."""
    return pfad if len(pfad) <= _PFAD_MAX and _PFAD_SICHER.fullmatch(pfad) else "(ein Wert)"


def _gemessen(knoten: object) -> bool:
    return isinstance(knoten, dict) and knoten.get("herkunft") == "gemessen"


def _abweichung(wo: str, ist: object, soll: object, was: str = "Wert") -> list[str]:
    ist_zahl, soll_zahl = _zahl(ist), _zahl(soll)
    if soll_zahl is None:
        return [f"{wo}: die Messung hat dafür keinen gültigen Wert."]
    if ist_zahl is None:
        return [f"{wo}: {was} ist keine endliche Zahl."]
    if abs(ist_zahl - soll_zahl) > MESS_TOLERANZ + _GLEITKOMMA_SPIEL:
        return [f"{wo}: {was} {_zahl_text(ist)} weicht von der Messung {_zahl_text(soll)} ab (erlaubt sind 0,005)."]
    return []


def _abschnitte_abgleichen(stil: dict, anteile: list) -> list[str]:
    wo = f"stil.json {ABSCHNITTE}"
    knoten = _knoten(stil, tuple(ABSCHNITTE.split(".")))
    if not (isinstance(knoten, dict) and _gemessen(knoten)):
        return [f"{wo}: muss mit einer Messung die Herkunft gemessen tragen."]
    ist = knoten.get("wert")
    if not isinstance(ist, list):
        return [f"{wo}: wert ist keine Liste."]
    if len(ist) != len(anteile):
        return [f"{wo}: hat {len(ist)} Abschnitte, die Messung {len(anteile)}."]
    fehler: list[str] = []
    for nummer, (eigen, gemessen) in enumerate(zip(ist, anteile), start=1):
        stelle = f"{wo} Abschnitt {nummer}"
        if not (isinstance(gemessen, dict) and isinstance(gemessen.get("name"), str)):
            fehler.append(f"{stelle}: die Messung hat dafür keinen gültigen Wert.")
            continue
        eigen = eigen if isinstance(eigen, dict) else {}
        if eigen.get("name") != gemessen["name"]:
            fehler.append(f"{stelle}: der Name weicht von der Messung ab.")
        fehler += _abweichung(stelle, eigen.get("anteil"), gemessen.get("anteil"), "Anteil")
    return fehler


def messwerte_abgleichen(stil: dict, messung: dict | None) -> list[str]:
    """Saetze zu Werten mit der Herkunft ``gemessen`` in ``stil`` gegen die Messung (Inhalt von ``messung.json`` aus
    ``katalog.messen``) oder ``None``. Siehe Moduldoku; leer heisst gut. Wirft nie."""
    if not isinstance(stil, dict):
        return []
    gemessen = _gemessene_stellen(stil)
    if messung is None:
        return [f"stil.json {_pfad(p)}: trägt die Herkunft gemessen, aber ohne Messung darf kein Wert gemessen "
                "sein." for p in gemessen]
    if not isinstance(messung, dict):
        return ["Die Messung ist kein Objekt."]
    fehler: list[str] = []
    for pfad, schluessel in TEMPO_MESSWERTE.items():
        knoten = _knoten(stil, tuple(pfad.split(".")))
        if not (isinstance(knoten, dict) and _gemessen(knoten)):
            fehler.append(f"stil.json {pfad}: muss mit einer Messung die Herkunft gemessen tragen.")
            continue
        fehler += _abweichung(f"stil.json {pfad}", knoten.get("wert"), _knoten(messung, schluessel))
    anteile = messung.get("anteile")
    mit_anteilen = isinstance(anteile, list) and len(anteile) > 0
    if isinstance(anteile, list) and mit_anteilen:
        fehler += _abschnitte_abgleichen(stil, anteile)
    erlaubt = set(TEMPO_MESSWERTE) | ({ABSCHNITTE} if mit_anteilen else set())
    fehler += [f"stil.json {_pfad(p)}: trägt die Herkunft gemessen, aber die Messung liefert dafür keinen Wert."
               for p in gemessen if p not in erlaubt]
    return fehler


# --- pruefen ------------------------------------------------------------------------------------


def _form(entwurf: Entwurf) -> tuple[list[str], dict[str, str]]:
    """Saetze zu Typ, Kodierung und Groesse und die normalisierten Texte (``""`` fuer jede Datei, die durchfiel)."""
    roh = {"SKILL.md": getattr(entwurf, "skill_md", None), "stil.json": getattr(entwurf, "stil_json", None),
           "stilblatt.css": getattr(entwurf, "stilblatt", None)}
    fehler: list[str] = []
    texte: dict[str, str] = {}
    for datei, text in roh.items():
        texte[datei] = ""
        if not isinstance(text, str):
            fehler.append(f"{datei}: ist kein Text.")
            continue
        # Groesse zuerst: surrogatepass zaehlt jedes Surrogat mit 3 Bytes, nie weniger als die gelesenen Bytes; so
        # bleibt eine angeschnittene zu grosse Datei "zu gross" statt "kein UTF-8"
        if len(text.encode("utf-8", errors="surrogatepass")) > DATEI_MAX_BYTES:
            fehler.append(f"{datei}: ist größer als {DATEI_MAX_BYTES} Bytes.")
            continue
        try:
            text.encode("utf-8")
        except UnicodeEncodeError:
            fehler.append(f"{datei}: ist kein gültiges UTF-8.")
            continue
        texte[datei] = _text(text)
    return fehler, texte


@dataclass(frozen=True)
class _Geprueft:
    fehler: list[str]                       # schon ohne Transkript-Text
    texte: dict[str, str]                   # die zu schreibenden Texte, normalisiert
    stil: object                            # stil.json gelesen, sonst None
    folgen: frozenset[tuple[str, ...]]      # die Folgen des Transkripts (fuer weitere Saetze)


def _pruefen(entwurf: Entwurf, name: str, transkript: str, messung: dict | None) -> _Geprueft:
    laenge = WOERTLICH_MAX + 1
    fehler, texte = _form(entwurf)
    folgen = _folgen(transkript if isinstance(transkript, str) else "", laenge)
    if fehler:
        return _Geprueft(fehler, texte, None, folgen)
    css = texte["stilblatt.css"]

    fehler = skill_md_pruefen(texte["SKILL.md"], name)
    json_fehler, stil = _json_lesen(texte["stil.json"], "stil.json")
    fehler += json_fehler
    stil_gut = False
    if not json_fehler:
        satz = stil_pruefen(stil)
        stil_gut = not satz
        fehler += satz
    fehler += stilblatt_pruefen(css)
    if stil_gut and isinstance(stil, dict):                  # Kontrast nur, wenn stil.json bestanden hat
        fehler += kontrast_pruefen(css, stil["aussehen"])

    fehler += _woertlich_satz("SKILL.md", [texte["SKILL.md"]], folgen, laenge)
    stil_texte = [texte["stil.json"]] if json_fehler else _texte_in(stil)
    fehler += _woertlich_satz("stil.json", stil_texte, folgen, laenge)
    fehler += _woertlich_satz("stilblatt.css", [css], folgen, laenge)
    if isinstance(stil, dict):
        fehler += messwerte_abgleichen(stil, messung)
    return _Geprueft(_ohne_transkript(fehler, folgen, laenge), texte, stil, folgen)


def entwurf_pruefen(entwurf: Entwurf, *, name: str, transkript: str, messung: dict | None) -> list[str]:
    """Alle Saetze zum Entwurf fuer den Skill-Ordner ``name``; leer heisst: darf als Skill abgelegt werden.
    Groesse und Kodierung zuerst (dann nur diese Saetze), sonst JSON lesbar, ``skill_md_pruefen``, ``stil_pruefen``,
    ``stilblatt_pruefen``, bei gueltigem ``stil.json`` ``kontrast_pruefen``, woertliche Stellen und
    ``messwerte_abgleichen``. Kein Satz wiederholt Text aus dem Transkript. Wirft nie bei fremdem Text."""
    return _pruefen(entwurf, name, transkript, messung).fehler


# --- annehmen -----------------------------------------------------------------------------------


class _Abgelehnt(Exception):
    def __init__(self, saetze: list[str]) -> None:
        super().__init__("; ".join(saetze))
        self.saetze = saetze


def _marke(mandant: object) -> str | None:
    """Der Mandant in der Form des Registers (ohne Rand, klein, nur ASCII) oder ``None``."""
    if not isinstance(mandant, str):
        return None
    rein = mandant.strip()
    if not rein or not rein.isascii():
        return None
    rein = rein.lower()
    return rein if rein == ALLGEMEIN or MANDANT.fullmatch(rein) else None


def _angaben_pruefen(name: object, mandant: object, vorbild: object, heute: object) -> list[str]:
    """Saetze zu den Angaben des Aufrufers; keiner wiederholt eine Angabe."""
    fehler: list[str] = []
    if not (isinstance(name, str) and NAME.fullmatch(name)):
        fehler.append(f"Der Name des Skills erfüllt das Muster {NAME.pattern} nicht (klein, Ziffern, - und _, "
                      "höchstens 40 Zeichen).")
    elif name in GESPERRTE_NAMEN:
        fehler.append("Der Name des Skills ist gesperrt, er ist ein Wert des Hauses für foliensatz.")
    if _marke(mandant) is None:
        fehler.append(f"Der Mandant muss {ALLGEMEIN} sein oder nur aus ASCII nach dem Muster {MANDANT.pattern} "
                      "bestehen.")
    if not (vorbild is None or (isinstance(vorbild, str) and KUERZEL.fullmatch(vorbild))):
        fehler.append(f"vorbild muss None oder ein Katalog-Kürzel nach dem Muster {KUERZEL.pattern} sein.")
    if not isinstance(heute, date):
        fehler.append("heute ist kein Datum.")
    return fehler


def _sperre(ort: Path, name: str) -> list[str]:
    """Saetze, wenn ``name`` im Freigabe-Register steht (gleich ob der Eintrag noch gilt) oder das Register nicht
    lesbar ist; sonst ``[]``."""
    satz = f"Skill {name} ist freigegeben und wird nicht überschrieben; erst die Freigabe zurücknehmen."
    try:
        eintraege = freigaben_lesen(ort)
    except FreigabeFehler as fehler:
        return [satz, *fehler.fehler]
    except Exception:   # noqa: BLE001 - was sich nicht lesen laesst, sperrt
        return [satz]
    return [satz] if name in eintraege else []


def _grund(fehler: list[str]) -> str:
    """Die Saetze fuer ``grund``: mit ``"; "`` verbunden, hoechstens ``GRUND_MAX`` Zeichen, nie ein Surrogat."""
    text = "; ".join(fehler).encode("utf-8", errors="backslashreplace").decode("utf-8")
    return text if len(text) <= GRUND_MAX else text[:GRUND_MAX - 1] + "…"


def _ist_echt(pfad: Path, echt: Path) -> bool:
    """``pfad`` ist ein echter Ordner (keine Verknuepfung) genau an der Stelle ``echt``."""
    return not pfad.is_symlink() and pfad.is_dir() and pfad.resolve() == echt


def _wegraeumen(pfad: Path | None) -> None:
    if pfad is not None and os.path.lexists(pfad) and not pfad.is_symlink():
        shutil.rmtree(pfad, ignore_errors=True)


class _AltBeiseite(Exception):
    """Das Umsetzen scheiterte und der alte Ordner kam nicht zurueck: er liegt noch unter ``alt``."""

    def __init__(self, ursache: BaseException, alt: Path) -> None:
        super().__init__(type(ursache).__name__)
        self.ursache = ursache
        self.alt = alt


def _umsetzen(ort: Path, skills: Path, name: str, dateien: dict[str, str]) -> Path:
    """Die vier Dateien in einen Nachbarordner schreiben und an die Stelle ``skills/<name>`` setzen."""
    echt = ort.resolve() / skills.name
    if not _ist_echt(skills, echt):
        raise _Abgelehnt(["Der Ordner skills der Ablage ist eine Verknüpfung oder kein Ordner; nichts geschrieben."])
    ziel = skills / name
    vorhanden = os.path.lexists(ziel)
    if vorhanden and not _ist_echt(ziel, echt / name):
        raise _Abgelehnt([f"Unter skills/{name} liegt eine Verknüpfung oder kein Ordner; nichts geschrieben."])

    neu = Path(tempfile.mkdtemp(prefix=f".{name}.neu-", dir=skills))
    alt: Path | None = None
    umgesetzt = False
    try:
        for datei, text in dateien.items():
            with (neu / datei).open("xb") as strom:
                strom.write(text.encode("utf-8"))
        sperre = _sperre(ort, name)                                   # noch einmal, unmittelbar vor dem Umsetzen
        if sperre:
            raise _Abgelehnt(sperre)
        if vorhanden:
            alt = Path(tempfile.mkdtemp(prefix=f".{name}.alt-", dir=skills))
            alt.rmdir()
            os.replace(ziel, alt)
        try:
            os.replace(neu, ziel)
        except OSError as ausnahme:
            if alt is not None:
                try:
                    os.replace(alt, ziel)                             # der alte Ordner kehrt zurueck
                except OSError:
                    raise _AltBeiseite(ausnahme, alt) from ausnahme
                alt = None
            raise
        umgesetzt = True
    finally:
        if not umgesetzt:
            _wegraeumen(neu)
    _wegraeumen(alt)
    return ziel


def _ablegen(ort: Path, name: str, dateien: dict[str, str]) -> Path:
    """Schreibt ``dateien`` als ``<ort>/skills/<name>/``, ganz oder gar nicht (siehe Moduldoku). ``skills/`` entsteht
    nur fuer dieses Schreiben: Scheitert es, ist ein eben angelegter ``skills/`` wieder weg. ``_Abgelehnt`` mit
    Saetzen, ``_AltBeiseite``, ``OSError`` oder ``ValueError`` beim Schreiben."""
    skills = skills_ordner(ort)
    angelegt = not os.path.lexists(skills)
    try:
        skills.mkdir(exist_ok=True)
        return _umsetzen(ort, skills, name, dateien)
    except BaseException:
        if angelegt:
            with contextlib.suppress(OSError):
                skills.rmdir()                                        # nur, wenn er leer ist
        raise


def _vorbild_lesen(ort: Path, vorbild: str | None) -> tuple[str, dict | None]:
    """Transkript und Messung des Vorbilds aus dem Katalog der Ablage (``katalog.messen.gemessen_lesen``), ohne
    Vorbild ``("", None)``. Fehlt der Eintrag, ist er nicht gemessen, fehlt eine Datei oder ist das Transkript leer:
    ``_Abgelehnt`` mit dem Satz des Katalogs."""
    if vorbild is None:
        return "", None
    try:
        return gemessen_lesen(katalog_ordner(ort) / vorbild)
    except KatalogFehler as fehler:
        raise _Abgelehnt([f"Vorbild aus dem Katalog nicht lesbar: {fehler}"]) from None


def entwurf_annehmen(entwurf: Entwurf, *, name: str, mandant: str, vorbild: str | None, heute: date,
                     wurzel: Path | None = None, letzter_versuch: bool = False) -> Annahme:
    """Prueft den Entwurf und legt ihn als ``<Ablage>/skills/<name>/`` ab (``wurzel``, sonst die Ablage aus der
    Umgebung).

    Ohne Ablage ``Annahme(False, ["keine Ablage"], None)``. Falscher Name (nicht ``NAME`` oder gesperrt), Mandant,
    Vorbild (weder ``None`` noch ``KUERZEL``) oder Datum: Saetze, nichts geschrieben. Transkript und Messung nennt
    kein Aufrufer: Mit ``vorbild`` kommen sie aus ``<Ablage>/katalog/<vorbild>/`` (``transkript.json`` und
    ``messung.json``, die ``katalog.messen`` schreibt); fehlt der Eintrag, sagt ``quelle.json`` nicht ``auswertung``
    ``gemessen``, fehlt eine der Dateien oder ist das Transkript leer: ``Vorbild aus dem Katalog nicht lesbar: <Satz
    des Katalogs>``, nichts geschrieben, auch im letzten Versuch. Ohne ``vorbild`` gibt es weder Transkript noch
    Messung (dann darf kein Wert ``gemessen`` sein). Steht
    ``name`` im Freigabe-Register (gleich ob der Eintrag noch gilt) oder ist das Register nicht lesbar:
    ``Skill <name> ist freigegeben und wird nicht überschrieben; erst die Freigabe zurücknehmen.`` (beim nicht
    lesbaren Register dazu dessen Satz), nichts geschrieben. Hat der Entwurf Fehler (``entwurf_pruefen`` und die
    Pruefung von ``herkunft.json``) und ist es nicht ``letzter_versuch``: nichts geschrieben. Sonst die drei Dateien
    und ``herkunft.json`` (``stand`` ``entwurf``, ``auswertung`` ``gemessen`` mit Vorbild sonst ``keine``, ``datum``
    = ``heute``, bei Fehlern ``grund`` = die Saetze mit ``"; "``, hoechstens ``GRUND_MAX`` Zeichen). Eine Datei, die
    an Groesse oder Kodierung scheiterte, wird leer abgelegt."""
    ort = ablage() if wurzel is None else Path(wurzel)
    try:
        if ort is None or not ort.is_dir():
            return Annahme(False, ["keine Ablage"], None)
    except OSError:
        return Annahme(False, ["keine Ablage"], None)
    fehler = _angaben_pruefen(name, mandant, vorbild, heute)
    if fehler:
        return Annahme(False, fehler, None)
    try:
        transkript, messung = _vorbild_lesen(ort, vorbild)
    except _Abgelehnt as abgelehnt:
        return Annahme(False, abgelehnt.saetze, None)
    sperre = _sperre(ort, name)
    if sperre:
        return Annahme(False, sperre, None)

    geprueft = _pruefen(entwurf, name, transkript, messung)
    herkunft: dict[str, str | None] = {
        "vorbild": vorbild, "datum": f"{heute.year:04d}-{heute.month:02d}-{heute.day:02d}",
        "mandant": _marke(mandant), "auswertung": "keine" if messung is None else "gemessen", "stand": "entwurf",
    }
    stil = geprueft.stil if isinstance(geprueft.stil, dict) else None
    fehler = _ohne_transkript(geprueft.fehler + herkunft_pruefen(herkunft, stil), geprueft.folgen, WOERTLICH_MAX + 1)
    if fehler and not letzter_versuch:
        return Annahme(False, fehler, None)
    if fehler:
        herkunft["grund"] = _grund(fehler)
    dateien = {**geprueft.texte, "herkunft.json": json.dumps(herkunft, ensure_ascii=False, indent=2) + "\n"}
    try:
        ordner = _ablegen(ort, name, dateien)
    except _Abgelehnt as abgelehnt:
        return Annahme(False, abgelehnt.saetze, None)
    except _AltBeiseite as beiseite:
        return Annahme(False, [*fehler, f"Ordner {name}: nicht geschrieben ({type(beiseite.ursache).__name__}); der "
                                        f"bisherige Entwurf liegt jetzt in skills/{beiseite.alt.name}."], None)
    except (OSError, ValueError) as ausnahme:
        return Annahme(False, [*fehler, f"Ordner {name}: nicht geschrieben ({type(ausnahme).__name__})."], None)
    return Annahme(not fehler, fehler, ordner)
