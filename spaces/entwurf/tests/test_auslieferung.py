"""Auslieferung: Wege zu den Fassungen, Koepfe auf jeder Antwort, kein Weg aus dem Ordner hinaus."""
from __future__ import annotations

import html
import http.client
import io
import json
import os
import re
from pathlib import Path

import pytest

from spaces.entwurf import auslieferung, pfade
from spaces.entwurf.ablage import Ablage
from spaces.entwurf.tests.laufend import Laufend, status_von

START = "<!doctype html><title>Stadtfest</title><h1>Losbude &amp; Riesenrad ü</h1>\r\n".encode()
GEHEIM = b"Losbude mit Riesenrad"
FREMD = "aaaaaaaaaaaaaaaa"


class Antwort:
    def __init__(self, roh: bytes) -> None:
        self.roh = roh
        self.status = status_von(roh)
        kopf, _, self.inhalt = roh.partition(b"\r\n\r\n")
        self.koepfe = http.client.parse_headers(io.BytesIO(kopf.partition(b"\r\n")[2] + b"\r\n\r\n"))


@pytest.fixture
def ablage(tmp_path: Path) -> Ablage:
    return Ablage(tmp_path / "daten")


@pytest.fixture
def dienst(ablage):
    laufend = Laufend(auslieferung.bauen(ablage, 0))
    yield laufend
    laufend.schliessen()


@pytest.fixture
def hole(dienst):
    """Schickt den Weg Byte fuer Byte wie angegeben; kein Client glaettet ihn. Ohne `fuer` wie aus dem Rahmen."""
    def hole(weg: str | bytes, methode: str = "GET", *weitere: str, host: str | None = None,
             fuer: tuple[str, ...] = ("iframe",)) -> Antwort:
        weg = weg if isinstance(weg, bytes) else weg.encode()
        zeilen = [f"Host: {host or f'127.0.0.1:{dienst.port}'}", *weitere]
        zeilen[1:1] = [f"Sec-Fetch-Dest: {wert}" for wert in fuer]
        return Antwort(dienst.roh(methode.encode() + b" " + weg + b" HTTP/1.1\r\n" + "\r\n".join(zeilen).encode()
                                  + b"\r\n\r\n"))
    return hole


def bestellen(ablage, titel="Stadtfest") -> str:
    return ablage.anlegen(titel, "Eine Seite", "", "ideen", titel)[0].kennung


def fertig(ablage, *, fassungen=1, titel="Stadtfest") -> str:
    """Ein Auftrag mit fertigen Fassungen; jede Startseite nennt am Ende ihre Nummer."""
    kennung = bestellen(ablage, titel)
    for n in range(1, fassungen + 1):
        legen(ablage, kennung, "index.html", START + str(n).encode(), n)
    ablage.beginnen(kennung)
    ablage.beenden(kennung, "fertig", fassung=fassungen)
    return kennung


def legen(ablage, kennung, name, inhalt=b"x", n=1) -> Path:
    datei = ablage.fassung_ordner(kennung, n) / name
    datei.parent.mkdir(parents=True, exist_ok=True)
    datei.write_bytes(inhalt)
    return datei


def kurzname(pfad: Path) -> str:
    """Der 8.3-Name, den Windows einem langen Namen zusaetzlich gibt."""
    if os.name != "nt":
        pytest.skip("Kurznamen gibt es nur unter Windows")
    import ctypes
    puffer = ctypes.create_unicode_buffer(1024)
    ctypes.windll.kernel32.GetShortPathNameW(str(pfad), puffer, len(puffer))
    kurz = Path(puffer.value).name
    if not kurz or kurz.lower() == pfad.name.lower():
        pytest.skip("Kurznamen sind auf diesem Laufwerk abgeschaltet")
    return kurz


# --- Dateien ---

def test_startseite(hole, ablage):
    antwort = hole(f"/{fertig(ablage)}/")
    assert (antwort.status, antwort.inhalt) == (200, START + b"1")
    assert antwort.koepfe["Content-Type"] == "text/html; charset=utf-8"


@pytest.mark.parametrize(("name", "weg", "typ"), [
    ("css/a.css", "css/a.css", "text/css; charset=utf-8"),
    ("app.js", "app.js", "text/javascript; charset=utf-8"),
    ("daten.json", "daten.json", "application/json; charset=utf-8"),
    ("logo.svg", "logo.svg", "image/svg+xml"),
    ("LOGO.PNG", "LOGO.PNG", "image/png"),
    ("a.jpg", "a.jpg", "image/jpeg"),
    ("a.webp", "a.webp", "image/webp"),
    ("s.woff2", "s.woff2", "font/woff2"),
    ("seiten/über uns.html", "seiten/%C3%BCber%20uns.html", "text/html; charset=utf-8"),
    ("100%25.html", "100%2525.html", "text/html; charset=utf-8"),  # genau einmal dekodiert
])
def test_dateien(hole, ablage, name, weg, typ):
    kennung = fertig(ablage)
    inhalt = bytes(range(256))
    legen(ablage, kennung, name, inhalt)
    for vorn in (f"/{kennung}/", f"/{kennung}/fassung/1/"):
        antwort = hole(vorn + weg)
        assert (antwort.status, antwort.inhalt) == (200, inhalt)
        assert antwort.koepfe.get_all("Content-Type") == [typ]
        assert antwort.koepfe["Content-Length"] == "256"


def test_ordner_zeigt_seine_startseite(hole, ablage):
    kennung = fertig(ablage)
    legen(ablage, kennung, "seiten/index.html", b"innen")
    legen(ablage, kennung, "leer/a.css")
    for vorn in (f"/{kennung}/", f"/{kennung}/fassung/1/"):
        assert hole(vorn + "seiten/").inhalt == b"innen"
        assert hole(vorn + "leer/").status == 404
        assert hole(vorn + "leer").status == 404
        assert hole(vorn + "index.html/").status == 404


def test_gross_und_klein_wie_im_dateisystem(hole, ablage):
    kennung = fertig(ablage)
    if not (ablage.fassung_ordner(kennung, 1) / "INDEX.HTML").exists():
        pytest.skip("Das Dateisystem unterscheidet Gross und Klein")
    legen(ablage, kennung, "Seiten/Über.html", b"innen")
    assert hole(f"/{kennung}/INDEX.HTML").inhalt == START + b"1"
    assert hole(f"/{kennung}/sEITEN/%C3%BCBER.Html").inhalt == b"innen"


def test_kurzname_umgeht_die_endung_nicht(hole, ablage):
    kennung = fertig(ablage)
    datei = legen(ablage, kennung, "geheimnisvoll.css2", GEHEIM)
    kurz = kurzname(datei)
    assert kurz.lower().endswith(".css")
    assert datei.with_name(kurz).read_bytes() == GEHEIM
    assert hole(f"/{kennung}/{kurz}").status == 404


def test_abfrage_stoert_nicht(hole, ablage):
    kennung = fertig(ablage)
    assert hole(f"/{kennung}/?x=1").inhalt == START + b"1"
    assert hole(f"/{kennung}/index.html?x=/../%ff?").inhalt == START + b"1"
    assert hole(f"/{kennung}?ziel=//example.org").koepfe["Location"] == f"/{kennung}/"


def test_verschwundene_datei(hole, ablage, monkeypatch):
    kennung = fertig(ablage)
    echt = pfade.datei_im_ordner

    def weg_nach_der_pruefung(ordner, teile):
        datei = echt(ordner, teile)
        datei.unlink()
        return datei

    monkeypatch.setattr(pfade, "datei_im_ordner", weg_nach_der_pruefung)
    assert hole(f"/{kennung}/").status == 404


# --- Fassungen und Umleitungen ---

def test_fassungen(hole, ablage):
    kennung = fertig(ablage, fassungen=2)
    legen(ablage, kennung, "index.html", GEHEIM, 3)  # liegt schon da, gilt aber noch nicht
    assert hole(f"/{kennung}/").inhalt == START + b"2"
    assert hole(f"/{kennung}/fassung/1/").inhalt == START + b"1"
    assert hole(f"/{kennung}/fassung/2/index.html").inhalt == START + b"2"


@pytest.mark.parametrize("nummer", ["3", "0", "01", "x", "-1", "+1", "1.0", "%201", "%D9%A1", "%C2%B9", "10000",
                                    "9" * 5000, ""])
def test_keine_fassung(hole, ablage, nummer):
    kennung = fertig(ablage, fassungen=2)
    legen(ablage, kennung, "index.html", GEHEIM, 3)
    for ende in ("", "/", "/index.html"):
        assert hole(f"/{kennung}/fassung/{nummer}{ende}").status == 404


def test_name_fassung_gehoert_dem_dienst(hole, ablage):
    kennung = fertig(ablage)
    legen(ablage, kennung, "fassung/index.html", GEHEIM)
    legen(ablage, kennung, "fassung.html", b"frei")
    assert hole(f"/{kennung}/fassung").status == 404
    assert hole(f"/{kennung}/fassung/").status == 404
    assert hole(f"/{kennung}/fassung.html").inhalt == b"frei"
    assert hole(f"/{kennung}/fassung/1/fassung/").inhalt == GEHEIM


def test_umleitungen(hole, ablage):
    wartend, kennung = bestellen(ablage, "Umzug"), fertig(ablage)
    for weg, ziel in [(f"/{kennung}", f"/{kennung}/"), (f"/{wartend}", f"/{wartend}/"),
                      (f"/{kennung}/fassung/1", f"/{kennung}/fassung/1/")]:
        antwort = hole(weg)
        assert (antwort.status, antwort.inhalt) == (302, b"")
        assert antwort.koepfe.get_all("Location") == [ziel]


def test_ordner_ohne_schraegstrich_leitet_um(hole, ablage):
    kennung = fertig(ablage)
    legen(ablage, kennung, "seiten/index.html")
    legen(ablage, kennung, "über uns/50%25 & 'mehr'/index.html")
    legen(ablage, kennung, "leer/a.css")
    legen(ablage, kennung, "stil.css/index.html")
    for vorn in (f"/{kennung}/", f"/{kennung}/fassung/1/"):
        for weg, ziel in [("seiten", "seiten/"), ("seiten?x=//example.org", "seiten/"), ("stil.css", "stil.css/"),
                          ("%73eiten", "seiten/"),
                          ("%C3%BCber%20uns/50%2525%20&%20'mehr'", "%C3%BCber%20uns/50%2525%20%26%20%27mehr%27/")]:
            for fuer in (("iframe",), ("document",), ()):
                antwort = hole(vorn + weg, fuer=fuer)
                assert (antwort.status, antwort.inhalt) == (302, b"")
                assert antwort.koepfe.get_all("Location") == [vorn + ziel]
                assert hole(vorn + ziel).status == 200
        for weg in ("leer", "fehlt", "seiten/fehlt", "index.html/index.html"):
            assert hole(vorn + weg).status == 404


@pytest.mark.parametrize("weg", [
    "//example.org", "//example.org/", "///example.org", "/%2f%2fexample.org", "/%2fexample.org", "/\\example.org",
    "http://example.org", "http://example.org/{k}", "https:/{k}", "//{k}.example.org", "/{k}.example.org",
    "/{k}%0d%0aSet-Cookie:x=1", "/{k}%0a", "/@example.org/{k}", "//example.org/{k}",
])
def test_keine_offene_umleitung(hole, ablage, weg):
    antwort = hole(weg.format(k=fertig(ablage)))
    assert antwort.status == 404
    assert "Location" not in antwort.koepfe and "Set-Cookie" not in antwort.koepfe


# --- Ausbruch ---

@pytest.mark.parametrize("weg", [
    "/{k}/../{a}/index.html", "/{k}/%2e%2e/x", "/{k}/%2e%2e/%2e%2e/{a}/fassung-1/index.html", "/{k}/..%5cx",
    "/{k}/%00", "/{k}/index.html%00", "/{k}/index.html%00.css", "/{k}//etc", "/{k}//", "/{k}//index.html",
    "/{k}/C:/x", "/{k}/C:%5cWindows%5cwin.ini", "/{k}/fassung/1/../../x", "/{k}/fassung/1/../../fassung-1/index.html",
    "/{k}/fassung/1/%2e%2e/fassung-1/index.html", "/{k}/fassung/1//index.html", "/{k}/index.html%20",
    "/{k}/index.html.", "/{k}/./index.html", "/{k}/index.html::$DATA", "/{k}/index.html:strom.html",
    "/{k}/index.html:strom", "/{k}/css::$INDEX_ALLOCATION/a.css", "/{k}/%252e%252e/x", "/{k}/%ff",
    "/{k}/%c0%ae%c0%ae/x", "/{k}/%ed%a0%80.html", "/{k}/nul", "/{k}/con.html",
    "/{k}/%5c%5c127.0.0.1%5cx%5ca.html", "/{k}/index.html%3Fx",
    "/{k}/..", "/{k}/../", "/{k}/.", "/{k}/fassung-1/index.html", "/{k}/" + "a" * 300 + ".html",
    "/{k}/../../auftraege.sqlite", "/{k}/%2e%2e%2f%2e%2e%2fauftraege.sqlite", "/{k}/..%5c..%5cauftraege.sqlite",
    "/{k}/fassung/1/../../../auftraege.sqlite", "/auftraege.sqlite", "/../auftraege.sqlite", "/./auftraege.sqlite",
    "/%2e%2e/daten/auftraege.sqlite", "/", "/..", "/./{k}/", "/index.html", "/favicon.ico", "*", "{k}/", "?", "/?/{k}/",
])
def test_ausbruch(hole, ablage, weg):
    kennung, andere = fertig(ablage), fertig(ablage, titel="Umzug")
    startseite = legen(ablage, kennung, "index.html", START)
    legen(ablage, kennung, "css/a.css")
    if os.name == "nt":  # Nebenstrom an einer erlaubten Datei
        Path(f"{startseite}:strom").write_bytes(GEHEIM)
        Path(f"{startseite}:strom.html").write_bytes(GEHEIM)
    for fuer in (("iframe",), ("document",)):
        antwort = hole(weg.format(k=kennung, a=andere), fuer=fuer)
        assert antwort.status == 404
        assert json.loads(antwort.inhalt) == {"fehler": "Diese Seite gibt es nicht"}


def test_rohe_bytes_im_weg(hole, ablage):
    kennung = fertig(ablage)
    for rest, erwartet in [(b"\xff", 404), (b"\xc0\xae\xc0\xae/x", 404), (b"\x01", 404),
                           (b"\x85.html", 400)]:  # gilt als Leerraum, die Zeile hat dann vier Teile
        assert hole(f"/{kennung}/".encode() + rest).status == erwartet


def test_kaputte_kodierung_wird_nicht_ersetzt(hole, ablage):
    kennung = fertig(ablage)
    legen(ablage, kennung, "a\ufffd.html")
    assert hole(f"/{kennung}/a%EF%BF%BD.html").status == 200
    assert hole(f"/{kennung}/a%ff.html").status == 404


def test_fremde_dateien_im_fassungsordner_bleiben_zu(hole, ablage):
    kennung = fertig(ablage)
    for name in ("auftraege.sqlite", "a.exe", "a.htm", "a.html.bak", "DESIGN.md", ".env", ".html", "ohne", "a.jsx"):
        legen(ablage, kennung, name, GEHEIM)
        for vorn in (f"/{kennung}/", f"/{kennung}/fassung/1/"):
            assert hole(vorn + name).status == 404, name


def test_versteckte_dateien_bleiben_zu(hole, ablage):
    kennung = fertig(ablage)
    for name in (".claude/settings.json", ".env.json", "css/.alt/a.css", ".git/index.html"):
        legen(ablage, kennung, name, GEHEIM)
        for vorn in (f"/{kennung}/", f"/{kennung}/fassung/1/"):
            assert hole(vorn + name).status == 404, name
            assert hole(vorn + name.replace(".", "%2e", 1)).status == 404, name
    for ordner in (".git", ".git/"):
        assert hole(f"/{kennung}/{ordner}").status == 404


def test_verknuepfter_ordner(hole, ablage, tmp_path):
    kennung = fertig(ablage)
    ziel = tmp_path / "privat"
    ziel.mkdir()
    (ziel / "index.html").write_bytes(GEHEIM)
    ort = ablage.fassung_ordner(kennung, 1) / "link"
    try:
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(ziel), str(ort))
        else:
            os.symlink(ziel, ort, target_is_directory=True)
    except OSError as e:
        pytest.skip(f"Verknuepfung nicht moeglich: {e}")
    assert (ort / "index.html").read_bytes() == GEHEIM
    for rest in ("link", "link/", "link/index.html"):
        assert hole(f"/{kennung}/{rest}").status == 404


def test_verknuepfte_datei(hole, ablage, tmp_path):
    kennung = fertig(ablage)
    (tmp_path / "privat.html").write_bytes(GEHEIM)
    try:
        os.symlink(tmp_path / "privat.html", ablage.fassung_ordner(kennung, 1) / "link.html")
    except OSError as e:
        pytest.skip(f"Verknuepfung nicht moeglich: {e}")
    assert hole(f"/{kennung}/link.html").status == 404


def test_unbekannte_kennungen_sehen_gleich_aus(hole, ablage):
    kennung = fertig(ablage)
    antworten = {re.sub(rb"\r\nDate: [^\r]*", b"", hole(f"/{k}{ende}").roh)
                 for k in (FREMD, "A" * 16, kennung.upper() + "A", kennung[:15], kennung + "a", "x", "%ff", "%00")
                 for ende in ("", "/", "/index.html", "/fassung/1", "/fassung/1/")}
    assert len(antworten) == 1
    assert status_von(antworten.pop()) == 404


# --- Rahmen ---

def rahmen_src(antwort: Antwort) -> str:
    """Adresse im Rahmen, so wie der Browser sie liest."""
    treffer = re.findall(r'<iframe [^>]*src="([^"]*)"', antwort.inhalt.decode())
    assert len(treffer) == 1
    return html.unescape(treffer[0])


NICHT_DIREKT = [(), ("document",), ("iframe", "iframe"), ("image", "image"), ("document", "iframe"),
                ("iframe", "image"), ("Iframe",), ("iframe, iframe",), ("frame",), ("embed",), ("object",),
                ("empty",), ("",)]


@pytest.mark.parametrize("fuer", NICHT_DIREKT, ids=str)
def test_html_nur_im_rahmen(hole, ablage, fuer):
    kennung = fertig(ablage, titel="<script>x</script>\"'&")
    for weg in (f"/{kennung}/", f"/{kennung}/index.html", f"/{kennung}/fassung/1/", f"/{kennung}/fassung/1/index.html"):
        antwort = hole(weg + "?x=<b>", fuer=fuer)
        text = antwort.inhalt.decode()
        assert (antwort.status, antwort.koepfe["Content-Type"]) == (200, "text/html; charset=utf-8")
        assert antwort.koepfe.get_all("Content-Security-Policy") == [auslieferung.RICHTLINIE_RAHMEN]
        assert rahmen_src(antwort) == weg + "?x=%3Cb%3E&innen"
        assert 'sandbox="allow-scripts allow-forms allow-modals"' in text and 'title="' in text
        assert "<title>&lt;script&gt;x&lt;/script&gt;&quot;&#x27;&amp;</title>" in text
        assert "<script" not in text and "<b>" not in text and "Losbude" not in text
        innen = hole(rahmen_src(antwort))
        assert innen.inhalt == START + b"1"
        assert innen.koepfe.get_all("Content-Security-Policy") == [auslieferung.RICHTLINIE]


@pytest.mark.parametrize(("name", "roh", "src"), [
    ("seiten/über uns.html", "seiten/%c3%bcber%20uns.html", "seiten/%C3%BCber%20uns.html"),
    ("a'b&amp;`c.html", "a'b&amp;`c.html", "a%27b%26amp%3B%60c.html"),
    ("100%25#x.html", "100%2525%23x.html", "100%2525%23x.html"),
    ("Ordner '1'/index.html", "Ordner%20'1'/", "Ordner%20%271%27/"),
    ("”onload=x.html", "%E2%80%9Donload=x.html", "%E2%80%9Donload%3Dx.html"),
])
def test_adresse_im_rahmen(hole, ablage, name, roh, src):
    kennung = fertig(ablage)
    legen(ablage, kennung, name, b"innen")
    for vorn in (f"/{kennung}/", f"/{kennung}/fassung/1/"):
        antwort = hole(vorn + roh, fuer=("document",))
        assert f'src="{vorn}{src}?innen"' in antwort.inhalt.decode()
        assert hole(rahmen_src(antwort)).inhalt == b"innen"


@pytest.mark.parametrize(("roh", "src"), [
    (b"nr=3", "nr=3&innen"),
    (b"nr=3&w=2", "nr=3&w=2&innen"),
    (b"q=Kohl%20%26%20R%C3%BCben+rot", "q=Kohl%20%26%20R%C3%BCben+rot&innen"),
    (b"weg=/a/../b?c=d", "weg=/a/../b?c=d&innen"),
    (b"innen", "innen&innen"),  # auch dann eine andere Adresse als die Seite
    (b"", "innen"),
    (b'x="onload=alert(1)', "x=%22onload=alert(1)&innen"),
    (b"x='><script>y</script>", "x=%27%3E%3Cscript%3Ey%3C/script%3E&innen"),
    (b"x=&quot;&#34;", "x=&quot;&%2334;&innen"),
    (b"x=%22%3E", "x=%22%3E&innen"),
    ("x=ü".encode(), "x=%C3%BC&innen"),
    (b"x=\xff\x00\x7f", "x=%FF%00%7F&innen"),
], ids=str)
def test_abfrage_im_rahmen(hole, ablage, roh, src):
    # beet.html?nr=3 direkt geoeffnet zeigte sonst das erste Beet: Die Seite liest ihre Abfrage im Rahmen.
    kennung = fertig(ablage)
    for weg in (f"/{kennung}/", f"/{kennung}/index.html", f"/{kennung}/fassung/1/index.html"):
        antwort = hole(weg.encode() + b"?" + roh, fuer=("document",))
        assert antwort.status == 200
        assert rahmen_src(antwort) == f"{weg}?{src}"
        assert antwort.inhalt.count(b"<iframe") == 1 and b"<script" not in antwort.inhalt
        assert hole(rahmen_src(antwort)).inhalt == START + b"1"


@pytest.mark.parametrize("fuer", NICHT_DIREKT, ids=str)
def test_svg_als_eigene_seite_nur_im_rahmen(hole, ablage, fuer):
    # Als Seite geoeffnet fuehrt der Browser Skripte in einer SVG-Datei aus.
    kennung = fertig(ablage)
    for name in ("logo.svg", "LOGO2.SVG"):
        legen(ablage, kennung, name, b"<svg><script>x</script></svg>")
        for weg in (f"/{kennung}/{name}", f"/{kennung}/fassung/1/{name}"):
            antwort = hole(weg, fuer=fuer)
            assert antwort.status == 200
            assert antwort.koepfe.get_all("Content-Type") == ["text/html; charset=utf-8"]
            assert antwort.koepfe.get_all("Content-Security-Policy") == [auslieferung.RICHTLINIE_RAHMEN]
            assert rahmen_src(antwort) == weg + "?innen"
            assert b"<script" not in antwort.inhalt
    assert hole(f"/{kennung}/fehlt.svg", fuer=fuer).status == 404


@pytest.mark.parametrize("fuer", ["iframe", "image"])
def test_direkt_als_bild_und_im_rahmen(hole, ablage, fuer):
    kennung = fertig(ablage)
    inhalt = b"<svg><script>x</script></svg>\r\n"
    legen(ablage, kennung, "logo.svg", inhalt)
    for name, erwartet, typ in [("logo.svg", inhalt, "image/svg+xml"),
                                ("index.html", START + b"1", "text/html; charset=utf-8")]:
        antwort = hole(f"/{kennung}/{name}", fuer=(fuer,))
        assert (antwort.status, antwort.inhalt, antwort.koepfe["Content-Type"]) == (200, erwartet, typ)
        assert antwort.koepfe.get_all("Content-Security-Policy") == [auslieferung.RICHTLINIE]


def test_andere_endungen_bekommen_nie_einen_rahmen(hole, ablage):
    kennung = fertig(ablage)
    for name in ("a" + endung for endung in pfade.INHALTSTYPEN if endung not in (".html", ".svg")):
        legen(ablage, kennung, name, b"inhalt")
        for fuer in ((), ("document",), ("script",), ("image", "image")):
            antwort = hole(f"/{kennung}/{name}", fuer=fuer)
            assert (antwort.status, antwort.inhalt) == (200, b"inhalt")
            assert antwort.koepfe.get_all("Content-Security-Policy") == [auslieferung.RICHTLINIE]


def test_kein_rahmen_um_andere_antworten(hole, ablage):
    wartend, kennung = bestellen(ablage, "Umzug"), fertig(ablage)
    for weg, status in [(f"/{wartend}/", 200), (f"/{kennung}", 302), (f"/{kennung}/fehlt.html", 404),
                        (f"/{kennung}/fassung/2/", 404), (f"/{wartend}/index.html", 404), ("/x", 404)]:
        for fuer in ((), ("document",)):
            antwort = hole(weg, fuer=fuer)
            assert antwort.status == status
            assert b"<iframe" not in antwort.inhalt
            assert antwort.koepfe.get_all("Content-Security-Policy") == [auslieferung.RICHTLINIE]


def test_verschwundene_datei_bekommt_keinen_rahmen(hole, ablage, monkeypatch):
    kennung = fertig(ablage)
    monkeypatch.setattr(Path, "read_bytes", lambda _: open(ablage.daten / "fehlt", "rb"))
    assert hole(f"/{kennung}/", fuer=("document",)).status == 404


# --- Solange es keine Fassung gibt ---

@pytest.mark.parametrize("baut", [False, True])
def test_warteseite(hole, ablage, baut):
    kennung = bestellen(ablage, titel="<script>x</script>\"'&")
    if baut:
        ablage.beginnen(kennung)
    antwort = hole(f"/{kennung}/")
    text = antwort.inhalt.decode()
    assert (antwort.status, antwort.koepfe["Content-Type"]) == (200, "text/html; charset=utf-8")
    assert "Der Prototyp wird gebaut" in text
    assert '<meta http-equiv="refresh" content="5">' in text
    assert "<script" not in text and "&lt;script&gt;x&lt;/script&gt;&quot;&#x27;&amp;" in text
    assert not re.search(r"(?:src|href|url|@import)\b", text)  # nichts von aussen
    for rest in ("index.html", "x", "fassung/1", "fassung/1/", "fassung/0/"):
        assert hole(f"/{kennung}/{rest}").status == 404


def test_fehlerseite(hole, ablage):
    kennung = bestellen(ablage, titel="<b>Stadtfest</b>")
    ablage.beginnen(kennung)
    ablage.beenden(kennung, "fehler", fehler="Größe <img src=x onerror=alert(1)> passt nicht")
    antwort = hole(f"/{kennung}/")
    text = antwort.inhalt.decode()
    assert antwort.status == 200
    assert "Größe &lt;img src=x onerror=alert(1)&gt; passt nicht" in text and "<img" not in text
    assert "&lt;b&gt;Stadtfest&lt;/b&gt;" in text and "<b>" not in text
    assert "refresh" not in text and "wird gebaut" not in text
    assert hole(f"/{kennung}/index.html").status == 404


def test_abgebrochen(hole, ablage):
    kennung = bestellen(ablage)
    ablage.abbrechen(kennung)
    antwort = hole(f"/{kennung}/")
    assert antwort.status == 200
    assert "Der Auftrag wurde abgebrochen" in antwort.inhalt.decode()
    assert b"refresh" not in antwort.inhalt


def test_fassung_geht_vor_stand(hole, ablage):
    kennung = bestellen(ablage)
    legen(ablage, kennung, "index.html", START)
    ablage.beginnen(kennung)
    ablage.beenden(kennung, "fehler", fehler="Zeitgrenze", fassung=1)
    assert hole(f"/{kennung}/").inhalt == START


# --- Koepfe, Methoden, Host ---

def test_richtlinie():
    assert auslieferung.RICHTLINIE == (
        "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'none'; form-action 'none'; "
        "frame-ancestors 'self'; base-uri 'none'; sandbox allow-scripts allow-forms allow-modals")
    assert "allow-same-origin" not in auslieferung.RICHTLINIE
    assert auslieferung.RICHTLINIE_RAHMEN == (
        "default-src 'none'; style-src 'unsafe-inline'; frame-src 'self'; form-action 'none'; "
        "frame-ancestors 'none'; base-uri 'none'")


def test_koepfe_auf_jeder_antwort(dienst, hole, ablage, monkeypatch):
    wartend, kennung = bestellen(ablage, "Umzug"), fertig(ablage)
    antworten = [
        (200, hole(f"/{kennung}/")), (200, hole(f"/{kennung}/", "HEAD")), (200, hole(f"/{wartend}/")),
        (302, hole(f"/{kennung}")), (403, hole(f"/{kennung}/", host="example.org")), (404, hole("/x")),
        (405, hole(f"/{kennung}/", "POST")), (400, hole(f"/{kennung}/", "GET", "Unsinn ohne Trenner")),
        (414, hole("/" + "x" * 70_000)), (431, hole("/", "GET", "X: " + "x" * 70_000)),
        (505, Antwort(dienst.roh(b"GET / HTTP/2.0\r\n\r\n"))),
    ]
    rahmen = hole(f"/{kennung}/", fuer=())
    monkeypatch.setattr(ablage, "hole", lambda _: 1 / 0)
    antworten.append((500, hole(f"/{kennung}/")))
    for erwartet, antwort in [*antworten, (200, rahmen)]:
        assert antwort.status == erwartet
        richtlinie = auslieferung.RICHTLINIE_RAHMEN if antwort is rahmen else auslieferung.RICHTLINIE
        for name, wert in [("Content-Security-Policy", richtlinie), ("X-Content-Type-Options", "nosniff"),
                           ("Referrer-Policy", "no-referrer"), ("Cache-Control", "no-store")]:
            assert antwort.koepfe.get_all(name) == [wert], (erwartet, name)
        assert "Access-Control-Allow-Origin" not in antwort.koepfe


def test_schriften_und_module_fuer_die_sandbox(hole, ablage):
    kennung = fertig(ablage)
    for name in ("a.js", "s.woff2", "S.WOFF2", "a.css", "a.json", "a.png"):
        legen(ablage, kennung, name)
        erwartet = ["null"] if name.lower().endswith((".js", ".woff2")) else None
        antwort = hole(f"/{kennung}/{name}", "GET", "Origin: null")
        assert antwort.status == 200
        assert antwort.koepfe.get_all("Access-Control-Allow-Origin") == erwartet
    assert "Access-Control-Allow-Origin" not in hole(f"/{kennung}/fehlt.js").koepfe


@pytest.mark.parametrize("methode", ["POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "CONNECT", "STADTFEST",
                                     "get", "head"])
def test_andere_methoden(hole, ablage, methode):
    kennung = fertig(ablage)
    for weg in (f"/{kennung}/", f"/{kennung}", "/x"):
        antwort = hole(weg, methode)
        assert (antwort.status, antwort.koepfe["Allow"]) == (405, "GET, HEAD")
        assert methode.encode() not in antwort.inhalt


def test_head(hole, ablage):
    wartend, kennung = bestellen(ablage, "Umzug"), fertig(ablage)
    legen(ablage, kennung, "a.js", b"x" * 1000)
    legen(ablage, kennung, "a.svg", b"x" * 1000)
    for weg in (f"/{kennung}/", f"/{kennung}/a.js", f"/{kennung}/a.svg", f"/{wartend}/", f"/{kennung}", "/x"):
        for fuer in (("iframe",), ("document",)):
            voll, kopf = hole(weg, fuer=fuer), hole(weg, "HEAD", fuer=fuer)
            assert kopf.inhalt == b""
            assert kopf.status == voll.status
            del voll.koepfe["Date"], kopf.koepfe["Date"]
            assert kopf.koepfe.items() == voll.koepfe.items()
            assert kopf.koepfe["Content-Length"] == str(len(voll.inhalt))


def test_host(dienst, hole, ablage):
    kennung = fertig(ablage)
    assert hole(f"/{kennung}/", host=f"localhost:{dienst.port}").status == 200
    for host in ("example.org", f"example.org:{dienst.port}", "127.0.0.1", f"127.0.0.1:{dienst.port}.example.org"):
        for weg in (f"/{kennung}/", f"/{kennung}", "/x"):
            antwort = hole(weg, host=host)
            assert antwort.status == 403
            assert b"example" not in antwort.roh


def test_bindet_nur_den_eigenen_rechner(dienst):
    assert dienst.server.server_address[0] == "127.0.0.1"
