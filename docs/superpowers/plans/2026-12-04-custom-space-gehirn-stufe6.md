# Custom Space Stufe 6, Teil Gehirn: Umsetzungsplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Das Gehirn nimmt einen beförderten Custom Space zur Laufzeit auf (`/api/cortex/custom/aufnehmen`, `/entfernen`), erkennt getippte Chat-Sätze für ihn über die Weiche und führt sie über den Agenten `space-<kennung>` und OpenFang `/mcp` aus; der Direktweg aus Stufe 5 ist weg.

**Architecture:** `core/custom_spaces.py` prüft zusätzlich den Agent-Teil der Zusatzdatei, liest sie bei Änderung neu und führt eine Freigabe-Datei. `core/weiche.py` bewertet mit Zusatzkarten (ein Bereich `custom.<kennung>` je Space). `core/custom_space_ziel.py` wird vom HTTP-Ausführer zum Ablauf Agent → Prüfung → MCP → Agent. Zwei neue Wege in `web/routers/routing.py`, eine neue Stufe in `_multihop_execute`.

**Tech Stack:** Python 3, FastAPI, `requests`, numpy, pytest. Kein neues Paket.

**Spec:** `docs/superpowers/specs/2026-12-04-custom-space-gehirn-stufe6-design.md` (lesen, bevor eine Aufgabe beginnt). Vertrag der Gegenseite: `git show origin/cc/stufe6-entwurf:spaces/coding/gehirn_anbindung.py` und `…:spaces/coding/custom_ablage.py` (`fuer_gehirn`, `_agent_teil`).

## Global Constraints

- Arbeitsbaum `C:\Users\User\ClaudeWork\wt-stufe6-gehirn`, Zweig `cc/stufe6-gehirn`. Alle Pfade unten relativ zu `brain/the_brain/`.
- Tests: je Datei einzeln, nur mit mindestens 2,5 GB freiem RAM (vorher prüfen):
  `cd brain/the_brain; $env:PYTHONPATH="C:\Users\User\ClaudeWork\wt-stufe6-gehirn\brain\the_brain"; C:\Users\User\Desktop\Vibemind_V1\.venv\Scripts\python.exe -m pytest tests/<datei> -q -p no:cacheprovider --basetemp C:\Users\User\AppData\Local\Temp\pt-s6`
- Kein Netz außer `127.0.0.1` in Tests, kein Abo-Aufruf, kein Neustart von Gehirn, OpenFang, App oder 8163.
- Öffentliches Repo: nur erfundene Namen (Beispiel-Space `reisekasse`, Host `198.51.100.7`), keine echten Kennungen, Adressen, Sätze.
- Werte aus `.env` nie ausgeben, nur Namen. Logs und Antworten nennen nie Satz, Angaben oder Daten eines Space; nur Kennung, Werkzeugname, Zahlen, feste Sätze.
- Conventional Commits auf Deutsch wie im Repo (`feat(gehirn): …`), Schluss `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Kein `--no-verify`, kein Force-Push.
- Antwort von `aufnehmen`: genau `{frei: bool, treffer: int, faelle: int, gegen_treffer: int, satz: str ≤ 300}`, Status 200, ≤ 64 KB. Der Coding-Dienst wartet 20 s.
- Agentenname `space-<kennung>` (Unterstrich bleibt); voller Werkzeugname `mcp_custom_<kennung>_<wort>` klein, `-` → `_`.
- Grenzen: Beispielsätze ≤ 20 je Werkzeug, Satz ≤ 200 Zeichen, Gegenbeispiele ≤ 200, Prüffälle ≤ 300, Beschreibung ≤ 300 (Steuerzeichen → Leerzeichen).
- Freigabe: alle Prüffälle lesender Werkzeuge treffen, ≥ 90 % insgesamt, `gegen_treffer == 0`, `faelle > 0`.
- Zeitgrenzen: Erkennen 3 s, Agent 45 s je Aufruf, Werkzeug 30 s, Aufnehmen 15 s.

## Review Focus

1. Ein Satz, der zu einem eingebauten Bereich gehört und einem Custom-Beispielsatz nur ähnelt (Abstand < Marge), muss den normalen Weg gehen, nicht zum Custom Space (Test in Aufgabe 7).
2. Der Coding-Dienst schreibt eine neue Fassung des Space (anderer Fingerabdruck), ohne dass `aufnehmen` lief: Der Space ist bis dahin im Chat nicht erreichbar, auch in einem zweiten Prozess (Test in Aufgabe 2).
3. Der Agent antwortet mit Text um das JSON, mit einem Codeblock ```json, mit zwei Objekten oder mit dem vollen Werkzeugnamen: genau ein Objekt (auch im Codeblock) gilt, Name als Wort oder voller Name; alles andere ist „kein gültiger Aufruf“ (Test in Aufgabe 5).
4. Der Einbett-Dienst ist im Chat gestört oder langsam: Der Satz geht ohne Fehler den normalen Weg (Test in Aufgabe 7).
5. `aufnehmen` landet in Prozess A, der Chat in Prozess B: B sieht die Freigabe, sobald die Datei sich ändert (Test in Aufgabe 2).

---

### Aufgabe 0: Claim

- [ ] **Schritt 1:** `C:\Users\User\Desktop\Vibemind_V1\WORKBOARD.md` lesen (`git pull` dort zuerst). Unter „In Arbeit“ eintragen: `cc-stufe6-gehirn | 2026-12-04 | **IN ARBEIT [cc-stufe6-gehirn]:** Betreiber-Ja 04.12. ("Ja, Plan schreiben" + Plan-Freigabe). Nur Code: vibemind-os Zweig cc/stufe6-gehirn (Worktree ClaudeWork/wt-stufe6-gehirn), brain/the_brain: core/custom_spaces.py, custom_space_ziel.py, weiche.py, plan_executor.py, capability_targets.py, web/routers/routing.py, introspection.py; Tests. Push + PR, nicht mergen, nicht ausrollen, kein Neustart, kein Abo-Aufruf.` Sofort committen: `chore(workboard): Claim cc-stufe6-gehirn`. Bei fremdem Claim auf diesen Dateien: anhalten und Betreiber fragen.

### Aufgabe 1: Agent-Teil der Zusatzdatei prüfen

**Files:**
- Modify: `core/custom_spaces.py` (Datenklassen, `_eintrag`, neue Prüffunktion)
- Test: `tests/test_custom_spaces_agent.py` (neu)

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Werkzeug: wort: str; voller_name: str; faehigkeit: Faehigkeit; beschreibung: str` (`schreibt` = `faehigkeit.writes`)
  - `@dataclass(frozen=True) class AgentTeil: agent_name: str; werkzeuge: Tuple[Werkzeug, ...]; beispielsaetze: Tuple[Tuple[str, str], ...]` (Wort, Satz) `; gegenbeispiele: Tuple[str, ...]; prueffaelle: Tuple[Tuple[str, str], ...]` (Satz, Wort)
  - `CustomSpace` bekommt das letzte Feld `agent: Optional[AgentTeil] = None` und `titel: str = ""` (aus `agent.name`, ≤ 80 Zeichen, Steuerzeichen raus; nur für feste Sätze).
  - `agent_teil(roh: dict, space: CustomSpace) -> Optional[AgentTeil]` (rein, wirft nie)
  - `voller_name(kennung: str, wort: str) -> str`, `agent_name(kennung: str) -> str`
  - `fingerabdruck(space: CustomSpace) -> str` (SHA-256-Hex über `json.dumps` der geprüften Felder mit `sort_keys=True`; `agent_id` und `basis` gehen nicht ein)
  - `CustomSpace.werkzeug(wort_oder_voller_name: str) -> Optional[Werkzeug]`

- [ ] **Schritt 1: Tests schreiben.** Fixture `AGENT` = Agent-Teil wie `custom_ablage._agent_teil` ihn schreibt, für `EINTRAG` aus `test_custom_spaces.py`, umgebaut auf Kennung `reisekasse` (Fähigkeiten `liste` lesend, `eintragen` schreibend mit `betrag: number pflicht`, `zweck: string`), je Werkzeug 5 Beispielsätze, 5 Gegenbeispiele, 4 Prüffälle. Tests:
  - `test_gueltiger_agent_teil_wird_gelesen`: `space.agent.agent_name == "space-reisekasse"`, `[w.wort for w in space.agent.werkzeuge] == ["liste", "eintragen"]`, `space.agent.werkzeuge[1].voller_name == "mcp_custom_reisekasse_eintragen"`, `space.agent.werkzeuge[1].faehigkeit.writes is True`.
  - `test_agent_id_aus_der_datei_wird_nicht_uebernommen`: `"agent_id"` steht in keinem Feld von `AgentTeil` (`dataclasses.fields`).
  - parametrisiert `test_ungueltiger_agent_teil_laesst_den_space_ohne_agent` mit: falscher `agent_name` (`"space-andere"`), Werkzeug nicht im Vertrag, `schreibt` ≠ `writes`, Parameter abweichend, falscher `voller_name`, Prüffall mit fremdem Werkzeug, 21 Beispielsätze für ein Werkzeug, Satz mit 201 Zeichen, 201 Gegenbeispiele, 301 Prüffälle → `space.agent is None`, aber `space.faehigkeiten` unverändert vorhanden.
  - `test_beschreibung_wird_gekuerzt_und_bereinigt`: Beschreibung mit `"\x07"` und 400 Zeichen → ohne Steuerzeichen, Länge 300.
  - `test_fingerabdruck_aendert_sich_mit_saetzen_und_vertrag_nicht_mit_agent_id`.
  - `test_ohne_agent_teil_bleibt_der_eintrag_wie_in_stufe_5`.
- [ ] **Schritt 2:** Testdatei laufen lassen; erwartet: FAIL (Import `AgentTeil`).
- [ ] **Schritt 3:** Umsetzen in `core/custom_spaces.py`; `_eintrag` ruft `agent_teil` nach dem Bau des Space und setzt `agent`/`titel` per `dataclasses.replace`. Modul-Docstring: der Satz „NIE aus der Datei: Agentennamen …“ wird ersetzt durch die neue Regel (Agentenname nur geprüft gegen den eigenen, Beschreibungen nur die vom Befördern bestätigten, `agent_id` nie).
- [ ] **Schritt 4:** Neue Datei und `tests/test_custom_spaces.py` einzeln laufen lassen; erwartet: PASS.
- [ ] **Schritt 5:** Commit `feat(gehirn): Agent-Teil der Custom Spaces prüfen`.

### Aufgabe 2: Neu lesen bei Änderung und Freigabe-Datei

**Files:**
- Modify: `core/custom_spaces.py` (`laden`, neuer Abschnitt Freigabe)
- Test: `tests/test_custom_spaces_freigabe.py` (neu)

**Interfaces:**
- Consumes: `fingerabdruck`, `CustomSpace.agent` (Aufgabe 1)
- Produces:
  - `laden(*, neu: bool = False)` liest neu, wenn sich `(st_mtime_ns, st_size)` der Zusatzdatei geändert hat (oder Datei/Variable neu fehlt).
  - `FREIGABE_ENV = "CUSTOM_FREIGABE_DATEI"`; Vorgabe `Path(__file__).resolve().parent.parent / "data" / "custom_freigabe.json"`.
  - `freigabe_setzen(space: CustomSpace, ergebnis: Mapping[str, Any]) -> None` (schreibt `{kennung: {fingerabdruck, frei, treffer, faelle, gegen_treffer, zeit}}` atomar über `.tmp` + `os.replace`, unter Modul-Sperre; wirft `OSError` nach oben)
  - `freigabe_loeschen(kennung: str) -> None` (fehlender Eintrag ist kein Fehler)
  - `freie_spaces() -> Tuple[CustomSpace, ...]`: geladene Spaces mit `agent`, deren Freigabe `frei is True` und gleichen Fingerabdruck hat; liest die Freigabe-Datei neu bei geänderter `(st_mtime_ns, st_size)`; kaputte Datei → `()` mit einer Warnung.
  - `space(kennung: str) -> Optional[CustomSpace]`

- [ ] **Schritt 1: Tests schreiben** (Fixture setzt `CUSTOM_SPACES_DATEI`, `CUSTOM_SPACES_HOST`, `CUSTOM_FREIGABE_DATEI` auf `tmp_path`):
  - `test_neue_datei_wird_ohne_neustart_gelesen`: erst 0 Spaces, Datei schreiben, `laden()` (ohne `neu`) liefert 1.
  - `test_frei_nur_mit_freigabe_und_gleichem_fingerabdruck`.
  - `test_neue_fassung_ohne_aufnehmen_ist_nicht_frei` (Review Focus 2): Freigabe setzen, Zusatzdatei mit geändertem Beispielsatz neu schreiben → `freie_spaces() == ()`.
  - `test_freigabe_aus_anderem_prozess_wird_gesehen` (Review Focus 5): Freigabe-Datei von Hand (wie ein anderer Prozess) schreiben, `os.utime` vorrücken → `freie_spaces()` enthält den Space.
  - `test_entfernen_nimmt_die_freigabe_weg` und `test_entfernen_eines_unbekannten_ist_kein_fehler`.
  - `test_kaputte_freigabe_datei_heisst_nichts_ist_frei`.
  - `test_freigabe_ohne_agent_teil_ist_nie_frei`.
- [ ] **Schritt 2:** laufen lassen; erwartet: FAIL.
- [ ] **Schritt 3:** Umsetzen. `laden(neu=True)` bleibt für Tests.
- [ ] **Schritt 4:** Neue Datei, `test_custom_spaces.py`, `test_custom_spaces_agent.py` einzeln; erwartet: PASS.
- [ ] **Schritt 5:** Commit `feat(gehirn): Custom Spaces bei Änderung neu lesen, Freigabe je Prozess sichtbar`.

### Aufgabe 3: Weiche mit Zusatzkarten

**Files:**
- Modify: `core/weiche.py`
- Modify: `core/custom_spaces.py` (eine Funktion)
- Test: `tests/test_weiche_zusatz.py` (neu; nutzt `Wortbeutel` und die Karten aus `tests/test_weiche.py`)

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Zusatzkarte: bereich: str; saetze: Tuple[Tuple[str, str], ...]; schluessel: str` (`(faehigkeit, satz)`; `schluessel` = Fingerabdruck)
  - `Weiche.bewerten_mit(self, satz: str, zusatz: Sequence[Zusatzkarte]) -> Dict[str, Any]`: dieselbe Rückgabeform wie `bewerten`, ohne Reiter und ohne Aufschlag; Einbettungen der Zusatzkarten im Speicher je `schluessel` (höchstens 8 Schlüssel, älteste fliegen).
  - `Weiche.einbetten_zusatz(self, karte: Zusatzkarte) -> None` (wärmt eine Karte vor; für `aufnehmen`)
  - `custom_weiche() -> Weiche` (eine Instanz je Prozess, getrennt vom Schatten)
  - in `custom_spaces`: `zusatzkarte(space: CustomSpace) -> Zusatzkarte` (Bereich `space.id`, Fähigkeit = Werkzeug-Wort)
- Die gemeinsame Entscheidung (Schwelle, nirgends, Marge) wird aus `bewerten` in eine Hilfsfunktion gezogen, die beide benutzen; `bewerten` liefert danach dasselbe wie vorher.

- [ ] **Schritt 1: Tests schreiben:**
  - `test_bewerten_mit_ohne_zusatz_gleich_bewerten` (für 3 Sätze aus den Karten, `reiter=None`).
  - `test_custom_satz_waehlt_custom_bereich_und_werkzeug`: Ergebnis `"waehlt"`, `bereich == "custom.reisekasse"`, `faehigkeit == "eintragen"`.
  - `test_satz_eines_eingebauten_bereichs_bleibt_dort`.
  - `test_knapper_abstand_ist_rueckfrage_nicht_custom` (Review Focus 1, Karten so gebaut, dass Abstand < 0,04).
  - `test_zusatz_wird_je_schluessel_nur_einmal_eingebettet` (Zähler im `Wortbeutel`).
  - `test_schatten_kennt_keine_zusatzkarten` (`Schatten().weiche is not custom_weiche()`).
- [ ] **Schritt 2:** FAIL.
- [ ] **Schritt 3:** Umsetzen.
- [ ] **Schritt 4:** `tests/test_weiche_zusatz.py` und `tests/test_weiche.py` einzeln; PASS.
- [ ] **Schritt 5:** Commit `feat(gehirn): Weiche bewertet mit Karten der Custom Spaces`.

### Aufgabe 4: Auswertung und die Wege aufnehmen/entfernen

**Files:**
- Modify: `core/custom_spaces.py` (Auswertung)
- Modify: `web/routers/routing.py` (zwei Routen)
- Test: `tests/test_custom_aufnehmen.py` (neu; FastAPI-`TestClient` mit nur `routing.router`)

**Interfaces:**
- Consumes: `freie_spaces`, `freigabe_setzen`, `freigabe_loeschen`, `space` (A2); `custom_weiche`, `zusatzkarte` (A3)
- Produces:
  - `auswerten(space: CustomSpace, weiche: Weiche, andere: Sequence[CustomSpace]) -> Dict[str, Any]` mit genau `frei, treffer, faelle, gegen_treffer, satz`. `andere` = übrige geladene Spaces mit Agent (ihre Karten zählen im Vergleich mit).
  - Sätze (fest): `"Gehirn: frei ({t} von {f} Prüffällen, kein Gegenbeispiel)."`, `"Gehirn: nicht frei ({t} von {f} Prüffällen{grund})."` mit `grund` aus `"; lesende Werkzeuge nicht alle getroffen"`, `"; {g} Gegenbeispiele landen beim Space"`; ohne Eintrag `"Gehirn: Space nicht in der Liste."`, ohne Agent `"Gehirn: kein gültiger Agent-Teil."`, ohne Prüffälle `"Gehirn: keine Prüffälle."`, Zeit `"Gehirn: Auswertung dauerte zu lange."`, Einbetten `"Gehirn: Einbetten nicht erreichbar."`.
  - `POST /api/cortex/custom/aufnehmen` und `POST /api/cortex/custom/entfernen`, Körper `{"kennung": str}`.

- [ ] **Schritt 1: Tests schreiben** (Einbetter per `monkeypatch` auf `custom_weiche()._embedder = Wortbeutel()` und Karten aus `test_weiche.py`):
  - `test_aufnehmen_gibt_genau_den_vertrag_zurueck`: Schlüssel `{"frei","treffer","faelle","gegen_treffer","satz"}`, Typen wie im Vertrag; danach `freie_spaces()` enthält den Space.
  - `test_aufnehmen_besteht_den_pruefer_der_gegenseite`: die Antwort durch `_pruefen` aus `spaces/coding/gehirn_anbindung.py` (aus `origin/cc/stufe6-entwurf` als Text in `tmp_path` geschrieben und per `importlib` geladen; ist der Zweig nicht da, `pytest.skip`).
  - `test_gegenbeispiel_beim_space_heisst_nicht_frei` und `test_lesender_pruefffall_verfehlt_heisst_nicht_frei` und `test_89_prozent_heisst_nicht_frei`.
  - `test_unbekannte_kennung_ohne_agent_ohne_prueffaelle_geben_200_und_nicht_frei` (parametrisiert, Satz je Fall wie oben).
  - `test_mit_origin_kopf_403` und `test_ohne_json_kopf_403` und `test_falscher_koerper_400`.
  - `test_zu_lange_auswertung_ist_nicht_frei_und_schreibt_nichts` (`Wortbeutel(warten_s=…)` und Zeitgrenze per `monkeypatch` auf 0,2 s).
  - `test_einbetten_gestoert_ist_nicht_frei` (Einbetter wirft `RuntimeError`).
  - `test_entfernen_nimmt_aus_dem_chat` und `test_entfernen_unbekannt_200`.
  - `test_antwort_enthaelt_keine_saetze_der_datei` (kein Beispielsatz-Text in `response.text`).
- [ ] **Schritt 2:** FAIL.
- [ ] **Schritt 3:** Umsetzen. Routen: `Content-Type` beginnt mit `application/json` und kein `Origin`, sonst 403 `{"fehler": "nicht erlaubt"}`; Auswertung per `asyncio.wait_for(asyncio.to_thread(...), 15)`; Zusatzdatei vorher mit `laden()` frisch lesen.
- [ ] **Schritt 4:** Neue Datei einzeln; PASS.
- [ ] **Schritt 5:** Commit `feat(gehirn): Custom Space aufnehmen und entfernen, Auswertung der Prüffälle`.

### Aufgabe 5: Ablauf Agent → Prüfung → MCP → Agent

**Files:**
- Rewrite: `core/custom_space_ziel.py` (HTTP-Ausführer der Stufe 5 raus; JSON-Prüfhelfer `_endliche_zahl`, `_nie`, `_flach_genug`, `TIEFE_MAX`, `ANTWORT_MAX` bleiben)
- Modify: `core/custom_spaces.py` (`angaben_werte` aus dem Anfang von `aufruf` herauslösen)
- Test: `tests/test_custom_space_ablauf.py` (neu; OpenFang als Attrappe über `monkeypatch` der HTTP-Aufrufe, kein Netz)

**Interfaces:**
- Consumes: `CustomSpace`, `Werkzeug` (A1)
- Produces:
  - `custom_spaces.angaben_werte(f: Faehigkeit, angaben: Any) -> Dict[str, Any]` (Pflicht, Typ, unbekannte Namen fallen weg, Pfadwerte wie bisher geprüft; wirft `AngabeFehler`)
  - `custom_space_ziel.ablauf(satz: str, space: CustomSpace, vorschlag: str, *, trace_id: str) -> Dict[str, Any]`, wirft nie. Rückgabe: `{"ok": bool, "final_text": str, "weg": "custom-agent", "space": space.id, "unabhaengig_bestaetigt": False}` plus `"daten"` nur nach erfolgreichem Werkzeugaufruf, plus `"rueckfrage": True` bei einer Rückfrage.
  - interne Schritte (Namen frei, je ein Test): Agent fragen (`OpenFangExecutor(f"openfang:{space.agent.agent_name}", nur_text=True)`, `_resolve_id(force=True)`, `_call_streaming(id, text, 45.0, abbruch_bei_werkzeug=True)`, Text mit `agent_auftraege.mit_neuanfang`), JSON lesen, Werkzeug aufrufen (`RuntimeAuthorityClient.from_environment().prepare_invocation(RuntimeInvocationContext(... space_id=space.id, agent_name=space.agent.agent_name, eingabe_herkunft="getippt", plan_revision=1 ...))`, dann `requests.post(f"{OPENFANG_URL}/mcp", json={"jsonrpc":"2.0","id":invocation_id,"method":"tools/call","params":{"name": voller_name,"arguments": werte}}, headers={Authorization, X-OpenFang-Agent-Id, X-OpenFang-Approval-Ref, X-OpenFang-Cost-Ref}, timeout=30, stream=True)`, höchstens `ANTWORT_MAX` Bytes lesen), Antwort formen (Daten als JSON-Block, höchstens 16 KB, Antwort ≤ 1500 Zeichen).
  - Feste Sätze (genau so): Rückfrage `"Rückfrage von {titel}: {frage}"` (Frage ≤ 300); ungültig `"Der Agent von {kennung} hat keinen gültigen Aufruf geliefert. Es wurde nichts ausgeführt."`; Werkzeug selbst benutzt `"Der Agent von {kennung} hat versucht, selbst ein Werkzeug zu benutzen. Ob dabei etwas geschrieben wurde, ist unklar; bitte im Space nachsehen."`; nicht zugelassen `"OpenFang hat den Aufruf nicht zugelassen. Es wurde nichts ausgeführt."`; OpenFang/Agent nicht erreichbar `"Der Agent von {kennung} ist nicht erreichbar. Es wurde nichts ausgeführt."`; schreibend mit unlesbarer Antwort `"{wort}: gesendet, Ausgang unbekannt. Bitte im Space nachsehen, bevor du es wiederholst."`; Rückfall ohne Antwortsatz `"{wort} ausgeführt."` bzw. `"{wort} gelesen."`; MCP `isError` `"{wort} ist im Space gescheitert."`.

- [ ] **Schritt 1: Tests schreiben** (Attrappe zeichnet jede Anfrage auf):
  - `test_lesen_ganzer_ablauf`: zwei Agent-Aufrufe, ein `tools/call` mit `name == "mcp_custom_reisekasse_liste"`, Kopf `X-OpenFang-Agent-Id` aus `/api/agents`, `final_text` = Antwortsatz der Attrappe, `daten` = Ergebnis.
  - `test_agent_id_kommt_aus_openfang_nicht_aus_der_datei`.
  - parametrisiert `test_agentenantwort_lesen` (Review Focus 3): Text vor/nach dem JSON, ```json-Block, zwei Objekte, kein JSON, Werkzeug als voller Name, unbekanntes Werkzeug → gültig nur bei Block/genau einem Objekt/Wort oder vollem Namen.
  - `test_falsche_angaben_rufen_nichts` (Pflicht fehlt, Typ falsch) → fester Satz „kein gültiger Aufruf“, kein `tools/call`.
  - `test_rueckfrage_ruft_nichts`.
  - `test_werkzeug_im_datenstrom_bricht_ab` (Attrappe wirft `WerkzeugaufrufImLauf`) → fester Satz, kein `tools/call`, kein zweiter Agent-Aufruf.
  - `test_zulassung_ausstehend_oder_abgelehnt_ruft_nichts`.
  - `test_schreiben_mit_unlesbarer_antwort_ausgang_unbekannt` und `test_mcp_iserror`.
  - `test_zweiter_agent_aufruf_scheitert_fester_satz_mit_daten`.
  - `test_daten_im_prompt_als_block_und_gekuerzt` (Text an Aufruf 2 enthält höchstens 16 KB Daten).
  - `test_kein_satz_und_keine_angaben_im_log` (`caplog`: Satz und Angaben-Werte kommen nicht vor).
- [ ] **Schritt 2:** FAIL.
- [ ] **Schritt 3:** Umsetzen. Prompt-Text: fester Rahmen, drei Datenblöcke (Werkzeugliste als JSON mit `name`, `beschreibung`, `parameter`, `schreibt`; Satz; Vorschlag), Antwortregel „genau ein JSON-Objekt“. Name und Auftrag des Agenten gehen nicht in den Prompt.
- [ ] **Schritt 4:** Neue Datei einzeln; PASS.
- [ ] **Schritt 5:** Commit `feat(gehirn): Custom Space über seinen Agenten und OpenFang MCP ausführen`.

### Aufgabe 6: Stufe 5 abschalten

**Files:**
- Modify: `core/custom_spaces.py` (`aus_satz`, `aufruf`, `plan_ausstellen`, `beleg_von`, `einloesen`, `Beleg`, `antwort`, `ziel`, `aus_ziel` entfernen; `sieht_aus_wie_custom`, `ist_adresse_eines_custom_space`, `NUR_FESTER_WEG`, `space_von` bleiben, `space_von` nur noch über Namen)
- Modify: `core/capability_targets.py:2048-2051` (Zielart `custom` aus `build_executor` und `supported_kinds`)
- Modify: `core/plan_executor.py:904-950` (`_custom_schritt`: jeder Schritt mit Custom-Namen oder `custom:`-Ziel endet mit `NUR_FESTER_WEG`, nichts wird gerufen)
- Modify: `web/routers/introspection.py:4017-4042` und `:4517-4530` (alter Abzweig und alte Antwort raus)
- Test: `tests/test_custom_space_ziel.py` und `tests/test_custom_space_weg.py` anpassen (Tests der Stufe-5-Ausführung löschen; Riegel-Tests und Ablehnungs-Tests bleiben)

**Interfaces:**
- Produces: Konstante `custom_spaces.NORMALE_SAETZE = "Custom Spaces sprichst du jetzt mit normalen Sätzen an."`

- [ ] **Schritt 1: Tests anpassen/schreiben:**
  - `test_genauer_custom_satz_getippt_bekommt_den_hinweis` (`final_text == NORMALE_SAETZE`, Space nicht gerufen, kein Modell).
  - `test_genauer_custom_satz_ohne_beleg_bekommt_die_ablehnung` (wie bisher `ABLEHNUNG`).
  - `test_kein_plan_erreicht_einen_custom_space` (ausdrücklich `custom:`-Ziel, Name aus dem Register, mitgebrachter Plan → `NUR_FESTER_WEG`).
  - die Riegel-Tests des allgemeinen HTTP-Ziels bleiben unverändert grün.
- [ ] **Schritt 2:** FAIL für die neuen.
- [ ] **Schritt 3:** Umsetzen.
- [ ] **Schritt 4:** `test_custom_spaces.py`, `test_custom_space_ziel.py`, `test_custom_space_weg.py`, `test_step_space.py` einzeln; PASS. `grep -rn "plan_ausstellen\|einloesen\|CustomSpaceZiel" brain/the_brain` findet nichts mehr außer Tests, die das Fehlen prüfen.
- [ ] **Schritt 5:** Commit `refactor(gehirn): Direktweg der Stufe 5 für Custom Spaces entfernt`.

### Aufgabe 7: Neue Stufe im Chat-Weg

**Files:**
- Modify: `web/routers/introspection.py` (an der Stelle des alten Abzweigs aus Aufgabe 6)
- Test: `tests/test_custom_space_chat.py` (neu; Aufbau wie `_client_bauen`/`_frage` in `tests/test_custom_space_weg.py`)

**Interfaces:**
- Consumes: `freie_spaces`, `zusatzkarte` (A2/A3), `custom_weiche`, `ablauf` (A5), `NORMALE_SAETZE` (A6)
- Reihenfolge an der Stelle: (1) `sieht_aus_wie_custom(intent)` → Hinweis/Ablehnung aus Aufgabe 6; (2) sonst, wenn `plan is None`, kein mitgebrachter Plan, `freie_spaces()` nicht leer und `herkunft_pruefen(...) == "getippt"`: `custom_weiche().bewerten_mit(intent, karten)` in `asyncio.wait_for(asyncio.to_thread(...), 3.0)`; wählt sie `custom.<kennung>` eines freien Space → `await asyncio.to_thread(ablauf, …)`, Antwort mit `trace_id` als `JSONResponse`, `_trace_lite(pe, trace_id, intent, "custom-agent", <final_text>)` nur mit dem festen Satz bzw. `"custom-agent: <kennung>/<wort>"` (nie der Antwortsatz des Agenten); (3) jedes andere Ergebnis, Ausnahme oder Zeit → weiter wie bisher.

- [ ] **Schritt 1: Tests schreiben** (`ablauf` per `monkeypatch` als Attrappe, Einbetter `Wortbeutel`):
  - `test_getippter_satz_fuer_freien_space_geht_zum_agenten` (`weg == "custom-agent"`, `ablauf` einmal mit dem Wort aus der Weiche).
  - `test_ohne_beleg_geht_der_satz_den_normalen_weg` (Ablauf nie gerufen; Antwort verrät keinen Custom Space).
  - `test_nicht_freier_space_wird_nicht_erkannt`.
  - `test_satz_eines_eingebauten_bereichs_geht_normal` und `test_knapper_abstand_geht_normal` (Review Focus 1).
  - `test_einbetten_gestoert_oder_langsam_geht_normal` (Review Focus 4; Einbetter wirft bzw. wartet 4 s mit Zeitgrenze per `monkeypatch` kürzer).
  - `test_mitgebrachter_plan_erreicht_die_stufe_nie`.
  - `test_im_planprotokoll_steht_kein_satz_des_agenten` (Recorder-Datei enthält nicht den Antworttext der Attrappe).
- [ ] **Schritt 2:** FAIL.
- [ ] **Schritt 3:** Umsetzen.
- [ ] **Schritt 4:** `tests/test_custom_space_chat.py`, `tests/test_custom_space_weg.py`, `tests/test_hoeflichkeit.py`, `tests/test_feste_lesesaetze.py`, `tests/test_routing_bereiche.py` einzeln; PASS (rote Tests, die schon auf `origin/master` rot sind, zählen nicht; dafür einmal auf `origin/master` gegenprüfen).
- [ ] **Schritt 5:** Commit `feat(gehirn): getippte Sätze für freie Custom Spaces über die Weiche zum Agenten`.

### Aufgabe 8: Abschluss, Übergabe, PR

**Files:**
- Modify: `docs/superpowers/specs/2026-12-04-custom-space-gehirn-stufe6-design.md` (Zulassung: `auto_approve_plans = true` im Betrieb, `space_id` wird nicht gegen die Registry geprüft; Befund aus der Planung)
- Create: Übergabe `C:\Users\User\AppData\Roaming\Claude\side-session-notes\local_5712b0ce-de82-47cb-9ced-6bb45b1a6661\stufe6-gehirn-uebergabe.md` (außerhalb des Repos)

- [ ] **Schritt 1:** Alle in Aufgaben 1–7 genannten Testdateien und zusätzlich `test_plan_executor_registered_openfang.py`, `test_n8n_mcp_target.py`, `test_desktop_freigabe.py` einzeln laufen lassen; Ergebnisse mit Zahlen notieren; Rot nur, wenn es auf `origin/master` genauso rot ist (vorher dort einzeln gegenprüfen).
- [ ] **Schritt 2:** Gesamtprüfung durch einen frischen Prüfer (stärkstes Modell) gegen Spec und Plan; Befunde am Code nachprüfen, beheben mit zuerst rotem Test, Commit `fix(gehirn): …`.
- [ ] **Schritt 3:** Namensprüfung: `git diff origin/master...HEAD` enthält keine echten Space-Namen, Adressen, Schlüssel (echte Kennungen, Tailnet-Adressen, `.env`-Werte).
- [ ] **Schritt 4:** Übergabe schreiben: was drin ist, Tests mit Zahlen, Ausroll-Liste für die Koordination (neues Gehirn-Paket brain-core; brain-loops optional; kein OpenFang-Neustart; danach Space neu befördern, damit `aufnehmen` läuft; `[model]`-Datei muss auf den Abo-Wrapper mit `--safe-mode` zeigen; Rückweg Paket-Tag zurück, `data/custom_freigabe.json` kann bleiben), was nicht belegt ist (kein Lauf gegen echtes OpenFang).
- [ ] **Schritt 5:** `git push -u origin cc/stufe6-gehirn`; PR gegen `master` mit Zusammenfassung, Testzahlen, Ausroll-Liste, Hinweis auf PR #160 (Gegenseite), Schluss `🤖 Generated with [Claude Code](https://claude.com/claude-code)`. Nicht mergen.
- [ ] **Schritt 6:** WORKBOARD-Claim auf „ERLEDIGT“ setzen (eine Zeile mit PR-Link), committen.
