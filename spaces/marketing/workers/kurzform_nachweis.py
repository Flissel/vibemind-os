"""Nachweis fuer Reels aus Motiven (Stufe C, 23.12.2026): ein Befehl baut auf diesem Rechner ein echtes Reel durch die
ganze Strecke und schreibt einen Bericht.

    python -m spaces.marketing.workers.kurzform_nachweis --konzept <datei> --ziel <ordner> [--stimme <name>]
        [--pg-bin <ordner>] [--speicher-min-gb 6] [--speicher-lauf-gb 3] [--frist-min 180] [--ohne-bild-neu]

Ablauf: Vorpruefung (bricht vor dem Start ab, ohne etwas anzulegen) -> Wegwerf-Postgres in `<ziel>/pg` mit `KETTE` ->
Marketing-API im eigenen Prozess (nur 127.0.0.1, eigene Zufallsschluessel, nie eine .env) -> Auftrag der Firma `probe`
mit dem Konzept -> Bild-Arbeiter (nur Motive) und Werkbank-Arbeiter in eigenen Faeden -> warten auf das Video ->
Video, Ton, Pruefung (P1 bis P4), Standbilder und Motivbilder ins Ziel -> mit "Bild neu" (ueber die Pult-Route wie die
Seite) dasselbe noch einmal fuer die zweite Fassung, mit Pruefung des Neubaus -> aufraeumen (Faeden, API, eigene
Kindprozesse per PID, Render-Spiegel im Repository, Wegwerf-Postgres), auch bei Fehler, Frist und Strg+C.

Ein Netzwaechter laesst nur 127.0.0.1, ::1 und localhost zu. Die Bilderzeugung und den Sprech-Dienst startet und
stoppt der Nachweis nie; er liest nur ihren Zustand. Gesprochen wird nur lokal (WERKBANK_STIMME_NUR_LOKAL=1).
Laeuft nach dem Ende noch ein eigener Faden, bekommt er nie die echte Datenbank: der Datenbankweg bleibt gesperrt,
Netzwaechter und Umgebung bleiben bis zum Prozessende. Ausgaben nennen nie Text des Konzepts, nie einen Schluessel und
keinen Pfad ausserhalb des Ziels."""
from __future__ import annotations

import argparse
import ctypes
import errno
import hashlib
import importlib
import ipaddress
import json
import logging
import os
import re
import secrets
import shutil
import socket
import stat
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from spaces.marketing.claw import bild_comfy, bild_messen, bild_prompt
from spaces.marketing.sync import _db
from spaces.marketing.tests.hilfen import wegwerf_pg
from spaces.marketing.tests.hilfen.wegwerf_pg import Wegwerf, wegwerf_postgres
from spaces.marketing.workers import (bild_worker, kurzvideo_lesen, video_rendern, video_stimme, video_zusammen,
                                      werkbank_ablage, werkbank_arbeiter, werkbank_kurzform)
from spaces.marketing.workers.bild_worker import MotivApi
from spaces.marketing.workers.kurzform_probe import SATZ_ADRESSE, SATZ_BEZAHLT, SATZ_DIENST, dienst_lokal, ton_ausziehen
from spaces.marketing.workers.video_pruefgroessen import video_pruefen
from spaces.marketing.workers.werkbank_api import WerkbankApi

LOG = logging.getLogger("kurzform_nachweis")

_HIER = Path(__file__).resolve()
_MARKETING = _HIER.parents[1]
REPO = next((p for p in _HIER.parents if (p / ".git").exists()), _HIER.parents[3])
_DB, _HILFEN = _MARKETING / "db", _MARKETING / "tests" / "hilfen"
# Wie test_migration_118/119/120 (Unterbau, 096 bis 120); dazu am Ende nur fuer den Nachweis die Stummel, die die
# Routen der Werkbank lesen und die die Kette nicht anlegt (tests/nachweis_unterbau.sql).
KETTE: list[Path] = [
    _HILFEN / "unterbau_112.sql", _HILFEN / "unterbau_117.sql",
    _DB / "096_auftragsbuch.sql", _DB / "098_auftragsbuch_video.sql", _DB / "099_video_werkbank.sql",
    _DB / "100_auftragsbuch_brain.sql", _DB / "101_auftragsbuch_empfang.sql", _DB / "102_video_hf_clips.sql",
    _DB / "106_video_text_selbst.sql", _DB / "112_video_selbstlauf.sql", _DB / "115_video_ton_neu.sql",
    _DB / "116_video_stimmwahl.sql", _DB / "117_video_setup.sql", _DB / "118_video_chat_und_fassungen.sql",
    _DB / "119_video_kurzform.sql", _DB / "120_video_motive.sql",
    _HIER.parent / "tests" / "nachweis_unterbau.sql",
]
# Ordner, in den der Renderer eine Szene ausserhalb des Projektordners spiegelt (video_rendern.szene_rendern); ein
# beendeter Faden raeumt seinen Spiegel nicht mehr weg, das tut der Nachweis am Ende.
RENDER_SPIEGEL = video_rendern.WERKBANK / "renders"

SATZ_KONZEPT = "Das Konzept ist nicht lesbar oder hat nicht Version 2."
SATZ_KONZEPT_IM_REPO = "Das Konzept liegt im Repository; der Nachweis liest es nur von außerhalb."
SATZ_ZIEL_IM_REPO = "Das Ziel liegt im Repository. Abbruch vor dem Start."
SATZ_SPEICHER = "Zu wenig freier Speicher ({frei:.1f} GB, verlangt {min} GB). Abbruch vor dem Start."
SATZ_RENDERT = "Auf diesem Rechner läuft gerade ein Render. Abbruch vor dem Start."
SATZ_BILDER_AUS = "Die Bilderzeugung antwortet nicht; der Nachweis startet sie nicht. Abbruch vor dem Start."
SATZ_BILDER_BELEGT = "Die Bilderzeugung hat noch Aufträge in ihrer Schlange. Abbruch vor dem Start."
SATZ_ZEIT = "Der Nachweis ist in {min} Minuten nicht fertig geworden."
SATZ_NETZ = "Verbindung nach außen verweigert: {ziel}"
# Zusaetzlich zum Brief (gleiche Form, keine Pfade, kein Text des Konzepts):
SATZ_KONZEPT_PRUEFUNG = "Das Konzept besteht die Prüfung der Werkbank nicht. Abbruch vor dem Start."
SATZ_OHNE_MOTIV = "Das Konzept nennt kein Motiv; der Nachweis braucht mindestens eines. Abbruch vor dem Start."
SATZ_KONZEPT_DATEI = ("Das Konzept nennt ein Bild aus einer Datei; der Nachweis baut nur Motive, Avatar und Folien. "
                      "Abbruch vor dem Start.")
SATZ_ZIEL_BELEGT = "Das Ziel ist nicht leer; der Nachweis schreibt nur in ein leeres Ziel. Abbruch vor dem Start."
SATZ_PG = "Kein Postgres-Programmordner (--pg-bin oder MARKETING_TEST_PG_BIN). Abbruch vor dem Start."
SATZ_SPEICHER_LAUF = "Zu wenig freier Speicher ({frei:.1f} GB, verlangt {min} GB). Der Nachweis hält an."
SATZ_VIDEO_FEHLER = "Das Video ließ sich nicht zusammenfügen; der Grund steht am Auftrag."
SATZ_AUFGEGEBEN = "Die Werkbank hat das Reel oder eine Szene aufgegeben. Der Nachweis hält an."
SATZ_AUFTRAG_STAND = "Der Auftrag hat die Werkbank unerwartet verlassen. Der Nachweis hält an."
SATZ_FEHLERFOLGE = "Ein Arbeiter meldete {n}-mal hintereinander einen Fehler. Der Nachweis hält an."
SATZ_BILD_NEU_ABGELEHNT = "Die Werkbank nahm „Bild neu“ nicht an."
SATZ_SCHLUESSEL = "Die API hält nicht die Schlüssel dieses Laufs. Abbruch."
SATZ_FESTGEHALTEN = ("Ein Faden des Nachweises lief nach dem Ende noch; Datenbankweg, Netzwächter und Umgebung bleiben "
                     "bis zum Prozessende gesperrt.")
SATZ_DB_GESPERRT = "Der Datenbankweg des Nachweises ist gesperrt."
SATZ_BILD_LAEUFT_WEITER = ("Hinweis: Ein Bildauftrag, der bei einem Abbruch schon bei der Bilderzeugung lag, wird nicht "
                           "abgebrochen und läuft dort zu Ende.")
SATZ_LOG_FEHLER = "Fehler in einem Teil des Nachweises"

FIRMA = "probe"                 # Mandant des Nachweis-Auftrags (wie reel119)
LADEN = "nachweis"
VON = "kurzform-nachweis"       # Pult-Feld von
MARKE = {"akzent": "#2f6f4f", "schrift_anzeige": "", "schrift_text": ""}
LOKAL = ("127.0.0.1", "::1", "localhost")
WARTEN_TAKT_S = 10
BILD_PAUSE_S = 5
STANDBILD_VERSATZ_S = 0.4
FADEN_FRIST_S = 30              # so lange duerfen die Faeden nach dem Stoppsignal ihren Schritt noch beenden
SERVER_FRIST_S = 30
PSQL_ZEITLIMIT_S = 120
FEHLER_FOLGE_MAX = 5
AUFTRAG_STAENDE = ("in_arbeit", "werkbank", "erzeugt", "wartet_freigabe")   # erwartete Staende waehrend des Laufs
# Bestehende Variablennamen, die waehrend des Laufs fehlen: der direkte Schluessel der bezahlten Stimme und ihr Schalter.
OHNE_UMGEBUNG = ("ELEVENLABS_API_KEY", "WERKBANK_STIMME")
_LOGGER = ("kurzform_nachweis", "werkbank_arbeiter", "bild_worker", "video_zusammen", "video_stimme")
_AID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_NAMEN = {"p1": "P1 Wortanfang am Ton", "p2": "P2 Satzende ausgeklungen",
          "p3": "P3 kein Untertitel ueber dem naechsten Bild", "p4": "P4 Luft zwischen zwei Saetzen"}


class NachweisAbbruch(Exception):
    """Abbruch vor dem Start; der Text ist ein kurzer Satz ohne Pfad und ohne Text des Konzepts."""


class NachweisGescheitert(Exception):
    """Der Nachweis lief, kam aber nicht ans Ziel (Frist, Speicher, Video); kurzer Satz ohne Pfad."""


# --- Messungen (nur lesend) -------------------------------------------------------------------------------------------

class _Speicherstand(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def freier_speicher_gb() -> float:
    """Freier Speicher in GB (Windows, GlobalMemoryStatusEx): der kleinere Wert aus freiem Arbeitsspeicher und frei
    zugesichertem Speicher; beides kann den Rechner zum Stehen bringen."""
    stand = _Speicherstand()
    stand.dwLength = ctypes.sizeof(_Speicherstand)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stand)):     # type: ignore[attr-defined]
        raise OSError("GlobalMemoryStatusEx")
    return min(stand.ullAvailPhys, stand.ullAvailPageFile) / 1024 ** 3


def rendert_gerade() -> bool:
    """Laeuft auf diesem Rechner ein ffmpeg? Unklar (tasklist fehlt oder scheitert) zaehlt als ja."""
    try:
        r = subprocess.run(["tasklist", "/FO", "CSV", "/NH", "/FI", "IMAGENAME eq ffmpeg.exe"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return True
    if r.returncode != 0:
        return True
    return any(z.strip().lower().startswith('"ffmpeg.exe"') for z in (r.stdout or "").splitlines())


def bilderzeugung_frei(url: str) -> bool | None:
    """GET {url}/queue, nur lesend. None = keine (lesbare) Antwort; True = beide Listen der Schlange sind leer."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url.rstrip("/") + "/queue", method="GET"),
                                    timeout=5) as r:
            daten = json.loads(r.read() or b"{}")
    except (OSError, ValueError):
        return None
    if not isinstance(daten, dict):
        return None
    return not daten.get("queue_running") and not daten.get("queue_pending")


# --- Vorpruefung --------------------------------------------------------------------------------------------------------

def _in_git_arbeitsbaum(pfad: Path) -> bool:
    """Liegt `pfad` (auch ein noch nicht vorhandener) in irgendeinem git-Arbeitsbaum (ein `.git` darueber)?"""
    p = Path(pfad).resolve()
    return any((d / ".git").exists() for d in (p, *p.parents))


def _im_repo(pfad: Path) -> bool:
    return Path(pfad).resolve().is_relative_to(REPO.resolve()) or _in_git_arbeitsbaum(pfad)


def _bild_aus_datei(konzept: dict) -> bool:
    """Nennt ein Bild des Konzepts (Abschnitt oder `weitere`) eine `datei`? Ohne Bildordner (WERKBANK_BILD_WURZELN
    leer) gibt die Kurzform ein solches Reel auf (werkbank_kurzform._datei_fehler). Ohne `datei` baut sie: Motive
    (`bild`/`clip` mit `motiv`), Avatar und Folien."""
    for a in konzept.get("abschnitte") or []:
        if not isinstance(a, dict):
            continue
        for b in (a, *(a.get("weitere") or [])):
            if isinstance(b, dict) and "datei" in b:
                return True
    return False


def vorpruefen(konzept: Path, ziel: Path, speicher_min: float, *, speicher=None, render=None, bilder=None,
               stimme_bereit=None) -> dict:
    """In dieser Reihenfolge: Konzept ausserhalb jedes git-Arbeitsbaums, lesbar, Version 2, besteht die Pruefung der
    Werkbank, nennt ein Motiv und kein Bild aus einer Datei; Ziel ausserhalb jedes git-Arbeitsbaums und leer; bezahlte
    Stimme nicht direkt eingestellt; Sprech-Dienst auf diesem Rechner und bereit; Bilderzeugung auf diesem Rechner,
    antwortet und ist frei; kein Render; genug Speicher. Der erste Fund wirft NachweisAbbruch. Rueckgabe: das Konzept.
    Legt nichts an. Die Vorgaben der Messungen werden erst beim Aufruf nachgeschlagen."""
    speicher = speicher or freier_speicher_gb
    render = render or rendert_gerade
    bilder = bilder or bilderzeugung_frei
    stimme_bereit = stimme_bereit or video_stimme.stimme_bereit
    if _im_repo(konzept):
        raise NachweisAbbruch(SATZ_KONZEPT_IM_REPO)
    try:
        roh = json.loads(Path(konzept).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise NachweisAbbruch(SATZ_KONZEPT) from None
    if not isinstance(roh, dict) or roh.get("version") != kurzvideo_lesen.VERSION or isinstance(roh.get("version"), bool):
        raise NachweisAbbruch(SATZ_KONZEPT)
    if kurzvideo_lesen.pruefen(roh):
        raise NachweisAbbruch(SATZ_KONZEPT_PRUEFUNG)
    if not werkbank_kurzform.motive_aus(roh):
        raise NachweisAbbruch(SATZ_OHNE_MOTIV)
    if _bild_aus_datei(roh):
        raise NachweisAbbruch(SATZ_KONZEPT_DATEI)
    if _im_repo(ziel):
        raise NachweisAbbruch(SATZ_ZIEL_IM_REPO)
    if Path(ziel).exists() and (not Path(ziel).is_dir() or any(Path(ziel).iterdir())):
        raise NachweisAbbruch(SATZ_ZIEL_BELEGT)
    if video_stimme.direkt_elevenlabs():
        raise NachweisAbbruch(SATZ_BEZAHLT)
    if not dienst_lokal(video_stimme.DIENST):
        raise NachweisAbbruch(SATZ_ADRESSE)
    if not stimme_bereit(video_stimme.DIENST):
        raise NachweisAbbruch(SATZ_DIENST)
    if not dienst_lokal(bild_comfy.URL):          # eine ferne Bilderzeugung wird nicht einmal gefragt
        raise NachweisAbbruch(SATZ_BILDER_AUS)
    frei_bilder = bilder(bild_comfy.URL)
    if frei_bilder is None:
        raise NachweisAbbruch(SATZ_BILDER_AUS)
    if not frei_bilder:
        raise NachweisAbbruch(SATZ_BILDER_BELEGT)
    if render():
        raise NachweisAbbruch(SATZ_RENDERT)
    frei = speicher()
    if frei < speicher_min:
        raise NachweisAbbruch(SATZ_SPEICHER.format(frei=frei, min=f"{speicher_min:g}"))
    return roh


# --- Umgebung, Netz, Datenbankweg -----------------------------------------------------------------------------------

def _server_schluessel() -> tuple[str, ...]:
    """server._ENV_KEYS, ohne api.server zu importieren (der Import liest die Schluessel aus der Umgebung)."""
    text = (_MARKETING / "api" / "server.py").read_text(encoding="utf-8")
    kopf = text.split("_ENV_KEYS = (", 1)[1].split(")", 1)[0]
    return tuple(t.strip().strip('"') for t in kopf.replace("\n", " ").split(",") if t.strip())


def _schluessel_namen() -> tuple[str, ...]:
    return (*_server_schluessel(), "MARKETING_BILD_KEY")


def umgebung(ziel: Path, stimme: str = "") -> dict[str, str | None]:
    """Werte fuer os.environ waehrend des Laufs; None heisst: die Variable fehlt waehrend des Laufs.
    Jeder Schluessel der API (server._ENV_KEYS) und MARKETING_BILD_KEY zufaellig, die Ablagen im Ziel (auch die
    Firmen-Ablage, die /arbeit liest), keine Bildordner, nur lokale Stimme, keine Selbstpruefung der Bilder,
    MARKETING_STIMMEN nur die gewaehlte Stimme (oder nichts), kein Proxy fuer die eigenen Aufrufe, kein
    Kanal-Autostart. Es fehlen: der direkte Schluessel der bezahlten Stimme, ihr Schalter und jedes SUPABASE_*."""
    ziel = Path(ziel)
    werte: dict[str, str | None] = {k: secrets.token_hex(16) for k in _schluessel_namen()}
    werte.update({
        "LOCALAPPDATA": str(ziel / "lokal"),
        "MARKETING_BILD_ORDNER": str(ziel / "ablage"),
        "MARKETING_MEDIEN_ORDNER": str(ziel / "ablage"),
        "MARKETING_FIRMEN_ABLAGE": str(ziel / "firmen"),
        "WERKBANK_BILD_WURZELN": "",
        "WERKBANK_STIMME_NUR_LOKAL": "1",
        "BILD_SELBSTPRUEFUNG": "0",
        "MARKETING_STIMMEN": stimme,
        "MARKETING_AUTO_ENABLE_CHANNELS": "0",
        "NO_PROXY": "127.0.0.1,localhost,::1",
        "no_proxy": "127.0.0.1,localhost,::1",
    })
    for k in (*OHNE_UMGEBUNG, *(k for k in os.environ if k.upper().startswith("SUPABASE_"))):
        werte[k] = None
    return werte


def _lokal(host) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if not isinstance(host, str):
        return False
    h = host.strip("[]").lower()
    if h in LOKAL:
        return True
    try:
        return ipaddress.ip_address(h) in (ipaddress.ip_address("127.0.0.1"), ipaddress.ip_address("::1"))
    except ValueError:
        return False


def nur_lokales_netz() -> Callable[[], None]:
    """Ersetzt socket.socket.connect (und connect_ex), socket.create_connection, socket.getaddrinfo,
    socket.gethostbyname und socket.gethostbyname_ex: erreichbar und aufloesbar sind nur 127.0.0.1, ::1 und
    localhost, sonst ConnectionRefusedError(SATZ_NETZ). Gilt nur in diesem Prozess. Rueckgabe: stellt alles zurueck."""
    alt = {n: getattr(socket, n) for n in ("create_connection", "getaddrinfo", "gethostbyname", "gethostbyname_ex")}
    alt_connect, alt_ex = socket.socket.connect, socket.socket.connect_ex

    def pruefen(adresse) -> None:
        host = adresse[0] if isinstance(adresse, tuple) and adresse else adresse
        if not _lokal(host):
            raise ConnectionRefusedError(SATZ_NETZ.format(ziel=host))

    def connect(self, adresse):
        pruefen(adresse)
        return alt_connect(self, adresse)

    def connect_ex(self, adresse):               # wie das Original: Fehlercode statt Ausnahme
        try:
            pruefen(adresse)
        except ConnectionRefusedError as e:
            LOG.warning("%s", e)
            return errno.ECONNREFUSED
        return alt_ex(self, adresse)

    def create_connection(adresse, *a, **k):
        pruefen(adresse)
        return alt["create_connection"](adresse, *a, **k)

    def getaddrinfo(host, *a, **k):
        if host is not None and host != "" and not _lokal(host):
            raise ConnectionRefusedError(SATZ_NETZ.format(ziel=host))
        return alt["getaddrinfo"](host, *a, **k)

    def gethostbyname(host):
        pruefen(host)
        return alt["gethostbyname"](host)

    def gethostbyname_ex(host):
        pruefen(host)
        return alt["gethostbyname_ex"](host)

    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex
    socket.create_connection, socket.getaddrinfo = create_connection, getaddrinfo
    socket.gethostbyname, socket.gethostbyname_ex = gethostbyname, gethostbyname_ex

    def zurueck() -> None:
        socket.socket.connect, socket.socket.connect_ex = alt_connect, alt_ex
        for n, f in alt.items():
            setattr(socket, n, f)

    return zurueck


def psql_weg(w: Wegwerf, zeitlimit_s: float = PSQL_ZEITLIMIT_S) -> Callable[..., str]:
    """Ersatz fuer _db._run_psql gegen den Wegwerf-Postgres: SQL ueber stdin, Ausgabe wie dort (-tA), streng mit
    ON_ERROR_STOP; ein Fehler (auch das Zeitlimit) wird RuntimeError wie im Original. -X: keine psqlrc des Rechners."""
    def run_psql(sql: str, container: str | None = None, streng: bool = False) -> str:
        argv = [str(w.psql), "-X", "-h", "127.0.0.1", "-p", str(w.port), "-U", "postgres", "-d", "postgres"]
        if streng:
            argv += ["-v", "ON_ERROR_STOP=1"]
        argv += ["-tA", "-f", "-"]
        try:
            res = subprocess.run(argv, input=sql, capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", check=False, env=wegwerf_pg._umgebung(), timeout=zeitlimit_s)
        except subprocess.TimeoutExpired:
            raise RuntimeError("psql failed: Zeitlimit") from None
        if res.returncode != 0:
            raise RuntimeError(f"psql failed: {res.stderr.strip()[:500]}")
        return res.stdout
    return run_psql


def _db_gesperrt(*_a, **_k) -> str:
    """Datenbankweg nach dem Ende: jeder Aufruf scheitert, nie die echte Datenbank."""
    raise RuntimeError(SATZ_DB_GESPERRT)


def _sql_text(wert: str) -> str:
    return _db._sql_literal(wert)


def auftrag_anlegen(w: Wegwerf, konzept: dict, stimme: str) -> str:
    """Wie reel119 (test_migration_119): Video-Auftrag der Firma `probe`, in Arbeit mit Frist, Werk begonnen. Mit
    einer Stimme bekommt die Firma sie als Markenstimme (/arbeit nennt sie dann dem Werkbank-Arbeiter). Gibt die id."""
    eingabe = {"thema": konzept["thema"], "kurzvideo": konzept, "stimme": stimme or "standard"}
    marke = ""
    if stimme:
        marke = (f"INSERT INTO marketing.marken_spiegel (mandant, profil) VALUES ({_sql_text(FIRMA)}, "
                 f"{_sql_text(json.dumps({'werte': {'stimme': stimme}}))}::jsonb);\n")
    sql = (
        "DO $nachweis$\nDECLARE a uuid;\nBEGIN\n"
        f"  a := auftrag.anlegen('sales', 'marketing', {_sql_text(LADEN)}, {_sql_text(FIRMA)}, 'video', "
        f"{_sql_text(json.dumps(eingabe, ensure_ascii=False))}::jsonb);\n"
        "  UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' WHERE id = a;\n"
        "  IF marketing.video_werk_beginnen(a) IS NULL THEN RAISE EXCEPTION 'nachweis: kein Werk'; END IF;\n"
        "  PERFORM set_config('nachweis.auftrag', a::text, false);\n"
        "END $nachweis$;\n"
        f"{marke}"
        "SELECT current_setting('nachweis.auftrag');\n")
    aus = psql_weg(w)(sql, None, True).strip().splitlines()
    aid = aus[-1].strip() if aus else ""
    if not _AID.fullmatch(aid):
        raise RuntimeError("Der Auftrag liess sich nicht anlegen.")
    return aid


# --- Lauf: API und Arbeiter im eigenen Prozess ----------------------------------------------------------------------

@dataclass
class Lauf:
    api_url: str
    stoppen: threading.Event
    sprechen_zaehler: list[int]
    faeden: list[threading.Thread] = field(default_factory=list)
    bild_dauern: list[float] = field(default_factory=list)          # Sekunden je erzeugtem Bild
    szenen_dauern: list[tuple[int, str, float]] = field(default_factory=list)   # (Szene, sprechen|rendern, s)
    fehler_folge: dict[str, int] = field(default_factory=dict)      # Fehler hintereinander je Schleife
    festgehalten: bool = False                                      # ein Faden lief nach dem Ende noch


def _freier_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _gesund(url: str, frist_s: float = 60.0) -> None:
    ende = time.monotonic() + frist_s
    while time.monotonic() < ende:
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=2) as r:
                if r.status == 200:
                    return
        except (OSError, ValueError):
            pass
        time.sleep(0.2)
    raise NachweisGescheitert("Die Werkbank-API im Nachweis kam nicht hoch.")


def _eigene_kinder(ausser: set[int]) -> list:
    import psutil
    try:
        return [p for p in psutil.Process().children(recursive=True) if p.pid not in ausser]
    except psutil.Error:
        return []


def _kinder_beenden(kinder_vorher: set[int]) -> None:
    """Eigene, waehrend des Laufs entstandene Kindprozesse per PID beenden (ein Render, der noch laeuft), nie den
    Wegwerf-Postgres. Ein Prozess, der beim Nachsehen schon weg ist (jeder Datenbankaufruf der API ist ein kurzer
    psql-Kindprozess), wird uebersprungen."""
    import psutil
    for p in _eigene_kinder(kinder_vorher):
        try:
            if p.is_running() and p.name().lower() not in ("postgres.exe", "pg_ctl.exe"):
                LOG.warning("Eigener Kindprozess laeuft noch, wird beendet: %s", p.name())
                video_rendern._baum_beenden(p.pid)
        except (psutil.Error, OSError):
            continue


def _beenden(lauf: Lauf, server, server_faden: threading.Thread | None, kinder_vorher: set[int],
             frist_s: float = FADEN_FRIST_S, server_frist_s: float = SERVER_FRIST_S) -> list[str]:
    """Stoppsignal an die Arbeiter, die API soll enden (VOR dem Beenden der Kindprozesse), Faeden abwarten, eigene
    Kindprozesse beenden, API-Faden abwarten. Rueckgabe: Namen der Faeden, die danach noch laufen."""
    lauf.stoppen.set()
    if server is not None:
        server.should_exit = True
    ende = time.monotonic() + frist_s
    for f in list(lauf.faeden):
        f.join(timeout=max(0.1, ende - time.monotonic()))
    _kinder_beenden(kinder_vorher)
    if server_faden is not None:
        server_faden.join(timeout=server_frist_s)
    return [f.name for f in (*lauf.faeden, server_faden) if f is not None and f.is_alive()]


def _aufraeumer(lauf: Lauf, zustand: dict, kinder_vorher: set[int], wiederherstellen: Callable[[], None],
                zurueckstellen: bool, frist_s: float = FADEN_FRIST_S,
                server_frist_s: float = SERVER_FRIST_S) -> Callable[[], bool]:
    """Die Aufraeum-Funktion eines Laufs. Rueckgabe beim Aufruf: True, wenn kein eigener Faden mehr laeuft.
    Laeuft noch einer (oder scheitert das Beenden), bleibt alles gesperrt: _db._run_psql wirft, Netzwaechter und
    Umgebung bleiben, lauf.festgehalten wird gesetzt. Zurueckgestellt wird nur mit `zurueckstellen` (Tests); im
    Kommandozeilenweg endet der Prozess ohnehin, der Datenbankweg bleibt dort immer gesperrt."""
    def aufraeumen() -> bool:
        if zustand.get("fertig"):
            return bool(zustand.get("sauber"))
        zustand["fertig"] = True
        sauber = False
        try:
            lebend = _beenden(lauf, zustand.get("server"), zustand.get("faden"), kinder_vorher, frist_s,
                              server_frist_s)
            sauber = not lebend
            if lebend:
                LOG.warning("%s", SATZ_FESTGEHALTEN)
        finally:
            zustand["sauber"] = sauber
            if not sauber:
                lauf.festgehalten = True
            if sauber and zurueckstellen:
                wiederherstellen()
            else:
                _db._run_psql = _db_gesperrt
        return sauber
    return aufraeumen


def starten(w: Wegwerf, ziel: Path, stimme: str = "", *, zurueckstellen: bool = False
            ) -> tuple[Lauf, Callable[[], bool]]:
    """Umgebung setzen, Netzwaechter an, _db._run_psql auf den Wegwerf-Postgres, erst DANN api.server importieren,
    pruefen, dass die API die Schluessel dieses Laufs haelt, und sie in einem Faden auf 127.0.0.1 starten (wartet auf
    /api/health). Rueckgabe: der Lauf und die Aufraeum-Funktion (_aufraeumer); sie darf mehrmals gerufen werden."""
    neu = umgebung(ziel, stimme)
    vorher_env = {k: os.environ.get(k) for k in neu}
    kinder_vorher = {p.pid for p in _eigene_kinder(set())}
    for k, v in neu.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    zurueck_netz = nur_lokales_netz()
    alt_psql, alt_geladen = _db._run_psql, _db._config_loaded
    _db._run_psql, _db._config_loaded = psql_weg(w), True       # nie die .env, nie docker oder ssh
    lauf = Lauf(api_url="", stoppen=threading.Event(), sprechen_zaehler=[0])
    zustand: dict = {"server": None, "faden": None}

    def wiederherstellen() -> None:
        _db._run_psql, _db._config_loaded = alt_psql, alt_geladen
        zurueck_netz()
        for k, v in vorher_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    aufraeumen = _aufraeumer(lauf, zustand, kinder_vorher, wiederherstellen, zurueckstellen)
    try:
        for k in ("MARKETING_BILD_ORDNER", "LOCALAPPDATA", "MARKETING_FIRMEN_ABLAGE"):
            Path(str(neu[k])).mkdir(parents=True, exist_ok=True)
        import uvicorn
        server = importlib.import_module("spaces.marketing.api.server")
        if (getattr(server, "API_KEY", None) != neu["MARKETING_API_KEY"]
                or not set(getattr(server, "_ENV_KEYS", ())) <= set(neu)
                or any(os.environ.get(k) != neu[k] for k in _schluessel_namen())):
            raise NachweisGescheitert(SATZ_SCHLUESSEL)
        port = _freier_port()
        srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="warning",
                                            log_config=None, timeout_graceful_shutdown=10))
        faden = threading.Thread(target=srv.run, name="nachweis-api", daemon=True)
        zustand["server"], zustand["faden"] = srv, faden
        faden.start()
        lauf.api_url = f"http://127.0.0.1:{port}"
        _gesund(lauf.api_url)
    except BaseException:
        aufraeumen()
        raise
    return lauf, aufraeumen


def _pause(lauf: Lauf, schlafen):
    return schlafen if schlafen is not None else (lambda s: lauf.stoppen.wait(s))


def _folge(lauf: Lauf, schleife: str, fehler: bool) -> None:
    lauf.fehler_folge[schleife] = lauf.fehler_folge.get(schleife, 0) + 1 if fehler else 0


def bild_schleife(lauf: Lauf, comfy=None, prompt=None, messen=None, schlafen=None) -> None:
    """Der Bild-Arbeiter nur fuer Motive: motiv_durchlauf bis lauf.stoppen; nach "leer", einem voruebergehenden
    Ergebnis oder einem Fehler BILD_PAUSE_S Pause. Nie _dienste_bereit, nie dienste_starten, nie das Sprachmodell
    starten: die Bilderzeugung bleibt, wie sie ist. Fehler hintereinander zaehlen in lauf.fehler_folge["bild"]."""
    comfy = comfy if comfy is not None else bild_comfy
    prompt = prompt if prompt is not None else bild_prompt
    messen = messen if messen is not None else bild_messen
    pause = _pause(lauf, schlafen)
    api = MotivApi(lauf.api_url, os.environ.get("MARKETING_BILD_KEY", ""))
    while not lauf.stoppen.is_set():
        beginn = time.monotonic()
        try:
            erg = bild_worker.motiv_durchlauf(api, comfy, prompt, messen)
        except Exception as e:  # noqa: BLE001 - die Schleife lebt weiter, wie im Bild-Arbeiter
            LOG.warning("Bild-Schleife: %s", type(e).__name__)
            erg = "fehler"
        _folge(lauf, "bild", erg in ("fehler", "motiv_fehler"))
        if erg == "motiv_bild":
            lauf.bild_dauern.append(time.monotonic() - beginn)
            LOG.info("Bild aus Motiv fertig (%.0f s)", time.monotonic() - beginn)
        elif erg != "motiv_fehler":
            pause(BILD_PAUSE_S)


def _kein_modell(*_a, **_k):
    raise RuntimeError("Ein Reel fragt kein Modell (Nachweis).")


def _szene_aus_ordner(ordner) -> int:
    m = re.fullmatch(r"s(\d+)", Path(ordner).name)
    return int(m.group(1)) if m else 0


_VORGABE = object()


def werkbank_schleife(lauf: Lauf, sprechen=None, rendern=None, fertigstellen=None, marke=None, *,
                      stimme_bereit=_VORGABE, stimmen=_VORGABE, tageszaehler=_VORGABE, schlafen=None) -> None:
    """Der Werkbank-Arbeiter: werkbank_arbeiter.ein_durchlauf mit WerkbankApi(lauf.api_url, MARKETING_BILD_KEY) bis
    lauf.stoppen, dazwischen TAKT_S. fragen und kontext werfen (ein Reel fragt kein Modell). sprechen ist umwickelt
    und zaehlt in lauf.sprechen_zaehler; weil es damit nicht mehr das echte szene_sprechen ist, werden Bereitschaft
    des Sprech-Dienstes, Stimmnamen und Tageszaehler ausdruecklich uebergeben (Vorgaben wie im Betrieb). Marke neutral.
    "fehler" und Ausnahmen hintereinander zaehlen in lauf.fehler_folge["werkbank"]."""
    sprechen = sprechen if sprechen is not None else video_stimme.szene_sprechen
    rendern = rendern if rendern is not None else video_rendern.szene_rendern
    fertigstellen = fertigstellen if fertigstellen is not None else video_zusammen.fertigstellen
    marke = marke if marke is not None else (lambda _mandant: dict(MARKE))
    if stimme_bereit is _VORGABE:
        stimme_bereit = video_stimme.stimme_bereit
    if stimmen is _VORGABE:                   # wie im Betrieb (werkbank_arbeiter._Lauf mit echtem szene_sprechen)
        stimmen = video_stimme.bekannte_stimmen
    if tageszaehler is _VORGABE:              # Zaehler unter LOCALAPPDATA, also im Ziel
        tageszaehler = video_stimme.Tageszaehler()
    pause = _pause(lauf, schlafen)

    def gezaehlt(text, stimme, ordner, *a, **k):
        lauf.sprechen_zaehler[0] += 1
        beginn = time.monotonic()
        try:
            return sprechen(text, stimme, ordner, *a, **k)
        finally:
            lauf.szenen_dauern.append((_szene_aus_ordner(ordner), "sprechen", time.monotonic() - beginn))

    def gemessen(szene, *a, **k):
        beginn = time.monotonic()
        try:
            return rendern(szene, *a, **k)
        finally:
            nr = szene.get("nr") if isinstance(szene, dict) else None
            lauf.szenen_dauern.append((int(nr) if isinstance(nr, int) else 0, "rendern", time.monotonic() - beginn))

    api = WerkbankApi(lauf.api_url, os.environ.get("MARKETING_BILD_KEY", ""))
    zuletzt = None
    while not lauf.stoppen.is_set():
        try:
            erg = werkbank_arbeiter.ein_durchlauf(api, fragen=_kein_modell, kontext=_kein_modell, sprechen=gezaehlt,
                                                  rendern=gemessen, fertigstellen=fertigstellen, marke=marke,
                                                  stimme_bereit=stimme_bereit, tageszaehler=tageszaehler,
                                                  stimmen=stimmen)
            if erg != zuletzt or erg not in ("wartet", "leer"):     # gleiche Ruhezustaende nur einmal
                LOG.info("Werkbank-Durchlauf: %s", erg)
            zuletzt = erg
        except Exception as e:  # noqa: BLE001 - nichts darf die Schleife toeten (wie werkbank_arbeiter.main)
            LOG.warning("Werkbank-Schleife: %s", type(e).__name__)
            erg = zuletzt = "fehler"
        _folge(lauf, "werkbank", erg == "fehler")
        if lauf.stoppen.is_set():
            break
        pause(werkbank_arbeiter.TAKT_S)


# --- Warten, Standbilder, Bild neu -----------------------------------------------------------------------------------

def _protokoll(ziel: Path | None, zeile: str) -> None:
    if ziel is None:
        return
    Path(ziel).mkdir(parents=True, exist_ok=True)
    with open(Path(ziel) / "protokoll.txt", "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%H:%M:%S')} {zeile}\n")


def _status(psql, aid: str, bedingung_sql: str) -> dict | None:
    """Ein Blick auf Werk und Auftrag: erfuellt (die Bedingung ueber `w`), Stand des Auftrags, Gliederung, Fassung,
    Videofehler, aufgegeben (Gliederung oder eine Szene), Szenen und Motive je Stand. None, wenn es kein Werk gibt."""
    sql = (
        "SELECT json_build_object("
        f"'erfuellt', coalesce(({bedingung_sql}), false), "
        f"'auftrag', (SELECT a.stand FROM auftrag.auftraege a WHERE a.id = w.auftrag), "
        "'gliederung', w.gliederung_stand, 'fassung', w.video_fassung, "
        "'video_fehler', w.video_fehler IS NOT NULL, "
        "'aufgegeben', (w.gliederung_aufgegeben IS NOT NULL OR EXISTS (SELECT 1 FROM marketing.video_szenen s "
        "WHERE s.auftrag = w.auftrag AND s.aufgegeben IS NOT NULL)), "
        "'szenen', (SELECT string_agg(x.stand || ':' || x.n, ',') FROM (SELECT stand, count(*) n "
        "FROM marketing.video_szenen WHERE auftrag = w.auftrag GROUP BY stand ORDER BY stand) x), "
        "'motive', (SELECT string_agg(x.stand || ':' || x.n, ',') FROM (SELECT stand, count(*) n "
        "FROM marketing.video_motive WHERE auftrag = w.auftrag GROUP BY stand ORDER BY stand) x)"
        f") FROM marketing.video_werke w WHERE w.auftrag = '{aid}'::uuid;")
    aus = psql(sql, None, True).strip()
    return json.loads(aus) if aus else None


def warten_bis(w, aid: str, bedingung_sql: str, frist_s: float, schlafen=time.sleep, *, ziel: Path | None = None,
               speicher=None, speicher_min: float = 0.0, messungen: list | None = None, uhr=time.monotonic,
               frist_min: float | None = None, fehler_folge: Callable[[], int] | None = None) -> None:
    """Fragt alle WARTEN_TAKT_S, ob `bedingung_sql` (ein Wahrheitsausdruck ueber die Zeile `w` aus
    marketing.video_werke dieses Auftrags) gilt; misst dabei den freien Speicher und schreibt beides mit dem Stand des
    Werks nach ziel/protokoll.txt. Haelt frueh an (NachweisGescheitert): Video liess sich nicht zusammenfuegen,
    Reel oder Szene aufgegeben, Auftrag ausserhalb der Werkbank-Staende, FEHLER_FOLGE_MAX Fehler eines Arbeiters
    hintereinander, freier Speicher unter `speicher_min`; sonst nach der Frist (SATZ_ZEIT)."""
    if not _AID.fullmatch(aid):
        raise ValueError("Kennung des Auftrags")
    speicher = speicher or freier_speicher_gb
    fehler_folge = fehler_folge or (lambda: 0)
    psql = psql_weg(w)
    ende = uhr() + frist_s
    while True:
        frei = speicher()
        if messungen is not None:
            messungen.append(frei)
        s = _status(psql, aid, bedingung_sql)
        kurz = ("kein Werk" if s is None else
                f"{s.get('auftrag')}|{s.get('gliederung')}|{s.get('szenen') or ''}|{s.get('motive') or ''}|"
                f"{s.get('fassung')}|{'t' if s.get('video_fehler') else 'f'}")
        erfuellt = bool(s and s.get("erfuellt"))
        _protokoll(ziel, f"{'erfuellt' if erfuellt else 'wartet'}; frei {frei:.1f} GB; Stand {kurz}")
        if erfuellt:
            return
        if s is None or s.get("auftrag") not in AUFTRAG_STAENDE:
            raise NachweisGescheitert(SATZ_AUFTRAG_STAND)
        if s.get("video_fehler"):
            raise NachweisGescheitert(SATZ_VIDEO_FEHLER)
        if s.get("aufgegeben"):
            raise NachweisGescheitert(SATZ_AUFGEGEBEN)
        if fehler_folge() >= FEHLER_FOLGE_MAX:
            raise NachweisGescheitert(SATZ_FEHLERFOLGE.format(n=FEHLER_FOLGE_MAX))
        if frei < speicher_min:
            raise NachweisGescheitert(SATZ_SPEICHER_LAUF.format(frei=frei, min=f"{speicher_min:g}"))
        if uhr() >= ende:
            raise NachweisGescheitert(SATZ_ZEIT.format(min=f"{frist_min if frist_min is not None else frist_s / 60:g}"))
        schlafen(WARTEN_TAKT_S)


def standbilder(video: Path, ablaeufe: list[dict], ziel: Path, lauf=None) -> list[Path]:
    """Je Bildschritt ein Standbild STANDBILD_VERSATZ_S nach seinem Beginn (Szenenbeginn + Schrittbeginn; die Szenen
    liegen nacheinander, Laenge je Szene = ihr dauer_s) als ziel/standbilder/NN.jpg."""
    lauf = lauf if lauf is not None else video_rendern._lauf
    ordner = Path(ziel) / "standbilder"
    ordner.mkdir(parents=True, exist_ok=True)
    bilder, beginn, n = [], 0.0, 0
    for a in ablaeufe:
        for s in a.get("schritte") or []:
            n += 1
            t = beginn + float(s.get("start_s") or 0.0) + STANDBILD_VERSATZ_S
            aus = ordner / f"{n:02d}.jpg"
            args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-nostdin", "-ss", f"{t:.3f}", "-i",
                    str(video), "-frames:v", "1", "-q:v", "3", str(aus)]
            if lauf(args, 120, None, dict(os.environ)) == 0 and aus.is_file():
                bilder.append(aus)
        beginn += float(a.get("dauer_s") or 0.0)
    return bilder


def _laenge(video: Path) -> float:
    return float(video_rendern.pruefen(video)["dauer_s"])


def bild_neu(lauf: Lauf, aid: str, abschnitt: int, bild: int) -> None:
    """"Bild neu" wie die Seite: Pult-Route mit dem Pult-Schluessel und der Firma im Koerper."""
    url = f"{lauf.api_url}/api/pult/werkbank/{aid}/motiv/{int(abschnitt)}/{int(bild)}/neu"
    req = urllib.request.Request(url, method="POST", data=json.dumps({"mandant": FIRMA, "von": VON}).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    req.add_unredirected_header("X-Pult-Key", os.environ.get("MARKETING_PULT_KEY", ""))
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            antwort = json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise NachweisGescheitert(f"{SATZ_BILD_NEU_ABGELEHNT} (HTTP {e.code})") from None
    if not (isinstance(antwort, dict) and antwort.get("ok") is True):
        raise NachweisGescheitert(SATZ_BILD_NEU_ABGELEHNT)


# --- Render-Spiegel im Repository --------------------------------------------------------------------------------------

def _ist_link(p: Path) -> bool:
    try:
        st = os.lstat(p)
    except OSError:
        return True
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x400)   # Verknuepfung/Junction


def render_spiegel_stand(ordner: Path) -> set[str]:
    """Namen der `szene-*`-Ordner im Render-Spiegel vor dem Lauf."""
    try:
        return {p.name for p in Path(ordner).iterdir() if p.name.startswith("szene-")}
    except OSError:
        return set()


def _kennungen(wurzel: Path) -> set[str]:
    """sha256 aller Aufnahmen (*.wav) unter `wurzel`. Der Spiegel einer Szene enthaelt ihre Aufnahmen; dieselben
    Dateien behaelt der Werkbank-Arbeiter unter LOCALAPPDATA (werkbank_ablage.ton_sichern), also im Ziel."""
    kennungen = set()
    for p in Path(wurzel).rglob("*.wav") if Path(wurzel).is_dir() else []:
        try:
            if p.is_file() and not _ist_link(p):
                kennungen.add(hashlib.sha256(p.read_bytes()).hexdigest())
        except OSError:
            continue
    return kennungen


def render_spiegel_aufraeumen(ordner: Path, vorher: set[str], eigene: Path) -> tuple[int, int]:
    """Entfernt `szene-*`-Ordner im Render-Spiegel, die waehrend des Laufs entstanden sind UND aus diesem Lauf stammen
    (eine ihrer Aufnahmen gleicht einer Aufnahme unter `eigene`, LOCALAPPDATA im Ziel). Fremde neue Ordner (etwa ein
    Render einer anderen Sitzung) bleiben stehen und werden gezaehlt; ebenso ein eigener, dessen Ton nicht behalten
    wurde. Nie Verknuepfungen, nie Dateien. Rueckgabe: (entfernt, stehen gelassen)."""
    entfernt = fremd = 0
    eigen = None
    try:
        neue = [p for p in Path(ordner).iterdir() if p.name.startswith("szene-") and p.name not in vorher]
    except OSError:
        return 0, 0
    for p in neue:
        if _ist_link(p) or not p.is_dir():
            fremd += 1
            continue
        eigen = _kennungen(eigene) if eigen is None else eigen
        kennung = _kennungen(p)
        if kennung and kennung & eigen:
            shutil.rmtree(p, ignore_errors=True)
            entfernt += 0 if p.exists() else 1
        else:
            fremd += 1
    return entfernt, fremd


# --- Der Nachweis --------------------------------------------------------------------------------------------------

def _zeilen(psql, sql: str) -> list[dict]:
    aus = psql(f"SELECT coalesce(json_agg(t), '[]'::json) FROM ({sql}) t;", None, True).strip()
    return json.loads(aus or "[]")


def _bilder_der_szene(szene: dict | None) -> list[str]:
    bild = (szene or {}).get("bild")
    schritte = (bild.get("schritte") or []) if isinstance(bild, dict) else []
    return [s["datei"] for s in schritte if isinstance(s, dict) and isinstance(s.get("datei"), str)]


def _szene_des_abschnitts(stand: dict, abschnitt: int) -> dict | None:
    return next((s for s in stand.get("szenen") or [] if any(
        isinstance(v, dict) and v.get("nr") == abschnitt for v in s.get("vorgabe") or [])), None)


def _motiv(stand: dict, abschnitt: int, bild: int) -> dict | None:
    return next((m for m in stand.get("motive") or [] if m.get("abschnitt") == abschnitt and m.get("bild") == bild),
                None)


def _kennung(pfad: Path) -> str | None:
    try:
        return hashlib.sha256(Path(pfad).read_bytes()).hexdigest()
    except OSError:
        return None


def neubau_pruefen(vorher: dict, nachher: dict, abschnitt: int, bild: int, video_1: Path, video_2: Path,
                   sprechen_vorher: int, sprechen_nachher: int) -> list[tuple[str, bool]]:
    """Ist die Szene nach "Bild neu" wirklich mit dem neuen Bild neu gebaut, ohne zu sprechen? Jeder Teil einzeln:
    das Motiv in der naechsten Fassung und fertig; der Bildplan der Szene nennt dessen Datei; die Variante der Szene
    ist gestiegen; die Szene ist wieder fertig; das zweite Video ist ein anderes als das erste; nicht gesprochen."""
    m_vor, m_nach = _motiv(vorher, abschnitt, bild), _motiv(nachher, abschnitt, bild)
    fassung = int((m_vor or {}).get("fassung") or 1) + 1
    datei = f"auftrag/{werkbank_kurzform.motiv_name(abschnitt, bild, fassung)}"
    s_vor = _szene_des_abschnitts(vorher, abschnitt)
    nr = (s_vor or {}).get("nr")
    s_nach = next((s for s in nachher.get("szenen") or [] if nr is not None and s.get("nr") == nr), None)
    k1, k2 = _kennung(video_1), _kennung(video_2)
    return [
        (f"Motiv Abschnitt {abschnitt}, Bild {bild} in Fassung {fassung} fertig",
         bool(m_nach and m_nach.get("fassung") == fassung and m_nach.get("stand") == "fertig")),
        (f"Bildplan der Szene {nr} nennt die Motivdatei der Fassung {fassung}", datei in _bilder_der_szene(s_nach)),
        (f"Variante der Szene {nr} gestiegen",
         bool(s_vor and s_nach and int(s_nach.get("variante") or 0) > int(s_vor.get("variante") or 0))),
        (f"Szene {nr} wieder fertig", bool(s_nach and s_nach.get("stand") == "fertig")),
        ("Zweites Video ist ein anderes als das erste", bool(k1 and k2 and k1 != k2)),
        ("Beim Neubau nicht gesprochen", sprechen_vorher == sprechen_nachher),
    ]


def _momentaufnahme(psql, aid: str) -> dict:
    werk = _zeilen(psql, f"SELECT video_fassung FROM marketing.video_werke WHERE auftrag = '{aid}'::uuid")
    motive = _zeilen(psql, "SELECT abschnitt, bild, stand, fassung, erledigt, datei FROM marketing.video_motive "
                           f"WHERE auftrag = '{aid}'::uuid ORDER BY abschnitt, bild")
    szenen = _zeilen(psql, "SELECT nr, variante, stand, bild, vorgabe, ton_aus_variante FROM marketing.video_szenen "
                           f"WHERE auftrag = '{aid}'::uuid ORDER BY nr")
    return {"video_fassung": int(werk[0]["video_fassung"]) if werk else 0, "motive": motive, "szenen": szenen}


def _video_holen(ziel: Path, aid: str, fassung: int, name: str) -> Path:
    aid8 = aid.replace("-", "")[:8]
    quelle = ziel / "ablage" / f"wb-{aid8}-video-f{fassung}.mp4"
    if not quelle.is_file():
        raise NachweisGescheitert("Das Video liegt nicht in der Ablage.")
    shutil.copyfile(quelle, ziel / name)
    return ziel / name


def _pruefen(ziel: Path, aid: str, szenen: list[dict], video: Path, wav_name: str, json_name: str) -> tuple[dict, list]:
    ton_ausziehen(video, ziel / wav_name)
    ordner = [werkbank_ablage.ton_ordner(aid, int(s["nr"])) for s in szenen]
    ergebnis = video_pruefen(ziel / wav_name, ordner)
    (ziel / json_name).write_text(json.dumps(ergebnis, ensure_ascii=False, indent=1), encoding="utf-8")
    ablaeufe = [json.loads((o / werkbank_ablage.ABLAUF_DATEI).read_text(encoding="utf-8")) for o in ordner]
    return ergebnis, ablaeufe


def _p_zeilen(ergebnis: dict | None) -> list[str]:
    if not ergebnis:
        return ["Pruefung: nicht gelaufen"]
    zeilen = ["Pruefung bestanden." if ergebnis.get("bestanden") else "Pruefung nicht bestanden."]
    for k, name in _NAMEN.items():
        e = ergebnis.get(k) or {}
        if e.get("nicht_gemessen"):
            zeilen.append(f"{name}: bestanden, nicht gemessen (nichts zu messen)")
            continue
        wert = "kein Messwert" if e.get("schlechtester") is None else f"{float(e['schlechtester']):.3f} s"
        zeilen.append(f"{name}: {'bestanden' if e.get('bestanden') else 'durchgefallen'}, schlechtester Wert {wert}")
        # je durchgefallenem Fall nur Zeit und Wert (aus pruefung.json); nie der Text eines Falls (Untertitel)
        for f in ([] if e.get("bestanden") else (e.get("faelle") or [])):
            if isinstance(f, dict):
                zeilen.append(f"  Fall bei {_sekunden(f.get('zeit_s'))}: Wert {_sekunden(f.get('wert_s'))}")
    return zeilen


def _sekunden(wert) -> str:
    return (f"{float(wert):.2f} s" if isinstance(wert, (int, float)) and not isinstance(wert, bool)
            else "kein Messwert")


def _bericht(ziel: Path, b: dict) -> str:
    """bericht.txt: nur Zahlen, Saetze und Dateinamen im Ziel; nie Text des Konzepts, nie Schluessel, nie Pfade."""
    z = ["Nachweis Reel aus Motiven", ""]
    z += ["Erste Fassung (video.mp4):", *_p_zeilen(b.get("pruefung"))]
    if b.get("bild_neu"):
        z += ["", "Nach Bild neu (video-2.mp4):", *_p_zeilen(b.get("pruefung_2"))]
    z += ["", f"Motive: {b.get('motive_erzeugt', 0)} erzeugt, {b.get('motive_ersatz', 0)} als Ersatzbild 1"]
    dauern = b.get("bild_dauern") or []
    if dauern:
        z.append("Dauer je Bild: " + ", ".join(f"{d:.0f} s" for d in dauern))
    je_szene: dict[int, dict[str, float]] = {}
    for nr, art, d in b.get("szenen_dauern") or []:
        je_szene.setdefault(nr, {}).setdefault(art, 0.0)
        je_szene[nr][art] += d
    for nr in sorted(je_szene):
        teile = ", ".join(f"{art} {d:.0f} s" for art, d in sorted(je_szene[nr].items()))
        z.append(f"Dauer Szene {nr}: {teile}")
    if b.get("laenge") is not None:
        soll = b.get("sekunden")
        z.append(f"Laenge: {b['laenge']:.1f} s gegen {soll} s"
                 + (f" ({'innerhalb' if abs(b['laenge'] - soll) <= soll / 4 else 'ausserhalb'} eines Viertels)"
                    if isinstance(soll, (int, float)) and soll else ""))
    if b.get("speicher_min") is not None:
        z.append(f"Freier Speicher, kleinster Wert: {b['speicher_min']:.1f} GB")
    if b.get("bild_neu") and b.get("neubau"):
        z += ["", f"Neubau der Szene {b.get('bild_neu_szene', '?')} nach Bild neu:"]
        z += [f"{text}: {'ja' if ok else 'nein'}" for text, ok in b["neubau"]]
        z.append(f"Szene {b.get('bild_neu_szene', '?')} neu gebaut ohne Sprechen: "
                 f"{'ja' if all(ok for _, ok in b['neubau']) else 'nein'}")
    if "spiegel_entfernt" in b:
        z.append(f"Render-Spiegel im Repository: {b['spiegel_entfernt']} eigene entfernt, "
                 f"{b.get('spiegel_fremd', 0)} stehen gelassen")
    if b.get("fehler"):
        z += ["", f"Abbruch: {b['fehler']}"]
    if b.get("festgehalten"):
        z.append(SATZ_FESTGEHALTEN)
    z += ["", SATZ_BILD_LAEUFT_WEITER]
    text = "\n".join(z) + "\n"
    (ziel / "bericht.txt").write_text(text, encoding="utf-8")
    return text


class _Formatierer(logging.Formatter):
    """Ausnahmen und Meldungen des Servers nur als fester Satz mit Typname: keine Pfade, kein SQL, keine Spur."""

    def format(self, record: logging.LogRecord) -> str:
        if record.exc_info or record.name.startswith("uvicorn") or record.name.startswith("fastapi"):
            fehler = record.exc_info[1] if record.exc_info else None
            typ = f" ({type(fehler).__name__})" if fehler is not None else ""
            zeit = self.formatTime(record, self.datefmt)
            return f"{zeit} {record.name} {record.levelname} {SATZ_LOG_FEHLER}{typ}"
        return super().format(record)


def _log_an(ziel: Path) -> logging.Handler:
    h = logging.FileHandler(ziel / "protokoll.txt", encoding="utf-8")
    h.setFormatter(_Formatierer("%(asctime)s %(name)s %(levelname)s %(message)s", "%H:%M:%S"))
    h.setLevel(logging.INFO)
    logging.getLogger().addHandler(h)
    h.alte_stufen = {}                                  # type: ignore[attr-defined]
    for name in _LOGGER:
        lg = logging.getLogger(name)
        h.alte_stufen[name] = lg.level                  # type: ignore[attr-defined]
        if lg.level == logging.NOTSET or lg.level > logging.INFO:
            lg.setLevel(logging.INFO)
    return h


def _log_ab(h: logging.Handler) -> None:
    logging.getLogger().removeHandler(h)
    for name, stufe in getattr(h, "alte_stufen", {}).items():
        logging.getLogger(name).setLevel(stufe)
    h.close()


def nachweis(konzept: Path, ziel: Path, stimme: str, pg_bin: Path | None, speicher_min: float, frist_min: float,
             bild_neu: bool, *, speicher_lauf: float = 3.0, zurueckstellen: bool = False,
             render_spiegel: Path | None = None, teile: dict | None = None) -> dict:
    """Der ganze Nachweis (siehe Modultext). `speicher_min`: Startbedingung; `speicher_lauf`: Untergrenze waehrend
    des Laufs. `zurueckstellen` (nur Tests): nach sauberem Ende Datenbankweg, Netzwaechter und Umgebung zurueck.
    `render_spiegel` (Tests): statt RENDER_SPIEGEL. `teile` (nur Tests): Argumente fuer bild_schleife ("bild"),
    werkbank_schleife ("werkbank"), die Pause beim Warten ("warten") und "bild_neu". Rueckgabe: ein dict mit dem
    Ergebnis; geschrieben werden pruefung*.json, bericht.txt und protokoll.txt."""
    teile = teile or {}
    konzept_daten = vorpruefen(Path(konzept), Path(ziel), speicher_min)
    if not pg_bin or not (Path(pg_bin) / f"pg_ctl{'.exe' if os.name == 'nt' else ''}").is_file():
        raise NachweisAbbruch(SATZ_PG)
    ziel = Path(ziel)
    spiegel = Path(render_spiegel) if render_spiegel is not None else RENDER_SPIEGEL
    ziel.mkdir(parents=True, exist_ok=True)
    handler = _log_an(ziel)
    ende = time.monotonic() + frist_min * 60
    b: dict = {"bild_neu": bild_neu, "sekunden": konzept_daten.get("sekunden"), "bestanden": False}
    messungen: list[float] = []
    warten_pause = teile.get("warten", time.sleep)
    spiegel_vorher = render_spiegel_stand(spiegel)

    def warten(w, aid, bedingung, lauf):
        warten_bis(w, aid, bedingung, max(0.0, ende - time.monotonic()), warten_pause, ziel=ziel,
                   speicher_min=speicher_lauf, messungen=messungen, frist_min=frist_min,
                   fehler_folge=lambda: max(lauf.fehler_folge.values(), default=0))

    try:
        _protokoll(ziel, "Wegwerf-Postgres startet")
        with wegwerf_postgres(Path(pg_bin), ziel / "pg") as w:
            for datei in KETTE:
                w.ausfuehren(datei.read_text(encoding="utf-8"))
            _protokoll(ziel, f"Kette eingespielt ({len(KETTE)} Dateien)")
            aid = auftrag_anlegen(w, konzept_daten, stimme)
            b["aid"] = aid
            psql = psql_weg(w)
            lauf, aufraeumen = starten(w, ziel, stimme, zurueckstellen=zurueckstellen)
            try:
                _protokoll(ziel, "API laeuft auf 127.0.0.1; Arbeiter starten")
                for name, ziel_fn, kw in (("nachweis-bild", bild_schleife, teile.get("bild", {})),
                                          ("nachweis-werkbank", werkbank_schleife, teile.get("werkbank", {}))):
                    f = threading.Thread(target=ziel_fn, args=(lauf,), kwargs=kw, name=name, daemon=True)
                    lauf.faeden.append(f)
                    f.start()
                warten(w, aid, "w.video_fassung >= 1", lauf)
                stand_1 = _momentaufnahme(psql, aid)
                b["stand_1"] = stand_1
                b["motive_erzeugt"] = sum(1 for m in stand_1["motive"] if m["stand"] == "fertig")
                b["motive_ersatz"] = sum(1 for m in stand_1["motive"] if m["stand"] != "fertig")
                video = _video_holen(ziel, aid, 1, "video.mp4")
                b["pruefung"], ablaeufe = _pruefen(ziel, aid, stand_1["szenen"], video, "video.wav", "pruefung.json")
                standbilder(video, ablaeufe, ziel)
                b["laenge"] = _laenge(video)
                if bild_neu:
                    erstes = stand_1["motive"][0]
                    szene = _szene_des_abschnitts(stand_1, erstes["abschnitt"])
                    b["bild_neu_szene"] = szene["nr"] if szene else "?"
                    b["sprechen_vorher"] = lauf.sprechen_zaehler[0]
                    _protokoll(ziel, f"Bild neu fuer Abschnitt {erstes['abschnitt']}, Bild {erstes['bild']}")
                    teile.get("bild_neu", globals()["bild_neu"])(lauf, aid, erstes["abschnitt"], erstes["bild"])
                    warten(w, aid, "w.video_fassung >= 2", lauf)
                    b["sprechen_nachher"] = lauf.sprechen_zaehler[0]
                    stand_2 = _momentaufnahme(psql, aid)
                    b["stand_2"] = stand_2
                    video_2 = _video_holen(ziel, aid, 2, "video-2.mp4")
                    b["neubau"] = neubau_pruefen(stand_1, stand_2, erstes["abschnitt"], erstes["bild"], video,
                                                 video_2, b["sprechen_vorher"], b["sprechen_nachher"])
                    b["pruefung_2"], ablaeufe_2 = _pruefen(ziel, aid, stand_2["szenen"], video_2, "video-2.wav",
                                                           "pruefung-2.json")
                    standbilder_2 = ziel / "standbilder-2"
                    standbilder_2.mkdir(exist_ok=True)
                    for p in standbilder(video_2, ablaeufe_2, ziel / "_2"):
                        shutil.move(str(p), standbilder_2 / p.name)
                    shutil.rmtree(ziel / "_2", ignore_errors=True)
                ende_stand = _momentaufnahme(psql, aid)
                b.update(video_fassung=ende_stand["video_fassung"], motive=ende_stand["motive"],
                         szenen=ende_stand["szenen"])
                auftrag = werkbank_ablage.auftrag_ordner(aid)
                (ziel / "motive").mkdir(exist_ok=True)
                for p in sorted(auftrag.glob("m*.jpg")) if auftrag.is_dir() else []:
                    shutil.copyfile(p, ziel / "motive" / p.name)
            finally:
                b["bild_dauern"], b["szenen_dauern"] = list(lauf.bild_dauern), list(lauf.szenen_dauern)
                sauber = aufraeumen()
                b["festgehalten"] = not sauber
                _protokoll(ziel, "Arbeiter und API beendet" if sauber else SATZ_FESTGEHALTEN)
        _protokoll(ziel, "Wegwerf-Postgres beendet und geloescht")
        b["bestanden"] = bool((b.get("pruefung") or {}).get("bestanden")) and (
            not bild_neu or (bool((b.get("pruefung_2") or {}).get("bestanden"))
                             and bool(b.get("neubau")) and all(ok for _, ok in b["neubau"])
                             and b.get("video_fassung") == 2))
    except BaseException as e:
        b["fehler"] = (str(e) if isinstance(e, NachweisGescheitert) else
                       "angehalten" if isinstance(e, KeyboardInterrupt) else f"{type(e).__name__}")
        try:
            e.festgehalten = bool(b.get("festgehalten"))     # type: ignore[attr-defined]
        except AttributeError:
            pass
        raise
    finally:
        b["speicher_min"] = min(messungen) if messungen else None
        try:
            b["spiegel_entfernt"], b["spiegel_fremd"] = render_spiegel_aufraeumen(spiegel, spiegel_vorher,
                                                                                   ziel / "lokal")
            _bericht(ziel, b)
        finally:
            _log_ab(handler)
    return b


def main(argv: list[str] | None = None) -> int:
    """0 bestanden, 1 durchgefallen oder gescheitert, 2 Abbruch vor dem Start. Ausgabe nur Saetze und Pfade im Ziel."""
    teiler = argparse.ArgumentParser(prog="python -m spaces.marketing.workers.kurzform_nachweis",
                                     description="Nachweis: ein Reel aus Motiven auf einer Wegwerf-Datenbank.")
    teiler.add_argument("--konzept", required=True, type=Path, help="Kurzvideo-Konzept (JSON, Version 2)")
    teiler.add_argument("--ziel", required=True, type=Path, help="leerer Ordner ausserhalb jedes git-Arbeitsbaums")
    teiler.add_argument("--stimme", default="", help="Name der lokalen Stimme (sonst standard)")
    teiler.add_argument("--pg-bin", type=Path, default=Path(os.environ[wegwerf_pg.BIN_NAME])
                        if os.environ.get(wegwerf_pg.BIN_NAME) else None, help="Postgres-bin-Ordner")
    teiler.add_argument("--speicher-min-gb", type=float, default=6.0, help="freier Speicher zum Start")
    teiler.add_argument("--speicher-lauf-gb", type=float, default=3.0, help="Untergrenze waehrend des Laufs")
    teiler.add_argument("--frist-min", type=float, default=180.0)
    teiler.add_argument("--ohne-bild-neu", action="store_true")
    a = teiler.parse_args(argv)
    if a.stimme and not video_stimme.STIMME_NAME.fullmatch(a.stimme):
        print("Der Stimmname ist ungueltig. Abbruch vor dem Start.")
        return 2

    def nachsatz(e) -> None:
        if getattr(e, "festgehalten", False):
            print(SATZ_FESTGEHALTEN)
        if (a.ziel / "bericht.txt").is_file():
            print(f"Bericht: {a.ziel / 'bericht.txt'}")

    try:
        b = nachweis(a.konzept, a.ziel, a.stimme, a.pg_bin, a.speicher_min_gb, a.frist_min, not a.ohne_bild_neu,
                     speicher_lauf=a.speicher_lauf_gb)
    except NachweisAbbruch as abbruch:
        print(str(abbruch))
        return 2
    except NachweisGescheitert as fehler:
        print(str(fehler))
        nachsatz(fehler)
        return 1
    except KeyboardInterrupt as halt:
        print("Der Nachweis wurde angehalten." + ("" if getattr(halt, "festgehalten", False)
                                                  else " Alles Gestartete ist beendet."))
        nachsatz(halt)
        return 1
    except Exception as fehler:  # noqa: BLE001 - nur der Typname, nie ein Pfad oder Text
        print(f"Der Nachweis ist gescheitert ({type(fehler).__name__}).")
        nachsatz(fehler)
        return 1
    print("Nachweis bestanden." if b["bestanden"] else "Nachweis nicht bestanden.")
    if b.get("festgehalten"):
        print(SATZ_FESTGEHALTEN)
    for name in ("video.mp4", "video-2.mp4", "bericht.txt", "protokoll.txt"):
        if (a.ziel / name).is_file():
            print(f"{name}: {a.ziel / name}")
    return 0 if b["bestanden"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
