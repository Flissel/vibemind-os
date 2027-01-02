"""MCP-Dienst ``rowboat-auftraege`` (Container ``rowboat-auftraege`` auf dem Mini-PC).

Genau vier Werkzeuge mit demselben Ablauf; was sie unterscheidet, steht je Werkzeug in einer ``Form``.

``video_auftrag_aus_konzept(pfad, marke=None)``: liest ein fertiges Videokonzept
(``knowledge/Konzepte/**/*.html``, hoechstens 1 MB) selbst aus dem nur lesend eingehaengten Wissensordner, prueft den
Datenblock wie die Rowboat-App (``konzept_lesen``, Nachbau von ``readKonzept``/``checkVideoKonzept``) und uebergibt
es an Sales (``POST /api/auftraege/video``). Seit dem Selbstlauf (Werkbank-Spec 2026-12-10, 5.1) legt Sales den
Auftrag sofort an, die Werkbank in Marketing baut ein erstes Video. Die Datei wird genau einmal geoeffnet und gelesen;
dieselben Bytes gehen in die Pruefung und in den Rumpf.

``marke`` (Welle 1c) setzt der Rowboat-Kern selbst aus der aktiven Marke der App; was das Modell eintraegt, verwirft
der Kern. Sie muss ein Kurzname sein (``^[a-z][a-z0-9]{1,30}$``, geprueft vor dem Lesen der Datei) und steht als
``konzept.firma`` und als eigenes Feld ``konzept.marke`` im Rumpf, egal was das Konzept nennt (nur fuer dieses Feld
liest Sales seine Freigabeliste). Nennt das Konzept eine andere, nicht leere ``firma``, traegt
das Ergebnis bei "angelegt" einen ``hinweis``. Ohne ``marke`` ist der Rumpf byte-gleich zu vorher.

``kurzvideo_auftrag_aus_konzept(pfad, marke=None)`` (Kurzvideo Stufe 4) uebergibt ein Kurzvideo-Konzept (Reel) an
``POST /api/auftraege/kurzvideo``: Rumpf ``{thema, zielgruppe, sekunden, kurzvideo, pfad, name, marke?}``, das Objekt
``kurzvideo`` geprueft mit ``kurzvideo_lesen``. Hier setzt Rowboat die Marke NICHT: der Agent
traegt sie ein, wenn der Betreiber sie nennt; welche Marken gehen, begrenzt die Freigabeliste in Sales. Ein ``hinweis`` entfaellt, ein Kurzvideo-Konzept nennt keine ``firma``.

``strich_auftrag_aus_konzept(pfad, marke=None)`` (Strich-Reel, 31.12.2026) uebergibt eine Seite mit dem Objekt ``strich``
(Auftragsdatei des Zeichenprogramms, geprueft mit ``strich_lesen``) an ``POST /api/auftraege/strich``: Rumpf ``{thema,
strich, pfad, name, marke?}``, ``thema`` ist ohne Angabe der Titel. Marke wie beim Kurzvideo. Ob Strich-Reels
eingeschaltet sind und wie viel gesprochen werden darf, entscheidet Sales; hier gilt nur die harte Grenze des Formats.

``song_auftrag_aus_konzept(pfad, marke=None)`` (Song-Reel, 02.01.2027) uebergibt ebenso eine Seite mit dem Objekt
``song`` (Auftragsdatei, geprueft mit ``song_lesen``) an ``POST /api/auftraege/song``: Rumpf ``{thema, song, pfad, name,
marke?}``. Ob es den Song und seine Textzeilen gibt, weiss erst die Werkbank; dieser Dienst erreicht den Musik-Dienst nicht.

Sales antwortet ``200 {"status": "angelegt", "auftrag": "<8 hex>", "marke"?: "<kurzname>", "link"?: "<URL>"}``
(``marke`` fehlt bei einem aelteren Sales und dann auch im Ergebnis; Link auf die Werkbank-Seite
in Marketing, geprueft gegen ``MARKETING_ANZEIGE_URL``; ein ungueltiger Link faellt weg) oder ``{"fehler": "<Satz>"}``
mit 400/401/409/413/429 (409 beim Doppelschutz mit ``link`` auf den laufenden Auftrag, 429 an der Tagesgrenze: die
Uebergabe bleibt in Sales vorgemerkt und wird spaeter von selbst zum Auftrag), oder 503 mit ``{"fehler": ...}``
(Stoerung; der Satz geht durch; war die Uebergabe schon gespeichert, bleibt sie offen und Sales holt sie von selbst
nach). Uebergangsweise gilt auch die alte Antwort ``{"status": "vorbereitet", "vorgang", "link"}`` (Link gegen
``SALES_UI_ANZEIGE_URL``), damit die Reihenfolge beim Ausrollen egal ist. Ein anderer 5xx-Status ohne
``fehler`` bleibt "unerwartet". Durchgereicht werden nur diese Felder, geprueft und gedeckelt; Saetze von Sales
hoechstens 300 Zeichen ohne Steuerzeichen. Alles andere ist "unerwartet".

Bindet nur ``127.0.0.1`` (Host-Netz), Pfad ``/mcp``, dazu ``GET /health`` ohne Anmeldung. Jede andere Anfrage braucht
``Authorization: Bearer <Dienstschluessel>`` (Datei aus ``AUFTRAEGE_ZUGANG_DATEI``). Der Sales-Schluessel kommt aus
der Datei in ``SALES_SCHLUESSEL_DATEI``. Beide Dateien werden beim START gelesen (neuer Schluessel = Neustart);
fehlt eine oder ist sie leer, startet der Dienst nicht. Kein Schluessel steht je im Log, im ``repr`` oder in einer
Antwort. Protokoll ``AUFTRAEGE_LOG``: je Aufruf eine Zeile mit Zeit, Pfad, Ergebnis (``angelegt <auftrag>``,
``vorbereitet <vorgang>`` oder Fehlerart) und zuletzt ``marke=<kurzname>`` bzw. ``marke=-`` (ohne oder ungueltige
Marke), beim Kurzvideo davor ``form=kurzvideo``, beim Strich-Reel ``form=strich``, beim Song-Reel
``form=song``, nie Konzeptinhalt, nie ein Link. Kein Wiederholen: "unklar" heisst es
nur, wenn die Anfrage moeglicherweise gesendet wurde (Zeitlimit oder Abbruch danach; das Zeitlimit gilt fuer
Verbinden, Kopf und Koerper zusammen); jeder Fehler davor sagt, dass nichts vorbereitet wurde.
"""
from __future__ import annotations

import errno
import functools
import hmac
import http.client
import json
import logging
import logging.handlers
import os
import re
import socket
import stat
import sys
import threading
import time
import unicodedata
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Callable, Mapping, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import konzept_lesen  # noqa: E402
import kurzvideo_lesen  # noqa: E402
import song_lesen  # noqa: E402
import strich_lesen  # noqa: E402
# Abhaengigkeit von mcp; auf Modulebene, weil FastMCP die (Zeichenketten-)Annotationen erst spaeter aufloest.
from pydantic import Field  # noqa: E402

log = logging.getLogger("auftraege")

HOST = "127.0.0.1"
PORT_VORGABE = 8156
SALES_URL_VORGABE = "http://127.0.0.1:8791"
ANNAHME_PFAD = "/api/auftraege/video"
ANNAHME_PFAD_KURZVIDEO = "/api/auftraege/kurzvideo"
ANNAHME_PFAD_STRICH = "/api/auftraege/strich"
ANNAHME_PFAD_SONG = "/api/auftraege/song"
ZEITLIMIT_S = 20                 # EIN Budget: Verbinden + Senden + Antwortkopf + Antwortkoerper, einmal gemessen
DATEI_MAX = 1_048_576
PFAD_MAX = 500                   # wie Sales (pfad/name hoechstens 500 UTF-16-Einheiten)
RUMPF_MAX = 64 * 1024            # Sales nimmt hoechstens 64 KiB
ANTWORT_MAX = 64 * 1024
SATZ_VON_SALES_MAX = 300
LINK_MAX = 300
WERKZEUG = "video_auftrag_aus_konzept"
BESCHREIBUNG = ("Übergibt das Konzept an die Video-Werkbank des Ladens {laden}. "
                "Der Auftrag entsteht sofort, die Werkbank baut ein erstes Video. "
                "Die Antwort nennt die Marke, an die das Video geht.")
BESCHREIBUNG_MARKE = "Setzt Rowboat selbst aus der aktiven Marke der App. Nicht ausfüllen."
WERKZEUG_KURZVIDEO = "kurzvideo_auftrag_aus_konzept"
BESCHREIBUNG_KURZVIDEO = ("Übergibt ein Kurzvideo-Konzept (Reel, 20 bis 90 Sekunden) an die Video-Werkbank des Ladens "
                          "{laden}. Nur auf ausdrückliche Bitte des Betreibers. "
                          "Der Auftrag entsteht sofort, die Werkbank baut ein erstes Video. "
                          "Die Antwort nennt die Marke, an die das Video geht.")
WERKZEUG_STRICH = "strich_auftrag_aus_konzept"
BESCHREIBUNG_STRICH = ("Übergibt ein Strich-Reel (Strichmännchen, Seite der Fähigkeit strich-reel) an die Video-Werkbank "
                       "des Ladens {laden}. Nur wenn der Betreiber ein Strich-Reel bestellt. "
                       "Der Auftrag entsteht sofort, die Werkbank baut das Video. "
                       "Die Antwort nennt die Marke, an die das Video geht.")
WERKZEUG_SONG = "song_auftrag_aus_konzept"
BESCHREIBUNG_SONG = ("Übergibt ein Song-Reel (Musikvideo zu einem eigenen Song, Seite der Fähigkeit song-reel) an die "
                     "Video-Werkbank des Ladens {laden}. Nur nach dem Ja des Betreibers zum Szenenplan. "
                     "Der Auftrag entsteht sofort, die Werkbank baut das Video. "
                     "Die Antwort nennt die Marke, an die das Video geht.")
BESCHREIBUNG_MARKE_KURZVIDEO = ("Kurzname der Marke, nur wenn der Betreiber sie im Gespräch nennt. Sonst weglassen, "
                                "dann gilt die Marke des Ladens.")
# Was der Agent bei "angelegt" sagt; steht wortgleich in der Rowboat-Faehigkeit konzept (skill.ts, Schritt 5).
SATZ_ANGELEGT = "Auftrag angelegt. Die Werkbank baut ein erstes Video. Ansehen und verbessern in Marketing."

SATZ_PFAD_FEHLT = "Bitte den Pfad der Konzeptdatei angeben, z. B. knowledge/Konzepte/Name.html."
SATZ_PFAD_UNGUELTIG = "Der Pfad ist ungültig. Erwartet wird z. B. knowledge/Konzepte/Name.html."
SATZ_KANAL = "Konzepte unter knowledge/Kanal/ lassen sich nicht übergeben."
SATZ_NUR_KONZEPTE = "Übergeben lassen sich nur Konzepte unter knowledge/Konzepte/."
SATZ_ENDUNG = "Übergeben lassen sich nur .html-Dateien."
SATZ_NICHT_GEFUNDEN = "Die Konzeptdatei wurde nicht gefunden."
SATZ_NICHT_LESBAR = "Die Konzeptdatei lässt sich nicht lesen."
SATZ_ZU_GROSS = "Die Konzeptdatei ist größer als 1 MB."
SATZ_KEIN_BLOCK = "In der Datei steht kein Datenblock eines Videokonzepts."
SATZ_KEIN_BLOCK_KURZVIDEO = "In der Datei steht kein Datenblock eines Kurzvideo-Konzepts."
SATZ_KEIN_BLOCK_STRICH = "In der Datei steht kein Datenblock eines Strich-Reels."
SATZ_KEIN_BLOCK_SONG = "In der Datei steht kein Datenblock eines Song-Reels."
SATZ_ZEICHEN = "Das Konzept enthält ungültige Zeichen (ein einzelnes Surrogat). Es wurde nichts vorbereitet."
SATZ_NUL = "Das Konzept enthält ein unzulässiges Zeichen. Bitte die Datei prüfen."
SATZ_NICHT_BEREIT = ("Sales ist gerade nicht bereit. Ist die Übergabe dort schon gespeichert, wird sie von selbst "
                     "nachgeholt.")
SATZ_RUMPF_GROSS = "Das Konzept ist zu groß für die Übergabe."
SATZ_UNKLAR_ZEIT = ("Die Annahme hat nicht rechtzeitig geantwortet. Ob der Auftrag angelegt wurde, ist unklar – "
                    "bitte in Marketing → Lange Videos nachsehen, bevor du es noch einmal versuchst.")
SATZ_UNERWARTET = "Die Annahme hat unerwartet geantwortet. Bitte in Marketing → Lange Videos nachsehen."
SATZ_NICHT_ERREICHBAR = "Die Annahme ist gerade nicht erreichbar. Es wurde nichts vorbereitet."
SATZ_SALES_401 = "Die Annahme hat den Schlüssel dieses Dienstes nicht angenommen. Es wurde nichts vorbereitet."
SATZ_ABGELEHNT = "Die Annahme hat die Übergabe abgelehnt. Es wurde nichts vorbereitet."
SATZ_INTERN = "Im Dienst ist ein Fehler aufgetreten. Es wurde nichts vorbereitet."
SATZ_TAGESGRENZE = ("Heute ist das Tageslimit erreicht. Das Konzept bleibt vorgemerkt und wird morgen automatisch "
                    "zum Auftrag.")
SATZ_INTERN_UNKLAR = ("Im Dienst ist ein Fehler aufgetreten. Ob der Auftrag angelegt wurde, ist unklar – bitte "
                      "in Marketing → Lange Videos nachsehen, bevor du es noch einmal versuchst.")
SATZ_MARKE_UNGUELTIG = "Die Marke ist ungültig. Es wurde nichts angelegt."
SATZ_MARKE_GEWECHSELT = "Das Konzept nennt die Marke {alt}. Das Video geht an die aktive Marke {neu}."
MARKE_IM_HINWEIS_MAX = 40        # so viele Zeichen der Konzept-Marke nennt der Hinweis hoechstens

_VORGANG = re.compile(r"[0-9a-f]{8}")
_MARKE = re.compile(r"[a-z][a-z0-9]{1,30}")      # Kurzname einer Marke, mit fullmatch
_SALES_ABLEHNUNG = (400, 409, 413, 429)          # Sales hat nichts angelegt und sagt warum
# Saetze der Tagesgrenze, wie Sales sie bildet (sales-mcp video_uebergabe.SAETZE_TAGESGRENZE). Nur bei diesen bleibt
# die Uebergabe in Sales offen und wird spaeter von selbst zum Auftrag; jeder andere 429-Satz geht unveraendert durch.
_SAETZE_TAGESGRENZE = frozenset({"Heute sind schon zwei Videos bestellt – morgen wieder.",
                                 "Die Tagesgrenze für Aufträge ist erreicht – morgen wieder."})


class StartFehler(RuntimeError):
    """Der Dienst startet nicht; die Meldung nennt nur Variablennamen, nie Werte oder Pfade."""


class NichtVerbunden(Exception):
    """Keine Verbindung zu Sales: es wurde nichts gesendet."""


class Unklar(Exception):
    """Verbindung stand, aber keine (vollstaendige) Antwort: Sales koennte vorbereitet haben."""


# --- Einstellungen --------------------------------------------------------------------------------------------

Ursprung = tuple[str, str, int]


@dataclass(frozen=True)
class Einstellungen:
    wissen: Path
    sales_url: str
    sales_schluessel: str = field(repr=False)
    zugang: str = field(repr=False)
    laden_anzeige: str
    log_datei: Path
    port: int
    sales_anzeige: Ursprung | None = None        # Ursprung aus SALES_UI_ANZEIGE_URL; nur "vorbereitet" (Uebergang)
    marketing_anzeige: Ursprung | None = None    # Ursprung aus MARKETING_ANZEIGE_URL; Links bei "angelegt" und 409


def _schluessel_aus_datei(umgebung: Mapping[str, str], name: str) -> str:
    pfad = (umgebung.get(name) or "").strip()
    if not pfad:
        raise StartFehler(f"{name} ist nicht gesetzt.")
    try:
        wert = Path(pfad).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        raise StartFehler(f"Die Schlüsseldatei aus {name} fehlt oder ist nicht lesbar.") from None
    if not wert:
        raise StartFehler(f"Die Schlüsseldatei aus {name} ist leer.")
    if not all("!" <= z <= "~" for z in wert):
        raise StartFehler(f"Die Schlüsseldatei aus {name} enthält unzulässige Zeichen (erlaubt: druckbares ASCII).")
    return wert


def _ursprung(teile: urllib.parse.SplitResult) -> Ursprung:
    """(Schema, Host klein, Port) einer schon zerlegten http(s)-Adresse; ValueError bei kaputtem Port."""
    port = teile.port or (443 if teile.scheme == "https" else 80)
    return teile.scheme, (teile.hostname or "").lower(), port


def _http_adresse(wert: str) -> urllib.parse.SplitResult | None:
    teile = urllib.parse.urlsplit(wert)
    try:
        teile.port                                   # wirft bei "http://h:abc"
    except ValueError:
        return None
    if (teile.scheme not in ("http", "https") or not teile.hostname or teile.username or teile.password
            or teile.query or teile.fragment):
        return None
    return teile


def _anzeige_aus(umgebung: Mapping[str, str], name: str) -> Ursprung | None:
    """Ursprung einer optionalen Anzeige-Adresse (Links muessen genau dorthin zeigen); None, wenn nicht gesetzt."""
    text = (umgebung.get(name) or "").strip()
    if not text:
        return None
    teile = _http_adresse(text)
    if teile is None:
        raise StartFehler(f"{name} muss eine http(s)-Adresse sein.")
    return _ursprung(teile)


def einstellungen_aus(umgebung: Mapping[str, str]) -> Einstellungen:
    zugang = _schluessel_aus_datei(umgebung, "AUFTRAEGE_ZUGANG_DATEI")
    sales_schluessel = _schluessel_aus_datei(umgebung, "SALES_SCHLUESSEL_DATEI")
    laden = (umgebung.get("AUFTRAEGE_LADEN_ANZEIGE") or "").strip()
    if not laden:
        raise StartFehler("AUFTRAEGE_LADEN_ANZEIGE ist nicht gesetzt.")
    if len(laden) > 100 or any(ord(z) < 0x20 or ord(z) == 0x7F for z in laden):
        raise StartFehler("AUFTRAEGE_LADEN_ANZEIGE muss eine Zeile mit höchstens 100 Zeichen sein.")
    wissen = (umgebung.get("WISSEN_ORDNER") or "").strip()
    if not wissen or not Path(wissen).is_dir():
        raise StartFehler("WISSEN_ORDNER ist nicht gesetzt oder kein Ordner.")
    sales_url = ((umgebung.get("SALES_UI_URL") or "").strip() or SALES_URL_VORGABE).rstrip("/")
    if _http_adresse(sales_url) is None:
        raise StartFehler("SALES_UI_URL muss eine http(s)-Adresse sein.")
    anzeige = _anzeige_aus(umgebung, "SALES_UI_ANZEIGE_URL")
    marketing_anzeige = _anzeige_aus(umgebung, "MARKETING_ANZEIGE_URL")
    log_datei = (umgebung.get("AUFTRAEGE_LOG") or "").strip()
    if not log_datei:
        raise StartFehler("AUFTRAEGE_LOG ist nicht gesetzt.")
    try:
        port = int((umgebung.get("AUFTRAEGE_PORT") or "").strip() or PORT_VORGABE)
    except ValueError:
        raise StartFehler("AUFTRAEGE_PORT ist keine Zahl.") from None
    return Einstellungen(Path(wissen), sales_url, sales_schluessel, zugang, laden, Path(log_datei), port, anzeige,
                         marketing_anzeige)


# --- Pfad und Datei ------------------------------------------------------------------------------------------

def _seg_name(s: str) -> str:
    return s.rstrip(". ").lower()           # Windows ignoriert Punkte und Leerzeichen am Segmentende


def pfad_pruefen(pfad: object) -> tuple[list[str] | None, str | None]:
    """-> (Segmente ab ``Konzepte``, None) oder (None, Satz). Nur ``knowledge/Konzepte/**/*.html``, streng."""
    if not isinstance(pfad, str) or not pfad.strip():
        return None, SATZ_PFAD_FEHLT
    if (konzept_lesen.utf16_laenge(pfad) > PFAD_MAX or "\\" in pfad or ":" in pfad or pfad.startswith("/")
            or any(ord(z) < 0x20 or ord(z) == 0x7F or 0xD800 <= ord(z) <= 0xDFFF for z in pfad)):
        return None, SATZ_PFAD_UNGUELTIG
    teile = pfad.split("/")
    if ".." in teile:
        return None, SATZ_PFAD_UNGUELTIG
    if len(teile) >= 2 and _seg_name(teile[0]) == "knowledge" and _seg_name(teile[1]) == "kanal":
        return None, SATZ_KANAL
    if any(t in ("", ".") or t != t.rstrip(". ") for t in teile):
        return None, SATZ_PFAD_UNGUELTIG
    if len(teile) < 3 or teile[0] != "knowledge" or teile[1] != "Konzepte":
        return None, SATZ_NUR_KONZEPTE
    if not teile[-1].lower().endswith(".html") or len(teile[-1]) <= len(".html"):
        return None, SATZ_ENDUNG
    return teile[1:], None


def _ist_link(st: os.stat_result) -> bool:
    # Windows: jeder Reparse-Punkt (Symlink, Junction) zaehlt als Link; unter Linux gibt es das Feld nicht.
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_reparse_tag", 0))


_OEFFNEN = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
            | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOINHERIT", 0))


def datei_lesen(wissen: Path, teile: list[str]) -> tuple[bytes | None, str | None]:
    """Liest die Datei EINMAL (hoechstens DATEI_MAX Byte).

    Jedes Segment ab ``Konzepte`` (einschliesslich ``Konzepte`` selbst) wird mit ``lstat`` geprueft: kein Link, alle
    Zwischenstufen Ordner, das Ende eine regulaere Datei. Dann EIN ``open`` mit ``O_NOFOLLOW|O_NONBLOCK`` (eine FIFO
    blockiert so nicht) und die Pruefung am offenen Griff: regulaere Datei, Groesse, und dieselbe Datei (Geraet und
    Inode) wie beim Gang. Was gelesen wird, ist damit genau die geprueft erreichte Datei, auch wenn jemand dazwischen
    einen Ordner gegen einen Link tauscht.
    """
    ort = os.fspath(wissen)
    st: os.stat_result | None = None
    for i, teil in enumerate(teile):
        ort = os.path.join(ort, teil)
        try:
            st = os.lstat(ort)
        except (FileNotFoundError, NotADirectoryError):
            return None, SATZ_NICHT_GEFUNDEN
        except (OSError, ValueError):
            return None, SATZ_NICHT_LESBAR
        if _ist_link(st):
            return None, SATZ_PFAD_UNGUELTIG
        if i < len(teile) - 1 and not stat.S_ISDIR(st.st_mode):
            return None, SATZ_NICHT_GEFUNDEN
    if st is None or not stat.S_ISREG(st.st_mode):
        return None, SATZ_NICHT_GEFUNDEN
    if st.st_size > DATEI_MAX:
        return None, SATZ_ZU_GROSS
    try:
        fd = os.open(ort, _OEFFNEN)
    except FileNotFoundError:
        return None, SATZ_NICHT_GEFUNDEN
    except OSError as fehler:
        return None, SATZ_PFAD_UNGUELTIG if fehler.errno == errno.ELOOP else SATZ_NICHT_LESBAR
    with os.fdopen(fd, "rb") as f:
        offen = os.fstat(f.fileno())
        if not stat.S_ISREG(offen.st_mode):
            return None, SATZ_NICHT_GEFUNDEN
        if (offen.st_dev, offen.st_ino) != (st.st_dev, st.st_ino):
            return None, SATZ_PFAD_UNGUELTIG
        if offen.st_size > DATEI_MAX:
            return None, SATZ_ZU_GROSS
        roh = f.read(DATEI_MAX + 1)
    if len(roh) > DATEI_MAX:
        return None, SATZ_ZU_GROSS
    return roh, None


def _hat_nul(wert: object) -> bool:
    """Steht irgendwo im geparsten Konzept (Texte und Schluessel) ein U+0000? Postgres kann es nicht speichern."""
    if isinstance(wert, str):
        return "\x00" in wert
    if isinstance(wert, dict):
        return any(_hat_nul(k) or _hat_nul(v) for k, v in wert.items())
    if isinstance(wert, (list, tuple)):
        return any(_hat_nul(v) for v in wert)
    return False


# --- Rumpf fuer Sales ----------------------------------------------------------------------------------------

def marke_gueltig(marke: object) -> bool:
    """Kurzname einer Marke (``^[a-z][a-z0-9]{1,30}$``)?"""
    return isinstance(marke, str) and _MARKE.fullmatch(marke) is not None


def _name_aus(pfad: str) -> str:
    return pfad.rsplit("/", 1)[-1][: -len(".html")]


def rumpf_bauen(video: dict, pfad: str, marke: str | None = None) -> dict:
    """Rumpf von ``POST /api/auftraege/video``: nur bekannte Felder. Getrimmt wird wie in der App
    (``konzept_lesen.js_trim`` = ``String.prototype.trim``): ``beschreibung`` = trim(kernaussage) + Leerzeile +
    trim(abschluss). Mit ``marke`` (aktive Marke der App, schon geprueft) sind ``konzept.firma`` und
    ``konzept.marke`` diese Marke, egal was das Konzept nennt; ohne bleibt der Rumpf byte-gleich wie vor Welle 1c.
    ``konzept.steuerung`` gibt es nur, wenn das Konzept sie traegt, dann mit genau ihren acht Schluesseln."""
    trim = konzept_lesen.js_trim
    konzept: dict[str, Any] = {
        "thema": video["thema"], "zielgruppe": video["zielgruppe"], "minuten": int(video["minuten"]),
        "hook": video["hook"], "kernaussage": video["kernaussage"],
        "stufen": [{"name": s["name"],
                    "szenen": [{"kurz": sz["kurz"], "bildart": sz["bildart"],
                                **({"notiz": sz["notiz"]} if "notiz" in sz else {})} for sz in s["szenen"]]}
                   for s in video["stufen"]],
        "abschluss": video["abschluss"], "auftrag": video["auftrag"],
    }
    if "steuerung" in video:
        konzept["steuerung"] = {s: video["steuerung"][s] for s, _ in konzept_lesen.STEUERUNG_WERTE}
    if marke is not None:
        konzept["firma"] = marke
        # Eigenes Feld: Sales liest seine Freigabeliste nur fuer eine Marke, die dieser Dienst gesetzt hat, nie fuer
        # eine firma oder marke aus der Konzeptdatei (die schreibt das Modell). Ohne marke gibt es das Feld nie.
        konzept["marke"] = marke
    elif "firma" in video:
        konzept["firma"] = video["firma"]
    konzept["pfad"] = pfad
    konzept["name"] = _name_aus(pfad)
    return {"thema": trim(video["thema"]), "minuten": konzept["minuten"], "zielgruppe": trim(video["zielgruppe"]),
            "beschreibung": trim(video["kernaussage"]) + "\n\n" + trim(video["abschluss"]), "konzept": konzept}


def kurzvideo_rumpf_bauen(kurzvideo: dict, pfad: str, marke: str | None = None) -> dict:
    """Rumpf von ``POST /api/auftraege/kurzvideo``. ``kurzvideo`` ist schon geprueft (unbekannte Felder sind dort ein
    Fehler) und geht so hinaus, wie es ist; nur ``version`` und ``sekunden`` werden zu ganzen Zahlen (30.0 -> 30)."""
    trim = konzept_lesen.js_trim
    sekunden = int(kurzvideo["sekunden"])
    rumpf: dict[str, Any] = {
        "thema": trim(kurzvideo["thema"]), "zielgruppe": trim(kurzvideo["zielgruppe"]), "sekunden": sekunden,
        "kurzvideo": {**kurzvideo, "version": int(kurzvideo["version"]), "sekunden": sekunden},
        "pfad": pfad, "name": _name_aus(pfad),
    }
    if marke is not None:
        rumpf["marke"] = marke
    return rumpf


def _auftragsdatei_rumpf(feld: str, auftrag: dict, pfad: str, marke: str | None) -> dict:
    """Rumpf fuer eine Auftragsdatei des Zeichenprogramms; ``auftrag`` ist schon geprueft und geht so hinaus, wie es ist."""
    rumpf: dict[str, Any] = {"thema": konzept_lesen.js_trim(auftrag.get("thema") or auftrag["titel"]), feld: auftrag,
                             "pfad": pfad, "name": _name_aus(pfad)}
    if marke is not None:
        rumpf["marke"] = marke
    return rumpf


def strich_rumpf_bauen(strich: dict, pfad: str, marke: str | None = None) -> dict:
    """Rumpf von ``POST /api/auftraege/strich``."""
    return _auftragsdatei_rumpf("strich", strich, pfad, marke)


def song_rumpf_bauen(song: dict, pfad: str, marke: str | None = None) -> dict:
    """Rumpf von ``POST /api/auftraege/song``."""
    return _auftragsdatei_rumpf("song", song, pfad, marke)


# --- Die vier Formen eines Konzepts -------------------------------------------------------------------------------

def _video_lesen(text: str) -> tuple[dict | None, str | None]:
    daten, satz = konzept_lesen.lesen(text)
    if daten is None:
        return None, satz or SATZ_KEIN_BLOCK
    satz = konzept_lesen.video_pruefen(daten)
    return (None, satz) if satz else (daten, None)


def _kurzvideo_lesen(text: str) -> tuple[dict | None, str | None]:
    kurzvideo, satz = kurzvideo_lesen.lesen(text, konzept_lesen)
    if kurzvideo is None:
        return None, satz or SATZ_KEIN_BLOCK_KURZVIDEO
    saetze = kurzvideo_lesen.pruefen(kurzvideo)
    return (None, saetze[0]) if saetze else (kurzvideo, None)


def _strich_lesen(text: str) -> tuple[dict | None, str | None]:
    strich, satz = strich_lesen.lesen(text, konzept_lesen)
    if strich is None:
        return None, satz or SATZ_KEIN_BLOCK_STRICH
    saetze = strich_lesen.pruefen(strich)
    return (None, saetze[0]) if saetze else (strich, None)


def _song_lesen(text: str) -> tuple[dict | None, str | None]:
    song, satz = song_lesen.lesen(text, konzept_lesen)
    if song is None:
        return None, satz or SATZ_KEIN_BLOCK_SONG
    saetze = song_lesen.pruefen(song)
    return (None, saetze[0]) if saetze else (song, None)


@dataclass(frozen=True)
class Form:
    """Worin sich die Werkzeuge unterscheiden; Pfad, Datei, Zeitbudget und Antwort sind gemeinsam."""

    annahme_pfad: str
    lesen: Callable[[str], tuple[dict | None, str | None]]       # Text der Seite -> (gepruefte Daten, None) | (None, Satz)
    konzept: Callable[[dict], dict]                              # Daten -> das Konzept darin
    rumpf: Callable[[dict, str, str | None], dict]               # (Konzept, pfad, marke) -> Rumpf fuer Sales
    protokoll: str = ""                                          # Zusatz vor "marke=" in der Protokollzeile


VIDEO = Form(ANNAHME_PFAD, _video_lesen, lambda daten: daten["video"], rumpf_bauen)
KURZVIDEO = Form(ANNAHME_PFAD_KURZVIDEO, _kurzvideo_lesen, lambda daten: daten, kurzvideo_rumpf_bauen, "form=kurzvideo ")
STRICH = Form(ANNAHME_PFAD_STRICH, _strich_lesen, lambda daten: daten, strich_rumpf_bauen, "form=strich ")
SONG = Form(ANNAHME_PFAD_SONG, _song_lesen, lambda daten: daten, song_rumpf_bauen, "form=song ")


# --- HTTP zu Sales -----------------------------------------------------------------------------------------

HttpSenden = Callable[[str, dict, bytes, float], tuple[int, bytes]]


def http_senden(url: str, kopf: dict, rumpf: bytes, zeitlimit: float) -> tuple[int, bytes]:
    """Ein POST ohne Wiederholen, EIN Zeitbudget ``zeitlimit`` ab Aufruf fuer Verbinden, Senden, Antwortkopf und
    Antwortkoerper zusammen. NichtVerbunden: keine Verbindung (nichts gesendet). Unklar: Verbindung stand, aber die
    Antwort kam nicht vollstaendig binnen des Budgets, oder Abbruch. Ein vollstaendig empfangener Koerper wird nie
    verworfen: Vollstaendigkeit wird vor jedem weiteren Lesen geprueft. Ein Wachhund trennt die Verbindung zur Frist,
    damit auch tropfende Kopfzeilen das Budget nicht dehnen. Gelesen werden hoechstens ``ANTWORT_MAX + 1`` Byte
    (mehr deutet ``antwort_deuten`` als unerwartet)."""
    teile = urllib.parse.urlsplit(url)
    frist = time.monotonic() + zeitlimit
    klasse = http.client.HTTPSConnection if teile.scheme == "https" else http.client.HTTPConnection
    verbindung = klasse(teile.hostname, teile.port, timeout=zeitlimit)
    wachhund: threading.Timer | None = None
    try:
        try:
            verbindung.connect()
        except OSError:
            raise NichtVerbunden() from None
        sock = verbindung.sock           # bleibt gueltig, auch wenn http.client die Verbindung nach der Antwort abgibt

        def rest() -> float:
            r = frist - time.monotonic()
            if r <= 0:
                raise TimeoutError()
            return r

        def trennen() -> None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        vor_senden = frist - time.monotonic()
        if vor_senden <= 0:
            raise NichtVerbunden()       # das Verbinden hat das Budget verbraucht; gesendet wurde nichts
        wachhund = threading.Timer(vor_senden, trennen)
        wachhund.daemon = True
        wachhund.start()
        try:
            sock.settimeout(rest())
            verbindung.request("POST", teile.path or "/", body=rumpf, headers=kopf)
            sock.settimeout(rest())
            antwort = verbindung.getresponse()
            stuecke: list[bytes] = []
            n = 0
            while n <= ANTWORT_MAX and not (antwort.isclosed() or antwort.length == 0):
                sock.settimeout(rest())
                stueck = antwort.read1(ANTWORT_MAX + 1 - n)
                if not stueck:
                    break
                stuecke.append(stueck)
                n += len(stueck)
            return antwort.status, b"".join(stuecke)
        except (OSError, http.client.HTTPException):
            raise Unklar() from None
    finally:
        if wachhund is not None:
            wachhund.cancel()
        verbindung.close()


_WEG = {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}


def satz_saeubern(s: object) -> str | None:
    """Satz von Sales fuer das Modell: Steuer-, Format- (Bidi, unsichtbare) und Trennzeichen raus, Leerraum zu einem
    Leerzeichen, hoechstens SATZ_VON_SALES_MAX Zeichen. None, wenn nichts Lesbares bleibt."""
    if not isinstance(s, str):
        return None
    sauber = "".join(" " if z.isspace() else z for z in s if z.isspace() or unicodedata.category(z) not in _WEG)
    sauber = " ".join(sauber.split())[:SATZ_VON_SALES_MAX].strip()
    return sauber or None


def link_gueltig(link: object, anzeige: Ursprung | None) -> bool:
    """http(s)-Adresse, hoechstens LINK_MAX Zeichen, nur druckbares ASCII, ohne Zugangsdaten; ist die passende
    Anzeige-Adresse gesetzt (MARKETING_ANZEIGE_URL bzw. SALES_UI_ANZEIGE_URL), muss der Ursprung genau dorthin
    zeigen."""
    if not isinstance(link, str) or not 0 < len(link) <= LINK_MAX or not all("!" <= z <= "~" for z in link):
        return False
    teile = urllib.parse.urlsplit(link)
    try:
        ursprung = _ursprung(teile)
    except ValueError:
        return False
    if teile.scheme not in ("http", "https") or not teile.hostname or teile.username or teile.password:
        return False
    return anzeige is None or ursprung == anzeige


def hinweis_bilden(firma: object, marke: str) -> str | None:
    """Satz fuer den Agenten, wenn das Konzept eine andere, nicht leere Marke nennt als die aktive ``marke``.
    Gleich heisst: ``firma`` getrimmt wie in der App und ohne Gross- und Kleinschreibung gleich ``marke``. Die
    Konzept-Marke ist freier Text: gesaeubert wie ein Satz von Sales und auf MARKE_IM_HINWEIS_MAX Zeichen gekuerzt."""
    if not isinstance(firma, str):
        return None
    getrimmt = konzept_lesen.js_trim(firma)
    if not getrimmt or getrimmt.lower() == marke:
        return None
    alt = satz_saeubern(getrimmt)
    if alt is None:
        return None
    return SATZ_MARKE_GEWECHSELT.format(alt=alt[:MARKE_IM_HINWEIS_MAX].rstrip(), neu=marke)


def antwort_deuten(status: int, daten: bytes, anzeige: Ursprung | None = None,
                   marketing: Ursprung | None = None) -> tuple[dict, str]:
    """-> (Ergebnis fuer den Agenten, Ergebnis fuers Protokoll). ``anzeige``: Ursprung der Sales-Oberflaeche (nur fuer
    das uebergangsweise "vorbereitet"); ``marketing``: Ursprung der Marketing-Oberflaeche (Links bei "angelegt" und
    beim Doppelschutz 409)."""
    j: object = None
    if len(daten) <= ANTWORT_MAX:
        try:
            j = json.loads(daten.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            j = None
    if status == 200:
        if (isinstance(j, dict) and j.get("status") == "angelegt"
                and isinstance(j.get("auftrag"), str) and _VORGANG.fullmatch(j["auftrag"])):
            ergebnis = {"status": "angelegt", "auftrag": j["auftrag"]}
            if marke_gueltig(j.get("marke")):           # ein aelteres Sales schickt keine Marke
                ergebnis["marke"] = j["marke"]
            if link_gueltig(j.get("link"), marketing):
                ergebnis["link"] = j["link"]
            return ergebnis, f"angelegt {j['auftrag']}"
        if (isinstance(j, dict) and j.get("status") == "vorbereitet"
                and isinstance(j.get("vorgang"), str) and _VORGANG.fullmatch(j["vorgang"])
                and link_gueltig(j.get("link"), anzeige)):
            return ({"status": "vorbereitet", "vorgang": j["vorgang"], "link": j["link"]},
                    f"vorbereitet {j['vorgang']}")
        return {"fehler": SATZ_UNERWARTET}, "fehler unerwartet 200"
    if status == 401:
        return {"fehler": SATZ_SALES_401}, "fehler sales 401"
    if status == 503 and isinstance(j, dict) and isinstance(j.get("fehler"), str):
        # Stoerung in Sales: vor dem Eintrag ("noch nicht eingerichtet") ist nichts gespeichert; danach bleibt die
        # Uebergabe offen und Sales holt sie von selbst nach. Der Satz von Sales sagt, was gilt.
        return {"fehler": satz_saeubern(j["fehler"]) or SATZ_NICHT_BEREIT}, "fehler sales 503"
    if status in _SALES_ABLEHNUNG:
        satz = satz_saeubern(j.get("fehler")) if isinstance(j, dict) else None
        if status == 429 and satz in _SAETZE_TAGESGRENZE:
            return {"fehler": SATZ_TAGESGRENZE}, "fehler sales 429 tagesgrenze"
        ergebnis = {"fehler": satz or SATZ_ABGELEHNT}
        if status == 409 and isinstance(j, dict) and link_gueltig(j.get("link"), marketing):
            ergebnis["link"] = j["link"]                 # Doppelschutz: Link auf den laufenden Auftrag
        return ergebnis, f"fehler sales {status}"
    return {"fehler": SATZ_UNERWARTET}, f"fehler unerwartet {status}"


# --- Der Dienst ----------------------------------------------------------------------------------------------

class Dienst:
    def __init__(self, e: Einstellungen, senden: HttpSenden = http_senden, zeitlimit: float = ZEITLIMIT_S) -> None:
        self.e = e
        self.senden = senden
        self.zeitlimit = zeitlimit
        self.protokoll = logging.Logger("auftraege.uebergaben")      # nicht im globalen Register
        try:
            handler = logging.handlers.RotatingFileHandler(e.log_datei, maxBytes=1_000_000, backupCount=3,
                                                           encoding="utf-8")
        except OSError:
            raise StartFehler("Die Protokolldatei aus AUFTRAEGE_LOG lässt sich nicht öffnen.") from None
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        self.protokoll.addHandler(handler)

    def schliessen(self) -> None:
        for h in list(self.protokoll.handlers):
            h.close()
            self.protokoll.removeHandler(h)

    def uebergeben(self, pfad: str, marke: str | None = None, form: Form = VIDEO) -> dict:
        lauf = {"gesendet": False}
        try:
            ergebnis, art = self._uebergeben(pfad, marke, form, lauf)
        except Exception as fehler:  # noqa: BLE001 - nie eine Ausnahme (mit Text) an den Agenten
            if lauf["gesendet"]:
                ergebnis, art = {"fehler": SATZ_INTERN_UNKLAR}, f"fehler intern unklar {type(fehler).__name__}"
            else:
                ergebnis, art = {"fehler": SATZ_INTERN}, f"fehler intern {type(fehler).__name__}"
        zeigen = pfad[:300] if isinstance(pfad, str) else type(pfad).__name__
        # json.dumps: eine Zeile, ASCII. Die Marke nur als gueltiger Kurzname, sonst "-".
        self.protokoll.info("pfad=%s ergebnis=%s %smarke=%s", json.dumps(zeigen), art, form.protokoll,
                            marke if marke_gueltig(marke) else "-")
        return ergebnis

    def _uebergeben(self, pfad: str, marke: str | None, form: Form, lauf: dict) -> tuple[dict, str]:
        if marke is not None and not marke_gueltig(marke):        # vor dem Lesen der Datei
            return {"fehler": SATZ_MARKE_UNGUELTIG}, "fehler marke"
        teile, satz = pfad_pruefen(pfad)
        if satz:
            return {"fehler": satz}, "fehler pfad"
        roh, satz = datei_lesen(self.e.wissen, teile)
        if satz:
            return {"fehler": satz}, "fehler pfad" if satz == SATZ_PFAD_UNGUELTIG else "fehler datei"
        # Wie die App: UTF-8, kaputte Folgen als U+FFFD, BOM bleibt Teil des Textes.
        daten, satz = form.lesen(roh.decode("utf-8", errors="replace"))
        if satz:
            return {"fehler": satz}, "fehler konzept"
        if _hat_nul(daten):
            return {"fehler": SATZ_NUL}, "fehler zeichen"
        konzept = form.konzept(daten)
        try:
            rumpf = json.dumps(form.rumpf(konzept, pfad, marke), ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError:
            return {"fehler": SATZ_ZEICHEN}, "fehler zeichen"
        if len(rumpf) > RUMPF_MAX:
            return {"fehler": SATZ_RUMPF_GROSS}, "fehler zu_gross"
        kopf = {"Authorization": f"Bearer {self.e.sales_schluessel}", "Content-Type": "application/json; charset=utf-8",
                "Accept": "application/json"}
        lauf["gesendet"] = True              # ab hier koennte Sales etwas vorbereitet haben
        try:
            status, antwort = self.senden(self.e.sales_url + form.annahme_pfad, kopf, rumpf, self.zeitlimit)
        except NichtVerbunden:
            return {"fehler": SATZ_NICHT_ERREICHBAR}, "fehler nicht_erreichbar"
        except Unklar:
            return {"fehler": SATZ_UNKLAR_ZEIT}, "fehler unklar"
        ergebnis, art = antwort_deuten(status, antwort, self.e.sales_anzeige, self.e.marketing_anzeige)
        if marke is not None and ergebnis.get("status") == "angelegt":
            hinweis = hinweis_bilden(konzept.get("firma"), marke)
            if hinweis:
                ergebnis["hinweis"] = hinweis
        return ergebnis, art


# --- Zugang am MCP-Endpunkt ------------------------------------------------------------------------------------

class Zugangswache:
    """ASGI-Huelle: ausser ``GET /health`` braucht jede Anfrage ``Authorization: Bearer <Dienstschluessel>``."""

    def __init__(self, app: Any, zugang: str) -> None:
        self.app = app
        self._erwartet = zugang.encode("ascii")

    def _erlaubt(self, kopfzeilen: list) -> bool:
        werte = [v for k, v in kopfzeilen if k.lower() == b"authorization"]
        if len(werte) != 1:
            return False
        art, _, token = werte[0].partition(b" ")
        return art.lower() == b"bearer" and hmac.compare_digest(token.strip(), self._erwartet)

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            offen = scope.get("path") == "/health" and scope.get("method") == "GET"
            if not offen and not self._erlaubt(scope.get("headers") or []):
                from starlette.responses import JSONResponse
                antwort = JSONResponse({"fehler": "Nicht berechtigt."}, status_code=401,
                                       headers={"WWW-Authenticate": "Bearer"})
                await antwort(scope, receive, send)
                return
        elif scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        await self.app(scope, receive, send)


def im_thread(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Synchrones Werkzeug als async-Huelle im Arbeiter-Thread (Muster werkzeuge/server.py)."""
    import anyio

    @functools.wraps(fn)
    async def huelle(**kwargs: Any) -> Any:
        return await anyio.to_thread.run_sync(functools.partial(fn, **kwargs))

    return huelle


class Aufbau(NamedTuple):
    mcp: Any
    app: Any
    dienst: Dienst


def bauen(umgebung: Mapping[str, str] = os.environ, *, senden: HttpSenden = http_senden,
          zeitlimit: float = ZEITLIMIT_S) -> Aufbau:
    """Server mit genau vier Werkzeugen. StartFehler, wenn eine Einstellung oder Schluesseldatei fehlt."""
    from mcp.server.fastmcp import FastMCP
    from starlette.responses import JSONResponse

    e = einstellungen_aus(umgebung)
    dienst = Dienst(e, senden, zeitlimit)

    def video_auftrag_aus_konzept(
        pfad: Annotated[str, Field(description="Pfad der Konzeptdatei im Arbeitsordner, z. B. "
                                               "knowledge/Konzepte/Name.html")],
        marke: Annotated[str | None, Field(description=BESCHREIBUNG_MARKE)] = None,
    ) -> dict:
        return dienst.uebergeben(pfad, marke)

    def kurzvideo_auftrag_aus_konzept(
        pfad: Annotated[str, Field(description="Pfad der Konzeptdatei im Arbeitsordner, z. B. "
                                               "knowledge/Konzepte/Name.html")],
        marke: Annotated[str | None, Field(description=BESCHREIBUNG_MARKE_KURZVIDEO)] = None,
    ) -> dict:
        return dienst.uebergeben(pfad, marke, KURZVIDEO)

    def strich_auftrag_aus_konzept(
        pfad: Annotated[str, Field(description="Pfad der Seite im Arbeitsordner, z. B. "
                                               "knowledge/Konzepte/Strich/Name.html")],
        marke: Annotated[str | None, Field(description=BESCHREIBUNG_MARKE_KURZVIDEO)] = None,
    ) -> dict:
        return dienst.uebergeben(pfad, marke, STRICH)

    def song_auftrag_aus_konzept(
        pfad: Annotated[str, Field(description="Pfad der Seite im Arbeitsordner, z. B. "
                                               "knowledge/Konzepte/Song/Name.html")],
        marke: Annotated[str | None, Field(description=BESCHREIBUNG_MARKE_KURZVIDEO)] = None,
    ) -> dict:
        return dienst.uebergeben(pfad, marke, SONG)

    mcp = FastMCP("rowboat-auftraege", host=HOST, port=e.port, log_level="WARNING",
                  stateless_http=True, json_response=True, streamable_http_path="/mcp")
    mcp.tool(name=WERKZEUG, description=BESCHREIBUNG.format(laden=e.laden_anzeige))(im_thread(video_auftrag_aus_konzept))
    mcp.tool(name=WERKZEUG_KURZVIDEO, description=BESCHREIBUNG_KURZVIDEO.format(laden=e.laden_anzeige))(
        im_thread(kurzvideo_auftrag_aus_konzept))
    mcp.tool(name=WERKZEUG_STRICH, description=BESCHREIBUNG_STRICH.format(laden=e.laden_anzeige))(
        im_thread(strich_auftrag_aus_konzept))
    mcp.tool(name=WERKZEUG_SONG, description=BESCHREIBUNG_SONG.format(laden=e.laden_anzeige))(
        im_thread(song_auftrag_aus_konzept))

    @mcp.custom_route("/health", methods=["GET"])
    async def _gesund(_request):  # noqa: ANN001
        return JSONResponse({"status": "ok"})

    return Aufbau(mcp, Zugangswache(mcp.streamable_http_app(), e.zugang), dienst)


def main() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False
    try:
        aufbau = bauen(os.environ)
    except StartFehler as e:
        log.error("rowboat-auftraege startet nicht: %s", e)
        sys.exit(2)
    import uvicorn

    log.info("rowboat-auftraege: %s:%d/mcp", HOST, aufbau.mcp.settings.port)
    uvicorn.run(aufbau.app, host=HOST, port=aufbau.mcp.settings.port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
