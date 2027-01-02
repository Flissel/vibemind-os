"""Pruefprogramm der Song-Reels: lesen und pruefen der Auftragsdatei."""
import ast
import sys
from pathlib import Path

import pytest

from spaces.marketing.workers import konzept_lesen, song_lesen, songfilm
from spaces.marketing.workers.tests.song_hilfen import AUFTRAG, auftrag


def szenen(*liste):
    return auftrag(szenen=[{"ab_zeile": i, **s} for i, s in enumerate(liste)])


def test_datei_ist_kopierbar():
    roh = Path(song_lesen.__file__).read_bytes()
    roh.decode("ascii")
    assert b"\r" not in roh
    importe = {n.module or "" if isinstance(n, ast.ImportFrom) else n.names[0].name
               for n in ast.walk(ast.parse(roh)) if isinstance(n, (ast.Import, ast.ImportFrom))}
    assert importe <= set(sys.stdlib_module_names)


def test_gueltiger_auftrag_und_kleinster_auftrag():
    assert song_lesen.pruefen(AUFTRAG) == []
    klein = {"titel": "Solo", "song": "x-1", "rollen": {"saenger": "a", "partner": None}, "schauplatz": None,
             "szenen": [{"ab_zeile": 0, "art": "nah"}], "schluss": {"gross": "Ende"}}
    assert song_lesen.pruefen(klein) == [] and song_lesen.figuren(klein) == ["a"]
    assert song_lesen.figuren(AUFTRAG) == ["igel", "ente", "frosch"]


@pytest.mark.parametrize("art", song_lesen.ARTEN)
def test_jede_art_ist_gueltig_und_ohne_partner_nur_die_einzelnen(art):
    assert song_lesen.pruefen(szenen({"art": art})) == []
    allein = {**szenen({"art": art}), "rollen": {"saenger": "igel"}, "vorspiel": {"art": "nah"}}
    assert (song_lesen.pruefen(allein) == []) is (art not in song_lesen.MIT_PARTNER)


def test_zeichner_kennt_genau_die_erlaubten_arten():
    assert set(songfilm.ZEICHNER) == set(song_lesen.ARTEN)
    assert set(song_lesen.ZEICHEN) | set(song_lesen.WER) <= set(songfilm.STRAHLEN)


@pytest.mark.parametrize("oben, satz", [
    ({"titel": "ab"}, '"titel"'), ({"titel": "x" * 41}, '"titel"'), ({"text": "x"}, 'kein Feld "text"'),
    ({"song": "../x"}, '"song"'), ({"song": "Mein Lied"}, '"song"'), ({"song": None}, '"song"'),
    ({"schauplatz": "a/b"}, '"schauplatz"'),
    ({"rollen": {"partner": "a"}}, '"saenger"'), ({"rollen": {"saenger": "..", "partner": "b"}}, '"saenger"'),
    ({"rollen": {"saenger": "a", "partner": "b", "gaeste": list("cdefg")}}, "höchstens 4"),
    ({"rollen": {"saenger": "a", "partner": "a"}}, "nur einmal"),
    ({"szenen": []}, '"szenen"'), ({"szenen": [{"ab_zeile": i, "art": "nah"} for i in range(81)]}, "1 bis 80"),
    ({"szenen": [{"ab_zeile": 1, "art": "nah"}]}, "muss 0 sein"),
    ({"szenen": [{"ab_zeile": 0, "art": "nah"}, {"ab_zeile": 0, "art": "nah"}]}, "größer"),
    ({"szenen": [{"ab_zeile": True, "art": "nah"}]}, "ganze Zahl"),
    ({"szenen": [{"ab_zeile": 0, "art": "flug"}]}, '"art" muss einer von'),
    ({"szenen": [{"ab_zeile": 0, "art": "tanz", "wer": "saenger"}]}, '"wer" gibt es nur'),
    ({"szenen": [{"ab_zeile": 0, "art": "nah", "wer": "igel"}]}, '"wer" muss'),
    ({"szenen": [{"ab_zeile": 0, "art": "allein", "zeichen": "herz"}]}, "nur bei nah"),
    ({"szenen": [{"ab_zeile": 0, "art": "nah", "zeichen": "stern"}]}, '"zeichen" muss'),
    ({"vorspiel": {"art": "nah", "ab_zeile": 0}}, '"vorspiel" kennt kein Feld'),
    ({"zwischenspiel": "party"}, '"zwischenspiel" muss ein Objekt'),
    ({"schluss": None}, '"schluss"'), ({"schluss": {"gross": "x" * 27}}, '"gross"'),
    ({"schluss": {"gross": "a", "klein": "b"}}, '"klein"'), ({"schluss": {"gross": "a", "klein": ["b"] * 4}}, '"klein"'),
    ({"schluss": {"gross": "a", "marke": ""}}, '"marke"'),
])
def test_fehler_werden_genannt(oben, satz):
    fehler = song_lesen.pruefen(auftrag(**oben))
    assert len(fehler) == 1 and satz in fehler[0]


@pytest.mark.parametrize("roh", [None, [], "x", {}, {"rollen": []}, {"szenen": [None]}, {"rollen": {"saenger": [], "gaeste": 3}}])
def test_pruefen_wirft_nie(roh):
    assert song_lesen.pruefen(roh)


def test_lesen_aus_der_seite():
    def seite(block):
        return f'<html><body><script type="application/json" id="rowboat-konzept">{block}</script></body></html>'
    gut = '{"art": "konzept", "bezuege": [], "song": {"titel": "x"}}'
    assert song_lesen.lesen(seite(gut), konzept_lesen) == ({"titel": "x"}, None)
    assert song_lesen.lesen("<html></html>", konzept_lesen) == (None, None)
    for block in ("{", "[]", '{"art": "x"}', '{"art": "konzept"}', '{"art": "konzept", "bezuege": []}'):
        objekt, satz = song_lesen.lesen(seite(block), konzept_lesen)
        assert objekt is None and satz
