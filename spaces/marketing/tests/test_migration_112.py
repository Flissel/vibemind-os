"""Migration 112 (Werkbank im Selbstlauf) und ihre Verifikation.

Teil A: Weg 'selbst' in video_entscheiden, video_selbst_entscheiden, das Rohvideo bleibt in Marketing
(video_fertig_setzen ohne Standwechsel, video_an_sales), Rueckweg von Sales (sales_stand_setzen erzeugt->werkbank),
Higgsfield aus (video_hf_abschalten), neue Spalten fuer Teil B. Teil B haengt seine Tests unten an.

Statisch: laeuft immer, ohne Datenbank.
Live: nur wenn MARKETING_TEST_PG_BIN auf einen Postgres-bin-Ordner zeigt. Dann wird ein Wegwerf-Postgres im
tmp-Ordner angelegt (nur 127.0.0.1, freier Port): Unterbau, 096, 098 bis 102, 106, 112, 112 (zweimal: wiederholbar),
dann verify_112 in einer Transaktion mit ROLLBACK. Jeder Einzeltest laeuft in einer eigenen Transaktion mit ROLLBACK.
Nie gegen eine echte Datenbank.
"""
from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from pathlib import Path

import pytest

from spaces.marketing.scripts.migration_probe import zusammensetzen
from spaces.marketing.tests.hilfen.wegwerf_pg import BIN_NAME, wegwerf_postgres

DB = Path(__file__).resolve().parents[1] / "db"
HILFEN = Path(__file__).resolve().parent / "hilfen"
WURZEL = Path(__file__).resolve().parents[3]
M096 = DB / "096_auftragsbuch.sql"
M098 = DB / "098_auftragsbuch_video.sql"
M099 = DB / "099_video_werkbank.sql"
M100 = DB / "100_auftragsbuch_brain.sql"
M101 = DB / "101_auftragsbuch_empfang.sql"
M102 = DB / "102_video_hf_clips.sql"
M106 = DB / "106_video_text_selbst.sql"
M112 = DB / "112_video_selbstlauf.sql"
VERIFY = DB / "verify_112.sql"
UNTERBAU = HILFEN / "unterbau_112.sql"
BASIS = "ebef1a99"

KOPF = "-- RUNBOOK: nach 110 (unabhängig von 111). Idempotent, eine Transaktion. Danach verify_112 (in ROLLBACK)."
REGEL = "-- 096, 098, 099, 101 und 102 nie erneut einspielen ohne danach 112."

# Name -> Signatur (fuer REVOKE). Teil B traegt seine neuen Funktionen hier nach.
NEU = {
    "_video_gesendet": "marketing._video_gesendet(uuid)",
    "video_selbst_entscheiden": "marketing.video_selbst_entscheiden(uuid)",
    "video_an_sales": "marketing.video_an_sales(uuid, int)",
    "video_hf_abschalten": "marketing.video_hf_abschalten(uuid)",
    # Teil B
    "video_szene_wunsch_entwurf": "marketing.video_szene_wunsch_entwurf(uuid, text)",
    "video_szene_neu_mit_wunsch": "marketing.video_szene_neu_mit_wunsch(uuid, text)",
    "video_verbessern": "marketing.video_verbessern(uuid)",
    "video_ganz_neu": "marketing.video_ganz_neu(uuid, text)",
    # Abschluss: Sales markiert den Versand, bevor etwas hinausgeht (einziger GRANT, an sales_app)
    "sales_video_senden": "auftrag.sales_video_senden(uuid)",
}
# Ersetzte Funktionen behalten ihre Rechte: kein REVOKE, kein GRANT.
ERSETZT = {
    "video_entscheiden": "marketing.video_entscheiden",
    "video_fertig_setzen": "marketing.video_fertig_setzen",
    "_video_werk_json": "marketing._video_werk_json",
    "sales_stand_setzen": "auftrag.sales_stand_setzen",
    # Abschluss: werkbank -> fertig nach dem Senden; offene Videos laufen nicht ab und werden spaeter noch vergeben
    "stand_setzen": "auftrag.stand_setzen",
    "ablaufen": "auftrag.ablaufen",
    "_vergeben": "auftrag._vergeben",
}


def _sql() -> str:
    return M112.read_text(encoding="utf-8")


def _verify() -> str:
    return VERIFY.read_text(encoding="utf-8")


def _code_zeilen(s: str) -> list[str]:
    return [z.strip() for z in s.splitlines() if z.strip() and not z.strip().startswith("--")]


def _ohne_kommentare(s: str) -> str:
    return "\n".join(re.sub(r"--.*$", "", z) for z in s.splitlines())


def _einzeilig(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _definition(s: str, voll: str) -> str:
    """Die Definition einer Funktion woertlich, von CREATE bis einschliesslich des schliessenden $$; (mit
    Kommentaren im Rumpf). voll = schema.name."""
    start = s.index(f"CREATE OR REPLACE FUNCTION {voll}(")
    return s[start:s.index("$$;", s.index("AS $$", start) + 5) + 3]


# --- Kopf, Transaktion, Rechte ------------------------------------------------------------------------------------

def test_kopf_und_regel():
    s = _sql()
    assert s.startswith(KOPF + "\n")
    assert s.splitlines()[1] == REGEL


def test_regel_nennt_jede_migration_die_eine_ersetzte_funktion_schreibt():
    """Wer eine der ersetzten Funktionen neu schreibt und danach erneut eingespielt wird, nimmt 112 wieder heraus."""
    schreiben = set()
    for p in DB.glob("[0-9][0-9][0-9]_*.sql"):
        if p.name[:3] >= "112":
            continue
        code = _ohne_kommentare(p.read_text(encoding="utf-8"))
        if any(re.search(rf"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+{re.escape(v)}\(", code) for v in ERSETZT.values()):
            schreiben.add(p.name[:3])
    assert sorted(schreiben) == ["096", "098", "099", "101", "102"]
    assert re.findall(r"\d{3}", REGEL.split("nie erneut")[0]) == sorted(schreiben)


def test_transaktion_und_lock_timeout():
    zeilen = _code_zeilen(_sql())
    assert zeilen[:2] == ["BEGIN;", "SET LOCAL lock_timeout = '5s';"]
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_revoke_je_neuer_funktion():
    code = _ohne_kommentare(_sql())
    for sig in NEU.values():
        assert code.count(f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC;") == 1, sig
    assert len(re.findall(r"^REVOKE ALL ON FUNCTION ", code, flags=re.MULTILINE)) == len(NEU)
    # einziger GRANT: der Versanddienst von Sales markiert den Versand (sales_app darf sonst nur die sales_*-Huellen)
    assert re.findall(r"\bGRANT\b[^;]*;", code) == [
        "GRANT EXECUTE ON FUNCTION auftrag.sales_video_senden(uuid) TO sales_app;"]
    for voll in ERSETZT.values():
        assert not re.search(rf"(REVOKE|ALTER\s+FUNCTION)[^;]*{re.escape(voll)}\(", code), voll


def test_idempotent():
    code = _ohne_kommentare(_sql())
    assert not re.search(r"CREATE\s+FUNCTION", code)
    assert not re.search(r"ADD\s+COLUMN\s+(?!IF\s+NOT\s+EXISTS)", code)
    assert not re.search(r"\bDROP\b", code)
    for spalte in (r"marketing\.video_werke\s+ADD COLUMN IF NOT EXISTS aufrufe_basis int NOT NULL DEFAULT 0;",
                   r"marketing\.video_werke\s+ADD COLUMN IF NOT EXISTS alte_szenen jsonb NOT NULL DEFAULT '\[\]'",
                   r"marketing\.video_werke\s+ADD COLUMN IF NOT EXISTS variante_ab int NOT NULL DEFAULT 0;",
                   r"marketing\.video_szenen\s+ADD COLUMN IF NOT EXISTS wunsch_entwurf text\s+CONSTRAINT "
                   r"video_szenen_wunsch_entwurf_chk CHECK \(length\(wunsch_entwurf\) <= 2000\);"):
        assert re.search(spalte, code), spalte


def test_kein_video_py_server_py():
    """api/video.py und api/server.py gehoeren cc-messbarkeit: dieser Zweig fasst sie nicht an."""
    try:
        r = subprocess.run(["git", "-C", str(WURZEL), "diff", "--name-only", BASIS], capture_output=True, text=True,
                           timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("git nicht verfuegbar")
    if r.returncode != 0:
        pytest.skip(f"Basis {BASIS} nicht im Repo")
    namen = set(r.stdout.split())
    assert "spaces/marketing/api/video.py" not in namen
    assert "spaces/marketing/api/server.py" not in namen


# --- Rumpf-Waechter: die ersetzten Funktionen sind ihre Vorlage plus genau die Aenderung ---------------------------

def test_video_entscheiden_ist_099_plus_selbst():
    alt = _definition(M099.read_text(encoding="utf-8"), "marketing.video_entscheiden")
    neu = _definition(_sql(), "marketing.video_entscheiden")
    ersetzungen = (
        ("p_weg NOT IN ('rowboat', 'seite')", "p_weg NOT IN ('rowboat', 'seite', 'selbst')"),
        ("INSERT INTO marketing.video_szenen (auftrag, nr, stufe, kurz, bildart, quellen, stand)",
         "INSERT INTO marketing.video_szenen (auftrag, nr, stufe, kurz, bildart, quellen, stand, variante)"),
        ("g.bildart, g.quellen, 'geplant'\n", "g.bildart, g.quellen, 'geplant', v_w.variante_ab\n"),
        ("v_neu := CASE WHEN p_weg = 'rowboat' THEN", "v_neu := CASE WHEN p_weg IN ('rowboat', 'selbst') THEN"),
    )
    erwartet = alt
    for vorher, nachher in ersetzungen:
        assert erwartet.count(vorher) == 1, vorher
        erwartet = erwartet.replace(vorher, nachher)
    assert neu == erwartet


def test_video_fertig_setzen_ist_102_ohne_standwechsel():
    alt = _definition(M102.read_text(encoding="utf-8"), "marketing.video_fertig_setzen")
    neu = _definition(_sql(), "marketing.video_fertig_setzen")
    weg = ("    IF NOT auftrag.stand_setzen(p_auftrag, 'werkbank', 'erzeugt') THEN\n"
           "        RAISE EXCEPTION 'Der Auftrag liess sich nicht auf erzeugt setzen'; END IF;\n")
    assert alt.count(weg) == 1
    assert neu == alt.replace(weg, "")
    assert "stand_setzen" not in neu


def test_werk_json_ist_102_plus_basis_und_gesendet():
    alt = _definition(M102.read_text(encoding="utf-8"), "marketing._video_werk_json")
    neu = _definition(_sql(), "marketing._video_werk_json")
    vorher = "        'hf_uebergaenge', marketing._video_hf_fertige(w.auftrag))\n"
    nachher = ("        'hf_uebergaenge', marketing._video_hf_fertige(w.auftrag),\n"
               "        'aufrufe_basis', w.aufrufe_basis, 'gesendet', marketing._video_gesendet(w.auftrag))\n")
    assert alt.count(vorher) == 1
    assert neu == alt.replace(vorher, nachher)
    assert "alte_szenen" not in neu


def test_sales_stand_setzen_ist_098_plus_rueckweg_nur_ungesendet():
    """098 plus das Paar erzeugt -> werkbank, und das nur, solange nichts gesendet ist (Teil B)."""
    alt = _definition(M098.read_text(encoding="utf-8"), "auftrag.sales_stand_setzen")
    neu = _definition(_sql(), "auftrag.sales_stand_setzen")
    ersetzungen = (
        ("            ('wartet_freigabe', 'erzeugt')))) THEN\n",
         "            ('wartet_freigabe', 'erzeugt'), ('erzeugt', 'werkbank'), ('werkbank', 'fertig')))) THEN\n"),
        ("    RETURN auftrag.stand_setzen(p_id, p_von_stand, p_nach_stand, p_fehler);\n",
         "    -- schon gesendet (wie marketing._video_gesendet): das Video ist zu, kein Rueckweg in die Werkbank\n"
         "    IF v_art = 'video' AND p_von_stand = 'erzeugt' AND p_nach_stand = 'werkbank'\n"
         "       AND EXISTS (SELECT 1 FROM auftrag.auftraege WHERE id = p_id AND ergebnis->>'gesendet' = 'true') THEN\n"
         "        RETURN false;\n"
         "    END IF;\n"
         "    RETURN auftrag.stand_setzen(p_id, p_von_stand, p_nach_stand, p_fehler);\n"),
    )
    erwartet = alt
    for vorher, nachher in ersetzungen:
        assert erwartet.count(vorher) == 1, vorher
        erwartet = erwartet.replace(vorher, nachher)
    assert neu == erwartet


def _wie_vorlage(alt: str, neu: str, ersetzungen) -> None:
    erwartet = alt
    for vorher, nachher in ersetzungen:
        assert erwartet.count(vorher) == 1, vorher
        erwartet = erwartet.replace(vorher, nachher)
    assert neu == erwartet


def test_stand_setzen_ist_098_plus_werkbank_fertig_nur_gesendet():
    """F1c: ging ein Entwurf hinaus, waehrend das Video wieder in der Werkbank lag, schliesst Sales den Auftrag mit
    werkbank -> fertig ab. Nur fuer Videos (Werkbank-Paare gelten nur fuer art video) und nur mit ergebnis.gesendet."""
    _wie_vorlage(_definition(M098.read_text(encoding="utf-8"), "auftrag.stand_setzen"),
                 _definition(_sql(), "auftrag.stand_setzen"), (
        ("            ('wartet_freigabe', 'erzeugt'))) THEN\n",
         "            ('wartet_freigabe', 'erzeugt'), ('werkbank', 'fertig'))) THEN\n"),
        ("                              AND (p_von_stand, p_nach_stand) <> ('wartet_freigabe', 'erzeugt')));\n",
         "                              AND (p_von_stand, p_nach_stand) <> ('wartet_freigabe', 'erzeugt')))\n"
         "       AND ((p_von_stand, p_nach_stand) <> ('werkbank', 'fertig') OR ergebnis->>'gesendet' = 'true');\n"),
    ))


def test_ablaufen_ist_096_ohne_offene_videos():
    """F2: ein offener Video-Auftrag wartet auf den Arbeiter, auch wenn der lange aus ist; in_arbeit laeuft ab wie
    bisher."""
    _wie_vorlage(_definition(M096.read_text(encoding="utf-8"), "auftrag.ablaufen"),
                 _definition(_sql(), "auftrag.ablaufen"), (
        ("     WHERE stand IN ('offen', 'in_arbeit') AND frist_bis < now();\n",
         "     WHERE (stand = 'in_arbeit' OR (stand = 'offen' AND art <> 'video')) AND frist_bis < now();\n"),
    ))


def test_vergeben_ist_101_plus_spaete_videos():
    """F2: ein offener Video-Auftrag nach Fristende wird noch vergeben, und seine Frist beginnt beim Vergeben neu
    (sonst liefe er in_arbeit sofort ab)."""
    _wie_vorlage(_definition(M101.read_text(encoding="utf-8"), "auftrag._vergeben"),
                 _definition(_sql(), "auftrag._vergeben"), (
        ("         WHERE an = p_an AND von <> 'brain' AND frist_bis > now() AND (art = 'video') = p_video\n",
         "         WHERE an = p_an AND von <> 'brain' AND (art = 'video') = p_video\n"
         "           AND (frist_bis > now() OR (p_video AND stand = 'offen'))\n"),
        ("           SET stand = 'in_arbeit', versuche = versuche + 1, vergeben_bis = now() + p_lease,\n",
         "           SET stand = 'in_arbeit', versuche = versuche + 1, vergeben_bis = now() + p_lease,\n"
         "               frist_bis = CASE WHEN p_video AND stand = 'offen'\n"
         "                                THEN greatest(frist_bis, now() + interval '120 minutes')"
         " ELSE frist_bis END,\n"),
    ))


def test_video_senden_sperrt_den_auftrag_und_markiert():
    r = _einzeilig(_ohne_kommentare(_definition(_sql(), "auftrag.sales_video_senden")))
    assert r.startswith("CREATE OR REPLACE FUNCTION auftrag.sales_video_senden(p_id uuid) RETURNS boolean "
                        "LANGUAGE plpgsql SECURITY DEFINER SET search_path = auftrag, pg_temp AS $$")
    sperre = r.index("FROM auftrag.auftraege WHERE id = p_id AND von = 'sales' AND art = 'video' FOR UPDATE;")
    assert sperre < r.index("IF v_a.stand <> 'wartet_freigabe' THEN RETURN false; END IF;") \
        < r.index("auftrag.ergebnis_mischen(p_id, '{\"gesendet\": true}'::jsonb)")


def test_aenderungen_sperren_den_auftrag_vor_der_gesendet_pruefung():
    """F1b: neu_mit_wunsch und ganz_neu sperren die Auftragszeile (wie sales_video_senden), bevor sie gesendet
    pruefen. Ein gleichzeitiger Versand wartet so oder wird gesehen; Verbessern sagt dann ok false."""
    for name, stand, gesendet in (
            ("marketing.video_szene_neu_mit_wunsch",
             "SELECT stand INTO v_stand FROM auftrag.auftraege WHERE id = v_s.auftrag AND art = 'video' FOR UPDATE;",
             "marketing._video_gesendet(v_s.auftrag)"),
            ("marketing.video_ganz_neu",
             "SELECT stand INTO v_stand FROM auftrag.auftraege WHERE id = p_auftrag AND art = 'video' FOR UPDATE;",
             "marketing._video_gesendet(p_auftrag)")):
        r = _einzeilig(_ohne_kommentare(_definition(_sql(), name)))
        assert r.index(stand) < r.index(gesendet), name
    r = _einzeilig(_ohne_kommentare(_definition(_sql(), "marketing.video_verbessern")))
    assert r.index("IF v_n = 0 AND marketing._video_gesendet(p_auftrag) THEN RETURN jsonb_build_object('ok', false); "
                   "END IF;") < r.index("RAISE EXCEPTION '112: Szene %")


def test_gesendet_liest_fertig_oder_ergebnis():
    r = _einzeilig(_ohne_kommentare(_definition(_sql(), "marketing._video_gesendet")))
    assert r.startswith("CREATE OR REPLACE FUNCTION marketing._video_gesendet(p_auftrag uuid) RETURNS boolean")
    assert "stand = 'fertig' OR ergebnis->>'gesendet' = 'true'" in r


def test_an_sales_sperrt_werk_dann_auftrag():
    r = _ohne_kommentare(_definition(_sql(), "marketing.video_an_sales"))
    werk = r.index("FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;")
    auftrag = r.index("FROM auftrag.auftraege WHERE id = p_auftrag FOR UPDATE;")
    mischen = r.index("auftrag.ergebnis_mischen(p_auftrag, jsonb_build_object('kein_kanal', NULL, "
                      "'kein_kanal_fassung', NULL))")
    setzen = r.index("auftrag.stand_setzen(p_auftrag, 'werkbank', 'erzeugt')")
    assert werk < auftrag < mischen < setzen
    for teil in ("marketing._video_hf_blockiert(p_auftrag)", "marketing._video_gesendet(p_auftrag)",
                 "v_w.video_veraltet", "v_w.video_datei"):
        assert r.index(teil) < mischen, teil


def test_selbst_entscheiden_sperrt_vorschlaege_gliederung_zuerst():
    r = _einzeilig(_ohne_kommentare(_definition(_sql(), "marketing.video_selbst_entscheiden")))
    assert "an = 'marketing' AND art = 'video' AND stand IN ('in_arbeit', 'werkbank')" in r
    assert "v.stand IN ('wartend', 'offen')" in r and "FOR UPDATE OF v" in r
    assert "ORDER BY (v.tor = 'gliederung') DESC, s.nr, v.angelegt" in r
    assert "marketing.video_entscheiden(v_k, 'passt', 'selbst')" in r


def test_hf_abschalten_laesst_bestellt_stehen():
    r = _einzeilig(_ohne_kommentare(_definition(_sql(), "marketing.video_hf_abschalten")))
    assert r.index("FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;") \
        < r.index("UPDATE marketing.video_szenen SET uebergang = 'blende'")
    assert "stand IN ('vorgeschlagen', 'freigegeben')" in r
    assert re.search(r"UPDATE marketing\.video_hf_clips[^;]*'bestellt'", r) is None


# --- Teil B (statisch) ----------------------------------------------------------------------------------------------

def test_neu_mit_wunsch_sperrt_vorschlaege_dann_szene():
    r = _einzeilig(_ohne_kommentare(_definition(_sql(), "marketing.video_szene_neu_mit_wunsch")))
    vorschlaege = r.index("FROM marketing.video_vorschlaege WHERE szene = p_szene AND stand IN ('wartend', 'offen') "
                          "FOR UPDATE;")
    szene = r.index("FROM marketing.video_szenen WHERE id = p_szene FOR UPDATE;")
    assert vorschlaege < szene
    # leerer oder zu langer Wunsch: false, bevor eine Sperre genommen wird (wie video_ganz_neu)
    assert r.index("IF coalesce(v_w, '') = '' OR length(v_w) > 2000 THEN RETURN false; END IF;") < vorschlaege
    assert "v_stand NOT IN ('in_arbeit', 'werkbank', 'erzeugt', 'wartet_freigabe')" in r
    assert "marketing._video_gesendet(v_s.auftrag)" in r
    assert "length(v_w) > 2000" in r
    assert r.rstrip().endswith("PERFORM marketing._video_zaehlen(v_s.auftrag); RETURN true; END $$;")


def test_ganz_neu_reihenfolge():
    """Sperrfolge Vorschlaege -> Werk -> Szenen. Die lebenden Vorschlaege werden geschlossen, BEVOR ihre Szene auf
    NULL geht: video_entscheiden haelt jeden Vorschlag mit szene = NULL fuer eine Gliederung."""
    r = _einzeilig(_ohne_kommentare(_definition(_sql(), "marketing.video_ganz_neu")))
    reihe = [
        "FROM marketing.video_vorschlaege WHERE auftrag = p_auftrag AND stand IN ('wartend', 'offen') FOR UPDATE;",
        "FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;",
        "FROM marketing.video_szenen WHERE auftrag = p_auftrag ORDER BY nr FOR UPDATE;",
        "marketing._video_gesendet(p_auftrag)",
        "UPDATE marketing.video_vorschlaege SET stand = CASE WHEN stand = 'offen' THEN 'zurueckziehen' "
        "ELSE 'erledigt' END, entschieden_am = now() WHERE auftrag = p_auftrag AND stand IN ('wartend', 'offen');",
        "alte_szenen = alte_szenen || jsonb_build_array(",
        "UPDATE marketing.video_vorschlaege SET szene = NULL WHERE auftrag = p_auftrag AND szene IS NOT NULL;",
        "DELETE FROM marketing.video_hf_clips WHERE auftrag = p_auftrag;",
        "DELETE FROM marketing.video_szenen WHERE auftrag = p_auftrag;",
        "gliederung_stand = 'geplant'",
        "hinweise = coalesce((SELECT jsonb_agg(h ORDER BY o) FROM jsonb_array_elements(hinweise) WITH ORDINALITY",
        "PERFORM marketing._video_zaehlen(p_auftrag);",
    ]
    stellen = [r.index(t) for t in reihe]
    assert stellen == sorted(stellen)
    assert r.count("UPDATE marketing.video_vorschlaege") == 2


def test_verbessern_atomar_und_basis():
    r = _einzeilig(_ohne_kommentare(_definition(_sql(), "marketing.video_verbessern")))
    werk = r.index("FROM marketing.video_werke WHERE auftrag = p_auftrag FOR UPDATE;")
    assert r.index("marketing._video_gesendet(p_auftrag)") > werk
    # die Szenen mit Entwurf werden in der Schleife gesperrt (Vorschlaege -> Werk -> Szenen): ein gleichzeitig
    # gespeicherter Entwurf geht nicht verloren
    schleife = r.index("WHERE auftrag = p_auftrag AND wunsch_entwurf IS NOT NULL ORDER BY nr FOR UPDATE LOOP")
    assert r.index("FROM marketing.video_vorschlaege WHERE auftrag = p_auftrag AND stand IN ('wartend', 'offen') "
                   "FOR UPDATE;") < werk
    assert werk < schleife < r.index("marketing.video_szene_neu_mit_wunsch(v_s.id, v_s.wunsch_entwurf)")
    assert re.search(r"RAISE EXCEPTION '112: Szene %[^']*', v_s\.nr;", r)
    assert "SET wunsch_entwurf = NULL WHERE id = v_s.id" in r
    assert "SET aufrufe_basis = aufrufe" in r
    assert "jsonb_build_object('ok', true, 'szenen', v_n)" in r


def test_wunsch_entwurf_loest_nichts_aus():
    r = _einzeilig(_ohne_kommentare(_definition(_sql(), "marketing.video_szene_wunsch_entwurf")))
    assert re.findall(r"UPDATE marketing\.(\w+) SET (\w+)", r) == [("video_szenen", "wunsch_entwurf")]
    assert "_video_zaehlen" not in r and "stand_setzen" not in r


def test_verify_nennt_genau_die_benutzten_laeden():
    v = _verify()
    genannt = re.search(r"Laeden (p112[a-z])\.\.(p112[a-z])", v)
    assert genannt
    benutzt = sorted(set(re.findall(r"'(p112[a-z])'", _ohne_kommentare(v))))
    assert benutzt == [f"p112{c}" for c in "abcdefghijklmnopqrstuvwxyz"
                       if genannt.group(1) <= f"p112{c}" <= genannt.group(2)]


# --- verify_112 (statisch) ------------------------------------------------------------------------------------------

def test_verify_112_in_rollback_tauglich():
    v = _verify()
    assert not re.search(r"^[ \t]*(BEGIN|COMMIT|ROLLBACK)[ \t]*;[ \t]*$", v, flags=re.IGNORECASE | re.MULTILINE)
    code = _ohne_kommentare(v).upper()
    assert "COMMIT" not in code and "ROLLBACK" not in code and "VACUUM" not in code
    assert v.rstrip().endswith("RAISE NOTICE 'verify_112 ok';\nEND $$;")
    for n in range(1, 18):
        assert f"'112.{n}:" in v, n
    for name in (*NEU, "video_entscheiden", "video_fertig_setzen", "sales_stand_setzen"):
        assert f".{name}(" in v, name


# --- Wegwerf-Postgres ------------------------------------------------------------------------------------------------

_OHNE_PG = pytest.mark.skipif(not os.environ.get(BIN_NAME),
                              reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    if not os.environ.get(BIN_NAME):
        pytest.skip("MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")
    ordner = tmp_path_factory.mktemp("pg112") / "pg"
    with wegwerf_postgres(Path(os.environ[BIN_NAME]), ordner) as p:
        # die Kette aus 096 bis 110, die Auftragsbuch und Werkbank betrifft; 097, 104, 105, 107, 108 und 110 fassen
        # nichts an, was 112 nutzt (Reels, Loeschen, Chat). 112 zweimal: wiederholbar
        for datei in (UNTERBAU, M096, M098, M099, M100, M101, M102, M106, M112, M112):
            p.ausfuehren(datei.read_text(encoding="utf-8"))
        assert "verify_112 ok" in p.ausfuehren(zusammensetzen([str(VERIFY)]))
        yield p
    assert not (ordner / "postmaster.pid").exists()


# Hilfen je Probe (pg_temp, mit der Probe zurueckgerollt):
#   werk112(laden, n): Video-Auftrag von sales an marketing, in_arbeit, Werk, Gliederung mit n Szenen (wartend)
#   fertig112(auftrag): Gliederung und alle Szenen ueber den Weg 'selbst' bis fertig (Auftrag dann werkbank)
#   k112(auftrag): Kennung des lebenden Gliederungs-Vorschlags
#   bis112(szene, ziel): eine Szene aus geplant ueber den Weg 'selbst' bis zum Stand ziel
HILFEN_SQL = """
CREATE FUNCTION pg_temp.werk112(p_laden text, p_n int) RETURNS uuid LANGUAGE plpgsql AS $f$
DECLARE a uuid; g jsonb;
BEGIN
  a := auftrag.anlegen('sales', 'marketing', p_laden, 'probe', 'video', '{"thema":"Sauerteig"}');
  UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' WHERE id = a;
  PERFORM marketing.video_werk_beginnen(a);
  g := jsonb_build_object('titel', 'Sauerteig', 'stufen', jsonb_build_array(jsonb_build_object('name', 'Alles',
         'szenen', (SELECT jsonb_agg(jsonb_build_object('kurz', 's' || i)) FROM generate_series(1, p_n) i))));
  IF marketing.video_gliederung_setzen(a, g, '[]') IS NULL THEN RAISE EXCEPTION 'werk112: Gliederung'; END IF;
  RETURN a;
END $f$;
CREATE FUNCTION pg_temp.k112(p_auftrag uuid) RETURNS text LANGUAGE sql AS $f$
  SELECT kennung FROM marketing.video_vorschlaege
   WHERE auftrag = p_auftrag AND tor = 'gliederung' AND stand IN ('wartend', 'offen');
$f$;
CREATE FUNCTION pg_temp.fertig112(p_auftrag uuid) RETURNS void LANGUAGE plpgsql AS $f$
DECLARE s record; k text; r jsonb; n jsonb;
BEGIN
  IF pg_temp.k112(p_auftrag) IS NOT NULL THEN
    r := marketing.video_entscheiden(pg_temp.k112(p_auftrag), 'passt', 'selbst');
    IF r->>'ok' IS DISTINCT FROM 'true' THEN RAISE EXCEPTION 'fertig112: Gliederung %', r; END IF;
  END IF;
  FOR s IN SELECT id FROM marketing.video_szenen WHERE auftrag = p_auftrag ORDER BY nr LOOP
    k := marketing.video_szene_text_setzen(s.id, '{"sprechtext":"Probetext","bildart":"slide"}');
    r := marketing.video_entscheiden(k, 'passt', 'selbst');
    IF r->>'stand' IS DISTINCT FROM 'text_ok' THEN RAISE EXCEPTION 'fertig112: Text %', r; END IF;
    n := marketing.video_szene_nehmen(p_auftrag, interval '20 min');
    k := marketing.video_szene_clip_setzen(s.id, (n->>'variante')::int, 'probe.mp4', 5, 'standard', 'chatterbox');
    r := marketing.video_entscheiden(k, 'passt', 'selbst');
    IF r->>'stand' IS DISTINCT FROM 'fertig' THEN RAISE EXCEPTION 'fertig112: Clip %', r; END IF;
  END LOOP;
END $f$;
CREATE FUNCTION pg_temp.bis112(p_szene uuid, p_ziel text) RETURNS void LANGUAGE plpgsql AS $f$
DECLARE a uuid; k text; n jsonb;
BEGIN
  SELECT auftrag INTO a FROM marketing.video_szenen WHERE id = p_szene;
  IF p_ziel <> 'geplant' THEN
    k := marketing.video_szene_text_setzen(p_szene, '{"sprechtext":"Probetext","bildart":"slide"}');
    IF p_ziel <> 'text_wartet' THEN
      PERFORM marketing.video_entscheiden(k, 'passt', 'selbst');
      IF p_ziel <> 'text_ok' THEN
        n := marketing.video_szene_nehmen(a, interval '20 min');
        IF (n->>'id')::uuid IS DISTINCT FROM p_szene THEN RAISE EXCEPTION 'bis112: nehmen %', n; END IF;
        IF p_ziel <> 'wird_erzeugt' THEN
          k := marketing.video_szene_clip_setzen(p_szene, (n->>'variante')::int, 'probe.mp4', 5, 'standard', 'cb');
          IF p_ziel <> 'clip_wartet' THEN
            PERFORM marketing.video_entscheiden(k, 'passt', 'selbst');
          END IF;
        END IF;
      END IF;
    END IF;
  END IF;
  IF (SELECT stand FROM marketing.video_szenen WHERE id = p_szene) IS DISTINCT FROM p_ziel THEN
    RAISE EXCEPTION 'bis112: % nicht erreicht', p_ziel; END IF;
END $f$;
"""


def _lauf(pg, rumpf: str, name: str) -> str:
    """rumpf (SQL, Pruefungen als DO-Bloecke) in einer Transaktion mit ROLLBACK; am Ende eine Meldung, damit sicher
    ist, dass alles lief."""
    aus = pg.ausfuehren("BEGIN;\n" + HILFEN_SQL + rumpf
                        + f"\nDO $$ BEGIN RAISE NOTICE 'probe {name} ok'; END $$;\nROLLBACK;\n")
    assert f"probe {name} ok" in aus
    return aus


def _pruefe(bedingung: str, meldung: str) -> str:
    return f"DO $$ BEGIN IF ({bedingung}) IS NOT TRUE THEN RAISE EXCEPTION '{meldung}'; END IF; END $$;\n"


def _werk(name: str, laden: str, n: int = 2) -> str:
    """Werk anlegen und seine id in der Temp-Tabelle w112 unter name ablegen."""
    return ("CREATE TEMP TABLE IF NOT EXISTS w112 (name text PRIMARY KEY, a uuid);\n"
            f"INSERT INTO w112 SELECT '{name}', pg_temp.werk112('{laden}', {n});\n")


def _a(name: str) -> str:
    return f"(SELECT a FROM w112 WHERE name = '{name}')"


@_OHNE_PG
def test_verify_112_laeuft(pg):
    assert "verify_112 ok" in pg.ausfuehren(zusammensetzen([str(VERIFY)]))
    rest = pg.ausfuehren("SELECT count(*) FROM auftrag.auftraege; SELECT count(*) FROM marketing.video_werke;")
    assert re.findall(r"^\s*(\d+)\s*$", rest, flags=re.MULTILINE) == ["0", "0"]


@_OHNE_PG
def test_selbst_wird_angenommen(pg):
    _lauf(pg, _werk("w", "t112a")
          + "UPDATE marketing.video_werke SET variante_ab = 4 WHERE auftrag = " + _a("w") + ";\n"
          + "CREATE TEMP TABLE k112 AS SELECT pg_temp.k112(" + _a("w") + ") AS k;\n"
          + _pruefe("(SELECT stand FROM marketing.video_vorschlaege WHERE kennung = (SELECT k FROM k112)) = 'wartend'",
                    "nicht wartend")
          + _pruefe("marketing.video_entscheiden((SELECT k FROM k112), 'passt', 'selbst') = "
                    "'{\"ok\": true, \"stand\": \"text_ok\"}'::jsonb", "nicht ok")
          + _pruefe("(SELECT stand || '/' || abgehakt || '/' || (entschieden_am IS NOT NULL) "
                    "FROM marketing.video_vorschlaege WHERE kennung = (SELECT k FROM k112)) = 'angenommen/false/true'",
                    "nicht angenommen")
          + _pruefe(f"(SELECT count(*) FROM marketing.video_szenen WHERE auftrag = {_a('w')} AND variante = 4) = 2",
                    "Szenen ohne variante_ab"), "selbst")


@_OHNE_PG
def test_selbst_aus_offen_wird_angenommen(pg):
    """Ein schon gepostetes offen geht ueber 'selbst' ebenso auf angenommen (der Bote nimmt es aus Rowboat)."""
    _lauf(pg, _werk("w", "t112b")
          + "CREATE TEMP TABLE k112 AS SELECT pg_temp.k112(" + _a("w") + ") AS k;\n"
          + "SELECT marketing.video_vorschlag_gepostet((SELECT k FROM k112), 'Gliederung');\n"
          + _pruefe("(marketing.video_entscheiden((SELECT k FROM k112), 'passt', 'selbst'))->>'ok' = 'true'",
                    "nicht ok")
          + _pruefe("(SELECT stand FROM marketing.video_vorschlaege WHERE kennung = (SELECT k FROM k112)) "
                    "= 'angenommen'", "nicht angenommen"), "offen")


@_OHNE_PG
def test_unbekannter_weg_abgelehnt(pg):
    _lauf(pg, _werk("w", "t112c")
          + "CREATE TEMP TABLE k112 AS SELECT pg_temp.k112(" + _a("w") + ") AS k;\n"
          + _pruefe("marketing.video_entscheiden((SELECT k FROM k112), 'passt', 'fremd') = '{\"ok\": false}'::jsonb",
                    "fremd angenommen")
          + _pruefe("marketing.video_entscheiden((SELECT k FROM k112), 'passt', NULL) = '{\"ok\": false}'::jsonb",
                    "NULL angenommen")
          + _pruefe("marketing.video_entscheiden((SELECT k FROM k112), 'passt', 'SELBST') = '{\"ok\": false}'::jsonb",
                    "SELBST angenommen")
          + _pruefe("(SELECT stand FROM marketing.video_vorschlaege WHERE kennung = (SELECT k FROM k112)) = 'wartend'",
                    "Vorschlag veraendert")
          + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = {_a('w')})", "Szenen da"),
          "weg")


@_OHNE_PG
def test_selbst_entscheiden_nur_fuer_eigene_laufende_videos(pg):
    _lauf(pg, _werk("w", "t112d")
          + "UPDATE auftrag.auftraege SET an = 'sales' WHERE id = " + _a("w") + ";\n"
          + _pruefe(f"marketing.video_selbst_entscheiden({_a('w')}) = 0", "an sales entschieden")
          + "UPDATE auftrag.auftraege SET an = 'marketing', stand = 'fertig' WHERE id = " + _a("w") + ";\n"
          + _pruefe(f"marketing.video_selbst_entscheiden({_a('w')}) = 0", "fertig entschieden")
          + "UPDATE auftrag.auftraege SET stand = 'werkbank', art = 'reel' WHERE id = " + _a("w") + ";\n"
          + _pruefe(f"marketing.video_selbst_entscheiden({_a('w')}) = 0", "reel entschieden")
          + _pruefe(f"pg_temp.k112({_a('w')}) IS NOT NULL", "Vorschlag geschlossen")
          + "UPDATE auftrag.auftraege SET art = 'video' WHERE id = " + _a("w") + ";\n"
          + _pruefe(f"marketing.video_selbst_entscheiden({_a('w')}) = 1", "nicht genau einer")
          + _pruefe(f"marketing.video_selbst_entscheiden({_a('w')}) = 0", "zweimal entschieden")
          + _pruefe("marketing.video_selbst_entscheiden(gen_random_uuid()) = 0", "unbekannt"), "selbstalle")


@_OHNE_PG
def test_selbst_entscheiden_gliederung_dann_szenen(pg):
    """Nach der Gliederung entstehen Szenen; deren wartende Texte entscheidet der naechste Aufruf, nach nr."""
    _lauf(pg, _werk("w", "t112e", 3)
          + _pruefe(f"marketing.video_selbst_entscheiden({_a('w')}) = 1", "Gliederung")
          + "SELECT marketing.video_szene_text_setzen(id, '{\"sprechtext\":\"T\",\"bildart\":\"slide\"}') "
          + f"FROM marketing.video_szenen WHERE auftrag = {_a('w')} AND nr IN (2, 3);\n"
          + _pruefe(f"marketing.video_selbst_entscheiden({_a('w')}) = 2", "Texte")
          + _pruefe(f"(SELECT string_agg(nr || stand, ',' ORDER BY nr) FROM marketing.video_szenen "
                    f"WHERE auftrag = {_a('w')}) = '1geplant,2text_ok,3text_ok'", "Stand falsch")
          + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_vorschlaege WHERE auftrag = {_a('w')} "
                    "AND stand IN ('wartend', 'offen'))", "noch lebend"), "reihe")


@_OHNE_PG
def test_fertig_setzen_bleibt_auf_werkbank(pg):
    _lauf(pg, _werk("w", "t112f")
          + f"SELECT pg_temp.fertig112({_a('w')});\n"
          + _pruefe(f"marketing.video_fertig_setzen({_a('w')}, "
                    "'{\"datei\":\"wb-0123abcd-video-f1.mp4\",\"titel\":\"Sauerteig\"}')", "nicht angenommen")
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {_a('w')}) = 'werkbank'", "nicht werkbank")
          + _pruefe(f"(SELECT video_fassung || '/' || video_datei || '/' || video_veraltet FROM marketing.video_werke "
                    f"WHERE auftrag = {_a('w')}) = '1/wb-0123abcd-video-f1.mp4/false'", "Werk falsch")
          + _pruefe(f"(SELECT ergebnis->>'datei' || '/' || (ergebnis->>'fassung') || '/' || (ergebnis->>'titel') "
                    f"|| '/' || (ergebnis->>'ki_hinweis') FROM auftrag.auftraege WHERE id = {_a('w')}) "
                    "= 'wb-0123abcd-video-f1.mp4/1/Sauerteig/true'", "Ergebnis falsch")
          + _pruefe(f"marketing.video_fertig_setzen({_a('w')}, '{{\"datei\":\"f2.mp4\"}}')", "zweite nicht angenommen")
          + _pruefe(f"(SELECT video_fassung FROM marketing.video_werke WHERE auftrag = {_a('w')}) = 2", "nicht +1")
          + "UPDATE auftrag.auftraege SET stand = 'erzeugt' WHERE id = " + _a("w") + ";\n"
          + _pruefe(f"NOT marketing.video_fertig_setzen({_a('w')}, '{{\"datei\":\"f3.mp4\"}}')", "erzeugt angenommen"),
          "fertig")


@_OHNE_PG
def test_an_sales_nur_aktuelle_fassung(pg):
    a = _a("w")
    _lauf(pg, _werk("w", "t112g")
          + _pruefe(f"NOT marketing.video_an_sales({a}, 0)", "ohne Video angenommen")
          + f"SELECT pg_temp.fertig112({a});\n"
          + _pruefe(f"NOT marketing.video_an_sales({a}, 1)", "ohne Video (alle fertig) angenommen")
          + f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f1.mp4\"}}');\n"
          + f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f2.mp4\"}}');\n"
          + _pruefe(f"NOT marketing.video_an_sales({a}, 1)", "alte Fassung angenommen")
          + _pruefe(f"NOT marketing.video_an_sales({a}, 0)", "Fassung 0 angenommen")
          + _pruefe(f"NOT marketing.video_an_sales({a}, NULL)", "NULL angenommen")
          + _pruefe(f"NOT marketing.video_an_sales({a}, 3)", "kuenftige Fassung angenommen")
          + f"UPDATE marketing.video_werke SET video_veraltet = true WHERE auftrag = {a};\n"
          + _pruefe(f"NOT marketing.video_an_sales({a}, 2)", "veraltet angenommen")
          + f"UPDATE marketing.video_werke SET video_veraltet = false WHERE auftrag = {a};\n"
          + f"SELECT auftrag.ergebnis_mischen({a}, '{{\"gesendet\": true}}');\n"
          + _pruefe(f"NOT marketing.video_an_sales({a}, 2)", "gesendet angenommen")
          + f"SELECT auftrag.ergebnis_mischen({a}, '{{\"gesendet\": false, \"kein_kanal\": true, "
          + "\"kein_kanal_fassung\": 1}');\n"
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {a}) = 'werkbank'", "Stand vor an_sales")
          + _pruefe(f"marketing.video_an_sales({a}, 2)", "aktuelle Fassung abgelehnt")
          + _pruefe(f"(SELECT stand || '/' || (ergebnis->'kein_kanal') || '/' || (ergebnis->'kein_kanal_fassung') "
                    f"FROM auftrag.auftraege WHERE id = {a}) = 'erzeugt/null/null'", "nicht erzeugt")
          + _pruefe(f"NOT marketing.video_an_sales({a}, 2)", "erzeugt nochmal angenommen")
          + _pruefe("NOT marketing.video_an_sales(gen_random_uuid(), 1)", "unbekannt angenommen"), "ansales")


@_OHNE_PG
def test_an_sales_nicht_bei_offenem_higgsfield(pg):
    a = _a("w")
    _lauf(pg, _werk("w", "t112h")
          + f"SELECT pg_temp.fertig112({a});\n"
          + f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f1.mp4\"}}');\n"
          + f"UPDATE marketing.video_szenen SET uebergang = 'higgsfield' WHERE auftrag = {a} AND nr = 2;\n"
          + _pruefe(f"NOT marketing.video_an_sales({a}, 1)", "Higgsfield offen angenommen")
          + f"SELECT marketing.video_hf_abschalten({a});\n"
          + f"UPDATE marketing.video_werke SET video_veraltet = false WHERE auftrag = {a};\n"
          + _pruefe(f"marketing.video_an_sales({a}, 1)", "nach dem Abschalten abgelehnt"), "anhf")


@_OHNE_PG
def test_sales_darf_erzeugt_nach_werkbank_nur_fuer_video(pg):
    a = _a("w")
    _lauf(pg, _werk("w", "t112i")
          + f"SELECT pg_temp.fertig112({a});\n"
          + f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f1.mp4\"}}');\n"
          + _pruefe(f"NOT auftrag.sales_stand_setzen({a}, 'werkbank', 'erzeugt')", "Sales werkbank->erzeugt")
          + _pruefe(f"marketing.video_an_sales({a}, 1)", "an_sales")
          + _pruefe(f"auftrag.sales_stand_setzen({a}, 'erzeugt', 'werkbank')", "Rueckweg abgelehnt")
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {a}) = 'werkbank'", "nicht zurueck")
          + _pruefe(f"NOT auftrag.sales_stand_setzen({a}, 'erzeugt', 'werkbank')", "aus werkbank nochmal")
          # Reel: der Rueckweg gilt nur fuer Videos
          + "CREATE TEMP TABLE r112 AS SELECT auftrag.anlegen('sales', 'marketing', 't112r', 'probe', 'reel', "
          + "'{}') AS r;\n"
          + "UPDATE auftrag.auftraege SET stand = 'erzeugt' WHERE id = (SELECT r FROM r112);\n"
          + _pruefe("NOT auftrag.sales_stand_setzen((SELECT r FROM r112), 'erzeugt', 'werkbank')", "Reel zurueck")
          + _pruefe("(SELECT stand FROM auftrag.auftraege WHERE id = (SELECT r FROM r112)) = 'erzeugt'",
                    "Reel veraendert")
          # fremder Absender: nur eigene Zeilen
          + f"UPDATE auftrag.auftraege SET stand = 'erzeugt', von = 'rowboat' WHERE id = {a};\n"
          + _pruefe(f"NOT auftrag.sales_stand_setzen({a}, 'erzeugt', 'werkbank')", "fremder Absender"),
          "rueckweg")


@_OHNE_PG
def test_hf_abschalten(pg):
    a = _a("w")
    clip = ("INSERT INTO marketing.video_hf_clips (auftrag, art, von_szene, nach_szene, von_variante, nach_variante, "
            "versuch, prompt, modell, dauer_s, preis, stand, hf_auftrag) SELECT {a}, 'uebergang', v.id, n.id, "
            "v.variante, n.variante, 1, 'Probe', 'kling3_0', 3, 1, '{stand}', {nr_hf} "
            "FROM marketing.video_szenen n JOIN marketing.video_szenen v ON v.auftrag = n.auftrag AND v.nr = n.nr - 1 "
            "WHERE n.auftrag = {a} AND n.nr = {nr};\n")
    _lauf(pg, _werk("w", "t112j", 5) + _werk("leer", "t112k", 2)
          + f"SELECT pg_temp.fertig112({a});\n"
          + f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f1.mp4\"}}');\n"
          + f"UPDATE marketing.video_szenen SET uebergang = 'higgsfield' WHERE auftrag = {a} AND nr IN (2, 3, 4, 5);\n"
          + clip.format(a=a, stand="vorgeschlagen", nr_hf="NULL", nr=2)
          + clip.format(a=a, stand="freigegeben", nr_hf="NULL", nr=3)
          + clip.format(a=a, stand="bestellt", nr_hf="'hf-probe-1'", nr=4)
          + _pruefe(f"marketing.video_hf_abschalten({a}) = '{{\"szenen\": 4, \"clips\": 2, \"bestellt\": 1}}'::jsonb",
                    "Antwort falsch")
          + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = {a} "
                    "AND uebergang = 'higgsfield')", "noch higgsfield")
          + _pruefe(f"(SELECT count(*) FROM marketing.video_szenen WHERE auftrag = {a} AND uebergang = 'blende') = 4",
                    "nicht blende")
          + _pruefe(f"(SELECT count(*) FROM marketing.video_hf_clips WHERE auftrag = {a}) = 3", "Clips weg")
          + _pruefe(f"(SELECT count(*) FROM marketing.video_hf_clips WHERE auftrag = {a} AND stand = 'verworfen') = 2",
                    "nicht verworfen")
          + _pruefe(f"(SELECT hf_auftrag FROM marketing.video_hf_clips WHERE auftrag = {a} AND stand = 'bestellt') "
                    "= 'hf-probe-1'", "bestellt angefasst")
          + _pruefe(f"(SELECT video_veraltet FROM marketing.video_werke WHERE auftrag = {a})", "nicht veraltet")
          # zweiter Lauf: nichts mehr umzustellen, bestellt wird weiter nur gezaehlt
          + f"UPDATE marketing.video_werke SET video_veraltet = false WHERE auftrag = {a};\n"
          + _pruefe(f"marketing.video_hf_abschalten({a}) = '{{\"szenen\": 0, \"clips\": 0, \"bestellt\": 1}}'::jsonb",
                    "zweiter Lauf falsch")
          + _pruefe(f"NOT (SELECT video_veraltet FROM marketing.video_werke WHERE auftrag = {a})",
                    "ohne Umstellung veraltet")
          # ohne Video (Fassung 0): umgestellt, aber nicht veraltet
          + f"SELECT pg_temp.fertig112({_a('leer')});\n"
          + f"UPDATE marketing.video_szenen SET uebergang = 'higgsfield' WHERE auftrag = {_a('leer')} AND nr = 2;\n"
          + _pruefe(f"marketing.video_hf_abschalten({_a('leer')}) = "
                    "'{\"szenen\": 1, \"clips\": 0, \"bestellt\": 0}'::jsonb", "leer falsch")
          + _pruefe(f"NOT (SELECT video_veraltet FROM marketing.video_werke WHERE auftrag = {_a('leer')})",
                    "ohne Video veraltet")
          + _pruefe("marketing.video_hf_abschalten(gen_random_uuid()) IS NULL", "unbekanntes Werk"), "hf")


@_OHNE_PG
def test_werk_json_zeigt_basis_und_gesendet(pg):
    a = _a("w")
    _lauf(pg, _werk("w", "t112l")
          + f"UPDATE marketing.video_werke SET aufrufe = 7, aufrufe_basis = 5, alte_szenen = '[{{\"x\": 1}}]' "
          + f"WHERE auftrag = {a};\n"
          + _pruefe(f"(SELECT (j->>'aufrufe_basis')::int = 5 AND (j->>'gesendet')::boolean = false "
                    f"AND NOT (j ? 'alte_szenen') FROM (SELECT marketing._video_werk_json({a}) j) x)", "json falsch")
          + f"SELECT auftrag.ergebnis_mischen({a}, '{{\"gesendet\": true}}');\n"
          + _pruefe(f"(marketing._video_werk_json({a})->>'gesendet')::boolean", "gesendet nicht gezeigt")
          + _pruefe(f"marketing._video_gesendet({a})", "gesendet falsch")
          + f"SELECT auftrag.ergebnis_mischen({a}, '{{\"gesendet\": false}}');\n"
          + _pruefe(f"NOT marketing._video_gesendet({a})", "gesendet false falsch")
          + f"UPDATE auftrag.auftraege SET stand = 'fertig' WHERE id = {a};\n"
          + _pruefe(f"marketing._video_gesendet({a})", "fertig nicht gesendet")
          + _pruefe("NOT marketing._video_gesendet(gen_random_uuid())", "unbekannt gesendet")
          + _pruefe(f"(SELECT (to_jsonb(s) ? 'wunsch_entwurf') FROM marketing.video_szenen s "
                    f"WHERE auftrag = {a} LIMIT 1) IS NOT FALSE", "wunsch_entwurf fehlt"), "json")


@_OHNE_PG
def test_wunsch_entwurf_hoechstens_2000(pg):
    a = _a("w")
    _lauf(pg, _werk("w", "t112m")
          + f"SELECT marketing.video_entscheiden(pg_temp.k112({a}), 'passt', 'selbst');\n"
          + f"UPDATE marketing.video_szenen SET wunsch_entwurf = repeat('x', 2000) WHERE auftrag = {a} AND nr = 1;\n"
          + "DO $$ BEGIN\n"
          + f"  UPDATE marketing.video_szenen SET wunsch_entwurf = repeat('x', 2001) WHERE auftrag = {a} AND nr = 2;\n"
          + "  RAISE EXCEPTION '2001 angenommen';\n"
          + "EXCEPTION WHEN check_violation THEN NULL;\n"
          + "END $$;\n", "entwurf")


# --- Teil B (live) --------------------------------------------------------------------------------------------------

def _sz(name: str, nr: int) -> str:
    return f"(SELECT id FROM marketing.video_szenen WHERE auftrag = {_a(name)} AND nr = {nr})"


def _gliederung_passt(name: str) -> str:
    return f"SELECT marketing.video_entscheiden(pg_temp.k112({_a(name)}), 'passt', 'selbst');\n"


@_OHNE_PG
def test_selbst_entscheiden_in_arbeit(pg):
    """Auch ein Auftrag in in_arbeit (z. B. Nachholung direkt nach dem Uebernehmen) wird selbst entschieden."""
    a = _a("w")
    _lauf(pg, _werk("w", "t112n")
          + f"UPDATE auftrag.auftraege SET stand = 'in_arbeit' WHERE id = {a};\n"
          + _pruefe(f"marketing.video_selbst_entscheiden({a}) = 1", "in_arbeit nicht entschieden")
          + _pruefe(f"(SELECT gliederung_stand FROM marketing.video_werke WHERE auftrag = {a}) = 'text_ok'",
                    "Gliederung nicht text_ok")
          + _pruefe(f"(SELECT count(*) FROM marketing.video_szenen WHERE auftrag = {a}) = 2", "keine Szenen"),
          "inarbeit")


@_OHNE_PG
def test_wunsch_entwurf_jeder_stand_und_leeren(pg):
    a = _a("w")
    entwurf = "(SELECT wunsch_entwurf FROM marketing.video_szenen WHERE id = {s})"
    rumpf = _werk("w", "t112o", 6) + _gliederung_passt("w")
    staende = ("geplant", "text_wartet", "text_ok", "wird_erzeugt", "clip_wartet", "fertig")
    # je Szene ein anderer Stand; nehmen vergibt die kleinste nr in text_ok, darum von hinten nach vorn
    for nr, stand in reversed(list(enumerate(staende, start=1))):
        rumpf += f"SELECT pg_temp.bis112({_sz('w', nr)}, '{stand}');\n"
    rumpf += ("CREATE TEMP TABLE vor112 AS SELECT id, stand, wunsch, wuensche, geaendert FROM marketing.video_szenen "
              f"WHERE auftrag = {a};\n")
    for nr in range(1, 7):
        s = _sz("w", nr)
        rumpf += (_pruefe(f"marketing.video_szene_wunsch_entwurf({s}, '  Waermer, bitte {nr}  ')", f"Stand {nr}")
                  + _pruefe(f"{entwurf.format(s=s)} = 'Waermer, bitte {nr}'", f"nicht gespeichert {nr}"))
    rumpf += (
        # nichts ausgeloest: Stand, Wunsch, Historie und geaendert wie vorher
        _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_szenen s JOIN vor112 v USING (id) "
                "WHERE (s.stand, s.wunsch, s.wuensche, s.geaendert) IS DISTINCT FROM "
                "(v.stand, v.wunsch, v.wuensche, v.geaendert))", "etwas ausgeloest")
        # leer und nur Leerraum leeren
        + _pruefe(f"marketing.video_szene_wunsch_entwurf({_sz('w', 1)}, E' \\t\\n ')", "Leerraum abgelehnt")
        + _pruefe(f"{entwurf.format(s=_sz('w', 1))} IS NULL", "Leerraum nicht geleert")
        + _pruefe(f"marketing.video_szene_wunsch_entwurf({_sz('w', 2)}, '')", "leer abgelehnt")
        + _pruefe(f"{entwurf.format(s=_sz('w', 2))} IS NULL", "leer nicht geleert")
        + _pruefe(f"marketing.video_szene_wunsch_entwurf({_sz('w', 3)}, NULL)", "NULL abgelehnt")
        + _pruefe(f"{entwurf.format(s=_sz('w', 3))} IS NULL", "NULL nicht geleert")
        # Grenze 2000
        + _pruefe(f"marketing.video_szene_wunsch_entwurf({_sz('w', 4)}, repeat('x', 2000))", "2000 abgelehnt")
        + _pruefe(f"NOT marketing.video_szene_wunsch_entwurf({_sz('w', 4)}, repeat('y', 2001))", "2001 angenommen")
        + _pruefe(f"{entwurf.format(s=_sz('w', 4))} = repeat('x', 2000)", "2001 hat geaendert")
        + _pruefe("NOT marketing.video_szene_wunsch_entwurf(gen_random_uuid(), 'x')", "unbekannte Szene")
        # beendet und gesendet: false, nichts geaendert
        + f"UPDATE auftrag.auftraege SET stand = 'abgebrochen' WHERE id = {a};\n"
        + _pruefe(f"NOT marketing.video_szene_wunsch_entwurf({_sz('w', 5)}, 'neu')", "beendet angenommen")
        + f"UPDATE auftrag.auftraege SET stand = 'werkbank' WHERE id = {a};\n"
        + f"SELECT auftrag.ergebnis_mischen({a}, '{{\"gesendet\": true}}');\n"
        + _pruefe(f"NOT marketing.video_szene_wunsch_entwurf({_sz('w', 5)}, 'neu')", "gesendet angenommen")
        + _pruefe(f"{entwurf.format(s=_sz('w', 5))} = 'Waermer, bitte 5'", "veraendert"))
    _lauf(pg, rumpf, "entwurfstand")


# Stand vorher -> (rueckgabe_von danach, Variante steigt beim naechsten Text, Video veraltet)
_NEU_MIT_WUNSCH = {
    "geplant": (None, False, False),
    "text_wartet": ("text", False, False),
    "text_ok": ("text", False, False),
    "wird_erzeugt": ("clip", True, False),
    "clip_wartet": ("clip", True, False),
    "fertig": ("clip", True, True),
}


@_OHNE_PG
@pytest.mark.parametrize("stand", list(_NEU_MIT_WUNSCH))
def test_neu_mit_wunsch_je_stand(pg, stand):
    a = _a("w")
    s = _sz("w", 1)
    rueckgabe, variante_steigt, veraltet = _NEU_MIT_WUNSCH[stand]
    rueckgabe_sql = "IS NULL" if rueckgabe is None else f"= '{rueckgabe}'"
    _lauf(pg, _werk("w", "t112p") + _gliederung_passt("w")
          + f"SELECT pg_temp.bis112({s}, '{stand}');\n"
          + "UPDATE marketing.video_szenen SET wunsch = 'alter Wunsch', aufgegeben = 'x', fehler = 'y' "
          + f"WHERE id = {s};\n"
          + f"CREATE TEMP TABLE vor112 AS SELECT variante FROM marketing.video_szenen WHERE id = {s};\n"
          + _pruefe(f"marketing.video_szene_neu_mit_wunsch({s}, '  Kuerzer, bitte  ')", "abgelehnt")
          + _pruefe(f"(SELECT stand FROM marketing.video_szenen WHERE id = {s}) = 'geplant'", "nicht geplant")
          + _pruefe(f"(SELECT rueckgabe_von FROM marketing.video_szenen WHERE id = {s}) {rueckgabe_sql}",
                    "rueckgabe_von falsch")
          + _pruefe(f"(SELECT wunsch = 'Kuerzer, bitte' AND aufgegeben IS NULL AND fehler IS NULL "
                    f"AND vergeben_bis IS NULL FROM marketing.video_szenen WHERE id = {s})", "Felder falsch")
          # der alte Wunsch geht nicht verloren, der neue steht am Ende der Historie
          + _pruefe(f"(SELECT array_to_string(ARRAY(SELECT w->>'text' FROM unnest(wuensche) w), '|') "
                    f"FROM marketing.video_szenen WHERE id = {s}) = 'alter Wunsch|Kuerzer, bitte'", "Historie falsch")
          + _pruefe(f"(SELECT wuensche[cardinality(wuensche)]->>'tor' FROM marketing.video_szenen WHERE id = {s}) "
                    "= 'text'", "Tor falsch")
          + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_vorschlaege WHERE szene = {s} "
                    "AND stand IN ('wartend', 'offen'))", "Vorschlag lebt")
          + _pruefe(f"(SELECT video_veraltet FROM marketing.video_werke WHERE auftrag = {a}) = {str(veraltet).lower()}",
                    "veraltet falsch")
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {a}) = 'werkbank'", "Auftrag nicht werkbank")
          + _pruefe(f"(SELECT (ergebnis->'werkbank'->'je_stand'->>'geplant')::int FROM auftrag.auftraege "
                    f"WHERE id = {a}) = 2", "nicht gezaehlt")
          # ein alter Clip-Auftrag des Arbeiters greift nicht mehr
          + _pruefe(f"marketing.video_szene_clip_setzen({s}, (SELECT variante FROM vor112), 'x.mp4', 5, 's', 'e') "
                    "IS NULL", "alter Clip angenommen")
          # der Arbeiter schreibt den Text neu: der Wunsch steht nicht doppelt, am Clip-Tor neue Variante
          + _pruefe(f"marketing.video_szene_text_setzen({s}, '{{\"sprechtext\":\"Neu\",\"bildart\":\"slide\"}}') "
                    "IS NOT NULL", "Text danach abgelehnt")
          + _pruefe(f"(SELECT variante FROM marketing.video_szenen WHERE id = {s}) = (SELECT variante FROM vor112)"
                    f" + {1 if variante_steigt else 0}", "Variante falsch")
          + _pruefe(f"(SELECT clip_datei IS NULL OR NOT {str(variante_steigt).lower()} FROM marketing.video_szenen "
                    f"WHERE id = {s})", "alter Clip steht")
          + _pruefe(f"(SELECT count(*) FROM marketing.video_szenen, unnest(wuensche) w WHERE id = {s} "
                    "AND w->>'text' = 'Kuerzer, bitte') = 1", "Wunsch doppelt"), "neu_" + stand)


@_OHNE_PG
def test_neu_mit_wunsch_grenzen_und_rueckweg(pg):
    a = _a("w")
    s1, s2 = _sz("w", 1), _sz("w", 2)
    _lauf(pg, _werk("w", "t112q")
          + f"SELECT pg_temp.fertig112({a});\n"
          + f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f1.mp4\"}}');\n"
          + _pruefe(f"marketing.video_an_sales({a}, 1)", "an_sales")
          + "CREATE TEMP TABLE vor112 AS SELECT to_jsonb(s) j FROM marketing.video_szenen s "
          + f"WHERE auftrag = {a};\n"
          + _pruefe(f"NOT marketing.video_szene_neu_mit_wunsch({s1}, '')", "leer")
          + _pruefe(f"NOT marketing.video_szene_neu_mit_wunsch({s1}, E'  \\n ')", "Leerraum")
          + _pruefe(f"NOT marketing.video_szene_neu_mit_wunsch({s1}, NULL)", "NULL")
          + _pruefe(f"NOT marketing.video_szene_neu_mit_wunsch({s1}, repeat('x', 2001))", "2001")
          + _pruefe("NOT marketing.video_szene_neu_mit_wunsch(gen_random_uuid(), 'x')", "unbekannt")
          + f"UPDATE auftrag.auftraege SET stand = 'abgebrochen' WHERE id = {a};\n"
          + _pruefe(f"NOT marketing.video_szene_neu_mit_wunsch({s1}, 'x')", "abgebrochen")
          + f"UPDATE auftrag.auftraege SET stand = 'erzeugt' WHERE id = {a};\n"
          + _pruefe(f"(SELECT jsonb_agg(j ORDER BY j->>'nr') FROM vor112) = (SELECT jsonb_agg(to_jsonb(s) "
                    f"ORDER BY s.nr::text) FROM marketing.video_szenen s WHERE auftrag = {a})", "veraendert")
          # Rueckweg von erzeugt: Szene fertig -> Video veraltet, Auftrag werkbank; 2000 Zeichen gehen
          + _pruefe(f"marketing.video_szene_neu_mit_wunsch({s2}, repeat('w', 2000))", "2000 abgelehnt")
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {a}) = 'werkbank'", "nicht zurueck")
          + _pruefe(f"(SELECT video_veraltet AND video_fehler IS NULL FROM marketing.video_werke "
                    f"WHERE auftrag = {a})", "nicht veraltet")
          + _pruefe(f"NOT marketing.video_an_sales({a}, 1)", "veraltet an Sales")
          # aus wartet_freigabe ebenso
          + f"UPDATE auftrag.auftraege SET stand = 'wartet_freigabe' WHERE id = {a};\n"
          + _pruefe(f"marketing.video_szene_neu_mit_wunsch({s1}, 'auch hier')", "wartet_freigabe abgelehnt")
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {a}) = 'werkbank'", "nicht zurueck (2)"),
          "neugrenzen")


@_OHNE_PG
def test_verbessern_wendet_alle_an_und_leert(pg):
    a = _a("w")
    _lauf(pg, _werk("w", "t112r", 3)
          + f"SELECT pg_temp.fertig112({a});\n"
          + f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f1.mp4\"}}');\n"
          + f"SELECT marketing.video_an_sales({a}, 1);\n"
          + f"UPDATE marketing.video_werke SET aufrufe = 9, aufrufe_basis = 2 WHERE auftrag = {a};\n"
          + f"SELECT marketing.video_szene_wunsch_entwurf({_sz('w', 3)}, 'Drei waermer');\n"
          + f"SELECT marketing.video_szene_wunsch_entwurf({_sz('w', 1)}, 'Eins kuerzer');\n"
          + _pruefe(f"marketing.video_verbessern({a}) = '{{\"ok\": true, \"szenen\": 2}}'::jsonb", "Antwort falsch")
          + _pruefe(f"(SELECT string_agg(nr || ':' || stand || ':' || coalesce(rueckgabe_von, '-') || ':' "
                    f"|| coalesce(wunsch, '-'), ',' ORDER BY nr) FROM marketing.video_szenen WHERE auftrag = {a}) "
                    "= '1:geplant:clip:Eins kuerzer,2:fertig:-:-,3:geplant:clip:Drei waermer'", "Szenen falsch")
          + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = {a} "
                    "AND wunsch_entwurf IS NOT NULL)", "Entwuerfe nicht geleert")
          + _pruefe(f"(SELECT aufrufe_basis FROM marketing.video_werke WHERE auftrag = {a}) = 9", "Basis falsch")
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {a}) = 'werkbank'", "nicht werkbank")
          + _pruefe(f"(SELECT video_veraltet FROM marketing.video_werke WHERE auftrag = {a})", "nicht veraltet")
          # ohne Entwuerfe: ok mit 0 Szenen, die Basis wandert trotzdem mit
          + f"UPDATE marketing.video_werke SET aufrufe = 12 WHERE auftrag = {a};\n"
          + _pruefe(f"marketing.video_verbessern({a}) = '{{\"ok\": true, \"szenen\": 0}}'::jsonb", "0 falsch")
          + _pruefe(f"(SELECT aufrufe_basis FROM marketing.video_werke WHERE auftrag = {a}) = 12", "Basis 0 falsch")
          + _pruefe("marketing.video_verbessern(gen_random_uuid()) = '{\"ok\": false}'::jsonb", "unbekannt"),
          "verbessern")


@_OHNE_PG
def test_verbessern_ist_atomar(pg):
    """Scheitert eine Szene, bleibt alles wie vorher: auch die erste, schon angewandte Szene und alle Entwuerfe."""
    a = _a("w")
    _lauf(pg, _werk("w", "t112s", 3)
          + f"SELECT pg_temp.fertig112({a});\n"
          + f"SELECT marketing.video_szene_wunsch_entwurf({_sz('w', 1)}, 'Eins');\n"
          # Leerraum geht nur am Entwurf-Weg vorbei in die Spalte; neu_mit_wunsch lehnt ihn ab
          + f"UPDATE marketing.video_szenen SET wunsch_entwurf = '   ' WHERE id = {_sz('w', 2)};\n"
          + "CREATE TEMP TABLE vor112 AS SELECT "
          + f"(SELECT jsonb_agg(to_jsonb(s) ORDER BY s.nr) FROM marketing.video_szenen s WHERE s.auftrag = {a}) sz, "
          + f"(SELECT to_jsonb(w) FROM marketing.video_werke w WHERE w.auftrag = {a}) wk;\n"
          + "DO $$ BEGIN\n"
          + f"  PERFORM marketing.video_verbessern({a});\n"
          + "  RAISE EXCEPTION 'nicht abgebrochen';\n"
          + "EXCEPTION WHEN raise_exception THEN\n"
          + "  IF SQLERRM NOT LIKE '112: Szene 2 %' THEN RAISE EXCEPTION 'falsche Meldung: %', SQLERRM; END IF;\n"
          + "END $$;\n"
          + _pruefe(f"(SELECT jsonb_agg(to_jsonb(s) ORDER BY s.nr) FROM marketing.video_szenen s "
                    f"WHERE s.auftrag = {a}) = (SELECT sz FROM vor112)", "Szenen veraendert")
          + _pruefe(f"(SELECT to_jsonb(w) FROM marketing.video_werke w WHERE w.auftrag = {a}) = "
                    "(SELECT wk FROM vor112)", "Werk veraendert"), "atomar")


@_OHNE_PG
def test_ganz_neu_sichert_loescht_und_neue_szenen_entstehen(pg):
    a = _a("w")
    clip = ("INSERT INTO marketing.video_hf_clips (auftrag, art, von_szene, nach_szene, von_variante, nach_variante, "
            "versuch, prompt, modell, dauer_s, preis, stand) SELECT {a}, 'uebergang', v.id, n.id, v.variante, "
            "n.variante, 1, 'Probe', 'kling3_0', 3, 1, 'verworfen' FROM marketing.video_szenen n "
            "JOIN marketing.video_szenen v ON v.auftrag = n.auftrag AND v.nr = 1 WHERE n.auftrag = {a} AND n.nr = 2;\n")
    _lauf(pg, _werk("w", "t112t", 3)
          + f"UPDATE marketing.video_werke SET variante_ab = 2 WHERE auftrag = {a};\n"
          + f"SELECT pg_temp.fertig112({a});\n"
          + f"SELECT marketing.video_szene_neu_mit_wunsch({_sz('w', 3)}, 'Drei anders');\n"   # Variante steigt
          + f"SELECT pg_temp.bis112({_sz('w', 3)}, 'fertig');\n"
          + f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f1.mp4\"}}');\n"
          + f"SELECT marketing.video_szene_wunsch_entwurf({_sz('w', 1)}, 'Entwurf eins');\n"
          + clip.format(a=a)
          + f"SELECT marketing.video_an_sales({a}, 1);\n"
          + f"UPDATE marketing.video_werke SET aufrufe = 7 WHERE auftrag = {a};\n"
          + "CREATE TEMP TABLE vor112 AS SELECT gliederung_fassung gf, gliederung g, "
          + "(SELECT max(variante) FROM marketing.video_szenen WHERE auftrag = w.auftrag) mv, "
          + "(SELECT array_agg(id) FROM marketing.video_szenen WHERE auftrag = w.auftrag) ids "
          + f"FROM marketing.video_werke w WHERE auftrag = {a};\n"
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {a}) = 'erzeugt'", "nicht erzeugt")
          + _pruefe(f"NOT marketing.video_ganz_neu({a}, '   ')", "leer angenommen")
          + _pruefe(f"NOT marketing.video_ganz_neu({a}, repeat('x', 2001))", "2001 angenommen")
          + _pruefe("NOT marketing.video_ganz_neu(gen_random_uuid(), 'x')", "unbekannt angenommen")
          + _pruefe(f"marketing.video_ganz_neu({a}, '  Ganz anders, bitte  ')", "abgelehnt")
          # gesichert
          + _pruefe(f"(SELECT jsonb_array_length(alte_szenen) FROM marketing.video_werke WHERE auftrag = {a}) = 1",
                    "nicht gesichert")
          + _pruefe(f"(SELECT (e->>'gliederung_fassung')::int = (SELECT gf FROM vor112) AND e ? 'am' "
                    "AND jsonb_array_length(e->'szenen') = 3 AND jsonb_array_length(e->'hf_clips') = 1 "
                    "AND e->'szenen'->0->>'wunsch_entwurf' = 'Entwurf eins' "
                    f"FROM (SELECT alte_szenen->0 e FROM marketing.video_werke WHERE auftrag = {a}) x)",
                    "Sicherung falsch")
          # geloescht, Vorschlaege behalten ihren Datensatz ohne Szene
          + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = {a})", "Szenen stehen")
          + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_hf_clips WHERE auftrag = {a})", "Clips stehen")
          + _pruefe(f"(SELECT count(*) FROM marketing.video_vorschlaege WHERE auftrag = {a} AND tor <> 'gliederung' "
                    "AND szene IS NULL) >= 6", "Vorschlaege weg")
          + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_vorschlaege WHERE auftrag = {a} "
                    "AND szene IS NOT NULL)", "Vorschlag an Szene")
          # Gliederung, Video, Basis, Auftrag
          + _pruefe(f"(SELECT gliederung_stand = 'geplant' AND gliederung_fassung = (SELECT gf FROM vor112) + 1 "
                    "AND gliederung_wunsch = 'Ganz anders, bitte' AND gliederung_aufgegeben IS NULL "
                    "AND gliederung = (SELECT g FROM vor112) "
                    "AND gliederung_wuensche[cardinality(gliederung_wuensche)]->>'text' = 'Ganz anders, bitte' "
                    "AND gliederung_wuensche[cardinality(gliederung_wuensche)]->>'tor' = 'gliederung' "
                    "AND video_veraltet AND video_fehler IS NULL AND aufrufe_basis = 7 "
                    "AND variante_ab = (SELECT mv FROM vor112) + 1 "
                    f"FROM marketing.video_werke WHERE auftrag = {a})", "Werk falsch")
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {a}) = 'werkbank'", "nicht werkbank")
          + _pruefe(f"(SELECT (ergebnis->'werkbank'->>'szenen')::int FROM auftrag.auftraege WHERE id = {a}) = 0",
                    "nicht gezaehlt")
          # neue Gliederung (Claude mit Wunsch), passt -> frische Szenen ab variante_ab, neue ids
          + "CREATE TEMP TABLE k112 AS SELECT marketing.video_gliederung_setzen(" + a + ", jsonb_build_object("
          + "'titel', 'Neu', 'stufen', jsonb_build_array(jsonb_build_object('name', 'A', 'szenen', "
          + "jsonb_build_array('n1', 'n2')))), '[]') AS k;\n"
          + _pruefe("(SELECT k FROM k112) IS NOT NULL", "Gliederung abgelehnt")
          + _pruefe("(marketing.video_entscheiden((SELECT k FROM k112), 'passt', 'selbst'))->>'ok' = 'true'",
                    "Gliederung nicht angenommen")
          + _pruefe(f"(SELECT count(*) FROM marketing.video_szenen WHERE auftrag = {a} "
                    f"AND variante = (SELECT mv FROM vor112) + 1 AND stand = 'geplant' "
                    "AND NOT (id = ANY ((SELECT ids FROM vor112)::uuid[]))) = 2", "keine frischen Szenen")
          + _pruefe(f"(SELECT count(*) FROM marketing.video_werke, unnest(gliederung_wuensche) x "
                    f"WHERE auftrag = {a} AND x->>'text' = 'Ganz anders, bitte') = 1", "Wunsch nicht genau einmal"),
          "ganzneu")


@_OHNE_PG
def test_ganz_neu_nach_aufgegebener_gliederung(pg):
    """Die Gliederung kam nicht durch (geplant + aufgegeben, noch keine Szenen): die Pruefseite hat kein "Nochmal
    schreiben" mehr, Ganz neu ist der Weg weiter. Es nimmt den Fall an und gibt die Gliederung mit Wunsch frei."""
    a = _a("w")
    _lauf(pg, _werk("w", "t112ga")
          + f"SELECT marketing.video_entscheiden(pg_temp.k112({a}), 'nochmal', 'selbst');\n"
          + _pruefe(f"marketing.video_gliederung_aufgeben({a}, 'Zu wenig Quellen.', '')", "nicht aufgegeben")
          + "CREATE TEMP TABLE vor112 AS SELECT gliederung_fassung gf FROM marketing.video_werke "
          + f"WHERE auftrag = {a};\n"
          + _pruefe(f"(SELECT gliederung_stand = 'geplant' AND gliederung_aufgegeben = 'Zu wenig Quellen.' "
                    f"FROM marketing.video_werke WHERE auftrag = {a})", "Ausgangslage")
          + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = {a})", "Szenen da")
          + _pruefe(f"marketing.video_ganz_neu({a}, 'Mit zwei Quellen')", "abgelehnt")
          + _pruefe(f"(SELECT gliederung_stand = 'geplant' AND gliederung_aufgegeben IS NULL "
                    "AND gliederung_wunsch = 'Mit zwei Quellen' AND gliederung_fassung = (SELECT gf FROM vor112) + 1 "
                    f"FROM marketing.video_werke WHERE auftrag = {a})", "Werk falsch")
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {a}) = 'werkbank'", "nicht werkbank"),
          "ganzneu_aufgegeben")


@_OHNE_PG
def test_ganz_neu_laesst_keinen_lebenden_vorschlag_ohne_szene(pg):
    """video_entscheiden haelt einen Vorschlag mit szene = NULL fuer eine Gliederung. Nach Ganz neu darf darum kein
    lebender Text- oder Clip-Vorschlag mit szene = NULL bleiben, und eine alte Kennung bewirkt nichts mehr."""
    a = _a("w")
    _lauf(pg, _werk("w", "t112u", 3) + _gliederung_passt("w")
          + f"SELECT pg_temp.bis112({_sz('w', 3)}, 'clip_wartet');\n"
          + f"SELECT pg_temp.bis112({_sz('w', 2)}, 'text_wartet');\n"
          + "CREATE TEMP TABLE alt112 AS SELECT kennung, tor FROM marketing.video_vorschlaege "
          + f"WHERE auftrag = {a} AND stand = 'wartend';\n"
          + "SELECT marketing.video_vorschlag_gepostet((SELECT kennung FROM alt112 WHERE tor = 'clip'), 'Clip');\n"
          + _pruefe("(SELECT count(*) FROM alt112) = 2", "Vorbereitung")
          + _pruefe(f"marketing.video_ganz_neu({a}, 'Neu')", "abgelehnt")
          + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_vorschlaege WHERE auftrag = {a} "
                    "AND stand IN ('wartend', 'offen') AND szene IS NULL AND tor <> 'gliederung')", "lebt ohne Szene")
          + _pruefe("(SELECT string_agg(a.tor || ':' || v.stand, ',' ORDER BY a.tor) FROM alt112 a "
                    "JOIN marketing.video_vorschlaege v USING (kennung)) = 'clip:zurueckziehen,text:erledigt'",
                    "nicht geschlossen")
          # die Gliederung steht in geplant mit fassung + 1: eine alte Kennung darf sie nicht annehmen
          + "UPDATE marketing.video_werke SET gliederung_stand = 'text_wartet' WHERE auftrag = " + a + ";\n"
          + _pruefe("(SELECT bool_and(marketing.video_entscheiden(kennung, 'passt', 'selbst') = "
                    "'{\"ok\": false}'::jsonb) FROM alt112)", "alte Kennung wirkt")
          + _pruefe(f"(SELECT gliederung_stand FROM marketing.video_werke WHERE auftrag = {a}) = 'text_wartet'",
                    "Gliederung veraendert")
          + _pruefe(f"NOT EXISTS (SELECT 1 FROM marketing.video_szenen WHERE auftrag = {a})", "Szenen angelegt")
          # selbst_entscheiden findet nichts mehr
          + _pruefe(f"marketing.video_selbst_entscheiden({a}) = 0", "selbst entschieden"), "ganzneu_lebend")


@_OHNE_PG
def test_ganz_neu_raeumt_szenen_hinweise(pg):
    """Hinweise der ersetzten Szenen (aus video_szene_fehler 's<nr>:<k>' und vom Arbeiter '<art>_s<nr>_f<fassung>'
    mit optionalem '_w<n>') fallen weg, damit die neue Szene gleicher Nummer wieder gemeldet wird. Andere Hinweise
    (Gliederung, Budget, Higgsfield) bleiben in ihrer Reihenfolge."""
    a = _a("w")
    sz3 = f"(SELECT id FROM marketing.video_szenen WHERE auftrag = {a} AND nr = 3)"
    keys = f"(SELECT string_agg(h->>'key', ',' ORDER BY o) FROM marketing.video_werke, " \
           f"jsonb_array_elements(hinweise) WITH ORDINALITY x(h, o) WHERE auftrag = {a})"
    _lauf(pg, _werk("w", "t112y", 3) + _gliederung_passt("w")
          + f"SELECT marketing.video_hinweis({a}, 'gliederung_f1', 'G');\n"
          + f"SELECT pg_temp.bis112({sz3}, 'wird_erzeugt');\n"
          + f"SELECT marketing.video_szene_fehler({sz3}, 'kaputt');\n"
          + f"SELECT marketing.video_hinweis({a}, 'quelle_s3_f1_w1', 'Q');\n"
          + f"SELECT marketing.video_hinweis({a}, 'text_s12_f2', 'T');\n"
          + f"SELECT marketing.video_hinweis({a}, 'budget_2026_12_10', 'B');\n"
          + f"SELECT marketing.video_hinweis({a}, 'hf_0a1b2c3d', 'H');\n"
          + _pruefe(f"{keys} = 'gliederung_f1,s3:1,quelle_s3_f1_w1,text_s12_f2,budget_2026_12_10,hf_0a1b2c3d'",
                    "Vorbereitung")
          + _pruefe(f"marketing.video_ganz_neu({a}, 'Neu')", "abgelehnt")
          + _pruefe(f"{keys} = 'gliederung_f1,budget_2026_12_10,hf_0a1b2c3d'", "Szenen-Hinweise nicht geraeumt")
          # neue Gliederung, neue Szene 3 scheitert erneut: der Hinweis kommt wieder
          + "SELECT marketing.video_entscheiden(marketing.video_gliederung_setzen(" + a + ", jsonb_build_object("
          + "'titel', 'Neu', 'stufen', jsonb_build_array(jsonb_build_object('name', 'A', 'szenen', "
          + "jsonb_build_array('n1', 'n2', 'n3')))), '[]'), 'passt', 'selbst');\n"
          + f"SELECT pg_temp.bis112({sz3}, 'wird_erzeugt');\n"
          + _pruefe(f"marketing.video_szene_fehler({sz3}, 'wieder kaputt')", "Fehler abgelehnt")
          + _pruefe(f"{keys} = 'gliederung_f1,budget_2026_12_10,hf_0a1b2c3d,s3:1'", "neuer Hinweis fehlt")
          + _pruefe(f"marketing.video_hinweis({a}, 'quelle_s3_f1_w1', 'Q')", "Arbeiter-Hinweis abgelehnt"),
          "ganzneu_hinweise")


@_OHNE_PG
def test_gesendet_sperrt(pg):
    """Nach dem Senden (ergebnis.gesendet oder Auftrag fertig) aendert keine der Funktionen etwas."""
    a = _a("w")
    s = _sz("w", 1)
    for art, setzen in (("ergebnis", f"SELECT auftrag.ergebnis_mischen({a}, '{{\"gesendet\": true}}');\n"),
                        ("fertig", f"UPDATE auftrag.auftraege SET stand = 'fertig' WHERE id = {a};\n")):
        _lauf(pg, _werk("w", "t112v")
              + f"SELECT pg_temp.fertig112({a});\n"
              + f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f1.mp4\"}}');\n"
              + f"SELECT marketing.video_szene_wunsch_entwurf({_sz('w', 2)}, 'Zwei');\n"
              + setzen
              + "CREATE TEMP TABLE vor112 AS SELECT "
              + f"(SELECT jsonb_agg(to_jsonb(s) ORDER BY s.nr) FROM marketing.video_szenen s WHERE s.auftrag = {a}) sz,"
              + f" (SELECT to_jsonb(w) FROM marketing.video_werke w WHERE w.auftrag = {a}) wk,"
              + f" (SELECT to_jsonb(x) FROM auftrag.auftraege x WHERE x.id = {a}) au,"
              + f" (SELECT jsonb_agg(to_jsonb(v) ORDER BY v.kennung) FROM marketing.video_vorschlaege v "
              + f"WHERE v.auftrag = {a}) vo;\n"
              + _pruefe(f"NOT marketing.video_szene_wunsch_entwurf({s}, 'x')", "Entwurf")
              + _pruefe(f"NOT marketing.video_szene_neu_mit_wunsch({s}, 'x')", "neu_mit_wunsch")
              + _pruefe(f"marketing.video_verbessern({a}) = '{{\"ok\": false}}'::jsonb", "verbessern")
              + _pruefe(f"NOT marketing.video_ganz_neu({a}, 'x')", "ganz_neu")
              + _pruefe(f"NOT marketing.video_an_sales({a}, 1)", "an_sales")
              + _pruefe(f"(SELECT jsonb_agg(to_jsonb(s) ORDER BY s.nr) FROM marketing.video_szenen s "
                        f"WHERE s.auftrag = {a}) = (SELECT sz FROM vor112)", "Szenen veraendert")
              + _pruefe(f"(SELECT to_jsonb(w) FROM marketing.video_werke w WHERE w.auftrag = {a}) = "
                        "(SELECT wk FROM vor112)", "Werk veraendert")
              + _pruefe(f"(SELECT to_jsonb(x) FROM auftrag.auftraege x WHERE x.id = {a}) = (SELECT au FROM vor112)",
                        "Auftrag veraendert")
              + _pruefe(f"(SELECT jsonb_agg(to_jsonb(v) ORDER BY v.kennung) FROM marketing.video_vorschlaege v "
                        f"WHERE v.auftrag = {a}) = (SELECT vo FROM vor112)", "Vorschlaege veraendert"),
              "gesendet_" + art)


@_OHNE_PG
def test_sales_rueckweg_nicht_nach_dem_senden(pg):
    a = _a("w")
    _lauf(pg, _werk("w", "t112x")
          + f"SELECT pg_temp.fertig112({a});\n"
          + f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f1.mp4\"}}');\n"
          + _pruefe(f"marketing.video_an_sales({a}, 1)", "an_sales")
          + f"SELECT auftrag.ergebnis_mischen({a}, '{{\"gesendet\": true}}');\n"
          + _pruefe(f"NOT auftrag.sales_stand_setzen({a}, 'erzeugt', 'werkbank')", "gesendet zurueck")
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {a}) = 'erzeugt'", "Stand veraendert")
          # die uebrigen Uebergaenge von Sales bleiben, auch nach dem Senden
          + _pruefe(f"auftrag.sales_stand_setzen({a}, 'erzeugt', 'wartet_freigabe')", "Freigabe gesperrt")
          + f"UPDATE auftrag.auftraege SET stand = 'erzeugt' WHERE id = {a};\n"
          + f"SELECT auftrag.ergebnis_mischen({a}, '{{\"gesendet\": false}}');\n"
          + _pruefe(f"auftrag.sales_stand_setzen({a}, 'erzeugt', 'werkbank')", "ungesendet gesperrt"),
          "rueckweg_gesendet")


# --- Abschluss: Versand gegen Verbessern, werkbank -> fertig, offene Videos (live) ----------------------------------

def _bis_wartet(a: str) -> str:
    """Werk durch alle Szenen, Video melden, an Sales, Sales legt Entwuerfe an (wartet_freigabe)."""
    return (f"SELECT pg_temp.fertig112({a});\n"
            f"SELECT marketing.video_fertig_setzen({a}, '{{\"datei\":\"f1.mp4\"}}');\n"
            + _pruefe(f"marketing.video_an_sales({a}, 1)", "an_sales")
            + _pruefe(f"auftrag.sales_stand_setzen({a}, 'erzeugt', 'wartet_freigabe')", "wartet_freigabe"))


@_OHNE_PG
def test_video_senden_markiert_nur_in_wartet_freigabe(pg):
    """F1a/b: Sales markiert den Versand (gesendet = true), bevor etwas hinausgeht, und nur in wartet_freigabe. Danach
    sperrt Marketing Verbessern, eine neu geschriebene Szene und Ganz neu. Steht das Video wieder in der Werkbank,
    darf Sales nicht senden, und nichts aendert sich."""
    a, b = _a("w"), _a("b")
    _lauf(pg, _werk("w", "t112y") + _werk("b", "t112y") + _bis_wartet(a) + _bis_wartet(b)
          + f"SELECT marketing.video_szene_wunsch_entwurf({_sz('w', 1)}, 'Eins kuerzer');\n"
          + _pruefe(f"auftrag.sales_video_senden({a})", "wartet_freigabe abgelehnt")
          + _pruefe(f"(SELECT ergebnis->'gesendet' FROM auftrag.auftraege WHERE id = {a}) = 'true'::jsonb",
                    "nicht markiert")
          + _pruefe(f"auftrag.sales_video_senden({a})", "zweiter Entwurf abgelehnt")
          + _pruefe(f"marketing.video_verbessern({a}) = '{{\"ok\": false}}'::jsonb", "Verbessern nach dem Markieren")
          + _pruefe(f"NOT marketing.video_szene_neu_mit_wunsch({_sz('w', 2)}, 'x')", "Szene nach dem Markieren")
          + _pruefe(f"NOT marketing.video_ganz_neu({a}, 'x')", "Ganz neu nach dem Markieren")
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {a}) = 'wartet_freigabe'", "Stand veraendert")
          # umgekehrt: Marketing war zuerst (Szene neu geschrieben, Auftrag werkbank) -> Sales sendet nicht
          + _pruefe(f"marketing.video_szene_neu_mit_wunsch({_sz('b', 1)}, 'Kuerzer')", "Szene abgelehnt")
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {b}) = 'werkbank'", "nicht werkbank")
          + _pruefe(f"auftrag.sales_video_senden({b}) IS FALSE", "Senden aus werkbank")
          + _pruefe(f"(SELECT ergebnis ? 'gesendet' FROM auftrag.auftraege WHERE id = {b}) IS FALSE",
                    "werkbank markiert")
          + f"UPDATE auftrag.auftraege SET stand = 'erzeugt' WHERE id = {b};\n"
          + _pruefe(f"auftrag.sales_video_senden({b}) IS FALSE", "Senden aus erzeugt")
          # kein Video-Auftrag von Sales: NULL (Reel, fremder Absender, unbekannt)
          + "CREATE TEMP TABLE r112 AS SELECT auftrag.anlegen('sales', 'marketing', 't112z', 'probe', 'reel', "
          + "'{}') AS r;\n"
          + "UPDATE auftrag.auftraege SET stand = 'wartet_freigabe' WHERE id = (SELECT r FROM r112);\n"
          + _pruefe("auftrag.sales_video_senden((SELECT r FROM r112)) IS NULL", "Reel")
          + _pruefe("(SELECT ergebnis FROM auftrag.auftraege WHERE id = (SELECT r FROM r112)) = '{}'::jsonb",
                    "Reel markiert")
          + f"UPDATE auftrag.auftraege SET von = 'rowboat', stand = 'wartet_freigabe' WHERE id = {b};\n"
          + _pruefe(f"auftrag.sales_video_senden({b}) IS NULL", "fremder Absender")
          + _pruefe("auftrag.sales_video_senden(gen_random_uuid()) IS NULL", "unbekannt"), "senden")


@_OHNE_PG
def test_werkbank_fertig_nur_nach_dem_senden(pg):
    """F1c: lag das Video wieder in der Werkbank, als ein Entwurf hinausging, schliesst Sales den Auftrag mit
    werkbank -> fertig ab. Ohne ergebnis.gesendet nicht, und nie fuer ein Reel."""
    a = _a("w")
    _lauf(pg, _werk("w", "t112z") + _bis_wartet(a)
          + _pruefe(f"marketing.video_szene_neu_mit_wunsch({_sz('w', 1)}, 'Kuerzer')", "Szene abgelehnt")
          + _pruefe(f"NOT auftrag.sales_stand_setzen({a}, 'werkbank', 'fertig')", "fertig ohne gesendet")
          + _pruefe(f"NOT auftrag.stand_setzen({a}, 'werkbank', 'fertig')", "Kern: fertig ohne gesendet")
          + _pruefe(f"(SELECT stand FROM auftrag.auftraege WHERE id = {a}) = 'werkbank'", "Stand veraendert")
          + f"SELECT auftrag.ergebnis_mischen({a}, '{{\"gesendet\": true}}');\n"
          + _pruefe(f"auftrag.sales_stand_setzen({a}, 'werkbank', 'fertig')", "fertig abgelehnt")
          + _pruefe(f"(SELECT stand || ':' || (verlauf[array_upper(verlauf, 1)]->>'stand') FROM auftrag.auftraege "
                    f"WHERE id = {a}) = 'fertig:fertig'", "nicht fertig")
          + _pruefe(f"marketing._video_gesendet({a})", "fertig nicht gesperrt")
          + "CREATE TEMP TABLE r112 AS SELECT auftrag.anlegen('sales', 'marketing', 't112z', 'probe', 'reel', "
          + "'{\"gesendet\": true}') AS r;\n"
          + "UPDATE auftrag.auftraege SET stand = 'werkbank', ergebnis = '{\"gesendet\": true}' "
          + "WHERE id = (SELECT r FROM r112);\n"
          + _pruefe("NOT auftrag.sales_stand_setzen((SELECT r FROM r112), 'werkbank', 'fertig')", "Reel fertig"),
          "werkbank_fertig")


@_OHNE_PG
def test_offene_videos_laufen_nicht_ab_und_werden_spaeter_vergeben(pg):
    """F2: ablaufen laesst einen offenen Video-Auftrag stehen (der Arbeiter war aus), Reels und Auftraege in
    in_arbeit laufen ab wie bisher. Holt der Arbeiter ihn spaeter, beginnt die Frist neu."""
    _lauf(pg, "CREATE TEMP TABLE f112 (name text PRIMARY KEY, a uuid);\n"
          + "INSERT INTO f112 SELECT 'vo', auftrag.anlegen('sales', 'marketing', 't112f', 'probe', 'video', '{}');\n"
          + "INSERT INTO f112 SELECT 'vi', auftrag.anlegen('sales', 'marketing', 't112f', 'probe', 'video', '{}');\n"
          + "INSERT INTO f112 SELECT 'ro', auftrag.anlegen('sales', 'marketing', 't112f', 'probe', 'reel', '{}');\n"
          + "UPDATE auftrag.auftraege SET frist_bis = now() - interval '1 day', "
          + "angelegt = now() - interval '1 day' WHERE id IN (SELECT a FROM f112);\n"
          + "UPDATE auftrag.auftraege SET stand = 'in_arbeit', vergeben_bis = now() + interval '10 min' "
          + "WHERE id = (SELECT a FROM f112 WHERE name = 'vi');\n"
          + _pruefe("auftrag.ablaufen() >= 2", "nichts abgelaufen")
          + _pruefe("(SELECT string_agg(f.name || ':' || x.stand, ',' ORDER BY f.name) FROM f112 f "
                    "JOIN auftrag.auftraege x ON x.id = f.a) = 'ro:abgelaufen,vi:abgelaufen,vo:offen'",
                    "falsch abgelaufen")
          + "CREATE TEMP TABLE n112 AS SELECT auftrag.video_naechster(interval '10 min') AS j;\n"
          + _pruefe("(SELECT (j->>'id')::uuid FROM n112) = (SELECT a FROM f112 WHERE name = 'vo')",
                    "spaetes Video nicht vergeben")
          + _pruefe("(SELECT stand = 'in_arbeit' AND frist_bis > now() + interval '119 minutes' "
                    "FROM auftrag.auftraege WHERE id = (SELECT a FROM f112 WHERE name = 'vo'))", "Frist nicht neu")
          + "SELECT auftrag.ablaufen();\n"
          + _pruefe("(SELECT stand FROM auftrag.auftraege WHERE id = (SELECT a FROM f112 WHERE name = 'vo')) "
                    "= 'in_arbeit'", "gleich wieder abgelaufen")
          # ein Reel nach Fristende vergibt naechster weiter nicht
          + "INSERT INTO f112 SELECT 'r2', auftrag.anlegen('sales', 'marketing', 't112f', 'probe', 'reel', '{}');\n"
          + "UPDATE auftrag.auftraege SET frist_bis = now() - interval '1 min' "
          + "WHERE id = (SELECT a FROM f112 WHERE name = 'r2');\n"
          + _pruefe("auftrag.naechster('marketing', interval '10 min') IS NULL", "spaetes Reel vergeben"),
          "ablaufen")


def _ausgabe_wert(aus: str, schluessel: str) -> str:
    treffer = re.findall(rf"{schluessel}=(\S+)", aus)
    assert treffer, aus
    return treffer[-1]


def _wettlauf(pg, laden: str, erst: str, dann: str, vorher: str = "") -> tuple[str, str, str, float]:
    """Echter Wettlauf zweier Sitzungen: Probe-Auftrag bis wartet_freigabe (festgeschrieben, Tabelle wl112; am Ende
    wieder geloescht). Sitzung 1 fuehrt `erst` aus und haelt ihre Transaktion 3 s offen; waehrenddessen fuehrt
    Sitzung 2 `dann` aus. `vorher` laeuft mit im Aufbau. Alle sehen die Auftrags-id als (SELECT a FROM wl112).
    -> (Ausgabe 1, Ausgabe 2, Endstand 'stand:gesendet', Wartezeit von Sitzung 2 in s)."""
    pg.ausfuehren("BEGIN;\n" + HILFEN_SQL + "CREATE TABLE wl112 (a uuid);\n"
                  f"INSERT INTO wl112 SELECT pg_temp.werk112('{laden}', 2);\n"
                  + _bis_wartet("(SELECT a FROM wl112)") + vorher + "COMMIT;\n")
    try:
        aus: dict[str, str] = {}
        erste = threading.Thread(target=lambda: aus.update(
            erst=pg.ausfuehren("BEGIN;\n" + erst + "SELECT pg_sleep(3);\nCOMMIT;\n")))
        erste.start()
        frist = time.monotonic() + 30
        while "schlaeft=1" not in pg.ausfuehren(
                "SELECT 'schlaeft=' || count(*) FROM pg_stat_activity "
                "WHERE query LIKE 'SELECT pg_sleep(3)%' AND pid <> pg_backend_pid();"):
            assert erste.is_alive() and time.monotonic() < frist, aus
            time.sleep(0.05)
        start = time.monotonic()
        aus["dann"] = pg.ausfuehren("BEGIN;\n" + dann + "COMMIT;\n")
        gewartet = time.monotonic() - start
        erste.join(60)
        ende = pg.ausfuehren("SELECT 'ende=' || stand || ':' || coalesce(ergebnis->>'gesendet', '-') "
                             "FROM auftrag.auftraege WHERE id = (SELECT a FROM wl112);")
        return aus["erst"], aus["dann"], _ausgabe_wert(ende, "ende"), gewartet
    finally:
        pg.ausfuehren("DELETE FROM marketing.video_vorschlaege WHERE auftrag IN (SELECT a FROM wl112);\n"
                      "DELETE FROM marketing.video_hf_clips WHERE auftrag IN (SELECT a FROM wl112);\n"
                      "DELETE FROM marketing.video_szenen WHERE auftrag IN (SELECT a FROM wl112);\n"
                      "DELETE FROM marketing.video_werke WHERE auftrag IN (SELECT a FROM wl112);\n"
                      "DELETE FROM auftrag.auftraege WHERE id IN (SELECT a FROM wl112);\n"
                      "DROP TABLE wl112;\n")


_SZENE_1 = "(SELECT id FROM marketing.video_szenen WHERE auftrag = (SELECT a FROM wl112) AND nr = 1)"


@_OHNE_PG
def test_wettlauf_versand_zuerst_dann_verbessern(pg):
    """F1: Sales markiert den Versand und haelt die Zeile, gleichzeitig schreibt Marketing eine fertige Szene neu
    (Verbessern). Marketing wartet, sieht danach gesendet und aendert nichts: der Auftrag bleibt wartet_freigabe."""
    erst, dann, ende, gewartet = _wettlauf(
        pg, "t112w",
        "DO $$ BEGIN RAISE NOTICE 'senden=%', auftrag.sales_video_senden((SELECT a FROM wl112)); END $$;\n",
        f"DO $$ BEGIN RAISE NOTICE 'neu=%', marketing.video_szene_neu_mit_wunsch({_SZENE_1}, 'Kuerzer'); END $$;\n")
    assert _ausgabe_wert(erst, "senden") == "t"
    assert _ausgabe_wert(dann, "neu") == "f"
    assert ende == "wartet_freigabe:true"
    assert gewartet > 0.5


@_OHNE_PG
def test_wettlauf_verbessern_zuerst_dann_versand(pg):
    """F1 umgekehrt: Marketing schreibt eine fertige Szene neu (Auftrag -> werkbank) und haelt die Zeile, gleichzeitig
    will Sales senden. Sales wartet, sieht danach werkbank und sendet nicht."""
    erst, dann, ende, gewartet = _wettlauf(
        pg, "t112x",
        f"DO $$ BEGIN RAISE NOTICE 'neu=%', marketing.video_szene_neu_mit_wunsch({_SZENE_1}, 'Kuerzer'); END $$;\n",
        "DO $$ BEGIN RAISE NOTICE 'senden=%', "
        "coalesce(auftrag.sales_video_senden((SELECT a FROM wl112))::text, 'null'); END $$;\n")
    assert _ausgabe_wert(erst, "neu") == "t"
    assert _ausgabe_wert(dann, "senden") == "false"
    assert ende == "werkbank:-"
    assert gewartet > 0.5


@_OHNE_PG
def test_wettlauf_versand_zuerst_dann_verbessern_mit_entwurf(pg):
    """Wie oben, aber ueber "Verbessern" mit gespeichertem Wunsch: Marketing bekommt ok false (kein Abbruch), der
    Wunsch-Entwurf bleibt stehen, der Auftrag bleibt wartet_freigabe."""
    erst, dann, ende, gewartet = _wettlauf(
        pg, "t112v",
        "DO $$ BEGIN RAISE NOTICE 'senden=%', auftrag.sales_video_senden((SELECT a FROM wl112)); END $$;\n",
        "DO $$ BEGIN RAISE NOTICE 'verbessern=%', "
        "replace(marketing.video_verbessern((SELECT a FROM wl112))::text, ' ', ''); END $$;\n"
        "DO $$ BEGIN RAISE NOTICE 'entwurf=%', (SELECT wunsch_entwurf FROM marketing.video_szenen "
        f"WHERE id = {_SZENE_1}); END $$;\n",
        vorher=f"SELECT marketing.video_szene_wunsch_entwurf({_SZENE_1}, 'Kuerzer');\n")
    assert _ausgabe_wert(erst, "senden") == "t"
    assert _ausgabe_wert(dann, "verbessern") == '{"ok":false}'
    assert _ausgabe_wert(dann, "entwurf") == "Kuerzer"
    assert ende == "wartet_freigabe:true"
    assert gewartet > 0.5
