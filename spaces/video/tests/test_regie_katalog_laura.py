"""Laura-Client: nur 127.0.0.1, kein Holen aus Adressen, kein Token in einem Satz.

Kein Test oeffnet einen Socket: jeder Client bekommt eine ``senden``-Attrappe, die Aufrufe aufzeichnet und aus einer
Tabelle antwortet. ``senden_urllib`` wird nur ueber seinen Aufbau geprueft (Oeffner ohne Proxy, ohne Weiterleitung).
"""
from __future__ import annotations

import io
import json
import traceback
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from spaces.video.regie.katalog import laura_client
from spaces.video.regie.katalog.laura_client import (
    ERLAUBTER_HOST,
    VORGABE_URL,
    LauraClient,
    LauraFehler,
    client_aus_umgebung,
    senden_urllib,
)

BASIS = "http://127.0.0.1:8765"
TOKEN = "tok123"


def _json(wert: object) -> bytes:
    return json.dumps(wert).encode("utf-8")


class Attrappe:
    """Zeichnet jeden Aufruf auf und antwortet aus ``antworten[(METHODE, pfad)]``."""

    def __init__(self, antworten: dict[tuple[str, str], object] | None = None,
                 fehler: BaseException | None = None) -> None:
        self.antworten = antworten or {}
        self.fehler = fehler
        self.aufrufe: list[tuple[str, str, bytes | None, dict[str, str], float]] = []

    def __call__(self, methode: str, url: str, daten: bytes | None, kopf: dict[str, str],
                 zeitlimit_s: float) -> object:
        self.aufrufe.append((methode, url, daten, dict(kopf), zeitlimit_s))
        if self.fehler is not None:
            raise self.fehler
        return self.antworten[(methode, url.removeprefix(BASIS))]


def _client(antworten: dict[tuple[str, str], object] | None = None, *, token: str = "",
            fehler: BaseException | None = None) -> tuple[LauraClient, Attrappe]:
    attrappe = Attrappe(antworten, fehler)
    return LauraClient(basis=BASIS, token=token, senden=attrappe), attrappe


def _ganzer_text(fehler: BaseException) -> str:
    return "".join(traceback.format_exception(fehler)) + repr(fehler)


# --- Adresse ----------------------------------------------------------------------------------------------------


def test_vorgaben() -> None:
    assert VORGABE_URL == "http://127.0.0.1:8765"
    assert ERLAUBTER_HOST == "127.0.0.1"
    client = LauraClient()
    assert client.basis == VORGABE_URL
    assert client.senden is senden_urllib


@pytest.mark.parametrize("basis", [
    "http://localhost:8765",
    "http://192.168.1.2:8765",
    "http://[::1]:8765",
    "http://127.0.0.1@evil/",
    "http://127.0.0.1:8765@evil",
    "http://nutzer:geheim@127.0.0.1:8765",
    "https://127.0.0.1:8765",
    "ftp://127.0.0.1:8765",
    "http://127.0.0.1.:8765",
    "http://127.0.0.1:8765/?x=1",
    "http://127.0.0.1:8765/#x",
    "http://127.0.0.1:8765/api",
    "http://127.0.0.1:99999",
    "http://127.0.0.1:0",
    "http://127.0.0.1:8765\n",
    "http://127.0.0.1:87 65",
    "127.0.0.1:8765",
    "",
])
def test_fremder_host_abgelehnt(basis: str) -> None:
    attrappe = Attrappe()
    with pytest.raises(LauraFehler) as fehler:
        LauraClient(basis=basis, senden=attrappe)
    assert attrappe.aufrufe == []
    assert "evil" not in str(fehler.value) and "geheim" not in str(fehler.value)


@pytest.mark.parametrize("basis", ["http://127.0.0.1:8765", "http://127.0.0.1:8765/", "http://127.0.0.1:9000"])
def test_erlaubte_adressen(basis: str) -> None:
    client = LauraClient(basis=basis, senden=Attrappe())
    assert client.basis == basis.rstrip("/")


def test_token_mit_steuerzeichen_abgelehnt() -> None:
    with pytest.raises(LauraFehler) as fehler:
        LauraClient(basis=BASIS, token="tok\r\nX-Boese: 1", senden=Attrappe())
    assert "Boese" not in str(fehler.value)


# --- Kopfzeilen und Rumpf ---------------------------------------------------------------------------------------


def test_token_kopf_nur_wenn_gesetzt() -> None:
    antworten = {("GET", "/healthz"): (200, _json({"status": "ok"}))}
    ohne, attrappe_ohne = _client(antworten)
    ohne.erreichbar()
    assert "X-Laura-Token" not in attrappe_ohne.aufrufe[0][3]
    assert "Content-Type" not in attrappe_ohne.aufrufe[0][3]
    mit, attrappe_mit = _client(antworten, token=TOKEN)
    mit.erreichbar()
    assert attrappe_mit.aufrufe[0][3] == {"X-Laura-Token": TOKEN}
    assert attrappe_mit.aufrufe[0][4] == 30.0


def test_token_nicht_im_repr() -> None:
    client, _ = _client(token=TOKEN)
    assert TOKEN not in repr(client)
    assert TOKEN not in str(client)


def test_importieren_sendet_pfad_und_anzeige(tmp_path: Path) -> None:
    datei = tmp_path / "video.mp4"
    datei.write_bytes(b"\x00")
    client, attrappe = _client({("POST", "/projects/p1/assets/import"): (202, _json({"asset_id": "a1",
                                                                                      "job_id": "j1"}))})
    assert client.importieren("p1", datei, "erklaer-001 (Messung)") == "a1"
    methode, url, daten, kopf, _ = attrappe.aufrufe[0]
    assert (methode, url) == ("POST", BASIS + "/projects/p1/assets/import")
    assert daten is not None
    assert json.loads(daten) == {"source_path": str(datei.resolve()), "display_name": "erklaer-001 (Messung)"}
    assert kopf["Content-Type"] == "application/json"


def test_kein_source_url_im_modul() -> None:
    quelltext = Path(laura_client.__file__).read_text(encoding="utf-8")
    assert "source_url" not in quelltext


def test_projekt_sichern_nutzt_vorhandenes() -> None:
    name = "Messprojekt"
    client, attrappe = _client({("GET", "/projects?limit=200"): (200, _json([
        {"id": "p0", "name": "anderes"}, {"id": "p1", "name": name, "sequence_rate_num": 30}]))})
    assert client.projekt_sichern(name) == "p1"
    assert [a[0] for a in attrappe.aufrufe] == ["GET"]


def test_projekt_sichern_legt_an() -> None:
    name = "Messprojekt"
    client, attrappe = _client({
        ("GET", "/projects?limit=200"): (200, _json([])),
        ("POST", "/projects"): (201, _json({"id": "p2", "name": name})),
    })
    assert client.projekt_sichern(name) == "p2"
    post = attrappe.aufrufe[1]
    assert post[0] == "POST" and post[2] is not None
    assert json.loads(post[2]) == {"name": name}


def test_auswertung_starten_sendet_stufen() -> None:
    client, attrappe = _client({("POST", "/assets/a1/analysis"): (202, _json({"analysis_run_id": "r1",
                                                                               "job_id": "j1"}))})
    assert client.auswertung_starten("a1") == "r1"
    daten = attrappe.aufrufe[0][2]
    assert daten is not None
    assert json.loads(daten) == {"scene": True, "asr": True, "diarize": False, "align": False, "model": "small",
                                 "detector": "histogram"}


def test_auswertung_404_ist_none() -> None:
    client, _ = _client({("GET", "/assets/a1/analysis/latest"): (404, b'{"detail": "no analysis run"}')})
    assert client.auswertung("a1") is None


def test_auswertung_liefert_status_und_diagnose() -> None:
    diagnose = {"scene": {"status": "ok"}, "asr": {"status": "ok"}}
    client, _ = _client({("GET", "/assets/a1/analysis/latest"): (200, _json({
        "id": "r1", "asset_id": "a1", "status": "succeeded", "diagnostics": diagnose}))})
    assert client.auswertung("a1") == {"id": "r1", "status": "succeeded", "diagnostics": diagnose}


@pytest.mark.parametrize("antwort", [
    pytest.param({"status": "running"}, id="fehlt"),
    pytest.param({"id": None, "status": "running"}, id="null"),
    pytest.param({"id": 7, "status": "running"}, id="zahl"),
    pytest.param({"id": ["r1"], "status": "running"}, id="liste"),
    pytest.param({"id": "", "status": "running"}, id="leer"),
    pytest.param({"id": "..", "status": "running"}, id="punkte"),
    pytest.param({"id": "r\n1", "status": "running"}, id="zeilenumbruch"),
    pytest.param({"id": "r\x001", "status": "running"}, id="steuerzeichen"),
])
def test_auswertung_unbrauchbare_kennung_ist_none(antwort: dict) -> None:
    client, _ = _client({("GET", "/assets/a1/analysis/latest"): (200, _json(antwort))})
    assert client.auswertung("a1") == {"id": None, "status": "running", "diagnostics": {}}


def test_lesende_methoden() -> None:
    schnitte = [{"id": "s1", "src_in_frame": 0, "src_out_frame_exclusive": 90, "method": "adaptive"}]
    segmente = [{"id": "g1", "start_frame": 0, "end_frame": 30, "text": "hallo welt"}]
    client, _ = _client({
        ("GET", "/assets/a1/import-status"): (200, _json({"phase": "ready", "error": None, "total_bytes": 9})),
        ("GET", "/assets/a1"): (200, _json({"id": "a1", "rate_num": 30, "rate_den": 1, "duration_frames": 600,
                                            "source_path": "irgendwo"})),
        ("GET", "/assets/a1/shots"): (200, _json(schnitte)),
        ("GET", "/assets/a1/transcript"): (200, _json(segmente)),
        ("GET", "/assets/a1/frame/45"): (200, b"\xff\xd8\xff\xe0 jpeg"),
    })
    assert client.import_stand("a1") == {"phase": "ready", "error": None}
    assert client.asset("a1") == {"rate_num": 30, "rate_den": 1, "duration_frames": 600}
    assert client.schnitte("a1") == schnitte
    assert client.transkript("a1") == segmente
    assert client.bild("a1", 45) == b"\xff\xd8\xff\xe0 jpeg"


# --- Kennungen ----------------------------------------------------------------------------------------------------


def test_kennung_wird_maskiert() -> None:
    client, attrappe = _client({("GET", "/assets/..%2Fx/shots"): (200, _json([]))})
    assert client.schnitte("../x") == []
    url = attrappe.aufrufe[0][1]
    assert "/assets/..%2Fx/" in url
    assert "/../" not in url


@pytest.mark.parametrize("methode", ["schnitte", "transkript", "asset", "import_stand", "auswertung",
                                     "auswertung_starten", "bild", "importieren"])
@pytest.mark.parametrize("kennung", ["\ud800", "", ".", "..", None, 7, "a\nb", "a\x00b", "a​b"])
def test_unbrauchbare_kennung_nur_laura_fehler(tmp_path: Path, methode: str, kennung: object) -> None:
    datei = tmp_path / "video.mp4"
    datei.write_bytes(b"\x00")
    client, attrappe = _client()
    aufrufe = {
        "bild": lambda: client.bild(kennung, 3),  # type: ignore[arg-type]
        "importieren": lambda: client.importieren(kennung, datei, "anzeige"),  # type: ignore[arg-type]
    }
    with pytest.raises(LauraFehler) as fehler:
        aufrufe.get(methode, lambda: getattr(client, methode)(kennung))()
    assert type(fehler.value) is LauraFehler
    assert attrappe.aufrufe == []
    if isinstance(kennung, str) and kennung not in ("", ".", ".."):
        assert kennung not in str(fehler.value)


@pytest.mark.parametrize("zeitlimit", [0, -1.0, float("nan"), float("inf"), 10 ** 400, True, "30"])
def test_zeitlimit_geprueft(zeitlimit: object) -> None:
    with pytest.raises(LauraFehler):
        LauraClient(basis=BASIS, zeitlimit_s=zeitlimit, senden=Attrappe())  # type: ignore[arg-type]


@pytest.mark.parametrize("frame", [-1, 1.5, True, "3"])
def test_bildnummer_geprueft(frame: object) -> None:
    client, attrappe = _client()
    with pytest.raises(LauraFehler):
        client.bild("a1", frame)  # type: ignore[arg-type]
    assert attrappe.aufrufe == []


# --- Fehlersaetze ohne Token ------------------------------------------------------------------------------------


def test_fehlertext_ohne_token() -> None:
    client, _ = _client({("GET", "/assets/a1/shots"): (500, b"boom tok123\nzweite Zeile")}, token=TOKEN)
    with pytest.raises(LauraFehler) as fehler:
        client.schnitte("a1")
    satz = str(fehler.value)
    assert satz.startswith("Laura antwortet 500 auf GET /assets/{id}/shots: boom <token>")
    assert "\n" not in satz
    assert TOKEN not in _ganzer_text(fehler.value)
    assert fehler.value.__cause__ is None and fehler.value.__context__ is None


def test_fehlertext_rumpf_gekuerzt() -> None:
    client, _ = _client({("GET", "/healthz"): (503, b"x" * 5000)})
    with pytest.raises(LauraFehler) as fehler:
        client.erreichbar()
    assert str(fehler.value).count("x") == 200


def test_token_auch_kodiert_ersetzt() -> None:
    token = 'to"k%1'  # das Anfuehrungszeichen aendern beide Kodierungen, das Prozentzeichen die URL-Kodierung
    rumpf = b'roh to"k%1 url to%22k%251 json to\\"k%1'
    client, _ = _client({("GET", "/assets/a1/shots"): (500, rumpf)}, token=token)
    with pytest.raises(LauraFehler) as fehler:
        client.schnitte("a1")
    satz = str(fehler.value)
    assert satz.endswith("roh <token> url <token> json <token>")
    for form in (token, "to%22k%251", 'to\\"k%1'):
        assert form not in _ganzer_text(fehler.value)


def test_leeres_token_ersetzt_nichts() -> None:
    client, _ = _client({("GET", "/assets/a1/shots"): (500, b"boom")})
    with pytest.raises(LauraFehler) as fehler:
        client.schnitte("a1")
    assert "boom" in str(fehler.value)
    assert "<token>" not in str(fehler.value)


def test_nicht_erreichbar() -> None:
    client, _ = _client(token=TOKEN, fehler=urllib.error.URLError("Verbindung zu tok123 verweigert"))
    with pytest.raises(LauraFehler) as fehler:
        client.erreichbar()
    assert str(fehler.value) == "Laura ist nicht erreichbar (URLError)."
    assert TOKEN not in _ganzer_text(fehler.value)
    assert fehler.value.__cause__ is None and fehler.value.__context__ is None


def test_fehler_aus_senden_ohne_token() -> None:
    client, _ = _client(token=TOKEN, fehler=LauraFehler("kaputt tok123"))
    with pytest.raises(LauraFehler) as fehler:
        client.erreichbar()
    assert TOKEN not in _ganzer_text(fehler.value)


def test_umleitung_ist_fehler() -> None:
    client, _ = _client({("GET", "/healthz"): (302, b"")})
    with pytest.raises(LauraFehler) as fehler:
        client.erreichbar()
    assert "302" in str(fehler.value)


# --- fremde Antworten ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("aufruf, schluessel, antwort", [
    ("erreichbar", ("GET", "/healthz"), (200, _json({"status": "kaputt"}))),
    ("erreichbar", ("GET", "/healthz"), (200, _json(["ok"]))),
    ("erreichbar", ("GET", "/healthz"), (200, b"kein json")),
    ("projekt", ("GET", "/projects?limit=200"), (200, _json({"id": "p1"}))),
    ("projekt", ("GET", "/projects?limit=200"), (200, _json([{"id": 7, "name": "Messprojekt"}]))),
    ("schnitte", ("GET", "/assets/a1/shots"), (200, _json({"src_in_frame": 0}))),
    ("schnitte", ("GET", "/assets/a1/shots"), (200, _json([1, 2]))),
    ("schnitte", ("GET", "/assets/a1/shots"), (200, b"[" * 100_000)),
    ("schnitte", ("GET", "/assets/a1/shots"), (200, b"\xff\xfe kaputt")),
    ("transkript", ("GET", "/assets/a1/transcript"), (200, _json(None))),
    ("asset", ("GET", "/assets/a1"), (200, _json([]))),
    ("asset", ("GET", "/assets/a1"), (200, _json({"rate_num": "30", "rate_den": 1, "duration_frames": 600}))),
    ("asset", ("GET", "/assets/a1"), (200, _json({"rate_num": True, "rate_den": 1, "duration_frames": 600}))),
    ("import_stand", ("GET", "/assets/a1/import-status"), (200, _json({"phase": 3}))),
    ("import_stand", ("GET", "/assets/a1/import-status"), (200, _json({"phase": "error", "error": ["x"]}))),
    ("auswertung", ("GET", "/assets/a1/analysis/latest"), (200, _json({"diagnostics": {}}))),
    ("auswertung", ("GET", "/assets/a1/analysis/latest"), (200, _json({"status": "running", "diagnostics": []}))),
    ("starten", ("POST", "/assets/a1/analysis"), (202, _json({"job_id": "j1"}))),
    ("starten", ("POST", "/assets/a1/analysis"), (200, _json({"analysis_run_id": "r1"}))),
    ("bild", ("GET", "/assets/a1/frame/3"), (200, b"GIF89a")),
    ("bild", ("GET", "/assets/a1/frame/3"), (404, b"could not render frame")),
    ("schnitte", ("GET", "/assets/a1/shots"), "keine Antwort"),
    ("schnitte", ("GET", "/assets/a1/shots"), (200, "kein bytes")),
    ("schnitte", ("GET", "/assets/a1/shots"), ("200", b"[]")),
])
def test_fremde_antworten_sind_laura_fehler(aufruf: str, schluessel: tuple[str, str], antwort: object) -> None:
    client, _ = _client({schluessel: antwort})
    aufrufe = {
        "erreichbar": lambda: client.erreichbar(),
        "projekt": lambda: client.projekt_sichern("Messprojekt"),
        "schnitte": lambda: client.schnitte("a1"),
        "transkript": lambda: client.transkript("a1"),
        "asset": lambda: client.asset("a1"),
        "import_stand": lambda: client.import_stand("a1"),
        "auswertung": lambda: client.auswertung("a1"),
        "starten": lambda: client.auswertung_starten("a1"),
        "bild": lambda: client.bild("a1", 3),
    }
    with pytest.raises(LauraFehler) as fehler:
        aufrufe[aufruf]()
    assert len(str(fehler.value)) < 400


def test_importieren_ohne_asset_id(tmp_path: Path) -> None:
    datei = tmp_path / "video.mp4"
    datei.write_bytes(b"\x00")
    client, _ = _client({("POST", "/projects/p1/assets/import"): (202, _json({"asset_id": 5}))})
    with pytest.raises(LauraFehler):
        client.importieren("p1", datei, "erklaer-001 (Messung)")


@pytest.mark.parametrize("art", ["fehlt", "ordner", "none", "text"])
def test_importieren_nur_vorhandene_datei(tmp_path: Path, art: str) -> None:
    ordner = tmp_path / "geheimer-ordner"
    ordner.mkdir()
    vorhanden = ordner / "video.mp4"
    vorhanden.write_bytes(b"\x00")
    datei = {"fehlt": ordner / "fehlt.mp4", "ordner": ordner, "none": None, "text": str(vorhanden)}[art]
    client, attrappe = _client({("POST", "/projects/p1/assets/import"): (202, _json({"asset_id": "a1"}))})
    with pytest.raises(LauraFehler) as fehler:
        client.importieren("p1", datei, "anzeige")  # type: ignore[arg-type]
    assert attrappe.aufrufe == []
    assert "geheimer-ordner" not in str(fehler.value)


def test_projekt_anlegen_ohne_id() -> None:
    client, _ = _client({
        ("GET", "/projects?limit=200"): (200, _json([])),
        ("POST", "/projects"): (201, _json({"name": "Messprojekt"})),
    })
    with pytest.raises(LauraFehler):
        client.projekt_sichern("Messprojekt")


def test_bild_muss_jpeg_sein() -> None:
    client, _ = _client({("GET", "/assets/a1/frame/3"): (200, b"\x89PNG\r\n")})
    with pytest.raises(LauraFehler) as fehler:
        client.bild("a1", 3)
    assert "JPEG" in str(fehler.value)


# --- Umgebung -----------------------------------------------------------------------------------------------------


def test_client_aus_umgebung(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LAURA_API_URL", raising=False)
    monkeypatch.delenv("LAURA_TOKEN", raising=False)
    client = client_aus_umgebung()
    assert (client.basis, client.token) == (VORGABE_URL, "")

    monkeypatch.setenv("LAURA_API_URL", "http://127.0.0.1:9000/")
    monkeypatch.setenv("LAURA_TOKEN", f" {TOKEN} ")
    client = client_aus_umgebung()
    assert (client.basis, client.token) == ("http://127.0.0.1:9000", TOKEN)

    monkeypatch.setenv("LAURA_API_URL", "http://laura.example:8765")
    with pytest.raises(LauraFehler) as fehler:
        client_aus_umgebung()
    assert "example" not in str(fehler.value)


# --- senden_urllib nur ueber den Aufbau ---------------------------------------------------------------------------


def test_oeffner_ohne_proxy_und_ohne_weiterleitung(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example:3128")
    monkeypatch.setenv("http_proxy", "http://proxy.example:3128")
    gewoehnlich = urllib.request.build_opener()
    assert any(isinstance(h, urllib.request.ProxyHandler) for h in gewoehnlich.handlers)  # sonst prueft der Test nichts
    oeffner = laura_client._oeffner()
    # Ein leerer ProxyHandler hat keine *_open-Methode und wird gar nicht eingehaengt; er verdraengt aber den
    # gewoehnlichen, der die Proxy-Angaben aus der Umgebung liest.
    assert all(h.proxies == {} for h in oeffner.handlers if isinstance(h, urllib.request.ProxyHandler))
    weiterleiter = [h for h in oeffner.handlers if isinstance(h, urllib.request.HTTPRedirectHandler)]
    assert weiterleiter and all(isinstance(h, laura_client._KeineWeiterleitung) for h in weiterleiter)
    anfrage = urllib.request.Request(BASIS + "/healthz")
    assert weiterleiter[0].redirect_request(anfrage, None, 302, "Found", {}, "http://evil.example/") is None


class _Oeffner:
    def __init__(self, antwort: object = None, fehler: BaseException | None = None) -> None:
        self.antwort = antwort
        self.fehler = fehler
        self.urls: list[str] = []

    def open(self, anfrage: urllib.request.Request, timeout: float) -> object:
        self.urls.append(anfrage.full_url)
        if self.fehler is not None:
            raise self.fehler
        return self.antwort


class _Antwort:
    status = 200

    def __init__(self, inhalt: bytes) -> None:
        self._inhalt = io.BytesIO(inhalt)

    def read(self, n: int = -1) -> bytes:
        return self._inhalt.read(n)

    def __enter__(self) -> _Antwort:
        return self

    def __exit__(self, *_: object) -> None:
        return None


@pytest.mark.parametrize("url", ["http://evil.example/healthz", "http://127.0.0.1@evil/healthz",
                                 "https://127.0.0.1:8765/healthz", "http://localhost:8765/healthz",
                                 "http://127.0.0.1:8765/healthz#x"])
def test_senden_urllib_lehnt_fremde_adresse_ab(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    oeffner = _Oeffner(_Antwort(b"{}"))
    monkeypatch.setattr(laura_client, "_oeffner", lambda: oeffner)
    with pytest.raises(LauraFehler):
        senden_urllib("GET", url, None, {}, 1.0)
    assert oeffner.urls == []


def test_senden_urllib_liest_antwort(monkeypatch: pytest.MonkeyPatch) -> None:
    oeffner = _Oeffner(_Antwort(b'{"status": "ok"}'))
    monkeypatch.setattr(laura_client, "_oeffner", lambda: oeffner)
    assert senden_urllib("GET", BASIS + "/healthz", None, {}, 1.0) == (200, b'{"status": "ok"}')


def test_senden_urllib_deckel(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(laura_client, "ANTWORT_MAX_BYTES", 8)
    monkeypatch.setattr(laura_client, "_oeffner", lambda: _Oeffner(_Antwort(b"x" * 9)))
    with pytest.raises(LauraFehler) as fehler:
        senden_urllib("GET", BASIS + "/assets/a1/frame/3", None, {}, 1.0)
    assert "groesser" in str(fehler.value)
    monkeypatch.setattr(laura_client, "_oeffner", lambda: _Oeffner(_Antwort(b"x" * 8)))
    assert senden_urllib("GET", BASIS + "/assets/a1/frame/3", None, {}, 1.0) == (200, b"x" * 8)


def test_senden_urllib_http_fehler_als_code(monkeypatch: pytest.MonkeyPatch) -> None:
    rumpf = io.BytesIO(b"boom")
    fehler = urllib.error.HTTPError(BASIS + "/healthz", 500, "Fehler", {}, rumpf)  # type: ignore[arg-type]
    monkeypatch.setattr(laura_client, "_oeffner", lambda: _Oeffner(fehler=fehler))
    assert senden_urllib("GET", BASIS + "/healthz", None, {}, 1.0) == (500, b"boom")


class _SperrigerFehler(urllib.error.HTTPError):
    def close(self) -> None:
        raise KeyError("fp")


@pytest.mark.parametrize("rumpf, erwartet", [(None, b""), (b"boom", b"boom")])
def test_senden_urllib_schliessen_wirft_nie(monkeypatch: pytest.MonkeyPatch, rumpf: bytes | None,
                                            erwartet: bytes) -> None:
    fp = io.BytesIO(rumpf) if rumpf is not None else None
    fehler = _SperrigerFehler(BASIS + "/healthz", 500, "Fehler", {}, fp)  # type: ignore[arg-type]
    monkeypatch.setattr(laura_client, "_oeffner", lambda: _Oeffner(fehler=fehler))
    assert senden_urllib("GET", BASIS + "/healthz", None, {}, 1.0) == (500, erwartet)


def test_senden_urllib_verbindungsfehler_wirft(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(laura_client, "_oeffner", lambda: _Oeffner(fehler=urllib.error.URLError("weg")))
    with pytest.raises(urllib.error.URLError):
        senden_urllib("GET", BASIS + "/healthz", None, {}, 1.0)
