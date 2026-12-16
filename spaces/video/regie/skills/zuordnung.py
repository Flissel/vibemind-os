"""Welcher Skill fuer einen Auftrag gilt, wessen Stilblatt das Aussehen gibt und welche Skills gemeldet werden.

Reihenfolge der Zuordnung, erster Treffer gilt (``Zuordnung.stufe`` ist die Nummer):

1. ``auftrag.skill``; 2. ``auftrag.konzept_skill``; 3. ``auftrag.konzept_art``: nutzbare Skills des Mandanten mit
   dieser Art, sonst dasselbe unter ``allgemein`` (mehr als einer ist ein Fehler); 4. erstes Muster aus
   ``zuordnung.json``, das den Mandanten nennt und auf ``konzept_name`` passt; 5. Standard der Marke fuer das Format;
   6. keiner.

Ein genannter Skill (Stufen 1, 2 und 4), der fehlt, eine Pruefung nicht besteht, einem anderen Mandanten gehoert,
nicht (mehr) freigegeben ist oder ein anderes Format hat, ist ein ``ZuordnungFehler``, nie ein stilles Weiterfallen;
der Satz nennt den Grund (bei einer ungueltig gewordenen Freigabe den Satz aus ``freigabe.freigabe_stand``). Nur der
Standard-Skill der Marke (Stufe 5) gilt dann als "nicht vorgegeben", mit diesem Satz als Grund. Ob ein Skill genutzt
werden darf, entscheidet an genau einer Stelle ``nicht_nutzbar``; jeder Weg (Stufen 1 bis 5, Foliensatz, Meldung je
Mandant) geht dort durch. Was am Skill selbst gilt (Freigabe und Bildpruefung), fasst ``stand_hindernis`` zusammen.
``nicht_nutzbar`` prueft in dieser Reihenfolge: Freigabe, Mandant, Format, Bildpruefung fuer die Marke des Auftrags.

Freigegeben ist ein Skill nur durch einen gueltigen Eintrag im Freigabe-Register der Ablage
(``freigabe.freigabe_stand``); ``herkunft.json`` entscheidet nichts. Die Marke eines Skills ist fuer die
Markengrenze und fuer ``freigegebene_skills`` die Marke der gueltigen Freigabe. Nur fuer einen Skill ohne gueltige
Freigabe unter ``auch_entwurf`` (Probelauf des Betreibers) gilt ersatzweise die Marke aus ``herkunft.json``; auch im
Probelauf laeuft ein Entwurf nur fuer diese Marke (oder fuer alle, wenn er ``allgemein`` ist). Was nur wegen
``auch_entwurf`` gilt, ist gekennzeichnet: ``Zuordnung.probelauf`` fuer den zugeordneten Skill, ``Aussehen.probelauf``
fuer den Skill, dessen Aussehen gilt (dazu der Hinweis ``Probelauf: Skill <name> ist nicht freigegeben.``). Beide
koennen verschieden sein (ein Entwurf als Aussehen zu einem freigegebenen Skill); ob etwas Probe ist, fragt
``ist_probe`` mit beiden. ``auch_entwurf`` ist ein Schluesselwort dieser Schnittstelle und steht in keiner Datei der
Ablage, in keinem Auftrag und in keiner Umgebungsvariable.

Die Bildpruefung (``bildpruefung.bild_freigabe``) gilt immer, auch mit ``auch_entwurf``, und je Marke: Fuer einen
Auftrag ist ein Skill mit Stilblatt nur nutzbar mit einem bestandenen Ergebnis zu genau seinem Inhalt fuer genau die
Marke des Auftrags. Ihr Ergebnis wird in derselben Ablage gelesen, aus der der Skill kommt
(``<Ablage>/bildpruefung/<name>/<mandant>/``), nie im Skill-Ordner.

Mandanten werden ohne Gross- und Kleinschreibung und ohne Leerraum am Rand verglichen, und nur in ASCII. Dieses Modul
schreibt nichts; freigeben kann nur der Betreiber mit dem Befehl aus ``freigabe_befehl``.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from pathlib import Path

from .ablage import ablage, skills_ordner, zuordnung_datei
from .auftrag import Auftrag
from .bildpruefung import bild_freigabe
from .freigabe import NICHT_LESBAR, FreigabeFehler, freigabe_stand, freigaben_lesen
from .grenzen import ALLGEMEIN, FORMATE, GESPERRTE_NAMEN, MANDANT, NAME
# _datei_lesen, _json_lesen und _zeigen sind privat in skill.py; zuordnung.json wird genauso sicher gelesen.
from .skill import Skill, SkillFehler, _datei_lesen, _json_lesen, _zeigen, skill_laden, skills

MELDE_MAX = 100
FUEHRT_ZU_MAX = 200
MUSTER_MAX = 200
_DATEI = zuordnung_datei(Path()).name


class ZuordnungFehler(ValueError):
    """Die Zuordnung ist nicht eindeutig oder ein genannter Skill ist nicht nutzbar; die Meldung ist ein Satz."""


@dataclass(frozen=True)
class Zuordnung:
    """Ergebnis von ``zuordnen``: der Skill (oder ``None``), die Stufe 1 bis 6, der Grund als Satz und ob der Skill
    nur im Probelauf gilt (``probelauf``: ohne gueltige Freigabe, nur wegen ``auch_entwurf``)."""

    skill: Skill | None
    stufe: int
    grund: str
    probelauf: bool = False


@dataclass(frozen=True)
class Aussehen:
    """Ergebnis von ``aussehen_waehlen``: der Skill, dessen Stilblatt und Aussehen gilt (oder ``None``), die Hinweise
    fuer den Bericht und ob dieser Skill nur im Probelauf gilt (``probelauf``: ohne gueltige Freigabe, nur wegen
    ``auch_entwurf``). Absichtlich nicht auspackbar: Wer zwei Werte erwartet, scheitert laut, statt das Kennzeichen
    still zu verlieren."""

    skill: Skill | None
    hinweise: list[str]
    probelauf: bool


def _mandant(wert: object) -> str:
    """Vergleichsform eines Mandanten: ohne Rand, klein. Leer oder nicht ASCII ist ein ``ZuordnungFehler``, denn
    ``casefold`` faltet sonst Doppelgaenger zusammen (Ligatur "ﬁ" zu "fi", Kelvin-Zeichen zu "k")."""
    if not isinstance(wert, str) or not wert.strip():
        raise ZuordnungFehler("Ohne Mandant gilt kein Skill.")
    rein = wert.strip()
    if not rein.isascii():
        raise ZuordnungFehler(f"Mandant {_zeigen(wert)} enthält Zeichen außerhalb von ASCII, dafür gilt kein Skill.")
    return rein.lower()


def _nennen(name: object) -> str:
    """Ein gueltiger Skill-Name wie er ist, alles andere gekuerzt als repr."""
    return name if isinstance(name, str) and NAME.fullmatch(name) else _zeigen(name)


def _wurzel(wurzel: Path | None) -> Path | None:
    """Die Ablage: die uebergebene (sie muss ein Ordner sein, sonst ``ZuordnungFehler``) oder die aus der Umgebung
    (fehlt sie, ``None``)."""
    if wurzel is None:
        return ablage()
    pfad = Path(wurzel)
    if not pfad.is_dir():
        raise ZuordnungFehler("Die übergebene Ablage ist kein Ordner.")
    return pfad


def _mandant_pruefen(auftrag: Auftrag) -> str:
    return _mandant(auftrag.mandant)


# --- nutzbar ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Stand:
    """Was am Skill selbst gilt: ``satz`` (warum nicht nutzbar, ohne Blick auf Mandant, Format und Bildpruefung fuer
    die Marke des Auftrags), ``marke`` (die Marke des Skills: aus der gueltigen Freigabe, im Probelauf aus
    ``herkunft.json``) und ``probelauf`` (gilt nur wegen ``auch_entwurf``)."""

    satz: str | None
    marke: str | None
    probelauf: bool


def _herkunft_marke(skill: Skill) -> str | None:
    """Die Marke aus ``herkunft.json``, nur fuer den Probelauf eines Skills ohne gueltige Freigabe."""
    herkunft = skill.herkunft
    wert = herkunft.get("mandant") if isinstance(herkunft, dict) else None
    return wert if isinstance(wert, str) else None


def _stand(skill: Skill, auch_entwurf: bool, wurzel: Path | None) -> _Stand:
    """Freigabe des Skills nach ``freigabe_stand`` (das Register in ``wurzel``, ohne ``wurzel`` in der Ablage aus der
    Umgebung). Ohne gueltige Freigabe gilt der Skill nur mit ``auch_entwurf``, dann als Probelauf in der Marke aus
    ``herkunft.json`` (der Ordner ist gueltig geladen; die Bildpruefung prueft der Aufrufer)."""
    freigabe, satz = freigabe_stand(skill, wurzel)
    if freigabe is not None:
        return _Stand(None, freigabe.mandant, False)
    if not auch_entwurf:
        return _Stand(satz, None, False)
    return _Stand(None, _herkunft_marke(skill), True)


def _vergleichsform(marke: str | None) -> str | None:
    """Eine Marke in Vergleichsform (ohne Rand, klein) oder ``None``, wenn sie keine ist (leer, nicht ASCII)."""
    if not isinstance(marke, str) or not marke.strip() or not marke.strip().isascii():
        return None
    return marke.strip().lower()


def _fremd(skill: Skill, marke: str | None, gewollt: str) -> str | None:
    """Die Regel fuer den Mandanten: die Marke des Skills (``_Stand.marke``) ist die des Auftrags oder
    ``allgemein``."""
    if _vergleichsform(marke) not in (gewollt, ALLGEMEIN):
        return f"Skill {skill.name} gehört einem anderen Mandanten."
    return None


def _probelauf_hinweis(skill: Skill) -> str:
    return f"Probelauf: Skill {skill.name} ist nicht freigegeben."


def stand_hindernis(skill: Skill, *, auch_entwurf: bool, wurzel: Path | None = None, mandant: str | None = None,
                    marke: dict | None = None) -> str | None:
    """Warum ``skill`` ohne Blick auf Mandant und Format des Skills nicht genutzt werden darf; ``None`` heisst: gueltig
    freigegeben (``freigabe.freigabe_stand`` mit dem Register in ``wurzel``) oder, ohne gueltige Freigabe, mit
    ``auch_entwurf`` (Probelauf), und von der Bildpruefung erlaubt (``bild_freigabe`` mit dem Ergebnis in ``wurzel``,
    ohne ``wurzel`` in der Ablage aus der Umgebung; gilt auch mit ``auch_entwurf``). Ohne gueltige Freigabe und ohne
    ``auch_entwurf`` ist es der Satz aus ``freigabe_stand``. ``mandant`` und ``marke`` (die Werte der Marke, keine
    Pruefsumme) gehen an ``bild_freigabe``: mit ``mandant`` zaehlt nur das Ergebnis dieser Marke, gerendert mit genau
    diesen Werten (fuer eine Marke ausser ``allgemein`` ohne ``marke`` nie); ohne ``mandant`` das irgendeiner Marke.
    Die eine Stelle fuer Bedingungen am Skill selbst."""
    satz = _stand(skill, auch_entwurf, wurzel).satz
    if satz is not None:
        return satz
    return bild_freigabe(skill, wurzel, mandant=mandant, marke=marke)


def nicht_nutzbar(skill: Skill, *, mandant: str, zielformat: str, auch_entwurf: bool,
                  wurzel: Path | None = None, marke: dict | None = None) -> str | None:
    """Warum ``skill`` fuer diesen Mandanten und dieses Format nicht genutzt werden darf, als Satz; ``None`` heisst
    nutzbar. Die einzige Stelle dieser Regel; jeder Weg fuer einen Auftrag geht hier durch. Mandant und Format sind
    Pflicht (leer: ``ZuordnungFehler``). Den fremden Mandanten nennt der Satz nicht. Reihenfolge: Freigabe (wie in
    ``stand_hindernis``), Mandant (die Marke der gueltigen Freigabe, im Probelauf die aus ``herkunft.json``), Format,
    dann die Bildpruefung mit der Marke des Auftrags (in Vergleichsform) und ``marke``; ``wurzel`` ist die Ablage, in
    der Freigabe-Register und Ergebnis der Bildpruefung gelesen werden."""
    if not isinstance(zielformat, str) or not zielformat:
        raise ZuordnungFehler("Ohne Format gilt kein Skill.")
    gewollt = _mandant(mandant)
    stand = _stand(skill, auch_entwurf, wurzel)
    satz = stand.satz or _fremd(skill, stand.marke, gewollt)
    if satz is not None:
        return satz
    if skill.format != zielformat:
        format_text = zielformat if zielformat in FORMATE else _zeigen(zielformat)
        return f"Skill {skill.name} ist für das Format {skill.format}, nicht für {format_text}."
    return bild_freigabe(skill, wurzel, mandant=gewollt, marke=marke)


def _probelauf(skill: Skill | None, wurzel: Path | None, auch_entwurf: bool) -> bool:
    """Gilt ``skill`` nur wegen ``auch_entwurf`` (keine gueltige Freigabe)?"""
    return skill is not None and _stand(skill, auch_entwurf, wurzel).probelauf


def _laden(name: object, wurzel: Path) -> tuple[Skill | None, str]:
    """Den Skill ``name`` aus der Ablage laden; sonst ``None`` und der Satz, warum nicht."""
    if not isinstance(name, str) or not NAME.fullmatch(name):
        return None, f"Skill-Name {_zeigen(name)} ist ungültig."
    if name in GESPERRTE_NAMEN:
        return None, f"{name} ist ein Wert des Hauses, kein Skill."
    ordner = skills_ordner(wurzel) / name
    if not ordner.is_dir():
        return None, f"Skill {name} fehlt in der Ablage."
    try:
        return skill_laden(ordner), ""
    except SkillFehler as fehler:
        return None, f"Skill {name} besteht die Prüfung nicht: {fehler.fehler[0] if fehler.fehler else fehler}"


def _nach_name(name: object, wurzel: Path, *, mandant: str, zielformat: str, auch_entwurf: bool,
               marke: dict | None) -> tuple[Skill | None, str]:
    """Den genannten Skill, wenn er nutzbar ist; sonst ``None`` und der Satz."""
    skill, satz = _laden(name, wurzel)
    if skill is None:
        return None, satz
    satz = nicht_nutzbar(skill, mandant=mandant, zielformat=zielformat, auch_entwurf=auch_entwurf, wurzel=wurzel,
                         marke=marke)
    return (None, satz) if satz else (skill, "")


def _genannt(name: object, wer: str, wurzel: Path, *, mandant: str, zielformat: str, auch_entwurf: bool,
             marke: dict | None) -> Skill:
    """Ein genannter Skill muss nutzbar sein; sonst ``ZuordnungFehler``."""
    skill, satz = _nach_name(name, wurzel, mandant=mandant, zielformat=zielformat, auch_entwurf=auch_entwurf,
                             marke=marke)
    if skill is None:
        raise ZuordnungFehler(f"{wer} nennt Skill {_nennen(name)}, er ist nicht nutzbar: {satz}")
    return skill


# --- zuordnung.json --------------------------------------------------------------------------


def _falsch(satz: str) -> ZuordnungFehler:
    return ZuordnungFehler(f"{_DATEI}: {satz}")


def _mandant_eintrag(wert: object, wo: str) -> str:
    if not (isinstance(wert, str) and wert.strip().isascii() and MANDANT.fullmatch(wert.strip().lower())):
        raise _falsch(f"{wo}: Mandant {_zeigen(wert)} erfüllt das Muster {MANDANT.pattern} nicht (nur ASCII).")
    return _mandant(wert)


def _muster_eintrag(nummer: int, eintrag: object) -> dict:
    wo = f"muster[{nummer}]"
    if not isinstance(eintrag, dict):
        raise _falsch(f"{wo} ist kein Objekt.")
    fremd = sorted(str(k) for k in set(eintrag) - {"muster", "skill", "mandanten"})
    if fremd:
        raise _falsch(f"{wo}: unbekannter Schlüssel {_zeigen(fremd[0])}.")
    muster = eintrag.get("muster")
    if not isinstance(muster, str) or not 1 <= len(muster) <= MUSTER_MAX:
        raise _falsch(f"{wo}: muster muss ein Text mit 1 bis {MUSTER_MAX} Zeichen sein.")
    if not isinstance(eintrag.get("skill"), str):
        raise _falsch(f"{wo}: skill muss ein Skill-Name sein.")
    mandanten = eintrag.get("mandanten", [])
    if not isinstance(mandanten, list):
        raise _falsch(f"{wo}: mandanten muss eine Liste sein.")
    return {"muster": muster, "skill": eintrag["skill"],
            "mandanten": [_mandant_eintrag(m, wo) for m in mandanten]}


def _form(daten: object) -> dict:
    if not isinstance(daten, dict):
        raise _falsch("ist kein Objekt.")
    fremd = sorted(set(daten) - {"version", "muster", "standard"})
    if fremd:
        raise _falsch(f"unbekannter Schlüssel {_zeigen(fremd[0])}.")
    version = daten.get("version")
    if type(version) is not int or version != 1:
        raise _falsch("version muss 1 sein.")
    muster_liste = daten.get("muster", [])
    if not isinstance(muster_liste, list):
        raise _falsch("muster muss eine Liste sein.")
    muster = [_muster_eintrag(nummer, eintrag) for nummer, eintrag in enumerate(muster_liste)]
    standard_roh = daten.get("standard", {})
    if not isinstance(standard_roh, dict):
        raise _falsch("standard muss ein Objekt sein.")
    standard: dict[str, dict[str, str]] = {}
    for schluessel in sorted(standard_roh):
        mandant = _mandant_eintrag(schluessel, "standard")
        if mandant in standard:
            raise _falsch(f"standard nennt den Mandanten {mandant} mehrfach.")
        je_format = standard_roh[schluessel]
        if not isinstance(je_format, dict):
            raise _falsch(f"standard.{mandant} muss ein Objekt sein.")
        for format_name in sorted(je_format):
            if format_name not in FORMATE:
                raise _falsch(f"standard.{mandant}: unbekanntes Format {_zeigen(format_name)}.")
            if not isinstance(je_format[format_name], str):
                raise _falsch(f"standard.{mandant}.{format_name} muss ein Skill-Name sein.")
        standard[mandant] = dict(je_format)
    return {"version": 1, "muster": muster, "standard": standard}


def zuordnung_lesen(wurzel: Path) -> dict:
    """``zuordnung.json`` der Ablage, geprueft und mit Mandanten in der verglichenen Form (klein, ohne Rand).

    Fehlt die Datei, ist die Zuordnung leer (``{"version": 1, "muster": [], "standard": {}}``). Nicht lesbar oder
    falsche Form: ``ZuordnungFehler``. Gelesen wird wie in ``skill``: nur die echte Datei in genau dieser
    Schreibweise, hoechstens ``DATEI_MAX_BYTES``, ``utf-8-sig``, JSON ohne ``NaN``.
    """
    wurzel = Path(wurzel)
    try:
        vorhanden = {eintrag.name for eintrag in wurzel.iterdir()} & {_DATEI}
        echt = wurzel.resolve()
    except OSError as ausnahme:
        raise _falsch(f"die Ablage ist nicht lesbar ({type(ausnahme).__name__}).") from ausnahme
    if not vorhanden:
        return {"version": 1, "muster": [], "standard": {}}
    fehler, text = _datei_lesen(wurzel, echt, _DATEI, vorhanden)
    if text is None:
        raise ZuordnungFehler(fehler[0])
    fehler, daten = _json_lesen(text, _DATEI)
    if fehler:
        raise ZuordnungFehler(fehler[0])
    return _form(daten)


# --- zuordnen --------------------------------------------------------------------------------


def zuordnen(auftrag: Auftrag, *, wurzel: Path | None = None, auch_entwurf: bool = False,
             marke: dict | None = None) -> Zuordnung:
    """Den Skill fuer ``auftrag`` nach den sechs Stufen. Ohne ``wurzel`` gilt die Ablage aus der Umgebung; gibt es
    keine, ``Zuordnung(None, 6, "keine Ablage")``, auch wenn ein Skill genannt ist. Eine uebergebene ``wurzel``, die
    kein Ordner ist, ist ein ``ZuordnungFehler``. Nutzbar ist ein Skill nur mit bestandener Bildpruefung fuer die
    Marke des Auftrags (``auftrag.mandant``), gerendert mit genau den Werten ``marke`` (das dict der Marke, mit dem
    gerendert wird; ``None`` nur fuer ``allgemein``). Ein Auftrag einer Marke ohne ``marke`` findet nie ein passendes
    Ergebnis: jeder Skill mit Stilblatt ist dann nicht nutzbar. Je Skill zaehlt seine eigene Pruefsumme der Marke
    (``bildpruefung.marke_summe(marke, skill)``), denn fehlende Werte fuellt jeder Skill mit seinen Ersatzwerten.
    Gilt der Skill nur wegen ``auch_entwurf`` (keine gueltige Freigabe), ist ``probelauf`` ``True``."""
    wurzel = _wurzel(wurzel)
    if wurzel is None:
        return Zuordnung(None, 6, "keine Ablage")
    mandant = _mandant_pruefen(auftrag)
    pruef = {"mandant": mandant, "zielformat": auftrag.format, "auch_entwurf": auch_entwurf,
             "marke": marke}

    def ergebnis(skill: Skill, stufe: int, grund: str) -> Zuordnung:
        return Zuordnung(skill, stufe, grund, probelauf=_probelauf(skill, wurzel, auch_entwurf))

    for stufe, wer, name in ((1, "Der Auftrag", auftrag.skill), (2, "Das Konzept", auftrag.konzept_skill)):
        if name not in (None, ""):
            return ergebnis(_genannt(name, wer, wurzel, **pruef), stufe, f"{wer} nennt Skill {name}.")

    art = auftrag.konzept_art
    if art not in (None, ""):
        alle = [(s, _vergleichsform(_stand(s, auch_entwurf, wurzel).marke)) for s in skills(wurzel)
                if s.art == art and nicht_nutzbar(s, **pruef, wurzel=wurzel) is None]
        for gruppe, passend in (("des Mandanten", [s for s, m in alle if m == mandant]),
                                (ALLGEMEIN, [s for s, m in alle if m == ALLGEMEIN])):
            namen = sorted(s.name for s in passend)
            if len(namen) > 1:
                raise ZuordnungFehler(f"Zur Art {_zeigen(art)} passen mehrere Skills {gruppe}: {', '.join(namen)}.")
            if namen:
                return ergebnis(passend[0], 3, f"Das Konzept hat die Art {art}, dazu passt Skill {namen[0]}.")

    daten = zuordnung_lesen(wurzel)
    konzept_name = (auftrag.konzept_name or "").casefold()
    for eintrag in daten["muster"]:
        if mandant in eintrag["mandanten"] and fnmatch.fnmatchcase(konzept_name, eintrag["muster"].casefold()):
            wer = f"Das Muster {_zeigen(eintrag['muster'])}"
            return ergebnis(_genannt(eintrag["skill"], wer, wurzel, **pruef), 4,
                            f"{wer} passt auf den Konzeptnamen, es nennt Skill {eintrag['skill']}.")

    name = daten["standard"].get(mandant, {}).get(auftrag.format)
    if name is not None:
        skill, satz = _nach_name(name, wurzel, **pruef)
        if skill is None:
            return Zuordnung(None, 6, f"Standard-Skill {_nennen(name)} nicht nutzbar: {satz}")
        return ergebnis(skill, 5, f"Standard der Marke für {auftrag.format}: Skill {name}.")
    return Zuordnung(None, 6, "kein Skill")


# --- Aussehen --------------------------------------------------------------------------------


def aussehen_waehlen(auftrag: Auftrag, zuordnung: Zuordnung, *, foliensatz_marke: str | None = None,
                     wurzel: Path | None = None, auch_entwurf: bool = False, marke: dict | None = None) -> Aussehen:
    """Der Skill, dessen Stilblatt und Aussehen gilt, Hinweise fuer den Bericht und das Kennzeichen des Probelaufs.

    Reihenfolge: ``auftrag.foliensatz``, ``foliensatz_marke``, ``zuordnung.skill``, sonst ``None`` (heutiges
    Aussehen). Ein Wert des Hauses (``GESPERRTE_NAMEN``) heisst "kein Stilblatt vorgegeben" und wird ohne Hinweis
    uebersprungen; ein nicht nutzbarer Name wird mit Hinweis uebersprungen. Der Bauplan kommt immer vom zugeordneten
    Skill; hier wird nur das Aussehen gewaehlt. Die Bildpruefung gilt fuer die Marke des Auftrags und genau
    die Werte ``marke`` (wie in ``zuordnen``). Gilt der Skill, dessen Aussehen gilt, nur wegen ``auch_entwurf``, ist
    ``Aussehen.probelauf`` ``True`` und zuletzt kommt der Hinweis ``Probelauf: Skill <name> ist nicht freigegeben.``
    dazu. Das kann auch bei einer Zuordnung ohne Probelauf geschehen (``auftrag.foliensatz`` oder ``foliensatz_marke``
    nennt einen Entwurf); darum entscheidet ``ist_probe`` mit beiden.
    """
    namen = [n for n in (auftrag.foliensatz, foliensatz_marke) if n not in (None, "") and n not in GESPERRTE_NAMEN]
    wurzel = _wurzel(wurzel)
    if wurzel is None and zuordnung.skill is None:
        return Aussehen(None, [f"Foliensatz {_nennen(n)} nicht vorgegeben: keine Ablage." for n in namen], False)
    pruef = {"mandant": _mandant_pruefen(auftrag), "zielformat": auftrag.format, "auch_entwurf": auch_entwurf,
             "marke": marke}
    hinweise: list[str] = []

    def hinweis(satz: str) -> None:
        if satz not in hinweise:      # gleiche Hinweise nur einmal, Reihenfolge bleibt
            hinweise.append(satz)

    def gewaehlt(skill: Skill) -> Aussehen:
        probelauf = _probelauf(skill, wurzel, auch_entwurf)
        if probelauf:
            hinweis(_probelauf_hinweis(skill))
        return Aussehen(skill, hinweise, probelauf)

    for name in namen:
        skill, satz = (None, "keine Ablage.") if wurzel is None else _nach_name(name, wurzel, **pruef)
        if skill is not None:
            return gewaehlt(skill)
        hinweis(f"Foliensatz {_nennen(name)} nicht vorgegeben: {satz}")
    if zuordnung.skill is not None:
        satz = nicht_nutzbar(zuordnung.skill, **pruef, wurzel=wurzel)
        if satz is None:
            return gewaehlt(zuordnung.skill)
        hinweis(f"Zugeordneter Skill {zuordnung.skill.name} gibt das Aussehen nicht vor: {satz}")
    return Aussehen(None, hinweise, False)


def ist_probe(zuordnung: Zuordnung, aussehen: Aussehen) -> bool:
    """Ist das Ergebnis eines Auftrags Probe? ``True``, wenn der zugeordnete Skill (``Zuordnung.probelauf``) oder der
    Skill, dessen Aussehen gilt (``Aussehen.probelauf``), nur wegen ``auch_entwurf`` gilt. Das ist die eine Frage, die
    die naechste Stufe stellt, bevor irgendetwas in die Annahme zur Veröffentlichung geht: Probe geht nie dorthin.
    Ein Hinweistext ist dafuer nie das Kennzeichen."""
    return bool(zuordnung.probelauf or aussehen.probelauf)


# --- Meldung ---------------------------------------------------------------------------------


def freigegebene_skills(wurzel: Path | None = None, *, mandant: str | None = None) -> list[dict]:
    """Die freigegebenen Skills fuer die Markenseite: je Skill genau ``name``, ``format``, ``fuehrt_zu`` (der Satz
    aus ``stil["fuehrt_zu"]["satz"]``) und ``mandant``, nach Name sortiert, nie Inhalte. ``mandant`` ist ``allgemein``
    oder die Kennung der Marke in Kleinschreibung und kommt nur aus der gueltigen Freigabe im Register (der Betreiber
    schreibt sie mit seinem Befehl), nie aus ``herkunft.json``, ``SKILL.md``, ``stil.json`` oder ``stilblatt.css``.
    Skill-Namen sind ueber alle Marken eindeutig, denn jeder Name ist genau ein Ordner der Ablage. Mit ``mandant`` nur
    die Skills dieses Mandanten und ``allgemein`` (Regel von ``nicht_nutzbar``), ohne alle. Gemeldet wird nur, was
    ``freigabe_stand`` gueltig nennt: freigegeben fuer genau diese Fassung und mit bestandener Bildpruefung fuer
    mindestens eine Marke. Die Meldung sagt, welche Skills freigegeben sind, nicht fuer welche Marke sie geprueft
    sind; das entscheidet ``nicht_nutzbar`` je Auftrag. Ohne Ablage ``[]``. Die Liste ist immer ganz (sie ersetzt beim
    Empfaenger die ganze Liste): mehr als ``MELDE_MAX`` Eintraege oder ein nicht lesbares Register sind ein
    ``ZuordnungFehler`` (``Die Freigaben sind nicht lesbar: …``), nie eine kuerzere oder leere Liste."""
    gewollt = None if mandant is None else _mandant(mandant)   # leer, nicht ASCII: ZuordnungFehler, auch ohne Ablage
    wurzel = _wurzel(wurzel)
    if wurzel is None:
        return []
    try:
        freigaben_lesen(wurzel)
    except FreigabeFehler as fehler:
        raise ZuordnungFehler(fehler.fehler[0]) from fehler

    liste: list[dict] = []
    for s in skills(wurzel):
        freigabe, satz = freigabe_stand(s, wurzel)
        if freigabe is None:
            if satz is not None and satz.startswith(NICHT_LESBAR):    # erst jetzt unlesbar: keine kuerzere Liste
                raise ZuordnungFehler(satz)
            continue
        if gewollt is not None and _fremd(s, freigabe.mandant, gewollt) is not None:
            continue
        liste.append({"name": s.name, "format": s.format,
                      "fuehrt_zu": str(s.stil["fuehrt_zu"]["satz"])[:FUEHRT_ZU_MAX], "mandant": freigabe.mandant})
    if len(liste) > MELDE_MAX:
        raise ZuordnungFehler(f"Es gibt {len(liste)} freigegebene Skills, gemeldet werden höchstens {MELDE_MAX}.")
    return sorted(liste, key=lambda eintrag: eintrag["name"])
