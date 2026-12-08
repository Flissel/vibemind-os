"""Statische Pruefung der Migration 104 (Marke loeschen raeumt die Video-Werkbank mit) und ihrer Verifikation.

Kein Datenbankzugriff: Der echte Lauf ist die migration_probe (104 + verify_104 in ROLLBACK).
"""
import re
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "db"
MIGRATION = DB / "104_marke_loeschen_videos.sql"
VORGAENGER = DB / "095_kampagnen.sql"
VERIFY = DB / "verify_104.sql"

KOPF = "CREATE OR REPLACE FUNCTION marketing.pult_mandant_loeschen(p_mandant text, p_bestaetigung text, p_von text)"
# Kinder vor Eltern: Clips und Vorschlaege haengen an Szenen, alle drei am Werk.
WERKBANK = ("video_hf_clips", "video_vorschlaege", "video_szenen", "video_werke")


def _sql() -> str:
    return MIGRATION.read_text(encoding="utf-8")


def _ohne_kommentare(s: str) -> str:
    return "\n".join(re.sub(r"--.*$", "", z) for z in s.splitlines())


def _code_zeilen(s: str) -> list[str]:
    return [z.strip() for z in s.splitlines() if z.strip() and not z.strip().startswith("--")]


def _rumpf(s: str) -> str:
    """Die Funktion pult_mandant_loeschen von CREATE bis END $$; (ohne Kommentare)."""
    s = _ohne_kommentare(s)
    start = s.index(KOPF)
    ende = s.index("END $$;", start)
    return s[start:ende]


def _geloeschte(rumpf: str) -> list[str]:
    return re.findall(r"DELETE FROM marketing\.(\w+)", rumpf)


def test_eine_transaktion():
    zeilen = _code_zeilen(_sql())
    assert zeilen[0] == "BEGIN;"
    assert zeilen[-1] == "COMMIT;"
    assert zeilen.count("BEGIN;") == 1 and zeilen.count("COMMIT;") == 1


def test_genau_eine_funktion_mit_gleicher_signatur():
    s = _sql()
    assert s.count(KOPF) == 1
    assert len(re.findall(r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION", s, flags=re.IGNORECASE)) == 1
    assert re.search(r"RETURNS\s+jsonb\s+LANGUAGE\s+plpgsql", _rumpf(s))


def test_rechte_wie_094():
    s = _ohne_kommentare(_sql())
    assert "SECURITY DEFINER" not in s
    assert not re.search(r"\bGRANT\b", s)


def test_kopf_nennt_aufrufende_rolle_und_auftragsbuch():
    kopf = _sql().split("BEGIN;", 1)[0]
    assert "supabase_admin" in kopf
    assert "bleiben stehen" in kopf and "Marke geloescht" in kopf


def test_alles_aus_095_wird_weiter_geloescht():
    alt = _geloeschte(_rumpf(VORGAENGER.read_text(encoding="utf-8")))
    assert "kampagnen" in alt and "medien_mandant" in alt and "mandanten" in alt
    neu = set(_geloeschte(_rumpf(_sql())))
    for tabelle in alt:
        assert tabelle in neu, tabelle


def test_werkbank_wird_geloescht_kinder_vor_eltern_vor_der_marke():
    r = _rumpf(_sql())
    stellen = []
    for tabelle in WERKBANK:
        treffer = [m.start() for m in re.finditer(rf"DELETE FROM marketing\.{tabelle}\b", r)]
        assert len(treffer) == 1, tabelle
        stellen.append(treffer[0])
    assert stellen == sorted(stellen)
    assert stellen[-1] < r.index("DELETE FROM marketing.mandanten")
    # nach dem Block Ton, Video, Medien-Zuordnung
    assert r.index("DELETE FROM marketing.medien_mandant") < stellen[0]


def test_werkbank_zaehlt_wie_die_nachbarn():
    r = _rumpf(_sql())
    for tabelle in WERKBANK:
        assert f"GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('{tabelle}', k);" in r, tabelle


def test_werkbank_ueber_das_werk_der_marke():
    r = re.sub(r"\s+", " ", _rumpf(_sql()))
    for tabelle in WERKBANK[:3]:
        assert re.search(rf"DELETE FROM marketing\.{tabelle} \w+ USING marketing\.video_werke w WHERE [^;]*"
                         rf"w\.mandant = p_mandant", r), tabelle
    assert "DELETE FROM marketing.video_werke WHERE mandant = p_mandant;" in r


def test_auftragsbuch_bleibt():
    r = _rumpf(_sql())
    for anweisung in re.findall(r"DELETE\b[^;]*;", r, flags=re.IGNORECASE):
        assert "auftrag.auftraege" not in anweisung, anweisung


def _sperre() -> str:
    r = re.sub(r"\s+", " ", _rumpf(_sql()))
    return r[:r.index("Ein Auftrag dieser Marke laeuft gerade - danach erneut versuchen")]


def test_laufende_leihe_sperrt():
    sperre = _sperre()
    assert re.search(r"EXISTS \(SELECT 1 FROM marketing\.video_szenen s JOIN marketing\.video_werke w "
                     r"ON w\.auftrag = s\.auftrag WHERE w\.mandant = p_mandant AND s\.vergeben_bis > now\(\)\)", sperre)


def test_bestellter_clip_sperrt_auch_ohne_leihe():
    # 102: video_hf_auftrag_merken legt die Leihe absichtlich in die Vergangenheit; bestellt ist bezahlt.
    assert re.search(r"EXISTS \(SELECT 1 FROM marketing\.video_hf_clips h JOIN marketing\.video_werke w "
                     r"ON w\.auftrag = h\.auftrag WHERE w\.mandant = p_mandant "
                     r"AND \(h\.vergeben_bis > now\(\) OR h\.stand = 'bestellt'\)\)", _sperre())


def test_ausgeliehener_auftrag_im_auftragsbuch_sperrt():
    assert ("EXISTS (SELECT 1 FROM auftrag.auftraege WHERE mandant = p_mandant AND an = 'marketing' "
            "AND stand = 'in_arbeit' AND vergeben_bis > now())") in _sperre()


def _schliessen(r: str) -> str:
    treffer = re.findall(r"UPDATE auftrag\.auftraege\b[^;]*;", r)
    assert len(treffer) == 1, treffer
    return treffer[0]


def test_offene_auftraege_der_marke_werden_geschlossen_nicht_geloescht():
    r = re.sub(r"\s+", " ", _rumpf(_sql()))
    u = _schliessen(r)
    # jeder nicht-abschliessende Stand; fertig, abgebrochen, fehler, abgelaufen bleiben
    assert ("WHERE mandant = p_mandant AND an = 'marketing' "
            "AND stand IN ('offen', 'in_arbeit', 'werkbank', 'erzeugt', 'wartet_freigabe')") in u
    for endstand in ("fertig", "abgebrochen", "abgelaufen"):
        assert f"'{endstand}'" not in u, endstand
    assert "SET stand = 'fehler', fehler = 'Marke geloescht', vergeben_bis = NULL, geaendert = now()" in u
    assert ("verlauf = array_append(verlauf, jsonb_build_object('stand', 'fehler', 'zeit', now(), "
            "'fehler', 'Marke geloescht'))") in u
    # nach der Sperre, vor dem replica-Schalter: wie jedes andere Schreiben ins Auftragsbuch (Trigger, Fremdschluessel)
    stelle = r.index(u)
    assert r.index("Ein Auftrag dieser Marke laeuft gerade") < stelle
    assert stelle < r.index("PERFORM set_config('session_replication_role', 'replica', true)")
    assert stelle < r.index("DELETE FROM marketing.video_hf_clips") < r.index("DELETE FROM marketing.mandanten")
    nach = r[stelle + len(u):]
    assert nach.lstrip().startswith(
        "GET DIAGNOSTICS k = ROW_COUNT; n := n || jsonb_build_object('auftraege_geschlossen', k);")


def _staende(anweisung: str) -> list[str]:
    m = re.search(r"stand IN \(([^)]*)\)", anweisung)
    assert m, anweisung
    return re.findall(r"'(\w+)'", m.group(1))


def test_auftragszeilen_werden_vor_der_pruefung_gesperrt():
    # Sonst vergibt auftrag.naechster / video_naechster (FOR UPDATE SKIP LOCKED) zwischen Pruefung und UPDATE
    # eine Leihe, und das UPDATE schliesst einen Auftrag, an dem gerade gearbeitet wird.
    r = re.sub(r"\s+", " ", _rumpf(_sql()))
    sperren = re.findall(r"PERFORM 1 FROM auftrag\.auftraege\b[^;]*;", r)
    assert len(sperren) == 1, sperren
    p = sperren[0]
    assert p.startswith(
        "PERFORM 1 FROM auftrag.auftraege WHERE mandant = p_mandant AND an = 'marketing' AND stand IN (")
    assert p.endswith(") FOR UPDATE;")
    assert "SKIP LOCKED" not in p and "NOWAIT" not in p
    # dieselben Staende wie das Schliessen
    assert _staende(p) == _staende(_schliessen(r))
    # nach der Verteiler-Pruefung, direkt vor dem IF EXISTS der Sperre
    stelle = r.index(p)
    assert r.index("erst den Verteiler leeren") < stelle
    assert r[stelle + len(p):].lstrip().startswith("IF EXISTS (SELECT 1 FROM marketing.bild_auftraege")


def test_verify_104_inhalt():
    v = VERIFY.read_text(encoding="utf-8")
    kopf = v.split("DO $$", 1)[0]
    assert "ROLLBACK" in kopf
    assert not re.search(r"^[ \t]*(BEGIN|COMMIT|ROLLBACK)[ \t]*;[ \t]*$", v, flags=re.IGNORECASE | re.MULTILINE)
    assert v.count("DO $$") == v.count("END $$;") >= 1
    assert "probe_104" in v
    assert "password" not in v.lower()
    for tabelle in WERKBANK:
        assert tabelle in v, tabelle
    assert "auftrag.auftraege" in v
    assert "interval '5 min'" in v
    assert "auftraege_geschlossen" in v
    assert "Marke geloescht" in v
    assert "cardinality(verlauf)" in v
    assert "probe_104_andere" in v               # Auftrag einer anderen Marke bleibt unberuehrt
    assert "'marketing', 'sales'" in v           # Auftrag der Marke an einen anderen Empfaenger bleibt
    assert "'erzeugt'" in v and "'wartet_freigabe'" in v
    assert "o_fertig" in v                       # abgeschlossener Auftrag der Marke bleibt unberuehrt
