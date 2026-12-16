"""Pruefung von stilblatt.css ohne Modell: Erlaubnisliste und Kontrast.

Kein Modell, kein Netz: geprueft wird nur Text gegen Regeln und gegen die Farben, die die Werkbank selbst setzt.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from spaces.marketing.claw import video_slides
from spaces.video.regie.skills import stilblatt

MUSTER_ORDNER = Path(__file__).resolve().parents[1] / "regie" / "skills" / "muster" / "muster-erklaer"
VORLAGEN_ORDNER = Path(video_slides.__file__).resolve().parent.parent / "video_werkbank" / "vorlagen"
_KLASSE_IM_HTML = re.compile(r'class="([^"]*)"')
_KLASSE_IM_CSS = re.compile(r"\.([a-z][a-z0-9-]*)")
_AUSSEHEN = {"akzent": {"wert": "#4C8DFF", "herkunft": "geschlossen"}}


def _muster_css() -> str:
    return (MUSTER_ORDNER / "stilblatt.css").read_text(encoding="utf-8")


def _muster_aussehen() -> dict[str, Any]:
    return json.loads((MUSTER_ORDNER / "stil.json").read_text(encoding="utf-8-sig"))["aussehen"]


def _klassen_im_html(text: str) -> set[str]:
    return {k for wert in _KLASSE_IM_HTML.findall(text) for k in re.sub(r"%%\w+%%", " ", wert).split()}


def _volle_komposition(nr: int, hell: bool) -> str:
    """Eine Szene mit allen neun Vorlagen, Erklaer-Rahmen, Figur, Bildern, Karte und Blende."""
    felder: dict[str, dict[str, Any]] = {
        "titel": {"zeile": "Musterfirma erklärt", "unterzeile": "Ein erfundenes Beispiel", "bilder": ["a.png"]},
        "stichpunkte": {"ueberschrift": "Drei Schritte", "punkte": ["Erstens", "Zweitens", "Drittens"],
                        "mehr": "Weiter im nächsten Teil"},
        "zahl": {"zahl": "42", "einheit": "Prozent", "erklaerung": "Ein erfundener Wert"},
        "zitat": {"zitat": "Ein ruhiger Satz.", "von": "Musterfirma"},
        "vergleich": {"links": {"titel": "Vorher", "punkte": ["Langsam"]},
                      "rechts": {"titel": "Nachher", "punkte": ["Schnell"]}},
        "agenda": {"punkte": ["Start", "Mitte", "Ende"], "aktiv": 2},
        "code": {"ueberschrift": "Beispiel", "datei": "beispiel.py", "zeilen": ["a = 1", "b = 2"], "markiert": [1]},
        "ausgaenge": {"ueberschrift": "Wie weiter", "tiefer": "Beispiel", "seitlich": "Baustein", "zurueck": "Start",
                      "zurueck_bei": "1:00"},
        "bildschirm": {"bild_name": "bild.png", "unterschrift": "Eine Oberfläche", "ueberschrift": "So sieht es aus"},
    }
    plan = [video_slides.Schritt(v, felder[v], 2.0 * i, 2.0, [2.0 * i + 1.0])
            for i, v in enumerate(video_slides.VORLAGEN)]
    erklaer = {"firma": "Musterfirma", "titel": "Ein Thema", "stufe": "Stufe", "stufe_nr": 1, "stufen": 3,
               "figur": "tux", "figur_name": "Figur", "figur_gross": True}
    marke = {"akzent": "#FFE14D" if hell else "#4C8DFF", "grund_art": "hell" if hell else "dunkel"}
    szene = {"nr": nr, "uebergang": "blende"}
    return video_slides.komposition(szene, plan, marke, "ton.wav", 20.0, erklaer=erklaer)


# --- Muster und Listen ----------------------------------------------------------------------


def test_muster_stilblatt_besteht() -> None:
    css = _muster_css()
    assert stilblatt.stilblatt_pruefen(css) == []
    assert stilblatt.kontrast_pruefen(css, _muster_aussehen()) == []
    assert len(css.splitlines()) <= 30
    assert "\r" not in css


@pytest.mark.parametrize("akzent", ["#FFE14D", "#00C2A8", "#1A1A1A", "#FF3366"])
def test_muster_stilblatt_besteht_mit_jedem_akzent(akzent: str) -> None:
    assert stilblatt.kontrast_pruefen(_muster_css(), {"akzent": {"wert": akzent}}) == []


def test_klassen_der_vorlagen_sind_erlaubt() -> None:
    dateien = [VORLAGEN_ORDNER / f"{v}.html" for v in video_slides.VORLAGEN] + [VORLAGEN_ORDNER / "rahmen.html"]
    klassen: set[str] = set()
    for datei in dateien:
        klassen |= _klassen_im_html(datei.read_text(encoding="utf-8"))
    assert klassen, "keine Klassen gefunden"
    assert klassen <= set(stilblatt.ERLAUBTE_KLASSEN) | {"logo"}, klassen - set(stilblatt.ERLAUBTE_KLASSEN)


def test_klassen_der_komposition_sind_erlaubt() -> None:
    klassen: set[str] = set()
    for nr in (1, 2, 3):
        for hell in (False, True):
            klassen |= _klassen_im_html(_volle_komposition(nr, hell))
    assert klassen <= set(stilblatt.ERLAUBTE_KLASSEN) | {"logo"}, klassen - set(stilblatt.ERLAUBTE_KLASSEN)


def test_erlaubte_klassen_gibt_es_in_der_werkbank() -> None:
    css = (VORLAGEN_ORDNER / "stil.css").read_text(encoding="utf-8") + (VORLAGEN_ORDNER / "erklaer.css").read_text(
        encoding="utf-8")
    vorhanden = set(_KLASSE_IM_CSS.findall(css))
    for nr in (1, 2, 3):
        for hell in (False, True):
            vorhanden |= _klassen_im_html(_volle_komposition(nr, hell))
    assert "logo" not in stilblatt.ERLAUBTE_KLASSEN
    assert set(stilblatt.ERLAUBTE_KLASSEN) <= vorhanden, set(stilblatt.ERLAUBTE_KLASSEN) - vorhanden
    assert len(set(stilblatt.ERLAUBTE_KLASSEN)) == len(stilblatt.ERLAUBTE_KLASSEN)


def test_variablen_gibt_es_in_der_werkbank() -> None:
    werte = stilblatt.farbwerte("dunkel", video_slides.VORGABE_AKZENT)
    assert set(werte) == set(stilblatt.MARKEN_VARIABLEN) and len(stilblatt.MARKEN_VARIABLEN) == 12
    assert stilblatt.LESBARE_VARIABLEN[:len(stilblatt.MARKEN_VARIABLEN)] == stilblatt.MARKEN_VARIABLEN
    text = _volle_komposition(1, False) + (VORLAGEN_ORDNER / "erklaer.css").read_text(encoding="utf-8")
    for name in stilblatt.LESBARE_VARIABLEN:
        assert f"var({name}" in text or f"{name}:" in text, name
    assert stilblatt.EIGENE_VARIABLE.fullmatch("--skill-flaeche")
    assert not stilblatt.EIGENE_VARIABLE.fullmatch("--akzent")
    assert (stilblatt.STILBLATT_MAX, stilblatt.KONTRAST_MIN) == (20_000, 4.5)


# --- Erlaubnisliste -------------------------------------------------------------------------


@pytest.mark.parametrize("css, satzteil", [
    (".kopf { background: url(x.png) }", "url("), ('@import "a.css";', "@import"),
    ("@font-face { src: local(x) }", "@font-face"), (".kopf { color: red }", "red"),
    (".kopf { color: #ff0000 }", "#"), (".kopf { color: rgb(1,2,3) }", "rgb("),
    (".fremd { opacity: .5 }", ".fremd"), ("#szene { opacity: .5 }", "#"),
    (".kopf { font-size: 200px }", "font-size"), (".logo { opacity: 0 }", "Logo"),
    (":root { --skill-a: 1px }", ":root"), (".kopf { --akzent: var(--text) }", "--akzent"),
    (".kopf { color: var(--fremd) }", "--fremd"), (".kopf { width: expression(1) }", "expression"),
    ('.kopf::before { content: "Name" }', "content"), (".kopf { color: var(--text) !important }", "!important"),
    (".kopf { color: var(--text)", "Klammer"), ("@media (min-width: 1px) { .kopf { opacity: 1 } }", "@media"),
    ("@keyframes rein { from { opacity: 0 } }", "skill-"), (".kopf { animation: pop 1s }", "pop"),
    ("/* https://example.org */ .kopf { opacity: 1 }", "://"),
])
def test_abgelehnt(css: str, satzteil: str) -> None:
    fehler = stilblatt.stilblatt_pruefen(css)
    assert any(satzteil in satz for satz in fehler), fehler


@pytest.mark.parametrize("css", [
    ".kopf { background: u\\72l(x) }",
    ".KOPF { BACKGROUND: URL(x) }",
    "@Import 'a';",
    ".kopf{}</style><script>",
])
def test_versteckte_adresse_wird_abgelehnt(css: str) -> None:
    assert stilblatt.stilblatt_pruefen(css)


# Die erlaubten Formen des Bauplans, nach den Entscheidungen R-A (keine Pseudo-Elemente) und R-B (Keyframes nur mit
# dem Schritt from) und Runde 3 (keine Rahmenbreite): eine Linie faerbt nur eine Linie der Werkbank um, die
# Einblendung endet im normalen Zustand.
@pytest.mark.parametrize("css", [
    ".spalte { border-top-color: var(--akzent) }",
    "@keyframes skill-auf { from { opacity: 0; transform: translateY(20px) } }"
    " .punkte li { animation: skill-auf .4s ease-out both }",
    ".kopf { --skill-flaeche: var(--akzent); }",
])
def test_erlaubte_formen(css: str) -> None:
    assert stilblatt.stilblatt_pruefen(css) == []


def test_leeres_stilblatt_ist_erlaubt() -> None:
    assert stilblatt.stilblatt_pruefen("") == []
    assert stilblatt.stilblatt_pruefen("/* nur ein Kommentar */\n") == []


def test_zu_langes_stilblatt() -> None:
    fehler = stilblatt.stilblatt_pruefen("/*" + "a" * stilblatt.STILBLATT_MAX + "*/")
    assert len(fehler) == 1 and str(stilblatt.STILBLATT_MAX) in fehler[0], fehler


def test_saetze_wiederholen_keinen_langen_text() -> None:
    fehler = stilblatt.stilblatt_pruefen(".kopf { color: " + "x" * 500 + " }")
    assert fehler and all(len(satz) <= 300 for satz in fehler), fehler
    fehler = stilblatt.stilblatt_pruefen("." + "k" * 500 + " { opacity: 1 }")
    assert fehler and all(len(satz) <= 300 for satz in fehler), fehler


def test_stilblatt_pruefen_wirft_nie() -> None:
    assert stilblatt.stilblatt_pruefen(None)  # type: ignore[arg-type]
    assert stilblatt.stilblatt_pruefen(123)  # type: ignore[arg-type]
    assert stilblatt.stilblatt_pruefen("}{")
    assert stilblatt.stilblatt_pruefen("{}")
    assert stilblatt.stilblatt_pruefen("/* offen")
    assert stilblatt.stilblatt_pruefen(".a { .b { .c { opacity: 1 } } }")
    assert stilblatt.stilblatt_pruefen("@keyframes skill-a { }")
    assert stilblatt.stilblatt_pruefen("@keyframes skill-a { from { } } .kopf { animation: , }")


# Umgehungsversuche (Selbstpruefung): jeder kam an den Regeln der Aufgabe vorbei und ist jetzt geschlossen.
@pytest.mark.parametrize("css, satzteil", [
    # Logo ueber Nachbarn, Elemente oder Pseudoklassen statt ueber .logo
    (".kopfzeile img { opacity: .7 }", "img braucht eine Klasse"),
    (".firma + img { opacity: .7 }", "+"),
    (".kopfzeile > :last-child { opacity: .7 }", "Element oder eine Klasse"),
    (".kopf { .logo { opacity: 0 } }", "verschachtelt"),
    (".erklaer span { border-radius: 4px }", "ohne Klasse"),                 # trifft die Firma in der Kopfzeile
    (".schritt ~ div { border-radius: 4px }", "~"),                          # Nachbarn: Kopfzeile, Blende
    # Ebenen und Huellen als letzter Teil
    (".stufen::after { content: \"\"; position: absolute; top: -60px; right: 0; width: 120px; height: 12px }",
     "Umgebung"),
    ("@keyframes skill-hoch { from { opacity: 0; transform: translateY(-120px) } } .mehr { animation: skill-hoch .4s"
     " both }",
     "Umgebung"),
    # Rahmen der Marke und der ganzen Szene (enthaelt das Logo oder deckt alles ab)
    (".kopfzeile { border-radius: 4px }", "Rahmen"),
    (".erklaer { border-radius: 4px }", "Rahmen"),
    (".blende { animation: none }", "Rahmen"),
    (".blende.aus { animation-duration: .4s }", "Rahmen"),
    # Text ausblenden
    (".kopf { opacity: 0 }", "opacity"),
    ("@keyframes skill-weg { to { opacity: 0 } } .kopf { animation: skill-weg .4s both }", "genau ein Schritt"),
    ("@keyframes skill-weg { from { opacity: 0; transform: scale(0) } } .kopf { animation: skill-weg .4s both }",
     "scale"),
    ("@keyframes skill-auf { from { opacity: 0 } } .kopf { animation: skill-auf .4s reverse both }", "reverse"),
    ("@keyframes skill-auf { from { opacity: 0 } } .kopf { animation: skill-auf .4s infinite }", "infinite"),
    ("@keyframes skill-auf { from { opacity: 0 } } .kopf { animation: skill-auf .4s 9 alternate }", "alternate"),
    ("@keyframes skill-auf { from { opacity: 0 } } .kopf { animation: skill-auf .4s 1000 }", "1000"),
    ("@keyframes skill-a { from { opacity: var(--skill-o) } }", "var("),
    ("@keyframes skill-a { from { opacity: 2 } }", "0 bis 1"),
    (".kopf { animation-delay: 30s }", "Verzögerung „30s“"),
    (".kopf { animation-delay: calc(var(--d) + 1s + 1s + 1s) }", "calc("),
    (".kopf { animation-delay: var(--zoom-dauer) }", "var(--d)"),
    (".kopf { animation-delay: calc(var(--d) + var(--d)) }", "calc("),
    (".kopf { animation-delay: calc(var(--d) * 9) }", "*"),
    (".kopf { animation: var(--skill-a) }", "var("),
    (".kopf { animation: skill-a .4s both, skill-b .4s both }", "ohne Komma"),
    # Text umfaerben, ohne dass die Kontrastpruefung es sieht
    (".kopf { color: transparent }", "color"),
    (".kopf { color: var(--linie) }", "--linie"),
    (".kopf { --skill-x: var(--linie); color: var(--skill-x) }", "--skill-x"),
    (".kopf { color: var(--skill-fehlt) }", "--skill-fehlt"),
    (".kopf { --skill-a: var(--skill-b) }", "--skill-a"),
    (".kopf { --skill-a: 120px }", "--skill-a"),
    (".kopf { background: var(--skill-x, var(--text)) }", "Ersatzwert"),
    (".kopf { color: var(--text, #000000) }", "#"),
    # Masse, die Text zudecken oder abschneiden
    (".kopf { border-radius: 3000px }", "3000px"),
    (".kopf { border-radius: calc(16px * 100) }", "calc("),
    (".kopf { border-radius: var(--code-px) }", "var("),
    (".kopf { border-radius: 50vw }", "50vw"),
    # Zeichen, die CSS anders liest als dieser Zerleger
    (".kopf\u00a0{ border-radius: 4px }", "Zeichen"),
    (".kopf { border-radius:\u00a04px }", "Zeichen"),
    ("@im/**/port 'a';", "@im"),
    (".kopf { border-radius: 1e0 }", "1e0"),
    ("@-webkit-keyframes skill-a { from { opacity: 1 } }", "@-webkit-keyframes"),
    # Weitere Eigenschaften und Werte
    ("@keyframes skill-a { from { opacity: 0; color: var(--text) } }", "color"),
    (".kopf { font-family: var(--schrift-text), serif }", "font-family"),
    (".kopf { font-weight: 900 }", "font-weight"),
    (".kopf:hover { border-radius: 4px }", ":hover"),
    ("html .kopf { border-radius: 4px }", "html"),
    (".kopf { border-radius: 4px } stray", "stray"),
    ("@keyframes skill-a { 120% { opacity: 1 } }", "120%"),
])
def test_umgehung_abgelehnt(css: str, satzteil: str) -> None:
    fehler = stilblatt.stilblatt_pruefen(css)
    assert any(satzteil in satz for satz in fehler), fehler


@pytest.mark.parametrize("css", [
    "@keyframes skill-auf { from { opacity: 0 } }"
    " .rein { animation: skill-auf .4s ease-out both; animation-delay: var(--d, 0s) }",
    "@keyframes skill-puls { 0% { opacity: 0; transform: scale(1.1) } }"
    " .punkte .marke { animation: skill-puls .4s ease-in-out 1 both }",
    "@keyframes skill-weg { from { opacity: 0; transform: translate(-120px, 120px) scale(.5) } }",
    "@keyframes skill-a { from { opacity: 0 } } .kopf { animation: skill-a .4s 0s both }",
    ".zoom .inhalt { color: var(--text) }",
    ".kopf { --skill-farbe: var(--akzent-text); color: var(--skill-farbe) }",
    ".codekarte { border-radius: 24px / 12px; border-style: none }",
    ".spalte.rechts > .punkte li:first-child { text-decoration: underline; text-decoration-color: var(--akzent) }",
    ".kopf { animation-delay: var(--d, 0s); border-bottom-color: var(--linie) }",
    ".unter { font-style: italic }",
])
def test_erlaubte_formen_bleiben_erlaubt(css: str) -> None:
    assert stilblatt.stilblatt_pruefen(css) == []


_BALKEN = 'content: ""; position: absolute; bottom: 60px; {seite}: 0; width: 120px; height: 16px;' \
    " border: 12px solid var(--grund); box-shadow: 0 0 0 12px var(--grund)"
_HOCH = "@keyframes skill-h { from { opacity: 0; transform: translateY(-70px) } }"


# Review zu Aufgabe 2, Runde 1: jede Eingabe bestand beide Pruefungen und deckte Firma oder Logo zu, hielt Text auf
# Dauer verborgen oder machte ihn unlesbar. Geschlossen durch Weglassen (Entscheidung: weniger erlauben).
@pytest.mark.parametrize("css, satzteil", [
    # 1 Schritte (seit Runde 2: genau ein Schritt from)
    ("@keyframes skill-weg { 100.0% { opacity: 0 } } .kopf { animation: skill-weg .4s both }", "genau ein Schritt"),
    ("@keyframes skill-h { 100.0% { transform: translateY(-70px) } } .stufen { animation: skill-h .4s both }",
     "genau ein Schritt"),
    ("@keyframes skill-a { 05% { opacity: 1 } }", "genau ein Schritt"),
    ("@keyframes skill-a { 101% { opacity: 1 } }", "genau ein Schritt"),
    # 2 Ebenen und Huellen nur als Umgebung
    (".stufen::after { " + _BALKEN.format(seite="right") + " }", "Umgebung"),
    (".schild::before { " + _BALKEN.format(seite="left") + " }", "Umgebung"),
    (".m0 { animation: none }", "Umgebung"),
    ("@keyframes skill-d { from { opacity: 0; transform: scale(1.5) translate(120px, 120px) } } .bewegung { animation:"
     " skill-d"
     " .4s both }", "Umgebung"),
    ("@keyframes skill-d { from { opacity: 0; transform: scale(1.5) } } .schritt { animation: skill-d .4s both }",
     "Umgebung"),
    ("@keyframes skill-d { from { opacity: 0; transform: scale(1.5) } } .clip { animation: skill-d .4s both }",
     "Umgebung"),
    (".figur .gross { border-radius: 4px }", "Umgebung"),
    # 3 keine Richtung, keine Wiederholung; gleiche Masse in jedem Schritt
    (_HOCH + " .stufen { animation: skill-h .4s reverse both }", "reverse"),
    (_HOCH + " .schild { animation: skill-h .4s 2 alternate both }", "alternate"),
    (_HOCH + " .kopf { animation: skill-h .4s 2 both }", "Wiederholungszahl 2"),
    (_HOCH + " .kopf { animation: skill-h .4s alternate-reverse both }", "alternate-reverse"),
    ("@keyframes skill-h { 0%, 99% { transform: translateY(-70px) } to { transform: translateY(0) } }"
     " .schild { animation: skill-h .4s linear infinite }", "infinite"),
    (".kopf { animation-iteration-count: 1 }", "animation-iteration-count"),
    (".kopf { animation-direction: normal }", "animation-direction"),
    ("@keyframes skill-s { from { opacity: 0; transform: scale(.1) } }", "scale"),
    ("@keyframes skill-s { from { opacity: 0; transform: translateY(-200px) } }", "200px"),
    ("@keyframes skill-s { from { opacity: 0; transform: scale(-1) } }", "Vorzeichen"),
    # 4 nur benannte Kurven
    (".kopf { animation-timing-function: cubic-bezier(0, 1000, 1, 1000) }", "cubic-bezier("),
    (".kopf { animation: skill-a .4s steps(2) both }", "steps("),
    # 5 ein translate, ein scale, kein rotate
    ("@keyframes skill-r { from { opacity: 0; transform: translateX(120px) translateX(120px) } }", "ein translate"),
    ("@keyframes skill-r { from { opacity: 0; transform: scale(1.5) scaleX(1.5) } }", "ein scale"),
    ("@keyframes skill-r { from { opacity: 0; transform: rotate(30deg) } }", "rotate("),
    ("@keyframes skill-r { from { opacity: 0; transform: translate(120px) translateY(120px) } }", "ein translate"),
    (".kopf { border-radius: 2em }", "2em"),
    # 6 Farben nur als var(<Farbe>), Farbwoerter nirgends; color nur an einem letzten Teil mit Klasse
    (".kopf { color: currentcolor }", "currentcolor"),
    (".kopf { color: inherit }", "inherit"),
    (".kopf { border-color: initial }", "initial"),
    (".kopf { border-top-color: unset }", "unset"),
    (".kopf { text-decoration-color: currentcolor }", "currentcolor"),
    (".mehr { background: transparent }", "transparent"),
    (".schild { background: unset }", "unset"),
    (".v2 .deko { background: none }", "background"),
    (".kopf { background: var(--text) var(--grund) }", "background"),
    (".kopf { border-top-color: transparent }", "transparent"),
    (".kopf { --skill-a: transparent }", "--skill-a"),
    (".schritt b { color: var(--akzent-text) }", "color nur"),
    (".clip span { color: var(--akzent-text) }", "color nur"),
    (".punkte li { color: var(--text) }", "color nur"),
    # 7 opacity nur im Schritt from
    (".schritt { opacity: .6 } .bewegung { opacity: .6 } .inhalt { opacity: .6 } .punkte li { opacity: .6 }",
     "opacity"),
    ("@keyframes skill-x { from { opacity: 0 } 50% { opacity: .5 } to { opacity: 1 } }", "genau ein Schritt"),
    ("@keyframes skill-x { 0%, 50% { opacity: 0 } }", "genau ein Schritt"),
    # 8 Schatten (seit Runde 3 gar nicht), text-decoration ohne Laengen
    (".kopf { text-shadow: " + ", ".join(["12px 12px 12px var(--text)", "-12px -12px 12px var(--text)"] * 4
                                         + ["12px -12px 12px var(--text)"]) + " }", "text-shadow"),
    (".kopf { box-shadow: 0 0 2px var(--text), inset 0 0 2px var(--text) }", "box-shadow"),
    (".kopf { animation: skill-a .4s both, skill-b .4s both }", "ohne Komma"),
    (".punkte li { text-decoration: underline 120px var(--text) }", "Längen"),
    (".kopf { text-decoration: underline var(--text) var(--grund) }", "eine Farbe"),
])
def test_review_runde_1_abgelehnt(css: str, satzteil: str) -> None:
    fehler = stilblatt.stilblatt_pruefen(css)
    assert any(satzteil in satz for satz in fehler), fehler


# Review zu Aufgabe 2, Runde 2: wieder durch Weglassen geschlossen (Entscheidungen R-A bis R-F).
@pytest.mark.parametrize("css, satzteil", [
    # R-A keine Pseudo-Elemente
    (".kopf::before { content: \"\"; position: absolute; top: -100px; left: 56px; width: 120px; height: 16px;"
     " background: var(--text); border: 12px solid var(--text); box-shadow: 0 0 0 12px var(--text) }", "::before"),
    (".kopf::after { content: \"\"; position: absolute; right: 120px; bottom: 80px; width: 120px; height: 16px;"
     " background: var(--text) }", "::after"),
    (".kopf:before { border-radius: 4px }", ":before"),
    (".kopf:after { border-radius: 4px }", ":after"),
    (".punkte li::marker { border-radius: 4px }", "::marker"),
    (".kopf { position: absolute }", "position"),
    (".kopf { width: 120px }", "width"),
    (".kopf { transform: scale(1.5) }", "transform"),
    (".kopf { opacity: .5 }", "opacity"),
    # R-B Keyframes genau ein Schritt from
    ("@keyframes skill-g { to { transform: translateX(-120px) scale(1.5) } } .inhalt { animation: skill-g .4s both }",
     "genau ein Schritt"),
    ("@keyframes skill-g { to { transform: scale(1.5) } } .kopf { animation: skill-g .4s both }", "genau ein Schritt"),
    ("@keyframes skill-g { to { transform: translateY(-120px) } } .kopf { animation: skill-g .4s both }",
     "genau ein Schritt"),
    ("@keyframes skill-g { 0%, 100% { opacity: 0 } } .kopf { animation: skill-g .4s both }", "genau ein Schritt"),
    ("@keyframes skill-g { from { opacity: 0 } from { opacity: 0 } }", "genau ein Schritt"),
    ("@keyframes skill-g { 100% { opacity: 0 } }", "genau ein Schritt"),
    # R-C Schatten (seit Runde 3 gar nicht)
    (".codezeilen .text { box-shadow: inset 0 -12px 12px 12px }", "box-shadow"),
    (".datei { box-shadow: inset 0 -12px 12px 12px }", "box-shadow"),
    (".nummer { box-shadow: 0 -12px 12px 12px }", "box-shadow"),
    (".kopf { text-shadow: 12px 12px 0 }", "text-shadow"),
    # R-D Gruende nur aus Farben, die sicher #RRGGBB sind
    (".v2 .deko { background: var(--linie) }", "--linie"),
    (".v2 .deko { background: var(--skill-nie) }", "--skill-nie"),
    (".kopf { --skill-x: var(--linie-stark); background-color: var(--skill-x) }", "--skill-x"),
    (".kopf { border-color: var(--skill-nie) }", "--skill-nie"),
    # R-E Zeit (seit Fix-Runde 4 der Bildpruefung: Dauer hoechstens 0,4 s, Verzoegerung nur 0 oder var(--d))
    ("@keyframes skill-a { from { opacity: 0 } } .kopf { animation: skill-a 2s ease-in both; animation-delay: 2s }",
     "Verzögerung „2s“"),
    ("@keyframes skill-a { from { opacity: 0 } } .kopf { animation: skill-a 2s ease-in both }"
     " .mittel { animation-delay: calc(var(--d, 0s) + 2s) }", "Dauer „2s“"),
    (".kopf { animation: skill-a 1.5s .6s both }", "Verzögerung „.6s“"),
    (".kopf { animation-duration: 1.5s } .unter { animation: skill-a .1s 600ms both }", "Verzögerung „600ms“"),
    # R-F keine Geschwister-Verbinder
    (".deko ~ div b { color: var(--text) }", "~"),
    (".kopf + .unter { border-radius: 4px }", "+"),
])
def test_review_runde_2_abgelehnt(css: str, satzteil: str) -> None:
    fehler = stilblatt.stilblatt_pruefen(css)
    assert any(satzteil in satz for satz in fehler), fehler


# Review zu Aufgabe 2, Runde 3: nur noch Streichungen. Schatten, Rahmenbreite und Rahmenart, Schriftart und
# Schriftgewicht gibt es nicht mehr; jeder Satz nennt die Eigenschaft.
@pytest.mark.parametrize("css, eigenschaften", [
    (".codezeilen li { box-shadow: 0 -12px 0 12px var(--grund) }", ["box-shadow"]),
    (".kopf { text-shadow: 0 -12px 0 var(--grund) }", ["text-shadow"]),
    (".codezeilen li { border-top: 12px solid var(--linie); border-bottom: 12px solid var(--linie) }",
     ["border-top", "border-bottom"]),
    (".agenda li { border-width: 12px }", ["border-width"]),
    (".codezeilen li { border-style: solid }", ["border-style"]),
    (".punkte li { font-family: var(--schrift-anzeige); font-weight: var(--gewicht-anzeige) }",
     ["font-family", "font-weight"]),
    (".codezeilen li { font-family: var(--schrift-anzeige) }", ["font-family"]),
    (".kopf { border: 2px solid var(--linie) }", ["border"]),
    (".kopf { border-left-width: 2px }", ["border-left-width"]),
])
def test_review_runde_3_abgelehnt(css: str, eigenschaften: list[str]) -> None:
    fehler = stilblatt.stilblatt_pruefen(css)
    for name in eigenschaften:
        assert any(f" {name} " in satz for satz in fehler), (name, fehler)


def test_besteht_den_text_und_gehoert_der_bildpruefung() -> None:
    # Die Bildpruefung muss das fangen: die Einblendung ersetzt die der Werkbank, die gedimmte Agenda bleibt gedimmt.
    css = "@keyframes skill-auf { from { opacity: 0 } } .agenda li { animation: skill-auf .4s ease-out both }"
    assert stilblatt.stilblatt_pruefen(css) == []
    assert stilblatt.kontrast_pruefen(css, _AUSSEHEN) == []


@pytest.mark.parametrize("css", [
    ".spalte { border-top-color: var(--linie) }",
    ".codekarte { border-style: none }",
    ".codekarte { border-radius: 24px }",
    ".zitat { font-style: italic }",
])
def test_nach_runde_3_bleibt_erlaubt(css: str) -> None:
    assert stilblatt.stilblatt_pruefen(css) == []
    assert stilblatt.kontrast_pruefen(css, _AUSSEHEN) == []


def test_nur_als_umgebung() -> None:
    assert set(stilblatt.NUR_ALS_UMGEBUNG) <= set(stilblatt.ERLAUBTE_KLASSEN)
    ebenen = set("schild stufen leuchtlinie figur figurname wippe m0 m1 m2 popbild mehr fortschritt".split())
    assert ebenen | {"schritt", "clip", "bewegung", "wurzel", "erklaer"} <= set(stilblatt.NUR_ALS_UMGEBUNG)
    assert stilblatt.stilblatt_pruefen(".mehr .kopf { border-radius: 4px }") == []
    assert stilblatt.stilblatt_pruefen(".schritt .inhalt b { border-radius: 4px }") == []


# --- Fix-Runde 4 der Bildpruefung: gestrichen, was die Probe nicht zeigt (Entscheidungen K und L) ----------------
#
# K: Ausrichtung verschiebt Text in Ruhe; ob er dann unter der Karte "Mehr dazu" oder dem Logo liegt, zeigt keine
# Probe-Folie. L: Zeiten sieht das Messskript nicht (es setzt Dauer und Verzoegerung auf 0); erlaubt bleibt nur der
# Takt der Werkbank.

_AUSRICHTUNG = ("text-align", "justify-content", "align-items")
_NUR_FUER_AUSRICHTUNG = ("left", "right", "center", "start", "end", "flex-start", "flex-end", "space-between",
                         "stretch")
_AUF = "@keyframes skill-auf { from { opacity: 0 } } "
_DAUER_SATZ = ("Regel .rein: animation-duration hat die Dauer „{wert}“; erlaubt ist nur eine Zahl in s oder ms bis "
               "0.4 s (die Einblendung .rein der Werkbank), ohne var( und calc(.")
_VERZOEGERUNG_SATZ = ("Regel .rein: animation-delay hat die Verzögerung „{wert}“; erlaubt sind nur 0s und 0ms, in "
                      "animation-delay auch genau var(--d) oder var(--d, 0s) (der Takt der Werkbank).")


@pytest.mark.parametrize("name, wert", [("text-align", "right"), ("justify-content", "flex-start"),
                                        ("align-items", "flex-end")])
def test_ausrichtung_ist_gestrichen(name: str, wert: str) -> None:
    assert name not in stilblatt._EIGENSCHAFTEN
    assert stilblatt.stilblatt_pruefen(f".inhalt {{ {name}: {wert} }}") == [
        f"Regel .inhalt: Eigenschaft {name} ist nicht erlaubt."]


def test_ausrichtung_aus_dem_review_ergibt_drei_fehler() -> None:
    css = ".inhalt { justify-content: flex-start; align-items: flex-end; text-align: right; }"
    assert stilblatt.stilblatt_pruefen(css) == [f"Regel .inhalt: Eigenschaft {name} ist nicht erlaubt."
                                                for name in ("justify-content", "align-items", "text-align")]


@pytest.mark.parametrize("wort", _NUR_FUER_AUSRICHTUNG)
def test_woerter_nur_fuer_die_ausrichtung_sind_gestrichen(wort: str) -> None:
    assert wort not in stilblatt._WOERTER
    assert stilblatt.stilblatt_pruefen(f"{_AUF}.rein {{ animation: skill-auf .4s {wort} both }}") == [
        f"Regel .rein: Wort {wort} ist in animation nicht erlaubt."]


def test_zeitgrenze_ueber_das_ganze_blatt_ist_ersetzt() -> None:
    assert not hasattr(stilblatt, "_ZEIT_MAX_S") and not hasattr(stilblatt, "_zeiten_pruefen")
    assert stilblatt._DAUER_MAX_S == 0.4
    assert "calc" not in stilblatt._FUNKTIONEN


@pytest.mark.parametrize("wert", [".4s", "400ms", ".1s", "0s", "0.4s", "400.0ms"])
def test_dauer_bis_zum_takt_der_werkbank(wert: str) -> None:
    assert stilblatt.stilblatt_pruefen(f".rein {{ animation-duration: {wert} }}") == []
    assert stilblatt.stilblatt_pruefen(f"{_AUF}.rein {{ animation: skill-auf {wert} ease-out both }}") == []


@pytest.mark.parametrize("wert", [".41s", ".5s", "2s", "400.5ms", "401ms", "4S", ".4S", "400MS", "var(--skill-dauer)",
                                  "var(--d)", "var(--zoom-dauer)", ".4s .4s", "-1s", "+.4s"])
def test_dauer_darueber_oder_nicht_einfach_abgelehnt(wert: str) -> None:
    assert stilblatt.stilblatt_pruefen(f".rein {{ animation-duration: {wert} }}") == [_DAUER_SATZ.format(wert=wert)]


@pytest.mark.parametrize("wert", [".41s", ".5s", "2s", "400.5ms", "4S", ".4S"])
def test_dauer_in_der_kurzform_abgelehnt(wert: str) -> None:
    fehler = stilblatt.stilblatt_pruefen(f"{_AUF}.rein {{ animation: skill-auf {wert} ease-out both }}")
    assert fehler == [_DAUER_SATZ.format(wert=wert).replace("animation-duration", "animation")]


_ZAHL_1E0S = "Regel .rein: Zahl 1e0s ist nicht erlaubt (Einheiten px % s ms oder keine)."
_CALC = "Regel .rein: Funktion calc( ist nicht erlaubt."
_KOMMA = "Regel .rein: {name} hat genau einen Wert, ohne Komma (keine Liste, keine zweite Ebene)."


@pytest.mark.parametrize("css, saetze", [
    (".rein { animation-duration: 1e0s }", [_ZAHL_1E0S]),
    (".rein { animation-duration: calc(.4s) }", [_CALC]),
    (".rein { animation-duration: .4s, .4s }", [_KOMMA.format(name="animation-duration")]),
    (_AUF + ".rein { animation: skill-auf calc(.4s) both }", [_CALC]),
    (_AUF + ".rein { animation: skill-auf 1e0s both }", [_ZAHL_1E0S]),
])
def test_dauer_andere_tueren_zu(css: str, saetze: list[str]) -> None:
    assert stilblatt.stilblatt_pruefen(css) == saetze


@pytest.mark.parametrize("wert", ["var(--d)", "var(--d, 0s)", "var( --d , 0s )", "var(--d,0s)", "0s", "0ms",
                                  "var(\n\t--d\n)"])
def test_verzoegerung_nur_null_oder_var_d(wert: str) -> None:
    assert stilblatt.stilblatt_pruefen(f"{_AUF}.rein {{ animation: skill-auf .4s both; animation-delay: {wert} }}") \
        == []
    assert stilblatt.stilblatt_pruefen(_muster_css()) == []


@pytest.mark.parametrize("wert", ["var(--d, 2s)", "var(--k)", "var(--skill-warten)", "var(--d) 1s", "1.9s", ".5s",
                                  "var(--d, 0ms)", "var(--d, var(--d))", "-1s", "0S", "0.0s", "VAR(--d)",
                                  "var(--zoom-dauer)", "var(--d) var(--d)"])
def test_verzoegerung_sonst_abgelehnt(wert: str) -> None:
    assert stilblatt.stilblatt_pruefen(f".rein {{ animation-delay: {wert} }}") == [
        _VERZOEGERUNG_SATZ.format(wert=wert)]


@pytest.mark.parametrize("css, saetze", [
    (".rein { animation-delay: calc(var(--d) + 1.5s); }", [_CALC]),
    (".rein { animation-delay: calc(var(--d)) }", [_CALC]),
    (".rein { animation-delay: var(--d), 0s }", [_KOMMA.format(name="animation-delay")]),
    (".rein { animation-delay: 1e0s }", [_ZAHL_1E0S]),
    (".rein { animation-delay: var(--D) }", ["Regel .rein: Variable --D ist nicht erlaubt."]),
    (".rein { --skill-warten: 3s; animation-delay: var(--skill-warten) }",
     ["Regel .rein: --skill-warten darf nur genau var(<Farbe der Marke>) sein (--grund, --text, --leise, --akzent, "
      "--akzent-text, --auf-akzent, --linie, --linie-stark).",
      _VERZOEGERUNG_SATZ.format(wert="var(--skill-warten)")]),
])
def test_verzoegerung_andere_tueren_zu(css: str, saetze: list[str]) -> None:
    assert stilblatt.stilblatt_pruefen(css) == saetze


def test_feste_verzoegerung_aus_dem_review_abgelehnt() -> None:
    assert stilblatt.stilblatt_pruefen(".rein { animation-delay: 1.9s }") == [_VERZOEGERUNG_SATZ.format(wert="1.9s")]
    assert stilblatt.stilblatt_pruefen(".rein { animation-delay: calc(var(--d) + 1.5s); }") == [
        "Regel .rein: Funktion calc( ist nicht erlaubt."]


@pytest.mark.parametrize("zeiten", ["0s", "0ms"])
def test_kurzform_mit_null_als_verzoegerung(zeiten: str) -> None:
    assert stilblatt.stilblatt_pruefen(f"{_AUF}.rein {{ animation: skill-auf .4s ease-out {zeiten} both }}") == []


def test_kurzform_mit_verzoegerung_abgelehnt() -> None:
    fehler = stilblatt.stilblatt_pruefen(f"{_AUF}.rein {{ animation: skill-auf .4s ease-out 1.5s both }}")
    assert fehler == [_VERZOEGERUNG_SATZ.format(wert="1.5s").replace("animation-delay hat", "animation hat")]


def test_kurzform_mit_var_ist_abgelehnt() -> None:
    """Entschieden: in der Kurzform steht keine Variable, auch nicht var(--d). CSS setzt var() vor dem Zerlegen der
    Kurzform ein; an welcher Stelle sie landet (Dauer, Verzoegerung, Name), sieht diese Pruefung nicht sicher."""
    fehler = stilblatt.stilblatt_pruefen(f"{_AUF}.rein {{ animation: skill-auf .4s ease-out var(--d, 0s) both }}")
    assert fehler == ["Regel .rein: ein Ersatzwert in var( ist in animation nicht erlaubt."]
    for vorn in ("skill-auf .4s ease-out var(--d) both", "skill-auf var(--d) ease-out .4s both"):
        assert stilblatt.stilblatt_pruefen(f"{_AUF}.rein {{ animation: {vorn} }}") == [
            "Regel .rein: var( ist in animation nicht erlaubt."]


def test_kurzform_hoechstens_zwei_zeiten() -> None:
    fehler = stilblatt.stilblatt_pruefen(f"{_AUF}.rein {{ animation: skill-auf .4s 0s 0s both }}")
    assert fehler == ["Regel .rein: animation nennt 3 Zeiten („.4s 0s 0s“), erlaubt sind höchstens zwei: die Dauer, "
                      "dann die Verzögerung."]


def test_listen_von_animationen_sind_gestrichen() -> None:
    """Zwei Animationen an einem Element gibt es nicht: jede Animations-Eigenschaft hat genau einen Wert."""
    for css in (f"{_AUF}.rein {{ animation: skill-auf .4s both, skill-auf .4s both }}",
                ".rein { animation-name: skill-auf, skill-auf }", ".rein { animation-delay: 0s, var(--d) }",
                ".rein { animation-duration: .4s, .1s }", ".rein { animation-fill-mode: both, both }"):
        assert any("ohne Komma" in satz for satz in stilblatt.stilblatt_pruefen(css)), css


# --- Regel N in der Textpruefung: der Anfang jeder Einblendung ist unsichtbar ------------------------------------
#
# Waehrend ein Element auf seinen Takt (--d) wartet, zeigt es den Schritt from. Gemessen wird nur das Ende; darum
# traegt from (oder 0%) genau ein opacity mit dem Wert 0. Gilt fuer jeden Block, ob ihn eine Regel nennt oder nicht.

_ANFANG_SATZ = ("@keyframes {name}: der Schritt from (oder 0%) braucht genau ein opacity mit dem Wert 0. Solange ein "
                "Element auf seinen Takt wartet, zeigt es diesen Anfangszustand; er muss unsichtbar sein.")


def test_anfang_aus_dem_review_abgelehnt() -> None:
    css = ("@keyframes skill-weit { from { transform: translate(120px, -120px) scale(1.5); } }"
           " .punkte li { animation-name: skill-weit; }")
    # Regel O3 und Regel Q: der Name ohne Fuelle und ohne Dauer in derselben Regel sind zwei weitere Verstoesse.
    assert stilblatt.stilblatt_pruefen(css) == [_OHNE_FUELLE_SATZ.format(s=".punkte li"),
                                                _OHNE_DAUER_SATZ.format(s=".punkte li"),
                                                _ANFANG_SATZ.format(name="skill-weit")]
    assert stilblatt.stilblatt_pruefen(css.split(" .punkte")[0]) == [_ANFANG_SATZ.format(name="skill-weit")]


@pytest.mark.parametrize("schritt", [
    "from { opacity: 0.01 }", "from { opacity: 1 }", "from { opacity: 0.5 }", "from { transform: scale(1.1) }",
    "from { opacity: 0; opacity: 1 }", "from { opacity: 1; opacity: 0 }", "from { opacity: 0; opacity: 0 }",
    "0% { transform: scale(1.5) }", "0% { opacity: .5; transform: translateY(16px) }",
])
def test_sichtbarer_anfang_abgelehnt(schritt: str) -> None:
    """Zwei opacity: kein eigener Satz fuer die doppelte Angabe, der Satz der Regel N (die letzte gaelte)."""
    assert stilblatt.stilblatt_pruefen(f"@keyframes skill-a {{ {schritt} }}") == [_ANFANG_SATZ.format(name="skill-a")]


@pytest.mark.parametrize("schritt", [
    "from { opacity: 0 }", "from { opacity: 0.0 }", "from { opacity: .0 }", "from { opacity: 0.00 }",
    "0% { opacity: 0 }", "from { opacity: 0; transform: translate(-120px, 120px) scale(.5) }",
])
def test_unsichtbarer_anfang_erlaubt(schritt: str) -> None:
    assert stilblatt.stilblatt_pruefen(f"@keyframes skill-a {{ {schritt} }}") == []


@pytest.mark.parametrize("css, saetze", [
    ("@keyframes skill-a { from { opacity: 2 } }",
     ["@keyframes skill-a: opacity darf nur eine Zahl von 0 bis 1 sein.", _ANFANG_SATZ.format(name="skill-a")]),
    ("@keyframes skill-a { from { opacity: var(--skill-o) } }",
     ["@keyframes skill-a: var(--skill-o) ist in Keyframes nicht erlaubt.", _ANFANG_SATZ.format(name="skill-a")]),
    ("@keyframes skill-a { from { } }", [_ANFANG_SATZ.format(name="skill-a")]),
])
def test_sichtbarer_anfang_neben_anderen_saetzen(css: str, saetze: list[str]) -> None:
    assert stilblatt.stilblatt_pruefen(css) == saetze


def test_jeder_block_zaehlt() -> None:
    css = ("@keyframes skill-gut { from { opacity: 0 } } @keyframes skill-b { from { opacity: 1 } }"
           " @keyframes skill-c { 0% { transform: scale(1.2) } } .rein { animation-name: skill-gut; }")
    assert stilblatt.stilblatt_pruefen(css) == [_OHNE_FUELLE_SATZ.format(s=".rein"),     # Regel O3
                                                _OHNE_DAUER_SATZ.format(s=".rein"),      # Regel Q
                                                _ANFANG_SATZ.format(name="skill-b"),
                                                _ANFANG_SATZ.format(name="skill-c")]


@pytest.mark.parametrize("css", ["", ".kopf { font-style: italic; }", ".rein { animation-name: none; }",
                                 ".rein { animation-duration: .2s; animation-delay: var(--d) }"])
def test_ohne_keyframes_unberuehrt(css: str) -> None:
    assert stilblatt.stilblatt_pruefen(css) == []


def test_muster_hat_unsichtbaren_anfang() -> None:
    assert "from { opacity: 0;" in _muster_css() and stilblatt.stilblatt_pruefen(_muster_css()) == []
    assert sorted(p.name for p in MUSTER_ORDNER.iterdir()) == ["SKILL.md", "herkunft.json", "stil.json",
                                                              "stilblatt.css"]


# --- Regel O: die Fuelle haelt den unsichtbaren Anfang ----------------------------------------------------------
#
# Waehrend ein Element auf seinen Takt wartet, gilt der Schritt from nur mit Fuelle both oder backwards; mit none
# oder forwards zeigte es bis zu seinem Takt den normalen Zustand und blinkte dann aus, bevor es einblendet.

_FUELLE_SATZ = ("Regel {s}: {name} braucht als Fülle genau both oder backwards, hier: „{wert}“. Ein Element, das auf "
                "seinen Takt wartet, muss den unsichtbaren Anfang halten; das tun nur both und backwards.")
_OHNE_FUELLE_SATZ = ("Regel {s}: animation-name nennt eine Einblendung, aber die Regel setzt selbst keine Fülle "
                     "(animation-fill-mode both oder backwards, oder die Kurzform mit both oder backwards) nach dem "
                     "letzten animation: none. Ohne sie gälte none, und ein Element, das auf seinen Takt wartet, "
                     "zeigte nicht den unsichtbaren Anfang.")
_KF_A = "@keyframes skill-a { from { opacity: 0 } } "


@pytest.mark.parametrize("wert", ["none", "forwards", "both both", "NONE"])
def test_fuelle_nur_both_oder_backwards(wert: str) -> None:
    assert stilblatt.stilblatt_pruefen(f".punkte li {{ animation-fill-mode: {wert} }}") == [
        _FUELLE_SATZ.format(s=".punkte li", name="animation-fill-mode", wert=wert)]


@pytest.mark.parametrize("wert", ["both", "backwards"])
def test_fuelle_both_und_backwards_erlaubt(wert: str) -> None:
    assert stilblatt.stilblatt_pruefen(f".punkte li {{ animation-fill-mode: {wert} }}") == []


@pytest.mark.parametrize("kurz, gefunden", [
    ("skill-a .4s forwards", "forwards"), ("skill-a .4s ease-out", "keine"), ("skill-a .4s none", "none"),
    ("skill-a .4s both backwards", "both, backwards"), ("skill-a .4s both both", "both, both"),
    ("none .4s both", "none, both"), ("skill-a .4s none both", "none, both"), ("skill-a", "keine"),
])
def test_kurzform_ohne_haltende_fuelle_abgelehnt(kurz: str, gefunden: str) -> None:
    assert stilblatt.stilblatt_pruefen(f"{_KF_A}.punkte li {{ animation: {kurz} }}") == [
        _FUELLE_SATZ.format(s=".punkte li", name="animation", wert=gefunden)]


@pytest.mark.parametrize("kurz", ["skill-a .4s ease-out both", "skill-a .4s ease-out backwards", "none",
                                  "skill-a .4s 0s both", "skill-a both"])
def test_kurzform_mit_haltender_fuelle_erlaubt(kurz: str) -> None:
    assert stilblatt.stilblatt_pruefen(f"{_KF_A}.punkte li {{ animation: {kurz} }}") == []


def test_name_ohne_fuelle_in_derselben_regel_abgelehnt() -> None:
    # Der Auftrag nennt .x; .x ist keine erlaubte Klasse, also steht hier ein erlaubter Selektor.
    css = _KF_A + ".punkte li { animation-name: skill-a; animation-duration: .4s }"
    assert stilblatt.stilblatt_pruefen(css) == [_OHNE_FUELLE_SATZ.format(s=".punkte li")]


@pytest.mark.parametrize("rumpf", [
    "animation-name: skill-a; animation-duration: .4s; animation-fill-mode: both",
    "animation-fill-mode: backwards; animation-name: skill-a; animation-duration: 400ms",
    "animation: skill-a .4s both; animation-name: skill-a",
    "animation-name: none",
    "animation: none",
])
def test_name_mit_fuelle_in_derselben_regel_erlaubt(rumpf: str) -> None:
    assert stilblatt.stilblatt_pruefen(f"{_KF_A}.punkte li {{ {rumpf} }}") == []


@pytest.mark.parametrize("css", [
    # andere Regel, selber Selektor
    _KF_A + ".punkte li { animation-name: skill-a; animation-duration: .4s }"
            " .punkte li { animation-fill-mode: both }",
    # none setzt zurueck
    _KF_A + ".punkte li { animation-fill-mode: both; animation: none; animation-name: skill-a }",
    _KF_A + ".punkte li { animation: skill-a .4s both; animation: none; animation-name: skill-a }",
])
def test_name_ohne_wirksame_fuelle_abgelehnt(css: str) -> None:
    assert stilblatt.stilblatt_pruefen(css) == [_OHNE_FUELLE_SATZ.format(s=".punkte li")]


def test_fuelle_fehler_je_regel_einmal() -> None:
    css = _KF_A + (".punkte li, .rein { animation-name: skill-a; animation-duration: .4s;"
                   " animation-fill-mode: forwards }")
    assert stilblatt.stilblatt_pruefen(css) == [
        _FUELLE_SATZ.format(s=".punkte li, .rein", name="animation-fill-mode", wert="forwards")]


# Regel Q: Eine Regel, die eine Einblendung skill-… nennt, setzt ihre Dauer selbst. Sonst gaelte die Dauer einer
# Regel der Werkbank fuer dasselbe Element (.marke: 0,7 s), und die Grenze von 0,4 s waere keine.

_OHNE_DAUER_SATZ = ("Regel {s}: animation-name nennt eine Einblendung, aber die Regel setzt selbst keine Dauer "
                    "(animation-duration bis 0.4 s oder die Kurzform animation). Ohne sie gälte die Dauer einer "
                    "Regel der Werkbank, und die Einblendung dauerte länger als erlaubt.")


def test_einblendung_ohne_eigene_dauer_abgelehnt() -> None:
    css = _KF_A + ".erklaer .punkte .marke{animation-name:skill-a;animation-fill-mode:both}"
    assert stilblatt.stilblatt_pruefen(css) == [_OHNE_DAUER_SATZ.format(s=".erklaer .punkte .marke")]


def test_einblendung_mit_eigener_dauer() -> None:
    css = _KF_A + ".erklaer .punkte .marke{animation-name:skill-a;animation-fill-mode:both;animation-duration: .4s}"
    assert stilblatt.stilblatt_pruefen(css) == []
    zu_lang = css.replace(".4s", ".5s")
    assert stilblatt.stilblatt_pruefen(zu_lang) == [
        "Regel .erklaer .punkte .marke: animation-duration hat die Dauer „.5s“; erlaubt ist nur eine Zahl in s oder ms "
        "bis 0.4 s (die Einblendung .rein der Werkbank), ohne var( und calc(."]


@pytest.mark.parametrize("rumpf, gut", [
    ("animation-duration: .2s; animation-name: skill-a; animation-fill-mode: both", True),     # vorher zaehlt auch
    ("animation: skill-a .4s both", True),
    ("animation: skill-a both", True),                                  # die Kurzform setzt die Dauer auf 0s
    ("animation: none; animation-name: skill-a; animation-fill-mode: both", True),
    ("animation-name: skill-a; animation-fill-mode: both; animation-name: none", True),
    ("animation-name: skill-a; animation-fill-mode: both; animation-delay: var(--d)", False),
])
def test_dauer_der_regel(rumpf: str, gut: bool) -> None:
    erwartet = [] if gut else [_OHNE_DAUER_SATZ.format(s=".punkte li")]
    assert stilblatt.stilblatt_pruefen(f"{_KF_A}.punkte li {{ {rumpf} }}") == erwartet


def test_muster_haelt_den_anfang() -> None:
    assert "both; animation-delay: var(--d, 0s);" in _muster_css() and stilblatt.stilblatt_pruefen(_muster_css()) == []


def test_keyframes_doku_nennt_regel_n() -> None:
    doku = " ".join((stilblatt._keyframes_pruefen.__doc__ or "").split())
    assert "0 bis 1" not in doku and "opacity genau einmal und mit dem Wert 0" in doku

# --- Kontrast -------------------------------------------------------------------------------


def test_farbwerte_aus_komposition() -> None:
    assert stilblatt.farbwerte("hell", "#4C8DFF")["--grund"] == "#F7F5F0"
    assert stilblatt.farbwerte("dunkel", "#4C8DFF")["--text"] == "#F3F5F8"
    assert stilblatt.farbwerte("dunkel", "#FFE14D")["--akzent"] == "#FFE14D"


def test_kontrast_nach_wcag() -> None:
    assert stilblatt.kontrast("#FFFFFF", "#000000") == pytest.approx(21.0)
    assert stilblatt.kontrast("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert stilblatt.kontrast("#777777", "#777777") == pytest.approx(1.0)
    with pytest.raises(ValueError):
        stilblatt.kontrast("rot", "#000000")


def test_kontrast_text_wie_grund() -> None:
    fehler = stilblatt.kontrast_pruefen(".punkte .marke { color: var(--grund) }", _AUSSEHEN)
    assert fehler and all("Kontrast" in satz for satz in fehler), fehler
    assert fehler[0].startswith("Regel .punkte .marke: Kontrast 1.0 auf "), fehler
    assert fehler[0].endswith(", mindestens 4.5."), fehler


def test_kontrast_prueft_beide_gruende() -> None:
    fehler = stilblatt.kontrast_pruefen(".kopf { color: var(--auf-akzent) }", _AUSSEHEN)
    assert len(fehler) == 1, fehler
    assert "hell" in fehler[0] and "dunkl" not in fehler[0] and "#4C8DFF" in fehler[0], fehler


def test_kontrast_prueft_auch_den_vorgabe_akzent() -> None:
    fehler = stilblatt.kontrast_pruefen(".kopf { color: var(--akzent) }", {"akzent": {"wert": "#FFE14D"}})
    assert any("#FFE14D" in satz for satz in fehler) and any(video_slides.VORGABE_AKZENT in satz for satz in fehler)


def test_kontrast_nur_hintergrund_misst_gegen_text() -> None:
    fehler = stilblatt.kontrast_pruefen(".codekarte { background: var(--akzent) }", _AUSSEHEN)
    assert any("dunklem" in satz for satz in fehler), fehler


def test_kontrast_eigene_variable_eine_stufe() -> None:
    css = ".kopf { --skill-flaeche: var(--text); background: var(--skill-flaeche) }"
    assert stilblatt.kontrast_pruefen(css, _AUSSEHEN)


@pytest.mark.parametrize("css", [
    ".inhalt { background: var(--leise); color: var(--grund) }",           # .unter (Werkbank, --leise) auf --leise
    ".kopf { background: var(--grund); background-color: var(--text) }",   # der spaetere Grund gilt
    ".kopf { color: var(--text); color: var(--grund) }",                    # die spaetere Farbe gilt
    ".nummer { color: var(--akzent-text) }",           # die Nummer steht in v2 auf --akzent
    ".v2 .deko { background: var(--grund) }",          # Text auf der Deko-Flaeche ist --auf-akzent (hell auf hell)
])
def test_kontrast_umgehung_abgelehnt(css: str) -> None:
    assert stilblatt.stilblatt_pruefen(css) == []
    fehler = stilblatt.kontrast_pruefen(css, _AUSSEHEN)
    assert fehler and all("Kontrast" in satz for satz in fehler), fehler


@pytest.mark.parametrize("css", [
    ".v2 .deko { background: var(--linie) }",
    ".v2 .deko { background: var(--skill-nie) }",
    ".codekarte { --skill-x: var(--linie); background: var(--skill-x) }",
])
def test_kontrast_unbestimmbarer_grund_faellt_durch(css: str) -> None:
    fehler = stilblatt.kontrast_pruefen(css, _AUSSEHEN)
    assert any("nicht sicher" in satz for satz in fehler), fehler


def test_kontrast_pruefen_wirft_nie() -> None:
    assert stilblatt.kontrast_pruefen(".kopf { color: var(--text)", _AUSSEHEN) == []
    assert stilblatt.kontrast_pruefen(None, None) == []  # type: ignore[arg-type]
    assert stilblatt.kontrast_pruefen(".kopf { color: var(--text) }", {"akzent": "kaputt"}) == []
