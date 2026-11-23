"""Space-Anker messen (core/space_anker.py): reiner Embedding-Lauf, kein Planer, kein Agent.

Varianten: "V" (nur Verzeichnis-Anker) und "V+E" (dazu die Vorschläge aus
scripts/space_anker_saetze.ERGAENZUNG), je ohne und mit Instruktions-Präfix für die Anfrage.
Messsätze: 16 Rundgang-Sätze, je Space 30 Prüfsätze, 20 Unsinn-Sätze.

Aufruf (im Brain-Ordner; die Dienst-Adresse wird nie ausgegeben):

    python scripts/space_anker_messen.py                 # Embedding-Dienst aus EMBEDDING_SERVICE_URL
    python scripts/space_anker_messen.py --texte         # nur die einzubettenden Texte als JSON
    python scripts/space_anker_messen.py --vektoren f.json
"""
from __future__ import annotations

import logging
import os
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
logging.disable(logging.WARNING)

from core.space_anker import PRAEFIX, SpaceAnker, anker_aus_verzeichnis, zusammenlegen  # noqa: E402
from space_anker_saetze import ERGAENZUNG, PRUEFSAETZE, RUNDGANG  # noqa: E402
from verstehen_schwelle_messen import UNSINN, _Datei  # noqa: E402


def varianten(verzeichnis: Mapping[str, Sequence[str]]) -> Dict[str, Dict[str, List[str]]]:
    return {"V": zusammenlegen(verzeichnis), "V+E": zusammenlegen(verzeichnis, ERGAENZUNG)}


def anfragen() -> List[Tuple[str, str, str]]:
    """(art, satz, erwarteter Space) — art: rundgang | pruef | unsinn."""
    aus = [("rundgang", s, sp) for s, sp in RUNDGANG]
    aus += [("pruef", s, sp) for sp, saetze in PRUEFSAETZE.items() for s in saetze]
    aus += [("unsinn", s, "") for s in UNSINN]
    return aus


def alle_texte(verzeichnis: Mapping[str, Sequence[str]]) -> List[str]:
    texte = [t for v in varianten(verzeichnis).values() for saetze in v.values() for t in saetze]
    for _, satz, _ in anfragen():
        texte += [satz, PRAEFIX + satz]
    return list(dict.fromkeys(texte))


class _Pruefender:
    """Hält jede Vektorlänge fest; eine fremde Länge bricht die Messung ab."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.laengen: Counter = Counter()

    def encode_batch(self, texte):
        texte = list(texte)
        vektoren = []
        for i in range(0, len(texte), 32):  # kleine Pakete schonen den Dienst
            vektoren += list(self.inner.encode_batch(texte[i:i + 32]))
        if len(vektoren) != len(texte):
            raise RuntimeError(f"{len(texte)} Texte, aber {len(vektoren)} Vektoren")
        for v in vektoren:
            if not v or not any(v):
                raise RuntimeError("leerer Vektor")
            self.laengen[len(v)] += 1
        return vektoren


def _q(werte: Sequence[float]) -> str:
    if not werte:
        return "-"
    w = sorted(werte)
    return f"{w[0]:.3f} / {statistics.median(w):.3f} / {w[-1]:.3f}"


def messen(embedder: Any, verzeichnis: Mapping[str, Sequence[str]]) -> Dict[str, Any]:
    ergebnisse: Dict[str, Any] = {}
    saetze = anfragen()
    for name, anker in varianten(verzeichnis).items():
        ankersaetze = {t for v in anker.values() for t in v}
        ueberschneidung = sorted({s for _, s, _ in saetze if s in ankersaetze})
        for praefix_name, praefix in (("ohne", ""), ("mit", PRAEFIX)):
            k = SpaceAnker(embedder, anker, praefix=praefix)
            treffer = k.einordnen([s for _, s, _ in saetze])
            zeilen = [{"art": a, "satz": s, "soll": soll, **t} for (a, s, soll), t in zip(saetze, treffer)]
            ergebnisse[f"{name} {praefix_name} Präfix"] = {
                "zeilen": zeilen, "spaces": k.spaces, "ueberschneidung": ueberschneidung,
                "anker_je_space": {s: len(v) for s, v in anker.items()}}
    return ergebnisse


def bericht(ergebnisse: Mapping[str, Any]) -> str:
    out: List[str] = []
    spaces = list(PRUEFSAETZE)
    namen = list(ergebnisse)
    out.append("## Übersicht\n")
    out.append("| Variante | Rundgang | Prüfsätze | cos Sinn min/med/max | cos Unsinn min/med/max "
               "| Abstand Sinn med | Abstand Unsinn med | Sinn über max Unsinn-cos |")
    out.append("|---|---|---|---|---|---|---|---|")
    for n in namen:
        z = ergebnisse[n]["zeilen"]
        rg = [r for r in z if r["art"] == "rundgang"]
        pr = [r for r in z if r["art"] == "pruef"]
        sinn = rg + pr
        un = [r for r in z if r["art"] == "unsinn"]
        max_un = max(r["cos"] for r in un)
        ueber = sum(1 for r in sinn if r["cos"] > max_un)
        out.append(
            f"| {n} | {sum(r['space'] == r['soll'] for r in rg)}/{len(rg)} "
            f"| {sum(r['space'] == r['soll'] for r in pr)}/{len(pr)} "
            f"| {_q([r['cos'] for r in sinn])} | {_q([r['cos'] for r in un])} "
            f"| {statistics.median(r['abstand'] for r in sinn):.3f} "
            f"| {statistics.median(r['abstand'] for r in un):.3f} | {ueber}/{len(sinn)} |")
    out.append("\n## Schwelle auf den Abstand (bester minus zweitbester Space)\n")
    out.append("Je Schwelle: Sinn-Sätze darüber (davon richtig) und Unsinn-Sätze darüber.\n")
    schwellen = (0.0, 0.02, 0.04, 0.06, 0.08, 0.10, 0.12, 0.15)
    out.append("| Variante | " + " | ".join(f"≥ {s:.2f}" for s in schwellen) + " |")
    out.append("|---|" + "---|" * len(schwellen))
    for n in namen:
        z = ergebnisse[n]["zeilen"]
        sinn = [r for r in z if r["art"] != "unsinn"]
        un = [r for r in z if r["art"] == "unsinn"]
        zellen = []
        for s in schwellen:
            drueber = [r for r in sinn if r["abstand"] >= s]
            zellen.append(f"{len(drueber)} ({sum(r['space'] == r['soll'] for r in drueber)}) / "
                          f"{sum(r['abstand'] >= s for r in un)}")
        out.append(f"| {n} | " + " | ".join(zellen) + " |")
    out.append("\n## Trefferquote je Space (Prüfsätze, je 30)\n")
    out.append("| Space | Anker V | Anker V+E | " + " | ".join(namen) + " |")
    out.append("|---|---|---|" + "---|" * len(namen))
    erstes = ergebnisse[namen[0]]
    letztes = next((ergebnisse[n] for n in namen if n.startswith("V+E")), erstes)
    for sp in spaces:
        zellen = []
        for n in namen:
            pr = [r for r in ergebnisse[n]["zeilen"] if r["art"] == "pruef" and r["soll"] == sp]
            zellen.append(f"{sum(r['space'] == sp for r in pr)}")
        out.append(f"| {sp} | {erstes['anker_je_space'].get(sp, 0)} | {letztes['anker_je_space'].get(sp, 0)} | "
                   + " | ".join(zellen) + " |")
    for n in namen:
        z = ergebnisse[n]["zeilen"]
        out.append(f"\n## Fehlzuordnungen: {n}\n")
        fehl = Counter((r["soll"], r["space"]) for r in z if r["art"] != "unsinn" and r["space"] != r["soll"])
        out.append("Häufigste (soll → ist: Anzahl): " + ", ".join(
            f"{a} → {b}: {c}" for (a, b), c in fehl.most_common(12)) if fehl else "keine")
        rg = [r for r in z if r["art"] == "rundgang" and r["space"] != r["soll"]]
        for r in rg:
            out.append(f"- Rundgang „{r['satz']}“: soll {r['soll']}, ist {r['space']} "
                       f"(cos {r['cos']:.3f}, Abstand {r['abstand']:.3f})")
        un = sorted((r for r in z if r["art"] == "unsinn"), key=lambda r: -r["cos"])[:3]
        out.append("Höchste Unsinn-Sätze: " + "; ".join(
            f"„{r['satz']}“ → {r['space']} (cos {r['cos']:.3f}, Abstand {r['abstand']:.3f})" for r in un))
        if ergebnisse[n]["ueberschneidung"]:
            out.append(f"Achtung: {len(ergebnisse[n]['ueberschneidung'])} Messsätze stehen wörtlich in den Ankern: "
                       + "; ".join(f"„{s}“" for s in ergebnisse[n]["ueberschneidung"]))
    return "\n".join(out)


def main() -> int:
    verzeichnis = anker_aus_verzeichnis()
    if "--texte" in sys.argv:
        import json

        print(json.dumps(alle_texte(verzeichnis), ensure_ascii=False))
        return 0
    if "--vektoren" in sys.argv:
        inner: Any = _Datei(sys.argv[sys.argv.index("--vektoren") + 1])
    elif os.environ.get("EMBEDDING_SERVICE_URL"):
        from core.qdrant_kg import Embedder

        inner = Embedder.get()
    else:
        print("EMBEDDING_SERVICE_URL oder --vektoren fehlt; ohne Vektoren keine Messung.")
        return 2
    embedder = _Pruefender(inner)
    try:
        ergebnisse = messen(embedder, verzeichnis)
    except Exception as exc:  # Einbettung ausgefallen: keine Messung
        # Nur die Art des Fehlers: die Meldung kann die Dienst-Adresse enthalten.
        print(f"ABBRUCH: Einbettung fehlgeschlagen ({type(exc).__name__})")
        return 3
    soll = os.environ.get("BRAIN_KG_SEMANTIC_DIM")
    if len(embedder.laengen) != 1 or (soll and int(soll) not in embedder.laengen):
        print(f"ABBRUCH: Vektorlängen {dict(embedder.laengen)} passen nicht (erwartet {soll}).")
        return 3
    print(f"Vektorlänge {next(iter(embedder.laengen))}, {sum(embedder.laengen.values())} Vektoren\n")
    print(bericht(ergebnisse))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
