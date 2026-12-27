"""Kontext der Video-Werkbank: Markenwissen (nur Erlaubt-Liste) + Rowboat, ohne Kontakte und Notizen, wirft nie."""
import json
import os

import pytest

from spaces.marketing.claw import video_kontext
from spaces.marketing.claw.video_kontext import holen

LANG = " Das ist ein ausreichend langer Satz, damit die Datei nicht als leer gilt und Inhalt hat."


@pytest.fixture(autouse=True)
def _ohne_rowboat_freigabe(monkeypatch):
    monkeypatch.delenv("WERKBANK_ROWBOAT_QUELLEN", raising=False)


def firma(tmp_path, monkeypatch):
    wurzel = tmp_path / "companys"
    ordner = wurzel / "Acme"
    (ordner / "kontakte").mkdir(parents=True)
    (ordner / "Agent-Notizen").mkdir()
    (ordner / "Video-Material").mkdir()
    (ordner / "Marke.md").write_text("# Marke\nWir bauen Schulungen für den Mittelstand." + LANG, encoding="utf-8")
    (ordner / "Video-Material" / "Preise.md").write_text("Schulung kostet 1.500 Euro." + LANG, encoding="utf-8")
    (ordner / "kontakte" / "Max Mustermann.md").write_text("Max Mustermann, Schulung, Telefon." + LANG, encoding="utf-8")
    (ordner / "Agent-Notizen" / "Notiz.md").write_text("Schulung Notiz vom Agenten." + LANG, encoding="utf-8")
    monkeypatch.setenv("ROWBOAT_WISSEN_ORDNER", str(wurzel))
    monkeypatch.setenv("WERKBANK_ROWBOAT_QUELLEN", "Schulungen, Kontakte")


def rowboat_ok():
    def quellen():
        return {"ok": True, "daten": [{"id": "s1", "name": "Schulungen"}, {"id": "s2", "name": "Kontakte"}]}

    def dokumente(qid, mit_inhalt):
        assert mit_inhalt is True
        if qid == "s2":
            return {"ok": True, "daten": [{"id": "d9", "name": "Erika", "content": "Schulung Erika." + LANG}]}
        return {"ok": True, "daten": [
            {"id": "d1", "name": "Angebot 2026", "typ": "text", "content": "Schulung Angebot 2026 mit 12 Terminen." + LANG},
            {"id": "d2", "name": "Angebot 2026", "content": "Schulung Doppelt." + LANG},
            {"id": "d3", "name": "Leer", "content": ""},
            {"id": "d4", "content": "Schulung ohne Namen." + LANG}]}
    return quellen, dokumente


def test_kontakte_und_notizen_nie_im_kontext(tmp_path, monkeypatch):
    firma(tmp_path, monkeypatch)
    q, d = rowboat_ok()
    k = holen("Acme", "Schulung für den Mittelstand", quellen=q, dokumente=d)
    namen = {x.name for x in k.dokumente}
    assert namen and not any("kontakt" in n.casefold() or "notiz" in n.casefold() or "Erika" in n for n in namen)
    assert not any("Mustermann" in x.text or "Erika" in x.text for x in k.dokumente)


def test_rowboat_aus_ergibt_hinweis_statt_fehler(tmp_path, monkeypatch):
    firma(tmp_path, monkeypatch)
    k = holen("Acme", "Schulung", quellen=lambda: {"ok": False, "fehler": "weg"}, dokumente=lambda *a: {})
    assert any("Rowboat" in h for h in k.hinweise) and "Marke.md" in {x.name for x in k.dokumente}

    def wirft():
        raise OSError("kaputt")
    k = holen("Acme", "Schulung", quellen=wirft, dokumente=lambda *a: {})
    assert any("Rowboat" in h for h in k.hinweise)


def test_dokumentnamen_tragen_die_quelle(tmp_path, monkeypatch):
    firma(tmp_path, monkeypatch)
    q, d = rowboat_ok()
    k = holen("Acme", "Schulung Angebot 2026 Preise", quellen=q, dokumente=d)
    namen = [x.name for x in k.dokumente]
    assert {"Marke.md", "Schulungen/Angebot 2026"} <= set(namen)
    assert namen.count("Schulungen/Angebot 2026") == 1                 # Rowboat-Doppel zaehlt einmal
    assert {x.herkunft for x in k.dokumente} == {"marke", "rowboat"}
    assert not any(n.endswith("/Leer") for n in namen)


def test_ohne_firmenordner_und_ohne_rowboat_wirft_nie(tmp_path, monkeypatch):
    monkeypatch.setenv("ROWBOAT_WISSEN_ORDNER", str(tmp_path / "gibtsnicht"))
    k = holen("Nix", "Frage", quellen=lambda: {"ok": False}, dokumente=lambda *a: {})
    assert k.dokumente == [] and len(k.hinweise) == 2


def test_budget_gilt_hart_und_marke_bleibt(tmp_path, monkeypatch):
    firma(tmp_path, monkeypatch)
    q, d = rowboat_ok()
    frei = holen("Acme", "Schulung Angebot Preise", budget=100_000, quellen=q, dokumente=d)
    assert len(frei.dokumente) >= 3
    marke = next(x for x in frei.dokumente if x.name == "Marke.md")
    rest = [x for x in frei.dokumente if x is not marke]
    budget = len(marke.text) + len(rest[0].text) + 5          # Platz fuer hoechstens ein weiteres Dokument
    k = holen("Acme", "Schulung Angebot Preise", budget=budget, quellen=q, dokumente=d)
    assert "Marke.md" in {x.name for x in k.dokumente}
    assert sum(len(x.text) for x in k.dokumente) <= budget and len(k.dokumente) < len(frei.dokumente)
    k = holen("Acme", "Schulung Angebot Preise", budget=1, quellen=q, dokumente=d)
    assert [x.name for x in k.dokumente] == ["Marke.md"] and any("Budget" in h for h in k.hinweise)


def test_uebersprungene_rowboat_eintraege_stehen_in_den_hinweisen(tmp_path, monkeypatch):
    firma(tmp_path, monkeypatch)
    q, d = rowboat_ok()
    k = holen("Acme", "Schulung", quellen=q, dokumente=d)
    assert any("2 Dokumente ohne Text übersprungen" in h for h in k.hinweise)


# --- Erlaubt-Liste ----------------------------------------------------------------------------

def _schreiben(ordner, rel, text=None):
    text = (text or f"Schulung Mittelstand Thema Termine Bereiche Wochenbild {rel.replace('/', ' ')}.") + LANG
    ziel = ordner / rel
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(text, encoding="utf-8")


def _namen(k):
    return {x.name for x in k.dokumente}


def _frage(*rels):
    return FRAGE + " " + " ".join(r.replace("/", " ").replace(".", " ") for r in rels)


def _leer():
    return dict(quellen=lambda *a, **k: [], dokumente=lambda *a, **k: [])


FRAGE = "Schulung Mittelstand Thema Termine Bereiche Wochenbild Person Notizen Newsletter"


def test_erlaubte_dateien_kommen_und_andere_nie(tmp_path, monkeypatch):
    firma(tmp_path, monkeypatch)
    ordner = tmp_path / "companys" / "Acme"
    for rel in ("Markenhandbuch.md", "Newsletter/2026-01-01 Titel.md", "Video-Material/thema.md",
                "Termine/2026-01-02 10-00 Erika Beispiel.md", "Bereiche/x.md", "Wochenbild/y.md",
                "Notizen.md", "Unbekannt/z.md", "Marke-Alt.md", "Preise/Liste.md"):
        _schreiben(ordner, rel)
    k = holen("Acme", _frage("Markenhandbuch.md", "Newsletter/2026-01-01 Titel.md", "Video-Material/thema.md",
                             "Termine/2026-01-02 10-00 Erika Beispiel.md", "Bereiche/x.md", "Wochenbild/y.md",
                             "Notizen.md", "Unbekannt/z.md", "Marke-Alt.md", "Preise/Liste.md"), **_leer())
    namen = _namen(k)
    assert {"Marke.md", "Markenhandbuch.md", "Newsletter/2026-01-01 Titel.md", "Video-Material/thema.md"} <= namen
    assert not any(n.split("/")[0] in ("Termine", "Bereiche", "Wochenbild", "Unbekannt", "Preise") for n in namen)
    assert not namen & {"Notizen.md", "Marke-Alt.md"}


def test_grossschreibung_der_erlaubten_namen_egal(tmp_path, monkeypatch):
    firma(tmp_path, monkeypatch)
    ordner = tmp_path / "companys" / "Acme"
    _schreiben(ordner, "MARKENHANDBUCH.MD")
    _schreiben(ordner, "NEWSLETTER/a.md")
    _schreiben(ordner, "video-material/b.md")
    namen = _namen(holen("Acme", _frage("MARKENHANDBUCH.MD", "NEWSLETTER/a.md", "video-material/b.md"), **_leer()))
    assert {"markenhandbuch.md", "newsletter/a.md", "video-material/b.md"} <= {n.casefold() for n in namen}


def test_sperrwoerter_gelten_auch_in_erlaubten_ordnern(tmp_path, monkeypatch):
    firma(tmp_path, monkeypatch)
    ordner = tmp_path / "companys" / "Acme"
    _schreiben(ordner, "Video-Material/Kontakte.md")
    _schreiben(ordner, "Video-Material/thema.md")
    k = holen("Acme", _frage("Video-Material/Kontakte.md", "Video-Material/thema.md"), **_leer())
    assert "Video-Material/thema.md" in _namen(k) and "Video-Material/Kontakte.md" not in _namen(k)


def test_hinweis_zaehlt_ausgelassene_ohne_namen(tmp_path, monkeypatch):
    firma(tmp_path, monkeypatch)
    ordner = tmp_path / "companys" / "Acme"
    for i in range(3):
        _schreiben(ordner, f"Termine/2026-01-0{i} Erika{i}.md")
    _schreiben(ordner, "Bereiche/Vertrauliches.md")
    k = holen("Acme", FRAGE, **_leer())
    # Preise/ ist in diesem Fixture bereits Video-Material; ausserhalb sind 5 Dateien (4 + Agent-Notizen/Notiz.md des Fixtures)
    hinweis = next(h for h in k.hinweise if "außerhalb der erlaubten Ordner" in h)
    assert hinweis.startswith("5 Datei(en) außerhalb der erlaubten Ordner nicht gelesen")
    assert "Marke.md, Markenhandbuch.md, Newsletter/, Video-Material/" in hinweis
    alle = " ".join(k.hinweise)
    assert not any(w in alle for w in ("Erika", "Vertrauliches", "Termine/", "Bereiche/"))


def test_verknuepfung_nach_aussen_wird_ignoriert(tmp_path, monkeypatch):
    firma(tmp_path, monkeypatch)
    ordner = tmp_path / "companys" / "Acme"
    aussen = tmp_path / "aussen"
    aussen.mkdir()
    (aussen / "geheim.md").write_text("Schulung geheim Person." + LANG, encoding="utf-8")
    try:
        os.symlink(aussen / "geheim.md", ordner / "Video-Material" / "link.md")
        os.symlink(aussen, ordner / "Newsletter", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks brauchen auf diesem System erhoehte Rechte (Windows ohne Entwicklermodus)")
    k = holen("Acme", FRAGE + " geheim", **_leer())
    assert not any("geheim" in x.text or "link" in x.name or x.name.startswith("Newsletter") for x in k.dokumente)


# --- Rowboat nur aus freigegebenen Quellen ----------------------------------------------------

def _quellen_zwei():
    def quellen():
        return {"ok": True, "daten": [{"id": "s1", "name": "Schulungen"}, {"id": "s3", "name": "Geheimprojekt"}]}

    def dokumente(qid, mit_inhalt):
        if qid == "s3":
            return {"ok": True, "daten": [{"id": "g1", "name": "Plan", "content": "Schulung Geheimplan Person." + LANG}]}
        return {"ok": True, "daten": [
            {"id": "d1", "name": "Angebot", "content": "Schulung Angebot Zahlen." + LANG},
            {"id": "d2", "name": "Kontakte Liste", "content": "Schulung Kontakte Erika." + LANG}]}
    return quellen, dokumente


def _rowboat_namen(k):
    return {x.name for x in k.dokumente if x.herkunft == "rowboat"}


def test_ohne_freigabe_nichts_aus_rowboat(tmp_path, monkeypatch):
    firma(tmp_path, monkeypatch)
    monkeypatch.delenv("WERKBANK_ROWBOAT_QUELLEN")
    q, d = _quellen_zwei()
    k = holen("Acme", "Schulung Angebot Plan Geheimplan", quellen=q, dokumente=d)
    assert _rowboat_namen(k) == set()
    assert "Aus Rowboat wird nichts gelesen: keine Wissensquelle für Videos freigegeben (WERKBANK_ROWBOAT_QUELLEN)." in k.hinweise


def test_freigegebene_quelle_nur_deren_dokumente_und_fremde_nur_gezaehlt(tmp_path, monkeypatch):
    firma(tmp_path, monkeypatch)
    monkeypatch.setenv("WERKBANK_ROWBOAT_QUELLEN", "schulungen")        # andere Schreibweise
    q, d = _quellen_zwei()
    k = holen("Acme", "Schulung Angebot Plan Geheimplan Kontakte Liste", quellen=q, dokumente=d)
    assert _rowboat_namen(k) == {"Schulungen/Angebot"}                  # Sperrwort im Dokumentnamen bleibt draussen
    assert "1 Wissensquelle(n) nicht freigegeben und nicht gelesen" in k.hinweise
    assert not any("Geheimprojekt" in h for h in k.hinweise)


def test_zeilenende_in_der_variable_ist_harmlos(tmp_path, monkeypatch):
    firma(tmp_path, monkeypatch)
    monkeypatch.setenv("WERKBANK_ROWBOAT_QUELLEN", " Schulungen\r , \r")
    q, d = _quellen_zwei()
    k = holen("Acme", "Schulung Angebot", quellen=q, dokumente=d)
    assert "Schulungen/Angebot" in _rowboat_namen(k)


# --- Konzeptdatei aus Rowboat (eingabe.konzept.pfad) ------------------------------------------

KONZEPT_REL = "knowledge/Konzepte/Technologie 1 Chunking erklärt.html"


def _ablage(tmp_path, monkeypatch):
    """Rowboat-Ablage im tmp_path: <ablage>/knowledge/companys/Acme und <ablage>/knowledge/Konzepte/."""
    ablage = tmp_path / "ablage"
    wurzel = ablage / "knowledge" / "companys"
    (wurzel / "Acme").mkdir(parents=True)
    (wurzel / "Acme" / "Marke.md").write_text("# Marke\nWir bauen Schulungen für den Mittelstand." + LANG,
                                              encoding="utf-8")
    konzepte = ablage / "knowledge" / "Konzepte"
    konzepte.mkdir(parents=True)
    (konzepte / "Technologie 1 Chunking erklärt.html").write_text(
        "<html><head><style>p {color: red}</style><script>alert('x')</script></head>"
        "<body><h1>Titel</h1><p>Mehr Text</p><p>Chunking &amp; Suche</p></body></html>", encoding="utf-8")
    (ablage / "knowledge" / "Diary").mkdir()
    (ablage / "knowledge" / "Diary" / "x.md").write_text("Tagebuch geheim." + LANG, encoding="utf-8")
    (ablage / "x.html").write_text("<p>Ausserhalb</p>", encoding="utf-8")
    monkeypatch.setattr(video_kontext.markenwissen, "wurzel", lambda: str(wurzel))
    return ablage


def test_konzept_datei_wird_gelesen(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch)
    d = video_kontext.konzept_datei(KONZEPT_REL)
    assert d is not None and d.name == "konzept-datei" and d.herkunft == "rowboat-konzept"
    assert "Titel" in d.text and "Mehr Text" in d.text and "<" not in d.text
    assert "Chunking & Suche" in d.text and "alert" not in d.text and "color" not in d.text
    assert "  " not in d.text and "\n" not in d.text                    # Leerraum zusammengefasst


def test_konzept_datei_markdown_und_backslash(tmp_path, monkeypatch):
    ablage = _ablage(tmp_path, monkeypatch)
    (ablage / "knowledge" / "Konzepte" / "Plan.md").write_text("# Plan\nErst lesen, dann bauen.", encoding="utf-8")
    d = video_kontext.konzept_datei("knowledge\\Konzepte\\Plan.md")
    assert d is not None and "Erst lesen, dann bauen." in d.text


def test_konzept_datei_ausserhalb_wird_ignoriert(tmp_path, monkeypatch):
    ablage = _ablage(tmp_path, monkeypatch)
    konzepte = ablage / "knowledge" / "Konzepte"
    (konzepte / "notiz.txt").write_text("Falsche Endung." + LANG, encoding="utf-8")
    (konzepte / "gross.md").write_text("x" * 200_001, encoding="utf-8")
    (konzepte / "Ordner.md").mkdir()
    for pfad in ("knowledge/Diary/x.md", "../x.html", "knowledge/Konzepte/../../x.html",
                 "knowledge/Konzepte/../Diary/x.md", str(ablage / "x.html"), str(konzepte / KONZEPT_REL.rsplit("/", 1)[1]),
                 "/knowledge/Konzepte/Technologie 1 Chunking erklärt.html", "C:" + KONZEPT_REL, "\\\\server\\share\\" + KONZEPT_REL,
                 "knowledge/Konzepte/fehlt.html", "knowledge/Konzepte/notiz.txt", "knowledge/Konzepte/gross.md",
                 "knowledge/Konzepte/Ordner.md", "knowledge/Konzepte", "knowledge/Konzepte/", "", "   ", None, 42):
        assert video_kontext.konzept_datei(pfad) is None, pfad


def test_konzept_datei_verknuepfung_nach_aussen_wird_ignoriert(tmp_path, monkeypatch):
    ablage = _ablage(tmp_path, monkeypatch)
    try:
        os.symlink(ablage / "knowledge" / "Diary" / "x.md", ablage / "knowledge" / "Konzepte" / "link.md")
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks brauchen auf diesem System erhoehte Rechte (Windows ohne Entwicklermodus)")
    assert video_kontext.konzept_datei("knowledge/Konzepte/link.md") is None


def test_konzept_datei_wird_gekappt(tmp_path, monkeypatch):
    ablage = _ablage(tmp_path, monkeypatch)
    (ablage / "knowledge" / "Konzepte" / "lang.md").write_text("Wort " * 10_000, encoding="utf-8")
    d = video_kontext.konzept_datei("knowledge/Konzepte/lang.md")
    assert d is not None and d.text.endswith(video_kontext._VERMERK)
    assert len(d.text) == video_kontext.DOKUMENT_MAX + len(video_kontext._VERMERK)


def test_holen_haengt_konzept_datei_an(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch)
    k = holen("Acme", "Schulung Mittelstand", konzept_pfad=KONZEPT_REL, **_leer())
    assert k.dokumente[0].name == "konzept-datei" and "Marke.md" in _namen(k)
    konzept = k.dokumente[0]
    # die Konzeptdatei zaehlt gegen das Budget: ein Budget, das nur sie und die Marke fasst, laesst nichts weiter zu
    ablage_md = tmp_path / "ablage" / "knowledge" / "companys" / "Acme" / "Video-Material"
    ablage_md.mkdir()
    (ablage_md / "thema.md").write_text("Schulung Mittelstand Thema." + LANG, encoding="utf-8")
    marke = next(x for x in k.dokumente if x.name == "Marke.md")
    knapp = holen("Acme", "Schulung Mittelstand Thema", budget=len(konzept.text) + len(marke.text) + 5,
                  konzept_pfad=KONZEPT_REL, **_leer())
    assert [x.name for x in knapp.dokumente] == ["konzept-datei", "Marke.md"]
    weit = holen("Acme", "Schulung Mittelstand Thema", budget=100_000, konzept_pfad=KONZEPT_REL, **_leer())
    assert "Video-Material/thema.md" in _namen(weit)


def test_holen_ohne_pfad_wie_bisher(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch)
    ohne = holen("Acme", "Schulung Mittelstand", **_leer())
    mit_none = holen("Acme", "Schulung Mittelstand", konzept_pfad=None, **_leer())
    assert [x.name for x in ohne.dokumente] == [x.name for x in mit_none.dokumente] == ["Marke.md"]
    assert ohne.hinweise == mit_none.hinweise
    assert not any("Konzept" in h for h in ohne.hinweise)


def test_holen_mit_unlesbarem_pfad_vermerkt_ohne_pfadnamen(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch)
    k = holen("Acme", "Schulung Mittelstand", konzept_pfad="knowledge/Diary/x.md", **_leer())
    assert "konzept-datei" not in _namen(k) and "Marke.md" in _namen(k)
    assert any("Konzeptdatei" in h for h in k.hinweise) and not any("Diary" in h for h in k.hinweise)



# --- Konzeptdateien wie Rowboat sie schreibt (final review I1) --------------------------------
# Echte Dateien unter knowledge/Konzepte/ tragen den Inhalt als JSON in <head>
# (<script type="application/json" id="rowboat-konzept">); der Koerper ist nur <h1> und ein leerer Behaelter, den
# JavaScript fuellt. Die Fixture bildet diese Form nach, mit erfundenem Inhalt.

def _rowboat_html(titel: str, daten: dict) -> str:
    return ('<!DOCTYPE html>\n<html lang="de">\n<head>\n<meta charset="utf-8">\n'
            f"<title>{titel}</title>\n"
            '<script type="application/json" id="rowboat-konzept">\n'
            + json.dumps(daten, ensure_ascii=False, indent=2) +
            "\n</script>\n<style>body { color: #222 } .stufe { margin: 1em }</style>\n"
            "<script>document.getElementById('inhalt').textContent = 'aus JavaScript';</script>\n"
            f'</head>\n<body>\n<h1>{titel}</h1>\n<div id="inhalt"></div>\n</body>\n</html>\n')


def _video(thema="Würfel erklärt", bezuege=()):
    return {"art": "videokonzept", "bezuege": list(bezuege), "video": {
        "thema": thema, "zielgruppe": "Einsteiger ohne Vorwissen", "minuten": 4,
        "hook": "Warum fällt der Würfel immer auf die Sechs?", "kernaussage": "Zufall lässt sich messen.",
        "stufen": [
            {"name": "Einstieg", "szenen": [
                {"kurz": "Der Wurf", "bildart": "folien", "notiz": "Ein Würfel rollt über den Tisch."},
                {"kurz": "Die Frage", "bildart": "folien"}]},
            {"name": "Erklärung", "szenen": [
                {"kurz": "Sechs Seiten", "bildart": "bildschirm", "notiz": "Jede Seite kommt in 1 von 6 Würfen."}]}],
        "abschluss": "Probier es selbst mit 60 Würfen.", "auftrag": None}}


def _konzept_schreiben(ablage, name: str, inhalt: str) -> str:
    (ablage / "knowledge" / "Konzepte" / name).write_text(inhalt, encoding="utf-8")
    return "knowledge/Konzepte/" + name


def test_konzept_datei_liest_den_json_block_wie_rowboat_ihn_schreibt(tmp_path, monkeypatch):
    ablage = _ablage(tmp_path, monkeypatch)
    rel = _konzept_schreiben(ablage, "Würfel.html", _rowboat_html("Würfel erklärt", _video()))
    d = video_kontext.konzept_datei(rel)
    assert d is not None and d.name == "konzept-datei" and d.herkunft == "rowboat-konzept"
    for teil in ("Thema: Würfel erklärt", "Zielgruppe: Einsteiger ohne Vorwissen",
                 "Hook: Warum fällt der Würfel immer auf die Sechs?", "Kernaussage: Zufall lässt sich messen.",
                 "Einstieg", "Der Wurf: Ein Würfel rollt über den Tisch.", "Die Frage", "Erklärung",
                 "Sechs Seiten: Jede Seite kommt in 1 von 6 Würfen.", "Abschluss: Probier es selbst mit 60 Würfen."):
        assert teil in d.text, teil
    assert (d.text.index("Stufe: Einstieg") < d.text.index("- Der Wurf") < d.text.index("Stufe: Erklärung")
            < d.text.index("- Sechs Seiten") < d.text.index("Abschluss:"))
    for fremd in ("{", '"art"', "videokonzept", "color", "aus JavaScript", "bildschirm", "None"):
        assert fremd not in d.text, fremd
    assert len(d.text) > 200                                              # mehr als nur der Titel
    satz = {"video": {"stufen": [{"szenen": [{"kurz": "Ein ganzer Satz.", "notiz": "Mehr dazu."}, "kaputt",
                                             {"notiz": "Nur Notiz."}]}, None]}}
    assert video_kontext._konzept_text(satz) == "Stufe:\n- Ein ganzer Satz. Mehr dazu.\n- Nur Notiz."


def test_konzept_datei_json_ohne_video_oder_kaputt_nimmt_den_html_text(tmp_path, monkeypatch):
    ablage = _ablage(tmp_path, monkeypatch)
    ohne = _konzept_schreiben(ablage, "Ohne.html", (
        '<html><head><title>T</title><script type="application/json" id="rowboat-konzept">'
        '{"art": "konzept", "bezuege": []}</script></head><body><h1>Produkt</h1><p>Echter Text im Körper.</p>'
        "</body></html>"))
    kaputt = _konzept_schreiben(ablage, "Kaputt.html", (
        '<html><head><script type="application/json" id="rowboat-konzept">{"art": kaputt</script></head>'
        "<body><p>Text trotz kaputtem Block.</p></body></html>"))
    liste = _konzept_schreiben(ablage, "Liste.html", (
        '<html><head><script type="application/json" id="rowboat-konzept">[1, 2]</script></head>'
        "<body><p>Text trotz Liste.</p></body></html>"))
    assert video_kontext.konzept_datei(ohne).text == "Produkt Echter Text im Körper."
    assert video_kontext.konzept_datei(kaputt).text == "Text trotz kaputtem Block."
    assert video_kontext.konzept_datei(liste).text == "Text trotz Liste."


def test_html_ohne_head_ende_gibt_text(tmp_path, monkeypatch):
    assert video_kontext._html_text("<html><head><title>T</title><p>Text im Körper</p>") == "Text im Körper"
    assert video_kontext._html_text("<html><head><meta charset=utf-8><body><p>Mit Body</p>") == "Mit Body"
    assert video_kontext._html_text("<head><title>T</title>Lose im Kopf") == "Lose im Kopf"
    assert video_kontext._html_text("<head><title>T</title><style>p {}</style></head><p>Normal</p>") == "Normal"
    ablage = _ablage(tmp_path, monkeypatch)
    rel = _konzept_schreiben(ablage, "Offen.html", "<html><head><title>Titel</title><h1>Kopf offen</h1><p>Inhalt.</p>")
    assert video_kontext.konzept_datei(rel).text == "Kopf offen Inhalt."


# --- Bezuege der Konzeptdatei ([[pfad]] relativ zu knowledge/) ---------------------------------

def _mit_bezuegen(tmp_path, monkeypatch, bezuege, name="Haupt.html"):
    ablage = _ablage(tmp_path, monkeypatch)
    knowledge = ablage / "knowledge"
    _konzept_schreiben(ablage, "Anderes.html", _rowboat_html("Anderes", _video(thema="Münzen erklärt")))
    (knowledge / "Konzepte" / "Zweiter.md").write_text("# Plan\nZweiter Bezug als Markdown.", encoding="utf-8")
    (knowledge / "Konzepte" / "Dritter.md").write_text("Dritter Bezug.", encoding="utf-8")
    (knowledge / "Konzepte" / "Vierter.md").write_text("Vierter Bezug.", encoding="utf-8")
    (knowledge / "Konzepte" / "falsch.txt").write_text("Falsche Endung.", encoding="utf-8")
    (knowledge / "Konzepte" / "gross.md").write_text("x" * 200_001, encoding="utf-8")
    (knowledge / "companys" / "Acme" / "Markenhandbuch.md").write_text("# Handbuch\nSchreib klar.", encoding="utf-8")
    (knowledge / "companys" / "Acme" / "Kontakte").mkdir()
    (knowledge / "companys" / "Acme" / "Kontakte" / "Max.md").write_text("Max, Telefon 0123.", encoding="utf-8")
    (knowledge / "companys" / "Acme" / "Termine").mkdir()
    (knowledge / "companys" / "Acme" / "Termine" / "Mo.md").write_text("Termin geheim.", encoding="utf-8")
    (tmp_path / "x.md").write_text("Ganz ausserhalb geheim.", encoding="utf-8")
    (ablage / "x.md").write_text("Ablage ausserhalb geheim.", encoding="utf-8")
    rel = _konzept_schreiben(ablage, name, _rowboat_html("Haupt", _video(bezuege=bezuege)))
    return ablage, rel


def test_bezuege_werden_gelesen_mit_md_endung_und_json_block(tmp_path, monkeypatch):
    _, rel = _mit_bezuegen(tmp_path, monkeypatch, ["[[Konzepte/Anderes.html]]", "[[companys/Acme/Markenhandbuch]]"])
    b = video_kontext.konzept_bezuege(rel, "Acme")
    assert [x.name for x in b] == ["bezug/Konzepte/Anderes.html", "bezug/companys/Acme/Markenhandbuch.md"]
    assert {x.herkunft for x in b} == {"rowboat-bezug"}
    assert "Thema: Münzen erklärt" in b[0].text and "{" not in b[0].text          # HTML-Bezug ueber den JSON-Block
    assert b[1].text == "# Handbuch\nSchreib klar."                                 # .md angehaengt


def test_bezuege_mit_alias_und_backslash(tmp_path, monkeypatch):
    _, rel = _mit_bezuegen(tmp_path, monkeypatch, ["[[Konzepte/Dritter|Der Dritte]]", "[[Konzepte\\Vierter.md]]"])
    assert [x.name for x in video_kontext.konzept_bezuege(rel)] == ["bezug/Konzepte/Dritter.md",
                                                                    "bezug/Konzepte/Vierter.md"]


def test_bezuege_ausserhalb_fehlend_oder_ungueltig_werden_uebersprungen(tmp_path, monkeypatch):
    _, rel = _mit_bezuegen(tmp_path, monkeypatch, [
        "[[../../x]]", "[[../x]]", "[[../x.md]]", "[[Konzepte/../../x]]", "[[/x]]",
        "[[" + str(tmp_path / "x.md") + "]]", "[[" + str(tmp_path / "x") + "]]", "[[C:x.md]]", "[[\\\\server\\share\\x.md]]", "[[Fehlt]]",
        "[[Konzepte/fehlt.html]]", "[[Konzepte/falsch.txt]]", "[[Konzepte/gross]]", "[[Konzepte]]", "[[]]",
        "[[ | nur Alias]]", "", 42, None, {"pfad": "x"},
        "[[companys/Acme/Kontakte/Max]]", "[[companys/Acme/Termine/Mo]]"])
    assert video_kontext.konzept_bezuege(rel) == []
    k = holen("Acme", "Schulung Mittelstand", konzept_pfad=rel, **_leer())
    alles = " ".join(x.text for x in k.dokumente)
    assert "geheim" not in alles and "Telefon" not in alles and "Falsche Endung" not in alles
    assert [x.name for x in k.dokumente] == ["konzept-datei", "Marke.md"]


def test_bezuege_nur_aus_konzepte_und_companys_der_rest_still_uebersprungen(tmp_path, monkeypatch):
    """Erlaubt sind nur knowledge/Konzepte/ und knowledge/companys/ (dort weiter nur die Erlaubt-Liste). People/,
    Diary/, Voice Memos/, Agent Notes/ und Dateien direkt unter knowledge/ werden still uebersprungen: kein Text,
    kein Hinweis."""
    ablage, rel = _mit_bezuegen(tmp_path, monkeypatch, [
        "[[People/x.md]]", "[[People/x]]", "[[Diary/x]]", "[[Voice Memos/memo]]", "[[Agent Notes/a]]",
        "[[Lose]]", "[[Konzepte/Dritter]]", "[[companys/Acme/Markenhandbuch]]"])
    knowledge = ablage / "knowledge"
    for ordner, name in (("People", "x.md"), ("Voice Memos", "memo.md"), ("Agent Notes", "a.md"), ("", "Lose.md")):
        (knowledge / ordner).mkdir(exist_ok=True)
        (knowledge / ordner / name).write_text(f"Privat geheim aus {ordner or 'knowledge'}.", encoding="utf-8")
    assert [x.name for x in video_kontext.konzept_bezuege(rel, "Acme")] == [
        "bezug/Konzepte/Dritter.md", "bezug/companys/Acme/Markenhandbuch.md"]
    k = holen("Acme", "Schulung Mittelstand", budget=100_000, konzept_pfad=rel, **_leer())
    assert "geheim" not in " ".join(x.text for x in k.dokumente)
    assert "bezug/Konzepte/Dritter.md" in _namen(k) and "bezug/companys/Acme/Markenhandbuch.md" in _namen(k)
    assert not any("Bezug" in h for h in k.hinweise)                                # still, ohne Hinweis


def test_bezug_nur_people_liefert_nichts(tmp_path, monkeypatch):
    ablage, rel = _mit_bezuegen(tmp_path, monkeypatch, ["[[People/x.md]]"])
    (ablage / "knowledge" / "People").mkdir()
    (ablage / "knowledge" / "People" / "x.md").write_text("Max Muster, privat.", encoding="utf-8")
    assert video_kontext.konzept_bezuege(rel) == []
    assert video_kontext._bezug_erlaubt("People/x.md") is False
    assert video_kontext._bezug_erlaubt("Konzepte/x.md") is True
    assert video_kontext._bezug_erlaubt("companys/Acme/Markenhandbuch.md") is True


def _zweiter_mandant(ablage):
    beta = ablage / "knowledge" / "companys" / "Beta"
    beta.mkdir()
    (beta / "Marke.md").write_text("# Beta\nFremde Marke geheim.", encoding="utf-8")
    (beta / "Markenhandbuch.md").write_text("# Beta Handbuch\nFremdes Handbuch geheim.", encoding="utf-8")


def test_bezug_auf_den_eigenen_mandanten_wird_gelesen(tmp_path, monkeypatch):
    _, rel = _mit_bezuegen(tmp_path, monkeypatch, ["[[companys/Acme/Markenhandbuch]]"])
    assert [x.name for x in video_kontext.konzept_bezuege(rel, "Acme")] == ["bezug/companys/Acme/Markenhandbuch.md"]
    k = holen("Acme", "Schulung Mittelstand Handbuch", budget=100_000, konzept_pfad=rel, **_leer())
    assert "bezug/companys/Acme/Markenhandbuch.md" in _namen(k)


def test_bezug_auf_einen_anderen_mandanten_wird_still_uebersprungen(tmp_path, monkeypatch):
    """Sicherheits-Review bec0b7d8: ein Konzept von Mandant A durfte [[companys/B/Marke]] einbinden."""
    ablage, rel = _mit_bezuegen(tmp_path, monkeypatch, [
        "[[companys/Beta/Marke]]", "[[companys/Beta/Markenhandbuch.md]]", "[[companys/Acme/../Beta/Marke]]",
        "[[Konzepte/Dritter]]"])
    _zweiter_mandant(ablage)
    assert [x.name for x in video_kontext.konzept_bezuege(rel, "Acme")] == ["bezug/Konzepte/Dritter.md"]
    k = holen("Acme", "Schulung Mittelstand Handbuch", budget=100_000, konzept_pfad=rel, **_leer())
    assert "geheim" not in " ".join(x.text for x in k.dokumente)
    # der fremde Mandant still; nur der Pfad mit ".." zaehlt wie jeder ungueltige Pfad als nicht gelesen, ohne Namen
    assert [h for h in k.hinweise if "Bezug" in h] == ["1 Bezug/Bezüge des Konzepts nicht gelesen"]
    assert not any("Beta" in h for h in k.hinweise)
    # fuer Beta selbst ist derselbe Bezug erlaubt
    assert "bezug/companys/Beta/Markenhandbuch.md" in [x.name for x in video_kontext.konzept_bezuege(rel, "Beta")]


@pytest.mark.parametrize("mandant", [None, "", "Gibtsnicht"])
def test_ohne_mandantenordner_kein_bezug_aus_companys(tmp_path, monkeypatch, mandant):
    _, rel = _mit_bezuegen(tmp_path, monkeypatch, ["[[companys/Acme/Markenhandbuch]]", "[[Konzepte/Dritter]]"])
    assert [x.name for x in video_kontext.konzept_bezuege(rel, mandant)] == ["bezug/Konzepte/Dritter.md"]
    assert [x.name for x in video_kontext.konzept_bezuege(rel)] == ["bezug/Konzepte/Dritter.md"]


def test_mandantenordner_ohne_gross_klein_aber_nicht_der_fremde(tmp_path, monkeypatch):
    """ordner_finden vergleicht ohne Gross-/Kleinschreibung und Rand-Leerraum; entscheidend ist der reale Pfad."""
    ablage, rel = _mit_bezuegen(tmp_path, monkeypatch, [
        "[[companys/ACME/Markenhandbuch]]", "[[companys/beta/Markenhandbuch]]", "[[companys/BETA/Marke]]"])
    _zweiter_mandant(ablage)
    if not (ablage / "knowledge" / "companys" / "ACME").exists():
        pytest.skip("Dateisystem unterscheidet Gross-/Kleinschreibung")
    for mandant in ("acme", " ACME "):
        assert [x.name for x in video_kontext.konzept_bezuege(rel, mandant)] == [
            "bezug/companys/ACME/Markenhandbuch.md"]


def test_bezuege_hoechstens_drei_ohne_sich_selbst_und_doppelte(tmp_path, monkeypatch):
    _, rel = _mit_bezuegen(tmp_path, monkeypatch, [
        "[[Konzepte/Haupt.html]]", "[[Konzepte/Anderes.html]]", "[[Konzepte/Anderes.html|nochmal]]",
        "[[Konzepte/Zweiter]]", "[[Konzepte/Zweiter.md]]", "[[Konzepte/Dritter]]", "[[Konzepte/Vierter]]"])
    assert [x.name for x in video_kontext.konzept_bezuege(rel)] == [
        "bezug/Konzepte/Anderes.html", "bezug/Konzepte/Zweiter.md", "bezug/Konzepte/Dritter.md"]


def test_bezuege_ohne_block_oder_ohne_datei(tmp_path, monkeypatch):
    ablage = _ablage(tmp_path, monkeypatch)
    (ablage / "knowledge" / "Konzepte" / "Plan.md").write_text("[[Konzepte/Plan.md]] als Text.", encoding="utf-8")
    assert video_kontext.konzept_bezuege("knowledge/Konzepte/Plan.md") == []
    assert video_kontext.konzept_bezuege(KONZEPT_REL) == []
    for falsch in (None, "", "../x.html", "knowledge/Konzepte/fehlt.html", 42):
        assert video_kontext.konzept_bezuege(falsch) == []


def test_bezug_verknuepfung_nach_aussen_wird_ignoriert(tmp_path, monkeypatch):
    ablage, rel = _mit_bezuegen(tmp_path, monkeypatch, ["[[Konzepte/link]]"])
    try:
        os.symlink(tmp_path / "x.md", ablage / "knowledge" / "Konzepte" / "link.md")
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks brauchen auf diesem System erhoehte Rechte (Windows ohne Entwicklermodus)")
    assert video_kontext.konzept_bezuege(rel) == []


def test_holen_haengt_bezuege_nach_der_marke_an(tmp_path, monkeypatch):
    _, rel = _mit_bezuegen(tmp_path, monkeypatch, ["[[Konzepte/Anderes.html]]", "[[Konzepte/Dritter]]"])
    k = holen("Acme", "Schulung Mittelstand", konzept_pfad=rel, **_leer())
    assert [x.name for x in k.dokumente][:4] == ["konzept-datei", "Marke.md", "bezug/Konzepte/Anderes.html",
                                                 "bezug/Konzepte/Dritter.md"]
    assert "Thema: Würfel erklärt" in k.dokumente[0].text


def test_holen_bezuege_halten_das_budget(tmp_path, monkeypatch):
    _, rel = _mit_bezuegen(tmp_path, monkeypatch, ["[[Konzepte/Anderes.html]]", "[[Konzepte/Dritter]]"])
    weit = holen("Acme", "Schulung Mittelstand", konzept_pfad=rel, **_leer())
    laenge = {x.name: len(x.text) for x in weit.dokumente}
    # Platz fuer Konzept, Marke und den zweiten Bezug, nicht fuer den ersten: der erste faellt weg, der zweite bleibt
    budget = laenge["konzept-datei"] + laenge["Marke.md"] + laenge["bezug/Konzepte/Dritter.md"] + 3
    assert laenge["bezug/Konzepte/Anderes.html"] > 3
    k = holen("Acme", "Schulung Mittelstand", budget=budget, konzept_pfad=rel, **_leer())
    assert [x.name for x in k.dokumente] == ["konzept-datei", "Marke.md", "bezug/Konzepte/Dritter.md"]
    assert sum(len(x.text) for x in k.dokumente) <= budget
    assert "1 Bezug/Bezüge des Konzepts passen nicht ins Budget und fehlen" in k.hinweise
    assert not any("Anderes" in h for h in k.hinweise)                             # ohne Namen


def test_holen_bezug_auf_markenwissen_doppelt_nicht(tmp_path, monkeypatch):
    _, rel = _mit_bezuegen(tmp_path, monkeypatch, ["[[companys/Acme/Marke]]", "[[companys/Acme/Markenhandbuch]]"])
    k = holen("Acme", "Schulung Mittelstand Handbuch klar", budget=100_000, konzept_pfad=rel, **_leer())
    namen = [x.name for x in k.dokumente]
    assert namen.count("Marke.md") == 1 and "bezug/companys/Acme/Marke.md" not in namen    # Marke.md ist immer da
    assert "bezug/companys/Acme/Markenhandbuch.md" in namen and "Markenhandbuch.md" not in namen


def test_holen_mit_unlesbarem_bezug_vermerkt_ohne_namen(tmp_path, monkeypatch):
    _, rel = _mit_bezuegen(tmp_path, monkeypatch, ["[[Konzepte/Fehlt Person]]", "[[Konzepte/Dritter]]"])
    k = holen("Acme", "Schulung Mittelstand", konzept_pfad=rel, **_leer())
    assert "bezug/Konzepte/Dritter.md" in _namen(k)
    assert "1 Bezug/Bezüge des Konzepts nicht gelesen" in k.hinweise
    assert not any("Person" in h for h in k.hinweise)

def test_reservierter_name_wird_abgelehnt_vermerkt_und_aehnliche_namen_bleiben(tmp_path, monkeypatch, caplog):
    firma(tmp_path, monkeypatch)
    (tmp_path / "companys" / "Acme" / "Video-Material" / "konzept.md").write_text("Schulung Konzeptdatei." + LANG, encoding="utf-8")
    q, d = rowboat_ok()
    # Echte Namen sind immer "Ordner/Datei"; die Namen "konzept" kommen nur ueber eine gepatchte Quelle herein.
    monkeypatch.setattr(video_kontext, "_rowboat", lambda *a: [
        video_kontext.Dokument("konzept", "Schulung Falsch." + LANG, "rowboat"),
        video_kontext.Dokument(" Konzept ", "Schulung Falsch." + LANG, "rowboat"),
        video_kontext.Dokument("konzept/Plan", "Schulung Plan." + LANG, "rowboat")])
    with caplog.at_level("WARNING"):
        k = holen("Acme", "Schulung für den Mittelstand", quellen=q, dokumente=d)
    namen = {x.name for x in k.dokumente}
    assert "konzept" not in namen and not any(n.strip().casefold() == "konzept" for n in namen)
    assert "konzept/Plan" in namen and "Video-Material/konzept.md" in namen
    assert any("2 Dokument(e) mit dem reservierten Namen" in h for h in k.hinweise)
    assert "reserviert" in caplog.text and "Falsch" not in caplog.text


# --- Video-Vorgaben der Marke sind kein Material (27.12.) ---------------------------------------------------------

def _marke_text():
    k = holen("Acme", "Schulung", quellen=lambda: {"ok": False}, dokumente=lambda *a: {})
    return next(x.text for x in k.dokumente if x.name == "Marke.md")


def test_marke_md_ohne_video_vorgaben_im_kontext(tmp_path, monkeypatch):
    """Das Konzept kann sie ueberstimmen: das Modell darf den Wert der Marke nicht daneben lesen."""
    firma(tmp_path, monkeypatch)
    datei = tmp_path / "companys" / "Acme" / "Marke.md"
    rest = "## Ton\nvideo_ton: im Text bleibt." + LANG
    datei.write_text("---\nakzent: #112233\nvideo_ton: locker\nvideo_buendel: fortbildung\n---\n" + rest,
                     encoding="utf-8")
    assert _marke_text() == "---\nakzent: #112233\n---\n" + rest
    ohne = "---\nakzent:  #112233 \nstand: heute\n---\n" + rest
    datei.write_text(ohne, encoding="utf-8")
    assert _marke_text() == ohne                                                    # ohne sie Zeichen fuer Zeichen


def test_bezug_auf_marke_md_ohne_video_vorgaben(tmp_path, monkeypatch):
    ablage, rel = _mit_bezuegen(tmp_path, monkeypatch, ["[[companys/Acme/Marke]]"])
    (ablage / "knowledge" / "companys" / "Acme" / "Marke.md").write_text(
        "---\nakzent: #112233\nvideo_ton: locker\n---\nText.", encoding="utf-8")
    assert [x.text for x in video_kontext.konzept_bezuege(rel, "Acme")] == ["---\nakzent: #112233\n---\nText."]
