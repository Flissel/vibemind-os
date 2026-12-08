"""Kontext der Video-Werkbank: Markenwissen (nur Erlaubt-Liste) + Rowboat, ohne Kontakte und Notizen, wirft nie."""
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
