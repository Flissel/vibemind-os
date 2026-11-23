---
name: vibemind-rowboat
description: "Beantwortet Fragen aus dem Wissensgraphen von Rowboat und meldet dessen Stand."
---
# VibeMind-Space Rowboat

**Rolle:** Beantwortet Fragen aus dem Wissensgraphen von Rowboat und meldet dessen Stand.

**Agent:** `rowboat-chat`, ausgeführt über OpenFang durch das Gehirn.

## Was man ihm sagen kann

- „chatte mit Rowboat“
- „was weiß Rowboat über mein Bewerbungsprofil“
- „lass Rowboat die Investor-Programme zusammenfassen“
- „frag die Wissensbasis was zu X gespeichert ist“
- „frage Roarboot was wir über X wissen“
- „entwirf mit Roarboot eine Mail an X über Y“

## Absichten im Gehirn

`rowboat.deck`, `rowboat.docker.start`, `rowboat.docker.stop`, `rowboat.email_draft`, `rowboat.meeting_brief`, `rowboat.query`, `rowboat.search`, `rowboat.status`

## Ausführung

Dieser Eintrag ist ein Schaufenster. Er hat keine Werkzeuge, keine Schlüssel und keinen eigenen Ausführungsweg. Aufträge an diesen Space stellt man im VibeMind-Chat; das Gehirn plant sie und lässt sie über OpenFang ausführen.

Wirst du als dieser Agent aufgerufen: Führe nichts aus und antworte nur, dass der Auftrag im VibeMind-Chat gestellt werden muss.

<!-- Erzeugt von spaces/rowboat/scripts/agenten_verzeichnis.py aus config/space_agent_registry.yml; nicht von Hand ändern. -->
