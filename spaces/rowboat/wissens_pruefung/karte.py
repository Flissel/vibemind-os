"""Ordnungs-Karte fuer Rowboats Wissens-Graph erneuern (Timer `rowboat-vault-map`, alle 10 Minuten).

Im Fern-Modus liest Rowboat `config/vault-map.json` aus dem Datenordner auf der VM (`~/rowboat-data`).
Notizen ohne `parent:` im Kopf bekommen dort ihren Platz in der Hierarchie und damit eine Linie im Graph.
Am PC erneuert `start_desktop.py` die Karte nur ausserhalb des Fern-Modus; ohne diesen Lauf veraltet sie.

Gerechnet wird mit `ehl_schema` (Sync-Kopie unter `spaces/rowboat/schema`, nie von Hand aendern) wie bei
`python -m ehl_schema.cli map`: Karte schreiben (nur bei inhaltlicher Aenderung) und fehlende Strukturnotizen
anlegen, bestehende Notizen nie aendern. Dazu kommen die Zusatzregeln aus `einordnung.yaml` (Doku, Firmen,
Mitschriften) und die Ebenen aus `einordnung.py`. Fehlt die Datei oder ist sie unbrauchbar, gelten nur die Regeln
des Profils. Ins Journal geht EINE Zeile je Lauf statt einer je Notiz ohne Ordnerregel.

Lauf: `python3 karte.py [--workdir DIR] [--profil NAME]`. Exit 0 ok (auch: Datei waehrend des Lesens ersetzt,
der naechste Lauf holt es nach), 2 kein Wissensordner oder Profil/Schema unbrauchbar.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

SCHEMA_ORDNER = Path(__file__).resolve().parents[1] / "schema"
ZUSATZ = Path(__file__).resolve().with_name("einordnung.yaml")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ordnungs-Karte (config/vault-map.json) fuer Rowboat erneuern")
    parser.add_argument("--workdir", type=Path, default=Path.home() / "rowboat-data", help="Rowboat-Datenordner")
    parser.add_argument("--profil", default="vibemind", help="Profil unter spaces/rowboat/schema/profiles")
    args = parser.parse_args(argv)

    if str(SCHEMA_ORDNER) not in sys.path:
        sys.path.insert(0, str(SCHEMA_ORDNER))
    from ehl_schema.build import write_structure
    from ehl_schema.model import DEFAULT_SCHEMA, SchemaError, load_schema
    from ehl_schema.notes import read_vault
    from ehl_schema.placement import resolve
    from ehl_schema.profile import load_profile
    from ehl_schema.vaultmap import map_document, write_map

    from einordnung import ebenen_rechnen, profil_mit_zusatz

    if not (args.workdir / "knowledge").is_dir():
        print(f"Karte: kein Wissensordner unter {args.workdir}", file=sys.stderr)
        return 2
    try:
        schema = load_schema(DEFAULT_SCHEMA)
        profil = load_profile(args.profil, schema)
    except SchemaError as fehler:
        print(f"Karte: {fehler}", file=sys.stderr)
        return 2
    try:
        regeln = profil_mit_zusatz(profil, ZUSATZ, schema)
    except SchemaError as fehler:
        print(f"Karte: Zusatzregeln unbrauchbar, nur das Profil gilt: {fehler}", file=sys.stderr)
        regeln = profil
    wissen = args.workdir / "knowledge"
    try:
        # Die Regelnotiz fuer Rowboats Agenten nennt nur das Profil: Doku/ und companys/ fuellen eigene Laeufe.
        struktur = write_structure(schema, wissen, profil.company, profil)
        notizen, _ = read_vault(wissen)
        plaetze = ebenen_rechnen(resolve(schema, regeln, notizen), notizen)
        geschrieben = write_map(args.workdir, map_document(profil.company, plaetze))
    except OSError as fehler:  # ein Schreiber hat eine Datei waehrend des Lesens ersetzt
        print(f"Karte: {fehler} - der naechste Lauf holt es nach")
        return 0
    hinweise = Counter(hinweis.code for hinweis in plaetze.issues)
    print(f"Karte: {len(plaetze.placements)} Notizen platziert, {len(plaetze.excluded)} ausgeschlossen, "
          f"{struktur} Strukturnotizen geschrieben, vault-map.json "
          f"{'erneuert' if geschrieben else 'unveraendert'}; "
          f"Hinweise: {', '.join(f'{c} {n}' for c, n in sorted(hinweise.items())) or 'keine'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
