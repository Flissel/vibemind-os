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

from spaces.marketing.api.oberflaeche import daten, werkbank_pruefen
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


# --- Eingaben merken (Wuensche je Szene, eigener Text) ------------------------------------------------------

def _marke(page, wo) -> str:
    return page.evaluate(f"document.querySelector(\"#wb-abgabe [name='v-{wo}']\").value")


def _gemerkt(page, aid: str) -> dict:
    return page.evaluate(f"JSON.parse(sessionStorage.getItem('{SPEICHER}{aid}') || '{{}}')")


def _entwurf_setzen(lauf, aid: str, nr: int, text: str | None) -> None:
    """Den gespeicherten Wunsch-Entwurf einer Szene im Probelauf aendern (wie ein Speichern aus einem anderen Tab)."""
    probe = lauf["app"].state.probe
    with probe.sperre:
        next(s for s in probe.werke[aid]["werk"]["szenen"] if s["nr"] == nr)["wunsch_entwurf"] = text


def _neu_laden(page) -> None:
    page.reload()
    _warte(page, "document.querySelector('.pruefen').dataset.bereit")


def test_eingaben_ueberstehen_neuladen(lauf, seite):
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.fill("textarea[name='w-2']", "heller und ruhiger")
    seite.click("#szene-5 details.selbst summary")
    seite.fill("textarea[name='t-5']", "Dampf im Ofen macht die Kruste.")
    _neu_laden(seite)
    assert seite.input_value("textarea[name='w-2']") == "heller und ruhiger"
    assert seite.input_value("textarea[name='t-5']") == "Dampf im Ofen macht die Kruste."
    assert seite.evaluate("document.querySelector('#szene-5 details.selbst').open")
    assert set(_gemerkt(seite, probelauf.GEMISCHT)) == {"w-2", "t-5"}
    _oeffnen(seite, lauf["url"]["gemischt"] + "?m=verbessern&n=2")          # gelungenes Verbessern: weg damit
    assert seite.evaluate(f"sessionStorage.getItem('{SPEICHER}{probelauf.GEMISCHT}')") is None
    assert seite.input_value("textarea[name='w-2']") == ""


def test_wiederherstellen_nur_was_die_seite_anbietet(lauf, seite):
    """Nichts in eine Szene, die sich geaendert hat (andere Marke), kein Wunsch ohne die Marke des gezeigten
    Entwurfs, kein Feld, das die Seite nicht anbietet, und nichts aus dem alten Format mit Urteilen (u-*)."""
    _oeffnen(seite, lauf["url"]["gemischt"])
    v2, v4, v6 = _marke(seite, 2), _marke(seite, 4), _marke(seite, 6)
    leer = werkbank_pruefen.text_marke("")
    alt = {"w-2": {"w": "ruhiger", "v": v2, "ws": leer},
           "w-4": {"w": "ohne Entwurfsmarke", "v": v4},    # Wunsch ohne Marke des gezeigten Entwurfs: nie
           "w-3": {"w": "alte Fassung", "v": "0" * 16, "ws": leer},
           "t-4": {"w": "Alter Text.", "f": "1"},           # altes Format ohne Marke: nie eingesetzt
           "t-6": {"w": "Kein Feld dafür.", "v": v6},      # aufgegeben: die Seite bietet keinen eigenen Text an
           "u-2": {"w": "passt", "v": v2}, "w-99": {"w": "weg", "v": ""},
           "ws-2": {"w": "0" * 16, "v": v2}}                # Marke des gezeigten Entwurfs: nie aus dem Speicher
    seite.evaluate("([k, v]) => sessionStorage.setItem(k, JSON.stringify(v))", [SPEICHER + probelauf.GEMISCHT, alt])
    _neu_laden(seite)
    assert seite.input_value("textarea[name='w-2']") == "ruhiger"
    assert seite.input_value("textarea[name='w-3']") == "" and seite.input_value("textarea[name='w-4']") == ""
    assert seite.input_value("textarea[name='t-4']") == "Ich falte den Teig dreimal, mit nassen Händen."
    assert not seite.locator("textarea[name='t-6']").count() and not seite.locator("input[type=radio]").count()
    assert not [m for m in seite.konsole if "pageerror" in m]
    assert seite.evaluate("document.querySelector(\"#wb-abgabe [name='ws-2']\").value") == leer
    assert set(_gemerkt(seite, probelauf.GEMISCHT)) == {"w-2"}      # Veraltetes faellt beim Einsetzen heraus


def test_geleertes_faellt_bei_anderem_entwurf_heraus_getipptes_bleibt(lauf, seite):
    """Dann speichert jemand anderes einen anderen Entwurf. Geleert: nach dem Neuladen steht der neue Entwurf im Feld,
    und der alte Eintrag ist aus dem Speicher (sonst loeschte das leere Feld den neuen Entwurf). Getippt: der Text
    kommt mit der Marke von damals zurueck, der neue Entwurf steht daneben."""
    g = probelauf.GEMISCHT
    _entwurf_setzen(lauf, g, 2, "etwas ruhiger")
    _oeffnen(seite, lauf["url"]["gemischt"])
    assert seite.input_value("textarea[name='w-2']") == "etwas ruhiger"
    seite.fill("textarea[name='w-2']", "")
    seite.fill("textarea[name='w-4']", "mit Mehl auf dem Brett")
    seite.fill("textarea[name='w-3']", "wärmer erzählen")             # hier aendert sich nichts: bleibt
    assert {"w-2", "w-3", "w-4"} <= set(_gemerkt(seite, g))
    _entwurf_setzen(lauf, g, 2, "lieber schneller")
    _entwurf_setzen(lauf, g, 4, "mit Nahaufnahme")
    _neu_laden(seite)
    assert seite.input_value("textarea[name='w-2']") == "lieber schneller"
    assert seite.input_value("textarea[name='w-4']") == "mit Mehl auf dem Brett"
    assert seite.input_value("[name='ws-4']") == werkbank_pruefen.text_marke("")
    assert "„mit Nahaufnahme“" in seite.text_content("#szene-4 [data-neu-gespeichert]")
    assert seite.input_value("textarea[name='w-3']") == "wärmer erzählen"
    gemerkt = _gemerkt(seite, g)
    assert "w-2" not in gemerkt and gemerkt["w-4"]["w"] == "mit Mehl auf dem Brett"
    assert gemerkt["w-3"]["w"] == "wärmer erzählen"


def test_wunsch_bleibt_wenn_sich_nichts_geaendert_hat(lauf, seite):
    g = probelauf.GEMISCHT
    _entwurf_setzen(lauf, g, 2, "etwas ruhiger")
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.fill("textarea[name='w-2']", "")
    seite.fill("textarea[name='w-4']", "mit Mehl auf dem Brett")
    _neu_laden(seite)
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
    seite.focus("#szene-6 details.mehr summary")
    seite.keyboard.press("Tab")                                              # aus der Szene ins Wunschfeld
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


def _probe_szene(lauf, aid: str, nr: int) -> dict:
    return next(s for s in lauf["app"].state.probe.werke[aid]["werk"]["szenen"] if s["nr"] == nr)


def _verbessern(page) -> None:
    with page.expect_navigation():
        page.click("button[value='verbessern']")


def test_nach_409_kommt_die_geaenderte_szene_nicht_zurueck(lauf, seite, monkeypatch):
    """Szene 4 bekommt nach dem Laden eine neue Textfassung, der eigene Text zu Szene 3 wird abgelehnt: die Antwort
    zeigt beides zum Kopieren; nach dem Neuladen steht nur der Text zu Szene 3 wieder im Feld."""
    g = probelauf.GEMISCHT
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.click("#szene-3 details.selbst summary")
    seite.fill("textarea[name='t-3']", "Warme Küche, schneller Teig.")
    seite.click("#szene-4 details.selbst summary")
    seite.fill("textarea[name='t-4']", "Dreimal falten, nasse Hände.")
    probe = lauf["app"].state.probe
    with probe.sperre:
        _probe_szene(lauf, g, 4).update({"fassung": 3, "sprechtext": "Neu vom Agenten.", "text_selbst_fassung": None})
    gerufen = []
    monkeypatch.setattr(daten, "werk_text_selbst", lambda *werte: gerufen.append(werte) or False)
    _verbessern(seite)
    inhalt = seite.content()
    assert "Diese Szene hat sich inzwischen geändert." in inhalt and "Inzwischen anders entschieden" in inhalt
    assert [w[2] for w in gerufen] == [3]                    # nur Szene 3; Szene 4 ging gar nicht hinaus
    _oeffnen(seite, lauf["url"]["gemischt"])
    assert seite.input_value("textarea[name='t-3']") == "Warme Küche, schneller Teig."
    assert seite.input_value("textarea[name='t-4']") == "Neu vom Agenten."
    assert set(_gemerkt(seite, g)) == {"t-3"}


def test_doppelt_gedrueckt_schickt_einmal(lauf, seite, monkeypatch):
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.fill("textarea[name='w-2']", "ruhiger")
    posts = []
    seite.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
    lesen = daten.werk

    def langsam(*werte):
        time.sleep(1.0)                                     # die Antwort kommt spaet: Zeit fuer den zweiten Klick
        return lesen(*werte)
    monkeypatch.setattr(daten, "werk", langsam)
    # zwei Klicks im Abstand von 0,3 s: der erste ist dann unterwegs, die Seite steht noch
    seite.evaluate("(() => { const b = document.querySelector(\"button[value='verbessern']\"); b.click();"
                   " setTimeout(() => b.click(), 300); })()")
    seite.wait_for_timeout(4000)                            # beide Antworten (falls zwei) sind dann da; Ereignisse
    seite.wait_for_load_state("load")                       # kommen nur waehrend Playwright-Aufrufen an
    assert len(posts) == 1, posts
    assert "1 Szene wird neu gebaut." in seite.content()


def test_eingaben_ueberstehen_ablehnung_bis_zum_verbessern(lauf, seite):
    """422 (eigener Text und Wunsch in derselben Szene): nach dem Zurueck steht alles wieder da; erst das gelungene
    Verbessern leert den Speicher."""
    g = probelauf.GEMISCHT
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.fill("textarea[name='w-2']", "ruhiger sprechen")
    seite.click("#szene-5 details.selbst summary")
    seite.fill("textarea[name='t-5']", "Dampf im Ofen macht die Kruste.")
    seite.fill("textarea[name='w-5']", "kürzer")
    _verbessern(seite)
    assert "Szene 5: entweder eigener Text oder Wunsch" in seite.content()
    assert _probe_szene(lauf, g, 2)["stand"] == "clip_wartet" and _probe_szene(lauf, g, 2)["wunsch_entwurf"] is None
    seite.go_back()
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert seite.input_value("textarea[name='w-2']") == "ruhiger sprechen"
    assert seite.input_value("textarea[name='t-5']") == "Dampf im Ofen macht die Kruste."
    assert seite.input_value("textarea[name='w-5']") == "kürzer"
    seite.fill("textarea[name='w-5']", "")
    _verbessern(seite)
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert "2 Szenen werden neu gebaut." in seite.content()           # Meldung des Servers aus ?m=verbessern&n=2
    assert seite.url == lauf["url"]["gemischt"]                       # m/n danach aus der Adresse genommen
    assert seite.evaluate(f"sessionStorage.getItem('{SPEICHER}{g}')") is None
    zwei, fuenf = _probe_szene(lauf, g, 2), _probe_szene(lauf, g, 5)
    assert zwei["stand"] == "geplant" and zwei["wunsch"] == "ruhiger sprechen" and zwei["wunsch_entwurf"] is None
    assert fuenf["text_selbst_fassung"] == 2 and fuenf["sprechtext"] == "Dampf im Ofen macht die Kruste."


def test_eingaben_ueberstehen_den_verbindungsabbruch(lauf, seite, monkeypatch):
    """503 (Verbindung weg): die Antwort zeigt den Wunsch zum Kopieren, und nach dem Zurueck steht er noch im Feld."""
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.fill("textarea[name='w-3']", "mit einem Thermometer")

    def weg(*werte):
        raise daten.DatenFehler("nicht_erreichbar")
    monkeypatch.setattr(daten, "werk_wunsch_entwurf", weg)
    _verbessern(seite)
    inhalt = seite.content()
    assert "Die Verbindung ist abgebrochen" in inhalt and ">mit einem Thermometer</textarea>" in inhalt
    seite.go_back()
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert seite.input_value("textarea[name='w-3']") == "mit einem Thermometer"


def test_eingaben_bleiben_nach_dem_verbessern(lauf, seite):
    """Geleert wird einmal beim Ankommen nach dem Verbessern; danach ist ?m=verbessern aus der Adresse, und was danach
    eingegeben wird, uebersteht Neuladen und das Zurueck nach einer abgelehnten zweiten Runde."""
    schluessel = SPEICHER + probelauf.GEMISCHT
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.fill("textarea[name='w-2']", "ruhiger")
    _verbessern(seite)
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert "1 Szene wird neu gebaut." in seite.content() and seite.url == lauf["url"]["gemischt"]
    assert seite.evaluate(f"sessionStorage.getItem('{schluessel}')") is None
    seite.fill("textarea[name='w-3']", "kürzer")
    seite.click("#szene-3 details.selbst summary")
    seite.fill("textarea[name='t-3']", "Warme Küche, schneller Teig.")   # mit Wunsch: die zweite Runde scheitert
    _neu_laden(seite)
    assert seite.input_value("textarea[name='w-3']") == "kürzer"
    assert seite.input_value("textarea[name='t-3']") == "Warme Küche, schneller Teig."
    _verbessern(seite)
    assert "Szene 3: entweder eigener Text oder Wunsch" in seite.content()
    seite.go_back()
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert seite.input_value("textarea[name='w-3']") == "kürzer"
    assert seite.input_value("textarea[name='t-3']") == "Warme Küche, schneller Teig."


def test_nach_dem_verbessern_bleiben_hash_und_andere_angaben(lauf, seite):
    _oeffnen(seite, lauf["url"]["gemischt"] + "?x=1&m=verbessern&n=2#szene-4")
    assert seite.url == lauf["url"]["gemischt"] + "?x=1#szene-4"
    assert "2 Szenen werden neu gebaut." in seite.content() and _laeuft(seite) == "4"


def test_eingaben_ueberstehen_das_speichern_der_wuensche(lauf, seite):
    """"Wuensche speichern" speichert die Entwuerfe (die Seite zeigt sie danach selbst) und laesst einen eigenen Text
    gemerkt; erst das gelungene Verbessern leert den Speicher. (Ein eigener Text im Formular fuehrt beim Speichern
    auf die Liste "nicht uebernommen"; deshalb steht er hier vorher nur im Speicher des Tabs.)"""
    g = probelauf.GEMISCHT
    schluessel = SPEICHER + g
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.fill("textarea[name='w-3']", "kürzer und ruhiger")
    with seite.expect_navigation():
        seite.click("button[formaction$='/wuensche']")
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert "?m=wuensche" in seite.url and "Wünsche gespeichert." in seite.content()
    assert _probe_szene(lauf, g, 3)["wunsch_entwurf"] == "kürzer und ruhiger"
    assert _probe_szene(lauf, g, 3)["stand"] == "text_wartet"                 # gespeichert loest nichts aus
    assert seite.input_value("textarea[name='w-3']") == "kürzer und ruhiger"   # vom Server, nicht aus dem Speicher
    assert "w-3" not in _gemerkt(seite, g)
    gemerkt = _gemerkt(seite, g)
    gemerkt["t-5"] = {"w": "Dampf im Ofen macht die Kruste.", "v": _marke(seite, 5)}
    seite.evaluate("([k, v]) => sessionStorage.setItem(k, JSON.stringify(v))", [schluessel, gemerkt])
    _neu_laden(seite)                                                        # weiter mit ?m=wuensche in der Adresse
    assert "?m=wuensche" in seite.url
    assert seite.input_value("textarea[name='t-5']") == "Dampf im Ofen macht die Kruste."
    _verbessern(seite)
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert "2 Szenen werden neu gebaut." in seite.content() and "?m=" not in seite.url
    assert seite.evaluate(f"sessionStorage.getItem('{schluessel}')") is None
    drei, fuenf = _probe_szene(lauf, g, 3), _probe_szene(lauf, g, 5)
    assert drei["stand"] == "geplant" and drei["wunsch"] == "kürzer und ruhiger" and fuenf["text_selbst_fassung"] == 2


def test_nur_ton_neu_doppelt_gedrueckt_schickt_einmal(lauf, seite, monkeypatch):
    """Nur Ton neu (15.12.): zwei schnelle Klicks schicken ein Formular; die Szene spricht neu, ihr Text bleibt."""
    _oeffnen(seite, lauf["url"]["fertig"])
    knopf = "#szene-2 button[form='wb-ton-2']"
    assert seite.locator(knopf).count() == 1 and "bezahlter" in seite.inner_text("#szene-2 .ton-neu")
    text = _probe_szene(lauf, probelauf.FERTIG, 2)["sprechtext"]
    posts = []
    seite.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
    lesen = daten.werk

    def langsam(*werte):
        time.sleep(1.0)                                     # die Antwort kommt spaet: Zeit fuer den zweiten Klick
        return lesen(*werte)
    monkeypatch.setattr(daten, "werk", langsam)
    seite.evaluate("(() => { const b = document.querySelector(\"" + knopf + "\"); b.click();"
                   " setTimeout(() => b.click(), 300); })()")
    seite.wait_for_timeout(4000)
    seite.wait_for_load_state("load")
    assert len(posts) == 1 and posts[0].endswith("/szene/2/ton-neu"), posts
    assert "Die Szene wird neu gesprochen." in seite.content()
    zwei = _probe_szene(lauf, probelauf.FERTIG, 2)
    assert zwei["stand"] == "text_ok" and zwei["sprechtext"] == text and not zwei.get("wunsch")
    assert seite.locator(knopf).count() == 0


# --- Stimmwahl: Zuruecksetzen auch ohne gemeldete Namen (Brief 9, Nacharbeit N1) ------------------------------------
# Ausgetragene Stimme oder API neu gestartet und Arbeiter aus: die Liste meldet hoechstens einen Namen, die Wahl steht
# aber noch. Die Auswahl muss dann da sein, den gesetzten Namen als nicht eingetragen zeigen und Zuruecksetzen erlauben.

def _stimmwahl(lauf, aid: str, namen: list[str], werk: str | None) -> None:
    lauf["app"].state.probe.werke[aid]["stimmwahl"] = {"namen": namen, "werk": werk, "da": True}


def _gewaehlt(page, auswahl: str) -> str:
    return page.evaluate(f"(() => {{ const s = document.querySelector(\"{auswahl}\");"
                         f" return s.options[s.selectedIndex].textContent; }})()")


@pytest.mark.parametrize("namen", [[], ["standard"]])
def test_stimme_ausgetragen_im_kopf_zuruecksetzen(lauf, seite, namen):
    _stimmwahl(lauf, probelauf.FERTIG, namen, "eigene-x")
    _oeffnen(seite, lauf["url"]["fertig"])
    auswahl = "#wb-stimme select[name='name']"
    assert seite.is_visible(auswahl) and _gewaehlt(seite, auswahl) == "eigene-x (nicht eingetragen)"
    assert _gewaehlt(seite, "select[form='wb-stimme-2']") == "wie das Video"
    posts = []
    seite.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
    seite.select_option(auswahl, "")
    with seite.expect_navigation():
        seite.click("#wb-stimme button[type='submit']")
    assert len(posts) == 1 and posts[0].endswith(f"/{probelauf.FERTIG}/stimme"), posts
    assert "Stimme gespeichert." in seite.content()
    assert lauf["app"].state.probe.werke[probelauf.FERTIG]["stimmwahl"]["werk"] is None
    assert seite.locator("#wb-stimme").count() == 0                     # keine Wahl mehr, hoechstens ein Name


def test_stimme_ausgetragen_an_der_szene_zuruecksetzen(lauf, seite):
    """Szene 1: ihr Rumpf steht beim Laden im Kasten unter dem Video (Brief 8), die Auswahl ist sichtbar."""
    _stimmwahl(lauf, probelauf.FERTIG, [], None)
    _probe_szene(lauf, probelauf.FERTIG, 1)["stimme_wahl"] = "eigene-x"
    _oeffnen(seite, lauf["url"]["fertig"])
    auswahl = "select[form='wb-stimme-1']"
    assert seite.is_visible(auswahl) and _gewaehlt(seite, auswahl) == "eigene-x (nicht eingetragen)"
    assert _gewaehlt(seite, "#wb-stimme select[name='name']") == "wie Firma"
    seite.select_option(auswahl, "")
    with seite.expect_navigation():
        seite.click("button[form='wb-stimme-1']")
    assert "Stimme gespeichert." in seite.content()
    eins = _probe_szene(lauf, probelauf.FERTIG, 1)
    assert eins.get("stimme_wahl") is None and eins["stand"] == "fertig"        # nichts gesprochen
    assert seite.locator("select[form='wb-stimme-1']").count() == 0


def test_stimme_ausgetragen_nicht_neu_setzen(lauf, seite):
    """Die gesetzte, nicht gemeldete Stimme laesst sich nicht erneut setzen; ein gemeldeter Name geht."""
    _stimmwahl(lauf, probelauf.FERTIG, ["standard"], "eigene-x")
    _oeffnen(seite, lauf["url"]["fertig"])
    with seite.expect_navigation():
        seite.click("#wb-stimme button[type='submit']")             # unveraendert: eigene-x (nicht eingetragen)
    assert "Stimme gespeichert." not in seite.content()
    assert lauf["app"].state.probe.werke[probelauf.FERTIG]["stimmwahl"]["werk"] == "eigene-x"
    seite.select_option("#wb-stimme select[name='name']", "standard")
    with seite.expect_navigation():
        seite.click("#wb-stimme button[type='submit']")
    assert "Stimme gespeichert." in seite.content()
    assert lauf["app"].state.probe.werke[probelauf.FERTIG]["stimmwahl"]["werk"] == "standard"

# --- Kasten der laufenden Szene unter dem Video (Brief 8) ------------------------------------------------------
# Probelauf fertig: vier Szenen, Beginn 0, 4, 9 und 15 s, Video 20 s, alle fertig und noch offen (Wunschfeld, Nur Ton
# neu). Der Kasten zeigt den verschobenen Rumpf der Szene; die Liste rechts behaelt den Kopf zum Springen.

_KASTEN = "(document.querySelector('#wb-kasten .kasten-rumpf') || {dataset: {}}).dataset.nr"   # Szene im Kasten


def _kasten(page) -> str:
    """Nummer der Szene, deren Rumpf gerade im Kasten steht ('' ohne)."""
    return page.evaluate(f"{_KASTEN} || ''")


def _kasten_kopf(page) -> str:
    return page.text_content("#wb-kasten [data-kasten-kopf]") or ""


def _abspielen_ab(page, sekunden: float) -> None:
    page.evaluate(f"(() => {{ const v = document.getElementById('wb-player'); v.muted = true;"
                  f" v.currentTime = {sekunden}; return v.play(); }})()")


def test_kasten_zeigt_die_szene_zur_videozeit(lauf, seite):
    _oeffnen(seite, lauf["url"]["fertig"])
    assert seite.is_visible("#wb-kasten") and seite.is_visible("#wb-kasten h2")
    assert _kasten(seite) == "1" and _kasten_kopf(seite) == "Szene 1 von 4 · 0:00–0:04"
    assert seite.get_attribute("#wb-kasten [data-kasten-kopf]", "aria-live") == "polite"
    _abspielen_ab(seite, 9.5)
    _warte(seite, f"{_KASTEN} === '3'")
    assert _kasten_kopf(seite) == "Szene 3 von 4 · 0:09–0:15" and _laeuft(seite) == "3"
    kasten = seite.locator("#wb-kasten")
    assert "Zwölf Stunden Ruhe" in kasten.inner_text()
    assert kasten.locator("textarea[name='w-3']").is_visible()
    assert kasten.locator("button[form='wb-ton-3']").is_visible() and "bezahlter" in kasten.inner_text()
    # Die Liste rechts zeigt nur noch die Koepfe; der Rumpf von Szene 1 steht wieder in seinem li, verborgen
    assert seite.locator("#szene-3 .kasten-rumpf").count() == 0 and seite.is_visible("#szene-3 button.sprung")
    assert seite.locator("#szene-1 .kasten-rumpf").count() == 1 and seite.is_hidden("#szene-1 .kasten-rumpf")
    # Verschobene Felder gehoeren weiter zum grossen Formular, die kleinen behalten ihr eigenes
    assert seite.evaluate("document.querySelector(\"#wb-kasten textarea[name='w-3']\").form.id") == "wb-abgabe"
    assert seite.evaluate("document.querySelector(\"#wb-kasten [name='v-3']\").form.id") == "wb-abgabe"
    assert seite.evaluate("document.querySelector(\"#wb-kasten button[form='wb-ton-3']\").form.id") == "wb-ton-3"
    assert not [m for m in seite.konsole if "pageerror" in m]


def test_kasten_folgt_dem_klick_in_der_liste(lauf, seite):
    _oeffnen(seite, lauf["url"]["fertig"])
    seite.click("button.sprung[data-nr='4']")
    _warte(seite, "Math.abs(document.getElementById('wb-player').currentTime - 15) < 0.5")
    _warte(seite, f"{_KASTEN} === '4'")
    assert _kasten_kopf(seite) == "Szene 4 von 4 · 0:15–0:20"
    # Tastatur: Enter und Leertaste auf einem Eintrag der Liste
    seite.focus("button.sprung[data-nr='2']")
    seite.keyboard.press("Enter")
    _warte(seite, f"{_KASTEN} === '2'")
    assert abs(seite.evaluate("document.getElementById('wb-player').currentTime") - 4.0) < 0.6
    seite.focus("button.sprung[data-nr='3']")
    seite.keyboard.press("Space")
    _warte(seite, f"{_KASTEN} === '3'")


def test_kasten_bleibt_stehen_wenn_das_video_pausiert(lauf, seite):
    _oeffnen(seite, lauf["url"]["fertig"])
    _abspielen_ab(seite, 4.5)
    _warte(seite, f"{_KASTEN} === '2'")
    seite.evaluate("document.getElementById('wb-player').pause()")
    _warte(seite, "document.getElementById('wb-player').paused")
    seite.evaluate("document.getElementById('wb-player').currentTime = 15.5")     # Szene 4, das Video steht
    _warte(seite, "document.querySelector('li.szene.laeuft').dataset.nr === '4'")  # die Liste zeigt, wo es steht
    seite.wait_for_timeout(800)
    assert _kasten(seite) == "2" and _kasten_kopf(seite).startswith("Szene 2 von 4")
    seite.evaluate("(() => { const v = document.getElementById('wb-player'); v.muted = true; return v.play(); })()")
    _warte(seite, f"{_KASTEN} === '4'")   # spielt: folgt wieder


def test_kasten_wechselt_nicht_mit_fokus_im_formular(lauf, seite):
    """Fokus und Tippen im Kasten: das Video laeuft weiter in eine andere Szene, der Kasten bleibt, nichts geht
    verloren. Erst ohne Fokus folgt er; der Text bleibt im Feld (jetzt verborgen in seinem li) und im Speicher."""
    _oeffnen(seite, lauf["url"]["fertig"])
    _abspielen_ab(seite, 4.5)
    _warte(seite, f"{_KASTEN} === '2'")
    feld = "#wb-kasten textarea[name='w-2']"
    seite.focus(feld)
    seite.keyboard.type("lieber ruhiger")
    seite.evaluate("document.getElementById('wb-player').currentTime = 15.5")
    _warte(seite, "document.querySelector('li.szene.laeuft').dataset.nr === '4'")
    seite.wait_for_timeout(800)
    assert not seite.evaluate("document.getElementById('wb-player').paused")
    assert _kasten(seite) == "2" and seite.evaluate(f"document.activeElement === document.querySelector(\"{feld}\")")
    assert seite.input_value(feld) == "lieber ruhiger"
    seite.evaluate("document.activeElement.blur()")
    _warte(seite, f"{_KASTEN} === '4'")
    assert seite.input_value("#szene-2 textarea[name='w-2']") == "lieber ruhiger"
    assert _gemerkt(seite, probelauf.FERTIG)["w-2"]["w"] == "lieber ruhiger"


def test_kasten_eingabe_geht_mit_verbessern_hinaus(lauf, seite):
    """Ein Wunsch, im Kasten getippt, zaehlt zum grossen Formular: Verbessern nimmt ihn mit."""
    _oeffnen(seite, lauf["url"]["fertig"] + "#szene-3")
    _warte(seite, f"{_KASTEN} === '3'")
    seite.fill("#wb-kasten textarea[name='w-3']", "mit Nahaufnahme")
    _verbessern(seite)
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert "1 Szene wird neu gebaut." in seite.content()
    drei = _probe_szene(lauf, probelauf.FERTIG, 3)
    assert drei["stand"] == "geplant" and drei["wunsch"] == "mit Nahaufnahme"


# Marke "Wunsch notiert" (Brief 8b): eine noch nicht geschickte Eingabe ist im Kopf ihrer Szene zu sehen, auch wenn
# der Kasten schon eine andere Szene zeigt.

def _notiert(page, nr: str) -> bool:
    return page.is_visible(f"#szene-{nr} .szene-kopf [data-notiert]")


def test_notiert_wunsch_tippen_springen_leeren(lauf, seite):
    _oeffnen(seite, lauf["url"]["fertig"])
    _warte(seite, f"{_KASTEN} === '1'")
    assert not any(_notiert(seite, nr) for nr in ("1", "2", "3", "4"))
    seite.focus("#wb-kasten textarea[name='w-1']")
    seite.keyboard.type("heller")
    assert _notiert(seite, "1") and not _notiert(seite, "2")
    seite.click("button.sprung[data-nr='3']")                       # springen: Szene 1 steht nicht mehr im Kasten
    _warte(seite, f"{_KASTEN} === '3'")
    assert _notiert(seite, "1") and not _notiert(seite, "3")
    assert seite.text_content("#szene-1 [data-notiert]") == "Wunsch notiert"   # Text, nicht nur Farbe
    assert seite.input_value("#szene-1 textarea[name='w-1']") == "heller"
    seite.click("button.sprung[data-nr='1']")
    _warte(seite, f"{_KASTEN} === '1'")
    seite.fill("#wb-kasten textarea[name='w-1']", "")               # leeren: wieder der Anfangswert
    assert not _notiert(seite, "1")
    assert not [m for m in seite.konsole if "pageerror" in m]


def test_notiert_eigener_text_bis_er_wieder_gleicht(lauf, seite):
    _oeffnen(seite, lauf["url"]["fertig"] + "#szene-2")
    _warte(seite, f"{_KASTEN} === '2'")
    feld = "#wb-kasten textarea[name='t-2']"
    seite.click("#wb-kasten details.selbst summary")
    alt = seite.input_value(feld)
    seite.fill(feld, alt + " Und noch ein Satz.")
    assert _notiert(seite, "2")
    seite.fill(feld, alt + "  ")                                     # nur Leerraum am Rand: gleicht wieder
    assert not _notiert(seite, "2")


def test_notiert_steht_nach_dem_neuladen(lauf, seite):
    _oeffnen(seite, lauf["url"]["fertig"] + "#szene-2")
    _warte(seite, f"{_KASTEN} === '2'")
    seite.fill("#wb-kasten textarea[name='w-2']", "lieber ruhiger")
    seite.goto(lauf["url"]["fertig"])                                # neu laden, ohne Sprungziel: Kasten bei 1
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    _warte(seite, f"{_KASTEN} === '1'")
    assert seite.input_value("#szene-2 textarea[name='w-2']") == "lieber ruhiger"
    assert _notiert(seite, "2") and not _notiert(seite, "1")
    _oeffnen(seite, lauf["url"]["fertig"] + "?m=verbessern&n=1")    # gelungenes Verbessern leert: Marke weg
    assert not any(_notiert(seite, nr) for nr in ("1", "2", "3", "4"))


def test_notiert_ohne_skript_nicht_zu_sehen(lauf):
    lauf["app"].state.probe.zuruecksetzen()
    kontext = lauf["browser"].new_context(viewport={"width": 1400, "height": 900}, java_script_enabled=False)
    try:
        page = kontext.new_page()
        page.goto(lauf["url"]["fertig"])
        assert page.locator("[data-notiert]").count() == 4
        assert all(page.is_hidden(f"#szene-{nr} [data-notiert]") for nr in ("1", "2", "3", "4"))
    finally:
        kontext.close()


def _gespeichert(page, nr: str) -> bool:
    return page.is_visible(f"#szene-{nr} .szene-kopf [data-gespeichert]")


def test_gespeichert_chip_beim_laden_und_nach_dem_sprung(lauf, seite):
    """Ein gespeicherter Wunsch zeigt seinen Chip schon beim Laden, auch wenn der Kasten eine andere Szene zeigt und
    nach einem Sprung. Aendert man ihn, steht auch "Wunsch notiert" da; beide sind unabhaengig."""
    _entwurf_setzen(lauf, probelauf.FERTIG, 2, "heller")
    _oeffnen(seite, lauf["url"]["fertig"])
    _warte(seite, f"{_KASTEN} === '1'")
    assert _gespeichert(seite, "2") and not _notiert(seite, "2")
    assert seite.text_content("#szene-2 [data-gespeichert]") == "Wunsch gespeichert"
    assert not any(_gespeichert(seite, nr) for nr in ("1", "3", "4"))
    seite.click("button.sprung[data-nr='4']")
    _warte(seite, f"{_KASTEN} === '4'")
    assert _gespeichert(seite, "2")
    seite.click("button.sprung[data-nr='2']")
    _warte(seite, f"{_KASTEN} === '2'")
    seite.fill("#wb-kasten textarea[name='w-2']", "heller und ruhiger")
    assert _gespeichert(seite, "2") and _notiert(seite, "2")
    assert not [m for m in seite.konsole if "pageerror" in m]


def test_gespeichert_chip_ohne_skript_sichtbar(lauf):
    lauf["app"].state.probe.zuruecksetzen()
    _entwurf_setzen(lauf, probelauf.FERTIG, 3, "mit Nahaufnahme")
    kontext = lauf["browser"].new_context(viewport={"width": 1400, "height": 900}, java_script_enabled=False)
    try:
        page = kontext.new_page()
        page.goto(lauf["url"]["fertig"])
        assert page.is_visible("#szene-3 .szene-kopf [data-gespeichert]")
        assert page.locator("[data-gespeichert]:visible").count() == 1
    finally:
        kontext.close()


def test_ohne_skript_bleibt_die_liste_wie_heute(lauf):
    """Ohne Skript: kein Kasten zu sehen, jede Szene zeigt ihren Text und ihre Felder in der Liste."""
    lauf["app"].state.probe.zuruecksetzen()
    kontext = lauf["browser"].new_context(viewport={"width": 1400, "height": 900}, java_script_enabled=False)
    try:
        page = kontext.new_page()
        page.goto(lauf["url"]["fertig"])
        assert page.is_hidden("#wb-kasten")
        for nr in ("1", "2", "3", "4"):
            assert page.is_visible(f"#szene-{nr} .lesetext") and page.is_visible(f"#szene-{nr} textarea[name='w-{nr}']")
        assert page.locator("#wb-kasten .kasten-rumpf").count() == 0
    finally:
        kontext.close()


# --- Ruhe ohne Player und Inhaltsrichtlinie -------------------------------------------------------------

def test_ohne_player_bleibt_die_seite_ruhig(lauf, seite):
    _oeffnen(seite, lauf["url"]["texte"])
    assert seite.get_attribute(".pruefen", "data-modus") == "leer" and not seite.locator("#wb-player").count()
    assert seite.is_disabled("button.sprung[data-nr='1']") and seite.is_hidden("[data-lauf]")
    seite.fill("textarea[name='w-1']", "ruhiger")
    assert _gemerkt(seite, probelauf.TEXTE)["w-1"]["w"] == "ruhiger"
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
    assert platzhalter.count() == 1 and "4 Texte werden geprüft" in platzhalter.text_content()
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
