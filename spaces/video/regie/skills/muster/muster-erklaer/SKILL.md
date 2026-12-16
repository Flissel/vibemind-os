---
name: muster-erklaer
description: Muster-Skill für ein ruhiges Erklärvideo, das ein Produkt Schritt für Schritt zeigt. Selbst gemacht und neutral, ohne Vorbild; zeigt die Form eines Video-Skills.
---

# Muster: Produkt Schritt für Schritt erklären

Dieser Skill legt Form und Aussehen eines Erklärvideos fest. Die verbindliche Form steht im `bauplan` in `stil.json`:
Reihenfolge der Szenen, Rolle, Bildart, Folien, Dauer, Wortspanne, Übergang und Bewegtbild-Stellen. Diese Anleitung
schreibt den Bauplan nicht ab, sondern sagt, wie die Texte in seine Plätze passen. Du schreibst nur Text in diese
Form; Programme prüfen jede Szene gegen ihren Platz.

## Wann nutzen

- Ein Produkt oder Ablauf der Musterfirma soll in wenigen Minuten verständlich werden.
- Die Zuschauer kennen das Problem, aber noch nicht die Lösung.
- Nicht für Werbung mit schnellem Schnitt und nicht für ein Gespräch mit mehreren Stimmen.

## Aufbau

Die Rollen folgen `aufbau.abschnitte` und dem `bauplan`:

1. `einstieg`: eine Zahl oder ein Satz aus dem Alltag der Zuschauer, dann die Frage, die das Video beantwortet.
2. `einwand`: der naheliegende Zweifel, ruhig ausgesprochen.
3. `agenda`: die Schritte, die gleich kommen, in einer Folie.
4. `stufe`: je Szene ein Schritt. Diese Rolle ist `wiederholbar`; ein längeres Video bekommt mehr Stufen, ein
   kürzeres weniger.
5. `grenzen`: was das Produkt nicht kann, ehrlich und kurz.
6. `schluss`: ein Satz, der den Kern wiederholt, und ein ruhiger Hinweis, wie es weitergeht.

Jede Szene steht für sich: Sie nennt ihren Gedanken, ohne auf die vorige Szene zu zeigen.

## Tempo

- Die Wortspanne jedes Platzes gilt genau; die Werte in `tempo` (Wörter je Minute, Szenendauer) erklären, woher sie
  kommen.
- Kurze Sätze, höchstens ein Nebensatz. Eine Pause zwischen zwei Gedanken ist besser als ein Füllwort.
- Zahlen ausschreiben, wie sie gesprochen werden.

## Bildfolge

- Die Folien jeder Szene stehen im Bauplan; nimm sie in dieser Reihenfolge und erfinde keine andere Folienart.
- Wenig Text je Folie, viel freie Fläche: ein Titel, höchstens drei Stichpunkte, eine Zahl mit Einheit.
- Der Akzent markiert nur die wichtigste Zahl oder das Schlüsselwort einer Folie.
- Bei `avatar_gross` trägt die Stimme die Szene, die Folie stützt nur.

## Bewegtbild

- Bewegtbild nur an den Plätzen, an denen der Bauplan es vorsieht; Motiv, Kamerafahrt und Stimmung stehen in
  `bewegtbild.stellen`.
- Kein Bewegtbild mit Text, Logo oder erkennbaren Personen.

## Fallen

- Text, der zu lang für die Wortspanne ist, wird abgelehnt, nicht gekürzt. Lieber einen Gedanken weglassen.
- Dieselbe Formulierung in zwei Stufen wirkt wie ein Fehler im Schnitt.
- Fachwörter ohne Erklärung verlieren die Zuschauer im Einstieg.
- Versprechen im Schluss, die die Szene `grenzen` gerade ausgeschlossen hat.

## Prüfpunkte

- Jede Szene hat die Rolle, die Bildart, die Folien und den Übergang ihres Platzes.
- Die Wortzahl jeder Szene liegt in der Spanne ihres Platzes.
- Der Einstieg stellt eine Frage, der Schluss beantwortet sie.
- Kein Name, keine Adresse, kein Kunde, der nicht im Auftrag steht.
