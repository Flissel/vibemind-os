"""Marketing-Oberflaeche, lange Videos (08.12.): eine Pruefseite je Video mit Leiste, Player und Szenenliste. Seit
dem Selbstlauf (10.12.) ohne Urteile: je Szene ein Wunsch (Entwurf) und der eigene Text, dazu Wuensche speichern,
Verbessern, Ganz neu ab Gliederung und Fertig, an Sales; nach dem Senden ist das Video zu. Ohne Datenbank: daten.*
sind die Attrappen aus test_oberflaeche_werkbank. Alle Firmen, Videos und Texte sind erfunden; ausgeloest oder
versendet wird nichts."""
from __future__ import annotations

import re

import pytest
from fastapi import HTTPException

from spaces.marketing.api import medienablage
from spaces.marketing.api import werkbank as werkbank_api
from spaces.marketing.api.oberflaeche import daten, huelle, werkbank, werkbank_abgabe, werkbank_pruefen
from spaces.marketing.tests.test_oberflaeche_werkbank import (  # noqa: F401 (Fixtures a, an, c)
    AID, C, CLIP, FREMD, H, KENNUNG, SZENE, VIDEO, _get, _kontexte, _post, a, an, c)

CLIP3 = "wb-aaaaaaaa-s03-f1.mp4"
EN = {**H, "cookie": "mk_firma=alpha; sprache=en"}


def _seite(c) -> str:
    r = _get(c, f"/oberflaeche/werkbank/{AID}")
    assert r.status_code == 200
    return r.text


def _li(t: str, nr: int) -> str:
    """Der Ausschnitt einer Szene aus der Liste."""
    teil = t[t.index(f'<li class="szene" id="szene-{nr}"'):]
    ende = teil.find('<li class="szene"', 1)
    return teil[:ende] if ende > 0 else teil[:teil.index('<div class="abgabe-fuss">')]


# --- Seite -------------------------------------------------------------------------------------------

def test_seite_zeigt_player_liste_und_formular(c, a):
    t = _get(c, f"/oberflaeche/werkbank/{AID}").text
    assert 'data-modus="clips"' in t and 'id="wb-player"' in t and 'id="wb-abgabe"' in t
    assert 'id="szene-1"' in t and 'data-src="/oberflaeche/medien/wb-aaaaaaaa-s01-f1.mp4?' in t
    assert 'name="w-1"' in t and 'name="u-1"' not in t and "noch kein Clip" in t


def test_seite_fremd_oder_kaputt(c, a):
    a.fehler["werk"] = daten.DatenFehler("abgelehnt", "Unbekannter Auftrag")
    assert _get(c, f"/oberflaeche/werkbank/{FREMD}").status_code == 422
    assert _get(c, "/oberflaeche/werkbank/kein-auftrag").status_code == 422
    assert ("werk", "alpha", "kein-auftrag") not in a.aufrufe


def test_gliederung_quellen_und_aufgegebene_szene(c, a):
    t = _seite(c)
    assert "Warum Sauerteig" in t and "Eine Zahl zur Ruhezeit" in t and "Backbuch · S. 12" in t
    assert "Passt die Gliederung?" not in t and "Zweimal durchgefallen." in t and "braucht deinen Wunsch" in t
    assert "Als Nächstes: Gliederung." in t


def test_szene_inhalte_in_der_liste(c, a):
    a.werk["szenen"][0] = dict(SZENE)
    li = _li(_seite(c), 1)
    assert "Clip wird geprüft" in li and "Länge 0:42" in li and 'data-dauer="42.0"' in li
    assert 'class="clip-verweis" href="/oberflaeche/medien/wb-aaaaaaaa-s01-f1.mp4?' in li
    assert "Der Teig ruht zwölf Stunden." in li and "12 Stunden Ruhe" in li and "Quelle: Backbuch" in li
    assert "Bild 1: <b>Zahl</b> – 12 · Stunden Ruhe" in li and "Blende" in li
    assert "etwas ruhiger sprechen" in li and "Passt der Clip?" not in li and "Einstieg" in li


def test_zeitplan_mit_uebergang():
    szenen = [{"nr": 1, "dauer_s": 30}, {"nr": 2, "dauer_s": 20.5}, {"nr": 3, "dauer_s": None},
              {"nr": 4, "dauer_s": 10}]
    assert werkbank_pruefen.zeitplan(szenen, [{"nach_nr": 2, "dauer_s": 2.0}]) == {1: 0.0, 2: 32.0, 3: 52.5, 4: 52.5}


def test_zeitplan_ohne_uebergaenge_und_mit_unsinn():
    szenen = [{"nr": 2, "dauer_s": 5}, {"nr": 1, "dauer_s": True}, {"nr": "x", "dauer_s": 9}, "kaputt"]
    assert werkbank_pruefen.zeitplan(szenen, None) == {1: 0.0, 2: 0.0}
    unsinn = [{"nach_nr": "2", "dauer_s": 1}, "x", {"nach_nr": 2, "dauer_s": -1}]
    assert werkbank_pruefen.zeitplan([{"nr": 1, "dauer_s": 4}, {"nr": 2, "dauer_s": 4}], unsinn) == {1: 0.0, 2: 4.0}


def test_modus_video_clips_leer():
    mit_clip = {"szenen": [{"nr": 1, "stand": "fertig", "clip_datei": CLIP}], "alle_fertig": True}
    assert werkbank_pruefen.modus(mit_clip, {"datei": VIDEO}) == "video"
    assert werkbank_pruefen.modus({**mit_clip, "video_veraltet": True}, {"datei": VIDEO}) == "clips"
    assert werkbank_pruefen.modus(mit_clip, {"datei": "../geheim.mp4"}) == "clips"
    assert werkbank_pruefen.modus(mit_clip, None) == "clips"
    assert werkbank_pruefen.modus({**mit_clip, "alle_fertig": "ja"}, {"datei": VIDEO}) == "clips"
    ohne = {"szenen": [{"nr": 1, "stand": "text_wartet", "clip_datei": CLIP},
                       {"nr": 2, "stand": "fertig", "clip_datei": "../x.mp4"}], "alle_fertig": False}
    assert werkbank_pruefen.modus(ohne, None) == "leer"
    assert werkbank_pruefen.modus({}, None) == "leer"


def test_fertiges_video_startzeiten_und_kopierfelder(c, a):
    a.werk.update({"alle_fertig": True, "gliederung_stand": "text_ok",
                   "hf_uebergaenge": [{"nach_nr": 2, "dauer_s": 2.0}],
                   "szenen": [{"nr": 1, "kurz": "Der Teig ruht", "stand": "fertig", "clip_datei": CLIP, "dauer_s": 30},
                              {"nr": 2, "kurz": "Im Ofen", "stand": "fertig", "clip_datei": "wb-aaaaaaaa-s02-f1.mp4",
                               "dauer_s": 20.5}]})
    a.liste[0].update({"datei": VIDEO, "dauer_s": 600, "video_titel": "Sauerteig in zehn Minuten",
                       "beschreibung": "Alles zur Ruhezeit.", "zeitmarken": [{"zeit": "0:00", "name": "Start"},
                                                                              {"zeit": "1:30", "name": "Ofen"}]})
    t = _seite(c)
    assert 'data-modus="video"' in t and 'src="/oberflaeche/medien/wb-aaaaaaaa-video-f2.mp4?' in t
    assert 'id="szene-1" data-nr="1" data-start="0.0" data-dauer="30.0"' in t
    assert 'id="szene-2" data-nr="2" data-start="32.0" data-dauer="20.5"' in t
    assert "Das fertige Video" in t and "Sauerteig in zehn Minuten" in t and "0:00 Start\n1:30 Ofen" in t
    assert "Länge 10:00" in t and 'class="ohne"' not in t
    assert '<li class="fertig"' in t and "Alles fertig." in t
    a.werk["video_veraltet"] = True
    t = _seite(c)
    assert 'data-modus="clips"' in t and "Seit dem Zusammenfügen hat sich eine Szene geändert." in t
    assert 'data-start=""' in t and "Sauerteig in zehn Minuten" in t


def test_video_fehler_neu_zusammenfuegen(c, an):
    an.werk.update({"alle_fertig": True, "video_fehler": "Ton fehlt",
                    "szenen": [{"nr": 1, "stand": "fertig", "clip_datei": CLIP}]})
    t = _seite(c)
    assert "Ton fehlt" in t and 'form="wb-neu-bauen"' in t and "Video neu zusammenfügen" in t
    assert f'<form id="wb-neu-bauen" method="post" action="/oberflaeche/werkbank/{AID}/neu-bauen">' in t


def test_ohne_clip_platzhalter_mit_grund(c, a):
    a.werk.update({"gliederung_stand": "text_ok",
                   "szenen": [{"nr": 1, "stand": "text_wartet", "sprechtext": "Eins."},
                              {"nr": 2, "stand": "text_wartet", "sprechtext": "Zwei."}]})
    t = _seite(c)
    assert 'data-modus="leer"' in t and "<video" not in t and 'class="platzhalter"' in t
    assert "Die Texte werden gerade geprüft. Danach entstehen die Clips." in t and "noch kein Clip" not in t
    assert '<span class="ohne" data-nr="1"' in t and '<span class="ohne" data-nr="2"' in t
    a.werk.update({"gliederung_stand": "text_wartet", "szenen": []})
    assert "Zuerst die Gliederung" in _seite(c)


def test_ungueltiger_clipname_wird_uebersprungen(c, a):
    a.werk["szenen"][0]["clip_datei"] = "../x.mp4"
    a.werk["szenen"][2]["clip_datei"] = CLIP3
    t = _seite(c)
    assert 'data-modus="clips"' in t and "../x.mp4" not in t
    assert 'id="szene-1" data-nr="1" data-start="" data-dauer="" data-src=""' in t
    assert '<span class="ohne" data-nr="1"' in t and '<span data-nr="3"' in t
    spieler = t[t.index('id="wb-player"'):]
    assert spieler[:spieler.index(">")].count("wb-aaaaaaaa-s03-f1.mp4?") == 1
    assert "noch kein Clip" in _li(t, 1)


def test_clip_signatur_spielt_aus_der_ablage(c, a, tmp_path, monkeypatch):
    (tmp_path / CLIP).write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 64)
    monkeypatch.setenv(medienablage.LAEDEN_ENV, str(tmp_path))
    monkeypatch.delenv(medienablage.ENV, raising=False)
    li = _li(_seite(c), 1)
    adresse = li.split('data-src="', 1)[1].split('"', 1)[0].replace("&amp;", "&")
    assert c.get(adresse).status_code == 200


# --- Leiste und Bedienung ----------------------------------------------------------------------------

def test_leiste_je_stand():
    s = werkbank_pruefen.schritte
    assert s({"gliederung_stand": "text_wartet"}, [], "leer") == [
        ("gliederung", "wartet", 1), ("texte", "spaeter", 0), ("clips", "spaeter", 0), ("video", "spaeter", 0)]
    assert s({"gliederung_stand": "text_ok"}, [], "leer")[0] == ("gliederung", "fertig", 0)
    assert s({"gliederung_stand": "geplant"}, [], "leer")[0] == ("gliederung", "laeuft", 0)
    texte = [{"stand": "text_wartet"}, {"stand": "text_wartet"}, {"stand": "geplant"}]
    assert s({"gliederung_stand": "text_ok"}, texte, "leer") == [
        ("gliederung", "fertig", 0), ("texte", "wartet", 2), ("clips", "spaeter", 0), ("video", "spaeter", 0)]
    assert s({}, [{"stand": "geplant"}, {"stand": "text_ok"}], "leer")[1] == ("texte", "laeuft", 0)
    clips = [{"stand": "text_ok"}, {"stand": "wird_erzeugt"}, {"stand": "fertig"}]
    assert s({}, clips, "clips") == [
        ("gliederung", "fertig", 0), ("texte", "fertig", 0), ("clips", "laeuft", 0), ("video", "spaeter", 0)]
    assert s({}, [{"stand": "clip_wartet"}, {"stand": "fertig"}], "clips")[2] == ("clips", "wartet", 1)
    fertig = [{"stand": "fertig"}, {"stand": "fertig"}]
    assert s({"alle_fertig": True}, fertig, "video") == [
        ("gliederung", "fertig", 0), ("texte", "fertig", 0), ("clips", "fertig", 0), ("video", "fertig", 0)]
    assert s({"alle_fertig": True}, fertig, "clips")[3] == ("video", "laeuft", 0)


def test_leiste_aufgegeben_wartet_auf_dich():
    s = werkbank_pruefen.schritte
    aufgegeben = {"gliederung_stand": "geplant", "gliederung_aufgegeben": "Zu wenig Quellen."}
    assert s(aufgegeben, [], "leer")[0] == ("gliederung", "wartet", 1)
    leer = {"gliederung_stand": "geplant", "gliederung_aufgegeben": "  "}
    assert s(leer, [], "leer")[0] == ("gliederung", "laeuft", 0)
    szenen = [{"stand": "geplant", "aufgegeben": "Zweimal durchgefallen."}, {"stand": "text_wartet"},
              {"stand": "geplant"}]
    assert s({"gliederung_stand": "text_ok"}, szenen, "leer")[1] == ("texte", "wartet", 2)
    szenen = [{"stand": "geplant", "aufgegeben": "Leer."}, {"stand": "text_ok"}]
    assert s({}, szenen, "leer")[1] == ("texte", "wartet", 1)


def test_platzhalter_aufgegeben_zeigt_den_weg_weiter(c, a):
    """Selbstlauf: kein Ja mehr. Aufgegebenes zeigt den Knopf, mit dem es weitergeht; Wartendes wird geprueft."""
    a.werk.update({"gliederung_stand": "geplant", "gliederung_aufgegeben": "Zu wenig Quellen.", "szenen": []})
    t = _seite(c)
    assert ("Die Gliederung kam nicht durch. Mit „Ganz neu ab Gliederung“ und deinem Wunsch geht es weiter."
            in t and "wird vorbereitet" not in t)
    assert "Als Nächstes: Gliederung." in t
    a.werk.update({"gliederung_stand": "text_ok", "szenen": [
        {"nr": 1, "stand": "geplant", "aufgegeben": "Zweimal durchgefallen."}, {"nr": 2, "stand": "text_ok"}]})
    t = _seite(c)
    assert "Eine Szene kam nicht durch. Schreib deinen Wunsch dazu und drück „Verbessern“." in t
    assert "Die ersten Clips entstehen" not in t and "Als Nächstes: Texte." in t
    a.werk.update({"gliederung_stand": "text_wartet", "gliederung_aufgegeben": None, "szenen": []})
    assert "Zuerst die Gliederung: Sie wird gerade geprüft. Danach entstehen Texte und Clips." in _seite(c)
    a.werk.update({"gliederung_stand": "text_ok", "szenen": [{"nr": 1, "stand": "text_wartet"}]})
    assert "Die Texte werden gerade geprüft. Danach entstehen die Clips." in _seite(c)


def test_kein_ja_und_kein_warten_auf_dich_in_den_texten():
    """Im Selbstlauf gibt es kein Ja: kein Text der Pruefseite verlangt eins oder sagt, etwas warte auf dich."""
    for s, verboten in (("de", r"\b(dein(em)? Ja|wartet auf dich)\b"), ("en", r"\b(your yes|for you)\b")):
        for schluessel, text in werkbank_pruefen.TEXTE[s].items():
            assert not re.search(verboten, text), (s, schluessel, text)


def test_leiste_satz_auf_der_seite(c, a):
    t = _seite(c)
    leiste = t[t.index('<ol class="ablauf"'):]
    leiste = leiste[:leiste.index("</ol>")]
    assert leiste.count("<li ") == 4 and '<li class="wartet"' in leiste and '<li class="spaeter"' in leiste
    assert '<span class="zustand">offen (1)</span>' in leiste and "wartet auf" not in leiste
    a.werk.update({"gliederung_stand": "text_ok", "szenen": [{"nr": 1, "stand": "text_ok"}]})
    assert "Gerade in Arbeit: Clips." in _seite(c)


def test_selbst_erlaubt_je_stand():
    erlaubt = werkbank_pruefen.selbst_erlaubt
    nach_106 = {"text_selbst_fassung": None}
    for stand in ("text_wartet", "text_ok", "clip_wartet", "fertig"):
        assert erlaubt({"stand": stand, "sprechtext": "Der Teig ruht.", **nach_106}), stand
    for stand in ("geplant", "wird_erzeugt"):
        assert not erlaubt({"stand": stand, "sprechtext": "Der Teig ruht.", **nach_106}), stand
    assert not erlaubt({"stand": "text_ok", "sprechtext": "  ", **nach_106})
    assert not erlaubt({"stand": "fertig", **nach_106})
    # A5: ohne den Schluessel (Code vor Migration 106) gibt es keinen eigenen Text
    assert not erlaubt({"stand": "text_ok", "sprechtext": "Der Teig ruht."})
    for name in ("bedienung", "gliederung_bedienung", "_urteil_html", "_wahl", "ZAHLEN"):
        assert not hasattr(werkbank_pruefen, name), name


def test_knoepfe_je_stand(c, a):
    t = _seite(c)
    drei, zwei = _li(t, 3), _li(t, 2)
    assert "Nochmal versuchen" in drei and 'form="wb-nochmal-3"' in drei and "Clip zu kurz" in drei
    assert 'name="w-3"' in drei and "Szene wieder öffnen" not in drei and "Ohne Wunsch entsteht" not in drei
    assert "Zweimal durchgefallen." in zwei and 'name="w-2"' in zwei and "Nochmal schreiben" not in zwei
    form = t[t.index('<form id="wb-abgabe"'):]
    form = form[:form.index("</form>") + len("</form>")]
    assert "<form" not in form[1:] and f'method="post" action="/oberflaeche/werkbank/{AID}/verbessern"' in form
    assert f'<form id="wb-nochmal-3" method="post" action="/oberflaeche/werkbank/{AID}/szene/3/nochmal">' in t
    assert t.index('id="wb-nochmal-3"') > t.index('id="wb-abgabe"') + len(form)
    assert f'<form id="wb-ganz-neu" method="post" action="/oberflaeche/werkbank/{AID}/ganz-neu"' in t
    assert t.index('id="wb-ganz-neu"') > t.index('id="wb-abgabe"') + len(form)
    assert 'name="csrf"' in form and 'type="radio"' not in t


def test_felder_je_szene(c, a):
    a.werk["szenen"][0].update({"sprechtext": "Der Teig ruht.", "fassung": 3, "wunsch": "alt",
                                "wunsch_entwurf": "ruhiger", "text_selbst_fassung": None})
    t = _seite(c)
    eins, zwei = _li(t, 1), _li(t, 2)
    assert '<textarea name="w-1" maxlength="2000" rows="2">ruhiger</textarea>' in eins and ">alt</textarea>" not in eins
    assert '<input type="hidden" name="f-1" value="3">' in eins
    assert f'<input type="hidden" name="ws-1" value="{werkbank_pruefen.text_marke("ruhiger")}">' in eins
    v1 = werkbank_pruefen.szene_marke(a.werk["szenen"][0], KENNUNG)
    assert re.fullmatch("[0-9a-f]{16}", v1) and f'<input type="hidden" name="v-1" value="{v1}">' in eins
    selbst = eins[eins.index('<details class="selbst">'):]
    assert '<textarea name="t-1" maxlength="4000"' in selbst and ">Der Teig ruht.</textarea>" in selbst
    h1 = werkbank_pruefen.text_marke("Der Teig ruht.")
    assert f'<input type="hidden" name="h-1" value="{h1}">' in selbst
    assert "Eigener Text oder Wunsch: je Szene nur eins davon." in selbst
    assert 'name="t-2"' not in zwei and 'name="h-2"' not in zwei and 'name="w-2"' in zwei
    a.werk["szenen"][0].pop("text_selbst_fassung")              # Daten vor Migration 106: kein eigener Text
    assert 'name="t-1"' not in _li(_seite(c), 1)
    assert '<button type="button" class="sprung" data-nr="1">Szene 1 · Der Teig ruht' in eins


def test_vermerk_selbst_geaendert(c, a):
    a.werk["szenen"][0].update({"sprechtext": "Selbst geschrieben.", "fassung": 3, "text_selbst_fassung": 3})
    li = _li(_seite(c), 1)
    assert '<span class="chip warn">selbst geändert</span>' in li
    assert "Aussagen nicht neu gegen die Quellen geprüft." in li
    for anders in (2, None, True, "3"):
        a.werk["szenen"][0]["text_selbst_fassung"] = anders
        li = _li(_seite(c), 1)
        assert "selbst geändert" not in li and "nicht neu gegen die Quellen" not in li, anders


def test_enter_loest_nie_verbessern_aus(c, a):
    """Enter in einem Feld schickt das Formular mit seinem ersten Absendeknopf: das muss "Wuensche speichern" sein."""
    t = _seite(c)
    form = t[t.index('<form id="wb-abgabe"'):]
    form = form[:form.index("</form>")]
    knoepfe = [b for b in re.findall(r"<button\b[^>]*>", form) if 'type="submit"' in b and " form=" not in b]
    assert len(knoepfe) == 2
    assert f'formaction="/oberflaeche/werkbank/{AID}/wuensche"' in knoepfe[0] and 'value="verbessern"' in knoepfe[1]


def test_meldung_steht_in_der_szene(c, a):
    r = _post(c, f"/oberflaeche/werkbank/{AID}/szene/3/nochmal",
              {"v": werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=versucht&s=3#szene-3"
    t = _get(c, r.headers["location"].split("#", 1)[0]).text
    li = _li(t, 3)
    assert li.split(">", 1)[1].startswith('<p class="meldung">Die Szene wird noch einmal versucht.</p>')
    assert t.count("Die Szene wird noch einmal versucht.") == 1 and 'class="erfolg"' not in t
    for s in ("9", "abc", "0003", ""):
        t = _get(c, f"/oberflaeche/werkbank/{AID}?m=versucht&s={s}").text
        assert '<p class="erfolg">Die Szene wird noch einmal versucht.</p>' in t and 'class="meldung"' not in t, s
    assert 'class="meldung"' not in _get(c, f"/oberflaeche/werkbank/{AID}?m=unsinn&s=3").text


def test_gliederung_als_erster_abschnitt(c, a):
    t = _seite(c)
    assert '<details class="gliederung" id="gliederung">' in t
    assert t.index('id="gliederung"') < t.index('<ol class="szenen">') < t.index('id="szene-1"')
    assert t.index('id="wb-abgabe"') < t.index('id="gliederung"')
    assert 'name="u-g"' not in t and 'name="w-g"' not in t
    a.werk.update({"gliederung_stand": "geplant", "gliederung_aufgegeben": "Zu wenig Quellen."})
    t = _seite(c)
    assert '<details class="gliederung" id="gliederung" open>' in t and "Zu wenig Quellen." in t
    assert 'name="u-g"' not in t


def test_uebergaenge_warten_hinweis(c, a, monkeypatch):
    monkeypatch.setattr(daten, "werk", lambda m, aid: {"werk": a.werk, "gliederung_kennung": KENNUNG,
                                                       "kennungen": {}, "werkbank": {"hf_wartet": 2}})
    assert "2 Übergänge warten in Sales auf deine Freigabe." in _seite(c)
    monkeypatch.setattr(daten, "werk", lambda m, aid: {"werk": a.werk, "werkbank": {"hf_wartet": 0}})
    assert "Übergänge warten" not in _seite(c)


def test_alles_maskiert(c, a):
    a.werk["szenen"][0].update({"kurz": '<b>"Kopf"</b>', "sprechtext": '<b>Fett</b> "Zitat"',
                                "wunsch_entwurf": "<b>w</b>", "stufe": "<i>Stufe</i>", "text_selbst_fassung": None})
    a.werk["szenen"][1]["aufgegeben"] = "<i>weg</i>"
    a.werk["szenen"][2]["fehler"] = "<u>kurz</u>"
    a.werk.update({"gliederung_stand": "geplant", "gliederung_aufgegeben": "<s>dünn</s>"})
    t = _seite(c)
    assert '<b>"Kopf"' not in t and "<b>Fett" not in t and "<b>w</b>" not in t and "<i>Stufe" not in t
    assert "&lt;b&gt;&quot;Kopf&quot;&lt;/b&gt;" in t and "&lt;b&gt;Fett&lt;/b&gt; &quot;Zitat&quot;" in t
    assert ">&lt;b&gt;w&lt;/b&gt;</textarea>" in t and "&lt;i&gt;Stufe&lt;/i&gt;" in t
    assert "<i>weg" not in t and "&lt;i&gt;weg&lt;/i&gt;" in t
    assert "<u>kurz" not in t and "&lt;u&gt;kurz&lt;/u&gt;" in t
    assert "<s>dünn" not in t and "&lt;s&gt;dünn&lt;/s&gt;" in t
    assert '<textarea name="t-1" maxlength="4000" rows="6">&lt;b&gt;Fett&lt;/b&gt; &quot;Zitat&quot;</textarea>' in t


def test_csp_skript_ohne_abrufe(c, a):
    kopf = _get(c, f"/oberflaeche/werkbank/{AID}").headers["content-security-policy"]
    assert kopf == huelle.CSP + "; script-src 'self'; connect-src 'self'"


def test_skript_am_ende(c, a):
    t = _seite(c)
    assert t.count("<script") == 4
    assert '<script src="/oberflaeche/werkbank/pruefen.js" defer></script>' in t
    assert '<script src="/oberflaeche/werkbank/karte.js" defer></script>' in t
    assert t.index("<script") > t.index('<div class="abgabe-fuss">')


def test_keine_inline_stile_oder_skripte(c, a):
    seiten = [_seite(c), c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text,
              _post(c, GANZ_NEU, {"w-neu": "Kürzer"}).text]
    for t in seiten:
        assert ' style="' not in t and "<script>" not in t and " on" + "click=" not in t
        assert re.search(r"<[^>]*\son[a-z]+\s*=", t) is None


def test_szenenseite_leitet_um(c, a):
    r = c.get(f"/oberflaeche/werkbank/{AID}/szene/3", headers={**H, **C}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}#szene-3"
    assert c.get(f"/oberflaeche/werkbank/{AID}/szene/3", headers=C, follow_redirects=False).status_code == 401
    assert not {"werk", "werke"} & {x[0] for x in a.aufrufe}          # die Umleitung liest keine Daten


@pytest.mark.parametrize("nr", ["0", "1000", "x"])
def test_szenenseite_falsche_nummer(c, a, nr):
    r = c.get(f"/oberflaeche/werkbank/{AID}/szene/{nr}", headers={**H, **C}, follow_redirects=False)
    assert r.status_code == 422
    assert _get(c, "/oberflaeche/werkbank/kein-auftrag/szene/1").status_code == 422
    assert not {"werk", "werke"} & {x[0] for x in a.aufrufe}


def test_englisch(c, a):
    t = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert ">Improve</button>" in t and ">Save wishes</button>" in t and "Next up: Outline." in t
    assert "Outline" in t and "Texts" in t and "Finished video" in t and ">Start again from the outline</button>" in t
    assert "no clip yet" in t and "Verbessern" not in t and "Wünsche" not in t


# --- Selbstlauf (10.12.): Wuensche je Szene, Verbessern, Ganz neu, Fertig an Sales --------------------------------

WUENSCHE = f"/oberflaeche/werkbank/{AID}/wuensche"
VERBESSERN = f"/oberflaeche/werkbank/{AID}/verbessern"
GANZ_NEU = f"/oberflaeche/werkbank/{AID}/ganz-neu"
AN_SALES = f"/oberflaeche/werkbank/{AID}/an-sales"
GEAENDERT = "Diese Szene hat sich inzwischen geändert. Sieh sie dir noch einmal an."


def _vier(a):
    """Vier Szenen in verschiedenen Staenden, Szene 2 mit gespeichertem Wunsch-Entwurf. text_selbst_fassung: die
    Daten kommen nach Migration 106 (sonst gibt es keinen eigenen Text)."""
    a.werk.update({"gliederung_stand": "text_ok", "szenen": [
        {"nr": 1, "stand": "clip_wartet", "fassung": 2, "sprechtext": "Alt eins.", "clip_datei": CLIP},
        {"nr": 2, "stand": "text_ok", "fassung": 1, "sprechtext": "Alt zwei.", "wunsch_entwurf": "kürzer"},
        {"nr": 3, "stand": "fertig", "fassung": 4, "sprechtext": "Alt drei."},
        {"nr": 4, "stand": "geplant", "fassung": 1, "aufgegeben": "Zweimal durchgefallen."}]})
    for s in a.werk["szenen"]:
        s["text_selbst_fassung"] = None
    a.kennungen, a.kennung = {}, None


def _marken(a) -> dict:
    """Was die Seite beim jetzigen Stand je Szene mitschickt (f-, h-, ws-) und was in den Feldern steht (w-, t-): so
    sieht ein Absenden von einer frisch geladenen Seite ohne Aenderung aus."""
    p = werkbank_pruefen
    werte = {}
    for s in a.werk["szenen"]:
        nr = s["nr"]
        werte.update({f"f-{nr}": str(s.get("fassung") or ""), f"ws-{nr}": p.text_marke(s.get("wunsch_entwurf")),
                      f"w-{nr}": s.get("wunsch_entwurf") or ""})
        if p.selbst_erlaubt(s):
            werte.update({f"h-{nr}": p.text_marke(s.get("sprechtext")), f"t-{nr}": s.get("sprechtext")})
    return werte


def _rohvideo(a):
    """Alles fertig, ein aktuelles Rohvideo der Fassung 2, Auftrag noch in der Werkbank."""
    a.werk.update({"alle_fertig": True, "video_fassung": 2, "video_veraltet": False, "gliederung_stand": "text_ok",
                   "szenen": [{"nr": 1, "stand": "fertig", "fassung": 1, "clip_datei": CLIP, "dauer_s": 30}]})
    a.liste[0].update({"datei": VIDEO, "dauer_s": 30})


def test_seite_ohne_radios_mit_wunschfeld_und_entwurf(c, a):
    _vier(a)
    t = _seite(c)
    assert 'type="radio"' not in t and 'name="u-' not in t and "data-zahl" not in t and "zaehlung" not in t
    assert '<textarea name="w-2" maxlength="2000" rows="2">kürzer</textarea>' in _li(t, 2)
    assert '<textarea name="w-1" maxlength="2000" rows="2"></textarea>' in _li(t, 1)
    for nr in (1, 2, 3, 4):
        assert f'name="w-{nr}"' in _li(t, nr), nr
    assert 'name="t-1"' in _li(t, 1) and 'name="t-4"' not in _li(t, 4)
    for knopf in (">Wünsche speichern</button>", ">Verbessern</button>", ">Ganz neu ab Gliederung</button>"):
        assert knopf in t, knopf
    assert 'name="w-neu"' in t and "Fertig, an Sales" not in t and "Abgeben" not in t
    assert not hasattr(werkbank_pruefen, "ZAHLEN")


def test_wuensche_speichern_ohne_schalter(c, a):
    """MARKETING_BESTELLEN ist nicht gesetzt (Fixture a): Wuensche speichern loest nichts aus und geht immer."""
    _vier(a)
    r = _post(c, WUENSCHE, {**_marken(a), "w-1": "ruhiger\r\n", "w-2": " ", "w-3": "heller", "w-4": "mit Quelle"})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=wuensche"
    assert a.von("werk_wunsch_entwurf") == [("alpha", AID, 1, "ruhiger"), ("alpha", AID, 2, ""),
                                            ("alpha", AID, 3, "heller"), ("alpha", AID, 4, "mit Quelle")]
    assert a.schreibend() == {"werk_wunsch_entwurf"}
    assert '<p class="erfolg">Wünsche gespeichert.</p>' in _get(c, r.headers["location"]).text
    assert "Wishes saved." in c.get(r.headers["location"], headers=EN).text
    a.aufrufe.clear()
    r = _post(c, WUENSCHE, _marken(a))                             # nichts geaendert: nichts gerufen
    assert r.status_code == 303 and not a.schreibend()


def test_wunsch_nach_dem_laden_bleibt_bei_leerem_feld(c, a):
    """Ein Entwurf, der nach dem Laden gespeichert wurde (anderer Tab), stand nicht auf der Seite: das leere Feld der
    alten Seite loescht ihn nicht. Ein geleertes Feld loescht nur den Entwurf, den die Seite zeigte."""
    _vier(a)
    alt = _marken(a)
    a.werk["szenen"][0]["wunsch_entwurf"] = "von nebenan"
    a.werk["szenen"][1]["wunsch_entwurf"] = "auch von nebenan"
    r = _post(c, WUENSCHE, alt)
    assert r.status_code == 303 and not a.schreibend()
    r = _post(c, WUENSCHE, {**alt, "w-2": ""})       # gezeigt war "kürzer", gespeichert ist inzwischen ein anderer
    assert r.status_code == 303 and not a.schreibend()
    a.werk["szenen"][1]["wunsch_entwurf"] = "kürzer"
    r = _post(c, WUENSCHE, {**alt, "w-2": ""})                     # Szene 2 zeigte "kürzer" und wurde geleert
    assert r.status_code == 303 and a.von("werk_wunsch_entwurf") == [("alpha", AID, 2, "")]


def test_wuensche_eigener_text_nicht_uebernommen(c, a):
    _vier(a)
    r = _post(c, WUENSCHE, {**_marken(a), "w-1": "ruhiger", "t-3": "Neu drei."})
    assert r.status_code == 409 and a.schreibend() == {"werk_wunsch_entwurf"}
    t = r.text
    assert "<h1>Hinweis zu deinen Eingaben</h1>" in t and '<p class="erfolg">Wünsche gespeichert.</p>' in t
    assert "<h2>Szene 3</h2>" in t and ">Neu drei.</textarea>" in t and "„Verbessern“" in t
    r = _post(c, WUENSCHE, {**_marken(a), "t-3": "Neu drei."})
    assert r.status_code == 409 and "Wünsche gespeichert." not in r.text


def test_verbessern_ohne_schalter_und_reihenfolge(c, a):
    """Erst die Entwuerfe, dann die eigenen Texte, dann Verbessern; die Zahl zaehlt beides."""
    _vier(a)
    a.verbessert = 2
    r = _post(c, VERBESSERN, {**_marken(a), "w-1": "ruhiger", "t-3": "Neu drei.\r\n", "w-4": "mit Quelle"})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=verbessern&n=3"
    assert [x[0] for x in a.aufrufe if x[0].startswith("werk_")] == [
        "werk_wunsch_entwurf", "werk_wunsch_entwurf", "werk_text_selbst", "werk_verbessern"]
    assert a.von("werk_wunsch_entwurf") == [("alpha", AID, 1, "ruhiger"), ("alpha", AID, 4, "mit Quelle")]
    assert a.von("werk_text_selbst") == [("alpha", AID, 3, "Neu drei.", 4)]
    assert a.von("werk_verbessern") == [("alpha", AID, {1: "ruhiger", 2: "kürzer", 3: "", 4: "mit Quelle"})]
    t = _get(c, r.headers["location"]).text
    assert '<p class="erfolg">3 Szenen werden neu gebaut.</p>' in t        # neutral: auch eigene Texte zaehlen
    assert "1 Szene wird neu gebaut." in _get(c, f"{werkbank.SEITE}/{AID}?m=verbessern&n=1").text
    assert "3 scenes will be rebuilt." in c.get(r.headers["location"], headers=EN).text
    assert "1 scene will be rebuilt." in c.get(f"{werkbank.SEITE}/{AID}?m=verbessern&n=1", headers=EN).text
    a.aufrufe.clear()
    a.verbessert = 0
    r = _post(c, VERBESSERN, _marken(a))
    assert r.status_code == 303 and r.headers["location"].endswith("?m=verbessern&n=0")
    assert a.schreibend() == {"werk_verbessern"}
    t = _get(c, r.headers["location"]).text
    assert "<p>Keine gespeicherten Wünsche – nichts zu verbessern.</p>" in t and 'class="erfolg"' not in t
    assert "No saved wishes – nothing to improve." in c.get(r.headers["location"], headers=EN).text


def test_verbessern_text_und_wunsch_gleiche_szene_abgelehnt(c, a):
    _vier(a)
    r = _post(c, VERBESSERN, {**_marken(a), "t-1": "Mein eins.", "w-1": "ruhiger", "w-3": "heller"})
    assert r.status_code == 422 and not a.schreibend()
    assert "Szene 1: entweder eigener Text oder Wunsch – bitte eins davon leeren." in r.text
    r = _post(c, VERBESSERN, {**_marken(a), "t-2": "Mein zwei."})   # der gespeicherte Entwurf steht noch im Feld
    assert r.status_code == 422 and "Szene 2: entweder eigener Text oder Wunsch" in r.text and not a.schreibend()
    r = c.post(VERBESSERN, headers={**H, **EN}, data={"csrf": huelle.csrf_marke(), **_marken(a), "t-2": "Mine."},
               follow_redirects=False)
    assert r.status_code == 422 and "Scene 2: either your own text or a wish – please clear one." in r.text
    r = _post(c, VERBESSERN, {**_marken(a), "t-2": "Mein zwei.", "w-2": ""})   # Entwurf geleert: geht
    assert r.status_code == 303
    assert [x[0] for x in a.aufrufe if x[0].startswith("werk_")] == [
        "werk_wunsch_entwurf", "werk_text_selbst", "werk_verbessern"]


def test_verbessern_teilfehler_zeigt_kopierfelder(c, a):
    _vier(a)
    a.verbessert = 1
    a.fehler["werk_text_selbst"] = daten.DatenFehler("abgelehnt", "Der Text kann gerade nicht geändert werden")
    werte = {**_marken(a), "w-1": "<b>ruhiger</b>", "t-3": "Mein <i>drei</i>."}
    r = _post(c, VERBESSERN, werte)
    assert r.status_code == 409
    assert a.von("werk_verbessern") == [("alpha", AID, {1: "<b>ruhiger</b>", 2: "kürzer", 3: "", 4: ""})]
    t = r.text
    assert "<h1>Nicht alles ist durchgegangen</h1>" in t and "<p>1 Szene wird neu gebaut.</p>" in t
    assert "<h2>Szene 3</h2>" in t and "<h2>Szene 1</h2>" not in t and "Inzwischen anders entschieden" in t
    assert ">Mein &lt;i&gt;drei&lt;/i&gt;.</textarea>" in t and "<i>drei" not in t and "<textarea readonly" in t
    assert f'href="/oberflaeche/werkbank/{AID}"' in t and 'class="erfolg"' not in t
    # Verbessern selbst abgelehnt (schon gesendet): der Satz der API steht da, keine Zahl
    a.aufrufe.clear()
    del a.fehler["werk_text_selbst"]
    a.fehler["werk_verbessern"] = daten.DatenFehler("abgelehnt", werkbank_api.GESENDET_SATZ)
    r = _post(c, VERBESSERN, {**_marken(a), "w-1": "ruhiger"})
    assert r.status_code == 409 and "<h2>Das ganze Video</h2>" in r.text and werkbank_api.GESENDET_SATZ in r.text
    assert "neu gebaut" not in r.text and "nichts zu verbessern" not in r.text
    # Verbindung weg beim Entwurf: nichts weiter geschickt, alles zum Kopieren
    a.aufrufe.clear()
    del a.fehler["werk_verbessern"]
    a.fehler["werk_wunsch_entwurf"] = daten.DatenFehler("nicht_erreichbar")
    r = _post(c, VERBESSERN, {**_marken(a), "w-1": "ruhiger", "w-3": "heller", "t-1": "Alt eins."})
    assert r.status_code == 503 and len(a.von("werk_wunsch_entwurf")) == 1
    assert not a.von("werk_verbessern") and not a.von("werk_text_selbst")
    assert ">ruhiger</textarea>" in r.text and ">heller</textarea>" in r.text and "Verbindung" in r.text


def test_verbessern_alte_fassung_oder_unbekannte_szene(c, a):
    _vier(a)
    marken = _marken(a)
    a.werk["szenen"][2]["fassung"] = 5                 # der eigene Text bezog sich auf die alte Fassung
    r = _post(c, VERBESSERN, {**marken, "t-3": "Neu drei.", "w-7": "neue Szene?", "f-7": "1"})
    assert r.status_code == 409 and a.schreibend() == {"werk_verbessern"}
    t = r.text
    assert "<h2>Szene 3</h2>" in t and "<h2>Szene 7</h2>" in t and t.count(GEAENDERT) == 2
    assert ">Neu drei.</textarea>" in t and ">neue Szene?</textarea>" in t


@pytest.mark.parametrize("falsch", [{"w-4": "x" * 2001}, {"t-3": "x" * 4001}, {"f-1": "x"}, {"f-4": "1" * 7}])
def test_verbessern_ungueltig_422_nichts_gerufen(c, a, falsch):
    _vier(a)
    r = _post(c, VERBESSERN, {**_marken(a), "w-1": "ruhiger", **falsch})
    assert r.status_code == 422 and not a.schreibend()


def test_wunsch_zeilenenden_zaehlen_wie_im_browser(c, a):
    _vier(a)
    wunsch = "x\r\n" * 1000                       # 3000 Zeichen roh, 1999 nach CRLF -> LF und Rand
    r = _post(c, WUENSCHE, {**_marken(a), "w-1": wunsch})
    assert r.status_code == 303 and a.von("werk_wunsch_entwurf") == [("alpha", AID, 1, ("x\n" * 1000).strip())]


def test_grosses_formular_15_szenen(c, a):
    a.werk.update({"gliederung_stand": "text_ok", "szenen": [
        {"nr": nr, "stand": "text_ok", "fassung": 1, "sprechtext": "Alt.", "text_selbst_fassung": None}
        for nr in range(1, 16)]})
    werte = _marken(a)
    for nr in range(1, 16):
        werte.update({f"w-{nr}": "w" * 2000} if nr % 2 else {f"t-{nr}": "ä" * 4000})
    a.verbessert = 8
    r = _post(c, VERBESSERN, werte)
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=verbessern&n=15"
    assert [x[2] for x in a.von("werk_text_selbst")] == list(range(2, 16, 2))
    assert [x[2] for x in a.von("werk_wunsch_entwurf")] == list(range(1, 16, 2))


def test_zu_gross_klare_ablehnung(c, a):
    from urllib.parse import urlencode
    _vier(a)
    for pfad in (WUENSCHE, VERBESSERN, GANZ_NEU):
        for csrf in (True, False):
            r = _post(c, pfad, {"w-1": "x" * werkbank_abgabe.FORM_GRENZE}, csrf=csrf)
            assert r.status_code == 422 and "Die Eingabe ist zu groß. Bitte kürzen." in r.text
    roh = urlencode({"csrf": huelle.csrf_marke(), "w-1": "x" * werkbank_abgabe.FORM_GRENZE}).encode()

    def stuecke():                                # gestueckelt gesendet, ohne content-length
        for i in range(0, len(roh), 4096):
            yield roh[i:i + 4096]
    r = c.post(VERBESSERN, headers={**H, **C, "content-type": "application/x-www-form-urlencoded"},
               content=stuecke(), follow_redirects=False)
    assert r.request.headers.get("content-length") is None and r.status_code == 422
    assert not a.schreibend() and "werk" not in {x[0] for x in a.aufrufe}


def test_ohne_csrf_403_ohne_schluessel_401(c, a):
    _vier(a)
    for pfad, werte in ((WUENSCHE, {"w-1": "x"}), (VERBESSERN, {}), (GANZ_NEU, {"w-neu": "x", "bestaetigt": "1"}),
                        (AN_SALES, {"fassung": "2"})):
        assert _post(c, pfad, werte, csrf=False).status_code == 403, pfad
        assert c.post(pfad, headers=C, data={"csrf": huelle.csrf_marke(), **werte},
                      follow_redirects=False).status_code == 401, pfad
        assert _post(c, pfad.replace(AID, "kein-auftrag"), werte).status_code == 422, pfad
    assert not a.schreibend()


def test_ganz_neu_fragt_erst_nach(c, a):
    r = _post(c, GANZ_NEU, {"w-neu": '<b>Kürzer</b>, "drei" Stufen\r\n'})
    assert r.status_code == 200 and not a.schreibend()
    t = r.text
    assert "Alle Szenen werden neu geschrieben und gerendert." in t and "<b>Kürzer" not in t
    assert f'<form method="post" action="/oberflaeche/werkbank/{AID}/ganz-neu">' in t
    assert '<input type="hidden" name="w-neu" value="&lt;b&gt;Kürzer&lt;/b&gt;, &quot;drei&quot; Stufen">' in t
    assert '<input type="hidden" name="bestaetigt" value="1">' in t and 'name="csrf"' in t
    assert f'href="/oberflaeche/werkbank/{AID}"' in t
    en = c.post(GANZ_NEU, headers={**H, **EN}, data={"csrf": huelle.csrf_marke(), "w-neu": "Shorter"},
                follow_redirects=False).text
    assert "All scenes will be rewritten and rendered." in en
    for unsinn in ("0", "ja", ""):
        assert _post(c, GANZ_NEU, {"w-neu": "Kürzer", "bestaetigt": unsinn}).status_code == 200
    assert not a.schreibend()


def test_ganz_neu_ohne_wunsch_abgelehnt(c, a):
    for werte in ({}, {"w-neu": " \r\n"}, {"w-neu": "", "bestaetigt": "1"}, {"w-neu": "x" * 2001, "bestaetigt": "1"}):
        r = _post(c, GANZ_NEU, werte)
        assert r.status_code == 422, werte
    assert "Schreib bitte auf, was anders werden soll." in _post(c, GANZ_NEU, {"w-neu": ""}).text
    assert not a.schreibend()


def test_ganz_neu_bestaetigt_ruft_daten(c, a):
    r = _post(c, GANZ_NEU, {"w-neu": "Kürzer\r\nbitte ", "bestaetigt": "1"})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=ganz_neu"
    assert a.von("werk_ganz_neu") == [("alpha", AID, "Kürzer\nbitte")] and a.schreibend() == {"werk_ganz_neu"}
    t = _get(c, r.headers["location"]).text
    assert '<p class="erfolg">Das Video wird ab der Gliederung neu gemacht.</p>' in t
    a.fehler["werk_ganz_neu"] = daten.DatenFehler("abgelehnt", werkbank_api.GESENDET_SATZ)
    r = _post(c, GANZ_NEU, {"w-neu": "<i>Kürzer</i>", "bestaetigt": "1"})
    assert r.status_code == 409 and werkbank_api.GESENDET_SATZ in r.text
    assert ">&lt;i&gt;Kürzer&lt;/i&gt;</textarea>" in r.text and "<h2>Das ganze Video</h2>" in r.text
    a.fehler["werk_ganz_neu"] = daten.DatenFehler("nicht_erreichbar")
    r = _post(c, GANZ_NEU, {"w-neu": "Kürzer", "bestaetigt": "1"})
    assert r.status_code == 503 and ">Kürzer</textarea>" in r.text


def test_ganz_neu_nach_aufgegebener_gliederung(c, a):
    """Die Gliederung kam nicht durch (geplant + aufgegeben): "Nochmal schreiben" gibt es nicht mehr, weiter geht es
    mit Ganz neu ab Gliederung. video_ganz_neu prueft den Gliederungsstand nicht (test_migration_112)."""
    a.werk.update({"gliederung_stand": "geplant", "gliederung_aufgegeben": "Zu wenig Quellen.", "szenen": []})
    t = _seite(c)
    assert "Zu wenig Quellen." in t and "Nochmal schreiben" not in t
    assert f'<form id="wb-ganz-neu" method="post" action="/oberflaeche/werkbank/{AID}/ganz-neu"' in t
    assert _post(c, GANZ_NEU, {"w-neu": "Mit zwei Quellen"}).status_code == 200 and not a.schreibend()
    r = _post(c, GANZ_NEU, {"w-neu": "Mit zwei Quellen", "bestaetigt": "1"})
    assert r.status_code == 303 and r.headers["location"].endswith("?m=ganz_neu")
    assert a.von("werk_ganz_neu") == [("alpha", AID, "Mit zwei Quellen")] and a.schreibend() == {"werk_ganz_neu"}


@pytest.mark.parametrize("anders", [{"video_veraltet": True}, {"video_fassung": 0}, {"alle_fertig": False},
                                    {"stand": "erzeugt"}, {"stand": "wartet_freigabe"}, {"gesendet": True}])
def test_fertig_knopf_nur_mit_aktuellem_rohvideo(c, a, anders):
    _rohvideo(a)
    t = _seite(c)
    assert '<button type="submit" form="wb-an-sales">Fertig, an Sales</button>' in t
    assert (f'<form id="wb-an-sales" method="post" action="/oberflaeche/werkbank/{AID}/an-sales">' in t
            and '<input type="hidden" name="fassung" value="2"></form>' in t)
    assert t.index('id="wb-an-sales"') > t.index("</form>")          # eigenes Formular nach dem grossen
    for name, wert in anders.items():
        if name in ("stand", "gesendet"):
            setattr(a, name, wert)
        else:
            a.werk[name] = wert
    t = _seite(c)
    assert "Fertig, an Sales" not in t and 'id="wb-an-sales"' not in t


def test_an_sales_zeigt_satz(c, a):
    _rohvideo(a)
    r = _post(c, AN_SALES, {"fassung": "2"})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=an_sales"
    assert a.von("werk_an_sales") == [("alpha", AID, 2)] and a.schreibend() == {"werk_an_sales"}
    assert '<p class="erfolg">An Sales übergeben – wartet dort auf Senden.</p>' in _get(c, r.headers["location"]).text
    for stand in ("erzeugt", "wartet_freigabe"):
        a.stand = stand
        t = _seite(c)
        assert t.count("An Sales übergeben – wartet dort auf Senden.") == 1 and "Fertig, an Sales" not in t
        assert ">Verbessern</button>" in t                          # bis zum Senden geht Verbessern weiter
        en = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
        assert "Handed over to Sales – waiting there to be sent." in en
    assert _get(c, f"/oberflaeche/werkbank/{AID}?m=an_sales").text.count("An Sales übergeben") == 1
    a.aufrufe.clear()
    for falsch in ({}, {"fassung": "0"}, {"fassung": "x"}, {"fassung": "1" * 7}, {"fassung": "-1"}):
        assert _post(c, AN_SALES, falsch).status_code == 422, falsch
    assert not a.schreibend()
    a.fehler["werk_an_sales"] = daten.DatenFehler("abgelehnt", "Das Rohvideo ist nicht mehr aktuell.")
    r = _post(c, AN_SALES, {"fassung": "2"})
    assert r.status_code == 422 and "Das Rohvideo ist nicht mehr aktuell." in r.text
    a.fehler["werk_an_sales"] = daten.DatenFehler("abgelehnt")        # ohne Grund: der allgemeine Satz, nie leer
    r = _post(c, AN_SALES, {"fassung": "2"})
    assert r.status_code == 422 and "Inzwischen anders entschieden oder gerade nicht möglich." in r.text


def test_seite_gesendet_ohne_knoepfe(c, a):
    _rohvideo(a)
    a.werk.update({"video_fehler": "Ton fehlt"})
    a.werk["szenen"].append({"nr": 2, "stand": "fertig", "fassung": 1, "sprechtext": "Zwei.", "fehler": "kurz",
                             "text_selbst_fassung": None})
    a.gesendet, a.stand = True, "wartet_freigabe"
    t = _seite(c)
    assert werkbank_pruefen.TEXTE["de"]["gesendet"] == werkbank_api.GESENDET_SATZ
    assert werkbank_api.GESENDET_SATZ in t and "An Sales übergeben" not in t
    t = t[t.index('<div class="werkbank pruefen"'):]               # ohne Seitenleiste (Sprachwahl hat Knoepfe)
    for weg in ("Wünsche speichern", "Verbessern", "Ganz neu ab Gliederung", "Fertig, an Sales", "Nochmal versuchen",
                "Video neu zusammenfügen", 'name="w-', 'name="t-', 'id="wb-abgabe"', 'id="wb-ganz-neu"',
                'id="wb-nochmal-', 'id="wb-neu-bauen"', "<button type=\"submit\""):
        assert weg not in t, weg
    assert 'id="szene-2"' in t and "Zwei." in t and 'id="wb-player"' in t
    en = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert ("Already sent. This video can no longer be changed; a new version would be a new order." in en)


@pytest.mark.parametrize("stand", ["abgebrochen", "fehler", "abgelaufen", "fertig"])
def test_seite_beendeter_auftrag_ohne_knoepfe(c, a, stand):
    """F6: ein beendeter Auftrag ist nur noch zum Lesen da, auch ungesendet (Marketing lehnt jede Aenderung ab)."""
    _rohvideo(a)
    a.gesendet, a.stand = False, stand
    t = _seite(c)
    t = t[t.index('<div class="werkbank pruefen"'):]
    for weg in ("Wünsche speichern", "Verbessern", "Ganz neu ab Gliederung", "Fertig, an Sales",
                'name="w-', 'id="wb-abgabe"', 'id="wb-ganz-neu"', 'id="wb-neu-bauen"', "<button type=\"submit\""):
        assert weg not in t, (stand, weg)
    assert '<div class="nur-lesen">' in t and 'id="wb-player"' in t
    a.stand = "werkbank"
    assert 'id="wb-abgabe"' in _seite(c)


def test_kein_kanal_hinweis(c, a):
    _rohvideo(a)
    assert "Kein Kanal" not in _seite(c)
    a.kein_kanal = "Kein Kanal nimmt dieses Video: <b>Kanal A</b> zu lang"
    t = _seite(c)
    assert '<p class="hinweis">Kein Kanal nimmt dieses Video: &lt;b&gt;Kanal A&lt;/b&gt; zu lang</p>' in t
    assert "<b>Kanal A" not in t
    a.kein_kanal = "   "
    assert "Kein Kanal" not in _seite(c) and '<p class="hinweis">   </p>' not in _seite(c)


def test_deckel_hinweis_nur_fuer_die_laufende_fassung(c, a):
    satz = "Für diese Fassung sind alle Modell-Aufrufe verbraucht."
    a.werk.update({"gliederung_fassung": 2, "aufrufe_basis": 7})
    a.zaehler = {"hinweise": [{"key": "deckel_f2_b7", "satz": "egal"}, {"key": "budget_2026_12_10", "satz": "x"}]}
    t = _seite(c)
    assert satz in t and "„Verbessern“ oder „Ganz neu ab Gliederung“" in t and "egal" not in t
    assert "All model calls for this version are used up." in c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    for zaehler in ({"hinweise": [{"key": "deckel_f2_b3", "satz": "alt"}]}, {"hinweise": [{"key": "deckel_f1_b7"}]},
                    {"hinweise": "kaputt"}, {"hinweise": [None, "x"]}, {}):
        a.zaehler = zaehler
        assert satz not in _seite(c), zaehler


def test_tagesgrenze_hinweis_nur_fuer_heute(c, a, monkeypatch):
    """Brief 5: der Arbeiter meldet die Tagesgrenze fuer das Sprechen als Hinweis elevenlabs_tag_<JJJJ_MM_TT>_g<n>;
    die Seite zeigt den Satz nur am selben Tag, mit der Grenze aus dem Schluessel (nie den gespeicherten Satz)."""
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    satz = "Tagesgrenze für ElevenLabs erreicht (40 Szenen heute). Die Szene wartet bis morgen."
    a.zaehler = {"hinweise": [{"key": "elevenlabs_tag_2026_12_15_g40", "satz": "<b>egal</b>"}]}
    t = _seite(c)
    assert satz in t and "egal" not in t
    en = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert "Daily limit for ElevenLabs reached (40 scenes today). The scene waits until tomorrow." in en
    a.zaehler = {"hinweise": [{"key": "elevenlabs_tag_2026_12_15_g7"}]}
    assert "(7 Szenen heute)" in _seite(c)
    for zaehler in ({"hinweise": [{"key": "elevenlabs_tag_2026_12_14_g40"}]},
                    {"hinweise": [{"key": "elevenlabs_tag_2026_12_15"}]},
                    {"hinweise": [{"key": "elevenlabs_tag_2026_12_15_g40x"}]},
                    {"hinweise": [{"key": "budget_2026_12_15"}]}, {"hinweise": "kaputt"}, {}):
        a.zaehler = zaehler
        assert "Tagesgrenze für ElevenLabs" not in _seite(c), zaehler


def test_zaehler_hinweis_nur_fuer_heute(c, a, monkeypatch):
    """Brief 5b: der Arbeiter meldet einen kaputten Zaehler fuers Sprechen als Hinweis elevenlabs_zaehler_<JJJJ_MM_TT>;
    die Seite zeigt ihren eigenen Satz nur am selben Tag (nie den gespeicherten)."""
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    satz = "Der Zähler für ElevenLabs ist gerade nicht nutzbar. Die Szene wartet."
    a.zaehler = {"hinweise": [{"key": "elevenlabs_zaehler_2026_12_15", "satz": "<b>egal</b>"}]}
    t = _seite(c)
    assert satz in t and "egal" not in t and "Tagesgrenze für ElevenLabs" not in t
    en = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert "The counter for ElevenLabs is not usable right now. The scene waits." in en
    a.zaehler = {"hinweise": [{"key": "elevenlabs_zaehler_2026_12_15"}, {"key": "elevenlabs_tag_2026_12_15_g40"}]}
    t = _seite(c)
    assert satz in t and "Tagesgrenze für ElevenLabs erreicht (40 Szenen heute)" in t
    for zaehler in ({"hinweise": [{"key": "elevenlabs_zaehler_2026_12_14"}]},
                    {"hinweise": [{"key": "elevenlabs_zaehler_2026_12_15x"}]},
                    {"hinweise": [{"key": "elevenlabs_zaehler"}]},
                    {"hinweise": [{"key": "elevenlabs_tag_2026_12_15_g40"}]}, {"hinweise": "kaputt"}, {}):
        a.zaehler = zaehler
        assert "Der Zähler für ElevenLabs" not in _seite(c), zaehler


def test_skript_ohne_radio_zaehlung():
    skript = werkbank_pruefen.SKRIPT_DATEI.read_text(encoding="utf-8")
    assert "input[type=radio]" not in skript and "fetch" not in skript
    assert "data-zahl" not in skript and "zaehlen" not in skript and "/^([wt])-" in skript
    assert "form#wb-ganz-neu" in skript and "form#wb-an-sales" in skript


def test_texte_de_en_gleiche_schluessel():
    for modul in (werkbank_pruefen, werkbank, huelle):
        assert set(modul.TEXTE["de"]) == set(modul.TEXTE["en"]), modul.__name__
    de = werkbank_pruefen.TEXTE["de"]
    assert de["m_wuensche"] == "Wünsche gespeichert."
    assert de["m_verbessern"] == "{n} Szenen werden neu gebaut."
    assert de["m_verbessern_eins"] == "1 Szene wird neu gebaut."
    en = werkbank_pruefen.TEXTE["en"]
    assert en["m_verbessern"] == "{n} scenes will be rebuilt." and en["m_verbessern_eins"] == "1 scene will be rebuilt."
    assert de["m_verbessern_keine"] == "Keine gespeicherten Wünsche – nichts zu verbessern."
    assert de["ganz_neu_satz"] == "Alle Szenen werden neu geschrieben und gerendert."
    assert de["an_sales"] == "An Sales übergeben – wartet dort auf Senden."
    assert de["gesendet"] == werkbank_api.GESENDET_SATZ
    assert de["f_text_und_wunsch"] == "Szene {nr}: entweder eigener Text oder Wunsch – bitte eins davon leeren."
    for weg in ("zaehlung", "n_passt", "abgeben", "m_abgabe", "frage_oeffnen", "e_wahl"):
        assert weg not in de, weg


# --- Rest der Seite und der Wege -------------------------------------------------------------------------------

def test_gleich_ignoriert_zeilenenden_und_rand():
    g = werkbank_abgabe.gleich
    assert g("Eins.\r\nZwei.  \r\n", "Eins.\nZwei.") and g("  Text ", "Text") and g("a \nb", "a\nb")
    assert g("", "  \r\n") and g("Eins.\rZwei.", "Eins.\nZwei.")
    assert not g("Eins. Zwei.", "Eins.\nZwei.") and not g("Text", "Text!") and not g("a\n\nb", "a\nb")
    assert g(" a", "a ")


def test_planen_rein_ohne_http():
    d = {"werk": {"gliederung_stand": "text_ok", "szenen": [
        {"nr": 1, "stand": "text_ok", "fassung": 1, "sprechtext": "Alt.", "text_selbst_fassung": None},
        {"nr": 2, "stand": "fertig", "fassung": 3, "sprechtext": "Zwei.", "wunsch_entwurf": "heller"}]}}
    leer, heller = werkbank_pruefen.text_marke(""), werkbank_pruefen.text_marke("heller")
    form = {"csrf": "x", "weg": "verbessern", "w-1": "kürzer\r\n", "f-1": "1", "ws-1": leer, "h-1":
            werkbank_pruefen.text_marke("Alt."), "t-1": "Alt.", "w-2": "heller", "ws-2": heller, "f-2": "3",
            "u-1": "passt", "w-01": "x", "w-g": "egal"}
    plan = werkbank_abgabe.planen(form, d, AID, True, "de")
    assert [(h.weg, h.werte) for h in plan.handlungen] == [("werk_wunsch_entwurf", (AID, 1, "kürzer"))]
    assert plan.posten == []
    plan = werkbank_abgabe.planen({**form, "w-1": "", "t-1": "Neu."}, d, AID, True, "de")
    assert [(h.weg, h.werte) for h in plan.handlungen] == [("werk_text_selbst", (AID, 1, "Neu.", 1))]
    plan = werkbank_abgabe.planen({**form, "w-1": "", "t-1": "Neu."}, d, AID, False, "de")
    assert plan.handlungen == [] and [(p.wo, p.grund) for p in plan.posten] == [(1, "nicht_uebernommen")]
    with pytest.raises(werkbank_abgabe.Ungueltig):
        werkbank_abgabe.planen({**form, "t-1": "Neu."}, d, AID, True, "de")
    assert not hasattr(werkbank_pruefen, "werkbank_abgabe") and not hasattr(werkbank_pruefen, "abgabe")  # ohne Ring


def test_langer_agententext_unveraendert_kein_422(c, a):
    _vier(a)
    lang = "Satz. " * 800                                    # 4800 Zeichen, vom Agenten
    a.werk["szenen"][0]["sprechtext"] = lang
    marken = _marken(a)
    r = _post(c, VERBESSERN, {**marken, "w-1": "ruhiger"})
    assert r.status_code == 303 and not a.von("werk_text_selbst")
    a.aufrufe.clear()
    r = _post(c, VERBESSERN, {**marken, "t-1": lang + "Neu."})
    assert r.status_code == 422 and not a.schreibend()     # eigener Text: die Grenze gilt


def test_daten_werk_text_selbst_ruft_die_pult_route(monkeypatch):
    gesehen = []
    monkeypatch.setattr(werkbank_api, "pult_text_selbst", lambda **w: gesehen.append(w) or {"ok": True})
    assert daten.werk_text_selbst("alpha", AID, 3, "Neu drei.", 4) is True
    assert gesehen[0]["aid"] == AID and gesehen[0]["nr"] == 3
    assert gesehen[0]["payload"] == {"mandant": "alpha", "von": daten.VON, "text": "Neu drei.", "fassung": 4}

    def besetzt(**w):
        raise HTTPException(409, "Der Text kann gerade nicht geändert werden")
    monkeypatch.setattr(werkbank_api, "pult_text_selbst", besetzt)
    with pytest.raises(daten.DatenFehler) as f:
        daten.werk_text_selbst("alpha", AID, 3, "Neu drei.", 4)
    assert f.value.art == "abgelehnt"


def test_skript_wird_ausgeliefert_und_ruft_nichts_ab(c, a):
    r = c.get("/oberflaeche/werkbank/pruefen.js", headers=H)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    for verboten in ("fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "EventSource", "import(", "eval(",
                     "console."):
        assert verboten not in r.text
    assert c.get("/oberflaeche/werkbank/pruefen.js").status_code == 401


def test_skript_kopf_und_ohne_daten(c, a):
    r = c.get("/oberflaeche/werkbank/pruefen.js", headers=H)
    assert r.headers["cache-control"] == "no-cache" and r.headers["x-content-type-options"] == "nosniff"
    assert "innerHTML" not in r.text and "style=" not in r.text and '"use strict"' in r.text
    assert not a.aufrufe                                         # das Skript liest keine Daten
    # Adresse nur ersetzen (kein neuer Verlaufseintrag, kein Laden), nach dem gelungenen Verbessern
    assert "history.replaceState(" in r.text
    assert not [w for w in ("pushState", "location.assign", "location.replace", "location.reload", "location.href =")
                if w in r.text]


def _ohne_signatur(monkeypatch):
    """Signieren geht nicht (kein Schluessel fuer die Medien, ungueltige Firma): medien.adresse gibt None."""
    monkeypatch.setattr(werkbank_pruefen.medien, "adresse", lambda *w, **k: None)


def test_ohne_signatur_clips_wie_leer(c, a, monkeypatch):
    _ohne_signatur(monkeypatch)
    t = _seite(c)
    assert 'data-modus="leer"' in t and 'id="wb-player"' not in t and "<video" not in t
    assert 'class="platzhalter"' in t and "Das Video kann gerade nicht gezeigt werden." in t
    assert '<span class="ohne" data-nr="1"' in t and '<span data-nr=' not in t
    assert 'data-src=""' in t and 'data-src="/' not in t and "clip-verweis" not in t and "noch kein Clip" not in t
    assert "The video can&#x27;t be shown right now." in c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text


def test_ohne_signatur_fertiges_video_wie_leer(c, a, monkeypatch):
    a.werk.update({"alle_fertig": True, "gliederung_stand": "text_ok",
                   "szenen": [{"nr": 1, "stand": "fertig", "clip_datei": CLIP, "dauer_s": 30}]})
    a.liste[0].update({"datei": VIDEO, "dauer_s": 30})
    _ohne_signatur(monkeypatch)
    t = _seite(c)
    assert 'data-modus="leer"' in t and 'id="wb-player"' not in t and "Das Video kann gerade nicht gezeigt" in t
    assert '<span class="ohne" data-nr="1"' in t and 'data-start=""' in t


def test_video_ohne_signatur_aber_mit_clips_spielt_clips(c, a, monkeypatch):
    """Nur das zusammengefuegte Video laesst sich nicht signieren: dann die Clips, ohne Startzeiten im Video."""
    a.werk.update({"alle_fertig": True, "gliederung_stand": "text_ok",
                   "szenen": [{"nr": 1, "stand": "fertig", "clip_datei": CLIP, "dauer_s": 30}]})
    a.liste[0].update({"datei": VIDEO, "dauer_s": 30})
    echt = werkbank_pruefen.medien.adresse
    monkeypatch.setattr(werkbank_pruefen.medien, "adresse", lambda f, n, *w: None if n == VIDEO else echt(f, n, *w))
    t = _seite(c)
    assert 'data-modus="clips"' in t and 'id="wb-player"' in t and f"{CLIP}?" in t and VIDEO not in t
    assert '<span data-nr="1"' in t and 'data-start=""' in t


def test_meldungen_nach_den_wegen(c, a):
    for m, satz in (("wuensche", "Wünsche gespeichert."), ("ganz_neu", "Das Video wird ab der Gliederung neu gemacht."),
                    ("an_sales", "An Sales übergeben – wartet dort auf Senden.")):
        assert f'<p class="erfolg">{satz}</p>' in _get(c, f"/oberflaeche/werkbank/{AID}?m={m}").text, m
    for n in ("abc", "", "1234", "-1"):
        t = _get(c, f"/oberflaeche/werkbank/{AID}?m=verbessern&n={n}").text
        assert "neu gebaut" not in t and "nichts zu verbessern" not in t and 'class="erfolg"' not in t, n
    t = _get(c, f"/oberflaeche/werkbank/{AID}?m=abgabe&n=4").text
    assert "abgegeben" not in t and 'class="erfolg"' not in t


def test_kleine_formulare_tragen_und_pruefen_die_marke(c, a):
    a.werk.update({"alle_fertig": True, "video_fehler": "Ton fehlt"})
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    vv = werkbank_pruefen.video_marke(a.werk)
    t = _seite(c)
    assert (f'action="/oberflaeche/werkbank/{AID}/szene/3/nochmal">' in t
            and f'<input type="hidden" name="v" value="{v3}"></form>' in t)
    assert f'<input type="hidden" name="v" value="{vv}"></form>' in t
    for pfad, falsch in (("szene/3/nochmal", "0" * 16), ("szene/3/nochmal", None), ("neu-bauen", v3)):
        r = _post(c, f"/oberflaeche/werkbank/{AID}/{pfad}", {} if falsch is None else {"v": falsch})
        assert r.status_code == 303 and "m=entschieden" in r.headers["location"], pfad
    assert not a.schreibend()
    assert _post(c, f"/oberflaeche/werkbank/{AID}/szene/3/nochmal", {"v": v3}).status_code == 303
    assert _post(c, f"/oberflaeche/werkbank/{AID}/neu-bauen", {"v": vv}).status_code == 303
    assert a.von("werk_szene_nochmal") == [("alpha", AID, 3)] and a.von("werk_neu_bauen") == [("alpha", AID)]


def test_alte_einzelwege_sind_weg(c, a):
    for pfad in ("urteil", "wunsch", "szene/3/oeffnen", "neu-schreiben", "abgabe"):
        r = _post(c, f"/oberflaeche/werkbank/{AID}/{pfad}", {"kennung": KENNUNG, "urteil": "passt", "wunsch": "x",
                                                             "u-1": "passt"})
        assert r.status_code in (404, 405), pfad
    assert not a.schreibend()
    for name in ("urteil", "wunsch_speichern", "szene_oeffnen", "neu_schreiben", "_kennung_weg", "_wunsch",
                 "_meldung"):
        assert not hasattr(werkbank, name), name
    assert not hasattr(werkbank_abgabe, "abgabe") and not hasattr(daten, "werk_szene")
    weg = {"zaehlung", "alle_szenen", "szenen", "speichern", "gliederung_frage", "text_frage", "clip_frage", "wunsch",
           "anders", "passt", "nochmal", "oeffnen", "neu_schreiben", "m_gespeichert", "m_passt", "m_nochmal",
           "m_geoeffnet", "m_neu", "f_wunsch_lang", "f_wunsch_leer"}
    for s in ("de", "en"):
        assert not weg & set(werkbank.TEXTE[s]), weg & set(werkbank.TEXTE[s])
    assert set(werkbank.MELDUNGEN) == {"versucht", "neu_bauen", "entschieden"}
    assert not hasattr(werkbank_pruefen, "gliederung_marke")
    stil = huelle.STIL
    for alt in (".zaehlung", ".wahl", "fieldset.urteil", ".abgabe-fuss .gesperrt", ".menue a .zahl"):
        assert alt not in stil, alt


def test_daten_werk_wunsch_leer_geht_bis_zur_funktion(monkeypatch):
    monkeypatch.setenv(daten.PULT_ENV, "pult")
    sql = []
    monkeypatch.setattr(werkbank_api, "_vorschlag", lambda k, m: {"mandant": m})
    monkeypatch.setattr(werkbank_api, "_schreiben", lambda f: sql.append(f()) or {"ok": True})
    assert daten.werk_wunsch("alpha", KENNUNG, "") is True
    assert sql == [f"SELECT marketing.video_wunsch_setzen('{KENNUNG}', '') AS ok"]


# --- Bezug fuer die Chat-Leiste (anderer Zweig; hier noch ohne Wirkung) ------------------------------------------

def _chat_bezug(c, gesehen: list) -> dict:
    assert _get(c, f"/oberflaeche/werkbank/{AID}").status_code == 200
    return gesehen[-1].chat


def test_chat_bezug_bereich_video_und_titel(c, a, monkeypatch):
    gesehen = _kontexte(monkeypatch)
    assert _chat_bezug(c, gesehen) == {"bereich": "werkbank", "werk": AID, "titel": "Sauerteig erklärt"}
    a.liste[0].update({"thema": "", "titel": "Brot am Morgen"})
    assert _chat_bezug(c, gesehen) == {"bereich": "werkbank", "werk": AID, "titel": "Brot am Morgen"}


def test_chat_titel_bereinigt_und_gekuerzt(c, a, monkeypatch):
    gesehen = _kontexte(monkeypatch)
    a.liste[0]["thema"] = "Sauer\x07teig\tganz\n\n  in Ruhe " + "x" * 100
    titel = _chat_bezug(c, gesehen)["titel"]
    assert titel == ("Sauerteig ganz in Ruhe " + "x" * 100)[:80] and len(titel) == 80
    a.liste[0]["thema"] = "\x00\x01​"                 # nach dem Bereinigen leer: kein Titel
    assert _chat_bezug(c, gesehen) == {"bereich": "werkbank", "werk": AID}
    t = werkbank_pruefen._chat_titel
    assert t(None) == "" and t("  ") == "" and t("a" * 79 + " b") == "a" * 79 and t("Brot\r\nam\x7fMorgen") == (
        "Brot amMorgen")


def test_chat_bezug_unbekanntes_video_nur_bereich(c, a, monkeypatch):
    gesehen = _kontexte(monkeypatch)
    a.liste = []                                   # nicht in der Liste der Firma: kein Titel
    assert _chat_bezug(c, gesehen) == {"bereich": "werkbank", "werk": AID}
    a.werk = {}                                    # und kein Werk: unbekannt, nur der Bereich
    assert _chat_bezug(c, gesehen) == {"bereich": "werkbank"}


def test_formular_ohne_autovervollstaendigen(c, a):
    t = _seite(c)
    for form, weg in (("wb-abgabe", "verbessern"), ("wb-ganz-neu", "ganz-neu")):
        assert f'<form id="{form}" method="post" action="/oberflaeche/werkbank/{AID}/{weg}" autocomplete="off">' in t


def test_szenen_marke_deckt_aufgegeben_und_fehler(c, a):
    p = werkbank_pruefen
    s = {"nr": 2, "stand": "geplant", "fassung": 1, "aufgegeben": "Zahl ohne Quelle"}
    assert p.szene_marke(s, None) != p.szene_marke({**s, "aufgegeben": "Zu lang"}, None)
    assert p.szene_marke(s, None) != p.szene_marke({**s, "fehler": "Clip zu kurz"}, None)
    v3 = p.szene_marke(a.werk["szenen"][2], None)
    a.werk["szenen"][2]["fehler"] = "Ton fehlt"            # derselbe Schritt ist inzwischen anders gescheitert
    r = _post(c, f"/oberflaeche/werkbank/{AID}/szene/3/nochmal", {"v": v3})
    assert r.status_code == 303 and "m=entschieden" in r.headers["location"] and not a.schreibend()


def test_kleine_formulare_datenfehler(c, a):
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    a.fehler["werk_szene_nochmal"] = daten.DatenFehler("abgelehnt")
    r = _post(c, f"/oberflaeche/werkbank/{AID}/szene/3/nochmal", {"v": v3})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=entschieden&s=3#szene-3"
    del a.fehler["werk_szene_nochmal"]
    a.aufrufe.clear()
    a.fehler["werk"] = daten.DatenFehler("abgelehnt")         # Lesen fuer die Marke abgelehnt: zurueck
    r = _post(c, f"/oberflaeche/werkbank/{AID}/szene/3/nochmal", {"v": v3})
    assert r.status_code == 303 and "m=entschieden" in r.headers["location"] and not a.schreibend()
    a.fehler["werk"] = daten.DatenFehler("nicht_erreichbar")  # Lesen nicht moeglich: Fehlerseite, nichts geschickt
    r = _post(c, f"/oberflaeche/werkbank/{AID}/neu-bauen", {"v": werkbank_pruefen.video_marke(a.werk)})
    assert r.status_code == 503 and not a.schreibend()


def test_schon_ohne_wunschzweig():
    import inspect
    assert list(inspect.signature(werkbank._schon).parameters) == ["s", "ziel"]
    assert "wunsch" not in inspect.signature(werkbank._senden).parameters


# --- Nur Ton neu je Szene (15.12.): der Text bleibt, nur die Stimme wird neu gesprochen -----------------------------

TON_NEU = f"/oberflaeche/werkbank/{AID}/szene/3/ton-neu"
TON_SATZ = "Spricht den Text dieser Szene neu, ohne ihn zu ändern. Das ist ein bezahlter ElevenLabs-Aufruf."
TON_KNOPF = '<button type="submit" form="wb-ton-3" class="leise">Nur Ton neu</button>'


def _ton_seite(a, stand: str = "werkbank", gesendet: bool = False):
    """Vier Szenen (Szene 3 fertig), Auftrag im gegebenen Stand."""
    _vier(a)
    a.stand, a.gesendet = stand, gesendet


def _neu_gesprochen(a, nr: int = 3) -> None:
    """Was video_szene_ton_neu (115) aus der Szene macht: text_ok, neue Variante, Layout-Versatz - 1, Clip leer."""
    s = next(s for s in a.werk["szenen"] if s["nr"] == nr)
    s.update({"stand": "text_ok", "variante": (s.get("variante") or 1) + 1,
              "layout_versatz": (s.get("layout_versatz") or 0) - 1, "clip_datei": None, "dauer_s": None})


@pytest.mark.parametrize("stand", ["werkbank", "erzeugt", "wartet_freigabe"])
def test_ton_neu_knopf_bei_fertig_und_erlaubtem_auftrag(c, a, stand):
    _ton_seite(a, stand)
    t = _seite(c)
    drei = _li(t, 3)
    assert TON_KNOPF in drei and TON_SATZ in drei
    for nr in (1, 2, 4):
        assert "wb-ton-" not in _li(t, nr) and "Nur Ton neu" not in _li(t, nr), nr
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    form = (f'<form id="wb-ton-3" method="post" action="/oberflaeche/werkbank/{AID}/szene/3/ton-neu">'
            f'<input type="hidden" name="csrf" value="{huelle.csrf_marke()}">'
            f'<input type="hidden" name="v" value="{v3}"></form>')
    assert form in t
    abgabe = t[t.index('<form id="wb-abgabe"'):]
    abgabe = abgabe[:abgabe.index("</form>")]
    assert "<form" not in abgabe[1:] and t.index('id="wb-ton-3"') > t.index('id="wb-abgabe"') + len(abgabe)
    assert t.count('id="wb-ton-') == 1


@pytest.mark.parametrize("stand", ["offen", "in_arbeit", "fertig", "abgebrochen", "fehler", "abgelaufen"])
def test_ton_neu_fehlt_bei_anderem_auftragsstand(c, a, stand):
    _ton_seite(a, stand)
    t = _seite(c)
    assert "wb-ton-" not in t and "Nur Ton neu" not in t and TON_SATZ not in t


def test_ton_neu_fehlt_nach_dem_senden_und_waehrend_es_laeuft(c, a):
    _ton_seite(a, "wartet_freigabe", gesendet=True)
    t = _seite(c)
    assert "wb-ton-" not in t and "Nur Ton neu" not in t and TON_SATZ not in t
    for stand in ("text_ok", "wird_erzeugt", "clip_wartet", "text_wartet", "geplant"):
        _ton_seite(a)
        a.werk["szenen"][2]["stand"] = stand                 # wird gerade neu gesprochen oder noch nicht fertig
        t = _seite(c)
        assert "wb-ton-" not in t and "Nur Ton neu" not in t, stand
    _ton_seite(a)
    a.werk["szenen"][2]["fehler"] = "Ton fehlt"              # mit Fehler gilt "Nochmal versuchen"
    t = _seite(c)
    assert "wb-ton-" not in t and 'form="wb-nochmal-3"' in _li(t, 3)


def test_ton_neu_kostensatz_wortlaut_am_knopf(c, a):
    assert werkbank_pruefen.TEXTE["de"]["ton_neu_satz"] == TON_SATZ
    _ton_seite(a)
    drei = _li(_seite(c), 3)
    assert f'<div class="ton-neu">{TON_KNOPF}<p class="meta">{TON_SATZ}</p></div>' in drei
    en = _li(c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text, 3)
    assert 'form="wb-ton-3"' in en and werkbank_pruefen.TEXTE["en"]["ton_neu_satz"] in en
    block = drei[drei.index('<div class="ton-neu">'):]
    block = block[:block.index("</div>")]
    for verboten in (KENNUNG, "stimme", "Stimmen-ID", "voice_id", "Schlüssel", "key"):
        assert verboten not in block, verboten


def test_ton_neu_ruft_ton_neu_nicht_oeffnen(c, a):
    _ton_seite(a)
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    r = _post(c, TON_NEU, {"v": v3, "wunsch": "anders", "w-3": "anders", "t-3": "Neuer Text."})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=ton_neu&s=3#szene-3"
    assert a.von("werk_szene_ton_neu") == [("alpha", AID, 3)]          # ohne Wunsch: kein Text, keine Fassung
    assert a.von("werk_szene_oeffnen") == []                            # oeffnen schoebe das Layout weiter (115)
    assert a.schreibend() == {"werk_szene_ton_neu"}
    _neu_gesprochen(a)
    t = _get(c, r.headers["location"].split("#", 1)[0]).text
    li = _li(t, 3)
    assert li.split(">", 1)[1].startswith('<p class="meldung">Die Szene wird neu gesprochen.</p>')
    assert "Alt drei." in li and "Nur Ton neu" not in li


def test_daten_werk_szene_oeffnen_ohne_wunsch_bis_zur_funktion(monkeypatch):
    monkeypatch.setenv(daten.PULT_ENV, "pult")
    sid = "cccccccc-3333-4333-8333-333333333333"
    sql = []
    monkeypatch.setattr(werkbank_api, "_pult_werk", lambda a_, m: {"mandant": m})
    monkeypatch.setattr(werkbank_api, "_szene_id", lambda a_, nr: sid)
    monkeypatch.setattr(werkbank_api, "_gesendet", lambda a_: False)
    monkeypatch.setattr(werkbank_api, "_schreiben", lambda f: sql.append(f()) or {"ok": True})
    assert daten.werk_szene_oeffnen("alpha", AID, 3) is True
    assert sql == [f"SELECT marketing.video_szene_oeffnen('{sid}'::uuid, NULL) AS ok"]
    monkeypatch.setattr(werkbank_api, "_schreiben", lambda f: {"ok": False})
    with pytest.raises(daten.DatenFehler) as f:
        daten.werk_szene_oeffnen("alpha", AID, 3)
    assert f.value.art == "abgelehnt"


def test_daten_werk_szene_ton_neu_bis_zur_funktion(monkeypatch):
    """Nur Ton neu (115): eigene Pult-Route und eigene SQL-Funktion, die das Layout behaelt; nie video_szene_oeffnen.
    Schutz wie dort: Mandant, nicht nach dem Senden, false -> abgelehnt."""
    monkeypatch.setenv(daten.PULT_ENV, "pult")
    sid = "cccccccc-3333-4333-8333-333333333333"
    sql, gepruefte = [], []
    monkeypatch.setattr(werkbank_api, "_pult_werk", lambda a_, m: gepruefte.append(("mandant", a_, m)) or {"mandant": m})
    monkeypatch.setattr(werkbank_api, "_szene_id", lambda a_, nr: sid)
    monkeypatch.setattr(werkbank_api, "_gesendet", lambda a_: gepruefte.append(("gesendet", a_)) or False)
    monkeypatch.setattr(werkbank_api, "_schreiben", lambda f: sql.append(f()) or {"ok": True})
    assert daten.werk_szene_ton_neu("alpha", AID, 3) is True
    assert sql == [f"SELECT marketing.video_szene_ton_neu('{sid}'::uuid) AS ok"]
    assert gepruefte == [("mandant", AID, "alpha"), ("gesendet", AID)]
    monkeypatch.setattr(werkbank_api, "_schreiben", lambda f: {"ok": False})
    with pytest.raises(daten.DatenFehler) as f:
        daten.werk_szene_ton_neu("alpha", AID, 3)
    assert f.value.art == "abgelehnt"
    monkeypatch.setattr(werkbank_api, "_gesendet", lambda a_: True)
    monkeypatch.setattr(werkbank_api, "_schreiben", lambda f: sql.append(f()) or {"ok": True})
    with pytest.raises(daten.DatenFehler) as f:
        daten.werk_szene_ton_neu("alpha", AID, 3)
    assert f.value.art == "abgelehnt" and len(sql) == 1


def test_ton_neu_doppelt_abgeschickt_ruhiger_hinweis(c, a):
    """Zweites Absenden derselben Seite: die Szene spricht schon neu (text_ok), die Marke passt nicht mehr. Kein
    zweiter Aufruf, statt eines Fehlers der ruhige Hinweis "laeuft schon" in der Szene."""
    _ton_seite(a)
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    assert _post(c, TON_NEU, {"v": v3}).status_code == 303
    _neu_gesprochen(a)
    for stand in ("text_ok", "wird_erzeugt"):
        a.werk["szenen"][2]["stand"] = stand
        r = _post(c, TON_NEU, {"v": v3})
        assert r.status_code == 303, stand
        assert r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=ton_laeuft&s=3#szene-3", stand
    assert a.von("werk_szene_ton_neu") == [("alpha", AID, 3)] and a.von("werk_szene_oeffnen") == []
    t = _get(c, f"/oberflaeche/werkbank/{AID}?m=ton_laeuft&s=3").text
    li = _li(t, 3)
    laeuft = "Läuft schon: Diese Szene wird gerade neu gesprochen."
    assert li.split(">", 1)[1].startswith(f'<p class="meldung">{laeuft}</p>')
    assert 'class="fehler"' not in li


def test_ton_neu_409_ruhiger_hinweis(c, a, monkeypatch):
    """Zwei Klicks kommen gleichzeitig durch die Marke: die SQL-Sperre lehnt den zweiten ab (409/false). Ist die Szene
    dann schon beim Neusprechen, steht "laeuft schon" da; sonst wie bei den anderen Wegen "schon entschieden"."""
    _ton_seite(a)
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    gerufen = []

    def anderer_klick_war_schneller(*werte):
        gerufen.append(werte)
        _neu_gesprochen(a)
        raise daten.DatenFehler("abgelehnt", "Die Szene kann gerade nicht neu gesprochen werden")
    monkeypatch.setattr(daten, "werk_szene_ton_neu", anderer_klick_war_schneller)
    r = _post(c, TON_NEU, {"v": v3})
    assert r.status_code == 303 and "m=ton_laeuft&s=3" in r.headers["location"] and len(gerufen) == 1

    _ton_seite(a)
    monkeypatch.setattr(daten, "werk_szene_ton_neu", lambda *w: gerufen.append(w) or (_neu_gesprochen(a) or False))
    r = _post(c, TON_NEU, {"v": werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)})
    assert r.status_code == 303 and "m=ton_laeuft&s=3" in r.headers["location"] and len(gerufen) == 2

    _ton_seite(a)                                              # abgelehnt, Szene unveraendert fertig (Auftragsstand)
    monkeypatch.setattr(daten, "werk_szene_ton_neu", lambda *w: gerufen.append(w) or False)
    r = _post(c, TON_NEU, {"v": werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=entschieden&s=3#szene-3"

    def weg(*w):
        raise daten.DatenFehler("nicht_erreichbar")
    monkeypatch.setattr(daten, "werk_szene_ton_neu", weg)
    r = _post(c, TON_NEU, {"v": werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)})
    assert r.status_code == 503


def test_ton_neu_veraltete_marke_abgewiesen(c, a):
    _ton_seite(a)
    v1 = werkbank_pruefen.szene_marke(a.werk["szenen"][0], None)
    for werte in ({"v": "0" * 16}, {}, {"v": v1}):
        r = _post(c, TON_NEU, werte)
        assert r.status_code == 303, werte
        assert r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=entschieden&s=3#szene-3", werte
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    a.werk["szenen"][2]["variante"] = 7                       # inzwischen ein neuer Clip: alte Seite
    r = _post(c, TON_NEU, {"v": v3})
    assert r.status_code == 303 and "m=entschieden" in r.headers["location"]
    assert not a.schreibend()
    a.fehler["werk"] = daten.DatenFehler("nicht_erreichbar")  # frisch lesen nicht moeglich: nichts geschickt
    assert _post(c, TON_NEU, {"v": v3}).status_code == 503 and not a.schreibend()
    del a.fehler["werk"]
    r = _post(c, TON_NEU, {"v": v3}, csrf=False)
    assert r.status_code == 403 and not a.schreibend()
    for nr in ("0", "abc", "1000"):
        assert _post(c, f"/oberflaeche/werkbank/{AID}/szene/{nr}/ton-neu", {"v": v3}).status_code in (404, 422), nr
    assert not a.schreibend()


def test_ton_neu_skript_schickt_einmal():
    skript = werkbank_pruefen.SKRIPT_DATEI.read_text(encoding="utf-8")
    teil = skript[skript.index("function einmalSenden"):]
    assert "form[id^='wb-ton-']" in teil[:teil.index("forEach")]


# --- Aussprache je Firma (Brief 6): Zeile an jeder Szene bei fertig und text_ok, gilt fuer alle Videos der Firma ------

AUS_MERKEN = f"/oberflaeche/werkbank/{AID}/szene/3/aussprache"
AUS_WEG = f"/oberflaeche/werkbank/{AID}/szene/3/aussprache-weg"
AUS_SATZ = "Gilt für alle Videos dieser Firma. Danach ‚Nur Ton neu‘ drücken."


def _aus_seite(a, eintraege: dict | None = None, eingerichtet: bool = True):
    _vier(a)
    a.werk["szenen"][1]["sprechtext"] = "Mit Abc im Text."        # Szene 2: text_ok
    a.werk["szenen"][2]["sprechtext"] = "Abc und Xyz-Pro, dazu Abcde."  # Szene 3: fertig
    a.aussprache = {"eintraege": {"Abc": "a-be-ze", "Xyz-Pro": "iks-pro", "Fremd": "nicht hier"}
                    if eintraege is None else eintraege, "eingerichtet": eingerichtet}


def test_aussprache_zeile_bei_fertig_und_text_ok(c, a):
    _aus_seite(a)
    t = _seite(c)
    for nr in (2, 3):
        li = _li(t, nr)
        assert f'form="wb-aus-{nr}"' in li and 'name="wort"' in li and 'name="sprechen"' in li, nr
        assert "Aussprache:" in li and "Merken" in li and AUS_SATZ in li, nr
    for nr in (1, 4):                                              # clip_wartet, geplant
        assert "wb-aus-" not in _li(t, nr) and AUS_SATZ not in _li(t, nr), nr
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    for art, weg in (("aus", "aussprache"), ("aus-weg", "aussprache-weg")):
        form = (f'<form id="wb-{art}-3" method="post" action="/oberflaeche/werkbank/{AID}/szene/3/{weg}">'
                f'<input type="hidden" name="csrf" value="{huelle.csrf_marke()}">'
                f'<input type="hidden" name="v" value="{v3}"></form>')
        assert form in t, art
    abgabe = t[t.index('<form id="wb-abgabe"'):]
    abgabe = abgabe[:abgabe.index("</form>")]
    assert "<form" not in abgabe[1:]                               # keine verschachtelten Formulare


def test_aussprache_zeigt_nur_eintraege_aus_dem_szenentext(c, a):
    _aus_seite(a)
    t = _seite(c)
    drei, zwei = _li(t, 3), _li(t, 2)
    assert "a-be-ze" in drei and "iks-pro" in drei and "nicht hier" not in drei
    assert drei.count('form="wb-aus-weg-3"') == 2
    assert 'name="wort" value="Abc"' in drei and 'name="wort" value="Xyz-Pro"' in drei
    assert "a-be-ze" in zwei and "iks-pro" not in zwei and "nicht hier" not in zwei


def test_aussprache_fehlt_ohne_ablage_nach_dem_senden_und_beendet(c, a):
    _aus_seite(a, eingerichtet=False)
    assert "wb-aus-" not in _seite(c)
    _aus_seite(a)
    a.aussprache = None                                            # alte API ohne Feld
    assert "wb-aus-" not in _seite(c)
    _aus_seite(a)
    a.gesendet = True
    assert "wb-aus-" not in _seite(c)
    _aus_seite(a)
    a.stand = "fertig"
    assert "wb-aus-" not in _seite(c)


def test_aussprache_alles_maskiert(c, a):
    _aus_seite(a, {"Abc": '<b>"x"</b>'})
    a.werk["szenen"][2]["sprechtext"] = "Abc ist da."
    t = _li(_seite(c), 3)
    assert "<b>" not in t and "&lt;b&gt;" in t


def test_aussprache_merken_ruft_daten_mit_firma_und_werk(c, a):
    _aus_seite(a)
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    r = _post(c, AUS_MERKEN, {"v": v3, "wort": " Abc ", "sprechen": " a-be-ze "})
    assert r.status_code == 303
    assert r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=aussprache&s=3#szene-3"
    assert a.von("werk_aussprache_merken") == [("alpha", AID, "Abc", "a-be-ze")]
    assert a.schreibend() == {"werk_aussprache_merken"}
    li = _li(_get(c, r.headers["location"].split("#", 1)[0]).text, 3)
    assert li.split(">", 1)[1].startswith('<p class="meldung">')


def test_aussprache_entfernen(c, a):
    _aus_seite(a)
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    r = _post(c, AUS_WEG, {"v": v3, "wort": "Abc"})
    assert r.status_code == 303 and "m=aussprache_weg&s=3" in r.headers["location"]
    assert a.von("werk_aussprache_entfernen") == [("alpha", AID, "Abc")]
    assert a.schreibend() == {"werk_aussprache_entfernen"}


@pytest.mark.parametrize("wort, sprechen", [
    ("", "x"), ("Abc", ""), ("x" * 61, "y"), ("Abc", "y" * 81), ("zwei\nzeilen", "x"), ("Abc", "tab\there")])
def test_aussprache_grenzen_klare_ablehnung_ohne_aufruf(c, a, wort, sprechen):
    _aus_seite(a)
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    r = _post(c, AUS_MERKEN, {"v": v3, "wort": wort, "sprechen": sprechen})
    assert r.status_code == 422 and not a.schreibend()


def test_aussprache_voll_klare_ablehnung(c, a):
    _aus_seite(a, {f"w{i}": "x" for i in range(200)})
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    r = _post(c, AUS_MERKEN, {"v": v3, "wort": "Neu", "sprechen": "x"})
    assert r.status_code == 422 and "200" in r.text and not a.schreibend()
    assert _post(c, AUS_MERKEN, {"v": v3, "wort": "w3", "sprechen": "y"}).status_code == 303     # ueberschreiben geht


def test_aussprache_gleicher_schutz_wie_die_anderen_szenenformulare(c, a):
    _aus_seite(a)
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    for ziel, werte in ((AUS_MERKEN, {"wort": "Abc", "sprechen": "x"}), (AUS_WEG, {"wort": "Abc"})):
        r = _post(c, ziel, {**werte, "v": "0" * 16})              # veraltete Seite: nichts geschickt
        assert r.status_code == 303 and "m=entschieden" in r.headers["location"]
        assert _post(c, ziel, {**werte, "v": v3}, csrf=False).status_code == 403
        assert c.post(ziel, data={"csrf": huelle.csrf_marke(), "v": v3, **werte},
                      follow_redirects=False).status_code == 401
    v1 = werkbank_pruefen.szene_marke(a.werk["szenen"][0], None)    # Szene 1 (clip_wartet) hat keine Zeile
    r = _post(c, f"/oberflaeche/werkbank/{AID}/szene/1/aussprache", {"v": v1, "wort": "Abc", "sprechen": "x"})
    assert r.status_code == 303 and "m=entschieden" in r.headers["location"]
    a.gesendet = True
    r = _post(c, AUS_MERKEN, {"v": v3, "wort": "Abc", "sprechen": "x"})
    assert r.status_code == 303 and "m=entschieden" in r.headers["location"]
    assert not a.schreibend()


def test_aussprache_texte_und_skript():
    de, en = werkbank_pruefen.TEXTE["de"], werkbank_pruefen.TEXTE["en"]
    assert de["aus_satz"] == AUS_SATZ and en["aus_satz"]
    assert de["aus_merken"] == "Merken" and de["aus_entfernen"] == "Entfernen"
    skript = werkbank_pruefen.SKRIPT_DATEI.read_text(encoding="utf-8")
    teil = skript[skript.index("function einmalSenden"):]
    assert "form[id^='wb-aus-']" in teil[:teil.index("forEach")]


# --- Kasten der laufenden Szene unter dem Video (Brief 8): nur mit fertigem Video und Skript -----------------------

KASTEN = ('<section class="kasten" id="wb-kasten" hidden aria-labelledby="wb-kasten-titel">'
          '<h2 id="wb-kasten-titel">Laufende Szene</h2>'
          '<p class="kasten-kopf" aria-live="polite" data-kasten-kopf></p>'
          '<div class="kasten-inhalt" data-kasten-inhalt></div></section>')
_STEUER = re.compile(r"<(?:input|textarea|button)\b[^>]*>")


def _kasten_video(a):
    """Fertiges Video aus drei Szenen (30 s, Uebergang 2 s, 20,5 s, 9 s), Szene 2 mit Fehler, Aussprache
    eingerichtet, Auftrag in der Werkbank: Modus video, alle Szenen-Formulare von heute sind dabei."""
    a.werk.update({"alle_fertig": True, "video_fassung": 2, "video_veraltet": False, "gliederung_stand": "text_ok",
                   "hf_uebergaenge": [{"nach_nr": 2, "dauer_s": 2.0}], "szenen": [
                       {"nr": 1, "kurz": "Der Teig ruht", "stand": "fertig", "fassung": 1, "sprechtext": "Abc ruht.",
                        "clip_datei": CLIP, "dauer_s": 30, "wunsch_entwurf": "ruhiger"},
                       {"nr": 2, "kurz": "Im Ofen", "stand": "fertig", "fassung": 2, "sprechtext": "Heiß backen.",
                        "clip_datei": "wb-aaaaaaaa-s02-f1.mp4", "dauer_s": 20.5, "fehler": "Ton fehlt"},
                       {"nr": 3, "kurz": "Anschnitt", "stand": "fertig", "fassung": 1, "sprechtext": "Schneiden.",
                        "clip_datei": CLIP3, "dauer_s": 9}]})
    for s in a.werk["szenen"]:
        s["text_selbst_fassung"] = None
    a.liste[0].update({"datei": VIDEO, "dauer_s": 62})
    a.kennungen, a.kennung = {}, None
    a.aussprache = {"eintraege": {"Abc": "a-be-ze"}, "eingerichtet": True}


def _rumpf(li: str) -> str:
    """Der Rumpf einer Szene (alles nach dem Kopf bis zum Ende des li), den das Skript in den Kasten verschiebt; er
    ist das letzte Kind des li."""
    teil = li[li.index('<div class="kasten-rumpf"'):]
    teil = teil[:teil.rindex("</li>")]                  # das Ende des Szenen-li (die Aussprache-Liste hat eigene)
    assert teil.endswith("</div>"), teil[-40:]
    return teil


def test_kasten_huelle_mit_video_und_liste(c, a):
    _kasten_video(a)
    t = _seite(c)
    assert 'data-modus="video"' in t and 'id="wb-player"' in t and '<ol class="szenen">' in t
    assert t.count(KASTEN) == 1 and t.count('id="wb-kasten"') == 1
    buehne = t[t.index('<section class="buehne">'):t.index('<form id="wb-abgabe"')]
    assert KASTEN in buehne and buehne.index(KASTEN) > buehne.index('id="wb-player"')   # unter dem Video
    assert t.index(KASTEN) < t.index('<form id="wb-abgabe"')                            # vor der Liste rechts
    for nr, kopf, start in ((1, "Szene 1 von 3 · 0:00–0:30", "0:00"), (2, "Szene 2 von 3 · 0:32–0:52", "0:32"),
                            (3, "Szene 3 von 3 · 0:52–1:01", "0:52")):
        li = _li(t, nr)
        assert f'data-kasten="{kopf}"' in li, nr
        rumpf = f'<div class="kasten-rumpf" data-nr="{nr}">'
        assert f'<span class="meta kasten-start">{start}</span></div>{rumpf}' in li, nr
        kopf_teil = li[:li.index('<div class="kasten-rumpf"')]
        assert 'class="sprung"' in kopf_teil and "lesetext" not in kopf_teil and "<textarea" not in kopf_teil, nr
    assert "Abc ruht." in _rumpf(_li(t, 1)) and 'name="w-1"' in _rumpf(_li(t, 1))


def test_kasten_englisch(c, a):
    _kasten_video(a)
    t = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert '<h2 id="wb-kasten-titel">Current scene</h2>' in t
    assert 'data-kasten="Scene 2 of 3 · 0:32–0:52"' in t
    assert werkbank_pruefen.TEXTE["de"].keys() == werkbank_pruefen.TEXTE["en"].keys()


def test_kasten_kopf_ohne_laenge_nur_mit_beginn(c, a):
    _kasten_video(a)
    a.werk["szenen"][2]["dauer_s"] = None
    li = _li(_seite(c), 3)
    assert 'data-kasten="Szene 3 von 3 · ab 0:52"' in li
    assert werkbank_pruefen.uhr(0) == "0:00" and werkbank_pruefen.uhr(69.9) == "1:09"
    assert werkbank_pruefen.uhr(600) == "10:00" and werkbank_pruefen.uhr(None) == "" and werkbank_pruefen.uhr(-1) == ""
    assert werkbank_pruefen.uhr(True) == ""


@pytest.mark.parametrize("anders", [{"video_veraltet": True}, {"alle_fertig": False}, "ohne_datei", "leer"])
def test_ohne_fertiges_video_keine_kasten_huelle(c, a, anders):
    """Clips, Platzhalter oder ein Video ohne Adresse: keine Kasten-Huelle, kein Rumpf, keine Startzeit im Kopf."""
    _kasten_video(a)
    if anders == "ohne_datei":
        a.liste[0]["datei"] = None
    elif anders == "leer":
        for s in a.werk["szenen"]:
            s.update({"stand": "text_wartet", "clip_datei": None})
        a.werk["alle_fertig"] = False
    else:
        a.werk.update(anders)
    t = _seite(c)
    assert 'data-modus="video"' not in t
    assert "kasten" not in t and "data-kasten" not in t and "wb-kasten" not in t


def test_ohne_video_ist_die_szene_wie_heute(c, a):
    """Der Standardfall der Attrappe (Clips) liefert dieselbe Szene wie vor dem Kasten: der Kopf ohne Startzeit, der
    Rumpf ohne Huelle direkt im li."""
    _vier(a)
    t = _seite(c)
    li = _li(t, 3)
    assert li.startswith('<li class="szene" id="szene-3" data-nr="3" data-start="" data-dauer="" data-src="">'
                         '<div class="szene-kopf">')
    assert '</span></div><p class="lesetext">Alt drei.</p>' in li and "kasten" not in t


def test_kasten_formulare_bleiben_unveraendert_erreichbar(c, a):
    """Mit Video stehen in jeder Szene genau dieselben Felder und Knoepfe wie ohne (Clips), alle im Rumpf, der im
    grossen Formular steht; die kleinen Formulare danach sind dieselben. Die Kasten-Huelle selbst hat kein Feld."""
    _kasten_video(a)
    a.stand = "erzeugt"                       # bei Sales: kein Fertig, an Sales, das nur mit aktuellem Video kaeme
    mit = _seite(c)
    a.werk["video_veraltet"] = True
    ohne = _seite(c)
    assert 'data-modus="video"' in mit and 'data-modus="clips"' in ohne
    for nr in (1, 2, 3):
        steuer_mit, steuer_ohne = _STEUER.findall(_li(mit, nr)), _STEUER.findall(_li(ohne, nr))
        assert steuer_mit == steuer_ohne, nr
        sprung = [x for x in steuer_mit if 'class="sprung"' in x]
        assert len(sprung) == 1 and _STEUER.findall(_rumpf(_li(mit, nr))) == [x for x in steuer_mit if x not in sprung]
    zwei = _rumpf(_li(mit, 2))
    for teil in ('name="w-2"', 'name="t-2"', 'name="f-2"', 'name="v-2"', 'name="ws-2"', 'name="h-2"',
                 'form="wb-nochmal-2"', 'form="wb-aus-2"'):
        assert teil in zwei, teil
    eins = _rumpf(_li(mit, 1))
    assert 'form="wb-ton-1"' in eins and "bezahlter ElevenLabs-Aufruf" in eins and 'form="wb-aus-weg-1"' in eins
    klein = re.compile(r'<form id="wb-(?!abgabe)[^"]+"[^>]*>.*?</form>')
    assert klein.findall(mit) == klein.findall(ohne) and klein.findall(mit)
    abgabe = mit[mit.index('<form id="wb-abgabe"'):]
    abgabe = abgabe[:abgabe.index("</form>")]
    assert "<form" not in abgabe[1:] and all(f'name="v-{nr}"' in abgabe for nr in (1, 2, 3))
    assert "name=" not in KASTEN and "<input" not in KASTEN


def test_kasten_nur_lesen_nach_dem_senden(c, a):
    """Gesendet: der Kasten zeigt die Szene trotzdem (nur lesen), ohne Felder und ohne grosses Formular."""
    _kasten_video(a)
    a.stand, a.gesendet = "erzeugt", True
    t = _seite(c)
    assert KASTEN in t and '<form id="wb-abgabe"' not in t and '<div class="nur-lesen">' in t
    rumpf = _rumpf(t[t.index('<li class="szene" id="szene-1"'):t.index('<li class="szene" id="szene-2"')])
    assert "Abc ruht." in rumpf and "<textarea" not in rumpf and "<input" not in rumpf


def test_kasten_alles_maskiert(c, a):
    _kasten_video(a)
    a.werk["szenen"][0]["sprechtext"] = '<b>"x"</b>'
    t = _seite(c)
    assert "<b>" not in _li(t, 1) and "&lt;b&gt;&quot;x&quot;&lt;/b&gt;" in _rumpf(_li(t, 1))


def test_kasten_skript_verschiebt_statt_nachzubauen():
    """Seitenvertrag des Skripts: es verschiebt den Rumpf (appendChild) in den Kasten und zurueck, haengt verschobene
    Felder per form= an das grosse Formular, merkt Eingaben ueber form.elements (auch im Kasten) und baut kein HTML."""
    skript = werkbank_pruefen.SKRIPT_DATEI.read_text(encoding="utf-8")
    assert "wb-kasten" in skript and ".kasten-rumpf" in skript and "kasten-an" in skript
    assert "appendChild(" in skript and 'setAttribute("form"' in skript
    assert "innerHTML" not in skript and "insertAdjacentHTML" not in skript and "createElement(" not in skript
    assert "form.elements" in skript and 'alle(form, "textarea")' not in skript
    teil = skript[skript.index("function kastenAnschliessen"):]
    assert "paused" in skript and "activeElement" in teil
    assert "fetch" not in skript and "XMLHttpRequest" not in skript


def test_kasten_stil_mit_eigenem_praefix():
    """Die neuen Regeln der Huelle nennen nur Klassen mit dem Praefix kasten (Brief 8)."""
    regeln = [z for z in huelle.STIL.splitlines() if "kasten" in z]
    assert regeln and all(re.search(r"\.kasten[\w-]*", z) for z in regeln)
    assert ".pruefen.kasten-an ol.szenen .kasten-rumpf { display: none; }" in huelle.STIL


# --- Marke "Wunsch notiert" (Brief 8b) ------------------------------------------------------------------

NOTIERT = '<span class="chip warn kasten-notiert" data-notiert hidden>Wunsch notiert</span>'


def test_notiert_marke_verborgen_im_kopf_jeder_offenen_szene(c, a):
    """Mit Kasten steht im Kopf jeder Szene (in den Chips neben dem Knopf, als Text) die Marke, verborgen: erst das
    Skript zeigt sie bei einer noch nicht geschickten Eingabe. Im Rumpf, der in den Kasten wandert, steht sie nie."""
    _kasten_video(a)
    t = _seite(c)
    for nr in (1, 2, 3):
        li = _li(t, nr)
        kopf = li[li.index('<div class="szene-kopf">'):li.index('<div class="kasten-rumpf"')]
        assert kopf.count(NOTIERT) == 1, nr
        chips = kopf[kopf.index('<span class="chips">'):]
        assert chips.index(NOTIERT) < chips.index('<span class="meta kasten-start">'), nr
        assert kopf.index('class="sprung"') < kopf.index(NOTIERT), nr
        assert "data-notiert" not in _rumpf(li), nr
    assert t.count("data-notiert") == 3 and "data-notiert" not in KASTEN


def test_notiert_marke_englisch(c, a):
    _kasten_video(a)
    t = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert t.count('<span class="chip warn kasten-notiert" data-notiert hidden>Wish noted</span>') == 3
    assert werkbank_pruefen.TEXTE["de"]["notiert"] == "Wunsch notiert"


def test_notiert_marke_nicht_nach_dem_senden(c, a):
    """Gesendet: keine Felder, also auch keine Marke."""
    _kasten_video(a)
    a.stand, a.gesendet = "erzeugt", True
    t = _seite(c)
    assert KASTEN in t and "data-notiert" not in t and "Wunsch notiert" not in t


@pytest.mark.parametrize("anders", [{"video_veraltet": True}, "leer"])
def test_notiert_marke_ohne_video_nicht_da(c, a, anders):
    """Ohne fertiges Video bleibt die Seite wie heute (die Felder stehen dort sichtbar in der Liste)."""
    _kasten_video(a)
    if anders == "leer":
        for s in a.werk["szenen"]:
            s.update({"stand": "text_wartet", "clip_datei": None})
        a.werk["alle_fertig"] = False
    else:
        a.werk.update(anders)
    t = _seite(c)
    assert "data-notiert" not in t and "Wunsch notiert" not in t


def test_notiert_stil_verbirgt_den_chip():
    """.chip setzt display: inline-block und schlaegt damit [hidden]; die eigene Regel (Praefix kasten) verbirgt
    die Marke wieder."""
    assert ".pruefen .kasten-notiert[hidden] { display: none; }" in huelle.STIL


def test_notiert_skript_folgt_den_feldern():
    """Seitenvertrag: das Skript schaltet nur hidden der Marke (kein HTML), nach dem Wiederherstellen und bei jeder
    Eingabe, und vergleicht wie beim Wiederherstellen mit dem Anfangswert (textGleich, defaultValue)."""
    skript = werkbank_pruefen.SKRIPT_DATEI.read_text(encoding="utf-8")
    teil = skript[skript.index("function notiertZeigen"):]
    teil = teil[:teil.index("\n  }\n") + 4]
    assert "[data-notiert]" in teil and ".hidden =" in teil and "textGleich(" in teil and "defaultValue" in teil
    form = skript[skript.index("function formularAnschliessen"):skript.index("function einmalSenden")]
    assert "notiertZeigen(" in form and form.count("nachziehen();") >= 3      # Laden, Eingabe, neuer Stand


GESPEICHERT = '<span class="chip akzent" data-gespeichert>Wunsch gespeichert</span>'
VERBORGEN = '<span class="chip akzent" data-gespeichert hidden>Wunsch gespeichert</span>'


def test_gespeichert_chip_bei_nicht_leerem_entwurf(c, a):
    """Mit Kasten und offenen Feldern: im Kopf der Szene ein sichtbarer Text-Chip, wenn ihr Wunsch-Entwurf nicht leer
    ist (geht mit Verbessern hinaus). Ohne Entwurf, leer oder nur Leerraum steht er verborgen da: das Skript zeigt
    ihn, wenn der Chat einen Wunsch eintraegt. Unabhaengig von der Marke "Wunsch notiert", die daneben verborgen
    steht."""
    _kasten_video(a)
    a.werk["szenen"][2]["wunsch_entwurf"] = "  "
    t = _seite(c)
    eins = _li(t, 1)
    kopf = eins[eins.index('<div class="szene-kopf">'):eins.index('<div class="kasten-rumpf"')]
    assert kopf.count(GESPEICHERT) == 1 and NOTIERT in kopf
    assert kopf.index('class="sprung"') < kopf.index(GESPEICHERT) < kopf.index('<span class="meta kasten-start">')
    assert "data-gespeichert" not in _rumpf(eins)
    assert VERBORGEN in _li(t, 2) and VERBORGEN in _li(t, 3)
    assert t.count(GESPEICHERT) == 1 and ".pruefen [data-gespeichert][hidden]" in huelle.STIL


def test_gespeichert_chip_englisch(c, a):
    _kasten_video(a)
    t = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert t.count('<span class="chip akzent" data-gespeichert>Wish saved</span>') == 1
    assert werkbank_pruefen.TEXTE["de"]["gespeichert"] == "Wunsch gespeichert"


def test_gespeichert_chip_nicht_nach_dem_senden(c, a):
    _kasten_video(a)
    a.stand, a.gesendet = "erzeugt", True
    t = _seite(c)
    assert KASTEN in t and "data-gespeichert" not in t and "Wunsch gespeichert" not in t


@pytest.mark.parametrize("anders", [{"video_veraltet": True}, "ohne_datei"])
def test_gespeichert_chip_ohne_video_nicht_da(c, a, anders):
    _kasten_video(a)
    if anders == "ohne_datei":
        a.liste[0]["datei"] = None
    else:
        a.werk.update(anders)
    t = _seite(c)
    assert 'name="w-1"' in t and "data-gespeichert" not in t and "Wunsch gespeichert" not in t


def test_satz_am_knopf_steht_verborgen_bereit(c, a):
    """Das Skript zeigt ihn, wenn es das Absenden anhaelt; ohne Skript bleibt er verborgen."""
    t = _seite(c)
    fuss = t[t.index('<div class="abgabe-fuss">'):]
    assert ('<p class="meta anhalten" role="status" data-anhalten="In Szene {nr} ist inzwischen etwas anderes '
            'gespeichert. Sieh es dir an und drück dann noch einmal." hidden></p>'
            ) in fuss[:fuss.index("</div></form>")]
    en = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert ("Something else has been saved in scene {nr} in the meantime. Have a look and then press again.") in en


def test_platz_fuer_einen_neu_gespeicherten_wunsch(c, a):
    """Neben jedem Wunschfeld, verborgen und leer: den Satz fuellt das Skript; ohne Skript ist nichts zu sehen."""
    t = _seite(c)
    platz = ('<p class="meta neu-gespeichert" data-neu-gespeichert="Neu gespeichert ist: „{wunsch}“. Speicherst du '
             'deinen Text, ersetzt er das." data-zurueckgenommen="Der gespeicherte Wunsch wurde zurückgenommen." '
             'hidden></p>')
    assert t.count(platz) == len(re.findall(r'<textarea name="w-[0-9]+"', t)) > 0
    a.stand, a.gesendet = "erzeugt", True
    assert "data-neu-gespeichert" not in _seite(c)


def test_daten_aussprache_bis_zur_datei(monkeypatch, tmp_path):
    """daten -> Pult-Route -> Datei unter tmp_path; der Mandant kommt aus dem Auftrag, nie eine echte Datei."""
    import json
    monkeypatch.setenv(daten.PULT_ENV, "pult")
    wurzel = tmp_path / "firmen"
    wurzel.mkdir()
    monkeypatch.setenv("MARKETING_FIRMEN_ABLAGE", str(wurzel))
    monkeypatch.delenv("MARKETING_MEDIEN_ORDNER", raising=False)
    monkeypatch.delenv("MARKETING_BILD_ORDNER", raising=False)
    monkeypatch.setattr(werkbank_api, "_pult_werk", lambda a_, m: {"mandant": m})
    assert daten.werk_aussprache_merken("alpha", AID, "Abc", "a-be-ze") is True
    datei = wurzel / werkbank_api.AUSSPRACHE_ORDNER / "aussprache-alpha.json"
    assert json.loads(datei.read_text(encoding="utf-8")) == {"Abc": "a-be-ze"}
    assert daten.werk_aussprache_entfernen("alpha", AID, "Abc") is True
    assert json.loads(datei.read_text(encoding="utf-8")) == {}
    with pytest.raises(daten.DatenFehler) as f:
        daten.werk_aussprache_entfernen("alpha", AID, "Abc")
    assert f.value.art == "abgelehnt"


# --- Stimmwahl je Auftrag und je Szene (Brief 9, Migration 116) ------------------------------------------------------
# Auswahl "Stimme" im Kopf der Seite (ganzes Video) und an jeder Szene; "wie Firma" = NULL. Die Namen kommen aus der
# API (gemeldet vom Sprech-Rechner, nie IDs). Mit hoechstens einem Namen keine Auswahl. Eine Aenderung spricht nichts.

STIMME_SATZ = "Die neue Stimme gilt beim nächsten Sprechen, z. B. mit \u201aNur Ton neu\u2018."
STIMME_WERK = f"/oberflaeche/werkbank/{AID}/stimme"
STIMME_SZENE = f"/oberflaeche/werkbank/{AID}/szene/3/stimme"


def _stimm_seite(a, namen=("eigene-b", "standard"), werk=None, da=True, stand="werkbank"):
    _vier(a)
    a.stand = stand
    a.stimmwahl = {"namen": list(namen), "werk": werk, "da": da}


def test_stimme_keine_auswahl_mit_hoechstens_einem_namen(c, a):
    for namen in ((), ("standard",)):
        _stimm_seite(a, namen)
        t = _seite(c)
        assert "wb-stimme" not in t and 'name="name"' not in t and "wie Firma" not in t, namen
        assert STIMME_SATZ not in t
    _stimm_seite(a)
    a.stimmwahl = None                                          # alte API ohne Feld
    assert "wb-stimme" not in _seite(c)
    _stimm_seite(a, da=False)                                   # API ohne Migration 116
    assert "wb-stimme" not in _seite(c)



# Nacharbeit N1: ist am Werk oder an einer Szene eine Wahl gesetzt, steht die Auswahl immer da (auch mit keinem oder
# einem gemeldeten Namen), damit der Betreiber zuruecksetzen kann. Ein gesetzter, nicht gemeldeter Name steht sichtbar
# darin, als nicht eingetragen markiert. Neu setzen geht weiter nur mit gemeldeten Namen.

def _kopf_form(t: str) -> str:
    kopf = t[t.index('<form id="wb-stimme"'):]
    return kopf[:kopf.index("</form>")]


def test_stimme_auswahl_bei_werkwahl_auch_mit_wenigen_namen(c, a):
    for namen in ((), ("standard",)):
        _stimm_seite(a, namen, werk="eigene-x")
        t = _seite(c)
        kopf = _kopf_form(t)
        assert '<option value="">wie Firma</option>' in kopf, namen
        assert '<option value="eigene-x" selected>eigene-x (nicht eingetragen)</option>' in kopf, namen
        assert ('<option value="standard">standard</option>' in kopf) == bool(namen)
        for nr in (1, 2, 3, 4):
            li = _li(t, nr)
            assert f'<select name="name" form="wb-stimme-{nr}"' in li, (namen, nr)
            assert '<option value="" selected>wie das Video</option>' in li, (namen, nr)
            assert "nicht eingetragen" not in li, (namen, nr)
            assert f'<form id="wb-stimme-{nr}" method="post"' in t
    en = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert '<option value="eigene-x" selected>eigene-x (not set up)</option>' in en


def test_stimme_auswahl_bei_szenenwahl_auch_mit_wenigen_namen(c, a):
    for namen in ((), ("standard",)):
        _stimm_seite(a, namen)
        a.werk["szenen"][2]["stimme_wahl"] = "eigene-x"
        t = _seite(c)
        kopf = _kopf_form(t)
        assert '<option value="" selected>wie Firma</option>' in kopf and "nicht eingetragen" not in kopf, namen
        drei = _li(t, 3)
        assert '<option value="eigene-x" selected>eigene-x (nicht eingetragen)</option>' in drei, namen
        assert '<option value="" selected>' not in drei
        eins = _li(t, 1)
        assert '<option value="" selected>wie Firma</option>' in eins and "eigene-x" not in eins, namen


def test_stimme_gemeldeter_name_ohne_markierung(c, a):
    _stimm_seite(a, ("eigene-b",), werk="eigene-b")
    kopf = _kopf_form(_seite(c))
    assert '<option value="eigene-b" selected>eigene-b</option>' in kopf and "nicht eingetragen" not in kopf


def test_stimme_ohne_wahl_und_ein_name_bleibt_ohne_auswahl(c, a):
    """Gegenprobe zu N1: eine Szene ohne Wahl und ein Werk ohne Wahl zeigen mit hoechstens einem Namen nichts."""
    _stimm_seite(a, ("standard",))
    for s in a.werk["szenen"]:
        s["stimme_wahl"] = None
    assert "wb-stimme" not in _seite(c)


def test_stimme_zuruecksetzen_ohne_namensliste(c, a):
    for namen in ((), ("standard",), None):
        _stimm_seite(a, namen or (), werk="eigene-x")
        if namen is None:                                       # Feld namen fehlt ganz
            a.stimmwahl = {"werk": "eigene-x", "da": True}
        v = werkbank_pruefen.stimme_marke(a.werk, "eigene-x")
        r = _post(c, STIMME_WERK, {"v": v, "name": ""})
        assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=stimme", namen
    assert a.von("werk_stimme") == [("alpha", AID, None)] * 3
    _stimm_seite(a, ())
    a.werk["szenen"][2]["stimme_wahl"] = "eigene-x"
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    r = _post(c, STIMME_SZENE, {"v": v3, "name": ""})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=stimme&s=3#szene-3"
    assert a.von("werk_szene_stimme") == [("alpha", AID, 3, None)]
    assert a.schreibend() == {"werk_stimme", "werk_szene_stimme"}


def test_stimme_neu_setzen_nur_aus_gemeldeten_namen(c, a):
    _stimm_seite(a, ("standard",), werk="eigene-x")
    v = werkbank_pruefen.stimme_marke(a.werk, "eigene-x")
    for name in ("eigene-x", "eigene-y", "Gross"):              # die gesetzte, nicht gemeldete auch nicht erneut
        r = _post(c, STIMME_WERK, {"v": v, "name": name})
        assert r.status_code == 303 and "m=entschieden" in r.headers["location"], name
    assert not a.schreibend()
    r = _post(c, STIMME_WERK, {"v": v, "name": "standard"})
    assert r.status_code == 303 and "m=stimme" in r.headers["location"]
    assert a.von("werk_stimme") == [("alpha", AID, "standard")]


def test_stimme_zuruecksetzen_nicht_nach_dem_senden_oder_ohne_116(c, a):
    v = None
    for art in ("fertig", "gesendet", "ohne_116", "veraltet"):
        _stimm_seite(a, (), werk="eigene-x", stand="fertig" if art == "fertig" else "werkbank", da=art != "ohne_116")
        a.gesendet = art == "gesendet"
        v = "0" * 16 if art == "veraltet" else werkbank_pruefen.stimme_marke(a.werk, "eigene-x")
        r = _post(c, STIMME_WERK, {"v": v, "name": ""})
        assert r.status_code == 303 and "m=stimme" not in r.headers["location"], art
        assert "wb-stimme" not in _seite(c) or art == "veraltet", art
    assert not a.schreibend()

def test_stimme_auswahl_ab_zwei_namen_kopf_und_szenen(c, a):
    _stimm_seite(a, werk="eigene-b")
    a.werk["szenen"][2]["stimme_wahl"] = "standard"
    t = _seite(c)
    kopf = t[t.index('<form id="wb-stimme"'):]
    kopf = kopf[:kopf.index("</form>")]
    assert f'action="/oberflaeche/werkbank/{AID}/stimme"' in kopf and f'value="{huelle.csrf_marke()}"' in kopf
    assert "Stimme" in kopf and '<option value="">wie Firma</option>' in kopf
    assert '<option value="eigene-b" selected>eigene-b</option>' in kopf and '<option value="standard">' in kopf
    assert t.index('id="wb-stimme"') < t.index('id="wb-abgabe"')                   # nicht im grossen Formular
    for nr in (1, 2, 3, 4):
        li = _li(t, nr)
        assert f'<select name="name" form="wb-stimme-{nr}"' in li and f'form="wb-stimme-{nr}"' in li, nr
        assert f'<form id="wb-stimme-{nr}" method="post" action="/oberflaeche/werkbank/{AID}/szene/{nr}/stimme">' in t
    drei = _li(t, 3)
    assert '<option value="standard" selected>standard</option>' in drei
    assert '<option value="" selected>' not in drei
    eins = _li(t, 1)
    assert '<option value="" selected>' in eins
    abgabe = t[t.index('<form id="wb-abgabe"'):]
    assert "<form" not in abgabe[1:abgabe.index("</form>")]                        # keine verschachtelten Formulare


def test_stimme_satz_neben_nur_ton_neu(c, a):
    _stimm_seite(a)
    drei = _li(_seite(c), 3)
    ton = f'<div class="ton-neu">{TON_KNOPF}<p class="meta">{TON_SATZ}</p></div>'
    assert ton in drei
    danach = drei[drei.index(ton) + len(ton):]
    assert danach.startswith('<div class="stimme-szene">') and STIMME_SATZ in danach[:danach.index("</div>")]
    assert werkbank_pruefen.TEXTE["de"]["stimme_satz"] == STIMME_SATZ
    en = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert werkbank_pruefen.TEXTE["en"]["stimme_satz"] in en and "like the company" in en


@pytest.mark.parametrize("stand", ["offen", "in_arbeit", "fertig", "abgebrochen", "fehler", "abgelaufen"])
def test_stimme_fehlt_bei_anderem_auftragsstand(c, a, stand):
    _stimm_seite(a, stand=stand)
    assert "wb-stimme" not in _seite(c)


def test_stimme_fehlt_nach_dem_senden(c, a):
    _stimm_seite(a, stand="wartet_freigabe")
    a.gesendet = True
    assert "wb-stimme" not in _seite(c)


def test_stimme_werk_setzen_und_wie_firma(c, a):
    _stimm_seite(a, werk="eigene-b")
    v = werkbank_pruefen.stimme_marke(a.werk, "eigene-b")
    r = _post(c, STIMME_WERK, {"v": v, "name": "standard"})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=stimme"
    r = _post(c, STIMME_WERK, {"v": v, "name": ""})
    assert r.status_code == 303 and "m=stimme" in r.headers["location"]
    assert a.von("werk_stimme") == [("alpha", AID, "standard"), ("alpha", AID, None)]
    assert a.schreibend() == {"werk_stimme"}                                    # kein Ton neu, nichts gesprochen
    assert "Stimme gespeichert." in _get(c, r.headers["location"]).text


def test_stimme_szene_setzen_spricht_nichts(c, a):
    _stimm_seite(a)
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    r = _post(c, STIMME_SZENE, {"v": v3, "name": "eigene-b"})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=stimme&s=3#szene-3"
    r = _post(c, STIMME_SZENE, {"v": v3, "name": ""})
    assert a.von("werk_szene_stimme") == [("alpha", AID, 3, "eigene-b"), ("alpha", AID, 3, None)]
    assert a.schreibend() == {"werk_szene_stimme"}
    assert a.von("werk_szene_ton_neu") == [] and a.von("werk_szene_oeffnen") == []


def test_stimme_abgelehnt_ohne_aufruf(c, a):
    _stimm_seite(a)
    v3 = werkbank_pruefen.szene_marke(a.werk["szenen"][2], None)
    vw = werkbank_pruefen.stimme_marke(a.werk, None)
    for pfad, v in ((STIMME_SZENE, v3), (STIMME_WERK, vw)):
        for name in ("unbekannt", "Gross", "a b", "x" * 40):              # nicht gemeldet oder kein Name
            r = _post(c, pfad, {"v": v, "name": name})
            assert r.status_code == 303 and "m=entschieden" in r.headers["location"], (pfad, name)
        assert _post(c, pfad, {"v": "0" * 16, "name": "standard"}).status_code == 303       # veraltete Seite
        assert _post(c, pfad, {"v": v, "name": "standard"}, csrf=False).status_code == 403
    _stimm_seite(a, namen=("standard",))                                       # eine Stimme: keine Auswahl
    assert _post(c, STIMME_SZENE, {"v": v3, "name": "standard"}).status_code == 303
    _stimm_seite(a, stand="fertig")
    assert _post(c, STIMME_WERK, {"v": vw, "name": "standard"}).status_code == 303
    assert not a.schreibend()


def test_stimmen_gemischt_hinweis(c, a):
    _vier(a)
    a.werk["szenen"][0].update({"stand": "fertig", "stimme": "eigene-b"})
    a.werk["szenen"][2]["stimme"] = "standard"
    t = _seite(c)
    assert "In diesem Video sprechen 2 Stimmen." in t
    assert "2 voices speak in this video." in c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    a.werk["szenen"][0]["stimme"] = "standard"
    assert "Stimmen." not in _seite(c)
    a.werk["szenen"][0].update({"stand": "clip_wartet", "stimme": "eigene-b"})    # nur fertige Szenen zaehlen
    assert "sprechen 2 Stimmen" not in _seite(c)


def test_stimme_fehlt_hinweis_nur_fuer_heute(c, a, monkeypatch):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    satz = "Die Stimme \u201aeigene-x\u2018 ist am Sprech-Rechner nicht eingetragen. Die Szene wartet."
    a.zaehler = {"hinweise": [{"key": "stimme_2026_12_15_eigene_x", "satz": satz}]}
    t = _seite(c)
    assert satz in t
    en = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert "The voice \u201ceigene-x\u201d is not set up on the speech computer. The scene waits." in en
    for zaehler in ({"hinweise": [{"key": "stimme_2026_12_14_eigene_x", "satz": satz}]},
                    {"hinweise": [{"key": "stimme_2026_12_15_eigene_y", "satz": satz}]},       # Name passt nicht
                    {"hinweise": [{"key": "stimme_2026_12_15_eigene_x", "satz": "<b>x</b>"}]},
                    {"hinweise": [{"key": "stimme_2026_12_15_eigene_x"}]},
                    {"hinweise": [{"key": "stimme_2026_12_15_x", "satz": satz.replace("eigene-x", "<b>")}]},
                    {"hinweise": "kaputt"}, {}):
        a.zaehler = zaehler
        assert "am Sprech-Rechner nicht eingetragen" not in _seite(c), zaehler
    a.zaehler = {"hinweise": [{"key": "stimme_2026_12_15_eigene_x", "satz": satz},
                              {"key": "stimme_2026_12_15_eigene_x", "satz": satz}]}
    assert _seite(c).count("am Sprech-Rechner nicht eingetragen") == 1


# --- Hinweise zur Stimme der Marke: setup_nicht_lesbar_<JJJJ_MM_TT> und stimme_konto_<JJJJ_MM_TT>_<kennung> -------
# Der Arbeiter schreibt sie mit seinem Satz; die Seite zeigt den gespeicherten Satz escaped, nur am selben Tag und nur,
# solange eine Szene in text_ok oder wird_erzeugt wartet (_vier: Szene 2 in text_ok).

KONTO_SATZ = "Die gewählte Stimme kennt der Sprech-Rechner gerade nicht <b>jetzt</b>. Das Video wartet."
SETUP_SATZ = "Die Video-Einstellungen lassen sich gerade nicht lesen & so. Das Video wartet."


def _hinweis_zeile(satz: str) -> str:
    return f'<p class="hinweis">{huelle.e(satz)}</p>'


def _mit_hinweisen(*hinweise: tuple[str, str], staende=("fertig", "text_ok")) -> dict:
    """Daten der Seite mit diesen Hinweisen; das Werk hat je Stand in `staende` eine Szene (Vorgabe: eine wartet)."""
    return {"werk": {"szenen": [{"nr": i, "stand": s} for i, s in enumerate(staende, 1)]},
            "werkbank": {"hinweise": [{"key": k, "satz": s} for k, s in hinweise]}}


def test_hinweis_konto_stimme_am_selben_tag_gezeigt(c, a, monkeypatch):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    _vier(a)
    d = _mit_hinweisen(("stimme_konto_2026_12_15_abcdefgh12", KONTO_SATZ))
    assert werkbank_pruefen.gespeicherte_hinweise(d) == [KONTO_SATZ]
    a.zaehler = d["werkbank"]
    t = _seite(c)
    assert _hinweis_zeile(KONTO_SATZ) in t and KONTO_SATZ not in t             # escaped, nie roh
    a.zaehler = _mit_hinweisen(("stimme_konto_2026_12_15_" + "a1" * 12, KONTO_SATZ))["werkbank"]   # 24 Zeichen
    assert _hinweis_zeile(KONTO_SATZ) in _seite(c)


def test_hinweis_konto_stimme_von_gestern_nicht_gezeigt(c, a, monkeypatch):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    _vier(a)
    for key in ("stimme_konto_2026_12_14_abcdefgh12", "stimme_konto_2026_12_16_abcdefgh12",
                "stimme_konto_2026_12_15_", "stimme_konto_2026_12_15_ABCDEFGH12", "stimme_konto_2026_12_15_abc-defgh",
                "stimme_konto_2026_12_15_" + "a" * 25, "stimme_konto_2026_12_15", "stimme_konto_abcdefgh12"):
        d = _mit_hinweisen((key, KONTO_SATZ))
        assert werkbank_pruefen.gespeicherte_hinweise(d) == [], key
        a.zaehler = d["werkbank"]
        assert _hinweis_zeile(KONTO_SATZ) not in _seite(c), key


def test_hinweis_setup_nicht_lesbar_am_selben_tag_gezeigt(c, a, monkeypatch):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    _vier(a)
    d = _mit_hinweisen(("setup_nicht_lesbar_2026_12_15", SETUP_SATZ))
    assert werkbank_pruefen.gespeicherte_hinweise(d) == [SETUP_SATZ]
    a.zaehler = d["werkbank"]
    t = _seite(c)
    assert _hinweis_zeile(SETUP_SATZ) in t and SETUP_SATZ not in t


def test_hinweis_setup_nicht_lesbar_von_gestern_nicht_gezeigt(c, a, monkeypatch):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    _vier(a)
    for key in ("setup_nicht_lesbar_2026_12_14", "setup_nicht_lesbar_2026_12_16", "setup_nicht_lesbar_2026_12_15x",
                "setup_nicht_lesbar", "setup_nicht_lesbar_2026_12"):
        d = _mit_hinweisen((key, SETUP_SATZ))
        assert werkbank_pruefen.gespeicherte_hinweise(d) == [], key
        a.zaehler = d["werkbank"]
        assert _hinweis_zeile(SETUP_SATZ) not in _seite(c), key


def test_hinweis_konto_stimme_zaehlt_nicht_als_fehlende_stimme(c, a, monkeypatch):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    _vier(a)
    d = _mit_hinweisen(("stimme_konto_2026_12_15_abcdefgh12", KONTO_SATZ))
    assert werkbank_pruefen.stimmen_fehlen_heute(d) == []
    a.zaehler = d["werkbank"]
    t = _seite(c)
    assert t.count(_hinweis_zeile(KONTO_SATZ)) == 1 and "am Sprech-Rechner nicht eingetragen" not in t
    # auch mit einem Satz in der Form der fehlenden Stimme passt der Schluessel nicht zu stimme_<Tag>_<Name>
    form = "Die Stimme \u201akonto\u2018 ist am Sprech-Rechner nicht eingetragen. Die Szene wartet."
    assert werkbank_pruefen.stimmen_fehlen_heute(_mit_hinweisen(("stimme_konto_2026_12_15_abcdefgh12", form))) == []


def test_gleicher_satz_zweier_konto_hinweise_nur_einmal(c, a, monkeypatch):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    _vier(a)
    d = _mit_hinweisen(("stimme_konto_2026_12_15_abcdefgh12", KONTO_SATZ),
                       ("stimme_konto_2026_12_15_zyxwvuts98", KONTO_SATZ))
    assert werkbank_pruefen.gespeicherte_hinweise(d) == [KONTO_SATZ]
    a.zaehler = d["werkbank"]
    assert _seite(c).count(_hinweis_zeile(KONTO_SATZ)) == 1


@pytest.mark.parametrize("key, satz", [("stimme_konto_2026_12_15_abcdefgh12", KONTO_SATZ),
                                       ("setup_nicht_lesbar_2026_12_15", SETUP_SATZ)])
def test_hinweis_konto_stimme_weg_wenn_keine_szene_mehr_wartet(c, a, monkeypatch, key, satz):
    """Hat keine Szene mehr text_ok oder wird_erzeugt (alle mit Clip, fertig oder aufgegeben), ist die Ursache weg:
    der Hinweis von heute steht nicht mehr da, auch nicht in einem fertigen Video."""
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    for staende in (("clip_wartet", "fertig"), ("fertig", "fertig"), ("clip_wartet", "geplant", "text_wartet"), ()):
        assert werkbank_pruefen.gespeicherte_hinweise(_mit_hinweisen((key, satz), staende=staende)) == [], staende
    _vier(a)
    a.werk["szenen"][1]["stand"] = "clip_wartet"                         # die wartende Szene hat jetzt einen Clip
    a.zaehler = _mit_hinweisen((key, satz))["werkbank"]
    assert _hinweis_zeile(satz) not in _seite(c)


@pytest.mark.parametrize("key, satz", [("stimme_konto_2026_12_15_abcdefgh12", KONTO_SATZ),
                                       ("setup_nicht_lesbar_2026_12_15", SETUP_SATZ)])
@pytest.mark.parametrize("wartet", ["text_ok", "wird_erzeugt"])
def test_hinweis_konto_stimme_bleibt_solange_eine_szene_wartet(c, a, monkeypatch, key, satz, wartet):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    d = _mit_hinweisen((key, satz), staende=("fertig", "clip_wartet", wartet))
    assert werkbank_pruefen.gespeicherte_hinweise(d) == [satz]
    a.werk["szenen"][1].update({"stand": wartet, "aufgegeben": None})    # sonst keine wartende Szene im Werk
    a.zaehler = d["werkbank"]
    assert _hinweis_zeile(satz) in _seite(c)


# Video-Setup-Anschluss, Teil 2: ordner_nicht_zugeteilt_<JJJJ_MM_TT> (mit Schalter und nie zugeteilten Ordnern wartet
# das Werk vor Texten und Sprechen): am selben Tag, solange das Werk noch Texte oder Ton braucht (eine Szene in
# geplant, text_ok oder wird_erzeugt, oder noch keine Szene, wie ein Reel vor der Kurzform).
ORDNER_SATZ = "Der Marke sind noch keine Ordner <b>zugeteilt</b>. Das Video wartet."


def test_hinweis_ordner_nicht_zugeteilt_am_selben_tag_gezeigt(c, a, monkeypatch):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    _vier(a)
    d = _mit_hinweisen(("ordner_nicht_zugeteilt_2026_12_15", ORDNER_SATZ))
    assert werkbank_pruefen.gespeicherte_hinweise(d) == [ORDNER_SATZ]
    a.zaehler = d["werkbank"]
    t = _seite(c)
    assert _hinweis_zeile(ORDNER_SATZ) in t and ORDNER_SATZ not in t             # escaped, nie roh


@pytest.mark.parametrize("staende", [("fertig", "text_ok"), ("geplant",), ("clip_wartet", "wird_erzeugt"), ()])
def test_hinweis_ordner_gilt_solange_texte_oder_ton_fehlen(monkeypatch, staende):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    d = _mit_hinweisen(("ordner_nicht_zugeteilt_2026_12_15", ORDNER_SATZ), staende=staende)
    assert werkbank_pruefen.gespeicherte_hinweise(d) == [ORDNER_SATZ]


@pytest.mark.parametrize("staende", [("clip_wartet", "fertig"), ("fertig",), ("text_wartet",)])
def test_hinweis_ordner_weg_wenn_nichts_mehr_zu_schreiben_oder_sprechen(monkeypatch, staende):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    d = _mit_hinweisen(("ordner_nicht_zugeteilt_2026_12_15", ORDNER_SATZ), staende=staende)
    assert werkbank_pruefen.gespeicherte_hinweise(d) == []


def test_hinweis_ordner_von_gestern_nicht_gezeigt(monkeypatch):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    for key in ("ordner_nicht_zugeteilt_2026_12_14", "ordner_nicht_zugeteilt_2026_12_15x", "ordner_nicht_zugeteilt",
                "ordner_nicht_zugeteilt_2026_12", "ordner_2026_12_15"):
        assert werkbank_pruefen.gespeicherte_hinweise(_mit_hinweisen((key, ORDNER_SATZ))) == [], key


def test_hinweis_nur_lokal_gilt_auch_ohne_wartende_szene(monkeypatch):
    """stimme_nur_lokal behaelt sein Verhalten: nur am selben Tag, gleich in welchem Stand die Szenen sind."""
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    satz = "Die Werkbank soll nur lokal sprechen."
    d = _mit_hinweisen(("stimme_nur_lokal_2026_12_15", satz), staende=("fertig",))
    assert werkbank_pruefen.gespeicherte_hinweise(d) == [satz]


# --- Hinweise zur Figur einer Person und zur Lippen-Bewegung (Plan 2026-12-24-avatar-lippen) ----------------------
# Der Arbeiter schreibt sie mit seinem Satz; die Seite zeigt den gespeicherten Satz escaped. Warten (lippen_wartet,
# person_nicht_bereit): wie setup_nicht_lesbar am selben Tag und solange eine Szene wartet. Eine Szene ohne Lippen
# oder ohne Figur (lippen_ausgefallen, lippen_gekappt, figur_nicht_bereit): wie stimme_nur_lokal am selben Tag. Eine
# widerrufene oder nicht pruefbare Person im Video (person_widerrufen_f<n>, person_ungeprueft_f<n>): solange das
# Video die Fassung n ist.

LIPPEN_SATZ = "Die Lippen-Bewegung läuft gerade nicht <i>jetzt</i>. Das Video wartet."
FIGUR_SATZ = "Die Figur ließ sich nicht holen & so."
WIDERRUF_SATZ = "Dieses Video zeigt eine Person, deren Einwilligung widerrufen ist <b>!</b>."

WARTEN_KEYS = ("lippen_wartet_2026_12_15", "person_nicht_bereit_2026_12_15", "figur_fehlt_2026_12_15")   # figur_fehlt: Teil 4
SZENEN_KEYS = ("lippen_ausgefallen_2026_12_15", "lippen_gekappt_2026_12_15", "figur_nicht_bereit_2026_12_15")
SZENE_WARTET_STAENDE = ("text_ok", "wird_erzeugt")


def _mit_video(fassung, *hinweise, staende=("fertig",)) -> dict:
    d = _mit_hinweisen(*hinweise, staende=staende)
    d["werk"]["video_fassung"] = fassung
    return d


@pytest.mark.parametrize("key", WARTEN_KEYS + SZENEN_KEYS)
def test_hinweis_person_und_lippen_am_selben_tag_gezeigt(c, a, monkeypatch, key):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    _vier(a)                                                     # Szene 2 wartet in text_ok
    d = _mit_hinweisen((key, LIPPEN_SATZ))
    assert werkbank_pruefen.gespeicherte_hinweise(d) == [LIPPEN_SATZ]
    a.zaehler = d["werkbank"]
    t = _seite(c)
    assert _hinweis_zeile(LIPPEN_SATZ) in t and LIPPEN_SATZ not in t           # escaped, nie roh


@pytest.mark.parametrize("key", WARTEN_KEYS + SZENEN_KEYS)
def test_hinweis_person_und_lippen_von_gestern_nicht_gezeigt(monkeypatch, key):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    for anders in (key.replace("2026_12_15", "2026_12_14"), key + "x", key[:-3], key.rsplit("_", 3)[0]):
        assert werkbank_pruefen.gespeicherte_hinweise(_mit_hinweisen((anders, LIPPEN_SATZ))) == [], anders


@pytest.mark.parametrize("key", WARTEN_KEYS)
def test_hinweis_warten_auf_person_weg_wenn_keine_szene_mehr_wartet(monkeypatch, key):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    for staende in (("clip_wartet", "fertig"), ("fertig",), ()):
        assert werkbank_pruefen.gespeicherte_hinweise(_mit_hinweisen((key, LIPPEN_SATZ), staende=staende)) == []
    for wartet in SZENE_WARTET_STAENDE:
        d = _mit_hinweisen((key, LIPPEN_SATZ), staende=("fertig", wartet))
        assert werkbank_pruefen.gespeicherte_hinweise(d) == [LIPPEN_SATZ]


@pytest.mark.parametrize("key", SZENEN_KEYS)
def test_hinweis_szene_ohne_lippen_gilt_auch_im_fertigen_video(monkeypatch, key):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    d = _mit_hinweisen((key, FIGUR_SATZ), staende=("fertig", "fertig"))
    assert werkbank_pruefen.gespeicherte_hinweise(d) == [FIGUR_SATZ]


@pytest.mark.parametrize("art", ["widerrufen", "ungeprueft"])
def test_hinweis_person_im_video_gilt_fuer_diese_fassung(c, a, art):
    _rohvideo(a)                                                 # Video der Fassung 2
    a.zaehler = _mit_video(2, (f"person_{art}_f2", WIDERRUF_SATZ))["werkbank"]
    t = _seite(c)
    assert _hinweis_zeile(WIDERRUF_SATZ) in t and WIDERRUF_SATZ not in t
    assert werkbank_pruefen.gespeicherte_hinweise(_mit_video(2, (f"person_{art}_f2", WIDERRUF_SATZ))) == [
        WIDERRUF_SATZ]
    for fassung in (0, 1, 3, None, "2"):                         # noch nicht gemeldet oder eine andere Fassung
        d = _mit_video(fassung, (f"person_{art}_f2", WIDERRUF_SATZ))
        assert werkbank_pruefen.gespeicherte_hinweise(d) == [], fassung
    for key in (f"person_{art}_f", f"person_{art}_2", f"person_{art}_f2x", f"person_{art}", f"person_{art}_f-2"):
        assert werkbank_pruefen.gespeicherte_hinweise(_mit_video(2, (key, WIDERRUF_SATZ))) == [], key


def test_unbekannter_schluessel_bleibt_unsichtbar(c, a, monkeypatch):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    _vier(a)
    for key in ("lippen_2026_12_15", "person_2026_12_15", "figur_2026_12_15", "lippen_wartet_x_2026_12_15",
                "unbekannt_2026_12_15", "person_geloescht_f2"):
        d = _mit_video(2, (key, LIPPEN_SATZ), staende=("fertig", "text_ok"))
        assert werkbank_pruefen.gespeicherte_hinweise(d) == [], key
        a.zaehler = d["werkbank"]
        assert _hinweis_zeile(LIPPEN_SATZ) not in _seite(c), key


def test_stimme_skript_schickt_einmal():
    skript = werkbank_pruefen.SKRIPT_DATEI.read_text(encoding="utf-8")
    teil = skript[skript.index("function einmalSenden"):]
    assert "form[id^='wb-stimme']" in teil[:teil.index("forEach")]


def test_daten_stimme_bis_zur_funktion(monkeypatch):
    """Werk und Szene: eigene Pult-Routen, eigene SQL-Funktionen (116); Mandant, nicht nach dem Senden, nur gemeldete
    Namen; false -> abgelehnt. Nie video_szene_ton_neu."""
    monkeypatch.setenv(daten.PULT_ENV, "pult")
    monkeypatch.setattr(werkbank_api, "_stimmen", {"namen": ("eigene-b", "standard")})
    sid = "cccccccc-3333-4333-8333-333333333333"
    sql, gepruefte = [], []
    monkeypatch.setattr(werkbank_api, "_pult_werk", lambda a_, m: gepruefte.append(("mandant", a_, m)) or {"mandant": m})
    monkeypatch.setattr(werkbank_api, "_szene_id", lambda a_, nr: sid)
    monkeypatch.setattr(werkbank_api, "_gesendet", lambda a_: gepruefte.append(("gesendet", a_)) or False)
    monkeypatch.setattr(werkbank_api, "_schreiben", lambda f: sql.append(f()) or {"ok": True})
    assert daten.werk_stimme("alpha", AID, "eigene-b") is True
    assert daten.werk_stimme("alpha", AID, None) is True
    assert daten.werk_szene_stimme("alpha", AID, 3, "standard") is True
    assert sql == [f"SELECT marketing.video_werk_stimme_setzen('{AID}'::uuid, 'eigene-b') AS ok",
                   f"SELECT marketing.video_werk_stimme_setzen('{AID}'::uuid, NULL) AS ok",
                   f"SELECT marketing.video_szene_stimme_setzen('{sid}'::uuid, 'standard') AS ok"]
    assert gepruefte[:2] == [("mandant", AID, "alpha"), ("gesendet", AID)]
    with pytest.raises(daten.DatenFehler) as f:
        daten.werk_stimme("alpha", AID, "unbekannt")
    assert f.value.art == "abgelehnt" and len(sql) == 3
    monkeypatch.setattr(werkbank_api, "_schreiben", lambda f: {"ok": False})
    with pytest.raises(daten.DatenFehler) as f:
        daten.werk_szene_stimme("alpha", AID, 3, "standard")
    assert f.value.art == "abgelehnt"
