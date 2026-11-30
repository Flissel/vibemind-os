# Project Space App-Tester: Bauplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Ziel:** Eine App aus dem Project Space wird nach der Abnahme von einem OpenClaw-Agenten bedient, Fehler
gehen in eine Reparaturschleife mit höchstens 3 Runden, am Ende kommt genau eine Meldung.

**Aufbau:**
- **Kopf:** OpenClaw, Agent `app-tester` in einem eigenen Container `coding-claw` auf der VM.
- **Hand:** ein MCP-Server `pruefhand`, portiert aus dem Playwright-Agenten der Engine. Er steuert per CDP
  den Chromium der Sandbox.
- **Schleife:** Sie läuft in der Aufsicht des Dienstes (`dienst.py`). Repariert wird über `vibe.zug`.

**Technik:** Python 3 (Standardbibliothek im Dienst), Playwright für Python (nur `connect_over_cdp`,
ohne Browser-Download), FastMCP, OpenClaw (schlankes Image wie `sales-claw`), Docker auf der VM,
pytest.

**Entwurf:** `docs/superpowers/specs/2026-11-30-project-space-app-tester-design.md` (freigegeben am 30.11.).

## Rahmen für alle Aufgaben

- **Schalter:** Ohne `CODING_AUTOTEST_AN` verhält sich alles wie heute: keine Schleife, kein Abo-Aufruf,
  kein neuer Container.
- **Nur auf der VM:** Autotest gibt es nur mit `CODING_VORSCHAU_VM`. Sonst steht auf der Seite und im
  Log „Autotest nur mit der Sandbox auf der VM“.
- **Feste Werte:**
  - höchstens 3 Reparaturen, also höchstens 4 Prüfungen, je Lauf;
  - 40 Werkzeugaufrufe und 10 Minuten je Testlauf;
  - 30 Minuten Warten auf die Sandbox;
  - `CODING_AUTOTEST_TAGESGRENZE` mit Vorgabe 10 Testläufe am Tag;
  - Speichergrenzen 1 GB für `coding-claw` und 256 MB für `pruefhand`.
- **Netz und Ports:**
  - Das interne Netz heißt `coding-pruefung`, CDP liegt auf Port 9222.
  - Das Gateway von `coding-claw` liegt an 127.0.0.1:18990 auf der VM und am PC. Die Ports 18766 und
    18896 am PC gehören anderen und werden nicht angefasst.
  - Es wird kein Port veröffentlicht außer dem Gateway an 127.0.0.1.
- **Öffentliche Repos:** keine Rechnernamen, Adressen, Schlüssel oder echten Titel. Beispiele werden
  erfunden. Werte aus `.env` werden nie ausgegeben, nur ihre Namen.
- **Variablen:** Der Gateway-Token heißt `CODING_CLAW_GATEWAY_TOKEN`. Der Abo-Token von `coding-claw`
  steht nirgends im Code: der Betreiber legt ihn per `openclaw models auth paste-token` ins Volumen
  (Nachtrag nach Review Task 3, so macht es auch sales-claw).
- **Tests:** einzeln je Datei, nach Messung des freien Speichers (mindestens 2,5 GB). Kein Test ruft
  das Abo, die VM oder Docker auf; alles wird mit Fakes geprüft.
- **Commits:** Conventional Commits mit `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Kein
  Push und kein `--no-verify`.
- **Engine:** Änderungen an der Engine laufen auf einem eigenen Zweig im Submodul. Den Pin verschiebt die
  Koordination.

## Planentscheidung: Zustände

Der Zustand eines Auftrags behält seine Wörter (`laeuft`, `fertig`, `fehlgeschlagen` …). Sonst
bräche jede Stelle, die `ENDZUSTAENDE` oder `FERTIG` prüft, zum Beispiel `vorschau.fuer_lauf`.

Die Wörter des Entwurfs stehen in einem neuen Feld `auftrag["pruefung"]["zustand"]`:
`wartet_auf_sandbox`, `in_pruefung`, `in_reparatur`, `fertig_zum_testen`, `gescheitert`,
`nicht_geprueft`.

`engine_huelle.auffrischen` rechnet daraus den Zustand: Solange die Prüfung läuft, heißt er
`laeuft`, bei `gescheitert` `fehlgeschlagen`, sonst bleibt er unverändert.

## Worauf die Durchsicht achten soll

1. **Der Betreiber benutzt die Live-Vorschau, während der Agent testet.** Erwartung: Der Test läuft
   weiter, und die Karte zeigt „Agent testet, bitte nicht klicken“. Der Test dazu gehört zu Aufgabe 6.
2. **Der Dienst wird mitten in einer Prüfung neu gestartet.** Erwartung: Die Prüfung steht beim Start
   nicht ewig auf `in_pruefung`. `verwaiste_schliessen` setzt sie auf `nicht_geprueft` und meldet einmal.
   Der Test dazu gehört zu Aufgabe 5.
3. **Der Agent gibt keinen oder einen kaputten Befund ab.** Erwartung: Es gilt `unvollständig`, also
   rot, mit Grund. Es wird nie stillschweigend grün. Der Test dazu gehört zu Aufgabe 4.
4. **Die App ruft fremde Adressen auf, oder der Agent will eine fremde Seite öffnen.** Erwartung:
   `oeffnen` lehnt ab, und der Befund nennt es. Der Test dazu gehört zu Aufgabe 2.
5. **Eine Reparatur ändert nichts, es gibt also keinen Commit.** Erwartung: Die Runde zählt trotzdem,
   und die Schleife endet spätestens nach Runde 3. Der Test dazu gehört zu Aufgabe 5.

---

### Task 0: Wegwerf-Versuch (kein Code im Repo, eigene Freigabe)

Diese Aufgabe startet erst mit dem Ja des Betreibers zu VM, Claim und Abo-Aufrufen in dieser Sitzung.
Ergebnis ist eine Notiz im Notizordner der Sitzungsgruppe: was ging, was nicht.

- [ ] **Sandbox starten:** In einer laufenden Sandbox auf der VM, mit einem fertigen Lauf, ein zweites
  Chromium mit CDP starten:
  `docker exec project-space-vorschau chromium --headless=new --remote-debugging-port=9222 http://127.0.0.1:3100 &`
- [ ] **Anhängen:** `pruefhand` aus Aufgabe 2 lokal in einem Wegwerf-Container mit
  `--network container:project-space-vorschau` anhängen. Dann `seite()`, `klicken()` und `screenshot()`
  von Hand aufrufen.
- [ ] **Agent testen:** Einen OpenClaw-Agenten mit diesen Werkzeugen auf die App ansetzen und einen
  Befund abgeben lassen. Höchstens 3 Abo-Aufrufe.
- [ ] **Entscheiden:** Kommt der Kopf mit der Hand zurecht? Wenn nein: anhalten und mit dem Betreiber
  sprechen, bevor Aufgabe 3 beginnt.
- [ ] **Aufräumen:** Wegwerf-Container entfernen, Claim schließen.

### Task 1: Sandbox-Image mit CDP (Engine-Zweig `cc/sandbox-cdp`)

**Dateien:**
- Ändern: `coding-engine/infra/docker/sandbox-entrypoint.sh`, an allen Stellen, an denen `chromium`
  startet (heute etwa die Zeilen 205, 239, 720 und 731).
- Ändern: `coding-engine/infra/docker/Dockerfile.sandbox`, dort `socat` in die vorhandene
  `apt-get install`-Liste aufnehmen.
- Test: `coding-engine/tests/infra/test_sandbox_cdp.py`

**Schnittstellen:**
- Erzeugt: Im Container lauscht CDP an `127.0.0.1:9222`, ein Weiterleiter an `0.0.0.0:9223`. Das gilt
  nur, wenn `ENABLE_CDP=true` gesetzt ist.

- [ ] **Schritt 1: Test schreiben**

```python
def test_jedes_chromium_bekommt_cdp():
    text = ENTRYPOINT.read_text()
    starts = [z for z in text.splitlines() if re.match(r"\s*chromium\b", z)]
    assert starts, "kein chromium-Start gefunden"
    # jede Startzeile nutzt die gemeinsame Variable statt eigener Flags
    assert all("$CDP_FLAGS" in z or "${CDP_FLAGS}" in z for z in starts)

def test_cdp_nur_mit_schalter_und_weiterleiter():
    text = ENTRYPOINT.read_text()
    assert 'if [ "$ENABLE_CDP" = "true" ]' in text
    assert "--remote-debugging-port=9222" in text
    assert "socat TCP-LISTEN:9223,fork,reuseaddr TCP:127.0.0.1:9222" in text

def test_socat_im_image():
    assert re.search(r"^\s+socat\s*\\?$", DOCKERFILE.read_text(), re.M)
```

- [ ] **Schritt 2:** Test laufen lassen. Erwartet: FAIL.
- [ ] **Schritt 3: Umsetzen**
  - Oben im Skript: `CDP_FLAGS=""`. Mit `ENABLE_CDP=true` wird daraus `--remote-debugging-port=9222`,
    und `socat … &` startet einmal.
  - Jede `chromium`-Zeile bekommt `$CDP_FLAGS`. Mehrzeilige Starts werden zu einer Zeile, oder die
    Variable kommt in die erste Zeile.
  - Ohne Schalter verhält sich das Skript wie heute.
- [ ] **Schritt 4:** Test laufen lassen. Erwartet: PASS.
- [ ] **Schritt 5:** `git -C coding-engine switch -c cc/sandbox-cdp`, Commit mit
  `feat(sandbox): CDP und Weiterleiter hinter ENABLE_CDP`. Pin nicht verschieben, Koordination
  informieren.

### Task 2: `pruefhand`, der Playwright-Agent als MCP-Server

**Dateien:**
- Anlegen: `spaces/coding/pruefhand/__init__.py`
- Anlegen: `spaces/coding/pruefhand/hand.py`. Die Logik wird aus
  `coding-engine/mcp_plugins/servers/grpc_host/agents/playwright_agent.py` übernommen; die Engine-Datei
  bleibt unverändert.
- Anlegen: `spaces/coding/pruefhand/server.py` mit FastMCP und den Werkzeugen.
- Anlegen: `spaces/coding/pruefhand/Dockerfile` und `requirements.txt` (`playwright`, `mcp`). Kein
  `playwright install`.
- Test: `spaces/coding/tests/test_pruefhand.py` mit einer nachgemachten Playwright-Seite, ohne Browser.

**Schnittstellen:**
- Erzeugt `class Hand`:
  - `Hand(cdp_url: str, ursprung: str, ablage: Path, grenze: int = 40, verbinden: Callable = …)`
  - Methoden, jeweils mit Rückgabe `dict`:

    | Methode | Aufgabe |
    |---|---|
    | `oeffnen(pfad: str)` | Pfad im Ursprung der App öffnen |
    | `klicken(selektor: str)` | klicken |
    | `tippen(selektor: str, text: str)` | Text eingeben |
    | `text(selektor: str)` | Text lesen |
    | `warten(selektor: str, s: float = 5)` | warten |
    | `screenshot()` | liefert `{"datei": "<name>.png"}` |
    | `konsole()` | Konsolenmeldungen seit dem letzten Aufruf |
    | `netz()` | fehlgeschlagene Anfragen seit dem letzten Aufruf |
    | `seite()` | Adresse, Titel, gekürzter Text |
    | `befund_abgeben(befund: dict)` | Befund speichern |

  - Jede Methode zählt einen Aufruf. Ab dem 41. kommt `{"fehler": "grenze_erreicht"}`.
  - `befund_abgeben` prüft die Form aus dem Entwurf, Abschnitt 3, und schreibt `ablage/befund.json`.
- Erzeugt: Der Server liest `PRUEFHAND_CDP` (Vorgabe `http://project-space-vorschau:9223`),
  `PRUEFHAND_URSPRUNG` (Vorgabe `http://project-space-vorschau:3100`) und `PRUEFHAND_ABLAGE` (Vorgabe
  `/pruefung`). Er lauscht per HTTP auf Port 8790, nur im Netz `coding-pruefung`.

- [ ] **Schritt 1: Tests schreiben**

```python
def test_oeffnen_nur_im_ursprung(hand):
    assert hand.oeffnen("/login")["ok"] is True
    assert hand.oeffnen("http://fremd.example/")["fehler"] == "fremder_ursprung"
    assert hand.oeffnen("//fremd.example/x")["fehler"] == "fremder_ursprung"

def test_grenze_nach_40_aufrufen(hand):
    for _ in range(40):
        hand.seite()
    assert hand.seite() == {"fehler": "grenze_erreicht"}

def test_konsole_und_netz_nur_seit_letztem_aufruf(hand, seite):
    seite.konsole_melden("error", "TypeError: x is undefined")
    assert hand.konsole() == ["error: TypeError: x is undefined"]
    assert hand.konsole() == []
    seite.antwort_melden("http://project-space-vorschau:3100/api/todo", 500)
    assert hand.netz() == ["500 /api/todo"]

def test_befund_wird_gespeichert_und_geprueft(hand, tmp_path):
    gut = {"funktionen": [{"name": "Anlegen", "ergebnis": "bestanden", "schritte": ["klick"],
                           "screenshot": "1.png", "fehler": ""}], "konsole": [], "netz": [], "gesamt": "gruen"}
    assert hand.befund_abgeben(gut)["ok"] is True
    assert json.loads((tmp_path / "befund.json").read_text())["gesamt"] == "gruen"
    assert hand.befund_abgeben({"gesamt": "gruen"})["fehler"] == "befund_unvollstaendig"

def test_bestanden_ohne_beleg_ist_ungueltig(hand):
    ohne = {"funktionen": [{"name": "A", "ergebnis": "bestanden", "schritte": [], "screenshot": "",
                            "fehler": ""}], "konsole": [], "netz": [], "gesamt": "gruen"}
    assert hand.befund_abgeben(ohne)["fehler"] == "bestanden_ohne_beleg"

def test_kein_evaluate_werkzeug():
    from spaces.coding.pruefhand import server
    assert "evaluate" not in server.WERKZEUGE
    assert set(server.WERKZEUGE) == {"oeffnen", "klicken", "tippen", "text", "warten", "screenshot",
                                     "konsole", "netz", "seite", "befund_abgeben"}
```

- [ ] **Schritt 2:** `python -m pytest spaces/coding/tests/test_pruefhand.py -q`. Erwartet: FAIL, weil
  das Modul fehlt.
- [ ] **Schritt 3:** `Hand` umsetzen.
  - Ursprung prüfen mit `urllib.parse`: gleiches Schema, gleicher Host, gleicher Port.
  - Verbinden über `verbinden(cdp_url)`, Vorgabe `sync_playwright().start().chromium.connect_over_cdp`.
    Genommen wird die erste Seite des ersten Kontexts.
  - Konsole und Netz über `page.on("console")` und `page.on("response")` (Status ≥ 400) sowie
    `requestfailed` puffern.
  - Screenshots werden fortlaufend nummeriert in `ablage` gespeichert.
- [ ] **Schritt 4:** `server.py` umsetzen: `WERKZEUGE` als Tupel der Namen, jedes Werkzeug ruft die
  gleichnamige Methode der `Hand` auf.
- [ ] **Schritt 5:** Tests laufen lassen. Erwartet: PASS.
- [ ] **Schritt 6:** Commit `feat(coding): pruefhand – Playwright-Agent als MCP-Server`.

### Task 3: `coding-claw` mit Agent `app-tester` und Netz

**Dateien:**
- Anlegen: `spaces/coding/claw/docker-compose.yml` mit den Diensten `coding-claw` und `pruefhand` und
  dem externen Netz `coding-pruefung`.
- Anlegen: `spaces/coding/claw/config/openclaw.json` nach dem Muster
  `spaces/sales-claw/config/openclaw.json`.
- Anlegen: `spaces/coding/claw/deploy/netz-anlegen.sh` mit
  `docker network create --internal coding-pruefung`; das Skript ist idempotent.
- Anlegen: `spaces/coding/claw/README.md` mit Betrieb, Variablennamen und dem Hinweis auf den eigenen
  Token.
- Ändern: `spaces/coding/vorschau.py`. Nach dem Start der Sandbox auf der VM, nur mit Autotest an:
  - zusätzlich `-e ENABLE_CDP=true` in `befehl_vm`;
  - dann `docker network connect coding-pruefung project-space-vorschau`.
- Ändern: `spaces/coding/vorschau.py`, `_weiterleitungen()`. Mit Autotest an kommt eine dritte
  Weiterleitung `127.0.0.1:18990:127.0.0.1:18990` hinzu.
- Test: `spaces/coding/tests/test_claw_config.py` und Ergänzungen in `tests/test_vorschau.py`.

**Schnittstellen:**
- Erzeugt: Gateway an 127.0.0.1:18990, `POST /v1/chat/completions`, `model: "openclaw/app-tester"`.
- Erzeugt: Volume `project-space-pruefung`, in `pruefhand` unter `/pruefung` eingehängt.
- Erzeugt: `vorschau.autotest_an() -> bool`. Wahr, wenn `CODING_AUTOTEST_AN` gesetzt ist und
  `auf_vm()` gilt.

- [ ] **Schritt 1: Tests schreiben**

```python
def test_app_tester_darf_nur_pruefhand():
    cfg = json.loads(CONFIG.read_text())
    agent = next(a for a in cfg["agents"]["list"] if a["id"] == "app-tester")
    assert agent["tools"]["deny"] == ["*"] and agent["tools"]["allow"] == ["mcp:pruefhand"]
    assert "fallbacks" not in agent.get("model", {}) or agent["model"]["fallbacks"] == []

def test_gateway_nur_loopback_und_speichergrenzen():
    compose = yaml.safe_load(COMPOSE.read_text())
    claw, hand = compose["services"]["coding-claw"], compose["services"]["pruefhand"]
    assert claw["ports"] == ["127.0.0.1:18990:18990"] and "ports" not in hand
    assert claw["mem_limit"] == "1g" and hand["mem_limit"] == "256m"
    assert compose["networks"]["coding-pruefung"]["external"] is True

def test_keine_werte_im_repo():
    text = COMPOSE.read_text() + CONFIG.read_text()
    assert "${CODING_CLAW_ABO_TOKEN}" in text or "CODING_CLAW_ABO_TOKEN" in text
    assert not re.search(r"sk-ant-|\b\d{1,3}(\.\d{1,3}){3}\b", text)

# test_vorschau.py
def test_vm_mit_autotest_bekommt_cdp_netz_und_gateway_tunnel(monkeypatch): ...
    # befehl_vm enthält "ENABLE_CDP=true" nur mit CODING_AUTOTEST_AN;
    # _weiterleitungen() hat dann 3 Einträge, der dritte endet auf ":127.0.0.1:18990";
    # ohne Schalter bleibt alles wie heute (2 Einträge, kein ENABLE_CDP).
```

- [ ] **Schritt 2:** Tests laufen lassen. Erwartet: FAIL.
- [ ] **Schritt 3:** Dateien anlegen und `vorschau.py` ergänzen.
  - Das Netz wird mit `docker network connect` verbunden, nicht mit `--network` beim Anlegen. Ein
    internes Netz kann keine Ports veröffentlichen, und die Sandbox braucht 6090 und 6091 auf ihrem
    normalen Netz.
- [ ] **Schritt 4:** Tests laufen lassen. Erwartet: PASS. Danach `test_vorschau.py` ganz laufen lassen.
- [ ] **Schritt 5:** Commit `feat(coding): coding-claw mit app-tester und Pruefnetz`. Ausrollen auf
  der VM ist nicht Teil dieser Aufgabe; es braucht Claim und Ja des Betreibers.

### Task 4: `pruefung.py`, ein Testlauf und der Fehlerbericht

**Dateien:**
- Anlegen: `spaces/coding/pruefung.py`
- Test: `spaces/coding/tests/test_pruefung.py`

**Schnittstellen:**
- Verbraucht: Gateway aus Aufgabe 3, Volume `project-space-pruefung` und `vorschau._docker`.
- Erzeugt:
  - `GRENZE_S = 600`, `RUNDEN_MAX = 3`, `WARTEN_S = 1800`
  - `tagesgrenze() -> int` liest `CODING_AUTOTEST_TAGESGRENZE`, Vorgabe 10.
  - `testen(auftrag: dict, runde: int, rote: list[str], rufen: Callable = _gateway,
    holen: Callable = _befund_holen) -> dict`. Liefert einen Befund in der Form aus dem Entwurf. Fehlt
    der Befund oder ist er kaputt, kommt `{"gesamt": "rot", "unvollstaendig": True, "grund": "…"}`.
  - `_gateway(nachricht: str, sitzung: str) -> None`: Agent-Prüfung über `GET /v1/models`, fehlt
    `openclaw/app-tester`, kommt `PruefFehler`. Dann `POST`, ohne `tool_choice`, Header
    `x-openclaw-session-key: agent:app-tester:<sitzung>`, Zeitgrenze `GRENZE_S`.
  - `_befund_holen(auftrag: dict, runde: int) -> dict | None`: `docker cp` aus dem Volume nach
    `<projektordner>/pruefung/runde-<n>/`. Danach wird `befund.json` im Volume gelöscht.
  - `fehlerbericht(urteil: dict | None, befund: dict | None) -> str`, höchstens 4000 Zeichen, damit er
    unter `vibe.SATZ_MAX` bleibt.
  - `class PruefFehler(Exception)`

- [ ] **Schritt 1: Tests schreiben**

```python
def test_kein_befund_ist_rot():
    b = pruefung.testen(AUFTRAG, 1, [], rufen=lambda n, s: None, holen=lambda a, r: None)
    assert b["gesamt"] == "rot" and b["unvollstaendig"] is True

def test_kaputter_befund_ist_rot():
    b = pruefung.testen(AUFTRAG, 1, [], rufen=lambda n, s: None, holen=lambda a, r: {"gesamt": "gruen"})
    assert b["gesamt"] == "rot" and "unvollständig" in b["grund"]

def test_nachricht_nennt_auftrag_pakete_und_rote():
    gesehen = []
    pruefung.testen(AUFTRAG, 2, ["Anlegen"], rufen=lambda n, s: gesehen.append((n, s)),
                    holen=lambda a, r: GRUENER_BEFUND)
    text, sitzung = gesehen[0]
    assert AUFTRAG["titel"] in text and "Anlegen" in text and sitzung == "c-test-0001-r2"

def test_fehlerbericht_nur_belegtes_und_kurz():
    urteil = {"zustand": "fehlgeschlagen", "gruende": ["npm test endet mit 1"]}
    bericht = pruefung.fehlerbericht(urteil, ROTER_BEFUND)
    assert "npm test endet mit 1" in bericht and "TypeError" in bericht
    assert len(pruefung.fehlerbericht(urteil, RIESIGER_BEFUND)) <= 4000

def test_gateway_ohne_agent_ruft_nicht(monkeypatch):
    # GET /v1/models liefert nur "openclaw/main" -> PruefFehler, kein POST
```

- [ ] **Schritt 2:** Tests laufen lassen. Erwartet: FAIL.
- [ ] **Schritt 3:** Umsetzen.
  - HTTP mit `urllib.request` an `http://127.0.0.1:18990`.
  - Der Token kommt aus `CODING_CLAW_GATEWAY_TOKEN`, nur gelesen und nie geloggt.
- [ ] **Schritt 4:** Tests laufen lassen. Erwartet: PASS.
- [ ] **Schritt 5:** Commit `feat(coding): Testlauf des app-tester und Fehlerbericht`.

### Task 5: Schleife in der Aufsicht

**Dateien:**
- Ändern: `spaces/coding/dienst.py`, Klasse `Aufsicht`. Neuer Parameter
  `pruefschleife: Optional[Callable[[str, Dict[str, Any]], None]] = None`. `_abnehmen` ruft ihn nach
  `abnahme_eintragen` auf, statt `self._vorschau`, wenn `vorschau.autotest_an()` gilt.
- Anlegen: `spaces/coding/pruefschleife.py`
- Ändern: `spaces/coding/pipeline.py`, neu `pruefung_eintragen(auftrag_id: str, pruefung: dict) -> dict`.
- Ändern: `spaces/coding/engine_huelle.py`, `auffrischen`, Zustand aus `pruefung` wie in der
  Planentscheidung oben.
- Ändern: `spaces/coding/vibe.py`, `zug(...)` bekommt `aus_schleife: bool = False`. Damit gilt der
  Schalter `an()` als erfüllt. Die Tagesgrenze und `_aufruf_buchen` gelten weiter.
- Test: `spaces/coding/tests/test_pruefschleife.py` sowie Ergänzungen in `test_vibe.py` und
  `test_dienst.py`.

**Schnittstellen:**
- Verbraucht: `pruefung.testen`, `pruefung.fehlerbericht`, `vibe.zug`, `vorschau.starten`,
  `vorschau.spiegeln`, `vorschau.lage`, `vorschau.vm_speicher_gb` und `pipeline.Melder`.
- Erzeugt:
  - `ausfuehren(auftrag_id: str, urteil: dict, *, testen=…, reparieren=…, sandbox=…, melden=…,
    uhr=time.monotonic, schlafen=time.sleep) -> dict`
  - Das letzte `pruefung`-Feld sieht so aus:
    `{"zustand", "runde", "runden": [{"runde", "abnahme", "befund_verweis", "commit", "rote"}], "satz"}`.
  - Gemeldet wird genau einmal, mit dem Ereignis
    `{"space": "coding", "auftrag", "stufe": "pruefung", "zustand", "runden", "offen": [≤5], "ergebnis_verweis"}`.

**Ablauf:** Vorbedingungen werden geprüft, bevor getestet wird.
- **Infrastrukturfehler:** Ist `urteil["zustand"]` gleich `kaputt` oder ist der Lauf schon vor der
  Abnahme gescheitert: `gescheitert`, keine Runde, melden.
- **Tagesgrenze:** Ist `tagesgrenze()` für heute erreicht: `gescheitert` mit Satz „Grenze erreicht“,
  melden.
- **Je Runde:**
  1. Auf die Sandbox warten. Frei heißt: Sie läuft nicht, oder ihr Label nennt diesen Auftrag. Dazu
     braucht die VM genug Speicher. Nach `WARTEN_S`: `nicht_geprueft`, melden.
  2. Sandbox auf diesen Auftrag setzen, `in_pruefung`. Bei einem Urteil `fehlgeschlagen` wird nicht
     getestet; es zählt direkt als rot.
  3. Ist alles grün: `fertig_zum_testen`, melden.
  4. Sind schon 3 Reparaturen gemacht: `gescheitert`, melden.
  5. Sonst `in_reparatur`: `vibe.zug(id, fehlerbericht, aufrufer, aus_schleife=True)`, Ordner
     spiegeln, Abnahme neu ausführen (`abnahme_modul.abnehmen`), dann Runde +1.

**Neustart:** `Aufsicht.verwaiste_schliessen` setzt eine `pruefung` in `in_pruefung`, `in_reparatur`
oder `wartet_auf_sandbox` auf `nicht_geprueft` und meldet einmal.

- [ ] **Schritt 1: Tests schreiben**

```python
def test_gruen_in_runde_1_meldet_einmal_fertig_zum_testen(fakes):
    r = pruefschleife.ausfuehren(ID, GRUENES_URTEIL, **fakes(befunde=[GRUEN]))
    assert r["zustand"] == "fertig_zum_testen" and r["runde"] == 1
    assert fakes.gemeldet == [{"zustand": "fertig_zum_testen", "runden": 1, **ANY_REST}]
    assert fakes.reparaturen == []

def test_viermal_rot_endet_nach_drei_reparaturen(fakes):
    f = fakes(befunde=[ROT] * 5)
    r = pruefschleife.ausfuehren(ID, GRUENES_URTEIL, **f)
    assert r["zustand"] == "gescheitert" and len(f.reparaturen) == 3 and f.tests == 4
    assert r["runde"] == 4 and len(f.gemeldet) == 1

def test_reparatur_ohne_commit_zaehlt_trotzdem(fakes):
    f = fakes(befunde=[ROT] * 5, commits=[None, None, None])
    assert pruefschleife.ausfuehren(ID, GRUENES_URTEIL, **f)["zustand"] == "gescheitert"
    assert len(f.reparaturen) == 3

def test_rote_abnahme_wird_repariert_ohne_test(fakes):
    f = fakes(befunde=[GRUEN], abnahmen=[GRUENES_URTEIL])
    r = pruefschleife.ausfuehren(ID, ROTES_URTEIL, **f)
    assert f.reparaturen[0].startswith("Abnahme") and r["zustand"] == "fertig_zum_testen"

def test_kaputt_wird_nicht_repariert(fakes):
    f = fakes()
    assert pruefschleife.ausfuehren(ID, KAPUTTES_URTEIL, **f)["zustand"] == "gescheitert"
    assert f.reparaturen == [] and f.tests == 0

def test_sandbox_belegt_wartet_und_gibt_nach_30_min_auf(fakes):
    f = fakes(sandbox_frei=False)  # uhr springt je schlafen() um 60 s
    assert pruefschleife.ausfuehren(ID, GRUENES_URTEIL, **f)["zustand"] == "nicht_geprueft"
    assert f.tests == 0 and len(f.gemeldet) == 1

def test_tagesgrenze_erreicht(fakes, monkeypatch):
    monkeypatch.setenv("CODING_AUTOTEST_TAGESGRENZE", "0")
    assert pruefschleife.ausfuehren(ID, GRUENES_URTEIL, **fakes())["satz"].startswith("Grenze erreicht")

# test_dienst.py
def test_neustart_schliesst_haengende_pruefung_und_meldet_einmal(...): ...
def test_ohne_autotest_bleibt_abnahme_wie_heute(...): ...  # _vorschau wird gerufen, pruefschleife nicht

# test_vibe.py
def test_zug_aus_schleife_braucht_vibe_schalter_nicht_aber_tagesgrenze(...): ...
```

Zählweise nach dem Entwurf („höchstens 3 Reparaturrunden“): `runde` zählt die Prüfdurchgänge.
Runde 1 ist die erste Prüfung, nach jeder Reparatur folgt die nächste. Es gibt also höchstens 4
Prüfungen und 3 Reparaturen. Die Seite zeigt „Reparatur n von 3“.

- [ ] **Schritt 2:** Tests laufen lassen. Erwartet: FAIL.
- [ ] **Schritt 3:** `pipeline.pruefung_eintragen` und `engine_huelle.auffrischen` umsetzen.
- [ ] **Schritt 4:** `vibe.zug(..., aus_schleife=False)` umsetzen.
- [ ] **Schritt 5:** `pruefschleife.ausfuehren` umsetzen und in `Aufsicht._abnehmen` einhängen. Die
  Schleife läuft im Abnahme-Faden, also startet kein neuer Erzeuger, solange sie läuft.
  `lage()` nennt sie.
- [ ] **Schritt 6:** Tests laufen lassen, Datei für Datei: `test_pruefschleife`, `test_vibe`,
  `test_dienst`, `test_pipeline`, `test_laufsicht`. Erwartet: PASS.
- [ ] **Schritt 7:** Commit `feat(coding): Pruef- und Reparaturschleife nach der Abnahme`.

### Task 6: Meldung und Seite

**Dateien:**
- Ändern: `spaces/coding/dienst.py`, `main()` übergibt der Schleife einen Melder.
- Anlegen: `spaces/coding/melden.py` mit `melder() -> Optional[pipeline.Melder]`.
  - Ist `CODING_MELDE_URL` gesetzt, geht das Ereignis als JSON per `POST` dorthin (Zeitgrenze 10 s).
  - Ist sie nicht gesetzt, kommt nur eine Zeile ins Log.
  - Ein Fehler beim Melden stoppt nie etwas.
- Ändern: `spaces/coding/dienst.py`, `lesen`, neu `GET /api/pruefung?auftrag=<id>`. Liefert das
  `pruefung`-Feld und die Screenshot-Namen. Neu `GET /api/pruefung/bild?auftrag=<id>&datei=<name>`:
  nur Namen nach dem Muster `^[0-9]{1,3}\.png$` aus `<projektordner>/pruefung/runde-<n>/`.
- Ändern: `spaces/coding/seite/seite.html`, `seite.js` und `seite.css`. Neuer Reiter `pruefung`
  neben `protokoll` mit Zeitleiste der Runden, je Funktion ✓ oder ✗, aufklappbarem Screenshot,
  Konsolen- und Netzfehlern und dem Commit der Reparatur samt Rücknahme-Knopf, über die vorhandene
  Rücknahme des Vibe-Coders. Die Zusammenfassung zeigt „Prüfung, Reparatur n von 3“.
- Ändern: `spaces/coding/oberflaechen.py`, `_vorschau`. Während `in_pruefung` lautet der Hinweis
  „Der App-Tester bedient die App gerade. Bitte nicht klicken.“
- Test: `tests/test_melden.py`, Ergänzungen in `tests/test_dienst.py` und `tests/test_oberflaechen.py`.
- Notiz für die Koordination: `vorschlag-meldung-app.md` im Notizordner der Sitzungsgruppe. Die
  VibeMind-App nimmt das Ereignis an `CODING_MELDE_URL` an und leitet es aufs Handy weiter. Diese
  Notiz ist kein Code dieses Plans.

- [ ] **Schritt 1: Tests schreiben**

```python
def test_melder_ohne_url_schreibt_nur_log(monkeypatch, caplog):
    monkeypatch.delenv("CODING_MELDE_URL", raising=False)
    melden.melder()({"zustand": "fertig_zum_testen"})
    assert "fertig_zum_testen" in caplog.text

def test_melder_fehler_stoppt_nichts(monkeypatch):
    monkeypatch.setenv("CODING_MELDE_URL", "http://127.0.0.1:9/")  # nichts lauscht
    melden.melder()({"zustand": "gescheitert"})  # wirft nicht

def test_bild_nur_mit_sicherem_namen(...):
    assert dienst.lesen("/api/pruefung/bild?auftrag=c-test-0001&datei=../x.png")[0] == 400
    assert dienst.lesen("/api/pruefung/bild?auftrag=c-test-0001&datei=1.png")[0] == 200

def test_karte_warnt_waehrend_pruefung(...):
    assert "Bitte nicht klicken" in oberflaechen.stand()[0]["hinweis"]
```

- [ ] **Schritt 2:** Tests laufen lassen. Erwartet: FAIL.
- [ ] **Schritt 3:** `melden.py`, die Endpunkte und den Hinweis an der Karte umsetzen.
- [ ] **Schritt 4:** Den Reiter auf der Seite im bestehenden Stil umsetzen. Kein Framework; die
  vorhandene Logik `zeigeReiter` wird genutzt.
- [ ] **Schritt 5:** Tests laufen lassen. Erwartet: PASS. Dann die Seite am lokalen Dienst ansehen,
  auf einem Test-Port, nicht 8163, mit einem Auftrag, dessen `pruefung`-Feld von Hand befüllt ist.
- [ ] **Schritt 6:** Commit `feat(coding): Meldung und Reiter Pruefung`.
- [ ] **Schritt 7:** Alle 13 und mehr Testdateien einzeln laufen lassen und das Ergebnis melden.

## Nach dem Plan (nicht Teil dieser Aufgaben)

- **Ausrollen auf der VM:** Netz anlegen, `coding-claw` und `pruefhand` starten, Sandbox-Image mit CDP
  bauen. Dafür braucht es einen Claim, das Ja des Betreibers und den Token, den der Betreiber selbst
  ablegt.
- **Erster echter Lauf:** mit Abo-Aufrufen und Freigabe in der Sitzung.
- **8163 neu starten:** nur auf Anweisung der Koordination.
