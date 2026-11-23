"""Ein Beispiellauf durch den echten Stufenlauf, ohne Datenbank und ohne Modell.

Die Stufen-Ergebnisse unten hat die Software-Design-Sitzung am 23.11.2026 von Hand
so erarbeitet, wie der Agent `brain-design` sie abgeben soll. Sie laufen durch
dieselben Prüfungen wie im Betrieb (`mcp_server.py`); nur die Tabellen sind eine
Attrappe im Speicher. Ergebnis ist `entwuerfe/beispiel-lauf.js` für die
HTML-Entwürfe: ein fertiger Lauf und derselbe Lauf mitten in Stufe 4.

Aufruf (aus spaces/shuttles):  python analyse/beispiel_lauf.py
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SHUTTLES = HERE.parent
sys.path.insert(0, str(SHUTTLES / "tests"))
from test_ansicht_server import ListingFake, load_view  # noqa: E402

ANFORDERUNG = (
    "Für unser Festival im Sommer brauchen wir eine Schichtplanung für die Helfer: "
    "Helfer tragen sich selbst in freie Schichten ein, die Orga sieht, wo noch Leute fehlen, "
    "und am Festivaltag sieht jeder auf dem Handy seine nächste Schicht."
)

KLAERUNG = {
    "zusammenfassung": (
        "Eine Web-Anwendung, in der Helferinnen und Helfer eines Festivals sich selbst in Schichten eintragen. "
        "Die Orga legt Bereiche und Schichten an und sieht Lücken. Am Festivaltag zeigt das Handy jedem die "
        "eigene nächste Schicht mit Ort und Ansprechperson."
    ),
    "zielnutzer": ["Helferin oder Helfer", "Bereichsleitung (z. B. Bar, Einlass, Aufbau)", "Gesamt-Orga"],
    "annahmen": [
        "Etwa 150 Helfer, 12 Bereiche, 3 Festivaltage plus Auf- und Abbau.",
        "Helfer haben ein Handy mit Browser; eine App aus dem Store ist nicht nötig.",
        "Anmeldung über einen Link per E-Mail reicht, Passwörter sind nicht gewünscht.",
    ],
    "nicht_ziele": [
        "Keine Bezahlung oder Abrechnung von Helferstunden.",
        "Kein Ticketverkauf und keine Gästeliste.",
    ],
    "offene_fragen": [
        "Sollen Helfer eine Schicht selbst wieder absagen dürfen, und bis wann?",
        "Braucht es eine Erinnerung vor der Schicht (E-Mail oder Push)?",
    ],
}

REQUIREMENTS = {
    "anforderungen": [
        {
            "art": "funktional",
            "titel": "Schichten anlegen",
            "beschreibung": "Die Bereichsleitung legt für ihren Bereich Schichten an: Tag, Beginn, Ende, Zahl der benötigten Helfer.",
            "prioritaet": "muss",
            "annahmekriterien": [
                "Eine angelegte Schicht erscheint sofort in der Liste ihres Bereichs.",
                "Eine Schicht mit Ende vor Beginn wird abgelehnt.",
            ],
        },
        {
            "art": "funktional",
            "titel": "Selbst eintragen",
            "beschreibung": "Ein Helfer sieht freie Schichten und trägt sich mit einem Klick ein.",
            "prioritaet": "muss",
            "annahmekriterien": [
                "Nach dem Eintragen zählt die Schicht einen Helfer mehr.",
                "Eine volle Schicht lässt sich nicht mehr wählen.",
                "Zwei Schichten, die sich zeitlich überschneiden, kann derselbe Helfer nicht beide nehmen.",
            ],
        },
        {
            "art": "funktional",
            "titel": "Lücken sehen",
            "beschreibung": "Die Orga sieht je Bereich und Tag, wie viele Helfer noch fehlen.",
            "prioritaet": "muss",
            "annahmekriterien": ["Die Übersicht zeigt je Bereich die Summe der fehlenden Plätze über alle Schichten."],
        },
        {
            "art": "funktional",
            "titel": "Meine nächste Schicht",
            "beschreibung": "Am Festivaltag zeigt die Startseite auf dem Handy die eigene nächste Schicht mit Ort und Ansprechperson.",
            "prioritaet": "muss",
            "annahmekriterien": ["Ein angemeldeter Helfer sieht ohne weiteren Klick Beginn, Bereich, Treffpunkt und Ansprechperson."],
        },
        {
            "art": "funktional",
            "titel": "Anmeldung per Link",
            "beschreibung": "Helfer melden sich mit ihrer E-Mail-Adresse an und bekommen einen Anmeldelink.",
            "prioritaet": "soll",
            "annahmekriterien": ["Ein Link gilt 30 Minuten und nur einmal."],
        },
        {
            "art": "nicht_funktional",
            "titel": "Handy zuerst",
            "beschreibung": "Alle Helfer-Ansichten sind für schmale Bildschirme gebaut und laden auch bei schwachem Netz auf dem Gelände.",
            "prioritaet": "soll",
            "annahmekriterien": ["Die Seite 'Meine nächste Schicht' ist bei gedrosseltem 3G-Netz nach 3 s lesbar."],
        },
        {
            "art": "funktional",
            "titel": "Liste ausdrucken",
            "beschreibung": "Die Bereichsleitung druckt die Helferliste eines Tages für den Aushang.",
            "prioritaet": "kann",
            "annahmekriterien": ["Der Ausdruck passt je Bereich und Tag auf eine A4-Seite."],
        },
    ]
}

ARCHITEKTUR = {
    "tech_stack": [
        {"bereich": "Oberfläche", "wahl": "Next.js mit React", "grund": "Server-Seiten laden schnell auf dem Handy; im Team bekannt."},
        {"bereich": "Daten", "wahl": "PostgreSQL (Supabase)", "grund": "Zählung freier Plätze und Überschneidungen sauber in SQL prüfbar; Anmeldung per Link ist eingebaut."},
        {"bereich": "Betrieb", "wahl": "ein Container auf dem vorhandenen Server", "grund": "Nur wenige hundert Nutzer an drei Tagen."},
    ],
    "bausteine": [
        {"name": "Schichtverwaltung", "aufgabe": "Bereiche und Schichten anlegen, ändern, löschen; nur für Bereichsleitung und Orga."},
        {"name": "Eintragung", "aufgabe": "Freie Schichten zeigen, eintragen, Überschneidung und volle Schicht verhindern."},
        {"name": "Lageübersicht", "aufgabe": "Fehlende Plätze je Bereich und Tag zählen und anzeigen."},
        {"name": "Helfer-Startseite", "aufgabe": "Nächste Schicht des angemeldeten Helfers mit Ort und Ansprechperson."},
        {"name": "Anmeldung", "aufgabe": "Anmeldelink per E-Mail, Sitzung, Rollen (Helfer, Bereichsleitung, Orga)."},
    ],
    "datenmodell": [
        {"name": "bereich", "felder": [{"name": "name", "typ": "text"}, {"name": "treffpunkt", "typ": "text"}, {"name": "leitung_id", "typ": "uuid"}]},
        {"name": "schicht", "felder": [
            {"name": "bereich_id", "typ": "uuid"}, {"name": "beginn", "typ": "timestamptz"},
            {"name": "ende", "typ": "timestamptz"}, {"name": "plaetze", "typ": "integer"},
        ]},
        {"name": "eintrag", "felder": [{"name": "schicht_id", "typ": "uuid"}, {"name": "helfer_id", "typ": "uuid"}]},
        {"name": "helfer", "felder": [{"name": "name", "typ": "text"}, {"name": "email", "typ": "text"}, {"name": "rolle", "typ": "text"}]},
    ],
    "schnittstellen": [
        {"name": "GET /schichten?frei=1", "art": "HTTP", "beschreibung": "Freie Schichten für den angemeldeten Helfer."},
        {"name": "POST /eintraege", "art": "HTTP", "beschreibung": "Helfer trägt sich ein; prüft volle Schicht und Überschneidung."},
        {"name": "GET /lage", "art": "HTTP", "beschreibung": "Fehlende Plätze je Bereich und Tag."},
    ],
}

ARBEITSPAKETE = {
    "arbeitspakete": [
        {
            "titel": "Datenmodell und Anmeldung",
            "beschreibung": "Tabellen bereich, schicht, eintrag, helfer mit Regeln; Anmeldung per Link und drei Rollen.",
            "anforderungen": ["REQ-005"],
            "bausteine": ["BST-05"],
            "annahmekriterien": ["Ein neuer Helfer kann sich per Link anmelden und hat die Rolle Helfer.", "Ein Link ist nur einmal gültig."],
        },
        {
            "titel": "Schichten anlegen",
            "beschreibung": "Seiten und Schnittstelle für Bereichsleitung: Schichten im eigenen Bereich anlegen und ändern.",
            "anforderungen": ["REQ-001"],
            "bausteine": ["BST-01"],
            "haengt_ab_von": ["AP-01"],
            "annahmekriterien": ["Eine Bereichsleitung legt eine Schicht an; sie erscheint in der Liste.", "Ende vor Beginn wird abgelehnt."],
        },
        {
            "titel": "Selbst eintragen",
            "beschreibung": "Liste freier Schichten und Eintragen mit Prüfung auf volle Schicht und Überschneidung.",
            "anforderungen": ["REQ-002", "REQ-006"],
            "bausteine": ["BST-02"],
            "haengt_ab_von": ["AP-02"],
            "annahmekriterien": [
                "Eintragen erhöht die Zahl der Helfer der Schicht um eins.",
                "Eine volle oder überschneidende Schicht wird abgelehnt und sagt warum.",
            ],
        },
        {
            "titel": "Lageübersicht für die Orga",
            "beschreibung": "Übersicht fehlender Plätze je Bereich und Tag.",
            "anforderungen": ["REQ-003"],
            "bausteine": ["BST-03"],
            "haengt_ab_von": ["AP-03"],
            "annahmekriterien": ["Die Summe fehlender Plätze stimmt mit den Schichten des Bereichs überein."],
        },
        {
            "titel": "Meine nächste Schicht",
            "beschreibung": "Startseite für Helfer auf dem Handy mit der nächsten Schicht.",
            "anforderungen": ["REQ-004", "REQ-006"],
            "bausteine": ["BST-04"],
            "haengt_ab_von": ["AP-03"],
            "annahmekriterien": ["Ein eingetragener Helfer sieht Beginn, Bereich, Treffpunkt und Ansprechperson ohne Klick."],
        },
    ]
}

STUFEN = (("klaerung", KLAERUNG), ("requirements", REQUIREMENTS), ("architektur", ARCHITEKTUR), ("arbeitspakete", ARBEITSPAKETE))


def lauf(bis: str | None) -> dict:
    """Run the real stage machine up to and including stage ``bis`` (None = all)."""
    view = load_view()
    db = ListingFake()
    with mock.patch.object(view.core, "_request", db):
        run_id = view.core.call_tool("design_start", {"anforderung": ANFORDERUNG, "titel": "Helferschichten Sommerfestival"})["run_id"]
        for name, ergebnis in STUFEN:
            view.core.call_tool("design_stufe_abgeben", {"run_id": run_id, "stufe": name, "ergebnis": copy.deepcopy(ergebnis)})
            if name == bis:
                break
            if name == "klaerung":
                # Offene Fragen: der Mensch gibt frei, hier ohne Antworten.
                view.core.call_tool("design_stufe_freigeben", {"run_id": run_id, "stufe": "klaerung"})
        _, _, body = view.respond(f"/api/lauf?run_id={run_id}")
    return json.loads(body)


def main() -> int:
    fertig = lauf(None)
    laufend = lauf("requirements")
    ziel = HERE / "entwuerfe" / "beispiel-lauf.js"
    ziel.parent.mkdir(exist_ok=True)
    daten = json.dumps({"fertig": fertig, "laufend": laufend}, ensure_ascii=False, indent=1)
    ziel.write_text(
        "// Erzeugt von analyse/beispiel_lauf.py: ein Lauf durch die echten Prüfungen von mcp_server.py.\n"
        "// Antwortform wie GET /api/lauf des Lesedienstes. Nicht von Hand ändern.\n"
        f"window.BEISPIEL = {daten};\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"{ziel.relative_to(SHUTTLES)}: {len(fertig['entwurf']['anforderungen'])} Anforderungen, "
          f"{len(fertig['entwurf']['arbeitspakete'])} Pakete, Prüfung {fertig['entwurf']['pruefung']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
