"""MCP-Server der Pruefhand: zehn Werkzeuge, jedes ruft die gleichnamige Methode der ``Hand``.

Umgebung: ``PRUEFHAND_CDP`` (Chromium der Sandbox), ``PRUEFHAND_URSPRUNG`` (die App, wie das
Chromium sie sieht), ``PRUEFHAND_ABLAGE`` (Screenshots und ``befund.json``). Lauscht per HTTP
auf Port 8790. Jede Anfrage muss ``Authorization: Bearer <PRUEFHAND_SCHLUESSEL>`` tragen (die Sandbox,
also die App unter Test, teilt sich das Netz ``coding-pruefung`` mit der Hand und darf sie nicht
aufrufen koennen). Ohne Schluessel startet der Server nicht, ausser mit ``PRUEFHAND_OHNE_SCHLUESSEL=1``
(nur fuer lokale Versuche). ``mcp`` und ``playwright`` werden erst in ``main()`` bzw. beim Verbinden
importiert.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any, Dict

from spaces.coding.pruefhand.hand import BEFUND_FORM, Hand

logger = logging.getLogger(__name__)

WERKZEUGE = ("oeffnen", "klicken", "tippen", "auswaehlen", "text", "warten", "screenshot",
             "konsole", "netz", "seite", "befund_abgeben")
PORT = 8790
UNGESCHUETZT = "PRUEFHAND_OHNE_SCHLUESSEL"  # nur "1" erlaubt den Start ohne Schluessel (lokal)


class SchluesselPflicht:
    """ASGI-Huelle: jede HTTP-Anfrage braucht ``Authorization: Bearer <schluessel>`` (zeitkonstanter
    Vergleich), sonst 401. Lifespan-Ereignisse laufen durch; alles andere (etwa WebSocket) wird abgewiesen.
    Der Schluessel wird nie geloggt."""

    def __init__(self, app: Any, schluessel: str) -> None:
        if not schluessel:
            raise ValueError("leerer Schluessel")
        self._app = app
        self._erwartet = b"Bearer " + schluessel.encode("utf-8")

    async def __call__(self, scope: Dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] == "lifespan":
            await self._app(scope, receive, send)
            return
        if scope["type"] == "http":
            erhalten = b""
            for name, wert in scope.get("headers", []):
                if name.lower() == b"authorization":
                    erhalten = wert
                    break
            if hmac.compare_digest(erhalten, self._erwartet):
                await self._app(scope, receive, send)
                return
            logger.warning("Anfrage ohne gueltigen Schluessel abgewiesen")
            await send({"type": "http.response.start", "status": 401,
                        "headers": [(b"content-type", b"application/json"),
                                    (b"www-authenticate", b"Bearer"), (b"content-length", b"2")]})
            await send({"type": "http.response.body", "body": b"{}"})
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})


def schluessel_aus_umgebung() -> str:
    return os.environ.get("PRUEFHAND_SCHLUESSEL", "").strip()


def hand_aus_umgebung() -> Hand:
    return Hand(
        os.environ.get("PRUEFHAND_CDP", "http://project-space-vorschau:9223"),
        os.environ.get("PRUEFHAND_URSPRUNG", "http://localhost:3100"),
        Path(os.environ.get("PRUEFHAND_ABLAGE", "/pruefung")),
    )


def erzeuge_server(hand: Hand) -> Any:
    """FastMCP-Server. Jeder Aufruf an die (synchrone) ``Hand`` laeuft auf EINEM eigenen Faden:
    FastMCP ruft Werkzeuge in seiner Ereignisschleife auf, wo sync-Playwright nicht laufen darf,
    und Playwright-Objekte muessen auf dem Faden bleiben, der sie erzeugt hat."""
    from mcp.server.fastmcp import FastMCP, Image

    faden = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pruefhand")

    async def im_faden(name: str, *args: Any) -> Any:
        return await asyncio.get_running_loop().run_in_executor(faden, partial(getattr(hand, name), *args))

    async def oeffnen(pfad: str) -> Any:
        return await im_faden("oeffnen", pfad)

    async def klicken(selektor: str) -> Any:
        return await im_faden("klicken", selektor)

    async def tippen(selektor: str, text: str) -> Any:
        return await im_faden("tippen", selektor, text)

    async def auswaehlen(selektor: str, wert: str) -> Any:
        """Waehlt in einer Auswahlliste (select) den Eintrag mit diesem Wert oder dieser Beschriftung."""
        return await im_faden("auswaehlen", selektor, wert)

    async def text(selektor: str) -> Any:
        return await im_faden("text", selektor)

    async def warten(selektor: str, s: float = 5) -> Any:
        return await im_faden("warten", selektor, s)

    async def screenshot() -> Any:
        """Speichert den Screenshot und liefert ihn dem Agenten als Bild (damit er Sichtbares prueft)."""
        ergebnis = await im_faden("screenshot")
        datei = ergebnis.get("datei") if isinstance(ergebnis, dict) else None
        if not datei:
            return ergebnis
        try:
            daten = (Path(hand.ablage) / datei).read_bytes()
        except OSError as exc:
            logger.warning("Screenshot nicht lesbar: %s", exc)
            return ergebnis
        return [ergebnis, Image(data=daten, format="png")]

    async def konsole() -> Any:
        return await im_faden("konsole")

    async def netz() -> Any:
        return await im_faden("netz")

    async def seite() -> Any:
        return await im_faden("seite")

    async def befund_abgeben(befund: Dict[str, Any]) -> Any:
        return await im_faden("befund_abgeben", befund)

    befund_abgeben.__doc__ = ("Gibt den Befund des Testlaufs ab, genau einmal am Ende. " + BEFUND_FORM)

    mcp = FastMCP("pruefhand", host="0.0.0.0", port=PORT)
    for f in (oeffnen, klicken, tippen, auswaehlen, text, warten, screenshot, konsole, netz, seite, befund_abgeben):
        mcp.tool(name=f.__name__)(f)
    return mcp


def erzeuge_app(mcp: Any, schluessel: str) -> Any:
    """Streamable-HTTP-App des MCP-Servers, mit Schluesselpflicht, wenn ein Schluessel da ist.
    Ohne Schluessel nur, wenn ``PRUEFHAND_OHNE_SCHLUESSEL=1`` gesetzt ist; sonst ``RuntimeError`` (fail closed)."""
    app = mcp.streamable_http_app()
    if schluessel:
        return SchluesselPflicht(app, schluessel)
    if os.environ.get(UNGESCHUETZT) == "1":
        logger.warning("Pruefhand OHNE Schluessel (%s=1) - nur fuer lokale Versuche", UNGESCHUETZT)
        return app
    raise RuntimeError("PRUEFHAND_SCHLUESSEL fehlt - Start verweigert")


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    mcp = erzeuge_server(hand_aus_umgebung())
    try:
        app = erzeuge_app(mcp, schluessel_aus_umgebung())
    except RuntimeError as exc:
        logger.error("%s", exc)
        sys.exit(2)
    logger.info("Pruefhand lauscht auf Port %d", PORT)
    uvicorn.run(app, host=mcp.settings.host, port=mcp.settings.port, log_level="info")


if __name__ == "__main__":
    main()
