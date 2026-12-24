"""Lippen-Baustein der Video-Werkbank (Plan 2026-12-24, Aufgabe 6): bewegte Lippen fuer die grosse Figur einer Person.

Eine Person (Figur der Art person) liegt als Clip in der Figuren-Ablage (claw/video_figuren). `vorbereiten` macht
daraus einmal ein quadratisches Stueck (480 x 480, 25 Bilder je Sekunde, 3 bis 10 Sekunden, ohne Ton und Metadaten)
und drei gleiche Standbilder (640 x 640), mit denen alle vorhandenen Figur-Stellen unveraendert arbeiten.
`Lippen.clip` schneidet das Tonstueck eines Fensters aus der gesprochenen WAV, schickt es mit dem vorbereiteten Stueck
an die Lippen-Laufzeit auf diesem Rechner und legt ein angenommenes Ergebnis in den Speicher
<ablage>/<kennung>/<fassung>/lippen/<sha256 des Tonstuecks>.mp4. Derselbe Ton wird nie zweimal geschickt.
`figur_felder` liefert dem Arbeiter und jedem anderen Aufrufer die Felder der Figur einer Marke, oder einen Grund,
warum die Figur noch nicht bereit ist.

Grenzen, die hier gelten:

- Die Laufzeit wird nur unter ``http://127.0.0.1:<port>`` angesprochen (WERKBANK_LIPPEN_URL). Jede andere Adresse
  (``localhost``, https, ohne Port, Nutzerteil, Pfad, Abfrage, Anker) gilt als nicht gesetzt, bevor eine Anfrage
  entsteht. Der Netzgriff `senden_http` prueft die Adresse noch einmal, folgt keiner Weiterleitung (http.client folgt
  nie) und nutzt keinen Proxy aus der Umgebung. `erreichbar` nutzt urllib ohne Proxy und ohne Weiterleitung.
- Die Antwort der Laufzeit ist fremde Eingabe: hoechstens ANTWORT_MAX Bytes, angenommen nur als Video mit Bildspur
  (Breite und Hoehe gemeldet) und einer Dauer ueber 0, die hoechstens DAUER_TOLERANZ_S vom Tonstueck abweicht; sonst
  bleibt nichts liegen.
- Der ganze Austausch mit der Laufzeit (Verbinden, Senden, Kopf und Rumpf der Antwort) hat eine Gesamtfrist von ZEIT_S:
  vor jedem gelesenen Block wird das Zeitlimit des Sockets auf die Restzeit gesetzt, und ein Wecker schliesst den
  Socket, wenn die Frist ablaeuft. Pruefen und Ablegen danach liegen ausserhalb dieser Frist.
- Zwei Prozesse laufen nie zugleich (`Sperre`): die Sperrdatei video_figuren.SPERRE in der Ablage wird exklusiv
  angelegt und, solange sie gehalten wird, alle SPERRE_AUFFRISCHEN_S aufgefrischt. Liegen geblieben ist sie erst,
  wenn sie SPERRE_S lang nicht aufgefrischt wurde, also ihr Besitzer nicht mehr lebt; dann wird sie unter einer
  Waechterdatei (UEBERNAHME) uebernommen, sodass nur einer sie bekommt. Freigegeben wird nach Identitaet der Datei,
  nie eine fremde. Hat der Client aufgegeben (Zeitlimit, keine vollstaendige Antwort), bleibt die Sperre ohne
  Auffrischen liegen, bis sie verfaellt: die Laufzeit rechnet vielleicht noch, ein zweiter Auftrag liefe daneben.
- Keine oeffentliche Funktion wirft, ausser dem rohen Netzgriff `senden_http` (den faengt `bewegen`) und
  `Sperre.nehmen`. Ein Fehler ist False, ZEITLIMIT, None oder ein Grund.
- Logzeilen nennen nur feste Woerter, Fehlerklasse, Status und Sekunden; nie Kennung, Namen, Pfad, Adresse oder
  Schluessel."""
from __future__ import annotations

import contextlib
import hashlib
import http.client
import logging
import math
import os
import shutil
import socket
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
from collections.abc import Mapping
from pathlib import Path

from spaces.marketing.claw import video_figuren, video_setup
from spaces.marketing.claw.video_setup import Werte
from spaces.marketing.workers import video_rendern

log = logging.getLogger("lippen")

URL_ENV = "WERKBANK_LIPPEN_URL"
MAX_S_ENV = "WERKBANK_LIPPEN_MAX_S"
MAX_S_VORGABE = 40.0                     # Sekunden Lippen-Lauf je Szene
MAX_S_DECKEL = 600.0                     # mehr nimmt die Umgebung nicht an
ZEIT_S = 900                             # Gesamtfrist des Austauschs mit der Laufzeit
SPERRE_S = 960                           # so lange nicht aufgefrischt: liegen gebliebene Sperrdatei
SPERRE_SCHRITT_S = 2.0                   # Warteschritt an einer fremden Sperrdatei
SPERRE_AUFFRISCHEN_S = 60.0              # Takt, in dem der Besitzer die Sperrdatei auffrischt
UEBERNAHME = video_figuren.SPERRE + ".uebernahme"   # Waechterdatei fuer die Uebernahme einer liegen gebliebenen
UEBERNAHME_S = 60                        # so alt: liegen gebliebene Waechterdatei
WARTEN_MAX_S = 2 * SPERRE_S              # laenger wartet `Sperre.nehmen` nie, gleich warum
BEREIT_KANTE = 480
BEREIT_FPS = 25
BEREIT_MAX_S = 10.0
BEREIT_MIN_S = 3.0
STANDBILD_KANTE = 640
ANTWORT_MAX = 200 * 1024 * 1024
DAUER_TOLERANZ_S = 0.5
KENNZEICHEN = "KI-generiert"
FENSTER_MIN_S = 0.5
VORBEREITEN_ZEIT_S = 120                 # je ffmpeg-Aufruf; weit unter video_figuren.VORBEREITUNG_SEKUNDEN_MAX
PRUEF_ZEIT_S = 5                         # /healthz
PERSON_NICHT_BEREIT = "person_nicht_bereit"
FIGUR_NICHT_BEREIT = "figur_nicht_bereit"

_HOST = "127.0.0.1"
_PFADE = ("/healthz", "/lipsync")
_AUSSCHNITT_FAKTOR = {"anfang": "0", "mitte": "0.5", "ende": "1"}
# passt auf video_figuren.REST_MUSTER: Reste raeumt personen_aufraeumen, bei einer gueltigen Person erst nach
# video_figuren.LIPPEN_REST_SEKUNDEN_MAX (mindestens WARTEN_MAX_S + ZEIT_S, so lange haelt ein Lauf den Ordner)
_TEMP_PRAEFIX = video_figuren.LIPPEN_REST_PRAEFIX
_TEMP_ENDUNG = ".teil"
_VERWEIGERT_MAX = 30                     # Zugriff verweigert in Folge (Windows: Datei wird eben geloescht), ~60 s
_BLOCK = 64 * 1024


class _Zeitlimit:
    """Ergebnis von `bewegen`, wenn der Client aufgegeben hat (Zeitlimit oder Gesamtfrist, keine vollstaendige
    Antwort). Falsch wie False; die Laufzeit rechnet vielleicht noch an dem Auftrag."""
    __slots__ = ()

    def __bool__(self) -> bool:
        return False

    def __repr__(self) -> str:
        return "ZEITLIMIT"


ZEITLIMIT = _Zeitlimit()

# Ergebnis eines Uebernahme-Versuchs in `Sperre`
_GENOMMEN, _ANDERS, _FEHLER = "genommen", "anders", "fehler"


class SperreAufgegeben(Exception):
    """`Sperre.nehmen` hat aufgegeben (Wartezeit WARTEN_MAX_S abgelaufen oder Zugriffe dauerhaft gescheitert). Der
    Lauf haelt dann keine Sperre und keinen Faden; `Lippen` zaehlt ihn als Ausfall und laeuft nicht mehr."""


def _zahl(wert) -> bool:
    return isinstance(wert, (int, float)) and not isinstance(wert, bool) and math.isfinite(wert)


# --- Adresse und Obergrenze ---------------------------------------------------------------------------------------

def _basis(url) -> str | None:
    """``http://127.0.0.1:<port>`` ohne Schraegstrich, wenn `url` genau das ist (ein Schraegstrich am Ende darf
    stehen); sonst None."""
    if not isinstance(url, str):
        return None
    url = url.strip()
    if (not url or not url.isascii() or any(z in url for z in "\\#?@")
            or any(z.isspace() or not z.isprintable() for z in url)):
        return None
    try:
        teile = urllib.parse.urlsplit(url)
        port = teile.port
    except ValueError:
        return None
    if teile.scheme != "http" or teile.hostname != _HOST or port is None or not 0 < port < 65536:
        return None
    if teile.netloc != f"{_HOST}:{port}" or teile.path not in ("", "/") or teile.query or teile.fragment:
        return None
    return f"http://{_HOST}:{port}"


def adresse(umgebung: Mapping[str, str] | None = None) -> str | None:
    """Adresse der Lippen-Laufzeit aus WERKBANK_LIPPEN_URL (umgebung None = os.environ), ohne Schraegstrich am Ende.
    None heisst: keine Lippen, die Szene bekommt das Standbild. Der Aufrufer kann sich darauf verlassen, dass eine
    gelieferte Adresse immer ``http://127.0.0.1:<port>`` ist."""
    env = os.environ if umgebung is None else umgebung
    basis = _basis(env.get(URL_ENV, ""))
    if basis is None and str(env.get(URL_ENV, "") or "").strip():
        log.warning("Lippen: Adresse der Laufzeit nicht erlaubt, keine Lippen")
    return basis


def max_s(umgebung: Mapping[str, str] | None = None) -> float:
    """Obergrenze der Lippen-Sekunden je Szene aus WERKBANK_LIPPEN_MAX_S: eine endliche Zahl ueber 0, hoechstens
    MAX_S_DECKEL; jeder andere Wert gibt MAX_S_VORGABE. Gibt immer eine Zahl ueber 0."""
    env = os.environ if umgebung is None else umgebung
    try:
        wert = float(str(env.get(MAX_S_ENV, "") or "").strip())
    except ValueError:
        return MAX_S_VORGABE
    if not math.isfinite(wert) or wert <= 0:
        return MAX_S_VORGABE
    return min(wert, MAX_S_DECKEL)


# --- Netzgriff ----------------------------------------------------------------------------------------------------

class _KeineWeiterleitung(urllib.request.HTTPRedirectHandler):
    """Folgt keiner Weiterleitung: eine 3xx-Antwort wird zum HTTPError und damit zu einem abgelehnten Lauf."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        return None


def _oeffner() -> urllib.request.OpenerDirector:
    """Ohne Proxy aus der Umgebung (leerer ProxyHandler) und ohne Weiterleitung."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _KeineWeiterleitung())


def _oeffnen(anfrage: urllib.request.Request, timeout: float):
    return _oeffner().open(anfrage, timeout=timeout)


def _ziel_ok(url) -> bool:
    if not isinstance(url, str):
        return False
    try:
        teile = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    basis = _basis(f"{teile.scheme}://{teile.netloc}")
    return basis is not None and teile.path in _PFADE and url == basis + teile.path


def _abbrechen(sock: socket.socket) -> None:
    """Wecker der Gesamtfrist: beendet jede laufende Socket-Operation (recv gibt dann nichts mehr)."""
    with contextlib.suppress(OSError):
        sock.shutdown(socket.SHUT_RDWR)


def senden_http(methode: str, url: str, daten: bytes | None, kopf: dict[str, str],
                zeitlimit_s: float) -> tuple[int, bytes]:
    """Die echte Anfrage an die Laufzeit: (Status, Rumpf), der Rumpf hoechstens ANTWORT_MAX + 1 Bytes; jeder Status
    ausser 200 (auch 3xx: es wird nie weitergeleitet) kommt als (Status, b""). `zeitlimit_s` ist eine Gesamtfrist fuer
    den ganzen Austausch: vor dem Senden, vor dem Kopf und vor jedem Block des Rumpfs wird das Zeitlimit des Sockets
    auf die Restzeit gesetzt, ein Wecker schliesst den Socket am Ende der Frist. Wirft TimeoutError, wenn die Frist
    ablief, bevor die Antwort vollstaendig war; ValueError bei einer nicht erlaubten Adresse; sonst die Ausnahme von
    http.client bzw. socket. `bewegen` faengt alles."""
    if not _ziel_ok(url) or methode not in ("GET", "POST") or not _zahl(zeitlimit_s) or zeitlimit_s <= 0:
        raise ValueError("Adresse, Methode oder Zeitlimit nicht erlaubt")
    teile = urllib.parse.urlsplit(url)
    frist = time.monotonic() + zeitlimit_s

    def rest() -> float:
        bleibt = frist - time.monotonic()
        if bleibt <= 0:
            raise TimeoutError("Gesamtfrist abgelaufen")
        return bleibt

    verbindung = http.client.HTTPConnection(_HOST, teile.port, timeout=rest())
    wecker: threading.Timer | None = None
    try:
        verbindung.connect()
        sock = verbindung.sock
        wecker = threading.Timer(rest() + 0.05, _abbrechen, args=(sock,))
        wecker.daemon = True
        wecker.start()
        sock.settimeout(rest())
        verbindung.request(methode, teile.path, body=daten, headers=dict(kopf))
        sock.settimeout(rest())
        antwort = verbindung.getresponse()      # haelt den Socket auch, wenn die Verbindung danach schliesst
        if antwort.status != 200:
            return int(antwort.status), b""
        bloecke: list[bytes] = []
        gelesen = 0
        while gelesen <= ANTWORT_MAX:
            sock.settimeout(rest())
            block = antwort.read1(min(_BLOCK, ANTWORT_MAX + 1 - gelesen))
            if not block:
                break
            bloecke.append(block)
            gelesen += len(block)
        if time.monotonic() >= frist:
            raise TimeoutError("Gesamtfrist abgelaufen")    # der Wecker hat das Ende abgeschnitten
        return 200, b"".join(bloecke)
    except Exception:
        if time.monotonic() >= frist:
            raise TimeoutError("Gesamtfrist abgelaufen") from None
        raise
    finally:
        if wecker is not None:
            wecker.cancel()
        verbindung.close()


def erreichbar(url: str, oeffnen=None) -> bool:
    """Antwortet die Laufzeit unter <url>/healthz mit Status 200 (Zeitlimit PRUEF_ZEIT_S)? False bei jeder anderen
    Antwort, Netzfehler, Zeitlimit und nicht erlaubter Adresse (dann ohne Anfrage). oeffnen(anfrage, timeout) ist
    austauschbar. Wirft nie; True sagt nur, dass die Laufzeit jetzt antwortet, nicht, dass ein Lauf gelingt."""
    basis = _basis(url)
    if basis is None:
        log.warning("Lippen: Adresse der Laufzeit nicht erlaubt")
        return False
    try:
        anfrage = urllib.request.Request(basis + "/healthz", method="GET")
        with (oeffnen or _oeffnen)(anfrage, timeout=PRUEF_ZEIT_S) as antwort:
            status = getattr(antwort, "status", None)
    except urllib.error.HTTPError as fehler:
        with contextlib.suppress(Exception):
            fehler.close()
        log.info("Lippen: Laufzeit nicht bereit (Status %s)", fehler.code if isinstance(fehler.code, int) else "?")
        return False
    except Exception as e:  # noqa: BLE001 - nicht erreichbar ist kein Fehler des Aufrufers
        log.info("Lippen: Laufzeit nicht erreichbar (%s)", type(e).__name__)
        return False
    if status != 200:
        log.info("Lippen: Laufzeit nicht bereit (Status %s)", status if isinstance(status, int) else "?")
    return status == 200


# --- Vorbereiten --------------------------------------------------------------------------------------------------

def vorbereiten_argumente(quelle: Path, ziel: Path, ausschnitt: str) -> list[str]:
    """ffmpeg: die ersten BEREIT_MAX_S Sekunden des Clips, quadratisch zugeschnitten (anfang: links bzw. oben, mitte,
    ende: rechts bzw. unten; ein anderer Wert gilt als mitte), BEREIT_KANTE x BEREIT_KANTE, BEREIT_FPS Bilder je
    Sekunde, nur die erste Bildspur, ohne Ton, Untertitel, Daten, Metadaten und Kapitel. Die Eingabe ist fremd (die
    API prueft nur ftyp): ffmpeg liest sie nur als Datei (-protocol_whitelist file) und nur als MP4/MOV (-f mov), es
    raet kein Format und oeffnet kein anderes Protokoll."""
    f = _AUSSCHNITT_FAKTOR.get(ausschnitt, _AUSSCHNITT_FAKTOR["mitte"])
    vf = (f"crop='min(iw,ih)':'min(iw,ih)':'(iw-min(iw,ih))*{f}':'(ih-min(iw,ih))*{f}',"
          f"scale={BEREIT_KANTE}:{BEREIT_KANTE},fps={BEREIT_FPS}")
    return ["ffmpeg", "-y", "-loglevel", "error", "-t", f"{BEREIT_MAX_S:g}",
            "-protocol_whitelist", "file", "-f", "mov", "-i", str(quelle),
            "-map", "0:v:0", "-an", "-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1",
            "-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", str(ziel)]


def standbild_argumente(bereit: Path, ziel: Path) -> list[str]:
    """ffmpeg: das erste Bild des vorbereiteten Stuecks als PNG, STANDBILD_KANTE x STANDBILD_KANTE."""
    return ["ffmpeg", "-y", "-loglevel", "error", "-i", str(bereit), "-frames:v", "1",
            "-vf", f"scale={STANDBILD_KANTE}:{STANDBILD_KANTE}", str(ziel)]


def _bereit_passt(info) -> bool:
    if not isinstance(info, dict):
        return False
    dauer = info.get("dauer_s")
    return (info.get("breite") == BEREIT_KANTE and info.get("hoehe") == BEREIT_KANTE and _zahl(dauer)
            and BEREIT_MIN_S <= dauer <= BEREIT_MAX_S + DAUER_TOLERANZ_S)


def _png_da(pfad: Path) -> bool:
    try:
        with open(pfad, "rb") as f:
            return f.read(len(video_figuren.PNG)) == video_figuren.PNG
    except OSError:
        return False


def vorbereiten(quelle: Path, ordner: Path, ausschnitt: str, lauf=None, pruefen=None) -> bool:
    """Vorbereiter fuer video_figuren.person_dateien: legt bereit.mp4 (geprueft: BEREIT_KANTE im Quadrat, BEREIT_MIN_S
    bis BEREIT_MAX_S Sekunden) und zu.png, halb.png, offen.png (dasselbe Standbild, PNG) in `ordner`. Jeder
    ffmpeg-Aufruf hat VORBEREITEN_ZEIT_S; lauf(args, zeitlimit_s, cwd, env) -> Exit-Code wie video_rendern._lauf,
    pruefen(pfad) -> dict wie video_rendern.pruefen. Gibt genau True, wenn alle vier Dateien liegen; sonst False, und
    keine der vier bleibt liegen. Wirft nie."""
    ordner = Path(ordner)
    bereit = ordner / video_figuren.BEREIT
    standbilder = [ordner / f"{teil}.png" for teil in video_figuren.BILDER]
    lauf = lauf or video_rendern._lauf
    pruefen = pruefen or video_rendern.pruefen
    env = dict(os.environ)
    ok = False
    try:
        if (lauf(vorbereiten_argumente(Path(quelle), bereit, ausschnitt), VORBEREITEN_ZEIT_S, None, env) != 0
                or not bereit.is_file() or bereit.stat().st_size == 0):
            log.warning("Lippen: Clip liess sich nicht vorbereiten")
        elif not _bereit_passt(pruefen(bereit)):
            log.warning("Lippen: vorbereiteter Clip hat falsche Masse oder Dauer")
        elif (lauf(standbild_argumente(bereit, standbilder[0]), VORBEREITEN_ZEIT_S, None, env) != 0
              or not _png_da(standbilder[0])):
            log.warning("Lippen: Standbild liess sich nicht ziehen")
        else:
            roh = standbilder[0].read_bytes()
            for pfad in standbilder[1:]:
                pfad.write_bytes(roh)
            ok = True
    except Exception as e:  # noqa: BLE001 - Zeitlimit, fehlendes Programm, kaputte Pruefung: nicht vorbereitet
        log.warning("Lippen: Vorbereiten gescheitert (%s)", type(e).__name__)
        ok = False
    if not ok:
        for pfad in (bereit, *standbilder):
            try:
                os.remove(pfad)
            except FileNotFoundError:
                pass
            except OSError as e:
                log.warning("Lippen: Rest der Vorbereitung nicht entfernt (%s)", type(e).__name__)
    return ok


# --- Tonstueck ----------------------------------------------------------------------------------------------------

def ton_stueck(wav: Path, ab_s: float, dauer_s: float, ziel: Path) -> bool:
    """Schneidet `dauer_s` Sekunden ab `ab_s` aus der WAV nach `ziel`: ganze Abtastwerte, gleiche Rate, Kanaele und
    Breite, ohne Neukodierung, am Ende der Datei gekappt. False (und kein `ziel` von hier) bei fehlender oder
    kaputter Datei, Fenster hinter dem Ende, Dauer 0 oder ungueltigen Zahlen. Wirft nie."""
    ziel = Path(ziel)
    if not _zahl(ab_s) or not _zahl(dauer_s) or ab_s < 0 or dauer_s <= 0:
        return False
    begonnen = False
    try:
        with wave.open(str(wav), "rb") as quelle:
            kanaele, breite, rate = quelle.getnchannels(), quelle.getsampwidth(), quelle.getframerate()
            gesamt = quelle.getnframes()
            start = round(ab_s * rate)
            anzahl = min(round(dauer_s * rate), gesamt - start)
            if rate <= 0 or start >= gesamt or anzahl <= 0:
                return False
            quelle.setpos(start)
            daten = quelle.readframes(anzahl)
        begonnen = True
        with wave.open(str(ziel), "wb") as aus:
            aus.setnchannels(kanaele)
            aus.setsampwidth(breite)
            aus.setframerate(rate)
            aus.writeframes(daten)
        return True
    except Exception as e:  # noqa: BLE001 - fehlende oder kaputte WAV: kein Tonstueck
        log.warning("Lippen: Tonstueck nicht geschnitten (%s)", type(e).__name__)
        if begonnen:
            with contextlib.suppress(OSError):
                os.remove(ziel)
        return False


def _wav_dauer(wav: Path) -> float:
    with wave.open(str(wav), "rb") as w:
        rate, anzahl = w.getframerate(), w.getnframes()
    if rate <= 0 or anzahl <= 0:
        raise ValueError("leere WAV")
    return anzahl / rate


# --- Lauf ---------------------------------------------------------------------------------------------------------

def _mehrteilig(teile: list[tuple[str, str | None, str | None, bytes]]) -> tuple[bytes, str]:
    """multipart/form-data aus (Feld, Dateiname oder None, Inhaltsart oder None, Inhalt): (Rumpf, Content-Type)."""
    grenze = "lippen" + uuid.uuid4().hex
    stuecke = []
    for feld, datei, art, inhalt in teile:
        zeilen = [f"--{grenze}", f'Content-Disposition: form-data; name="{feld}"'
                  + (f'; filename="{datei}"' if datei else "")]
        if art:
            zeilen.append(f"Content-Type: {art}")
        stuecke.append(("\r\n".join(zeilen) + "\r\n\r\n").encode("ascii") + inhalt + b"\r\n")
    return b"".join(stuecke) + f"--{grenze}--\r\n".encode("ascii"), f"multipart/form-data; boundary={grenze}"


def _ergebnis_passt(info, ton_s: float) -> bool:
    """Video mit Bildspur (Breite und Hoehe gemeldet und ueber 0) und einer gemeldeten Dauer ueber 0, die hoechstens
    DAUER_TOLERANZ_S neben dem Ton liegt (pruefen meldet 0,0, wenn die Dauer fehlt: das ist kein Video)."""
    if not isinstance(info, dict):
        return False
    breite, hoehe, dauer = info.get("breite"), info.get("hoehe"), info.get("dauer_s")
    return (_zahl(breite) and breite > 0 and _zahl(hoehe) and hoehe > 0 and _zahl(dauer) and dauer > 0
            and abs(dauer - ton_s) <= DAUER_TOLERANZ_S)


def bewegen(url: str, bereit: Path, ton: Path, ziel: Path, senden=None, pruefen=None) -> bool | _Zeitlimit:
    """Ein Lippen-Lauf: POST <url>/lipsync mehrteilig (video = bereit.mp4, audio = ton.wav, fps_num BEREIT_FPS,
    fps_den 1), Gesamtfrist ZEIT_S. senden(methode, url, daten, kopf, zeitlimit_s) -> (Status, Rumpf) wie
    `senden_http`, pruefen(pfad) -> dict wie video_rendern.pruefen. Gibt True nur, wenn die Antwort Status 200
    hat, 1 bis ANTWORT_MAX Bytes lang ist und `pruefen` sie als Video mit Bildspur meldet, dessen Dauer ueber 0 liegt
    und hoechstens DAUER_TOLERANZ_S von der Dauer von `ton` abweicht; dann liegt sie (atomar ersetzt) an `ziel`.
    Wirft `senden` TimeoutError (der Client hat aufgegeben, die Laufzeit rechnet vielleicht noch): ZEITLIMIT, das
    wie False falsch ist. Sonst False. Ohne True liegt an `ziel` nichts von hier, auch keine temporaere Datei. Wirft
    nie."""
    basis = _basis(url)
    if basis is None:
        log.warning("Lippen: Adresse der Laufzeit nicht erlaubt, kein Lauf")
        return False
    ziel = Path(ziel)
    zwischen: Path | None = None
    try:
        ton_s = _wav_dauer(Path(ton))
        rumpf, art = _mehrteilig([("video", "bereit.mp4", "video/mp4", Path(bereit).read_bytes()),
                                  ("audio", "ton.wav", "audio/wav", Path(ton).read_bytes()),
                                  ("fps_num", None, None, str(BEREIT_FPS).encode("ascii")),
                                  ("fps_den", None, None, b"1")])
        try:
            status, roh = (senden or senden_http)("POST", basis + "/lipsync", rumpf, {"Content-Type": art}, ZEIT_S)
        except TimeoutError:
            log.warning("Lippen: Zeitlimit, keine vollstaendige Antwort (%d s)", ZEIT_S)
            return ZEITLIMIT
        del rumpf
        if status != 200:
            log.warning("Lippen: Lauf abgelehnt (Status %s)", status if isinstance(status, int) else "?")
            return False
        if not isinstance(roh, (bytes, bytearray)) or not roh or len(roh) > ANTWORT_MAX:
            log.warning("Lippen: Antwort leer, zu gross oder keine Bytes")
            return False
        fd, name = tempfile.mkstemp(dir=ziel.parent, prefix=_TEMP_PRAEFIX, suffix=_TEMP_ENDUNG)
        zwischen = Path(name)
        with os.fdopen(fd, "wb") as f:
            f.write(roh)
        del roh
        if not _ergebnis_passt((pruefen or video_rendern.pruefen)(zwischen), ton_s):
            log.warning("Lippen: Antwort ist kein passendes Video")
            return False
        os.replace(zwischen, ziel)
        zwischen = None
        return True
    except Exception as e:  # noqa: BLE001 - Netz, Zeitlimit, kein Video, fremdes senden: kein Ergebnis
        log.warning("Lippen: Lauf gescheitert (%s)", type(e).__name__)
        return False
    finally:
        if zwischen is not None:
            with contextlib.suppress(OSError):
                os.remove(zwischen)


def _kennung(st: os.stat_result) -> tuple[int, int]:
    return st.st_dev, st.st_ino


def _abbild(st: os.stat_result) -> tuple[int, int, int]:
    """Identitaet und Zeitstempel: dieselbe Datei im selben Zustand."""
    return st.st_dev, st.st_ino, st.st_mtime_ns


class Sperre:
    """Die Sperrdatei der Lippen-Laeufe aller Prozesse an diesem Rechner (<ablage>/lippen.sperre).

    `nehmen` legt sie exklusiv an (O_CREAT | O_EXCL) und merkt sich ihre Identitaet (st_dev, st_ino) aus fstat; danach
    frischt ein Hintergrund-Faden ihren Zeitstempel alle SPERRE_AUFFRISCHEN_S auf, solange sie die eigene ist. Eine
    fremde Sperre wird abgewartet (warte(SPERRE_SCHRITT_S)); liegen geblieben ist sie erst, wenn ihr Zeitstempel nach
    `jetzt` mehr als SPERRE_S zurueckliegt (oder so weit in der Zukunft). Uebernommen wird sie nur unter der
    Waechterdatei UEBERNAHME (exklusiv angelegt, nach UEBERNAHME_S liegen geblieben): erst wenn die Sperre dann noch
    dieselbe Datei mit demselben Zeitstempel ist, wird sie entfernt und neu angelegt. So bekommt sie genau einer.
    `freigeben` haelt den Faden an und entfernt die Datei nur, wenn sie noch die eigene Identitaet hat. `aufgeben`
    haelt nur den Faden an: die Datei verfaellt SPERRE_S nach dem letzten Auffrischen.

    Eine liegen gebliebene Waechterdatei wird nur entfernt, wenn sie bei einem zweiten Blick dieselbe Datei mit
    demselben Zeitstempel ist. Nach dem Nehmen prueft `nehmen` einmal, dass die Datei noch die eigene ist; sonst
    wartet es weiter. Ein verweigerter Zugriff (Windows: die Datei wird eben geloescht) und ein Fehler im Dateisystem
    waehrend einer Uebernahme sind je ein weiterer Warteschritt. `nehmen` gibt mit SperreAufgegeben auf, wenn mehr
    als _VERWEIGERT_MAX Zugriffe in Folge verweigert wurden, mehr als _VERWEIGERT_MAX Uebernahmen in Folge an einem
    Fehler scheiterten (ein gelungener erster Blick setzt diesen Zaehler nicht zurueck) oder insgesamt WARTEN_MAX_S
    vergangen sind (das begrenzt auch einen lebenden Besitzer und eine Schlange von Wartenden). `zwischenschritt(name)`
    ist ein Haken fuer Tests ("alt_gesehen", "waechter_alt_gesehen", "waechter_genommen", "genommen")."""

    def __init__(self, pfad: Path, warte=time.sleep, jetzt=time.time):
        self.pfad = Path(pfad)
        self.waechter = self.pfad.with_name(UEBERNAHME)
        self._warte, self._jetzt = warte, jetzt
        self._eigen: tuple[int, int] | None = None
        self._halt: threading.Event | None = None
        self._faden: threading.Thread | None = None
        self.zwischenschritt = None
        # austauschbare Dateigriffe (Tests)
        self._oeffnen, self._stat, self._entfernen, self._schreiben = os.open, os.stat, os.remove, os.write

    def _schritt(self, name: str) -> None:
        if self.zwischenschritt is not None:
            self.zwischenschritt(name)

    def _frisch(self, mtime: float, grenze: float) -> bool:
        alter = self._jetzt() - mtime
        return -grenze <= alter <= grenze

    def _anlegen(self, pfad: Path) -> tuple[int, int]:
        """Datei exklusiv anlegen und ihre Identitaet liefern; FileExistsError, wenn es sie gibt. Der Inhalt (Nummer
        des Prozesses) ist nur ein Hinweis: scheitert das Schreiben, gilt die Datei trotzdem als angelegt."""
        fd = self._oeffnen(pfad, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        try:
            kennung = _kennung(os.fstat(fd))
            with contextlib.suppress(OSError):
                self._schreiben(fd, str(os.getpid()).encode("ascii"))
        except BaseException:
            os.close(fd)
            with contextlib.suppress(OSError):
                self._entfernen(pfad)           # eben selbst angelegt und noch frisch: niemand sonst hat sie
            raise
        os.close(fd)
        return kennung

    def _eigen_stand(self) -> bool | None:
        """True: an `pfad` liegt genau die Datei, die `nehmen` angelegt hat. False: keine Datei oder eine fremde.
        None: unbekannt, stat scheiterte voruebergehend (Windows: Zugriff verweigert, waehrend sie geloescht wird)."""
        if self._eigen is None:
            return False
        try:
            st = self._stat(self.pfad)
        except FileNotFoundError:
            return False
        except OSError:
            return None
        return _kennung(st) == self._eigen

    def besitzt(self) -> bool:
        """Liegt an `pfad` noch genau die Datei, die `nehmen` angelegt hat (sicher festgestellt)?"""
        return self._eigen_stand() is True

    def _aufgeben(self, grund: str, fehler: BaseException | None = None) -> None:
        log.warning("Lippen: Warten auf die Sperre aufgegeben (%s)", grund)
        raise SperreAufgegeben(grund) from fehler

    def nehmen(self) -> None:
        """Wartet, bis die Sperre diesem Lauf gehoert, und prueft danach einmal, dass sie noch die eigene ist (sonst
        wird weiter gewartet). Gibt mit SperreAufgegeben auf (dann haelt dieser Lauf keine Sperre und keinen Faden,
        der Waechter ist frei): nach WARTEN_MAX_S insgesamt (gemessen mit `jetzt` ab dem ersten Schritt, von nichts
        zurueckgesetzt), nach mehr als _VERWEIGERT_MAX verweigerten Zugriffen in Folge oder nach mehr als
        _VERWEIGERT_MAX gescheiterten Uebernahmen in Folge."""
        start = self._jetzt()
        verweigert = 0                          # verweigerte Zugriffe in Folge (Anlegen, erster Blick, Nachpruefen)
        gescheitert = 0                         # Uebernahmen mit Fehler im Dateisystem in Folge

        def verweigert_schritt(fehler: BaseException | None = None) -> None:
            nonlocal verweigert
            verweigert += 1
            if verweigert > _VERWEIGERT_MAX:
                self._eigen = None
                self._aufgeben("Zugriff dauerhaft verweigert", fehler)
            self._warte(SPERRE_SCHRITT_S)

        while True:
            if self._jetzt() - start > WARTEN_MAX_S:
                self._eigen = None
                self._aufgeben("Wartezeit abgelaufen")
            genommen = False
            try:
                self._eigen = self._anlegen(self.pfad)
                genommen = True
            except FileExistsError:
                pass
            except PermissionError as e:
                verweigert_schritt(e)
                continue
            if not genommen:
                try:
                    st = self._stat(self.pfad)
                except FileNotFoundError:
                    continue                    # eben freigegeben
                except PermissionError as e:
                    verweigert_schritt(e)       # wird eben geloescht: naechster Schritt
                    continue
                verweigert = 0
                if not self._frisch(st.st_mtime, SPERRE_S):
                    self._schritt("alt_gesehen")
                    ergebnis = self._uebernehmen(st)
                    if ergebnis == _FEHLER:
                        gescheitert += 1
                        if gescheitert > _VERWEIGERT_MAX:
                            self._aufgeben("Uebernahme scheitert dauerhaft")
                    else:
                        gescheitert = 0
                    genommen = ergebnis == _GENOMMEN
            if genommen:
                self._schritt("genommen")
                stand = self._eigen_stand()
                while stand is None:            # nicht pruefbar: die eigene Datei liegt vielleicht da, also nachsehen
                    verweigert_schritt()
                    stand = self._eigen_stand()
                if stand:
                    break
                log.warning("Lippen: Sperre gleich nach dem Nehmen nicht mehr die eigene, weiter warten")
                self._eigen = None
            self._warte(SPERRE_SCHRITT_S)
        self._halt = threading.Event()
        self._faden = threading.Thread(target=self._auffrischen, args=(self._halt,), name="lippen-sperre",
                                       daemon=True)
        self._faden.start()

    def _waechter_pruefen(self) -> str:
        """Eine liegen gebliebene Waechterdatei entfernen, aber nur, wenn sie bei einem zweiten Blick noch dieselbe
        Datei mit demselben Zeitstempel ist. _ANDERS, wenn nichts zu tun war oder sie inzwischen eine andere ist;
        _FEHLER, wenn ein Zugriff scheiterte."""
        try:
            st = self._stat(self.waechter)
        except FileNotFoundError:
            return _ANDERS
        except OSError:
            return _FEHLER
        if self._frisch(st.st_mtime, UEBERNAHME_S):
            return _ANDERS                      # ein anderer uebernimmt gerade
        self._schritt("waechter_alt_gesehen")
        try:
            if _abbild(self._stat(self.waechter)) != _abbild(st):
                return _ANDERS                  # inzwischen eine andere Waechterdatei
            self._entfernen(self.waechter)
        except FileNotFoundError:
            return _ANDERS
        except OSError:
            return _FEHLER
        log.warning("Lippen: liegen gebliebene Waechterdatei entfernt")
        return _ANDERS

    def _uebernehmen(self, gesehen: os.stat_result) -> str:
        """Liegen gebliebene Sperre unter der Waechterdatei uebernehmen. _GENOMMEN: sie gehoert danach diesem Lauf.
        _ANDERS: nicht noetig oder nicht jetzt (ein anderer war schneller, sie wurde aufgefrischt, der Waechter ist
        belegt). _FEHLER: ein Zugriff im Dateisystem scheiterte (verweigert). Beides ist ein Warteschritt; `nehmen`
        zaehlt _FEHLER in Folge. Die eigene Waechterdatei geht auf jedem Weg."""
        try:
            waechter = self._anlegen(self.waechter)
        except FileExistsError:
            return self._waechter_pruefen()
        except OSError:
            return _FEHLER
        try:
            self._schritt("waechter_genommen")
            try:
                jetzt_st = self._stat(self.pfad)
            except FileNotFoundError:
                jetzt_st = None
            except OSError:
                return _FEHLER
            alter = None
            if jetzt_st is not None:
                if _abbild(jetzt_st) != _abbild(gesehen) or self._frisch(jetzt_st.st_mtime, SPERRE_S):
                    return _ANDERS              # inzwischen eine andere Datei oder wieder aufgefrischt
                alter = self._jetzt() - jetzt_st.st_mtime
                try:
                    self._entfernen(self.pfad)
                except FileNotFoundError:
                    pass                        # der Besitzer hat sie eben doch selbst freigegeben
                except OSError:
                    return _FEHLER
            try:
                self._eigen = self._anlegen(self.pfad)
            except FileExistsError:
                return _ANDERS                  # ein anderer hat sie eben neu angelegt
            except OSError:
                return _FEHLER
            if alter is not None:
                log.warning("Lippen: liegen gebliebene Sperre uebernommen (%.0f s alt)", alter)
            return _GENOMMEN
        finally:
            try:
                if _kennung(self._stat(self.waechter)) == waechter:
                    self._entfernen(self.waechter)
            except FileNotFoundError:
                pass
            except OSError as e:
                log.warning("Lippen: Waechterdatei nicht entfernt (%s)", type(e).__name__)

    def _auffrischen(self, halt: threading.Event) -> None:
        """Alle SPERRE_AUFFRISCHEN_S: die eigene Datei auffrischen. Ist sie weg oder fremd, endet der Faden; laesst
        sie sich voruebergehend nicht pruefen oder nicht auffrischen, folgt die naechste Runde."""
        while not halt.wait(SPERRE_AUFFRISCHEN_S):
            stand = self._eigen_stand()
            if stand is None:
                log.warning("Lippen: Sperre gerade nicht pruefbar, naechste Runde")
                continue
            if not stand:
                log.warning("Lippen: Sperre gehoert nicht mehr diesem Lauf, kein Auffrischen")
                return
            try:
                os.utime(self.pfad)
            except OSError as e:
                log.warning("Lippen: Sperre nicht aufgefrischt (%s)", type(e).__name__)

    def _anhalten(self) -> None:
        if self._halt is not None:
            self._halt.set()
        if self._faden is not None and self._faden is not threading.current_thread():
            self._faden.join(timeout=5)
        self._halt = self._faden = None

    def freigeben(self) -> None:
        """Faden anhalten und die Datei entfernen, wenn sie noch die eigene ist; eine fremde bleibt. Wirft nie."""
        self._anhalten()
        try:
            stand = self._eigen_stand()
            if stand:
                self._entfernen(self.pfad)
            elif stand is None:
                log.warning("Lippen: Sperre nicht pruefbar, bleibt liegen, bis sie verfaellt (%d s)", SPERRE_S)
            elif self._eigen is not None:
                log.warning("Lippen: Sperre gehoert nicht mehr diesem Lauf, bleibt")
        except FileNotFoundError:
            pass
        except OSError as e:
            log.warning("Lippen: Sperre nicht freigegeben (%s)", type(e).__name__)
        self._eigen = None

    def aufgeben(self) -> None:
        """Nach einem Zeitlimit: nicht mehr auffrischen, die Datei liegen lassen (sie verfaellt nach SPERRE_S)."""
        self._anhalten()
        if self._eigen is not None:
            log.warning("Lippen: Sperre bleibt nach dem Zeitlimit liegen, bis sie verfaellt (%d s)", SPERRE_S)
        self._eigen = None


class Lippen:
    """Lippen-Laeufe einer Person fuer eine Szene. Zaehler: `ausfaelle` (Laeufe oder Vorarbeiten, die scheiterten,
    auch ein Zeitlimit und eine nicht erlaubte Adresse), `gekappt` (Fenster ueber dem Rest von max_s), `verbraucht_s`
    (Sekunden Ton, die an die Laufzeit gingen, auch bei einem gescheiterten Lauf; Treffer im Speicher kosten nichts).
    Die Adresse wird hier einmal geprueft; ist sie nicht erlaubt, nimmt `clip` nie die Sperre und zaehlt keine
    Sekunden. Nach dem ersten Zeitlimit und nachdem das Warten auf die Sperre einmal aufgegeben wurde
    (SperreAufgegeben), gibt jeder weitere Aufruf von `clip` dieser Instanz sofort None (in `ausfaelle` gezaehlt,
    ohne Sperre, ohne Warten, ohne Sekunden), damit der Rest der Szene nicht erneut wartet; `eingestellt` sagt das.
    `clip` liefert also aus drei Gruenden nichts: Obergrenze erreicht (`gekappt`), Lauf gescheitert (`ausfaelle`),
    eingestellt nach einem Zeitlimit oder aufgegebenen Warten (`ausfaelle` und `eingestellt`).
    bewegen(url, bereit, ton, ziel) -> True, False oder ZEITLIMIT, warte und jetzt sind austauschbar."""

    def __init__(self, url: str, kennung: str, fassung: str, bereit: Path, max_s: float, wurzel: Path | None = None,
                 bewegen=bewegen, warte=time.sleep, jetzt=time.time):
        self.url, self.kennung, self.fassung, self.bereit = url, kennung, fassung, Path(bereit)
        self._basis = _basis(url)
        if self._basis is None:
            log.warning("Lippen: Adresse der Laufzeit nicht erlaubt, keine Lippen")
        self.max_s = float(max_s) if _zahl(max_s) and max_s > 0 else 0.0
        self.wurzel = Path(wurzel) if wurzel is not None else None
        self._bewegen, self._warte, self._jetzt = bewegen, warte, jetzt
        self.ausfaelle = 0
        self.gekappt = 0
        self.verbraucht_s = 0.0
        self._eingestellt = False             # nach Zeitlimit oder aufgegebener Sperre: kein Lauf mehr

    @property
    def eingestellt(self) -> bool:
        """True nach einem Zeitlimit oder einem aufgegebenen Warten auf die Sperre: diese Instanz laeuft nicht mehr.
        Der Arbeiter laesst die Personen danach eine Weile vor dem Sprechen warten. Nur lesbar."""
        return self._eingestellt

    def clip(self, wav: Path, ab_s: float, dauer_s: float) -> Path | None:
        """Pfad eines Videos mit bewegten Lippen fuer `dauer_s` Sekunden der WAV ab `ab_s`, oder None: dann bekommt
        das Fenster das Standbild. Ein gelieferter Pfad ist ein geprueftes Ergebnis im Speicher. None ohne Zaehler bei
        einem Fenster unter FENSTER_MIN_S oder ungueltigen Zahlen; None mit `gekappt` ueber dem Rest von max_s; None
        mit `ausfaelle` bei jedem gescheiterten oder abgelaufenen Lauf. Wirft nie (ausser einem Abbruch wie Strg+C).
        Die Sperrdatei ist danach frei, ausser nach einem Zeitlimit: dann verfaellt sie SPERRE_S spaeter."""
        if not _zahl(ab_s) or not _zahl(dauer_s) or ab_s < 0 or dauer_s < FENSTER_MIN_S:
            return None
        if self._basis is None or self._eingestellt:
            self.ausfaelle += 1                 # nicht erlaubte Adresse, schon ein Zeitlimit oder aufgegebene Sperre
            return None
        if dauer_s > self.max_s - self.verbraucht_s:
            self.gekappt += 1
            log.info("Lippen: Fenster ueber der Obergrenze der Szene (%.1f s), Standbild", dauer_s)
            return None
        try:
            pfad = self._clip(Path(wav), float(ab_s), float(dauer_s))
        except Exception as e:  # noqa: BLE001 - kein Lauf wirft hinaus
            log.warning("Lippen: Lippen-Clip gescheitert (%s)", type(e).__name__)
            pfad = None
        if pfad is None:
            self.ausfaelle += 1
        return pfad

    def _clip(self, wav: Path, ab_s: float, dauer_s: float) -> Path | None:
        if not (isinstance(self.kennung, str) and video_figuren.KENNUNG_MUSTER.fullmatch(self.kennung)
                and isinstance(self.fassung, str) and video_figuren.FASSUNG_MUSTER.fullmatch(self.fassung)):
            log.warning("Lippen: ungueltige Kennung oder Fassung, kein Lauf")
            return None
        wurzel = self.wurzel if self.wurzel is not None else video_figuren.ablage()
        figur = wurzel / self.kennung
        if not figur.is_dir() or video_figuren.verknuepfung(figur):
            log.warning("Lippen: Ordner der Person fehlt, kein Lauf")
            return None
        zwischen = Path(tempfile.mkdtemp(dir=figur, prefix=_TEMP_PRAEFIX, suffix=_TEMP_ENDUNG))
        try:
            stueck = zwischen / "ton.wav"
            if not ton_stueck(wav, ab_s, dauer_s, stueck):
                return None
            schluessel = hashlib.sha256(stueck.read_bytes()).hexdigest()
            ziel = video_figuren.lippen_pfad(self.kennung, self.fassung, schluessel, wurzel)
            if ziel is None:
                log.warning("Lippen: Speicher der Lippen-Clips nicht nutzbar, kein Lauf")
                return None
            if self._im_speicher(ziel):
                return ziel
            sperre = Sperre(wurzel / video_figuren.SPERRE, self._warte, self._jetzt)
            try:
                sperre.nehmen()
            except SperreAufgegeben:
                self._eingestellt = True        # der Rest der Szene wartet nicht noch einmal
                return None
            zeitlimit = False
            try:
                if self._im_speicher(ziel):
                    return ziel                 # ein anderer Prozess hat denselben Ton eben gebaut
                self.verbraucht_s += _wav_dauer(stueck)
                ergebnis = zwischen / "lippen.mp4"
                try:
                    antwort = self._bewegen(self._basis, self.bereit, stueck, ergebnis)
                except TimeoutError:
                    antwort = ZEITLIMIT
                except Exception as e:  # noqa: BLE001 - ein fremdes bewegen darf nicht hinaus werfen
                    log.warning("Lippen: Lauf gescheitert (%s)", type(e).__name__)
                    antwort = False
                if antwort is ZEITLIMIT:
                    zeitlimit = self._eingestellt = True
                    return None
                if antwort is not True or not ergebnis.is_file():
                    return None
                os.replace(ergebnis, ziel)
            finally:
                if zeitlimit:
                    sperre.aufgeben()
                else:
                    sperre.freigeben()
            video_figuren.lippen_begrenzen(self.kennung, self.fassung, wurzel)
            return ziel
        finally:
            shutil.rmtree(zwischen, ignore_errors=True)

    @staticmethod
    def _im_speicher(ziel: Path) -> bool:
        if not ziel.is_file() or video_figuren.verknuepfung(ziel) or ziel.stat().st_size == 0:
            return False
        with contextlib.suppress(OSError):
            os.utime(ziel)                      # zuletzt genutzt: lippen_begrenzen behaelt ihn
        return True


# --- Felder der Figur ---------------------------------------------------------------------------------------------

def figur_felder(w: Werte, holen_bild, holen_clip, vorbereiten=vorbereiten) -> dict:
    """Felder der Figur einer Marke fuer die Szenen. {} = ohne Figur. Ein Feld "grund" heisst: die Figur ist noch
    nicht bereit, und es gibt kein Feld "figur". Bei PERSON_NICHT_BEREIT (eine Person) wartet der Aufrufer und baut
    die Szene nicht (sie spraeche sonst ohne die Person); bei FIGUR_NICHT_BEREIT (eine Bildfigur der Ablage) baut er
    die Szene ohne Figur und gibt dem Werk einen Hinweis. Sonst figur, figur_name, schild, figur_art ("mundbilder"
    oder "person"); eine Figur der Ablage dazu figur_ablage und figur_fassung, eine Person dazu figur_bereit (Pfad von
    bereit.mp4) und kennzeichen KENNZEICHEN. holen_bild(kennung, bild) -> bytes, holen_clip(kennung) -> bytes,
    vorbereiten(quelle, ordner, ausschnitt) -> True wie `vorbereiten`. Wirft nie."""
    person = getattr(w, "figur_art", "") == "person"
    try:
        if w.figur is None:
            return {}
        felder = {"figur": w.figur, "figur_name": w.figur_name, "schild": w.schild, "figur_art": "mundbilder"}
        if person:
            satz = video_figuren.person_dateien(w.figur, w.figur_fassung, w.figur_ausschnitt, holen_clip,
                                                vorbereiten)
            if set(satz) != {"bereit", *video_figuren.BILDER}:
                log.warning("Lippen: Person nicht bereit, das Werk wartet")
                return {"grund": PERSON_NICHT_BEREIT}
            bereit = satz["bereit"]
            return {**felder, "figur_art": "person", "figur_ablage": str(bereit.parent.parent.parent),
                    "figur_fassung": w.figur_fassung, "figur_bereit": str(bereit), "kennzeichen": KENNZEICHEN}
        if w.figur_quelle == "ablage":
            gefunden = video_setup.figur_ablage(w, holen_bild)
            if gefunden is None:
                log.warning("Lippen: Figur der Ablage nicht bereit, die Szene entsteht ohne sie")
                return {"grund": FIGUR_NICHT_BEREIT}
            return {**felder, "figur_ablage": str(gefunden[0]), "figur_fassung": gefunden[1]}
        return felder
    except Exception as e:  # noqa: BLE001 - eine kaputte Eingabe heisst nicht bereit
        log.warning("Lippen: Felder der Figur nicht bestimmt (%s)", type(e).__name__)
        return {"grund": PERSON_NICHT_BEREIT if person else FIGUR_NICHT_BEREIT}
