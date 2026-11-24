"""Gate checks of the idea-to-project chain, without any model.

Every gate of the chain (bubble -> requirements -> design -> code) asks the same questions of the
stored results, never of an agent's own report:

- traceability up: which elements point to nothing that exists one level up ("nicht gewollt"),
- coverage down: which elements of the level above have no successor ("nicht abgedeckt"),
- duplicates: same or nearly the same title, nearly the same text,
- contradiction candidates: near-duplicate pairs that state different numbers.

Real contradictions need reading for meaning; that is a second agent's or a human's job. This module only
lists candidates and says so.

Gate 1 (the bubble before promotion) also measures the bubble against a fixed checklist of ten sections a
software project needs. The mapping of cards to sections is a keyword heuristic: it counts evidence, it
does not judge quality.

Read only.  ``lade_bubble`` uses GET requests against Supabase; the endpoint and the service credential come
from the process environment and are never printed.

Start:  python spaces/shuttles/tore.py <bubble_id> [--json]
"""

from __future__ import annotations

import difflib
import importlib.util
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence


def _lade_kartenregeln():
    pfad = Path(__file__).resolve().parents[1] / "_contract" / "kartenregeln.py"
    spec = importlib.util.spec_from_file_location("spaces_contract_kartenregeln", pfad)
    if spec is None or spec.loader is None:
        raise RuntimeError("spaces/_contract/kartenregeln.py fehlt")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


# Card rules and the promotion gate live once in spaces/_contract/kartenregeln.py (shared with the ideas space).
regeln = _lade_kartenregeln()
LEER_UNTER_WOERTERN = regeln.LEER_UNTER_WOERTERN
DUENN_UNTER_ZEICHEN = regeln.DUENN_UNTER_ZEICHEN
woerter = regeln.woerter
ist_dokument = regeln.ist_dokument
ist_white_paper = regeln.ist_white_paper
ist_gruppenkopf = regeln.ist_gruppenkopf
ist_notiz = regeln.ist_notiz
ist_leer = regeln.ist_leer
ist_duenn = regeln.ist_duenn
sinnpruefung = regeln.sinnpruefung

TITEL_AEHNLICH = 0.88
TEXT_AEHNLICH = 0.70
SCHINDEL = 3
DUENN_AB = 1
AUSREICHEND_AB = 3
MAX_KANDIDATEN = 40

# Ten sections a software project needs.  Keywords are lowercase stems, matched on word starts.
PRUEFLISTE: dict[str, tuple[str, ...]] = {
    "Ziel und Problem": ("ziel", "problem", "vision", "zweck", "mission", "nutzen", "mehrwert", "warum"),
    "Nutzer und Rollen": ("nutzer", "kunde", "kundin", "fahrgast", "fahrgäst", "rolle", "persona", "zielgruppe",
                          "user", "betreiber", "admin"),
    "Kernabläufe": ("ablauf", "abläuf", "prozess", "journey", "schritt", "kauf", "buchung", "check-in",
                    "kontrolle", "entwertung", "flow"),
    "Funktionen": ("funktion", "feature", "anforderung", "muss", "soll", "kann", "modul", "app", "ticket"),
    "Nicht-funktionale Anforderungen": ("performance", "leistung", "verfügbar", "skalier", "latenz", "barriere",
                                        "usability", "bedienbar", "offline", "zuverläss", "ausfall", "antwortzeit"),
    "Daten und Modelle": ("daten", "datenbank", "datenmodell", "schema", "speicher", "entität", "tabelle",
                          "attribut"),
    "Schnittstellen und Fremdsysteme": ("schnittstelle", "api", "integration", "anbindung", "zahlung",
                                        "payment", "partner", "vdv", "system", "import", "export"),
    "Recht und Sicherheit": ("dsgvo", "datenschutz", "recht", "gesetz", "sicherheit", "compliance", "haftung",
                             "agb", "verschlüssel", "authentif", "betrug"),
    "Betrieb und Kosten": ("betrieb", "hosting", "kosten", "preis", "wartung", "support", "deployment", "cloud",
                           "budget", "finanz", "umsatz", "geschäftsmodell"),
    "Abnahme und Messung": ("abnahme", "test", "kriterium", "kriterien", "kpi", "metrik", "erfolg", "messbar",
                            "messen", "pilot"),
}

_ZAHL = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|€|euro|eur|mio|millionen|tsd|monate?|jahre?|tage?|wochen?|min|sek)?",
                   re.IGNORECASE)
_WORT = re.compile(r"[a-zäöüß0-9]+", re.IGNORECASE)


# ----------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------

def norm(text: Any) -> str:
    """Lowercase, single spaces, no punctuation: the form two titles are compared in."""
    return " ".join(_WORT.findall(str(text or "").lower()))


def schindeln(text: Any, n: int = SCHINDEL) -> set[tuple[str, ...]]:
    w = woerter(text)
    return {tuple(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def zahlen(text: Any) -> set[str]:
    return {" ".join(z.lower().replace(",", ".").split()) for z in _ZAHL.findall(str(text or ""))}


def kurz(text: Any, laenge: int = 60) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= laenge else t[:laenge - 1] + "…"


# ----------------------------------------------------------------------
# Checks shared by all gates
# ----------------------------------------------------------------------

def rueckverfolgung(elemente: Sequence[Mapping[str, Any]], oben: Iterable[str],
                    *, feld: str = "quellen") -> dict[str, Any]:
    """Traceability between two levels.

    ``elemente`` carry their upward links in ``feld`` (a list of ids).  An element whose links all point to
    nothing that exists above is "nicht gewollt"; an id above that no element points to is "nicht abgedeckt".
    """
    oben_ids = [str(o) for o in oben]
    oben_set = set(oben_ids)
    nicht_gewollt, gueltig, verweise_ins_leere = [], 0, []
    benutzt: set[str] = set()
    for e in elemente:
        refs = [str(r) for r in (e.get(feld) or []) if r is not None]
        treffer = [r for r in refs if r in oben_set]
        verweise_ins_leere += [{"element": e.get("id"), "verweis": r} for r in refs if r not in oben_set]
        if treffer:
            gueltig += 1
            benutzt.update(treffer)
        else:
            nicht_gewollt.append(e.get("id"))
    nicht_abgedeckt = [o for o in oben_ids if o not in benutzt]
    n = len(elemente)
    return {
        "elemente": n,
        "rueckverfolgbar": gueltig,
        "anteil_rueckverfolgbar": round(gueltig / n, 3) if n else None,
        "nicht_gewollt": nicht_gewollt,
        "verweise_ins_leere": verweise_ins_leere,
        "oben": len(oben_ids),
        "abgedeckt": len(oben_set & benutzt),
        "anteil_abgedeckt": round(len(oben_set & benutzt) / len(oben_set), 3) if oben_set else None,
        "nicht_abgedeckt": nicht_abgedeckt,
    }


def dubletten(elemente: Sequence[Mapping[str, Any]], *, titel: str = "title",
              text: str = "content") -> list[dict[str, Any]]:
    """Pairs with the same or a nearly identical title, or nearly the same text."""
    paare = []
    vorbereitet = [(e, norm(e.get(titel)), schindeln(e.get(text))) for e in elemente]
    for i in range(len(vorbereitet)):
        a, ta, sa = vorbereitet[i]
        for j in range(i + 1, len(vorbereitet)):
            b, tb, sb = vorbereitet[j]
            grund = None
            if ta and ta == tb:
                grund, mass = "gleicher Titel", 1.0
            else:
                mass = difflib.SequenceMatcher(None, ta, tb).ratio() if ta and tb else 0.0
                if mass >= TITEL_AEHNLICH:
                    grund = "fast gleicher Titel"
                else:
                    mass = jaccard(sa, sb)
                    if mass >= TEXT_AEHNLICH:
                        grund = "fast gleicher Text"
            if grund:
                paare.append({"a": a.get("id"), "b": b.get("id"), "grund": grund, "mass": round(mass, 2),
                              "titel_a": kurz(a.get(titel)), "titel_b": kurz(b.get(titel))})
    return paare


def widerspruchs_kandidaten(elemente: Sequence[Mapping[str, Any]], paare: Sequence[Mapping[str, Any]],
                            *, text: str = "content") -> list[dict[str, Any]]:
    """Near-duplicate pairs that state different numbers: candidates, not verdicts."""
    nach_id = {e.get("id"): e for e in elemente}
    aus = []
    for p in paare:
        a, b = nach_id.get(p["a"]), nach_id.get(p["b"])
        if not a or not b:
            continue
        za, zb = zahlen(a.get(text)), zahlen(b.get(text))
        if za and zb and za != zb:
            aus.append({**p, "nur_in_a": sorted(za - zb)[:6], "nur_in_b": sorted(zb - za)[:6]})
    return aus[:MAX_KANDIDATEN]


# ----------------------------------------------------------------------
# Gate 1: the bubble before promotion
# ----------------------------------------------------------------------

def abschnitte_der_prueflist(karten: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Cards that speak about each checklist section (keyword heuristic on title and text)."""
    aus: dict[str, dict[str, Any]] = {}
    for abschnitt, staemme in PRUEFLISTE.items():
        belege = []
        for k in karten:
            w = woerter(f"{k.get('title') or ''} {k.get('content') or ''}")
            if any(x.startswith(s) for x in w for s in staemme):
                belege.append(k.get("id"))
        n = len(belege)
        stand = "fehlt" if n < DUENN_AB else ("dünn" if n < AUSREICHEND_AB else "ausreichend")
        aus[abschnitt] = {"karten": n, "stand": stand, "belege": belege}
    return aus


def tor1(karten: Sequence[Mapping[str, Any]], kanten: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Gate 1 for one bubble: everything countable before it is promoted."""
    dokumente = [k for k in karten if ist_dokument(k)]
    white_papers = [k for k in dokumente if ist_white_paper(k)]
    notizen = [k for k in karten if ist_notiz(k)]
    notiz_ids = [k.get("id") for k in notizen]
    unverbunden = regeln.lose_karten(karten, kanten)
    leer = [k.get("id") for k in notizen if ist_leer(k)]
    duenn = [k.get("id") for k in notizen if ist_duenn(k) and k.get("id") not in leer]

    wp = None
    if white_papers:
        neuestes = max(white_papers, key=lambda k: str(k.get("updated_at") or ""))
        meta = neuestes.get("metadata") if isinstance(neuestes.get("metadata"), dict) else {}
        element = {"id": neuestes.get("id"), "quellen": list(meta.get("quellen") or [])}
        spur = rueckverfolgung([element], notiz_ids)
        ueberschriften = [z for z in str(neuestes.get("content") or "").splitlines() if z.startswith("#")]
        wp = {
            "id": neuestes.get("id"),
            "zeichen": len(str(neuestes.get("content") or "")),
            "abschnitte": len(ueberschriften),
            "quellen": len(element["quellen"]),
            "quellen_ins_leere": len(spur["verweise_ins_leere"]),
            "karten_nicht_im_white_paper": spur["nicht_abgedeckt"],
            "anteil_karten_im_white_paper": spur["anteil_abgedeckt"],
        }

    paare = dubletten(notizen)
    return {
        "karten": len(karten),
        "notizen": len(notizen),
        "dokumente": len(dokumente),
        "white_papers": len(white_papers),
        "kanten": len(kanten),
        "unverbunden": unverbunden,
        "leer": leer,
        "duenn": duenn,
        "white_paper": wp,
        "prueflist": abschnitte_der_prueflist(notizen),
        "dubletten": paare[:MAX_KANDIDATEN],
        "dubletten_gesamt": len(paare),
        "widerspruchs_kandidaten": widerspruchs_kandidaten(notizen, paare),
    }


# ----------------------------------------------------------------------
# Reading (GET only)
# ----------------------------------------------------------------------

def _get(tabelle: str, params: Mapping[str, str]) -> list:
    url = (os.environ.get("SUPABASE_URL") or "").rstrip("/")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or ""
    if not url or not key:
        raise SystemExit("kein_zugang: SUPABASE_URL und SUPABASE_SERVICE_ROLE_KEY fehlen in der Umgebung")
    anfrage = urllib.request.Request(f"{url}/rest/v1/{tabelle}?{urllib.parse.urlencode(params)}",
                                     headers={"apikey": key, "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(anfrage, timeout=20) as antwort:
        daten = json.loads(antwort.read() or b"[]")
    return daten if isinstance(daten, list) else []


def lade_bubble(bubble_id: str, get: Callable[[str, Mapping[str, str]], list] | None = None
                ) -> tuple[dict, list, list]:
    """Bubble row, its cards and every edge touching them (GET only).

    ``get(tabelle, params)`` defaults to the env-credential reader; the stage view passes its own.
    """
    _get = get or globals()["_get"]
    bubble = _get("ideas", {"select": "id,title,status,promoted_to_project_id,score,metadata",
                            "id": f"eq.{bubble_id}", "limit": "1"})
    if not bubble:
        raise LookupError("bubble_unbekannt")
    karten = _get("canvas_nodes", {"select": "id,node_type,title,content,metadata,updated_at",
                                   "linked_idea_id": f"eq.{bubble_id}", "limit": "2000"})
    ids = [k["id"] for k in karten if isinstance(k, dict) and k.get("id")]
    kanten, gesehen = [], set()
    for start in range(0, len(ids), 80):
        teil = ",".join(ids[start:start + 80])
        for richtung in ("from_node_id", "to_node_id"):
            for e in _get("canvas_edges", {"select": "id,from_node_id,to_node_id,edge_type",
                                           richtung: f"in.({teil})", "limit": "5000"}):
                if e.get("id") not in gesehen:
                    gesehen.add(e.get("id"))
                    kanten.append(e)
    return bubble[0], karten, kanten


def main(argv: Sequence[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    try:
        bubble, karten, kanten = lade_bubble(argv[0])
    except LookupError as exc:
        print(exc, file=sys.stderr)
        return 1
    ergebnis = {"bubble": {k: bubble.get(k) for k in ("id", "status")}, "tor1": tor1(karten, kanten)}
    print(json.dumps(ergebnis, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
