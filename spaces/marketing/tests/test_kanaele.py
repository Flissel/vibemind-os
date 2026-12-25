"""Tabelle Art -> Kanaele (Kanaele beliefern, Stufe A, Task 1): reine Funktionen, ohne Netz und ohne DB."""
import json

import pytest

from spaces.marketing.api import teilen
from spaces.marketing.claw import bildplaetze, kanaele, stil
from spaces.marketing.claw.kanaele import (ARTEN, KANAELE, KI_ZEILE, Medium, abschliessen, bildbeitrag_dokument,
                                           ersatz, grenze, kuerzen, marken_lesen, passende_kanaele)

LINK = "https://example.invalid/x"
ALLE = tuple(KANAELE)
MB = 1024 * 1024


def test_kanaele_gleich_teilen_beitragskanaele():
    assert set(KANAELE) == set(teilen.KANAELE_BEITRAG)


def test_arten_nennen_nur_bekannte_kanaele():
    assert set(ARTEN) == {"textbeitrag", "bildbeitrag", "reel", "auftrag", "teaser", "podcast"}
    for art, liste in ARTEN.items():
        assert all(k in KANAELE for k in liste), art
        assert len(set(liste)) == len(liste), art
    assert ARTEN["podcast"] == ()
    assert ARTEN["textbeitrag"] == ("bluesky_post", "mastodon_post", "telegram_kanal_post", "discord_post",
                                    "linkedin_post", "devto_post")
    assert ARTEN["reel"] == ARTEN["auftrag"] == ("mastodon_post", "telegram_kanal_post", "discord_post",
                                                 "youtube_post", "linkedin_post")


def test_grenzen_wie_spec():
    assert grenze("bluesky_post", False) == 300 and grenze("bluesky_post", True) == 300
    assert grenze("mastodon_post", False) == 500
    assert grenze("telegram_kanal_post", False) == 4096 and grenze("telegram_kanal_post", True) == 1024
    assert grenze("discord_post", False) == 2000
    assert KANAELE["devto_post"].titel_max == 128 and KANAELE["devto_post"].markdown
    assert KANAELE["youtube_post"].titel_max == 100 and KANAELE["youtube_post"].video_pflicht
    assert KANAELE["youtube_post"].video_dauer_max_s == 180 and KANAELE["youtube_post"].hochkant_pflicht
    assert grenze("linkedin_post", False) == 3000
    assert KANAELE["bluesky_post"].titel_max == 0 and not KANAELE["bluesky_post"].video


@pytest.mark.parametrize("roh", [None, "", "{", "[]", "17", '"marke-a"', "null"])
def test_marken_lesen_unlesbar_gibt_leer(roh):
    assert marken_lesen(roh) == {}


def test_marken_lesen_wirft_unbekannte_kanaele_und_http_links_weg():
    roh = json.dumps({"marke-a": {"kanaele": ["bluesky_post", "fax", "bluesky_post", 5, "mastodon_post"],
                                  "link": "http://example.invalid/a", "schlagworte": ["#gut", "auch gut", 7],
                                  "bild": "16:9", "newsletter_vorlage": "Boese Vorlage!"},
                      "marke-b": {"kanaele": ["devto_post"], "link": "https://example.invalid/b", "bild": "4:5",
                                  "newsletter_vorlage": "monat-kurz"}})
    m = marken_lesen(roh)
    assert m["marke-a"].kanaele == ("bluesky_post", "mastodon_post")
    assert m["marke-a"].link == "" and m["marke-a"].bild == "" and m["marke-a"].newsletter_vorlage == ""
    assert m["marke-a"].schlagworte == ("#gut",)
    assert m["marke-b"].link == "https://example.invalid/b" and m["marke-b"].bild == "4:5"
    assert m["marke-b"].newsletter_vorlage == "monat-kurz"


def test_marken_lesen_link_mit_leerzeichen_oder_anfuehrung_faellt_weg():
    m = marken_lesen(json.dumps({"marke-a": {"kanaele": ["bluesky_post"], "link": 'https://example.invalid/a "x'}}))
    assert m["marke-a"].link == ""


@pytest.mark.parametrize("name", ["Marke-A", "-marke", "", "marke a", "m" * 64, "marke-a\n", "_marke"])
def test_marken_lesen_ungueltiger_markenname_faellt_weg(name):
    assert marken_lesen(json.dumps({name: {"kanaele": ["bluesky_post"]}, "marke-b": {"kanaele": []}})) == {
        "marke-b": kanaele.Marke(kanaele=())}


def test_marken_lesen_nimmt_firmen_id_mit_unterstrich():
    """Die Marke ist die Firmen-ID (marketing.mandanten.id, ^[a-z][a-z0-9_]{1,30}$, db/050)."""
    assert set(marken_lesen(json.dumps({"marke_a": {"kanaele": ["bluesky_post"]}}))) == {"marke_a"}


def test_marken_lesen_eintrag_kein_objekt_faellt_weg():
    assert marken_lesen(json.dumps({"marke-a": ["bluesky_post"]})) == {}


def test_passende_kanaele_nur_erlaubte_in_tabellenreihenfolge():
    erlaubt = ["devto_post", "linkedin_post", "bluesky_post", "youtube_post"]
    assert passende_kanaele("textbeitrag", erlaubt, None) == [
        ("bluesky_post", False), ("linkedin_post", False), ("devto_post", False)]
    assert passende_kanaele("podcast", ALLE, None) == []
    assert passende_kanaele("unbekannt", ALLE, None) == []


def test_passende_kanaele_bild_und_video_ohne_medium_leer():
    assert passende_kanaele("bildbeitrag", ALLE, None) == []
    assert passende_kanaele("reel", ALLE, None) == []


def _video(**kw):
    werte = {"name": "vid-0123abcd-reel.mp4", "art": "video", "bytes": 5 * MB, "dauer_s": 30.0, "hochkant": True}
    werte.update(kw)
    return Medium(**werte)


def test_passende_kanaele_video_passt_ueberall_ausser_bluesky():
    assert passende_kanaele("reel", ALLE, _video()) == [
        ("mastodon_post", True), ("telegram_kanal_post", True), ("discord_post", True), ("youtube_post", True),
        ("linkedin_post", True)]


@pytest.mark.parametrize("kw", [{"dauer_s": 181.0}, {"hochkant": False}, {"hochkant": None}, {"dauer_s": None}])
def test_passende_kanaele_video_zu_lang_fuer_youtube_faellt_weg(kw):
    kanal_namen = [k for k, _ in passende_kanaele("reel", ALLE, _video(**kw))]
    assert "youtube_post" not in kanal_namen and "mastodon_post" in kanal_namen


def test_passende_kanaele_video_zu_gross_faellt_je_kanal_weg():
    namen = [k for k, _ in passende_kanaele("reel", ALLE, _video(bytes=20 * MB))]
    assert "discord_post" not in namen and "mastodon_post" in namen and "telegram_kanal_post" in namen
    namen = [k for k, _ in passende_kanaele("reel", ALLE, _video(bytes=45 * MB))]
    assert "mastodon_post" not in namen and "telegram_kanal_post" in namen


def test_passende_kanaele_bluesky_nimmt_kein_video():
    assert passende_kanaele("reel", ["bluesky_post"], _video()) == []
    assert passende_kanaele("teaser", ["bluesky_post"], _video()) == [("bluesky_post", False)]


def test_passende_kanaele_teaser_mit_zu_grossem_bild_geht_ohne_bild():
    bild = Medium(name="nl-1.jpg", art="bild", bytes=2 * MB)
    assert passende_kanaele("teaser", ["bluesky_post", "mastodon_post"], bild) == [
        ("bluesky_post", False), ("mastodon_post", True)]
    # beim Bildbeitrag faellt derselbe Kanal weg
    assert passende_kanaele("bildbeitrag", ["bluesky_post", "mastodon_post"], bild) == [("mastodon_post", True)]


def test_passende_kanaele_bild_falsche_endung_faellt_weg():
    for name in ("bild.gif", "bild.svg", "bild", "bild.mp4"):
        assert passende_kanaele("bildbeitrag", ALLE, Medium(name=name, art="bild", bytes=1000)) == [], name
    assert passende_kanaele("reel", ALLE, _video(name="vid.mov")) == []
    assert passende_kanaele("bildbeitrag", ["bluesky_post"], Medium(name="BILD.JPEG", art="bild", bytes=1000)) == [
        ("bluesky_post", True)]


def test_passende_kanaele_bild_ohne_youtube_und_devto():
    bild = Medium(name="bild.png", art="bild", bytes=1000)
    assert passende_kanaele("bildbeitrag", ALLE, bild) == [
        ("bluesky_post", True), ("mastodon_post", True), ("telegram_kanal_post", True), ("discord_post", True),
        ("linkedin_post", True)]


def test_kuerzen_an_wortgrenze_mit_auslassung():
    assert kuerzen("eins zwei drei vier", 12) == "eins zwei…"
    assert kuerzen("einlangeswortohneluecke", 6) == "einla…"


def test_kuerzen_kurzer_text_bleibt():
    assert kuerzen("kurz", 300) == "kurz"
    assert kuerzen("genau", 5) == "genau"


@pytest.mark.parametrize("maximal", [0, 1, 2, 300, 1024])
def test_kuerzen_nie_laenger_als_grenze(maximal):
    text = "Wort " * 400
    ergebnis = kuerzen(text, maximal)
    assert len(ergebnis) <= maximal
    if maximal >= 1:
        assert ergebnis.endswith("…")


def test_abschliessen_link_und_ki_zeile_ueberleben_kuerzen():
    text = ("Satz mit Inhalt " * 400)[:5000]
    ergebnis = abschliessen(text, 300, link=LINK, ki_zeile=True)
    assert ergebnis.endswith("\nhttps://example.invalid/x\nKI-generiert")
    assert len(ergebnis) <= 300
    assert "…" in ergebnis


def test_abschliessen_ohne_link_und_ki_zeile():
    assert abschliessen("  Kurz.  ", 300) == "Kurz."
    assert KI_ZEILE not in abschliessen("Kurz.", 300, ki_zeile=False)


def test_abschliessen_schlagworte_nur_wenn_sie_passen():
    mit = abschliessen("Kurz.", 300, link=LINK, schlagworte=("#eins", "zwei"))
    assert mit == "Kurz.\n\n#eins #zwei\nhttps://example.invalid/x"
    lang = "Wort " * 100
    ohne = abschliessen(lang, 300, link=LINK, schlagworte=("#eins",))
    assert "#eins" not in ohne and len(ohne) <= 300 and ohne.endswith(LINK)
    knapp = abschliessen("x" * 280, 300, schlagworte=("#" + "s" * 30,))
    assert "#s" not in knapp and knapp == "x" * 280


def test_abschliessen_wendet_hausstil_an():
    roh = "Erst das \u2014 dann jenes."
    assert abschliessen(roh, 300) == stil.hausstil(roh)[0] == "Erst das - dann jenes."


def test_abschliessen_zu_kleine_grenze_bleibt_in_der_grenze():
    ergebnis = abschliessen("Text", 15, link=LINK, ki_zeile=True)
    assert len(ergebnis) <= 15


TEXTE = {"titel": "Der Titel", "text_lang": "Lang " * 400, "text_kurz": "Kurz und gut."}


def test_ersatz_bluesky_aus_text_kurz():
    assert ersatz("bluesky_post", TEXTE, False) == {"nachricht": "Kurz und gut.", "betreff": "Der Titel"}


def test_ersatz_mastodon_ohne_kurz_nimmt_lang():
    e = ersatz("mastodon_post", {"titel": "T", "text_lang": "Nur lang."}, False)
    assert e == {"nachricht": "Nur lang.", "betreff": "T"}


def test_ersatz_telegram_mit_medium_1024():
    mit = ersatz("telegram_kanal_post", TEXTE, True)
    ohne = ersatz("telegram_kanal_post", TEXTE, False)
    assert len(mit["nachricht"]) <= 1024 and mit["nachricht"].endswith("…")
    assert 1024 < len(ohne["nachricht"]) <= 4096


def test_ersatz_devto_hat_titel():
    e = ersatz("devto_post", {**TEXTE, "titel": "T" * 200}, False)
    assert e["betreff"].startswith("T") and len(e["betreff"]) <= 128
    assert ersatz("devto_post", {"text_lang": "Text"}, False) is None


def test_ersatz_youtube_titel_hoechstens_100():
    e = ersatz("youtube_post", {**TEXTE, "titel": "Wort " * 50}, True)
    assert len(e["betreff"]) <= 100 and len(e["nachricht"]) <= 5000


def test_ersatz_ohne_titel_betreff_aus_text():
    e = ersatz("linkedin_post", {"text_lang": "Ein Text ohne Titel."}, False)
    assert e["nachricht"] == "Ein Text ohne Titel." and e["betreff"] == "Ein Text ohne Titel."


def test_ersatz_ohne_ausgangstext_gibt_none():
    assert ersatz("bluesky_post", {"titel": "T", "text_lang": "Lang."}, False) is None
    assert ersatz("linkedin_post", {"titel": "T", "text_kurz": "Kurz."}, False) is None
    assert ersatz("linkedin_post", {"titel": "T", "text_lang": "   "}, False) is None
    assert ersatz("fax", TEXTE, False) is None
    assert ersatz("linkedin_post", {"text_lang": 5}, False) is None


@pytest.mark.parametrize("verhaeltnis", ["1:1", "4:5"])
def test_bildbeitrag_dokument_hat_genau_einen_leeren_platz(verhaeltnis):
    dok = bildbeitrag_dokument("Titel", "Text des Beitrags.", verhaeltnis)
    plaetze = bildplaetze.finde(dok)
    assert len(plaetze) == 1
    assert plaetze[0].leer is True and plaetze[0].verhaeltnis == verhaeltnis
    texte = json.dumps(dok, ensure_ascii=False)
    assert "Titel" in texte and "Text des Beitrags." in texte


@pytest.mark.parametrize("verhaeltnis", kanaele.BILD_VERHAELTNISSE)
def test_bildbeitrag_dokument_haelt_die_masse_der_blockpruefung(verhaeltnis):
    """pult_bloecke_fehler (db/058) laesst width 1-600 und height 0-600 zu; sonst lehnt die Migration 122 ab."""
    props = bildbeitrag_dokument("T", "x", verhaeltnis)["bild"]["data"]["props"]
    assert 1 <= props["width"] <= 600 and 0 < props["height"] <= 600


def test_bildbeitrag_dokument_unbekanntes_verhaeltnis_ist_quadrat():
    assert bildplaetze.finde(bildbeitrag_dokument("T", "x", "16:9"))[0].verhaeltnis == "1:1"
