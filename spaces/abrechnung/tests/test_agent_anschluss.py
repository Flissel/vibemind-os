"""Tests fuer den Anschluss des Abrechnungs-Agenten an die Abrechnung (Pipeline Teil C, Aufgabe 1).

Die Abrechnung steht als Attrappe (`ThreadingHTTPServer` auf 127.0.0.1:0) bereit, kein echtes Netz.
Muster: spaces/auftragsbuch/tests/test_bruecke.py. Alle Werte sind erfunden: Adressen unter
`example.invalid`, Schluessel nur nach Form (`vmk_` + 43 x `A`).
"""
from __future__ import annotations

import json
import socket
import ssl
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from spaces.abrechnung.agent import anschluss
from spaces.abrechnung.agent.anschluss import (
    ANTWORT_MAX,
    NICHT_ERLAUBT,
    NICHT_ERREICHBAR,
    SCHLUESSEL_ABGELEHNT,
    Abgelehnt,
    Abrechnung,
    Einstellung,
    NichtEingerichtet,
    einstellung,
    http_senden,
)
from spaces.zugang.tests import tls_hilfen

SCHLUESSEL = "vmk_" + "A" * 43
ANGEBOT_ID = "0123456789abcdef0123456789abcdef"
URL_VAR = "ABRECHNUNG_AGENT_URL"
DATEI_VAR = "ABRECHNUNG_AGENT_SCHLUESSEL_DATEI"
CA_VAR = "ABRECHNUNG_AGENT_CA_DATEI"


class _Attrappe:
    """Stellt die Abrechnung dar; merkt sich jede Anfrage."""

    def __init__(self) -> None:
        self.port = 0
        self.status = 200
        self.antwort: bytes = b'{"name": "Agent", "art": "agent"}'
        self.location = ""
        self.schweigen_s = 0.0
        self.anfragen: list[tuple[str, str, dict[str, str], bytes]] = []
        self.frei = threading.Event()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"


def _attrappe_starten() -> tuple[_Attrappe, ThreadingHTTPServer]:
    att = _Attrappe()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:  # still
            pass

        def _bedienen(self) -> None:
            laenge = int(self.headers.get("Content-Length", "0"))
            koerper = self.rfile.read(laenge) if laenge else b""
            att.anfragen.append((self.command, self.path,
                                 {k.lower(): v for k, v in self.headers.items()}, koerper))
            if att.schweigen_s:
                att.frei.wait(att.schweigen_s)
            self.send_response(att.status)
            if att.location:
                self.send_header("Location", att.location)
            if att.antwort:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(att.antwort)))
            self.end_headers()
            try:
                self.wfile.write(att.antwort)
            except OSError:
                pass

        do_GET = do_POST = do_PUT = do_DELETE = _bedienen

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    att.port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return att, server


def _stoppen(att: _Attrappe, server: ThreadingHTTPServer) -> None:
    att.frei.set()
    server.shutdown()
    server.server_close()


@pytest.fixture
def dienst() -> Iterator[_Attrappe]:
    att, server = _attrappe_starten()
    try:
        yield att
    finally:
        _stoppen(att, server)


@pytest.fixture
def zweiter() -> Iterator[_Attrappe]:
    att, server = _attrappe_starten()
    try:
        yield att
    finally:
        _stoppen(att, server)


@pytest.fixture
def schluessel_datei(tmp_path: Path) -> Path:
    datei = tmp_path / "agent.schluessel"
    datei.write_bytes((SCHLUESSEL + "\r\n").encode("ascii"))
    return datei


def _frei() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _abrechnung(url: str, datei: Path, zeitlimit_s: float = 5.0) -> Abrechnung:
    return Abrechnung(http_senden(Einstellung(url, str(datei), None), zeitlimit_s))


def _abgelehnt(abrechnung: Abrechnung, methode: str = "GET", pfad: str = "/v1/ich",
               rumpf: dict[str, object] | None = None) -> str:
    with pytest.raises(Abgelehnt) as info:
        abrechnung.anfragen(methode, pfad, rumpf)
    return info.value.text


# --- Einstellung ------------------------------------------------------------------------------------


def test_einstellung_nennt_nur_namen(tmp_path: Path) -> None:
    datei = str(tmp_path / "agent.schluessel")

    with pytest.raises(NichtEingerichtet) as info:
        einstellung({DATEI_VAR: datei})
    assert info.value.name == URL_VAR
    assert URL_VAR in info.value.text

    falsch = [
        "http://abrechnung.example.invalid",          # http nur zum eigenen Rechner
        "http://abrechnung.example.invalid:8176",
        "ftp://abrechnung.example.invalid",
        "https://",
        "https://nutzer:geheim-77@abrechnung.example.invalid",
        "https://abrechnung.example.invalid/v1",      # nur der Ursprung, kein Pfad
        "https://abrechnung.example.invalid?x=geheim-77",
        "https://abrechnung.example.invalid:99999",
        " https://abrechnung.example.invalid",
        "",
    ]
    for wert in falsch:
        with pytest.raises(NichtEingerichtet) as info:
            einstellung({URL_VAR: wert, DATEI_VAR: datei})
        assert info.value.name == URL_VAR, wert
        for text in (str(info.value), info.value.text, repr(info.value)):
            assert "example.invalid" not in text and "geheim-77" not in text
            if wert.strip():
                assert wert.strip() not in text

    with pytest.raises(NichtEingerichtet) as info:
        einstellung({URL_VAR: "https://abrechnung.example.invalid:8176"})
    assert info.value.name == DATEI_VAR
    with pytest.raises(NichtEingerichtet) as info:
        einstellung({URL_VAR: "https://abrechnung.example.invalid:8176", DATEI_VAR: "  "})
    assert info.value.name == DATEI_VAR

    gut = {
        "https://abrechnung.example.invalid:8176": "https://abrechnung.example.invalid:8176",
        "https://abrechnung.example.invalid:8176/": "https://abrechnung.example.invalid:8176",
        "http://127.0.0.1:8176": "http://127.0.0.1:8176",
        "http://localhost:8176": "http://localhost:8176",
        "http://[::1]:8176": "http://[::1]:8176",
    }
    for wert, erwartet in gut.items():
        e = einstellung({URL_VAR: wert, DATEI_VAR: datei})
        assert e == Einstellung(erwartet, datei, None)

    # Eine leere CA-Variable gilt als nicht gesetzt.
    e = einstellung({URL_VAR: "http://127.0.0.1:8176", DATEI_VAR: datei, CA_VAR: ""})
    assert e.ca_datei is None


def test_nicht_eingerichtet_text() -> None:
    fehler = NichtEingerichtet(URL_VAR)
    assert fehler.text == (
        "Der Abrechnungs-Agent ist nicht eingerichtet: ABRECHNUNG_AGENT_URL fehlt oder gilt nicht.")


# --- Schluessel ---------------------------------------------------------------------------------------


def test_schluessel_aus_datei_mit_crlf(dienst: _Attrappe, schluessel_datei: Path, tmp_path: Path) -> None:
    ergebnis = _abrechnung(dienst.url, schluessel_datei).anfragen("GET", "/v1/ich")
    assert ergebnis == {"name": "Agent", "art": "agent"}
    ((methode, pfad, kopf, koerper),) = dienst.anfragen
    assert (methode, pfad, koerper) == ("GET", "/v1/ich", b"")
    assert kopf["authorization"] == f"Bearer {SCHLUESSEL}"
    assert "\r" not in kopf["authorization"]
    assert "content-type" not in kopf  # ohne Rumpf kein Content-Type

    leer = tmp_path / "leer.schluessel"
    leer.write_bytes(b"")
    ohne_vorsatz = tmp_path / "ohne.schluessel"
    ohne_vorsatz.write_bytes(("xyz_" + "A" * 43 + "\n").encode("ascii"))
    zu_kurz = tmp_path / "kurz.schluessel"
    zu_kurz.write_bytes(b"vmk_AAAA\n")
    for datei in (leer, tmp_path / "fehlt.schluessel", ohne_vorsatz, zu_kurz, tmp_path):
        with pytest.raises(NichtEingerichtet) as info:
            _abrechnung(dienst.url, datei).anfragen("GET", "/v1/ich")
        assert info.value.name == DATEI_VAR
        assert str(tmp_path) not in info.value.text and "xyz_" not in info.value.text
    assert len(dienst.anfragen) == 1  # keine weitere Anfrage ohne gueltigen Schluessel


def test_schluessel_wird_bei_jeder_anfrage_neu_gelesen(dienst: _Attrappe, schluessel_datei: Path) -> None:
    abrechnung = _abrechnung(dienst.url, schluessel_datei)
    abrechnung.anfragen("GET", "/v1/ich")
    neu = "vmk_" + "B" * 43
    schluessel_datei.write_text(neu + "\n", encoding="ascii")
    abrechnung.anfragen("GET", "/v1/ich")
    assert [k["authorization"] for _, _, k, _ in dienst.anfragen] == [
        f"Bearer {SCHLUESSEL}", f"Bearer {neu}"]


# --- Wege ---------------------------------------------------------------------------------------------


def test_nur_erlaubte_wege(dienst: _Attrappe, schluessel_datei: Path) -> None:
    abrechnung = _abrechnung(dienst.url, schluessel_datei)
    verboten: list[tuple[str, str, dict[str, object] | None]] = [
        ("POST", f"/v1/angebote/{ANGEBOT_ID}/senden", {}),
        ("POST", f"/v1/angebote/{ANGEBOT_ID}/vertrag", {}),
        ("GET", "/v1/kunden", None),
        ("DELETE", f"/v1/angebote/{ANGEBOT_ID}", None),
        ("POST", f"/v1/angebote/{ANGEBOT_ID}/zurueckziehen", {}),
        ("POST", "/v1/kunden", {}),
        ("POST", "/v1/preisliste/fassungen", {}),
        ("GET", f"/v1/angebote/{ANGEBOT_ID}/druck", None),
        ("GET", "/v1/angebote/123", None),
        ("GET", "/v1/angebote?stand=entwurf", None),
        ("GET", "/v1/ich/", None),
        ("get", "/v1/ich", None),
        ("GET", "/v1/quellen/projekte/Ab_c", None),
        ("GET", "/v1/quellen/projekte/", None),
        ("GET", "/v1/quellen/projekte?alle=1", None),
        ("POST", "/v1/quellen/projekte", {}),
        ("GET", "/v1/quellen/kontakte/../x", None),
        ("GET", "/v1/quellen/kontakte/..", None),
        ("GET", "/v1/quellen/kontakte/../mails", None),
        ("GET", "/v1/quellen/kontakte/./mails", None),
        ("GET", "/v1/quellen/kontakte/k-1/mails?tage=5", None),
        ("GET", "//abrechnung.example.invalid/v1/ich", None),
        ("GET", "/v1/ich", {}),                      # GET ohne Rumpf
        ("POST", "/v1/angebote", None),              # POST nur mit Rumpf
        ("PUT", f"/v1/angebote/{ANGEBOT_ID}", None),
    ]
    for methode, pfad, rumpf in verboten:
        with pytest.raises(ValueError):
            abrechnung.anfragen(methode, pfad, rumpf)
    assert dienst.anfragen == []


def test_erlaubte_wege_gehen_raus(dienst: _Attrappe, schluessel_datei: Path) -> None:
    abrechnung = _abrechnung(dienst.url, schluessel_datei)
    kontakt = "3f2b8c1e-0000-4000-8000-000000000001"
    erlaubt: list[tuple[str, str, dict[str, object] | None]] = [
        ("GET", "/v1/ich", None),
        ("GET", "/v1/preisliste", None),
        ("GET", "/v1/angebote", None),
        ("GET", f"/v1/angebote/{ANGEBOT_ID}", None),
        ("GET", "/v1/quellen/projekte", None),
        ("GET", "/v1/quellen/projekte/probe-projekt", None),
        ("GET", f"/v1/quellen/kontakte/{kontakt}", None),
        ("GET", f"/v1/quellen/kontakte/{kontakt}/mails", None),
        ("POST", "/v1/angebote", {"projekt_ref": "probe-projekt", "titel": "Grüße"}),
        ("PUT", f"/v1/angebote/{ANGEBOT_ID}", {"titel": "neu"}),
    ]
    for methode, pfad, rumpf in erlaubt:
        abrechnung.anfragen(methode, pfad, rumpf)
    assert [(m, p) for m, p, _, _ in dienst.anfragen] == [(m, p) for m, p, _ in erlaubt]
    _, _, kopf, koerper = dienst.anfragen[8]
    assert kopf["content-type"] == "application/json"
    assert json.loads(koerper.decode("utf-8")) == {"projekt_ref": "probe-projekt", "titel": "Grüße"}
    assert len(anschluss.WEGE) == 10
    assert {m for m, _ in anschluss.WEGE} == {"GET", "POST", "PUT"}


# --- Fehler des Dienstes ------------------------------------------------------------------------------


def test_fehler_des_dienstes(dienst: _Attrappe, schluessel_datei: Path) -> None:
    abrechnung = _abrechnung(dienst.url, schluessel_datei)
    faelle: list[tuple[int, bytes, str]] = [
        (401, b'{"fehler": "Bitte anmelden."}', SCHLUESSEL_ABGELEHNT),
        (403, json.dumps({"fehler": "Diesen Entwurf hat ein Mensch bearbeitet."}).encode("utf-8"),
         "Diesen Entwurf hat ein Mensch bearbeitet."),
        (403, b"", NICHT_ERLAUBT),
        (403, b'{"detail": "x"}', NICHT_ERLAUBT),
        (422, b'{"fehler": "x"}', "x"),
        (404, json.dumps({"fehler": "Das Angebot gibt es nicht."}).encode("utf-8"),
         "Das Angebot gibt es nicht."),
        (500, b'{"fehler": "intern"}', NICHT_ERREICHBAR),
        (503, b"", NICHT_ERREICHBAR),
        (200, b"kein json", NICHT_ERREICHBAR),
    ]
    for status, antwort, text in faelle:
        dienst.status, dienst.antwort = status, antwort
        assert _abgelehnt(abrechnung) == text, status
    assert SCHLUESSEL_ABGELEHNT == "Die Abrechnung lehnt den Schlüssel ab."
    assert NICHT_ERLAUBT == "Das darf der Agent nicht."
    assert NICHT_ERREICHBAR == "Die Abrechnung ist nicht erreichbar."


def test_antwort_2xx_ist_json(dienst: _Attrappe, schluessel_datei: Path) -> None:
    dienst.status, dienst.antwort = 201, b'{"id": "0123456789abcdef0123456789abcdef"}'
    ergebnis = _abrechnung(dienst.url, schluessel_datei).anfragen("POST", "/v1/angebote", {"x": 1})
    assert ergebnis == {"id": ANGEBOT_ID}


# --- Netz ---------------------------------------------------------------------------------------------


def test_keine_weiterleitung_kein_proxy(dienst: _Attrappe, zweiter: _Attrappe, schluessel_datei: Path,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    dienst.status, dienst.antwort = 302, b""
    dienst.location = f"{zweiter.url}/v1/ich"
    assert _abgelehnt(_abrechnung(dienst.url, schluessel_datei)) == NICHT_ERREICHBAR
    assert len(dienst.anfragen) == 1
    assert zweiter.anfragen == []

    # Ein Proxy in der Umgebung zeigt auf die zweite Attrappe: Die Anfrage geht trotzdem direkt.
    for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, zweiter.url)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    dienst.status, dienst.antwort, dienst.location = 200, b'{"art": "agent"}', ""
    assert _abrechnung(dienst.url, schluessel_datei).anfragen("GET", "/v1/ich") == {"art": "agent"}
    assert len(dienst.anfragen) == 2
    assert dienst.anfragen[1][1] == "/v1/ich"  # direkt, nicht in Proxy-Form (absolute URL)
    assert zweiter.anfragen == []


def test_nicht_erreichbar_und_zeitlimit(dienst: _Attrappe, schluessel_datei: Path,
                                        capsys: pytest.CaptureFixture[str]) -> None:
    zu = f"http://127.0.0.1:{_frei()}"
    assert _abgelehnt(_abrechnung(zu, schluessel_datei, 0.2)) == NICHT_ERREICHBAR

    dienst.schweigen_s = 3.0
    assert _abgelehnt(_abrechnung(dienst.url, schluessel_datei, 0.2)) == NICHT_ERREICHBAR

    ausgabe = capsys.readouterr()
    for text in (ausgabe.out, ausgabe.err):
        assert "127.0.0.1" not in text and str(dienst.port) not in text and SCHLUESSEL not in text


def test_fehler_ohne_verkettung(schluessel_datei: Path) -> None:
    """Die Ausnahme traegt keinen Netzfehler mit Adresse in sich (kein __context__/__cause__)."""
    with pytest.raises(Abgelehnt) as info:
        _abrechnung(f"http://127.0.0.1:{_frei()}", schluessel_datei, 0.2).anfragen("GET", "/v1/ich")
    assert info.value.__cause__ is None
    assert info.value.__suppress_context__ is True


def test_antwort_zu_gross(dienst: _Attrappe, schluessel_datei: Path) -> None:
    abrechnung = _abrechnung(dienst.url, schluessel_datei)
    dienst.antwort = b'"' + b"a" * (ANTWORT_MAX - 1) + b'"'
    assert len(dienst.antwort) == ANTWORT_MAX + 1
    assert _abgelehnt(abrechnung) == NICHT_ERREICHBAR

    dienst.antwort = b'"' + b"a" * (ANTWORT_MAX - 2) + b'"'
    assert len(dienst.antwort) == ANTWORT_MAX
    assert abrechnung.anfragen("GET", "/v1/ich") == "a" * (ANTWORT_MAX - 2)

    dienst.status, dienst.antwort = 422, b'{"fehler": "' + b"a" * ANTWORT_MAX + b'"}'
    assert _abgelehnt(abrechnung) == NICHT_ERREICHBAR
    assert ANTWORT_MAX == 1_048_576


# --- TLS ----------------------------------------------------------------------------------------------


def test_ca_datei_nicht_ladbar(tmp_path: Path, schluessel_datei: Path) -> None:
    leer = tmp_path / "leer.pem"
    leer.write_bytes(b"")
    kein_pem = tmp_path / "kein.pem"
    kein_pem.write_text("kein zertifikat\n", encoding="ascii")
    for ca in (leer, kein_pem, tmp_path / "fehlt.pem", tmp_path):
        umgebung = {URL_VAR: "https://abrechnung.example.invalid:8176",
                    DATEI_VAR: str(schluessel_datei), CA_VAR: str(ca)}
        with pytest.raises(NichtEingerichtet) as info:
            einstellung(umgebung)
        assert info.value.name == CA_VAR
        assert str(tmp_path) not in info.value.text
        with pytest.raises(NichtEingerichtet) as info:
            http_senden(Einstellung("https://abrechnung.example.invalid:8176", str(schluessel_datei), str(ca)))
        assert info.value.name == CA_VAR


def test_ca_datei_nur_diese_datei_hostname_an(monkeypatch: pytest.MonkeyPatch) -> None:
    certifi = pytest.importorskip("certifi")
    bundle = str(Path(certifi.where()))

    def verboten(*args: object, **kwargs: object) -> None:
        raise AssertionError("Systemspeicher darf nicht geladen werden")

    monkeypatch.setattr(ssl, "create_default_context", verboten)
    monkeypatch.setattr(ssl.SSLContext, "load_default_certs", verboten)
    kontext = anschluss._ca_kontext(bundle)
    assert kontext.verify_mode == ssl.CERT_REQUIRED
    assert kontext.check_hostname is True
    assert kontext.cert_store_stats()["x509_ca"] > 0


def test_ohne_ca_datei_zaehlen_unter_windows_nur_die_wurzeln(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                             schluessel_datei: Path) -> None:
    """Der Fall vom 08.12.2026: Im Speicher CA liegt eine abgelaufene Kopie des Zwischenzertifikats, das der
    Dienst gueltig mitschickt. Der Anschluss liest den Speicher CA nicht und kommt durch."""
    kette = tls_hilfen.kette_bauen()
    gefragt = tls_hilfen.windows_nachstellen(monkeypatch, root=[tls_hilfen.eintrag(kette.wurzel)],
                                             ca=[tls_hilfen.eintrag(kette.quer_abgelaufen)])
    with tls_hilfen.https_dienst(kette, tmp_path / "tls", b'{"art": "agent"}') as dienst:
        assert _abrechnung(dienst.adresse, schluessel_datei).anfragen("GET", "/v1/ich") == {"art": "agent"}
        assert dienst.gesehen == [("/v1/ich", f"Bearer {SCHLUESSEL}")]
    assert gefragt == ["ROOT"]


def test_feste_ca_datei_gewinnt(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, schluessel_datei: Path) -> None:
    """Mit `ABRECHNUNG_AGENT_CA_DATEI` zaehlt nur die Datei: Kein Speicher von Windows wird gelesen, und eine
    Wurzel, die nur im Speicher liegt, reicht nicht."""
    kette = tls_hilfen.kette_bauen()
    passend, fremd = tmp_path / "passend.pem", tmp_path / "fremd.pem"
    passend.write_text(ssl.DER_cert_to_PEM_cert(kette.wurzel), encoding="ascii")
    fremd.write_text(ssl.DER_cert_to_PEM_cert(kette.fremde_wurzel), encoding="ascii")
    gefragt = tls_hilfen.windows_nachstellen(monkeypatch, root=[tls_hilfen.eintrag(kette.wurzel)])
    with tls_hilfen.https_dienst(kette, tmp_path / "tls", b'{"art": "agent"}') as dienst:
        mit_passender = Abrechnung(http_senden(Einstellung(dienst.adresse, str(schluessel_datei), str(passend)), 5.0))
        assert mit_passender.anfragen("GET", "/v1/ich") == {"art": "agent"}
        mit_fremder = Abrechnung(http_senden(Einstellung(dienst.adresse, str(schluessel_datei), str(fremd)), 5.0))
        assert _abgelehnt(mit_fremder) == NICHT_ERREICHBAR
        assert len(dienst.gesehen) == 1
    assert gefragt == []
