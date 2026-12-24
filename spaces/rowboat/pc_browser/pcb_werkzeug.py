"""Browser-Brücke am PC: alles, was vom echten Browser-Programm abhängt (nur Standardbibliothek).

Die Angaben hier sind am Programm selbst abgelesen (Paket ``PAKET`` in der Version ``VERSION``, Quelltext gelesen),
nicht aus dessen Doku. Eine andere Version ist eine neue Änderung im Repo: ``kind_befehl`` startet nur genau diese.

- Ein Werkzeug ``browser`` mit dem Argument ``commands``: Befehlszeilen, eine je Zeile. Die Brücke sendet je Aufruf
  genau einen Befehl des Agenten (Zeilenumbrüche lässt ``pcb_befehle`` nicht durch).
- ``tab new`` öffnet einen eigenen Hintergrund-Tab und antwortet ``✓ tab new — tab <nummer>``.
- ``ABFRAGE`` (``tab list`` und ``get url`` in einem Aufruf) sagt, welcher Tab der aktuelle ist (``*`` am
  Zeilenanfang) und auf welcher Adresse er steht (letzte Zeile). Hat sich die Seite während der Abfrage geändert,
  hängt das Programm eine Schlusszeile ``Page: <adresse> — "<titel>"`` an; dann gilt deren Adresse. Titel schreibt
  das Programm überall in Anführungszeichen ohne Zeilenumbruch; Fehlermeldungen der Seite können dagegen Zeilen
  einschleusen, aber nur VOR der Ausgabe eines Schritts. ``stand`` verlangt deshalb genau eine Zeile mit ``*`` und
  nimmt die Adresse nur vom Ende der Antwort.
- Fehlt der Browser, wartet die Erweiterung auf die Freigabe oder ist sie pausiert, antwortet das Programm mit
  einem festen Satz als ganzer Antwort. ``fehler_art`` erkennt nur diese ganzen Antworten, nie Text mitten in
  einem Ergebnis.
- Das Programm startet beim ersten Werkzeugaufruf einen eigenen Hintergrundprozess (einer je Benutzer), der die
  Verbindung zur Erweiterung hält und nur auf dem PC selbst lauscht. Er endet mit dem Kindprozess der Brücke, wenn
  dieser ihn gestartet hat, sonst von selbst nach zehn Minuten ohne verbundenes Programm.
- Dieser Hintergrundprozess formt die Antworten. Läuft schon einer in einer neueren Fassung (ein anderes Programm
  am PC hat ihn gestartet), benutzt das Programm ihn mit. ``hintergrund_fassung`` liest seine Version aus der
  Datei, die er selbst schreibt; die Brücke arbeitet nur mit der festgelegten.
- Ist auf der Seite ein Dialog offen, scheitert jeder Lese-Befehl, auch ``get url``, mit einem festen Satz.

Grenze, die am Programm liegt: ``snapshot`` und ``find`` lesen eingebettete Rahmen der Seite mit, auch solche von
anderen Rechnern. Die Brücke prüft nur die Adresse des Tabs.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

PAKET = "@browsermcp/mcp"
VERSION = "2.5.0"
WERKZEUG = "browser"
ARGUMENT = "commands"
TAB_NEU = "tab new"
ABFRAGE = "tab list\nget url"

# Alle Befehle, die das Programm in dieser Version kennt. Was davon nicht in ``pcb_befehle.KLASSEN`` steht, lehnt
# die Brücke als unbekannt ab.
PROGRAMM_BEFEHLE = ("goto", "back", "forward", "reload", "click", "hover", "drag", "scroll", "fill", "type", "press",
                    "select", "check", "uncheck", "upload", "wait", "dialog", "tab", "browser", "snapshot", "find",
                    "get", "screenshot", "pdf", "download", "eval", "console", "requests", "request", "cdp", "help")

# Schalter, die das Programm an seinen Befehlen kennt (aus den Befehlsdefinitionen der festgelegten Version).
PROGRAMM_SCHALTER = ("-i", "--body", "--browser", "--button", "--depth", "--double", "--errors", "--filter", "--full",
                     "--gone", "--in", "--landscape", "--max", "--modifiers", "--path", "--slowly", "--static",
                     "--submit", "--text", "--timeout", "--url")

_HAKEN, _KREUZ, _STRICH = "\u2713", "\u2717", "\u2014"
_TAB_NEU_ANTWORT = re.compile(rf"{_HAKEN} tab new {_STRICH} tab ([0-9]{{1,15}})(?:(?: in |; ).*)?")
_SCHLUSSZEILE = re.compile(rf'Page: (\S+) {_STRICH} ".*"')
_EIGENER_TAB = re.compile(r"\* ([0-9]{1,15}) ")
_KOPPLUNG = re.compile(r"(?:[^\n]{1,80}: )?Click Allow in the Browser MCP extension's popup"
                       r"(?:\. The code is ([0-9]{3} [0-9]{3}))?")
_KEIN_BROWSER = "No browser is connected. "
_PAUSIERT = "The user paused Browser MCP. "
_VERSIONEN = ("The Browser MCP extension is outdated. ", "The Browser MCP extension is newer than this server. ")
_KEIN_TAB = "There's no tab yet"
_DIALOG_ENDE = " is open. Answer it with `dialog accept` or `dialog dismiss` first"
# Eine Zeile der Tab-Liste, wie das Programm (Fassung 2.5.0, im Quelltext nachgelesen) sie baut: Stern (aktueller
# Tab) oder Leerzeichen, Nummer, bei mehreren Browsern ein Name in Klammern, der Titel in Anführungszeichen, die
# Adresse und vielleicht ein Zusatz: ``(yours)``, ``(active)`` oder ``(yours, active)``. Der Titel kann Striche und
# Anführungszeichen enthalten; die Adresse ist deshalb immer das letzte Wort vor dem Zusatz.
_TAB_ZEILE = re.compile(rf'([* ]) ([0-9]{{1,15}}) (?:\[[^\]\n]*\] )?".*" {_STRICH} (\S+)'
                        r'(?: \((?:yours|active|yours, active)\))?')
_LISTE_LEER = "(no tabs)"
# So beginnt die Schlusszeile der Liste, wenn mehrere Browser verbunden sind (danach folgt ein Hinweis).
_MEHRERE_BROWSER = "Several browsers are connected"
# Adressen, auf denen ein Tab als leer gilt: ein frischer Tab ohne Seite des Betreibers.
LEERE_ADRESSEN = frozenset({"about:blank", "chrome://newtab", "chrome://newtab/", "chrome://new-tab-page",
                            "chrome://new-tab-page/"})


def tab_nummer(antwort: str) -> int | None:
    """Nummer des neuen Tabs aus der Antwort auf ``tab new``; ``None``, wenn die erste Zeile anders aussieht."""
    treffer = _TAB_NEU_ANTWORT.fullmatch(antwort.split("\n", 1)[0]) if isinstance(antwort, str) else None
    return int(treffer.group(1)) if treffer else None


def stand(antwort: str) -> tuple[int, str] | None:
    """Liest aus der Antwort auf ``ABFRAGE`` (Nummer des aktuellen Tabs, seine Adresse); ``None``, wenn unklar."""
    if not isinstance(antwort, str):
        return None
    zeilen = antwort.split("\n")
    neuer = None
    if zeilen[-1].startswith("Page: "):
        schluss = _SCHLUSSZEILE.fullmatch(zeilen.pop())
        if schluss is None:
            return None
        neuer = schluss.group(1)
    if len(zeilen) < 4 or not zeilen[0].startswith(f"{_HAKEN} tab list"):
        return None
    adresse = zeilen[-1]
    if not zeilen[-2].startswith(f"{_HAKEN} get url") or not adresse or adresse.startswith(("Page: ", _HAKEN, _KREUZ)):
        return None
    adresse = neuer or adresse
    sterne = [zeile for zeile in zeilen if zeile.startswith("* ")]
    if len(sterne) != 1:
        return None
    treffer = _EIGENER_TAB.match(sterne[0])
    if treffer is None:
        return None
    return int(treffer.group(1)), adresse


def fremde_tabs(antwort: str | None, eigener: int | None = None) -> int | None:
    """Zahl der Tabs, die nicht der Brücke gehören und nicht leer sind, aus der Antwort auf ``ABFRAGE`` oder
    ``tab list``; ``None``, wenn sich die Liste nicht sicher lesen lässt (dann schließt die Brücke nie).

    Ein Tab mit ``* `` am Zeilenanfang gehört der Brücke; mit ``eigener`` nur, wenn er diese Nummer trägt (sonst
    hat der Betreiber dem Programm einen seiner Tabs übergeben). Leer heißt: eine Adresse aus ``LEERE_ADRESSEN``.
    Jede Zeile, die sich nicht einordnen lässt, und jede Kopfzeile mit Zusatz (dort kann Text der Seite folgen)
    machen das Ergebnis ``None``; ebenso mehrere verbundene Browser, denn dann ist nicht zu sehen, welcher der von
    der Brücke gestartete ist. Titel und Adressen verlassen diese Funktion nie.
    """
    if not isinstance(antwort, str):
        return None
    zeilen = antwort.split("\n")
    if zeilen[-1].startswith("Page: ") and _SCHLUSSZEILE.fullmatch(zeilen.pop()) is None:
        return None
    if len(zeilen) >= 3 and zeilen[-2] == f"{_HAKEN} get url":
        zeilen = zeilen[:-2]                                    # die Adresse des aktuellen Tabs zählt hier nicht
    if not zeilen or zeilen[0] != f"{_HAKEN} tab list":
        return None
    fremd = 0
    for zeile in zeilen[1:]:
        if zeile.startswith(_MEHRERE_BROWSER):
            return None
        if zeile == _LISTE_LEER:
            continue
        treffer = _TAB_ZEILE.fullmatch(zeile)
        if treffer is None:
            return None
        if treffer.group(1) == "*" and (eigener is None or int(treffer.group(2)) == eigener):
            continue
        if treffer.group(3) not in LEERE_ADRESSEN:
            fremd += 1
    return fremd


def fehler_art(text: str | None) -> tuple[str, str | None]:
    """Ordnet eine Fehlerantwort des Programms ein: (``art``, Code der Kopplung oder ``None``).

    ``kein_browser``, ``kopplung``, ``pausiert`` und ``version`` nur, wenn die ganze Antwort der feste Satz des
    Programms ist; ``kein_tab`` und ``dialog``, wenn eine gescheiterte Zeile den fehlenden Tab oder einen offenen
    Dialog nennt; sonst ``sonst``.
    """
    if not isinstance(text, str) or not text:
        return "sonst", None
    zeilen = text.strip("\n").split("\n")
    if all(_KOPPLUNG.fullmatch(zeile) for zeile in zeilen):
        codes = [t.group(1) for t in map(_KOPPLUNG.fullmatch, zeilen) if t is not None and t.group(1)]
        return "kopplung", (codes[0] if codes else None)
    if len(zeilen) == 1:
        if text.startswith(_KEIN_BROWSER):
            return "kein_browser", None
        if text.startswith(_PAUSIERT):
            return "pausiert", None
        if text.startswith(_VERSIONEN):
            return "version", None
    gescheitert = [zeile for zeile in zeilen if zeile.startswith(f"{_KREUZ} step ")]
    if any(_KEIN_TAB in zeile for zeile in gescheitert):
        return "kein_tab", None
    if any(zeile.endswith(_DIALOG_ENDE) for zeile in gescheitert):
        return "dialog", None
    return "sonst", None


def hintergrund_fassung(umgebung: dict | None = None) -> str | None:
    """Version des laufenden Hintergrundprozesses laut seiner eigenen Datei; ``None``, wenn sie nicht lesbar ist.

    Die Datei liegt im Ordner des Programms im Benutzerprofil (``BROWSER_MCP_HOME`` überschreibt ihn). Sie enthält
    auch den Zugang des Programms zu seinem Hintergrundprozess; gelesen wird nur die Version.
    """
    umgebung = os.environ if umgebung is None else umgebung
    ordner = umgebung.get("BROWSER_MCP_HOME") or str(Path.home() / ".browsermcp")
    try:
        daten = json.loads(Path(ordner, "daemon.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    version = daten.get("version") if isinstance(daten, dict) else None
    return version if isinstance(version, str) and version else None


def kind_befehl(einstellung: Path) -> tuple[list[str] | None, str]:
    """Befehl für den Kindprozess aus der Einstellung am PC; (``None``, Grund), wenn er nicht starten darf.

    Die Einstellung nennt ``node`` (voller Pfad der Datei) und ``werkzeug_ordner`` (Ordner mit dem eingerichteten
    Programm). Gestartet wird nur, wenn dort genau ``VERSION`` liegt. Der Grund nennt nie einen Pfad.
    """
    try:
        daten = json.loads(einstellung.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None, "keine Angaben"
    if not isinstance(daten, dict) or "node" not in daten or "werkzeug_ordner" not in daten:
        return None, "keine Angaben"
    node, ordner = daten["node"], daten["werkzeug_ordner"]
    if not isinstance(node, str) or not os.path.isabs(node) or not os.path.isfile(node):
        return None, "node fehlt"
    if not isinstance(ordner, str) or not os.path.isabs(ordner):
        return None, "Programm fehlt"
    paket = Path(ordner, "node_modules", *PAKET.split("/"))
    einstieg = paket / "dist" / "index.js"
    if not einstieg.is_file():
        return None, "Programm fehlt"
    try:
        angaben = json.loads((paket / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None, "andere Version"
    if not isinstance(angaben, dict) or angaben.get("version") != VERSION:
        return None, "andere Version"
    return [node, str(einstieg)], "ok"
