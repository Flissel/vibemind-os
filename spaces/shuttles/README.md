# SWE Design (Ordner `shuttles`)

Der Space macht aus einer Anforderung einen Entwurf: Requirements Engineering und Software-Design in
sechs Stufen. In der App heißt er „SWE Design" (Kennung `swedesign`). Der Ordner heißt aus der
Vorgeschichte `shuttles`.

Stand 23.11.2026.

## Was hier liegt

| Datei | Zweck | Stand |
|---|---|---|
| `mcp_server.py` | Werkzeug-Dienst `spaces-swedesign`: Stufenlauf, Prüfungen, Entwurf, Freigabe, Übergabe. Kein Modell. | getestet, noch nicht in OpenFang eingetragen |
| `rueckweg.py` | Rückweg der Modell-Stufen: Auftrag an `brain-design` vorbereiten, Ergebnis prüfen, über den Dienst abgeben | getestet, noch nicht im Gehirn angeschlossen |
| `ansicht_server.py` | Dienst der Stufenansicht: Seite, Lesen, zwei Handlungen (Freigeben, Übergeben), nur an `127.0.0.1` | getestet, noch nicht im Betrieb |
| `ansicht.html` | Die Seite im Reiter „SWE Design" (Entwurf A „Fließband", im Bauplan B „Lesen" und C „Übergabe prüfen") | mit Beispieldaten im Browser geprüft |
| `verzeichnis_swedesign.yml` | Vorschlag für den Eintrag `swedesign` in `config/space_agent_registry.yml` | wartet auf die Koordination |
| `openfang/brain-design.agent.toml` | Vorlage für den Agenten `brain-design` in OpenFang (Sonnet, ohne Werkzeuge) | wartet auf die Koordination |
| `tests/` | Tests ohne Netz (außer `127.0.0.1`) und ohne Datenbank | 46 grün |
| `ANZEIGE.md` | Was der Space in der App zeigt, und was die Hülle dafür ändern muss | Vorlage |
| `ENTWURF_FORMAT.md` | Format des fertigen Entwurfs für Coding, Feld für Feld abgeglichen | von Coding angenommen |
| `ANALYSE.md`, `analyse/` | Analyse vom 23.11. mit Bildern und den drei HTML-Entwürfen | Vorlage |
| `wizard_handler.py` | Schrittfolge des alten Shuttle-Wizards in der App | läuft nur im voice-Backend, siehe unten |
| `swe_desgine/` | Untermodul `vibemind-software-design-space` (RE-Dienst) | siehe unten |

## Der Stufenlauf

`anforderung` → `klaerung` → (Freigabe, wenn Fragen offen sind) → `requirements` → `architektur` →
`arbeitspakete` → `entwurf` → Übergabe an den Project Space

Ein Lauf beginnt mit einem Satz oder mit einer beförderten Bubble (Titel, Beschreibung und Notizen
werden die Anforderung; eine Bubble hat höchstens einen offenen oder fertigen Lauf). Die vier Stufen in
der Mitte braucht ein Modell. Sie gehen den Rückweg (`rueckweg.py`, Muster der Ideen-Sitzung): der
Agent `brain-design` bekommt Aufgabe, Form und Daten, hat keine Werkzeuge und antwortet mit genau
einem JSON-Objekt; das Gehirn prüft es und gibt es mit `design_stufe_abgeben` ab. Der Dienst prüft
fachlich, vergibt Kennungen, speichert und schaltet weiter. Nach `arbeitspakete` baut er den Entwurf
ohne Modell zusammen.

Bleiben nach der Klärung Fragen offen, wartet der Lauf auf den Menschen (`design_stufe_freigeben`,
wahlweise mit Antworten). Beantwortete Fragen stehen im Entwurf als „Geklärt: Frage – Antwort" unter
`kontext.annahmen`, offene bleiben unter `kontext.offene_fragen`.

| Werkzeug | Pflichtangaben | Wer ruft |
|---|---|---|
| `design_start` | genau eins: `anforderung` oder `bubble_id` | Absicht `design.start` |
| `design_status` | keine (`run_id` wahlweise) | Absicht, Seite, Rückweg |
| `design_liste` | keine | Absicht, Seite |
| `design_stufe_lesen` | `run_id`, `stufe` | Absicht, Rückweg |
| `design_stufe_abgeben` | `run_id`, `stufe`, `ergebnis` | nur das Gehirn über den Rückweg |
| `design_stufe_freigeben` | `run_id`, `stufe` (`antworten` wahlweise) | Mensch: Seite oder Absicht mit Freigabe |
| `design_uebergeben` | `run_id` | Mensch: Seite oder Absicht mit Freigabe |
| `design_abbrechen` | `run_id` | Absicht mit Freigabe |
| `design_entwurf_lesen` | `run_id` | Absicht, Seite |

`brain-design` hat in OpenFang keine Werkzeuge. Freigeben und Übergeben kann er also nicht selbst; das
entscheidet der Mensch auf der Seite oder über eine Absicht mit `approval_ref`.

Die Übergabe schickt den fertigen Entwurf einmal an den Coding-Dienst des Project Space
(`POST /api/auftrag`, `spaces/coding/dienst.py`, Port 8163, nur lokal) und vermerkt dessen Auftrag im
Lauf. Coding macht daraus je Arbeitspaket ein Epic. `tests/test_coding_annahme.py` lässt zwei
Entwürfe durch den echten Prüfer von Coding laufen (`pipeline.auftrag_starten`,
`engine_aufgaben.aufgabendateien`), ohne die Engine zu starten.

Der Zustand liegt in den vorhandenen Tabellen `swe_design_runs` und `swe_design_artifacts`. Eine neue
Migration braucht es nicht. Läufe dieses Dienstes tragen `manifest.format = vibemind.entwurfslauf/1`
und mischen sich nicht mit den Läufen der alten Pipeline.

Umgebung: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` (ohne beide lehnt jedes Werkzeug ab); für die
Übergabe `CODING_DIENST_SCHLUESSEL` (derselbe Wert wie beim Coding-Dienst) und wahlweise
`CODING_DIENST_URL` (Vorgabe `http://127.0.0.1:8163`, nur lokale Adressen).

Tests: `python -m pytest spaces/shuttles/tests`. Der Test gegen Coding sucht dessen Quellen in
`SWEDESIGN_CODING_QUELLE`, in diesem Repo oder im Nachbar-Arbeitsordner `wt-space-coding` und wird
sonst übersprungen.

## Die Stufenansicht

`python spaces/shuttles/ansicht_server.py --port 8162`

| Adresse | Inhalt |
|---|---|
| `http://127.0.0.1:8162/` | die Seite |
| `http://127.0.0.1:8162/health` | Gesundheit, ohne Datenbankzugriff |
| `GET /api/laeufe` | die letzten 20 Läufe |
| `GET /api/lauf` oder `/api/lauf?run_id=…` | ein Lauf mit Stufen, Ergebnissen, Entwurf und ob die Übergabe eingerichtet ist; ohne `run_id` der jüngste |
| `POST /api/freigeben` | `{run_id, antworten?}`: die Klärung freigeben |
| `POST /api/uebergeben` | `{run_id}`: den Bauplan an den Project Space geben |

Der Dienst bindet nur an `127.0.0.1` und nimmt nur diesen Hostnamen an. Die beiden POST-Wege nehmen
nur JSON von der eigenen Seite an: `Origin` muss die eigene Adresse sein, und die Anfrage muss den
Seiten-Schlüssel (`X-Seite`) tragen, den der Dienst bei jedem Start neu würfelt und nur in die
ausgelieferte Seite schreibt. Ein gefälschter Kopf allein reicht also nicht; wer Freigeben oder
Übergeben auslöst, braucht die Seite. Gegen ein Programm, das selbst die Seite lädt, schützt das
nicht; das kann auf diesem Rechner aber ohnehin die Schlüssel aus der Umgebung lesen. Beide Wege
rufen nur die festen
Werkzeuge. Datenbank- und Coding-Schlüssel bleiben im Prozess; die Seite bekommt sie nie. Die Seite lädt
alle 2 s nach, lädt nichts von außen und schreibt Inhalte nur als Text.

## Bestandsaufnahme: was läuft, was nicht

**Läuft**

- Die Seite des RE-Dienstes (`swe_desgine/start_dashboard.py`). Die App startet sie selbst und lädt sie
  im Reiter „SWE Design". Lesend geprüft: Seite und `/api/pipeline/status` antworten.
- Die Wizard-Seite darin lädt (`/wizard`). Auslesen und Prüfen von Anforderungen brauchen aber den
  zweiten Dienst `external/arch_team`; der antwortete am 23.11. nicht. Der Wizard ist damit sichtbar,
  aber nicht benutzbar, bis dieser Dienst läuft. Sitzungen landen in `swe_design_wizard_sessions`.
- `wizard_handler.py`: wird vom voice-Backend über sieben Nachrichten `wizard_*` aufgerufen. Er braucht
  dessen Module (`data`, `publishing`, `llm_config`) und das Untermodul; in vibemind-os allein lässt
  er sich nicht laden.

**Läuft sehr wahrscheinlich nicht**

- Die volle RE-Pipeline (15 gezählte Schritte, von Discovery bis Selbstkritik). Sie ruft Modelle über
  einen eigenen Anbieter-Schlüssel mit fest eingetragener Adresse. Das widerspricht der Regel „kein
  eigenes API-Budget". Ein fertiger Lauf liegt nirgends im Baum. Nicht ausgeführt, nur gelesen.
- Die Stufen-Ereignisse der Pipeline (`stage_started` und weitere) sind definiert, werden aber nie
  gesendet. Die App bekommt nur einen Zähler „Schritt x von 15".

**Tot oder veraltet**

- Die alte Beschreibung dieses Ordners (Shuttle-Pipeline „Evaluate → Requirements → Design → Promote"
  über den Bubbles-Agenten, Dateien unter `python/…`).
- Im Untermodul: `launch_scientist_bfts.py`, `run_writeup_only.py`, `bfts_config.yaml` und die
  Schreib-Skripte unter `ai_scientist/` stammen aus dem Ursprungsprojekt. Der Rest von `ai_scientist/`
  wird von der Pipeline noch geladen. `README.md` dort ist die des Ursprungsprojekts,
  `INTEGRATION.md` nennt falsche Ports und ein Eingabeformat, das kein Importer liest.
- `spaces/__init__.py` führt `SWE_DESIGN` als „SWE Design Factory"; `data/space_capabilities/shuttles.yml`
  ist leer.

**Im Verzeichnis des Gehirns**

- `shuttles` ist dort ein Alias von `bubbles`; der Navigator zeigt für `bubbles` auf die Szene
  `swedesign`. Einen eigenen Space, Agenten oder Absichten für Software-Design gibt es nicht.

## Warum ein neuer Dienst und nicht die alte Pipeline

Die Regel lautet: jeder Schritt über OpenFang im Namen eines Agenten, ein Modell nur, wo ein Modell
entscheiden muss, und nur das Claude-Abo. Die alte Pipeline ruft Modelle selbst und an OpenFang vorbei.
Der neue Dienst hält nur den Ablauf und die Prüfungen; das Denken macht der Agent. Der Wizard bleibt
als Werkzeug zum Auslesen von Dokumenten bestehen.

## Im Untermodul liegt

`swe_desgine/` ist in einem frischen Arbeitsordner leer, bis es geholt wird
(`git submodule update --init spaces/shuttles/swe_desgine`). Der neue Dienst braucht es nicht.
