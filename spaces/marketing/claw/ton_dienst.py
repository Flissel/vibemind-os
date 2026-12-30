"""Sprech-Dienst fuer Podcasts (17.10.2026): Chatterbox Multilingual lokal am PC, nur 127.0.0.1.

Laeuft in der eigenen Chatterbox-Umgebung (Torch + CUDA), NICHT im gemeinsamen .venv:
    C:\\Users\\User\\ClaudeWork\\chatterbox-venv\\Scripts\\python.exe -m spaces.marketing.claw.ton_dienst

    GET  /healthz   -> 200 {"ok": true, "modell": "geladen|laedt|nicht-geladen"} (laedt das Modell nicht)
    POST /sprechen  {"text": "...", "sprache": "de", "stimme": "anna"}  -> audio/wav
    POST /satz      {"text", "vorher"?, "nachher"?, "sprache"?, "stimme"?, "engine"?: auto|chatterbox}
                    -> audio/wav, Kopf X-Ton-Engine, X-Ton-Dauer-S; ElevenLabs-Ausfall = 502 + X-Ton-Engine-Fehler
                    (Video-Werkbank: Satz fuer Satz, kein stiller Rueckfall)
    POST /voiceover Lauras Sidecar-Vertrag (Video-Claw, 17.10.2026): {text, duration_frames,
                    fps_num, fps_den, sample_rate, language?, voice_id?, fit_to_slot?} -> WAV mono
                    16 Bit in sample_rate; fit_to_slot fuellt mit Stille auf bzw. kuerzt auf den Slot
                    (wie Lauras eigener tts-sidecar). voice_id ist ein Stimmname, kein Pfad.

Lauscht immer auf 127.0.0.1, zusaetzlich auf TON_DIENST_ADRESSEN (Komma-Liste, z.B. die
Tailscale-Adresse des PCs, damit Laura auf der VM sprechen lassen kann - Betreiber-Entscheid
E5). Anfragen von ausserhalb des PCs nur von Absendern in TON_DIENST_ERLAUBT (die VM);
die Windows-Firewall beschraenkt zusaetzlich.

Warum nicht Lauras tts-sidecar: der braucht immer eine Stimmprobe, ist auf Video-Spuren (Frames, Slots)
zugeschnitten und nutzt das rein englische Chatterbox-Modell. Hier spricht das mehrsprachige Modell
(language_id), ohne Stimmprobe mit seiner eingebauten Stimme. Eigene Stimmen sind WAV-Dateien
<name>.wav in TON_STIMMEN_ORDNER (nur mit Einverstaendnis der Person - das ist Stimmen-Klonen).
Modellgewichte: HF_HOME (E:/huggingface). Keine Modelle auf der VM, kein API-Budget.
"""
from __future__ import annotations

import io
import ipaddress
import json
import logging
import os
import re
import subprocess
import tempfile
import threading
import time
import unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LOG = logging.getLogger("ton_dienst")
PORT = int(os.environ.get("TON_DIENST_PORT", "8138"))
TEXT_MAX = 1000
SPRACHEN = {"ar", "da", "de", "el", "en", "es", "fi", "fr", "he", "hi", "it", "ja", "ko", "ms", "nl", "no",
            "pl", "pt", "ru", "sv", "sw", "tr", "zh"}
_STIMME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
RATE_MIN, RATE_MAX = 8000, 96000
# Obergrenze der Slotlaenge: fit_to_slot fuellt per apad bis dahin mit Stille auf - ohne Grenze
# erzeugte EINE Anfrage (duration_frames=10**9) eine beliebig grosse WAV (Sicherheitspruefung 17.10.).
SLOT_MAX_S = 300
# /satz liest hoechstens so viel Rumpf (Brief 6: dazu die verbundene Aussprache-Liste); ein groesserer endet als 422
SATZ_RUMPF_MAX = 256 * 1024


class Anfragefehler(ValueError):
    pass


def stimmen_ordner() -> Path | None:
    roh = os.environ.get("TON_STIMMEN_ORDNER", "").strip()
    return Path(roh) if roh else None


def lausch_adressen() -> list[str]:
    """127.0.0.1 plus TON_DIENST_ADRESSEN. Wildcard-Adressen sind verboten (nur gezielt oeffnen)."""
    adressen = ["127.0.0.1"]
    for roh in os.environ.get("TON_DIENST_ADRESSEN", "").split(","):
        a = roh.strip()
        if not a or a in adressen:
            continue
        if ipaddress.ip_address(a).is_unspecified:
            raise ValueError(f"TON_DIENST_ADRESSEN darf keine Wildcard enthalten: {a}")
        adressen.append(a)
    return adressen


def absender_erlaubt(absender: str) -> bool:
    """Lokal immer; sonst nur Adressen aus TON_DIENST_ERLAUBT."""
    try:
        if ipaddress.ip_address(absender).is_loopback:
            return True
    except ValueError:
        return False
    erlaubt = {a.strip() for a in os.environ.get("TON_DIENST_ERLAUBT", "").split(",") if a.strip()}
    return absender in erlaubt


def _stimmprobe(stimme) -> Path | None:
    """Stimmprobe zum Namen. "standard"/leer = TON_STANDARD_STIMME (User-Wahl 19.10.2026: eigene-c),
    fehlt die Datei, die eingebaute Modellstimme. "eingebaut" = immer die eingebaute Modellstimme."""
    if stimme == "eingebaut":
        return None
    if stimme in (None, "", "standard"):
        standard = os.environ.get("TON_STANDARD_STIMME", "").strip()
        ordner = stimmen_ordner()
        if standard and _STIMME.fullmatch(standard) and ordner and (ordner / f"{standard}.wav").is_file():
            return ordner / f"{standard}.wav"
        return None
    if not isinstance(stimme, str) or not _STIMME.fullmatch(stimme):
        raise Anfragefehler("stimme: Kleinbuchstaben, Ziffern, - und _")
    ordner = stimmen_ordner()
    datei = (ordner / f"{stimme}.wav") if ordner else None
    if datei is None or not datei.is_file():
        raise Anfragefehler(f"Keine Stimmprobe fuer '{stimme}' hinterlegt")
    return datei


def _positiv(nutzlast: dict, feld: str) -> int:
    wert = nutzlast.get(feld)
    if isinstance(wert, bool) or not isinstance(wert, int) or wert <= 0:
        raise Anfragefehler(f"{feld} muss eine positive Ganzzahl sein")
    return wert


def voiceover_pruefen(nutzlast) -> dict:
    """Lauras /voiceover-Vertrag pruefen - ohne Torch. Antwort: text, sprache, probe,
    sample_rate, fit, sekunden (Slotlaenge)."""
    if not isinstance(nutzlast, dict):
        raise Anfragefehler("Rumpf muss ein JSON-Objekt sein")
    text = nutzlast.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > TEXT_MAX:
        raise Anfragefehler(f"text: 1 bis {TEXT_MAX} Zeichen")
    frames = _positiv(nutzlast, "duration_frames")
    fps_num = _positiv(nutzlast, "fps_num")
    fps_den = _positiv(nutzlast, "fps_den")
    rate = _positiv(nutzlast, "sample_rate")
    if not RATE_MIN <= rate <= RATE_MAX:
        raise Anfragefehler(f"sample_rate: {RATE_MIN} bis {RATE_MAX}")
    sprache = nutzlast.get("language") or "de"
    if sprache not in SPRACHEN:
        raise Anfragefehler("sprache wird vom Modell nicht unterstuetzt")
    if frames * fps_den / fps_num > SLOT_MAX_S:
        raise Anfragefehler(f"duration_frames: Slot hoechstens {SLOT_MAX_S} s")
    return {"text": text.strip(), "sprache": sprache, "probe": _stimmprobe(nutzlast.get("voice_id")),
            "sample_rate": rate, "fit": bool(nutzlast.get("fit_to_slot", False)),
            "sekunden": frames * fps_den / fps_num}


# Viral-Video-Guideline (09.11.2026): Pausen >= 0,4 s unter 1/min. Chatterbox setzt an Kommas und
# Satzenden 0,4-0,7 s Stille; Laura misst sie als Sprechlaenge mit -> Reels mit 20-30 Pausen/min.
# Nur der Laura-Weg (/voiceover) kuerzt: Stille am Anfang bis auf 0,05 s, jede weitere auf ~0,24 s
# (ffmpeg 8 behaelt stop_duration + stop_silence; gemessen). Mit Lauras 4 Frames Satzpause bleibt jede
# Pause unter 0,4 s. /sprechen (Podcast) bleibt unveraendert. TON_VOICEOVER_STILLE=0 schaltet es ab.
STILLE_FILTER = ("silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.05:"
                 "stop_periods=-1:stop_threshold=-40dB:stop_duration=0.1:stop_silence=0.12")


def _stille_kuerzen() -> bool:
    return os.environ.get("TON_VOICEOVER_STILLE", "1").strip() != "0"


def anpassen_argumente(quelle: str, ziel: str, *, sample_rate: int, fit: bool,
                       sekunden: float) -> list[str]:
    """ffmpeg-Argumente wie Lauras tts-sidecar: mono, sample_rate, pcm_s16le; fit -> apad + -t.
    Davor die Stille kuerzen (STILLE_FILTER), solange nicht abgeschaltet."""
    args = [os.environ.get("TON_FFMPEG") or "ffmpeg", "-hide_banner", "-nostdin", "-loglevel",
            "error", "-y", "-i", quelle, "-ac", "1", "-ar", str(sample_rate)]
    filter_ = [STILLE_FILTER] if _stille_kuerzen() else []
    if fit:
        filter_.append("apad")
    if filter_:
        args += ["-af", ",".join(filter_)]
    if fit:
        args += ["-t", f"{sekunden:.6f}"]
    return args + ["-c:a", "pcm_s16le", ziel]


def anpassen(wav: bytes, *, sample_rate: int, fit: bool, sekunden: float) -> bytes:
    with tempfile.TemporaryDirectory(prefix="ton_vo_") as tmp:
        roh, aus = Path(tmp) / "roh.wav", Path(tmp) / "aus.wav"
        roh.write_bytes(wav)
        args = anpassen_argumente(str(roh), str(aus), sample_rate=sample_rate, fit=fit,
                                  sekunden=sekunden)
        lauf = subprocess.run(args, capture_output=True, text=True)  # noqa: S603
        if lauf.returncode != 0 or not aus.is_file():
            fehler = (lauf.stderr or "").strip()[-300:]
            raise RuntimeError(f"ffmpeg: {fehler}")
        return aus.read_bytes()


def anfrage_pruefen(nutzlast) -> tuple[str, str, Path | None]:
    """(text, sprache, stimmprobe|None) - oder Anfragefehler. Ohne Torch pruefbar."""
    if not isinstance(nutzlast, dict):
        raise Anfragefehler("Rumpf muss ein JSON-Objekt sein")
    text = nutzlast.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > TEXT_MAX:
        raise Anfragefehler(f"text: 1 bis {TEXT_MAX} Zeichen")
    sprache = nutzlast.get("sprache", "de")
    if sprache not in SPRACHEN:
        raise Anfragefehler("sprache wird vom Modell nicht unterstuetzt")
    return text.strip(), sprache, _stimmprobe(nutzlast.get("stimme"))


_modell = None
_modell_lock = threading.Lock()
_sprech_lock = threading.Lock()
_zuletzt = 0.0          # letzte Nutzung (time.monotonic) - fuer das Freigeben nach Leerlauf


def _genutzt(jetzt: float | None = None) -> None:
    global _zuletzt
    _zuletzt = time.monotonic() if jetzt is None else jetzt


# 12.11.2026: Anfragen waehrend des Ladens warten hoechstens so lange - ALS GESAMTBUDGET je Anfrage (Frist beim
# Start der Anfrage), unter dem Zeitlimit der Aufrufer von 300 s (ton_worker, video_stimme, Lauras Client).
# Danach 503 + Retry-After statt Zeitueberschreitung.
LADEN_WARTEN_S = min(float(os.environ.get("TON_LADEN_WARTEN_S", "240")), 3600.0)
RETRY_NACH_S = 30
RETRY_DEFEKT_S = 60
ABKUEHLEN_S = 30        # nach einem gescheiterten Laden versucht es 30 s lang niemand erneut (503)
DEFEKT_VERZUG_S = 5.0   # so lange bleibt der Prozess nach "defekt" noch da, damit Antworten rausgehen
EXIT_CODE_DEFEKT = 70
_laedt = False          # gerade im Laden (nur unter _modell_lock gesetzt, fuer /healthz gelesen)
_defekt = False         # torch ist nach einem gescheiterten Import unbrauchbar: nur ein Neustart hilft
_letzter_fehler: float | None = None
_torchaudio = None


class ModellLaedt(Exception):
    """Das Modell ist noch nicht bereit (Laden laeuft laenger als die Wartezeit, oder Abkuehlzeit nach Fehler)."""


class ModellDefekt(Exception):
    """torch ist im Prozess unbrauchbar; der Dienst beendet sich, der Waechter startet ihn neu."""


def _beenden() -> None:
    os._exit(EXIT_CODE_DEFEKT)


def _chatterbox_module_verwerfen() -> None:
    """Nach einem gescheiterten Laden nur chatterbox* aus sys.modules entfernen (reines Python, ohne
    Nebenwirkung neu importierbar). torch*/torchaudio* werden NIE angefasst und NIE ein zweites Mal importiert:
    nach einem halb gelungenen Import (torch/__init__.py ruft _C._initExtension VOR dem Import von torch.hub
    auf) wuerde ein neuer Versuch Erweiterungen doppelt registrieren. Darum gilt ein halb importiertes torch
    als defekt (_torch_halb_importiert) und der Prozess wird neu gestartet, statt es noch einmal zu versuchen."""
    import sys
    for name in [n for n in sys.modules if n == "chatterbox" or n.startswith("chatterbox.")]:
        sys.modules.pop(name, None)


def _torch_halb_importiert() -> bool:
    """True, wenn von torch oder torchaudio Untermodule in sys.modules stehen, das Paket selbst aber nicht:
    Python hat das Paket nach einem Fehler beim Import entfernt, der Rest blieb."""
    import sys
    for basis in ("torch", "torchaudio"):
        if basis not in sys.modules and any(n.startswith(basis + ".") for n in list(sys.modules)):
            return True
    return False


def _defekt_setzen(e: BaseException) -> None:
    """Einmal: Typname ins Protokoll, Zustand 'defekt', Prozess nach kurzem Verzug beenden (Exit-Code != 0).
    Der Waechter (claw/dienst_waechter.py) findet den Port tot und startet per Startskript neu (Lauf alle 5 min)."""
    global _defekt
    if _defekt:
        return
    _defekt = True
    LOG.error("Modell laden fehlgeschlagen: %s - torch unbrauchbar, Dienst beendet sich fuer den Neustart",
              type(e).__name__)
    t = threading.Timer(DEFEKT_VERZUG_S, lambda: _beenden())
    t.daemon = True
    t.start()


def _modell_laden(warten_s: float | None = None):
    """Laedt bei Bedarf (24.10.2026). TON_MODELL_ORDNER = Ordner mit den Gewichten auf der SSD
    (from_local); ohne ihn wie bisher ueber den Hugging-Face-Cache (am PC auf der HDD E:, kalt ~6 min).

    12.11.2026: Import UND Aufbau laufen unter _modell_lock, torchaudio ebenso (_torchaudio_holen) - zwei
    Threads, die gleichzeitig torch importierten, zerlegten sich (ImportError ... partially initialized
    module 'torch.hub', in der Gegenseite KeyError aus der Importmaschinerie). warten_s=None wartet
    unbegrenzt (Vorladen); sonst ModellLaedt, wenn das Laden in der Zeit nicht fertig wurde.
    Scheitert das Laden und ist torch danach halb importiert: ModellDefekt, kein weiterer Versuch.
    Sonstige Ladefehler: Abkuehlzeit, dann sauberer neuer Versuch."""
    global _modell, _laedt, _letzter_fehler
    if _defekt:
        raise ModellDefekt("torch unbrauchbar")
    if not _modell_lock.acquire(timeout=-1 if warten_s is None else max(0.0, warten_s)):
        raise ModellLaedt("Modell wird noch geladen")
    try:
        if _defekt:
            raise ModellDefekt("torch unbrauchbar")
        if _modell is None:
            if _letzter_fehler is not None and time.monotonic() - _letzter_fehler < ABKUEHLEN_S:
                raise ModellLaedt("Laden ist gerade gescheitert")
            _laedt = True
            geraet = os.environ.get("TON_GERAET", "cuda")
            ordner = os.environ.get("TON_MODELL_ORDNER", "").strip()
            beginn = time.monotonic()
            try:
                from chatterbox.mtl_tts import ChatterboxMultilingualTTS
                if ordner:
                    LOG.info("lade Chatterbox Multilingual aus %s auf %s", ordner, geraet)
                    _modell = ChatterboxMultilingualTTS.from_local(Path(ordner), geraet)
                else:
                    LOG.info("lade Chatterbox Multilingual auf %s", geraet)
                    _modell = ChatterboxMultilingualTTS.from_pretrained(device=geraet)
            except BaseException as e:
                # 24.10.2026: ein Abbruch (os error 1455) hielt sonst 5,5 GB halb geladener Gewichte fest
                _modell = None
                _chatterbox_module_verwerfen()
                _letzter_fehler = time.monotonic()
                if _torch_halb_importiert():
                    _defekt_setzen(e)
                    raise ModellDefekt("torch unbrauchbar") from None
                try:
                    _freigeben_geraet()
                except Exception:  # noqa: BLE001 - Aufraeumen darf die eigentliche Ausnahme nicht ersetzen
                    pass
                LOG.warning("Modell laden fehlgeschlagen: %s", type(e).__name__)   # nur der Typname
                raise
            finally:
                _laedt = False
            LOG.info("Modell geladen in %.1f s", time.monotonic() - beginn)
        _genutzt()
        return _modell
    finally:
        _modell_lock.release()


def _torchaudio_holen(warten_s: float | None = None):
    """torchaudio einmal importieren, unter demselben Lock wie das Modell und mit Zeitgrenze (nie unbegrenzt
    hinter einem laufenden Laden). Danach aus dem Zwischenspeicher, ohne Lock."""
    global _torchaudio
    if _torchaudio is not None:
        return _torchaudio
    if _defekt:
        raise ModellDefekt("torch unbrauchbar")
    if not _modell_lock.acquire(timeout=-1 if warten_s is None else max(0.0, warten_s)):
        raise ModellLaedt("Modell wird noch geladen")
    try:
        if _defekt:
            raise ModellDefekt("torch unbrauchbar")
        try:
            import torchaudio
        except BaseException as e:
            if _torch_halb_importiert():
                _defekt_setzen(e)
                raise ModellDefekt("torch unbrauchbar") from None
            raise
        _torchaudio = torchaudio
        return torchaudio
    finally:
        _modell_lock.release()


def modell_zustand() -> str:
    """'defekt' | 'geladen' | 'laedt' | 'nicht-geladen' - fuer /healthz, ohne den Lock zu nehmen."""
    if _defekt:
        return "defekt"
    if _modell is not None:
        return "geladen"
    return "laedt" if _laedt else "nicht-geladen"


def _freigeben_geraet() -> None:
    import gc
    gc.collect()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:  # noqa: BLE001 - ein halb importiertes torch kann auch KeyError/AttributeError werfen
        pass


def entladen_wenn_ruhig(jetzt: float | None = None) -> bool:
    """Gibt das Modell frei, wenn es TON_LEERLAUF_S Sekunden (Standard 600, 0 = nie) nicht genutzt
    wurde und gerade nichts gesprochen wird. True = freigegeben."""
    global _modell
    grenze = float(os.environ.get("TON_LEERLAUF_S", "600") or 0)
    jetzt = time.monotonic() if jetzt is None else jetzt
    if grenze <= 0 or _modell is None or jetzt - _zuletzt < grenze:
        return False
    if not _sprech_lock.acquire(blocking=False):
        return False
    try:
        with _modell_lock:
            if _modell is None:
                return False
            _modell = None
        _freigeben_geraet()
        LOG.info("Modell nach %.0f s Leerlauf freigegeben", jetzt - _zuletzt)
        return True
    finally:
        _sprech_lock.release()


def leerlauf_waechter_starten(takt_s: float = 30) -> threading.Thread:
    def schleife():
        while True:
            time.sleep(takt_s)
            try:
                entladen_wenn_ruhig()
            except Exception:  # noqa: BLE001 - der Waechter darf den Dienst nie mitreissen
                LOG.exception("Freigeben fehlgeschlagen")
    t = threading.Thread(target=schleife, name="leerlauf", daemon=True)
    t.start()
    return t


def aussprache_datei() -> Path | None:
    """TON_AUSSPRACHE oder <TON_STIMMEN_ORDNER>/aussprache.json."""
    roh = os.environ.get("TON_AUSSPRACHE", "").strip()
    if roh:
        return Path(roh)
    ordner = stimmen_ordner()
    return ordner / "aussprache.json" if ordner else None


def aussprache_laden(datei: Path | None = None) -> dict[str, str]:
    """{"Sales": "Sejls", ...} aus der Datei; fehlt/kaputt -> {} (Sprechen darf daran nie scheitern).
    Bei jedem Aufruf neu gelesen: der Betreiber ergaenzt die Datei ohne Neustart."""
    datei = datei if datei is not None else aussprache_datei()
    if datei is None or not datei.is_file():
        return {}
    try:
        roh = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        LOG.warning("Aussprache-Datei %s nicht lesbar", datei)
        return {}
    return {str(k): str(v) for k, v in roh.items()
            if isinstance(roh, dict) and isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip()}


def aussprache_anwenden(text: str, verzeichnis: dict[str, str]) -> str:
    """Ganze Woerter ersetzen (18.10.2026: das deutsche Modell sprach "Sales"/"Bot" nach deutschen Regeln).
    Gross/klein genau wie eingetragen; Bindestrich und Satzzeichen trennen ("Sales-Bot," -> "Sejls-Bott,").
    Laengere Eintraege zuerst, damit "Sales-Bot" vor "Sales" greift. Die Untertitel nehmen den Originaltext.
    Die Lautung wird woertlich eingesetzt (15.12.2026: sie kommt auch aus einem Formular; ein Rueckstrich ist Text,
    kein Ersetzungsmuster)."""
    for alt in sorted(verzeichnis, key=len, reverse=True):
        laut = verzeichnis[alt]
        text = re.sub(rf"(?<![\w]){re.escape(alt)}(?![\w])", lambda _treffer, laut=laut: laut, text)
    return text


# Aussprache je Firma (Brief 6, 15.12.2026): der Betreiber traegt an einer Szene "Wort -> so sprechen" ein; das gilt
# fuer alle Videos dieser Firma. Die Marketing-API schreibt die Liste je Firma (Pult-Route), der Werkbank-Arbeiter
# bekommt sie ueber /arbeit und verbindet sie je Sprechen mit der gemeinsamen Datei (aussprache_laden); die Firma geht
# vor. Die gemeinsame Datei wird dabei nie geschrieben. Grenzen hier, damit API, Arbeiter und /satz dieselben pruefen.
AUSSPRACHE_MAX = 200                         # Eintraege je Firma
AUSSPRACHE_WORT_MAX = 60
AUSSPRACHE_LAUT_MAX = 80
AUSSPRACHE_SATZ_MAX = 2 * AUSSPRACHE_MAX     # verbundene Liste im /satz-Rumpf (Firma und gemeinsame Liste)
AUSSPRACHE_SATZ_TEXT_MAX = 200               # je Wort und Lautung im /satz-Rumpf (gemeinsame Datei ohne Grenze)
# Die verbundene Liste bleibt kodiert unter dieser Groesse, damit sie mit Text und Nachbarsaetzen sicher in
# SATZ_RUMPF_MAX passt (die Firmenliste allein ist hoechstens ~170 KiB, auch ganz in \\uXXXX kodiert)
AUSSPRACHE_SATZ_BYTES = 200 * 1024


def aussprache_art(wert, maximal: int) -> str | None:
    """Was an einem Wort oder einer Lautung nicht passt: 'leer', 'lang', 'steuer' (Zeilenumbruch, Steuer- oder
    Formatzeichen); None = in Ordnung. Gemessen wird ohne Leerraum am Rand."""
    if not isinstance(wert, str) or not wert.strip():
        return "leer"
    if len(wert.strip()) > maximal:
        return "lang"
    if any(unicodedata.category(z)[0] == "C" or unicodedata.category(z) in ("Zl", "Zp") for z in wert):
        return "steuer"
    return None


_ART_SATZ = {"leer": "{feld}: darf nicht leer sein", "lang": "{feld}: höchstens {n} Zeichen",
             "steuer": "{feld}: keine Zeilenumbrüche oder Steuerzeichen"}


def _art_satz(wert, feld: str, maximal: int) -> str | None:
    art = aussprache_art(wert, maximal)
    return _ART_SATZ[art].format(feld=feld, n=maximal) if art else None


def aussprache_wort_fehler(wort) -> str | None:
    return _art_satz(wort, "Wort", AUSSPRACHE_WORT_MAX)


def aussprache_eintrag_fehler(wort, sprechen) -> str | None:
    """Kurzer deutscher Satz, warum ein Eintrag der Firmenliste nicht geht; None = in Ordnung."""
    return aussprache_wort_fehler(wort) or _art_satz(sprechen, "So sprechen", AUSSPRACHE_LAUT_MAX)


def aussprache_firma(roh) -> dict[str, str]:
    """Liste einer Firma (aus ihrer Datei oder aus /arbeit): nur gueltige Eintraege, getrimmt, hoechstens
    AUSSPRACHE_MAX. Wirft nie."""
    if not isinstance(roh, dict):
        return {}
    aus: dict[str, str] = {}
    for wort, laut in roh.items():
        if len(aus) >= AUSSPRACHE_MAX:
            break
        if aussprache_eintrag_fehler(wort, laut) is None:
            aus[wort.strip()] = laut.strip()
    return aus


def _satz_eintrag_ok(wort, laut) -> bool:
    return (aussprache_art(wort, AUSSPRACHE_SATZ_TEXT_MAX) is None
            and aussprache_art(laut, AUSSPRACHE_SATZ_TEXT_MAX) is None)


def aussprache_verbinden(firma, gemeinsam: dict | None = None) -> dict[str, str]:
    """Die gemeinsame Liste (sonst aussprache_laden) und die Liste der Firma; die Firma geht vor. Nur Eintraege, die
    /satz annimmt, hoechstens AUSSPRACHE_SATZ_MAX (die der Firma zuerst). Schreibt nie."""
    eigen = aussprache_firma(firma)
    platz = AUSSPRACHE_SATZ_MAX - len(eigen)
    groesse = len(json.dumps(eigen))            # wie der Rumpf kodiert wird (ensure_ascii): die Firma passt immer
    basis: dict[str, str] = {}
    for wort, laut in (aussprache_laden() if gemeinsam is None else gemeinsam).items():
        if len(basis) >= platz:
            break
        if wort not in eigen and _satz_eintrag_ok(wort, laut):
            groesse += len(json.dumps(wort)) + len(json.dumps(laut)) + 4
            if groesse > AUSSPRACHE_SATZ_BYTES:
                break
            basis[wort] = laut
    return {**basis, **eigen}


def _satz_aussprache(roh) -> dict[str, str] | None:
    """Feld `aussprache` im /satz-Rumpf: fehlt oder leer -> None; sonst geprueft (Anzahl, Typ, Laenge, Zeichen)."""
    if roh in (None, {}):
        return None
    if not isinstance(roh, dict):
        raise Anfragefehler("aussprache muss ein Objekt sein")
    if len(roh) > AUSSPRACHE_SATZ_MAX:
        raise Anfragefehler(f"aussprache: hoechstens {AUSSPRACHE_SATZ_MAX} Eintraege")
    if not all(_satz_eintrag_ok(wort, laut) for wort, laut in roh.items()):
        raise Anfragefehler(f"aussprache: je Eintrag 1 bis {AUSSPRACHE_SATZ_TEXT_MAX} Zeichen, ohne Steuerzeichen")
    return dict(roh)


def aussprache_treffer(text, verzeichnis: dict) -> list[str]:
    """Die Woerter des Verzeichnisses, die im Text als ganze Woerter vorkommen (wie aussprache_anwenden), sortiert."""
    if not isinstance(text, str) or not text or not isinstance(verzeichnis, dict):
        return []
    return sorted(w for w in verzeichnis if isinstance(w, str) and w
                  and re.search(rf"(?<![\w]){re.escape(w)}(?![\w])", text))


# Regler des Modells (18.10.2026, Betonung englischer Woerter): Name im Dienst -> (Parameter, min, max).
REGLER = {"ausdruck": ("exaggeration", 0.25, 1.5), "taktung": ("cfg_weight", 0.0, 1.0),
          "temperatur": ("temperature", 0.3, 1.2)}


def regler_pruefen(werte) -> dict[str, float]:
    """{"ausdruck": 0.3, ...} -> {"exaggeration": 0.3, ...}; Unbekanntes/ausserhalb -> Anfragefehler."""
    if werte in (None, {}):
        return {}
    if not isinstance(werte, dict):
        raise Anfragefehler("regler muss ein Objekt sein")
    aus = {}
    for name, wert in werte.items():
        if name not in REGLER:
            raise Anfragefehler(f"unbekannter Regler: {name} (erlaubt: {', '.join(REGLER)})")
        param, lo, hi = REGLER[name]
        if isinstance(wert, bool) or not isinstance(wert, (int, float)) or not lo <= wert <= hi:
            raise Anfragefehler(f"{name}: {lo} bis {hi}")
        aus[param] = float(wert)
    return aus


def einstellungen_laden(stimme: str) -> dict[str, float]:
    """Vorgaben je Stimme aus <TON_STIMMEN_ORDNER>/einstellungen.json ({"eigene-b": {"ausdruck": 0.3}}).
    Gilt fuer jede Anfrage ohne eigene Regler - auch fuer Laura. Kaputte Eintraege werden uebergangen."""
    ordner = stimmen_ordner()
    datei = ordner / "einstellungen.json" if ordner else None
    if datei is None or not datei.is_file():
        return {}
    try:
        roh = json.loads(datei.read_text(encoding="utf-8"))
        return regler_pruefen((roh or {}).get(stimme) or {}) if isinstance(roh, dict) else {}
    except (OSError, ValueError, Anfragefehler):
        LOG.warning("Einstellungen fuer %s nicht lesbar", stimme)
        return {}


# ElevenLabs (Betreiber 28.10.2026: „Podcast sollte ElevenLabs bekommen"). Vorbereitet, aber AUS, bis
# der Betreiber Schluessel und Budget hat: TON_ENGINE=elevenlabs UND ELEVENLABS_API_KEY gesetzt. Stimmen
# je Name aus TON_ELEVENLABS_STIMMEN (JSON {"standard": "<voice_id>", "anna": "<voice_id>"}). Faellt
# ElevenLabs aus (Netz, Kontingent), spricht Chatterbox - ausser TON_ELEVENLABS_RUECKFALL=0.
ELEVENLABS_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format={format}"
ELEVENLABS_RATE = 44100
# Tonformat (29.11.2026): pcm_44100 liefert ElevenLabs erst ab dem Pro-Tarif (403 output_format_not_allowed im
# Creator-Tarif). ELEVENLABS_FORMAT waehlt ein anderes: pcm_<rate> kommt roh, mp3_44100_<kbit> wird mit ffmpeg zu
# WAV (mono, 16 Bit, 44,1 kHz). Ein unbekannter Wert gilt wie die Vorgabe.
ELEVENLABS_FORMATE = re.compile(r"pcm_(16000|22050|24000|44100)|mp3_44100_(64|96|128|192)")
# Stimm-Modell und Lebendigkeit (30.12.2026, Betreiber: die alte Vorgabe eleven_multilingual_v2 klang leblos).
# ELEVENLABS_MODELL waehlt ein anderes Modell. ELEVENLABS_STABILITAET ist voice_settings.stability, 0 bis 1,
# kleiner = lebendiger; "aus" sendet keine Einstellung, dann gilt die der Stimme im Konto. Ein ungueltiger Wert
# gilt wie die Vorgabe. Rueckweg auf den Klang davor: ELEVENLABS_MODELL=eleven_multilingual_v2 und
# ELEVENLABS_STABILITAET=aus. Beide Werte werden je Aufruf gelesen.
ELEVENLABS_MODELL = "eleven_v4"
ELEVENLABS_STABILITAET = 0.3
ELEVENLABS_ZEIT_S = 120
KONTO_PRAEFIX = "konto:"       # Stimme des Kontos ueber ihre Kennung (wie claw/video_setup.KONTO_PRAEFIX)


class ElevenLabsFehler(Exception):
    pass


def engine() -> str:
    """'elevenlabs' nur mit Schluessel; sonst immer 'chatterbox'."""
    if os.environ.get("TON_ENGINE", "").strip().lower() == "elevenlabs" \
            and os.environ.get("ELEVENLABS_API_KEY", "").strip():
        return "elevenlabs"
    return "chatterbox"


def elevenlabs_stimme(stimme: str) -> str:
    """Voice-ID zum Stimmnamen aus TON_ELEVENLABS_STIMMEN (unbekannt: die Standardstimme). Video-Setup 16.12.2026:
    konto:<kennung> ist eine Stimme des Kontos direkt ueber ihre Kennung (workers/konto_stimmen); eine ungueltige
    Kennung ist ein Fehler, nie still die Standardstimme."""
    if isinstance(stimme, str) and stimme.startswith(KONTO_PRAEFIX):
        kennung = stimme[len(KONTO_PRAEFIX):]
        if re.fullmatch(r"[A-Za-z0-9]{8,64}", kennung):
            return kennung
        raise ElevenLabsFehler(f"keine ElevenLabs-Stimme fuer '{stimme}' (TON_ELEVENLABS_STIMMEN)")
    try:
        stimmen = json.loads(os.environ.get("TON_ELEVENLABS_STIMMEN", "") or "{}")
    except ValueError:
        stimmen = {}
    voice = stimmen.get(stimme) or stimmen.get("standard") if isinstance(stimmen, dict) else None
    if not voice or not re.fullmatch(r"[A-Za-z0-9]{8,64}", str(voice)):
        raise ElevenLabsFehler(f"keine ElevenLabs-Stimme fuer '{stimme}' (TON_ELEVENLABS_STIMMEN)")
    return str(voice)


def elevenlabs_format() -> str:
    wert = os.environ.get("ELEVENLABS_FORMAT", "").strip().lower()
    return wert if ELEVENLABS_FORMATE.fullmatch(wert) else f"pcm_{ELEVENLABS_RATE}"


def elevenlabs_modell() -> str:
    return os.environ.get("ELEVENLABS_MODELL", "").strip() or ELEVENLABS_MODELL


def elevenlabs_stabilitaet() -> float | None:
    """Lebendigkeit fuer voice_settings.stability; None heisst: keine Einstellung senden."""
    wert = os.environ.get("ELEVENLABS_STABILITAET", "").strip().lower().replace(",", ".")
    if wert == "aus":
        return None
    try:
        zahl = float(wert)
    except ValueError:
        return ELEVENLABS_STABILITAET
    return zahl if 0.0 <= zahl <= 1.0 else ELEVENLABS_STABILITAET


def _mp3_zu_wav(mp3: bytes) -> bytes:
    """MP3 von ElevenLabs -> WAV (mono, 16 Bit, 44,1 kHz) mit ffmpeg."""
    with tempfile.TemporaryDirectory(prefix="ton_el_") as tmp:
        roh, aus = Path(tmp) / "roh.mp3", Path(tmp) / "aus.wav"
        roh.write_bytes(mp3)
        lauf = subprocess.run([os.environ.get("TON_FFMPEG") or "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error",
                               "-y", "-i", str(roh), "-ac", "1", "-ar", str(ELEVENLABS_RATE), "-c:a", "pcm_s16le",
                               str(aus)], capture_output=True, text=True, stdin=subprocess.DEVNULL)  # noqa: S603
        if lauf.returncode != 0 or not aus.is_file():
            raise ElevenLabsFehler("ElevenLabs-Audio liess sich nicht lesen (ffmpeg)")
        return aus.read_bytes()


def _pcm_zu_wav(pcm: bytes, rate: int) -> bytes:
    import wave
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return puffer.getvalue()


def sprechen_elevenlabs(text: str, sprache: str, stimme: str, oeffnen=None,
                        vorher: str = "", nachher: str = "", aussprache: dict | None = None) -> bytes:
    """Text -> WAV (mono, 16 Bit, 44,1 kHz) ueber die ElevenLabs-API. Der Schluessel geht nur in den
    Kopf `xi-api-key`, nie in Log oder Fehlertext. vorher/nachher (Nachbarsaetze, Video-Werkbank) gehen als
    previous_text/next_text mit, damit die Satzmelodie traegt - nur wenn nicht leer. aussprache: die schon
    verbundene Liste (Firma vor gemeinsamer, Brief 6); ohne sie gilt wie bisher die gemeinsame Datei."""
    import urllib.error
    import urllib.request
    voice = elevenlabs_stimme(stimme)
    tonformat = elevenlabs_format()
    felder = {"text": aussprache_anwenden(text, aussprache_laden() if aussprache is None else aussprache),
              "model_id": elevenlabs_modell(), "language_code": sprache}
    stabilitaet = elevenlabs_stabilitaet()
    if stabilitaet is not None:
        felder["voice_settings"] = {"stability": stabilitaet}
    if vorher:
        felder["previous_text"] = vorher
    if nachher:
        felder["next_text"] = nachher
    rumpf = json.dumps(felder).encode("utf-8")
    anfrage = urllib.request.Request(
        ELEVENLABS_URL.format(voice=voice, format=tonformat), data=rumpf, method="POST",
        headers={"xi-api-key": os.environ.get("ELEVENLABS_API_KEY", "").strip(),
                 "Content-Type": "application/json",
                 "Accept": "audio/pcm" if tonformat.startswith("pcm_") else "audio/mpeg"})
    try:
        with (oeffnen or urllib.request.urlopen)(anfrage, timeout=ELEVENLABS_ZEIT_S) as antwort:
            pcm = antwort.read()
    except urllib.error.HTTPError as e:
        raise ElevenLabsFehler(f"ElevenLabs HTTP {e.code}") from None
    except OSError as e:
        raise ElevenLabsFehler(f"ElevenLabs nicht erreichbar ({type(e).__name__})") from None
    if not pcm:
        raise ElevenLabsFehler("ElevenLabs lieferte kein Audio")
    if tonformat.startswith("pcm_"):
        return _pcm_zu_wav(pcm, int(tonformat[4:]))
    return _mp3_zu_wav(pcm)


def _wav_dauer_s(wav: bytes) -> float:
    import wave
    with wave.open(io.BytesIO(wav)) as w:
        return w.getnframes() / w.getframerate()


def _stille_gekuerzt(wav: bytes) -> bytes:
    """STILLE_FILTER wie bei /voiceover (abschaltbar ueber TON_VOICEOVER_STILLE=0), Rate bleibt."""
    if not _stille_kuerzen():
        return wav
    import wave
    with wave.open(io.BytesIO(wav)) as w:
        rate = w.getframerate()
    return anpassen(wav, sample_rate=rate, fit=False, sekunden=0.0)


def satz_pruefen(nutzlast) -> dict:
    """/satz-Vertrag (Video-Werkbank): {text, vorher?, nachher?, sprache?, stimme?, engine?, aussprache?}. Antwort:
    text, vorher, nachher, sprache, probe, engine ('auto' | 'chatterbox'), dazu `aussprache` nur, wenn mitgeschickt
    (die verbundene Liste des Arbeiters, Brief 6). Ohne Torch pruefbar."""
    text, sprache, probe = anfrage_pruefen(nutzlast)
    nachbarn = {}
    for feld in ("vorher", "nachher"):
        wert = nutzlast.get(feld, "")
        if wert is None:
            wert = ""
        if not isinstance(wert, str) or len(wert) > TEXT_MAX:
            raise Anfragefehler(f"{feld}: hoechstens {TEXT_MAX} Zeichen")
        nachbarn[feld] = wert.strip()
    engine_wahl = nutzlast.get("engine", "auto")
    if engine_wahl not in ("auto", "chatterbox"):
        raise Anfragefehler("engine: auto oder chatterbox")
    p = {"text": text, "vorher": nachbarn["vorher"], "nachher": nachbarn["nachher"], "sprache": sprache,
         "probe": probe, "engine": engine_wahl}
    aussprache = _satz_aussprache(nutzlast.get("aussprache"))
    if aussprache is not None:
        p["aussprache"] = aussprache
    return p


def satz_sprechen(p: dict) -> tuple[bytes, str]:
    """Ein Satz -> (wav, engine). 'auto' nimmt engine(). ElevenLabsFehler wird NICHT aufgefangen: ein
    stiller Rueckfall liesse eine Szene mit zwei Stimmen entstehen - der Client holt dann die ganze Szene
    lokal. Danach kuerzt STILLE_FILTER die Stille. Mit `aussprache` (Brief 6) bekommen beide Engines dieselbe
    Liste: die gemeinsame Datei dieses Dienstes darunter, die mitgeschickte geht vor."""
    extra = {"aussprache": {**aussprache_laden(), **p["aussprache"]}} if p.get("aussprache") else {}
    wahl = engine() if p["engine"] == "auto" else p["engine"]
    if wahl == "elevenlabs":
        wav = sprechen_elevenlabs(p["text"], p["sprache"], p["probe"].stem if p["probe"] is not None else "standard",
                                  vorher=p["vorher"], nachher=p["nachher"], **extra)
    else:
        wahl = "chatterbox"
        wav = _sprechen_chatterbox(p["text"], p["sprache"], p["probe"], **extra)
    return _stille_gekuerzt(wav), wahl


def sprechen(text: str, sprache: str, probe: Path | None, regler: dict[str, float] | None = None) -> bytes:
    if engine() == "elevenlabs":
        try:
            return sprechen_elevenlabs(text, sprache, probe.stem if probe is not None else "standard")
        except ElevenLabsFehler as e:
            if os.environ.get("TON_ELEVENLABS_RUECKFALL", "1") == "0":
                raise
            LOG.warning("ElevenLabs gescheitert (%s) - Chatterbox spricht", e)
    return _sprechen_chatterbox(text, sprache, probe, regler)


def _sprechen_chatterbox(text: str, sprache: str, probe: Path | None,
                         regler: dict[str, float] | None = None, aussprache: dict | None = None) -> bytes:
    frist = time.monotonic() + LADEN_WARTEN_S      # Gesamtbudget dieser Anfrage fuer alles Warten aufs Laden
    modell = _modell_laden(max(0.0, frist - time.monotonic()))
    torchaudio = _torchaudio_holen(max(0.0, frist - time.monotonic()))
    text = aussprache_anwenden(text, aussprache_laden() if aussprache is None else aussprache)
    parameter = {**einstellungen_laden(probe.stem if probe is not None else "standard"), **(regler or {})}
    with _sprech_lock:   # ein Modell, eine GPU: nacheinander
        kw = {"language_id": sprache, **parameter}
        if probe is not None:
            kw["audio_prompt_path"] = str(probe)
        wav = modell.generate(text, **kw)
        _genutzt()
    puffer = io.BytesIO()
    # 16-Bit-PCM statt torchaudios Vorgabe 32-Bit-Float: kleiner, und jedes Werkzeug liest es.
    torchaudio.save(puffer, wav.cpu(), modell.sr, format="wav", encoding="PCM_S", bits_per_sample=16)
    return puffer.getvalue()


class Handler(BaseHTTPRequestHandler):
    server_version = "TonDienst/1.0"

    def log_message(self, fmt, *args):
        LOG.info("%s - %s", self.address_string(), fmt % args)

    def _antwort(self, status: int, rumpf: bytes, typ: str, kopf: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", typ)
        for name, wert in (kopf or {}).items():
            self.send_header(name, wert)
        self.send_header("Content-Length", str(len(rumpf)))
        self.end_headers()
        self.wfile.write(rumpf)

    def _nicht_bereit(self, defekt: bool = False) -> None:
        if defekt:
            self._antwort(503, "Der Sprech-Dienst muss neu starten und ist gleich wieder da, bitte spaeter erneut versuchen."
                          .encode("utf-8"), "text/plain; charset=utf-8", {"Retry-After": str(RETRY_DEFEKT_S)})
            return
        self._antwort(503, "Das Sprachmodell wird noch geladen, bitte in einer Minute erneut versuchen.".encode("utf-8"),
                      "text/plain; charset=utf-8", {"Retry-After": str(RETRY_NACH_S)})

    def _abgewiesen(self) -> bool:
        if absender_erlaubt(self.client_address[0]):
            return False
        self._antwort(403, b"Absender nicht erlaubt", "text/plain")
        return True

    def do_GET(self):  # noqa: N802
        if self._abgewiesen():
            return
        if self.path == "/healthz":
            # Status bleibt 200 (Waechter/Arbeiter lesen nur ihn); neu: ob das Modell bereit ist
            self._antwort(200, json.dumps({"ok": True, "modell": modell_zustand()}).encode("utf-8"),
                          "application/json")
        else:
            self._antwort(404, b"nicht gefunden", "text/plain")

    def _satz(self) -> None:
        """POST /satz: ein Satz mit Nachbarsaetzen -> audio/wav + X-Ton-Engine, X-Ton-Dauer-S. Faellt
        ElevenLabs aus: 502 + X-Ton-Engine-Fehler (kein stiller Rueckfall, s. satz_sprechen)."""
        try:
            laenge = min(int(self.headers.get("Content-Length") or 0), SATZ_RUMPF_MAX)
            p = satz_pruefen(json.loads(self.rfile.read(laenge) or b"{}"))
        except (Anfragefehler, ValueError) as e:
            self._antwort(422, str(e).encode("utf-8"), "text/plain; charset=utf-8")
            return
        try:
            wav, wahl = satz_sprechen(p)
            self._antwort(200, wav, "audio/wav",
                          {"X-Ton-Engine": wahl, "X-Ton-Dauer-S": f"{_wav_dauer_s(wav):.3f}"})
        except ElevenLabsFehler as e:
            LOG.warning("ElevenLabs gescheitert (%s)", e)
            self._antwort(502, b"ElevenLabs nicht verfuegbar", "text/plain; charset=utf-8",
                          {"X-Ton-Engine-Fehler": "elevenlabs"})
        except ModellDefekt:
            self._nicht_bereit(defekt=True)
        except ModellLaedt:
            self._nicht_bereit()
        except Exception as e:  # noqa: BLE001 - Modell/GPU-Fehler als 500 mit Typ
            # nur der Typname: Ausnahmetext und Stacktrace koennen den gesprochenen Text tragen
            LOG.warning("Satz sprechen fehlgeschlagen: %s", type(e).__name__)
            self._antwort(500, type(e).__name__.encode("utf-8"), "text/plain; charset=utf-8")

    def do_POST(self):  # noqa: N802
        if self._abgewiesen():
            return
        pfad = self.path.split("?", 1)[0]
        if pfad == "/satz":
            self._satz()
            return
        if pfad not in ("/sprechen", "/voiceover"):
            self._antwort(404, b"nicht gefunden", "text/plain")
            return
        try:
            laenge = min(int(self.headers.get("Content-Length") or 0), 64 * 1024)
            nutzlast = json.loads(self.rfile.read(laenge) or b"{}")
            if pfad == "/voiceover":
                vo = voiceover_pruefen(nutzlast)
                text, sprache, probe = vo["text"], vo["sprache"], vo["probe"]
            else:
                vo = None
                text, sprache, probe = anfrage_pruefen(nutzlast)
            regler = regler_pruefen(nutzlast.get("regler"))
        except (Anfragefehler, ValueError) as e:
            self._antwort(422, str(e).encode("utf-8"), "text/plain; charset=utf-8")
            return
        try:
            rumpf = sprechen(text, sprache, probe, regler)
            if vo is not None:
                rumpf = anpassen(rumpf, sample_rate=vo["sample_rate"], fit=vo["fit"],
                                 sekunden=vo["sekunden"])
            self._antwort(200, rumpf, "audio/wav")
        except ModellDefekt:
            self._nicht_bereit(defekt=True)
        except ModellLaedt:
            self._nicht_bereit()
        except Exception as e:  # noqa: BLE001 - Modell/GPU-Fehler als 500 mit Grund
            LOG.exception("Sprechen fehlgeschlagen")
            self._antwort(500, f"{type(e).__name__}: {e}"[:300].encode("utf-8"), "text/plain; charset=utf-8")


def vorladen_starten() -> threading.Thread | None:
    """Modell schon beim Start laden (18.10.2026). Gemessen nach einem Neustart: der erste Satz brauchte
    6 Minuten (Gewichte auf der HDD E:), warm 7 s - Lauras Zeitlimit (300 s) lief vorher ab und das
    erste Reel scheiterte. Seit 24.10.2026 nur noch mit TON_VORLADEN=1: Standard ist Laden bei Bedarf
    aus TON_MODELL_ORDNER auf der SSD, das spart ~6 GB im Leerlauf."""
    if os.environ.get("TON_VORLADEN", "0").strip() != "1":
        return None

    def laden():
        try:
            _modell_laden()
            LOG.info("Modell vorgeladen")
        except ModellDefekt:
            pass    # schon protokolliert (_defekt_setzen); der Prozess beendet sich
        except Exception as e:  # noqa: BLE001 - der Dienst bleibt erreichbar, die naechste Anfrage laedt erneut
            LOG.warning("Vorladen fehlgeschlagen: %s", type(e).__name__)   # nur der Typname
    t = threading.Thread(target=laden, name="vorladen", daemon=True)
    t.start()
    return t


def nachbinden(adresse: str, erzeugen, *, warten=time.sleep, takt_s: float = 10,
               frist_s: float | None = 3600) -> None:
    """Lauscht auf `adresse`, sobald es sie gibt (blockiert danach in serve_forever).

    22.10.2026: Nach dem PC-Neustart startete der Dienst vor Tailscale; bind auf die Tailnet-Adresse
    warf WinError 10049 und riss den ganzen Dienst mit (auch 127.0.0.1). Jetzt wird nachgebunden."""
    gewartet = 0.0
    while True:
        try:
            server = erzeugen(adresse)
        except OSError as e:
            if frist_s is not None and gewartet >= frist_s:
                LOG.warning("Gebe auf: %s ist nach %.0f s noch nicht da (%s)", adresse, gewartet, e)
                return
            warten(takt_s)
            gewartet += takt_s
            continue
        LOG.info("Sprech-Dienst lauscht jetzt auch auf %s", adresse)
        server.serve_forever()
        return


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    vorladen_starten()
    leerlauf_waechter_starten()
    lokal, *weitere = lausch_adressen()
    for adresse in weitere:
        threading.Thread(target=nachbinden, args=(adresse, lambda a: ThreadingHTTPServer((a, PORT), Handler)),
                         name=f"lauschen-{adresse}", daemon=True).start()
    server = ThreadingHTTPServer((lokal, PORT), Handler)
    LOG.info("Sprech-Dienst auf %s (Port %s), weitere Adressen: %s", lokal, PORT, ", ".join(weitere) or "keine")
    server.serve_forever()


if __name__ == "__main__":
    main()
