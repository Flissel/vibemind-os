# Entwurf: Format `vibemind.entwurf/1`

Stand 23.11.2026. Von Coding angenommen. Änderungen nur noch mit neuer Versionsnummer.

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
- Höchstens 8 Arbeitspakete.
- `datenmodell` und `schnittstellen` dürfen leer sein. `tech_stack` und `bausteine` nicht.

## Was der Dienst nicht zusichert

- Ob der Inhalt fachlich stimmt. Geprüft wird die Form und die Rückverfolgbarkeit, nicht die Güte.
- Ob offene Fragen beantwortet sind. Coding sollte `pruefung.offene_fragen` ansehen.
- Dateipfade, Repository oder Zielordner. Wohin gebaut wird, entscheidet Coding.

## Mit Coding abgestimmt (23.11.2026)

Coding nimmt `vibemind.entwurf/1` an. Vereinbart ist:

1. **Ein Arbeitspaket ist ein Coding-Auftrag.** Coding arbeitet die Pakete in der Reihenfolge der Liste
   ab und zerlegt selbst weiter. Pakete werden grob geschnitten (ein Baustein oder eine Funktion mit
   Test). Der Dienst lehnt mehr als 8 Pakete ab, weil mehr nicht in das Tagesbudget von Coding passt.
2. **Kein Feld für das Ziel in Version 1.** Coding leitet den Projektordner aus der `run_id` ab. Im
   Entwurf steht nie ein Pfad. Bauen in ein bestehendes Repository wäre Version 2 mit einem Feld `ziel`
   (`art`: `neu` oder `bestehend`, dazu ein Name).
3. **Übergabe als Kopie, einmal.** `design_uebergeben {run_id}` (auf der Seite: „An den Project Space
   geben") schickt den Entwurf unverändert an den Coding-Dienst (`POST /api/auftrag`, Feld `entwurf`,
   Kopfzeile `X-Coding-Schluessel`, nur an `127.0.0.1`) und vermerkt dessen Auftrag unter
   `manifest.uebergabe` im Lauf. Ein zweites Übergeben lehnt der Dienst ab (`schon_uebergeben`). Coding
   braucht keinen Zugang zu den Tabellen dieses Space.

Coding liest: `format`, `run_id`, `titel`, `kontext.zusammenfassung`, `architektur.tech_stack`, je Paket
`titel`, `beschreibung`, `annahmekriterien`, und die Anforderungen, auf die das Paket zeigt. Die
`annahmekriterien` des Pakets sind das, woran die Stufe `pruefung` von Coding misst.
`pruefung.offene_fragen` größer als 0 zeigt Coding als Hinweis und lehnt deshalb nicht ab.

Der Dienst prüft Freitext nicht auf Pfade. Dass kein Pfad im Entwurf steht, ist eine Vorgabe an den
Agenten, keine Zusicherung des Dienstes; Coding lehnt Pfade aus der Eingabe selbst ab.

## Feld für Feld (Abgleich 23.11.2026, gelesen in den Quellen von Coding)

Coding nimmt einen v1-Entwurf über den Engine-Weg an (`pipeline.auftrag_starten(entwurf=…)`, dann
`engine_aufgaben.aufgabendateien`). Dort liest es:

| Stelle | Felder | Form |
|---|---|---|
| Entwurf | `format`, `run_id`, `titel`, `aufgabe`, `erstellt_am`, `kontext`, `anforderungen`, `annahmekriterien`, `architektur`, `arbeitspakete`, `pruefung` | wie oben |
| `kontext` | `annahmen` | Liste von Texten (auch die „Geklärt: Frage – Antwort") |
| je Anforderung | `id`, `titel`, `beschreibung` | Texte |
| `architektur` | `tech_stack` (`bereich`, `wahl`), `bausteine` (`id`, `name`, `aufgabe`) | Listen von Objekten |
| je Paket | `id`, `titel`, `beschreibung`, `anforderungen`, `bausteine`, `annahmekriterien` | Kennungen müssen auflösbar sein, Kriterien sind Texte |
| `pruefung` | `offene_fragen` | Zahl |

Ergebnis: je Paket ein Epic, in der Reihenfolge der Liste, benannt „AP-xx Titel". Coding darf eigene
Epics anhängen (zurzeit „APP Start und Laufpruefung"); sie beginnen nicht mit „AP-".
`auftrag_starten` legt den Auftrag als `wartet` an und startet nichts.

Zwei Befunde ohne Folge für v1:

- Der alte Weg ohne Engine (`_eingabe`) macht aus `anforderungen` und `annahmekriterien` mit `str()`
  Text. Dort stünden Python-Objekte im Klartext. Ein v1-Entwurf nimmt diesen Weg nicht.
- Coding prüft Kennungen nicht gegen die Listen; eine unbekannte Kennung fiele still heraus. Der
  Dienst hier lehnt solche Pakete schon bei der Abgabe ab.

`tests/test_coding_annahme.py` hält beides fest: die Felder oben für zwei Entwürfe, und einen Lauf
beider Entwürfe durch den echten Prüfer von Coding (ohne Engine, ohne Netz).
