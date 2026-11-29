"""EyeTerm-Ablauf ohne Fenster: Kamera, Blickpunkt, Kalibrierung, Referenzpunkt (E1/E2).

Neu und schmal statt des alten ``headless.py`` (vor ec98a0c6). Bewusst NICHT dabei: Diktat,
Sprachbefehle, Zwinker-Klick, Tasten-Aktionen, Mausbewegung, Log-Datei, Blick-CSV, Klick-CSV,
``taskkill``.

Regeln:
- standardmaessig aus; ``start()`` laeuft nur mit ``EYETERM_ENABLED=1``;
- das Kamerabild bleibt auf dem Rechner (nur 127.0.0.1, mit Zufalls-Schluessel);
- das Lernen der Blick-Korrektur aus Klicks (ClickCollector, AccuracyGate, ResidualGrid) liegt
  nur im Speicher und besteht nur aus Zahlen;
- auf die Platte geht allein die Kalibrier-Matrix (2x3 Zahlen);
- ``letzter_blick()`` liefert genau ``{x, y, gueltig, monitor, zeit}``: kein Titel, kein Verlauf.

Koordinaten: Der Blick wird auf den ganzen virtuellen Desktop abgebildet (alle Monitore als
umschliessendes Rechteck). ``x``/``y`` sind Bildschirm-Koordinaten wie bei Windows (links/oben
eines Monitors kann negativ sein), ``monitor`` ist die Nummer in der Liste der Monitore.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .config import AppConfig, eingeschaltet

logger = logging.getLogger("eyeterm.ablauf")

Monitor = Tuple[int, int, int, int]  # links, oben, breite, hoehe

LEERER_BLICK: Dict[str, Any] = {"x": None, "y": None, "gueltig": False, "monitor": None, "zeit": None}


def monitore_lesen() -> List[Monitor]:
    """Alle Monitore als (links, oben, breite, hoehe) in echten Pixeln, ueber user32.

    Ohne Zusatzpaket: ``EnumDisplayMonitors``. Gelesen wird in einem Faden-Kontext
    "pro Monitor DPI-bewusst", damit die Zahlen zu den Klick-Koordinaten (Maus-Haken) und zum
    Referenzpunkt passen, auch auf Monitoren mit Skalierung. Nicht lesbar: ein Standardbildschirm.
    """
    import sys
    if sys.platform == "win32":
        try:
            return _monitore_user32()
        except Exception as e:  # noqa: BLE001
            logger.debug("Monitore nicht lesbar: %s", type(e).__name__)
    return [(0, 0, 1920, 1080)]


def _monitore_user32() -> List[Monitor]:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    liste: List[Monitor] = []

    class _Rect(ctypes.Structure):
        _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                    ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

    rueckruf_typ = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                      ctypes.POINTER(_Rect), wintypes.LPARAM)

    def rueckruf(_hmon, _hdc, rect, _daten):
        r = rect.contents
        liste.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
        return True

    setzen = getattr(user32, "SetThreadDpiAwarenessContext", None)
    alt = None
    if setzen is not None:
        setzen.restype = ctypes.c_void_p
        setzen.argtypes = [ctypes.c_void_p]
        alt = setzen(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2, nur dieser Faden
    try:
        user32.EnumDisplayMonitors(None, None, rueckruf_typ(rueckruf), 0)
    finally:
        if setzen is not None and alt:
            setzen(ctypes.c_void_p(alt))
    if not liste:
        raise OSError("keine Monitore")
    # Hauptmonitor (enthaelt 0,0) zuerst, dann von links nach rechts: stabile Nummern
    liste.sort(key=lambda m: (not (m[0] <= 0 < m[0] + m[2] and m[1] <= 0 < m[1] + m[3]), m[0], m[1]))
    return liste


def _umriss(monitore: Sequence[Monitor]) -> Monitor:
    links = min(m[0] for m in monitore)
    oben = min(m[1] for m in monitore)
    rechts = max(m[0] + m[2] for m in monitore)
    unten = max(m[1] + m[3] for m in monitore)
    return links, oben, rechts - links, unten - oben


def _monitor_von(x: int, y: int, monitore: Sequence[Monitor]) -> Optional[int]:
    for i, (l, o, b, h) in enumerate(monitore):
        if l <= x < l + b and o <= y < o + h:
            return i
    return None


class EyeTermHeadless:
    """Blick-Ablauf fuer die App. Alles laeuft in eigenen Faeden; die App ruft nur Methoden auf.

    Die ``*_fabrik``-Parameter sind fuer Tests (Kamera-Attrappe, Schaetzer-Attrappe usw.).
    """

    def __init__(
        self,
        config: Optional[AppConfig] = None,
        *,
        broadcast: Optional[Callable[[Dict[str, Any]], None]] = None,
        env: Optional[Dict[str, str]] = None,
        kamera_fabrik: Optional[Callable[[AppConfig], Any]] = None,
        schaetzer_fabrik: Optional[Callable[[AppConfig], Any]] = None,
        server_fabrik: Optional[Callable[[int, Callable[[], Dict[str, Any]]], Any]] = None,
        punkt_fabrik: Optional[Callable[[], Any]] = None,
        klick_fabrik: Optional[Callable[[AppConfig, float], Any]] = None,
        monitore: Optional[Callable[[], List[Monitor]]] = None,
        kalibrier_datei: Optional[Path] = None,
    ) -> None:
        self.config = config or AppConfig.from_env(env)
        self._env = env
        self._broadcast = broadcast
        self._kamera_fabrik = kamera_fabrik or _echte_kamera
        self._schaetzer_fabrik = schaetzer_fabrik or _echter_schaetzer
        self._server_fabrik = server_fabrik or _echter_server
        self._punkt_fabrik = punkt_fabrik or _echter_punkt
        self._klick_fabrik = klick_fabrik or _echter_klick_sammler
        self._monitore_lesen = monitore or monitore_lesen
        self._kalibrier_datei = kalibrier_datei

        self._lock = threading.Lock()
        self._halt = threading.Event()
        self._faden: Optional[threading.Thread] = None
        self._laeuft = False
        self._kamera_offen = False
        self._gesicht = False
        self._fehler: Optional[str] = None
        self._blick: Optional[Tuple[int, int, float]] = None
        self._punkt_an = False
        self._hinweis: Optional[str] = None  # klarer Hinweis fuer die Karte (z. B. warum keine Kalibrierung)
        self._gesicht_zeit = 0.0

        self._monitore: List[Monitor] = []
        self._umriss: Monitor = (0, 0, 1920, 1080)
        self._kamera: Any = None
        self._schaetzer: Any = None
        self._server: Any = None
        self._punkt: Any = None
        self._klicks: Any = None
        self._fusion: Any = None
        self._glaetter: Any = None
        self._abbildung: Any = None
        self._fx: Any = None
        self._fy: Any = None
        self._raster: Any = None
        self._tor: Any = None
        self._kalibrierung: Any = None
        self._matrix: Any = None
        self._letzter_klick = 0.0
        self._bilder = 0

    # ------------------------------------------------------------------
    # Schnittstelle fuer die App
    # ------------------------------------------------------------------

    def start(self) -> Dict[str, Any]:
        """Startet Kamera, Blick und Kamerabild. Ohne ``EYETERM_ENABLED=1``: abgelehnt."""
        if not eingeschaltet(self._env):
            return {"ok": False, "grund": "EyeTerm ist aus (EYETERM_ENABLED nicht gesetzt)"}
        with self._lock:
            if self._laeuft:
                return {"ok": True, "schon_an": True, **self._adressen()}
            self._halt.clear()
            self._fehler = None
            self._hinweis = None
            self._bausteine_anlegen()
            self._laeuft = True
        self._faden = threading.Thread(target=self._schleife, name="eyeterm-ablauf", daemon=True)
        self._faden.start()
        return {"ok": True, **self._adressen()}

    def stop(self) -> Dict[str, Any]:
        # Erst die Kalibrierung beenden: ohne Kamerabilder kaeme sie nie zu Ende, und die
        # Ansicht "Punkt 1/9" bliebe in der App stehen (Lauf 44).
        self.kalibrierung_abbrechen()
        self._halt.set()
        if self._faden is not None and self._faden is not threading.current_thread():
            self._faden.join(timeout=self.config.kamera_zeitgrenze_s + 2)
        self._faden = None
        self._abbauen()
        return {"ok": True}

    def status(self) -> Dict[str, Any]:
        k = self._kalibrierung
        return {
            "laeuft": self._laeuft,
            "kamera_offen": self._kamera_offen,
            "gesicht": self._gesicht,
            "kalibriert": self._matrix is not None,
            "kalibrierung_aktiv": bool(k is not None and k.is_active),
            "anweisung": k.current_instruction if (k is not None and k.is_active) else "",
            "fortschritt": round(k.progress_fraction, 2) if (k is not None and k.is_active) else None,
            "korrektur": self._tor.phase if self._tor is not None else None,
            "punkt": self._punkt_an,
            "fehler": self._fehler,
            "hinweis": self._hinweis,
            **self._adressen(),
        }

    def letzter_blick(self) -> Dict[str, Any]:
        """Genau ``{x, y, gueltig, monitor, zeit}``. Aelter als ``blick_haltbar_s``: ungueltig."""
        with self._lock:
            b = self._blick
            laeuft = self._laeuft
            monitore = list(self._monitore)
        if b is None:
            return dict(LEERER_BLICK)
        x, y, t = b
        gueltig = bool(laeuft and self._gesicht and (time.time() - t) <= self.config.blick_haltbar_s)
        return {"x": x, "y": y, "gueltig": gueltig, "monitor": _monitor_von(x, y, monitore),
                "zeit": round(t, 3)}

    def gaze(self) -> Dict[str, Any]:
        """Alter Name, gleiche Antwort wie ``letzter_blick()``."""
        return self.letzter_blick()

    def calibrate(self) -> Dict[str, Any]:
        """Startet die 9-Punkte-Kalibrierung (Ziele zeigt der Referenzpunkt und die App)."""
        if not self._laeuft or self._kalibrierung is None:
            return {"ok": False, "grund": "EyeTerm laeuft nicht"}
        if self._kalibrierung.is_active:
            # Zweiter Klick auf "Kalibrieren": nicht von vorn beginnen
            return {"ok": True, "schon_aktiv": True, "punkte": self._kalibrierung.total_points}
        # Die Kalibrierung zaehlt nur Bilder mit Gesicht: ohne Kamera oder Gesicht stuende sie
        # bei "Punkt 1/9" still (Lauf 44). Dann lieber gleich ein klarer Hinweis.
        if not self._kamera_offen:
            return self._abgelehnt("Kamera ist noch nicht offen")
        if not self._gesicht:
            return self._abgelehnt("Kein Gesicht im Bild: bitte vor die Kamera setzen")
        self._hinweis = None
        _, _, b, h = self._umriss
        self._kalibrierung.start(b, h, old_matrix=self._matrix, broadcast_fn=self._ziel_melden)
        return {"ok": True, "punkte": self._kalibrierung.total_points}

    def _abgelehnt(self, grund: str) -> Dict[str, Any]:
        self._hinweis = f"Kalibrieren nicht moeglich: {grund}"
        return {"ok": False, "grund": self._hinweis}

    def kalibrierung_abbrechen(self) -> Dict[str, Any]:
        """Beendet eine laufende Kalibrierung ohne neue Matrix (Escape, Karte zu, Stopp)."""
        k = self._kalibrierung
        lief = bool(k is not None and k.cancel())
        return {"ok": True, "abgebrochen": lief}

    def toggle_punkt(self, an: Optional[bool] = None) -> Dict[str, Any]:
        """Referenzpunkt auf dem Bildschirm ein/aus. Er klickt nicht und faengt keine Klicks ab."""
        self._punkt_an = (not self._punkt_an) if an is None else bool(an)
        if self._punkt is not None:
            self._punkt.sichtbar(self._punkt_an)
        return {"ok": True, "punkt": self._punkt_an}

    toggle_cursor = toggle_punkt  # alter Name in der App

    # ------------------------------------------------------------------
    # Aufbau / Abbau
    # ------------------------------------------------------------------

    def _adressen(self) -> Dict[str, Any]:
        if self._server is None:
            return {"stream": None, "blick": None}
        basis = self._server.basis
        return {"stream": f"{basis}/stream", "blick": f"{basis}/blick"}

    def _bausteine_anlegen(self) -> None:
        from .cursor.accuracy_gate import AccuracyGate
        from .cursor.residual_grid import ResidualGrid
        from .vision.calibrate import HeadlessCalibrationManager
        from .vision.gaze import GazeFusion, GazeSmoother, GazeToScreen, OneEuroFilter

        g, k, c = self.config.gaze, self.config.korrektur, self.config
        self._monitore = list(self._monitore_lesen())
        self._umriss = _umriss(self._monitore)
        _, _, b, h = self._umriss
        self._fusion = GazeFusion(head_weight_min=g.head_weight_min, head_weight_max=g.head_weight_max,
                                  speed_threshold=g.head_speed_threshold, head_smooth_freq=c.target_fps)
        self._glaetter = GazeSmoother(freq=c.target_fps, min_cutoff=g.min_cutoff, beta=g.beta)
        self._abbildung = GazeToScreen(b, h, gaze_range_x=(g.range_x_min, g.range_x_max),
                                       gaze_range_y=(g.range_y_min, g.range_y_max))
        self._fx = OneEuroFilter(freq=c.target_fps, min_cutoff=1.0, beta=0.007)
        self._fy = OneEuroFilter(freq=c.target_fps, min_cutoff=1.0, beta=0.007)
        self._raster = ResidualGrid(b, h, grid_cols=k.grid_size, grid_rows=k.grid_size)
        self._tor = AccuracyGate(b, h, threshold_on=k.accuracy_threshold,
                                 threshold_off=k.accuracy_off_threshold,
                                 accuracy_radius_frac=k.accuracy_radius_frac,
                                 drift_threshold_frac=k.drift_threshold_frac,
                                 min_clicks=k.accuracy_min_clicks)
        self._kalibrierung = HeadlessCalibrationManager()
        self._matrix = HeadlessCalibrationManager.load_calibration(self._kalibrier_datei)
        if self._matrix is not None:
            self._abbildung.set_calibration(self._matrix)
        self._letzter_klick = time.time()
        self._bilder = 0

        self._server = self._server_fabrik(c.stream.port, self.letzter_blick)
        self._server.start()
        self._punkt = self._punkt_fabrik()
        self._punkt.sichtbar(self._punkt_an)
        diagonale = math.hypot(b, h)
        self._klicks = self._klick_fabrik(c, k.click_max_residual_frac * diagonale)
        self._klicks.start()

    def _abbauen(self) -> None:
        with self._lock:
            self._laeuft = False
        self._gesicht = False
        for name in ("_klicks", "_punkt", "_server"):
            teil = getattr(self, name)
            if teil is not None:
                try:
                    teil.stop()
                except Exception as e:  # noqa: BLE001
                    logger.debug("%s nicht gestoppt: %s", name, type(e).__name__)
                setattr(self, name, None)
        self._kamera_schliessen()
        if self._schaetzer is not None:
            try:
                self._schaetzer.close()
            except Exception:  # noqa: BLE001
                pass
            self._schaetzer = None

    def _kamera_schliessen(self) -> None:
        if self._kamera is not None:
            try:
                self._kamera.stop()
            except Exception:  # noqa: BLE001
                pass
            logger.info("Kamera geschlossen")
        self._kamera = None
        self._kamera_offen = False

    def _kamera_oeffnen(self) -> bool:
        """Oeffnet die Kamera in einem eigenen Faden mit Zeitgrenze (blockierte frueher 10-30 s)."""
        kamera = self._kamera_fabrik(self.config)
        fertig = threading.Event()

        def oeffnen() -> None:
            try:
                kamera.start()
            except Exception as e:  # noqa: BLE001
                logger.debug("Kamera-Start: %s", type(e).__name__)
            fertig.set()

        threading.Thread(target=oeffnen, name="eyeterm-kamera-start", daemon=True).start()
        ende = time.monotonic() + self.config.kamera_zeitgrenze_s
        while not fertig.wait(0.1):
            if self._halt.is_set() or time.monotonic() > ende:
                break
        self._kamera = kamera
        self._kamera_offen = bool(fertig.is_set() and kamera.is_open)
        if self._kamera_offen:
            logger.info("Kamera geoeffnet")
        return self._kamera_offen

    # ------------------------------------------------------------------
    # Schleife
    # ------------------------------------------------------------------

    def _schleife(self) -> None:
        try:
            if not self._kamera_oeffnen():
                if not self._halt.is_set():
                    self._fehler = "Kamera nicht geoeffnet (Zeitgrenze oder kein Geraet)"
                return
            self._schaetzer = self._schaetzer_fabrik(self.config)
            takt = 1.0 / max(1, self.config.target_fps)
            while not self._halt.is_set():
                t0 = time.monotonic()
                bild = self._kamera.read()
                if bild is None:
                    time.sleep(0.02)
                    continue
                self._schritt(bild)
                rest = takt - (time.monotonic() - t0)
                if rest > 0:
                    self._halt.wait(rest)
        except Exception as e:  # noqa: BLE001
            self._fehler = f"Ablauf beendet: {type(e).__name__}"
            logger.debug("Ablauf-Fehler", exc_info=True)
        finally:
            if self._halt.is_set():
                return
            # Fehler im Faden: aufraeumen, damit Kamera und Server nicht offen bleiben.
            self._abbauen()

    def _schritt(self, bild: Any) -> None:
        """Ein Kamerabild: Blick schaetzen, abbilden, korrigieren, melden."""
        self._bilder += 1
        rgb = bild[:, :, ::-1]
        ergebnis = self._schaetzer.estimate(rgb)
        if ergebnis is None:
            self._gesicht = False
            if (self._kalibrierung is not None and self._kalibrierung.is_active
                    and time.time() - self._gesicht_zeit > self.config.kalibrierung_ohne_gesicht_s):
                self.kalibrierung_abbrechen()
                self._hinweis = "Kalibrierung abgebrochen: kein Gesicht im Bild"
            self._klicks.update_prediction(0, 0, False)
            self._bild_weitergeben(bild, None)
            return
        self._gesicht = True
        self._gesicht_zeit = time.time()
        fx, fy = self._fusion.fuse(ergebnis)

        if self._kalibrierung.is_active:
            self._kalibrierung.tick(fx, fy)
            if not self._kalibrierung.is_active:
                self._kalibrierung_uebernehmen()
            self._bild_weitergeben(bild, None)
            return

        sx, sy = self._glaetter.smooth((fx, fy))
        px, py = self._abbildung.to_screen(sx, sy)
        px = self._fx(float(px))
        py = self._fy(float(py))
        dx, dy = self._raster.interpolate(px, py)
        links, oben, b, h = self._umriss
        lx = int(min(max(px + dx, 0), b - 1))
        ly = int(min(max(py + dy, 0), h - 1))
        x, y = links + lx, oben + ly
        with self._lock:
            self._blick = (x, y, time.time())
        self._klicks.update_prediction(x, y, True)
        if self._punkt is not None and self._punkt_an:
            self._punkt.setze(x, y)
        if self._bilder % 15 == 0:
            self._klicks_lernen()
        self._bild_weitergeben(bild, (lx / b, ly / h))

    def _klicks_lernen(self) -> None:
        """Neue Klicks ins Korrektur-Raster (nur Speicher, nur Zahlen)."""
        links, oben, _, _ = self._umriss
        neue = [s for s in self._klicks.get_recent(self.config.korrektur.click_buffer_size)
                if s.timestamp > self._letzter_klick]
        for s in neue:
            self._raster.update(s.predicted_x - links, s.predicted_y - oben,
                                s.click_x - links, s.click_y - oben)
            self._letzter_klick = max(self._letzter_klick, s.timestamp)
        if neue:
            self._tor.update(self._klicks.get_recent(50))

    def _kalibrierung_uebernehmen(self) -> None:
        from .vision.calibrate import HeadlessCalibrationManager
        m = self._kalibrierung.result_matrix
        if m is None:
            return
        self._matrix = m
        self._abbildung.set_calibration(m)
        self._raster.reset()
        try:
            HeadlessCalibrationManager.save_calibration(m, self._kalibrier_datei)
        except OSError as e:
            logger.debug("Kalibrierung nicht gespeichert: %s", type(e).__name__)
        if self._punkt is not None:
            self._punkt.ziel(None)
            self._punkt.sichtbar(self._punkt_an)

    def _ziel_melden(self, nachricht: Dict[str, Any]) -> None:
        """Kalibrier-Ziel in Bildschirm-Koordinaten: an den Referenzpunkt und an die App."""
        links, oben, _, _ = self._umriss
        n = dict(nachricht)
        if n.get("type") == "calibration_target":
            n["x"] = links + int(n["x"])
            n["y"] = oben + int(n["y"])
            if self._punkt is not None:
                self._punkt.ziel((n["x"], n["y"]))
                self._punkt.sichtbar(True)
        elif n.get("type") == "calibration_done" and self._punkt is not None:
            self._punkt.ziel(None)
            self._punkt.sichtbar(self._punkt_an)
        if self._broadcast is not None:
            try:
                self._broadcast(n)
            except Exception:  # noqa: BLE001
                pass

    def _bild_weitergeben(self, bild: Any, punkt: Optional[Tuple[float, float]]) -> None:
        if self._server is None:
            return
        if punkt is not None:
            try:
                import cv2
                bild = bild.copy()
                hh, bb = bild.shape[:2]
                cv2.circle(bild, (int(punkt[0] * bb), int(punkt[1] * hh)), 6, (0, 200, 255), -1)
            except Exception:  # noqa: BLE001
                pass
        self._server.update_frame(bild)


# ----------------------------------------------------------------------
# Echte Bausteine (in Tests ersetzt)
# ----------------------------------------------------------------------

def _echte_kamera(config: AppConfig) -> Any:
    from .vision.camera import CameraCapture
    return CameraCapture(camera_index=config.camera_index)


def _echter_schaetzer(config: AppConfig) -> Any:
    from .vision.gaze import GazeEstimator
    return GazeEstimator(min_confidence=config.gaze.min_confidence)


def _echter_server(port: int, blick: Callable[[], Dict[str, Any]]) -> Any:
    from .stream.camera_server import CameraStreamServer
    return CameraStreamServer(port, blick=blick)


def _echter_punkt() -> Any:
    from .punkt import ReferenzPunkt
    return ReferenzPunkt()


def _echter_klick_sammler(config: AppConfig, max_abstand_px: float) -> Any:
    from .cursor.click_collector import ClickCollector
    k = config.korrektur
    return ClickCollector(maxlen=k.click_buffer_size, max_age=k.click_max_age_ms / 1000.0,
                          max_residual=max_abstand_px)
