"""MCP-Server der Pruefhand: zehn Werkzeuge, jedes ruft die gleichnamige Methode der ``Hand``.

Umgebung: ``PRUEFHAND_CDP`` (Chromium der Sandbox), ``PRUEFHAND_URSPRUNG`` (die App, wie das
Chromium sie sieht), ``PRUEFHAND_ABLAGE`` (Screenshots und ``befund.json``). Lauscht per HTTP
auf Port 8790, nur im Netz ``coding-pruefung``. ``mcp`` und ``playwright`` werden erst in
``main()`` bzw. beim Verbinden importiert.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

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
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("pruefhand", host="0.0.0.0", port=PORT)
    for name in WERKZEUGE:
        mcp.tool(name=name)(getattr(hand, name))
    return mcp


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logger.info("Pruefhand lauscht auf Port %d", PORT)
    erzeuge_server(hand_aus_umgebung()).run(transport="streamable-http")


if __name__ == "__main__":
    main()
