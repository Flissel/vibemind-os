"""Stimme der Video-Werkbank am PC (11.11.2026): spricht eine Szene Satz fuer Satz ueber /satz des
Ton-Dienstes (claw/ton_dienst.py, 127.0.0.1:8138) und liefert die Dauer jedes Satzes.

Jeder Satz bekommt den vorigen und den naechsten als Kontext (Satzmelodie bei ElevenLabs). Die Saetze
werden mit PAUSE_S Stille zu EINER WAV zusammengefuegt; Start und Dauer jedes Satzes stammen aus den
tatsaechlich geschriebenen Daten, nicht aus Kopfzeilen des Dienstes.

Eine Szene hat nie zwei Stimmen, und die Werkbank hat keine Ersatzstimme (Pruefer 15.12.2026): faellt
ElevenLabs mitten in der Szene aus (Antwort 502 mit X-Ton-Engine-Fehler) - oder melden die Saetze
verschiedene Engines -, endet die Szene mit StimmeFehler (`elevenlabs` = True) und wird ueber „Nochmal
versuchen“ neu ausgeloest. Frueher sprach dann die ganze Szene lokal; damit bekam sie still eine andere Stimme
als der Rest des Videos. Spricht der Dienst von Anfang an lokal, melden alle Saetze dieselbe lokale Engine und
nichts davon greift. `rueckfall` bleibt im Ergebnis (immer False). Fehlertexte: kurze Saetze oder Typnamen,
nie der Sprechtext.

Tagesgrenze (Brief 5, 15.12.2026): `Tageszaehler` fuehrt am PC eine Zeile je mit ElevenLabs gesprochener Szene
(%LOCALAPPDATA%\\VibeMind\\elevenlabs_tag\\<JJJJ-MM-TT>.jsonl, gleiche Machart wie die Abo-Tagesdatei:
O_APPEND, ein write je Zeile, fuehrender Zeilenumbruch). Eine Zeile nennt nur Art, Zeit, Auftrags-Kurzkennung,
Szenennummer, Weg und Ergebnis - nie Text, Schluessel oder Stimmen-ID. Die Grenze kommt aus
WERKBANK_ELEVENLABS_TAG (`tagesgrenze`); geprueft und gebucht wird im Werkbank-Arbeiter.

Ohne Sprech-Dienst (29.11.2026, Felix: "ElevenLabs einschalten, so dass der Ton-Dienst ausbleiben kann"):
mit WERKBANK_STIMME=elevenlabs spricht die Werkbank jeden Satz direkt ueber die ElevenLabs-API (dieselbe
Funktion wie im Sprech-Dienst, claw/ton_dienst.py). Der Schluessel ELEVENLABS_API_KEY kommt aus der Umgebung
oder aus Vibemind_V1/.env, die Stimme aus TON_ELEVENLABS_STIMMEN ({"standard": "<voice_id>"}). Eine lokale
Stimme gibt es in diesem Modus nicht: faellt ElevenLabs aus, scheitert die Szene mit einem klaren Satz.

Takt (22.12.2026, Hochformat): mit `takt=True` wird jeder Satz am echten Ton zugeschnitten (video_takt), mit der
festen Atempause des Musters aneinandergesetzt und mit Wort-Zeiten versehen (video_worte). Der Sendeweg bleibt
derselbe; ohne Takt bleibt die Ausgabe wie bisher."""
from __future__ import annotations

import io
import json
import logging
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
import wave
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from spaces.marketing.claw.video_saetze import saetze as saetze_trennen
from spaces.marketing.workers import video_takt, video_worte
from spaces.marketing.workers.video_worte import Wort

LOG = logging.getLogger("video_stimme")
DIENST = os.environ.get("TON_DIENST_URL", "http://127.0.0.1:8138")
PAUSE_S = 0.15                 # Stille zwischen zwei Saetzen
ZIEL_RATE = 48000              # gemeinsame Rate, wenn die Saetze verschieden ankommen
SATZ_ZEITLIMIT_S = 300         # ein Satz; der erste laedt das Modell
TAG_VORGABE = 40               # Szenen am Tag ueber ElevenLabs, wenn WERKBANK_ELEVENLABS_TAG fehlt oder ungueltig ist
_TAG_WERT = re.compile(r"[0-9]{1,6}")
_GRENZE_GEWARNT = False        # die Warnzeile zu einem ungueltigen Wert nur einmal je Prozess


class StimmeFehler(Exception):
    """Die Szene konnte nicht gesprochen werden. `grund` ist ein kurzer deutscher Satz oder Typname.
    `elevenlabs` = True: ElevenLabs sollte sprechen (und hat womoeglich schon Saetze gesprochen)."""

    def __init__(self, grund: str, elevenlabs: bool = False):
        super().__init__(grund)
        self.grund = grund
        self.elevenlabs = elevenlabs


class ZaehlerFehler(Exception):
    """Der Tageszaehler liess sich nicht lesen oder schreiben (nur der Typname, nie ein Pfad)."""


def tagesgrenze() -> int:
    """Hoechstzahl der Szenen am Tag ueber ElevenLabs: WERKBANK_ELEVENLABS_TAG (ganze Zahl ab 0), sonst
    TAG_VORGABE. Ein ungueltiger Wert gilt wie die Vorgabe; dazu eine Warnzeile ohne den Wert."""
    global _GRENZE_GEWARNT
    roh = os.environ.get("WERKBANK_ELEVENLABS_TAG", "").strip()
    if not roh:
        return TAG_VORGABE
    if _TAG_WERT.fullmatch(roh):
        return int(roh)
    if not _GRENZE_GEWARNT:
        _GRENZE_GEWARNT = True
        LOG.warning("WERKBANK_ELEVENLABS_TAG ist keine ganze Zahl - es gilt die Vorgabe %d", TAG_VORGABE)
    return TAG_VORGABE


class Tageszaehler:
    """Zaehldatei je Tag fuer das Sprechen ueber ElevenLabs. Zeilen mit art "sprechen" zaehlen (eine je Szene),
    "ergebnis"-Zeilen nicht; eine unlesbare Zeile zaehlt vorsichtshalber mit. Ein Schreiber (der Arbeiter), also
    keine Sperre. Jeder Lese- oder Schreibfehler wird ZaehlerFehler (fail-closed beim Aufrufer)."""

    def __init__(self, ordner: Path | None = None, heute=date.today, jetzt=datetime.now):
        self._ordner, self._heute, self._jetzt = ordner, heute, jetzt

    def ordner(self) -> Path:
        if self._ordner is not None:
            return Path(self._ordner)
        wurzel = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(wurzel) / "VibeMind" / "elevenlabs_tag"

    def _datei(self) -> Path:
        return self.ordner() / f"{self._heute():%Y-%m-%d}.jsonl"

    def stand(self) -> tuple[int, bool]:
        """(gezaehlte Szenen heute, hat heute der Sprech-Dienst ueber ElevenLabs gesprochen)."""
        datei = self._datei()
        try:
            if not datei.exists():
                return 0, False
            roh = datei.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            raise ZaehlerFehler(type(e).__name__) from None
        zahl, dienst = 0, False
        for zeile in roh.splitlines():
            if not zeile.strip():
                continue
            try:
                z = json.loads(zeile)
            except ValueError:
                zahl += 1
                continue
            if not isinstance(z, dict):
                zahl += 1
                continue
            if z.get("art") == "sprechen":
                zahl += 1
            dienst = dienst or z.get("weg") == "dienst"
        return zahl, dienst

    def schreibbar(self) -> None:
        """Ordner und Tagesdatei zum Anhaengen oeffnen, ohne etwas zu schreiben."""
        try:
            datei = self._datei()
            datei.parent.mkdir(parents=True, exist_ok=True)
            os.close(os.open(datei, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o644))
        except OSError as e:
            raise ZaehlerFehler(type(e).__name__) from None

    def buchen(self, art: str, auftrag8: str, szene: int, weg: str, ergebnis: str) -> None:
        zeile = {"art": art, "zeit": self._jetzt().isoformat(timespec="seconds"), "auftrag": str(auftrag8)[:8],
                 "szene": int(szene), "weg": weg, "ergebnis": ergebnis}
        daten = ("\n" + json.dumps(zeile, ensure_ascii=False) + "\n").encode("utf-8")
        try:
            datei = self._datei()
            datei.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(datei, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o644)
            try:
                os.write(fd, daten)
            finally:
                os.close(fd)
        except OSError as e:
            raise ZaehlerFehler(type(e).__name__) from None


@dataclass
class Satz:
    text: str
    start_s: float
    dauer_s: float
    # nur im Takt: Wort-Zeiten in Szenenzeit, Dateiname der Aufnahme vor dem Zuschnitt, Schnittstellen in ihr
    worte: list[Wort] = field(default_factory=list)
    aufnahme: str = ""
    schnitt: tuple[float, float] | None = None


@dataclass
class Gesprochen:
    saetze: list[Satz]
    engine: str            # 'elevenlabs' | 'chatterbox' - eine Engine fuer die ganze Szene
    rueckfall: bool        # frueher: die Szene kam komplett lokal; seit 15.12. von szene_sprechen immer False
    wav: Path
    dauer_s: float
    takt: bool = False     # Saetze am Ton zugeschnitten, mit Atempause und Wort-Zeiten
    worte_quelle: str = ""  # im Takt: "erkannt" oder "geschaetzt" (sobald ein Satz geschaetzt ist)


def _post(nutzlast: dict, url: str | None = None) -> tuple[int, dict, bytes]:
    """POST /satz -> (status, Kopfzeilen, Rumpf). HTTP-Fehlerstatus kommen als Rueckgabe, nicht als Ausnahme."""
    req = urllib.request.Request((url or DIENST) + "/satz", data=json.dumps(nutzlast).encode("utf-8"),
                                 method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=SATZ_ZEITLIMIT_S) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), b""


def direkt_elevenlabs() -> bool:
    """WERKBANK_STIMME=elevenlabs: direkt ueber ElevenLabs sprechen, der Sprech-Dienst bleibt aus."""
    return os.environ.get("WERKBANK_STIMME", "").strip().lower() == "elevenlabs"


def _schluessel_laden() -> bool:
    """ELEVENLABS_API_KEY aus Vibemind_V1/.env in die Umgebung holen, wenn er dort fehlt. Der Wert wird nie
    ausgegeben. True, wenn danach ein Schluessel da ist."""
    if os.environ.get("ELEVENLABS_API_KEY", "").strip():
        return True
    datei = Path(__file__).resolve().parents[4] / ".env"
    try:
        zeilen = datei.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    for zeile in zeilen:
        if zeile.strip().startswith("ELEVENLABS_API_KEY="):
            wert = zeile.split("=", 1)[1].strip().strip('"').strip("'").strip()
            if wert:
                os.environ["ELEVENLABS_API_KEY"] = wert
                return True
    return False


def _post_elevenlabs(nutzlast: dict) -> tuple[int, dict, bytes]:
    """Wie `_post`, aber ohne Sprech-Dienst: ein Satz direkt ueber ElevenLabs. Antwortform wie /satz:
    200 + X-Ton-Engine, 502 + X-Ton-Engine-Fehler bei einem Ausfall von ElevenLabs, 503 fuer die lokale Stimme
    (die es in diesem Modus nicht gibt)."""
    from spaces.marketing.claw import ton_dienst   # erst hier: nur dieser Modus braucht das Modul
    if nutzlast.get("engine") == "chatterbox" or not _schluessel_laden():
        return 503, {}, b""
    extra = {"aussprache": nutzlast["aussprache"]} if isinstance(nutzlast.get("aussprache"), dict) else {}
    try:
        wav = ton_dienst.sprechen_elevenlabs(str(nutzlast.get("text") or ""), str(nutzlast.get("sprache") or "de"),
                                             str(nutzlast.get("stimme") or "standard"),
                                             vorher=str(nutzlast.get("vorher") or ""),
                                             nachher=str(nutzlast.get("nachher") or ""), **extra)
        wav = ton_dienst._stille_gekuerzt(wav)
    except ton_dienst.ElevenLabsFehler as e:
        return 502, {"X-Ton-Engine-Fehler": str(e)[:80]}, b""
    except (RuntimeError, OSError) as e:            # ffmpeg beim Kuerzen der Stille
        return 502, {"X-Ton-Engine-Fehler": type(e).__name__}, b""
    return 200, {"X-Ton-Engine": "elevenlabs"}, wav


# --- Bekannte Stimmen (Brief 9, 15.12.2026) ------------------------------------------------------------------------
# Welche Stimmnamen kennt dieser Sprech-Rechner? Nur die SCHLUESSELNAMEN, nie die Stimmen-IDs: der Arbeiter meldet
# sie der API (fuer die Auswahl auf der Seite) und prueft damit eine gewaehlte Stimme vor dem Sprechen.
STIMME_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")        # wie Migration 116
_STIMME_ID = re.compile(r"[A-Za-z0-9]{8,64}")                 # wie ton_dienst.elevenlabs_stimme


@dataclass(frozen=True)
class Stimmen:
    """namen: die eingetragenen Namen; None = hier nicht feststellbar. standard_ersatz: direkter Weg, eine nicht
    eingetragene MARKENSTIMME spricht (wie bisher) mit der Standardstimme und wird ehrlich als "standard" gemeldet."""
    namen: frozenset | None
    standard_ersatz: bool


def bekannte_stimmen() -> Stimmen:
    """Direkter Weg (WERKBANK_STIMME=elevenlabs): die Schluessel aus TON_ELEVENLABS_STIMMEN, deren Wert eine
    gueltige ID ist (die Werte bleiben hier). Weg ueber den Sprech-Dienst: die Stimmproben <name>.wav in
    TON_STIMMEN_ORDNER plus "standard"; ohne lesbaren Ordner nicht feststellbar (None)."""
    if direkt_elevenlabs():
        try:
            roh = json.loads(os.environ.get("TON_ELEVENLABS_STIMMEN", "") or "{}")
        except ValueError:
            roh = {}
        if not isinstance(roh, dict):
            roh = {}
        return Stimmen(frozenset(k for k, v in roh.items() if isinstance(k, str) and STIMME_NAME.fullmatch(k)
                                 and isinstance(v, str) and _STIMME_ID.fullmatch(v)), True)
    ordner = os.environ.get("TON_STIMMEN_ORDNER", "").strip()
    if not ordner or not Path(ordner).is_dir():
        return Stimmen(None, False)
    try:
        namen = {p.stem for p in Path(ordner).glob("*.wav") if p.is_file() and STIMME_NAME.fullmatch(p.stem)}
    except OSError:
        return Stimmen(None, False)
    return Stimmen(frozenset(namen | {"standard"}), False)


def stimme_bereit(url: str | None = None) -> bool:
    """Ist der Sprech-Dienst bereit, eine Szene anzunehmen? /healthz mit "modell": "laedt" oder "defekt" = nein
    (die Szene liefe in das 503 nach der Wartezeit); "geladen", "nicht-geladen" (Laden bei Bedarf) und ein alter
    Dienst mit dem Rumpf "ok" = ja. Dienst nicht erreichbar = nein.
    Im Modus WERKBANK_STIMME=elevenlabs gibt es keinen Dienst: bereit, wenn Schluessel und Stimme da sind."""
    if direkt_elevenlabs() and url is None:
        from spaces.marketing.claw import ton_dienst
        try:
            ton_dienst.elevenlabs_stimme("standard")
        except ton_dienst.ElevenLabsFehler:
            return False
        return _schluessel_laden()
    try:
        with urllib.request.urlopen((url or DIENST) + "/healthz", timeout=3) as r:
            if r.status != 200:
                return False
            try:
                daten = json.loads(r.read())
            except ValueError:
                return True
    except (urllib.error.URLError, OSError):
        return False
    return not (isinstance(daten, dict) and daten.get("modell") in ("laedt", "defekt"))


def _kopf(kopf: dict, name: str) -> str:
    return next((str(w) for k, w in kopf.items() if k.lower() == name.lower()), "")


def _lesen(wav: bytes) -> tuple[tuple[int, int, int], bytes]:
    """((Rate, Kanaele, Bytes je Sample), Rohdaten) aus einer WAV."""
    try:
        with wave.open(io.BytesIO(wav)) as w:
            return (w.getframerate(), w.getnchannels(), w.getsampwidth()), w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        raise StimmeFehler("Der Sprech-Dienst lieferte kein lesbares Audio.") from None


def _auf_48k(quelle: Path, ziel: Path) -> None:
    """ffmpeg: mono, 16 Bit, ZIEL_RATE."""
    lauf = subprocess.run([os.environ.get("TON_FFMPEG") or "ffmpeg", "-hide_banner", "-nostdin", "-loglevel",
                           "error", "-y", "-i", str(quelle), "-ac", "1", "-ar", str(ZIEL_RATE),
                           "-c:a", "pcm_s16le", str(ziel)], capture_output=True, text=True, timeout=120)
    if lauf.returncode != 0 or not ziel.is_file():
        raise StimmeFehler("Die Saetze liessen sich nicht auf eine Rate bringen (ffmpeg).")


def _vereinheitlichen(wavs: list[bytes]) -> list[tuple[tuple[int, int, int], bytes]]:
    teile = [_lesen(w) for w in wavs]
    if len({fmt for fmt, _ in teile}) == 1 and teile[0][0][1:] == (1, 2):
        return teile
    neu = []
    with tempfile.TemporaryDirectory(prefix="video_stimme_") as tmp:
        for i, w in enumerate(wavs):
            quelle, ziel = Path(tmp) / f"in-{i:03d}.wav", Path(tmp) / f"aus-{i:03d}.wav"
            quelle.write_bytes(w)
            _auf_48k(quelle, ziel)
            neu.append(_lesen(ziel.read_bytes()))
    return neu


def _durchlauf(teile: list[str], stimme: str, sprache: str, engine: str, senden,
               aussprache: dict[str, str] | None = None) -> tuple[str, list[bytes]] | None:
    """Alle Saetze mit einer Engine-Vorgabe sprechen. None = ElevenLabs fiel aus (502 mit X-Ton-Engine-Fehler,
    nur bei engine='auto'; danach wird kein Satz mehr geschickt). Ergebnis (engine, wavs); melden die Saetze
    verschiedene Engines, ist die Szene gemischt -> StimmeFehler. aussprache: die verbundene Liste, geht in jede
    Nutzlast (nur wenn nicht leer)."""
    wavs, engines = [], set()
    for i, text in enumerate(teile):
        nutzlast = {"text": text, "vorher": teile[i - 1] if i > 0 else "",
                    "nachher": teile[i + 1] if i + 1 < len(teile) else "",
                    "sprache": sprache, "stimme": stimme, "engine": engine}
        if aussprache:
            nutzlast["aussprache"] = aussprache
        try:
            status, kopf, rumpf = senden(nutzlast)
        except (OSError, ValueError) as e:     # Dienst weg, Zeitlimit, kaputte Antwort
            raise StimmeFehler(f"Der Sprech-Dienst ist nicht erreichbar ({type(e).__name__}).") from None
        if status == 502 and _kopf(kopf, "X-Ton-Engine-Fehler") and engine == "auto":
            return None
        if status != 200:
            raise StimmeFehler(f"Der Sprech-Dienst antwortete mit Status {status}.")
        engines.add(_kopf(kopf, "X-Ton-Engine") or "unbekannt")
        wavs.append(rumpf)
    if len(engines) != 1:
        raise StimmeFehler("Der Sprech-Dienst lieferte keine einheitliche Stimme; eine Ersatzstimme gibt es in "
                           "der Werkbank nicht.", elevenlabs="elevenlabs" in engines)
    return engines.pop(), wavs


def _versatz(daten: bytes, rate: int, schnitt: video_takt.Zuschnitt) -> float:
    """Wo der zugeschnittene Satz in der Aufnahme beginnt, in Sekunden; negativ, wenn vor ihm Stille angefuegt wurde.
    `ab_s` ist dort auf 0 begrenzt, also wird der aufgefuellte Rand aus dem ersten Abschnitt mit Ton bestimmt (wie in
    video_takt.zuschneiden)."""
    if schnitt.ab_s > 0:
        return schnitt.ab_s
    p = video_takt.pegel(daten, rate)
    schwelle = video_takt.AUSKLANG_ANTEIL * video_takt.laut(p)
    erster = next(i for i, x in enumerate(p) if x > schwelle)     # gibt es: zuschneiden hat Ton gefunden
    return (erster * round(video_takt.ABSCHNITT_S * rate) - round(video_takt.RAND_VOR_S * rate)) / rate


def _erkennen(erkenner, wav: Path, sprache: str, nr: int) -> video_worte.Erkannt | None:
    # ohne Erkennung wird geschaetzt; ein Fehler der Erkennung bricht die Szene nie ab
    try:
        return erkenner(wav, sprache)
    except Exception as fehler:
        LOG.warning("Wort-Zeiten: Erkennung fuer Satz %d nicht moeglich (%s) - es wird geschaetzt", nr,
                    type(fehler).__name__)
        return None


def _im_takt(teile: list[str], gelesen: list[tuple[tuple[int, int, int], bytes]], ordner: Path, engine: str,
             sprache: str, endhalt_s: float, erkenner) -> Gesprochen:
    """Takt: `_im_takt_schreiben`. Gesprochen ist hier schon; scheitert danach ein Schreibzugriff (OSError), sagt der
    Fehler, ob die bezahlte Stimme sprach, damit der Arbeiter das bucht. Der Grund nennt keinen Pfad."""
    try:
        return _im_takt_schreiben(teile, gelesen, ordner, engine, sprache, endhalt_s, erkenner)
    except OSError:
        raise StimmeFehler("Die Aufnahme der Stimme ließ sich nicht schreiben.",
                           elevenlabs=engine == "elevenlabs") from None


def _im_takt_schreiben(teile: list[str], gelesen: list[tuple[tuple[int, int, int], bytes]], ordner: Path,
                       engine: str, sprache: str, endhalt_s: float, erkenner) -> Gesprochen:
    """Takt (Hochformat): jede Aufnahme unveraendert als ordner/satz-NN.wav, dann am Ton zugeschnitten und mit
    VORLAUF_S davor, ATEMPAUSE_S dazwischen und endhalt_s (sonst NACHLAUF_S) danach zu stimme.wav gefuegt; das Ende
    auf ganze Bilder aufgerundet. Die Daten sind nach _vereinheitlichen mono 16 Bit mit einer Rate.
    Klingt ein Satz leise aus (Zuschnitt.leise_nach_s ueber RAND_NACH_S), wird die Atempause nach ihm um diesen Rest
    gekuerzt, hoechstens bis PAUSE_MIN_S: so bleibt die gehoerte Luft die des Musters, und das Satzende bleibt ganz."""
    rate = gelesen[0][0][0]
    ordner.mkdir(parents=True, exist_ok=True)
    stuecke, liste, quellen, leise = [], [], set(), []
    for nr, (satz_text, (_, daten)) in enumerate(zip(teile, gelesen), start=1):
        aufnahme = ordner / f"satz-{nr:02d}.wav"
        with wave.open(str(aufnahme), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(daten)
        try:
            schnitt = video_takt.zuschneiden(daten, rate)
        except video_takt.TaktFehler:
            # gesprochen ist schon: hat die bezahlte Stimme gesprochen, muss der Arbeiter das buchen
            raise StimmeFehler(f"Der Sprech-Dienst lieferte einen Satz ohne hörbare Sprache (Satz {nr}).",
                               elevenlabs=engine == "elevenlabs") from None
        erkannt = _erkennen(erkenner, aufnahme, sprache, nr)
        if erkannt is not None:     # Zeiten der Aufnahme -> Zeiten im zugeschnittenen Satz
            v = _versatz(daten, rate, schnitt)
            erkannt = [(t, max(0.0, a - v), max(0.0, e - v)) for t, a, e in erkannt]
        worte, quelle = video_worte.satz_worte(satz_text, schnitt.daten, rate, erkannt)
        quellen.add(quelle)
        stuecke.append(schnitt.daten)
        leise.append(max(0.0, schnitt.leise_nach_s - video_takt.RAND_NACH_S))
        liste.append(Satz(satz_text, 0.0, len(schnitt.daten) // 2 / rate, worte=worte, aufnahme=aufnahme.name,
                          schnitt=(schnitt.ab_s, schnitt.bis_s)))

    def still(s: float) -> bytes:
        return b"\x00\x00" * round(s * rate)

    ziel = ordner / "stimme.wav"
    gesamt = 0
    with wave.open(str(ziel), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        for i, (satz, daten) in enumerate(zip(liste, stuecke)):
            # Grenze: Nachlauf und Vorlauf an der Szenengrenze haengen an der Szenenblende und werden nicht gekuerzt;
            # klingt der letzte Satz einer Szene leise aus, wird die Luft zur naechsten Szene entsprechend laenger
            pause = max(video_takt.PAUSE_MIN_S, video_takt.ATEMPAUSE_S - leise[i - 1]) if i else video_takt.VORLAUF_S
            luft = still(pause)
            w.writeframes(luft)
            gesamt += len(luft) // 2
            satz.start_s = gesamt / rate
            satz.worte = [Wort(x.text, x.start_s + satz.start_s, x.ende_s + satz.start_s) for x in satz.worte]
            w.writeframes(daten)
            gesamt += len(daten) // 2
        bis = gesamt + round((endhalt_s if endhalt_s > 0 else video_takt.NACHLAUF_S) * rate)
        bilder = -(-bis * video_takt.FPS // rate)                     # aufgerundet auf ganze Bilder
        voll = -(-bilder * rate // video_takt.FPS)
        w.writeframes(b"\x00\x00" * (voll - gesamt))
        gesamt = voll
    return Gesprochen(saetze=liste, engine=engine, rueckfall=False, wav=ziel, dauer_s=gesamt / rate, takt=True,
                      worte_quelle="geschaetzt" if "geschaetzt" in quellen else "erkannt")


def szene_sprechen(text: str, stimme: str, ordner: Path, senden=None, sprache: str = "de",
                   aussprache: dict | None = None, *, takt: bool = False, endhalt_s: float = 0.0,
                   erkenner=None) -> Gesprochen:
    """Szenentext -> eine WAV `ordner/stimme.wav` plus Start und Dauer je Satz. `stimme` nennt der Aufrufer
    (Stimmprobe im Ordner des Dienstes); hier steht kein Stimmname fest.
    aussprache (Brief 6): die Liste der Firma des Werks. Sie wird hier mit der gemeinsamen Liste dieses Rechners
    verbunden (die Firma geht vor) und geht an beide Wege gleich: als Feld `aussprache` im /satz-Rumpf bzw. an
    sprechen_elevenlabs. Ersetzt wird erst beim Sprechen; die Saetze (Untertitel) behalten den Originaltext. Ohne
    Angabe (None) bleibt alles wie bisher.
    takt (22.12.2026, Hochformat): Saetze am echten Ton zugeschnitten, mit fester Atempause und Wort-Zeiten
    (`_im_takt`); endhalt_s > 0 ersetzt den Nachlauf nach dem letzten Satz. erkenner(wav, sprache) liefert die
    Wort-Zeiten einer Aufnahme, Vorgabe video_worte.erkennen. Ohne takt bleibt die Ausgabe wie bisher; der Sendeweg
    ist in beiden Faellen derselbe."""
    direkt = senden is None and direkt_elevenlabs()
    if senden is None:
        senden = _post_elevenlabs if direkt else _post
    teile = saetze_trennen(text)
    if not teile:
        raise StimmeFehler("Kein Text zum Sprechen.")
    if direkt and not _schluessel_laden():
        raise StimmeFehler("Der ElevenLabs-Schluessel fehlt (ELEVENLABS_API_KEY).")
    verzeichnis = None
    if aussprache is not None:
        from spaces.marketing.claw import ton_dienst
        verzeichnis = ton_dienst.aussprache_verbinden(aussprache)
    ergebnis = _durchlauf(teile, stimme, sprache, "auto", senden, verzeichnis)
    if ergebnis is None and direkt:
        raise StimmeFehler("ElevenLabs hat die Szene nicht gesprochen; eine lokale Stimme gibt es in diesem Modus "
                           "nicht.", elevenlabs=True)
    if ergebnis is None:     # kein Rueckfall auf eine lokale Stimme (Pruefer 15.12.): die Szene scheitert
        raise StimmeFehler("ElevenLabs hat die Szene nicht gesprochen; eine Ersatzstimme gibt es in der Werkbank "
                           "nicht.", elevenlabs=True)
    engine, wavs = ergebnis

    gelesen = _vereinheitlichen(wavs)
    if takt:
        return _im_takt(teile, gelesen, Path(ordner), engine, sprache, endhalt_s,
                        video_worte.erkennen if erkenner is None else erkenner)
    (rate, kanaele, breite) = gelesen[0][0]
    pause = b"\x00" * (round(PAUSE_S * rate) * kanaele * breite)
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    ziel = ordner / "stimme.wav"
    liste, gesamt = [], 0
    with wave.open(str(ziel), "wb") as w:
        w.setnchannels(kanaele)
        w.setsampwidth(breite)
        w.setframerate(rate)
        for i, (satz_text, (_, daten)) in enumerate(zip(teile, gelesen)):
            if i > 0:
                w.writeframes(pause)
                gesamt += len(pause) // (kanaele * breite)
            frames = len(daten) // (kanaele * breite)
            liste.append(Satz(satz_text, gesamt / rate, frames / rate))
            w.writeframes(daten)
            gesamt += frames
    return Gesprochen(saetze=liste, engine=engine, rueckfall=False, wav=ziel, dauer_s=gesamt / rate)
