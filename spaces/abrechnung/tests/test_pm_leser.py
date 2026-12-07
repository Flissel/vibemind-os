"""Tests fuer pm_leser.py: ein `tools/call` je Werkzeug als JSON-RPC ueber HTTP, wie pm-mcp ihn
erwartet. Jede unbrauchbare Antwort, jeder Netzfehler und jeder Status ausser 200 ist derselbe Fall:
`PmNichtErreichbar` mit dem Text `PM_GESTOERT`. Kein Token und keine Adresse in Meldung, repr oder
eigenem Log."""
from __future__ import annotations

import json
import logging
import socket
import time
from collections.abc import Callable, Iterator

import httpx
import pytest

from spaces.abrechnung.pm_leser import ANTWORT_MAX, PM_ZEITLIMIT, PmLeser
from spaces.abrechnung.quellen import (
    KONTAKT_FEHLT,
    PM_AUS,
    PM_GESTOERT,
    PROJEKT_FEHLT,
    SALES_AUS,
    SALES_GESTOERT,
    PmNichtErreichbar,
    Quellen,
    QuelleNichtDa,
)
from spaces.abrechnung.tests.pm_attrappe import TOKEN, URL, PmAttrappe

DIGEST = {"projekte": [{"slug": "beispiel-projekt", "titel": "<Titel>"}]}


def leser(attrappe: PmAttrappe, token: str = TOKEN) -> PmLeser:
    return PmLeser(URL, token, transport=attrappe.transport)


def gestoert(aufruf: Callable[[], object]) -> PmNichtErreichbar:
    with pytest.raises(PmNichtErreichbar) as info:
        aufruf()
    assert isinstance(info.value, QuelleNichtDa)
    assert str(info.value) == PM_GESTOERT
    return info.value


def roh(content_type: str, rumpf: str, status: int = 200) -> httpx.MockTransport:
    """Ein Transport, der genau diesen Rumpf liefert, fuer Antworten, die pm-mcp nie schicken sollte."""
    return httpx.MockTransport(
        lambda anfrage: httpx.Response(status, headers={"Content-Type": content_type}, content=rumpf.encode()))


def sse(nachricht: dict) -> str:
    return f"event: message\r\ndata: {json.dumps(nachricht)}\r\n\r\n"


def ergebnis(text: str, anfrage_id: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": anfrage_id, "result": {"content": [{"type": "text", "text": text}],
                                                           "isError": False}}


# --- feste Werte ----------------------------------------------------------------------------------

def test_feste_werte():
    assert PM_ZEITLIMIT == 5.0
    assert ANTWORT_MAX == 1_048_576
    assert PM_AUS == "Aufträge (pm-claw) sind für die Abrechnung nicht eingerichtet."
    assert PM_GESTOERT == "Aufträge (pm-claw) sind gerade nicht erreichbar."
    assert SALES_AUS == "Sales ist für die Abrechnung nicht eingerichtet."
    assert SALES_GESTOERT == "Sales ist gerade nicht erreichbar."
    assert PROJEKT_FEHLT == "Dieses Projekt gibt es in Aufträge nicht."
    assert KONTAKT_FEHLT == "Diesen Sales-Kontakt gibt es nicht."


def test_quelle_nicht_da_traegt_nur_die_503_texte():
    for text in (PM_AUS, PM_GESTOERT, SALES_AUS, SALES_GESTOERT):
        assert str(QuelleNichtDa(text)) == text
    for falsch in (PROJEKT_FEHLT, KONTAKT_FEHLT, "irgendwas"):
        with pytest.raises(ValueError):
            QuelleNichtDa(falsch)
    assert str(PmNichtErreichbar()) == PM_GESTOERT
    assert isinstance(PmNichtErreichbar(), QuelleNichtDa)


def test_quellen_vorgabe_leer_und_unveraenderlich():
    q = Quellen()
    assert q.pm is None and q.sales is None
    with pytest.raises(AttributeError):
        q.pm = None  # type: ignore[misc]


def test_pm_leser_erfuellt_pm_zugang():
    from spaces.abrechnung.quellen import PmZugang
    zugang: PmZugang = leser(PmAttrappe())
    assert Quellen(pm=zugang).pm is zugang


# --- Anfrage und Antwort --------------------------------------------------------------------------

def test_anfrage_wie_pm_mcp_sie_erwartet():
    attrappe = PmAttrappe(antworten={"digest": DIGEST, "projekt_lesen": {"slug": "beispiel-projekt"}})
    pm = leser(attrappe)
    assert pm.werkzeug("digest", {}) == DIGEST
    pm.werkzeug("projekt_lesen", {"slug": "beispiel-projekt"})
    erste, zweite = attrappe.anfragen
    assert erste.method == "POST"
    assert str(erste.url) == URL
    assert erste.headers["Authorization"] == f"Bearer {TOKEN}"
    assert erste.headers["Accept"] == "application/json, text/event-stream"
    assert erste.headers["Content-Type"] == "application/json"
    assert json.loads(erste.content) == {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "digest", "arguments": {}}}
    assert json.loads(zweite.content) == {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                          "params": {"name": "projekt_lesen",
                                                     "arguments": {"slug": "beispiel-projekt"}}}
    assert attrappe.aufrufe == [("digest", {}), ("projekt_lesen", {"slug": "beispiel-projekt"})]


def test_antwort_als_sse_und_als_json():
    als_sse = leser(PmAttrappe(antworten={"digest": DIGEST}, art="sse")).werkzeug("digest", {})
    als_json = leser(PmAttrappe(antworten={"digest": DIGEST}, art="json")).werkzeug("digest", {})
    assert als_sse == als_json == DIGEST


def test_sse_nimmt_die_erste_data_zeile_mit_passender_id():
    rumpf = ("event: message\r\ndata: {\"jsonrpc\": \"2.0\", \"method\": \"notifications/message\"}\r\n\r\n"
             + sse(ergebnis("{\"a\": 1}", anfrage_id=7)) + sse(ergebnis("{\"a\": 2}")) + sse(ergebnis("{\"a\": 3}")))
    pm = PmLeser(URL, TOKEN, transport=roh("text/event-stream; charset=utf-8", rumpf))
    assert pm.werkzeug("digest", {}) == {"a": 2}


@pytest.mark.parametrize("zeichen", [" ", " ", "\u0085"], ids=["U+2028", "U+2029", "U+0085"])
@pytest.mark.parametrize("art", ["sse", "json"])
def test_unicode_zeilentrenner_im_wert_bleiben_im_wert(zeichen: str, art: str):
    """SSE kennt als Zeilenende nur CR, LF und CRLF. pm-mcp schickt U+2028, U+2029 und U+0085 roh im
    JSON; ein solcher Titel darf die `data:`-Zeile nicht teilen."""
    antwort = {"titel": f"A{zeichen}B"}
    attrappe = PmAttrappe(antworten={"digest": antwort}, art=art)
    assert leser(attrappe).werkzeug("digest", {}) == antwort


def test_sse_zeilenenden_cr_lf_und_crlf():
    rumpf = ("event: message\rdata: {\"jsonrpc\": \"2.0\", \"method\": \"x\"}\r"
             + "event: message\ndata: " + json.dumps(ergebnis("{\"a\": 1}"), ensure_ascii=False) + "\n\n")
    assert PmLeser(URL, TOKEN, transport=roh("text/event-stream", rumpf)).werkzeug("digest", {}) == {"a": 1}


def test_fehler_des_werkzeugs_kommt_durch():
    attrappe = PmAttrappe(antworten={"feld_lesen": {"fehler": "x"}})
    assert leser(attrappe).werkzeug("feld_lesen", {"slug": "beispiel-projekt"}) == {"fehler": "x"}


# --- gestoert -------------------------------------------------------------------------------------

def test_falsches_token_ist_gestoert(caplog):
    caplog.set_level(logging.DEBUG)
    falsches = "falsches-token-0123456789abcdefghijklmnop"
    attrappe = PmAttrappe(antworten={"digest": DIGEST})
    fehler = gestoert(lambda: leser(attrappe, token=falsches).werkzeug("digest", {}))
    assert attrappe.aufrufe == []
    for geheim in (falsches, TOKEN):
        assert geheim not in str(fehler)
        assert geheim not in repr(fehler)
        assert geheim not in caplog.text
    eigene = [r.getMessage() for r in caplog.records if r.name.startswith("abrechnung")]
    assert eigene and all(URL not in m and "pm.example.invalid" not in m for m in eigene)


def test_ausfall_der_attrappe():
    attrappe = PmAttrappe(antworten={"digest": DIGEST}, ausfall=True)
    fehler = gestoert(lambda: leser(attrappe).werkzeug("digest", {}))
    assert fehler.__cause__ is None
    assert attrappe.aufrufe == []
    assert attrappe.anfragen == []


def test_jsonrpc_fehler_und_iserror_sind_gestoert():
    jsonrpc_fehler = {"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "Invalid params"}}
    is_error = {"jsonrpc": "2.0", "id": 1,
                "result": {"content": [{"type": "text", "text": "{\"fehler\": \"x\"}"}], "isError": True}}
    for nachricht in (jsonrpc_fehler, is_error):
        gestoert(lambda: PmLeser(URL, TOKEN, transport=roh("text/event-stream", sse(nachricht))).werkzeug("digest", {}))
    # ein Werkzeug, das pm-mcp nicht kennt, endet ebenfalls mit isError
    gestoert(lambda: leser(PmAttrappe()).werkzeug("gibt_es_nicht", {}))


def _kaputt_status_500() -> httpx.MockTransport:
    return PmAttrappe(antworten={"digest": DIGEST}, fehler_status=500).transport


@pytest.mark.parametrize("transport", [
    pytest.param(lambda: roh("application/json", "kein json"), id="kein-json"),
    pytest.param(lambda: roh("text/event-stream", "kein json"), id="sse-kein-json"),
    pytest.param(lambda: roh("text/event-stream", "event: message\r\n\r\n"), id="sse-ohne-data"),
    pytest.param(lambda: roh("text/event-stream", sse(ergebnis("{}", anfrage_id=2))), id="falsche-id-sse"),
    pytest.param(lambda: roh("application/json", json.dumps(ergebnis("{}", anfrage_id=2))), id="falsche-id-json"),
    pytest.param(lambda: roh("text/event-stream", sse({"jsonrpc": "2.0", "id": 1, "result": {"content": []}})),
                 id="leerer-content"),
    pytest.param(lambda: roh("text/event-stream", sse({"jsonrpc": "2.0", "id": 1, "result": {}})),
                 id="ohne-content"),
    pytest.param(lambda: roh("text/event-stream", sse(ergebnis("[1]"))), id="text-ist-liste"),
    pytest.param(lambda: roh("text/event-stream", sse(ergebnis("kein json"))), id="text-kein-json"),
    pytest.param(lambda: roh("application/json", "[1]"), id="rumpf-ist-liste"),
    pytest.param(lambda: roh("text/plain", json.dumps(ergebnis("{}"))), id="fremde-art"),
    pytest.param(lambda: httpx.MockTransport(lambda a: httpx.Response(
        200, headers={"Content-Type": "application/json"}, content=b"\xff\xfe{}")), id="kein-utf8"),
    pytest.param(_kaputt_status_500, id="status-500"),
])
def test_kaputte_antworten_sind_gestoert(transport: Callable[[], httpx.MockTransport]):
    gestoert(lambda: PmLeser(URL, TOKEN, transport=transport()).werkzeug("digest", {}))


def test_zu_grosse_antwort_ist_gestoert():
    attrappe = PmAttrappe(antworten={"digest": {"x": "a" * ANTWORT_MAX}})
    gestoert(lambda: leser(attrappe).werkzeug("digest", {}))


def test_zu_grosse_antwort_ohne_laenge_wird_abgebrochen():
    """Ohne Content-Length liest der Leser nur bis knapp ueber ANTWORT_MAX und bricht dann ab."""
    gelesen: list[int] = []

    def stuecke() -> Iterator[bytes]:
        for i in range(64):                    # 64 x 64 KiB = 4 MiB
            gelesen.append(i)
            yield b"a" * 65_536

    transport = httpx.MockTransport(lambda a: httpx.Response(
        200, headers={"Content-Type": "text/event-stream"}, content=stuecke()))
    gestoert(lambda: PmLeser(URL, TOKEN, transport=transport).werkzeug("digest", {}))
    assert len(gelesen) <= ANTWORT_MAX // 65_536 + 2


def test_weiterleitung_wird_nicht_gefolgt():
    attrappe = PmAttrappe(antworten={"digest": DIGEST}, fehler_status=307)
    gestoert(lambda: leser(attrappe).werkzeug("digest", {}))
    assert len(attrappe.anfragen) == 1


def test_zeitueberschreitung():
    attrappe = PmAttrappe(antworten={"digest": DIGEST}, ausnahme=httpx.ReadTimeout)
    gestoert(lambda: leser(attrappe).werkzeug("digest", {}))
    assert attrappe.aufrufe == []


def test_tropfender_server_endet_nach_der_frist():
    """Ein Server, der alle 0,2 s eine SSE-Kommentarzeile schickt, haelt jede Lesefrist einzeln ein.
    Die Gesamtfrist beendet den Aufruf trotzdem, deutlich unter 2 x zeitlimit."""
    zeitlimit = 0.5
    gesendet: list[int] = []

    def tropfen() -> Iterator[bytes]:
        for i in range(50):                    # ohne Gesamtfrist 10 s
            gesendet.append(i)
            time.sleep(0.2)
            yield b": ping\r\n"

    transport = httpx.MockTransport(lambda a: httpx.Response(
        200, headers={"Content-Type": "text/event-stream"}, content=tropfen()))
    pm = PmLeser(URL, TOKEN, transport=transport, zeitlimit=zeitlimit)
    start = time.monotonic()
    gestoert(lambda: pm.werkzeug("digest", {}))
    dauer = time.monotonic() - start
    assert dauer < 2 * zeitlimit
    assert len(gesendet) < 50


def test_geschlossener_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    pm = PmLeser(f"http://127.0.0.1:{port}/mcp", TOKEN, zeitlimit=1.0)
    start = time.monotonic()
    try:
        gestoert(lambda: pm.werkzeug("digest", {}))
    finally:
        pm.schliessen()
    assert time.monotonic() - start < 3.0


def test_repr_ohne_token_und_url():
    pm = PmLeser(URL, TOKEN, transport=PmAttrappe().transport)
    for text in (repr(pm), str(pm)):
        assert TOKEN not in text
        assert URL not in text and "pm.example.invalid" not in text
    pm.schliessen()
