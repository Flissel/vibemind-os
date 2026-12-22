"""Weiterleitung pc_browser (deploy/headless/werkzeuge/pc_browser_relay.py) mit Attrappen, ohne Netz."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy" / "headless" / "werkzeuge"))

import pc_browser_relay as relay  # noqa: E402
from pc_browser_relay import pc_browser  # noqa: E402
from pc_suche_relay import KeineAntwort  # noqa: E402

U = "http://pc.test:8159"
GEHEIM = "k-geheim"


_STANDARD: Any = object()


class Post:
    def __init__(self, status: int = 200, daten: Any = _STANDARD, fehler: Exception | None = None) -> None:
        self.status = status
        self.daten = {"ok": True, "ergebnisse": [], "abgeschnitten": False} if daten is _STANDARD else daten
        self.fehler = fehler
        self.aufrufe: list[tuple] = []

    def __call__(self, url, kopf, koerper, connect_timeout, read_timeout):
        self.aufrufe.append((url, kopf, koerper, connect_timeout, read_timeout))
        if self.fehler is not None:
            raise self.fehler
        return self.status, self.daten


def _rufen(post: Post, befehle: Any = None, zweck: Any = "Titel lesen") -> dict:
    return pc_browser(["get title"] if befehle is None else befehle, zweck, url=U, schluessel=GEHEIM, post=post)


def test_wortlaut():
    assert relay.PC_AUS_MELDUNG == "PC ist aus – im Chrome am PC kann ich gerade nichts öffnen."
    assert relay.PC_ANTWORTET_NICHT == "PC antwortet nicht – der Browser-Dienst hängt oder die Seite lädt zu lange."
    assert relay.NICHT_EINGERICHTET == "Die Browser-Brücke ist nicht eingerichtet."
    assert relay.ABGELEHNT == "Die Browser-Brücke lehnt ab."


def test_konstanten():
    assert (relay.CONNECT_TIMEOUT_S, relay.READ_TIMEOUT_S, relay.PORT) == (3.0, 170.0, 8159)


def test_url_aus_suche():
    assert relay.url_aus_suche("http://pc.test:8149") == "http://pc.test:8159"
    assert relay.url_aus_suche("http://pc.test:8149/") == "http://pc.test:8159"
    assert relay.url_aus_suche(" http://pc.test:8149\r\n") == "http://pc.test:8159"


@pytest.mark.parametrize("schluessel", [None, "", " ", "  \r\n"])
def test_ohne_schluessel_kein_aufruf(schluessel):
    p = Post()
    assert pc_browser(["snapshot"], "z", url=U, schluessel=schluessel, post=p) == \
        {"ok": False, "meldung": relay.NICHT_EINGERICHTET}
    assert p.aufrufe == []


def test_sendet_kopfzeile_koerper_und_zeitlimits():
    p = Post(daten={"ok": True, "abgeschnitten": False,
                    "ergebnisse": [{"befehl": "get title", "text": "Titel: Beispiel", "abgeschnitten": False}]})
    r = pc_browser(["get title"], " Titel ", url=U + "/", schluessel="k", post=p)
    assert p.aufrufe == [(U + "/befehle", {"X-PC-Browser-Key": "k"}, {"befehle": ["get title"], "zweck": "Titel"},
                          3.0, 170.0)]
    assert r == {"ok": True, "ergebnisse": p.daten["ergebnisse"], "abgeschnitten": False}


def test_schluessel_gestrippt():
    p = Post()
    pc_browser(["snapshot"], "z", url=U, schluessel="k\r\n", post=p)
    assert p.aufrufe[0][1] == {"X-PC-Browser-Key": "k"}


def test_abgeschnitten_durchgereicht():
    p = Post(daten={"ok": True, "ergebnisse": [{"befehl": "snapshot", "text": "x", "abgeschnitten": True}],
                    "abgeschnitten": True})
    assert _rufen(p)["abgeschnitten"] is True


@pytest.mark.parametrize("fehler", [ConnectionRefusedError(), ConnectionResetError(), OSError("no route"),
                                    TimeoutError()])
def test_pc_aus(fehler):
    assert _rufen(Post(fehler=fehler)) == {"ok": False, "pc_aus": True, "meldung": relay.PC_AUS_MELDUNG}


def test_keine_antwort():
    assert _rufen(Post(fehler=KeineAntwort())) == {"ok": False, "pc_aus": False, "meldung": relay.PC_ANTWORTET_NICHT}


def test_403():
    assert _rufen(Post(status=403, daten=None)) == {"ok": False, "meldung": relay.ABGELEHNT}


@pytest.mark.parametrize("status", [200, 503])
def test_meldung_des_pc_wird_durchgereicht(status):
    p = Post(status=status, daten={"ok": False, "art": "abgelehnt", "meldung": "Am PC abgelehnt."})
    assert _rufen(p) == {"ok": False, "meldung": "Am PC abgelehnt."}


def test_beschaeftigt_bei_503_durchgereicht():
    p = Post(status=503, daten={"ok": False, "art": "beschaeftigt",
                                "meldung": "Der Browser ist beschäftigt – gleich noch einmal versuchen."})
    assert _rufen(p) == {"ok": False, "meldung": "Der Browser ist beschäftigt – gleich noch einmal versuchen."}


def test_adresse_nicht_erlaubt_kommt_beim_agenten_an():
    p = Post(daten={"ok": False, "art": "nicht_erlaubt", "meldung": "Diese Adresse ist über die Brücke nicht erlaubt."})
    r = pc_browser(["goto http://localhost:3000"], "z", url=U, schluessel=GEHEIM, post=p)
    assert r == {"ok": False, "meldung": "Diese Adresse ist über die Brücke nicht erlaubt."}


def test_teilergebnisse_bleiben():
    teil = [{"befehl": "goto https://example.org/", "text": "ok", "abgeschnitten": False}]
    p = Post(daten={"ok": False, "art": "fehler", "meldung": "Der Browser meldet einen Fehler bei: snapshot.",
                    "ergebnisse": teil})
    assert _rufen(p) == {"ok": False, "meldung": "Der Browser meldet einen Fehler bei: snapshot.", "ergebnisse": teil}


def test_leere_teilergebnisse_bleiben_ebenfalls():
    p = Post(daten={"ok": False, "art": "chrome_nicht_verbunden", "meldung": "Chrome …", "ergebnisse": []})
    assert _rufen(p) == {"ok": False, "meldung": "Chrome …", "ergebnisse": []}


@pytest.mark.parametrize("status, daten", [(500, None), (400, {"ok": False, "meldung": "Anfrage nicht lesbar"}),
                                           (405, None), (200, None), (200, ["kein", "objekt"])])
def test_anderer_status(status, daten):
    assert _rufen(Post(status=status, daten=daten)) == \
        {"ok": False, "meldung": f"Die Browser-Brücke antwortet {status}."}


def test_andere_ausnahme_nur_typ():
    r = _rufen(Post(fehler=ValueError(f"{GEHEIM} kaputt")))
    assert r == {"ok": False, "meldung": "Browser-Brücke fehlgeschlagen: ValueError"}


@pytest.mark.parametrize("post", [
    Post(),
    Post(fehler=ConnectionRefusedError(GEHEIM)),
    Post(fehler=KeineAntwort(GEHEIM)),
    Post(fehler=ValueError(GEHEIM)),
    Post(status=403, daten={"x": GEHEIM}),
    Post(status=500, daten={"x": GEHEIM}),
    Post(status=503, daten={"ok": False, "art": "beschaeftigt", "meldung": "b"}),
    Post(daten={"ok": False, "art": "abgelehnt", "meldung": "Am PC abgelehnt.", "ergebnisse": []}),
])
def test_schluessel_nie_im_ergebnis(post):
    r = _rufen(post)
    assert post.aufrufe[0][1] == {"X-PC-Browser-Key": GEHEIM}
    assert GEHEIM not in json.dumps(r, ensure_ascii=False)


@pytest.mark.parametrize("befehle, zweck", [([], "z"), (["a"] * 11, "z"), ("snapshot", "z"), ([1], "z"), (["a"], ""),
                                            (["a"], "x" * 201), (["a"], "   "), (["a"], None), (None, "z")])
def test_form_wird_vor_dem_senden_geprueft(befehle, zweck):
    p = Post()
    r = pc_browser(befehle, zweck, url=U, schluessel="k", post=p)
    assert r["ok"] is False and r["meldung"]
    assert p.aufrufe == []


def test_grenzen_der_form_sind_erlaubt():
    p = Post()
    assert _rufen(p, ["snapshot"] * 10, "x" * 200)["ok"] is True
    assert len(p.aufrufe) == 1
