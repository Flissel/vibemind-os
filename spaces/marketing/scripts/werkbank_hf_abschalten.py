"""Einmal-Skript beim Ausrollen der Werkbank im Selbstlauf (10.12.2026): Higgsfield ist fest aus. Die
Higgsfield-Uebergaenge laufender Werke werden Blenden (marketing.video_hf_abschalten, Migration 112).

Ohne --ausfuehren wird nur gelesen (ein SELECT), es aendert sich nichts. Die Liste zeigt je Werk, dessen Auftrag in
in_arbeit oder werkbank steht: Kurz-id, Stand, letzte Aenderung, Zahl der higgsfield-Uebergaenge und die
Higgsfield-Clips je Stand. Clips in `bestellt` laesst die Funktion stehen (die Bestellung laeuft bei Higgsfield);
sie werden eigens genannt. Dazu, nur zur Kenntnis und unveraendert, die Video-Auftraege in erzeugt und
wartet_freigabe.

Mit --ausfuehren wird nach der Liste je Werk video_hf_abschalten gerufen, jedes Werk in einem eigenen psql-Aufruf
(eigene kurze Transaktion, lock_timeout 5 s), nie alle in einer Transaktion. Ein Fehler bei einem Werk haelt die
anderen nicht auf; die Rueckgabe ist dann 1.

Ausgabe nur Kurz-ids, Staende, Zahlen und Zeiten. DB-Zugang wie scripts/migration_probe.py (_db._run_psql).

    python -m spaces.marketing.scripts.werkbank_hf_abschalten
    python -m spaces.marketing.scripts.werkbank_hf_abschalten --ausfuehren
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import uuid

from spaces.marketing.sync import _db

# Ein SELECT, eine JSON-Zeile (jsonb: ohne Zeilenumbrueche): {"werke": [...], "kenntnis": [...]}.
LISTE_SQL = """SELECT jsonb_build_object(
  'werke', COALESCE((SELECT jsonb_agg(w ORDER BY w.angelegt, w.id) FROM (
      SELECT a.id::text AS id, a.stand, a.angelegt, a.geaendert,
             (SELECT count(*) FROM marketing.video_szenen s
               WHERE s.auftrag = a.id AND s.uebergang = 'higgsfield') AS higgsfield,
             COALESCE((SELECT jsonb_object_agg(c.stand, c.n) FROM (
                 SELECT stand, count(*) AS n FROM marketing.video_hf_clips
                  WHERE auftrag = a.id GROUP BY stand) c), '{}'::jsonb) AS clips
        FROM auftrag.auftraege a JOIN marketing.video_werke vw ON vw.auftrag = a.id
       WHERE a.art = 'video' AND a.stand IN ('in_arbeit', 'werkbank')) w), '[]'::jsonb),
  'kenntnis', COALESCE((SELECT jsonb_agg(k ORDER BY k.angelegt, k.id) FROM (
      SELECT id::text AS id, stand, angelegt, geaendert FROM auftrag.auftraege
       WHERE art = 'video' AND stand IN ('erzeugt', 'wartet_freigabe')) k), '[]'::jsonb)
);
"""

SATZ_PSQL_FEHLER = "psql meldet einen Fehler ohne ERROR-Zeile (Text nicht gezeigt)"
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

CLIP_STAENDE = ("vorgeschlagen", "freigegeben", "bestellt", "fertig", "verworfen", "fehler", "ueberholt")


def _kurz(wert) -> str:
    return str(wert)[:8]


def _zeit(wert) -> str:
    """ISO-Zeit aus json -> 'JJJJ-MM-TT HH:MM' (Ortszeit der Datenbank, wie geliefert)."""
    return str(wert or "")[:16].replace("T", " ")


def _clips(clips: dict) -> str:
    teile = [f"{st} {clips[st]}" for st in CLIP_STAENDE if clips.get(st)]
    teile += [f"{st} {n}" for st, n in sorted(clips.items()) if st not in CLIP_STAENDE and n]
    return ", ".join(teile) or "keine"


def _liste() -> dict:
    aus = _db._run_psql(LISTE_SQL, None, streng=True).strip()
    return json.loads(aus) if aus else {"werke": [], "kenntnis": []}


def _zeigen(daten: dict) -> None:
    werke = daten.get("werke") or []
    print(f"Werke in in_arbeit/werkbank: {len(werke)}")
    for w in werke:
        print(f"  {_kurz(w['id'])}  {w['stand']:<10} geaendert {_zeit(w.get('geaendert'))}  "
              f"higgsfield {int(w.get('higgsfield') or 0)}  Clips: {_clips(w.get('clips') or {})}")
    bestellt = [w for w in werke if (w.get("clips") or {}).get("bestellt")]
    if bestellt:
        print("  Clips in 'bestellt' bleiben stehen (Bestellung laeuft bei Higgsfield): "
              + ", ".join(f"{_kurz(w['id'])} ({w['clips']['bestellt']})" for w in bestellt))
    kenntnis = daten.get("kenntnis") or []
    print(f"Video-Auftraege in erzeugt/wartet_freigabe (nur zur Kenntnis, bleiben unveraendert): {len(kenntnis)}")
    for k in kenntnis:
        print(f"  {_kurz(k['id'])}  {k['stand']:<15} geaendert {_zeit(k.get('geaendert'))}")


def _abschalten(gueltig: str) -> dict | None:
    """Ein Werk (geprueft: UUID) in einem eigenen psql-Aufruf. -> Antwort der Funktion oder None (Werk unbekannt).
    json.JSONDecodeError: die Funktion lief schon (festgeschrieben), nur ihre Antwort ist unlesbar."""
    sql = f"SET lock_timeout = '5s';\nSELECT marketing.video_hf_abschalten('{gueltig}'::uuid);\n"
    zeilen = [z.strip() for z in _db._run_psql(sql, None, streng=True).splitlines()]
    antwort = next((z for z in zeilen if z.startswith("{")), None)
    return json.loads(antwort) if antwort else None


def _psql_fehler(e: Exception) -> str:
    """Nur die ERROR-Zeile von psql (ab "ERROR:"), nie CONTEXT/LINE/DETAIL; volle ids gekuerzt.
    Ohne ERROR-Zeile ein fester Satz."""
    zeile = next((z for z in str(e).splitlines() if "ERROR:" in z), None)
    if zeile is None:
        return SATZ_PSQL_FEHLER
    return _UUID.sub(lambda m: m.group(0)[:8], zeile[zeile.index("ERROR:"):])[:200]


def _ausfuehren(werke: list[dict]) -> int:
    print("Ausfuehren: je Werk video_hf_abschalten (eigene Transaktion)")
    fehler = 0
    for w in werke:
        kurz = _kurz(w.get("id"))
        try:
            gueltig = str(uuid.UUID(str(w.get("id"))))
        except ValueError:
            print(f"  {kurz}  FEHLER: keine gueltige id")
            fehler += 1
            continue
        try:
            antwort = _abschalten(gueltig)
        except json.JSONDecodeError:
            print(f"  {kurz}  geaendert, Antwort unlesbar")
            fehler += 1
            continue
        except RuntimeError as e:
            print(f"  {kurz}  FEHLER: {_psql_fehler(e)}")
            fehler += 1
            continue
        if antwort is None:
            print(f"  {kurz}  nicht gefunden")
            continue
        print(f"  {kurz}  szenen {antwort.get('szenen')}  clips {antwort.get('clips')}  "
              f"bestellt {antwort.get('bestellt')}")
    print(f"Fertig: {len(werke) - fehler} von {len(werke)} Werken ohne Fehler.")
    return 1 if fehler else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="werkbank_hf_abschalten",
        description="Higgsfield-Uebergaenge laufender Werke (in_arbeit/werkbank) werden Blenden. "
                    "Ohne --ausfuehren nur lesen.")
    parser.add_argument("--ausfuehren", action="store_true",
                        help="je Werk marketing.video_hf_abschalten rufen (eigene Transaktion je Werk)")
    args = parser.parse_args(argv)
    daten = _liste()
    _zeigen(daten)
    if not args.ausfuehren:
        print("Nur gelesen, nichts geaendert. Mit --ausfuehren werden die Uebergaenge je Werk umgestellt.")
        return 0
    return _ausfuehren(daten.get("werke") or [])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
