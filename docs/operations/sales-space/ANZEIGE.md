# Sales-Space: Was die App zeigen soll

- **Stand:** 23.11.2026, Sitzung „Sales". Alles hier ist **[Wahl]**, soweit nicht anders markiert.
- **Warum die Datei hier liegt:** `spaces/sales/` ist in vibemind-os ein Submodul-Verweis auf ein anderes
  Repo und nicht geladen. Eine Datei dort lässt sich im äußeren Repo nicht einchecken.
- **Bindend:** `docs/superpowers/specs/2026-11-22-auftragsvertrag-gehirn-spaces-design.md` (äußeres Repo).
  Das Gehirn gibt Aufträge fester Art ins Auftragsbuch, der Sales-Agent in sales-claw arbeitet sie ab.
  `brain-sales` ist nur Rechteträger und bekommt nie selbst einen Satz.
- **Nicht hier:** Seiten und innere Einzelheiten der Sales-Oberfläche. Sie stehen außerhalb dieses Repos.

## 1. Grundsatz

Die Oberfläche von Sales ist die vorhandene Sales-Oberfläche. Sie wird eingebettet, nicht nachgebaut. Die
App legt nur eine schmale **Auftragskarte** darüber. Freigeben, Ablehnen und Bearbeiten gibt es
ausschließlich in der Sales-Oberfläche, mit einem Klick des Betreibers. Die Karte der App hat dafür keinen
Knopf.

## 2. Zustände

| Zustand | Was die App zeigt | Quelle |
|---|---|---|
| Ruhe | die Sales-Oberfläche mit ihrer Startseite | Sales-Oberfläche |
| Nicht angemeldet | die Anmeldeseite der Sales-Oberfläche, darüber ein Hinweis „Bitte anmelden" | Sales-Oberfläche |
| Sales-Oberfläche nicht erreichbar | Statuskarte der Hülle mit dem Grund | Hülle (gibt es schon) |
| Auftrag angenommen | Auftragskarte: Art, Auftragsnummer (gekürzt), „angenommen", Uhrzeit | Antwort des Werkzeugs beim Anlegen |
| Auftrag läuft | dieselbe Karte: „in Arbeit seit …" | `auftrag_lesen`, Feld `stand` |
| Auftrag fertig | Karte mit Ergebnis (Abschnitt 3); die Sales-Oberfläche springt auf die passende Seite | `auftrag_lesen`, Feld `ergebnis` |
| Fehler oder abgelaufen | Karte rot: „Fehler" oder „abgelaufen nach … Minuten", ohne Rohtext | `auftrag_lesen`, Felder `stand`, `fehler` |
| Ergebnis ungeprüft | Karte mit dem Zusatz „laut Sales, nicht nachgeprüft" | Nachprüfung des Gehirns (Entwurf 8.6) |

Die erste sichtbare Reaktion ist die Karte „Auftrag angenommen". Sie hängt nur am Anlegen des Auftrags
(Probe gemessen am 22.11.: 0,9 s), nicht an der Arbeit des Agenten. Die Arbeit selbst dauert länger und
läuft im Hintergrund.

## 3. Ergebnis je Auftragsart

| Auftragsart | Karte zeigt | Sprung in der Sales-Oberfläche |
|---|---|---|
| `post_pruefen` | „N Punkte fällig, M Entwürfe warten" oder „In der Geschäftspost ist nichts fällig"; darunter je Punkt Titel und Frist | zu den wartenden Entwürfen, sonst zum Posteingang |
| `kontakt_finden` | Anzahl der Treffer; je Treffer der Titel | zum Kontakt bei genau einem Treffer, sonst zur Kontaktliste |
| `mail_entwerfen` | „Entwurf wartet auf Freigabe" | zum wartenden Entwurf |
| `termin_vorschlagen` | „Einladung wartet auf Freigabe", Datum und Uhrzeit | zur wartenden Einladung |
| `post_aufraeumen` | „N Vorschläge zum Aufräumen" | zu den Vorschlägen |

Heute im Vertrag steht nur `post_pruefen`. Die anderen vier sind die Wunschliste aus Anhang A des Entwurfs.

## 4. Was nie in der Karte steht

- Kein Mail-Text, keine Adresse, keine Nummer. Titel dürfen Name und Betreff nennen (Entwurf 8.1).
- Kein Knopf, der freigibt oder versendet.
- Kein „erledigt", solange nur der Agent es behauptet.

## 5. Anmeldung

Der Betreiber meldet sich im Fenster der App selbst an. Keine Sitzung und kein Agent gibt ein Passwort ein
**[Felix, 23.11.]**.

- Die Anmeldung bleibt über einen Neustart der App erhalten.
- Sie läuft nach einer festen Zeit ab. Die App zeigt dann den Hinweis „Bitte anmelden" und wiederholt
  einen ausstehenden Sprung nach der Anmeldung.
- Eine Aktion nach Ablauf wird abgelehnt, und nichts geschieht.
- Aufträge des Gehirns hängen nicht an dieser Anmeldung. Sie laufen über das Auftragsbuch. Die Anmeldung
  braucht nur, wer das Ergebnis ansehen oder freigeben will.

## 6. Was die Hülle dafür braucht

1. Space-Kennung `sales` als Ziel der Navigation (die App kennt sie schon).
2. Je Schritt: Space, Auftragsnummer, Art, Stand, und als Ergebnis-Verweis das Sprungziel in der
   Sales-Oberfläche. Das sind die Felder des Ereigniswegs, den die Koordination aufschreibt; kein eigener
   Weg.
3. Die eingebettete Sales-Oberfläche auf ein Sprungziel schicken können. Die Basisadresse bleibt in der
   Startumgebung der App.

## 7. Offen

- Ob die Karte über oder neben der Sales-Oberfläche liegt, entscheidet die Hülle.
- Die Karte kann nur zeigen, was im Ergebnis des Auftrags steht.
