"""Agenten-Verzeichnis fuer Rowboat: je aktivem Space mit Agent ein Schaufenster-Eintrag.

Quelle ist das Verzeichnis des Gehirns (`config/space_agent_registry.yml`): Space, Agent, Absichten
(Ereignisse). Die Beispielsaetze kommen aus `brain/the_brain/data/capabilities.yaml` (`anchor_phrases`),
zugeordnet ueber `core.step_space.space_for_step` wie im Plan des Gehirns.

Ausgabe: `spaces/rowboat/agenten-verzeichnis/vibemind-<space>.md` im Format von Rowboat
(`WorkDir/agents/*.md`: YAML-Kopf mit `name` und `description`, der Text wird zu `instructions`;
Schema `apps/x/packages/shared/src/agent.ts`). Bewusst OHNE `tools`, `provider`, `model` und ohne
Schluessel: Der Eintrag zeigt nur, was der Space kann. Ausgefuehrt wird ueber OpenFang durch das Gehirn.

    python spaces/rowboat/scripts/agenten_verzeichnis.py            # schreibt den Ordner neu
    python spaces/rowboat/scripts/agenten_verzeichnis.py --pruefen  # Exit 1, wenn der Ordner veraltet ist

Schreibt nur in den Ausgabeordner im Arbeitsbaum, nie nach ~/.rowboat (Weg dorthin: README im Ordner).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

import yaml

WURZEL = Path(__file__).resolve().parents[3]
REGISTRY = WURZEL / "config" / "space_agent_registry.yml"
FAEHIGKEITEN = WURZEL / "brain" / "the_brain" / "data" / "capabilities.yaml"
AUSGABE = WURZEL / "spaces" / "rowboat" / "agenten-verzeichnis"
VORSILBE = "vibemind-"
MAX_SAETZE = 6
MAX_ABSICHTEN = 12

# Rolle in einem deutschen Satz. Die Beschreibungen im Verzeichnis sind englisch und fuer Menschen zu knapp;
# fehlt hier ein aktiver Space mit Agent, bricht der Erzeuger ab (kein stiller Platzhalter).
ROLLEN: dict[str, tuple[str, str]] = {
    "bubbles": ("Bubbles", "Legt Bubbles (Ideen-Sammlungen) auf der VibeMind-Leinwand an, bewertet sie, "
                           "befördert ganze Bubbles zu Projekten und wechselt zwischen ihnen."),
    "ideas": ("Ideen", "Pflegt die Ideen in einer Bubble: anlegen, ändern, verknüpfen, formatieren, bewerten "
                       "und zu Zusammenfassung oder White Paper ausbauen."),
    "coding": ("Coding", "Erzeugt, ändert, testet und prüft Code über die Coding-Engine."),
    "desktop": ("Desktop", "Liest den Bildschirm und führt Desktop-Aufgaben Schritt für Schritt über die "
                           "Schleife des Gehirns aus, ohne ausdrücklichen Schalter nur als Trockenlauf."),
    "research": ("Recherche", "Recherchiert im Netz, fasst Quellen zusammen und legt das Ergebnis als Idee ab."),
    "rowboat": ("Rowboat", "Beantwortet Fragen aus dem Wissensgraphen von Rowboat und meldet dessen Stand."),
    "minibook": ("Minibook", "Meldet den Stand des Minibook-Bereichs für gemeinsame Projekte."),
    "schedule": ("Termine", "Legt geplante Aufgaben und Erinnerungen an und ändert, verschiebt oder löscht sie."),
    "n8n": ("n8n", "Legt n8n-Abläufe an, listet, startet, schaltet und beschreibt sie."),
    "sales": ("Sales", "Nimmt im Auftragsbuch Aufträge einer festen Art entgegen, die das Gehirn dort ablegt; "
                       "Sätze aus dem Chat werden in Stufe 1 nicht hierher geleitet."),
    "learning": ("Lernen", "Erstellt Kurse aus Quellen und begleitet das Üben mit Aufgaben, Hinweisen und "
                           "Fortschritt."),
    "video": ("Video", "Erzeugt Videos, wertet Bilder und Videos aus und übernimmt Lippensynchronisierung "
                       "und Stimme."),
    "flowzen": ("Flowzen", "Begleitet das Wohlbefinden mit Check-ins, Tagebuch und Tagesablauf."),
    "mirofish": ("MiroFish", "Rechnet Prognosen und Simulationen und durchsucht die Graphen dazu."),
}

_DEUTSCH = frozenset(
    "der die das den dem des ein eine einen einem ich mir mich mein meine du dein ist sind und oder nicht "
    "zeig zeige mach mache bitte neue neuen neues alle was wie wo für fuer mit von auf aus zu zum zur "
    "erstelle öffne oeffne lösche loesche starte erinner erinnere".split()
)
_WORT = re.compile(r"[a-zäöüß]+")
# Kein Satz fuer Menschen: Adresse oder Ereignis-Kennung vorneweg ("research.web latest ...").
_TECHNISCH = re.compile(r"https?://|^\s*[a-z_]+\.[a-z_.]+\b", re.I)


def deutsch(satz: str) -> bool:
    return bool(set(_WORT.findall(satz.lower())) & _DEUTSCH)


def aktive_spaces(registry: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    """Spaces, die einen Eintrag bekommen: eingeschaltet und mit Agent."""
    return {
        sid: spec for sid, spec in (registry.get("spaces") or {}).items()
        if isinstance(spec, Mapping) and spec.get("enabled") is True and isinstance(spec.get("agent"), str)
        and spec["agent"].strip()
    }


def saetze_je_space(faehigkeiten: Iterable[Mapping[str, Any]],
                    space_von: Callable[[str, str], Optional[str]]) -> dict[str, list[str]]:
    """Beispielsaetze eingeschalteter Faehigkeiten je Space, deutsche zuerst, ohne Doppelte."""
    roh: dict[str, list[str]] = {}
    for f in faehigkeiten:
        if not isinstance(f, Mapping) or f.get("enabled") is False:
            continue
        space = space_von(str(f.get("capability") or ""), str(f.get("execution_target") or ""))
        if not space:
            continue
        for satz in f.get("anchor_phrases") or ():
            if isinstance(satz, str) and satz.strip() and not _TECHNISCH.search(satz):
                liste = roh.setdefault(space, [])
                if satz.strip() not in liste:
                    liste.append(satz.strip())
    return {s: sorted(l, key=lambda x: not deutsch(x))[:MAX_SAETZE] for s, l in roh.items()}


def _yaml_text(wert: str) -> str:
    return '"' + wert.replace("\\", "\\\\").replace('"', '\\"') + '"'


def eintrag(sid: str, spec: Mapping[str, Any], saetze: list[str]) -> str:
    if sid not in ROLLEN:
        raise KeyError(f"keine deutsche Rolle fuer den Space {sid!r} in ROLLEN")
    titel, rolle = ROLLEN[sid]
    agent = spec["agent"]
    absichten = sorted((spec.get("events") or {}).keys())
    zeilen = [
        "---",
        f"name: {VORSILBE}{sid}",
        f"description: {_yaml_text(rolle)}",
        "---",
        f"# VibeMind-Space {titel}",
        "",
        f"**Rolle:** {rolle}",
        "",
        f"**Agent:** `{agent}`, ausgeführt über OpenFang durch das Gehirn.",
        "",
        "## Was man ihm sagen kann",
        "",
    ]
    if saetze:
        zeilen += [f"- „{s}“" for s in saetze]
    else:
        zeilen.append("Noch keine Beispielsätze: Keine eingeschaltete Fähigkeit des Gehirns führt zu diesem Space.")
    zeilen += ["", "## Absichten im Gehirn", ""]
    if absichten:
        gezeigt = ", ".join(f"`{a}`" for a in absichten[:MAX_ABSICHTEN])
        rest = len(absichten) - MAX_ABSICHTEN
        zeilen.append(gezeigt + (f" und {rest} weitere" if rest > 0 else ""))
    else:
        zeilen.append("Keine.")
    zeilen += [
        "",
        "## Ausführung",
        "",
        "Dieser Eintrag ist ein Schaufenster. Er hat keine Werkzeuge, keine Schlüssel und keinen eigenen "
        "Ausführungsweg. Aufträge an diesen Space stellt man im VibeMind-Chat; das Gehirn plant sie und lässt "
        "sie über OpenFang ausführen.",
        "",
        "Wirst du als dieser Agent aufgerufen: Führe nichts aus und antworte nur, dass der Auftrag im "
        "VibeMind-Chat gestellt werden muss.",
        "",
        f"<!-- Erzeugt von spaces/rowboat/scripts/agenten_verzeichnis.py aus config/space_agent_registry.yml; "
        f"nicht von Hand ändern. -->",
        "",
    ]
    return "\n".join(zeilen)


def eintraege(registry: Mapping[str, Any], saetze: Mapping[str, list[str]]) -> dict[str, str]:
    """Dateiname -> Inhalt, je aktivem Space mit Agent genau einer."""
    return {f"{VORSILBE}{sid}.md": eintrag(sid, spec, list(saetze.get(sid, [])))
            for sid, spec in sorted(aktive_spaces(registry).items())}


def _space_von() -> Callable[[str, str], Optional[str]]:
    sys.path.insert(0, str(WURZEL / "brain" / "the_brain"))
    from core.step_space import space_for_step  # noqa: E402

    return lambda name, ziel: space_for_step(name, ziel)


def erzeugen() -> dict[str, str]:
    registry = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))
    faehigkeiten = yaml.safe_load(FAEHIGKEITEN.read_text(encoding="utf-8")) or []
    return eintraege(registry, saetze_je_space(faehigkeiten, _space_von()))


def main(argv: Optional[list[str]] = None) -> int:
    teil = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    teil.add_argument("--pruefen", action="store_true", help="nichts schreiben; Exit 1, wenn veraltet")
    args = teil.parse_args(argv)
    soll = erzeugen()
    ist = {p.name: p.read_text(encoding="utf-8") for p in AUSGABE.glob(f"{VORSILBE}*.md")} if AUSGABE.exists() else {}
    if args.pruefen:
        veraltet = sorted(set(soll) ^ set(ist) | {n for n in soll if ist.get(n) != soll[n]})
        for name in veraltet:
            print(f"veraltet: {name}")
        return 1 if veraltet else 0
    AUSGABE.mkdir(parents=True, exist_ok=True)
    for name in set(ist) - set(soll):
        (AUSGABE / name).unlink()  # nur eigene Dateien (Vorsilbe), deren Space nicht mehr aktiv ist
    for name, text in soll.items():
        (AUSGABE / name).write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(soll)} Eintraege in {AUSGABE.relative_to(WURZEL)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
