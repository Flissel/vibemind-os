# Sales-Space: Absichten für das Verzeichnis des Gehirns

- **Stand:** 23.11.2026, Sitzung „Sales". Lieferung an die Koordination. Eingetragen wird nichts von dieser
  Sitzung; `config/space_agent_registry.yml` gehört der Koordination.
- **Ablage:** hier und nicht unter `spaces/sales/`, weil `spaces/sales` ein Submodul eines anderen Repos ist.
- **Muster:** `spaces/desktop/ABSICHTEN.md`, `spaces/ideas/ABSICHTEN.md`.
- **Grundsatz (Weg 3):** Das Gehirn legt nur Aufträge fester Art ins Auftragsbuch, im Namen des Rechteträgers
  `brain-sales`. Ausgeführt wird in sales-claw. Das Gehirn ruft keinen Werkzeug-Server von sales-claw direkt
  auf, auch nicht lesend: Die lesenden Werkzeuge dort geben Namen, Adressen und Texte aus, und ein Teil von
  ihnen schreibt nebenbei.
- **Versand:** sales-claw bleibt der einzige Versandweg. Freigegeben wird nur in der Sales-Oberfläche, nie
  über das Gehirn und nie über das Auftragsbuch.

## Vorschlag für den Block `sales`

Ersetzt den heutigen Block. `rights_carrier: true` bleibt (Lieferung Block 1, Regel 5). Neu sind die
Werkzeuge der Auftragsarten und je Ereignis `required_origin: betreiber` (Lieferung Block 2).

```yaml
sales:
  agent: brain-sales
  # Rechtetraeger: nur Ausweis und Rechte, kein Agent, der Nachrichten bearbeitet (Spec 8.3).
  rights_carrier: true
  prefixes: [sales.]
  keywords: ["termin|freigabe|entwurf|posteingang|postfach|kontakt|geschaeftspost|sales"]
  enabled: true
  description: "Sales (sales-claw): the Brain places orders of a fixed kind in the order book; the Sales agent takes them."
  mcp_servers: [auftragsbuch]
  mcp_tools:
    auftragsbuch:
      - auftrag_probe
      - auftrag_lesen
      - sales_kontakt_finden
      - sales_termine_heute      # Vorschlag, Art noch nicht im Vertrag
      - sales_freigaben_zaehlen  # Vorschlag, Art noch nicht im Vertrag
      - sales_post_offen         # Vorschlag, Art noch nicht im Vertrag
  default_context: [current_space]
  events:
    sales.auftrag_probe:      { tool: auftrag_probe,          required_params: [],     required_provenance: [approval_ref, cost_ref], execution: { kind: mcp, server: auftragsbuch } }
    sales.auftrag_lesen:      { tool: auftrag_lesen,          required_params: [id],   required_provenance: [approval_ref, cost_ref], execution: { kind: mcp, server: auftragsbuch } }
    sales.kontakt_finden:     { tool: sales_kontakt_finden,   required_params: [suche], required_origin: betreiber, required_provenance: [approval_ref, cost_ref], execution: { kind: mcp, server: auftragsbuch } }
    sales.termine_heute:      { tool: sales_termine_heute,    required_params: [],     required_origin: betreiber, required_provenance: [approval_ref, cost_ref], execution: { kind: mcp, server: auftragsbuch } }
    sales.freigaben_zaehlen:  { tool: sales_freigaben_zaehlen, required_params: [],    required_origin: betreiber, required_provenance: [approval_ref, cost_ref], execution: { kind: mcp, server: auftragsbuch } }
    sales.post_offen:         { tool: sales_post_offen,       required_params: [],     required_origin: betreiber, required_provenance: [approval_ref, cost_ref], execution: { kind: mcp, server: auftragsbuch } }
```

Die schreibenden Absichten (unten) kommen erst in den Block, wenn ihre Art im Vertrag steht und
freigeschaltet ist. `sales.post_pruefen` steht im Vertrag (Version 2), bleibt aber gesperrt, bis sein Ausführer
gebaut ist.

## Lesende Absichten: feste Aufrufe ohne Modell

Ablauf für alle: Das Gehirn erkennt die Absicht nur aus getippter Eingabe. Es legt den Auftrag mit einem festen
Aufruf an (Ziel `mcp:brain-sales:auftragsbuch:sales_<art>`). Der Abholer in sales-claw zählt mit einer festen
Abfrage ohne Sprachmodell und schreibt nur Zahlen zurück. Das Gehirn liest den Auftrag nach
(`auftrag_lesen`) und baut den Antwortsatz aus diesen Zahlen.

| Absicht | Beispielsätze | Art, Eingabe | Ergebnis (Vorschlag) | Modell |
|---|---|---|---|---|
| `sales.termine_heute` | „Welche Termine habe ich heute?" / „Was steht heute im Kalender?" / „Wie voll ist mein Tag?" | `termine_heute` v1, `{}` | `anzahl` (alle Kalenderquellen), `anzahl_kunden` (Termine mit Kontakten) | nein |
| `sales.freigaben_zaehlen` | „Was liegt in den Freigaben?" / „Muss ich was freigeben?" / „Wie viele Entwürfe warten?" | `freigaben_zaehlen` v1, `{}` | `wartend` (nur Stand `pending`), `fehlgeschlagen` | nein |
| `sales.post_offen` | „Wie viele ungelesene Nachrichten?" / „Hat mir jemand geschrieben?" / „Ist Post offen?" | `post_offen` v1, `{}` | `chats_unbeantwortet`, `mails_offen` | nein |
| `sales.kontakt_finden` | „Zeig den Kontakt Müller." / „Wen haben wir bei der Bäckerei?" | `kontakt_finden` v1 (im Vertrag), `{suche}` | `treffer` (Kennung, Titel, Link), `anzahl` | nur, um den Suchbegriff aus dem Satz zu ziehen |

Zur Form: Alle drei neuen Arten haben `veraendert: false`, `nachpruefung: form`, `frist_min: 5`, eine leere,
geschlossene Eingabe und als Ergebnis nur ganze Zahlen ab 0 in einem geschlossenen Objekt. Der Wortlaut für den
Vertrag kommt, sobald die Koordination die Arten annimmt.

Zu „ungelesen": sales-claw kennt keinen Stand „gelesen". Gezählt werden unbeantwortete Kundennachrichten in den
Chat-Kanälen und Mails, die noch nicht erledigt sind. Der Antwortsatz sagt deshalb „offen", nicht „ungelesen".

Zu „Zeig den Kontakt": Der Satz nennt nur die Zahl der Treffer. Den Kontakt sieht Felix in der Sales-Oberfläche,
in die die App springt.

## Antwortsätze

Regel: Ein Antwortsatz nennt nur die gekürzte Auftragsnummer (8 Zeichen), die Art, den Stand und Zahlen. Er
nennt nie Namen, Firmen, Adressen, Nummern, Betreffs oder Inhalte, auch nicht aus `titel` eines Treffers.

| Art | fertig | fehler | läuft |
|---|---|---|---|
| `termine_heute` | „Heute stehen 3 Termine an, 2 davon mit Kunden." / „Heute stehen keine Termine an." | „Die Termine konnte ich nicht lesen (Auftrag 4aef2c02)." | „Ich schaue in den Kalender (Auftrag 4aef2c02)." |
| `freigaben_zaehlen` | „In den Freigaben warten 4 Entwürfe, 1 ist fehlgeschlagen." / „In den Freigaben wartet nichts." | „Die Freigaben konnte ich nicht lesen (Auftrag 4aef2c02)." | „Ich schaue in die Freigaben (Auftrag 4aef2c02)." |
| `post_offen` | „5 Chats sind unbeantwortet, 2 Mails sind offen." | „Die Post konnte ich nicht lesen (Auftrag 4aef2c02)." | „Ich schaue in die Post (Auftrag 4aef2c02)." |
| `kontakt_finden` | „1 Kontakt gefunden." / „3 Kontakte gefunden." / „Kein Kontakt gefunden." | „Die Suche ist fehlgeschlagen (Auftrag 4aef2c02)." | „Ich suche (Auftrag 4aef2c02)." |

„Frist abgelaufen" gilt als `fehler`. Der Grund aus dem Auftrag kommt nicht in den Satz.

Die Vorschau aus Lieferung Block 5 zählt nur Listen. Für Arten, deren Ergebnis aus Zahlenfeldern besteht,
braucht das Gehirn diese Sätze je Art, gebaut nur aus Feldern, die laut Vertrag ganze Zahlen sind.

## Was die App danach zeigt

Je Absicht springt die App in die passende Seite der Sales-Oberfläche: Kalender (Tagesansicht), Freigaben,
Posteingang, Kontakt (bei genau einem Treffer dessen Seite, sonst die Kontaktliste). Die Pfade selbst stehen
nicht in diesem Repo. Sie gehören in `SALES_UI_PATHS` der Startumgebung; die Liste hat die Koordination.

Bei genau einem Treffer von `kontakt_finden` kommt der Pfad aus `link` im Ergebnis. Bei den Zählarten ist das
Sprungziel je Art fest und steht im Gehirn, nicht im Ergebnis.

## Schreibende Absichten: nur als Vorschlag über das Auftragsbuch

Keine davon ist im Vertrag. Jede legt in sales-claw höchstens einen wartenden Entwurf oder Vorschlag an. Nichts
wird versendet, nichts wird freigegeben. Für jede gilt `required_origin: betreiber` und die Bedingung „genau ein
Empfänger" (unten).

| Absicht | Beispielsätze | Eingabe (Vorschlag) | Ergebnis | Modell |
|---|---|---|---|---|
| `sales.post_pruefen` (Vertrag v2, gesperrt) | „Check mal meine Mails, muss ich heute was machen?" / „Geh meine Post durch und leg Antworten zur Freigabe bereit." | `zeitraum: heute`, `entwuerfe_anlegen` | `faellig` (Liste), `anzahl_gelesen`, `kontakte_neu` | `entwuerfe_anlegen` fest nein, außer der Satz nennt Antworten oder Entwürfe |
| `sales.mail_entwerfen` | „Antworte auf die Mail von eben, Termin passt." | `punkt_id`, `hinweis` | `entwurf_id`, `link` | ja |
| `sales.termin_vorschlagen` | „Schlag dem Kontakt von eben Donnerstag 14 Uhr vor." | `kontakt_id`, `beginn`, `dauer_min` | `entwurf_id`, `link` | ja |
| `sales.post_aufraeumen` | „Räum meinen Posteingang auf." | `zeitraum: heute` | `vorschlaege` (Anzahl) | nein |

Bedingungen an den Ausführer in sales-claw, bevor eine dieser Arten freigeschaltet wird:

- Er nutzt nur Wege, die einen Entwurf im Stand `pending` anlegen.
- Er nutzt nie einen Weg, der eine Freigabe-Stufe des Kontakts auswertet oder einen Entwurf selbst auf
  `approved` setzt.
- Beim Aufräumen legt er nur Vorschläge an. Ein Weg, der eine Mail sofort verschiebt, ist ausgeschlossen.
- Er prüft vor jedem Entwurf den Empfänger gegen die Erlaubt-Liste.

## Feste Bedingung für die Testzeit: genau ein Empfänger

**[Felix, 23.11.]** Testkontakt ist der Betreiber selbst, mit einem von ihm benannten Kontakt.

- Solange getestet wird, darf eine verändernde Auftragsart nur diesen einen Kontakt als Empfänger haben.
- Das wird technisch erzwungen: Der Empfänger in sales-claw führt eine Erlaubt-Liste mit genau einer
  Kontakt-Kennung. Ein Auftrag, dessen Entwurf an einen anderen Kontakt ginge, endet mit `fehler`, und es
  entsteht kein Entwurf. Fehlt die Kennung, wird jede verändernde Art abgelehnt.
- Der Kontakt wird über seine Kennung bestimmt, nie über den Namen.
- Kennung, Name, Adresse und Nummer stehen nicht in diesem Repo, sondern in der Betriebsumgebung von sales-claw.
- Lesende Arten sind davon nicht berührt.
- Die Bedingung endet nur mit einem ausdrücklichen Ja des Betreibers.
- Auch für den Testkontakt entsteht nur ein wartender Entwurf. Freigegeben wird in der Sales-Oberfläche.

## Offen für die Koordination

1. Die drei neuen Zählarten in den Vertrag aufnehmen oder ablehnen.
2. Wenn angenommen, baut diese Sitzung ihre Ausführer im Abholer von sales-claw (nur lokal, mit Tests).
3. Antwortsätze je Art im Gehirn (Ergänzung zu Block 5).
4. `SALES_UI_PATHS` um die Seiten für Kalender, Posteingang und Kontakte ergänzen.
