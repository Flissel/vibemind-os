"""Der Eingang der Desktop-Leitstelle (core/desktop_leitstelle.py).

* ``POST /api/desktop/auftrag`` ``{"text", "antwortweg"?, "ausfuehrer"?}``  einen Auftrag einreihen;
  ``ausfuehrer`` ("schleife" oder "zweiter") geht dem Schalter vor (core/desktop_ausfuehrer.py)
* ``GET  /api/desktop/auftrag/{id}``  sein Stand
* ``POST /api/desktop/stopp``  Wartendes verwerfen und anhalten, was läuft
* ``GET  /api/desktop/bericht``  alle Aufträge in einem Text

Wer darf: wie bei ``desktop_klicks`` nur über den eigenen Rechner und nicht aus einer Webseite;
lesen darf auch eine Seite vom selben Ursprung.

Ein Auftrag trägt höchstens zwei Zeichen, über den Text genau wie im Körper: das des Sprachdienstes
(``X-Vibemind-Sprache``, core/desktop_sprache.py) oder das der App (``X-Vibemind-Eingabe``). Ohne
Kopf entscheiden die Schalter (core/desktop_freigabe.py). Ein Kopf, der nicht stimmt, ist immer
eine Ablehnung und nie "frei". Jeder Versuch braucht ein frisches Zeichen, auch nach einer Ablehnung
wie 429: Das Zeichen des Sprachdienstes kann dabei schon verbraucht sein.

Läuft das Gehirn mit mehreren Prozessen, gibt es keinen Auftrag (503 ``mehrere_prozesse``): Ein Stopp
träfe womöglich den falschen Prozess (Begründung in core/desktop_leitstelle.py).

Der Port des Gehirns kann von außen erreichbar sein, und Host-Kopf wie Absender lassen sich
vortäuschen. Der Bericht zeigt Auftragstexte und braucht darum das Lesezeichen des Sprachdienstes.
Der einzelne Stand braucht keins: Seine Kennung ist zufällig und steht nur in der Antwort an den
Auftraggeber. Der Stopp braucht keins: Anhalten soll nie an einem Schlüssel scheitern.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from core.desktop_ausfuehrer import AUSFUEHRER
from core.desktop_leitstelle import leitstelle, mehrere_prozesse
from core.desktop_sprache import KOPF_SPRACHE, gesprochen_pruefen, lesen_pruefen
from core.desktop_tagesrest import KOPF_EINGABE, herkunft_pruefen

from .desktop_klicks import aus_einer_webseite, host_ist_lokal

router = APIRouter()

ANTWORTWEGE = ("sprache", "app", "api")
_STATUS = {"leer": 400, "zu_lang": 400, "herkunft": 403, "voll": 429, "geschlossen": 503}


def _nein(grund: str, status: int) -> JSONResponse:
    return JSONResponse({"ok": False, "grund": grund}, status_code=status)


def _erlaubt(request: Request, *, lesen: bool) -> bool:
    return host_ist_lokal(request) and not aus_einer_webseite(request, gleicher_ursprung_ok=lesen)


def _eingabe_lesen(daten: Any) -> Optional[tuple[str, str, dict[str, Any]]]:
    """Text, Antwortweg und der Wunsch nach einem Ausführer (leer, wenn keiner genannt ist; noch nicht geprüft).
    ``None`` bei jeder anderen Form."""
    if not isinstance(daten, dict) or set(daten) - {"text", "antwortweg", "ausfuehrer"}:
        return None
    text, antwortweg = daten.get("text"), daten.get("antwortweg", "api")
    if not isinstance(text, str) or antwortweg not in ANTWORTWEGE:
        return None
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:      # einzelnes Surrogat: weder zu zeichnen noch zu speichern
        return None
    return text, antwortweg, {"ausfuehrer": daten["ausfuehrer"]} if "ausfuehrer" in daten else {}


def _annehmen(plan_ausfuehrer: Any, text: str, antwortweg: str, wunsch: dict[str, Any], sprache: Optional[str],
              eingabe: Optional[str]) -> JSONResponse:
    herkunft = None
    if eingabe is not None:
        # herkunft_pruefen wirft bei Zeichen außerhalb von ASCII, und der Kopf kommt von außen.
        if eingabe.isascii():
            herkunft = herkunft_pruefen({"eingabe": "getippt"}, text, eingabe, plan_vom_aufrufer=False)
        if herkunft is None:
            return _nein("nicht_belegt", 403)
    if sprache is not None:         # zuletzt: Diese Prüfung verbraucht das Zeichen
        herkunft = gesprochen_pruefen(text, sprache)
        if herkunft is None:
            return _nein("nicht_belegt", 403)
    antwort = leitstelle(plan_ausfuehrer).annehmen(text, herkunft=herkunft, antwortweg=antwortweg, **wunsch)
    if antwort["ok"]:
        return JSONResponse(antwort, status_code=202)
    return _nein(antwort["grund"], _STATUS.get(antwort["grund"], 400))


@router.post("/api/desktop/auftrag")
async def desktop_auftrag(request: Request) -> JSONResponse:
    if not _erlaubt(request, lesen=False):
        return _nein("nur_lokal", 403)
    try:
        eingabe = _eingabe_lesen(await request.json())
    except Exception:  # noqa: BLE001 - kein JSON
        eingabe = None
    if eingabe is None:
        return _nein("eingabe_ungueltig", 400)
    text, antwortweg, wunsch = eingabe
    if not text.strip():
        return _nein("leer", 400)
    if wunsch and wunsch["ausfuehrer"] not in AUSFUEHRER:       # vor der Prüfung, die das Zeichen verbraucht
        return _nein("ausfuehrer_unbekannt", 400)
    if mehrere_prozesse():
        return _nein("mehrere_prozesse", 503)
    plan_ausfuehrer = getattr(request.app.state, "plan_executor", None)
    if plan_ausfuehrer is None:
        return _nein("kein_ausfuehrer", 503)
    return await run_in_threadpool(_annehmen, plan_ausfuehrer, text, antwortweg, wunsch,
                                   request.headers.get(KOPF_SPRACHE), request.headers.get(KOPF_EINGABE))


# Ohne ``async`` laufen diese Wege im Threadpool: Ein Stopp wartet unter Umständen mehrere Sekunden.


@router.get("/api/desktop/auftrag/{auftrag_id}")
def desktop_auftrag_stand(request: Request, auftrag_id: str) -> JSONResponse:
    if not _erlaubt(request, lesen=True):
        return _nein("nur_lokal", 403)
    stand = leitstelle().stand(auftrag_id)
    return _nein("unbekannt", 404) if stand is None else JSONResponse(stand)


@router.post("/api/desktop/stopp")
def desktop_stopp(request: Request) -> JSONResponse:
    if not _erlaubt(request, lesen=False):
        return _nein("nur_lokal", 403)
    return JSONResponse(leitstelle().stopp())


@router.get("/api/desktop/bericht")
def desktop_bericht(request: Request) -> JSONResponse:
    if not _erlaubt(request, lesen=True):
        return _nein("nur_lokal", 403)
    if not lesen_pruefen(request.headers.get(KOPF_SPRACHE)):
        return _nein("nicht_belegt", 403)
    return JSONResponse(leitstelle().bericht())
