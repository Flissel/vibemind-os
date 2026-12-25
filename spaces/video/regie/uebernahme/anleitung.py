"""Bauanleitung aus der Antwort des Modells pruefen und schreiben (Schritt 6a), ohne Modell.

Die Antwort ist fremder Text. Sie besteht nur, wenn sie genau die sechs Abschnitte ``ABSCHNITTE`` in dieser
Reihenfolge hat, zusammen hoechstens ``TEXT_MAX`` Zeichen, und nirgends mehr als ``annahme.WOERTLICH_MAX`` Woerter in
Folge so wie im Transkript (dieselbe Regel wie in ``annahme.py``, dort aufgerufen).

Erlaubt ist nur, was eine Bauanleitung braucht, als enger Zeichenvorrat statt Einzelverbote (Nachpruefung G):
Buchstaben, Ziffern, Leerzeichen und die Satzzeichen ``ZEICHEN``; am Zeilenanfang genau ``- `` oder ``<Zahl>. `` als
Listenzeichen, danach genau ein Leerzeichen und ein Buchstabe oder eine Ziffer; ``## `` nur fuer die sechs festen
Ueberschriften; keine Zeile beginnt mit mehr als einem Leerzeichen. Alles andere, darunter ``[ ] | ^ ~ * _ \\ = # < >
{ }`` und Backticks, fuehrt zur Ablehnung, ebenso eine Linie (nur Striche, oder ``-``, ``*``, ``_`` mit Leerzeichen).
Adressen: ``//``, jedes Schema ``wort:`` ohne Leerzeichen dahinter, die bekannten Schemata auch mit Leerzeichen,
IP-Adressen und jede Folge ``zeichen.buchstabe...`` ohne Leerzeichen, deren rechter Teil mit einem Buchstaben beginnt,
ausser den gewoehnlichen Abkuerzungen ``ABKUERZUNGEN`` (Zahlen wie ``2.5`` haben rechts keinen Buchstaben).
Geprueft wird nach NFKC, ohne Formatzeichen und mit den Punkt-Doppelgaengern ``PUNKTE`` als ``.``, damit volle Breite,
Nullbreite und fremde Punkte nichts verstecken; geschrieben wird genau dieser gepruefte Text.

Titel ``# Vorbild <nr> (<kurzname>)`` und ``## Herkunft`` setzt das Programm. Eine vorhandene Datei gleichen Namens
wird nie ueberschrieben. Kein Pruefsatz wiederholt fremden Text.
"""
from __future__ import annotations

import math
import os
import re
import unicodedata
from datetime import date
from pathlib import Path

from spaces.video.regie.skills.annahme import WOERTLICH_MAX, woertliche_stellen

from .grenzen import HERKUNFT_SATZ, KURZNAME

ABSCHNITTE = ("Wofür", "Aufbau", "Bildfolge", "Bewegtbild", "Ton", "Nicht")
TEXT_MAX = 6000
NAME = re.compile(r"Vorbild-[a-z][a-z0-9]{1,30}-[1-9][0-9]{0,8}\.md")

_UEBERSCHRIFT = re.compile(r" {0,3}#{1,6}(?:[ \t].*)?")
_ADRESSE = re.compile(
    r"//"                                                    # auch ohne Schema
    r"|(?<![\w.+-])[^\W\d_][\w+.-]*:(?=\S)"                   # schema:etwas, ohne Leerzeichen
    r"|\b(?:javascript|vbscript|mailto|data|file|https?|ftps?|tel|sms)\s*:"
    r"|\b\d{1,3}(?:\.\d{1,3}){3}\b")                          # IP-Adresse
_PUNKTFOLGE = re.compile(r"[^\s.]\.[^\W\d_]")                 # zeichen.buchstabe, ohne Leerzeichen
_HTML = re.compile(r"[<>]|&[a-z]+;|&#[0-9]+;")
_EINBETTUNG = re.compile(r"!\[|\]\s*[\[(:]|^\s*\[", re.MULTILINE)
_LINIE = re.compile(r"\s*(?:[-=]+|[-*_=](?:\s*[-*_=])+)\s*")   # nur Striche, oder -, *, _ mit Leerzeichen
_LISTENARTIG = re.compile(r" ?(?:[-+*]|\d+[.)])(?=\s|$)")      # was Markdown als Listenzeichen liest
_LISTE = re.compile(r" ?(?:-|\d{1,9}\.) [^\W_]")                # das einzige erlaubte: "- " oder "<Zahl>. "

ZEICHEN = frozenset(" .,;:!?()„“\"'–-/%+&")
PUNKTE = "\u3002\uff61\ufe52\u2024\uff0e"
ABKUERZUNGEN = frozenset({"z.b.", "d.h.", "u.a.", "o.ä.", "u.ä.", "v.a.", "z.t.", "i.d.r.", "u.u.", "s.o.", "s.u.",
                          "o.g.", "u.v.m.", "z.zt.", "i.a."})
_RAND = "()„“\"',;:!?"

SATZ_FORM = ("Die Antwort muss genau die Abschnitte " + ", ".join(f"## {a}" for a in ABSCHNITTE)
             + " in dieser Reihenfolge haben, ohne weitere Überschriften.")
SATZ_DAVOR = "Vor dem ersten Abschnitt darf nichts stehen."
SATZ_LEER = "Der Abschnitt ## {} ist leer."
SATZ_LANG = f"Die Antwort ist länger als {TEXT_MAX} Zeichen."
SATZ_STEUER = "Die Antwort enthält Steuerzeichen."
SATZ_ADRESSE = "Die Antwort enthält eine Adresse."
SATZ_HTML = "Die Antwort enthält HTML oder spitze Klammern."
SATZ_EINBETTUNG = "Die Antwort enthält eine Einbettung oder einen Verweis in Markdown."
SATZ_SETEXT = "Die Antwort enthält eine Linie oder Überschrift in Markdown (eine Zeile nur aus Strichen)."
SATZ_EINRUECKUNG = "Die Antwort enthält einen eingerückten Block; erlaubt sind nur Absätze und einfache Listen."
SATZ_LISTE = "Die Antwort enthält ein Listenzeichen, das nicht genau „- “ oder „<Zahl>. “ vor einem Wort ist."
SATZ_ZEICHEN = "Die Antwort enthält ein Zeichen, das in einer Bauanleitung nicht vorkommen darf."
SATZ_AT = "Die Antwort enthält ein @."
SATZ_KLAMMERN = "Die Antwort enthält Verweise in doppelten eckigen Klammern."
SATZ_CODE = "Die Antwort enthält Code (Backticks oder einen Codeblock)."
SATZ_TABELLE = "Die Antwort enthält eine Tabelle."
SATZ_KEINE = "Die Antwort ist leer oder kein Text."
SATZ_LIEGT_SCHON = "Eine Bauanleitung gleichen Namens liegt schon da; nichts wird überschrieben."


class AnleitungLiegtSchon(FileExistsError):
    """Die Datei gibt es schon; sie bleibt, wie sie ist."""


def _normal(text: str) -> str:
    """NFKC, ohne Formatzeichen (Kategorie Cf), Zeilenenden als ``\\n``, aussen ohne Leerraum."""
    text = unicodedata.normalize("NFKC", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = text.translate({ord(p): "." for p in PUNKTE})
    return "".join(z for z in text if unicodedata.category(z) != "Cf").strip()


def _abschnitte(text: str) -> tuple[list[str], str, dict[str, str]]:
    """Ueberschriften, Text davor und Inhalt je erwartetem Abschnitt."""
    ueberschriften: list[str] = []
    davor: list[str] = []
    inhalt: dict[str, list[str]] = {}
    aktuell: str | None = None
    for zeile in text.split("\n"):
        if _UEBERSCHRIFT.fullmatch(zeile):
            kopf = zeile.strip()
            ueberschriften.append(kopf)
            aktuell = kopf[3:] if kopf.startswith("## ") and kopf[3:] in ABSCHNITTE else None
            if aktuell is not None:
                inhalt.setdefault(aktuell, [])
            continue
        if not ueberschriften:
            davor.append(zeile)
        elif aktuell is not None:
            inhalt[aktuell].append(zeile)
    return ueberschriften, "\n".join(davor).strip(), {k: "\n".join(v).strip() for k, v in inhalt.items()}


def _form_fehler(text: str) -> list[str]:
    ueberschriften, davor, inhalt = _abschnitte(text)
    fehler: list[str] = []
    if davor:
        fehler.append(SATZ_DAVOR)
    if ueberschriften != [f"## {a}" for a in ABSCHNITTE]:
        fehler.append(SATZ_FORM)
    fehler += [SATZ_LEER.format(a) for a in ABSCHNITTE if a in inhalt and not inhalt[a]]
    return fehler


_KOEPFE = frozenset(f"## {a}" for a in ABSCHNITTE)


def _punktfolge(klein: str) -> bool:
    """Eine Folge ``zeichen.buchstabe...`` ohne Leerzeichen, die keine gewoehnliche Abkuerzung ist."""
    for wort in klein.split():
        kern = wort.strip(_RAND)
        if _PUNKTFOLGE.search(kern) and kern.rstrip(".") + "." not in ABKUERZUNGEN:
            return True
    return False


def _zeilen_fehler(text: str) -> list[str]:
    """Zeichenvorrat und Zeilenformen, je Zeile."""
    fehler: list[str] = []
    for zeile in text.split("\n"):
        if zeile.strip() in _KOEPFE:
            continue
        if any(not (z.isalpha() or unicodedata.category(z) == "Nd" or z in ZEICHEN) for z in zeile):
            fehler.append(SATZ_ZEICHEN)
        if _LINIE.fullmatch(zeile) and zeile.strip():
            fehler.append(SATZ_SETEXT)
            continue
        vorn = zeile[:len(zeile) - len(zeile.lstrip())]
        if len(vorn) > 1 or vorn.strip(" "):
            fehler.append(SATZ_EINRUECKUNG)
        elif _LISTENARTIG.match(zeile) and not _LISTE.match(zeile):
            fehler.append(SATZ_LISTE)
    return fehler


def pruefen(antwort: str, transkript: str) -> list[str]:
    """Saetze zu allem, was an der Antwort nicht stimmt; leer heisst: sie besteht."""
    if not isinstance(antwort, str) or not antwort.strip():
        return [SATZ_KEINE]
    fehler: list[str] = []
    if any(unicodedata.category(z) == "Cc" and z not in "\n\r\t" for z in antwort):
        fehler.append(SATZ_STEUER)
    text = _normal(antwort)
    if len(text) > TEXT_MAX:
        fehler.append(SATZ_LANG)
    fehler += _form_fehler(text)
    klein = text.casefold()
    for muster, satz in ((_ADRESSE, SATZ_ADRESSE), (_HTML, SATZ_HTML), (_EINBETTUNG, SATZ_EINBETTUNG)):
        if muster.search(klein):
            fehler.append(satz)
    if _punktfolge(klein):
        fehler.append(SATZ_ADRESSE)
    if "@" in klein:
        fehler.append(SATZ_AT)
    if "[[" in klein or "]]" in klein:
        fehler.append(SATZ_KLAMMERN)
    if "`" in klein or "~" in klein:
        fehler.append(SATZ_CODE)
    if "|" in klein:
        fehler.append(SATZ_TABELLE)
    fehler += _zeilen_fehler(text)
    stellen = woertliche_stellen(text, transkript if isinstance(transkript, str) else "")
    if stellen:
        anzahl = len(stellen)
        fehler.append(f"Die Antwort übernimmt an {anzahl} Stelle{'n' if anzahl > 1 else ''} mehr als "
                      f"{WOERTLICH_MAX} Wörter in Folge aus dem Transkript.")
    return list(dict.fromkeys(fehler))


def _zahl(wert: object, einheit: str = "") -> str:
    if isinstance(wert, (int, float)) and not isinstance(wert, bool) and math.isfinite(wert):
        return f"{wert:.1f}".replace(".", ",") + einheit
    return "unbekannt"


def bauen(antwort: str, *, marke: str, nummer: int, messung: dict, heute: date) -> str:
    """Die Datei: Titel, die sechs Abschnitte der (geprueften) Antwort, ``## Herkunft`` aus der Messung."""
    if not isinstance(marke, str) or not KURZNAME.fullmatch(marke):
        raise ValueError("Kurzname hat nicht die erlaubte Form.")
    if not isinstance(nummer, int) or isinstance(nummer, bool) or nummer < 1:
        raise ValueError("Nummer hat nicht die erlaubte Form.")
    text = _normal(antwort) if isinstance(antwort, str) else ""
    if not text or _form_fehler(text):
        raise ValueError("Die Antwort hat nicht die geprüfte Form.")
    werte = messung if isinstance(messung, dict) else {}
    szene_s = werte.get("szene_s") if isinstance(werte.get("szene_s"), dict) else {}
    szenen = werte.get("szenen")
    herkunft = [
        "## Herkunft",
        "",
        f"- Übernommen am {heute.strftime('%d.%m.%Y')}",
        f"- Dauer: {_zahl(werte.get('dauer_s'), ' Sekunden')}",
        f"- Szenen: {szenen if isinstance(szenen, int) and not isinstance(szenen, bool) else 'unbekannt'}",
        f"- Mittlere Szenenlänge: {_zahl(szene_s.get('mittel'), ' Sekunden')}",
        f"- Wörter je Minute: {_zahl(werte.get('woerter_je_minute'))}",
        "",
        HERKUNFT_SATZ,
    ]
    return f"# Vorbild {nummer} ({marke})\n\n{text}\n\n" + "\n".join(herkunft) + "\n"


def dateiname(marke: str, nummer: int) -> str:
    name = f"Vorbild-{marke}-{nummer}.md"
    if not NAME.fullmatch(name):
        raise ValueError("Kurzname oder Nummer haben nicht die erlaubte Form.")
    return name


def schreiben(ordner: Path, name: str, text: str) -> Path:
    """Legt ``<ordner>/<name>`` an, nie ueber eine vorhandene Datei: erst eine Wegwerf-Datei mit Endung ``.tmp``
    daneben (der Wissens-Spiegel uebergeht sie), dann ein harter Verweis, der an einer vorhandenen Datei scheitert."""
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError("Name der Bauanleitung hat nicht die erlaubte Form.")
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    ziel = ordner / name
    if os.path.lexists(ziel):
        raise AnleitungLiegtSchon(SATZ_LIEGT_SCHON)
    wegwerf = ordner / f".{name}.uebernahme.tmp"
    wegwerf.unlink(missing_ok=True)
    with open(wegwerf, "xb") as strom:
        strom.write(text.encode("utf-8"))
        strom.flush()
        os.fsync(strom.fileno())
    try:
        os.link(wegwerf, ziel)
    except FileExistsError:
        raise AnleitungLiegtSchon(SATZ_LIEGT_SCHON) from None
    finally:
        wegwerf.unlink(missing_ok=True)
    return ziel
