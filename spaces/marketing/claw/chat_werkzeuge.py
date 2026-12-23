"""Werkzeug-Server je Chat-Runde (Spec 2026-12-08-marketing-chat-gemeinsam-design.md Abschnitt 5 und 6).

Die Tuer (`claw/shim/marketing_shim.py`) startet ihn fuer genau einen Aufruf mit `marketing_chat` als stdio-Server,
Firma, Bereich, Bezug und Bitte stehen in der Umgebung (MK_CHAT_*). Er meldet nur den Satz des Bereichs
(`chat.bereiche.satz`), `merkzettel_vorschlagen` und `uebergeben` an, jeweils mit fest gebundener Firma (bzw. der
Firma der Bitte): das Modell sieht `firma` in keinem Schema und kann sie nicht setzen. Ebenso das offene Video (`werk`
aus dem Bezug); ohne gueltiges Video fehlen die Werkzeuge dafuer. Was ein Werkzeug anlegt,
meldet der Server selbst zur Bitte (`angelegt`), nicht das Modell. Vor jedem Schreiben meldet er die Bitte als
schreibend (`BittenApi.schreibt`); ist sie gestoppt oder abgelaufen, wird nichts angelegt (GESTOPPT).
Schluessel laedt er selbst: die der Arbeiter-Wege wie die Arbeiter (`umgebung_laden`), die der Marketing-API fuer
`claw.werkzeuge._api` wie `claw/server.py` (`schluessel_laden`, bewusst mit denselben Namen wie dort, also ohne die
Adresse der API). Sie stehen nie in einer Ausgabe, und auf stdout steht nur das Protokoll (Log nach stderr). Rohtext der Marketing-API (HTTP-Rumpf, Netzfehler) geht
nie an das Modell (`_api_fehler_glaetten`).

Start: python -m spaces.marketing.claw.chat_werkzeuge
"""
from __future__ import annotations

import inspect
import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Callable

# Startbar als Modul und als Datei (Muster claw/server.py).
PKG_ROOT = next(p.parent for p in Path(__file__).resolve().parents if p.name == "spaces")
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from spaces.marketing.chat.arbeiter_api import ApiFehler, BittenApi  # noqa: E402
from spaces.marketing.chat import verteiler  # noqa: E402
from spaces.marketing.chat.bereiche import (BEREICHE, MARKE_HINWEIS, SPERRLISTE, bezug_pruefen,  # noqa: E402
                                            offenes_werk, satz, titel)
from spaces.marketing.workers.bild_worker import umgebung_laden  # noqa: E402

log = logging.getLogger(__name__)

SERVER = "mkchat"
UEBERGEBEN = "uebergeben"
MERKZETTEL_VORSCHLAGEN = "merkzettel_vorschlagen"
KEINE_ANTWORT = "Das Werkzeug hat gerade nicht geantwortet."
UEBERGABE_ABGELEHNT = "Die Übergabe wurde abgelehnt."
GESTOPPT = "Die Bitte wurde gestoppt oder ist abgelaufen; es wurde nichts angelegt."
# Werkzeuge, die etwas anlegen: vor jedem Aufruf meldet der Server die Bitte als schreibend (`BittenApi.schreibt`).
# Lehnt die DB das ab (Stopp des Betreibers oder abgelaufene Vergabe), wird nichts angelegt.
SCHREIBEND = frozenset({"plan_vorschlagen", "video_wunsch_eintragen", "video_ton_vormerken"})
# Setzt nur der Server, nie das Modell: in keinem Schema. Nennt ein Aufruf sie trotzdem, fallen sie im Protokoll still
# weg und die Bindung an Firma und offenes Video bleibt; nur ein direkter Python-Aufruf damit wird abgewiesen.
GEBUNDEN = ("firma", "werk")
MERKZETTEL_TITEL_MAX = 80
PFLICHT = ("MK_CHAT_FIRMA", "MK_CHAT_BEREICH", "MK_CHAT_BEZUG", "MK_CHAT_BITTE")

# Schluessel der Marketing-API, die `claw.werkzeuge._api` nur aus der Umgebung liest. Die Tuer gibt sie dem Server
# nicht mit; er laedt sie aus derselben Datei und mit demselben Vorrang wie `claw/server.py` (`_load_env_fallback`).
# Dessen Lader wird nicht importiert: `claw.server` liest beim Import MARKETING_CLAW_MCP_PORT mit int() und kann
# daran scheitern.
# Die Namen sind bewusst dieselben, die auch `claw/server.py` fuer `_api` aus der Datei laedt, damit beide Server
# dieselbe API rufen; die Adresse (MARKETING_API_URL) laedt keiner von beiden aus der Datei, sie kommt aus der
# Umgebung des Prozesses oder aus der Vorgabe in `claw.werkzeuge._api`.
API_NAMEN = ("MARKETING_API_KEY", "MARKETING_AGENT_KEY")
REPO_ROOT = next((p for p in (PKG_ROOT, *PKG_ROOT.parents) if (p / "vibemind-os").is_dir()), PKG_ROOT)
ENV_DATEI = REPO_ROOT / ".env"

# Fehlertexte aus `claw.werkzeuge._api`: "Marketing-API HTTP <status>: <rumpf>" oder "Marketing-API nicht
# erreichbar (...)". Nur der Satz einer Pruefung (400, 422) oder eines Stands, der sie verbietet (409), ist ein Grund
# fuer den Aufrufer (FastAPI `detail` als Text); alles andere wird KEINE_ANTWORT.
_API_PRAEFIX = "Marketing-API "
_API_HTTP = re.compile(r"Marketing-API HTTP (\d{3}): (.*)", re.DOTALL)
_PRUEF_STATUS = ("400", "409", "422")
_STEUERZEICHEN = re.compile(r"[\x00-\x1f\x7f-\x9f]")
GRUND_MAX = 200


def _keine_antwort() -> dict:
    return {"ok": False, "fehler": KEINE_ANTWORT}


def _gestoppt() -> dict:
    return {"ok": False, "fehler": GESTOPPT}


def _fehlerart(e: Exception) -> str:
    """Fuer das Log: Statuscode einer Ablehnung der API oder der Typname, nie der Rohtext."""
    return f"HTTP {e.code}" if isinstance(e, ApiFehler) else type(e).__name__


def schluessel_laden(datei: Path | None = None) -> None:
    """API_NAMEN aus `datei` (Vorgabe ENV_DATEI) nachladen, wenn sie in der Umgebung fehlen oder leer sind; ein
    gesetzter Wert gewinnt. Wie `claw/server.py`: fehlt nichts oder fehlt die Datei, wird nichts gelesen. Werte
    stehen nie in einer Ausgabe."""
    datei = ENV_DATEI if datei is None else datei
    fehlend = [k for k in API_NAMEN if not os.environ.get(k)]
    if not fehlend or not datei.exists():
        return
    for zeile in datei.read_text(encoding="utf-8", errors="replace").splitlines():
        zeile = zeile.strip()
        for k in fehlend:
            if zeile.startswith(k + "="):
                os.environ[k] = zeile.split("=", 1)[1].strip().strip('"').strip("'")


def _pruefgrund(status: str, rumpf: str) -> str | None:
    """Der Satz einer 400/409/422-Ablehnung der API (`detail` als Text), ohne Steuerzeichen und gekuerzt; sonst None."""
    if status not in _PRUEF_STATUS:
        return None
    try:
        detail = json.loads(rumpf).get("detail")
    except (ValueError, AttributeError):
        return None
    if not isinstance(detail, str):
        return None
    grund = _STEUERZEICHEN.sub("", detail).strip()[:GRUND_MAX].strip()
    return grund or None


def _api_fehler_glaetten(name: str, ergebnis: dict) -> dict:
    """Ein Ergebnis ohne `ok`, dessen `fehler` aus der API-Schicht von `claw.werkzeuge` stammt, wird zu einem festen
    Satz (bei einer 400/409/422-Ablehnung zu deren Grund). Eigene Meldungen der Werkzeuge bleiben. Im Log steht nur der
    Name des Werkzeugs und die Art des Fehlers."""
    fehler = ergebnis.get("fehler")
    if ergebnis.get("ok") is True or not isinstance(fehler, str) or not fehler.startswith(_API_PRAEFIX):
        return ergebnis
    treffer = _API_HTTP.fullmatch(fehler)
    art = f"HTTP {treffer.group(1)}" if treffer else "nicht erreichbar"
    grund = _pruefgrund(treffer.group(1), treffer.group(2)) if treffer else None
    log.warning("Werkzeug %s: Marketing-API %s", name, art)
    return {"ok": False, "fehler": grund or KEINE_ANTWORT}


def gebunden(fn: Callable, firma: str, melden: Callable[[dict], None] | None = None,
             vor_schreiben: Callable[[], None] | None = None, werk: str | None = None) -> Callable:
    """`fn` mit fest gebundener Firma und, wenn `fn` es kennt, fest gebundenem Video `werk`: gleicher Name, gleiche
    Doku, Signatur ohne beide.

    Ist `vor_schreiben` gesetzt, wird es vor `fn` gerufen (Anmeldung des Schreibens bei der Bitte). Wirft es, ist das
    Ergebnis GESTOPPT und `fn` wird nicht gerufen. Wirft `fn` oder liefert es kein Objekt, ist das Ergebnis
    `{"ok": False, ...}` ohne den Rohtext des Fehlers (im Log steht nur der Typname). Rohtext der Marketing-API wird
    ein fester Satz (`_api_fehler_glaetten`). Ein Ergebnis mit `ok` und einem Objekt `angelegt` geht an `melden`;
    scheitert das Melden, bleibt das Ergebnis des Werkzeugs.
    """
    name = fn.__name__
    sig = inspect.signature(fn, eval_str=True)
    ohne = sig.replace(parameters=[p for n, p in sig.parameters.items() if n not in GEBUNDEN])
    fest = {"firma": firma, **({"werk": werk} if "werk" in sig.parameters else {})}

    def werkzeug(**kw):
        if any(n in kw for n in GEBUNDEN):                 # beide setzt nie der Aufrufer
            log.warning("Werkzeug %s: Aufruf mit eigener Firma oder eigenem Video abgewiesen", name)
            return _keine_antwort()
        if vor_schreiben is not None:
            try:
                vor_schreiben()
            except Exception as e:  # noqa: BLE001 - Stopp, Ablauf oder Netz: nichts anlegen
                log.info("Werkzeug %s: Schreiben nicht angemeldet (%s)", name, _fehlerart(e))
                return _gestoppt()
        try:
            ergebnis = fn(**fest, **kw)
        except Exception as e:  # noqa: BLE001 - jeder Fehler wird ok False, nie der Rohtext
            log.warning("Werkzeug %s gescheitert (%s)", name, type(e).__name__)
            return _keine_antwort()
        if not isinstance(ergebnis, dict):
            log.warning("Werkzeug %s lieferte kein Objekt (%s)", name, type(ergebnis).__name__)
            return _keine_antwort()
        ergebnis = _api_fehler_glaetten(name, ergebnis)
        angelegt = ergebnis.get("angelegt")
        if melden is not None and ergebnis.get("ok") is True and isinstance(angelegt, dict):
            try:
                melden(angelegt)
            except Exception as e:  # noqa: BLE001 - das Ergebnis des Werkzeugs bleibt
                log.warning("Werkzeug %s: Melden von angelegt gescheitert (%s)", name, type(e).__name__)
        return ergebnis

    werkzeug.__name__ = werkzeug.__qualname__ = name
    werkzeug.__doc__ = fn.__doc__
    werkzeug.__module__ = fn.__module__
    werkzeug.__signature__ = ohne
    annotationen = {n: p.annotation for n, p in ohne.parameters.items() if p.annotation is not inspect.Parameter.empty}
    if ohne.return_annotation is not inspect.Signature.empty:
        annotationen["return"] = ohne.return_annotation
    werkzeug.__annotations__ = annotationen
    return werkzeug


def namen(bereich: str, quelle: str = "leiste", bezug: object = None) -> tuple[str, ...]:
    """Namen der Werkzeuge einer Runde: der Satz des Bereichs, dann `merkzettel_vorschlagen`, dann `uebergeben`
    (nicht in einer Uebergabe-Runde). Die Werkzeuge fuer das offene Video gibt es nur, wenn `bezug` eins nennt, und nie
    in einer Uebergabe-Runde. Die Tuer gibt genau diese Namen frei. Unbekannter Bereich -> KeyError."""
    if bereich not in BEREICHE:
        raise KeyError(bereich)
    eigene = tuple(fn.__name__ for fn in satz(bereich, None if quelle == "uebergabe" else bezug)
                   if fn.__name__ not in SPERRLISTE)
    eigene = (*eigene, MERKZETTEL_VORSCHLAGEN)
    return eigene if quelle == "uebergabe" else (*eigene, UEBERGEBEN)


def _uebergabe_vorpruefen(eigener: str, bitte_id: str, quelle: str, bereich: object, bitte: object) -> str | None:
    """Dieselben Regeln, die die API mit dem Verteiler prueft (Ziel, Weitergabe, Text), hier ohne Anlegen: der Satz
    der Ablehnung oder None. So meldet eine Uebergabe, die ohnehin abgelehnt wuerde, kein Schreiben an (sonst endete
    die Bitte spaeter als "Unterbrochen, nachdem schon etwas angelegt wurde", obwohl nichts entstand)."""
    eltern = {"id": bitte_id, "bereich": eigener, "quelle": quelle, "mandant": "", "fremdtext": False}
    try:
        verteiler.uebergeben(lambda felder: {"id": bitte_id}, eltern, bereich, bitte)    # legt nichts an
    except verteiler.Abgelehnt as e:
        return verteiler.UEBERGABE_SAETZE.get(e.grund, UEBERGABE_ABGELEHNT)
    return None


def _uebergeben_bauen(eigener: str, bitte_id: str, api, quelle: str = "leiste") -> Callable:
    """`uebergeben` fuer die Runde der Bitte `bitte_id` im Bereich `eigener`; die Regeln prueft die API. Was die API
    sicher ablehnte (Ziel, Weitergabe, Text), lehnt das Werkzeug schon vorher ab (`_uebergabe_vorpruefen`), ohne
    Anmeldung. Sonst meldet es vor der Uebergabe das Schreiben an (`api.schreibt`): nach einem Stopp entsteht keine
    Kind-Bitte mehr."""
    # keine Ziele mit platz "marke" (Stufe 1, MARKE_HINWEIS) und keine ohne `uebergabe` (Merkzettel); der Verteiler
    # lehnt beide ohnehin ab
    ziele = [b for b in BEREICHE.values()
             if b.name not in ("allgemein", eigener) and b.platz != "marke" and b.uebergabe]

    def uebergeben(bereich: str, bitte: str) -> dict:
        abgelehnt = _uebergabe_vorpruefen(eigener, bitte_id, quelle, bereich, bitte)
        if abgelehnt is not None:
            log.info("Uebergabe vor dem Schreiben abgelehnt")
            return {"ok": False, "fehler": abgelehnt}
        try:
            api.schreibt(bitte_id)
        except Exception as e:  # noqa: BLE001 - Stopp, Ablauf oder Netz: keine Kind-Bitte
            log.info("Uebergabe: Schreiben nicht angemeldet (%s)", _fehlerart(e))
            return _gestoppt()
        try:
            api.uebergeben(bitte_id, bereich, bitte)
        except ApiFehler as e:
            log.info("Uebergabe abgelehnt (%s)", e.code)
            if e.code == 422:
                return {"ok": False, "fehler": e.grund or UEBERGABE_ABGELEHNT}
            return _keine_antwort()
        except Exception as e:  # noqa: BLE001 - nie der Rohtext
            log.warning("Werkzeug uebergeben gescheitert (%s)", type(e).__name__)
            return _keine_antwort()
        return {"ok": True, "hinweis": f"Im Bereich „{titel(bereich, 'de')}“ entsteht jetzt ein Vorschlag; "
                                       "der Betreiber nimmt ihn dort auf der Seite an."}

    uebergeben.__doc__ = (
        "Gibt einen Wunsch an einen anderen Bereich weiter, wenn er dort hingehört. Dort entsteht ein Vorschlag, "
        "den der Betreiber auf der Seite des Bereichs annimmt.\n"
        "Nutze das höchstens einmal je Antwort.\n"
        "bereich: einer von " + ", ".join(f"{b.name} ({b.titel['de']})" for b in ziele) + ".\n"
        "bitte: der Wunsch in ganzen Sätzen, so dass er ohne diese Unterhaltung verständlich ist.\n"
        + MARKE_HINWEIS)
    return uebergeben


def _merkzettel_bauen(bitte_id: str, api) -> Callable:
    """`merkzettel_vorschlagen` fuer die Runde der Bitte `bitte_id`. Die Firma kommt aus der Bitte (die API liest sie
    aus deren Zeile), nicht aus einem Parameter. Stopp und Ablauf prueft die DB (409): dann GESTOPPT. Zu lang oder
    voll (422): der kurze Grund der API. Die DB meldet die Bitte dabei selbst als schreibend, deshalb kein
    `api.schreibt` davor."""

    def merkzettel_vorschlagen(text: str) -> dict:
        try:
            api.merkzettel(bitte_id, text)
        except ApiFehler as e:
            log.info("Merkzettel-Vorschlag abgelehnt (%s)", e.code)
            if e.code == 409:
                return _gestoppt()
            if e.code == 422 and e.grund:
                return {"ok": False, "fehler": e.grund}
            return _keine_antwort()
        except Exception as e:  # noqa: BLE001 - nie der Rohtext
            log.warning("Werkzeug %s gescheitert (%s)", MERKZETTEL_VORSCHLAGEN, type(e).__name__)
            return _keine_antwort()
        eintrag = {"bereich": "merkzettel", "bezug": {"bereich": "merkzettel"},
                   "titel": str(text).strip()[:MERKZETTEL_TITEL_MAX]}
        try:
            api.angelegt(bitte_id, eintrag)
        except Exception as e:  # noqa: BLE001 - der Vorschlag steht, nur der Knopf "dort ansehen" fehlt
            log.warning("Werkzeug %s: Melden von angelegt gescheitert (%s)", MERKZETTEL_VORSCHLAGEN, _fehlerart(e))
        return {"ok": True, "hinweis": "Der Vorschlag steht jetzt auf dem Merkzettel; er gilt erst, wenn der "
                                       "Betreiber ihn dort annimmt."}

    merkzettel_vorschlagen.__doc__ = (
        "Schlägt einen kurzen Eintrag für den Merkzettel der Firma vor (höchstens 300 Zeichen), etwa eine Vorliebe "
        "des Betreibers. Er gilt erst, wenn der Betreiber ihn auf der Merkzettel-Seite annimmt.")
    return merkzettel_vorschlagen


def werkzeuge(firma: str, bereich: str, bitte: str, quelle: str, api, bezug: object = None) -> list[Callable]:
    """Die gebundenen Werkzeuge einer Runde in der Reihenfolge von `namen`. `bitte` ist die id der laufenden Bitte;
    `angelegt`, Uebergaben, Merkzettel-Vorschlaege und die Anmeldung des Schreibens gehen ueber `api` (BittenApi)
    nur zu ihr. Werkzeuge aus SCHREIBEND melden das Schreiben vor jedem Aufruf an (`api.schreibt`). `bezug` ist der
    Seitenbezug der Bitte; das Video darin wird gebunden."""
    fns = {fn.__name__: fn for fn in satz(bereich, bezug)}
    werk = offenes_werk(bezug)

    def melden(eintrag: dict) -> None:
        api.angelegt(bitte, eintrag)

    def vor_schreiben() -> None:
        api.schreibt(bitte)

    def bauen(n: str) -> Callable:
        if n == UEBERGEBEN:
            return _uebergeben_bauen(bereich, bitte, api, quelle)
        if n == MERKZETTEL_VORSCHLAGEN:
            return _merkzettel_bauen(bitte, api)
        return gebunden(fns[n], firma, melden, vor_schreiben=vor_schreiben if n in SCHREIBEND else None, werk=werk)

    return [bauen(n) for n in namen(bereich, quelle, bezug)]


def _bezug_lesen(roh: str) -> dict | None:
    """MK_CHAT_BEZUG geprueft; None, wenn er unbrauchbar ist: dann fehlen nur die Werkzeuge fuer das Video."""
    try:
        return bezug_pruefen(json.loads(roh))
    except (ValueError, RecursionError) as e:             # auch BezugFehler
        log.warning("Seitenbezug unbrauchbar (%s), keine Werkzeuge fuer ein Video", type(e).__name__)
        return None


def _abbrechen(grund: str) -> None:
    sys.stderr.write(f"{SERVER}: {grund}\n")
    sys.stderr.flush()
    raise SystemExit(2)


def main() -> None:
    """Liest MK_CHAT_FIRMA, MK_CHAT_BEREICH, MK_CHAT_BEZUG, MK_CHAT_BITTE (Pflicht) und MK_CHAT_QUELLE (freiwillig,
    Vorgabe leiste) und startet den stdio-Server. Fehlt etwas oder ist der Bereich unbekannt: Rueckgabewert 2 und
    eine Zeile auf stderr, kein Werkzeug angemeldet."""
    angaben = {k: os.environ.get(k, "").strip() for k in PFLICHT}
    fehlend = [k for k, v in angaben.items() if not v]
    if fehlend:
        _abbrechen("es fehlt " + ", ".join(fehlend))
    firma, bereich, bitte = angaben["MK_CHAT_FIRMA"], angaben["MK_CHAT_BEREICH"], angaben["MK_CHAT_BITTE"]
    quelle = os.environ.get("MK_CHAT_QUELLE", "").strip() or "leiste"
    if bereich not in BEREICHE:
        _abbrechen("unbekannter Bereich")
    umgebung_laden()
    schluessel_laden()          # vor den Werkzeugen: sonst antwortet jedes mit HTTP 401
    basis, schluessel = os.environ.get("MARKETING_BILD_URL", "").strip(), os.environ.get("MARKETING_BILD_KEY", "")
    if not basis or not schluessel.strip():
        _abbrechen("es fehlt MARKETING_BILD_URL oder MARKETING_BILD_KEY")
    liste = werkzeuge(firma, bereich, bitte, quelle, BittenApi(basis, schluessel.strip()),
                      _bezug_lesen(angaben["MK_CHAT_BEZUG"]))

    from mcp.server.fastmcp import FastMCP

    from spaces.marketing.claw.mcp_huelle import im_thread

    server = FastMCP(SERVER, log_level="WARNING")
    for fn in liste:
        server.tool()(im_thread(fn))
    server.run("stdio")


if __name__ == "__main__":
    main()
