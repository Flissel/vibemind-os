"""MCP-Server der Pruefhand: zehn Werkzeuge, jedes ruft die gleichnamige Methode der ``Hand``.

Umgebung: ``PRUEFHAND_CDP`` (Chromium der Sandbox), ``PRUEFHAND_URSPRUNG`` (die App, wie das
Chromium sie sieht), ``PRUEFHAND_ABLAGE`` (Screenshots und ``befund.json``). Lauscht per HTTP
auf Port 8790, nur im Netz ``coding-pruefung``. ``mcp`` und ``playwright`` werden erst in
``main()`` bzw. beim Verbinden importiert.
"""

from __future__ import annotations

import asyncio
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any, Dict

from spaces.coding.pruefhand.hand import Hand

logger = logging.getLogger(__name__)

WERKZEUGE = ("oeffnen", "klicken", "tippen", "text", "warten", "screenshot",
             "konsole", "netz", "seite", "befund_abgeben")
PORT = 8790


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

    mcp = FastMCP("pruefhand", host="0.0.0.0", port=PORT)
    for f in (oeffnen, klicken, tippen, text, warten, screenshot, konsole, netz, seite, befund_abgeben):
        mcp.tool(name=f.__name__)(f)
    return mcp


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logger.info("Pruefhand lauscht auf Port %d", PORT)
    erzeuge_server(hand_aus_umgebung()).run(transport="streamable-http")


if __name__ == "__main__":
    main()
