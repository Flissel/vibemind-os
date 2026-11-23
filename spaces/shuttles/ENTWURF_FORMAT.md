# Entwurf: Format `vibemind.entwurf/1`

Stand 23.11.2026. Vorschlag der Software-Design-Sitzung, mit Coding über die Koordination abzustimmen.
Bis zur Zusage kann sich das Format ändern; danach nur noch mit neuer Versionsnummer.

Der Entwurf ist das Ergebnis eines Laufs im SWE-Design-Space und die Eingabe für den Project Space.
Er ist ein JSON-Objekt. Der Dienst `spaces-swedesign` baut es ohne Modell aus den vier geprüften
Stufen-Ergebnissen zusammen.

## Wo er liegt

- Werkzeug: `design_entwurf_lesen {run_id}` am Dienst `spaces-swedesign`.
- Tabelle: `swe_design_artifacts`, `run_id = <Lauf>`, `rel_path = entwurf.json`, Inhalt in `content_json`.
- Ein Lauf hat genau dann einen Entwurf, wenn `swe_design_runs.status = completed` ist.

Die Übergabe an Coding braucht also nur die `run_id`.

## Aufbau

```json
{
  "format": "vibemind.entwurf/1",
  "run_id": "…",
  "titel": "Aufgabentafel",
  "aufgabe": "Der ursprüngliche Satz des Nutzers, unverändert.",
  "erstellt_am": "2026-11-23T10:00:00+00:00",
  "kontext": {
    "zusammenfassung": "…",
    "zielnutzer": ["…"],
    "annahmen": ["…"],
    "nicht_ziele": ["…"],
    "offene_fragen": ["…"]
  },
  "anforderungen": [
    {
      "id": "REQ-001",
      "art": "funktional",
      "titel": "…",
      "beschreibung": "…",
      "prioritaet": "muss",
      "annahmekriterien": ["Prüfbarer Satz"]
    }
  ],
  "annahmekriterien": [
    {"id": "AK-001", "anforderung": "REQ-001", "text": "Prüfbarer Satz"}
  ],
  "architektur": {
    "tech_stack": [{"bereich": "…", "wahl": "…", "grund": "…"}],
    "bausteine": [{"id": "BST-01", "name": "…", "aufgabe": "…"}],
    "datenmodell": [{"name": "…", "felder": [{"name": "…", "typ": "…"}]}],
    "schnittstellen": [{"name": "…", "art": "…", "beschreibung": "…"}]
  },
  "arbeitspakete": [
    {
      "id": "AP-01",
      "titel": "…",
      "beschreibung": "…",
      "anforderungen": ["REQ-001"],
      "bausteine": ["BST-01"],
      "haengt_ab_von": [],
      "annahmekriterien": ["Prüfbarer Satz"]
    }
  ],
  "pruefung": {
    "muss_gedeckt": true,
    "anforderungen_ohne_paket": ["REQ-002"],
    "bausteine_ohne_paket": [],
    "offene_fragen": 1
  }
}
```

## Die vier Felder, die Coding mindestens braucht

| Coding braucht | Feld im Entwurf | Inhalt |
|---|---|---|
| Titel | `titel` | Text, 1 bis 120 Zeichen |
| Aufgabe | `aufgabe` | der Satz des Nutzers, unverändert |
| Anforderungen als Liste | `anforderungen[]` | je Eintrag `id`, `art`, `titel`, `beschreibung`, `prioritaet`, `annahmekriterien[]` |
| Annahmekriterien | `annahmekriterien[]` | flache Liste über alle Anforderungen: `id` (`AK-001`), `anforderung` (`REQ-…`), `text` |

Alle vier stehen auf der obersten Ebene und sind in jedem fertigen Entwurf vorhanden und nicht leer.
Alles andere (`kontext`, `architektur`, `arbeitspakete`, `pruefung`) ist Zusatz; wer es nicht braucht,
kann es übergehen.

## Was der Dienst zusichert

- Kennungen vergibt der Dienst, nicht das Modell: `REQ-001`, `BST-01`, `AP-01`, jeweils in der
  Reihenfolge der Abgabe.
- `art` ist `funktional` oder `nicht_funktional`. `prioritaet` ist `muss`, `soll` oder `kann`.
- Jede Anforderung und jedes Arbeitspaket hat mindestens ein Annahmekriterium.
- Jedes Arbeitspaket nennt mindestens eine vorhandene Anforderung. Bezüge auf Bausteine und Pakete
  zeigen nur auf vorhandene Kennungen.
- `haengt_ab_von` zeigt nur auf frühere Pakete. Die Reihenfolge der Liste ist damit eine gültige
  Baureihenfolge, Kreise gibt es nicht.
- Jede Muss-Anforderung ist von mindestens einem Paket gedeckt (`muss_gedeckt` ist immer `true`;
  sonst wird die Stufe abgelehnt). Soll- und Kann-Anforderungen ohne Paket stehen in
  `anforderungen_ohne_paket`.
- `datenmodell` und `schnittstellen` dürfen leer sein. `tech_stack` und `bausteine` nicht.

## Was der Dienst nicht zusichert

- Ob der Inhalt fachlich stimmt. Geprüft wird die Form und die Rückverfolgbarkeit, nicht die Güte.
- Ob offene Fragen beantwortet sind. Coding sollte `pruefung.offene_fragen` ansehen.
- Dateipfade, Repository oder Zielordner. Wohin gebaut wird, entscheidet Coding.

## Fragen an Coding

1. Reicht ein Arbeitspaket als Einheit für einen Coding-Auftrag, oder braucht ihr kleinere Schritte?
2. Braucht ihr im Entwurf ein Feld für das Ziel (neues Projekt oder bestehendes Repository)?
3. Nehmt ihr den Entwurf über die `run_id` an, oder soll er als Ganzes im Auftrag stehen?
