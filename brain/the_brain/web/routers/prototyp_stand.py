"""``POST /api/ideas/prototyp-stand`` ``{"karte": <Kennung>}``: die App meldet, dass eine Idee mit
Prototyp-Karte geoeffnet wurde; das Gehirn laesst den Stand holen (core/prototyp_stand.py).

Der neue Stand kommt ueber die Datenbank in die offene Leinwand, die Antwort dient nur dem Protokoll.
Wer darf: wie bei ``desktop_klicks`` nur ueber den eigenen Rechner und nicht aus einer Webseite.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .desktop_klicks import aus_einer_webseite, host_ist_lokal

router = APIRouter()


@router.post("/api/ideas/prototyp-stand")
async def prototyp_stand(request: Request) -> JSONResponse:
    if not host_ist_lokal(request) or aus_einer_webseite(request, gleicher_ursprung_ok=False):
        return JSONResponse({"ok": False, "grund": "nur_lokal"}, status_code=403)
    try:
        daten: Any = await request.json()
    except Exception:  # noqa: BLE001
        daten = None
    from core.ideen_fest_contract import ist_kennung
    if not isinstance(daten, dict) or set(daten) != {"karte"} or not ist_kennung(daten["karte"]):
        return JSONResponse({"ok": False, "grund": "eingabe_ungueltig"}, status_code=400)
    from starlette.concurrency import run_in_threadpool
    from core.prototyp_stand import holen
    return JSONResponse(await run_in_threadpool(holen, daten["karte"]))
