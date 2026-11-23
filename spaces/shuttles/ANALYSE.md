# SWE Design: Analyse und Vorlage

Stand 23.11.2026, Zweig `cc/space-swe-design` auf `adca7e31`. Für diese Analyse wurde nichts umgebaut und nichts gelöscht. Der Lesedienst und die Entwürfe liefen nur kurz zur Probe und sind wieder gestoppt.

Pfade beziehen sich auf die Wurzel dieses Repos. `voice/…` meint das App-Repo, `swe_desgine/…` das Untermodul `spaces/shuttles/swe_desgine` (der Name ist so geschrieben).

Bilder liegen in [`analyse/bilder/`](analyse/bilder/), die Entwürfe in [`analyse/entwuerfe/`](analyse/entwuerfe/). Die Beispieldaten kommen aus [`analyse/beispiel_lauf.py`](analyse/beispiel_lauf.py).

## 1 Was wirklich läuft

| Teil | Im Code | In Betrieb | Beleg |
|---|---|---|---|
| **RE-Dashboard** (Requirements Engineering, aiohttp) | `swe_desgine/start_dashboard.py`, `swe_desgine/requirements_engineer/dashboard/` | **Nur auf Abruf.** Die App startet es über `SweDesignManager` auf Port 8086 (`voice/electron-app/swe-design-manager.js:129`). Bei der Probe hörte niemand auf 8086, und die Prüferin sah früher am Tag „SWE Design nicht verfuegbar“. | Bilder `heute-re-seite-*.jpg` |
| **Arch-Team** (Schritte 4–5 im Wizard) | `swe_desgine/…/arch_team`, Start nur über `swe_desgine/start_wizard_stack.ps1` | **Nein.** Port 8087 ist frei, und die App startet es nicht. | Wizard-Schritt 4 bleibt leer |
| **Alter Pipeline-Weg** | im Untermodul, mit eigenem Anbieter-Schlüssel und ohne OpenFang | **Nein.** `enterprise_output` und `re_ideas` gibt es nirgends. Die Meldungen `stage_*` sind definiert, werden aber nicht gesendet. | Bild `heute-re-seite-pipeline-leer.jpg` |
| **Stufendienst `spaces-swedesign`** (meiner) | `spaces/shuttles/mcp_server.py`, 7 Werkzeuge, Format `vibemind.entwurfslauf/1` | **Code und Tests ja (19 grün), Betrieb nein.** Kein Agent ruft den Dienst. Die Tabellen `swe_design_runs` und `swe_design_artifacts` gibt es, beide mit 0 Zeilen. | `tests/` |
| **Stufenansicht 8162** (meine) | `ansicht_server.py` und `ansicht.html`, nur GET, nur 127.0.0.1 | **Nur zur Probe** mit Beispieldaten in einer nachgebauten DB, danach gestoppt. In der App ist sie nicht eingebunden. | Bilder `stufenansicht-heute-*.jpg` |
| **Format `vibemind.entwurf/1`** | `ENTWURF_FORMAT.md`, `_build_design` | **Mit Coding abgestimmt und fest.** Bisher gibt es keinen echten Entwurf, nur das Beispiel. | `analyse/beispiel_lauf.py` |
| **Agent `brain-design`** | Antrag im Notizordner der Koordination | **Nein.** OpenFang hat 44 Agenten, `brain-design` ist nicht dabei. | – |
| **Eintrag `swedesign` im Verzeichnis** | Vorschlag mit den Absichten design.run/start/status/list/stage.show/cancel/show | **Nein.** Auf `adca7e31` fehlt `swedesign` in `config/space_agent_registry.yml`. | – |
| **Dritter Wizard in der App** | `voice/electron-app/renderer/shuttle-wizard.js` (geladen in `index.html:58`) → `voice/python/electron_backend.py` `wizard_*` → `spaces/shuttles/wizard_handler.py` | **Geladen, aber doppelt.** Er ist ein zweiter RE-Wizard neben dem Dashboard. Ob er Shuttles findet, habe ich nicht geprüft. | – |

## 2 Die Oberfläche aus Sicht eines Nutzers

Bewertet wird nach drei Fragen: In welcher Stufe bin ich? Was kam heraus? Was passiert als Nächstes?

**Der SWE-Design-Reiter in der App** (RE-Dashboard, Bilder `heute-re-seite-wizard-schritt1..3.jpg`):

- Ohne Projekt öffnet sich ein Wizard mit sechs Schritten. Er sieht ordentlich aus, ist aber ein Formular zum Ausfüllen und keine Anzeige eines laufenden Agenten.
- **„+ Requirement hinzufuegen“ funktioniert in der App nicht.** `wizard.js:816` und `:835` rufen `prompt()` auf, und Electron wirft dabei „prompt() is not supported“. Ohne hochgeladenes Dokument lassen sich also keine Anforderungen anlegen.
- Die Schritte 4–5 brauchen das Arch-Team, und das läuft nicht (siehe oben).
- Beim Laden gibt es drei 404-Fehler (pipeline/manifest, trace/stats, trace/tree).
- Die Meldung „Connected“ verdeckt den Knopf „Zurück“.
- Projekte kommen zuerst ungefiltert aus `swe_design_runs` (`swe_desgine/…/server.py` ca. 844–880). Sobald meine Läufe in dieser Tabelle stehen, zeigt das Dashboard sie als Projekte, die es nicht öffnen kann.

**Meine Stufenansicht** (Bilder `stufenansicht-heute-*.jpg`):

- Sie zeigt die Stufe, aber nicht, wer gerade arbeitet und was als Nächstes kommt.
- Technisches ist sichtbar: Kennungen wie REQ-001 und BST-01, eine UUID als Laufname und das englische „Requirements“ neben deutschen Wörtern.
- Der Reiter „Entwurf“ zeigt nur eine Zusammenfassung. „Ohne Arbeitspaket: REQ-007“ nennt eine Kennung statt eines Titels.
- „Bereit für den Project Space“ steht da, aber es gibt keine Handlung dazu.

**Passt es zum Stil der App?**

- Die App ist violett-schwarz (`rgb(10,8,18)`) mit hellem Text. Der Akzent von swedesign ist Orange (`rgb(255,102,51)`). Reiter haben 8 px Rundung, aktiv mit Akzent bei 20 % Fläche und 40 % Rand (Bild `app-heute-reiterleiste.png`).
- Meine Ansicht (#0f1318 mit blauem Akzent) passt nicht dazu. Die Seite von Coding auch nicht: Sie nutzt dasselbe Graublau.

## 3 Drei Entwürfe zum Bereden

Alle drei nutzen die Farben der App mit dem Orange von swedesign. Sie zeigen echte Daten eines Laufs durch die echten Prüfungen von `mcp_server.py`: „Helferschichten Sommerfestival“, 7 Anforderungen, 5 Bausteine und 5 Pakete. Die Daten erzeugt `analyse/beispiel_lauf.py`, die Datei ist `entwuerfe/beispiel-lauf.js`.

Sichtbar sind nur Titel und klare Wörter (Idee, Klären, Anforderungen, Bauweise, Arbeitspakete, Bauplan). Die Kennungen bleiben im Hintergrund. Zum Ansehen den Ordner `analyse/entwuerfe/` über einen lokalen Server öffnen, denn `file://` lädt die Daten nicht.

| Entwurf | Wofür er steht | Bilder |
|---|---|---|
| **A Fließband** – [`a-fliessband.html`](analyse/entwuerfe/a-fliessband.html) | Wo stehe ich, was kam heraus, was passiert als Nächstes, alles auf einen Blick, während der Agent arbeitet. | `entwurf-a-fliessband-laufend.jpg`, `-fertig.jpg`, `-handy.jpg` |
| **B Dokument** – [`b-dokument.html`](analyse/entwuerfe/b-dokument.html) | Der fertige Bauplan als ruhig lesbares Dokument, die Stufen nur als Randleiste. Gedacht zum Durchlesen und Freigeben. | `entwurf-b-dokument.jpg` |
| **C Rückverfolgung** – [`c-rueckverfolgung.html`](analyse/entwuerfe/c-rueckverfolgung.html) | Vor der Übergabe prüfen, ob jede Anforderung in einem Paket landet: Anforderungen gegen Pakete, Bausteine gegen Pakete, drei Prüfungen in Worten. | `entwurf-c-rueckverfolgung.jpg` |

**Empfehlung:** A wird die Hauptansicht im Reiter.

- Wenn der Lauf fertig ist, öffnet „Bauplan“ den Lesemodus aus B.
- Der Übergabeschritt zeigt die Prüfungen aus C direkt über dem Knopf „An den Project Space geben“.
- Alle drei brauchen nur, was `/api/lauf` heute schon liefert. Der Lesedienst müsste dafür nicht geändert werden, nur `ansicht.html`.

Was die Entwürfe sichtbar machen, heute aber fehlt:

- Wer gerade arbeitet: Agent oder sofort, mit grober Dauer.
- Offene Fragen als eigene Karten.
- Der Knopf zur Übergabe. Er ist in allen drei Entwürfen gesperrt, weil nichts verdrahtet ist.

## 4 Die Kette: Anforderung → Arch-Team → Entwurf → Project Space

| Glied | Heute | Was fehlt |
|---|---|---|
| **Satz → Brain** | Es gibt keinen Space `swedesign`. „shuttles“ wird im Brain zu `bubbles` umgeleitet (`brain/the_brain/core/space_contract.py`, `intent_envelope.py`). In der Probe der Prüferin endete der freie Satz mit „nicht verstanden“ oder nach 30 s Zeitgrenze. | Eintrag im Verzeichnis und die Absichten (Antrag liegt vor). Außerdem das „Weg frei“ der Koordination. |
| **Arch-Team (RE)** | Der Wizard ist in der App kaputt (`prompt()`), das Arch-Team ist aus. Seine Ergebnisse (re_ideas-JSON) erreichen meinen Stufenlauf nicht. | Entscheidung: Wird das Arch-Team Teil der Stufen „requirements“ und „architektur“, oder ersetzt der Agent es? |
| **Entwurf** | Dienst, Prüfungen und Format sind fertig und getestet. Agent `brain-design` fehlt, Dienst und Ansicht sind nicht in Betrieb, die Tabellen sind leer. | Agent anlegen (Felix' Ja), Dienst in OpenFang eintragen, Ansicht in den Reiter einbinden. |
| **Übergabe an den Project Space** | Niemand ruft `coding.auftrag_starten` auf. Der Entwurf ist mit Coding abgestimmt, aber kein Knopf und keine Absicht löst die Übergabe aus. | Absicht oder Knopf „An den Project Space geben“, je Paket ein Auftrag in der Reihenfolge `haengt_ab_von`. |

Die Kette bricht schon am ersten Glied. Selbst wenn das behoben ist, ist das zweite Glied kaputt, und das vierte gibt es nicht.

## 5 Toter Code und Doppeltes in meinem Bereich

Das ist nur eine Liste. Nichts davon ist gelöscht oder geändert.

| Was | Beleg | Einschätzung |
|---|---|---|
| Drei RE-Oberflächen nebeneinander: RE-Dashboard, `shuttle-wizard.js` mit `wizard_handler.py` und meine Stufenansicht | siehe Abschnitt 1 | doppelt; eine sollte bleiben |
| `SpaceType.SWE_DESIGN` („SWE Design Factory“) | `spaces/__init__.py`, keine Nutzung außerhalb der Definition | tot |
| `data/space_capabilities/shuttles.yml` | Datei ist leer | tot |
| Navigator: `bubbles` mit renderer_id `swedesign` und Aliassen swe und requirements | Navigator-Konfiguration | irreführend; der Reiter heißt swedesign, die Absicht landet bei bubbles |
| Alias shuttles → bubbles, `ProjectionStage.SHUTTLES` | `brain/the_brain/core/space_contract.py`, `intent_envelope.py` | Altlast; außerhalb meines Auftrags (brain/) |
| `shuttle_stage_update`, `shuttle_launched` | `voice/electron-app/renderer/shuttle-handlers.js`, `supabase-realtime.js` | Empfänger ohne Sender gefunden |
| `bubble_requirements_tool.py` | `voice/python/tools/` | zu prüfen; wohl Teil des alten Bubble-Wegs |
| `swe_design_publisher.py` | `voice/python/publishing/`, nur vom Batch-Weg des Dashboards gerufen | hängt am alten Pipeline-Weg |
| Alte Pipeline: Meldungen `stage_*`, `enterprise_output`, `re_ideas` | im Untermodul | definiert, nie gesendet bzw. nirgends vorhanden |
| Reste von AI-Scientist im Untermodul | upstream-README, `launch_scientist_bfts.py`, `run_writeup_only.py`, `bfts_config.yaml` | fremde Vorlage, für SWE Design tot |
| Ports des Dashboards | Standard 8080, `__main__` 8085, INTEGRATION.md 8765, App 8086; Bindung an „localhost“ | uneinheitlich |
| `swe_design_runs` wird doppelt genutzt | Dashboard liest ungefiltert, mein Dienst schreibt `vibemind.entwurfslauf/1` | Konflikt, sobald es echte Läufe gibt |

## 6 Fragen an Felix

1. **Welche RE-Oberfläche bleibt?** Das RE-Dashboard mit Wizard, der Shuttle-Wizard der App oder die Stufenansicht (Entwurf A)? Heute gibt es alle drei, keine läuft durchgehend.
2. **Arch-Team oder Agent?** Soll das Arch-Team (eigener Dienst, eigener Schlüssel) die Stufen „requirements“ und „architektur“ liefern, oder macht das der Agent `brain-design` über OpenFang?
3. **Darf `brain-design` angelegt und `swedesign` ins Verzeichnis eingetragen werden?** Beides ist beantragt und wartet auf dein Ja.
4. **Wer löst die Übergabe aus?** Du per Knopf nach dem Durchlesen, oder der Agent sofort, wenn alle Prüfungen grün sind?
5. **Zeigt die App offene Fragen vor dem Bauen an und wartet auf deine Antwort,** oder gehen sie nur als Hinweis ins Paket?

## Speicher

Gemessen wurden die zugesagten und die erlaubten Bytes (CommittedBytes und CommitLimit).

- Zu Beginn: 59,9 von 70,4 GB belegt, 10,4 GB frei.
- Nach den Entwürfen: 64,5 von 70,4 GB belegt, 5,9 GB frei. Das liegt unter der Grenze von 6 GB.
- Danach wurde nichts Schweres mehr gestartet. Testserver und Browser-Tab sind geschlossen.
