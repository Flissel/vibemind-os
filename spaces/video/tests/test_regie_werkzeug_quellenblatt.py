"""Das Quellenblatt fuer die Fachperson: was darin steht, dass fremder Text das Blatt nicht umbauen kann, und wann der
Ablauf es schreibt. Kein Modell, kein Netz, kein Renderer."""
from __future__ import annotations

import dataclasses
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.video_kontext import Dokument, Kontext
from spaces.marketing.claw.video_saetze import saetze
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.marketing.workers.video_stimme import Satz
from spaces.video.regie.skills.freigabe import anzeige
from spaces.video.regie.skills.grenzen import VORLAGEN
from spaces.video.regie.werkzeuge import medien, quellenblatt
from spaces.video.regie.werkzeuge.ablauf import HALT, fahren
from spaces.video.regie.werkzeuge.befund import befund_abgeben, pruefstoff_lesen
from spaces.video.regie.werkzeuge.lauf import FERTIG, Lauf, LaufFehler
from spaces.video.regie.werkzeuge.quellenblatt import QUELLENBLATT, schreiben
from spaces.video.regie.werkzeuge.sitzung import Sitzung
from spaces.video.regie.werkzeuge.texte import (SZENEN_JE_ABGABE, auftrag_lesen, aussagen_abgeben, konzept_abgeben,
                                                szenen_abgeben)
from spaces.video.regie.werkzeuge.vorgaben import VORGABEN_DATEI, Bausteine, vorgaben
from spaces.video.tests.regie_werkzeug_hilfe import (MARKE, QUELLE_1, BauteileAttrappe, befund_text, belege_aus_liste,
                                                     bestand_ordner, bis_pruefung, clips_setzen, einschub, fachlauf,
                                                     konzept_bild, konzept_text, lauf_anlegen, lauf_vorbereiten,
                                                     liste_text, szene_bild, szene_text, umgebung_leeren)

OHNE_AUSSAGE = "Diese Szene soll keine Sachaussage enthalten. Bitte prüfen."


@pytest.fixture(autouse=True)
def _nichts_vom_rechner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    umgebung_leeren(tmp_path, monkeypatch)
    monkeypatch.setattr(video_rendern, "WERKBANK", tmp_path / "werkbank")


@pytest.fixture
def lauf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Lauf:
    return fachlauf(tmp_path, monkeypatch)


@pytest.fixture
def fertig_geschrieben(lauf: Lauf) -> Lauf:
    """Die Aussagenliste und alle Szenen sind angenommen."""
    aussagen_abgeben(lauf, liste_text())
    return bis_pruefung(lauf)


@pytest.fixture
def teile(tmp_path: Path) -> BauteileAttrappe:
    return BauteileAttrappe(tmp_path / "zaehler")


def text_von(lauf: Lauf) -> str:
    return lauf.pfad(QUELLENBLATT).read_text(encoding="utf-8")


def geschrieben(lauf: Lauf) -> str:
    schreiben(lauf)
    return text_von(lauf)


def abschnitt(blatt: str, name: str) -> str:
    return blatt.split(f"\n## {name}\n")[1].split("\n## ")[0]


# --- Inhalt ------------------------------------------------------------------------------------


def test_blatt_zeigt_jeden_satz_und_jeden_beleg(fertig_geschrieben: Lauf) -> None:
    schreiben(fertig_geschrieben)
    blatt = fertig_geschrieben.pfad("quellenblatt.md").read_text(encoding="utf-8")
    assert "Leitfaden Beispiel 2024" in blatt and "Muster Prüfer" in blatt and "2026-12-28" in blatt
    for szene in fertig_geschrieben.stand()["szenen"]:
        for nr, satz in enumerate(saetze(szene["text"]["sprechtext"]), 1):
            assert f"| {nr} | {satz} |  |" in blatt
    assert "| Kapitel 2 | Der Betrieb plant 12 Schichten je Woche. |  |" in blatt
    assert "**eigener Schluss**" in blatt and "Zur Übergabe am Wochenende" in blatt.split("## Lücken")[1]


def test_aufbau(fertig_geschrieben: Lauf) -> None:
    blatt = geschrieben(fertig_geschrieben)
    szenen = fertig_geschrieben.stand()["szenen"]
    assert re.findall(r"^## (.*)$", blatt, re.M) == [
        "Quellen", "Lernziele", *(f"Szene {szene['nr']}" for szene in szenen), "Nicht verwendet", "Lücken"]
    assert blatt.startswith("# Quellenblatt\n") and fertig_geschrieben.kennung in blatt and "Mustertexte" not in blatt
    quellen = abschnitt(blatt, "Quellen")
    for quelle in vorgaben(fertig_geschrieben)["fachquellen"]:
        assert quelle["name"] in quellen and quelle["pruefsumme"] in quellen
    for zeile in ("| Herausgeber | Muster GmbH |", "| Jahr | 2024 |", "| Kennung | MU-1 |", "| Adresse |  |",
                  "| Abgerufen am | 2026-12-28 |", "| Umfang | volltext |", "| Geprüft von | Muster Prüfer |"):
        assert quellen.count(zeile) == 2
    assert "Ablauf einer Übergabe kennen" in abschnitt(blatt, "Lernziele")
    ohne, mit = abschnitt(blatt, "Szene 1"), abschnitt(blatt, "Szene 2")
    assert OHNE_AUSSAGE in ohne and "Wortlaut" not in ohne and OHNE_AUSSAGE not in mit
    for text in ("12", "Schichten", "laufen im Betrieb", "Ohne", "Rückfragen", "Mit", "Ruhe"):
        assert f"| Folie | {text} |  |" in mit
    assert "| Schild | Einstieg |  |" in mit            # steht im Video oben auf jeder Folie
    assert ("| 2 | Der Betrieb plant 12 Schichten je Woche. | steht so in der Quelle | Fachquellen/leitfaden-2.md | "
            "Kapitel 2 | Der Betrieb plant 12 Schichten je Woche. |  |") in mit
    uebrig = abschnitt(blatt, "Nicht verwendet")
    assert re.findall(r"^\| (\d+) \|", uebrig, re.M) == ["1", "3"]
    assert f"| **eigener Schluss** | {QUELLE_1} |" in uebrig and "Wochenende" not in uebrig


def test_einblendungen_stehen_auch_da(fertig_geschrieben: Lauf) -> None:
    def setzen(stand: dict) -> None:
        stand["szenen"][0]["text"]["mischung"] = [einschub(0, unterzeile="Ganz ohne Eile"), einschub(2, "figur")]

    fertig_geschrieben.aendern(setzen)
    szene = abschnitt(geschrieben(fertig_geschrieben), "Szene 1")
    assert szene.count("| Einschub | In Ruhe übergeben |  |") == 2 and "| Einschub | Ganz ohne Eile |  |" in szene
    assert szene.count("Motiv: ") == 1                  # die Figur ist kein erzeugtes Bild


def test_erzeugte_bilder_und_clips_stehen_mit_motiv_da(fertig_geschrieben: Lauf) -> None:
    def setzen(stand: dict) -> None:
        stand["szenen"][0]["text"]["mischung"] = [einschub(0, "clip", motiv="hands | <b>tools</b>"), einschub(2)]

    fertig_geschrieben.aendern(setzen)
    szene = abschnitt(geschrieben(fertig_geschrieben), "Szene 1")
    assert "| Erzeugter Clip | Motiv: hands &#124; &lt;b&gt;tools&lt;/b&gt; |  |" in szene
    assert "| Erzeugtes Bild | Motiv: two colleagues at a workbench, view 2 |  |" in szene


def test_titel_hat_ein_feld_zum_abzeichnen(fertig_geschrieben: Lauf) -> None:
    titel = fertig_geschrieben.stand()["gliederung"]["titel"]
    kopf = geschrieben(fertig_geschrieben).split("\n## ")[0]
    assert "| Angabe | Wert | Fachperson |" in kopf and f"| Titel im Video | {titel} |  |" in kopf
    assert f"| Lauf | {fertig_geschrieben.kennung} | – |" in kopf       # daran gibt es nichts abzuzeichnen


def test_verspricht_nichts_was_keiner_prueft(fertig_geschrieben: Lauf) -> None:
    kopf = geschrieben(fertig_geschrieben).split("\n## ")[0]
    satz = kopf.partition("Maschinell geprüft:")[2].partition("prüft nur die Fachperson")[0]
    maschine, _, mensch = satz.partition(". ")
    assert "Wortlaut" in maschine and "Zahlen" in maschine and "Einheiten" not in maschine
    assert "Einheiten" in mensch and "welcher Satz zu welchem Beleg gehört" in mensch


def test_trockenlauf_hat_nichts_zu_pruefen(fertig_geschrieben: Lauf) -> None:
    fertig_geschrieben.aendern(lambda stand: stand.update(trocken=True))
    kopf = geschrieben(fertig_geschrieben).split("\n## ")[0]
    assert "Mustertexte, keine Prüfung möglich" in kopf and "Maschinell geprüft" not in kopf


def test_alles_verwendet_und_keine_luecke(lauf: Lauf) -> None:
    aussagen_abgeben(lauf, liste_text(aussagen=[liste_text()["aussagen"][1]]))
    lauf.aendern(lambda stand: stand["aussagen"]["aussagen"][0].update(nr=2))       # die Nummer der Musterszenen
    blatt = geschrieben(bis_pruefung(lauf))
    assert abschnitt(blatt, "Nicht verwendet").strip() == "Keine." == abschnitt(blatt, "Lücken").strip()


def test_beleg_zweimal_genannt_steht_einmal_da(fertig_geschrieben: Lauf) -> None:
    fertig_geschrieben.aendern(lambda stand: stand["szenen"][1]["text"]["belege"].append({"nr": 2}))
    assert abschnitt(geschrieben(fertig_geschrieben), "Szene 2").count("| Kapitel 2 |") == 1


def test_code_und_bild_aus_dateien_stehen_da(lauf: Lauf, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Auf dem echten Weg angenommen: Die Codezeilen kommen aus der Datei und stehen dann im Film."""
    ordner = tmp_path / "quellen"
    ordner.mkdir()
    (ordner / "regel.py").write_text("# Kopf\nGRENZE = 77\n\nif a | b:\n    x = [1]  # <eng>\n", encoding="utf-8")
    (ordner / "tafel_1.png").write_bytes(b"png")
    monkeypatch.setenv("WERKBANK_CODE_WURZELN", f"quellen={ordner}")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"quellen={ordner}")
    aussagen_abgeben(lauf, liste_text())
    konzept_abgeben(lauf, konzept_text())
    szene = szene_text(1, bild={"schritte": [
        {"vorlage": "code", "ab_satz": 0, "ueberschrift": "Die Regel",
         "quelle": {"datei": "quellen/regel.py", "von": 2, "bis": 5}},
        {"vorlage": "bildschirm", "ab_satz": 1, "datei": "quellen/tafel_1.png", "unterschrift": "Die Tafel"}]})
    assert szenen_abgeben(lauf, [szene])["abgelehnt"] == {}
    folien = abschnitt(geschrieben(lauf), "Szene 1").partition("| Folie |")
    assert "".join(folien[1:]).split("\n\n")[0].split("\n") == [
        "| Folie | Die Regel |  |", "| Datei | regel.py:2-5 |  |", "| Zeile 2 | GRENZE = 77 |  |",
        "| Zeile 4 | if a &#124; b: |  |", "| Zeile 5 | x = \\[1\\]  # &lt;eng&gt; |  |",
        "| Folie | Die Tafel |  |", "| Bild | quellen/tafel\\_1.png |  |"]


# Je Vorlage, die die Regie waehlen darf, eine Folie mit allen Feldern aus ``video_slides.FELDER``. Bekommt die
# Werkbank eine Vorlage oder ein Feld dazu, faellt der Test darunter durch, bis beides hier und im Blatt steht.
FOLIEN: dict[str, dict[str, Any]] = {
    "titel": {"zeile": "Zeile Ahorn", "unterzeile": "Unterzeile Birke"},
    "stichpunkte": {"ueberschrift": "Kopf Buche", "punkte": ["Punkt Eiche", "Punkt Erle"]},
    "zahl": {"zahl": "4711", "einheit": "Einheit Esche", "erklaerung": "Text Fichte"},
    "zitat": {"zitat": "Zitat Kiefer", "von": "Von Linde"},
    "vergleich": {"links": {"titel": "Links Pappel", "punkte": ["Punkt Tanne"]},
                  "rechts": {"titel": "Rechts Ulme", "punkte": ["Punkt Weide"]}},
    "agenda": {"punkte": ["Teil Rose", "Teil Tulpe", "Teil Nelke"], "aktiv": 2},
    "code": {"ueberschrift": "Kopf Lilie", "datei": "regel.py:507-509", "zeilen": ["wert = 77", "", "    ende = 78"],
             "ab_zeile": 507, "markiert": [0]},
    "ausgaenge": {"ueberschrift": "Kopf Mohn", "tiefer": "Video Klee", "seitlich": "Video Farn",
                  "zurueck": "Video Moos", "zurueck_bei": "4:10"},
    "bildschirm": {"datei": "quellen/tafel.png", "unterschrift": "Unter Salbei", "ueberschrift": "Kopf Minze"},
}
# Was die Werkbank selbst dazuschreibt: Worte der Karten, Nummern der Agenda, die Nummer einer leeren Codezeile
EIGENE_WORTE = {"Mehr dazu im Video", *(wort for _, *worte in video_slides.AUSGAENGE for wort in worte)}
EIGENE_NUMMERN = {"agenda": {"01", "02", "03"}, "code": {"508"}}


class _Sichtbar(HTMLParser):
    """Die Textstuecke einer Seite, ohne Stil und Skript."""

    def __init__(self, seite: str) -> None:
        super().__init__()
        self.stuecke: list[str] = []
        self._stumm = 0
        self.feed(seite)

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        self._stumm += tag in ("style", "script", "title")

    def handle_endtag(self, tag: str) -> None:
        self._stumm -= tag in ("style", "script", "title")

    def handle_data(self, data: str) -> None:
        if data.strip() and not self._stumm:
            self.stuecke.append(data.strip())


def alle_texte(wert: Any) -> list[str]:
    if isinstance(wert, (dict, list)):
        return [t for teil in (wert.values() if isinstance(wert, dict) else wert) for t in alle_texte(teil)]
    return [wert.strip()] if isinstance(wert, str) and wert.strip() else []


def test_jede_vorlage_hat_hier_eine_volle_folie() -> None:
    assert set(FOLIEN) == set(VORLAGEN)
    assert {vorlage: set(felder) for vorlage, felder in FOLIEN.items()} == {
        vorlage: set(video_slides.FELDER[vorlage]) for vorlage in VORLAGEN}
    # Die uebrigen kommen nur als Einschub ins Video; ihr Text sind die zwei Felder, die das Blatt dort nennt
    assert {feld for vorlage in video_slides.VOLLBILD_VORLAGEN for feld in video_slides.FELDER[vorlage]} == {
        "datei", "ab_s", "schlagwort", "unterzeile"}


@pytest.mark.parametrize("vorlage", VORLAGEN)
def test_was_eine_folie_zeigt_steht_im_blatt(fertig_geschrieben: Lauf, vorlage: str) -> None:
    """Gemessen an der Seite, die gerendert wird, und an jedem Text im Schritt."""
    felder = FOLIEN[vorlage] | ({} if vorlage == "ausgaenge" else {"mehr": "Karte Distel"})
    bild = {"schritte": [{"vorlage": vorlage, "ab_satz": 0} | felder,
                         {"vorlage": "titel", "ab_satz": 1} | FOLIEN["titel"]]}
    assert video_slides.bild_pruefen(bild, 2) == []
    plan = video_slides.zeitplan(bild, [Satz("Eins.", 0.0, 2.0), Satz("Zwei.", 2.0, 4.0)], 4.0)
    seite = _Sichtbar(video_slides.komposition({"nr": 2, "variante": 0}, plan, {}, "ton.wav", 4.0)).stuecke
    fertig_geschrieben.aendern(lambda stand: stand["szenen"][1]["text"].update(bild=bild))
    tabelle = abschnitt(geschrieben(fertig_geschrieben), "Szene 2").split("\n\n")[0]
    blatt = "\n".join(zeile for zeile in tabelle.split("\n") if not re.match(r"\| \d", zeile))     # ohne die Saetze
    eigen = EIGENE_WORTE | EIGENE_NUMMERN.get(vorlage, set())
    assert "Zeile Ahorn" in seite and [text for text in seite if text not in eigen and text not in blatt] == []
    assert [text for text in alle_texte(felder) if text not in blatt] == []


# --- Fremder Text ------------------------------------------------------------------------------

BOESE = ("a | b \\| c \\ <b>fett</b> <!-- weg --> # kein [x](http://a.example) ![y](http://a.example/y.png) `code` "
         "``` *k* **s** _u_ ~~d~~ $m$ &lt;i&gt; &#124; www.a.example <http://a.example> "
         "\u202e\u2066\u200b\u00ad\u2028\u3164\u2800\x07\x1b[2J\ud800 z\r\n# Kopf\n- Punkt\n---\n| z | z |\\")
LESBAR = "Müde? „Ja“, 10.000 bis 12 % (§ 3 Abs. 2) – 5 €, 0,5 cm & mehr; A/B-Test: 'gut' = 1."


def gezeigt(text: str) -> str:
    """So soll der Leser ``BOESE`` sehen: auf einer Zeile, jedes unsichtbare Zeichen mit seiner Nummer."""
    text = anzeige(re.sub(r"\r\n|\n", " ", text))
    return text.replace("\u3164", "U+3164").replace("\u2800", "U+2800")


@pytest.fixture
def boese(fertig_geschrieben: Lauf) -> Lauf:
    """Jedes fremde Feld im Blatt traegt ``BOESE``, auch die, die eine Pruefung schon vorher sauber haelt."""
    def setzen(stand: dict) -> None:
        stand["gliederung"]["titel"] = BOESE
        stand["aussagen"]["lernziele"] = [BOESE]
        for aussage in stand["aussagen"]["aussagen"]:
            aussage.update(aussage=BOESE)
            if aussage["art"] != "luecke":
                aussage.update(quelle=BOESE, fundstelle=BOESE, wortlaut=BOESE)
        szene = stand["szenen"][1]
        szene["stufe"] = szene["text"]["sprechtext"] = szene["text"]["bild"]["schritte"][0]["einheit"] = BOESE
        szene["text"]["mischung"] = [einschub(0, schlagwort=BOESE, motiv=BOESE)]

    fertig_geschrieben.aendern(setzen)
    daten = vorgaben(fertig_geschrieben)
    quelle = daten["fachquellen"][0]
    quelle.update(name=BOESE, geprueft_von=BOESE, datum=BOESE, pruefsumme=BOESE,
                  kopf=dict.fromkeys(quelle["kopf"], BOESE))
    fertig_geschrieben.schreiben_json(VORGABEN_DATEI, daten)
    return fertig_geschrieben


def test_fremder_text_baut_das_blatt_nicht_um(fertig_geschrieben: Lauf, boese: Lauf) -> None:
    blatt = geschrieben(boese)
    assert re.findall(r"^#+ .*$", blatt, re.M) == [
        "# Quellenblatt", "## Quellen", "### Quelle 1", "### Quelle 2", "## Lernziele",
        *(f"## Szene {nr}" for nr in range(1, 9)), "## Nicht verwendet", "## Lücken"]
    spalten = None
    for zeile in blatt.split("\n"):
        if zeile.startswith("|"):
            spalten = spalten or zeile.count("|")
            assert zeile.count("|") == spalten and zeile.endswith("|")
        else:
            spalten = None
            assert "fett" not in zeile                  # Fremdes steht nur in Zellen
    assert not re.search("[<>]|(?<!\\\\)[\\[\\]`]|"
                         "[\x00-\x09\x0b-\x1f\u00ad\u200b\u2028\u202e\u2066\u2800\u3164]", blatt)


def test_der_leser_sieht_den_fremden_text_wie_er_ist(boese: Lauf) -> None:
    """Mit einem echten Markdown-Leser: Jede Zelle ist reiner Text, und keiner fehlt."""
    markdown_it = pytest.importorskip("markdown_it")
    leser = markdown_it.MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"])
    zellen: list[str] = []
    for marke in leser.parse(geschrieben(boese)):
        assert marke.type not in ("html_block", "code_block", "fence", "blockquote_open", "bullet_list_open", "hr")
        if marke.type == "inline":
            arten = {kind.type for kind in marke.children}
            assert arten <= {"text", "text_special"} or marke.content == "**eigener Schluss**"
            zellen.append("".join(kind.content for kind in marke.children))
    # Titel, Lernziel, elf Angaben der Quelle; Schild, Folie und Einschub; vier Felder je Beleg der Szenen 2, 5 und 8
    # und der zwei nicht verwendeten Aussagen; die Luecke
    assert zellen.count(gezeigt(BOESE)) == 1 + 1 + 11 + 3 + 4 * (3 + 2) + 1
    assert zellen.count(gezeigt(BOESE.replace("\u2028", " "))) == 1       # fuer den Satztrenner ist er Leerraum
    assert zellen.count(f"Motiv: {gezeigt(BOESE)}") == 1


def test_gewoehnlicher_text_bleibt_wie_er_ist(fertig_geschrieben: Lauf) -> None:
    fertig_geschrieben.aendern(lambda stand: stand["aussagen"]["aussagen"][3].update(aussage=LESBAR))
    assert f"| 4 | {LESBAR} |  |" in geschrieben(fertig_geschrieben)


# --- Wann es entsteht --------------------------------------------------------------------------


def test_ohne_kennzeichen_entsteht_keine_datei(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = bis_pruefung(lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch)))
    schreiben(lauf)
    assert not lauf.pfad(QUELLENBLATT).exists()


def test_vor_der_liste_entsteht_keine_datei(lauf: Lauf) -> None:
    schreiben(lauf)
    lauf.aendern(lambda stand: stand.update(aussagen_nur_luecken=liste_text()))
    schreiben(lauf)
    assert not lauf.pfad(QUELLENBLATT).exists()


def test_nicht_zu_schreiben_ist_ein_satz(fertig_geschrieben: Lauf) -> None:
    fertig_geschrieben.pfad(QUELLENBLATT).mkdir()
    with pytest.raises(LaufFehler, match="Das Quellenblatt ließ sich nicht schreiben"):
        schreiben(fertig_geschrieben)


def test_modell_bekommt_das_blatt_nicht(fertig_geschrieben: Lauf) -> None:
    """Der Name des Pruefers steht im Blatt und in den Vorgaben, in keiner Antwort an Regie oder Pruefer."""
    assert "Muster Prüfer" in geschrieben(fertig_geschrieben)
    for antwort in (auftrag_lesen(fertig_geschrieben), pruefstoff_lesen(fertig_geschrieben)):
        text = json.dumps(antwort, ensure_ascii=False)
        assert "Muster Prüfer" not in text and "Quellenblatt" not in text and QUELLENBLATT not in text


# --- Ablauf ------------------------------------------------------------------------------------


def bausteine() -> Bausteine:
    return Bausteine(setup_holen=lambda _: None, marke=lambda _: dict(MARKE),
                     kontext=lambda *_, **__: Kontext([Dokument("Marke.md", "Wir liefern 12 Schichten.", "marke")], []),
                     probe=lambda *_: pytest.fail("In diesem Test gehört keine Bildprüfung zum Lauf."))


def rollen(lauf: Lauf, rolle: str, _: int) -> Sitzung:
    """Beide Rollen mit den echten Abgaben; der erste Befund gibt Szene 2 zurueck, danach hat sie 64 Woerter."""
    if rolle == "pruefer":
        befund_abgeben(lauf, befund_text(lauf, {} if lauf.stand()["befunde"] else {2: "Bitte klarer."}))
    elif lauf.schritt() == "aussagen":
        aussagen_abgeben(lauf, liste_text())
    else:
        if lauf.schritt() == "konzept":
            konzept_abgeben(lauf, konzept_text())
        while lauf.schritt() == "szenen":
            offen = [szene for szene in lauf.stand()["szenen"] if szene["text"] is None][:SZENEN_JE_ABGABE]
            assert szenen_abgeben(lauf, [belege_aus_liste(lauf, szene_text(s["nr"], woerter=60 + 4 * s["runde"]))
                                         for s in offen])["abgelehnt"] == {}
    return Sitzung(1, "", None)


def los(lauf: Lauf, teile: BauteileAttrappe, rolle: Any = rollen, **angaben: Any) -> str:
    return fahren(lauf, rolle, bausteine(), teile.bauteile(), **angaben)


def vermerke(lauf: Lauf) -> list[dict[str, Any]]:
    zeilen = lauf.pfad("protokoll.jsonl").read_text(encoding="utf-8").splitlines()
    return [zeile for zeile in map(json.loads, zeilen) if zeile["art"] == "quellenblattfehler"]


def erster_satz(lauf: Lauf) -> str:
    return f"| 1 | {saetze(lauf.stand()['szenen'][1]['text']['sprechtext'])[0]} |  |"


def test_im_ablauf_vor_dem_bauen_und_am_ende(lauf: Lauf, teile: BauteileAttrappe) -> None:
    beim_bauen: list[bool] = []
    attrappe = teile.bauteile()

    def rendern(komposition: Path, roh: Path) -> None:
        beim_bauen.append(erster_satz(lauf) in abschnitt(text_von(lauf), "Szene 2"))
        attrappe.rendern(komposition, roh)

    assert fahren(lauf, rollen, bausteine(), dataclasses.replace(attrappe, rendern=rendern)) == FERTIG
    assert beim_bauen == [True] * 9                     # acht Szenen und die nachgebesserte mit ihrem neuen Text
    assert lauf.stand()["szenen"][1]["runde"] == 1 and erster_satz(lauf) in text_von(lauf)
    blatt = text_von(lauf)
    lauf.pfad(QUELLENBLATT).unlink()                    # nach einem Absturz am Ende holt es ein Start nach
    assert los(lauf, teile) == FERTIG and text_von(lauf) == blatt


def test_halt_beim_bauen_laesst_das_blatt_da(lauf: Lauf, teile: BauteileAttrappe) -> None:
    teile.render_fehler = RenderFehler("Der Browser ist weg.")
    assert los(lauf, teile) == HALT and "Der Browser ist weg." in lauf.stand()["halt"]["satz"]
    assert erster_satz(lauf) in text_von(lauf)


def test_halt_mitten_im_schreiben_nennt_fehlende_texte(lauf: Lauf, teile: BauteileAttrappe) -> None:
    def nur_drei(lauf: Lauf, rolle: str, n: int) -> Sitzung:
        if lauf.schritt() == "aussagen":
            return rollen(lauf, rolle, n)
        konzept_abgeben(lauf, konzept_text())
        szenen_abgeben(lauf, [belege_aus_liste(lauf, szene_text(nr)) for nr in (1, 2, 3)])
        return Sitzung(1, "", "Die Sitzung brach ab.")

    assert los(lauf, teile, nur_drei) == HALT
    blatt = text_von(lauf)
    assert erster_satz(lauf) in blatt and OHNE_AUSSAGE in abschnitt(blatt, "Szene 1")
    assert abschnitt(blatt, "Szene 4").strip() == "Diese Szene hat noch keinen Text."


def test_halt_vor_der_ersten_szene(lauf: Lauf, teile: BauteileAttrappe) -> None:
    def nur_liste(lauf: Lauf, rolle: str, n: int) -> Sitzung:
        return rollen(lauf, rolle, n) if lauf.schritt() == "aussagen" else Sitzung(1, "", "Die Sitzung brach ab.")

    assert los(lauf, teile, nur_liste) == HALT
    blatt = text_von(lauf)
    assert "Es gibt noch keine Szenen." in blatt and "## Szene" not in blatt
    assert "Der Betrieb plant 12 Schichten je Woche." in abschnitt(blatt, "Nicht verwendet")


@pytest.mark.parametrize("fehler", [LaufFehler("Das Quellenblatt ließ sich nicht schreiben."), KeyError("nr")])
def test_ein_fehler_am_blatt_verdeckt_keinen_halt(lauf: Lauf, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch,
                                                  fehler: Exception) -> None:
    def kaputt(_: Lauf) -> None:
        raise fehler

    monkeypatch.setattr(quellenblatt, "schreiben", kaputt)
    saetze_: list[str] = []
    abbruch = "Die Sitzung brach ab."
    assert los(lauf, teile, lambda *_: Sitzung(1, "", abbruch), melden=saetze_.append) == HALT
    assert lauf.stand()["halt"]["satz"] == abbruch and quellenblatt.NICHT_GESCHRIEBEN in saetze_
    (vermerk,) = vermerke(lauf)
    assert vermerk["ausnahme"] == type(fehler).__name__ and set(vermerk) == {"zeit", "art", "ausnahme"}


def test_vermerk_nennt_die_ursache_und_haelt_den_halt_nicht_auf(lauf: Lauf, teile: BauteileAttrappe,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    """Hinter dem Satz aus ``schreiben`` steckt ein Fehler des Systems, und der steht im Protokoll."""
    def abbruch(lauf: Lauf, rolle: str, n: int) -> Sitzung:
        return rollen(lauf, rolle, n) if lauf.schritt() == "aussagen" else Sitzung(1, "", "Die Sitzung brach ab.")

    lauf.pfad(QUELLENBLATT).mkdir()
    assert los(lauf, teile, abbruch) == HALT
    assert vermerke(lauf)[0]["ausnahme"] in ("PermissionError", "IsADirectoryError")

    echt = Lauf.protokoll

    def protokoll(self: Lauf, art: str, **felder: Any) -> None:
        if art == "quellenblattfehler":
            raise LaufFehler("Das Protokoll des Laufs ließ sich nicht schreiben.")
        echt(self, art, **felder)

    monkeypatch.setattr(Lauf, "protokoll", protokoll)
    assert los(lauf, teile, abbruch) == HALT and lauf.stand()["halt"]["satz"] == "Die Sitzung brach ab."


def test_ohne_blatt_wird_nicht_gebaut(lauf: Lauf, teile: BauteileAttrappe) -> None:
    lauf.pfad(QUELLENBLATT).mkdir()
    with pytest.raises(LaufFehler, match="Quellenblatt"):
        los(lauf, teile)
    assert teile.von("rendern") == [] and lauf.schritt() == "bauen"


def test_ablauf_ohne_kennzeichen_ohne_blatt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                            teile: BauteileAttrappe) -> None:
    lauf, saetze_ = lauf_anlegen(tmp_path, monkeypatch), []
    monkeypatch.setattr(quellenblatt, "_text", lambda *_: pytest.fail("Dieser Lauf hat kein Quellenblatt."))
    assert los(lauf, teile, melden=saetze_.append) == FERTIG
    assert not lauf.pfad(QUELLENBLATT).exists() and not any("Quellenblatt" in satz for satz in saetze_)


# --- Bildfilm ------------------------------------------------------------------------------------


@pytest.fixture
def bildfilm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Lauf:
    """Alle Szenen eines Bildfilms mit Fachquellen, darin jede Art von Einblendung."""
    lauf = fachlauf(tmp_path, monkeypatch, machart="bild", bestand=str(bestand_ordner(tmp_path)))
    aussagen_abgeben(lauf, liste_text())
    konzept_abgeben(lauf, konzept_bild())
    einblendungen = {1: {"art": "titel", "titel": "Die Übergabe", "unterzeile": "kurz und klar"},
                     2: {"art": "wortreihe", "ab_satz": 0, "woerter": ["Schreiben", "Lesen"]},
                     3: {"art": "tafel", "ab_satz": 1, "ueberschrift": "Ablauf", "punkte": ["Fragen", "Antworten"]}}
    szenen = [szene_bild(nr, einblendung=einblendungen.get(nr)) for nr in range(1, 7)]
    for ab in range(0, len(szenen), SZENEN_JE_ABGABE):
        assert szenen_abgeben(lauf, szenen[ab:ab + SZENEN_JE_ABGABE])["abgelehnt"] == {}
    return lauf


def szene_im_blatt(lauf: Lauf, nr: int) -> str:
    schreiben(lauf)
    return lauf.pfad(QUELLENBLATT).read_text(encoding="utf-8").split(f"## Szene {nr}\n")[1].split("\n## ")[0]


@pytest.mark.parametrize(("nr", "texte", "bild"), [
    (1, ["Die Übergabe", "kurz und klar"], "werkbank-weit"), (2, ["Schreiben", "Lesen"], "werkbank-nah"),
    (3, ["Ablauf", "Fragen", "Antworten"], "regal"), (4, [], "werkbank-weit")])
def test_bildfilm_nennt_einblendung_und_bild(bildfilm: Lauf, nr: int, texte: list[str], bild: str) -> None:
    szene = szene_im_blatt(bildfilm, nr)
    assert [zeile for zeile in szene.split("\n") if zeile.startswith("| Einblendung ")] == [
        f"| Einblendung | {text} |  |" for text in texte]
    assert (f"| Bild aus dem Bestand | {bild}: Ansicht {bild} in einer hellen Werkstatt. "
            "(vom Betreiber gestellt, bitte fachlich ansehen) |  |\n") in szene
    assert "| Schild |" not in szene and "| Folie |" not in szene       # beides gibt es in diesem Film nicht


def test_bildfilm_nennt_den_titel_der_veroeffentlichung(bildfilm: Lauf) -> None:
    """Den Titel der Gliederung zeigt nur eine Folie. Im Bildfilm wird er erst die Ueberschrift der Veroeffentlichung;
    was als Titel im Bild steht, ist eine Einblendung."""
    bildfilm.aendern(lambda stand: stand["gliederung"].update(titel="Die <b>Übergabe</b> | kurz"))
    schreiben(bildfilm)
    kopf = bildfilm.pfad(QUELLENBLATT).read_text(encoding="utf-8").split("\n## ")[0]
    assert ("| Titel der Veröffentlichung (nicht im Bild) | Die &lt;b&gt;Übergabe&lt;/b&gt; &#124; kurz |  |") in kopf
    assert "Titel im Video" not in kopf
    assert f"| Lauf | {bildfilm.kennung} | – |" in kopf


MOTIV = "a <b>tidy</b> workbench | [more](https://firma-a.example)"
IM_BLATT = r"a &lt;b&gt;tidy&lt;/b&gt; workbench &#124; \[more\](https\://firma-a.example)"


@pytest.fixture
def mit_motiv(bildfilm: Lauf) -> Lauf:
    """Szene 2 hat statt des Bildes ein Motiv als Text und aendert das Bild von Szene 1; alle Szenen sind gebaut."""
    bildfilm.aendern(lambda stand: stand["szenen"][1]["text"]["bildplan"].update(
        motiv={"text": MOTIV}, bezug_auf_szene=1))
    clips_setzen(bildfilm)
    return bildfilm


def bildzeile(lauf: Lauf, nr: int) -> str:
    """Die Zeile zum Bild, die letzte der ersten Tabelle; sie hat genau drei Zellen."""
    zeile = szene_im_blatt(lauf, nr).split("\n\n")[0].split("\n")[-1]
    assert zeile.count("|") == 4
    return zeile


@pytest.mark.parametrize(("art", "platz", "zusatz"), [
    ("bestellt", "Bestelltes Bild", "(vom Bilddienst erzeugt, bitte fachlich ansehen)"),
    ("ersatz", "Ersatzbild", "Zu sehen ist ein anderes Bild des Films, bitte fachlich ansehen.")])
def test_blatt_nennt_bestelltes_bild_und_ersatz(mit_motiv: Lauf, monkeypatch: pytest.MonkeyPatch, art: str,
                                                platz: str, zusatz: str) -> None:
    grund = "" if art == "bestellt" else "Der Preis | fehlt."
    monkeypatch.setattr(medien, "gebaute_bilder", lambda _: {2: medien.Szenenbild("medien/x-1.jpg", art, grund)})
    zeile = bildzeile(mit_motiv, 2)
    assert zeile.startswith(f"| {platz} | ") and zusatz in zeile and f"{IM_BLATT}, wie Szene 1, nur geändert" in zeile
    assert "medien/" not in zeile and ("Der Preis &#124; fehlt." in zeile) is (art == "ersatz")
    assert bildzeile(mit_motiv, 3).startswith("| Bild aus dem Bestand | regal: ")


def test_blatt_sagt_vor_dem_bau_und_im_trockenlauf_nichts_von_einer_bestellung(mit_motiv: Lauf) -> None:
    mit_motiv.aendern(lambda stand: stand["szenen"][1].update(clip=None))
    offen = bildzeile(mit_motiv, 2)
    assert offen.startswith("| Geplantes Bild | ") and "noch nicht gebaut" in offen
    clips_setzen(mit_motiv)
    mit_motiv.aendern(lambda stand: stand.update(trocken=True))
    muster = bildzeile(mit_motiv, 2)
    assert muster.startswith("| Musterbild | ") and IM_BLATT in muster
    assert "estellt" not in offen + muster and "Bilddienst" not in offen + muster


def test_beschreibung_und_einblendung_bauen_das_blatt_nicht_um(bildfilm: Lauf) -> None:
    daten = bildfilm.lesen_json(VORGABEN_DATEI)
    for bild in daten["bestand"]:
        bild["zeigt"] = "ein <b>Regal</b> | [mehr](https://firma-a.example)"
    bildfilm.schreiben_json(VORGABEN_DATEI, daten)
    bildfilm.aendern(lambda stand: stand["szenen"][1]["text"]["bildplan"]["einblendung"].update(
        woerter=["a | b", "<i>c</i>"]))
    szene = szene_im_blatt(bildfilm, 2)
    assert "<b>" not in szene and "<i>" not in szene and r"\[mehr\](https\://" in szene
    zeilen = [zeile for zeile in szene.split("\n") if zeile.startswith(("| Einblendung ", "| Bild aus dem Bestand "))]
    assert len(zeilen) == 3 and all(zeile.count("|") == 4 for zeile in zeilen)
