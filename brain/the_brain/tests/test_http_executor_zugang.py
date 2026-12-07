"""Feste Absichten schicken den Zugangsschluessel: das allgemeine HTTP-Ziel (core/capability_targets.HttpExecutor).

Mit einem Ursprung aus ``VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE`` setzt das Ziel ``Authorization: Bearer vmk_...``
und folgt keiner Weiterleitung. Ohne gelisteten Ursprung bleibt der Aufruf wie bisher. Beide Zweige werden
geprueft: ohne Custom Spaces (``requests.request``) und mit Custom Spaces (der Riegel, ``sitzung.send``).
Ein kleiner HTTP-Server im Test spielt die Dienste. Alle Werte sind erfunden. Kein Netz ausser 127.0.0.1.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import capability_targets as ct  # noqa: E402
from core import custom_spaces as cs  # noqa: E402
from core import zugang_kopf  # noqa: E402
from test_custom_space_ziel import _Server  # noqa: E402  (derselbe Ordner)
from test_custom_spaces import EINTRAG  # noqa: E402  (derselbe Ordner)

ORG_SCHLUESSEL = "vmk_" + 43 * "q"  # erfunden, nur im Test
KOPF = f"Bearer {ORG_SCHLUESSEL}"


@pytest.fixture
def umgebung(monkeypatch):
    for name in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy",
                 "VIBEMIND_ZUGANG_SCHLUESSEL_FILE", "VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("VIBEMIND_ZUGANG_SCHLUESSEL", ORG_SCHLUESSEL)
    zugang_kopf._warnung_zuruecksetzen()
    yield monkeypatch
    zugang_kopf._warnung_zuruecksetzen()


@pytest.fixture
def dienst():
    s = _Server()
    s.antwort(200, {"ok": True})
    yield s
    s.stoppen()


@pytest.fixture
def zweiter_dienst():
    s = _Server()
    s.antwort(200, {"ok": True})
    yield s
    s.stoppen()


@pytest.fixture(params=["ohne_custom_spaces", "mit_custom_spaces"])
def zweig(request, umgebung, tmp_path):
    """Waehlt den Zweig in ``HttpExecutor._call`` und zaehlt, wie oft der Riegel lief."""
    monkeypatch = umgebung
    space = None
    if request.param == "mit_custom_spaces":
        space = _Server()
        pfad = tmp_path / "custom-spaces.json"
        pfad.write_text(json.dumps({"gehirn": [{**EINTRAG, "basis": space.adresse}]}), encoding="utf-8")
        monkeypatch.setenv(cs.DATEI_ENV, str(pfad))
        monkeypatch.delenv(cs.HOST_ENV, raising=False)
        monkeypatch.setattr(cs, "_im_container", lambda: False)
        monkeypatch.setattr(cs, "PORTS", (space.port,))
        assert len(cs.laden(neu=True)) == 1
    else:
        monkeypatch.delenv(cs.DATEI_ENV, raising=False)
        assert not cs.laden(neu=True)

    zaehler = {"riegel": 0}
    echt = ct.HttpExecutor._senden_mit_riegel

    def mitzaehlen(self, *a, **k):
        zaehler["riegel"] += 1
        return echt(self, *a, **k)

    monkeypatch.setattr(ct.HttpExecutor, "_senden_mit_riegel", mitzaehlen)
    yield request.param, zaehler
    if space is not None:
        assert space.anfragen == []
        space.stoppen()
    monkeypatch.delenv(cs.DATEI_ENV, raising=False)
    cs.laden(neu=True)


def _riegel_erwartet(zweig_name: str) -> int:
    return 1 if zweig_name == "mit_custom_spaces" else 0


def _rufen(adresse: str, methode: str = "GET"):
    return ct.build_executor(f"http:{methode}:{adresse}").call_with_arg({"frage": "erfunden"})


@pytest.mark.parametrize("methode", ["GET", "POST"])
def test_http_ziel_mit_schluessel_fuer_gelistete(zweig, umgebung, dienst, methode):
    name, zaehler = zweig
    umgebung.setenv("VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE", dienst.adresse)
    r = _rufen(dienst.adresse + "/api/liste", methode)
    assert r["ok"] is True and r["result"] == {"ok": True}
    assert len(dienst.anfragen) == 1
    assert dienst.anfragen[0].koepfe.get("authorization") == KOPF
    assert zaehler["riegel"] == _riegel_erwartet(name)
    assert ORG_SCHLUESSEL not in json.dumps(r, ensure_ascii=False)


@pytest.mark.parametrize("ziele", [None, "", "http://beispiel.invalid:8163"])
def test_http_ziel_ohne_liste_wie_bisher(zweig, umgebung, dienst, zweiter_dienst, ziele):
    name, zaehler = zweig
    if ziele is not None:
        umgebung.setenv("VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE", ziele)
    zweiter_dienst.weiterleitung(302, dienst.adresse + "/api/liste")
    r = _rufen(zweiter_dienst.adresse + "/api/start")
    assert r["ok"] is True and r["result"] == {"ok": True}
    assert len(zweiter_dienst.anfragen) == 1 and len(dienst.anfragen) == 1   # Weiterleitung verfolgt
    for a in (*zweiter_dienst.anfragen, *dienst.anfragen):
        assert "authorization" not in a.koepfe
    assert zaehler["riegel"] == _riegel_erwartet(name)


def test_http_ziel_ohne_kopf_ruft_requests_wie_bisher(umgebung, dienst, monkeypatch):
    """Ohne Kopf bleibt der Aufruf im Zweig ohne Custom Spaces Zeichen fuer Zeichen wie heute."""
    monkeypatch.delenv(cs.DATEI_ENV, raising=False)
    cs.laden(neu=True)
    gesehen = []
    echt = ct.requests.request

    def spion(*a, **k):
        gesehen.append((a, sorted(k)))
        return echt(*a, **k)

    monkeypatch.setattr(ct.requests, "request", spion)
    assert _rufen(dienst.adresse + "/api/liste", "GET")["ok"] is True
    assert _rufen(dienst.adresse + "/api/liste", "POST")["ok"] is True
    assert gesehen == [(("GET", dienst.adresse + "/api/liste"), ["params", "timeout"]),
                       (("POST", dienst.adresse + "/api/liste"), ["json", "timeout"])]


@pytest.mark.parametrize("wohin", ["fremd", "gleich"])
def test_http_ziel_mit_kopf_folgt_keiner_weiterleitung(zweig, umgebung, dienst, zweiter_dienst, wohin):
    """Ein 302 vom gelisteten Ursprung wird nicht verfolgt, weder zu einem anderen Dienst (auch einem
    gelisteten) noch auf denselben Ursprung. Der Kopf geht genau einmal hinaus."""
    name, zaehler = zweig
    umgebung.setenv("VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE", f"{dienst.adresse},{zweiter_dienst.adresse}")
    ziel = zweiter_dienst.adresse + "/api/fremd" if wohin == "fremd" else "/api/zweite"
    dienst.weiterleitung(302, ziel)
    r = _rufen(dienst.adresse + "/api/liste")
    assert len(dienst.anfragen) == 1 and dienst.anfragen[0].pfad == "/api/liste"
    assert dienst.anfragen[0].koepfe.get("authorization") == KOPF
    assert zweiter_dienst.anfragen == []
    # Mit Kopf ist eine Weiterleitung ein Fehler, nie ein Erfolg und nie das Ziel der Umleitung.
    assert r["ok"] is False and "result" not in r
    assert r["error"] == "RuntimeError: HTTP 302"
    assert ORG_SCHLUESSEL not in json.dumps(r, ensure_ascii=False)
    assert zaehler["riegel"] == _riegel_erwartet(name)


@pytest.mark.parametrize("methode", ["GET", "POST"])
def test_http_ziel_mit_kopf_geht_nicht_ueber_den_proxy(zweig, umgebung, dienst, methode):
    from test_coding_auftrag import _ProxyFalle, _proxy_setzen  # derselbe Ordner

    name, zaehler = zweig
    umgebung.setenv("VIBEMIND_ZUGANG_SCHLUESSEL_ZIELE", dienst.adresse)
    falle = _ProxyFalle()
    _proxy_setzen(umgebung, falle)
    try:
        r = _rufen(dienst.adresse + "/api/liste", methode)
    finally:
        falle.schliessen()
    assert falle.verbindungen == 0
    assert r["ok"] is True and r["result"] == {"ok": True}
    assert len(dienst.anfragen) == 1 and dienst.anfragen[0].koepfe.get("authorization") == KOPF
    assert zaehler["riegel"] == _riegel_erwartet(name)


def test_http_ziel_ohne_kopf_bleibt_der_proxy_wie_bisher(zweig, umgebung, dienst):
    name, zaehler = zweig
    from test_coding_auftrag import _ProxyFalle, _proxy_setzen  # derselbe Ordner

    falle = _ProxyFalle()
    _proxy_setzen(umgebung, falle)
    try:
        r = _rufen(dienst.adresse + "/api/liste")
    finally:
        falle.schliessen()
    assert falle.verbindungen >= 1 and dienst.anfragen == []
    assert r["ok"] is False
    assert zaehler["riegel"] == _riegel_erwartet(name)
