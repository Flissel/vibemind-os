"""Schreibwege des Agenten am offenen Video (Entwurf 2026-12-22-werkbank-aendern-im-chat): /api/agent/chat/werkbank/...
Header X-Agent-Key, Query `firma` wie bei den Lesewegen (chat_lesen). Beide merken nur vor: Wuensche je Szene und "Nur
Ton neu". Angewendet wird allein auf der Pruefseite (werkbank.pult_vorgemerkt_anwenden, X-Pult-Key); einen Weg dorthin
gibt es hier nicht.
"""
from __future__ import annotations

from fastapi import APIRouter, Body, Header, Query

from spaces.marketing.api import werkbank
from spaces.marketing.api.bilder import _agent_schluessel
from spaces.marketing.api.chat_lesen import _aktive_firma, _kennung

router = APIRouter(prefix="/api/agent/chat/werkbank")


@router.post("/{aid}/wuensche")
def wuensche(aid: str, payload: dict = Body(...), firma: str = Query(...), x_agent_key: str | None = Header(None)):
    """{szenen, wunsch, ersetzen, bisher}: Wunsch fuer eine oder mehrere Szenen eintragen, alle oder keine."""
    _agent_schluessel(x_agent_key)
    a = _kennung(aid, "Unbekannter Auftrag")
    m = _aktive_firma(firma)
    return werkbank.wuensche_eintragen(a, m, payload.get("szenen"), payload.get("wunsch"), payload.get("ersetzen"),
                                       payload.get("bisher"))


@router.post("/{aid}/ton")
def ton(aid: str, payload: dict = Body(...), firma: str = Query(...), x_agent_key: str | None = Header(None)):
    """{szenen, zuruecknehmen}: "Nur Ton neu" vormerken oder den Vermerk zuruecknehmen, alle oder keine."""
    _agent_schluessel(x_agent_key)
    a = _kennung(aid, "Unbekannter Auftrag")
    m = _aktive_firma(firma)
    return werkbank.ton_vormerken(a, m, payload.get("szenen"),
                                  not werkbank._ja_nein(payload.get("zuruecknehmen"), "zuruecknehmen"))
