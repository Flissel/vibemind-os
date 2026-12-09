"""Marketing-Oberflaeche, lange Videos (08.12.): eine Pruefseite je Video mit Leiste, Player, Szenenliste und einem
Formular fuer alle Urteile, dazu die Abgabe (einmal abgeben, Wuensche speichern). Ohne Datenbank: daten.* sind die
Attrappen aus test_oberflaeche_werkbank. Alle Firmen, Videos und Texte sind erfunden; ausgeloest oder versendet wird
nichts."""
from __future__ import annotations

import re

import pytest
from fastapi import HTTPException

from spaces.marketing.api import medienablage
from spaces.marketing.api import werkbank as werkbank_api
from spaces.marketing.api.oberflaeche import bestellen, daten, huelle, werkbank_abgabe, werkbank_pruefen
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
    assert 'name="u-1" value="passt"' in t and 'name="w-1"' in t and "noch kein Clip" in t


def test_seite_fremd_oder_kaputt(c, a):
    a.fehler["werk"] = daten.DatenFehler("abgelehnt", "Unbekannter Auftrag")
    assert _get(c, f"/oberflaeche/werkbank/{FREMD}").status_code == 422
    assert _get(c, "/oberflaeche/werkbank/kein-auftrag").status_code == 422
    assert ("werk", "alpha", "kein-auftrag") not in a.aufrufe


def test_gliederung_quellen_und_aufgegebene_szene(c, a):
    t = _seite(c)
    assert "Warum Sauerteig" in t and "Eine Zahl zur Ruhezeit" in t and "Backbuch · S. 12" in t
    assert "Passt die Gliederung?" in t and "Zweimal durchgefallen." in t and "braucht deinen Wunsch" in t
    assert "Als Nächstes wartet auf dich: Gliederung." in t


def test_szene_inhalte_in_der_liste(c, a):
    a.werk["szenen"][0] = dict(SZENE)
    li = _li(_seite(c), 1)
    assert "Clip wartet auf dich" in li and "Länge 0:42" in li and 'data-dauer="42.0"' in li
    assert 'class="clip-verweis" href="/oberflaeche/medien/wb-aaaaaaaa-s01-f1.mp4?' in li
    assert "Der Teig ruht zwölf Stunden." in li and "12 Stunden Ruhe" in li and "Quelle: Backbuch" in li
    assert "Bild 1: <b>Zahl</b> – 12 · Stunden Ruhe" in li and "Blende" in li
    assert "etwas ruhiger sprechen" in li and "Passt der Clip?" in li and "Einstieg" in li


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
    assert "Clips entstehen nach deinem Ja zu den Texten." in t and "noch kein Clip" not in t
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


def test_platzhalter_aufgegeben_wartet_auf_deinen_wunsch(c, a):
    a.werk.update({"gliederung_stand": "geplant", "gliederung_aufgegeben": "Zu wenig Quellen.", "szenen": []})
    t = _seite(c)
    assert "Die Gliederung braucht deinen Wunsch." in t and "wird vorbereitet" not in t
    assert "Als Nächstes wartet auf dich: Gliederung." in t
    a.werk.update({"gliederung_stand": "text_ok", "szenen": [
        {"nr": 1, "stand": "geplant", "aufgegeben": "Zweimal durchgefallen."}, {"nr": 2, "stand": "text_ok"}]})
    t = _seite(c)
    assert "Eine Szene braucht deinen Wunsch." in t and "Die ersten Clips entstehen" not in t
    assert "Als Nächstes wartet auf dich: Texte." in t


def test_leiste_satz_auf_der_seite(c, a):
    t = _seite(c)
    leiste = t[t.index('<ol class="ablauf"'):]
    leiste = leiste[:leiste.index("</ol>")]
    assert leiste.count("<li ") == 4 and '<li class="wartet"' in leiste and '<li class="spaeter"' in leiste
    a.werk.update({"gliederung_stand": "text_ok", "szenen": [{"nr": 1, "stand": "text_ok"}]})
    assert "Gerade in Arbeit: Clips." in _seite(c)


def test_bedienung_je_stand():
    b, erlaubt = werkbank_pruefen.bedienung, werkbank_pruefen.selbst_erlaubt
    assert b({"stand": "text_wartet"}, KENNUNG) == "urteil" and b({"stand": "clip_wartet"}, KENNUNG) == "urteil"
    assert b({"stand": "text_wartet"}, None) == "" and b({"stand": "clip_wartet"}, "kaputt") == ""
    assert b({"stand": "fertig"}, None) == "oeffnen"
    assert b({"stand": "geplant", "aufgegeben": "Zweimal durchgefallen."}, None) == "neu"
    assert b({"stand": "geplant", "aufgegeben": "  "}, None) == "" and b({"stand": "geplant"}, KENNUNG) == ""
    assert b({"stand": "text_ok"}, KENNUNG) == "" and b({"stand": "wird_erzeugt"}, None) == ""
    nach_106 = {"text_selbst_fassung": None}
    for stand in ("text_wartet", "text_ok", "clip_wartet", "fertig"):
        assert erlaubt({"stand": stand, "sprechtext": "Der Teig ruht.", **nach_106}), stand
    for stand in ("geplant", "wird_erzeugt"):
        assert not erlaubt({"stand": stand, "sprechtext": "Der Teig ruht.", **nach_106}), stand
    assert not erlaubt({"stand": "text_ok", "sprechtext": "  ", **nach_106})
    assert not erlaubt({"stand": "fertig", **nach_106})
    # A5: ohne den Schluessel (Code vor Migration 106) gibt es keinen eigenen Text
    assert not erlaubt({"stand": "text_ok", "sprechtext": "Der Teig ruht."})


def test_knoepfe_je_stand(c, an):
    t = _seite(c)
    drei, zwei = _li(t, 3), _li(t, 2)
    assert "Nochmal versuchen" in drei and 'form="wb-nochmal-3"' in drei and "Clip zu kurz" in drei
    assert 'name="u-3" value="nochmal"' in drei and "Szene wieder öffnen" in drei and 'value="passt"' not in drei
    assert "freiwillig" in drei and "Ohne Wunsch entsteht nur der Clip neu, der Text bleibt." in drei
    assert "Ohne Wunsch entsteht" not in zwei
    assert "Zweimal durchgefallen." in zwei and "Nochmal schreiben" in zwei
    assert 'name="u-2" value="nochmal"' in zwei and 'value="passt"' not in zwei and 'name="w-2"' in zwei
    form = t[t.index('<form id="wb-abgabe"'):]
    form = form[:form.index("</form>") + len("</form>")]
    assert "<form" not in form[1:] and f'method="post" action="/oberflaeche/werkbank/{AID}/abgabe"' in form
    assert f'<form id="wb-nochmal-3" method="post" action="/oberflaeche/werkbank/{AID}/szene/3/nochmal">' in t
    assert t.index('id="wb-nochmal-3"') > t.index('id="wb-abgabe"') + len(form)
    assert 'name="csrf"' in form


def test_felder_je_szene(c, a):
    a.werk["szenen"][0].update({"sprechtext": "Der Teig ruht.", "fassung": 3, "wunsch": "ruhiger",
                                "text_selbst_fassung": None})
    t = _seite(c)
    eins, zwei = _li(t, 1), _li(t, 2)
    assert 'name="u-1" value="offen" checked' in eins and 'name="u-1" value="nochmal"' in eins
    assert '<textarea name="w-1" maxlength="2000"' in eins and ">ruhiger</textarea>" in eins
    assert '<input type="hidden" name="f-1" value="3">' in eins
    v1 = werkbank_pruefen.szene_marke(a.werk["szenen"][0], KENNUNG)
    assert re.fullmatch("[0-9a-f]{16}", v1) and f'<input type="hidden" name="v-1" value="{v1}">' in eins
    selbst = eins[eins.index('<details class="selbst">'):]
    assert '<textarea name="t-1" maxlength="4000"' in selbst and ">Der Teig ruht.</textarea>" in selbst
    h1 = werkbank_pruefen.text_marke("Der Teig ruht.")
    assert f'<input type="hidden" name="h-1" value="{h1}">' in selbst
    assert "Mit eigenem Text wird ein Wunsch nur vermerkt, nicht ausgeführt." in selbst
    assert 'name="t-2"' not in zwei and 'name="h-2"' not in zwei and 'name="v-2"' in zwei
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


def test_schalter_aus_abgeben_gesperrt_wuensche_frei(c, a, monkeypatch):
    t = _seite(c)
    fuss = t[t.index('<div class="abgabe-fuss">'):]
    assert '<button type="submit" name="weg" value="abgabe" disabled>Abgeben</button>' in fuss
    assert "Abnehmen ist ausgeschaltet" in fuss
    assert (f'<button type="submit" formaction="/oberflaeche/werkbank/{AID}/wuensche" class="leise">'
            "Wünsche speichern</button>") in fuss
    assert 'form="wb-nochmal-3" class="leise" disabled' in t
    monkeypatch.setenv(bestellen.SCHALTER_ENV, "an")
    t = _seite(c)
    assert '<button type="submit" name="weg" value="abgabe">Abgeben</button>' in t
    assert "Abnehmen ist ausgeschaltet" not in t and 'form="wb-nochmal-3" class="leise">' in t


def test_enter_loest_nie_abgeben_aus(c, an):
    """Enter in einem Feld schickt das Formular mit seinem ersten Absendeknopf: das muss "Wuensche speichern" sein."""
    t = _seite(c)
    form = t[t.index('<form id="wb-abgabe"'):]
    form = form[:form.index("</form>")]
    knoepfe = [b for b in re.findall(r"<button\b[^>]*>", form) if 'type="submit"' in b and " form=" not in b]
    assert len(knoepfe) == 2
    assert f'formaction="/oberflaeche/werkbank/{AID}/wuensche"' in knoepfe[0] and 'value="abgabe"' in knoepfe[1]
    assert ".pruefen .abgabe-fuss .knoepfe button[value=abgabe] { order: -1; }" in huelle.STIL


def test_meldung_steht_in_der_szene(c, an):
    r = _post(c, f"/oberflaeche/werkbank/{AID}/szene/3/nochmal",
              {"v": werkbank_pruefen.szene_marke(an.werk["szenen"][2], None)})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=versucht&s=3#szene-3"
    t = _get(c, r.headers["location"].split("#", 1)[0]).text
    li = _li(t, 3)
    assert li.split(">", 1)[1].startswith('<p class="meldung">Die Szene wird noch einmal versucht.</p>')
    assert t.count("Die Szene wird noch einmal versucht.") == 1 and 'class="erfolg"' not in t
    for s in ("9", "abc", "0003", ""):
        t = _get(c, f"/oberflaeche/werkbank/{AID}?m=versucht&s={s}").text
        assert '<p class="erfolg">Die Szene wird noch einmal versucht.</p>' in t and 'class="meldung"' not in t, s
    assert 'class="meldung"' not in _get(c, f"/oberflaeche/werkbank/{AID}?m=unsinn&s=3").text
    r = _post(c, f"/oberflaeche/werkbank/{AID}/neu-bauen", {"v": werkbank_pruefen.video_marke(an.werk)})
    assert r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=neu_bauen"


def _zaehlung(c) -> dict[str, str]:
    zaehlung = _seite(c).split('<p class="zaehlung"', 1)[1].split("</p>", 1)[0]
    return dict(re.findall(r'<span data-zahl="(\w+)">(\d+)</span>', zaehlung))


def test_zaehlung_anfangswerte(c, a):
    """Noch offen zaehlt nur, was auf dich wartet (Gliederung, Szene 1, aufgegebene Szene 2); die fertige Szene 3
    steht auf "So lassen" und zaehlt nirgends."""
    assert _zaehlung(c) == {"passt": "0", "nochmal": "0", "selbst": "0", "offen": "3"}
    t = _seite(c)
    assert '<fieldset class="urteil" data-art="oeffnen">' in _li(t, 3)
    assert '<fieldset class="urteil" data-art="neu">' in _li(t, 2)
    assert '<fieldset class="urteil" data-art="urteil">' in _li(t, 1)


def test_zaehlung_fertiges_video_nichts_offen(c, a):
    a.werk.update({"gliederung_stand": "text_ok", "alle_fertig": True})
    for s in a.werk["szenen"]:
        s.update({"stand": "fertig", "aufgegeben": None})
    a.kennungen, a.kennung = {}, None
    assert _zaehlung(c) == {"passt": "0", "nochmal": "0", "selbst": "0", "offen": "0"}
    _vier(a)                                   # gemischt: drei warten, die fertige Szene 3 nicht
    assert _zaehlung(c) == {"passt": "0", "nochmal": "0", "selbst": "0", "offen": "3"}


def test_gliederung_als_erster_abschnitt(c, a):
    t = _seite(c)
    assert '<details class="gliederung" id="gliederung" open>' in t
    assert t.index('id="gliederung"') < t.index('<ol class="szenen">') < t.index('id="szene-1"')
    assert t.index('id="wb-abgabe"') < t.index('id="gliederung"')
    assert 'name="u-g" value="passt"' in t and 'name="w-g"' in t
    a.werk["gliederung_stand"] = "text_ok"
    t = _seite(c)
    assert '<details class="gliederung" id="gliederung">' in t and 'name="u-g"' not in t
    a.werk.update({"gliederung_stand": "geplant", "gliederung_aufgegeben": "Zu wenig Quellen."})
    t = _seite(c)
    assert "Zu wenig Quellen." in t and 'name="u-g" value="nochmal"' in t and 'name="u-g" value="passt"' not in t
    a.werk["gliederung_stand"] = "text_wartet"
    a.kennung = None
    assert 'name="u-g"' not in _seite(c)


def test_uebergaenge_warten_hinweis(c, a, monkeypatch):
    monkeypatch.setattr(daten, "werk", lambda m, aid: {"werk": a.werk, "gliederung_kennung": KENNUNG,
                                                       "kennungen": {}, "werkbank": {"hf_wartet": 2}})
    assert "2 Übergänge warten in Sales auf deine Freigabe." in _seite(c)
    monkeypatch.setattr(daten, "werk", lambda m, aid: {"werk": a.werk, "werkbank": {"hf_wartet": 0}})
    assert "Übergänge warten" not in _seite(c)


def test_alles_maskiert(c, a):
    a.werk["szenen"][0].update({"kurz": '<b>"Kopf"</b>', "sprechtext": '<b>Fett</b> "Zitat"', "wunsch": "<b>w</b>",
                                "stufe": "<i>Stufe</i>", "text_selbst_fassung": None})
    a.werk["szenen"][1]["aufgegeben"] = "<i>weg</i>"
    a.werk["szenen"][2]["fehler"] = "<u>kurz</u>"
    a.werk.update({"gliederung_stand": "geplant", "gliederung_aufgegeben": "<s>dünn</s>"})
    t = _seite(c)
    assert '<b>"Kopf"' not in t and "<b>Fett" not in t and "<b>w</b>" not in t and "<i>Stufe" not in t
    assert "&lt;b&gt;&quot;Kopf&quot;&lt;/b&gt;" in t and "&lt;b&gt;Fett&lt;/b&gt; &quot;Zitat&quot;" in t
    assert "&lt;b&gt;w&lt;/b&gt;" in t and "&lt;i&gt;Stufe&lt;/i&gt;" in t
    assert "<i>weg" not in t and "&lt;i&gt;weg&lt;/i&gt;" in t
    assert "<u>kurz" not in t and "&lt;u&gt;kurz&lt;/u&gt;" in t
    assert "<s>dünn" not in t and "&lt;s&gt;dünn&lt;/s&gt;" in t
    assert '<textarea name="t-1" maxlength="4000" rows="6">&lt;b&gt;Fett&lt;/b&gt; &quot;Zitat&quot;</textarea>' in t


def test_csp_skript_ohne_abrufe(c, a):
    kopf = _get(c, f"/oberflaeche/werkbank/{AID}").headers["content-security-policy"]
    assert kopf == huelle.CSP + "; script-src 'self'; connect-src 'self'"


def test_skript_am_ende(c, a):
    t = _seite(c)
    assert t.count("<script") == 3
    assert '<script src="/oberflaeche/werkbank/pruefen.js" defer></script>' in t
    assert t.index("<script") > t.index('<div class="abgabe-fuss">')


def test_keine_inline_stile_oder_skripte(c, a):
    for t in (_seite(c), c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text):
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
    assert ">Hand in</button>" in t and ">Save wishes</button>" in t and "Next up for you: Outline." in t
    assert "Outline" in t and "Texts" in t and "Finished video" in t and "Looks good" in t
    assert "no clip yet" in t and "Reviewing is switched off" in t and "Abgeben" not in t


# --- Abgabe und Wuensche speichern ----------------------------------------------------------------------

ABGABE = f"/oberflaeche/werkbank/{AID}/abgabe"
WUENSCHE = f"/oberflaeche/werkbank/{AID}/wuensche"
K2, K4, KG = "wb-bbbbbbbbbb", "wb-dddddddddd", "wb-gggggggggg"


def _vier(a):
    """Vier Szenen in verschiedenen Staenden; die Gliederung ist schon abgenommen. text_selbst_fassung: die Daten
    kommen nach Migration 106 (sonst gibt es keinen eigenen Text)."""
    a.werk.update({"gliederung_stand": "text_ok", "szenen": [
        {"nr": 1, "stand": "clip_wartet", "fassung": 2, "sprechtext": "Alt eins.", "clip_datei": CLIP},
        {"nr": 2, "stand": "text_wartet", "fassung": 1, "sprechtext": "Alt zwei."},
        {"nr": 3, "stand": "fertig", "fassung": 4, "sprechtext": "Alt drei."},
        {"nr": 4, "stand": "text_wartet", "fassung": 1, "sprechtext": "Alt vier."}]})
    for s in a.werk["szenen"]:
        s["text_selbst_fassung"] = None
    a.kennungen = {"1": KENNUNG, "2": K2, "4": K4}
    a.kennung = KG


def _marken(a) -> dict:
    """Die Marken, die die Seite beim jetzigen Stand zeigt (v- je Szene und Gliederung, h- je Text): so sieht eine
    Abgabe von einer frisch geladenen Seite aus. Vor einer Aenderung gerufen, ist es eine veraltete Seite."""
    p = werkbank_pruefen
    marken = {"v-g": p.gliederung_marke(a.werk, a.kennung), "ws-g": p.text_marke(a.werk.get("gliederung_wunsch"))}
    for s in a.werk["szenen"]:
        marken[f"v-{s['nr']}"] = p.szene_marke(s, a.kennungen.get(str(s["nr"])))
        marken[f"h-{s['nr']}"] = p.text_marke(s.get("sprechtext") or "")
        marken[f"ws-{s['nr']}"] = p.text_marke(s.get("wunsch") or "")
    return marken


def test_abgabe_schickt_je_szene_eine_handlung(c, an):
    an.werk["szenen"] = [
        {"nr": 1, "stand": "clip_wartet", "fassung": 2, "sprechtext": "Alt eins.", "clip_datei": CLIP},
        {"nr": 2, "stand": "text_wartet", "fassung": 1, "sprechtext": "Alt zwei."},
        {"nr": 3, "stand": "fertig", "fassung": 4, "sprechtext": "Alt drei."},
        {"nr": 4, "stand": "text_wartet", "fassung": 1, "sprechtext": "Alt vier."}]
    for s in an.werk["szenen"]:
        s["text_selbst_fassung"] = None
    an.kennungen = {"1": KENNUNG, "2": "wb-bbbbbbbbbb", "4": "wb-dddddddddd"}
    r = _post(c, f"/oberflaeche/werkbank/{AID}/abgabe", {
        **_marken(an), "u-1": "passt", "w-1": "", "f-1": "2", "t-1": "Alt eins.\r\n",
        "u-2": "nochmal", "w-2": "kürzer", "f-2": "1", "t-2": "Alt zwei.",
        "u-3": "offen", "w-3": "", "f-3": "4", "t-3": "Neu drei.",
        "u-4": "offen", "w-4": "später ansehen", "f-4": "1", "t-4": "Alt vier."})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=abgabe&n=4"
    assert an.von("werk_urteil") == [("alpha", KENNUNG, "passt", ""), ("alpha", "wb-bbbbbbbbbb", "nochmal", "kürzer")]
    assert an.von("werk_text_selbst") == [("alpha", AID, 3, "Neu drei.", 4)]
    assert an.von("werk_wunsch") == [("alpha", "wb-dddddddddd", "später ansehen")]


def test_abgabe_eigener_text_hat_vorrang_der_wunsch_wird_vermerkt(c, an):
    """Eigener Text statt "Nochmal"; der Wunsch daneben wird zuerst gespeichert (106 legt ihn in die Historie)."""
    _vier(an)
    r = _post(c, ABGABE, {**_marken(an), "u-1": "nochmal", "w-1": "ruhiger", "f-1": "2",
                          "t-1": "Eigener Text eins.\r\nZeile zwei.", "u-2": "offen", "w-2": "", "f-2": "1",
                          "t-2": "Alt zwei."})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=abgabe&n=1"
    assert [x[0] for x in an.aufrufe if x[0].startswith("werk_")] == ["werk_wunsch", "werk_text_selbst"]
    assert an.von("werk_wunsch") == [("alpha", KENNUNG, "ruhiger")]
    assert an.von("werk_text_selbst") == [("alpha", AID, 1, "Eigener Text eins.\nZeile zwei.", 2)]
    assert an.schreibend() == {"werk_wunsch", "werk_text_selbst"}


def test_abgabe_schalter_aus_422_nichts_gerufen(c, a):
    _vier(a)
    r = _post(c, ABGABE, {"u-1": "passt", "f-1": "2", "u-3": "offen", "f-3": "4", "t-3": "Neu drei.",
                          "u-4": "offen", "w-4": "später", "f-4": "1"})
    assert r.status_code == 422 and "Kosten-Schalter" in r.text
    assert not a.schreibend() and "werk" not in {x[0] for x in a.aufrufe}


def test_abgabe_eine_abgelehnt_rest_geht_wunsch_bleibt_lesbar(c, an):
    _vier(an)
    an.fehler["werk_text_selbst"] = daten.DatenFehler("abgelehnt", "Der Text kann gerade nicht geändert werden")
    werte = {**_marken(an), "u-1": "nochmal", "w-1": "<b>ruhiger</b>", "f-1": "2", "t-1": "Mein <i>eins</i>.",
             "u-2": "passt", "f-2": "1", "t-2": "Alt zwei.",
             "u-4": "offen", "w-4": "später ansehen", "f-4": "1"}
    r = _post(c, ABGABE, werte)
    assert r.status_code == 409
    assert an.von("werk_text_selbst") == [("alpha", AID, 1, "Mein <i>eins</i>.", 2)]
    assert an.von("werk_urteil") == [("alpha", K2, "passt", "")]
    assert an.von("werk_wunsch") == [("alpha", KENNUNG, "<b>ruhiger</b>"), ("alpha", K4, "später ansehen")]
    t = r.text
    assert "2 abgegeben." in t and "<h2>Szene 1</h2>" in t and "<h2>Szene 2</h2>" not in t and "Seite neu laden" in t
    assert "<textarea readonly" in t and ">&lt;b&gt;ruhiger&lt;/b&gt;</textarea>" in t
    assert ">Mein &lt;i&gt;eins&lt;/i&gt;.</textarea>" in t and "<b>ruhiger" not in t and "<i>eins" not in t
    assert f'href="/oberflaeche/werkbank/{AID}"' in t and "Inzwischen anders entschieden" in t
    an.aufrufe.clear()
    r = c.post(ABGABE, headers={**H, **EN}, data={"csrf": huelle.csrf_marke(), **werte}, follow_redirects=False)
    assert r.status_code == 409 and "2 handed in." in r.text and "<h2>Scene 1</h2>" in r.text
    assert "Reload page" in r.text and ">&lt;b&gt;ruhiger&lt;/b&gt;</textarea>" in r.text


def test_abgabe_alte_fassung_zaehlt_als_geaendert_ohne_aufruf(c, an):
    _vier(an)
    marken = _marken(an)                          # die Seite von vorher
    an.werk["szenen"][0]["fassung"] = 3          # inzwischen neu geschrieben
    an.werk["szenen"][1]["stand"] = "text_ok"     # inzwischen abgenommen: Passt passt nicht mehr
    an.werk["szenen"][2]["fassung"] = 5           # der eigene Text bezog sich auf die alte Fassung
    an.kennungen = {"1": KENNUNG, "4": K4}
    r = _post(c, ABGABE, {**marken, "u-1": "passt", "w-1": "lauter", "f-1": "2", "t-1": "Alt eins.",
                          "u-2": "passt", "f-2": "1",
                          "u-3": "offen", "f-3": "4", "t-3": "Neu drei.",
                          "u-4": "offen", "w-4": "später", "f-4": "1"})
    assert r.status_code == 409
    assert an.schreibend() == {"werk_wunsch"} and an.von("werk_wunsch") == [("alpha", K4, "später")]
    t = r.text
    assert "1 abgegeben." in t and "<h2>Szene 1</h2>" in t and "<h2>Szene 2</h2>" in t and "<h2>Szene 3</h2>" in t
    assert ">lauter</textarea>" in t and ">Neu drei.</textarea>" in t and "Deine Wahl: Passt" in t
    assert "<h2>Szene 4</h2>" not in t and t.count("Diese Szene hat sich inzwischen geändert.") == 3


def test_abgabe_ohne_fassung_oder_unbekannte_szene_abgelehnt(c, an):
    _vier(an)
    r = _post(c, ABGABE, {"u-1": "passt", "u-7": "offen", "w-7": "neue Szene?", "f-7": "1"})
    assert r.status_code == 409 and not an.schreibend()
    assert "<h2>Szene 1</h2>" in r.text and ">neue Szene?</textarea>" in r.text


@pytest.mark.parametrize("falsch", [{"u-1": "egal"}, {"w-4": "x" * 2001}, {"t-3": "x" * 4001}, {"f-1": "x"},
                                    {"f-4": "1" * 7}, {"u-5": "nochmal", "w-5": " \r\n", "f-5": ""},
                                    {"u-g": "vielleicht"}])
def test_abgabe_ungueltig_422_nichts_gerufen(c, an, falsch):
    _vier(an)
    an.werk["szenen"].append({"nr": 5, "stand": "geplant", "aufgegeben": "Zweimal durchgefallen."})
    werte = {**_marken(an), "u-1": "passt", "f-1": "2", "u-2": "nochmal", "w-2": "kürzer", "f-2": "1",
             "u-4": "offen", "w-4": "später", "f-4": "1", **falsch}
    r = _post(c, ABGABE, werte)
    assert r.status_code == 422 and not an.schreibend()


def test_abgabe_zeilenenden_zaehlen_wie_im_browser(c, an):
    _vier(an)
    wunsch = "x\r\n" * 1000                       # 3000 Zeichen roh, 1999 nach CRLF -> LF und Rand
    r = _post(c, ABGABE, {**_marken(an), "u-2": "nochmal", "w-2": wunsch, "f-2": "1"})
    assert r.status_code == 303
    assert an.von("werk_urteil") == [("alpha", K2, "nochmal", ("x\n" * 1000).strip())]


def test_abgabe_verbindung_weg_bricht_ab_503(c, an):
    _vier(an)
    an.fehler["werk_urteil"] = daten.DatenFehler("nicht_erreichbar")
    r = _post(c, ABGABE, {**_marken(an), "u-1": "offen", "f-1": "2", "t-1": "Neu eins.",
                          "u-2": "passt", "f-2": "1",
                          "u-4": "offen", "w-4": "später ansehen", "f-4": "1"})
    assert r.status_code == 503
    assert an.von("werk_text_selbst") == [("alpha", AID, 1, "Neu eins.", 2)]
    assert len(an.von("werk_urteil")) == 1 and not an.von("werk_wunsch")
    t = r.text
    assert "1 abgegeben." in t and "<h2>Szene 2</h2>" in t and "<h2>Szene 4</h2>" in t and "<h2>Szene 1</h2>" not in t
    assert ">später ansehen</textarea>" in t and "Verbindung" in t


def test_abgabe_gliederung_zuerst(c, an):
    _vier(an)
    an.werk["gliederung_stand"] = "text_wartet"
    r = _post(c, ABGABE, {**_marken(an), "u-1": "passt", "f-1": "2", "u-g": "passt", "w-g": "gut so"})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=abgabe&n=2"
    assert an.von("werk_urteil") == [("alpha", KG, "passt", "gut so"), ("alpha", KENNUNG, "passt", "")]
    an.aufrufe.clear()
    an.werk.update({"gliederung_stand": "geplant", "gliederung_aufgegeben": "Zu wenig Quellen."})
    marken = _marken(an)
    assert _post(c, ABGABE, {**marken, "u-g": "nochmal", "w-g": ""}).status_code == 422 and not an.schreibend()
    r = _post(c, ABGABE, {**marken, "u-g": "nochmal", "w-g": "eine Szene weniger", "u-1": "passt", "f-1": "2"})
    assert r.status_code == 303 and [x[0] for x in an.aufrufe if x[0].startswith("werk_")][-2:] == [
        "werk_neu_schreiben", "werk_urteil"]
    assert an.von("werk_neu_schreiben") == [("alpha", AID, None, "eine Szene weniger")]


def test_abgabe_fertige_szene_nochmal_oeffnet(c, an):
    _vier(an)
    r = _post(c, ABGABE, {**_marken(an), "u-3": "nochmal", "w-3": "heller", "f-3": "4", "t-3": "Alt drei."})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=abgabe&n=1"
    assert an.von("werk_szene_oeffnen") == [("alpha", AID, 3, "heller")] and an.schreibend() == {"werk_szene_oeffnen"}


def test_abgabe_fertige_szene_ohne_wunsch_neuer_clip(c, an):
    """Entwurf: ohne Wunsch entsteht nur der Clip neu, der Text bleibt; der leere Wunsch geht so an den Datenweg."""
    _vier(an)
    r = _post(c, ABGABE, {**_marken(an), "u-3": "nochmal", "w-3": " \r\n", "f-3": "4", "t-3": "Alt drei."})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=abgabe&n=1"
    assert an.von("werk_szene_oeffnen") == [("alpha", AID, 3, "")] and an.schreibend() == {"werk_szene_oeffnen"}


def test_abgabe_aufgegebene_szene_neu_schreiben(c, an):
    r = _post(c, ABGABE, {**_marken(an), "u-2": "nochmal", "w-2": "kürzer", "f-2": "", "u-3": "offen", "f-3": ""})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=abgabe&n=1"
    assert an.von("werk_neu_schreiben") == [("alpha", AID, 2, "kürzer")] and an.schreibend() == {"werk_neu_schreiben"}


def test_abgabe_offen_mit_wunsch_ohne_ablage_bleibt_lesbar(c, an):
    """Aufgegebene Szene, Wunsch geschrieben, aber "noch offen": dafuer gibt es keinen Speicherort, also zum
    Kopieren."""
    r = _post(c, ABGABE, {"u-2": "offen", "w-2": "mehr Brot", "f-2": ""})
    assert r.status_code == 409 and not an.schreibend()
    assert "<h2>Szene 2</h2>" in r.text and ">mehr Brot</textarea>" in r.text and "0 abgegeben." in r.text


def test_abgabe_grosses_formular_15_szenen(c, an):
    an.werk.update({"gliederung_stand": "text_ok", "szenen": [
        {"nr": nr, "stand": "text_wartet", "fassung": 1, "sprechtext": "Alt.", "text_selbst_fassung": None}
        for nr in range(1, 16)]})
    an.kennungen = {str(nr): "wb-" + "abcdefghij"[nr % 10] * 10 for nr in range(1, 16)}
    werte = _marken(an)
    for nr in range(1, 16):
        werte.update({f"u-{nr}": "nochmal", f"w-{nr}": "w" * 2000, f"f-{nr}": "1", f"t-{nr}": "ä" * 4000})
    r = _post(c, ABGABE, werte)
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=abgabe&n=15"
    assert [x[2] for x in an.von("werk_text_selbst")] == list(range(1, 16))
    assert all(x[3] == "ä" * 4000 for x in an.von("werk_text_selbst")) and len(an.von("werk_wunsch")) == 15
    assert an.schreibend() == {"werk_wunsch", "werk_text_selbst"}


def test_abgabe_zu_gross_klare_ablehnung(c, an):
    _vier(an)
    for csrf in (True, False):
        r = _post(c, ABGABE, {"u-1": "passt", "f-1": "2", "w-4": "x" * werkbank_abgabe.FORM_GRENZE}, csrf=csrf)
        assert r.status_code == 422 and "Die Eingabe ist zu groß. Bitte kürzen." in r.text
    assert not an.schreibend() and "werk" not in {x[0] for x in an.aufrufe}


def test_abgabe_zu_gross_ohne_laengenangabe(c, an):
    """Gestueckelt gesendet (keine content-length): der gelesene Koerper zaehlt, dieselbe klare Ablehnung."""
    from urllib.parse import urlencode
    _vier(an)
    roh = urlencode({"csrf": huelle.csrf_marke(), "u-1": "passt", "f-1": "2",
                     "w-4": "x" * werkbank_abgabe.FORM_GRENZE}).encode()

    def stuecke():
        for i in range(0, len(roh), 4096):
            yield roh[i:i + 4096]
    for pfad in (ABGABE, WUENSCHE):
        r = c.post(pfad, headers={**H, **C, "content-type": "application/x-www-form-urlencoded"}, content=stuecke(),
                   follow_redirects=False)
        assert r.request.headers.get("content-length") is None
        assert r.status_code == 422 and "Die Eingabe ist zu groß. Bitte kürzen." in r.text
    assert not an.schreibend() and "werk" not in {x[0] for x in an.aufrufe}


def test_abgabe_ohne_csrf_403_ohne_schluessel_401(c, an):
    _vier(an)
    werte = {"u-1": "passt", "f-1": "2"}
    assert _post(c, ABGABE, werte, csrf=False).status_code == 403
    assert c.post(ABGABE, headers=C, data={"csrf": huelle.csrf_marke(), **werte},
                  follow_redirects=False).status_code == 401
    assert _post(c, WUENSCHE, werte, csrf=False).status_code == 403
    assert _post(c, "/oberflaeche/werkbank/kein-auftrag/abgabe", werte).status_code == 422
    assert not an.schreibend()


def test_wuensche_speichert_nur_wuensche_auch_bei_schalter_aus(c, a):
    _vier(a)
    a.werk["gliederung_stand"] = "text_wartet"
    werte = {"u-g": "passt", "w-g": "mehr Zahlen",
             "u-1": "passt", "w-1": "", "f-1": "2", "t-1": "Alt eins.",
             "u-2": "nochmal", "w-2": "kürzer", "f-2": "1",
             "u-3": "nochmal", "w-3": "", "f-3": "4",
             "u-4": "offen", "w-4": "später ansehen", "f-4": "1"}
    r = _post(c, WUENSCHE, werte)
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=wuensche&n=3"
    assert a.von("werk_wunsch") == [("alpha", KG, "mehr Zahlen"), ("alpha", K2, "kürzer"),
                                    ("alpha", K4, "später ansehen")]
    assert a.schreibend() == {"werk_wunsch"}
    a.aufrufe.clear()
    r = _post(c, WUENSCHE, {**werte, "t-3": "Neu drei."})       # eigener Text geht nur mit Abgeben
    assert r.status_code == 409 and a.schreibend() == {"werk_wunsch"}
    assert "<h2>Szene 3</h2>" in r.text and ">Neu drei.</textarea>" in r.text and "3 Wünsche gespeichert." in r.text


def test_gleich_ignoriert_zeilenenden_und_rand():
    g = werkbank_abgabe.gleich
    assert g("Eins.\r\nZwei.  \r\n", "Eins.\nZwei.") and g("  Text ", "Text") and g("a \nb", "a\nb")
    assert g("", "  \r\n") and g("Eins.\rZwei.", "Eins.\nZwei.")
    assert not g("Eins. Zwei.", "Eins.\nZwei.") and not g("Text", "Text!") and not g("a\n\nb", "a\nb")
    assert g(" a", "a ")


def test_planen_rein_ohne_http():
    d = {"werk": {"gliederung_stand": "text_ok", "szenen": [
        {"nr": 1, "stand": "text_wartet", "fassung": 1, "sprechtext": "Alt."},
        {"nr": 2, "stand": "fertig", "fassung": 3, "sprechtext": "Zwei."}]}, "kennungen": {"1": KENNUNG}}
    v1 = werkbank_pruefen.szene_marke(d["werk"]["szenen"][0], KENNUNG)
    v2 = werkbank_pruefen.szene_marke(d["werk"]["szenen"][1], None)
    ws = werkbank_pruefen.text_marke("")                         # die Seite zeigte keinen Wunsch
    plan = werkbank_abgabe.planen({"csrf": "x", "weg": "abgabe", "u-1": "nochmal", "w-1": "kürzer\r\n", "f-1": "1",
                                   "v-1": v1, "ws-1": ws, "u-2": "offen", "f-2": "3", "u-01": "passt"},
                                  d, AID, False, "de")
    assert [(h.weg, h.werte) for h in plan.handlungen] == [("werk_urteil", (KENNUNG, "nochmal", "kürzer"))]
    assert plan.posten == []
    plan = werkbank_abgabe.planen({"u-1": "passt", "f-1": "1", "u-2": "nochmal", "f-2": "3"},
                                  d, AID, True, "de")
    assert plan.handlungen == [] and plan.posten == []        # Wuensche speichern: Markierungen loesen nichts aus
    plan = werkbank_abgabe.planen({"u-2": "nochmal", "w-2": "", "f-2": "3", "v-2": v2, "ws-2": ws}, d, AID, False,
                                  "de")
    assert [(h.weg, h.werte) for h in plan.handlungen] == [("werk_szene_oeffnen", (AID, 2, ""))]
    plan = werkbank_abgabe.planen({"u-2": "nochmal", "w-2": "", "f-2": "3"}, d, AID, False, "de")
    assert plan.handlungen == [] and [(p.wo, p.grund, p.wahl) for p in plan.posten] == [(2, "geaendert", "nochmal")]
    d["werk"]["szenen"].append({"nr": 3, "stand": "geplant", "aufgegeben": "Zweimal durchgefallen."})
    v3 = werkbank_pruefen.szene_marke(d["werk"]["szenen"][2], None)
    with pytest.raises(werkbank_abgabe.Ungueltig):                # aufgegeben: neu schreiben braucht den Wunsch
        werkbank_abgabe.planen({"u-3": "nochmal", "w-3": "", "f-3": "", "v-3": v3, "ws-3": ws}, d, AID, False, "de")
    assert not hasattr(werkbank_pruefen, "werkbank_abgabe") and not hasattr(werkbank_pruefen, "abgabe")  # ohne Ring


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
    # Adresse nur ersetzen (kein neuer Verlaufseintrag, kein Laden), nach der gelungenen Abgabe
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


def test_meldung_nach_abgabe(c, a):
    assert '<p class="erfolg">4 abgegeben.</p>' in _get(c, f"/oberflaeche/werkbank/{AID}?m=abgabe&n=4").text
    assert "2 Wünsche gespeichert." in _get(c, f"/oberflaeche/werkbank/{AID}?m=wuensche&n=2").text
    for n in ("abc", "", "1234", "-1"):
        t = _get(c, f"/oberflaeche/werkbank/{AID}?m=abgabe&n={n}").text
        assert "abgegeben." not in t and 'class="erfolg"' not in t, n
    t = c.get(f"/oberflaeche/werkbank/{AID}?m=wuensche&n=5", headers=EN).text
    assert "5 wishes saved." in t


# --- Abschlusswelle: veraltete Seite (A1), Wunsch neben eigenem Text (A3), Wunsch loeschen (A4), Seite (C) ---------

GEAENDERT = "Diese Szene hat sich inzwischen geändert. Sieh sie dir noch einmal an."


def test_abgabe_veralteter_clip_gleicher_text_nicht_ausgefuehrt(c, an):
    """Ein neuer Clip (Variante und Datei) bei gleicher Textfassung: Passt gilt dem alten Clip und wird nicht
    geschickt; die anderen Szenen gehen durch."""
    _vier(an)
    marken = _marken(an)
    an.werk["szenen"][0].update({"variante": 2, "clip_datei": "wb-aaaaaaaa-s01-f2.mp4"})
    r = _post(c, ABGABE, {**marken, "u-1": "passt", "w-1": "lauter", "f-1": "2", "u-2": "passt", "f-2": "1"})
    assert r.status_code == 409 and an.von("werk_urteil") == [("alpha", K2, "passt", "")]
    t = r.text
    assert "<h2>Szene 1</h2>" in t and GEAENDERT in t and "Deine Wahl: Passt" in t and ">lauter</textarea>" in t
    assert "<h2>Szene 2</h2>" not in t and "1 abgegeben." in t


def test_abgabe_veraltete_gliederung_nicht_ausgefuehrt(c, an):
    _vier(an)
    an.werk["gliederung_stand"] = "text_wartet"
    marken = _marken(an)
    an.werk["gliederung"]["titel"] = "Warum Roggen"          # inzwischen neu gegliedert, gleiche Kennung
    r = _post(c, ABGABE, {**marken, "u-g": "passt", "w-g": "gut so"})
    assert r.status_code == 409 and not an.schreibend()
    assert "<h2>Gliederung</h2>" in r.text and GEAENDERT in r.text and ">gut so</textarea>" in r.text


def test_abgabe_ohne_marke_nicht_ausgefuehrt_wunsch_geht(c, an):
    _vier(an)
    r = _post(c, ABGABE, {"u-2": "nochmal", "w-2": "kürzer", "f-2": "1", "u-3": "offen", "f-3": "4",
                          "t-3": "Mein drei.", "u-4": "offen", "w-4": "später", "f-4": "1"})
    assert r.status_code == 409 and an.schreibend() == {"werk_wunsch"}
    assert an.von("werk_wunsch") == [("alpha", K4, "später")]          # nur Speichern braucht keine Marke
    t = r.text
    assert "<h2>Szene 2</h2>" in t and ">kürzer</textarea>" in t and "<h2>Szene 3</h2>" in t
    assert ">Mein drei.</textarea>" in t and t.count(GEAENDERT) == 2


def test_abgabe_neu_geschriebener_text_ist_kein_eigener(c, an):
    """Der Agent hat den Text inzwischen neu geschrieben, im Feld steht der gezeigte: kein eigener Text, nichts."""
    _vier(an)
    marken = _marken(an)
    an.werk["szenen"][1].update({"sprechtext": "Neu vom Agenten.", "fassung": 2})
    r = _post(c, ABGABE, {**marken, "u-2": "offen", "w-2": "", "f-2": "1", "t-2": "Alt zwei.  \r\n"})
    assert r.status_code == 303 and r.headers["location"].endswith("?m=abgabe&n=0") and not an.schreibend()


def test_abgabe_wunsch_ohne_ort_neben_eigenem_text(c, an):
    """Fertige Szene: kein lebender Vorschlag, also kein Ort fuer den Wunsch; er steht zum Kopieren da, der eigene
    Text geht trotzdem."""
    _vier(an)
    r = _post(c, ABGABE, {**_marken(an), "u-3": "offen", "w-3": "heller", "f-3": "4", "t-3": "Mein Text drei."})
    assert r.status_code == 409 and an.schreibend() == {"werk_text_selbst"}
    t = r.text
    assert "<h2>Szene 3</h2>" in t and ">heller</textarea>" in t and "1 abgegeben." in t
    assert "Dein Wunsch konnte hier nicht gespeichert werden." in t and "Mein Text drei." not in t


def test_abgabe_geleerter_wunsch_wird_geloescht(c, an):
    _vier(an)
    an.werk["szenen"][0]["wunsch"] = "ruhiger"
    marken = _marken(an)
    r = _post(c, ABGABE, {**marken, "u-1": "offen", "w-1": " \r\n", "f-1": "2"})
    assert r.status_code == 303 and an.von("werk_wunsch") == [("alpha", KENNUNG, "")]
    an.aufrufe.clear()
    r = _post(c, ABGABE, {**marken, "u-1": "nochmal", "w-1": "", "f-1": "2"})
    assert r.status_code == 303 and r.headers["location"].endswith("?m=abgabe&n=1")
    assert [x[0] for x in an.aufrufe if x[0].startswith("werk_")] == ["werk_wunsch", "werk_urteil"]
    assert an.von("werk_wunsch") == [("alpha", KENNUNG, "")] and an.von("werk_urteil") == [
        ("alpha", KENNUNG, "nochmal", "")]
    an.aufrufe.clear()
    an.ok = False                       # Loeschen abgelehnt: Nochmal haengt daran und wird nicht geschickt
    r = _post(c, ABGABE, {**marken, "u-1": "nochmal", "w-1": "", "f-1": "2"})
    assert r.status_code == 409 and an.schreibend() == {"werk_wunsch"}
    assert r.text.count("<h2>Szene 1</h2>") == 1 and "Deine Wahl: Nochmal" in r.text
    an.aufrufe.clear()
    an.ok = True
    r = _post(c, ABGABE, {**marken, "u-1": "offen", "f-1": "2"})          # Feld nicht geschickt: nichts loeschen
    assert r.status_code == 303 and not an.schreibend()


def test_wuensche_geleerter_wunsch_wird_geloescht(c, a):
    _vier(a)
    a.werk["szenen"][1]["wunsch"] = "kürzer"
    r = _post(c, WUENSCHE, {**_marken(a), "u-2": "offen", "w-2": "", "f-2": "1", "u-4": "offen", "w-4": "",
                            "f-4": "1"})
    assert r.status_code == 303 and r.headers["location"].endswith("?m=wuensche&n=1")
    assert a.von("werk_wunsch") == [("alpha", K2, "")]


def test_daten_werk_wunsch_leer_geht_bis_zur_funktion(monkeypatch):
    monkeypatch.setenv(daten.PULT_ENV, "pult")
    sql = []
    monkeypatch.setattr(werkbank_api, "_vorschlag", lambda k, m: {"mandant": m})
    monkeypatch.setattr(werkbank_api, "_schreiben", lambda f: sql.append(f()) or {"ok": True})
    assert daten.werk_wunsch("alpha", KENNUNG, "") is True
    assert sql == [f"SELECT marketing.video_wunsch_setzen('{KENNUNG}', '') AS ok"]


def test_ergebnis_ruhiger_titel_nur_bei_nicht_uebernommen(c, a):
    _vier(a)
    r = _post(c, WUENSCHE, {**_marken(a), "u-3": "nochmal", "w-3": "heller", "f-3": "4", "t-3": "Neu drei."})
    assert r.status_code == 409 and "<h1>Hinweis zu deinen Eingaben</h1>" in r.text
    assert r.text.count("<h2>Szene 3</h2>") == 1 and "Nicht alles ist durchgegangen" not in r.text
    r = c.post(WUENSCHE, headers={**H, **EN}, data={"csrf": huelle.csrf_marke(), "t-3": "Neu drei.", "f-3": "4"},
               follow_redirects=False)
    assert "<h1>A note on your entries</h1>" in r.text


def test_ergebnis_zahl_nur_gruen_wenn_etwas_durchging(c, an):
    """Auf der Fehlerseite und bei 0 steht die Zahl neutral, nie im Gruen der Erfolgsmeldung."""
    _vier(an)
    an.fehler["werk_text_selbst"] = daten.DatenFehler("abgelehnt", "Der Text kann gerade nicht geändert werden")
    r = _post(c, ABGABE, {**_marken(an), "u-2": "passt", "f-2": "1", "u-3": "offen", "f-3": "4", "t-3": "Mein drei."})
    assert r.status_code == 409 and "<h1>Nicht alles ist durchgegangen</h1>" in r.text
    assert "<p>1 abgegeben.</p>" in r.text and 'class="erfolg"' not in r.text
    assert '<div class="werkbank ergebnis">' in r.text
    r = _post(c, WUENSCHE, {**_marken(an), "u-3": "offen", "f-3": "4", "t-3": "Mein drei."})
    assert r.status_code == 409 and "<h1>Hinweis zu deinen Eingaben</h1>" in r.text
    assert "<p>0 Wünsche gespeichert.</p>" in r.text and 'class="erfolg"' not in r.text
    r = _post(c, WUENSCHE, {**_marken(an), "u-4": "offen", "w-4": "später", "f-4": "1", "u-3": "offen", "f-3": "4",
                            "t-3": "Mein drei."})
    assert r.status_code == 409 and '<p class="erfolg">1 Wunsch gespeichert.</p>' in r.text
    t = _get(c, f"/oberflaeche/werkbank/{AID}?m=abgabe&n=0").text
    assert "<p>0 abgegeben.</p>" in t and 'class="erfolg"' not in t


def test_ein_wunsch_in_der_einzahl(c, a):
    _vier(a)
    r = _post(c, WUENSCHE, {**_marken(a), "u-4": "offen", "w-4": "später", "f-4": "1"})
    assert r.status_code == 303 and r.headers["location"].endswith("?m=wuensche&n=1")
    assert '<p class="erfolg">1 Wunsch gespeichert.</p>' in _get(c, r.headers["location"]).text
    assert "1 wish saved." in c.get(r.headers["location"], headers=EN).text
    assert "2 Wünsche gespeichert." in _get(c, f"/oberflaeche/werkbank/{AID}?m=wuensche&n=2").text
    assert "1 abgegeben." in _get(c, f"/oberflaeche/werkbank/{AID}?m=abgabe&n=1").text
    r = c.post(WUENSCHE, headers={**H, **EN}, data={"csrf": huelle.csrf_marke(), **_marken(a), "u-4": "offen",
                                                    "w-4": "anders", "f-4": "1", "t-3": "Mein drei.", "f-3": "4"},
               follow_redirects=False)
    assert r.status_code == 409 and "1 wish saved." in r.text and "1 wishes" not in r.text


def test_kleine_formulare_tragen_und_pruefen_die_marke(c, an):
    an.werk.update({"alle_fertig": True, "video_fehler": "Ton fehlt"})
    v3 = werkbank_pruefen.szene_marke(an.werk["szenen"][2], None)
    vv = werkbank_pruefen.video_marke(an.werk)
    t = _seite(c)
    assert (f'action="/oberflaeche/werkbank/{AID}/szene/3/nochmal">' in t
            and f'<input type="hidden" name="v" value="{v3}"></form>' in t)
    assert f'<input type="hidden" name="v" value="{vv}"></form>' in t
    for pfad, falsch in (("szene/3/nochmal", "0" * 16), ("szene/3/nochmal", None), ("neu-bauen", v3)):
        r = _post(c, f"/oberflaeche/werkbank/{AID}/{pfad}", {} if falsch is None else {"v": falsch})
        assert r.status_code == 303 and "m=entschieden" in r.headers["location"], pfad
    assert not an.schreibend()
    assert _post(c, f"/oberflaeche/werkbank/{AID}/szene/3/nochmal", {"v": v3}).status_code == 303
    assert _post(c, f"/oberflaeche/werkbank/{AID}/neu-bauen", {"v": vv}).status_code == 303
    assert an.von("werk_szene_nochmal") == [("alpha", AID, 3)] and an.von("werk_neu_bauen") == [("alpha", AID)]


def test_alte_einzelwege_sind_weg(c, an):
    for pfad in ("urteil", "wunsch", "szene/3/oeffnen", "neu-schreiben"):
        r = _post(c, f"/oberflaeche/werkbank/{AID}/{pfad}", {"kennung": KENNUNG, "urteil": "passt", "wunsch": "x"})
        assert r.status_code in (404, 405), pfad
    assert not an.schreibend()
    from spaces.marketing.api.oberflaeche import werkbank
    for name in ("urteil", "wunsch_speichern", "szene_oeffnen", "neu_schreiben", "_kennung_weg", "_wunsch",
                 "_meldung"):
        assert not hasattr(werkbank, name), name
    assert not hasattr(daten, "werk_szene")
    for s in ("de", "en"):
        assert not {"zaehlung", "alle_szenen", "szenen", "speichern"} & set(werkbank.TEXTE[s])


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
    a.liste[0]["thema"] = "Sauer\x07teig\tganz\n\n  in Ruhe " + "x" * 100
    titel = _chat_bezug(c, gesehen)["titel"]
    assert titel == ("Sauerteig ganz in Ruhe " + "x" * 100)[:80] and len(titel) == 80
    a.liste[0]["thema"] = "\x00\x01​"                      # nach dem Bereinigen leer: kein Titel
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


def test_abgabe_formular_ohne_autovervollstaendigen(c, a):
    assert f'<form id="wb-abgabe" method="post" action="/oberflaeche/werkbank/{AID}/abgabe" autocomplete="off">' in (
        _seite(c))


# --- Korrektur nach dem Gegenlesen (09.12.) ---------------------------------------------------------------

def test_seite_zeigt_die_marke_des_gezeigten_wunsches(c, a):
    _vier(a)
    a.werk["szenen"][1]["wunsch"] = "kürzer"
    a.werk.update({"gliederung_stand": "text_wartet", "gliederung_wunsch": "mit Zahl"})
    t = _seite(c)
    p = werkbank_pruefen
    assert f'<input type="hidden" name="ws-2" value="{p.text_marke("kürzer")}">' in t
    assert f'<input type="hidden" name="ws-1" value="{p.text_marke("")}">' in t
    assert f'<input type="hidden" name="ws-g" value="{p.text_marke("mit Zahl")}">' in t


@pytest.mark.parametrize("weg", [ABGABE, WUENSCHE])
def test_wunsch_nach_dem_laden_bleibt_bei_leerem_feld(c, an, weg):
    """Ein Wunsch, der nach dem Laden gespeichert wurde (anderer Tab, andere Person), steht nicht auf der Seite;
    das leere Feld der alten Seite loescht ihn nicht und zaehlt nicht."""
    _vier(an)
    marken = _marken(an)                                     # die Seite zeigte keinen Wunsch
    an.werk["szenen"][1]["wunsch"] = "von nebenan"
    an.werk["szenen"][0]["wunsch"] = "auch von nebenan"
    r = _post(c, weg, {**marken, "u-1": "offen", "w-1": "", "f-2": "1", "u-2": "offen", "w-2": "", "f-1": "2"})
    assert r.status_code == 303 and r.headers["location"].endswith("&n=0") and not an.schreibend()


def test_nochmal_nach_neuem_wunsch_wird_nicht_geschickt(c, an):
    """Nochmal mit leerem Feld hiesse "neuer Clip, gleicher Text"; inzwischen steht ein Wunsch (dann: neu
    schreiben). Die Bedeutung hat sich geaendert: nicht ausfuehren, als geaendert zeigen."""
    _vier(an)
    marken = _marken(an)
    an.werk["szenen"][0]["wunsch"] = "von nebenan"
    r = _post(c, ABGABE, {**marken, "u-1": "nochmal", "w-1": "", "f-1": "2"})
    assert r.status_code == 409 and GEAENDERT in r.text and not an.schreibend()
    an.werk["szenen"][0]["wunsch"] = "geaendert von nebenan"     # auch ein geaenderter Wunsch
    marken_alt = {**marken, "ws-1": werkbank_pruefen.text_marke("von nebenan")}
    r = _post(c, ABGABE, {**marken_alt, "u-1": "passt", "w-1": "von nebenan", "f-1": "2"})
    assert r.status_code == 409 and GEAENDERT in r.text and not an.schreibend()


def test_ohne_wunsch_marke_kein_loeschen_und_kein_urteil(c, an):
    _vier(an)
    an.werk["szenen"][0]["wunsch"] = "ruhiger"
    marken = {k: v for k, v in _marken(an).items() if not k.startswith("ws-")}
    r = _post(c, ABGABE, {**marken, "u-1": "offen", "w-1": "", "f-1": "2"})
    assert r.status_code == 303 and not an.schreibend()
    r = _post(c, ABGABE, {**marken, "u-1": "nochmal", "w-1": "", "f-1": "2"})
    assert r.status_code == 409 and GEAENDERT in r.text and not an.schreibend()


def test_gliederung_wunsch_nur_geloescht_wenn_gezeigt(c, an):
    _vier(an)
    an.werk["gliederung_stand"] = "text_wartet"
    marken = _marken(an)                                     # gezeigt: kein Wunsch
    an.werk["gliederung_wunsch"] = "von nebenan"
    r = _post(c, ABGABE, {**marken, "u-g": "offen", "w-g": ""})
    assert r.status_code == 303 and not an.schreibend()
    r = _post(c, ABGABE, {**marken, "u-g": "nochmal", "w-g": ""})
    assert r.status_code == 409 and GEAENDERT in r.text and not an.schreibend()
    marken = _marken(an)                                     # jetzt gezeigt und geleert: loeschen
    r = _post(c, ABGABE, {**marken, "u-g": "offen", "w-g": ""})
    assert r.status_code == 303 and an.von("werk_wunsch") == [("alpha", KG, "")]


def test_szenen_marke_deckt_aufgegeben_und_fehler(c, an):
    p = werkbank_pruefen
    s = {"nr": 2, "stand": "geplant", "fassung": 1, "aufgegeben": "Zahl ohne Quelle"}
    assert p.szene_marke(s, None) != p.szene_marke({**s, "aufgegeben": "Zu lang"}, None)
    assert p.szene_marke(s, None) != p.szene_marke({**s, "fehler": "Clip zu kurz"}, None)
    v3 = p.szene_marke(an.werk["szenen"][2], None)
    an.werk["szenen"][2]["fehler"] = "Ton fehlt"            # derselbe Schritt ist inzwischen anders gescheitert
    r = _post(c, f"/oberflaeche/werkbank/{AID}/szene/3/nochmal", {"v": v3})
    assert r.status_code == 303 and "m=entschieden" in r.headers["location"] and not an.schreibend()


def test_langer_agententext_unveraendert_kein_422(c, an):
    _vier(an)
    lang = "Satz. " * 800                                    # 4800 Zeichen, vom Agenten
    an.werk["szenen"][1]["sprechtext"] = lang
    marken = _marken(an)
    r = _post(c, ABGABE, {**marken, "u-2": "passt", "w-2": "", "f-2": "1", "t-2": lang})
    assert r.status_code == 303 and an.von("werk_urteil") == [("alpha", K2, "passt", "")]
    assert not an.von("werk_text_selbst")
    an.aufrufe.clear()
    r = _post(c, ABGABE, {**marken, "u-2": "passt", "w-2": "", "f-2": "1", "t-2": lang + "Neu."})
    assert r.status_code == 422 and not an.schreibend()     # eigener Text: die Grenze gilt


def test_kleine_formulare_datenfehler(c, an):
    v3 = werkbank_pruefen.szene_marke(an.werk["szenen"][2], None)
    an.fehler["werk_szene_nochmal"] = daten.DatenFehler("abgelehnt")
    r = _post(c, f"/oberflaeche/werkbank/{AID}/szene/3/nochmal", {"v": v3})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=entschieden&s=3#szene-3"
    del an.fehler["werk_szene_nochmal"]
    an.aufrufe.clear()
    an.fehler["werk"] = daten.DatenFehler("abgelehnt")         # Lesen fuer die Marke abgelehnt: zurueck
    r = _post(c, f"/oberflaeche/werkbank/{AID}/szene/3/nochmal", {"v": v3})
    assert r.status_code == 303 and "m=entschieden" in r.headers["location"] and not an.schreibend()
    an.fehler["werk"] = daten.DatenFehler("nicht_erreichbar")  # Lesen nicht moeglich: Fehlerseite, nichts geschickt
    r = _post(c, f"/oberflaeche/werkbank/{AID}/neu-bauen", {"v": werkbank_pruefen.video_marke(an.werk)})
    assert r.status_code == 503 and not an.schreibend()


def test_schon_ohne_wunschzweig():
    import inspect
    from spaces.marketing.api.oberflaeche import werkbank
    assert list(inspect.signature(werkbank._schon).parameters) == ["s", "ziel"]
    assert "wunsch" not in inspect.signature(werkbank._senden).parameters
