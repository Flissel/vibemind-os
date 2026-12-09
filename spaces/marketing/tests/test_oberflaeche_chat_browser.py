"""Gemeinsame Chat-Leiste im echten Browser (Stufe 1, 08.12.2026): chat_leiste.js an <vm-chat> auf den Seiten der
Oberflaeche, unter der echten CSP. Server: tests/leiste_schau.py (erfundene Daten, nur 127.0.0.1, kein Modell, kein
Dienst, keine Datenbank). Braucht ein headless Chromium (Playwright); ohne ueberspringt sich jeder Test.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Senden, das das Feld bis zur Antwort sperrt; eine Leiste ohne Etikett, ohne Einrueckung der Uebergabe oder ohne
Knopf; ein Knopf, der nicht in die Oberflaeche fuehrt; Einklappen, das den Seitenwechsel nicht ueberlebt; Inline-
Stil oder -Skript, das die CSP verletzt; ein Lesefehler ohne Hinweis oder mit schnellem Nachfragen; Lesen bei
verborgenem Dokument; die Einrichtung einer neuen Marke, deren Bitten nicht ankommen.
"""
from __future__ import annotations

import json
import re
import time

import pytest

from spaces.marketing.api.oberflaeche import assistent
from spaces.marketing.tests import leiste_schau

FENSTER = {"width": 1440, "height": 900}
CSP_WORTE = ("content security policy", "content-security-policy", "refused to")


def test_skript_ohne_html_aus_text_ohne_inline_stil_ohne_fremde_quellen():
    # Laeuft auch ohne Chromium: die Datei selbst
    js = assistent.LEISTE_JS.read_text(encoding="utf-8")
    for verboten in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function",
                     ".style", '"style"', "'style'", "http:", "https:", "localStorage", "import("):
        assert verboten not in js, verboten
    # Kein Text fuer die Seite im Skript: jeder Zeichenkettenwert ist ein Name, eine Adresse oder ein Zeichen
    code = re.sub(r"(^|\s)//.*$", "", js.split("\n", 1)[1], flags=re.M)    # ohne "use strict" und Kommentare
    texte = re.findall(r'"((?:[^"\\\n]|\\.)*)"', code)
    assert not [t for t in texte if " " in t.strip() and not t.startswith("; path=")], texte


def _chromium_da():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            p.chromium.launch(headless=True).close()
        return True
    except Exception:  # noqa: BLE001
        return False


@pytest.fixture(scope="module")
def browser():
    if not _chromium_da():
        pytest.skip("Chromium fehlt")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        yield b
        b.close()


@pytest.fixture(scope="module")
def adresse(browser):
    wo, stopp = leiste_schau.starten()
    yield wo
    stopp()


class Tab:
    """Eine Seite mit Bearer-Kopf, mitgeschriebener Konsole, Seitenfehlern, CSP-Meldungen und Lese-Anfragen."""

    def __init__(self, browser, adresse: str):
        self.adresse = adresse
        self.kontext = browser.new_context(viewport=FENSTER, extra_http_headers=leiste_schau.KOPF)
        self.seite = self.kontext.new_page()
        self.konsole: list[str] = []
        self.fehler: list[str] = []
        self.lesen: list[float] = []
        self.seite.on("console", lambda m: self.konsole.append(f"{m.type}: {m.text}"))
        self.seite.on("pageerror", lambda f: self.fehler.append(str(f)))
        self.seite.on("request", self._anfrage)
        # Meldet jede CSP-Verletzung, auch die ohne Konsolenzeile (Init-Skripte laufen ausserhalb der CSP)
        self.seite.add_init_script(
            "window.__csp = []; document.addEventListener('securitypolicyviolation',"
            " (e) => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI));")

    def _anfrage(self, anfrage) -> None:
        if "/oberflaeche/chat" in anfrage.url and ".json" in anfrage.url and anfrage.method == "GET":
            self.lesen.append(time.monotonic())

    def oeffnen(self, pfad: str) -> None:
        self.seite.goto(self.adresse + pfad)
        self.seite.wait_for_selector("vm-chat .vm-chat-eingabe", state="attached")    # eingeklappt unsichtbar

    def warten(self, ausdruck: str, sekunden: float = 10.0) -> None:
        """Bis der Ausdruck in der Seite wahr ist. Nicht wait_for_function: das braucht eval, und die CSP der Seite
        verbietet eval (zu Recht); evaluate geht ueber das DevTools-Protokoll."""
        ende = time.monotonic() + sekunden
        while not self.seite.evaluate(ausdruck):
            if time.monotonic() > ende:
                raise AssertionError(f"nicht erreicht binnen {sekunden} s: {ausdruck}")
            self.seite.wait_for_timeout(40)

    def paare(self, n: int) -> None:
        self.warten(f"document.querySelectorAll('vm-chat .vm-chat-paar').length === {n}")

    def feld_frei(self, sekunden: float) -> None:
        self.warten("!document.querySelector('vm-chat textarea').disabled", sekunden)

    def letztes_mit_etikett(self, text: str = "") -> None:
        self.warten("(() => { const p = [...document.querySelectorAll('vm-chat .vm-chat-paar')].pop();"
                    f" return !!(p && p.querySelector('.mk-etikett') && p.textContent.includes({json.dumps(text)}));"
                    " })()")

    def attr(self, name: str) -> str:
        return self.seite.get_attribute("vm-chat", name) or ""

    def zeitraffer(self, faktor: int) -> None:
        """Vor oeffnen(): jede Wartezeit der Seite (setTimeout) laeuft faktor-mal schneller - Takt, Sendefenster und
        Abbruch gleichermassen. Nur dieser Test, von aussen eingesetzt; das Skript selbst kennt keinen Testweg."""
        self.seite.add_init_script(
            "(() => { const echt = window.setTimeout.bind(window);"
            f" window.setTimeout = (f, ms, ...r) => echt(f, Math.round((Number(ms) || 0) / {int(faktor)}), ...r);"
            " })();")

    def festhalten(self, muster: str, methode: str, erste: int | None = None) -> list:
        """Anfragen auf muster (Regex) mit methode bleiben ohne Antwort (die ersten `erste`, None = alle); die
        festgehaltenen Routen kommen zurueck (z. B. zum spaeteren fulfill)."""
        gehalten: list = []

        def weiche(route) -> None:
            if route.request.method == methode and (erste is None or len(gehalten) < erste):
                gehalten.append(route)
            else:
                route.continue_()
        self.seite.route(re.compile(muster), weiche)
        return gehalten

    def letztes(self) -> dict:
        return self.seite.evaluate(
            "(() => { const p = [...document.querySelectorAll('vm-chat .vm-chat-paar')].pop();"
            " const t = p.querySelector('.vm-chat-text'), m = p.querySelector('.vm-chat-marke');"
            " return {satz: p.querySelector('.vm-chat-satz').textContent, text: t ? t.textContent : '',"
            " marke: m ? m.dataset.marke : '', etikett: !!p.querySelector('.mk-etikett')}; })()")

    def status(self) -> str:
        return self.seite.evaluate("document.querySelector('vm-chat .vm-chat-status').textContent")

    def csp(self) -> list[str]:
        return list(self.seite.evaluate("window.__csp || []"))

    def senden(self, text: str) -> None:
        feld = self.seite.locator("vm-chat textarea")
        feld.fill(text)
        feld.press("Enter")


@pytest.fixture
def tab(browser, adresse):
    leiste_schau.zuruecksetzen()
    t = Tab(browser, adresse)
    yield t
    t.kontext.close()
    leiste_schau.zuruecksetzen()


@pytest.mark.browser
def test_leiste_auf_plan_zeigt_hier_und_verlauf(tab):
    tab.oeffnen("/oberflaeche/plan?monat=2027-05")      # die Planseite setzt den gezeigten Monat als Bezug
    tab.paare(3)
    s = tab.seite
    assert s.inner_text("vm-chat .vm-chat-kopf") == "Hier: Kampagnenplan · Mai 2027"
    etiketten = s.locator("vm-chat .vm-chat-paar .vm-chat-satz .mk-etikett")
    assert etiketten.all_inner_texts() == ["Marke", "Reels", "Kampagnenplan"]
    assert etiketten.first.is_visible()
    # Satz steht hinter dem Etikett, beide in derselben Zeile
    assert s.locator("vm-chat .vm-chat-paar").first.locator(".vm-chat-satz").inner_text().endswith(
        "Mach die Farben etwas wärmer")
    kinder = s.locator("vm-chat .vm-chat-paar.mk-kind")
    assert kinder.count() == 1 and "Frühlingsclip im April" in kinder.inner_text()
    eltern_x = s.locator("vm-chat .vm-chat-paar").nth(1).bounding_box()["x"]
    assert kinder.bounding_box()["x"] > eltern_x + 5                       # eingerueckt
    knopf = s.locator("vm-chat .vm-chat-knopf")
    assert knopf.count() == 1 and knopf.inner_text() == "In Kampagnenplan ansehen"
    assert s.locator("vm-chat .vm-chat-marke[data-marke='fertig']").count() == 3
    knopf.click()
    s.wait_for_url(re.compile(r"^http://127\.0\.0\.1:\d+/oberflaeche/plan\?monat=2027-04$"))
    assert not tab.fehler


@pytest.mark.browser
def test_alle_marken_hat_eine_leiste_neben_reiter_und_liste(tab, monkeypatch):
    """Reiter "Alle Marken" (Markenseite Stufe 1): baut keinen eigenen Rahmen; die gemeinsame Leiste steht einmal
    rechts neben Reitern und Liste, ohne Skriptfehler und ohne CSP-Meldung."""
    # conftest setzt daten.marken_alle fuer jeden Test auf []; der Schau-Server laeuft im selben Prozess
    monkeypatch.setattr(leiste_schau.daten, "marken_alle", leiste_schau._ersatz()["marken_alle"])
    tab.oeffnen("/oberflaeche/marke?ansicht=alle")
    s = tab.seite
    assert s.locator("vm-chat").count() == 1 and s.locator("aside.chat-leiste").count() == 1
    assert s.inner_text("vm-chat .vm-chat-kopf") == "Hier: Marke"
    reiter, liste = s.locator(".marke-reiter"), s.locator("ul.marken-liste")
    assert reiter.is_visible() and liste.is_visible() and liste.locator("li").count() == 2
    leiste = s.locator("aside.chat-leiste").bounding_box()
    for teil in (reiter, liste):
        kasten = teil.bounding_box()
        assert kasten["x"] + kasten["width"] <= leiste["x"], (kasten, leiste)      # daneben, nicht darunter
    assert s.locator(".haupt .chat-leiste, .haupt .mit-chat").count() == 0          # kein zweiter Rahmen
    assert tab.csp() == [] and not tab.fehler


@pytest.mark.browser
def test_knopf_und_etikett_haben_den_stil_der_oberflaeche(tab):
    """Knopf wie ein leiser Knopf der Oberflaeche (Rahmen in --linie, kein Grau des Browsers), mit Abstand zur Marke;
    Etikett in der Schrift der Oberflaeche, nicht in der Monospace des Satzes."""
    tab.oeffnen("/oberflaeche/plan")
    tab.paare(3)
    werte = tab.seite.evaluate(
        "(() => { const k = document.querySelector('vm-chat .vm-chat-knopf');"
        " const m = k.parentElement.querySelector('.vm-chat-marke');"
        " const e = document.querySelector('vm-chat .vm-chat-satz .mk-etikett');"
        " const s = e.parentElement, ks = getComputedStyle(k), es = getComputedStyle(e), ss = getComputedStyle(s);"
        # vm-chat selbst hat "border: 1px solid var(--linie)": so steht --linie aufgeloest da
        " const linie = getComputedStyle(document.querySelector('vm-chat')).borderTopColor;"
        " const kb = k.getBoundingClientRect(), mb = m.getBoundingClientRect();"
        " return {rahmen: ks.borderTopColor, rahmenbreite: ks.borderTopWidth, grund: ks.backgroundColor,"
        " radius: ks.borderTopLeftRadius, schrift_knopf: ks.fontFamily, linie,"
        " abstand: mb.top >= kb.bottom ? 99 : mb.left - kb.right,"
        " schrift_etikett: es.fontFamily, schrift_satz: ss.fontFamily,"
        " groesse_etikett: parseFloat(es.fontSize), groesse_satz: parseFloat(ss.fontSize)}; })()")
    assert werte["rahmenbreite"] == "1px" and werte["radius"] == "10px"
    assert werte["grund"] in ("rgba(0, 0, 0, 0)", "transparent")
    assert werte["rahmen"] == werte["linie"], werte
    assert "Segoe UI" in werte["schrift_knopf"]
    assert werte["abstand"] >= 6, werte
    assert "monospace" in werte["schrift_satz"] and "monospace" not in werte["schrift_etikett"], werte
    assert "Segoe UI" in werte["schrift_etikett"]
    assert werte["groesse_etikett"] < werte["groesse_satz"]
    assert tab.csp() == [] and not tab.fehler


@pytest.mark.browser
def test_senden_sperrt_das_feld_nicht(tab):
    leiste_schau.senden_verzoegern(4.0)          # der Server laesst sich Zeit: das Feld darf trotzdem nicht warten
    tab.oeffnen("/oberflaeche/plan?monat=2027-05")      # die Planseite setzt den gezeigten Monat als Bezug
    tab.paare(3)
    feld = tab.seite.locator("vm-chat textarea")
    beginn = time.monotonic()
    tab.senden("Was steht im Mai an?")
    tab.feld_frei(1.5)
    assert time.monotonic() - beginn < 1.5           # weit unter den 4 s des Servers: das Feld wartet nicht
    assert feld.input_value() == ""
    letzte = tab.seite.locator("vm-chat .vm-chat-paar").last
    assert "Was steht im Mai an?" in letzte.locator(".vm-chat-satz").inner_text()
    assert letzte.locator(".vm-chat-marke").get_attribute("data-marke") == "angenommen"
    # Sobald der Server die Bitte hat, zeichnet die Leiste sie aus dem Stand: mit Etikett, weiter "angenommen"
    tab.letztes_mit_etikett("Was steht im Mai an?")
    letzte = tab.seite.locator("vm-chat .vm-chat-paar").last
    assert letzte.locator(".vm-chat-marke").get_attribute("data-marke") == "angenommen"
    assert letzte.locator(".mk-etikett").inner_text() == "Kampagnenplan · Mai 2027"
    assert tab.seite.locator("vm-chat .vm-chat-paar").count() == 4
    ((bitte),) = leiste_schau.gesendet()
    assert bitte["mandant"] == "alpha" and bitte["nachricht"] == "Was steht im Mai an?"
    assert bitte["bezug"] == {"bereich": "plan", "titel": "Kampagnenplan Mai 2027", "monat": "2027-05"}
    assert bitte["quelle"] == "leiste"
    assert not tab.fehler


@pytest.mark.browser
def test_einklappen_bleibt_beim_seitenwechsel(tab):
    tab.oeffnen("/oberflaeche/plan")
    tab.paare(3)
    s = tab.seite
    klappe = s.locator(".chat-klappe")
    assert klappe.get_attribute("aria-expanded") == "true"
    klappe.click()
    assert "zu" in (s.get_attribute(".mit-chat", "class") or "").split()
    assert klappe.get_attribute("aria-expanded") == "false"
    assert klappe.get_attribute("aria-label") == tab.attr("data-t-ausklappen")
    assert klappe.get_attribute("title") == tab.attr("data-t-ausklappen")
    assert not s.locator("vm-chat").is_visible()
    keks = {c["name"]: c for c in tab.kontext.cookies()}[assistent.COOKIE_LEISTE]
    assert keks["value"] == "zu" and keks["path"] == "/oberflaeche"
    # Seitenwechsel: das HTML der neuen Seite kommt schon eingeklappt
    html = tab.kontext.request.get(tab.adresse + "/oberflaeche/reels").text()
    assert 'class="mit-chat zu"' in html and 'aria-expanded="false"' in html
    tab.oeffnen("/oberflaeche/reels")
    assert "zu" in (s.get_attribute(".mit-chat", "class") or "").split()
    assert not s.locator("vm-chat").is_visible()
    s.locator(".chat-klappe").click()
    assert s.locator("vm-chat").is_visible()
    assert s.get_attribute(".chat-klappe", "aria-label") == tab.attr("data-t-einklappen")
    assert {c["name"]: c["value"] for c in tab.kontext.cookies()}[assistent.COOKIE_LEISTE] == "auf"
    html = tab.kontext.request.get(tab.adresse + "/oberflaeche/plan").text()
    assert 'class="mit-chat"' in html


@pytest.mark.browser
def test_punkt_eingeklappt_solange_eine_antwort_laeuft_oder_neu_ist(tab):
    tab.oeffnen("/oberflaeche/reels")
    tab.paare(3)
    punkt = tab.seite.locator(".chat-punkt")
    assert not punkt.is_visible()
    tab.seite.locator(".chat-klappe").click()
    tab.seite.wait_for_timeout(500)
    assert not punkt.is_visible()                       # nichts laeuft, nichts neu
    tab.seite.locator(".chat-klappe").click()
    tab.senden("Schlag drei Ideen für ein Reel vor")
    tab.paare(4)
    tab.letztes_mit_etikett("Schlag drei Ideen")
    tab.seite.locator(".chat-klappe").click()
    punkt.wait_for(state="visible", timeout=5000)        # eine Antwort laeuft
    leiste_schau.alle_fertig("Drei Ideen liegen bereit.")
    tab.warten("document.querySelector('vm-chat .vm-chat-paar:last-child .vm-chat-marke').dataset.marke"
               " === 'fertig'")
    assert punkt.is_visible()                           # seit dem Einklappen neu fertig
    tab.seite.locator(".chat-klappe").click()
    assert not punkt.is_visible()


@pytest.mark.browser
def test_keine_csp_verletzung(tab):
    for pfad in ("/oberflaeche/plan", "/oberflaeche/marke", "/oberflaeche/reels"):
        tab.oeffnen(pfad)
        tab.paare(3)
        tab.seite.locator(".chat-klappe").click()
        tab.seite.locator(".chat-klappe").click()
        assert tab.csp() == [], (pfad, tab.csp())
    tab.senden("Noch eine Frage zum Reel")
    tab.paare(4)
    tab.seite.wait_for_timeout(500)
    assert tab.csp() == []
    csp_zeilen = [z for z in tab.konsole if any(w in z.lower() for w in CSP_WORTE)]
    assert csp_zeilen == [] and tab.fehler == []


@pytest.mark.browser
def test_lesefehler_zeigt_den_text_und_liest_langsam_weiter(tab):
    leiste_schau.lesen_kaputt(True)
    tab.oeffnen("/oberflaeche/plan")
    status = tab.seite.locator("vm-chat .vm-chat-status")
    status.wait_for(state="visible", timeout=5000)
    assert status.inner_text() == tab.attr("data-t-nicht-lesbar")
    vorher = len(tab.lesen)
    tab.seite.wait_for_timeout(5000)
    assert len(tab.lesen) == vorher                     # langsamer Takt: keine Anfrage binnen 5 s
    assert tab.fehler == []


@pytest.mark.browser
def test_verborgenes_dokument_liest_nicht(tab):
    # document.hidden steuerbar machen (headless ist jede Seite sichtbar)
    tab.seite.add_init_script(
        "window.__verborgen = false;"
        "Object.defineProperty(document, 'hidden', {configurable: true, get: () => window.__verborgen});"
        "Object.defineProperty(document, 'visibilityState', {configurable: true,"
        " get: () => window.__verborgen ? 'hidden' : 'visible'});")
    tab.oeffnen("/oberflaeche/plan")
    tab.paare(3)
    tab.senden("Was steht im Juni an?")            # danach laeuft eine Antwort: schneller Takt
    tab.paare(4)
    tab.seite.wait_for_timeout(1000)
    ab = time.monotonic()
    tab.seite.wait_for_timeout(7000)
    schnell = [t for t in tab.lesen if t >= ab]
    assert 2 <= len(schnell) <= 3, schnell              # alle 3 s, nie oefter
    assert all(b - a >= 2.8 for a, b in zip(schnell, schnell[1:])), schnell
    tab.seite.evaluate("window.__verborgen = true; document.dispatchEvent(new Event('visibilitychange'))")
    still = len(tab.lesen)
    tab.seite.wait_for_timeout(7000)
    assert len(tab.lesen) == still                      # verborgen: gar nicht
    tab.seite.evaluate("window.__verborgen = false; document.dispatchEvent(new Event('visibilitychange'))")
    tab.seite.wait_for_timeout(3500)
    assert len(tab.lesen) > still                       # sichtbar: setzt fort


@pytest.mark.browser
def test_einrichtung_sendet_an_den_alten_weg(tab):
    tab.oeffnen(f"/oberflaeche/marke?einrichtung={leiste_schau.EINRICHTUNG}")
    assert tab.attr("data-senden").startswith("/oberflaeche/chat/marke?einrichtung=")
    assert tab.attr("data-stand").startswith("/oberflaeche/chat/marke.json?einrichtung=")
    tab.paare(1)
    assert tab.seite.inner_text("vm-chat .vm-chat-kopf") == assistent.TEXTE["de"]["leiste_einrichtung"]
    tab.senden("Die Anschrift reiche ich später nach")
    tab.feld_frei(1.0)
    tab.paare(2)
    tab.letztes_mit_etikett("Die Anschrift")
    letzte = tab.seite.locator("vm-chat .vm-chat-paar").last
    assert letzte.locator(".vm-chat-marke").get_attribute("data-marke") == "angenommen"
    assert leiste_schau.einrichtung_gesendet() == ["Die Anschrift reiche ich später nach"]
    assert leiste_schau.gesendet() == []                # nicht in den Verlauf der Firma
    assert tab.csp() == [] and tab.fehler == []


# --- Fix-Runde 1: haengende Abrufe, Ablehnung waehrend eines Neuzeichnens ---------------------------------------

GRUND = "Es warten schon fünf Bitten."


def _ist_fehlversuch(z: dict, satz: str, text: str) -> bool:
    return z["satz"].endswith(satz) and z["text"] == text and z["marke"] == "fehler" and not z["etikett"]


@pytest.mark.browser
def test_fruehe_ablehnung_ueberlebt_das_neuzeichnen(tab):
    # Der Server lehnt sofort ab, und der Verlauf hat sich geaendert: das Lesen nach dem Senden zeichnet neu
    # und darf die Zeile mit dem Grund nicht wegnehmen.
    tab.oeffnen("/oberflaeche/reels")
    tab.paare(3)
    leiste_schau.senden_ablehnen(GRUND)
    leiste_schau.zeile_anfuegen("Wie lang war der letzte Clip?", "Vierzig Sekunden.")
    tab.senden("Noch ein Reel bitte")
    tab.paare(5)
    assert _ist_fehlversuch(tab.letztes(), "Noch ein Reel bitte", GRUND), tab.letztes()
    assert "Wie lang war der letzte Clip?" in tab.seite.inner_text("vm-chat .vm-chat-verlauf")
    tab.seite.wait_for_timeout(3500)                    # ein weiteres Lesen: der Grund bleibt
    assert tab.seite.locator("vm-chat .vm-chat-paar").count() == 5
    assert _ist_fehlversuch(tab.letztes(), "Noch ein Reel bitte", GRUND)
    assert leiste_schau.gesendet() == [] and tab.fehler == []


@pytest.mark.browser
def test_kein_neuzeichnen_solange_eine_bitte_unterwegs_ist(tab):
    gehalten = tab.festhalten(r".*/oberflaeche/chat$", "POST")
    tab.oeffnen("/oberflaeche/reels")
    tab.paare(3)
    tab.senden("Noch ein Reel bitte")
    tab.paare(4)
    leiste_schau.zeile_anfuegen("Wie lang war der letzte Clip?", "Vierzig Sekunden.")
    n = len(tab.lesen)
    ende = time.monotonic() + 6
    while len(tab.lesen) <= n and time.monotonic() < ende:   # die Leiste liest den geaenderten Verlauf ...
        tab.seite.wait_for_timeout(50)
    assert len(tab.lesen) > n and len(gehalten) == 1
    tab.seite.wait_for_timeout(300)
    assert tab.seite.locator("vm-chat .vm-chat-paar").count() == 4      # ... zeichnet aber nicht neu
    assert tab.letztes()["satz"].endswith("Noch ein Reel bitte")
    gehalten[0].fulfill(status=422, content_type="application/json", body=json.dumps({"grund": GRUND}))
    tab.paare(5)                                        # jetzt: neue Zeile des Servers und der Fehlversuch
    assert _ist_fehlversuch(tab.letztes(), "Noch ein Reel bitte", GRUND), tab.letztes()
    assert "Wie lang war der letzte Clip?" in tab.seite.inner_text("vm-chat .vm-chat-verlauf")


@pytest.mark.browser
def test_haengendes_lesen_bricht_ab_und_liest_weiter(tab):
    tab.zeitraffer(20)                                  # Abbruch 15 s -> 0,75 s, langsamer Takt 30 s -> 1,5 s
    gehalten = tab.festhalten(r".*/oberflaeche/chat\.json", "GET", erste=1)
    tab.oeffnen("/oberflaeche/plan")
    tab.warten("document.querySelector('vm-chat .vm-chat-status').textContent.length > 0", 5)
    assert tab.status() == tab.attr("data-t-nicht-lesbar") and len(gehalten) == 1
    assert tab.seite.locator("vm-chat .vm-chat-paar").count() == 0
    tab.paare(3)                                        # das naechste Lesen gelingt
    tab.warten("document.querySelector('vm-chat .vm-chat-status').textContent === ''", 5)
    assert tab.fehler == []


@pytest.mark.browser
def test_haengendes_senden_endet_als_nicht_angekommen(tab):
    tab.zeitraffer(20)
    gehalten = tab.festhalten(r".*/oberflaeche/chat$", "POST")
    tab.oeffnen("/oberflaeche/plan")
    tab.paare(3)
    tab.senden("Kommt das an?")
    tab.feld_frei(1.5)
    tab.paare(4)
    tab.warten("[...document.querySelectorAll('vm-chat .vm-chat-paar')].pop()"
               ".querySelector('.vm-chat-marke').dataset.marke === 'fehler'", 5)
    assert _ist_fehlversuch(tab.letztes(), "Kommt das an?", tab.attr("data-t-nicht-angekommen")), tab.letztes()
    assert len(gehalten) == 1 and leiste_schau.gesendet() == [] and tab.fehler == []


# --- Stoppen (Stufe 2, Task 7) -----------------------------------------------------------------------

def _knoepfe_der_letzten_zeile(tab) -> list[str]:
    return tab.seite.evaluate(
        "[...[...document.querySelectorAll('vm-chat .vm-chat-paar')].pop()"
        ".querySelectorAll('.vm-chat-knopf')].map((k) => k.textContent)")


@pytest.mark.browser
def test_stoppen_knopf_bei_laufender_runde(tab):
    """Eine laufende Bitte zeigt "Stoppen" statt des Knopfs aus angelegt (vm-chat kann einen Knopf je Zeile). Ein
    Klick schickt POST mit X-CSRF und dem Formularfeld kennung an data-stoppen; danach liest die Leiste neu und die
    Zeile zeigt "Gestoppt"."""
    bid = leiste_schau.runde_laeuft("Plane drei Posts im Mai", angelegt=[
        {"bereich": "plan", "bezug": {"bereich": "plan", "monat": "2027-05"}, "titel": "Mai"}])
    tab.oeffnen("/oberflaeche/plan")
    tab.paare(4)
    assert tab.attr("data-stoppen") == "/oberflaeche/chat/stoppen" and tab.attr("data-t-stoppen") == "Stoppen"
    assert _knoepfe_der_letzten_zeile(tab) == ["Stoppen"]                  # Stopp vor "In ... ansehen"
    knopf = tab.seite.locator("vm-chat .vm-chat-paar").last.locator(".vm-chat-knopf")
    with tab.seite.expect_request(lambda r: r.url.endswith("/oberflaeche/chat/stoppen")
                                  and r.method == "POST") as info:
        knopf.click()
    anfrage = info.value
    assert anfrage.headers.get("x-csrf") == tab.attr("data-csrf") and anfrage.headers["x-csrf"]
    assert anfrage.post_data == f"kennung=bitte%3A{bid}"
    tab.warten("(() => { const p = [...document.querySelectorAll('vm-chat .vm-chat-paar')].pop();"
               " return (p.querySelector('.vm-chat-text') || {}).textContent === 'Gestoppt'; })()")
    assert leiste_schau.gestoppt() == [("alpha", bid)]
    letzte = tab.letztes()
    assert letzte["satz"].endswith("Plane drei Posts im Mai") and letzte["marke"] == "fehler"
    assert _knoepfe_der_letzten_zeile(tab) == ["In Kampagnenplan ansehen"]   # gestoppt: wieder der Knopf aus angelegt
    assert tab.csp() == [] and tab.fehler == []


@pytest.mark.browser
def test_kein_stopp_knopf_bei_newsletter_zeile(tab):
    """newsletter:-Zeilen haben auch kann ["stoppen"] (107), stoppen aber ueber den Editor: kein Knopf in der Leiste."""
    leiste_schau.runde_laeuft("Kürzer bitte", art="newsletter")
    tab.oeffnen("/oberflaeche/plan")
    tab.paare(4)
    tab.letztes_mit_etikett("Kürzer bitte")
    assert _knoepfe_der_letzten_zeile(tab) == []
    assert tab.seite.locator("vm-chat .vm-chat-knopf").all_inner_texts() == ["In Kampagnenplan ansehen"]
    assert leiste_schau.gestoppt() == [] and tab.csp() == [] and tab.fehler == []


# --- Breite der Leiste (Stufe 2) ---------------------------------------------------------------------

@pytest.fixture
def seite_mit_groesse(browser, adresse):
    """Oeffnet die Plan-Seite des Schau-Servers in einem neuen Kontext mit diesem Fenster (breite x hoehe)."""
    leiste_schau.zuruecksetzen()
    kontexte: list = []

    def oeffnen(breite: int, hoehe: int):
        kontext = browser.new_context(viewport={"width": breite, "height": hoehe},
                                      extra_http_headers=leiste_schau.KOPF)
        kontexte.append(kontext)
        s = kontext.new_page()
        s.goto(adresse + "/oberflaeche/plan")
        s.wait_for_selector("vm-chat .vm-chat-eingabe", state="attached")
        return s
    yield oeffnen
    for kontext in kontexte:
        kontext.close()
    leiste_schau.zuruecksetzen()


@pytest.mark.browser
@pytest.mark.parametrize("breite,hoehe", [(2560, 1440), (1920, 1080)])
def test_leiste_am_rechten_rand(seite_mit_groesse, breite, hoehe):
    leiste = seite_mit_groesse(breite, hoehe).locator("aside.chat-leiste").bounding_box()
    assert leiste["x"] + leiste["width"] >= breite - 24
    assert 22 * 16 <= leiste["width"] <= 36 * 16


@pytest.mark.browser
def test_unter_1100_wie_heute(seite_mit_groesse):
    s = seite_mit_groesse(1000, 800)
    haupt, leiste = s.locator(".haupt").bounding_box(), s.locator("aside.chat-leiste").bounding_box()
    assert leiste["y"] >= haupt["y"] + haupt["height"] - 1     # Leiste unter dem Inhalt
