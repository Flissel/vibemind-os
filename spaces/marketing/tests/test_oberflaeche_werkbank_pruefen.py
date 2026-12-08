"""Marketing-Oberflaeche, lange Videos (08.12.): eine Pruefseite je Video mit Leiste, Player, Szenenliste und einem
Formular fuer alle Urteile. Hier nur Lesen (Abgabe: eigene Aufgabe). Ohne Datenbank: daten.* sind die Attrappen aus
test_oberflaeche_werkbank. Alle Firmen, Videos und Texte sind erfunden; ausgeloest oder versendet wird nichts."""
from __future__ import annotations

import re

import pytest

from spaces.marketing.api import medienablage
from spaces.marketing.api.oberflaeche import bestellen, daten, werkbank_pruefen
from spaces.marketing.tests.test_oberflaeche_werkbank import (  # noqa: F401 (Fixtures a, an, c)
    AID, C, CLIP, FREMD, H, KENNUNG, SZENE, VIDEO, _get, a, an, c)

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
    for stand in ("text_wartet", "text_ok", "clip_wartet", "fertig"):
        assert erlaubt({"stand": stand, "sprechtext": "Der Teig ruht."}), stand
    for stand in ("geplant", "wird_erzeugt"):
        assert not erlaubt({"stand": stand, "sprechtext": "Der Teig ruht."}), stand
    assert not erlaubt({"stand": "text_ok", "sprechtext": "  "}) and not erlaubt({"stand": "fertig"})


def test_knoepfe_je_stand(c, an):
    t = _seite(c)
    drei, zwei = _li(t, 3), _li(t, 2)
    assert "Nochmal versuchen" in drei and 'form="wb-nochmal-3"' in drei and "Clip zu kurz" in drei
    assert 'name="u-3" value="nochmal"' in drei and "Szene wieder öffnen" in drei and 'value="passt"' not in drei
    assert "Zweimal durchgefallen." in zwei and "Nochmal schreiben" in zwei
    assert 'name="u-2" value="nochmal"' in zwei and 'value="passt"' not in zwei and 'name="w-2"' in zwei
    form = t[t.index('<form id="wb-abgabe"'):]
    form = form[:form.index("</form>") + len("</form>")]
    assert "<form" not in form[1:] and f'method="post" action="/oberflaeche/werkbank/{AID}/abgabe"' in form
    assert f'<form id="wb-nochmal-3" method="post" action="/oberflaeche/werkbank/{AID}/szene/3/nochmal">' in t
    assert t.index('id="wb-nochmal-3"') > t.index('id="wb-abgabe"') + len(form)
    assert 'name="csrf"' in form


def test_felder_je_szene(c, a):
    a.werk["szenen"][0].update({"sprechtext": "Der Teig ruht.", "fassung": 3, "wunsch": "ruhiger"})
    t = _seite(c)
    eins, zwei = _li(t, 1), _li(t, 2)
    assert 'name="u-1" value="offen" checked' in eins and 'name="u-1" value="nochmal"' in eins
    assert '<textarea name="w-1" maxlength="2000"' in eins and ">ruhiger</textarea>" in eins
    assert '<input type="hidden" name="f-1" value="3">' in eins
    selbst = eins[eins.index('<details class="selbst">'):]
    assert '<textarea name="t-1" maxlength="4000"' in selbst and ">Der Teig ruht.</textarea>" in selbst
    assert 'name="t-2"' not in zwei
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


def test_zaehlung_anfangswerte(c, a):
    zaehlung = _seite(c).split('<p class="zaehlung"', 1)[1].split("</p>", 1)[0]
    assert '<span data-zahl="passt">0</span>' in zaehlung and '<span data-zahl="nochmal">0</span>' in zaehlung
    assert '<span data-zahl="selbst">0</span>' in zaehlung and '<span data-zahl="offen">4</span>' in zaehlung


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
                                "stufe": "<i>Stufe</i>"})
    t = _seite(c)
    assert '<b>"Kopf"' not in t and "<b>Fett" not in t and "<b>w</b>" not in t and "<i>Stufe" not in t
    assert "&lt;b&gt;&quot;Kopf&quot;&lt;/b&gt;" in t and "&lt;b&gt;Fett&lt;/b&gt; &quot;Zitat&quot;" in t
    assert "&lt;b&gt;w&lt;/b&gt;" in t and "&lt;i&gt;Stufe&lt;/i&gt;" in t


def test_csp_skript_ohne_abrufe(c, a):
    kopf = _get(c, f"/oberflaeche/werkbank/{AID}").headers["content-security-policy"]
    assert "script-src 'self'" in kopf and "connect-src" not in kopf


def test_skript_am_ende(c, a):
    t = _seite(c)
    assert t.count("<script") == 1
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
    assert "werk_szene" not in {x[0] for x in a.aufrufe}


@pytest.mark.parametrize("nr", ["0", "1000", "x"])
def test_szenenseite_falsche_nummer(c, a, nr):
    r = c.get(f"/oberflaeche/werkbank/{AID}/szene/{nr}", headers={**H, **C}, follow_redirects=False)
    assert r.status_code in (404, 422)
    assert _get(c, "/oberflaeche/werkbank/kein-auftrag/szene/1").status_code == 422
    assert not {"werk", "werk_szene"} & {x[0] for x in a.aufrufe}


def test_englisch(c, a):
    t = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert ">Hand in</button>" in t and ">Save wishes</button>" in t and "Next up for you: Outline." in t
    assert "Outline" in t and "Texts" in t and "Finished video" in t and "Looks good" in t
    assert "no clip yet" in t and "Reviewing is switched off" in t and "Abgeben" not in t
