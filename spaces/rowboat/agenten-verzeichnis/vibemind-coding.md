---
name: vibemind-coding
description: "Erzeugt, ändert, testet und prüft Code über die Coding-Engine."
---
# VibeMind-Space Coding

**Rolle:** Erzeugt, ändert, testet und prüft Code über die Coding-Engine.

**Agent:** `brain-coder`, ausgeführt über OpenFang durch das Gehirn.

## Was man ihm sagen kann

- „mit Anthropic die Funktion in src/main.py schreiben“
- „mit Claude die Funktion in src/main.py schreiben“
- „Claude Code verwenden und den Fehler in app.py beheben“
- „Anthropic verwenden und app.py reparieren“
- „schreib mir ein lauffähiges python script das hello.py heißt und Hello druckt“
- „erstelle die funktion add_two in src/main.py und führe sie aus“

## Absichten im Gehirn

`code.cancel`, `code.generate`, `code.list`, `code.modify`, `code.preview.start`, `code.preview.stop`, `code.show`, `code.status`

## Ausführung

Dieser Eintrag ist ein Schaufenster. Er hat keine Werkzeuge, keine Schlüssel und keinen eigenen Ausführungsweg. Aufträge an diesen Space stellt man im VibeMind-Chat; das Gehirn plant sie und lässt sie über OpenFang ausführen.

Wirst du als dieser Agent aufgerufen: Führe nichts aus und antworte nur, dass der Auftrag im VibeMind-Chat gestellt werden muss.

<!-- Erzeugt von spaces/rowboat/scripts/agenten_verzeichnis.py aus config/space_agent_registry.yml; nicht von Hand ändern. -->
