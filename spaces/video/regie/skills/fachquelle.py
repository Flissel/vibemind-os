"""Eine Fachquelle lesen: ``<Wissensordner>/<Firma>/Fachquellen/<datei>.md|.txt``.

Dieses Modul liest nur und entscheidet nichts: Ob eine Datei als geprueft gilt, sagt allein das Quellenregister
(``quellenregister.eintrag_fuer``). In den Markenordner schreiben auch Agenten; Name, Kopf und Text sind darum fremde
Eingabe. Ein Feld wie ``geprueft_von`` im Kopf ist ein Fehler, keine Pruefung.

Form der Datei: strenges UTF-8, zuerst der Kopf zwischen zwei Zeilen ``---`` mit genau den Feldern ``FELDER``, je
Zeile ``feld: wert``, danach der Text. Zu lange Dateien werden abgelehnt, nie gekuerzt. Gelesen wird einmal: Die
Pruefsumme gilt genau den rohen Bytes, aus denen Kopf und Text stammen.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path

from spaces.marketing.claw import markenwissen
from spaces.marketing.claw.werkbank_grenzen import BELEG_QUELLE_MAX

from .freigabe import _datum_gueltig, _zeigen, anzeige

ORDNER = "Fachquellen"
ZEICHEN_MAX = 20_000                            # je Datei samt Kopf
NAME_MAX = BELEG_QUELLE_MAX                     # der Name steht als Quelle im Beleg
FELDER = ("titel", "herausgeber", "jahr", "kennung", "adresse", "abgerufen_am", "umfang")
UMFANG = ("volltext", "auszug", "abstract")
LANGE_FELDER = ("titel", "herausgeber", "adresse")      # lange Leitlinientitel, mehrere Fachgesellschaften
LANG_MAX, WERT_MAX = 500, 200                   # Zeichen dieser Felder und jedes anderen Werts im Kopf
TEXT_MIN = 15                                   # Zeichen ohne Kopf; darunter gilt die Datei als leer
DATEI_MAX_BYTES = 1024 * 1024                   # nur Schutz beim Lesen; die Grenze ist ZEICHEN_MAX
_ENDUNGEN = (".md", ".txt")
_VORSATZ = f"{ORDNER}/"
_ZAUN = "---"
_JAHR = re.compile(r"[0-9]{4}")
# Leere Zeichen, die fuer Unicode Buchstaben, Symbole oder Akzente sind; ``anzeige`` laesst sie darum stehen
_LEER = re.compile("[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f\uffa0"
                   "\U000e0100-\U000e01ef]")


class FachquelleFehler(ValueError):
    """Eine Datei taugt nicht als Fachquelle; die Nachricht ist ein Satz und nennt immer ihren Namen."""


def sichtbar(text: str) -> str:
    """``anzeige``, und auch die Zeichen aus ``_LEER`` werden ``U+XXXX``. Danach ist nur noch Leerraum unsichtbar."""
    return _LEER.sub(lambda z: f"U+{ord(z[0]):04X}", anzeige(text))


@dataclass(frozen=True)
class Fachquelle:
    """Eine gelesene Datei: ``name`` ab dem Markenordner, ``kopf`` mit genau den ``FELDER``, ``text`` ohne Kopf
    (Zeilenenden ``\\n``), ``zeichen`` der Datei samt Kopf, ``pruefsumme`` (sha256) der rohen Bytes."""

    name: str
    kopf: dict[str, str]
    text: str
    zeichen: int
    pruefsumme: str


def _zahl(zahl: int) -> str:
    return f"{zahl:,}".replace(",", ".")


def name_gueltig(name: object) -> bool:
    """Hat ``name`` die Form ``Fachquellen/<datei>.md|.txt``? Ohne weiteren Schraegstrich, Rueckstrich, ``..`` und
    Steuer- oder Formatzeichen, hoechstens ``NAME_MAX`` Zeichen. Sagt nichts darueber, ob es die Datei gibt."""
    if not isinstance(name, str) or len(name) > NAME_MAX or not name.startswith(_VORSATZ):
        return False
    datei = name[len(_VORSATZ):]
    return (datei.endswith(_ENDUNGEN) and datei not in _ENDUNGEN and not any(z in datei for z in ("/", "\\", ".."))
            and anzeige(datei) == datei)


def _roh(mandant: str, name: str) -> bytes:
    """Die Bytes der Datei, einmal gelesen. Ordner und Datei muessen in genau dieser Schreibweise im Verzeichnis
    stehen (damit faellt unter Windows auch ``datei.md:strom.md`` weg) und duerfen keine Verknuepfung sein."""
    firma = markenwissen.ordner_finden(markenwissen.wurzel(), mandant, mandant)
    if firma is None:
        raise FachquelleFehler(f"{name}: Für {_zeigen(mandant)} gibt es keinen Markenordner.")
    echt = os.path.realpath(firma)
    ordner = os.path.join(firma, ORDNER)
    pfad = os.path.join(ordner, name[len(_VORSATZ):])
    try:
        for ort, eltern in ((ordner, firma), (pfad, ordner)):
            if os.path.basename(ort) not in os.listdir(eltern):
                raise FachquelleFehler(f"{name} fehlt im Ordner der Marke.")
            if not markenwissen._echt(ort, eltern, echt):
                raise FachquelleFehler(f"{name} liegt hinter einer Verknüpfung, gelesen wird nur eine echte Datei.")
        if not os.path.isfile(pfad):
            raise FachquelleFehler(f"{name} ist keine Datei.")
        with Path(pfad).open("rb") as strom:
            roh = strom.read(DATEI_MAX_BYTES + 1)
    except OSError as ausnahme:
        raise FachquelleFehler(f"{name} ist nicht lesbar ({type(ausnahme).__name__}).") from ausnahme
    if len(roh) > DATEI_MAX_BYTES:
        raise FachquelleFehler(f"{name} ist größer als {_zahl(DATEI_MAX_BYTES)} Bytes, erlaubt sind höchstens "
                               f"{_zahl(ZEICHEN_MAX)} Zeichen.")
    return roh


def _teilen(name: str, inhalt: str) -> tuple[dict[str, str], str]:
    """Kopf und Text; ``FachquelleFehler``, wenn der Kopf nicht genau die Form hat."""
    zeilen = inhalt.split("\n")                 # nicht splitlines: U+2028 im Wert bricht keine Zeile
    if zeilen[0] != _ZAUN or _ZAUN not in zeilen[1:]:
        raise FachquelleFehler(f"{name} braucht oben einen Kopf zwischen zwei Zeilen {_ZAUN}.")
    ende = zeilen.index(_ZAUN, 1)
    werte: dict[str, str] = {}
    for zeile in zeilen[1:ende]:
        feld, trenner, wert = zeile.partition(":")
        if not trenner:
            raise FachquelleFehler(f"{name}: Die Kopfzeile {_zeigen(zeile)} hat nicht die Form feld: wert.")
        if feld not in FELDER:
            raise FachquelleFehler(f"{name}: Das Kopffeld {_zeigen(feld)} ist nicht erlaubt.")
        if feld in werte:
            raise FachquelleFehler(f"{name}: Das Kopffeld {feld} steht doppelt.")
        werte[feld] = wert.strip()
    fehlt = [feld for feld in FELDER if feld not in werte]
    if fehlt:
        raise FachquelleFehler(f"{name}: Im Kopf fehlt {', '.join(fehlt)}.")
    return {feld: werte[feld] for feld in FELDER}, "\n".join(zeilen[ende + 1:])


def _kopf_pruefen(name: str, kopf: dict[str, str]) -> None:
    for feld, wert in kopf.items():         # den Kopf sieht der Betreiber vor dem Eintrag nur in der Vorschau
        hoechstens = LANG_MAX if feld in LANGE_FELDER else WERT_MAX
        if len(wert) > hoechstens:
            raise FachquelleFehler(f"{name}: {feld} hat {_zahl(len(wert))} Zeichen, erlaubt sind höchstens "
                                   f"{hoechstens}.")
    for feld in ("titel", "herausgeber"):
        if not kopf[feld]:
            raise FachquelleFehler(f"{name}: Im Kopf ist {feld} leer.")
    if not _JAHR.fullmatch(kopf["jahr"]):
        raise FachquelleFehler(f"{name}: jahr muss vierstellig sein, nicht {_zeigen(kopf['jahr'])}.")
    if not (kopf["kennung"] or kopf["adresse"]):
        raise FachquelleFehler(f"{name}: Von kennung und adresse muss mindestens eins gefüllt sein.")
    if not _datum_gueltig(kopf["abgerufen_am"]):
        raise FachquelleFehler(f"{name}: abgerufen_am muss ein Datum JJJJ-MM-TT sein, nicht "
                               f"{_zeigen(kopf['abgerufen_am'])}.")
    if kopf["umfang"] not in UMFANG:
        raise FachquelleFehler(f"{name}: umfang muss {', '.join(UMFANG[:-1])} oder {UMFANG[-1]} sein, nicht "
                               f"{_zeigen(kopf['umfang'])}.")


def lesen(mandant: str, name: str) -> Fachquelle:
    """Die Datei ``name`` der Marke ``mandant`` frisch von der Platte, vollstaendig; sonst ``FachquelleFehler``. Der
    Markenordner kommt aus ``markenwissen`` (``ROWBOAT_WISSEN_ORDNER``)."""
    if not name_gueltig(name):
        raise FachquelleFehler(f"{_zeigen(name)} ist kein gültiger Name, erwartet wird {_VORSATZ}<datei>.md oder .txt.")
    roh = _roh(mandant, name)
    try:
        inhalt = roh.decode("utf-8-sig")
    except UnicodeDecodeError as ausnahme:
        raise FachquelleFehler(f"{name} ist kein gültiges UTF-8.") from ausnahme
    zeichen = len(inhalt)
    if zeichen > ZEICHEN_MAX:
        raise FachquelleFehler(f"{name} hat {_zahl(zeichen)} Zeichen, erlaubt sind höchstens {_zahl(ZEICHEN_MAX)}.")
    kopf, text = _teilen(name, inhalt.replace("\r\n", "\n").replace("\r", "\n"))
    _kopf_pruefen(name, kopf)
    if len(text.strip()) < TEXT_MIN:
        raise FachquelleFehler(f"{name} ist leer: Unter dem Kopf stehen weniger als {TEXT_MIN} Zeichen.")
    return Fachquelle(name=name, kopf=kopf, text=text, zeichen=zeichen, pruefsumme=hashlib.sha256(roh).hexdigest())
