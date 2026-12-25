"""Prompts und Parser des Auftrags-Arbeiters: reine Funktionen."""
import json

import pytest

from spaces.marketing.claw import auftrag_texte as t

DREHBUCH = {"titel": "bAV in 30 Sekunden", "sprechertext": "Drei Fehler, die fast jede Firma macht.",
            "hook": "Stopp!", "dauer_s": 30}
BEITRAG = {"titel": "bAV: drei Fehler", "text_lang": "Langer Text.", "text_kurz": "Kurzer Text."}


def test_drehbuch_lesen_begrenzt_dauer():
    assert t.drehbuch_lesen(json.dumps({**DREHBUCH, "dauer_s": 200}))["dauer_s"] == 60
    assert t.drehbuch_lesen(json.dumps({**DREHBUCH, "dauer_s": 3}))["dauer_s"] == 15


def test_drehbuch_lesen_vorgabe_und_felder():
    d = t.drehbuch_lesen(json.dumps({k: v for k, v in DREHBUCH.items() if k != "dauer_s"}))
    assert d == {"titel": "bAV in 30 Sekunden", "thema": "", "sprechertext": DREHBUCH["sprechertext"],
                 "hook": "Stopp!", "dauer_s": 30}


def test_drehbuch_lesen_kaputt_none():
    assert t.drehbuch_lesen("das ist kein JSON") is None
    assert t.drehbuch_lesen("") is None
    assert t.drehbuch_lesen(json.dumps({"titel": "x"})) is None
    assert t.drehbuch_lesen(json.dumps({**DREHBUCH, "sprechertext": "x" * 901})) is None


def test_drehbuch_lesen_json_im_codeblock():
    text = "Hier das Drehbuch:\n```json\n" + json.dumps(DREHBUCH) + "\n```\nViel Erfolg!"
    assert t.drehbuch_lesen(text)["hook"] == "Stopp!"


def test_beitrag_lesen_ok():
    assert t.beitrag_lesen(json.dumps(BEITRAG)) == BEITRAG


def test_beitrag_lesen_zu_lang_none():
    assert t.beitrag_lesen(json.dumps({**BEITRAG, "text_kurz": "x" * 281})) is None
    assert t.beitrag_lesen(json.dumps({**BEITRAG, "text_lang": "x" * 1301})) is None
    assert t.beitrag_lesen(json.dumps({**BEITRAG, "titel": "x" * 91})) is None
    assert t.beitrag_lesen("kein JSON") is None


def test_prompts_nennen_marke_und_sprechzeit():
    system, nachricht = t.drehbuch_prompt("bAV", "Marke: Fin2gether")
    assert "Fin2gether" in system and "2.5" in system and "75" in system and "bAV" in nachricht
    system, nachricht = t.beitrag_prompt("bAV", "Drei Fehler.", "")
    assert "Wissen über die Marke" not in system and "Drei Fehler." in nachricht


def test_drehbuch_lesen_nicht_endliche_dauer_ist_vorgabe():
    for roh in ("NaN", "Infinity", "-Infinity"):
        text = '{"titel": "t", "sprechertext": "s", "hook": "h", "dauer_s": %s}' % roh
        assert t.drehbuch_lesen(text)["dauer_s"] == 30


def test_drehbuch_lesen_ueber_den_grenzen_none():
    assert t.drehbuch_lesen(json.dumps({**DREHBUCH, "hook": "x" * 121})) is None
    assert t.drehbuch_lesen(json.dumps({**DREHBUCH, "titel": "x" * 121})) is None


def test_drehbuch_prompt_nennt_die_obergrenze():
    system, _ = t.drehbuch_prompt("bAV", "")
    assert "900 Zeichen" in system


# ---------------------------------------------------------------- Kanaltexte des Verteilers (Kanaele beliefern)

KANAELE = [{"kanal": "bluesky_post", "mit_medium": False, "grenze": 300, "titel_max": 0, "markdown": False},
           {"kanal": "devto_post", "mit_medium": False, "grenze": 5000, "titel_max": 128, "markdown": True},
           {"kanal": "telegram_kanal_post", "mit_medium": True, "grenze": 1024, "titel_max": 0, "markdown": False}]
STUECK = {"art": "textbeitrag", "kennung": "k-1", "marke": "marke-a", "titel": "Neues Angebot",
          "texte": {"titel": "Neues Angebot", "text_lang": "Ein langer Text.", "text_kurz": "Kurz."},
          "link": "https://example.invalid/a", "zeigt_person": True, "kampagne": "Winter", "kanaele": KANAELE}


def test_kanaltexte_prompt_nennt_jede_grenze():
    system, nachricht = t.kanaltexte_prompt(STUECK, "Marke: Testmarke")
    for kanal in ("bluesky_post", "devto_post", "telegram_kanal_post"):
        assert kanal in system
    reserve = len("https://example.invalid/a") + 1 + len("KI-generiert") + 1
    assert f"höchstens {300 - reserve} Zeichen" in system
    assert f"höchstens {1024 - reserve} Zeichen" in system
    assert "Titel höchstens 128 Zeichen" in system and "Markdown" in system
    assert "JSON" in system and "Marke: Testmarke" in system
    assert "Ein langer Text." in nachricht and "Neues Angebot" in nachricht and "Winter" in nachricht
    assert "https://example.invalid/a" not in nachricht


def test_kanaltexte_prompt_ohne_link_und_person_volle_grenze():
    system, _ = t.kanaltexte_prompt({**STUECK, "link": "", "zeigt_person": False}, "")
    assert "höchstens 300 Zeichen" in system and "Wissen über die Marke" not in system


def test_kanaltexte_lesen_wirft_zu_lange_und_unbekannte_weg():
    antwort = json.dumps({
        "bluesky_post": {"nachricht": "x" * 301, "betreff": ""},
        "devto_post": {"nachricht": "Markdown-Text", "betreff": "T" * 129},
        "telegram_kanal_post": {"nachricht": "  Gut.  ", "betreff": "egal"},
        "fax": {"nachricht": "nein"}})
    assert t.kanaltexte_lesen(antwort, KANAELE) == {"telegram_kanal_post": {"nachricht": "Gut.", "betreff": ""}}
    antwort = json.dumps({"devto_post": {"nachricht": "Text", "betreff": " Titel "},
                          "bluesky_post": {"nachricht": "", "betreff": "x"}})
    assert t.kanaltexte_lesen(antwort, KANAELE) == {"devto_post": {"nachricht": "Text", "betreff": "Titel"}}
    assert t.kanaltexte_lesen(json.dumps({"devto_post": {"nachricht": "Text"}}), KANAELE) == {}


def test_kanaltexte_lesen_unbrauchbar_gibt_leer():
    for antwort in ("kein json", "", None, 5, json.dumps([1, 2]), json.dumps({"bluesky_post": "nur text"}),
                    json.dumps({"bluesky_post": {"nachricht": 7}})):
        assert t.kanaltexte_lesen(antwort, KANAELE) == {}
    assert t.kanaltexte_lesen(json.dumps({"bluesky_post": {"nachricht": "ok"}}), "kaputt") == {}


def test_kanaltexte_lesen_verwirft_fremde_links_und_erwaehnungen():
    """Behebungsrunde 5: eine Antwort mit einer URL, die nicht der Link der Marke ist, oder einer @-Erwaehnung ist
    fuer diesen Kanal unbrauchbar (dann nimmt der Arbeiter den festen Ersatz)."""
    link = "https://example.invalid/a"
    antwort = json.dumps({
        "bluesky_post": {"nachricht": "Jetzt ansehen: https://fremd.example.invalid/x", "betreff": ""},
        "mastodon_post": {"nachricht": "Danke @fremder@example.invalid fuer den Tipp", "betreff": ""},
        "telegram_kanal_post": {"nachricht": "Mehr unter https://example.invalid/a.", "betreff": ""},
        "discord_post": {"nachricht": "Schreib an info@example.invalid, www.example.invalid hilft", "betreff": ""},
        "linkedin_post": {"nachricht": "Ganz normaler Text.", "betreff": ""}})
    kan = [{"kanal": k, "grenze": 500, "titel_max": 0} for k in
           ("bluesky_post", "mastodon_post", "telegram_kanal_post", "discord_post", "linkedin_post")]
    texte = t.kanaltexte_lesen(antwort, kan, link=link)
    assert set(texte) == {"telegram_kanal_post", "linkedin_post"}
    # ohne Link der Marke ist jede URL fremd
    assert "telegram_kanal_post" not in t.kanaltexte_lesen(antwort, kan)


def test_kanaltexte_lesen_verwirft_nackte_adressen_und_mails():
    """Zweite Behebungsrunde: eine Adresse ohne Schema mit Pfad (bit.ly/…, t.me/…) und eine E-Mail-Adresse sind
    ebenso fremd. Der Link der Marke ohne Schema bleibt erlaubt."""
    link = "https://example.invalid/a"
    antwort = json.dumps({
        "bluesky_post": {"nachricht": "Kurz: bit.ly/abc123 lohnt sich", "betreff": ""},
        "mastodon_post": {"nachricht": "Komm in t.me/kanal", "betreff": ""},
        "telegram_kanal_post": {"nachricht": "Fragen an hallo@example.invalid", "betreff": ""},
        "discord_post": {"nachricht": "Alles unter example.invalid/a.", "betreff": ""},
        "linkedin_post": {"nachricht": "Jetzt auf fremd.example.invalid/b schauen", "betreff": ""}})
    kan = [{"kanal": k, "grenze": 500, "titel_max": 0} for k in
           ("bluesky_post", "mastodon_post", "telegram_kanal_post", "discord_post", "linkedin_post")]
    assert set(t.kanaltexte_lesen(antwort, kan, link=link)) == {"discord_post"}


@pytest.mark.parametrize("text", [
    "Das geht z.B. so.", "Das geht z. B. so.", "Wir lieben Node.js und ASP.NET.", "Dr. Muster sagt: 9.5/10 Punkte.",
    "Am 25.12./26.12. geschlossen.", "Ja und/oder nein.", "Version 2.0 ist da."])
def test_kanaltexte_lesen_abkuerzungen_und_namen_mit_punkt_bleiben(text):
    kan = [{"kanal": "mastodon_post", "grenze": 500, "titel_max": 0}]
    antwort = json.dumps({"mastodon_post": {"nachricht": text, "betreff": ""}})
    assert t.kanaltexte_lesen(antwort, kan, link="https://example.invalid/a") == {
        "mastodon_post": {"nachricht": text, "betreff": ""}}


# ---------------------------------------------------------------- Haertung 2: fremd weiter gefasst

MARKE = "https://example.invalid/a"


@pytest.mark.parametrize("text", [
    "Lade per ftp://fremd.example.invalid/datei",            # jedes Schema mit //
    "HTTPS://FREMD.example.invalid/x",                         # Gross/Klein
    "Schreib an mailto:jemand",                                # mailto: ohne //
    "Ruf an: tel:0000",                                        # tel:
    "Hier //fremd.example.invalid/x lesen",                    # protokoll-relativ
    "Mehr [hier](https://fremd.example.invalid/x).",           # Markdown-Ziel fremd
    "Mehr [hier](/relativ).",                                  # Markdown-Ziel ohne Host
    "Mehr [hier](#anker).",
    "Mehr [hier](fremd.example.com).",
    "Mehr auf example.com",                                    # nackter Host ohne Pfad
    "Besuch fremd.example.org!",
    "Alles unter example.net.",
    "Alles unter EXAMPLE.COM",
    "Neu: www.fremd.example.invalid",
    "https://example.invalid@fremd.example.invalid/x",         # Benutzerteil vor dem Host
    "https://fremd.example.invalid",                           # anderer Host, auch als Unterdomain
])
def test_fremd_erkennt_weitere_formen(text):
    assert t.fremd(text, MARKE) is True


@pytest.mark.parametrize("endung", sorted(t.ENDUNGEN))
def test_fremd_erkennt_jede_endung_der_liste(endung):
    """Haertung 2/3: die vollstaendige Liste. Die wenigen Dateiendungen gelten nackt als Dateiname, mit Pfad als Host."""
    from spaces.marketing.claw.fremde_adressen import DATEI_ENDUNGEN
    assert t.fremd(f"Mehr auf example.{endung} lesen", MARKE) is (endung not in DATEI_ENDUNGEN)
    assert t.fremd(f"Mehr auf example.{endung}/x lesen", MARKE) is True


@pytest.mark.parametrize("text", [
    "Mehr unter https://example.invalid/a/b",                  # unter dem Pfad der Marke (Haertung 2/4)
    "Mehr unter HTTPS://Example.Invalid/a",
    "Mehr unter https://www.example.invalid/a",
    "Alles unter www.example.invalid/a.",
    "Alles unter example.invalid/a.",
    "Mehr [im Beitrag](https://example.invalid/a) lesen.",    # dev.to: Markdown auf den Marken-Link
    "Mehr [im Beitrag](example.invalid/a) lesen.",
])
def test_fremd_laesst_den_host_der_marke_zu(text):
    assert t.fremd(text, MARKE) is False


@pytest.mark.parametrize("text", [
    "Ende.Der naechste Satz beginnt ohne Leerzeichen.",
    "Den bericht.pdf gibt es im Anhang.",
    "Neu in v2.1: schnellere Suche.",
    "Wir starten um 9.30 Uhr.",
    "Das kostet nur 9,99 Euro.",
    "Preise ab 1.299,00 Euro im Monat.",
    "Das geht z.B. so, u.a. mit Tee, d.h. ohne Zucker.",
    "Wir lieben Node.js und ASP.NET.",
    "Gebaut mit Node.js/TypeScript und viel Kaffee.",
    "Version 2.0 ist da.",
    "Am 25.12./26.12. geschlossen.",
    "Ja und/oder nein, das ist hier die Frage.",
    "Dr. Muster sagt: 9.5/10 Punkte.",
    "Siehe Kapitel 3.2.1 im Handbuch.",
    "Hinweis: Das ist neu. Mehr dazu morgen.",
    "Lies die notes.md und die setup.cfg zuerst.",
    "Unser Team (drei Leute) baut weiter // bald mehr.",
    "Tempo 30 km/h vor der Schule.",
])
def test_fremd_gewoehnliche_saetze_schlagen_nicht_an(text):
    assert t.fremd(text, MARKE) is False


@pytest.mark.parametrize("text", ["Das war es.Info folgt morgen.", "Neu ist die App.Link und Anleitung folgen."])
def test_satzende_ohne_leerzeichen_ist_am_server_fremd_und_der_arbeiter_trennt(text):
    """Haertung 2/1 (vorher eine Ausnahme in fremd): am Server streng, der Arbeiter setzt das Leerzeichen."""
    assert t.fremd(text, MARKE) is True
    assert t.fremd(t.punkt_trennen(text, MARKE), MARKE) is False
    kan = [{"kanal": "mastodon_post", "grenze": 500, "titel_max": 0}]
    texte = t.kanaltexte_lesen(json.dumps({"mastodon_post": {"nachricht": text, "betreff": ""}}), kan, link=MARKE)
    assert texte["mastodon_post"]["nachricht"] == t.punkt_trennen(text, MARKE)
