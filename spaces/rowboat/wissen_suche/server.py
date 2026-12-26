"""MCP-Dienst ``rowboat-wissen``: Werkzeuge ``wissen_suchen`` und ``wissen_stand`` fuer Rowboat.

Laeuft auf dem Mini-PC im Host-Netz und bindet nur Loopback (127.0.0.1:3240, Pfad /mcp). Ein
Indexer-Faden haelt den Index aktuell; die Vektoren rechnet Ollama am PC (kein Modell hier).
"""
from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

import anyio
from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from .einbetten import Einbetter, OllamaEinbetter, PcNichtErreichbar
from .aufnahme import Aufnahme, AufnahmeBuch, buch_datei
from .erinnern import erinnern, ordner_liste
from .fakten import Gedaechtnis, HindsightGedaechtnis
from .index import WissensIndex
from .indexer import Indexer
from .lokal import ModellFehlt, Nachsortierer, OnnxEinbetter, OnnxNachsortierer
from .pruefung import SperrlisteFehlt, sperrliste_laden
from .suche import wissen_stand, wissen_suchen

log = logging.getLogger(__name__)

HOST = "127.0.0.1"

WERKZEUG_BESCHREIBUNG = (
    "Durchsucht das Rowboat-Wissen (Notizen, Kontakt-Steckbriefe, Newsletter, Wochenbild) nach "
    "BEDEUTUNG, auch ohne exakte Wörter. Liefert Pfade unter knowledge/, die mit file-readText "
    "geöffnet werden können. Ist der PC aus, kommen Stichwort-Treffer mit Hinweis.")

ERINNERN_BESCHREIBUNG = (
    "Vor Beginn einer Arbeit aufrufen: liefert kurze Fakten und die passenden Abschnitte aus dem "
    "freigegebenen Wissen (was es gibt, was schon gemacht und gelernt wurde), jedes Stück mit Quelle "
    "(pfad unter knowledge/). "
    "frage = die Aufgabe in eigenen Worten; bereich grenzt auf einen Ordner ein, z. B. Doku/Spaces.")

STAND_BESCHREIBUNG = ("Stand der Bedeutungssuche: wie viele Notizen eingebettet, offen oder fehlerhaft "
                      "sind, welches Modell, ob Ollama am PC erreichbar ist und wann die letzte Runde lief.")


@dataclass(frozen=True)
class Einstellungen:
    wissen_ordner: str = "/wissen"
    index_datei: str = "/index/wissen.sqlite"
    ollama_url: str = "http://100.84.127.84:11435"
    modell: str = "qwen3-embedding:0.6b"
    dim: int = 1024
    num_ctx: int = 2048
    intervall_s: int = 600
    port: int = 3240
    # "ollama" = Vektoren vom PC (Vorgabe); "onnx" = der Dienst bettet selbst ein (Dateien unten).
    einbetter_art: str = "ollama"
    onnx_modell: str = ""
    onnx_tokenizer: str = ""
    # Nachsortierer: nur aktiv, wenn beide Dateien angegeben sind.
    sortier_modell: str = ""
    sortier_tokenizer: str = ""
    sortier_kandidaten: int = 20
    faeden: int = 1
    # Kommagetrennte Ordner unter knowledge/, aus denen ``erinnern`` liefern darf. Leer = kein Werkzeug.
    erinnern_ordner: str = ""
    # Gedaechtnis (Hindsight), nur auf dem eigenen Rechner. Leer = keine Fakten, keine Aufnahme.
    hindsight_url: str = ""
    hindsight_bank: str = "vibemind"
    fakten_anzahl: int = 8
    # Aufnahme freigegebener Notizen: Abstand der Runden (0 = aus), Notizen je Runde, zugleich.
    aufnahme_abstand_s: int = 3600
    aufnahme_hoechstens: int = 40
    aufnahme_parallel: int = 4
    # Datei mit gesperrten Namen (liegt nicht im Repo). Ohne sie startet der Dienst mit Aufnahme nicht.
    sperrliste_datei: str = ""
    # Zweiter Anschluss, der NUR ``erinnern`` traegt (fuer fremde Agenten). 0 = aus.
    erinnern_port: int = 0


_ENV = {"wissen_ordner": "WISSEN_ORDNER", "index_datei": "WISSEN_INDEX", "ollama_url": "OLLAMA_URL",
        "modell": "EMBED_MODELL", "dim": "EMBED_DIM", "num_ctx": "EMBED_NUM_CTX",
        "intervall_s": "INDEX_INTERVALL_S", "port": "WISSEN_PORT",
        "einbetter_art": "EINBETTER_ART", "onnx_modell": "ONNX_EMBED_MODELL",
        "onnx_tokenizer": "ONNX_EMBED_TOKENIZER", "sortier_modell": "SORTIER_MODELL",
        "sortier_tokenizer": "SORTIER_TOKENIZER", "sortier_kandidaten": "SORTIER_KANDIDATEN",
        "faeden": "MODELL_FAEDEN", "erinnern_ordner": "ERINNERN_ORDNER",
        "hindsight_url": "HINDSIGHT_URL", "hindsight_bank": "HINDSIGHT_BANK", "fakten_anzahl": "FAKTEN_ANZAHL",
        "aufnahme_abstand_s": "AUFNAHME_ABSTAND_S", "aufnahme_hoechstens": "AUFNAHME_HOECHSTENS",
        "aufnahme_parallel": "AUFNAHME_PARALLEL", "sperrliste_datei": "SPERRLISTE_DATEI",
        "erinnern_port": "ERINNERN_PORT"}


def einstellungen_laden(env: Mapping[str, str]) -> Einstellungen:
    """Liest die Env; jeder Wert wird gestrippt (CRLF aus Env-Dateien), leere Werte = Vorgabe."""
    vorgabe = Einstellungen()
    werte: dict[str, object] = {}
    for feld, name in _ENV.items():
        roh = (env.get(name) or "").strip()
        if not roh:
            continue
        werte[feld] = int(roh) if isinstance(getattr(vorgabe, feld), int) else roh
    if "einbetter_art" in werte:
        werte["einbetter_art"] = str(werte["einbetter_art"]).lower()
    return Einstellungen(**{**vorgabe.__dict__, **werte})


def _bauteile(e: Einstellungen, einbetter: Einbetter | None) -> tuple[WissensIndex, Einbetter]:
    if einbetter is None:
        if e.einbetter_art == "ollama":
            einbetter = OllamaEinbetter(e.ollama_url, e.modell, e.dim, num_ctx=e.num_ctx)
        elif e.einbetter_art == "onnx":
            einbetter = OnnxEinbetter(e.onnx_modell, e.onnx_tokenizer, e.modell, e.dim, faeden=e.faeden)
            try:
                einbetter.frage("Probe")
            except PcNichtErreichbar as exc:
                # Sonst suchte der Dienst still nur noch per Stichwort (z. B. EMBED_DIM passt nicht zum Modell).
                raise ModellFehlt(f"lokales Einbett-Modell antwortet nicht brauchbar: {exc}") from None
        else:
            raise ValueError(f"EINBETTER_ART {e.einbetter_art!r} unbekannt (ollama oder onnx)")
    return WissensIndex(Path(e.index_datei), einbetter.modell, einbetter.dim), einbetter


def baue_nachsortierer(e: Einstellungen) -> Nachsortierer | None:
    if not e.sortier_modell and not e.sortier_tokenizer:
        return None
    if not (e.sortier_modell and e.sortier_tokenizer):
        raise ValueError("SORTIER_MODELL und SORTIER_TOKENIZER gehoeren zusammen; nur eines ist gesetzt")
    return OnnxNachsortierer(e.sortier_modell, e.sortier_tokenizer, faeden=e.faeden)


def baue_gedaechtnis(e: Einstellungen) -> Gedaechtnis | None:
    """Anbindung an Hindsight, falls eingestellt. Eine Adresse ausserhalb des Rechners beendet den Start."""
    return HindsightGedaechtnis(e.hindsight_url, e.hindsight_bank) if e.hindsight_url else None


def baue_aufnahme(e: Einstellungen, gedaechtnis: Gedaechtnis | None) -> Aufnahme | None:
    """Der Faden fuer die Aufnahme, falls Gedaechtnis und Freigabe gesetzt sind und der Abstand > 0 ist.

    Fehlt die Sperrliste, startet der Dienst trotzdem (Suche und Abruf laufen), aber jede Runde der
    Aufnahme setzt mit einer Fehlermeldung aus: ohne Sperrliste gingen Namen ungeprueft hinaus.
    """
    ordner = ordner_liste(e.erinnern_ordner)
    if gedaechtnis is None or not ordner or e.aufnahme_abstand_s <= 0:
        return None
    try:
        if not sperrliste_laden(e.sperrliste_datei):
            log.warning("Aufnahme: die Sperrliste %s ist leer - Namen werden nicht erkannt", e.sperrliste_datei)
    except SperrlisteFehlt as exc:
        log.error("Aufnahme setzt aus, bis die Sperrliste da ist: %s", exc)
    return Aufnahme(Path(e.wissen_ordner), ordner, AufnahmeBuch(buch_datei(e.index_datei)), gedaechtnis,
                    e.sperrliste_datei, e.aufnahme_abstand_s, e.aufnahme_hoechstens, e.aufnahme_parallel)


def baue_server(e: Einstellungen, einbetter: Einbetter | None = None,
                index: WissensIndex | None = None, nachsortierer: Nachsortierer | None = None,
                gedaechtnis: Gedaechtnis | None = None) -> FastMCP:
    if index is None:
        index, einbetter = _bauteile(e, einbetter)
    if einbetter is None:
        raise TypeError("baue_server: mit index= muss auch einbetter uebergeben werden")
    wurzel = Path(e.wissen_ordner)
    mcp = FastMCP("wissen", host=HOST, port=e.port, stateless_http=True, json_response=True,
                  streamable_http_path="/mcp")

    @mcp.tool(name="wissen_suchen", description=WERKZEUG_BESCHREIBUNG)
    async def _wissen_suchen(frage: str, anzahl: int = 8) -> str:
        # Im Hilfsfaden: das Einbetten der Frage darf die Ereignisschleife nicht blockieren.
        ergebnis = await anyio.to_thread.run_sync(lambda: wissen_suchen(
            frage, anzahl, index, wurzel, einbetter, nachsortierer, e.sortier_kandidaten))
        return json.dumps(ergebnis, ensure_ascii=False)

    @mcp.tool(name="wissen_stand", description=STAND_BESCHREIBUNG)
    async def _wissen_stand() -> str:
        url = e.ollama_url if e.einbetter_art == "ollama" else None
        ergebnis = await anyio.to_thread.run_sync(lambda: wissen_stand(index, url))
        return json.dumps(ergebnis, ensure_ascii=False)

    freigegeben = ordner_liste(e.erinnern_ordner)
    for ordner in freigegeben:
        if not (wurzel / ordner).is_dir():
            log.warning("erinnern: freigegebener Ordner %s fehlt unter %s (Schreibweise?)", ordner, wurzel)
    if freigegeben:
        _erinnern_anmelden(mcp, e, einbetter, index, nachsortierer, gedaechtnis, freigegeben)
    _gesund_anmelden(mcp)
    return mcp


def _erinnern_anmelden(mcp: FastMCP, e: Einstellungen, einbetter: Einbetter, index: WissensIndex,
                       nachsortierer: Nachsortierer | None, gedaechtnis: Gedaechtnis | None,
                       freigegeben: tuple[str, ...]) -> None:
    wurzel = Path(e.wissen_ordner)

    @mcp.tool(name="erinnern", description=ERINNERN_BESCHREIBUNG)
    async def _erinnern(frage: str, anzahl: int = 3, bereich: str = "") -> str:
        ergebnis = await anyio.to_thread.run_sync(lambda: erinnern(
            frage, anzahl, index, wurzel, einbetter, nachsortierer, freigegeben, bereich,
            kandidaten=e.sortier_kandidaten, gedaechtnis=gedaechtnis, fakten_anzahl=e.fakten_anzahl))
        return json.dumps(ergebnis, ensure_ascii=False)


def _gesund_anmelden(mcp: FastMCP) -> None:
    @mcp.custom_route("/gesund", methods=["GET"])
    async def _gesund(_: Request) -> JSONResponse:
        return JSONResponse({"ok": True})


def baue_erinnern_server(e: Einstellungen, einbetter: Einbetter, index: WissensIndex,
                         nachsortierer: Nachsortierer | None = None,
                         gedaechtnis: Gedaechtnis | None = None) -> FastMCP | None:
    """Zweiter Anschluss mit genau einem Werkzeug, ``erinnern``; ``None``, wenn ``ERINNERN_PORT`` fehlt.

    Fuer Agenten ausserhalb von Rowboat: am ersten Anschluss haengt auch ``wissen_suchen``, das ohne
    Freigabe-Filter durch alle Notizen sucht. Dieser hier teilt Index und Modelle mit dem ersten und
    liefert nur aus den freigegebenen Ordnern. Ohne Freigabe oder mit dem Port des ersten Anschlusses
    endet der Start.
    """
    if not e.erinnern_port:
        return None
    freigegeben = ordner_liste(e.erinnern_ordner)
    if not freigegeben:
        raise ValueError("ERINNERN_PORT ist gesetzt, aber ERINNERN_ORDNER ist leer: es gaebe nichts zu liefern")
    if e.erinnern_port == e.port:
        raise ValueError("ERINNERN_PORT muss ein anderer Port sein als WISSEN_PORT")
    mcp = FastMCP("erinnern", host=HOST, port=e.erinnern_port, stateless_http=True, json_response=True,
                  streamable_http_path="/mcp")
    _erinnern_anmelden(mcp, e, einbetter, index, nachsortierer, gedaechtnis, freigegeben)
    _gesund_anmelden(mcp)
    return mcp


def _im_faden_bedienen(mcp: FastMCP) -> None:
    """Bedient einen weiteren Anschluss in einem eigenen Faden. Scheitert er, bleibt er zu und es steht im Log."""
    def lauf() -> None:
        try:
            mcp.run(transport="streamable-http")
        except BaseException:  # noqa: BLE001 - auch SystemExit von uvicorn (Port belegt) gehoert ins Log
            log.exception("Anschluss %s:%d ist NICHT erreichbar", HOST, mcp.settings.port)

    threading.Thread(target=lauf, name="wissen-erinnern-anschluss", daemon=True).start()


def main() -> None:
    import os

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    e = einstellungen_laden(os.environ)
    # Erst alle Modelle laden: scheitert eines, endet der Start, bevor der Index angefasst wird
    # (ein geaendertes Einbett-Modell leert ihn).
    nachsortierer = baue_nachsortierer(e)
    gedaechtnis = baue_gedaechtnis(e)
    aufnahme = baue_aufnahme(e, gedaechtnis)
    index, einbetter = _bauteile(e, None)
    log.info("rowboat-wissen: Wissen %s, Index %s, Einbetter %s (%s, %d Dim.), Nachsortierer %s, erinnern %s, "
             "Gedaechtnis %s, Aufnahme %s, %s:%d/mcp",
             e.wissen_ordner, e.index_datei, e.ollama_url if e.einbetter_art == "ollama" else "lokal",
             e.modell, e.dim, "an" if nachsortierer else "aus",
             ", ".join(ordner_liste(e.erinnern_ordner)) or "aus", "an" if gedaechtnis else "aus",
             f"alle {e.aufnahme_abstand_s} s" if aufnahme else "aus", HOST, e.port)
    mcp = baue_server(e, einbetter, index=index, nachsortierer=nachsortierer, gedaechtnis=gedaechtnis)
    zweiter = baue_erinnern_server(e, einbetter, index, nachsortierer, gedaechtnis)
    if zweiter is not None:
        log.info("rowboat-wissen: zweiter Anschluss nur fuer erinnern auf %s:%d/mcp", HOST, e.erinnern_port)
        _im_faden_bedienen(zweiter)
    Indexer(index, Path(e.wissen_ordner), einbetter, intervall_s=e.intervall_s).start()
    if aufnahme is not None:
        aufnahme.start()
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()
