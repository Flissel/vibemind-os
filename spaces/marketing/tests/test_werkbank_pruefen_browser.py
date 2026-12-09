"""Pruefseite langer Videos (08.12.) im echten headless Chromium: das Skript (werkbank_pruefen.js) gegen den Probelauf
mit erfundenen Daten und kleinen ffmpeg-Clips (werkbank_probelauf.py). Ein Server je Modul (uvicorn in einem Thread,
nur 127.0.0.1), je Test ein frischer Browser-Kontext. Ohne Playwright-Chromium oder ffmpeg ueberspringt sich das
Modul. Ausgeloest oder versendet wird nichts: alle Datenwege sind die des Probelaufs im Speicher."""
from __future__ import annotations

import shutil
import socket
import subprocess
import threading
import time

import pytest

from spaces.marketing.api.oberflaeche import bestellen, daten
from spaces.marketing.tests import werkbank_probelauf as probelauf

pytestmark = pytest.mark.browser

SPEICHER = "wb-pruefen:"


def _freier_port() -> int:
    with socket.socket() as s:
        s.bind((probelauf.HOST, 0))
        return s.getsockname()[1]


def _ffmpeg_kann_clips() -> str:
    """Leer, wenn ffmpeg da ist und die Clips des Probelaufs bauen kann (VP9 mit Opus), sonst der Grund."""
    pfad = shutil.which("ffmpeg")
    if not pfad:
        return "ffmpeg fehlt im PATH"
    try:
        liste = subprocess.run([pfad, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=30,
                               stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.SubprocessError) as f:
        return f"ffmpeg antwortet nicht ({type(f).__name__})"
    fehlt = [n for n in ("libvpx-vp9", "libopus") if n not in liste]
    return f"ffmpeg ohne {', '.join(fehlt)}" if fehlt else ""


@pytest.fixture(scope="module")
def lauf(tmp_path_factory):
    grund = _ffmpeg_kann_clips()
    if grund:
        pytest.skip(grund)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("Playwright fehlt")
    import uvicorn
    app = probelauf.app_bauen(tmp_path_factory.mktemp("probelauf"))
    port = _freier_port()
    server = uvicorn.Server(uvicorn.Config(app, host=probelauf.HOST, port=port, log_level="warning"))
    faden = threading.Thread(target=server.run, daemon=True)
    faden.start()
    ende = time.monotonic() + 15
    while not server.started:
        assert faden.is_alive() and time.monotonic() < ende, "Probelauf startet nicht"
        time.sleep(0.05)
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(headless=True, args=["--autoplay-policy=no-user-gesture-required"])
            except Exception as f:  # noqa: BLE001
                pytest.skip(f"Chromium fehlt ({type(f).__name__})")
            yield {"app": app, "browser": browser, "url": probelauf.adressen(port)}
            browser.close()
    finally:
        server.should_exit = True
        faden.join(timeout=10)
        assert not faden.is_alive(), "Probelauf-Server laeuft nach dem Modul noch"


@pytest.fixture
def seite(lauf):
    lauf["app"].state.probe.zuruecksetzen()
    kontext = lauf["browser"].new_context(viewport={"width": 1400, "height": 900})
    page = kontext.new_page()
    page.konsole = []
    page.on("console", lambda m: page.konsole.append(m.text))
    page.on("pageerror", lambda f: page.konsole.append(f"pageerror: {f}"))
    page.set_default_timeout(10000)
    yield page
    kontext.close()


def _warte(page, ausdruck: str, sekunden: float = 10) -> None:
    """Wie wait_for_function, aber ueber evaluate: wait_for_function (Playwright 1.40) wertet die Bedingung mit eval
    in der Seite aus, und das verbietet deren CSP (script-src 'self' ohne 'unsafe-eval') - zu Recht."""
    ende = time.monotonic() + sekunden
    while not page.evaluate(ausdruck):
        assert time.monotonic() < ende, f"Zeit abgelaufen: {ausdruck}"
        time.sleep(0.05)


def _oeffnen(page, url: str) -> None:
    page.goto(url)
    _warte(page, "document.querySelector('.pruefen') && document.querySelector('.pruefen').dataset.bereit")


def _laeuft(page) -> str | None:
    return page.evaluate("(document.querySelector('li.szene.laeuft') || {dataset: {}}).dataset.nr || null")


def _quelle(page) -> str:
    return page.evaluate("document.getElementById('wb-player').currentSrc || document.getElementById('wb-player').src")


def _bis_kurz_vor_ende(page) -> None:
    """Den geladenen Clip kurz vor sein Ende spulen und abspielen (ended kommt dann gleich)."""
    _warte(page, "document.getElementById('wb-player').readyState >= 1")
    page.evaluate("(() => { const v = document.getElementById('wb-player'); v.muted = true;"
                  " v.currentTime = Math.max(0, v.duration - 0.3); return v.play(); })()")


# --- Clipfolge und Springen -------------------------------------------------------------------------

def test_clips_laufen_nacheinander_und_markierung_folgt(lauf, seite):
    _oeffnen(seite, lauf["url"]["gemischt"])
    assert seite.get_attribute(".pruefen", "data-modus") == "clips"
    assert _laeuft(seite) == "1" and seite.is_visible("[data-lauf]")
    assert seite.text_content("[data-lauf]") == "Szene 1 von 9"
    assert seite.evaluate("document.querySelector('.spur span[data-nr=\"1\"]').classList.contains('laeuft')")
    _bis_kurz_vor_ende(seite)
    _warte(seite, "document.querySelector('li.szene.laeuft').dataset.nr === '2'")
    assert probelauf.clip_name(probelauf.GEMISCHT, 2) in _quelle(seite)
    assert seite.text_content("[data-lauf]") == "Szene 2 von 9"
    assert seite.evaluate("document.querySelector('.spur span.laeuft').dataset.nr") == "2"
    _warte(seite, "!document.getElementById('wb-player').paused")       # spielt weiter


def test_nach_dem_letzten_clip_stopp_beim_ersten(lauf, seite):
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.click("button.sprung[data-nr='8']")
    _warte(seite, "document.querySelector('li.szene.laeuft').dataset.nr === '8'")
    _bis_kurz_vor_ende(seite)
    _warte(seite, "document.querySelector('li.szene.laeuft').dataset.nr === '1'")
    assert probelauf.clip_name(probelauf.GEMISCHT, 1) in _quelle(seite)
    assert seite.evaluate("document.getElementById('wb-player').paused")


def test_klick_auf_szene_springt(lauf, seite):
    _oeffnen(seite, lauf["url"]["fertig"])
    assert seite.get_attribute(".pruefen", "data-modus") == "video"
    start = float(seite.get_attribute("#szene-3", "data-start"))
    assert start == 9.0
    seite.click("button.sprung[data-nr='3']")
    _warte(seite, f"Math.abs(document.getElementById('wb-player').currentTime - {start}) < 0.5"
                            " && !document.getElementById('wb-player').paused")
    assert _laeuft(seite) == "3" and seite.text_content("[data-lauf]") == "Szene 3 von 4"
    seite.click(".spur span[data-nr='2']")
    _warte(seite, "document.querySelector('li.szene.laeuft').dataset.nr === '2'")
    assert abs(seite.evaluate("document.getElementById('wb-player').currentTime") - 4.0) < 0.5


def _im_bild(nr: str) -> str:
    """Ausdruck: das li der Szene liegt ganz im sichtbaren Fenster (1 px Spiel fuer Bruchteile)."""
    return (f"(() => {{ const r = document.getElementById('szene-{nr}').getBoundingClientRect();"
            " return r.top >= -1 && r.bottom <= window.innerHeight + 1; })()")


@pytest.mark.parametrize("name, nr", [("fertig", "4"), ("gemischt", "8")])
def test_spur_klick_holt_die_szene_ins_bild(lauf, seite, name, nr):
    """In beiden Arten gleich (fertig = video, gemischt = clips): ein Spurabschnitt holt seine Szene ins Bild,
    auch wenn sie schon laeuft."""
    seite.set_viewport_size({"width": 1400, "height": 600})
    _oeffnen(seite, lauf["url"][name])
    seite.evaluate("window.scrollTo(0, 0)")
    assert not seite.evaluate(_im_bild(nr))
    seite.click(f".spur span[data-nr='{nr}']")
    _warte(seite, f"document.querySelector('li.szene.laeuft').dataset.nr === '{nr}'")
    _warte(seite, _im_bild(nr))
    seite.evaluate("window.scrollTo(0, 0)")                           # laeuft schon, liegt aber ausser Sicht
    assert not seite.evaluate(_im_bild(nr))
    seite.click(f".spur span[data-nr='{nr}']")
    _warte(seite, _im_bild(nr))


def test_markierung_folgt_der_zeit_im_video(lauf, seite):
    _oeffnen(seite, lauf["url"]["fertig"])
    seite.evaluate("(() => { const v = document.getElementById('wb-player'); v.muted = true; v.currentTime = 15.2;"
                   " return v.play(); })()")
    _warte(seite, "document.querySelector('li.szene.laeuft').dataset.nr === '4'")
    assert seite.evaluate("document.querySelector('.spur span.laeuft').dataset.nr") == "4"


def test_szene_ohne_clip_wird_uebersprungen(lauf, seite):
    _oeffnen(seite, lauf["url"]["gemischt"])
    assert seite.is_disabled("button.sprung[data-nr='3']") and seite.is_enabled("button.sprung[data-nr='2']")
    seite.click("button.sprung[data-nr='2']")
    _warte(seite, "document.querySelector('li.szene.laeuft').dataset.nr === '2'")
    _bis_kurz_vor_ende(seite)
    _warte(seite, "document.querySelector('li.szene.laeuft').dataset.nr === '4'")
    assert probelauf.clip_name(probelauf.GEMISCHT, 4, 2) in _quelle(seite)


def test_spur_breite_nach_laenge(lauf, seite):
    _oeffnen(seite, lauf["url"]["fertig"])
    breiten = seite.evaluate("[...document.querySelectorAll('.spur span')].map(s => s.style.flexGrow)")
    assert breiten == ["4", "5", "6", "5"]


def test_sprungziel_in_der_adresse(lauf, seite):
    _oeffnen(seite, lauf["url"]["fertig"] + "#szene-4")
    _warte(seite, "Math.abs(document.getElementById('wb-player').currentTime - 15) < 0.5")
    assert _laeuft(seite) == "4" and seite.evaluate("document.getElementById('wb-player').paused")
    _oeffnen(seite, lauf["url"]["gemischt"] + "#szene-4")
    assert _laeuft(seite) == "4" and probelauf.clip_name(probelauf.GEMISCHT, 4, 2) in _quelle(seite)
    assert seite.evaluate("document.getElementById('wb-player').paused")


def test_abspielfehler_zeigt_hinweis(lauf, seite):
    """Der erste Clip fehlt (404 wie eine fehlende Datei): Hinweis sichtbar, weiter zum naechsten Clip."""
    seite.route(f"**/{probelauf.clip_name(probelauf.GEMISCHT, 1)}*", lambda r: r.fulfill(status=404, body=""))
    _oeffnen(seite, lauf["url"]["gemischt"])
    _warte(seite, "!document.querySelector('[data-abspielfehler]').hidden")
    _warte(seite, "document.querySelector('li.szene.laeuft').dataset.nr === '2'")
    assert probelauf.clip_name(probelauf.GEMISCHT, 2) in _quelle(seite)


def test_alle_clips_kaputt_hinweis_und_keine_schleife(lauf, seite):
    """Jeder Clip fehlt: der Hinweis steht, jeder Clip wird hoechstens einmal versucht, dann ist Ruhe."""
    abrufe = []
    muster = f"**/wb-{probelauf.GEMISCHT[:8]}-*.mp4*"
    seite.route(muster, lambda r: (abrufe.append(r.request.url), r.fulfill(status=404, body="")))
    _oeffnen(seite, lauf["url"]["gemischt"])
    _warte(seite, "!document.querySelector('[data-abspielfehler]').hidden")
    seite.wait_for_timeout(1500)                            # wait_for_timeout: Routen laufen nur waehrend Aufrufen
    zahl = len(abrufe)
    seite.wait_for_timeout(1500)
    assert len(abrufe) == zahl, "der Player versucht die Clips immer wieder"
    clips = seite.locator("li.szene[data-src]:not([data-src=''])").count()
    assert 0 < zahl <= clips
    assert seite.is_visible("[data-abspielfehler]")
    assert not [m for m in seite.konsole if "pageerror" in m]


def test_abspielfehler_verschwindet_wenn_es_wieder_laeuft(lauf, seite):
    seite.route(f"**/{probelauf.clip_name(probelauf.GEMISCHT, 1)}*", lambda r: r.fulfill(status=404, body=""))
    _oeffnen(seite, lauf["url"]["gemischt"])
    _warte(seite, "!document.querySelector('[data-abspielfehler]').hidden")
    seite.click("button.sprung[data-nr='2']")
    _warte(seite, "document.querySelector('[data-abspielfehler]').hidden")


# --- Zaehlung und Markierungen ------------------------------------------------------------------------

def _zahlen(page) -> dict:
    return page.evaluate("Object.fromEntries([...document.querySelectorAll('[data-zahl]')]"
                         ".map(s => [s.dataset.zahl, s.textContent]))")


def test_zaehlung_folgt_den_markierungen(lauf, seite):
    """Noch offen zaehlt nur, was wartet (Szenen 2, 3, 4 und die aufgegebene 6); fertige Szenen auf "So lassen"
    zaehlen nirgends, "wieder oeffnen" zaehlt als nochmal."""
    _oeffnen(seite, lauf["url"]["gemischt"])
    assert _zahlen(seite) == {"passt": "0", "nochmal": "0", "selbst": "0", "offen": "4"}
    seite.check("input[name='u-2'][value='passt']")
    seite.check("input[name='u-3'][value='nochmal']")
    assert _zahlen(seite) == {"passt": "1", "nochmal": "1", "selbst": "0", "offen": "2"}
    seite.click("#szene-4 details.selbst summary")
    seite.fill("textarea[name='t-4']", "Ich falte den Teig viermal.")
    assert _zahlen(seite) == {"passt": "1", "nochmal": "1", "selbst": "1", "offen": "1"}
    seite.fill("textarea[name='t-4']", "Ich falte den Teig dreimal, mit nassen Händen.\n")
    assert _zahlen(seite) == {"passt": "1", "nochmal": "1", "selbst": "0", "offen": "2"}
    seite.check("input[name='u-1'][value='nochmal']")                  # fertige Szene wieder oeffnen
    assert _zahlen(seite) == {"passt": "1", "nochmal": "2", "selbst": "0", "offen": "2"}
    seite.check("input[name='u-1'][value='offen']")                    # So lassen: zaehlt wieder nirgends
    assert _zahlen(seite) == {"passt": "1", "nochmal": "1", "selbst": "0", "offen": "2"}


def test_zaehlung_fertiges_video_nichts_offen(lauf, seite):
    _oeffnen(seite, lauf["url"]["fertig"])
    assert _zahlen(seite) == {"passt": "0", "nochmal": "0", "selbst": "0", "offen": "0"}
    seite.check("input[name='u-2'][value='nochmal']")
    assert _zahlen(seite) == {"passt": "0", "nochmal": "1", "selbst": "0", "offen": "0"}


def test_markierungen_ueberstehen_neuladen(lauf, seite):
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.check("input[name='u-2'][value='nochmal']")
    seite.fill("textarea[name='w-2']", "heller und ruhiger")
    seite.click("#szene-5 details.selbst summary")
    seite.fill("textarea[name='t-5']", "Dampf im Ofen macht die Kruste.")
    seite.reload()
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert seite.is_checked("input[name='u-2'][value='nochmal']")
    assert seite.input_value("textarea[name='w-2']") == "heller und ruhiger"
    assert seite.input_value("textarea[name='t-5']") == "Dampf im Ofen macht die Kruste."
    assert seite.evaluate("document.querySelector('#szene-5 details.selbst').open")
    assert _zahlen(seite)["nochmal"] == "1" and _zahlen(seite)["selbst"] == "1"
    _oeffnen(seite, lauf["url"]["gemischt"] + "?m=abgabe&n=2")                # erfolgreiche Abgabe: weg damit
    assert seite.evaluate(f"sessionStorage.getItem('{SPEICHER}{probelauf.GEMISCHT}')") is None
    assert seite.is_checked("input[name='u-2'][value='offen']")


def _marke(page, wo) -> str:
    return page.evaluate(f"document.querySelector(\"#wb-abgabe [name='v-{wo}']\").value")


def test_wiederherstellen_nur_was_die_seite_anbietet(lauf, seite):
    """Kein Radio, das die Seite fuer die Szene nicht mehr anbietet; nichts in eine Szene, die sich geaendert hat
    (andere Marke)."""
    _oeffnen(seite, lauf["url"]["gemischt"])
    from spaces.marketing.api.oberflaeche import werkbank_pruefen
    v1, v2, v4 = _marke(seite, 1), _marke(seite, 2), _marke(seite, 4)
    leer = werkbank_pruefen.text_marke("")
    alt = {"u-1": {"w": "passt", "v": v1},                  # fertige Szene bietet kein Passt an
           "u-2": {"w": "nochmal", "v": v2}, "w-2": {"w": "ruhiger", "v": v2, "ws": leer},
           "w-4": {"w": "ohne Wunschmarke", "v": v4},       # Wunsch ohne Marke des gezeigten Wunsches: nie
           "u-3": {"w": "passt", "v": "0" * 16}, "w-3": {"w": "alte Fassung", "v": "0" * 16},
           "t-4": {"w": "Alter Text.", "f": "1"},           # altes Format ohne Marke: nie eingesetzt
           "u-g": {"w": "passt", "v": ""}, "w-99": {"w": "weg", "v": ""},
           "ws-2": {"w": "0" * 16, "v": v2}}                # Marke des gezeigten Wunsches: nie aus dem Speicher
    seite.evaluate("([k, v]) => sessionStorage.setItem(k, JSON.stringify(v))", [SPEICHER + probelauf.GEMISCHT, alt])
    seite.reload()
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert seite.is_checked("input[name='u-1'][value='offen']")
    assert not seite.locator("input[name='u-1'][value='passt']").count()
    assert seite.is_checked("input[name='u-2'][value='nochmal']")
    assert seite.input_value("textarea[name='w-2']") == "ruhiger"
    assert seite.is_checked("input[name='u-3'][value='offen']") and seite.input_value("textarea[name='w-3']") == ""
    assert seite.input_value("textarea[name='t-4']") == "Ich falte den Teig dreimal, mit nassen Händen."
    assert seite.input_value("textarea[name='w-4']") == ""
    assert not seite.locator("input[name='u-g']").count() and not seite.locator("textarea[name='w-99']").count()
    assert not [m for m in seite.konsole if "pageerror" in m]
    assert seite.evaluate("document.querySelector(\"#wb-abgabe [name='ws-2']\").value") == leer
    gemerkt = seite.evaluate(f"JSON.parse(sessionStorage.getItem('{SPEICHER}{probelauf.GEMISCHT}'))")
    assert set(gemerkt) == {"u-2", "w-2"}                   # Veraltetes faellt beim Einsetzen aus dem Speicher


def _wunsch_setzen(lauf, aid: str, nr: int, wunsch: str) -> None:
    """Den gespeicherten Wunsch einer Szene im Probelauf aendern (wie ein Speichern aus einem anderen Tab)."""
    probe = lauf["app"].state.probe
    with probe.sperre:
        next(s for s in probe.werke[aid]["werk"]["szenen"] if s["nr"] == nr)["wunsch"] = wunsch


def _gemerkt(page, aid: str) -> dict:
    return page.evaluate(f"JSON.parse(sessionStorage.getItem('{SPEICHER}{aid}') || '{{}}')")


def test_wunsch_kommt_nur_zum_gezeigten_wunsch_zurueck(lauf, seite):
    """Geleert oder getippt, dann speichert jemand anderes einen anderen Wunsch: nach dem Neuladen steht der neue
    Wunsch im Feld, und der alte Eintrag ist aus dem Speicher (sonst loeschte das leere Feld den neuen Wunsch)."""
    g = probelauf.GEMISCHT
    _wunsch_setzen(lauf, g, 2, "etwas ruhiger")
    _oeffnen(seite, lauf["url"]["gemischt"])
    assert seite.input_value("textarea[name='w-2']") == "etwas ruhiger"
    seite.fill("textarea[name='w-2']", "")
    seite.fill("textarea[name='w-4']", "mit Mehl auf dem Brett")
    seite.fill("textarea[name='w-3']", "wärmer erzählen")             # hier aendert sich nichts: bleibt
    assert {"w-2", "w-3", "w-4"} <= set(_gemerkt(seite, g))
    _wunsch_setzen(lauf, g, 2, "lieber schneller")
    _wunsch_setzen(lauf, g, 4, "mit Nahaufnahme")
    seite.reload()
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert seite.input_value("textarea[name='w-2']") == "lieber schneller"
    assert seite.input_value("textarea[name='w-4']") == "mit Nahaufnahme"
    assert seite.input_value("textarea[name='w-3']") == "wärmer erzählen"
    gemerkt = _gemerkt(seite, g)
    assert "w-2" not in gemerkt and "w-4" not in gemerkt and gemerkt["w-3"]["w"] == "wärmer erzählen"


def test_wunsch_bleibt_wenn_sich_nichts_geaendert_hat(lauf, seite):
    g = probelauf.GEMISCHT
    _wunsch_setzen(lauf, g, 2, "etwas ruhiger")
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.fill("textarea[name='w-2']", "")
    seite.fill("textarea[name='w-4']", "mit Mehl auf dem Brett")
    seite.reload()
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert seite.input_value("textarea[name='w-2']") == ""
    assert seite.input_value("textarea[name='w-4']") == "mit Mehl auf dem Brett"
    gemerkt = _gemerkt(seite, g)
    assert gemerkt["w-2"]["w"] == "" and gemerkt["w-4"]["w"] == "mit Mehl auf dem Brett"


def test_fuss_verdeckt_das_feld_nicht(lauf, seite):
    """Breit klebt der Fuss unten: ein Feld weit unten, per Tastatur in den Blick geholt, liegt ueber ihm."""
    seite.set_viewport_size({"width": 1400, "height": 700})
    _oeffnen(seite, lauf["url"]["gemischt"])
    feld = "textarea[name='w-6']"
    # das Feld knapp ueber den unteren Fensterrand legen: im Fenster, aber hinter dem klebenden Fuss
    seite.evaluate(f"(() => {{ const r = document.querySelector(\"{feld}\").getBoundingClientRect();"
                   " window.scrollBy(0, r.bottom - window.innerHeight + 10); })()")
    lage = (f"(() => {{ const f = document.querySelector(\"{feld}\").getBoundingClientRect();"
            " const u = document.querySelector('.abgabe-fuss').getBoundingClientRect();"
            " return [f.top, f.bottom, u.top, window.innerHeight]; })()")
    oben, unten, fuss, hoehe = seite.evaluate(lage)
    assert oben < hoehe and unten > fuss, (oben, unten, fuss, hoehe)          # Ausgangslage: verdeckt
    seite.focus("input[name='u-6'][value='offen']")
    seite.keyboard.press("Tab")                                              # aus der Wahl ins Wunschfeld
    assert seite.evaluate(f"document.activeElement === document.querySelector(\"{feld}\")")
    seite.wait_for_timeout(100)
    oben, unten, fuss, hoehe = seite.evaluate(lage)
    assert 0 <= oben and unten <= fuss, (oben, unten, fuss, hoehe)


# --- Breite und Szenentitel (Stufe 2) ----------------------------------------------------------------

def test_video_nicht_hoeher_als_fenster_bei_2560(lauf, seite):
    """Ganz breit waechst das Video mit der Spalte, aber nie ueber das Fenster hinaus."""
    seite.set_viewport_size({"width": 2560, "height": 1440})
    _oeffnen(seite, lauf["url"]["fertig"])
    assert seite.locator(".pruefen .spieler video").bounding_box()["height"] <= 1440


def test_szenentitel_hoechstens_zwei_zeilen(lauf, seite, monkeypatch):
    """Ein Szenentitel mit 160 Zeichen (die Grenze der Seite) bricht hoechstens auf zwei Zeilen um. Der Probezustand
    gilt fuer das ganze Modul: monkeypatch stellt den alten Titel nach dem Test wieder her."""
    probe = lauf["app"].state.probe
    with probe.sperre:
        szene = probe.werke[probelauf.FERTIG]["werk"]["szenen"][0]
        monkeypatch.setitem(szene, "kurz", ("Der Ansatz braucht Mehl und Wasser " * 5)[:160])
    seite.set_viewport_size({"width": 1400, "height": 900})
    _oeffnen(seite, lauf["url"]["fertig"])
    knopf = seite.locator(".pruefen button.sprung").first
    zeile = float(knopf.evaluate("e => parseFloat(getComputedStyle(e).lineHeight)"))
    assert knopf.bounding_box()["height"] <= 2 * zeile + 12 + 1     # 2 Zeilen + 2x6px Polster
    assert knopf.bounding_box()["height"] >= 2 * zeile + 12 - 1     # und wirklich zwei, nicht weniger
    kurz = seite.locator(".pruefen button.sprung").nth(1)            # ein kurzer Titel bleibt eine Zeile
    assert kurz.bounding_box()["height"] <= max(44, zeile + 12) + 1


def test_nach_409_kommt_die_geaenderte_szene_nicht_zurueck(lauf, seite, monkeypatch):
    """Szene 2 aendert sich nach dem Laden (neuer Clip), Szene 3 wird abgelehnt (unveraendert): die Abgabe zeigt
    beides zum Kopieren; nach dem Neuladen steht die Markierung nur noch bei Szene 3."""
    monkeypatch.setenv(bestellen.SCHALTER_ENV, "an")
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.check("input[name='u-2'][value='passt']")
    seite.check("input[name='u-3'][value='passt']")
    probe = lauf["app"].state.probe
    with probe.sperre:
        probe.werke[probelauf.GEMISCHT]["werk"]["szenen"][1]["variante"] = 2
    gerufen = []
    monkeypatch.setattr(daten, "werk_urteil", lambda *werte: gerufen.append(werte) or False)
    with seite.expect_navigation():
        seite.click("button[value='abgabe']")
    inhalt = seite.content()
    assert "Diese Szene hat sich inzwischen geändert." in inhalt and "Inzwischen anders entschieden" in inhalt
    assert len(gerufen) == 1                                # nur Szene 3; Szene 2 ging gar nicht hinaus
    _oeffnen(seite, lauf["url"]["gemischt"])
    assert seite.is_checked("input[name='u-2'][value='offen']")
    assert seite.is_checked("input[name='u-3'][value='passt']")
    gemerkt = seite.evaluate(f"JSON.parse(sessionStorage.getItem('{SPEICHER}{probelauf.GEMISCHT}'))")
    assert set(gemerkt) == {"u-3"}


def test_doppelt_gedrueckt_schickt_einmal(lauf, seite, monkeypatch):
    monkeypatch.setenv(bestellen.SCHALTER_ENV, "an")
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.check("input[name='u-2'][value='passt']")
    posts = []
    seite.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
    lesen = daten.werk

    def langsam(*werte):
        time.sleep(1.0)                                     # die Antwort kommt spaet: Zeit fuer den zweiten Klick
        return lesen(*werte)
    monkeypatch.setattr(daten, "werk", langsam)
    # zwei Klicks im Abstand von 0,3 s: der erste ist dann unterwegs, die Seite steht noch
    seite.evaluate("(() => { const b = document.querySelector(\"button[value='abgabe']\"); b.click();"
                   " setTimeout(() => b.click(), 300); })()")
    seite.wait_for_timeout(4000)                            # beide Antworten (falls zwei) sind dann da; Ereignisse
    seite.wait_for_load_state("load")                       # kommen nur waehrend Playwright-Aufrufen an
    assert len(posts) == 1, posts
    assert "1 abgegeben." in seite.content()


def test_eingaben_ueberstehen_ablehnung_bis_zur_abgabe(lauf, seite, monkeypatch):
    """422 (Nochmal schreiben ohne Wunsch): nach dem Zurueck steht alles wieder da; erst die gelungene Abgabe
    leert den Speicher."""
    monkeypatch.setenv(bestellen.SCHALTER_ENV, "an")
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.check("input[name='u-6'][value='nochmal']")
    seite.check("input[name='u-2'][value='passt']")
    seite.click("#szene-5 details.selbst summary")
    seite.fill("textarea[name='t-5']", "Dampf im Ofen macht die Kruste.")
    with seite.expect_navigation():
        seite.click("button[value='abgabe']")
    assert "Schreib bitte auf" in seite.content()
    assert lauf["app"].state.probe.werke[probelauf.GEMISCHT]["werk"]["szenen"][1]["stand"] == "clip_wartet"
    seite.go_back()
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert seite.is_checked("input[name='u-6'][value='nochmal']")
    assert seite.is_checked("input[name='u-2'][value='passt']")
    assert seite.input_value("textarea[name='t-5']") == "Dampf im Ofen macht die Kruste."
    seite.fill("textarea[name='w-6']", "mit Quelle fuer die Zahl")
    with seite.expect_navigation():
        seite.click("button[value='abgabe']")
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert "3 abgegeben." in seite.content()                          # Meldung des Servers aus ?m=abgabe&n=3
    assert seite.url == lauf["url"]["gemischt"]                       # m/n danach aus der Adresse genommen
    assert seite.evaluate(f"sessionStorage.getItem('{SPEICHER}{probelauf.GEMISCHT}')") is None
    szenen = lauf["app"].state.probe.werke[probelauf.GEMISCHT]["werk"]["szenen"]
    assert szenen[1]["stand"] == "fertig" and szenen[4]["text_selbst_fassung"] == 2 and szenen[5]["aufgegeben"] is None


def test_markierungen_bleiben_nach_dem_abgeben(lauf, seite, monkeypatch):
    """Geleert wird einmal beim Ankommen nach der Abgabe; danach ist ?m=abgabe aus der Adresse, und was auf der
    Seite danach markiert wird, uebersteht Neuladen und das Zurueck nach einer abgelehnten zweiten Abgabe."""
    monkeypatch.setenv(bestellen.SCHALTER_ENV, "an")
    schluessel = SPEICHER + probelauf.GEMISCHT
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.check("input[name='u-2'][value='passt']")
    with seite.expect_navigation():
        seite.click("button[value='abgabe']")
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert "1 abgegeben." in seite.content() and seite.url == lauf["url"]["gemischt"]
    assert seite.evaluate(f"sessionStorage.getItem('{schluessel}')") is None
    seite.check("input[name='u-3'][value='passt']")
    seite.check("input[name='u-6'][value='nochmal']")                  # ohne Wunsch: die zweite Abgabe scheitert
    seite.reload()
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert seite.is_checked("input[name='u-3'][value='passt']")
    assert seite.is_checked("input[name='u-6'][value='nochmal']")
    with seite.expect_navigation():
        seite.click("button[value='abgabe']")
    assert "Schreib bitte auf" in seite.content()
    seite.go_back()
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert seite.is_checked("input[name='u-3'][value='passt']")
    assert seite.is_checked("input[name='u-6'][value='nochmal']")


def test_nach_der_abgabe_bleiben_hash_und_andere_angaben(lauf, seite):
    _oeffnen(seite, lauf["url"]["gemischt"] + "?x=1&m=abgabe&n=2#szene-4")
    assert seite.url == lauf["url"]["gemischt"] + "?x=1#szene-4"
    assert "2 abgegeben." in seite.content() and _laeuft(seite) == "4"


def test_markierungen_ueberstehen_das_speichern_der_wuensche(lauf, seite, monkeypatch):
    """"Wuensche speichern" schickt keine Markierungen: nach ?m=wuensche stehen Passt und eigener Text noch da,
    erst die gelungene Abgabe leert den Speicher. (Ein eigener Text im Formular fuehrt beim Wuensche-Speichern auf
    die Liste "nicht uebernommen" statt zurueck; deshalb steht er hier vorher nur im Speicher des Tabs.)"""
    monkeypatch.setenv(bestellen.SCHALTER_ENV, "an")
    _oeffnen(seite, lauf["url"]["gemischt"])
    schluessel = SPEICHER + probelauf.GEMISCHT
    seite.check("input[name='u-2'][value='passt']")
    seite.fill("textarea[name='w-3']", "kürzer und ruhiger")
    with seite.expect_navigation():
        seite.click("button[formaction$='/wuensche']")
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert "?m=wuensche" in seite.url
    szenen = lauf["app"].state.probe.werke[probelauf.GEMISCHT]["werk"]["szenen"]
    assert szenen[2]["wunsch"] == "kürzer und ruhiger" and szenen[1]["stand"] == "clip_wartet"
    assert seite.is_checked("input[name='u-2'][value='passt']")
    assert seite.input_value("textarea[name='w-3']") == "kürzer und ruhiger"
    gemerkt = seite.evaluate(f"JSON.parse(sessionStorage.getItem('{schluessel}'))")
    gemerkt["t-5"] = {"w": "Dampf im Ofen macht die Kruste.", "v": _marke(seite, 5)}
    seite.evaluate("([k, v]) => sessionStorage.setItem(k, JSON.stringify(v))", [schluessel, gemerkt])
    seite.reload()                                                     # weiter mit ?m=wuensche in der Adresse
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert "?m=wuensche" in seite.url and seite.is_checked("input[name='u-2'][value='passt']")
    assert seite.input_value("textarea[name='t-5']") == "Dampf im Ofen macht die Kruste."
    assert _zahlen(seite)["passt"] == "1" and _zahlen(seite)["selbst"] == "1"
    with seite.expect_navigation():
        seite.click("button[value='abgabe']")
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert "abgegeben." in seite.content() and "?m=" not in seite.url
    assert seite.evaluate(f"sessionStorage.getItem('{SPEICHER}{probelauf.GEMISCHT}')") is None
    assert seite.is_checked("input[name='u-2'][value='offen']") or not seite.locator("input[name='u-2']").count()
    szenen = lauf["app"].state.probe.werke[probelauf.GEMISCHT]["werk"]["szenen"]
    assert szenen[1]["stand"] == "fertig" and szenen[4]["text_selbst_fassung"] == 2


# --- Ruhe ohne Player und Inhaltsrichtlinie -------------------------------------------------------------

def test_ohne_player_bleibt_die_seite_ruhig(lauf, seite):
    _oeffnen(seite, lauf["url"]["texte"])
    assert seite.get_attribute(".pruefen", "data-modus") == "leer" and not seite.locator("#wb-player").count()
    assert seite.is_disabled("button.sprung[data-nr='1']") and seite.is_hidden("[data-lauf]")
    seite.check("input[name='u-1'][value='passt']")
    assert _zahlen(seite)["passt"] == "1"
    assert not [m for m in seite.konsole if "pageerror" in m]


def test_umlaute_anfuehrungszeichen_und_und_kommen_unverfaelscht_an(lauf, seite):
    _oeffnen(seite, lauf["url"]["gemischt"])
    assert probelauf.ANSCHNITT in seite.text_content("#szene-8")
    assert "Eine große Schüssel und ein Tuch reichen." in seite.text_content("#szene-2")
    assert "&amp;" in seite.content() and "&amp;amp;" not in seite.content()


# --- Uebersicht: Vorschau der Karten (Task 5) ------------------------------------------------------------

def _karte(aid: str) -> str:
    return f"a.karte[href$='/{aid}']"


def _vorschau(aid: str) -> str:
    """Ausdruck: das Vorschauvideo der Karte dieses Videos."""
    return f"document.querySelector(\"a.karte[href$='/{aid}'] .vorschau video\")"


def test_karte_spielt_beim_drueberfahren(lauf, seite):
    seite.goto(lauf["url"]["uebersicht"])
    v = _vorschau(probelauf.GEMISCHT)
    _warte(seite, f"{v}.readyState >= 2")                          # Quelle erst vom Skript, im Bild geladen
    assert seite.evaluate(f"{v}.getAttribute('src').startsWith({v}.dataset.src)")
    assert seite.evaluate(f"{v}.paused")
    seite.hover(_karte(probelauf.GEMISCHT))
    _warte(seite, f"!{v}.paused")
    seite.mouse.move(2, 2)                                          # weg von der Karte (Seitenleiste)
    _warte(seite, f"{v}.paused")
    assert not [m for m in seite.konsole if "pageerror" in m]


def test_karten_zeigen_vorschau_oder_platzhalter(lauf, seite):
    seite.goto(lauf["url"]["uebersicht"])
    assert seite.locator(f"{_karte(probelauf.FERTIG)} .vorschau video").count() == 1
    assert seite.locator(f"{_karte(probelauf.GEMISCHT)} .vorschau video").count() == 1
    platzhalter = seite.locator(f"{_karte(probelauf.TEXTE)} .vorschau .platzhalter")
    assert platzhalter.count() == 1 and "4 Texte warten auf dein Ja" in platzhalter.text_content()
    hoehen = seite.evaluate("[...document.querySelectorAll('.werkbank .karte .vorschau')]"
                            ".map(v => Math.round(v.getBoundingClientRect().height))")
    assert len(hoehen) == 3 and len(set(hoehen)) == 1 and hoehen[0] > 0   # gleiche Bildflaeche, auch ohne Bild


def test_klick_auf_die_vorschau_oeffnet_die_pruefseite(lauf, seite):
    seite.goto(lauf["url"]["uebersicht"])
    _warte(seite, f"{_vorschau(probelauf.FERTIG)}.readyState >= 1")
    with seite.expect_navigation():
        seite.click(f"{_karte(probelauf.FERTIG)} .vorschau")
    _warte(seite, "document.querySelector('.pruefen') && document.querySelector('.pruefen').dataset.bereit")
    assert seite.url == lauf["url"]["fertig"]


def test_keine_csp_verletzung(lauf, seite):
    """Auch beim Abspielen (Video und Clipfolge) und beim Vorschauen der Karten keine Verletzung."""
    for name in ("fertig", "gemischt", "texte", "uebersicht"):
        seite.goto(lauf["url"][name])
        seite.wait_for_load_state("load")
        if name in ("fertig", "gemischt"):
            _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
            seite.click("button.sprung[data-nr='2']")
            _warte(seite, "!document.getElementById('wb-player').paused"
                          " && document.getElementById('wb-player').currentTime > 0")
        elif name == "texte":
            _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
        else:
            seite.hover(_karte(probelauf.GEMISCHT))
            _warte(seite, f"!{_vorschau(probelauf.GEMISCHT)}.paused")
    assert not [m for m in seite.konsole if "Content Security Policy" in m or "pageerror" in m], seite.konsole
