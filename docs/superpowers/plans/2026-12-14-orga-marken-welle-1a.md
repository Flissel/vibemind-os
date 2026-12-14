# Organisationen und Marken, Welle 1a: Abrechnung, Portfolio, Custom Spaces — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Abrechnung, Portfolio und Custom Spaces folgen der aktiven Marke. Die Marke kommt nur aus dem Einlass, und fremde Daten sind für die Anfrage nicht vorhanden.

**Architecture:** Eine kleine Hilfe im Einlass (`spaces/zugang/einlass.py`) leitet aus Entscheidung und Kopf die Organisation der Anfrage ab. Abrechnung, Portfolio und der Coding-Dienst rufen sie an der einen Stelle auf, an der sie heute die eingestellte Organisation einsetzen.
- Der Zugangsdienst bekommt einen Weg, über den die Kennung eines Custom Space in die Bereiche einer Marke eingetragen wird und wieder herauskommt. Den ruft der Coding-Dienst beim Übernehmen und Entfernen.
- Die App schickt den Kopf an Abrechnung, Portfolio und die Coding-Seite.
- Custom Spaces zeigt die App nur in ihrer Marke. Das Gehirn spricht einen Custom Space nur für Anfragen seiner Marke an.

**Tech Stack:** Python 3.11 (FastAPI für Zugang, Abrechnung und Portfolio; `http.server` für Coding; psycopg 3), pytest; Electron mit `node:test`.

**Spec:** `docs/superpowers/specs/2026-12-14-organisationen-marken-stufe-1-design.md`, Abschnitte 0, 3, 7 und 9 (Abrechnung, Portfolio).
- Welle 1 ist auf Wunsch des Betreibers (14.12.) in vier Teilpläne geteilt (Entwurf, „Dem Bau überlassen“). 1a ist dieser Plan.
- 1b ist Marketing samt Video Studio. Dorthin gehört auch die Prüfung beim Start, dass jeder Kurzname zu einer Marke in `marketing.mandanten` passt, weil sie `marketing.mandanten` liest.
- 1c ist der Weg Konzept → Rowboat-Aufträge → Sales, 1d sind Event-Management und Auftragsbuch.

**Repos:** vibemind-os auf Zweig `cc/orga-1a` (Arbeitsbaum `<arbeitsbaum-vos>`, ab master `49200c03`). voice auf Zweig `cc/orga-1a` (Arbeitsbaum `<arbeitsbaum-voice>`, ab main `d8f50ac`).

Platzhalter für Pfade am Arbeitsrechner: `<arbeitsbaum-vos>` und `<arbeitsbaum-voice>` sind die beiden Arbeitsbäume, `<projekt-python>` das Python der Projektumgebung, `<temp-ordner>` der Temp-Ordner des Benutzers, `<betriebs-voice>` der Betriebs-Checkout von voice, `<sitzungs-ablage>` die Ablage der Sitzung für Zwischenstände.

## Global Constraints

- Ein Bereich nimmt die Organisation nur aus dem Ergebnis des Einlasses, nie aus Adresse, Cookie, Formular oder dem Text einer Anfrage (Entwurf, Abschnitt 0).
- Lesen filtert immer auf die aktive Organisation. Ein Datensatz einer anderen Organisation ist für die Anfrage nicht vorhanden: 404, nicht 403.
- Alle heutigen Daten gehören der Marke `vibemind`. Ein Custom-Space-Eintrag ohne `org` ist ein Space der Marke `vibemind`.
- Ohne Kopf `X-VibeMind-Organisation` gilt die eingestellte Organisation genau wie heute. Bestehende Schlüssel bleiben gültig.
- Nennt der Kopf eine andere Marke als die eingestellte und hat die Auskunft genau diese Marke nicht erlaubt, lehnt der Dienst mit 403 ab. Er zeigt nie still die Daten der eingestellten Marke.
- Der Kurzname einer Marke folgt `^[a-z][a-z0-9]{1,30}$`. Die App-Kennung eines Custom Space folgt `^custom-[a-z0-9-]+$`, höchstens 40 Zeichen (`custom_ablage.APP_ID`, `APP_ID_MAX`).
- Das Feld heißt `org`. Das vorhandene Feld `marke` in `custom-spaces.json` ist die Fassung (z. B. `v3`) und bleibt, was es ist.
- Die Grenze von drei laufenden Custom Spaces gilt weiter für ganz VibeMind.
- Die Repos sind öffentlich: keine echten Namen, Adressen, Hostnamen oder Schlüssel, nur erfundene Testdaten (`acme`, `markeb`, `example.invalid`).
- Nie die echte Datenbank, den Mini-PC, den PC-Betrieb oder die laufende VibeMind-App anfassen. Nichts pushen.
- Commits: Conventional Commits auf Deutsch, Dateien einzeln mit `git add <pfad>`, am Ende `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Testbefehle:
  - Python: aus der Wurzel des Arbeitsbaums `<projekt-python> -m pytest <pfad> -q -p no:cacheprovider --basetemp <temp-ordner>\pt-o1a`.
  - App: `npm run -s test:unit` in `electron-app`. Neue Testdateien kommen in die Liste von `test:unit`.
  - Das `node_modules` der App ist eine Verknüpfung auf `<betriebs-voice>\electron-app\node_modules`. Sie wird vor dem ersten App-Test angelegt (`New-Item -ItemType Junction`). Nie `npm install` oder `npm ci`.
- Texte für Menschen auf Deutsch mit echten Umlauten. Im Python-Code bleibt die Schreibweise der Datei (oft ohne Umlaute).

## Review Focus

1. **Dienst auf Stufe `aus`, die App schickt eine andere Marke.** Es gibt keine Auskunft. Erwartet wird 403, nicht die Daten von `vibemind`. Abgedeckt in Aufgabe 1 (Hilfe) sowie Aufgabe 2 und 3 (je ein Dienst-Test).
2. **Neue Fassung eines Custom Space wird aus einer anderen Marke übernommen.** Erwartet wird 409 „gehört einer anderen Marke“, und es ändert sich nichts. Abgedeckt in Aufgabe 5.
3. **Markenwechsel, während ein Custom Space der alten Marke offen ist.** Die Ansicht schließt, und Reiter und Bild verschwinden. Abgedeckt in Aufgabe 7 (Unit-Test und Beweis).
4. **Bereiche-Weg mit einer eingebauten Kennung (`sales`) oder mit der übergeordneten Organisation.** Erwartet wird 422 bzw. 404. Über diesen Weg lässt sich nie ein eingebauter Bereich vergeben. Abgedeckt in Aufgabe 4.
5. **Nachholer der Abrechnung mit mehreren Organisationen.** Jede Organisation wird mit ihren eigenen Angeboten und Verträgen bearbeitet, keine bekommt fremde Daten. Abgedeckt in Aufgabe 2.

---

### Task 1: Einlass sagt, für welche Organisation eine Anfrage gilt

**Files:**
- Modify: `spaces/zugang/einlass.py` (neben `organisation_aus`, ~Zeile 131)
- Modify: `spaces/zugang/deploy/einlass.md` (Abschnitt zum Kopf)
- Test: `spaces/zugang/tests/test_einlass_marke.py`

**Interfaces:**
- Consumes: `Entscheidung(durch, status, ueber, auskunft)`, `Auskunft.organisation`, `organisation_aus(kopf) -> str | None` (`""` = ungültig, `None` = fehlt), `KOPF_ORGANISATION`.
- Produces: `organisation_der_anfrage(urteil: Entscheidung, kopf: str | None, eingestellt: str) -> str | None`. Rückgabe ist der Kurzname, für den die Anfrage gilt. `None` heißt: ablehnen mit 403.

- [ ] **Schritt 1: Tests schreiben**

```python
def test_ohne_kopf_gilt_die_eingestellte(): assert organisation_der_anfrage(durch_alt(), None, "vibemind") == "vibemind"
def test_kopf_nennt_die_eingestellte(): assert organisation_der_anfrage(durch_alt(), "vibemind", "vibemind") == "vibemind"
def test_auskunft_erlaubt_genau_diese_marke(): assert organisation_der_anfrage(durch_zugang("markeb"), "markeb", "vibemind") == "markeb"
def test_alter_weg_reicht_fuer_fremde_marke_nicht(): assert organisation_der_anfrage(durch_alt(auskunft=fremd()), "markeb", "vibemind") is None
def test_stufe_aus_ohne_auskunft_fremde_marke(): assert organisation_der_anfrage(Entscheidung(True, 200, "alt", None), "markeb", "vibemind") is None
def test_auskunft_fuer_andere_marke(): assert organisation_der_anfrage(durch_zugang("acme"), "markeb", "vibemind") is None
def test_ungueltiger_kopf(): assert organisation_der_anfrage(durch_alt(), "Marke B", "vibemind") is None
def test_abgelehnt_bleibt_abgelehnt(): assert organisation_der_anfrage(Entscheidung(False, 403, "", fremd()), None, "vibemind") is None
```

`durch_alt`, `durch_zugang(org)` und `fremd()` sind kleine Bauhilfen im Test. `durch_zugang` setzt `Auskunft(art="erlaubt", subjekt="member:1", organisation=org)`.

- [ ] **Schritt 2: Laufen lassen, muss scheitern** — `... -m pytest spaces/zugang/tests/test_einlass_marke.py -q ...`. Erwartet ist ein ImportError für `organisation_der_anfrage`.
- [ ] **Schritt 3: `organisation_der_anfrage` umsetzen.** Die Regel in dieser Reihenfolge:
  1. Nicht `durch` → `None`.
  2. `organisation_aus(kopf)` ist `None` → `eingestellt`.
  3. Der Wert ist gleich `eingestellt` → `eingestellt`.
  4. `ueber == "zugang"` und `auskunft.organisation` gleich dem Wert → der Wert.
  5. Sonst `None`.
- [ ] **Schritt 4: `einlass.md` ergänzen.**
  - Wie ein Dienst die Hilfe nutzt.
  - Der Kopf wird nur auf den Stufen `melden` und `scharf` mit einer fremden Marke angenommen.
  - Ein Dienst muss also auf `melden` stehen, bevor die App ihm den Kopf schickt.
  - Bei dieser Gelegenheit kommt der offene Hinweis aus Welle 0 dazu: `Auskunft.organisation` zählt beim Vergleich nicht (`compare=False`).
- [ ] **Schritt 5: Tests grün.** `spaces/zugang/tests` ganz, erwartet 766 plus die neuen Tests.
- [ ] **Schritt 6: Commit** `feat(zugang): Einlass nennt die Organisation der Anfrage`

### Task 2: Abrechnung folgt der Marke

**Files:**
- Modify: `spaces/abrechnung/zutritt.py:62-95` (`_angemeldet`, `wer_bauen`)
- Modify: `spaces/abrechnung/auftraege.py` (`Nachholer`, `nachholen`)
- Modify: `spaces/abrechnung/speicher.py` und `spaces/abrechnung/pg_speicher.py` (neue Lesemethode)
- Modify: `spaces/abrechnung/dienst.py:1228-1233` (Nachholer ohne feste Organisation)
- Test: `spaces/abrechnung/tests/test_zutritt.py`, `spaces/abrechnung/tests/test_marke.py` (neu), dazu die Tests von Nachholer und Speicher

**Interfaces:**
- Consumes: `organisation_der_anfrage` (Aufgabe 1), `organisation_aus`, `KOPF_ORGANISATION`.
- Produces: `Speicher.organisationen() -> list[str]`. Das sind alle Organisationen mit mindestens einem Angebot oder Vertrag, sortiert. `Angemeldet.org` ist die Organisation der Anfrage.

- [ ] **Schritt 1: Tests schreiben** (in `test_marke.py`, mit dem vorhandenen Einlass-Ersatz aus `tests/hilfen.py`, Auskunft für `markeb` mit `organisation="markeb"`):
  - `test_kopf_markeb_legt_angebot_in_markeb_an`: Danach liest `GET` mit Kopf `markeb` das Angebot. Ohne Kopf (Organisation `vibemind`) ergibt dieselbe Kennung 404.
  - `test_fremdes_angebot_ist_404`, je ein Weg zum Lesen, Ändern und Löschen eines Angebots, Kunden und Vertrags. Eine Tabelle von Wegen reicht, kein Test je Weg.
  - `test_fremde_marke_ohne_erlaubnis_403`: Die Auskunft ist `fremd`, der Kopf nennt `markeb`, die Antwort ist 403.
  - `test_stufe_aus_mit_fremdem_kopf_403`.
  - `test_eigener_schluessel_gilt_nur_fuer_die_eingestellte`: Der eigene Schlüssel des Dienstes mit Kopf `markeb` ergibt 403, ohne Kopf 200.
  - `test_nachholer_bearbeitet_jede_organisation_fuer_sich`: Angebote in `vibemind` und `markeb`. Der Anschluss sieht jede Organisation genau einmal und nur mit ihren eigenen Angeboten.
- [ ] **Schritt 2: Laufen lassen, muss scheitern.**
- [ ] **Schritt 3: `wer_bauen` umstellen.**
  - Den Kopf mit `organisation_aus(request.headers.get(KOPF_ORGANISATION))` lesen und als `organisation=` an `entscheiden` geben.
  - Danach `organisation_der_anfrage(urteil, kopf, organisation)`. `None` wird zu 403 mit dem vorhandenen Ablehnungssatz.
  - `_angemeldet` bekommt die Organisation als Parameter statt sie zu schließen.
  - Der Zweig des eigenen Schlüssels (`wert_ist_alt`) läuft durch dieselbe Hilfe. Er hat keine Auskunft, also gilt er nur für die eingestellte Organisation.
- [ ] **Schritt 4: Nachholer umstellen.** `nachholen` läuft für jede Organisation aus `speicher.organisationen()`. Die eingestellte Organisation bleibt Pflicht, sie ist die Heim-Marke ohne Kopf.
- [ ] **Schritt 5: Tests grün.** `spaces/abrechnung/tests` ganz. Die Pg-Tests laufen nur mit Postgres, also wie bisher: das SQL von `organisationen()` als Text prüfen, im Stil der vorhandenen Pg-Texttests.
- [ ] **Schritt 6: Commit** `feat(abrechnung): Abrechnung folgt der Marke aus dem Einlass`

### Task 3: Portfolio folgt der Marke

**Files:**
- Modify: `spaces/portfolio/zutritt.py:44-67`
- Modify: `spaces/portfolio/verwalten.py` (Schalter `--organisation`, Vorgabe aus der Einstellung)
- Test: `spaces/portfolio/tests/test_zutritt.py`, `spaces/portfolio/tests/test_marke.py` (neu)

**Interfaces:**
- Consumes: wie Aufgabe 2.
- Produces: `Angemeldet.org` ist die Organisation der Anfrage.

- [ ] **Schritt 1: Tests schreiben:**
  - `test_erster_eintrag_einer_neuen_marke_legt_die_organisation_an`: Kopf `markeb`, ein Projekt anlegen, es lesen. `portfolio.organisation` hat danach eine Zeile `markeb`. Der Speicher im Gedächtnis zeigt das gleiche Verhalten wie `umfang.anlegen` im Pg-Speicher.
  - `test_marke_ohne_eintraege_liest_leer`: Die Liste ist leer, ein einzelnes Projekt ergibt 404.
  - `test_fremdes_projekt_ist_404`: Lesen, Ändern und die Agentenläufe auf einem Projekt einer anderen Marke.
  - `test_fremde_marke_ohne_erlaubnis_403` und `test_stufe_aus_mit_fremdem_kopf_403`.
  - `test_seiten_zutritt_mit_kopf`: Die HTML-Seiten nehmen dieselbe Organisation an.
  - `test_verwalten_mit_organisation`: `verwalten --organisation markeb` legt die erste Geschäftsführung in `markeb` an.
- [ ] **Schritt 2: Laufen lassen, muss scheitern.**
- [ ] **Schritt 3: `wer_bauen` wie in Aufgabe 2 umstellen.** `speicher.mitglied_zu_kennung(org, subjekt)` bekommt die Organisation der Anfrage.
- [ ] **Schritt 4: `verwalten.py` um `--organisation KURZNAME` erweitern.** Der Wert wird mit dem Marken-Muster geprüft und überschreibt die Einstellung.
- [ ] **Schritt 5: Tests grün.** `spaces/portfolio/tests` ganz.
- [ ] **Schritt 6: Commit** `feat(portfolio): Portfolio folgt der Marke aus dem Einlass`

### Task 4: Zugangsdienst trägt Custom Spaces in die Bereiche einer Marke ein

**Files:**
- Modify: `spaces/zugang/einstellungen.py` (neue Einstellung)
- Modify: `spaces/zugang/speicher.py`, `spaces/zugang/tests/hilfen.py` (Speicher im Gedächtnis)
- Modify: `spaces/zugang/dienst.py` (neue Wege im Block `/v1/verwaltung/{org}/…`)
- Modify: `spaces/zugang/deploy/speicher_probe.py` (die zwei neuen Methoden proben)
- Test: `spaces/zugang/tests/test_custom_bereiche.py` (neu), `spaces/zugang/tests/test_schema.py` (SQL-Text)

**Interfaces:**
- Consumes: `wer_fragt`, `verwalter(konto, org)`, `speicher.organisation(kurzname)`, `speicher.regel(org_id, "organization", org_id)`, `regeln.bereich_gueltig`.
- Produces:
  - `POST /v1/verwaltung/{org}/bereiche/{kennung}` und `DELETE /v1/verwaltung/{org}/bereiche/{kennung}`, beide mit Antwort 200 `{"bereiche": [...]}`. Beide sind idempotent: Doppeltes Eintragen und Entfernen von Fehlendem ergeben ebenfalls 200.
  - `Einstellungen.custom_schluessel: frozenset[str]` (Schlüssel-Kennungen) aus `ZUGANG_CUSTOM_SCHLUESSEL` (kommagetrennt, leer heißt keiner).
  - `Speicher.org_bereich_aufnehmen(org_id, kennung) -> list[str]` und `Speicher.org_bereich_entfernen(org_id, kennung) -> list[str]`. Beide ändern nur die Regel der Organisation, je in einer einzigen SQL-Anweisung (`array_append` mit `not (… = any(bereiche))` bzw. `array_remove`, `returning bereiche`). Es gibt kein Lesen und Zurückschreiben.

*Meine Festlegung:* Das Recht „Custom Spaces“ ist eine Liste von Schlüssel-Kennungen in der Einstellung `ZUGANG_CUSTOM_SCHLUESSEL` des Zugangsdienstes. Es gibt keine neue Spalte und keine Migration. Der Betreiber trägt dort den Schlüssel des Coding-Dienstes ein. Ein solcher Schlüssel darf diese beiden Wege für jede Marke rufen, wenn seine eigene Schlüssel-Regel nicht gesperrt ist.

- [ ] **Schritt 1: Tests schreiben:**
  - `test_admin_der_marke_traegt_ein` und `test_betreiber_traegt_ein`: Danach steht die Kennung in den Bereichen der Marke. Die Auskunft für ein Mitglied von `markeb` nennt sie.
  - `test_admin_der_ueber_mit_mitarbeit_traegt_ein`: Er geht über `verwalter`. Ist die Mitarbeit aus, ergibt es 403.
  - `test_custom_schluessel_traegt_in_jeder_marke_ein`.
  - `test_anderer_schluessel_403` und `test_gesperrter_custom_schluessel_403`.
  - `test_admin_von_acme_kann_markeb_nicht_aendern_403`.
  - `test_eingebaute_kennung_422` mit `sales` und `ideas`, außerdem `test_ungueltige_kennung_422` mit `custom-` plus 41 Zeichen und mit `Custom-x`.
  - `test_uebergeordnete_organisation_404` und `test_unbekannte_marke_404`.
  - `test_zweimal_eintragen_einmal_drin` und `test_entfernen_von_fehlendem_200`.
  - `test_entfernen_nimmt_nur_die_kennung` (die anderen Bereiche bleiben).
  - `test_ohne_anmeldung_401`.
  - In `test_schema.py`: das SQL der beiden Methoden als exakter Text, im Stil der vorhandenen Texttests.
- [ ] **Schritt 2: Laufen lassen, muss scheitern.**
- [ ] **Schritt 3: Einstellung, Speicher (Pg und Gedächtnis) und Wege umsetzen.**
  - Die Kennung muss `^custom-[a-z0-9-]+$` erfüllen, höchstens 40 Zeichen haben und `bereich_gueltig` bestehen.
  - Die Organisation muss `art == "marke"` sein.
  - Erlaubt sind ein Konto, für das `verwalter` gilt, oder ein `Schluessel`, dessen Kennung in `custom_schluessel` steht und dessen eigene Regel nicht gesperrt ist.
- [ ] **Schritt 4: `speicher_probe.py` um die zwei Methoden ergänzen.** Eintragen, doppelt eintragen, entfernen, an der Probe-Marke.
- [ ] **Schritt 5: Tests grün.** `spaces/zugang/tests` ganz.
- [ ] **Schritt 6: Commit** `feat(zugang): Custom Spaces in die Bereiche einer Marke eintragen`

### Task 5: Coding-Dienst übernimmt Custom Spaces für die aktive Marke

**Files:**
- Modify: `spaces/coding/dienst.py:683-696, 768-784, 860-871` (die Organisation aus dem Einlass bis `_custom_weg` durchreichen)
- Modify: `spaces/coding/custom_space.py` (`befoerdern`, `entfernen`, `_ablauf`, `_entfernen_ablauf`)
- Modify: `spaces/coding/custom_ablage.py` (Feld `org`, `fuer_app`, `fuer_gehirn`, `EIGENE_SCHLUESSEL`, Docstring)
- Create: `spaces/coding/zugang_bereiche.py` (Aufruf des Weges aus Aufgabe 4)
- Modify: `spaces/coding/BETRIEB.md` (neue Einstellungen)
- Test: `spaces/coding/tests/test_custom_marke.py` (neu), `spaces/coding/tests/test_zugang_bereiche.py` (neu)

**Interfaces:**
- Consumes: `organisation_der_anfrage` (Aufgabe 1), die Wege aus Aufgabe 4.
- Produces:
  - Die Einträge in `custom-spaces.json` tragen `org`. `fuer_app` liefert zusätzlich `"org": <kurzname>`, für Einträge ohne `org` den Wert `"vibemind"`. `fuer_gehirn` liefert `"org"` genauso.
  - `zugang_bereiche.aufnehmen(org: str, app_id: str) -> bool` und `zugang_bereiche.entfernen(org: str, app_id: str) -> bool`. `True` heißt: Der Zugangsdienst hat 200 geantwortet.
  - Neue Einstellung `CODING_ZUGANG_SCHLUESSEL_FILE`, ein Pfad zu einer Datei mit dem Schlüssel. Fehlt sie, gibt es keinen Aufruf, nur eine Zeile im Log, und der Eintrag bekommt `bereich_offen: true`.

- [ ] **Schritt 1: Tests schreiben:**
  - `test_uebernehmen_mit_kopf_markeb_setzt_org`.
  - `test_uebernehmen_ohne_kopf_setzt_vibemind`.
  - `test_neue_fassung_aus_anderer_marke_409`: Der Satz lautet „Dieser Space gehört einer anderen Marke.“, und der Eintrag bleibt unverändert.
  - `test_entfernen_aus_anderer_marke_404`.
  - `test_status_eines_fremden_space_404` (jeder lesende Custom-Weg der Seite).
  - `test_fremde_marke_ohne_erlaubnis_403`.
  - `test_fuer_app_und_gehirn_tragen_org`, auch für einen Eintrag ohne `org`, der `vibemind` ergibt.
  - `test_laufender_space_wird_eingetragen`: Der Ersatz des Zugangsdienstes sieht `POST …/markeb/bereiche/custom-leseliste`.
  - `test_entfernen_traegt_aus`.
  - `test_zugang_nicht_erreichbar_markiert_bereich_offen`: Der Space läuft trotzdem, und `bereich_offen` ist `true`.
  - `test_start_holt_offene_bereiche_nach`: Beim Start des Dienstes werden Einträge mit `bereich_offen` erneut gesendet. Bei Erfolg verschwindet das Feld.
  - `test_grenze_drei_bleibt_ueber_alle_marken`.
  - `test_zugang_bereiche` mit einem lokalen Ersatz-Server:
    - Der Kopf `Authorization: Bearer <schlüssel aus der Datei>` wird gesendet.
    - Es gibt keine Weiterleitung.
    - Nur eine lokale Adresse ist erlaubt, wie in `custom_gitea.py:84-110`.
    - Der Schlüssel steht nie im Log.
- [ ] **Schritt 2: Laufen lassen, muss scheitern.**
- [ ] **Schritt 3: Umsetzen.**
  - `zugang()` gibt zusätzlich die Organisation zurück. `None` aus der Hilfe wird zu 403.
  - `befoerdern(…, org)` schreibt `org` in den Eintrag und lehnt eine fremde `org` am vorhandenen Eintrag ab.
  - Eingetragen wird in `_ablauf`, sobald der Space läuft. Ausgetragen wird in `_entfernen_ablauf` vor `loeschen`.
  - Das Nachholen beim Start sitzt neben dem vorhandenen Aufräumen beim Start.
- [ ] **Schritt 4: `BETRIEB.md` ergänzen.**
  - Die Einstellung `CODING_ZUGANG_SCHLUESSEL_FILE`.
  - Der Hinweis, dass die Schlüssel-Kennung beim Zugangsdienst in `ZUGANG_CUSTOM_SCHLUESSEL` stehen muss.
  - Das Feld `org` in der Beschreibung des Eintrags.
- [ ] **Schritt 5: Tests grün.** `spaces/coding/tests` ganz.
- [ ] **Schritt 6: Commit** `feat(coding): Custom Spaces gehören der Marke, die sie übernimmt`

### Task 6: Gehirn spricht Custom Spaces nur für ihre Marke an

**Files:**
- Modify: `brain/the_brain/core/custom_spaces.py` (`CustomSpace`, `_eintrag`, `freie_spaces`)
- Modify: `brain/the_brain/web/routers/introspection.py:3942-4010` (`_custom_space_stufe`) und `:4175` (getippte Sätze mit `custom.`)
- Test: `brain/the_brain/tests/test_custom_spaces_marke.py` (neu)

**Interfaces:**
- Consumes: `org` in der Gehirn-Liste (Aufgabe 5).
- Produces:
  - `CustomSpace.org: str`. Ohne Feld ist der Wert `"vibemind"`. Ein Feld, das nicht `^[a-z][a-z0-9]{1,30}$` erfüllt, verwirft den Eintrag.
  - `freie_spaces(org: str)` liefert nur Spaces dieser Marke.
  - `organisation_der_anfrage(request) -> str | None` im Router liest den Kopf `X-VibeMind-Organisation`:
    - Fehlt er, ist das Ergebnis `"vibemind"`.
    - Ist er ungültig, ist das Ergebnis `None`, und dann gibt es keine Custom Spaces.

*Meine Festlegung:* Das Gehirn hat keinen Einlass, und die App schickt ihm den Kopf in 1a noch nicht, weil das Gehirn in Welle 3 drankommt. Bis dahin spricht das Gehirn nur Custom Spaces von `vibemind` an. Ein Space einer anderen Marke wird so nie aus einer Anfrage ohne Marke angesprochen.

- [ ] **Schritt 1: Tests schreiben:**
  - `test_eintrag_ohne_org_ist_vibemind`.
  - `test_eintrag_mit_ungueltiger_org_verworfen`.
  - `test_freie_spaces_filtert_nach_org`.
  - `test_anfrage_ohne_kopf_erreicht_nur_vibemind_spaces`.
  - `test_anfrage_mit_kopf_markeb_erreicht_markeb_space`.
  - `test_ungueltiger_kopf_keine_custom_spaces`.
  - `test_gegenbeispiele_fremder_marke_zaehlen_nicht` (die `karten`).
  - `test_getippter_custom_satz_fremder_marke_nicht_erkannt`.
- [ ] **Schritt 2: Laufen lassen, muss scheitern.** Aus `brain/the_brain` heraus, so wie die vorhandenen Custom-Space-Tests laufen. Die Schreibweise steht in deren Kopf oder in `conftest.py`.
- [ ] **Schritt 3: Umsetzen.**
- [ ] **Schritt 4: Tests grün.** Alle `test_custom_*` und `test_http_executor_zugang.py`.
- [ ] **Schritt 5: Commit** `feat(gehirn): Custom Spaces nur für ihre Marke`

### Task 7: App schickt die Marke an Abrechnung, Portfolio und Coding und zeigt Custom Spaces nur in ihrer Marke

**Files (voice, `electron-app/`):**
- Modify: `marken.js` (`MARKENFAEHIG = Object.freeze(['abrechnung', 'portfolio', 'projects'])`)
- Modify: `dashboard-manager.js:61-98` (`authFor` mit `marke`, die Coding-Seite beim Wechsel neu laden)
- Modify: `external-spaces.js` (`neuLadenMarkenfaehig`: `_places` und `_landing` der neu geladenen Ansichten leeren; `_allowed`/`closeDisallowed` mit Marke)
- Modify: `custom-spaces.js:~154-169` (Feld `org` lesen, Vorgabe `'vibemind'`, Muster wie der Kurzname)
- Modify: `zugang-bereiche.js` (`erlaubteExterne`, `verborgeneBereiche`: ein Custom Space nur mit `org === aktive Marke`; ohne aktive Marke gilt `vibemind`)
- Modify: `anmeldung-start.js` (`beiAenderung`: die Coding-Seite neu laden, die Marke an die Filter geben)
- Modify: `renderer/marke.js` (`hinweis`: `''` für Kennungen `custom-…`, denn sie folgen der Marke)
- Modify: `tests-electron/anmeldung-beweis.js` (Punkt 14)
- Test: `custom-spaces.test.js`, `zugang-bereiche.test.js`, `external-spaces.test.js`, `anmeldung-start.test.js`, `marken.test.js`, `marke-menue.test.js`, `dashboard-manager.test.js` (falls es sie gibt, sonst neu und in `test:unit` eintragen)

**Interfaces:**
- Consumes: `fuer_app` mit `org` (Aufgabe 5). Der Kopf wird von den Diensten aus den Aufgaben 2, 3 und 5 verstanden.
- Produces: `erlaubteExterne(env, erlaubt, marke)` und `verborgeneBereiche(env, erlaubt, alle, marke)`. `marke` ist der aktive Kurzname oder `''`.

- [ ] **Schritt 1: Tests schreiben:**
  - `MARKENFAEHIG` enthält genau die drei Kennungen.
  - `authFor` für `abrechnung`, `portfolio` und die Coding-Seite (`projects`) setzt den Kopf, sobald eine Marke aktiv ist.
  - Ein Custom Space mit `org: 'markeb'` ist auf `vibemind` verborgen und auf `markeb` sichtbar, ein Eintrag ohne `org` nur auf `vibemind`.
  - Ein Wechsel schließt eine offene Custom-Ansicht der alten Marke (`closeDisallowed`).
  - `neuLadenMarkenfaehig` leert `_places` der neu geladenen Ansichten.
  - Die Coding-Seite wird beim Wechsel neu geladen.
  - `hinweis(b, 'custom-leseliste') === ''`, `hinweis(b, 'abrechnung') === ''`.
  - Eine gültige `org` mit falscher Form (`'Marke B'`) lässt den Eintrag aus.
- [ ] **Schritt 2: Laufen lassen, muss scheitern.**
- [ ] **Schritt 3: Umsetzen.**
- [ ] **Schritt 4: Beweis Punkt 14 im isolierten Lauf.**
  - Eine Test-`custom-spaces.json` über `CUSTOM_SPACES_DATEI` im Profil des Beweises, mit `custom-probea` (`org` `vibemind`) und `custom-probeb` (`org` `markeb`).
  - Beide Kennungen stehen in der Vorschau des Zugangsdienstes in den Bereichen ihrer Marke. Die Vorschau in `spaces/zugang` bekommt sie dazu mit, falls nötig.
  - Auf `vibemind` ist nur `custom-probea` als Reiter da, auf `markeb` nur `custom-probeb`. Ein Bildschirmfoto je Zustand.
  - Bilder nach `<sitzungs-ablage>\welle1a-beweis\`, den Ordner vorher leeren.
- [ ] **Schritt 5: Unit-Tests und Beweis grün.** `npm run -s test:unit` ganz (vorher 1105), `npm run test:anmeldung-beweis` endet mit `BEWEIS OK`.
- [ ] **Schritt 6: Commit(s)** `feat(app): Marke an Abrechnung, Portfolio und Coding; Custom Spaces je Marke` und `test(app): Beweis Custom Spaces je Marke`

### Task 8: Ausroll-Liste für 1a

**Files:**
- Create: `docs/operations/2026-12-14-orga-marken-welle-1a-ausrollen.md`

- [ ] **Schritt 1: Liste schreiben.** Jeder Schritt hat: was, Befehl mit Platzhaltern und ohne Geheimnis auf der Befehlszeile, Prüfung, Rückweg und den Satz „Nur mit eigenem Ja des Betreibers“. Die Reihenfolge:
  1. Voraussetzung: Welle 0 ist ausgerollt (eigene Liste von Welle 0).
  2. Zugangsdienst neu. Seine Einstellung `ZUGANG_CUSTOM_SCHLUESSEL` bekommt die Kennung des Coding-Schlüssels. Die Kennung wird beim Ausrollen gelesen und nie ins Repo geschrieben.
  3. Abrechnung, Portfolio und Coding-Dienst neu, jeder mit `VIBEMIND_ZUGANG_UEBER=<kurzname-plattform>`. Jeder muss auf Stufe `melden` oder `scharf` stehen, sonst lehnt er Anfragen fremder Marken ab. Die Liste nennt die Prüfung der Stufe.
  4. Coding-Dienst mit `CODING_ZUGANG_SCHLUESSEL_FILE`.
  5. Gehirn neu (nur das Ausrollskript für brain-core).
  6. Erst danach die App. Zwischen Schritt 2 und Schritt 6 wird die App nicht neu gestartet.
  7. Prüfung mit einer zweiten Marke: In Abrechnung und Portfolio sind Daten getrennt. Ein Custom Space wird in `markeb` übernommen und ist nur dort sichtbar.
  - Dazu ein Abschnitt „Bekannte Grenzen“:
    - Echte Trennung gibt es erst mit `scharf`.
    - Das Gehirn spricht bis Welle 3 nur Custom Spaces von `vibemind` an.
    - Marketing folgt der Marke erst mit 1b.
- [ ] **Schritt 2: Commit** `docs(orga): Ausroll-Liste Welle 1a`
