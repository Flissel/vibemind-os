"""Tests fuer druck.py. Von der Repo-Wurzel: python -m pytest spaces/abrechnung/tests -q."""
from __future__ import annotations

import dataclasses
import re
from datetime import date, datetime, timezone

import pytest

from spaces.abrechnung.druck import CSP_BLATT, Aussteller, angebot_html, hinweis_html
from spaces.abrechnung.geld import euro
from spaces.abrechnung.modell import Angebot, Zeile
from spaces.abrechnung.tests.hilfen import A, AU, z


def gesendet(name: str = "Beratung", text: str = "", zeilen: list[Zeile] | None = None,
             empfaenger: str = "Beispiel GmbH") -> Angebot:
    """Ein gesendetes Angebot mit der Nummer AN-2026-0001; `name` und `text` gelten fuer die
    eine Vorgabezeile, wenn keine `zeilen` genannt sind."""
    if zeilen is None:
        zeilen = [dataclasses.replace(z("beratung", 200, 12000), name=name, text=text)]
    return dataclasses.replace(
        A("gesendet", *zeilen),
        nummer="AN-2026-0001",
        gesendet_am=datetime(2026, 3, 2, 10, 30, tzinfo=timezone.utc),
        gueltig_bis=date(2026, 4, 1),
        empfaenger_name=empfaenger,
        empfaenger_anschrift="Musterweg 1\n00000 Beispielstadt",
    )


def entwurf() -> Angebot:
    return A("entwurf", z("beratung", 100, 12000))


def test_html_in_namen_bleibt_text():
    h = angebot_html(gesendet(name="<script>alert(1)</script>", text="<b>fett</b>"), AU, "", "")
    assert "<script" not in h
    assert "<b>fett" not in h
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in h


def test_html_in_empfaenger_und_aussteller_bleibt_text():
    boese = "<img src=x onerror=alert(1)>"
    au = Aussteller(boese, f"{boese}\nZeile 2", boese, boese)
    a = dataclasses.replace(gesendet(empfaenger=boese), empfaenger_anschrift=f"{boese}\nZeile 2")
    for h in (angebot_html(a, au, "", ""), angebot_html(entwurf(), au, boese, f"{boese}\nZeile 2")):
        assert "<img" not in h
        assert "&lt;img src=x onerror=alert(1)&gt;<br>Zeile 2" in h


def test_blatt_laedt_nichts_von_aussen():
    h = angebot_html(gesendet(), AU, "", "")
    assert not re.search(r"<(script|link|img|iframe)\b|https?://|url\(", h)


def test_blatt_ohne_verweis_und_ohne_bedienelement():
    """Das Blatt oeffnet in derselben Ansicht wie die Seite; zurueck geht es ueber den Verlauf.
    Ein Verweis oder Knopf auf dem Blatt stuende beim Drucken mit drauf."""
    for h in (angebot_html(gesendet(), AU, "", ""), angebot_html(entwurf(), AU, "Kunde", "")):
        assert not re.search(r"<(a|button|form|input|nav)\b|href=", h)


def test_summe_hinweis_und_nummer_stehen_drauf():
    zeilen = [z("einrichtung", 100, 90000, einheit="einmalig"), z("betrieb", 300, 15000, einheit="monat")]
    h = angebot_html(gesendet(zeilen=zeilen), AU, "", "")
    assert euro(135000) in h
    assert "AN-2026-0001" in h
    assert AU.hinweis in h
    assert "3 Monat(e)" in h


def test_grund_und_listenpreis_stehen_nicht_drauf():
    h = angebot_html(gesendet(zeilen=[z("beratung", 400, 10000, liste=12000, grund="Erstkunde")]), AU, "", "")
    assert "Erstkunde" not in h
    assert euro(12000) not in h
    assert euro(40000) in h


def test_entwurf_zeigt_den_heutigen_kunden_und_keine_nummer():
    h = angebot_html(entwurf(), AU, "Muster & Söhne", "")
    assert "Entwurf" in h
    assert "Muster &amp; Söhne" in h
    assert "AN-" not in h
    assert "gültig bis" not in h.lower()


def test_gesendetes_zeigt_den_eingefrorenen_empfaenger():
    h = angebot_html(gesendet(empfaenger="Alter Name"), AU, "Neuer Name", "")
    assert "Alter Name" in h
    assert "Neuer Name" not in h


def test_daten_in_deutscher_schreibweise():
    h = angebot_html(gesendet(), AU, "", "")
    assert "02.03.2026" in h
    assert "01.04.2026" in h


def test_druck_zeigt_deutsches_datum():
    """Um 23:30 UTC am 31.12. gesendet ist in Deutschland schon der 01.01."""
    a = dataclasses.replace(gesendet(), nummer="AN-2027-0001",
                            gesendet_am=datetime.fromisoformat("2026-12-31T23:30:00+00:00"),
                            gueltig_bis=date(2027, 1, 31))
    h = angebot_html(a, AU, "", "")
    assert "<th>Datum</th><td>01.01.2027</td>" in h
    assert "31.12.2026" not in h


def _mengenspalte(h: str) -> list[str]:
    """Die Werte der Mengenspalte (dritte Zelle jeder Zeile im Rumpf der Posten)."""
    rumpf = re.search(r"<tbody>(.*?)</tbody>", h, re.S)
    assert rumpf
    return [zellen[2] for zellen in (re.findall(r"<td[^>]*>(.*?)</td>", zeile)
                                     for zeile in re.findall(r"<tr>(.*?)</tr>", rumpf.group(1)))]


def test_einmalig_mit_menge_eins_zeigt_nur_einmalig():
    """Entscheidung 1 vom 05.12.: bei einmaligen Leistungen steht nur „einmalig“, nicht „1 einmalig“."""
    zeilen = [z("einrichtung", 100, 90000, einheit="einmalig")]
    for a in (gesendet(zeilen=zeilen), A("entwurf", *zeilen)):
        h = angebot_html(a, AU, "Kunde", "")
        assert _mengenspalte(h) == ["einmalig"]
        assert "1 einmalig" not in h


def test_einmalig_mit_anderer_menge_zeigt_die_menge_mal():
    zeilen = [z("einrichtung", 200, 90000, einheit="einmalig"), z("pruefung", 150, 1000, einheit="einmalig")]
    assert _mengenspalte(angebot_html(gesendet(zeilen=zeilen), AU, "", "")) == ["2 ×", "1,5 ×"]


def test_stunde_und_monat_wie_bisher():
    zeilen = [z("beratung", 100, 12000), z("beratung", 250, 12000), z("betrieb", 300, 15000, einheit="monat")]
    assert _mengenspalte(angebot_html(gesendet(zeilen=zeilen), AU, "", "")) == ["1 Std.", "2,5 Std.", "3 Monat(e)"]


def test_zurueckgezogenes_zeigt_oben_dass_es_nicht_mehr_gilt():
    """Um 23:30 UTC am 09.03. zurueckgezogen ist in Deutschland schon der 10.03."""
    a = dataclasses.replace(gesendet(), stand="zurueckgezogen", rueckzug_grund="Kunde hat abgesagt",
                            zurueckgezogen_am=datetime(2026, 3, 9, 23, 30, tzinfo=timezone.utc))
    h = angebot_html(a, AU, "", "")
    satz = "Zurückgezogen am 10.03.2026. Dieses Angebot gilt nicht mehr."
    assert satz in h
    assert h.index(satz) < h.index('<header class="kopf">')
    assert "Kunde hat abgesagt" not in h                 # der Grund ist intern wie der Absagegrund
    assert "Zurückgezogen" not in angebot_html(gesendet(), AU, "", "")


# --- Pipeline Teil E, Aufgabe 1: das Blatt traegt seine CSP, als PDF wie in sales-auge ---------------

_META_CSP = '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">'


def test_blatt_traegt_seine_csp():
    """Die CSP steht im Blatt selbst (Entscheidung 3), genau einmal und vor dem Stil; derselbe Wert wie im
    Kopf der Antwort."""
    from spaces.abrechnung import dienst, druck

    for h in (angebot_html(gesendet(), AU, "", ""), angebot_html(entwurf(), AU, "Kunde", "")):
        assert h.count(_META_CSP) == 1
        assert h.count("Content-Security-Policy") == 1
        assert h.index('<meta charset="utf-8">') < h.index(_META_CSP) < h.index("<style>")
    assert druck.CSP_BLATT == dienst.CSP_DRUCK == "default-src 'none'; style-src 'unsafe-inline'"
    assert not set('"<>&') & set(druck.CSP_BLATT)        # steht ohne `_text` im Attribut


def _seiten(pdf: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page\b", pdf))


def _als_pdf_wie_sales_auge(blaetter: list[str]) -> tuple[list[bytes], list[str]]:
    """Wie `sales-mcp/auge.py:_pdf_ausfuehren`: eigener Kontext ohne JavaScript, jede Anfrage wird gezaehlt
    und abgebrochen, A4 mit Hintergrund und 15 mm Rand."""
    sync_api = pytest.importorskip("playwright.sync_api")
    abgefangen: list[str] = []
    pdfs: list[bytes] = []

    def abbrechen(route) -> None:
        abgefangen.append(route.request.url)
        route.abort()

    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except sync_api.Error as fehler:                 # Chromium fehlt: `playwright install chromium`
            pytest.skip(f"Kein Chromium für Playwright: {type(fehler).__name__}")
        try:
            for html_blatt in blaetter:
                kontext = b.new_context(java_script_enabled=False)
                kontext.route("**/*", abbrechen)
                seite = kontext.new_page()
                seite.set_content(html_blatt, wait_until="load")
                pdfs.append(seite.pdf(format="A4", print_background=True,
                                      margin={"top": "15mm", "right": "15mm", "bottom": "15mm", "left": "15mm"}))
                kontext.close()
        finally:
            b.close()
    return pdfs, abgefangen


def probe_blatt(zeilen: int) -> str:
    """Ein gesendetes Angebot mit `zeilen` Zeilen; Umlaute, „€“, „–“ und „×“ stehen drauf."""
    vorlage = [z("beratung", 200, 12000), z("einrichtung", 200, 90000, einheit="einmalig"),
               z("betrieb", 300, 15000, einheit="monat")]
    liste = [dataclasses.replace(vorlage[i % 3], name=f"Leistung {i + 1}: Prüfung & Übergabe",
                                 text="Größere Änderungen – nach Absprache.") for i in range(zeilen)]
    return angebot_html(gesendet(zeilen=liste), AU, "", "")


def test_blatt_als_pdf_wie_sales_auge():
    pytest.importorskip("playwright.sync_api")
    (kurz, lang), abgefangen = _als_pdf_wie_sales_auge([probe_blatt(3), probe_blatt(40)])
    assert abgefangen == []
    assert kurz.startswith(b"%PDF") and lang.startswith(b"%PDF")
    assert _seiten(kurz) == 1
    assert _seiten(lang) >= 2


def test_hinweis_ist_eine_seite_mit_nur_diesem_satz():
    seite = hinweis_html('Satz <b>"x"</b> & mehr')
    assert seite.startswith("<!DOCTYPE html>") and '<html lang="de">' in seite
    assert f'http-equiv="Content-Security-Policy" content="{CSP_BLATT}"' in seite
    assert seite.count("Satz &lt;b&gt;&quot;x&quot;&lt;/b&gt; &amp; mehr") == 1 and "<b>" not in seite
    rumpf = re.search(r"<body>(.*)</body>", seite, flags=re.S).group(1)
    assert re.sub(r"<[^>]+>", "", rumpf).strip() == "Satz &lt;b&gt;&quot;x&quot;&lt;/b&gt; &amp; mehr"
    assert "<script" not in seite and "http://" not in seite and "https://" not in seite
