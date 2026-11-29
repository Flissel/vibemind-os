"""Kamerabild (MJPEG) und letzter Blickpunkt, nur fuer die eigene App.

Zurueckgeholt aus dem alten EyeTerm (vor ec98a0c6) und verschaerft (29.11.2026):

- bindet nur an 127.0.0.1;
- jeder Pfad beginnt mit einem Zufalls-Schluessel, der bei jedem Start neu entsteht und nur
  ueber IPC an die App geht (``/<schluessel>/stream``, ``/<schluessel>/blick``). Ohne
  Schluessel: 403;
- kein ``Access-Control-Allow-Origin``: Eine fremde Webseite im Browser kann Bild und Blick
  weder lesen noch einbetten-und-auswerten; die App bindet das Bild als ``<img>`` ein;
- der Host-Kopf muss 127.0.0.1 oder localhost sein (gegen DNS-Rebinding);
- kein Beenden fremder Prozesse: Ist der Wunsch-Port belegt, nimmt der Server einen freien
  und meldet ihn ueber ``port``.
Nichts davon schreibt auf die Platte.
"""

import hmac
import json
import logging
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger("eyeterm.stream")

ERLAUBTE_HOSTS = ("127.0.0.1", "localhost")


class _StreamHandler(BaseHTTPRequestHandler):
    server: "CameraStreamServer"

    def do_GET(self):  # noqa: N802 - Name der Basisklasse
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        if host not in ERLAUBTE_HOSTS:
            self.send_error(403)
            return
        teile = self.path.split("?", 1)[0].strip("/").split("/")
        if len(teile) != 2 or not hmac.compare_digest(teile[0], self.server.schluessel):
            self.send_error(403)
            return
        ziel = teile[1]
        if ziel == "stream":
            self._serve_mjpeg()
        elif ziel == "blick":
            self._json(self.server.letzter_blick())
        elif ziel == "status":
            self._json({"status": "running", "has_frame": self.server.get_current_jpeg() is not None})
        else:
            self.send_error(404)

    def _json(self, daten: Dict[str, Any]) -> None:
        body = json.dumps(daten).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass

    def _serve_mjpeg(self):
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.end_headers()
        while not self.server.shutdown_flag.is_set():
            frame_bytes = self.server.get_current_jpeg()
            if frame_bytes is None:
                time.sleep(0.05)
                continue
            try:
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n")
                self.wfile.write(f"Content-Length: {len(frame_bytes)}\r\n\r\n".encode())
                self.wfile.write(frame_bytes)
                self.wfile.write(b"\r\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                break
            time.sleep(1 / 30)

    def log_message(self, format, *args):  # noqa: A002 - keine Zugriffsprotokolle
        pass


class _ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    # HTTPServer setzt sonst SO_REUSEADDR; unter Windows darf dann ein zweiter Prozess denselben
    # Port binden und Anfragen abfangen. Stattdessen exklusiv binden.
    allow_reuse_address = False

    def server_bind(self):
        exklusiv = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if exklusiv is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, exklusiv, 1)
        super().server_bind()


class CameraStreamServer(_ThreadingHTTPServer):
    """Kamerabild und Blick fuer die App. ``start()`` laeuft in einem eigenen Faden."""

    def __init__(self, port: int = 8099, *, blick: Optional[Callable[[], Dict[str, Any]]] = None):
        self.schluessel = secrets.token_urlsafe(24)
        self._current_jpeg: Optional[bytes] = None
        self._frame_lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._blick = blick
        self.shutdown_flag = threading.Event()
        try:
            super().__init__(("127.0.0.1", port), _StreamHandler)
        except OSError:
            logger.info("Port %d belegt, nehme einen freien", port)
            super().__init__(("127.0.0.1", 0), _StreamHandler)
        self.port = self.server_address[1]

    @property
    def basis(self) -> str:
        """Die Adresse, unter der die App Bild und Blick abholt (mit Schluessel)."""
        return f"http://127.0.0.1:{self.port}/{self.schluessel}"

    def update_frame(self, frame: Any, quality: int = 70) -> None:
        try:
            import cv2
            _, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
            with self._frame_lock:
                self._current_jpeg = jpeg.tobytes()
        except Exception as e:  # noqa: BLE001
            logger.debug("Bild nicht kodiert: %s", type(e).__name__)

    def get_current_jpeg(self) -> Optional[bytes]:
        with self._frame_lock:
            return self._current_jpeg

    def letzter_blick(self) -> Dict[str, Any]:
        if self._blick is None:
            return {"x": None, "y": None, "gueltig": False, "monitor": None, "zeit": None}
        return self._blick()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self.shutdown_flag.clear()
        self._thread = threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.5},
                                        name="eyeterm-kamera", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.shutdown_flag.set()
        try:
            self.shutdown()
            self.server_close()
        except Exception:  # noqa: BLE001
            pass
        if self._thread:
            self._thread.join(timeout=2)
