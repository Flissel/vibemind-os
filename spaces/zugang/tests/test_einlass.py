"""Einlass: Einstellungen, Auskunft fragen und merken, nach Stufe entscheiden."""
from __future__ import annotations

import pytest

from spaces.zugang import einlass

STUFE = "VIBEMIND_ZUGANG_STUFE_MARKETING"
ADRESSE = "https://zugang.example.invalid"
ORG = "acme"


def lesen(**werte: str) -> einlass.Einstellungen:
    return einlass.einstellungen_lesen(werte, "marketing")


# --- Task 1: Einstellungen und Stufen ----------------------------------------------------------

def test_stufe_fehlt_oder_leer_ist_aus():
    assert lesen().stufe == "aus"
    assert lesen(**{STUFE: "  "}).stufe == "aus"


def test_stufe_gross_und_mit_rand():
    assert lesen(**{STUFE: " Melden "}).stufe == "melden"
    assert lesen(**{STUFE: "SCHARF"}).stufe == "scharf"
    assert lesen(**{STUFE: "Aus"}).stufe == "aus"


@pytest.mark.parametrize("wert", ["an", "true", "1", "scharff", "meldenn", "off"])
def test_unbekannte_stufe_ist_scharf(wert):
    assert lesen(**{STUFE: wert}).stufe == "scharf"


def test_stufe_gilt_je_dienst():
    env = {STUFE: "scharf"}
    assert einlass.einstellungen_lesen(env, "coding").stufe == "aus"
    assert einlass.einstellungen_lesen(env, "marketing").stufe == "scharf"
    assert einlass.einstellungen_lesen(env, "Marketing").dienst == "marketing"


@pytest.mark.parametrize("roh, erwartet", [
    ("https://zugang.example.invalid/", "https://zugang.example.invalid"),
    ("  https://zugang.example.invalid  ", "https://zugang.example.invalid"),
    ("https://zugang.example.invalid:8443/unter/", "https://zugang.example.invalid:8443/unter"),
    ("http://127.0.0.1:8173", "http://127.0.0.1:8173"),
    ("http://localhost:8173/", "http://localhost:8173"),
    ("http://[::1]:8173", "http://[::1]:8173"),
    ("http://zugang.example.invalid", ""),
    ("ftp://zugang.example.invalid", ""),
    ("https://nutzer:wort@zugang.example.invalid", ""),
    ("https://zugang.example.invalid/?a=1", ""),
    ("https://zugang.example.invalid/#x", ""),
    ("https://", ""),
    ("nix", ""),
    ("", ""),
])
def test_adresse(roh, erwartet):
    assert lesen(VIBEMIND_ZUGANG_URL=roh).adresse == erwartet


@pytest.mark.parametrize("roh, erwartet", [
    ("acme", "acme"), (" acme ", "acme"), ("a-1", "a-1"),
    ("Acme", ""), ("a", ""), ("acme org", ""), ("1acme", ""), ("", ""), ("a" * 64, ""),
])
def test_organisation(roh, erwartet):
    assert lesen(VIBEMIND_ZUGANG_ORGANISATION=roh).organisation == erwartet


def test_vollstaendig():
    assert not lesen().vollstaendig
    assert not lesen(VIBEMIND_ZUGANG_URL=ADRESSE).vollstaendig
    assert not lesen(VIBEMIND_ZUGANG_ORGANISATION=ORG).vollstaendig
    assert lesen(VIBEMIND_ZUGANG_URL=ADRESSE, VIBEMIND_ZUGANG_ORGANISATION=ORG).vollstaendig


# --- Task 2: die Auskunft fragen und merken -----------------------------------------------------

import base64  # noqa: E402
import http.server  # noqa: E402
import json  # noqa: E402
import threading  # noqa: E402


class Uhr:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def anmeldung(exp: object = 3600, zusatz: str = "a") -> str:
    rumpf = base64.urlsafe_b64encode(json.dumps({"exp": exp, "x": zusatz}).encode()).rstrip(b"=").decode()
    return f"kopf.{rumpf}.unterschrift"


def antwort(spaces=("ideas", "marketing"), blocked=None, slug=ORG, kind="member", sid="m-1"):
    return 200, json.dumps({"organization": {"id": "o-1", "slug": slug}, "subject": {"kind": kind, "id": sid},
                            "access": {"blocked": blocked, "spaces": list(spaces)}}).encode()


class Holen:
    """Nachgestellte Auskunft: `ergebnis` ist (status, koerper), eine Ausnahme oder eine Funktion des Werts."""

    def __init__(self, ergebnis=None) -> None:
        self.ergebnis = ergebnis if ergebnis is not None else antwort()
        self.rufe: list[tuple[str, str, str]] = []

    def __call__(self, adresse: str, organisation: str, wert: str):
        self.rufe.append((adresse, organisation, wert))
        e = self.ergebnis
        if isinstance(e, BaseException):
            raise e
        return e(wert) if callable(e) else e


def bauen(holen, uhr=None, stufe="scharf", **mehr) -> einlass.Einlass:
    return einlass.Einlass(einlass.Einstellungen("marketing", stufe, ADRESSE, ORG), holen=holen,
                           uhr=uhr or Uhr(), **mehr)


def test_erlaubt_und_bereich_fehlt():
    holen = Holen()
    e = bauen(holen)
    w = anmeldung()
    a = e.fragen(w, "marketing")
    assert (a.art, a.subjekt, a.alt) == ("erlaubt", "member:m-1", False)
    assert e.fragen(w, "sales").art == "bereich_fehlt"
    assert e.fragen(w, None).art == "erlaubt"
    assert holen.rufe == [(ADRESSE, ORG, w)]


def test_gesperrt():
    e = bauen(Holen(antwort(blocked={"reason": "blocked", "level": "member", "message": "x"})))
    assert e.fragen(anmeldung(), "marketing").art == "gesperrt"
    assert e.fragen(anmeldung(), None).art == "gesperrt"


def test_401_und_403():
    assert bauen(Holen((401, b"{}"))).fragen(anmeldung(), "marketing").art == "unbekannt"
    assert bauen(Holen((403, b"{}"))).fragen(anmeldung(), "marketing").art == "fremd"


@pytest.mark.parametrize("wert", [None, "", "mit leer", "zeile\nzwei", "ä", "x" * 8193, 7])
def test_ohne_wert_kein_netz(wert):
    holen = Holen()
    assert bauen(holen).fragen(wert, "marketing").art == "kein_wert"
    assert holen.rufe == []


def test_nicht_eingerichtet_kein_netz():
    holen = Holen()
    e = einlass.Einlass(einlass.Einstellungen("marketing", "scharf", "", ORG), holen=holen, uhr=Uhr())
    assert e.fragen(anmeldung(), "marketing").art == "nicht_eingerichtet"
    e = einlass.Einlass(einlass.Einstellungen("marketing", "scharf", ADRESSE, ""), holen=holen, uhr=Uhr())
    assert e.fragen(anmeldung(), "marketing").art == "nicht_eingerichtet"
    assert holen.rufe == []


def test_merkt_60_sekunden():
    holen, uhr = Holen(), Uhr()
    e, w = bauen(holen, uhr), anmeldung()
    e.fragen(w, "marketing")
    uhr.t = 59
    e.fragen(w, "marketing")
    assert len(holen.rufe) == 1
    uhr.t = 61
    e.fragen(w, "marketing")
    assert len(holen.rufe) == 2


def test_entzug_wirkt_nach_dem_merken():
    holen, uhr = Holen(), Uhr()
    e, w = bauen(holen, uhr), anmeldung()
    assert e.fragen(w, "marketing").art == "erlaubt"
    holen.ergebnis = antwort(spaces=("ideas",))
    uhr.t = 30
    assert e.fragen(w, "marketing").art == "erlaubt"
    uhr.t = 61
    assert e.fragen(w, "marketing").art == "bereich_fehlt"


def test_ausfall_mit_gemerkter_anmeldung():
    holen, uhr = Holen(), Uhr()
    e, w = bauen(holen, uhr), anmeldung(exp=3600)
    assert e.fragen(w, "marketing").art == "erlaubt"
    holen.ergebnis = OSError("weg")
    for t in (200, 3599):
        uhr.t = t
        a = e.fragen(w, "marketing")
        assert (a.art, a.alt) == ("erlaubt", True), t
        assert e.fragen(w, "sales").art == "bereich_fehlt"
    uhr.t = 3601
    assert e.fragen(w, "marketing").art == "nicht_erreichbar"


def test_ausfall_mit_gemerktem_schluessel():
    holen, uhr = Holen(antwort(kind="key", sid="k-1")), Uhr()
    e, w = bauen(holen, uhr), "vmk_" + "a" * 43
    assert e.fragen(w, "marketing").subjekt == "key:k-1"
    holen.ergebnis = OSError("weg")
    uhr.t = 12 * 3600 - 1
    a = e.fragen(w, "marketing")
    assert (a.art, a.alt) == ("erlaubt", True)
    uhr.t = 12 * 3600 + 1
    assert e.fragen(w, "marketing").art == "nicht_erreichbar"


def test_ausfall_ohne_gemerktes():
    assert bauen(Holen(OSError("weg"))).fragen(anmeldung(), "marketing").art == "nicht_erreichbar"
    assert bauen(Holen(RuntimeError("anders"))).fragen(anmeldung(), "marketing").art == "nicht_erreichbar"


@pytest.mark.parametrize("wert", ["ohne-punkte", "a.b.c", anmeldung(exp="morgen"), anmeldung(exp=True),
                                  "kopf." + base64.urlsafe_b64encode(b"[1]").decode() + ".u"])
def test_ausfall_anmeldung_ohne_lesbares_exp(wert):
    holen, uhr = Holen(), Uhr()
    e = bauen(holen, uhr)
    assert e.fragen(wert, "marketing").art == "erlaubt"
    holen.ergebnis = OSError("weg")
    uhr.t = 59
    assert e.fragen(wert, "marketing").art == "erlaubt"
    uhr.t = 61
    assert e.fragen(wert, "marketing").art == "nicht_erreichbar"


def test_anmeldung_gilt_im_ausfall_hoechstens_12_stunden():
    holen, uhr = Holen(), Uhr()
    e, w = bauen(holen, uhr), anmeldung(exp=10 ** 10)
    e.fragen(w, "marketing")
    holen.ergebnis = OSError("weg")
    uhr.t = 12 * 3600 + 1
    assert e.fragen(w, "marketing").art == "nicht_erreichbar"


def test_ablehnung_gilt_nie_weiter():
    holen, uhr = Holen((401, b"{}")), Uhr()
    e, w = bauen(holen, uhr), anmeldung()
    assert e.fragen(w, "marketing").art == "unbekannt"
    holen.ergebnis = OSError("weg")
    uhr.t = 30
    assert e.fragen(w, "marketing").art == "unbekannt"
    uhr.t = 61
    assert e.fragen(w, "marketing").art == "nicht_erreichbar"


def _form(**access) -> tuple[int, bytes]:
    return 200, json.dumps({"organization": {"slug": ORG}, "subject": {"kind": "member", "id": "m"},
                            "access": access}).encode()


@pytest.mark.parametrize("ergebnis", [
    (200, b"<html>Fehler</html>"),
    antwort(slug="andere"),
    _form(blocked=None),
    _form(blocked=None, spaces="ideas"),
    _form(blocked=None, spaces=["ideas", 7]),
    _form(blocked="ja", spaces=[]),
    (200, json.dumps({"organization": {"slug": ORG}, "subject": {"kind": "admin", "id": "m"},
                      "access": {"blocked": None, "spaces": []}}).encode()),
    (200, b"[]"), (200, b"\xff\xfe"), (500, b"{}"), (302, b""), (204, b""),
])
def test_unerwartete_form_zaehlt_als_nicht_erreichbar(ergebnis):
    holen = Holen(ergebnis)
    e, w = bauen(holen), anmeldung()
    assert e.fragen(w, "marketing").art == "nicht_erreichbar"
    assert e.fragen(w, None).art == "nicht_erreichbar"
    assert len(holen.rufe) == 2, "nichts davon wird gemerkt"


def test_gleichzeitig_eine_anfrage():
    los, frei = threading.Event(), threading.Event()

    def langsam(_wert):
        los.set()
        frei.wait(5)
        return antwort()

    holen = Holen(langsam)
    e, w = bauen(holen), anmeldung()
    arten: list[str] = []
    faeden = [threading.Thread(target=lambda: arten.append(e.fragen(w, "marketing").art)) for _ in range(8)]
    for f in faeden:
        f.start()
    assert los.wait(5)
    frei.set()
    for f in faeden:
        f.join(10)
    assert arten == ["erlaubt"] * 8
    assert len(holen.rufe) == 1


def test_gedaechtnis_begrenzt(monkeypatch):
    monkeypatch.setattr(einlass, "GEDAECHTNIS_MAX", 5)
    holen = Holen()
    e = bauen(holen)
    werte = [anmeldung(zusatz=str(i)) for i in range(6)]
    for w in werte:
        e.fragen(w, "marketing")
    assert len(holen.rufe) == 6
    e.fragen(werte[5], "marketing")
    assert len(holen.rufe) == 6, "der juengste ist noch gemerkt"
    e.fragen(werte[0], "marketing")
    assert len(holen.rufe) == 7, "der aelteste fiel weg"


def test_wert_wird_nicht_gehalten():
    e, w = bauen(Holen()), anmeldung()
    e.fragen(w, "marketing")
    assert w not in repr(vars(e))


class _Ortsdienst(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.server.gesehen.append((self.path, self.headers.get("Authorization")))
        art = self.server.art
        if art == 302 and not self.path.startswith("/zweite"):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_address[1]}/zweite")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        koerper = b'{"ok": true}'
        self.send_response(200 if self.path.startswith("/zweite") else art)
        self.send_header("Content-Length", str(len(koerper)))
        self.end_headers()
        self.wfile.write(koerper)

    def log_message(self, *_):
        return


@pytest.fixture()
def ortsdienst():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Ortsdienst)
    server.gesehen, server.art = [], 200
    faden = threading.Thread(target=server.serve_forever, daemon=True)
    faden.start()
    yield server
    server.shutdown()
    server.server_close()


def test_http_holen_gegen_ortsdienst(ortsdienst):
    adresse = f"http://127.0.0.1:{ortsdienst.server_address[1]}"
    assert einlass.http_holen(adresse, "acme", "w") == (200, b'{"ok": true}')
    assert ortsdienst.gesehen == [("/v1/zugang?organization=acme", "Bearer w")]
    ortsdienst.art = 401
    assert einlass.http_holen(adresse, "acme", "w")[0] == 401
    ortsdienst.art, ortsdienst.gesehen = 302, []
    assert einlass.http_holen(adresse, "acme", "w")[0] == 302
    assert [weg for weg, _ in ortsdienst.gesehen] == ["/v1/zugang?organization=acme"], "keiner Weiterleitung gefolgt"


def test_http_holen_netzfehler_ist_oserror():
    with pytest.raises(OSError):
        einlass.http_holen("http://127.0.0.1:9", "acme", "w")


@pytest.mark.parametrize("kopf, erwartet", [
    ("Bearer w", "w"), ("bearer  w ", "w"), ("BEARER w.x-y_z", "w.x-y_z"),
    ("Basic w", None), ("", None), (None, None), ("Bearer", None), ("Bearer a b", None), ("w", None),
])
def test_bearer_aus(kopf, erwartet):
    assert einlass.bearer_aus(kopf) == erwartet
