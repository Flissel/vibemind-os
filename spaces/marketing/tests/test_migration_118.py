"""Migration 118 (Fassungen je Szene, Ton-Vermerk, Wuensche fuer mehrere Szenen, Anwenden gegen den Stempel) und ihre
Verifikation.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau und Kette wie test_migration_117, dann 118 zweimal
(wiederholbar). Jeder Einzeltest laeuft in einer eigenen Transaktion mit ROLLBACK; nur die Wettlaeufe schreiben fest
und raeumen danach auf. Nie gegen eine echte Datenbank.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from spaces.marketing.scripts.migration_probe import zusammensetzen
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres
from spaces.marketing.tests.test_migration_115 import HILFEN_SQL, _a, _werk
from spaces.marketing.tests.test_migration_117 import (
    DB, LOESCHEN, M096, M098, M099, M100, M101, M102, M106, M112, M115, M116, M117, ROLLEN, UNTERBAU_112,
    UNTERBAU_117, _code_zeilen, _definition, _lauf, _ohne_kommentare, _ohne_rumpfe, _pruefe,
)
from spaces.marketing.tests.test_migration_117_rueckweg import _ohne_klammer

M118 = DB / "118_video_chat_und_fassungen.sql"
VERIFY = DB / "verify_118.sql"
KETTE_BIS_117 = (UNTERBAU_112, UNTERBAU_117, M096, M098, M099, M100, M101, M102, M106, M112, M115, M116, M117)

KOPF = "-- RUNBOOK: nach 117. Idempotent, eine Transaktion. Danach verify_118 (in ROLLBACK)."
REGEL = "-- 094, 095, 104, 107, 108, 110 und 117 nie erneut einspielen ohne danach 118."

TABELLE = "video_szenen_fassungen"
# Name -> Signatur (fuer REVOKE und has_function_privilege)
NEU = {
    "video_wuensche_eintragen": "marketing.video_wuensche_eintragen(uuid, int[], text, boolean, text)",
    "video_ton_vormerken": "marketing.video_ton_vormerken(uuid, int[], boolean)",
    "video_vorgemerkt": "marketing.video_vorgemerkt(uuid)",
    "_video_ganz_sperren": "marketing._video_ganz_sperren(uuid)",
    "video_vorgemerkt_anwenden": "marketing.video_vorgemerkt_anwenden(uuid, text)",
    "video_verbessern_gesehen": "marketing.video_verbessern_gesehen(uuid, jsonb)",
    "video_fassungen": "marketing.video_fassungen(uuid)",
    "video_abnahme_merken": "marketing.video_abnahme_merken(uuid)",
}
TRIGGER_FUNKTIONEN = {
    "_video_szene_fassung_merken": "marketing._video_szene_fassung_merken()",
    "_video_szene_ton_weg": "marketing._video_szene_ton_weg()",
}

# Das Einzige, was 118 an der Loesch-Funktion aus 117 aendert, direkt vor dem Loeschen der Szenen
LOESCH_ZUSATZ = (
    "  -- 118: Fassungen der Szenen; ohne eigenen Zaehler, die Antwort behaelt ihre Schluessel\n"
    "  DELETE FROM marketing.video_szenen_fassungen f USING marketing.video_werke w\n"
    "   WHERE f.auftrag = w.auftrag AND w.mandant = p_mandant;\n"
)
LOESCH_ANKER = "  DELETE FROM marketing.video_szenen s USING marketing.video_werke w\n"


def _sql() -> str:
    return M118.read_text(encoding="utf-8")


def _verify() -> str:
    return VERIFY.read_text(encoding="utf-8")


# --- statisch --------------------------------------------------------------------------------------------------------

def test_kopf_regel_und_eine_transaktion():
    s = _sql()
    assert s.splitlines()[:2] == [KOPF, REGEL]
    zeilen = _code_zeilen(s)
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_regel_nennt_jede_migration_die_die_loesch_funktion_neu_schreibt():
    schreiben = sorted(
        p.name[:3] for p in DB.glob("[0-9][0-9][0-9]_*.sql")
        if p.name[:3] < "118" and re.search(rf"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+marketing\.{LOESCHEN}\(",
                                            _ohne_kommentare(p.read_text(encoding="utf-8"))))
    assert re.findall(r"\d{3}", REGEL.split("nie erneut")[0]) == schreiben


def test_118_loeschfunktion_ist_117_plus_genau_der_zusatz():
    alt = _definition(M117.read_text(encoding="utf-8"), LOESCHEN)
    neu = _definition(_sql(), LOESCHEN)
    assert LOESCH_ZUSATZ + LOESCH_ANKER in neu
    assert neu.replace(LOESCH_ZUSATZ, "", 1) == alt


def test_keine_vorhandene_videofunktion_ersetzt():
    code = _ohne_kommentare(_sql())
    namen = re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+([\w.]+)\(", code)
    assert sorted(namen) == sorted(f"marketing.{n}" for n in [*NEU, *TRIGGER_FUNKTIONEN, LOESCHEN])
    assert not re.search(r"CREATE\s+FUNCTION", code)


def test_rechte_nur_entzogen():
    code = _ohne_kommentare(_sql())
    assert sorted(re.findall(r"^REVOKE ALL ON FUNCTION ([^;]*) FROM PUBLIC;", code, flags=re.MULTILINE)) == sorted(
        [*NEU.values(), *TRIGGER_FUNKTIONEN.values()])
    assert f"REVOKE ALL ON TABLE marketing.{TABELLE} FROM PUBLIC, anon, authenticated, sales_app;" in code
    assert not re.search(r"\bGRANT\b|SECURITY\s+DEFINER", code, flags=re.IGNORECASE)


def test_verify_118_in_rollback_und_zusammen_eine_transaktion():
    """Die Klammern stehen allein auf ihrer Zeile: sonst uebersaehe migration_probe.zusammensetzen ein COMMIT und die
    Probe auf der echten Datenbank schriebe fest."""
    zeilen = _code_zeilen(_verify())
    assert zeilen[0] == "BEGIN;" and zeilen[-1] == "ROLLBACK;"
    probe = _ohne_rumpfe(zusammensetzen([str(M118), str(VERIFY)]))
    assert re.findall(r"\b(BEGIN|COMMIT|ROLLBACK)\b", probe, flags=re.IGNORECASE) == ["BEGIN", "ROLLBACK"]
    assert _code_zeilen(probe)[0] == "BEGIN;" and _code_zeilen(probe)[-1] == "ROLLBACK;"


# --- Wegwerf-Postgres ------------------------------------------------------------------------------------------------

_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg118") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        for datei in (*KETTE_BIS_117, M118, M118):                                         # 118 zweimal
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        yield p
    assert not (ordner / "postmaster.pid").exists()


def _probe(pg, rumpf: str, name: str) -> None:
    """rumpf in einer Transaktion mit ROLLBACK; darin das Werk w mit zwei fertigen Szenen (Text "Probetext")."""
    _lauf(pg, HILFEN_SQL + _werk("w", "t118") + rumpf, name)


def _q(text: str | None) -> str:
    return "NULL" if text is None else "'" + text.replace("'", "''") + "'"


def _ist(ausdruck: str, erwartet: object) -> str:
    """DO-Block: der jsonb-Ausdruck hat genau diesen Wert; sonst Abbruch mit dem Wert, den er hat."""
    return (f"DO $$ DECLARE r jsonb := ({ausdruck}); BEGIN\n"
            f"  IF coalesce(r, 'null') IS DISTINCT FROM {_q(json.dumps(erwartet))}::jsonb THEN "
            f"RAISE EXCEPTION 'ist %', r; END IF;\nEND $$;\n")


def _nrs(nrs: list[int] | None) -> str:
    return "NULL::int[]" if nrs is None else f"'{{{','.join(map(str, nrs))}}}'::int[]"


def _eintragen(nrs: list[int] | None, wunsch: str | None, ersetzen: bool = False, bisher: str | None = None,
               a: str = _a("w")) -> str:
    return (f"marketing.video_wuensche_eintragen({a}, {_nrs(nrs)}, {_q(wunsch)}, {str(ersetzen).lower()}, "
            f"{_q(bisher)})")


def _vormerken(nrs: list[int] | None, an: bool = True) -> str:
    return f"marketing.video_ton_vormerken({_a('w')}, {_nrs(nrs)}, {str(an).lower()})"


LESEN = f"marketing.video_vorgemerkt({_a('w')})"


def _anwenden(marke: str = f"{LESEN}->>'marke'") -> str:
    """Ohne marke: mit der Marke von jetzt."""
    return f"marketing.video_vorgemerkt_anwenden({_a('w')}, {marke})"


def _gesehen(erwartet: dict | None, a: str = _a("w")) -> str:
    return f"marketing.video_verbessern_gesehen({a}, {_q(None if erwartet is None else json.dumps(erwartet))}::jsonb)"


def _s(nr: int) -> str:
    return f"pg_temp.s115({_a('w')}, {nr})"


def _feld(nr: int, feld: str) -> str:
    return f"SELECT to_jsonb(s)->'{feld}' FROM marketing.video_szenen s WHERE id = {_s(nr)}"


def _fassungen(*felder: str, wo: str = "true") -> str:
    """Die Fassungen des Werks in ihrer Reihenfolge, je Zeile die genannten Felder als Liste."""
    werte = ", ".join(f"f->'{x}'" for x in felder)
    return (f"SELECT coalesce(jsonb_agg(jsonb_build_array({werte}) ORDER BY o), '[]') "
            f"FROM jsonb_array_elements(marketing.video_fassungen({_a('w')})) WITH ORDINALITY x(f, o) WHERE {wo}")


def _stand(a: str) -> str:
    """Alles, was zum Werk gehoert: Werk, Szenen, Vorschlaege, Fassungen, Auftrag."""
    return ("jsonb_build_array(\n"
            f"  (SELECT to_jsonb(w) FROM marketing.video_werke w WHERE auftrag = {a}),\n"
            f"  (SELECT jsonb_agg(to_jsonb(s) ORDER BY nr) FROM marketing.video_szenen s WHERE auftrag = {a}),\n"
            f"  (SELECT jsonb_agg(to_jsonb(v) ORDER BY kennung) FROM marketing.video_vorschlaege v "
            f"WHERE auftrag = {a}),\n"
            f"  marketing.video_fassungen({a}),\n"
            f"  (SELECT to_jsonb(x) FROM auftrag.auftraege x WHERE id = {a}))")


def _merken(name: str) -> str:
    """Den Stand des Werks unter name ablegen."""
    return f"CREATE TEMP TABLE {name} AS SELECT {_stand(_a('w'))} AS x;\n"


def _unveraendert(name: str) -> str:
    return (_merken("jetzt") + _pruefe(f"(SELECT x FROM {name}) = (SELECT x FROM jetzt)", "geaendert")
            + "DROP TABLE jetzt;\n")


def _text(nr: int, text: str) -> str:
    """Der Arbeiter schreibt den Text einer Szene in geplant."""
    return _pruefe(f"marketing.video_szene_text_setzen({_s(nr)}, jsonb_build_object('sprechtext', {_q(text)})) "
                   "IS NOT NULL", "Text nicht gesetzt")


def _abgelehnt(grund: str, szenen: list | None = None) -> dict:
    return {"ok": False, "grund": grund} if szenen is None else {"ok": False, "grund": grund, "szenen": szenen}


# --- Fassungen -------------------------------------------------------------------------------------------------------

@_OHNE_PG
def test_zweimal_einspielen_und_verify(pg):
    assert "verify_118 ok" in pg.ausfuehren(_verify())
    assert "verify_118 ok" in pg.ausfuehren(zusammensetzen([str(M118), str(VERIFY)]))
    felder = ("nr", "herkunft", "sprechtext", "gliederung_fassung", "fassung", "wunsch", "abgenommen_am")
    bestand = [[1, "bestand", "Probetext", 1, 1, None, None]]                  # Szene 2 hat keinen Text
    _probe(pg, f"UPDATE marketing.video_szenen SET sprechtext = ' ' WHERE id = {_s(2)};\n"
           + f"DELETE FROM marketing.{TABELLE};\n"                             # wie vor 118
           + _ohne_klammer(M118) + _ist(_fassungen(*felder), bestand)
           + _pruefe(f"marketing.video_szene_ton_neu({_s(1)})", "Ton neu")
           + _ohne_klammer(M118) + _ist(_fassungen(*felder), bestand), "bestand")


@_OHNE_PG
def test_jede_textfassung_bleibt(pg):
    """Agent, Betreiber und neues Bild: je eine Zeile mit Text, Bild, Wunsch und Herkunft."""
    _probe(pg, f"SELECT marketing.video_szene_neu_mit_wunsch({_s(1)}, 'Kuerzer');\n" + _text(1, "Zwei")
           + _pruefe(f"marketing.video_szene_text_selbst({_s(1)}, 'Drei', 2)", "eigener Text")
           + "UPDATE marketing.video_szenen SET stand = 'geplant', rueckgabe_von = 'clip', wunsch = 'Anderes Bild' "
             f"WHERE id = {_s(1)};\n"
           + _pruefe(f"marketing.video_szene_bild_setzen({_s(1)}, 'clip', '{{\"titel\": \"Neu\"}}')", "Bild")
           + _ist(_fassungen("nr", "fassung", "herkunft", "sprechtext", "bildart", "bild", "wunsch",
                             wo="f->>'nr' = '1'"),
                  [[1, 1, "agent", "Probetext", "slide", {}, None],
                   [1, 2, "agent", "Zwei", "slide", {}, "Kuerzer"],
                   [1, 3, "selbst", "Drei", "slide", {}, None],
                   [1, 3, "bild", "Drei", "clip", {"titel": "Neu"}, "Anderes Bild"]]), "text")


@_OHNE_PG
def test_eigener_text_nennt_keinen_wunsch(pg):
    """Ein offener Wunsch an den Agenten hat nicht zum eigenen Text des Betreibers gefuehrt."""
    _probe(pg, f"UPDATE marketing.video_szenen SET wunsch = 'Offen' WHERE id = {_s(1)};\n"
           + _pruefe(f"marketing.video_szene_text_selbst({_s(1)}, 'Meiner', 1)", "eigener Text")
           + _ist(_fassungen("herkunft", "wunsch", wo="f->>'fassung' = '2'"), [["selbst", None]]), "selbst")


@_OHNE_PG
def test_ton_neu_ergibt_keine_fassung(pg):
    _probe(pg, _merken("vor") + _pruefe(f"marketing.video_szene_ton_neu({_s(1)})", "Ton neu")
           + _pruefe(f"marketing.video_fassungen({_a('w')}) = (SELECT x->3 FROM vor)", "Fassung entstanden"), "tonneu")


@_OHNE_PG
def test_fassungen_ueberstehen_ganz_neu(pg):
    _probe(pg, _merken("vor") + _pruefe(f"marketing.video_ganz_neu({_a('w')}, 'Anders')", "Ganz neu")
           + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = {_a('w')})", "Szenen da")
           + _ist(_fassungen("nr"), [[1], [2]])
           + _pruefe(f"marketing.video_fassungen({_a('w')}) = (SELECT x->3 FROM vor)", "Fassungen geaendert"),
           "ganzneu")


@_OHNE_PG
def test_fassungen_ohne_werk_leer(pg):
    _probe(pg, _ist("marketing.video_fassungen(md5('unbekannt')::uuid)", []), "leer")


# --- Abnahme ---------------------------------------------------------------------------------------------------------

ABNEHMEN = f"to_jsonb(marketing.video_abnahme_merken({_a('w')}))"
ABGENOMMEN = _fassungen("nr", "fassung", wo="f->>'abgenommen_am' IS NOT NULL")


@_OHNE_PG
def test_abnahme_trifft_nur_die_juengste_fassung(pg):
    _probe(pg, f"SELECT marketing.video_szene_neu_mit_wunsch({_s(1)}, 'Kuerzer');\n" + _text(1, "Zwei")
           + _pruefe(f"marketing.video_szene_ton_neu({_s(2)})", "Ton neu")
           + _ist(ABNEHMEN, 2) + _ist(ABGENOMMEN, [[1, 2], [2, 1]]) + _ist(ABNEHMEN, 0), "abnahme")


@_OHNE_PG
def test_abnahme_nimmt_bei_gleicher_fassung_die_hoechste_variante(pg):
    _probe(pg, f"UPDATE marketing.video_szenen SET stand = 'geplant', rueckgabe_von = 'clip' WHERE id = {_s(1)};\n"
           + _pruefe(f"marketing.video_szene_bild_setzen({_s(1)}, 'clip', '{{}}')", "Bild")
           + _ist(ABNEHMEN, 2)
           + _ist(_fassungen("nr", "herkunft", wo="f->>'abgenommen_am' IS NOT NULL"), [[1, "bild"], [2, "agent"]]),
           "abnahmebild")


@_OHNE_PG
def test_abnahme_bleibt_nach_spaeterer_aenderung(pg):
    frueher = "'2026-01-02 03:04:05+00'"
    _probe(pg, _ist(ABNEHMEN, 2)
           + f"UPDATE marketing.{TABELLE} SET abgenommen_am = {frueher} WHERE auftrag = {_a('w')};\n"
           + f"SELECT marketing.video_szene_neu_mit_wunsch({_s(1)}, 'Kuerzer');\n" + _text(1, "Zwei")
           + _ist(ABGENOMMEN, [[1, 1], [2, 1]])
           + _ist(ABNEHMEN, 1) + _ist(ABGENOMMEN, [[1, 1], [1, 2], [2, 1]])
           + _pruefe(f"(SELECT count(*) FROM marketing.{TABELLE} WHERE auftrag = {_a('w')} "
                     f"AND abgenommen_am = {frueher}) = 2", "Zeitpunkt ueberschrieben"), "abnahme2")


# --- Wuensche eintragen ----------------------------------------------------------------------------------------------

@_OHNE_PG
def test_anhaengen_ersetzen_leeren(pg):
    anders = _abgelehnt("bisher", [{"nr": 1, "wunsch": "a\nb"}])
    _probe(pg, _ist(_eintragen([2, 1, 2], " a\r\n"), {"ok": True, "szenen": [
               {"nr": 1, "wunsch": "a", "vorher": None}, {"nr": 2, "wunsch": "a", "vorher": None}]})
           + _ist(_eintragen([1], "b"), {"ok": True, "szenen": [{"nr": 1, "wunsch": "a\nb", "vorher": "a"}]})
           + _ist(_eintragen([1], "b"), {"ok": True, "szenen": [{"nr": 1, "wunsch": "a\nb", "vorher": "a\nb"}]})
           + _merken("vor")
           + _ist(_eintragen([1, 2], "c", True, "a"), anders)
           + _ist(_eintragen([1], "", True, None), anders)
           + _ist(_eintragen([1], " \n"), _abgelehnt("leer", []))
           + _unveraendert("vor")
           + _ist(_eintragen([1], "c", True, "a\nb"),
                  {"ok": True, "szenen": [{"nr": 1, "wunsch": "c", "vorher": "a\nb"}]})
           + _ist(_feld(1, "wunsch_entwurf"), "c")
           + _ist(_eintragen([1], "", True, "c"), {"ok": True, "szenen": [{"nr": 1, "wunsch": None, "vorher": "c"}]})
           + _ist(_feld(1, "wunsch_entwurf"), None) + _ist(_feld(2, "wunsch_entwurf"), "a"), "anhaengen")


@_OHNE_PG
def test_gleiches_ende_ist_nicht_derselbe_wunsch(pg):
    """Nur ein Wunsch, der schon als eigene Zeile am Ende steht, wird nicht wiederholt."""
    _probe(pg, f"SELECT {_eintragen([1], 'Musik nicht lauter')};\n"
           + _ist(f"{_eintragen([1], 'lauter')}->'szenen'->0->'wunsch'", "Musik nicht lauter\nlauter"), "ende")


@_OHNE_PG
def test_bisher_mit_windows_zeilenenden_passt(pg):
    """Die Pruefseite speichert ueber ein Formular, also mit CRLF; der Chat nennt denselben Text mit LF."""
    _probe(pg, f"SELECT marketing.video_szene_wunsch_entwurf({_s(1)}, E'a\\r\\nb');\n"
           + f"SELECT marketing.video_szene_wunsch_entwurf({_s(2)}, E'a\\nb');\n"
           + _ist(_eintragen([1], "c", True, "a\nb"),
                  {"ok": True, "szenen": [{"nr": 1, "wunsch": "c", "vorher": "a\nb"}]})
           + _ist(_eintragen([2], "d\re", True, "a\r\nb "),
                  {"ok": True, "szenen": [{"nr": 2, "wunsch": "d\ne", "vorher": "a\nb"}]}), "crlf")


@_OHNE_PG
def test_zu_lang_schreibt_keine_szene(pg):
    _probe(pg, f"SELECT marketing.video_szene_wunsch_entwurf({_s(2)}, repeat('x', 1999));\n" + _merken("vor")
           + _ist(_eintragen([1, 2], "b"), _abgelehnt("zu_lang", [{"nr": 2, "wunsch": "x" * 1999}]))
           + _ist(_eintragen([1], "y" * 2001), _abgelehnt("zu_lang", [{"nr": 1, "wunsch": None}]))
           + _unveraendert("vor")
           + _pruefe(f"({_eintragen([1], 'y' * 2000)}->>'ok')::boolean", "2000 Zeichen abgelehnt"), "lang")


@_OHNE_PG
def test_unbekannte_szene_schreibt_keine(pg):
    _probe(pg, _merken("vor")
           + _ist(_eintragen([1, 9, 9], "a"), _abgelehnt("szene", [{"nr": 9, "wunsch": None}]))
           + _ist(_eintragen([], "a"), _abgelehnt("szene", []))
           + _ist(_eintragen(None, "a"), _abgelehnt("szene", []))
           + _ist(_vormerken([1, 9]), _abgelehnt("szene", [{"nr": 9}]))
           + _unveraendert("vor")
           + _ist(_eintragen([1], "a", a="md5('unbekannt')::uuid"), _abgelehnt("zu", [])), "szene")


# --- Ton-Vermerk -----------------------------------------------------------------------------------------------------

@_OHNE_PG
def test_ton_nur_bei_fertiger_szene(pg):
    """Der Vermerk aendert nur die eine Spalte; mit dem Zuruecknehmen steht alles wieder wie vorher."""
    _probe(pg, f"SELECT marketing.video_szene_neu_mit_wunsch({_s(2)}, 'Kuerzer');\n" + _merken("vor")
           + _ist(_vormerken([1, 2]), _abgelehnt("nicht_fertig", [{"nr": 2}]))
           + f"UPDATE marketing.video_szenen SET fehler = 'x' WHERE id = {_s(1)};\n"
           + _ist(_vormerken([1]), _abgelehnt("nicht_fertig", [{"nr": 1}]))
           + f"UPDATE marketing.video_szenen SET fehler = NULL WHERE id = {_s(1)};\n"
           + _unveraendert("vor")
           + _ist(_vormerken([1, 1]), {"ok": True, "szenen": [{"nr": 1}]}) + _ist(_feld(1, "ton_vorgemerkt"), True)
           + _ist(_vormerken([1, 2], False), {"ok": True, "szenen": [{"nr": 1}, {"nr": 2}]})
           + _unveraendert("vor"), "ton")


@_OHNE_PG
def test_vermerk_faellt_weg_wenn_die_szene_neu_entsteht(pg):
    _probe(pg, f"SELECT {_vormerken([1, 2])};\n"
           + _pruefe(f"marketing.video_szene_text_selbst({_s(1)}, 'Meiner', 1)", "eigener Text")
           + _ist(_feld(1, "ton_vorgemerkt"), False) + _ist(_feld(2, "ton_vorgemerkt"), True), "weg")


# --- Vorgemerktes lesen und anwenden ---------------------------------------------------------------------------------

@_OHNE_PG
def test_vorgemerkt_zeigt_eintraege_und_alle_szenen(pg):
    _probe(pg, _pruefe("marketing.video_vorgemerkt(md5('unbekannt')::uuid) IS NULL", "ohne Werk")
           + _ist(f"{LESEN}->'szenen'", [])
           + f"SELECT {_vormerken([2])};\n"
           + _pruefe(f"{LESEN}->>'marke' ~ '^[0-9a-f]{{32}}$'", "Marke")
           + _ist(f"{LESEN} - 'marke'", {"gesendet": False,
                                         "szenen": [{"nr": 2, "kurz": "s2", "wunsch": None, "ton": True}],
                                         "alle": [{"nr": 1, "wunsch": None}, {"nr": 2, "wunsch": None}]})
           + f"SELECT {_eintragen([1], 'a')};\n"
           + _ist(f"{LESEN}->'szenen'", [{"nr": 1, "kurz": "s1", "wunsch": "a", "ton": False},
                                         {"nr": 2, "kurz": "s2", "wunsch": None, "ton": True}])
           + _ist(f"{LESEN}->'alle'", [{"nr": 1, "wunsch": "a"}, {"nr": 2, "wunsch": None}]), "lesen")


@_OHNE_PG
def test_anwenden_wunsch_und_ton(pg):
    """Szene 1 hat Wunsch und Vermerk (der Wunsch zaehlt, genau einmal), Szene 2 nur den Vermerk."""
    _probe(pg, f"SELECT {_vormerken([1, 2])}, {_eintragen([1], 'Kuerzer')};\n"
           + _ist(_anwenden(), {"ok": True, "szenen": 2})
           + _ist("SELECT jsonb_agg(jsonb_build_array(stand, wunsch, wunsch_entwurf, variante, fassung, "
                  f"ton_vorgemerkt) ORDER BY nr) FROM marketing.video_szenen WHERE auftrag = {_a('w')}",
                  [["geplant", "Kuerzer", None, 0, 1, False], ["text_ok", None, None, 1, 1, False]])
           + _ist(f"{LESEN}->'szenen'", []), "anwenden")


@_OHNE_PG
def test_anwenden_nur_ton_zaehlt_den_deckel_nicht_neu(pg):
    """Nur Vermerke: wie der Knopf "Nur Ton neu", video_verbessern laeuft nicht (es begaenne eine neue Fassung)."""
    _probe(pg, f"UPDATE auftrag.auftraege SET stand = 'wartet_freigabe' WHERE id = {_a('w')};\n"
           + f"UPDATE marketing.video_werke SET aufrufe = 7 WHERE auftrag = {_a('w')};\n"
           + f"SELECT {_vormerken([2])};\n" + _ist(_anwenden(), {"ok": True, "szenen": 1})
           + _ist(_feld(1, "stand"), "fertig") + _ist(_feld(2, "stand"), "text_ok")
           + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {_a('w')}) = 'werkbank'", "Auftrag")
           + _pruefe(f"(SELECT aufrufe_basis FROM marketing.video_werke WHERE auftrag = {_a('w')}) = 0", "Deckel"),
           "nurton")


MARKE_ALT = f"CREATE TEMP TABLE alt AS SELECT {LESEN}->>'marke' AS m;\n"
MIT_ALTER = _anwenden("(SELECT m FROM alt)")


@_OHNE_PG
@pytest.mark.parametrize("aenderung", [
    f"SELECT {_eintragen([1], 'c')};\n",
    f"SELECT marketing.video_szene_wunsch_entwurf({_s(2)}, 'b');\n",
    f"SELECT {_vormerken([1])};\n",
    f"UPDATE marketing.video_szenen SET fassung = fassung + 1 WHERE id = {_s(1)};\n",
    f"UPDATE marketing.video_szenen SET variante = variante + 1 WHERE id = {_s(1)};\n",
    f"UPDATE marketing.video_werke SET gliederung_fassung = 9 WHERE auftrag = {_a('w')};\n",
], ids=["wunsch", "neuer_eintrag", "vermerk", "fassung", "variante", "gliederung"])
def test_anwenden_mit_alter_marke_aendert_nichts(pg, aenderung):
    _probe(pg, f"SELECT {_eintragen([1], 'a')};\n" + MARKE_ALT + aenderung + _merken("vor")
           + _ist(MIT_ALTER, _abgelehnt("geaendert")) + _ist(_anwenden("NULL"), _abgelehnt("geaendert"))
           + _unveraendert("vor"), "alt")


@_OHNE_PG
def test_zweites_ja_ist_leer_oder_geaendert(pg):
    _probe(pg, f"SELECT {_eintragen([1], 'a')};\n" + MARKE_ALT
           + _ist(MIT_ALTER, {"ok": True, "szenen": 1}) + _ist(MIT_ALTER, _abgelehnt("leer"))
           + f"SELECT {_eintragen([2], 'b')};\n" + _ist(MIT_ALTER, _abgelehnt("geaendert")), "zweites")


@_OHNE_PG
def test_anwenden_ganz_oder_gar_nicht(pg):
    """Laesst sich der Ton einer Szene nicht neu setzen, ist auch der Wunsch der anderen nicht angewendet."""
    _probe(pg, f"SELECT {_eintragen([1], 'a')}, {_vormerken([2])};\n" + _merken("vor")
           + "CREATE OR REPLACE FUNCTION marketing.video_szene_ton_neu(p_szene uuid) RETURNS boolean "
             "LANGUAGE sql AS $f$ SELECT false $f$;\n"
           + f"DO $$ BEGIN\n  PERFORM {_anwenden()};\n  RAISE EXCEPTION 'angenommen';\n"
             "EXCEPTION WHEN raise_exception THEN\n"
             "  IF SQLERRM NOT LIKE '118: Szene 2 %' THEN RAISE; END IF;\nEND $$;\n"
           + _unveraendert("vor"), "ganz")


@_OHNE_PG
@pytest.mark.parametrize("ende, gesendet", [
    ("ergebnis = ergebnis || '{\"gesendet\": true}'", True), ("stand = 'fertig'", True),
    ("stand = 'abgebrochen'", False)], ids=["gesendet", "fertig", "abgebrochen"])
def test_gesendet_lehnt_alles_ab(pg, ende, gesendet):
    _probe(pg, f"SELECT {_eintragen([1], 'a')}, {_vormerken([2])};\n"
           + f"UPDATE auftrag.auftraege SET {ende} WHERE id = {_a('w')};\n" + _merken("vor")
           + _ist(_eintragen([1], "b"), _abgelehnt("zu", [])) + _ist(_vormerken([1]), _abgelehnt("zu", []))
           + _ist(_anwenden(), _abgelehnt("zu")) + _ist(_gesehen({"1": "a"}), _abgelehnt("zu", []))
           + _ist(f"{LESEN}->'gesendet'", gesendet)
           + _unveraendert("vor")
           + _ist(_vormerken([2], False), {"ok": True, "szenen": [{"nr": 2}]}), "zu")     # zuruecknehmen geht immer


# --- Verbessern: nur, was die Seite zeigte ---------------------------------------------------------------------------

@_OHNE_PG
@pytest.mark.parametrize("erwartet, szenen", [
    (None, [{"nr": 1, "wunsch": "A\nB"}]), ({}, [{"nr": 1, "wunsch": "A\nB"}]),
    ({"1": "", "2": ""}, [{"nr": 1, "wunsch": "A\nB"}]), ({"1": "A B"}, [{"nr": 1, "wunsch": "A\nB"}]),
    ({"1": "A\nB", "2": "c"}, [{"nr": 2, "wunsch": None}]),
    ({"2": "c", "9": "d"}, [{"nr": 1, "wunsch": "A\nB"}, {"nr": 2, "wunsch": None}, {"nr": 9, "wunsch": None}]),
], ids=["null", "nichts", "leer", "anders", "fehlt", "mehrere"])
def test_gesehen_aendert_sonst_nichts(pg, erwartet, szenen):
    _probe(pg, f"SELECT marketing.video_szene_wunsch_entwurf({_s(1)}, E'A\\r\\nB');\n" + _merken("vor")
           + _ist(_gesehen(erwartet), _abgelehnt("geaendert", szenen)) + _unveraendert("vor"), "gesehen")


@_OHNE_PG
def test_gesehen_wendet_an_und_vergleicht_lf_und_getrimmt(pg):
    """Gespeichert ist CRLF mit Rand, erwartet LF und umgekehrt. Ohne Wuensche laeuft Verbessern wie bisher (0)."""
    _probe(pg, _ist(_gesehen({}), {"ok": True, "szenen": 0})
           + f"UPDATE marketing.video_szenen SET wunsch_entwurf = E' A\\r\\nB\\n' WHERE id = {_s(1)};\n"
           + f"UPDATE marketing.video_szenen SET wunsch_entwurf = E'C\\nD' WHERE id = {_s(2)};\n"
           + _ist(_gesehen({"1": "A\nB", "2": "\tC\r\nD "}), {"ok": True, "szenen": 2})
           + _ist(_feld(1, "stand"), "geplant") + _ist(_feld(2, "stand"), "geplant"), "gesehen")


# --- Wettlaeufe -----------------------------------------------------------------------------------------------------

_WL = "(SELECT a FROM wl118)"
_WL_S1 = f"(SELECT id FROM marketing.video_szenen WHERE auftrag = {_WL} AND nr = 1)"
_SZENE_GESPERRT = f"SELECT 1 FROM marketing.video_szenen WHERE id = {_WL_S1} FOR UPDATE;\n"


@contextmanager
def _wl_werk(pg, vorher: str, n: int = 2) -> Iterator[None]:
    """Ein festgeschriebenes Werk mit n fertigen Szenen, danach wieder weg. wl118 nennt Werk, Marke und Stand nach
    vorher; Szene 1 hat einen Wunsch-Entwurf."""
    pg.ausfuehren("BEGIN;\n" + HILFEN_SQL + "CREATE TABLE wl118 (a uuid, marke text, stand jsonb);\n"
                  f"INSERT INTO wl118 SELECT pg_temp.werk115('t118wl', {n});\n" + vorher
                  + f"SELECT marketing.video_szene_wunsch_entwurf({_WL_S1}, 'Heller');\n"
                  f"UPDATE wl118 SET marke = marketing.video_vorgemerkt(a)->>'marke', stand = {_stand(_WL)};\n"
                  "COMMIT;\n")
    try:
        yield
    finally:
        pg.ausfuehren(f"DELETE FROM marketing.{TABELLE} WHERE auftrag = {_WL};\n"
                      f"DELETE FROM marketing.video_vorschlaege WHERE auftrag = {_WL};\n"
                      f"DELETE FROM marketing.video_szenen WHERE auftrag = {_WL};\n"
                      f"DELETE FROM marketing.video_werke WHERE auftrag = {_WL};\n"
                      f"DELETE FROM auftrag.auftraege WHERE id = {_WL};\n"
                      "DELETE FROM marketing.mandanten WHERE id = 'markeb';\nDROP TABLE wl118;\n")


class _Sitzung(threading.Thread):
    """Eine weitere Sitzung; aus ist ihre Ausgabe oder ihr Fehler."""

    def __init__(self, pg, sql: str) -> None:
        super().__init__()
        self._pg, self._sql, self.aus = pg, sql, ""
        self.start()

    def run(self) -> None:
        try:
            self.aus = self._pg.ausfuehren(self._sql)
        except RuntimeError as e:
            self.aus = str(e)


def _warte_bis(pg, sitzung: _Sitzung, n: int, wo: str) -> None:
    """Bis n Sitzungen im Zustand wo (pg_stat_activity) sind; sitzung muss dabei noch laufen."""
    frist = time.monotonic() + 30
    while f"sitzungen={n}\n" not in pg.ausfuehren(
            f"SELECT 'sitzungen=' || count(*) FROM pg_stat_activity WHERE {wo} AND pid <> pg_backend_pid();"):
        assert sitzung.is_alive() and time.monotonic() < frist, sitzung.aus
        time.sleep(0.05)


def _wettlauf(pg, vorher: str, haelt: str, aktion: str, dann: str, sekunden: int = 2) -> tuple[str, str]:
    """Eine andere Sitzung fuehrt haelt aus, schlaeft und ruft dann aktion auf; waehrend sie schlaeft, laeuft hier dann.
    Beide schreiben fest. -> (Ausgabe oder Fehler der anderen mit "erst=<Wert von aktion>", Ausgabe von dann)"""
    with _wl_werk(pg, vorher):
        andere = _Sitzung(pg, f"BEGIN;\n{haelt}SELECT pg_sleep({sekunden});\n"
                              f"DO $$ BEGIN RAISE NOTICE 'erst=%', {aktion}; END $$;\nCOMMIT;\n")
        try:
            _warte_bis(pg, andere, 1, "query LIKE 'SELECT pg_sleep(%'")
            aus = pg.ausfuehren(dann)
        finally:
            andere.join(60)
        return andere.aus, aus


def _schlange(pg, nr: int, erste: str, zweite: str) -> tuple[str, str]:
    """Eine Sitzung haelt Szene nr, bis erste und danach zweite (je eine eigene Sitzung) auf eine Sperre warten, und
    gibt sie dann frei. -> ihre Ausgaben oder Fehler"""
    halter = _Sitzung(pg, f"BEGIN;\nSELECT 1 FROM marketing.video_szenen WHERE id = {_wl_szene(nr)} FOR UPDATE;\n"
                          "DO $$ BEGIN\n  FOR i IN 1..200 LOOP\n    PERFORM pg_stat_clear_snapshot();\n"
                          "    EXIT WHEN (SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock') = 2;\n"
                          "    PERFORM pg_sleep(0.05);\n  END LOOP;\nEND $$;\nCOMMIT;\n")
    sitzungen = [halter]
    try:
        _warte_bis(pg, halter, 1, "wait_event = 'PgSleep'")
        sitzungen.append(_Sitzung(pg, erste))
        _warte_bis(pg, sitzungen[1], 1, "wait_event_type = 'Lock'")
        sitzungen.append(_Sitzung(pg, zweite))
    finally:
        for x in sitzungen:
            x.join(60)
    return sitzungen[1].aus, sitzungen[2].aus


_WL_ANWENDEN = "SELECT 'dann=' || (marketing.video_vorgemerkt_anwenden(a, marke)->>'grund') FROM wl118;\n"


@_OHNE_PG
@pytest.mark.parametrize("vorher, haelt, aktion, grund", [
    ("", _SZENE_GESPERRT, f"marketing.video_szene_ton_neu({_WL_S1})", "geaendert"),
    (f"SELECT marketing.video_szene_neu_mit_wunsch({_WL_S1}, 'Kuerzer');\n", _SZENE_GESPERRT,
     f"marketing.video_szene_text_setzen({_WL_S1}, '{{\"sprechtext\": \"Zwei\"}}') IS NOT NULL", "geaendert"),
    ("", f"SELECT 1 FROM marketing.video_werke WHERE auftrag = {_WL} FOR UPDATE;\n",
     f"(marketing.video_verbessern({_WL})->>'ok')::boolean", "leer"),
], ids=["ton_neu", "arbeiter_schreibt_text", "verbessern"])
def test_anwenden_verklemmt_nicht(pg, vorher, haelt, aktion, grund):
    """Eine andere Sitzung steht mitten in ihrer Sperrfolge: "Nur Ton neu" und der Arbeiter halten die Szene und
    brauchen noch das Werk, Verbessern haelt das Werk und braucht noch die Szenen. Anwenden wartet, ohne dabei etwas
    festzuhalten: die andere kommt durch, danach passt die Marke nicht mehr."""
    erst, dann = _wettlauf(pg, vorher, haelt, aktion, _WL_ANWENDEN)
    assert "erst=t" in erst, erst
    assert f"dann={grund}" in dann


@_OHNE_PG
def test_anwenden_gibt_nach_fuenf_sekunden_auf(pg):
    """Zu lange belegt: ein eigener Grund, denn vorgemerkt ist noch dasselbe, und geschrieben ist nichts."""
    erst, dann = _wettlauf(pg, "", _SZENE_GESPERRT, "true",
                           _WL_ANWENDEN + f"SELECT 'gleich=' || (stand = {_stand(_WL)}) FROM wl118;\n", sekunden=9)
    assert "erst=t" in erst, erst
    assert "dann=belegt" in dann and "gleich=true" in dann


def _wl_gesehen(erwartet: dict) -> str:
    return f"SELECT 'dann=' || {_gesehen(erwartet, _WL)}::text;\n"


_WERK_GESPERRT = f"SELECT 1 FROM marketing.video_werke WHERE auftrag = {_WL} FOR UPDATE;\n"


@_OHNE_PG
def test_gesehen_nimmt_nichts_mit_was_beim_warten_dazukommt(pg):
    """Das Werk ist gesperrt, "Verbessern" wartet mit dem Wunsch zu Szene 1; dabei traegt der Chat Szene 2 ein."""
    dazu = f"marketing.video_wuensche_eintragen({_WL}, '{{2}}', 'aus dem Chat', false, NULL)"
    erst, dann = _wettlauf(pg, "", _WERK_GESPERRT, f"({dazu}->>'ok')::boolean",
                           _wl_gesehen({"1": "Heller", "2": ""})
                           + f"SELECT 'geplant=' || count(*) FROM marketing.video_szenen WHERE auftrag = {_WL} "
                             "AND stand = 'geplant';\n")
    assert "erst=t" in erst, erst
    assert 'dann={"ok": false, "grund": "geaendert", "szenen": [{"nr": 2, "wunsch": "aus dem Chat"}]}' in dann, dann
    assert "geplant=0" in dann


@_OHNE_PG
@pytest.mark.parametrize("vorher, haelt, aktion, ergebnis", [
    ("", _SZENE_GESPERRT, f"marketing.video_szene_ton_neu({_WL_S1})", '{"ok": true, "szenen": 1}'),
    (f"SELECT marketing.video_szene_neu_mit_wunsch({_WL_S1}, 'Kuerzer');\n", _SZENE_GESPERRT,
     f"marketing.video_szene_text_setzen({_WL_S1}, '{{\"sprechtext\": \"Zwei\"}}') IS NOT NULL",
     '{"ok": true, "szenen": 1}'),
    ("", _WERK_GESPERRT, f"(marketing.video_verbessern({_WL})->>'ok')::boolean",
     '{"ok": false, "grund": "geaendert", "szenen": [{"nr": 1, "wunsch": null}]}'),
], ids=["ton_neu", "arbeiter_schreibt_text", "verbessern"])
def test_gesehen_verklemmt_nicht(pg, vorher, haelt, aktion, ergebnis):
    """Wie test_anwenden_verklemmt_nicht: die andere Sitzung kommt durch, danach gilt der Vergleich mit dem neuen
    Stand."""
    erst, dann = _wettlauf(pg, vorher, haelt, aktion, _wl_gesehen({"1": "Heller"}))
    assert "erst=t" in erst, erst
    assert f"dann={ergebnis}" in dann, dann


@_OHNE_PG
def test_gesehen_gibt_nach_fuenf_sekunden_auf(pg):
    erst, dann = _wettlauf(pg, "", _SZENE_GESPERRT, "true", _wl_gesehen({"1": "Heller"})
                           + f"SELECT 'gleich=' || (stand = {_stand(_WL)}) FROM wl118;\n", sekunden=9)
    assert "erst=t" in erst, erst
    assert 'dann={"ok": false, "grund": "belegt", "szenen": []}' in dann and "gleich=true" in dann, dann


@_OHNE_PG
def test_sperren_gelten_ueber_die_hilfsfunktion_hinaus(pg):
    """Der innere Block und die Hilfsfunktion sind zu Ende, Werk, Szenen und Auftrag bleiben bis zum COMMIT gesperrt."""
    zeilen = {"werk": f"marketing.video_werke WHERE auftrag = {_WL}",
              "szenen": f"marketing.video_szenen WHERE auftrag = {_WL}", "auftrag": f"auftrag.auftraege WHERE id = {_WL}"}
    frei = "".join(f"SELECT '{name}=' || count(*) FROM (SELECT 1 FROM {wo} FOR UPDATE SKIP LOCKED) x;\n"
                   for name, wo in zeilen.items())
    erst, dann = _wettlauf(pg, "", f"SELECT marketing._video_ganz_sperren({_WL});\n", "true", frei)
    assert "erst=t" in erst, erst
    assert all(f"{name}=0" in dann for name in zeilen), dann


@_OHNE_PG
def test_bild_setzen_verklemmt_nicht_mit_verbessern(pg):
    """Der Arbeiter setzt ein Bild (er haelt die Szene, der Trigger schreibt die Fassung), waehrend Verbessern schon das
    Werk haelt und auf die Szene wartet: beide kommen durch, die Fassung ist da."""
    erst, dann = _wettlauf(
        pg, f"UPDATE marketing.video_szenen SET stand = 'geplant', rueckgabe_von = 'clip' WHERE id = {_WL_S1};\n",
        _SZENE_GESPERRT, f"marketing.video_szene_bild_setzen({_WL_S1}, 'clip', '{{}}')",
        f"SELECT 'dann=' || (marketing.video_verbessern({_WL})->>'szenen');\n"
        f"SELECT 'bilder=' || count(*) FROM marketing.{TABELLE} WHERE auftrag = {_WL} AND herkunft = 'bild';\n")
    assert "erst=t" in erst, erst
    assert "dann=1" in dann and "bilder=1" in dann


def _wl_szene(nr: int) -> str:
    return f"(SELECT id FROM marketing.video_szenen WHERE auftrag = {_WL} AND nr = {nr})"


# In welcher Folge pult_mandant_loeschen die Szenen nimmt, haengt vom Plan der Datenbank ab. Hier festgelegt: nach ihrem
# Platz in der Tabelle; dafuer andere Szenen neu schreiben, bis Szene 3 vorn liegt
_NACH_PLATZ = "".join(f"SET enable_{x} = off;\n" for x in ("indexscan", "indexonlyscan", "bitmapscan", "hashjoin",
                                                            "mergejoin"))
_SZENE_3_ZUERST = _NACH_PLATZ + """DO $$ DECLARE v_nr int; BEGIN
  FOR i IN 1..50 LOOP
    v_nr := (ARRAY(SELECT s.nr FROM marketing.video_szenen s, marketing.video_werke w
                    WHERE s.auftrag = w.auftrag AND w.mandant = 'markeb'))[1];
    EXIT WHEN v_nr = 3;
    UPDATE marketing.video_szenen SET kurz = kurz WHERE auftrag = (SELECT a FROM wl118) AND nr = v_nr;
  END LOOP;
  IF v_nr IS DISTINCT FROM 3 THEN RAISE EXCEPTION 'Szene % zuerst', v_nr; END IF;
END $$;"""


@_OHNE_PG
@pytest.mark.parametrize("n, vorher, haelt, nrs, zweite, ergebnis", [
    # haelt nach der ersten Entscheidung den Auftrag und braucht die naechste Szene
    (2, "".join(f"SELECT marketing.video_szene_neu_mit_wunsch({_wl_szene(i)}, 'Kuerzer'), marketing."
                f"video_szene_text_setzen({_wl_szene(i)}, '{{\"sprechtext\": \"Zwei\"}}');\n" for i in (1, 2)),
     2, [2], f"SELECT 'dann=' || marketing.video_selbst_entscheiden({_WL});", "dann=2"),
    # liest die Szenen in Zehnerschritten und haelt beim elften Wunsch schon den Auftrag
    (12, f"UPDATE marketing.video_szenen SET wunsch_entwurf = 'x' WHERE auftrag = {_WL};\n",
     11, [11, 12], f"SELECT 'dann=' || marketing.video_verbessern({_WL})::text;", 'dann={"ok": true, "szenen": 12}'),
    # loescht die Szenen in der Folge, in der die Abfrage sie findet: hier nach ihrem Platz, Szene 3 zuerst
    (3, "INSERT INTO marketing.mandanten (id, name) VALUES ('markeb', 'Marke B');\n"
        f"UPDATE marketing.video_werke SET mandant = 'markeb' WHERE auftrag = {_WL};\n", 2, [1, 2, 3],
     _NACH_PLATZ + "BEGIN;\nSELECT 'dann=' || "
     "(marketing.pult_mandant_loeschen('markeb', 'markeb', 'Betreiber')->>'video_szenen');\nROLLBACK;\n", "dann=3"),
], ids=["selbst_entscheiden", "verbessern", "marke_loeschen"])
@pytest.mark.parametrize("ruf", ["video_wuensche_eintragen({a}, {nrs}, 'b', false, NULL)",
                                 "video_ton_vormerken({a}, {nrs}, true)"], ids=["eintragen", "vormerken"])
def test_eintragen_und_vormerken_verklemmen_nicht(pg, ruf, n, vorher, haelt, nrs, zweite, ergebnis):
    """Beide halten nur die Marke (geteilt) und Szenen, nie den Auftrag: der Aufruf und die zweite Sitzung kommen durch,
    egal in welcher Folge die zweite die Szenen nimmt."""
    with _wl_werk(pg, vorher, n):
        if "pult_mandant_loeschen" in zweite:
            pg.ausfuehren(_SZENE_3_ZUERST)
        erste = f"SELECT 'erst=' || marketing.{ruf.format(a=_WL, nrs=_nrs(nrs))}::text;"
        erst, dann = _schlange(pg, haelt, erste, zweite)
    # vorgemerkt wird nur Fertiges; bei selbst_entscheiden wartet der Text noch auf die Entscheidung
    abgelehnt = "ton" in ruf and "selbst" in zweite
    assert f'"ok": {str(not abgelehnt).lower()}' in erst, erst
    assert ergebnis in dann, dann


@_OHNE_PG
def test_eintragen_waehrend_der_auftrag_zugeht(pg):
    """Der Auftrag ist beim Pruefen nicht gesperrt. Geht er zwischen zwei Szenen zu, heisst das zu, und auch die erste
    bleibt, wie sie war."""
    _probe(pg, _merken("vor")
           + "ALTER FUNCTION marketing.video_szene_wunsch_entwurf(uuid, text) RENAME TO echt118;\n"
             "CREATE FUNCTION marketing.video_szene_wunsch_entwurf(p_szene uuid, p_text text) RETURNS boolean "
             "LANGUAGE sql AS $f$ SELECT CASE WHEN (SELECT nr FROM marketing.video_szenen WHERE id = p_szene) = 1 "
             "THEN marketing.echt118(p_szene, p_text) ELSE false END $f$;\n"
           + _ist(_eintragen([1, 2], "a"), _abgelehnt("zu", [])) + _unveraendert("vor"), "zugehen")


@_OHNE_PG
def test_trigger_sperrt_keine_fremde_zeile(pg):
    """Waehrend eine Sitzung eine Szene geaendert und damit eine Fassung geschrieben hat, ist fuer andere nur diese
    Szene belegt."""
    tabellen = ("auftrag.auftraege", "marketing.mandanten", "marketing.video_werke", "marketing.video_szenen",
                "marketing.video_vorschlaege", f"marketing.{TABELLE}")
    belegt = "".join(f"SELECT 'belegt {x}=' || (SELECT count(*) FROM {x}) - "
                     f"(SELECT count(*) FROM (SELECT 1 FROM {x} FOR UPDATE SKIP LOCKED) frei);\n" for x in tabellen)
    neu = f"SELECT count(*) FROM marketing.{TABELLE} WHERE auftrag = {_WL}"
    erst, dann = _wettlauf(
        pg, "", f"UPDATE marketing.video_szenen SET fassung = fassung + 1, bild = '{{\"titel\": \"Neu\"}}' "
                f"WHERE id = {_WL_S1};\n", f"({neu}) = 3", belegt)
    assert "erst=t" in erst, erst
    assert re.findall(r"belegt (\S+)=(-?\d+)", dann) == [
        (x, "1" if x == "marketing.video_szenen" else "0") for x in tabellen]


# --- Marke loeschen, Rechte ------------------------------------------------------------------------------------------

@_OHNE_PG
def test_marke_loeschen_nimmt_fassungen_mit(pg):
    _probe(pg, _werk("andere", "t118b")
           + f"UPDATE marketing.video_werke SET mandant = 'markeb' WHERE auftrag = {_a('w')};\n"
           + f"UPDATE marketing.video_werke SET mandant = 'vibemind' WHERE auftrag = {_a('andere')};\n"
           + "CREATE TEMP TABLE antwort AS "
             "SELECT marketing.pult_mandant_loeschen('markeb', 'markeb', 'Betreiber') AS r;\n"
           + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.{TABELLE} WHERE auftrag = {_a('w')})", "Fassungen da")
           + _pruefe(f"(SELECT count(*) FROM marketing.{TABELLE} WHERE auftrag = {_a('andere')}) = 2", "fremde weg")
           + _pruefe(f"NOT (SELECT r FROM antwort) ? '{TABELLE}' AND (SELECT r->>'video_szenen' FROM antwort) = '2'",
                     "Antwort"), "loeschen")


@_OHNE_PG
def test_rechte(pg):
    teile = [f"NOT has_function_privilege('{r}', '{sig}', 'EXECUTE')"
             for sig in [*NEU.values(), *TRIGGER_FUNKTIONEN.values()] for r in ROLLEN]
    teile += [f"NOT has_table_privilege('{r}', 'marketing.{TABELLE}', 'SELECT, INSERT, UPDATE, DELETE')"
              for r in ROLLEN]
    _lauf(pg, _pruefe(" AND ".join(teile), "Rechte zu weit"), "rechte")
