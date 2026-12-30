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
    e, w = bauen(holen, ausfall_s=0), anmeldung()   # ohne Pause: die zweite Frage geht wieder hinaus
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


def test_http_holen_mit_anderem_weg(ortsdienst):
    """Ein anderer fester Weg desselben Dienstes; ohne Angabe bleibt es die Auskunft."""
    adresse = f"http://127.0.0.1:{ortsdienst.server_address[1]}"
    assert einlass.http_holen(adresse, "acme", "w", "/v1/firmendaten") == (200, b'{"ok": true}')
    assert einlass.http_holen(adresse, "acme", "w", weg="/v1/firmendaten")[0] == 200
    assert einlass.http_holen(adresse, "acme", "w")[0] == 200
    assert ortsdienst.gesehen == [("/v1/firmendaten?organization=acme", "Bearer w")] * 2 + [
        ("/v1/zugang?organization=acme", "Bearer w")]
    ortsdienst.art, ortsdienst.gesehen = 302, []
    assert einlass.http_holen(adresse, "acme", "w", "/v1/firmendaten")[0] == 302
    assert [weg for weg, _ in ortsdienst.gesehen] == ["/v1/firmendaten?organization=acme"], "keiner Weiterleitung gefolgt"


def test_http_holen_netzfehler_ist_oserror():
    with pytest.raises(OSError):
        einlass.http_holen("http://127.0.0.1:9", "acme", "w")


@pytest.mark.parametrize("kopf, erwartet", [
    ("Bearer w", "w"), ("bearer  w ", "w"), ("BEARER w.x-y_z", "w.x-y_z"),
    ("Basic w", None), ("", None), (None, None), ("Bearer", None), ("Bearer a b", None), ("w", None),
])
def test_bearer_aus(kopf, erwartet):
    assert einlass.bearer_aus(kopf) == erwartet


# --- Task 3: nach Stufe entscheiden, gebuendelt melden ------------------------------------------

def test_aus_fragt_nie():
    holen = Holen()
    e = bauen(holen, stufe="aus")
    ja = e.entscheiden(anmeldung(), "marketing", alt_erlaubt=True)
    assert (ja.durch, ja.status, ja.ueber, ja.auskunft) == (True, 200, "alt", None)
    nein = e.entscheiden(anmeldung(), "marketing", alt_erlaubt=False)
    assert (nein.durch, nein.status, nein.ueber, nein.auskunft) == (False, 401, "", None)
    assert holen.rufe == []


def test_melden_oeffnet_nie_mehr():
    e = bauen(Holen((401, b"{}")), stufe="melden", melder=lambda _z: None)
    nein = e.entscheiden("alt-schluessel", "marketing", alt_erlaubt=False)
    assert (nein.durch, nein.status, nein.ueber) == (False, 401, "")
    ja = e.entscheiden("alt-schluessel", "marketing", alt_erlaubt=True)
    assert (ja.durch, ja.status, ja.ueber, ja.auskunft.art) == (True, 200, "alt", "unbekannt")


def test_melden_nimmt_die_anmeldung():
    e = bauen(Holen(), stufe="melden")
    ja = e.entscheiden(anmeldung(), "marketing", alt_erlaubt=False)
    assert (ja.durch, ja.status, ja.ueber, ja.auskunft.art) == (True, 200, "zugang", "erlaubt")
    assert e.entscheiden(anmeldung(), "marketing", alt_erlaubt=True).ueber == "zugang"


@pytest.mark.parametrize("ergebnis, wert, status, art", [
    (antwort(), None, 401, "kein_wert"),
    ((401, b"{}"), "w", 401, "unbekannt"),
    ((403, b"{}"), "w", 403, "fremd"),
    (antwort(blocked={"reason": "blocked"}), "w", 403, "gesperrt"),
    (antwort(spaces=("ideas",)), "w", 403, "bereich_fehlt"),
    (OSError("weg"), "w", 503, "nicht_erreichbar"),
])
def test_scharf_status(ergebnis, wert, status, art):
    for alt in (False, True):
        e = bauen(Holen(ergebnis), melder=lambda _z: None)
        nein = e.entscheiden(wert, "marketing", alt_erlaubt=alt)
        assert (nein.durch, nein.status, nein.ueber, nein.auskunft.art) == (False, status, "", art)


def test_scharf_laesst_die_anmeldung_durch():
    ja = bauen(Holen()).entscheiden(anmeldung(), "marketing", alt_erlaubt=False)
    assert (ja.durch, ja.status, ja.ueber) == (True, 200, "zugang")


def test_scharf_ohne_einstellungen_ist_zu():
    holen = Holen()
    e = einlass.Einlass(einlass.Einstellungen("marketing", "scharf", "", ""), holen=holen, melder=lambda _z: None)
    for wert in (anmeldung(), "alt-schluessel", None):
        nein = e.entscheiden(wert, "marketing", alt_erlaubt=True)
        assert (nein.durch, nein.status, nein.auskunft.art) == (False, 503, "nicht_eingerichtet")
    assert holen.rufe == []


def test_melden_ohne_einstellungen_laeuft_wie_bisher():
    zeilen: list[str] = []
    e = einlass.Einlass(einlass.Einstellungen("marketing", "melden", "", ""), holen=Holen(), melder=zeilen.append)
    assert e.entscheiden("x", "marketing", alt_erlaubt=True).durch is True
    assert e.entscheiden("x", "marketing", alt_erlaubt=False).durch is False
    assert zeilen == ["zugang-einlass dienst=marketing stufe=melden art=nicht_eingerichtet ueber=alt anzahl=1",
                      "zugang-einlass dienst=marketing stufe=melden art=nicht_eingerichtet ueber=- anzahl=1"]


def test_melder_buendelt():
    zeilen: list[str] = []
    uhr = Uhr()
    e = bauen(Holen((401, b"{}")), uhr, stufe="melden", melder=zeilen.append, merken_s=0)
    for i in range(50):
        uhr.t = i
        e.entscheiden("alt-schluessel", "marketing", alt_erlaubt=True)
    assert zeilen == ["zugang-einlass dienst=marketing stufe=melden art=unbekannt ueber=alt anzahl=1"]
    uhr.t = 60
    e.entscheiden("alt-schluessel", "marketing", alt_erlaubt=True)
    assert zeilen[1:] == ["zugang-einlass dienst=marketing stufe=melden art=unbekannt ueber=alt anzahl=50"]
    # eine andere Art (hier: abgelehnt statt durchgelassen) zaehlt fuer sich
    e.entscheiden("alt-schluessel", "marketing", alt_erlaubt=False)
    assert zeilen[2:] == ["zugang-einlass dienst=marketing stufe=melden art=unbekannt ueber=- anzahl=1"]


def test_melder_schweigt_wenn_die_auskunft_erlaubt():
    zeilen: list[str] = []
    e = bauen(Holen(), stufe="melden", melder=zeilen.append)
    e.entscheiden(anmeldung(), "marketing", alt_erlaubt=True)
    assert zeilen == []


def test_melder_ohne_werte():
    zeilen: list[str] = []
    wert = "geheim-abc"
    for stufe in ("melden", "scharf"):
        for ergebnis in ((401, b"{}"), OSError("weg " + wert), antwort(spaces=())):
            e = bauen(Holen(ergebnis), stufe=stufe, melder=zeilen.append)
            e.entscheiden(wert, "marketing", alt_erlaubt=True)
    text = "\n".join(zeilen)
    assert len(zeilen) == 6
    assert wert not in text and ADRESSE not in text and "zugang.example" not in text and ORG not in text


def test_melder_fehler_stoert_die_entscheidung_nicht():
    def kaputt(_zeile):
        raise RuntimeError("log voll")

    e = bauen(Holen((401, b"{}")), melder=kaputt)
    assert e.entscheiden("w", "marketing", alt_erlaubt=True).status == 401


def test_ohne_melder_geht_die_zeile_ins_log(caplog):
    e = bauen(Holen((401, b"{}")))
    with caplog.at_level("WARNING", logger="zugang.einlass"):
        e.entscheiden("w", "marketing", alt_erlaubt=False)
    assert [r.getMessage() for r in caplog.records] == [
        "zugang-einlass dienst=marketing stufe=scharf art=unbekannt ueber=- anzahl=1"]


# --- Abschluss: feste Zeitgrenze, Ausfallpause, Deckel, getrenntes Gedaechtnis, alter Schluessel ----

import socket  # noqa: E402
import time  # noqa: E402

RAND_S = 0.7   # Spielraum fuer Thread-Start und Takt des Rechners


def _bis_alle_arbeiter_fertig(e: einlass.Einlass) -> None:
    bis = time.monotonic() + 5
    while e._arbeiter_zahl:
        assert time.monotonic() < bis, "ein Arbeiter endet nicht"
        time.sleep(0.01)


class _Langsamdienst:
    """Ein Dienst auf 127.0.0.1, freier Port: `stumm` nimmt an und schweigt, `tropfen` schickt die Koepfe und
    dann ein Byte nach dem anderen. Nach 4 Sekunden oder beim Schliessen ist Schluss."""

    def __init__(self, art: str) -> None:
        self.art, self.ende, self.verbindungen = art, threading.Event(), []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.sock.settimeout(0.05)
        self.adresse = f"http://127.0.0.1:{self.sock.getsockname()[1]}"
        threading.Thread(target=self._annehmen, daemon=True).start()

    def _annehmen(self) -> None:
        while not self.ende.is_set():
            try:
                verbindung, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.verbindungen.append(verbindung)
            threading.Thread(target=self._bedienen, args=(verbindung,), daemon=True).start()

    def _bedienen(self, verbindung: socket.socket) -> None:
        try:
            bis = time.monotonic() + 4
            if self.art == "tropfen":
                verbindung.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                                   b"Content-Length: 100000\r\n\r\n")
                while not self.ende.is_set() and time.monotonic() < bis:
                    verbindung.sendall(b" ")
                    self.ende.wait(0.02)
            else:
                self.ende.wait(4)
        except OSError:
            pass
        finally:
            verbindung.close()

    def schliessen(self) -> None:
        self.ende.set()
        self.sock.close()
        for verbindung in self.verbindungen:
            try:
                verbindung.close()
            except OSError:
                pass


@pytest.fixture()
def langsamdienst():
    dienste: list[_Langsamdienst] = []

    def bauen_(art: str) -> _Langsamdienst:
        dienste.append(_Langsamdienst(art))
        return dienste[-1]

    yield bauen_
    for d in dienste:
        d.schliessen()


# F1: die Zeitgrenze ist eine Grenze

@pytest.mark.parametrize("art", ["stumm", "tropfen"])
def test_fragen_endet_nach_der_zeitgrenze(langsamdienst, art):
    dienst = langsamdienst(art)
    e = einlass.Einlass(einlass.Einstellungen("marketing", "scharf", dienst.adresse, ORG), uhr=Uhr(),
                        zeitgrenze_s=0.3, melder=lambda _z: None)
    start = time.monotonic()
    a = e.fragen(anmeldung(), "marketing")
    dauer = time.monotonic() - start
    assert a.art == "nicht_erreichbar"
    assert dauer < 0.3 + RAND_S, dauer
    start = time.monotonic()
    nein = e.entscheiden(anmeldung(zusatz="b"), "marketing", alt_erlaubt=True)
    assert (nein.durch, nein.status) == (False, 503)
    assert time.monotonic() - start < 0.3 + RAND_S


def test_http_holen_hat_eine_gesamtfrist(langsamdienst, monkeypatch):
    monkeypatch.setattr(einlass, "ZEITGRENZE_S", 0.3)
    dienst = langsamdienst("tropfen")
    start = time.monotonic()
    with pytest.raises(OSError):
        einlass.http_holen(dienst.adresse, ORG, "w")
    assert time.monotonic() - start < 0.3 + RAND_S


def test_spaetes_ergebnis_eines_verlassenen_arbeiters_verfaellt():
    frei = threading.Event()
    zahl: list[int] = []

    def erst_langsam(_wert):
        zahl.append(1)
        if len(zahl) == 1:
            frei.wait(5)
        return antwort()

    holen = Holen(erst_langsam)
    e, w = bauen(holen, zeitgrenze_s=0.1, ausfall_s=0), anmeldung()
    start = time.monotonic()
    assert e.fragen(w, "marketing").art == "nicht_erreichbar"
    assert time.monotonic() - start < 0.1 + RAND_S
    frei.set()
    _bis_alle_arbeiter_fertig(e)
    assert e.fragen(w, "marketing").art == "erlaubt"
    assert len(holen.rufe) == 2, "das spaete Ergebnis wurde nicht gemerkt"


def test_wartende_warten_hoechstens_zeitgrenze_plus_eins():
    frei = threading.Event()

    def langsam(_wert):
        frei.wait(5)
        return antwort()

    e, w = bauen(Holen(langsam), zeitgrenze_s=0.2), anmeldung()
    arten: list[str] = []
    start = time.monotonic()
    faeden = [threading.Thread(target=lambda: arten.append(e.fragen(w, "marketing").art)) for _ in range(4)]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join(5)
    dauer = time.monotonic() - start
    frei.set()
    assert arten == ["nicht_erreichbar"] * 4
    assert dauer < 0.2 + 1 + RAND_S, dauer


# F2a: Pause nach einer gescheiterten Frage

@pytest.mark.parametrize("ausfall", [OSError("weg"), (500, b"{}"), (503, b"")])
def test_pause_nach_gescheiterter_frage(ausfall):
    holen, uhr = Holen(), Uhr()
    e = bauen(holen, uhr)
    gemerkt, frisch, neu = anmeldung(zusatz="g"), anmeldung(zusatz="f"), anmeldung(zusatz="n")
    e.fragen(gemerkt, "marketing")
    uhr.t = 99
    e.fragen(frisch, "marketing")
    holen.ergebnis = ausfall
    uhr.t = 100
    assert e.fragen(neu, "marketing").art == "nicht_erreichbar"
    assert len(holen.rufe) == 3
    uhr.t = 104.9
    assert e.fragen(anmeldung(zusatz="x"), "marketing").art == "nicht_erreichbar"
    a = e.fragen(frisch, "marketing")
    assert (a.art, a.alt) == ("erlaubt", False), "frisch Gemerktes antwortet wie bisher"
    assert e.fragen(neu, "marketing").art == "nicht_erreichbar"
    assert len(holen.rufe) == 3, "in der Pause geht fuer Werte ohne alte Antwort keine Frage hinaus"
    a = e.fragen(gemerkt, "marketing")
    assert (a.art, a.alt) == ("erlaubt", True), "eigene Frage gescheitert: die alte Antwort gilt"
    assert len(holen.rufe) == 4, "ein Wert mit alter Antwort fragt in der Pause selbst"
    uhr.t = 109.8      # die Frage von `gemerkt` um 104.9 hat die Pause verlaengert
    assert e.fragen(neu, "marketing").art == "nicht_erreichbar"
    assert len(holen.rufe) == 4
    uhr.t = 110
    assert e.fragen(neu, "marketing").art == "nicht_erreichbar"
    assert len(holen.rufe) == 5, "nach der Pause wird wieder gefragt"


def test_pause_auch_nach_zeitueberschreitung():
    frei = threading.Event()

    def langsam(_wert):
        frei.wait(5)
        return antwort()

    holen, uhr = Holen(langsam), Uhr()
    e = bauen(holen, uhr, zeitgrenze_s=0.05)
    try:
        assert e.fragen(anmeldung(zusatz="a"), "marketing").art == "nicht_erreichbar"
        assert e.fragen(anmeldung(zusatz="b"), "marketing").art == "nicht_erreichbar"
        assert len(holen.rufe) == 1
    finally:
        frei.set()


def _sperrt(gemeint: str):
    """Die Auskunft sperrt `gemeint` und ist fuer jeden anderen Wert nicht erreichbar."""
    def holen_(wert):
        if wert == gemeint:
            return antwort(blocked={"reason": "blocked", "level": "member", "message": ""})
        raise OSError("weg")
    return holen_


def test_entzug_wird_nicht_von_einer_fremden_pause_gehalten():
    holen, uhr = Holen(), Uhr()
    e, a_wert = bauen(holen, uhr, melder=lambda _z: None), anmeldung(zusatz="a")
    assert e.fragen(a_wert, "marketing").art == "erlaubt"
    uhr.t = 61
    holen.ergebnis = _sperrt(a_wert)
    assert e.fragen(anmeldung(zusatz="fremd"), "marketing").art == "nicht_erreichbar"   # startet die Pause
    nein = e.entscheiden(a_wert, "marketing", alt_erlaubt=True)
    assert (nein.durch, nein.status, nein.auskunft.art) == (False, 403, "gesperrt")
    assert [w for _a, _o, w in holen.rufe].count(a_wert) == 2, "A wurde wirklich gefragt"


def test_entzug_wird_nicht_von_vollen_plaetzen_gehalten():
    frei, drin = threading.Event(), []
    werte = [anmeldung(zusatz=f"w{i}") for i in range(einlass.GLEICHZEITIG_MAX)]
    holen, uhr = Holen(_blockierend(frei, drin, set(werte))), Uhr()
    e, a_wert = bauen(holen, uhr, zeitgrenze_s=5, melder=lambda _z: None), anmeldung(zusatz="a")
    assert e.fragen(a_wert, "marketing").art == "erlaubt"
    uhr.t = 61
    faeden = [threading.Thread(target=e.fragen, args=(w, "marketing")) for w in werte]
    try:
        for f in faeden:
            f.start()
        bis = time.monotonic() + 5
        while len(drin) < len(werte):
            assert time.monotonic() < bis
            time.sleep(0.01)
        nein = e.entscheiden(a_wert, "marketing", alt_erlaubt=True)
        assert (nein.durch, nein.status, nein.auskunft.art) == (False, 503, "nicht_erreichbar")
        assert nein.auskunft.alt is False
    finally:
        frei.set()
        for f in faeden:
            f.join(10)


@pytest.mark.parametrize("unerwartet", [(400, b"{}"), (200, b"<html>"), (302, b""), antwort(slug="andere")])
def test_unerwartete_antwort_startet_keine_pause(unerwartet):
    holen, uhr = Holen(unerwartet), Uhr()
    e = bauen(holen, uhr)
    assert e.fragen(anmeldung(zusatz="u"), "marketing").art == "nicht_erreichbar"
    holen.ergebnis = antwort()
    assert e.fragen(anmeldung(zusatz="v"), "marketing").art == "erlaubt"
    assert len(holen.rufe) == 2, "der naechste Wert wird normal gefragt"


def test_eigene_gnade_nach_eigener_gescheiterter_frage():
    holen, uhr = Holen(), Uhr()
    e, a_wert, b_wert = bauen(holen, uhr), anmeldung(zusatz="a"), anmeldung(zusatz="b")
    e.fragen(a_wert, "marketing")
    e.fragen(b_wert, "marketing")
    holen.ergebnis = OSError("weg")
    uhr.t = 61
    a = e.fragen(a_wert, "marketing")
    assert (a.art, a.alt) == ("erlaubt", True)
    assert len(holen.rufe) == 3
    uhr.t = 64
    a = e.fragen(a_wert, "marketing")
    assert (a.art, a.alt) == ("erlaubt", True)
    assert len(holen.rufe) == 3, "in der eigenen Gnade keine zweite Frage"
    b = e.fragen(b_wert, "marketing")              # B fragt selbst, scheitert und verlaengert die Pause bis 69
    assert (b.art, b.alt, len(holen.rufe)) == ("erlaubt", True, 4)
    uhr.t = 66
    a = e.fragen(a_wert, "marketing")
    assert (a.art, a.alt) == ("erlaubt", True)
    assert len(holen.rufe) == 5, "nach ausfall_s fragt A wieder, auch wenn die Pause eines anderen noch laeuft"


def test_in_der_pause_ohne_alte_antwort_sofort_zu_mit_alter_antwort_selbst_fragen():
    holen, uhr = Holen(), Uhr()
    e, a_wert = bauen(holen, uhr), anmeldung(zusatz="a")
    e.fragen(a_wert, "marketing")
    uhr.t = 61
    holen.ergebnis = OSError("weg")
    assert e.fragen(anmeldung(zusatz="z"), "marketing").art == "nicht_erreichbar"   # Pause ab 61
    holen.ergebnis = antwort(spaces=("ideas",))
    uhr.t = 62
    assert e.fragen(anmeldung(zusatz="n"), "marketing").art == "nicht_erreichbar"
    assert len(holen.rufe) == 2, "ohne alte Antwort keine Frage in der Pause"
    assert e.fragen(a_wert, "marketing").art == "bereich_fehlt", "mit alter Antwort fragt der Wert selbst"
    assert len(holen.rufe) == 3


def test_pause_merkt_keine_ablehnung_weiter():
    holen, uhr = Holen((401, b"{}")), Uhr()
    e, w = bauen(holen, uhr), anmeldung()
    assert e.fragen(w, "marketing").art == "unbekannt"
    holen.ergebnis = OSError("weg")
    uhr.t = 61
    assert e.fragen(anmeldung(zusatz="z"), "marketing").art == "nicht_erreichbar"
    assert e.fragen(w, "marketing").art == "nicht_erreichbar", "eine Ablehnung gilt nie im Ausfall weiter"


# F2b: hoechstens GLEICHZEITIG_MAX Fragen zugleich

def _blockierend(frei: threading.Event, drin: "list[str]", blockiert: "set[str]"):
    def holen_(wert):
        if wert in blockiert:
            drin.append(wert)
            frei.wait(5)
        return antwort()
    return holen_


def test_deckel_fuer_gleichzeitige_fragen():
    frei, drin = threading.Event(), []
    werte = [anmeldung(zusatz=f"w{i}") for i in range(einlass.GLEICHZEITIG_MAX)]
    holen, uhr = Holen(_blockierend(frei, drin, set(werte))), Uhr()
    e = bauen(holen, uhr, zeitgrenze_s=5)
    alt = anmeldung(zusatz="alt")
    e.fragen(alt, "marketing")
    uhr.t = 61                                 # die Antwort zu `alt` ist nicht mehr frisch, gilt aber im Ausfall
    faeden = [threading.Thread(target=e.fragen, args=(w, "marketing")) for w in werte]
    try:
        for f in faeden:
            f.start()
        bis = time.monotonic() + 5
        while len(drin) < len(werte):
            assert time.monotonic() < bis
            time.sleep(0.01)
        start = time.monotonic()
        assert e.fragen(anmeldung(zusatz="neun"), "marketing").art == "nicht_erreichbar"
        assert e.fragen(alt, "marketing").art == "nicht_erreichbar", "ohne freien Platz nie eine alte Antwort"
        assert time.monotonic() - start < RAND_S, "ohne freien Platz sofort"
        assert len(holen.rufe) == 1 + len(werte), "ohne freien Platz keine Frage"
    finally:
        frei.set()
        for f in faeden:
            f.join(10)
    _bis_alle_arbeiter_fertig(e)
    assert e.fragen(anmeldung(zusatz="zehn"), "marketing").art == "erlaubt", "kein freier Platz startet keine Pause"
    assert len(holen.rufe) == 2 + len(werte)


def test_platz_frei_erst_wenn_der_arbeiter_endet():
    frei, drin = threading.Event(), []
    werte = [anmeldung(zusatz=f"w{i}") for i in range(einlass.GLEICHZEITIG_MAX)]
    holen = Holen(_blockierend(frei, drin, set(werte)))
    e = bauen(holen, zeitgrenze_s=0.05, ausfall_s=0)
    try:
        for w in werte:
            assert e.fragen(w, "marketing").art == "nicht_erreichbar"
        assert e.fragen(anmeldung(zusatz="neun"), "marketing").art == "nicht_erreichbar"
        assert len(holen.rufe) == len(werte), "die Fragenden warten nicht mehr, die Arbeiter laufen noch"
    finally:
        frei.set()
    _bis_alle_arbeiter_fertig(e)
    assert e.fragen(anmeldung(zusatz="zehn"), "marketing").art == "erlaubt"
    assert len(holen.rufe) == len(werte) + 1


# F2c: der alte Schluessel des Dienstes geht nie an die Auskunft

def test_alter_schluessel_auf_aus():
    holen = Holen()
    ja = bauen(holen, stufe="aus").entscheiden(None, "marketing", alt_erlaubt=True, wert_ist_alt=True)
    assert (ja.durch, ja.status, ja.ueber, ja.auskunft) == (True, 200, "alt", None)
    assert holen.rufe == []


def test_alter_schluessel_auf_melden():
    holen, zeilen = Holen(), []
    e = bauen(holen, stufe="melden", melder=zeilen.append)
    ja = e.entscheiden("der-alte-schluessel", "marketing", alt_erlaubt=True, wert_ist_alt=True)
    assert (ja.durch, ja.status, ja.ueber, ja.auskunft.art) == (True, 200, "alt", "alter_schluessel")
    assert holen.rufe == []
    assert zeilen == ["zugang-einlass dienst=marketing stufe=melden art=alter_schluessel ueber=alt anzahl=1"]
    assert "der-alte-schluessel" not in repr(vars(e))


def test_alter_schluessel_auf_scharf():
    holen, zeilen = Holen(), []
    e = bauen(holen, melder=zeilen.append)
    nein = e.entscheiden(None, "marketing", alt_erlaubt=True, wert_ist_alt=True)
    assert (nein.durch, nein.status, nein.ueber, nein.auskunft.art) == (False, 401, "", "alter_schluessel")
    assert holen.rufe == []
    assert zeilen == ["zugang-einlass dienst=marketing stufe=scharf art=alter_schluessel ueber=- anzahl=1"]


def test_alter_schluessel_ohne_einstellungen_bleibt_nicht_eingerichtet():
    e = einlass.Einlass(einlass.Einstellungen("marketing", "scharf", "", ""), holen=Holen(), melder=lambda _z: None)
    nein = e.entscheiden(None, "marketing", alt_erlaubt=True, wert_ist_alt=True)
    assert (nein.durch, nein.status, nein.auskunft.art) == (False, 503, "nicht_eingerichtet")


# F3: Ablehnungen verdraengen keine Antworten

def test_ablehnungen_verdraengen_keine_antwort(monkeypatch):
    monkeypatch.setattr(einlass, "GEDAECHTNIS_MAX", 3)
    gut = anmeldung(zusatz="gut")
    holen, uhr = Holen(lambda w: antwort() if w == gut else (401, b"{}")), Uhr()
    e = bauen(holen, uhr)
    assert e.fragen(gut, "marketing").art == "erlaubt"
    for i in range(10):
        assert e.fragen(f"schrott-{i}", "marketing").art == "unbekannt"
    holen.ergebnis = OSError("weg")
    uhr.t = 61
    a = e.fragen(gut, "marketing")
    assert (a.art, a.alt) == ("erlaubt", True)


def test_ablehnungen_selbst_begrenzt(monkeypatch):
    monkeypatch.setattr(einlass, "GEDAECHTNIS_MAX", 3)
    holen = Holen((401, b"{}"))
    e = bauen(holen)
    for i in range(5):
        e.fragen(f"schrott-{i}", "marketing")
    e.fragen("schrott-4", "marketing")
    assert len(holen.rufe) == 5, "die juengste Ablehnung ist noch gemerkt"
    e.fragen("schrott-0", "marketing")
    assert len(holen.rufe) == 6, "die aelteste fiel weg"


def test_neue_ablehnung_loescht_die_alte_antwort():
    holen, uhr = Holen(), Uhr()
    e, w = bauen(holen, uhr), anmeldung()
    assert e.fragen(w, "marketing").art == "erlaubt"
    holen.ergebnis = (401, b"{}")
    uhr.t = 61
    assert e.fragen(w, "marketing").art == "unbekannt"
    holen.ergebnis = OSError("weg")
    uhr.t = 122
    assert e.fragen(w, "marketing").art == "nicht_erreichbar", "die widerrufene Antwort gilt nicht im Ausfall"


def test_neue_antwort_loescht_die_alte_ablehnung():
    holen, uhr = Holen((401, b"{}")), Uhr()
    e, w = bauen(holen, uhr), anmeldung()
    assert e.fragen(w, "marketing").art == "unbekannt"
    holen.ergebnis = antwort()
    uhr.t = 61
    assert e.fragen(w, "marketing").art == "erlaubt"
    assert e.fragen(w, "marketing").art == "erlaubt"
    assert len(holen.rufe) == 2


# F4: eine Uhr, die zurueckspringt, haelt nichts frisch

def test_uhr_zurueck_macht_nichts_frisch():
    holen, uhr = Holen(), Uhr()
    e, w = bauen(holen, uhr), anmeldung()
    uhr.t = 100
    assert e.fragen(w, "marketing").art == "erlaubt"
    holen.ergebnis = antwort(spaces=("ideas",))
    uhr.t = 50
    assert e.fragen(w, "marketing").art == "bereich_fehlt"
    assert len(holen.rufe) == 2


# --- Die hinterlegte Adresse des Mitglieds ------------------------------------------------------

def _mit_subjekt(subjekt: dict) -> tuple[int, bytes]:
    return 200, json.dumps({"organization": {"slug": ORG}, "subject": subjekt,
                            "access": {"blocked": None, "spaces": ["marketing"]}}).encode()


def test_einlass_mail_vom_mitglied():
    holen = Holen(_mit_subjekt({"kind": "member", "id": "m-1", "mail": "Ada@Example.Invalid"}))
    a = bauen(holen).fragen(anmeldung(), "marketing")
    assert a == einlass.Auskunft("erlaubt", "member:m-1", False, "Ada@Example.Invalid")


def test_einlass_mail_auch_bei_bereich_fehlt_und_gesperrt():
    holen = Holen(_mit_subjekt({"kind": "member", "id": "m-1", "mail": "ada@example.invalid"}))
    e, w = bauen(holen), anmeldung()
    assert e.fragen(w, "sales") == einlass.Auskunft("bereich_fehlt", "member:m-1", False, "ada@example.invalid")
    gesperrt = json.dumps({"organization": {"slug": ORG},
                           "subject": {"kind": "member", "id": "m-1", "mail": "ada@example.invalid"},
                           "access": {"blocked": {"reason": "blocked"}, "spaces": []}}).encode()
    assert bauen(Holen((200, gesperrt))).fragen(w, "marketing").mail == "ada@example.invalid"


_FEHLT = object()


@pytest.mark.parametrize("mail", [_FEHLT, None, 7, True, ["a@b.c"], "", "ohne-at", "@b", "a@" + "b" * 319],
                         ids=["fehlt", "none", "zahl", "bool", "liste", "leer", "ohne-at", "zu-kurz", "321-zeichen"])
def test_einlass_mail_ungueltig_wird_leer(mail):
    subjekt: dict = {"kind": "member", "id": "m-1"}
    if mail is not _FEHLT:
        subjekt["mail"] = mail
    a = bauen(Holen(_mit_subjekt(subjekt))).fragen(anmeldung(), "marketing")
    assert (a.art, a.subjekt, a.mail) == ("erlaubt", "member:m-1", "")


@pytest.mark.parametrize("mail", ["a@b", "a@" + "b" * 318], ids=["3-zeichen", "320-zeichen"])
def test_einlass_mail_an_den_grenzen(mail):
    a = bauen(Holen(_mit_subjekt({"kind": "member", "id": "m-1", "mail": mail}))).fragen(anmeldung(), "marketing")
    assert a.mail == mail


def test_einlass_mail_nie_beim_schluessel():
    holen = Holen(_mit_subjekt({"kind": "key", "id": "k-1", "mail": "ada@example.invalid"}))
    a = bauen(holen).fragen("vmk_" + "a" * 43, "marketing")
    assert (a.art, a.subjekt, a.mail) == ("erlaubt", "key:k-1", "")


def test_einlass_mail_aus_dem_gedaechtnis():
    holen, uhr = Holen(_mit_subjekt({"kind": "member", "id": "m-1", "mail": "ada@example.invalid"})), Uhr()
    e, w = bauen(holen, uhr), anmeldung(exp=3600)
    assert e.fragen(w, "marketing").mail == "ada@example.invalid"
    uhr.t = 30
    a = e.fragen(w, "marketing")
    assert (a.art, a.alt, a.mail) == ("erlaubt", False, "ada@example.invalid")
    assert len(holen.rufe) == 1
    holen.ergebnis = OSError("weg")
    uhr.t = 200
    a = e.fragen(w, "marketing")
    assert (a.art, a.alt, a.mail) == ("erlaubt", True, "ada@example.invalid")


def test_einlass_mail_steht_in_keiner_darstellung():
    holen = Holen(_mit_subjekt({"kind": "member", "id": "m-1", "mail": "ada@example.invalid"}))
    e = bauen(holen)
    entscheidung = e.entscheiden(anmeldung(), "marketing", alt_erlaubt=False)
    assert entscheidung.auskunft is not None and entscheidung.auskunft.mail == "ada@example.invalid"
    assert "ada@example.invalid" not in repr(entscheidung)
    assert "ada@example.invalid" not in repr(e._antworten)


def test_ablehnung_hat_keine_mail():
    assert bauen(Holen((401, b"{}"))).fragen(anmeldung(), "marketing").mail == ""


def test_auskunft_positionsaufrufe_bleiben():
    # Andere Dienste bauen die Auskunft mit Positionen und vergleichen sie; das Feld kam als letztes dazu.
    assert einlass.Auskunft("erlaubt", "member:m-1") == einlass.Auskunft("erlaubt", "member:m-1", False, "")
    assert bauen(Holen(antwort())).fragen(anmeldung(), "marketing") == einlass.Auskunft("erlaubt", "member:m-1")
