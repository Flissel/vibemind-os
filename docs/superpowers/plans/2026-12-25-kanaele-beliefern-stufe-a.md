# Kanäle beliefern, Stufe A: Verteiler und Kalender-Ausführung – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ein fertiges Marketing-Stück (Textbeitrag, Bildbeitrag, Newsletter-Anriss, Reel) kommt ohne Handgriff als Entwurf je passendem Kanal auf der Freigabeseite von Sales an, und ein bestätigter Kampagnen-Eintrag wird an seinem Tag hergestellt. Hinaus geht nur, was der Betreiber dort freigibt.

**Architecture:** Alles in `spaces/marketing` (vibemind-os). Eine reine Tabelle Art → Kanäle mit den Kanalgrenzen und dem Text-Ersatz (`claw/kanaele.py`). Ein neuer Router `api/verteiler.py` unter `/api/verteiler/arbeiter` (X-Bild-Key, wie die Nachbarn vom globalen X-API-Key ausgenommen) liest Stücke und fällige Einträge und schreibt nur über bestehende SQL-Funktionen (`marketing.versandauftrag_anlegen`, `marketing.plan_aendern`, `auftrag.anlegen`, `auftrag.stand_setzen`, `marketing.pult_inhalt_aus_vorlage`, `marketing.pult_chat_senden`) und über eine neue Funktion aus Migration 122. Der Auftrags-Arbeiter am PC (`workers/auftrag_arbeiter.py`, Takt 30 s, Tür :8117) bekommt zwei weitere Schritte je Takt: `verteiler_runde` und `kalender_runde`. Kein neuer Dienst, kein neuer Port, keine neue Abhängigkeit.

**Tech Stack:** Python 3.11/3.12, FastAPI, pytest mit `fastapi.testclient` und der `FalscheDB` aus `tests/test_pult_api.py`; Arbeiter ohne Netz mit Fake-API und Fake-Claude wie `workers/tests/test_auftrag_arbeiter.py`; PostgreSQL-Migration mit Rückweg und `verify_122.sql`, live nur gegen `tests/hilfen/wegwerf_pg.py`.

**Spec:** `docs/superpowers/specs/2026-12-25-kanaele-beliefern-design.md`, vor allem Abschnitt 3 (Festlegungen der Koordination), 7 (Entwurf) und 10 (Wort des Betreibers).

## Global Constraints

- vibemind-os ist öffentlich: keine Namen von Personen, Kunden oder Marken („Betreiber"), keine Kennungen, Nummern, Adressen, Schlüssel. Testmarken nur `marke-a` und `marke-b`, Links nur `https://example.invalid/…`. Kein Anbieter für Video, Bild oder Stimme wird in neuem Code, Kommentar oder Doku genannt.
- Marketing gibt nie frei und versendet nie. Der einzige Ausgang ist `marketing.versandauftrag_anlegen`. Kein neuer Code ruft einen Sendeweg, `stand_setzen` auf `fertig` nur nach dem Ende aller eigenen Versandaufträge.
- Die Marke kommt immer aus der Datenbank-Zeile des Stücks oder Eintrags, nie aus dem Rumpf einer Anfrage. Dateinamen ebenso.
- `MARKETING_BESTELLEN` wird nie umgangen: kein neuer Weg legt ein Reel, einen Werkbank-Auftrag oder eine Bestellung gegen Credits an, solange `kostenschalter.an()` falsch ist; kein Werkbank-Auftrag überhaupt.
- Schalter fail-closed: `MARKETING_VERTEILER` und `MARKETING_KALENDER` sind nur bei genau `an` an. Fehlt oder ist unlesbar `MARKETING_VERTEILER_MARKEN`, gilt „keine Marke".
- Jede schreibende Route schreibt in **einer** SQL-Anweisung über `pult._schreiben` (Prüfen und Schreiben zusammen), Lesen über `_lesen`/`_lesen_einer`, Werte nur über `lit`.
- Log-Zeilen und Fehlermeldungen nennen nie Texte, Prompts oder Modell-Antworten, nur Art, Kennung, Kanal, Marke und Typnamen.
- Texte in Code und API-Fehlern ASCII wie die Nachbarn; Doku deutsch mit Umlauten.
- Migration 122 wird in diesem Plan **nicht** auf eine echte Datenbank angewendet, auch nicht als Probe mit `ROLLBACK`; Live-Tests nur gegen den Wegwerf-Postgres (`MARKETING_TEST_PG_BIN`). Kein Schritt berührt VM, Mini-PC, laufende Dienste oder `.env`-Dateien.
- Tests von der Wurzel des Arbeitsbaums mit dem Python, in dem die Marketing-Abhängigkeiten liegen (am PC das `.venv` des äußeren Repos; das System-Python hat kein `reportlab`):
  `python -m pytest <pfad> -q -p no:cacheprovider --basetemp=C:/Users/User/AppData/Local/Temp/pytest-kanaele`
- Vorbestehend rot und **nicht** Teil dieses Plans: `spaces/marketing/tests/test_cockpit_contract.py` (zählt Migrationen bis 062 und genau 1285 Tests; 25.12. gemessen: rot). Neue Tests ändern diese Zahl weiter; den Wächter nicht anpassen.
- Gebaut wird in einem eigenen Worktree von vibemind-os auf einem `cc/`-Zweig vom aktuellen `master`; vorher Claim im `WORKBOARD.md` des äußeren Repos. Conventional Commits, je Task mindestens ein Commit, Dateien einzeln stagen.

## Review Focus

1. **Dasselbe Stück zweimal auf einem Kanal** (Arbeiter startet neu zwischen zwei `abgeben`, zwei Arbeiter laufen kurz gleichzeitig, das Stück wurde vorher von Hand geteilt). Erwartet: die zweite Übergabe findet in derselben Anweisung die erste (gleiche `quelle` und `kanal`, oder gleiche `medien_datei` und `kanal`) und legt nichts an. → Task 2 (`test_abgeben_zweimal_legt_einmal_an`, `test_abgeben_nach_teilen_von_hand_legt_nichts_an`).
2. **Marke A landet auf Kanal von Marke B.** Erwartet: `abgeben` liest Marke und Datei aus dem Stück, ein Kanal außerhalb der Einstellung der Marke wird abgelehnt, ein Bild einer fremden Marke geht nicht mit. → Task 2 (`test_abgeben_kanal_ausserhalb_der_marke_abgelehnt`, `test_abgeben_ignoriert_marke_im_rumpf`), Task 5 (`test_stuecke_fremdes_bild_geht_nicht_mit`).
3. **Kosten-Schalter umgangen.** Erwartet: `kalender/{id}/video` legt bei `MARKETING_BESTELLEN` ≠ `an` keinen Auftrag an und schickt kein SQL mit `auftrag.anlegen`; keine Route nennt `video_werke` schreibend. → Task 6 (`test_kalender_video_ohne_kostenschalter_legt_nichts_an`, `test_verteiler_schreibt_nie_werkbank`).
4. **Modell aus oder Budget leer.** Erwartet: jeder Kanal bekommt den deterministischen Ersatz, der Takt endet ohne Ausnahme; Link und Zeile „KI-generiert" fallen nie dem Kürzen zum Opfer. → Task 1 (`test_abschliessen_link_und_ki_zeile_ueberleben_kuerzen`), Task 3 (`test_verteiler_runde_ohne_modell_nimmt_ersatz`).
5. **Hülle um `pult_bild_einsetzen` bricht den Newsletter-Weg.** Erwartet: für jeden Inhalt außer `art = 'post'` ruft die Hülle das Original mit denselben Argumenten; der Rückweg stellt den Stand vor 122 her. → Task 4 (`test_122_huelle_ruft_original_fuer_newsletter`, `test_122_rueckweg_stellt_original_her`).

---

## File Structure

| Datei | Aufgabe |
|---|---|
| `spaces/marketing/claw/kanaele.py` (neu) | Tabelle Art → Kanäle, Kanalgrenzen, Einstellung je Marke lesen, Kürzen, Abschließen, Text-Ersatz, Blockdokument des Bildbeitrags |
| `spaces/marketing/claw/auftrag_texte.py` | Prompt und Leser für die Kanaltexte |
| `spaces/marketing/api/verteiler.py` (neu) | Router `/api/verteiler/arbeiter`: Stücke, Übergabe, Abschluss, fällige Einträge, Ausführung je Art |
| `spaces/marketing/api/server.py` | eine Ausnahme im X-API-Key-Wächter, ein `include_router` |
| `spaces/marketing/api/pult.py` | `inhalt_aus_vorlage` ruft eine herausgelöste Funktion `newsletter_anlegen` (Verhalten gleich) |
| `spaces/marketing/workers/auftrag_arbeiter.py` | `VerteilerApi`, `kanaltexte_fragen`, `verteiler_runde`, `kalender_runde`, `takt`; `main` ruft `takt` |
| `spaces/marketing/db/122_bildbeitrag.sql`, `db/rueckweg/122_bildbeitrag_zurueck.sql`, `db/verify_122.sql` (neu) | Bildbeitrag anlegen, Hülle um `pult_bild_einsetzen` |
| `spaces/marketing/STATUS.md`, `spaces/marketing/README.md` | Routen, Migration 122, Schalter und Einstellungen |
| `docs/operations/2026-12-25-kanaele-beliefern-ausrollen.md` (neu) | Ausroll-Liste, jeder Schritt mit eigenem Wort des Betreibers |
| `spaces/marketing/tests/test_kanaele.py`, `tests/test_verteiler_api.py`, `tests/test_verteiler_kalender_api.py`, `tests/test_migration_122.py`, `workers/tests/test_auftrag_arbeiter_verteiler.py` (neu) | Tests |

---

### Task 1: Tabelle Art → Kanäle, Kürzen und Ersatz

**Files:**
- Create: `spaces/marketing/claw/kanaele.py`
- Test: `spaces/marketing/tests/test_kanaele.py`

**Interfaces:**
- Consumes: nichts außer der Standardbibliothek und `claw/stil.hausstil(text) -> (text, n)`.
- Produces:
  - `@dataclass(frozen=True) class Kanal`: `name: str`, `text_max: int`, `text_mit_medium_max: int`, `titel_max: int` (0 = kein Titel), `bilder: bool`, `bild_bytes_max: int` (0 = Sales prüft), `video: bool`, `video_pflicht: bool`, `video_bytes_max: int`, `video_dauer_max_s: int` (0 = Sales prüft), `hochkant_pflicht: bool`, `markdown: bool`
  - `KANAELE: dict[str, Kanal]` – genau die sieben Beitragskanäle aus `api/teilen.KANAELE_BEITRAG` mit den Werten aus Spec 7.2
  - `ARTEN: dict[str, tuple[str, ...]]` – Schlüssel `textbeitrag`, `bildbeitrag`, `reel`, `auftrag`, `teaser`, `podcast` (leer), Werte in der Reihenfolge von Spec 7.2
  - `DATEI_ENDUNGEN = (".jpg", ".jpeg", ".png", ".webp", ".mp4")`, `KI_ZEILE = "KI-generiert"`, `TAG_VORGABE = 3`, `TAG_MAX = 20`
  - `@dataclass(frozen=True) class Medium`: `name: str`, `art: str` (`bild`|`video`), `bytes: int`, `dauer_s: float | None = None`, `hochkant: bool | None = None`
  - `@dataclass(frozen=True) class Marke`: `kanaele: tuple[str, ...]`, `link: str = ""`, `schlagworte: tuple[str, ...] = ()`, `bild: str = ""` (`""`, `"1:1"`, `"4:5"`), `newsletter_vorlage: str = ""`
  - `marken_lesen(roh: str | None) -> dict[str, Marke]` – wirft nie; unbekannte Kanäle fallen weg, Link nur `https://`, sonst `""`; Markenname `^[a-z0-9][a-z0-9-]{0,62}$`
  - `passende_kanaele(art: str, erlaubt: Iterable[str], medium: Medium | None) -> list[tuple[str, bool]]` – (Kanal, mit_medium) in Tabellenreihenfolge
  - `grenze(kanal: str, mit_medium: bool) -> int`
  - `kuerzen(text: str, maximal: int) -> str` – an Wortgrenze, endet dann mit „…", nie länger als `maximal`
  - `abschliessen(text: str, maximal: int, link: str = "", schlagworte: Sequence[str] = (), ki_zeile: bool = False) -> str` – Hausstil, dann Platz für Link und KI-Zeile abziehen, Rest kürzen, Schlagworte nur, wenn sie ganz passen
  - `ersatz(kanal: str, texte: Mapping[str, str], mit_medium: bool) -> dict | None` – `{"nachricht": str, "betreff": str}` nach Spec 7.4 „Text-Ersatz je Kanal"; `None`, wenn kein Ausgangstext
  - `bildbeitrag_dokument(titel: str, text: str, verhaeltnis: str) -> dict` – Blockdokument mit Überschrift, Text und genau einem leeren Bildplatz (`medien:platzhalter-<b>x<h>.png`)

- [ ] **Step 0: Basislinie messen**

Run: `python -m pytest spaces/marketing/workers/tests/test_auftrag_arbeiter.py spaces/marketing/tests/test_auftrag_api.py spaces/marketing/tests/test_plan_api.py spaces/marketing/tests/test_oberflaeche_teilen.py -q -p no:cacheprovider --basetemp=C:/Users/User/AppData/Local/Temp/pytest-kanaele`
Expected: alle grün; Zahl notieren.

- [ ] **Step 1: Tests schreiben** (`tests/test_kanaele.py`)
  - `test_kanaele_gleich_teilen_beitragskanaele` – `set(KANAELE) == set(teilen.KANAELE_BEITRAG)`
  - `test_arten_nennen_nur_bekannte_kanaele` – jeder Wert in `ARTEN` steht in `KANAELE`; `ARTEN["podcast"] == ()`
  - `test_grenzen_wie_spec` – Bluesky 300, Mastodon 500, Telegram 4096 und mit Medium 1024, Discord 2000, devto Titel 128, YouTube Titel 100 und Video Pflicht, LinkedIn 3000
  - `test_marken_lesen_unlesbar_gibt_leer` – `None`, `""`, `"{"`, `"[]"` → `{}`
  - `test_marken_lesen_wirft_unbekannte_kanaele_und_http_links_weg`
  - `test_marken_lesen_ungueltiger_markenname_faellt_weg`
  - `test_passende_kanaele_nur_erlaubte_in_tabellenreihenfolge`
  - `test_passende_kanaele_video_zu_lang_fuer_youtube_faellt_weg` – 181 s oder nicht hochkant → kein `youtube_post`
  - `test_passende_kanaele_bluesky_nimmt_kein_video`
  - `test_passende_kanaele_teaser_mit_zu_grossem_bild_geht_ohne_bild` – Bluesky mit 2 MB Bild → `("bluesky_post", False)`
  - `test_passende_kanaele_bild_falsche_endung_faellt_weg`
  - `test_kuerzen_an_wortgrenze_mit_auslassung` und `test_kuerzen_kurzer_text_bleibt`
  - `test_kuerzen_nie_laenger_als_grenze` – parametrisiert über 0, 1, 2, 300, 1024
  - `test_abschliessen_link_und_ki_zeile_ueberleben_kuerzen` – 5000 Zeichen, Grenze 300: endet mit `"\nhttps://example.invalid/x\nKI-generiert"`, Länge ≤ 300
  - `test_abschliessen_schlagworte_nur_wenn_sie_passen`
  - `test_abschliessen_wendet_hausstil_an` – langer Gedankenstrich wird gekürzt wie `stil.hausstil`
  - `test_ersatz_bluesky_aus_text_kurz`, `test_ersatz_telegram_mit_medium_1024`, `test_ersatz_devto_hat_titel`, `test_ersatz_youtube_titel_hoechstens_100`
  - `test_ersatz_ohne_ausgangstext_gibt_none`
  - `test_bildbeitrag_dokument_hat_genau_einen_leeren_platz` – `bildplaetze.finde(dok)` liefert einen Platz, `leer is True`, `verhaeltnis` `1:1` bzw. `4:5`

- [ ] **Step 2: Laufen lassen, rot sehen**

Run: `python -m pytest spaces/marketing/tests/test_kanaele.py -q -p no:cacheprovider --basetemp=C:/Users/User/AppData/Local/Temp/pytest-kanaele`
Expected: FAIL (`ModuleNotFoundError: spaces.marketing.claw.kanaele`)

- [ ] **Step 3: `claw/kanaele.py` schreiben** – reine Funktionen, kein Ein- und Ausgang.
- [ ] **Step 4: Laufen lassen, grün sehen** (gleicher Befehl). Expected: PASS
- [ ] **Step 5: Commit** – `git add spaces/marketing/claw/kanaele.py spaces/marketing/tests/test_kanaele.py`, `feat(marketing): tabelle art zu kanaele mit kuerzen und ersatz`

---

### Task 2: Verteiler-Router und Übergabe

**Files:**
- Create: `spaces/marketing/api/verteiler.py`
- Modify: `spaces/marketing/api/server.py` (Wächter `server.py:126-139`: Zeile `and not path.startswith("/api/verteiler/arbeiter/")`; nach `server.py:3530`: `app.include_router(_verteiler.router)` mit Kommentar wie die Nachbarn)
- Test: `spaces/marketing/tests/test_verteiler_api.py`

**Interfaces:**
- Consumes: `bilder._bild_schluessel`, `pult._schreiben/_lesen/_lesen_einer/_uuid_oder_404/lit`, `kanaele.*` (Task 1), `marketing.versandauftrag_anlegen` (`db/093`).
- Produces:
  - `router = APIRouter(prefix="/api/verteiler/arbeiter")`, `QUELLE = "verteiler"`
  - `verteiler_an() -> bool`, `kalender_an() -> bool` (genau `"an"` nach `strip().lower()`)
  - `marken() -> dict[str, kanaele.Marke]` aus `MARKETING_VERTEILER_MARKEN`
  - `stichtag() -> str | None` aus `MARKETING_VERTEILER_AB` (ISO 8601 mit Zone, sonst `None`)
  - `tag_je_marke() -> int` aus `MARKETING_VERTEILER_TAG_JE_MARKE` (0 bis 20, sonst 3)
  - `quelle(marke: str, art: str, kennung: str) -> str` – `verteiler:<marke>:<art>:<kennung>`
  - `_stueck(art: str, kennung: str) -> dict | None` – liest das Stück aus der Datenbank; in diesem Task nur das Gerüst mit einer Tabelle `LESER: dict[str, Callable[[str], dict | None]]`, die Tasks 3–5 füllen
  - `POST /abgeben`, Rumpf `{art, kennung, kanal, nachricht, betreff}` → `{"ok": bool, "id"?: str, "wiederholung"?: bool, "grund"?: str}`; Gründe als feste Wörter: `aus`, `unbekannt`, `kanal_nicht_erlaubt`, `zu_lang`, `schon_da`, `tagesgrenze`, sonst der Grund der DB-Funktion
  - `_abgeben_sql(st: dict, kanal: str, nachricht: str, betreff: str, grenze: int) -> str` – **eine** Anweisung `SELECT CASE WHEN <schon da> … WHEN <tagesgrenze> … ELSE marketing.versandauftrag_anlegen(…) END AS r`

- [ ] **Step 1: Tests schreiben** (`tests/test_verteiler_api.py`; Fixture wie `tests/test_auftrag_api.py:20-37`, dazu `monkeypatch.setenv` für die Schalter und `MARKETING_VERTEILER_MARKEN='{"marke-a":{"kanaele":["bluesky_post","mastodon_post"],"link":"https://example.invalid/a"}}'`; ein Test-Leser in `verteiler.LESER` per `monkeypatch.setitem`)
  - `test_ohne_bild_key_401` – alle Routen; `db.sql == []`
  - `test_ohne_x_api_key_erreichbar` – mit X-Bild-Key und ohne X-API-Key nicht 401 vom Wächter
  - `test_schalter_aus_abgeben_lehnt_ab_ohne_sql` – `MARKETING_VERTEILER` fehlt, `aus`, `AN `, `ja` → `{"ok": false, "grund": "aus"}`, `db.sql == []`
  - `test_abgeben_unbekanntes_stueck_404`
  - `test_abgeben_kanal_ausserhalb_der_marke_abgelehnt` – `discord_post` für `marke-a` → `kanal_nicht_erlaubt`, kein SQL mit `versandauftrag_anlegen`
  - `test_abgeben_kanal_nicht_fuer_art_abgelehnt` – `devto_post` für `bildbeitrag`
  - `test_abgeben_ignoriert_marke_im_rumpf` – Rumpf `marke: "marke-b"`; SQL trägt `verteiler:marke-a:`
  - `test_abgeben_zu_lang_422` – Nachricht über `grenze(kanal, mit_medium)`
  - `test_abgeben_ein_sql_mit_quelle_kanal_und_datei` – genau eine Anweisung; enthält `quelle`, `kanal`, `medien_datei`, `created_at`, `Europe/Berlin`, `versandauftrag_anlegen`
  - `test_abgeben_zweimal_legt_einmal_an` – zweite Antwort der FalscheDB `{"ok": false, "grund": "schon_da"}` wird durchgereicht
  - `test_abgeben_nach_teilen_von_hand_legt_nichts_an` – Doppel-Prüfung nennt `medien_datei` ohne Bedingung auf `quelle`
  - `test_abgeben_tagesgrenze_zaehlt_verschiedene_quellen_der_marke` – SQL zählt `count(DISTINCT quelle)` mit Präfix `verteiler:marke-a:` und lässt dieselbe `quelle` durch
  - `test_abgeben_tagesgrenze_null_lehnt_alles_ab`
  - `test_abgeben_reicht_grund_der_db_funktion_durch`
  - `test_quelle_form`

- [ ] **Step 2: rot sehen** – `python -m pytest spaces/marketing/tests/test_verteiler_api.py -q -p no:cacheprovider --basetemp=C:/Users/User/AppData/Local/Temp/pytest-kanaele` → FAIL (Modul fehlt)
- [ ] **Step 3: `api/verteiler.py` und die zwei Zeilen in `server.py` schreiben**
- [ ] **Step 4: grün sehen** – derselbe Befehl, dazu `spaces/marketing/tests/test_auftrag_api.py` (Wächter unverändert für die Nachbarn). Expected: PASS
- [ ] **Step 5: Commit** – `feat(marketing): verteiler-router mit uebergabe je kanal`

---

### Task 3: Textbeitrag von Anfang bis Freigabeseite

Kleinster Weg durch alles: ein fälliger Eintrag `post` einer Marke ohne Bild wird zu Kanaltexten und Versandaufträgen.

**Files:**
- Modify: `spaces/marketing/api/verteiler.py`, `spaces/marketing/claw/auftrag_texte.py`, `spaces/marketing/workers/auftrag_arbeiter.py`
- Test: `spaces/marketing/tests/test_verteiler_api.py`, `spaces/marketing/claw/tests/test_auftrag_texte.py` (bestehend, erweitern), `spaces/marketing/workers/tests/test_auftrag_arbeiter_verteiler.py`

**Interfaces:**
- Consumes: Task 1 und 2; `marketing.kampagnen_plan`, `marketing.kampagnen` (`db/071`, `095`, `103`); `marketing.plan_aendern(p_id, p_status, p_datum, p_titel, p_notiz, p_inhalt)` (`071:42`); `chat_worker.frage` über `shim_fragen` (`auftrag_arbeiter.py:69`).
- Produces (API):
  - `_faellig_sql(arten: Sequence[str], limit: int) -> str` – Eintrag `status IN ('geplant','verschoben')`, `datum` zwischen heute − 2 und heute (Europe/Berlin), Kampagne `status IN ('geplant','laeuft')`, Marke in `marken()`, Tagesgrenze: Einträge der Marke mit `status = 'erledigt'` und `geaendert_am` heute < `tag_je_marke()`; älteste zuerst
  - Leser `LESER["textbeitrag"]`: Kennung = Plan-ID; nur Einträge `art = 'post'`, Marke mit `bild == ""`; `texte = {titel, text_lang: notiz + Kernbotschaft, text_kurz: titel + Kernbotschaft gekürzt}`; kein Medium; `zeigt_person = False`
  - `GET /stuecke?limit=1` → `{"stuecke": [...]}` mit `{art, kennung, marke, titel, texte, medium, zeigt_person, link, schlagworte, kampagne, kanaele: [{kanal, mit_medium, grenze, titel_max, markdown}]}`; nur Kanäle ohne vorhandenen Versandauftrag mit dieser `quelle`; leer, wenn `verteiler_an()` falsch; Textbeiträge nur, wenn auch `kalender_an()`
  - `POST /abgeschlossen`, Rumpf `{art, kennung}` → `{"ok": bool, "stand"?: str}`; bei `textbeitrag`: `plan_aendern(id, 'erledigt', NULL, NULL, <notiz mit Vermerk>, NULL)` in einer Anweisung, nur wenn für jeden passenden Kanal ein Versandauftrag mit der `quelle` existiert
  - `VERMERK_AUSGEFUEHRT = "Automatisch ausgefuehrt am {datum}"` und `notiz_mit(notiz: str, satz: str) -> str | None` (`None`, wenn der Satz schon drinsteht oder 1000 Zeichen überschritten würden)
- Produces (Texte): `auftrag_texte.kanaltexte_prompt(stueck: dict, marke: str) -> tuple[str, str]` (System, Nachricht; nennt je Kanal Grenze, Titel ja/nein, Markdown ja/nein; verlangt JSON `{kanal: {nachricht, betreff}}`) und `auftrag_texte.kanaltexte_lesen(antwort: str, kanaele: list[dict]) -> dict[str, dict]` (nur bekannte Kanäle, nur nicht leere Nachricht ≤ Grenze, Titel ≤ `titel_max`, wirft nie)
- Produces (Arbeiter):
  - `class VerteilerApi` mit `PRAEFIX = "/api/verteiler/arbeiter"`, gleicher `_anfrage` wie `AuftragApi` (`auftrag_arbeiter.py:36-45`); Methoden `stuecke() -> list[dict]`, `abgeben(art, kennung, kanal, nachricht, betreff) -> dict`, `abgeschlossen(art, kennung) -> dict`
  - `kanaltexte_fragen(stueck: dict, fragen=shim_fragen, marke=marke_laden) -> dict[str, dict]` – ein Aufruf, bei unbrauchbarer Antwort einer nach `NOCH_EINMAL_PAUSE_S`; jede Ausnahme ergibt `{}`
  - `verteiler_runde(vapi, fragen=shim_fragen, marke=marke_laden) -> str` – `leer` | `verteilt` | `fehler`; je Kanal Modelltext oder `kanaele.ersatz`, dann `kanaele.abschliessen`, dann `abgeben`; danach `abgeschlossen`
  - `takt(api, vapi, fragen=shim_fragen) -> dict[str, str]` – `{"auftrag": ein_durchlauf(api, fragen), "verteiler": …}`, jeder Schritt in eigenem `try`
  - `main` ruft `takt` statt `ein_durchlauf` (`auftrag_arbeiter.py:219`)

- [ ] **Step 1: Tests schreiben**
  - API: `test_stuecke_schalter_aus_leer_ohne_sql`, `test_stuecke_textbeitrag_nur_mit_kalender_an`, `test_faellig_sql_nur_bestaetigte_kampagnen` (enthält `'geplant','laeuft'` und nie `vorschlag`), `test_faellig_sql_hoechstens_zwei_tage_zurueck`, `test_faellig_sql_zaehlt_erledigte_heute`, `test_stuecke_textbeitrag_ohne_marke_mit_bild`, `test_stuecke_nennt_nur_offene_kanaele`, `test_abgeschlossen_textbeitrag_setzt_erledigt_ueber_plan_aendern`, `test_abgeschlossen_wartet_auf_alle_kanaele`, `test_notiz_mit_satz_nur_einmal`, `test_notiz_mit_ueber_1000_gibt_none`
  - Texte: `test_kanaltexte_prompt_nennt_jede_grenze`, `test_kanaltexte_lesen_wirft_zu_lange_und_unbekannte_weg`, `test_kanaltexte_lesen_unbrauchbar_gibt_leer`
  - Arbeiter (`workers/tests/test_auftrag_arbeiter_verteiler.py`, Fake-`VerteilerApi` und `Claude` wie `test_auftrag_arbeiter.py:19-60`): `test_verteiler_runde_leer`, `test_verteiler_runde_ein_modellaufruf_fuer_alle_kanaele`, `test_verteiler_runde_unbrauchbar_fragt_einmal_neu`, `test_verteiler_runde_ohne_modell_nimmt_ersatz` (Claude wirft `TimeoutError` → jede `abgeben` mit Ersatz, Ergebnis `verteilt`), `test_verteiler_runde_teilweise_ersatz_nur_fuer_fehlende`, `test_verteiler_runde_haengt_link_und_ki_zeile_an`, `test_verteiler_runde_meldet_abgeschlossen_nach_allen_kanaelen`, `test_verteiler_runde_api_fehler_gibt_fehler`, `test_verteiler_runde_loggt_keine_texte` (`caplog` enthält weder Nachricht noch Prompt), `test_takt_fehler_im_verteiler_laesst_auftrag_laufen`
- [ ] **Step 2: rot sehen** – `python -m pytest spaces/marketing/tests/test_verteiler_api.py spaces/marketing/claw/tests/test_auftrag_texte.py spaces/marketing/workers/tests/test_auftrag_arbeiter_verteiler.py -q -p no:cacheprovider --basetemp=C:/Users/User/AppData/Local/Temp/pytest-kanaele` → FAIL
- [ ] **Step 3: Leser, `stuecke`, `abgeschlossen`, Prompt, `VerteilerApi`, `verteiler_runde`, `takt` schreiben**
- [ ] **Step 4: grün sehen** – derselbe Befehl plus `spaces/marketing/workers/tests/test_auftrag_arbeiter.py` (bestehendes Verhalten unverändert). Expected: PASS
- [ ] **Step 5: Commit** – `feat(marketing): textbeitrag aus dem kalender an alle passenden kanaele`

---

### Task 4: Bildbeitrag (Migration 122, nicht eingespielt)

**Files:**
- Create: `spaces/marketing/db/122_bildbeitrag.sql`, `spaces/marketing/db/rueckweg/122_bildbeitrag_zurueck.sql`, `spaces/marketing/db/verify_122.sql`
- Modify: `spaces/marketing/api/verteiler.py`, `spaces/marketing/workers/auftrag_arbeiter.py`
- Test: `spaces/marketing/tests/test_migration_122.py`, `spaces/marketing/tests/test_verteiler_kalender_api.py`, `spaces/marketing/workers/tests/test_auftrag_arbeiter_verteiler.py`

**Interfaces:**
- Consumes: `marketing.inhalte`, `marketing.inhalt_fassungen`, `marketing.bild_auftraege` (`db/056:17-38`), `marketing.pult_bild_einsetzen(uuid, jsonb, text)` in der Fassung von `db/080:231-290`, Hüllen-Muster aus `db/080:14-57`; `kanaele.bildbeitrag_dokument`.
- Produces (SQL, Kopf mit Regel „080 nie ohne danach 122."):
  - `marketing.verteiler_bildbeitrag_anlegen(p_mandant text, p_titel text, p_bloecke jsonb, p_plan uuid) RETURNS uuid` – sperrt den Plan-Eintrag (`FOR UPDATE`), lehnt ab, wenn `inhalt` schon gesetzt oder Marke ungleich; legt Inhalt `art = 'post'`, Status `entwurf`, Fassung 1 `format = 'bloecke'` und einen `bild_auftraege`-Satz (`urheber = 'system'`, `grund_fassung = 1`) an; setzt `kampagnen_plan.inhalt`
  - Umbenennung `pult_bild_einsetzen(uuid, jsonb, text)` → `_pult_bild_einsetzen_vor122` (nur wenn es das Ziel noch nicht gibt, wie `080:46-47`) und neue Hülle gleichen Namens: `art = 'post'` → Bild in den einen leeren Platz, Fassung + 1, Bildauftrag `fertig` mit Befund; sonst Original
  - Rückweg: Hülle und neue Funktion weg, `_pult_bild_einsetzen_vor122` zurückbenennen; Inhalte bleiben
  - `verify_122.sql`: Funktionen vorhanden, Hülle ruft für einen Newsletter das Original (Probe mit `RAISE EXCEPTION 'PROBE: …'` wie `verify_054.sql`)
- Produces (API):
  - `POST /kalender/{pid}/bild` → `{"ok": true, "inhalt": str}` | `{"ok": false, "grund": "aus" | "nicht_eingerichtet" | "nicht_faellig" | <DB-Grund>}`; prüft `to_regprocedure('marketing.verteiler_bildbeitrag_anlegen(text, text, jsonb, uuid)')` in derselben Anweisung
  - Leser `LESER["bildbeitrag"]`: Inhalt `art = 'post'` mit Plan-Verweis, letzter Bildauftrag `fertig`, `geaendert_am` nach `stichtag()`; Medium = eingesetztes Bild (Name aus `medien:`, Größe aus `MARKETING_BILD_ORDNER` wie `pult._datei_existiert`, `api/pult.py:396`), nur wenn für die Marke sichtbar (`medien_mandant.sicht`, `ist_fremd`)
- Produces (Arbeiter): `VerteilerApi.faellig() -> list[dict]`, `VerteilerApi.bild(pid) -> dict`; `kalender_runde(vapi) -> str` – in diesem Task nur `post` einer Marke mit `bild` → `bild(pid)`; Ergebnis `leer` | `bild` | `fehler`; `takt` ruft sie nach `verteiler_runde`

- [ ] **Step 1: Tests schreiben**
  - Migration statisch (`tests/test_migration_122.py`, Muster `tests/test_migration_121_rueckweg.py:24-33`): `test_122_kopf_nennt_regel_080`, `test_122_benennt_nur_um_wenn_noetig`, `test_122_neue_funktion_prueft_plan_und_marke`, `test_122_rueckweg_nennt_jede_neue_funktion`, `test_122_verify_prueft_huelle`, `test_122_keine_andere_funktion_ersetzt` (nur die zwei Namen werden `CREATE OR REPLACE`)
  - Migration live (nur mit `MARKETING_TEST_PG_BIN`, Kette bis 121 wie `test_migration_121_rueckweg.py:36-60`): `test_122_bildbeitrag_anlegen_und_einsetzen`, `test_122_zweites_anlegen_fuer_denselben_eintrag_scheitert`, `test_122_huelle_ruft_original_fuer_newsletter`, `test_122_rueckweg_stellt_original_her`, `test_122_post_taucht_nicht_in_newsletter_listen_auf` (Abfragen aus `db/080:301` und `053:223` liefern ihn nicht)
  - API: `test_kalender_bild_schalter_aus`, `test_kalender_bild_ohne_migration_nicht_eingerichtet`, `test_kalender_bild_ein_sql_mit_faelligkeit`, `test_kalender_bild_dokument_aus_bildbeitrag_dokument`, `test_stuecke_bildbeitrag_erst_nach_fertigem_bildauftrag`, `test_stuecke_bildbeitrag_bildpruefung_fehler_kein_stueck`, `test_stuecke_bildbeitrag_ohne_datei_kein_medium_kein_stueck`
  - Arbeiter: `test_kalender_runde_marke_mit_bild_ruft_bild`, `test_kalender_runde_marke_ohne_bild_ruft_nichts` (dort wirkt der Textbeitrag aus Task 3), `test_kalender_runde_nicht_eingerichtet_bleibt_ruhig`
- [ ] **Step 2: rot sehen** – `python -m pytest spaces/marketing/tests/test_migration_122.py spaces/marketing/tests/test_verteiler_kalender_api.py spaces/marketing/workers/tests/test_auftrag_arbeiter_verteiler.py -q -p no:cacheprovider --basetemp=C:/Users/User/AppData/Local/Temp/pytest-kanaele` → FAIL
- [ ] **Step 3: Migration, Rückweg, Nachweis, Route, Leser und Arbeiter-Schritt schreiben**
- [ ] **Step 4: grün sehen** – derselbe Befehl; mit gesetztem `MARKETING_TEST_PG_BIN` auch die Live-Tests. Dazu `python -m pytest spaces/marketing/tests -q -k "migration_12 or bilder" -p no:cacheprovider --basetemp=C:/Users/User/AppData/Local/Temp/pytest-kanaele`. Expected: PASS
- [ ] **Step 5: Commit** – `feat(marketing): bildbeitrag aus dem kalender, migration 122 nicht eingespielt`

---

### Task 5: Newsletter-Anriss und Reels

**Files:**
- Modify: `spaces/marketing/api/verteiler.py`
- Test: `spaces/marketing/tests/test_verteiler_api.py`

**Interfaces:**
- Consumes: `marketing.inhalte` (`freigegeben`, `entschieden_am`, `063:57`), `bloecke_mjml.versand_medien`/`text_fassung` (`claw/bloecke_mjml.py:410-430`) bzw. `seite_mail_dienst.versand` (`api/seite_mail_dienst.py:322-334`); `marketing.video_auftraege` (`072:8-27`); `auftrag.auftraege` (`096:10-36`), `auftrag.stand_setzen` (`096:182`); `medien_mandant.sicht`/`ist_fremd`.
- Produces:
  - Leser `LESER["teaser"]`: Newsletter `freigegeben`, `entschieden_am` nach `stichtag()`, Marke eingerichtet; `texte = {titel: betreff, text_kurz: vorschautext, text_lang: textfassung[:1300]}`; Medium = erstes Bild der Versandfassung, wenn für die Marke sichtbar
  - Leser `LESER["reel"]`: `video_auftraege.status = 'fertig'`, nicht archiviert, Briefing ohne Schlüssel `auftrag`, `geaendert_am` nach `stichtag()`; Medium `{name: datei, art: video, bytes, dauer_s, hochkant: True}` (Reels sind 9:16)
  - Leser `LESER["auftrag"]`: `von = 'marketing' AND an = 'marketing' AND art = 'reel' AND stand = 'erzeugt'`, `geaendert` nach `stichtag()`; Texte aus `ergebnis`; Medium aus dem verknüpften Reel; **nie** `von = 'sales'`
  - `POST /abgeschlossen` für `auftrag`: `stand_setzen(id, 'erzeugt', 'wartet_freigabe', …)`; `GET /stuecke` setzt nebenbei in einer Anweisung `wartet_freigabe → fertig` für eigene Aufträge, deren Versandaufträge alle nicht mehr `offen` sind (eigene Route `POST /aufraeumen` nur, wenn `_lesen` das nicht darf – dann im Arbeiter nach `verteiler_runde` rufen)
  - `stuecke` reiht die Arten in fester Folge: `auftrag`, `reel`, `teaser`, `bildbeitrag`, `textbeitrag`

- [ ] **Step 1: Tests schreiben**
  - `test_stuecke_teaser_nur_freigegeben_nach_stichtag`, `test_stuecke_teaser_ohne_stichtag_leer`, `test_stuecke_teaser_texte_aus_versandfassung`, `test_stuecke_teaser_bild_zu_gross_kanal_ohne_bild`
  - `test_stuecke_fremdes_bild_geht_nicht_mit`
  - `test_stuecke_reel_ohne_auftrag_nur_fertig_und_nicht_archiviert`, `test_stuecke_reel_mit_briefing_auftrag_ausgeschlossen`, `test_stuecke_reel_youtube_nur_bis_180_s`
  - `test_stuecke_auftrag_nur_von_marketing`, `test_stuecke_auftrag_von_sales_nie` (SQL nennt `von = 'marketing'`; Leser mit Sales-Zeile liefert `None`)
  - `test_abgeschlossen_auftrag_setzt_wartet_freigabe`, `test_auftrag_fertig_erst_wenn_kein_versandauftrag_offen`
  - `test_stuecke_reihenfolge_der_arten`
- [ ] **Step 2: rot sehen** – `python -m pytest spaces/marketing/tests/test_verteiler_api.py -q -p no:cacheprovider --basetemp=C:/Users/User/AppData/Local/Temp/pytest-kanaele` → FAIL
- [ ] **Step 3: drei Leser und Stand-Wechsel schreiben**
- [ ] **Step 4: grün sehen** – derselbe Befehl plus `spaces/marketing/tests/test_auftrag_api.py spaces/marketing/tests/test_oberflaeche_teilen.py`. Expected: PASS
- [ ] **Step 5: Commit** – `feat(marketing): verteiler fuer newsletter-anriss und reels`

---

### Task 6: Kalender-Ausführung für Video, Newsletter und den Rest

**Files:**
- Modify: `spaces/marketing/api/verteiler.py`, `spaces/marketing/api/pult.py` (`inhalt_aus_vorlage`, `api/pult.py:503-530`: Rumpf nach `newsletter_anlegen` herauslösen), `spaces/marketing/workers/auftrag_arbeiter.py`
- Test: `spaces/marketing/tests/test_verteiler_kalender_api.py`, `spaces/marketing/tests/test_pult_api.py` (nur bestehende Tests laufen lassen), `spaces/marketing/workers/tests/test_auftrag_arbeiter_verteiler.py`

**Interfaces:**
- Consumes: `kostenschalter.an()` (`api/kostenschalter.py:18`), `auftrag.anlegen(p_von, p_an, p_laden, p_mandant, p_art, p_eingabe, p_eltern) RETURNS uuid` (`096:42`), `chat._chat_senden(i, nachricht, kontext)` (`api/chat.py:134`).
- Produces:
  - `pult.newsletter_anlegen(vorlage: str, titel: str, mandant: str) -> str` – derselbe Ablauf wie heute in `inhalt_aus_vorlage` (Vorlage prüfen, Collage oder Blöcke, `HTTPException` wie bisher); `inhalt_aus_vorlage` ruft sie
  - `GET /kalender/faellig?limit=1` → `{"eintraege": [{id, marke, datum, art, titel, notiz, kampagne, bild}]}` über `_faellig_sql` mit allen Arten außer `post` ohne Bild (das macht der Textbeitrag)
  - `POST /kalender/{pid}/video` → `{"ok": true, "auftrag": str}` | `{"ok": false, "grund": "aus" | "kostenschalter" | "nicht_faellig" | "schon_da" | <DB-Grund>}`; in einer Anweisung: fällig, kein Auftrag mit `eingabe->>'plan' = pid`, dann `auftrag.anlegen('marketing','marketing',<marke>,<marke>,'reel', {"thema": titel, "notiz": notiz, "plan": pid})` und `plan_aendern(…'erledigt'…)`
  - `POST /kalender/{pid}/newsletter` → `{"ok": true, "inhalt": str}` | `{"ok": false, "grund": "aus" | "keine_vorlage" | "nicht_faellig" | "schon_da"}`; `newsletter_anlegen` mit `Marke.newsletter_vorlage`, danach `_chat_senden(i, <fester Satz mit Titel und Notiz>, {})`, dann `plan_aendern(pid, 'erledigt', NULL, NULL, <notiz>, i)` – Sicherung über `kampagnen_plan.inhalt IS NULL` unter Sperre
  - `POST /kalender/{pid}/vermerk`, Rumpf `{"satz": "kostenschalter" | "nicht_automatisch" | "keine_vorlage" | "bild_nicht_eingerichtet"}` → `{"ok": bool}`; nur feste Sätze aus `VERMERKE: dict[str, str]`, über `notiz_mit`
  - Arbeiter: `VerteilerApi.video(pid)`, `.newsletter(pid)`, `.vermerk(pid, satz)`; `kalender_runde` vollständig: `video` → `video`, Grund `kostenschalter` → `vermerk`; `newsletter` → `newsletter`, Grund `keine_vorlage` → `vermerk`; `podcast`, `aktion`, `sales`, `sonstiges` → `vermerk("nicht_automatisch")`; höchstens ein Eintrag je Takt; Ergebnis `leer` | `bild` | `video` | `newsletter` | `vermerk` | `fehler`

- [ ] **Step 1: Tests schreiben**
  - API: `test_kalender_faellig_schalter_aus_leer`, `test_kalender_faellig_ohne_post_ohne_bild`, `test_kalender_video_ohne_kostenschalter_legt_nichts_an` (kein SQL mit `auftrag.anlegen`), `test_kalender_video_ein_sql_mit_plan_sicherung`, `test_kalender_video_laden_und_mandant_aus_eintrag`, `test_kalender_video_reicht_tagesgrenze_des_auftragsbuchs_durch`, `test_kalender_newsletter_ohne_vorlage`, `test_kalender_newsletter_legt_an_chattet_und_erledigt`, `test_kalender_newsletter_zweimal_schon_da`, `test_kalender_vermerk_nur_feste_saetze` (freier Text → 422), `test_kalender_vermerk_nur_einmal`, `test_verteiler_schreibt_nie_werkbank` (keine Anweisung des Moduls nennt `video_werke` oder `werkbank`)
  - Pult: `python -m pytest spaces/marketing/tests/test_pult_api.py -q -k vorlage` bleibt grün
  - Arbeiter: `test_kalender_runde_video`, `test_kalender_runde_video_kostenschalter_vermerkt`, `test_kalender_runde_newsletter`, `test_kalender_runde_newsletter_ohne_vorlage_vermerkt`, `test_kalender_runde_podcast_nur_vermerk`, `test_kalender_runde_hoechstens_ein_eintrag`, `test_kalender_runde_api_fehler_gibt_fehler`
- [ ] **Step 2: rot sehen** – `python -m pytest spaces/marketing/tests/test_verteiler_kalender_api.py spaces/marketing/workers/tests/test_auftrag_arbeiter_verteiler.py -q -p no:cacheprovider --basetemp=C:/Users/User/AppData/Local/Temp/pytest-kanaele` → FAIL
- [ ] **Step 3: `newsletter_anlegen` herauslösen, Routen und Arbeiter-Schritte schreiben**
- [ ] **Step 4: grün sehen** – derselbe Befehl plus `spaces/marketing/tests/test_pult_api.py spaces/marketing/tests/test_plan_api.py`. Expected: PASS
- [ ] **Step 5: Commit** – `feat(marketing): kalender fuehrt video, newsletter und vermerke aus`

---

### Task 7: Doku und Ausroll-Liste

**Files:**
- Modify: `spaces/marketing/STATUS.md` (Abschnitte „## HTTP routes" und „## Migrations": neue Routen, 122 als „Datei, nicht eingespielt"), `spaces/marketing/README.md` (Schalter und Einstellungen aus Spec 7.6), `spaces/marketing/claw/scripts/marketing-dienste-starten.ps1` (nur der `Was`-Text des Auftrags-Arbeiters, `:203`: „… dazu Verteiler und Kalender, beide per Schalter an der API")
- Create: `docs/operations/2026-12-25-kanaele-beliefern-ausrollen.md`

**Interfaces:** keine neuen. Die Ausroll-Liste folgt Spec 9 und 10: je Schritt Befehl, Prüfung, Rückweg und „braucht das Wort des Betreibers"; Migration 122 mit Probe (`BEGIN; \i 122; \i verify_122.sql; ROLLBACK;`) als eigener Schritt; Hinweis „080 nie ohne danach 122".

- [ ] **Step 1: Doku schreiben**
- [ ] **Step 2: Gesamtlauf** – `python -m pytest spaces/marketing -q -p no:cacheprovider --basetemp=C:/Users/User/AppData/Local/Temp/pytest-kanaele`. Expected: alles grün außer dem vorbestehend roten `test_cockpit_contract.py`; neue Fehlschläge sind ein Blocker.
- [ ] **Step 3: Namensprüfung** – `git diff master --name-only` und `git grep -n -i -E "example\.invalid|marke-a"` nur in Tests; keine echten Marken, Namen, Anbieter.
- [ ] **Step 4: Commit** – `docs(marketing): verteiler und kalender in status, readme und ausroll-liste`

---

## Self-Review

- Spec 7.2 (eine Stelle) → Task 1. 7.4 Verteiler → Task 2, 3, 5. 7.5 Kalender → Task 3 (Text), 4 (Bild), 6 (Rest). 7.6 Schalter → Task 2. 7.7 Zustand, Migration 122 → Task 4. 7.8 Kosten → Task 3 (ein Aufruf je Stück), Task 6 (Kosten-Schalter). 7.9 Fehler → Tests in Task 3 und 6. Ausrollen und Wort des Betreibers → Task 7.
- Nicht gebaut, mit Absicht: Podcast auf Kanälen, Werkbank-Aufträge aus dem Kalender, Einreichen von Newslettern, neue Plattformen.
- Offen bis zur Antwort des Betreibers (Spec 11): welche Marken, ob Reels ohne Auftrag verteilt werden, Kalender-Videos ohne Kosten-Schalter. Der Code hängt davon nicht ab; es sind Einstellungen.
