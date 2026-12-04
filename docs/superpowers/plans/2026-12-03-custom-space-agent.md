# Custom Space Stufe 6 (Coding-Teil): MCP-Werkzeuge und Agent - Bauplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ein Space-Auftrag der Coding Engine bringt seinen eigenen MCP-Server und eine Agenten-Beschreibung mit; die Abnahme prüft beides, das Befördern legt OpenFang-Integration und Agent an, meldet den Space dem Gehirn und nimmt beim Entfernen alles zurück.

**Architecture:** Die Engine bekommt für die Form `space` eine Aufgabe WERKZEUGE (`src/mcp.js` + `space.agent.json`, MCP unter `POST /mcp` der App selbst). `space_form` prüft die Agenten-Datei, `abnahme` ruft den MCP-Weg der laufenden App ab. Ein neues Modul `openfang_anbindung.py` schreibt die Integrations-Vorlage und legt Integration und Agent über die OpenFang-API an; ein kleines `gehirn_anbindung.py` stößt Aufnahme/Training/Evaluierung im Gehirn an. `custom_space._ablauf` und `_entfernen_ablauf` rufen beides über `Schritte`.

**Tech Stack:** Python 3 (stdlib, pytest), Node 20 (node:test, ohne npm-Pakete), OpenFang HTTP-API.

**Spec:** `docs/superpowers/specs/2026-12-03-custom-space-agent-design.md` (freigegeben 2026-12-03, mit Nachträgen aus der Planung: kein Schlüssel, MCP unter `/mcp` der App, eigener Vorlagen-Ordner).

## Global Constraints

- Arbeitsort: Worktree `C:\Users\User\ClaudeWork\coding-arbeit\w1`, Zweig `cc/stufe6-entwurf`; Code unter `spaces/coding/`.
- Öffentliches Repo: keine echten Namen, Adressen, Schlüssel, Maschinennamen; Beispiele erfinden (`notizen`, `100.64.0.10`).
- Werte aus `.env`/Config nie ausgeben, nur Namen. `OPENFANG_API_KEY` nur aus der Umgebung lesen, nie loggen.
- Kein Neustart von Gehirn, OpenFang, App, 8163 durch die Umsetzung. Kein Eingriff auf der VM.
- Nicht anfassen: `config/space_agent_registry.yml`, Submodul-Pin, `~/.openfang`, `config/agent_budget.yaml`, Freigabeliste, Abo-Wrapper.
- Kein Abo-Aufruf in Tests oder Umsetzung (Agent anlegen und Routing-Evaluierung rufen kein Modell auf).
- Tests einzeln je Datei, vorher `free`-Prüfung: mindestens 2,5 GB frei. Ports 5173/5432 nicht benutzen.
- Testbefehl-Form: `cd C:\Users\User\ClaudeWork\coding-arbeit\w1\spaces\coding; python -m pytest tests\<datei>.py -q` (PowerShell).
- Conventional commits, Ende `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; kein Push, nie `--no-verify`, nie bares `git stash`.
- Grenzen aus dem Entwurf: Antwort eines Werkzeugs höchstens 64 KB, Zeitgrenze je Aufruf 20 s; je Werkzeug ≥5 Beispielsätze, ≥5 Gegenbeispiele, ≥2 Prüffälle je Werkzeug.
- Werkzeugname = `<wort>` der Capability `custom.<kennung>.<wort>`; voller OpenFang-Name `mcp_custom_<kennung>_<wort>`; Integration `custom-<kennung>` (Bindestriche in der Kennung gibt es nicht, `_` bleibt).
- Agentenname `space-<kennung>`; Betreiber bestätigt die Agenten-Beschreibung mit dem Klick auf Befördern.

## Review Focus

- Die Agenten-Datei ändert sich zwischen Anzeige und Klick (neuer Lauf, Nachholen): befördert werden darf nur die Fassung, die Betreiber gesehen hat → 409 mit Satz (Task 7).
- OpenFang ist beim Befördern nicht erreichbar oder lehnt ab: der Space läuft trotzdem, Eintrag sagt „OpenFang: nicht angebunden“ mit Grund; Entfernen räumt nur, was angelegt wurde (Task 6).
- Eine neue Fassung mit anderen Werkzeugen: der alte Agent wird ersetzt, nicht doppelt angelegt; Integration wird neu verbunden (Task 6).
- Prüffälle sind wörtlich gleich Beispielsätzen (Evaluierung wäre geschönt) → Prüfer rot (Task 1).
- Ein Werkzeug antwortet mit mehr als 64 KB oder hängt länger als 20 s → Abnahme rot mit Satz, kein Hängen der Abnahme (Task 3).

---

### Task 1: Agenten-Datei in `space_form`

**Files:**
- Modify: `spaces/coding/space_form.py` (Konstanten oben, neue Funktionen nach `lesende_wege`)
- Test: `spaces/coding/tests/test_space_form.py`

**Interfaces:**
- Produces:
  - `AGENT_DATEI = "space.agent.json"`, `MCP_WEG = "/mcp"`, `MIN_BEISPIELE = 5`, `MIN_GEGEN = 5`, `MIN_PRUEF = 2`, `MAX_SATZ = 200`, `MAX_SAETZE_JE = 20`, `MAX_AUFTRAG = 400`, `MAX_NAME = 40`
  - `werkzeuge(vertrag: Dict[str, Any]) -> List[Dict[str, Any]]` - je Capability `{"name": <wort>, "beschreibung": str, "schreibt": bool, "methode": str, "pfad": str, "parameter": [...]}` in Vertragsreihenfolge (baut auf `faehigkeiten_normalisiert`).
  - `agent_lesen(ziel: Path) -> Tuple[Optional[Dict[str, Any]], List[str]]` - wie `vertrag_lesen`.
  - `agent_pruefen(daten: Any, vertrag: Dict[str, Any]) -> List[str]` - leer heißt gültig.
  - `agent_vorschau(daten: Dict[str, Any], vertrag: Dict[str, Any]) -> Dict[str, Any]` - `{"name", "auftrag", "werkzeuge": [{"name", "schreibt"}]}` für Seite und Ablage.
  - `agent_fingerabdruck(ziel: Path) -> Optional[str]` - sha256-Hex der Datei-Bytes, `None` wenn sie fehlt.

Form von `space.agent.json`:
```json
{"name": "Notizen", "auftrag": "…", "werkzeuge": ["liste", "anlegen"],
 "beispielsaetze": {"liste": ["…"], "anlegen": ["…"]},
 "gegenbeispiele": ["…"],
 "prueffaelle": [{"satz": "…", "werkzeug": "liste"}]}
```

- [ ] **Step 1: Failing tests schreiben** - `test_agent_pruefen_gueltig_leer`, `test_agent_pruefen_werkzeuge_muessen_vertrag_gleichen` (fehlendes und fremdes Werkzeug → je ein Grund mit dem Namen), `test_agent_pruefen_mindestzahlen` (4 Beispielsätze → Grund nennt `liste` und `5`; 4 Gegenbeispiele; 1 Prüffall für `anlegen`), `test_agent_pruefen_prueffall_nicht_gleich_beispielsatz` (Vergleich nach `strip().lower()`), `test_agent_pruefen_grenzen` (Satz 201 Zeichen, 21 Sätze je Werkzeug, Name 41, Auftrag 401, Nicht-String-Sätze), `test_agent_pruefen_gegenbeispiel_gleich_beispielsatz_rot`, `test_werkzeuge_aus_vertrag` (Name ist `<wort>`, `schreibt` gleich `writes`), `test_agent_vorschau_nur_name_auftrag_werkzeuge`, `test_agent_lesen_fehlt_und_kaputt` (Grund „space.agent.json fehlt“ bzw. „… ist kein gültiges JSON“), `test_agent_fingerabdruck`.
- [ ] **Step 2: Laufen lassen, erwartet FAIL** (`ImportError`/`AttributeError`).
- [ ] **Step 3: Implementieren** in `space_form.py` mit den Signaturen oben; Gründe deutsch, ein Satz je Fehler, wie `vertrag_pruefen`.
- [ ] **Step 4: Laufen lassen, erwartet PASS** (ganze Datei `tests\test_space_form.py`).
- [ ] **Step 5: Commit** `feat(coding): Agenten-Datei der Space-Form pruefen`

### Task 2: Engine-Aufgabe WERKZEUGE, Seite mit deckendem Hintergrund, TEST erweitert

**Files:**
- Modify: `spaces/coding/engine_aufgaben.py` (Block `if ist_space:` nach VERTRAG; UI-Text; TEST-Text)
- Test: `spaces/coding/tests/test_engine_aufgaben.py`

**Interfaces:**
- Consumes: `space_form.AGENT_DATEI`, `space_form.MCP_WEG`, `MIN_*` aus Task 1.
- Produces: Aufgabe mit Kennzeichen `"WERKZEUGE"`, Typ `"api_service"`, `output_files=["src/mcp.js", space_form.AGENT_DATEI]`, steht zwischen VERTRAG und TEST.

Der Aufgabentext legt fest (wörtlich prüfbar in den Tests):
- `src/mcp.js` exportiert `handleMcp(req, res, basis)`; `src/server.js` bekommt **nur** eine Zeile/einen Zweig: `POST /mcp` → `handleMcp`; sonst bleibt `server.js` unverändert. `GET /mcp` → 405.
- MCP als JSON-RPC 2.0 über HTTP, von Hand, ohne Paket: `initialize` (gibt die angefragte `protocolVersion` zurück, `capabilities: {tools: {}}`, `serverInfo`), `notifications/initialized` → 202 ohne Körper, `tools/list` → je Capability ein Werkzeug `name=<wort>`, `description`, `inputSchema` (`type: object`, `properties` aus `parameter`, `required` = Pflicht-Parameter), `tools/call` → ruft die eigene Schnittstelle über `http://127.0.0.1:<PORT>` mit Methode/Pfad/Parametern des Vertrags und antwortet `{content: [{type: "text", text: <JSON der App>}], isError: <Status >= 400>}`. Unbekanntes Werkzeug/Methode → JSON-RPC-Fehler `-32601`; Anfrage über 64 KB → 413; Antwort `application/json`.
- `space.agent.json` nach der Form aus Task 1 mit den Mindestzahlen; Werkzeugliste gleich den Wörtern des Vertrags; Prüffälle anders formuliert als die Beispielsätze; Sätze deutsch, wie ein Mensch es im Chat sagt.
- UI-Text (nur `ist_space`) bekommt: „Die Seite setzt auf `html` und `body` einen eigenen, deckenden dunklen Hintergrund (keine Transparenz) und helle Schrift.“
- TEST-Text (nur `ist_space`) bekommt: der Test ruft `POST /mcp` mit `initialize`, `tools/list` (Namen gleich den Vertragswörtern), `tools/call` je eines lesenden und eines schreibenden Werkzeugs und ein unbekanntes Werkzeug (Fehler `-32601`).

- [ ] **Step 1: Failing tests** - `test_space_hat_werkzeuge_zwischen_vertrag_und_test` (Reihenfolge der Kennzeichen), `test_werkzeuge_text_nennt_mcp_weg_und_methoden` (`"/mcp"`, `"tools/list"`, `"tools/call"`, `"-32601"`, `"space.agent.json"`, `"ohne Paket"`), `test_ohne_space_keine_werkzeuge`, `test_ui_text_space_deckender_hintergrund`, `test_test_text_space_prueft_mcp`.
- [ ] **Step 2: FAIL bestätigen.**
- [ ] **Step 3: Implementieren** mit `dazu("api_service", "WERKZEUGE", …, "api", "Die Werkzeuge des Space antworten über /mcp", output_files=[…])`; der Abschnitt `server.js` im TEST-Text bleibt für Nicht-Space-Aufträge gleich.
- [ ] **Step 4: PASS** (`tests\test_engine_aufgaben.py`).
- [ ] **Step 5: Commit** `feat(coding): Engine-Aufgabe WERKZEUGE fuer Space-Auftraege`

### Task 3: Abnahme prüft Agenten-Datei und MCP-Weg

**Files:**
- Create: `spaces/coding/space_mcp.py` (reine Hilfen ohne Netz: Anfragen bauen, Antworten prüfen)
- Modify: `spaces/coding/abnahme.py:266` (`app_abfragen` erweitern), `:393` (`space_form_pruefen`)
- Test: `spaces/coding/tests/test_space_mcp.py` (neu), `spaces/coding/tests/test_abnahme.py`

**Interfaces:**
- Consumes: Task 1 (`agent_lesen`, `agent_pruefen`, `werkzeuge`, `MCP_WEG`).
- Produces:
  - `space_mcp.anfragen(werkzeuge: List[Dict]) -> List[Dict]` - JSON-RPC-Körper in fester Reihenfolge: `initialize`, `tools/list`, dann `tools/call` je **lesendem** Werkzeug ohne Pflicht-Parameter (`arguments: {}`).
  - `space_mcp.antworten_pruefen(werkzeuge: List[Dict], antworten: List[Antwort]) -> List[str]` - `tools/list`-Namen gleich Vertragswörtern (fehlend/zusätzlich je ein Grund), `required` gleich Pflicht-Parametern, jeder Aufruf Status 200, `application/json`, ≤ 64 KB (`abnahme.MAX_ANTWORT`), `result.isError` false, kein `error`.
  - `abnahme.app_abfragen(ziel, wege, server="src/server.js", zeitgrenze_s=20, mcp: Sequence[Dict[str, Any]] = ()) -> Tuple[Optional[str], Dict[str, Antwort]]` - nach den GETs je Körper ein `POST /mcp` (Timeout 20 s je Aufruf); Antworten unter den Schlüsseln `"mcp:0"`, `"mcp:1"`, …; Zeitüberschreitung ergibt `Antwort(0, …)`.
  - `space_form_pruefen` hängt an: `agent_lesen` + `agent_pruefen` (rot ohne App-Start, wenn ungültig) und die MCP-Prüfung im selben App-Lauf.

Abweichung vom Entwurf (meine Wahl): Die Abnahme ruft nur lesende Werkzeuge auf; schreibende ruft der Node-Test des Projekts (Task 2) mit eigenem Datenordner auf. Die Abnahme startet die App lokal ohne Test-Datenbank der Sandbox.

- [ ] **Step 1: Failing tests** in `test_space_mcp.py`: `test_anfragen_reihenfolge_und_nur_lesende_ohne_pflicht`, `test_antworten_pruefen_gruen`, `test_antworten_pruefen_fehlendes_und_fremdes_werkzeug`, `test_antworten_pruefen_zu_gross` (65 KB), `test_antworten_pruefen_iserror_und_rpc_fehler`, `test_antworten_pruefen_zeitgrenze` (Status 0 → Grund nennt „20 s“). In `test_abnahme.py` mit der vorhandenen Node-Beispiel-App der Tests (eine kleine `src/mcp.js` im Testordner anlegen, wie die bestehenden App-Fixtures): `test_space_form_pruefen_mcp_gruen`, `test_space_form_pruefen_ohne_agent_datei_rot`, `test_space_form_pruefen_mcp_haengt_rot_ohne_haengen` (Werkzeug antwortet nie; Prüfung endet unter 60 s).
- [ ] **Step 2: FAIL bestätigen** (je Datei einzeln).
- [ ] **Step 3: Implementieren** (`app_abfragen`: bestehende Aufrufer unverändert, `mcp` als Schlüsselwort-Parameter).
- [ ] **Step 4: PASS** - `tests\test_space_mcp.py`, dann `tests\test_abnahme.py`.
- [ ] **Step 5: Commit** `feat(coding): Abnahme prueft Agenten-Datei und MCP-Weg der Space-App`

### Task 4: OpenFang-Anbindung

**Files:**
- Create: `spaces/coding/openfang_anbindung.py`
- Test: `spaces/coding/tests/test_openfang_anbindung.py`

**Interfaces:**
- Consumes: Umgebung `OPENFANG_URL` (nur `http://127.0.0.1[:Port]` oder `localhost`, Prüfung wie `spaces/auftragsbuch/deploy/openfang_aufruf.py:konfiguration`), `OPENFANG_API_KEY`, `CODING_OPENFANG_VORLAGEN` (Ordner der Integrations-Vorlagen, außerhalb des Repos), `CODING_SPACE_AGENT_MODELL` (Pfad einer TOML-Datei mit nur dem `[model]`-Block, liegt auf dem PC, schreibt die Koordination einmal).
- Produces:
  - `class AnbindungFehler(Exception)` - Satz ohne Werte aus der Umgebung.
  - `integration_id(kennung: str) -> str` → `"custom-<kennung>"`; `agent_name(kennung) -> str` → `"space-<kennung>"`; `voller_name(kennung, wort) -> str` → `"mcp_custom_<kennung>_<wort>"` (klein, `-`→`_`).
  - `vorlage_text(kennung: str, titel: str, url: str) -> str` - TOML: `id`, `name`, `description`, `category = "custom"`, `admission = "admitted"`, `[transport] type = "http"`, `url = "<url>"`; Werte TOML-sicher (nur erlaubte Zeichen, sonst `AnbindungFehler`).
  - `manifest_text(kennung: str, vorschau: Dict[str, Any], modell_toml: str) -> str` - `name`, `description` (= `auftrag`), `module = "builtin:chat"`, `tags = ["vibemind", "brain-routed", "space:custom.<kennung>"]`, `mcp_servers = ["custom-<kennung>"]`, `[model]` aus `modell_toml`, `[capabilities] tools = [<volle Namen>]`, `network = []`.
  - `anbinden(kennung: str, titel: str, url: str, vorschau: Dict[str, Any], senden: Optional[Callable] = None) -> Dict[str, Any]` → `{"integration": id, "agent": name, "agent_id": <Kennnummer>}`. Ablauf: Vorlage schreiben (atomar) → `POST /api/integrations/add {"id": …}` (409/„schon da“ → `POST /api/integrations/reload`) → vorhandenen Agenten gleichen Namens per `GET /api/agents` suchen und löschen → `POST /api/agents {"manifest_toml": …}` → Kennnummer aus der Antwort.
  - `abbinden(kennung: str, senden: Optional[Callable] = None) -> None` - Agent löschen (fehlt = gut), Integration entfernen (fehlt = gut), Vorlage löschen.
- Pfade der API vor dem Schreiben gegen OpenFangs `routes.rs` prüfen (Agenten-Liste, Agent löschen, Integration entfernen). Weicht ein Pfad ab: anhalten und melden, nicht raten.

- [ ] **Step 1: Failing tests** mit einem Fake-`senden(methode, pfad, koerper) -> (status, text)`: `test_namen`, `test_vorlage_text_admitted_http_url`, `test_vorlage_lehnt_anfuehrungszeichen_ab`, `test_manifest_volle_werkzeugnamen_und_server`, `test_anbinden_reihenfolge` (Liste der Aufrufe), `test_anbinden_ersetzt_alten_agenten`, `test_anbinden_integration_schon_da_laedt_neu`, `test_anbinden_401_fehler_ohne_schluessel_im_satz`, `test_abbinden_fehlendes_ist_gut`, `test_konfiguration_fehlt_nennt_nur_namen`, `test_url_nur_lokal`.
- [ ] **Step 2: FAIL bestätigen.**
- [ ] **Step 3: Implementieren** (stdlib `urllib`, Timeout 20 s, Kopfzeile `Authorization: Bearer <OPENFANG_API_KEY>`; nichts davon loggen).
- [ ] **Step 4: PASS** (`tests\test_openfang_anbindung.py`).
- [ ] **Step 5: Commit** `feat(coding): Integration und Agent eines Space in OpenFang anlegen und entfernen`

### Task 5: Gehirn anstoßen und Ablage erweitern

**Files:**
- Create: `spaces/coding/gehirn_anbindung.py`
- Modify: `spaces/coding/custom_ablage.py` (`fuer_gehirn`, `setzen`-Felder)
- Test: `spaces/coding/tests/test_gehirn_anbindung.py` (neu), `spaces/coding/tests/test_custom_ablage.py`

**Interfaces (Absprache mit dem Gehirn-Plan, dort genau so zu bauen):**
- `POST {CODING_GEHIRN_URL}/api/cortex/custom/aufnehmen` mit `{"kennung": "<k>"}` → `200 {"frei": bool, "treffer": int, "faelle": int, "gegen_treffer": int, "satz": str}`. Das Gehirn liest dazu den Eintrag aus `custom-spaces.json` (Abschnitt `gehirn`), nimmt den Space zur Laufzeit auf, trainiert die Beispielsätze und wertet die Prüffälle aus.
- `POST {CODING_GEHIRN_URL}/api/cortex/custom/entfernen` mit `{"kennung": "<k>"}` → `200`.
- Produces:
  - `gehirn_anbindung.aufnehmen(kennung: str, senden=None) -> Dict[str, Any]` - bei fehlender Umgebung, Netzfehler oder Nicht-200: `{"frei": False, "satz": "Gehirn nicht erreicht: <Grund ohne Werte>"}`, nie eine Ausnahme.
  - `gehirn_anbindung.entfernen(kennung: str, senden=None) -> Optional[str]` - Grund oder `None`.
  - `custom_ablage.fuer_gehirn` je Eintrag zusätzlich: `"agent": {"name", "agent_name", "agent_id", "werkzeuge": [{"name", "voller_name", "schreibt", "beschreibung", "parameter"}]}`, `"beispielsaetze"`, `"gegenbeispiele"`, `"prueffaelle"` - nur wenn der Eintrag `agent` hat; sonst wie heute. `MAX_BYTES` gilt weiter (zu groß → Space ohne Agent-Teil, wie heute beim Vertrag).
  - `custom_ablage.setzen` nimmt die Felder `agent`, `anbindung` (`{"openfang": "angebunden"|"nicht_angebunden", "satz"}`) und `gehirn_stand` (Antwort von `aufnehmen`) an.

- [ ] **Step 1: Failing tests** - `test_aufnehmen_ok`, `test_aufnehmen_ohne_umgebung_nicht_frei`, `test_aufnehmen_netzfehler_nicht_frei`, `test_entfernen_grund`; in `test_custom_ablage.py`: `test_fuer_gehirn_mit_agent_teil`, `test_fuer_gehirn_ohne_agent_wie_bisher`, `test_setzen_neue_felder`, `test_fuer_gehirn_keine_geheimnis_felder` (vorhandene Liste `GEHEIMNIS_FELDER` greift auch im Agent-Teil).
- [ ] **Step 2: FAIL bestätigen** (je Datei).
- [ ] **Step 3: Implementieren.**
- [ ] **Step 4: PASS** (je Datei).
- [ ] **Step 5: Commit** `feat(coding): Agent-Teil fuer das Gehirn und Anstoss von Aufnahme und Training`

### Task 6: Befördern und Entfernen erweitern

**Files:**
- Modify: `spaces/coding/custom_space.py` (`Schritte`, `_ablauf`, `_entfernen_ablauf`, neue Hilfe `_agent_fuer_gehirn`)
- Test: `spaces/coding/tests/test_custom_space.py`

**Interfaces:**
- Consumes: Task 1 (`agent_lesen`, `agent_pruefen`, `agent_vorschau`, `werkzeuge`), Task 4 (`anbinden`, `abbinden`, `AnbindungFehler`), Task 5 (`aufnehmen`, `entfernen`, neue Ablage-Felder).
- Produces:
  - `Schritte` bekommt `anbinden: Callable[[str, str, str, Dict], Dict]`, `abbinden: Callable[[str], Any]`, `gehirn_aufnehmen: Callable[[str], Dict]`, `gehirn_entfernen: Callable[[str], Optional[str]]` (Vorgaben aus Task 4/5).
  - `_agent_fuer_gehirn(stand: Path, kennung: str, vertrag_roh: Dict) -> Optional[Dict]` - wie `_vertrag_fuer_gehirn`: geprüft oder `None` (dann ohne Agent, Befördern läuft trotzdem).
- Ablauf in `_ablauf` nach `antwortet` und dem Setzen von `laeuft`:
  1. Agent-Teil vorhanden → `anbinden(kennung, titel, f"http://{adresse}:{port}/mcp", vorschau)`; Erfolg → `anbindung={"openfang": "angebunden"}`, `agent` mit `agent_id`; `AnbindungFehler`/jede Ausnahme → `anbindung={"openfang": "nicht_angebunden", "satz": <Grund>}`, Space bleibt `laeuft`.
  2. Nur wenn angebunden: `gehirn_aufnehmen(kennung)` → `gehirn_stand`.
- `_entfernen_ablauf`: vor `schritte.entfernen` zuerst `gehirn_entfernen`, dann `abbinden` (beide Fehler nur loggen und im Satz nennen; Container-Entfernen läuft trotzdem).
- Neue Fassung: `anbinden` ersetzt den Agenten (Task 4); scheitert die neue Fassung vor `starten`, bleibt die alte Anbindung unberührt.

- [ ] **Step 1: Failing tests** mit Fake-`Schritte`: `test_befoerdern_bindet_an_und_nimmt_ins_gehirn`, `test_befoerdern_openfang_fehlt_space_laeuft_mit_satz`, `test_befoerdern_ohne_agent_datei_ohne_anbindung`, `test_befoerdern_gehirn_nicht_erreicht_bleibt_laeuft`, `test_neue_fassung_ruft_anbinden_erneut`, `test_entfernen_reihenfolge_gehirn_agent_container`, `test_entfernen_abbinden_scheitert_container_weg`.
- [ ] **Step 2: FAIL bestätigen.**
- [ ] **Step 3: Implementieren.**
- [ ] **Step 4: PASS** - `tests\test_custom_space.py`, danach `tests\test_custom_ablage.py` erneut.
- [ ] **Step 5: Commit** `feat(coding): Befoerdern bindet den Space an OpenFang und das Gehirn an`

### Task 7: Seite zeigt die Agenten-Beschreibung, Befördern nur mit der gesehenen Fassung

**Files:**
- Modify: `spaces/coding/dienst.py` (Custom-Stand eines Auftrags; Route `/seite/custom/befoerdern`), `spaces/coding/custom_space.py` (`befoerdern(auftrag_id, *, agent_fingerabdruck: Optional[str] = None, …)`), `spaces/coding/seite/seite.js:848-861`, `spaces/coding/seite/seite.html` (nur falls ein Platz für die Vorschau nötig ist)
- Test: `spaces/coding/tests/test_dienst.py`, `spaces/coding/tests/test_custom_space.py`

**Interfaces:**
- Produces:
  - Der Custom-Stand eines Space-Auftrags enthält `agent_vorschau` (Task 1) und `agent_fingerabdruck`; dazu `anbindung` und `gehirn_stand` des Eintrags.
  - `POST /seite/custom/befoerdern {"auftrag", "agent_fingerabdruck"}`: Fingerabdruck fehlt bei vorhandener Agenten-Datei oder weicht ab → `409 {"satz": "Die Beschreibung des Agenten hat sich geändert. Bitte die Seite neu laden und noch einmal bestätigen."}`.
- Seite: Der Klick zeigt **immer** eine Bestätigung mit Name, Auftrag und Werkzeugen (schreibende mit „(schreibt)“); bei laufendem Space steht die bisherige Frage davor. Inhalte nur per `textContent`/`confirm`-Text, nie `innerHTML`. Nach dem Befördern zeigt die Seite `anbindung.satz` und „Gehirn: frei“ bzw. „Gehirn: nicht frei (<treffer>/<faelle>)“.

- [ ] **Step 1: Failing tests** - `test_custom_stand_hat_agent_vorschau_und_fingerabdruck`, `test_befoerdern_fingerabdruck_abweichend_409`, `test_befoerdern_fingerabdruck_fehlt_bei_agent_datei_409`, `test_befoerdern_ohne_agent_datei_ohne_fingerabdruck_ok`.
- [ ] **Step 2: FAIL bestätigen** (je Datei).
- [ ] **Step 3: Implementieren** (Dienst und `seite.js`).
- [ ] **Step 4: PASS** - `tests\test_dienst.py`, `tests\test_custom_space.py`; `seite.js` einmal mit `node --check spaces\coding\seite\seite.js`.
- [ ] **Step 5: Commit** `feat(coding): Agenten-Beschreibung vor dem Befoerdern bestaetigen`

### Task 8: Prüfer der Seite - deckender Hintergrund

**Files:**
- Modify: `spaces/coding/space_form.py:233` (`seite_pruefen`)
- Test: `spaces/coding/tests/test_space_form.py`

**Interfaces:**
- Produces: `seite_pruefen` meldet zusätzlich „Die Seite setzt keinen deckenden Hintergrund auf html oder body“, wenn in `public/index.html` (inkl. eingebettetem `<style>`) keine Regel für `html` oder `body` mit `background` oder `background-color` steht, deren Farbe deckend ist (`#rgb`, `#rrggbb`, `rgb(...)`, benannte Farbe außer `transparent`; `rgba`/`hsla` nur mit Alpha 1; `#rrggbbaa` nur mit `ff`). Ein Verlauf (`linear-gradient`) zählt nur zusammen mit einer deckenden `background-color`.

- [ ] **Step 1: Failing tests** - `test_seite_hintergrund_deckend_gruen`, `test_seite_ohne_hintergrund_rot`, `test_seite_hintergrund_transparent_rot`, `test_seite_hintergrund_rgba_halb_rot`, `test_seite_nur_verlauf_rot`.
- [ ] **Step 2: FAIL bestätigen.**
- [ ] **Step 3: Implementieren** (Regex über `<style>`-Blöcke und `style`-Attribute von `html`/`body`; kein CSS-Parser).
- [ ] **Step 4: PASS** (`tests\test_space_form.py`).
- [ ] **Step 5: Commit** `feat(coding): Pruefer verlangt deckenden Hintergrund der Space-Seite`

### Task 9: Betrieb dokumentieren und Gesamtlauf der Tests

**Files:**
- Modify: `spaces/coding/BETRIEB.md` (Abschnitt „Stufe 6: Agent und MCP“)

- [ ] **Step 1: BETRIEB.md ergänzen** - Umgebungsnamen (`OPENFANG_URL`, `OPENFANG_API_KEY`, `CODING_OPENFANG_VORLAGEN`, `CODING_SPACE_AGENT_MODELL`, `CODING_GEHIRN_URL`), nur Namen; einmalige Schritte der Koordination: Vorlagen-Ordner in `[extensions] template_dirs` eintragen + ein OpenFang-Neustart (Betreiber-Ja), `[model]`-Datei anlegen, 8163 mit den Namen neu starten; Ablauf beim Befördern/Entfernen; was „OpenFang: nicht angebunden“ und „Gehirn: nicht frei“ bedeuten.
- [ ] **Step 2: Alle berührten Testdateien einzeln laufen lassen** (`test_space_form`, `test_engine_aufgaben`, `test_space_mcp`, `test_abnahme`, `test_openfang_anbindung`, `test_gehirn_anbindung`, `test_custom_ablage`, `test_custom_space`, `test_dienst`), je mit RAM-Prüfung davor. Erwartet: alle PASS.
- [ ] **Step 3: Commit** `docs(coding): Betrieb von Stufe 6 (Agent und MCP)`

## Nach dem Plan (nicht Teil der Umsetzung, je mit eigenem Ja)

- Koordination: Merge, Vorlagen-Ordner + OpenFang-Neustart, `[model]`-Datei, 8163-Neustart mit den Umgebungsnamen.
- Gehirn-Sitzung: eigener Plan (Aufnahme zur Laufzeit, `/api/cortex/custom/aufnehmen|entfernen` genau wie in Task 5, Chat-Ablauf über den Agenten, Stufe-5-Direktweg abschalten).
- Hülle-Sitzung: eigener Plan (keine Kugel über der Custom-Space-Seite).
- Neuer Bau von „Belege und Kosten“ mit WERKZEUGE (Abo-Lauf, nur mit Betreiber-Zahl), dann Befördern und Abnahme live.
