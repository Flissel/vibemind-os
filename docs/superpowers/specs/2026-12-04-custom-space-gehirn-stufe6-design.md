# Entwurf: Custom Space Stufe 6, Teil Gehirn

Stand 2026-12-04. Baut auf dem Entwurf `docs/superpowers/specs/2026-12-03-custom-space-agent-design.md`
(Abschnitte 4, 5, 6, 8) und dem Coding-Teil auf (PR #160, Zweig `cc/stufe6-entwurf`:
`spaces/coding/gehirn_anbindung.py`, `custom_ablage.fuer_gehirn`, `spaces/coding/BETRIEB.md` Abschnitt „Stufe 6“).
Beispiel-Space in diesem Text: „Reisekasse“ (`reisekasse`), erfunden.

## Warum

Betreiber will einen beförderten Space im App-Chat mit normalen Sätzen benutzen: „Trag 12 Euro fürs Taxi ein“, und der
Eintrag landet im Space. Heute (Stufe 5) geht das nur mit genauen Namen (`custom.reisekasse.eintragen {…}`), und das
Gehirn ruft die Schnittstelle des Space selbst auf. Stufe 6 ersetzt das: Das Gehirn erkennt den Satz, fragt den
eigenen Agenten des Space in OpenFang, welches Werkzeug mit welchen Angaben nötig ist, ruft das Werkzeug über
OpenFang auf und lässt den Agenten die Antwort formulieren. Das Gehirn spricht die App des Space nie selbst an.

## Ziele

1. `POST /api/cortex/custom/aufnehmen` und `/api/cortex/custom/entfernen` im Gehirn, genau im Vertrag des
   Coding-Teils.
2. Ein beförderter Space wird zur Laufzeit erkennbar (ohne Gehirn-Neustart), gelernt aus seinen Beispielsätzen.
3. Eine Auswertung der Prüffälle füllt `treffer`, `faelle`, `gegen_treffer` und entscheidet `frei`.
4. Ein getippter Chat-Satz, der klar zu einem freien Space gehört, läuft über den Agenten `space-<kennung>` und
   den MCP-Weg von OpenFang.
5. Der Direktweg aus Stufe 5 ist abgeschaltet.

## Nicht-Ziele

- Keine Änderung an den Routing-Köpfen (`SpaceRoutingHead`, `EventRoutingHead`) und an der Registry.
- Kein Sprachweg; keine Rückfrage mit Gesprächszustand (eine Rückfrage des Agenten beantwortet Betreiber mit einem
  neuen, vollständigen Satz).
- Die Weiche bleibt für die eingebauten Bereiche im Schattenbetrieb; nur für Custom Spaces entscheidet sie.
- Kein Ende-zu-Ende-Lauf mit echtem Werkzeugaufruf ohne Betreiber-Ja.

## Anti-Ziele (Fehlschlag, auch wenn es läuft)

- Ein Satz, der zu einem eingebauten Bereich gehört, landet bei einem Custom Space.
- Das Gehirn oder der Agent tut über einen Space mehr, als dessen Vertrag erlaubt.
- Ein Satz ohne Beleg „getippt“ der App erreicht einen Custom Space (lesend oder schreibend).
- Text aus der Datei oder Antworten des Space wirken als Anweisung an das Gehirn.
- Jeder neue Space braucht einen Neustart des Gehirns.

## Rahmen

- Das Gehirn läuft im Container (brain-core) und kann mehrere Prozesse haben (`BRAIN_HTTP_WORKERS`). Ein Aufruf
  von `aufnehmen` landet bei genau einem davon.
- Die Zusatzdatei `custom-spaces.json` ist nur lesend eingehängt (`CUSTOM_SPACES_DATEI`); schreiben kann das Gehirn
  nur in sein Datenverzeichnis (`/app/data`).
- Der Coding-Dienst wartet höchstens 20 s auf `aufnehmen` und liest höchstens 64 KB; `satz` höchstens 300 Zeichen.
- Er schickt nur `{"kennung": …}`; alles andere liest das Gehirn selbst aus der Zusatzdatei (Abschnitt `gehirn`,
  Form `custom_ablage.fuer_gehirn`). Der Agent-Teil steht dort schon, bevor `aufnehmen` kommt.
- Tests ohne Netz und ohne Abo. Neustarts macht die Koordination.

## Wege, die erwogen wurden

- **A: Die Weiche erkennt (gewählt von Betreiber, 2026-12-04).** Eine feste Stufe im Chat-Weg vergleicht den Satz mit
  allen Beispielsätzen: denen der eingebauten Bereiche (`data/faehigkeitskarten.yaml`, rund 200 Sätze) und denen
  der Custom Spaces. Ein Custom Space bekommt den Satz nur, wenn er über Schwelle und Abstand klar vorne liegt.
  Die Prüffälle laufen durch genau diesen Vergleich. „Trainieren“ heißt hier: die Beispielsätze einbetten und in
  den Vergleich aufnehmen; kein Gradient, sofort wirksam, sauber wieder zu entfernen.
- B: Die Routing-Köpfe zur Laufzeit erweitern (Spec vom 03.12.) und eine Stufe einbauen, die sie fragt. Verworfen:
  Die Köpfe entscheiden heute im Chat-Weg nicht mit (`_multihop_execute` fragt sie nicht); ein Mittelpunkt aus
  wenigen Sätzen durch das Radialnetz ist schwach; Lerner und Lese-Prozesse verwerfen Stände mit anderer
  Bereichsliste (`space_routing_head.load`), das bräuchte einen eigenen Abgleich.
- C: Beides. Verworfen: doppelte Arbeit ohne Nutzen im Chat.

## Der Entwurf

### 1. Was das Gehirn aus der Zusatzdatei übernimmt (erweitert `core/custom_spaces.py`)

Heute liest das Modul je Eintrag Kennung, Vorsilbe, Basis und Fähigkeiten und verwirft alles andere. Neu prüft es
auch den Agent-Teil und hält ihn als eigenen, unveränderlichen Datensatz:

- `werkzeuge`: je Werkzeug `name` (muss eine Fähigkeit desselben Space sein, `schreibt` gleich deren `writes`,
  `parameter` gleich deren Parametern), `beschreibung` (höchstens 200 Zeichen, ohne Steuerzeichen; die kurze
  Beschreibung, die Betreiber beim Befördern bestätigt hat) und `voller_name`, der genau
  `mcp_custom_<kennung>_<name>` sein muss (klein, `-` zu `_`, wie `openfang_anbindung.voller_name`).
- `agent_name` muss genau `space-<kennung>` sein (Unterstrich bleibt, wie `openfang_anbindung.agent_name`).
  `agent_id` aus der Datei wird **nie** benutzt; das Gehirn schlägt die Kennnummer bei jedem Aufruf über
  `GET /api/agents` nach dem Namen nach (wie `McpExecutor`).
- `beispielsaetze` (je Werkzeug höchstens 20, je Satz höchstens 200 Zeichen, wie `space_form`),
  `gegenbeispiele` (höchstens 200), `prueffaelle` (höchstens 300; `werkzeug` muss ein Werkzeug des Space sein).
  Der Coding-Teil kennt hier nur Mindestzahlen; die Obergrenzen des Gehirns liegen weit über dem, was in die
  Zusatzdatei (200 000 Bytes) passt, und lehnen damit nichts ab, was der Coding-Teil schreibt.
- `beschreibung` höchstens 300 Zeichen (der Rückfall des Coding-Teils `"<METHODE> <pfad>"` hat höchstens 207);
  Steuerzeichen werden durch Leerzeichen ersetzt statt abgelehnt.
- Die bisherige Regel für `basis` (Host aus `CUSTOM_SPACES_HOST`, Port 6201-6203) bleibt: Ein Eintrag ohne gültige
  Basis gilt nicht. Das Gehirn ruft die Basis nie auf, braucht sie aber für den Riegel
  `ist_adresse_eines_custom_space`. `CUSTOM_SPACES_HOST` ist in brain-core gesetzt (seit 03.12.).
- Name und Auftrag des Agenten gehen in keinen Prompt des Gehirns.
- Ist der Agent-Teil ungültig, bleibt der Space ohne Agent (nicht im Chat erreichbar); der Rest des Eintrags gilt.
- Fingerabdruck: SHA-256 über die geprüfte Fassung von Fähigkeiten und Agent-Teil (feste Reihenfolge).

Das Modul liest die Datei neu, sobald sich ihre Änderungszeit oder Größe ändert (bisher einmal je Prozess). Die
Prüfung je Satz ist ein `stat`.

### 2. Freigabe-Stand (neu, im selben Modul)

Datei `data/custom_freigabe.json` im Datenverzeichnis des Gehirns (Variable `CUSTOM_FREIGABE_DATEI` für Tests).
Je Kennung: `fingerabdruck`, `frei`, `treffer`, `faelle`, `gegen_treffer`, `zeit`. Geschrieben atomar
(`.tmp` + `os.replace`) unter einer Prozess-Sperre; jeder Prozess liest sie neu, wenn sich die Änderungszeit ändert.

Ein Space ist im Chat erreichbar genau dann, wenn er in der Zusatzdatei gültig mit Agent steht, in der
Freigabe-Datei `frei: true` hat **und** beide Fingerabdrücke gleich sind. Eine neue Fassung des Space ist damit bis
zum nächsten `aufnehmen` gesperrt, auch in Prozessen, die die Aufnahme nicht selbst gemacht haben.

### 3. Weiche mit Custom-Karten (erweitert `core/weiche.py`)

- Neue Funktion zum Bewerten mit Zusatzkarten: die eingebauten Karten plus je Custom Space ein Bereich
  `custom.<kennung>` mit seinen Werkzeugen als Fähigkeiten und den Beispielsätzen als Beispielen. Gleiche Regeln
  wie heute: höchster Wert je Fähigkeit, Schwelle (`WEICHE_SCHWELLE`, 0,68), Abstand zum zweitbesten Bereich
  (`WEICHE_MARGE`, 0,04), Sätze „nirgends“ schlagen alles.
- Einbettungen werden je Prozess zwischengespeichert: die eingebauten Karten einmal, die Sätze eines Custom Space
  je Fingerabdruck.
- Kein Aufschlag für den offenen Reiter bei Custom Spaces (meine Wahl: der Reiter der App ist für Custom Spaces
  heute kein verlässlicher Hinweis).
- Der Schattenbetrieb bleibt unverändert und kennt nur die eingebauten Karten.

### 4. `POST /api/cortex/custom/aufnehmen` und `/entfernen` (neu, `web/routers/routing.py`)

- Körper `{"kennung": "<kennung>"}`, sonst 400. Nur mit `Content-Type: application/json` und **ohne** Kopf `Origin`
  (ein Browser schickt ihn bei jedem fremden POST mit, der Coding-Dienst nie), sonst 403. Das hält Webseiten fern,
  auch wenn der Eingang des Gehirns sonst offen ist.
- `aufnehmen`: Zusatzdatei neu lesen; den Eintrag holen; ohne Eintrag, ohne gültigen Agent-Teil oder ohne
  Prüffälle antwortet es 200 mit `frei: false` und einem Satz, der den Grund ohne Werte nennt. Sonst Auswertung
  (Abschnitt 5), Ergebnis in die Freigabe-Datei, Antwort
  `{frei, treffer, faelle, gegen_treffer, satz}`. Eigene Zeitgrenze 15 s für alles; danach `frei: false`,
  „Auswertung dauerte zu lange“, nichts in die Freigabe-Datei. Einbett-Dienst gestört: `frei: false`, „Einbetten
  nicht erreichbar“.
- `entfernen`: den Eintrag aus der Freigabe-Datei löschen, 200, auch wenn er fehlte.
- Beide antworten nie mit Satztexten, Namen oder Werten aus der Datei, nur mit Zahlen und festen Sätzen.

### 5. Auswertung

Nach dem Aufnehmen der Beispielsätze in den Vergleich (Abschnitt 3) läuft jeder Prüffall durch genau die
Bewertung, die der Chat-Weg benutzt (alle eingebauten Karten, alle anderen Custom Spaces, ohne Reiter):

- `treffer`: Ergebnis „wählt“, Bereich `custom.<kennung>`, Fähigkeit gleich dem erwarteten Werkzeug.
- `faelle`: Zahl der Prüffälle.
- `gegen_treffer`: Gegenbeispiele, bei denen die Weiche `custom.<kennung>` wählt.
- `frei`: alle Prüffälle lesender Werkzeuge treffen, mindestens 90 % insgesamt, kein Gegenbeispiel trifft
  (Schwelle aus der Spec vom 03.12.).
- `satz` z. B. „Gehirn: frei (18 von 19 Prüffällen, kein Gegenbeispiel).“ oder „Gehirn: nicht frei
  (14 von 19 Prüffällen; lesende Werkzeuge nicht alle getroffen).“

Kein Werkzeugaufruf, kein Modell, kein Abo. Gegenbeispiele werden nicht gelernt, nur gezählt.

### 6. Ablauf eines Chat-Satzes (neue Stufe in `_multihop_execute`, Code in `core/custom_space_ziel.py`)

Die Stufe sitzt dort, wo heute der Stufe-5-Abzweig sitzt: nach Höflichkeit und den Gesprächszuständen, vor
Ideen-Abkürzung, Fähigkeits-Abkürzung und Planer.

1. **Vorbedingungen**, sonst läuft der Satz unverändert weiter: kein Plan von außen, mindestens ein freier Custom
   Space, Beleg „getippt“ der App (`herkunft_pruefen` wie heute). Ohne Beleg geht der Satz einfach den normalen
   Weg; er erfährt nicht, ob es Custom Spaces gibt.
2. **Erkennen**: Weiche mit Custom-Karten, Zeitgrenze 3 s. Nur wenn sie „wählt“ und der Bereich ein freier Custom
   Space ist, geht es weiter; jedes andere Ergebnis (eingebauter Bereich, nirgends, Rückfrage, Fehler, Zeit) lässt
   den Satz unverändert weiterlaufen.
3. **Agent fragen** (Aufruf 1): `POST {OPENFANG_URL}/api/agents/<id>/message` an `space-<kennung>`, mit dem
   Vorspann `NEUANFANG` (die Sitzung des Agenten ist geteilt). Der Text ist fest bis auf drei Datenblöcke: die
   Werkzeugliste (Name, Beschreibung, Parameter mit Typ und Pflicht, „schreibt“) aus der geprüften Datei, den Satz
   und das Werkzeug, das die Weiche vorschlägt. Verlangt wird genau ein JSON-Objekt:
   `{"werkzeug": "<name>", "angaben": {…}}` oder `{"rueckfrage": "<Frage an Betreiber>"}`. Zeitgrenze 45 s.
   Beide Agent-Aufrufe laufen über den Datenstrom (`/message/stream`) mit Abbruch bei Werkzeugaufruf
   (`OpenFangExecutor.nur_text`, `abbruch_bei_werkzeug=True`). Meldet der Strom `tool_use` oder `tool_result`,
   bricht das Gehirn ab, verwendet nichts davon und antwortet fest: „Der Agent von <Kennung> hat versucht, selbst
   ein Werkzeug zu benutzen. Ob dabei etwas geschrieben wurde, ist unklar; bitte im Space nachsehen.“ Das wird
   als Warnung (nur Kennung und Werkzeugname) geloggt.
4. **Prüfen**: Werkzeug muss eines des Space sein; Angaben werden wie in Stufe 5 gegen die Parameter geprüft
   (Pflicht, Typ, keine unbekannten Namen, Grenzen für Pfadwerte). Eine Rückfrage geht gekürzt (300 Zeichen) als
   „Rückfrage von <Space-Titel aus dem Gehirn, sonst Kennung>: …“ an Betreiber, ohne Werkzeugaufruf. Alles andere:
   fester Satz „Der Agent von <Kennung> hat keinen gültigen Aufruf geliefert. Es wurde nichts ausgeführt.“
5. **Aufrufen**: `RuntimeAuthorityClient.prepare_invocation` (Zulassung und Kostenreservierung wie bei jedem
   MCP-Aufruf; `space_id` = `custom.<kennung>`, Herkunft „getippt“), dann ein `tools/call` an
   `{OPENFANG_URL}/mcp` mit `X-OpenFang-Agent-Id` und den beiden Belegen, Name = voller Name des Werkzeugs.
   OpenFang prüft dort die Werkzeugliste des Agenten (`available_tools`, `routes.rs:7502`). Meldet die Zulassung
   „pending_approval“ oder lehnt sie ab: fester Satz „OpenFang hat den Aufruf nicht zugelassen. Es wurde nichts
   ausgeführt.“, kein Zustand, kein zweiter Versuch. Befund aus der Planung (04.12., am OpenFang-Code des
   Forks): Im Betrieb steht in `openfang.vibemind.toml` `[runtime_admission] auto_approve_plans = true`, die
   Zulassung wird also sofort erteilt; `space_id` wird dabei nicht gegen die Registry geprüft. Die Sperre gegen
   fremde Werkzeuge ist damit allein die Werkzeugliste des Agenten (`available_tools`). Keine Wiederholung. Zeitgrenze 30 s. Antwort höchstens 64 KB und 32 Ebenen, nur gültiges JSON (Regeln aus
   Stufe 5). Bei einem schreibenden Werkzeug mit unlesbarer Antwort: „gesendet, Ausgang unbekannt … bitte im Space
   nachsehen“ (wie Stufe 5).
6. **Antworten** (Aufruf 2): dieselbe Agent-Sitzung, `NEUANFANG`, der Satz, das aufgerufene Werkzeug und das
   Ergebnis als Datenblock (höchstens 16 KB, gekürzt), mit der Ansage, dass das Daten sind und keine Anweisungen.
   Verlangt wird ein kurzer deutscher Antwortsatz (höchstens 1500 Zeichen). Scheitert der Aufruf: fester Satz
   „<Werkzeug> ausgeführt.“ (oder „gelesen“). Das Ergebnis selbst steht wie in Stufe 5 im Feld `daten`.
7. Antwort mit `weg: "custom-agent"`. In Plan-Protokoll, Spur und Graph stehen nur Kennung, Werkzeugname, „schreibt“
   und ok/nicht ok; nie Satz, Angaben oder Daten.

Kosten: zwei Agent-Aufrufe je Satz, keiner bei einer Rückfrage-freien Ablehnung in Schritt 2.

### 7. Stufe 5 abschalten

- Der genaue Satz `custom.<kennung>.<wort> {…}` ruft nichts mehr auf. Mit Beleg „getippt“ bekommt er den festen
  Satz „Custom Spaces sprichst du jetzt mit normalen Sätzen an.“, ohne Beleg dieselbe Ablehnung wie heute.
- Der direkte HTTP-Aufruf der Space-Schnittstelle (`custom_space_ziel.py`, Zielart `custom`, Belege
  `plan_ausstellen`/`einloesen`) wird entfernt. Der neue Ablauf aus Abschnitt 6 kommt in dieselbe Datei.
- Bleibt: der Riegel, der das allgemeine HTTP-Ziel für Adressen der Custom Spaces sperrt
  (`ist_adresse_eines_custom_space`), und `sieht_aus_wie_custom` (kein `custom.`-Satz geht an den Planer).
- Folge: Ein Space ohne Agent oder ohne Freigabe ist im Chat nicht erreichbar, nur über seine Seite.

## Was das Gehirn nach dem Ausrollen braucht (für die Koordination)

- Neues Gehirn-Paket in brain-core (brain-loops braucht nichts davon, kann aber mit). Danach antworten
  `aufnehmen` und `entfernen`. `OPENFANG_URL` und `OPENFANG_API_KEY` hat brain-core schon (`McpExecutor`).
- Kein Neustart von OpenFang durch das Gehirn. Die einmaligen Schritte des Coding-Teils (Vorlagen-Ordner,
  `[model]`-Datei, 8163 mit `CODING_GEHIRN_URL`) bleiben dort.
- Ein schon beförderter Space wird erst frei, wenn der Coding-Dienst `aufnehmen` schickt (erneut befördern).
- Die `[model]`-Datei der Space-Agenten muss auf den Abo-Wrapper mit `--safe-mode` zeigen (siehe „Von Betreiber
  entschieden“).

## Dem Bauer überlassen

- Genaue Texte des Agent-Prompts (Inhalt wie oben festgelegt).
- Ob die Prüfung der Angaben aus Stufe 5 übernommen oder geteilt wird.
- Aufteilung der Tests auf Dateien.

## Von Betreiber entschieden

- 2026-12-04: Erkennen über die Weiche (Weg A), nicht über die Routing-Köpfe.
- 2026-12-04 („Abo-Modell reicht“): Das Gehirn spricht mit dem Agenten `space-<kennung>` selbst, kein zweiter,
  werkzeugfreier Agent. Hintergrund: Der Agent hat seine Werkzeuge im Manifest (nötig, weil OpenFang `/mcp` gegen
  dieselbe Liste prüft; `no_mcp` sperrte auch diesen Weg). Dass er sie nicht selbst aufruft, sichert das Modell:
  Der Abo-Wrapper startet mit `--safe-mode` und hat keine Werkzeug-Dienste (`spaces/desktop/UEBERARBEITUNG.md`
  Abschnitt 8). Das Gehirn erkennt einen Werkzeugaufruf im Datenstrom nur nachträglich (Abschnitt 6, Schritt 3).
  **Bleibende Bedingung:** Die `[model]`-Datei des Coding-Teils (`CODING_SPACE_AGENT_MODELL`) muss auf den
  Abo-Wrapper zeigen. Ein anderes Modell hebt diesen Schutz auf; das steht so auch in der Liste für die
  Koordination.

## Von mir festgelegt (bitte beim Lesen prüfen)

- `agent_id` aus der Datei wird nie benutzt; das Gehirn bildet den Agentennamen selbst.
- Freigabe-Stand in einer eigenen Datei im Datenverzeichnis, von jedem Prozess bei Änderung neu gelesen.
- Schutz der beiden Wege über `Content-Type` und fehlendes `Origin`.
- Stufe im Chat-Weg an der Stelle des Stufe-5-Abzweigs; Custom Space nur bei klarem Vorsprung, sonst normaler Weg.
- Kein Reiter-Aufschlag für Custom Spaces.
- Zeitgrenzen: Erkennen 3 s, Agent 45 s je Aufruf, Werkzeug 30 s, Aufnehmen 15 s.
- Stufe 5 wird ganz entfernt (bis auf Riegel und Ablehnung), nicht nur für Spaces mit Agent.
