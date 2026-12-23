"""Aendern im Chat (22.12.2026) im echten headless Chromium: Karte "Vorgemerkt" mit dem Ja, laufende Szene im
Seitenbezug, Wunschfelder ohne Neuladen. Server ist der Probelauf (werkbank_probelauf.py): erfundene Daten im Speicher,
nur 127.0.0.1, kein Modell. Die Werkzeuge des Chats sind die echten und gehen ueber HTTP an diesen Server; den
Schluessel dafuer wuerfelt er je Lauf. Ohne Chromium oder ffmpeg ueberspringt sich das Modul.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Ein Feld, das getippten Text ueberschreibt oder waehrend des Tippens gefuellt wird; ein Ja, das ungespeicherten Text
verliert, doppelt anwendet, nach einem Fehler gesperrt bleibt oder aus der Oberflaeche hinausfuehrt; eine alte Antwort,
die eine neuere ueberschreibt; HTML aus einem Wunsch; eine Szene im Bezug, die niemand angesehen hat; ein getipptes Ja,
das etwas ausloest; Getipptes, das ein Neuladen verschluckt; ein Wunsch, den Verbessern anwendet, obwohl er nirgends zu
sehen war; ein Ja, das einem Stand gilt, der erst unter dem Finger erschien; ein Knopf, der aus der Karte rollt;
eigener Text, der einen neueren Wunsch ersetzt, ohne dass ihn jemand gesehen hat, auch nicht beim Doppelklick; eine
abgelehnte Bitte, die untergeht, weil gerade eine zweite unterwegs ist.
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
    _KASTEN, _entwurf_setzen, _gemerkt, _oeffnen, _probe_szene, _warte, lauf, seite)

pytestmark = pytest.mark.browser

F = probelauf.FERTIG
BEZUG = {"bereich": "werkbank", "werk": F}
KARTE, JA, MELDUNG = ".chat-karte", ".chat-karte .karte-ja", ".chat-karte .karte-meldung"
SPERRE_W = "Auf der Seite steht noch ein Wunsch, der nicht gespeichert ist. Drück erst „Wünsche speichern“."
SPERRE_T = "Auf der Seite steht noch ein eigener Text. Drück dort „Verbessern“ oder nimm ihn zurück."
GEAENDERT = "Inzwischen hat sich etwas geändert. Bitte sieh die Karte noch einmal an."
ZURUECK = "Der gespeicherte Wunsch wurde zurückgenommen."
CHAT_OFFEN = "Im Chat steht noch Text, der nicht abgeschickt ist. Schick ihn ab oder lösch ihn, dann geht es weiter."
CHAT_FEHLER = "Deine Bitte im Chat kam nicht an. Schick sie noch einmal oder lade die Seite neu."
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


def _bereit(page) -> None:
    """Das Ja nimmt Klicks an: nicht gesperrt und nicht in der kurzen Ruhe nach einem neuen Inhalt."""
    _warte(page, f"(() => {{ const k = document.querySelector('{JA}');"
                 " return !k.disabled && !k.hasAttribute('aria-disabled'); })()")


def _ja(page) -> None:
    _bereit(page)
    page.click(JA)


def _klappe(page) -> None:
    page.click(".chat-klappe")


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


def _zwoelf(monkeypatch) -> None:
    """Zwoelf vorgemerkte Szenen in der Karte (das erfundene Video hat nur vier)."""
    echt = daten.werk_vorgemerkt

    def zwoelf(*werte):
        return {**echt(*werte), "szenen": [{"nr": n, "kurz": f"Teil {n}", "wunsch": "kürzer, direkter anfangen",
                                            "ton": False} for n in range(1, 13)]}
    monkeypatch.setattr(daten, "werk_vorgemerkt", zwoelf)


def _gehalten(page, gehalten: list) -> None:
    ende = time.monotonic() + 10
    while not gehalten:
        assert time.monotonic() < ende, "die Karte liest nicht neu"
        page.wait_for_timeout(40)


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
    _bereit(seite)
    assert seite.text_content(MELDUNG) == ""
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
    _bereit(seite)
    assert seite.text_content(MELDUNG) == ""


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
    _bereit(seite)
    assert seite.text_content(MELDUNG) == ""


def test_nach_dem_speichern_ist_das_ja_frei(lauf, seite, chat):  # noqa: F811
    _wunsch(chat, 3, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    seite.fill("#wb-kasten textarea[name='w-1']", "heller")
    assert seite.is_disabled(JA)
    with seite.expect_navigation():
        seite.click("button[formaction$='/wuensche']")
    _karte_da(seite, "„heller“", "„kürzer“")
    _bereit(seite)
    assert seite.text_content(MELDUNG) == ""


@pytest.mark.parametrize("weg", ["neu_laden", "ton_neu"])
def test_getipptes_uebersteht_neuladen_und_kleines_formular(lauf, seite, chat, weg):  # noqa: F811
    """Der Chat hat inzwischen einen anderen Wunsch gespeichert: der getippte kommt mit der alten Marke zurueck, der
    gespeicherte steht wieder daneben, das Ja bleibt gesperrt."""
    _oeffnen(seite, lauf["url"]["fertig"])
    feld, hinweis = "textarea[name='w-1']", "#wb-kasten [data-neu-gespeichert]"
    alt = _verdeckt(seite, "ws-1")
    seite.fill(feld, "mein eigener Wunsch")
    _wunsch(chat, 1, "aus dem Chat")
    _neuer_stand(seite)
    seite.wait_for_selector(hinweis, state="visible")
    if weg == "ton_neu":
        seite.click("button.sprung[data-nr='3']")
    with seite.expect_navigation():
        if weg == "ton_neu":
            seite.click("#wb-kasten button[form='wb-ton-3']")
        else:
            seite.reload()
    _warte(seite, "document.querySelector('.pruefen').dataset.bereit")
    _karte_da(seite, "„aus dem Chat“")
    assert seite.input_value(feld) == "mein eigener Wunsch" and _verdeckt(seite, "ws-1") == alt
    assert seite.is_disabled(JA) and seite.text_content(MELDUNG) == SPERRE_W
    assert _gemerkt(seite, F)["w-1"]["w"] == "mein eigener Wunsch"
    hinweis = "#wb-kasten [data-neu-gespeichert], #szene-1 [data-neu-gespeichert]"      # nach Ton neu ohne Kasten
    seite.wait_for_selector(hinweis, state="visible")
    assert "„aus dem Chat“" in seite.text_content(hinweis)
    seite.fill(feld, "")                                      # zurueckgenommen, wie ohne Neuladen
    seite.evaluate("document.activeElement.blur()")
    _warte(seite, f"document.querySelector(\"{feld}\").value === 'aus dem Chat'")
    assert seite.is_hidden(hinweis) and seite.text_content(MELDUNG) == "" and not _gemerkt(seite, F)


def test_zurueckgenommen_neben_getipptem_sagt_es(lauf, seite, chat):  # noqa: F811
    _wunsch(chat, 1, "ruhiger")
    _oeffnen(seite, lauf["url"]["fertig"])
    feld, hinweis = "#wb-kasten textarea[name='w-1']", "#wb-kasten [data-neu-gespeichert]"
    seite.fill(feld, "ruhiger und wärmer")
    assert chat("video_wunsch_eintragen", szenen=[1], wunsch="", ersetzen=True, bisher="ruhiger")["ok"] is True
    _neuer_stand(seite)
    seite.wait_for_selector(hinweis, state="visible")
    assert seite.text_content(hinweis) == ZURUECK and seite.input_value(feld) == "ruhiger und wärmer"


# --- Bestaetigt wird nur, was zu sehen war --------------------------------------------------------------------------

@pytest.mark.parametrize("nachholen", ["szene", "chat"])
def test_unsichtbarer_wunsch_wird_nicht_als_gesehen_bestaetigt(lauf, seite, chat, nachholen):  # noqa: F811
    """Chat eingeklappt, die Szene nicht im Kasten: Feld und Marke warten, Verbessern lehnt ab. Kommt die Szene in den
    Kasten oder klappt der Chat auf, wird nachgeholt."""
    _oeffnen(seite, lauf["url"]["fertig"])
    _klappe(seite)
    assert seite.is_hidden(KARTE)
    leer = werkbank_pruefen.text_marke("")
    _wunsch(chat, 4, "aus dem Chat")
    _neuer_stand(seite)
    seite.wait_for_selector("#szene-4 [data-gespeichert]", state="visible")
    assert seite.get_by_text("aus dem Chat").locator("visible=true").count() == 0
    assert _verdeckt(seite, "ws-4") == leer and seite.input_value("textarea[name='w-4']") == ""
    with seite.expect_navigation():
        seite.click("button[value='verbessern']")
    assert "In Szene 4 ist inzwischen ein anderer Wunsch gespeichert." in seite.content()
    assert "aus dem Chat" in seite.content() and _probe_szene(lauf, F, 4)["stand"] == "fertig"
    _entwurf_setzen(lauf, F, 4, None)
    _oeffnen(seite, lauf["url"]["fertig"])
    assert seite.is_hidden(KARTE)                             # eingeklappt bleibt eingeklappt (Cookie)
    _wunsch(chat, 4, "neu aus dem Chat")
    _neuer_stand(seite)
    seite.wait_for_selector("#szene-4 [data-gespeichert]", state="visible")
    assert _verdeckt(seite, "ws-4") == leer
    if nachholen == "szene":
        seite.click("button.sprung[data-nr='4']")
    else:
        _klappe(seite)
        _karte_da(seite, "„neu aus dem Chat“")
    _warte(seite, "document.querySelector(\"[name='w-4']\").value === 'neu aus dem Chat'")
    assert _verdeckt(seite, "ws-4") == werkbank_pruefen.text_marke("neu aus dem Chat")
    with seite.expect_navigation():
        seite.click("button[value='verbessern']")
    assert "1 Szene wird neu gebaut." in seite.content()


def _zur_szene(page, nr: int) -> None:
    """Die Szene in den Kasten holen und das Video anhalten, damit sie dort bleibt."""
    page.click(f"button.sprung[data-nr='{nr}']")
    page.evaluate("document.getElementById('wb-player').pause()")
    _warte(page, f"{_KASTEN} === '{nr}'")


def _angehalten(page, nr: int, posts: list, fokus: bool = True) -> None:
    """Nicht abgeschickt: die Szene steht im Kasten, der Hinweis ganz im Bild, der Fokus im Feld (den nimmt ihm nur der
    zweite Klick eines Doppelklicks), der Satz am Knopf."""
    _warte(page, f"{_KASTEN} === '{nr}'")
    page.wait_for_selector("#wb-kasten [data-neu-gespeichert]", state="visible")
    assert page.text_content(".abgabe-fuss [data-anhalten]") == (
        f"In Szene {nr} ist inzwischen etwas anderes gespeichert. Sieh es dir an und drück dann noch einmal.")
    assert page.is_visible(".abgabe-fuss [data-anhalten]") and not posts
    assert not fokus or page.evaluate("document.activeElement.name") == f"w-{nr}"
    assert page.evaluate("(() => { const r = document.querySelector('#wb-kasten [data-neu-gespeichert]')"
                         ".getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()")


def _nach_der_ruhe(page) -> None:
    """Gleich nach dem Anhalten zaehlt kein Absenden (RUHE_MS in werkbank_pruefen.js)."""
    page.wait_for_timeout(600)


KNOEPFE = {"wuensche": "button[formaction$='/wuensche']", "verbessern": "button[value='verbessern']"}


@pytest.mark.parametrize("offen", [False, True], ids=["zu", "auf"])
@pytest.mark.parametrize("neu_laden", [False, True], ids=["ohne", "neu_laden"])
@pytest.mark.parametrize("knopf", list(KNOEPFE))
def test_ungesehenes_haelt_das_absenden_einmal_an(lauf, seite, chat, knopf, neu_laden, offen):  # noqa: F811
    """Neben dem Getippten in Szene 4 steht etwas Neueres, im Kasten aber Szene 1: erst zeigen, dann abschicken."""
    _oeffnen(seite, lauf["url"]["fertig"])
    if not offen:
        _klappe(seite)
    _zur_szene(seite, 4)
    seite.fill("textarea[name='w-4']", "alt getippt")
    _zur_szene(seite, 1)
    _wunsch(chat, 4, "neu aus dem Chat")
    _neuer_stand(seite)
    _warte(seite, "document.querySelector('#szene-4 [data-neu-gespeichert]').textContent !== ''")
    if neu_laden:
        seite.reload()
        _warte(seite, f"document.querySelector('.pruefen').dataset.bereit && {_KASTEN} === '1'")
    posts = _posts(seite)
    seite.click(KNOEPFE[knopf])
    _angehalten(seite, 4, posts)
    assert _probe_szene(lauf, F, 4)["wunsch_entwurf"] == "neu aus dem Chat"
    assert seite.input_value("textarea[name='w-4']") == "alt getippt"
    _nach_der_ruhe(seite)
    with seite.expect_navigation():
        seite.click(KNOEPFE[knopf])
    vier = _probe_szene(lauf, F, 4)
    assert len(posts) == 1 and vier["wunsch_entwurf" if knopf == "wuensche" else "wunsch"] == "alt getippt"


def _zwei_ungesehene(lauf, seite, chat) -> list[str]:  # noqa: F811
    """In Szene 3 und 4 steht Getipptes neben etwas Neuerem, im Kasten Szene 1 -> die POSTs ab jetzt."""
    _oeffnen(seite, lauf["url"]["fertig"])
    for nr in (4, 3):
        _zur_szene(seite, nr)
        seite.fill(f"textarea[name='w-{nr}']", f"getippt {nr}")
    _zur_szene(seite, 1)
    for nr in (3, 4):
        _wunsch(chat, nr, "neu aus dem Chat")
    _neuer_stand(seite)
    _warte(seite, "document.querySelector('#szene-4 [data-neu-gespeichert]').textContent !== ''")
    return _posts(seite)


@pytest.mark.parametrize("druecken", ["click", "dblclick"])
@pytest.mark.parametrize("knopf", list(KNOEPFE))
def test_zwei_ungesehene_szenen_nacheinander(lauf, seite, chat, knopf, druecken):  # noqa: F811
    """Jede haelt fuer sich an, auch beim Doppelklick: sein zweiter Klick zaehlt nicht. Hohes Fenster: die Seite rollt
    beim Anhalten nicht, und der zweite Klick trifft denselben Knopf."""
    seite.set_viewport_size({"width": 1280, "height": 2600})
    posts = _zwei_ungesehene(lauf, seite, chat)
    seite.evaluate("""window.gedrueckt = 0; document.addEventListener("click", (e) => {
        if (e.target.matches(".abgabe-fuss button")) window.gedrueckt += 1; }, true)""")
    for n, nr in enumerate((3, 4), 1):
        getattr(seite, druecken)(KNOEPFE[knopf])
        _nach_der_ruhe(seite)
        _angehalten(seite, nr, posts, fokus=druecken == "click")
        assert seite.evaluate("window.gedrueckt") == n * (1 if druecken == "click" else 2)
        assert _probe_szene(lauf, F, nr)["wunsch_entwurf"] == "neu aus dem Chat"
    with seite.expect_navigation():
        getattr(seite, druecken)(KNOEPFE[knopf])
    feld = "wunsch_entwurf" if knopf == "wuensche" else "wunsch"
    assert [_probe_szene(lauf, F, nr)[feld] for nr in (3, 4)] == ["getippt 3", "getippt 4"] and len(posts) == 1


def test_nach_dem_anhalten_zaehlt_kurz_kein_formular_der_seite(lauf, seite, chat):  # noqa: F811
    """Die Seite rollt beim Anhalten: der zweite Klick trifft dann etwas anderes, etwa einen Knopf, der Geld kostet."""
    posts = _zwei_ungesehene(lauf, seite, chat)
    ton = "document.querySelector(\"form[id^='wb-ton-']\").requestSubmit()"
    seite.evaluate(f"document.querySelector(\"{KNOEPFE['verbessern']}\").click(); {ton}")
    _nach_der_ruhe(seite)
    _angehalten(seite, 3, posts)
    with seite.expect_navigation():
        seite.evaluate(ton)
    assert len(posts) == 1 and posts[0].endswith("/ton-neu")


def test_gehaltenes_enter_haelt_an_und_schreibt_nichts_ins_feld(lauf, seite, chat):  # noqa: F811
    """Nach dem Anhalten steht der Fokus im Wunschfeld: die Wiederholung der Taste, auch nach der Ruhe, und ein
    schnelles zweites Enter schreiben dort keine Zeile. Danach geht Enter wieder."""
    posts = _zwei_ungesehene(lauf, seite, chat)
    seite.focus(KNOEPFE["verbessern"])
    for _ in range(4):
        seite.keyboard.down("Enter")
    seite.keyboard.up("Enter")
    seite.keyboard.down("Enter")
    _nach_der_ruhe(seite)
    for _ in range(3):
        seite.keyboard.down("Enter")
    seite.keyboard.up("Enter")
    _angehalten(seite, 3, posts)
    assert seite.input_value("textarea[name='w-3']") == "getippt 3"
    seite.keyboard.press("End")
    seite.keyboard.press("Enter")
    assert seite.input_value("textarea[name='w-3']") == "getippt 3\n" and not posts


def test_ungesehenes_haelt_auch_ohne_kasten_an(lauf, seite, chat):  # noqa: F811
    """Einzelne Clips, kein Kasten: die Szene kommt in der Liste ins Bild, nicht hinter der klebenden Knopfzeile."""
    g = probelauf.GEMISCHT
    _oeffnen(seite, lauf["url"]["gemischt"])
    seite.fill("textarea[name='w-8']", "alt getippt")
    seite.evaluate("scrollTo(0, 0)")
    assert chat("video_wunsch_eintragen", {"bereich": "werkbank", "werk": g}, szenen=[8], wunsch="neu")["ok"] is True
    _neuer_stand(seite)
    hinweis = "#szene-8 [data-neu-gespeichert]"
    _warte(seite, f"document.querySelector('{hinweis}').textContent !== ''")
    posts = _posts(seite)
    seite.click(KNOEPFE["wuensche"])
    seite.wait_for_selector(".abgabe-fuss [data-anhalten]", state="visible")
    assert not posts and seite.evaluate("document.activeElement.name") == "w-8"
    assert seite.evaluate(f"(() => {{ const h = document.querySelector('{hinweis}'), r = h.getBoundingClientRect();"
                          " return [r.top + 2, r.bottom - 2].every((y) => document.elementFromPoint(r.left + 5, y)"
                          " === h); })()")
    _nach_der_ruhe(seite)
    with seite.expect_navigation():
        seite.click(KNOEPFE["wuensche"])
    assert len(posts) == 1 and _probe_szene(lauf, g, 8)["wunsch_entwurf"] == "alt getippt"


def test_gesehenes_geht_durch_neueres_haelt_wieder_an(lauf, seite, chat):  # noqa: F811
    """War der Hinweis im Bild, geht das Absenden durch, auch nach einem Neuladen. Ein anderer Text zaehlt neu."""
    _oeffnen(seite, lauf["url"]["fertig"])
    seite.fill("textarea[name='w-1']", "getippt")
    _wunsch(chat, 1, "erster")
    _neuer_stand(seite)
    seite.wait_for_selector("#wb-kasten [data-neu-gespeichert]", state="visible")
    seite.locator("#wb-kasten [data-neu-gespeichert]").scroll_into_view_if_needed()
    _warte(seite, "document.querySelector(\"[name='w-1']\").dataset.gesehen")
    _zur_szene(seite, 3)
    assert chat("video_wunsch_eintragen", szenen=[1], wunsch="zweiter", ersetzen=True, bisher="erster")["ok"] is True
    _neuer_stand(seite)
    _warte(seite, "document.querySelector('#szene-1 [data-neu-gespeichert]').textContent.includes('zweiter')")
    posts = _posts(seite)
    seite.click(KNOEPFE["wuensche"])
    _angehalten(seite, 1, posts)
    seite.goto(lauf["url"]["fertig"] + "?x=1#szene-3")          # neu geladen, die Szene steht nicht im Kasten
    _warte(seite, f"document.querySelector('.pruefen').dataset.bereit && {_KASTEN} === '3'")
    with seite.expect_navigation():
        seite.click(KNOEPFE["wuensche"])
    assert len(posts) == 1 and _probe_szene(lauf, F, 1)["wunsch_entwurf"] == "getippt"


# --- Das Ja ---------------------------------------------------------------------------------------------------------

def test_ja_wendet_an_und_seite_meldet_die_zahl(lauf, seite, chat):  # noqa: F811
    _wunsch(chat, 2, "kürzer")
    assert chat("video_ton_vormerken", szenen=[3])["ok"] is True
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“", "Nur Ton neu")
    assert seite.text_content(".karte-kosten") == "2 Szenen werden neu gesprochen, das kann Geld kosten."
    with seite.expect_navigation():
        _ja(seite)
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
    _bereit(seite)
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
    _ja(seite)
    _meldung(seite, GEAENDERT)
    _karte_da(seite, "„kürzer“", "„heller“")
    assert seite.text_content(MELDUNG) == GEAENDERT and _probe_szene(lauf, F, 2)["stand"] == "fertig"
    assert seite.input_value("textarea[name='w-4']") == "heller"
    _wunsch(chat, 3, "wärmer")
    seite.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    _karte_da(seite, "„kürzer“", "„wärmer“", "„heller“")
    assert seite.text_content(MELDUNG) == ""                  # die Karte ist wieder eine andere: der Satz ist erledigt
    with seite.expect_navigation():
        _ja(seite)
    assert "3 Szenen werden neu gebaut." in seite.content()


@pytest.mark.parametrize("womit", ["maus", "taste"])
def test_neuer_stand_zwischen_druecken_und_loslassen(lauf, seite, chat, womit):  # noqa: F811
    """Das Ja gilt dem Stand beim Druecken. Wechselt er bis zum Loslassen, geht nichts hinaus, auch wenn die kurze
    Ruhe danach schon vorbei ist."""
    _wunsch(chat, 2, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    _bereit(seite)
    posts = _posts(seite)
    if womit == "maus":
        seite.hover(JA)
        seite.mouse.down()
    else:
        seite.focus(JA)
        seite.keyboard.down("Space")
    _wunsch(chat, 2, "x")
    _neuer_stand(seite)
    _karte_da(seite, "„kürzer\nx“")
    _bereit(seite)
    if womit == "maus":
        seite.hover(JA)
        seite.mouse.up()
    else:
        seite.keyboard.up("Space")
    _meldung(seite, GEAENDERT)
    assert not posts and _probe_szene(lauf, F, 2)["stand"] == "fertig"
    with seite.expect_navigation():                           # noch einmal, jetzt mit dem gesehenen Stand
        _ja(seite)
    assert _probe_szene(lauf, F, 2)["wunsch"] == "kürzer\nx"


def test_kurze_ruhe_nach_neuem_inhalt(lauf, seite, chat):  # noqa: F811
    """Gleich nach einem Wechsel zaehlt kein Klick, auch keiner, der in der Ruhe gedrueckt und danach losgelassen wird.
    Ohne Wechsel des Inhalts gibt es keine Ruhe. Ein Klick ohne Druecken (Vorlesehilfe) geht danach."""
    _wunsch(chat, 2, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    _bereit(seite)
    posts = _posts(seite)
    with seite.expect_response(lambda r: r.url.endswith("/karte.json")):
        _neuer_stand(seite)
    seite.evaluate("new Promise((f) => setTimeout(f, 0))")
    assert seite.get_attribute(JA, "aria-disabled") is None
    seite.evaluate(f"""() => {{
        window.inDerRuhe = 0;
        const knopf = document.querySelector('{JA}');
        new MutationObserver(() => {{
          if (knopf.getAttribute('aria-disabled') === 'true' && !window.inDerRuhe) {{
            window.inDerRuhe = 1; knopf.click();
            knopf.dispatchEvent(new PointerEvent('pointerdown', {{ bubbles: true }}));
          }}
        }}).observe(knopf, {{ attributes: true }});
    }}""")
    _wunsch(chat, 4, "heller")
    _neuer_stand(seite)
    _meldung(seite, GEAENDERT)
    _bereit(seite)
    seite.evaluate(f"document.querySelector('{JA}').click()")  # gehoert zum Druecken in der Ruhe
    seite.evaluate("new Promise((f) => setTimeout(f, 0))")
    assert not posts and seite.evaluate("window.inDerRuhe") == 1 and seite.text_content(MELDUNG) == GEAENDERT
    with seite.expect_navigation():
        seite.evaluate(f"document.querySelector('{JA}').click()")
    assert "2 Szenen werden neu gebaut." in seite.content()


def test_vor_dem_ja_begonnenes_lesen_loescht_den_satz_nicht(lauf, seite, chat):  # noqa: F811
    _wunsch(chat, 2, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    _bereit(seite)
    _wunsch(chat, 4, "heller")
    gehalten = []

    def weiche(route):                                        # das erste Lesen haengt, die uebrigen fallen aus
        gehalten.append((route, route.fetch())) if not gehalten else route.abort()
    seite.route("**/karte.json", weiche)
    _neuer_stand(seite)
    _gehalten(seite, gehalten)
    with seite.expect_event("requestfailed", lambda r: r.url.endswith("/karte.json")):
        seite.click(JA)
        _meldung(seite, GEAENDERT)
    gehalten[0][0].fulfill(response=gehalten[0][1])
    _karte_da(seite, "„kürzer“", "„heller“")
    assert seite.text_content(MELDUNG) == GEAENDERT


@pytest.mark.parametrize("weg", ["loeschen", "abschicken"])
def test_ungesendeter_chattext_haelt_den_seitenwechsel_auf(lauf, seite, chat, weg):  # noqa: F811
    _wunsch(chat, 2, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    seite.fill("vm-chat textarea", "und Szene 3")
    with seite.expect_response(lambda r: r.url.endswith("/karte/ja")) as antwort:
        _ja(seite)                                            # der Text sperrt das Ja nicht
    assert antwort.value.status == 200
    _meldung(seite, CHAT_OFFEN)
    assert seite.input_value("vm-chat textarea") == "und Szene 3" and "m=verbessern" not in seite.url
    with seite.expect_navigation():
        if weg == "loeschen":
            seite.fill("vm-chat textarea", "")
        else:
            seite.press("vm-chat textarea", "Enter")
    assert "1 Szene wird neu gebaut." in seite.content()
    assert [b["nachricht"] for b in lauf["app"].state.probe.bitten] == (["und Szene 3"] if weg == "abschicken" else [])


@pytest.mark.parametrize("breite,hoehe", [(390, 844), (1400, 900), (844, 390)])
def test_nur_die_zeilen_rollen(lauf, seite, chat, monkeypatch, breite, hoehe):  # noqa: F811
    """Zwoelf Szenen, Tagesgrenze und Sperrsatz: Titel, Saetze und Ja bleiben in der Karte zu sehen, die Zeilen rollen.
    Hoechstens 40vh, solange der feste Teil hineinpasst."""
    seite.set_viewport_size({"width": breite, "height": hoehe})
    _oeffnen(seite, lauf["url"]["fertig"])
    _zwoelf(monkeypatch)
    monkeypatch.setattr(werkbank_pruefen, "tagesgrenze_heute", lambda werk: 1)
    _neuer_stand(seite)
    _karte_da(seite, *["„kürzer, direkter anfangen“"] * 12)
    seite.fill("textarea[name='w-1']", "heller")
    _meldung(seite, SPERRE_W)
    mass = seite.evaluate("""() => {
      const karte = document.querySelector('.chat-karte'), k = karte.getBoundingClientRect();
      const drin = (auswahl) => { const r = karte.querySelector(auswahl).getBoundingClientRect();
        return r.height > 0 && r.top >= k.top && r.bottom <= k.bottom; };
      const zeilen = karte.querySelector('.karte-zeilen');
      return { hoehe: k.height, rollt: karte.scrollHeight > karte.clientHeight + 1, zeilen: zeilen.clientHeight,
               zeilenRollen: zeilen.scrollHeight > zeilen.clientHeight + 1,
               fest: ['h2', '.karte-kosten', '.karte-grenze', '.karte-meldung', '.karte-ja'].map(drin) };
    }""")
    assert all(mass["fest"]) and mass["zeilenRollen"] and not mass["rollt"] and mass["zeilen"] >= 40, mass
    if hoehe > 800:
        assert mass["hoehe"] <= 0.4 * hoehe + 1, mass


def test_inzwischen_leer_zeigt_den_satz_ohne_knopf(lauf, seite, chat):  # noqa: F811
    _wunsch(chat, 2, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    assert chat("video_wunsch_eintragen", szenen=[2], wunsch="", ersetzen=True, bisher="kürzer")["ok"] is True
    _ja(seite)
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
        _ja(seite)
        seite.fill("#wb-kasten textarea[name='w-1']", "noch schnell")
    assert antwort.value.status == 200
    _neuer_stand(seite)                                       # auch ohne Zeilen bleibt der Satz stehen
    _karte_da(seite)
    _meldung(seite, SPERRE_W)
    assert seite.evaluate("window.nochDa") == 1 and seite.input_value("textarea[name='w-1']") == "noch schnell"
    with seite.expect_navigation():
        seite.fill("#wb-kasten textarea[name='w-1']", "")
    assert "1 Szene wird neu gebaut." in seite.content() and len(gerufen) == 1


def test_nach_dem_ja_kein_hinweis_und_ein_geleertes_feld_gibt_frei(lauf, seite, chat, monkeypatch):  # noqa: F811
    """Getippt in der Szene, deren Wunsch das Ja gerade anwendet: er ist angewendet, nicht zurueckgenommen. Leert der
    Betreiber das Feld danach, haelt nichts mehr den Wechsel auf."""
    _wunsch(chat, 1, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    _langsam(monkeypatch)
    feld = "#wb-kasten textarea[name='w-1']"
    with seite.expect_response(lambda r: r.url.endswith("/karte/ja")):
        _ja(seite)
        seite.fill(feld, "kürzer und wärmer")
    with seite.expect_response(lambda r: r.url.endswith("/karte.json")):
        _neuer_stand(seite)
    _karte_da(seite)
    _meldung(seite, SPERRE_W)
    assert seite.locator("[data-neu-gespeichert]:visible").count() == 0
    with seite.expect_navigation():
        seite.fill(feld, "")
    assert "1 Szene wird neu gebaut." in seite.content()


@pytest.mark.parametrize("dauer,danach", [(0, "senden"), (0.8, "senden"), (0, "leeren")],
                         ids=["gleich", "spaet", "leeren"])
def test_abgelehnte_bitte_haelt_den_seitenwechsel_auf(lauf, seite, chat, monkeypatch, dauer, danach):  # noqa: F811
    """Waehrend der Wechsel wartet, lehnt der Server die Bitte ab, auch erst nachdem das Chatfeld wieder frei ist: die
    Seite bleibt mit dem Grund stehen, bis eine Bitte ankommt oder das Chatfeld wieder geleert ist."""
    _wunsch(chat, 2, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    seite.fill("vm-chat textarea", "und Szene 3")
    _ja(seite)
    _meldung(seite, CHAT_OFFEN)

    def weg(*werte, **benannt):
        time.sleep(dauer)
        raise daten.DatenFehler("nicht_erreichbar")
    seite.evaluate("window.nochDa = 1")
    with monkeypatch.context() as m:
        m.setattr(daten, "chat_bitte", weg)
        seite.press("vm-chat textarea", "Enter")
        _meldung(seite, CHAT_FEHLER)
        _warte(seite, "document.querySelector('.vm-chat-marke[data-marke=\"fehler\"]')")
    assert seite.evaluate("window.nochDa") == 1 and "und Szene 3" in seite.text_content("vm-chat")
    seite.fill("vm-chat textarea", "noch einmal")
    _meldung(seite, CHAT_OFFEN)
    with seite.expect_navigation():
        if danach == "senden":
            seite.press("vm-chat textarea", "Enter")
        else:
            seite.fill("vm-chat textarea", "")
    assert "1 Szene wird neu gebaut." in seite.content()


@pytest.mark.parametrize("danach", ["senden", "leeren"])
def test_ablehnung_geht_neben_einer_zweiten_bitte_nicht_verloren(lauf, seite, chat, danach):  # noqa: F811
    """Zwei Bitten sind unterwegs, die erste wird abgelehnt, danach kommt die zweite an: die Seite bleibt mit dem Grund
    stehen, bis wieder eine ankommt oder das Chatfeld geleert ist."""
    _wunsch(chat, 2, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    seite.fill("vm-chat textarea", "und Szene 3")
    _ja(seite)
    _meldung(seite, CHAT_OFFEN)
    seite.evaluate("window.nochDa = 1")
    weg, gehalten = "**/oberflaeche/chat", []
    seite.route(weg, lambda route: gehalten.append(route))
    for n, satz in enumerate(("und Szene 3", "und Szene 4"), 1):
        _warte(seite, "!document.querySelector('vm-chat textarea').disabled")
        seite.fill("vm-chat textarea", satz)
        seite.press("vm-chat textarea", "Enter")
        ende = time.monotonic() + 10
        while len(gehalten) < n:
            assert time.monotonic() < ende, "die Bitte ging nicht hinaus"
            seite.wait_for_timeout(40)
    for route, status, antwort in ((gehalten[0], 422, {"grund": "Nein."}), (gehalten[1], 200, {"kennung": "bitte:x"})):
        with seite.expect_event("requestfinished", lambda r: r.url.endswith("/oberflaeche/chat")):
            route.fulfill(status=status, json=antwort)
        seite.evaluate("new Promise((f) => setTimeout(f, 0))")
    seite.unroute(weg)
    _meldung(seite, CHAT_FEHLER)
    _warte(seite, "document.querySelector('.vm-chat-marke[data-marke=\"fehler\"]')")
    assert seite.evaluate("window.nochDa") == 1 and "Nein." in seite.text_content("vm-chat")
    seite.fill("vm-chat textarea", "noch einmal")
    _meldung(seite, CHAT_OFFEN)
    with seite.expect_navigation():
        if danach == "senden":
            seite.press("vm-chat textarea", "Enter")
        else:
            seite.fill("vm-chat textarea", "")
    assert "1 Szene wird neu gebaut." in seite.content()


def test_gehaltenes_enter_ist_kein_ja(lauf, seite, chat):  # noqa: F811
    """In der Ruhe gedrueckt und gehalten: auch danach loest die Wiederholung der Taste nichts aus."""
    _wunsch(chat, 2, "kürzer")
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, "„kürzer“")
    _bereit(seite)
    posts = _posts(seite)
    seite.evaluate("""() => { const echt = window.setTimeout;           // die Ruhe endet erst auf Zuruf
      window.setTimeout = (f, ms, ...rest) => {
        if (ms !== 500) return echt(f, ms, ...rest);
        window.ruheEnde = f; return 0; }; }""")
    seite.focus(JA)
    _wunsch(chat, 4, "heller")
    _neuer_stand(seite)
    _karte_da(seite, "„kürzer“", "„heller“")
    seite.keyboard.down("Enter")
    _meldung(seite, GEAENDERT)
    seite.keyboard.down("Enter")
    seite.evaluate("window.ruheEnde()")
    _bereit(seite)
    for _ in range(3):
        seite.keyboard.down("Enter")
    seite.keyboard.up("Enter")
    seite.evaluate("new Promise((f) => setTimeout(f, 0))")
    assert not posts and _probe_szene(lauf, F, 2)["stand"] == "fertig"
    with seite.expect_navigation():
        seite.keyboard.press("Enter")
    assert "2 Szenen werden neu gebaut." in seite.content()


def test_niedriges_fenster_chatfeld_und_ja_erreichbar(lauf, seite, chat, monkeypatch):  # noqa: F811
    """Ist das Fenster zu niedrig fuer Karte und Chat, rollt die Leiste; sonst nicht."""
    _zwoelf(monkeypatch)
    seite.set_viewport_size({"width": 1400, "height": 500})
    _oeffnen(seite, lauf["url"]["fertig"])
    _karte_da(seite, *["„kürzer, direkter anfangen“"] * 12)
    for teil in ("vm-chat textarea", JA, "vm-chat textarea"):
        seite.locator(teil).scroll_into_view_if_needed()
        r = seite.locator(teil).bounding_box()
        assert r["y"] >= 0 and r["y"] + r["height"] <= 500, (teil, r)
    # Was das Chatfenster selbst abschneidet, erreicht niemand: es rollt nicht
    assert seite.evaluate("(() => { const c = document.querySelector('.vm-chat');"
                          " return c.scrollHeight - c.clientHeight; })()") <= 0
    seite.set_viewport_size({"width": 1400, "height": 900})
    assert seite.evaluate("(() => { const l = document.querySelector('.chat-leiste');"
                          " return l.scrollHeight <= l.clientHeight; })()")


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
    _gehalten(seite, gehalten)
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
            _ja(seite)
            _meldung(seite, FEHLER)
            _warte(seite, f"!document.querySelector('{JA}').disabled")
            seite.unroute("**/karte/ja")
    assert seite.evaluate("window.nochDa") == 1 and _probe_szene(lauf, F, 2)["stand"] == "fertig"
    with seite.expect_navigation():
        _ja(seite)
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
