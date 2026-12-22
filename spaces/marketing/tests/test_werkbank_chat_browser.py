"""Aendern im Chat (22.12.2026) im echten headless Chromium: Karte "Vorgemerkt" mit dem Ja, laufende Szene im
Seitenbezug, Wunschfelder ohne Neuladen. Server ist der Probelauf (werkbank_probelauf.py): erfundene Daten im Speicher,
nur 127.0.0.1, kein Modell. Die Werkzeuge des Chats sind die echten und gehen ueber HTTP an diesen Server; den
Schluessel dafuer wuerfelt er je Lauf. Ohne Chromium oder ffmpeg ueberspringt sich das Modul.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Ein Feld, das getippten Text ueberschreibt oder waehrend des Tippens gefuellt wird; ein Ja, das ungespeicherten Text
verliert, doppelt anwendet, nach einem Fehler gesperrt bleibt oder aus der Oberflaeche hinausfuehrt; eine alte Antwort,
die eine neuere ueberschreibt; HTML aus einem Wunsch; eine Szene im Bezug, die niemand angesehen hat; ein getipptes Ja,
das etwas ausloest.
"""
from __future__ import annotations

import functools
import time

import pytest

from spaces.marketing.api.oberflaeche import daten, werkbank_pruefen
from spaces.marketing.chat import bereiche
from spaces.marketing.claw import chat_werkzeuge
from spaces.marketing.tests import werkbank_probelauf as probelauf
from spaces.marketing.tests.test_werkbank_pruefen_browser import (  # noqa: F401 (Fixtures lauf, seite)
    _KASTEN, _gemerkt, _oeffnen, _probe_szene, _warte, lauf, seite)

pytestmark = pytest.mark.browser

F = probelauf.FERTIG
BEZUG = {"bereich": "werkbank", "werk": F}
KARTE, JA, MELDUNG = ".chat-karte", ".chat-karte .karte-ja", ".chat-karte .karte-meldung"
SPERRE_W = "Auf der Seite steht noch ein Wunsch, der nicht gespeichert ist. Drück erst „Wünsche speichern“."
SPERRE_T = "Auf der Seite steht noch ein eigener Text. Drück dort „Verbessern“ oder nimm ihn zurück."
GEAENDERT = "Inzwischen hat sich etwas geändert. Bitte sieh die Karte noch einmal an."
FEHLER = "Das hat gerade nicht geklappt. Bitte die Seite neu laden."


class _Bitte:
    """Die Bitte hinter einer Runde: darf schreiben, `angelegt` interessiert hier nicht."""

    def schreibt(self, bitte):
        pass

    def angelegt(self, bitte, eintrag):
        pass


@pytest.fixture
def chat(lauf, seite, monkeypatch):  # noqa: F811
    """Ein Werkzeug rufen wie das Modell in einer Runde zum Video: chat("video_wunsch_eintragen", szenen=[2], ...)."""
    monkeypatch.setenv("MARKETING_API_URL", lauf["url"]["uebersicht"].partition("/oberflaeche")[0])
    monkeypatch.setenv("NO_PROXY", probelauf.HOST)
    monkeypatch.delenv("MARKETING_API_KEY", raising=False)

    def rufen(name: str, bezug: dict = BEZUG, **werte) -> dict:
        satz = chat_werkzeuge.werkzeuge(probelauf.FIRMA, "werkbank", "b-1", "leiste", _Bitte(), bezug)
        return next(w for w in satz if w.__name__ == name)(**werte)
    return rufen


def _wunsch(chat, nr: int, text: str) -> None:
    assert chat("video_wunsch_eintragen", szenen=[nr], wunsch=text)["ok"] is True


def _neuer_stand(page) -> None:
    """Der Chat hat eine Antwort gezeichnet (chat_leiste.js meldet das so)."""
    page.evaluate("document.dispatchEvent(new CustomEvent('mk-chat-stand'))")


def _karte_da(page, *texte: str) -> None:
    """Die Karte ist zu sehen und hat genau diese Zeilen (ohne die Kopfzeile je Szene)."""
    page.wait_for_selector(KARTE, state="visible")
    ende = time.monotonic() + 10
    while (da := page.locator(".karte-zeilen .karte-text").all_text_contents()) != list(texte):
        assert time.monotonic() < ende, da
        page.wait_for_timeout(40)


def _meldung(page, satz: str) -> None:
    ende = time.monotonic() + 10
    while (da := page.text_content(MELDUNG)) != satz:
        assert time.monotonic() < ende, da
        page.wait_for_timeout(40)


def _schreiben(lauf, page, satz: str) -> dict:  # noqa: F811
    """Einen Satz in den Chat tippen und absenden -> die angelegte Bitte."""
    bitten = lauf["app"].state.probe.bitten
    n = len(bitten)
    _warte(page, "!document.querySelector('vm-chat textarea').disabled")
    page.fill("vm-chat textarea", satz)
    page.press("vm-chat textarea", "Enter")
    ende = time.monotonic() + 10
    while len(bitten) == n:
        assert time.monotonic() < ende, "die Bitte kam nicht an"
        page.wait_for_timeout(40)
    return bitten[-1]


def _posts(page) -> list[str]:
    posts: list[str] = []
    page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
    return posts


def _verdeckt(page, name: str) -> str:
    """Wert eines versteckten Felds der Seite (ws-2 ...)."""
    return page.input_value(f"[name='{name}']")


def _antwortet(ziel, route) -> None:
    route.fulfill(json={"ziel": ziel})


def _langsam(monkeypatch, sekunden: float = 1.0) -> list:
    """Das Anwenden dauert; gibt die Aufrufe zurueck."""
    echt, gerufen = daten.werk_vorgemerkt_anwenden, []

    def spaet(*werte):
        gerufen.append(werte)
        time.sleep(sekunden)
        return echt(*werte)
    monkeypatch.setattr(daten, "werk_vorgemerkt_anwenden", spaet)
    return gerufen


# --- Vom Werkzeug bis ins Feld ----------------------------------------------------------------------------------

def test_probelauf_wunsch_ueber_das_werkzeug_fuellt_das_feld(lauf, seite, chat, monkeypatch):  # noqa: F811
    """Bitte im Chat, echtes Werkzeug, echter Weg; mit der Antwort im Chat stehen Karte und Feld ohne Neuladen da."""
    _oeffnen(seite, lauf["url"]["fertig"] + "#szene-2")
    _warte(seite, f"{_KASTEN} === '2'")
    assert seite.is_hidden(KARTE) and seite.is_hidden("#szene-2 [data-gespeichert]")
    seite.evaluate("window.nochDa = 1")
    bitte = _schreiben(lauf, seite, "Szene 2 bitte kürzer")
    assert bitte["bezug"]["werk"] == F and bereiche.offenes_werk(bitte["bezug"]) == F
    with monkeypatch.context() as m:
        m.setenv("MARKETING_AGENT_KEY", "falsch")
        assert chat("video_wunsch_eintragen", bitte["bezug"], szenen=[2], wunsch="nie")["ok"] is False
    erg = chat("video_wunsch_eintragen", bitte["bezug"], szenen=[2], wunsch="kürzer")
    assert erg["ok"] is True and erg["szenen"] == [{"nr": 2, "wunsch": "kürzer", "vorher": None}]
    lauf["app"].state.probe.antworten("Bei Szene 2 steht jetzt: kürzer.")
    _karte_da(seite, "„kürzer“")
    assert seite.text_content(".karte-zeilen strong") == "Szene 2 · Füttern"
    assert seite.text_content(".karte-kosten") == "1 Szene wird neu gesprochen, das kann Geld kosten."
    assert seite.is_enabled(JA) and seite.text_content(MELDUNG) == ""
    feld = "#wb-kasten textarea[name='w-2']"
    assert seite.input_value(feld) == "kürzer"
    assert _verdeckt(seite, "ws-2") == werkbank_pruefen.text_marke("kürzer")
    assert seite.is_visible("#szene-2 [data-gespeichert]") and seite.is_hidden("#szene-2 [data-notiert]")
    assert seite.is_hidden("#wb-kasten [data-neu-gespeichert]") and not _gemerkt(seite, F)
    assert seite.evaluate("window.nochDa") == 1 and not [m for m in seite.konsole if "pageerror" in m]
    with seite.expect_navigation():                          # die Marke stimmt: Verbessern nimmt den Wunsch an
        seite.click("button[value='verbessern']")
    assert "1 Szene wird neu gebaut." in seite.content() and _probe_szene(lauf, F, 2)["wunsch"] == "kürzer"


def test_zurueckgenommener_wunsch_leert_das_feld_und_die_karte(lauf, seite, chat):  # noqa: F811
    _wunsch(chat, 1, "ruhiger")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„ruhiger“")
    assert seite.input_value("textarea[name='w-1']") == "ruhiger" and seite.is_visible("#szene-1 [data-gespeichert]")
    assert chat("video_wunsch_eintragen", szenen=[1], wunsch="", ersetzen=True, bisher="ruhiger")["ok"] is True
    _neuer_stand(seite)
    seite.wait_for_selector(KARTE, state="hidden")
    assert seite.input_value("textarea[name='w-1']") == "" and seite.is_hidden("#szene-1 [data-gespeichert]")
    assert _verdeckt(seite, "ws-1") == werkbank_pruefen.text_marke("")


def test_wunsch_mit_html_und_anfuehrungszeichen_woertlich(lauf, seite, chat):  # noqa: F811
    boese = "<b>„Ä“ & 'x'</b>"
    _oeffnen(seite, lauf["url"]["fertig"])
    _wunsch(chat, 1, f"Zeile 1\r\n{boese}")
    _neuer_stand(seite)
    _karte_da(seite, f"„Zeile 1\n{boese}“")
    assert seite.input_value("textarea[name='w-1']") == f"Zeile 1\n{boese}"
    seite.fill("textarea[name='w-1']", "mein Text")
    assert chat("video_wunsch_eintragen", szenen=[1], wunsch=f"$& {boese}", ersetzen=True,
                bisher=f"Zeile 1\n{boese}")["ok"] is True
    _neuer_stand(seite)
    seite.wait_for_selector("#wb-kasten [data-neu-gespeichert]", state="visible")
    assert seite.text_content("#wb-kasten [data-neu-gespeichert]") == (
        f"Neu gespeichert ist: „$& {boese}“. Speicherst du deinen Text, ersetzt er das.")
    assert seite.locator(f"{KARTE} b, [data-neu-gespeichert] b").count() == 0


# --- Laufende Szene im Seitenbezug --------------------------------------------------------------------------------

def test_szene_im_bezug_erst_nach_abspielen_oder_klick(lauf, seite):  # noqa: F811
    _oeffnen(seite, lauf["url"]["fertig"] + "#szene-3")         # das Skript spult selbst dorthin: zaehlt nicht
    _warte(seite, "(() => { const v = document.getElementById('wb-player');"
                  " return Math.abs(v.currentTime - 9) < 0.5 && !v.seeking; })()")
    bezug = _schreiben(lauf, seite, "Hier kürzer")["bezug"]
    assert bezug["werk"] == F and "szene" not in bezug
    seite.click("button.sprung[data-nr='2']")
    assert _schreiben(lauf, seite, "Hier kürzer")["bezug"]["szene"] == 2
    seite.evaluate("(() => { const v = document.getElementById('wb-player'); v.pause(); v.currentTime = 15.5; })()")
    _warte(seite, "document.querySelector('.pruefen').dataset.szene === '4'")
    assert _schreiben(lauf, seite, "Hier heller")["bezug"]["szene"] == 4


def test_szene_im_bezug_nach_abspielen_und_spulen_ohne_wechsel(lauf, seite):  # noqa: F811
    """Schon die markierte erste Szene zaehlt, sobald sie laeuft, gespult oder angeklickt wird; auch bei einzelnen
    Clips."""
    for name, tun in (("fertig", "v.play()"), ("fertig", "v.currentTime = 1"), ("gemischt", "v.play()"),
                      ("gemischt", "v.currentTime = 1"),
                      ("gemischt", "document.querySelector(\"button.sprung[data-nr='1']\").click()")):
        _oeffnen(seite, lauf["url"][name])
        _warte(seite, "document.getElementById('wb-player').readyState >= 1")
        assert seite.get_attribute(".pruefen", "data-szene") is None, name
        seite.evaluate("(() => { const v = document.getElementById('wb-player'); v.muted = true; " + tun + "; })()")
        _warte(seite, "document.querySelector('.pruefen').dataset.szene === '1'")


# --- Getipptes geht vor -------------------------------------------------------------------------------------------

def test_getippter_text_bleibt_hinweis_und_ja_gesperrt(lauf, seite, chat):  # noqa: F811
    _oeffnen(seite, lauf["url"]["fertig"])
    feld, hinweis = "#wb-kasten textarea[name='w-1']", "#wb-kasten [data-neu-gespeichert]"
    seite.fill(feld, "mein eigener Wunsch")
    vorher = _verdeckt(seite, "ws-1")
    _wunsch(chat, 1, "aus dem Chat")
    _neuer_stand(seite)
    _karte_da(seite, "„aus dem Chat“")
    seite.wait_for_selector(hinweis, state="visible")
    assert seite.text_content(hinweis) == ("Neu gespeichert ist: „aus dem Chat“. Speicherst du deinen Text, "
                                           "ersetzt er das.")
    assert seite.input_value(feld) == "mein eigener Wunsch" and _verdeckt(seite, "ws-1") == vorher
    assert seite.is_disabled(JA) and seite.text_content(MELDUNG) == SPERRE_W
    assert _gemerkt(seite, F)["w-1"]["w"] == "mein eigener Wunsch"
    seite.fill(feld, "")                                      # zurueckgenommen: jetzt darf der gespeicherte hinein
    seite.evaluate("document.activeElement.blur()")
    _warte(seite, f"document.querySelector(\"{feld}\").value === 'aus dem Chat'")
    assert _verdeckt(seite, "ws-1") == werkbank_pruefen.text_marke("aus dem Chat") and seite.is_hidden(hinweis)
    assert seite.is_enabled(JA) and seite.text_content(MELDUNG) == ""


def test_feld_mit_fokus_wird_nicht_unter_der_hand_gefuellt(lauf, seite, chat):  # noqa: F811
    """Der Betreiber steht im leeren Feld: der neue Wunsch steht daneben, bis er das Feld verlaesst."""
    _oeffnen(seite, lauf["url"]["fertig"])
    feld = "#wb-kasten textarea[name='w-1']"
    seite.focus(feld)
    _wunsch(chat, 1, "aus dem Chat")
    _neuer_stand(seite)
    seite.wait_for_selector("#wb-kasten [data-neu-gespeichert]", state="visible")
    assert seite.input_value(feld) == "" and _verdeckt(seite, "ws-1") == werkbank_pruefen.text_marke("")
    seite.keyboard.type("me")
    assert seite.input_value(feld) == "me" and seite.is_disabled(JA)
    seite.keyboard.press("Backspace")
    seite.keyboard.press("Backspace")
    assert seite.input_value(feld) == ""
    seite.focus("vm-chat textarea")
    _warte(seite, f"document.querySelector(\"{feld}\").value === 'aus dem Chat'")
    assert seite.is_hidden("#wb-kasten [data-neu-gespeichert]")


def test_eigener_text_sperrt_das_ja(lauf, seite, chat):  # noqa: F811
    _wunsch(chat, 3, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    seite.click("#wb-kasten details.selbst summary")
    feld = "#wb-kasten textarea[name='t-1']"
    alt = seite.input_value(feld)
    seite.fill(feld, "Mein eigener Sprechtext.")
    assert seite.is_disabled(JA) and seite.text_content(MELDUNG) == SPERRE_T
    seite.fill("#wb-kasten textarea[name='w-1']", "heller")            # beides: der eigene Text geht vor
    assert seite.text_content(MELDUNG) == SPERRE_T
    seite.fill(feld, alt)
    assert seite.is_disabled(JA) and seite.text_content(MELDUNG) == SPERRE_W
    seite.fill("#wb-kasten textarea[name='w-1']", "")
    assert seite.is_enabled(JA) and seite.text_content(MELDUNG) == ""


def test_nach_dem_speichern_ist_das_ja_frei(lauf, seite, chat):  # noqa: F811
    _wunsch(chat, 3, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    seite.fill("#wb-kasten textarea[name='w-1']", "heller")
    assert seite.is_disabled(JA)
    with seite.expect_navigation():
        seite.click("button[formaction$='/wuensche']")
    _karte_da(seite, "„heller“", "„kürzer“")
    assert seite.is_enabled(JA) and seite.text_content(MELDUNG) == ""


# --- Das Ja ---------------------------------------------------------------------------------------------------------

def test_ja_wendet_an_und_seite_meldet_die_zahl(lauf, seite, chat):  # noqa: F811
    _wunsch(chat, 2, "kürzer")
    assert chat("video_ton_vormerken", szenen=[3])["ok"] is True
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“", "Nur Ton neu")
    assert seite.text_content(".karte-kosten") == "2 Szenen werden neu gesprochen, das kann Geld kosten."
    with seite.expect_navigation():
        seite.click(JA)
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    assert "2 Szenen werden neu gebaut." in seite.content() and seite.url == lauf["url"]["fertig"]
    assert _probe_szene(lauf, F, 2)["stand"] == "geplant" and _probe_szene(lauf, F, 2)["wunsch"] == "kürzer"
    assert _probe_szene(lauf, F, 3)["stand"] == "text_ok" and _probe_szene(lauf, F, 1)["stand"] == "fertig"
    assert seite.is_hidden(KARTE)


def test_doppelklick_wendet_einmal_an(lauf, seite, chat, monkeypatch):  # noqa: F811
    _wunsch(chat, 2, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    gerufen, posts = _langsam(monkeypatch), _posts(seite)
    with seite.expect_navigation():
        seite.dblclick(JA)
        assert seite.is_disabled(JA)
        seite.evaluate(f"document.querySelector('{JA}').dispatchEvent(new MouseEvent('click'))")
    assert "1 Szene wird neu gebaut." in seite.content()
    assert len(gerufen) == 1 and len(posts) == 1, posts


def test_zweites_fenster_bekommt_den_neuen_stand(lauf, seite, chat):  # noqa: F811
    """Das zweite Fenster kennt den neuen Eintrag nicht: sein Ja wendet nichts an, zeigt den Satz und den neuen Stand.
    Wird ein Fenster wieder sichtbar, liest es von selbst."""
    _wunsch(chat, 2, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    _wunsch(chat, 4, "heller")
    seite.click(JA)
    _meldung(seite, GEAENDERT)
    _karte_da(seite, "„kürzer“", "„heller“")
    assert seite.text_content(MELDUNG) == GEAENDERT and _probe_szene(lauf, F, 2)["stand"] == "fertig"
    assert seite.input_value("textarea[name='w-4']") == "heller" and seite.is_enabled(JA)
    _wunsch(chat, 3, "wärmer")
    seite.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    _karte_da(seite, "„kürzer“", "„wärmer“", "„heller“")
    assert seite.text_content(MELDUNG) == ""                  # die Karte ist wieder eine andere: der Satz ist erledigt
    with seite.expect_navigation():
        seite.click(JA)
    assert "3 Szenen werden neu gebaut." in seite.content()


def test_inzwischen_leer_zeigt_den_satz_ohne_knopf(lauf, seite, chat):  # noqa: F811
    _wunsch(chat, 2, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    assert chat("video_wunsch_eintragen", szenen=[2], wunsch="", ersetzen=True, bisher="kürzer")["ok"] is True
    seite.click(JA)
    _meldung(seite, GEAENDERT)
    _karte_da(seite)
    assert seite.is_hidden(JA)


def test_getipptes_ja_im_chat_loest_nichts_aus(lauf, seite, chat):  # noqa: F811
    _wunsch(chat, 2, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    posts = _posts(seite)
    for satz in ("ja", "Ja, anwenden"):
        assert _schreiben(lauf, seite, satz)["nachricht"] == satz
    lauf["app"].state.probe.antworten("Drück dafür auf der Karte „Ja, anwenden“.")
    _warte(seite, "document.querySelector('vm-chat').textContent.includes('Drück dafür')")
    assert len(posts) == 2 and all(p.endswith("/oberflaeche/chat") for p in posts), posts
    assert _probe_szene(lauf, F, 2)["stand"] == "fertig" and _probe_szene(lauf, F, 2)["wunsch_entwurf"] == "kürzer"
    _karte_da(seite, "„kürzer“")


def test_waehrend_des_ja_getippter_text_geht_nicht_verloren(lauf, seite, chat, monkeypatch):  # noqa: F811
    """Das Anwenden dauert, der Betreiber tippt weiter: die Seite wechselt erst, wenn nichts Ungespeichertes mehr da
    ist (der Wechsel leert, was sie sich gemerkt hat)."""
    _wunsch(chat, 2, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    gerufen = _langsam(monkeypatch)
    seite.evaluate("window.nochDa = 1")
    with seite.expect_response(lambda r: r.url.endswith("/karte/ja")) as antwort:
        seite.click(JA)
        seite.fill("#wb-kasten textarea[name='w-1']", "noch schnell")
    assert antwort.value.status == 200
    _neuer_stand(seite)                                       # auch ohne Zeilen bleibt der Satz stehen
    _karte_da(seite)
    _meldung(seite, SPERRE_W)
    assert seite.evaluate("window.nochDa") == 1 and seite.input_value("textarea[name='w-1']") == "noch schnell"
    with seite.expect_navigation():
        seite.fill("#wb-kasten textarea[name='w-1']", "")
    assert "1 Szene wird neu gebaut." in seite.content() and len(gerufen) == 1


# --- Wenn etwas schiefgeht --------------------------------------------------------------------------------------------

def test_alte_antwort_ueberschreibt_keine_neuere(lauf, seite, chat):  # noqa: F811
    _wunsch(chat, 1, "alt")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„alt“")
    gehalten = []

    def weiche(route):
        if gehalten:
            route.continue_()
        else:
            gehalten.append((route, route.fetch()))           # Antwort mit dem alten Stand, noch nicht zugestellt
    seite.route("**/karte.json", weiche)
    _neuer_stand(seite)
    ende = time.monotonic() + 10
    while not gehalten:
        assert time.monotonic() < ende, "die Karte liest nicht neu"
        seite.wait_for_timeout(40)
    assert chat("video_wunsch_eintragen", szenen=[1], wunsch="neu", ersetzen=True, bisher="alt")["ok"] is True
    _neuer_stand(seite)
    _karte_da(seite, "„neu“")
    with seite.expect_event("requestfinished", lambda r: r.url.endswith("/karte.json")):
        gehalten[0][0].fulfill(response=gehalten[0][1])
    seite.evaluate("new Promise((f) => setTimeout(f, 0))")      # die Seite hat die alte Antwort verarbeitet
    _karte_da(seite, "„neu“")
    assert seite.input_value("textarea[name='w-1']") == "neu"
    assert _verdeckt(seite, "ws-1") == werkbank_pruefen.text_marke("neu")


@pytest.mark.parametrize("art", ["nicht_erreichbar", "abgelehnt", "netz"])
def test_karte_nicht_lesbar_bleibt_still(lauf, seite, chat, monkeypatch, art):  # noqa: F811
    """503, 404 oder keine Verbindung: die Karte bleibt, wie sie ist, die Seite geht weiter."""
    _wunsch(chat, 2, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    if art == "netz":
        seite.route("**/karte.json", lambda r: r.abort())
    else:
        def weg(*werte):
            raise daten.DatenFehler(art)
        monkeypatch.setattr(daten, "werk_vorgemerkt", weg)
    with seite.expect_event("requestfailed" if art == "netz" else "response",
                            lambda r: r.url.endswith("/karte.json")):
        _neuer_stand(seite)
    seite.click("button.sprung[data-nr='3']")
    _warte(seite, f"{_KASTEN} === '3'")
    _karte_da(seite, "„kürzer“")
    assert seite.text_content(MELDUNG) == "" and not [m for m in seite.konsole if "pageerror" in m]


@pytest.mark.parametrize("art", ["nicht_erreichbar", "netz", "fremdes_ziel"])
def test_ja_ohne_erfolg_zeigt_den_satz_und_geht_noch_einmal(lauf, seite, chat, monkeypatch, art):  # noqa: F811
    _wunsch(chat, 2, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    seite.evaluate("window.nochDa = 1")
    ziele = ["https://fremd.invalid/", "//fremd.invalid/", "/oberflaeche/../x", None] if art == "fremdes_ziel" else [0]
    for ziel in ziele:
        with monkeypatch.context() as m:
            if art == "nicht_erreichbar":
                def weg(*werte):
                    raise daten.DatenFehler("nicht_erreichbar")
                m.setattr(daten, "werk_vorgemerkt_anwenden", weg)
            elif art == "netz":
                seite.route("**/karte/ja", lambda r: r.abort())
            else:
                seite.route("**/karte/ja", functools.partial(_antwortet, ziel))
            seite.click(JA)
            _meldung(seite, FEHLER)
            _warte(seite, f"!document.querySelector('{JA}').disabled")
            seite.unroute("**/karte/ja")
    assert seite.evaluate("window.nochDa") == 1 and _probe_szene(lauf, F, 2)["stand"] == "fertig"
    with seite.expect_navigation():
        seite.click(JA)
    assert "1 Szene wird neu gebaut." in seite.content()


def test_ohne_skript_bleibt_die_seite_wie_bisher(lauf, seite, chat):  # noqa: F811
    _wunsch(chat, 2, "kürzer")
    kontext = lauf["browser"].new_context(java_script_enabled=False)
    try:
        page = kontext.new_page()
        page.goto(lauf["url"]["fertig"])
        assert page.is_hidden(KARTE) and page.locator("[data-neu-gespeichert]:visible").count() == 0
        assert page.input_value("textarea[name='w-2']") == "kürzer"
        assert page.locator("[data-gespeichert]:visible").count() == 1
        page.fill("textarea[name='w-1']", "heller")
        with page.expect_navigation():
            page.click("button[value='verbessern']")
        assert "2 Szenen werden neu gebaut." in page.content()
    finally:
        kontext.close()
