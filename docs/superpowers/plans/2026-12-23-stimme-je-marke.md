# Stimme je Marke anschließen Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Die auf der Markenseite gewählte Stimme gilt als Vorgabe für alle bezahlt vertonten Videos der Marke, und die Auswahl dort ist eine Auswahlliste mit Hörprobe.

**Architecture:** Das meiste steht seit dem Video-Setup je Marke (Migration 117): Feld `stimme` im Setup, Liste der gemeldeten Stimmen, Abruf der Stimmenliste des Kontos, Sprechen mit `konto:<kennung>`, die fertige Regel `claw/video_setup.stimme_fuer`. Dieser Plan baut nur den Anschluss, den Aufgabe 9 des Plans vom 16.12. ausgelassen hat, und nur für die Stimme: Die API hängt das Setup an jedes Werk, der Werkbank-Arbeiter bestimmt die Stimme mit `stimme_fuer` und meldet die Stimmenliste des Kontos, die Markenseite zeigt eine Auswahlliste statt Knöpfen.

**Tech Stack:** Python 3, FastAPI, pytest; kein neues Paket, keine Migration.

**Spec:** `docs/superpowers/specs/2026-12-16-video-setup-je-marke-design.md` (Grundlage) und der abgenommene Kurzentwurf unten.

## Kurzentwurf (abgenommen am 23.12.2026, Festlegung der Koordination im Auftrag des Betreibers)

- Auswahlliste mit Hörprobe im Abschnitt „Video“ der Markenseite. Die Hörprobe spielt nur die fertige Probe des Anbieters; beim Auswählen wird nichts erzeugt.
- Die Liste meldet der Werkbank-Arbeiter: beim Start und höchstens einmal je Stunde. Schlägt der Abruf fehl, bleibt die alte Liste stehen.
- Leer heißt „wie im Markenprofil“.
- Reihenfolge: Wahl an der Szene, Wahl am Video, Auswahl der Marke, Markenprofil, Standard.
- Eine ausdrücklich gewählte, aber unbekannte Stimme lässt das Video mit Hinweis warten; nie wird still mit einer anderen gesprochen.
- Keine Migration. Nur die Stimme; Figur, Rahmen und Ordner aus dem Setup bleiben draußen.

**Wege, die geprüft und verworfen wurden:** (a) Die Liste beim Öffnen der Markenseite von der API abrufen lassen: die API am Mini-PC hat den Schlüssel des Anbieters nicht und soll ihn nicht bekommen. (b) Die Stimme der Marke in das Feld des Markenprofils schreiben: dort gilt das Namensmuster aus Migration 116, eine Kennung des Kontos passt nicht hinein.

## Global Constraints

- Das Repository ist öffentlich: „Betreiber“ schreiben. In neuem Code, neuen Tests, Texten und Commit-Nachrichten keine Namen von Personen, Marken, Rechnern, Stimmen oder Diensten. Vorhandene Namen (Modul `konto_stimmen`, Einstellungsnamen, Konstanten) bleiben, wie sie sind, und dürfen benutzt werden.
- Kein Test ruft den Stimm-Anbieter, die echte Datenbank oder einen laufenden Dienst. Abrufe werden eingespritzt (`oeffnen`, `konto_stimmen=`, `stimmen=`).
- Keine Migration, keine Änderung an `spaces/marketing/db/`.
- Nur die Stimme: `video_setup.werte`, Figur, Rahmen, Foliensatz und Ordner aus dem Setup werden vom Arbeiter weiter nicht gelesen.
- Der Schlüssel des Anbieters steht in keiner Logzeile, keinem Fehlertext, keiner Meldung.
- Python: `C:\Users\User\Desktop\Vibemind_V1\.venv\Scripts\python.exe`. Tests laufen aus dem Wurzelordner des Arbeitsbaums: `python -m pytest <datei> -q -p no:cacheprovider --basetemp C:/Users/User/AppData/Local/Temp/claude/pt-stimme`.
- Stil der Datei übernehmen (deutsche Namen, Umlaute in Code-Kommentaren als ae/oe/ue, Zeilen bis 120 Zeichen).
- Conventional Commits, Abschluss jeder Nachricht mit der Zeile `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`. Commit nur der Dateien der Aufgabe, je Pfad (`git add <pfad>`), nie `git commit -a`, nie `git stash`, kein Push.
- Vorhandene Tests der berührten Dateien bleiben grün; ein vorhandener Test wird nur geändert, wenn er genau das alte Verhalten festhält, das diese Aufgabe ausdrücklich ersetzt.

## Review Focus

1. Das Setup einer Marke lässt sich nicht lesen (`{"nicht_lesbar": True}`): das Video wartet mit Hinweis und spricht nicht, auch nicht mit der Stimme des Markenprofils. Test in Aufgabe 2.
2. Die Stimmenliste des Kontos ließ sich seit dem Start nie lesen, die Marke hat `konto:<kennung>` gewählt: das Video wartet mit Hinweis, es wird nichts gesprochen und nichts gezählt. Test in Aufgabe 3.
3. Der Arbeiter spricht über den Sprech-Dienst (nicht direkt beim Anbieter) oder ist auf „nur lokal“ gestellt: die Liste wird nicht abgerufen, eine Wahl `konto:<kennung>` wartet. Test in Aufgabe 3.
4. Zwei Videos derselben Marke in einem Abruf von `/arbeit`: das Setup wird einmal gelesen; ein Video ohne Marke löst kein Lesen aus. Test in Aufgabe 1.
5. Im Setup steht eine Stimme, die die gemeldete Liste nicht (mehr) kennt: sie bleibt in der Auswahlliste gewählt, Speichern behält sie. Test in Aufgabe 4.

---

### Task 1: API hängt das Setup der Marke an jedes Werk

**Files:**
- Modify: `spaces/marketing/api/werkbank.py` (Funktion `arbeit`, etwa Zeile 470 bis 499)
- Test: `spaces/marketing/tests/test_werkbank_api.py`

**Interfaces:**
- Consumes: `spaces.marketing.api.video_setup.fuer_arbeit(mandant: str) -> dict | None` (wirft nie; `None` nur, wenn Migration 117 fehlt; sonst das Setup der Marke als dict oder `{"nicht_lesbar": True}`).
- Produces: Jedes Werk in der Antwort von `GET /api/werkbank/arbeiter/arbeit` trägt den Schlüssel `setup` (dict) genau dann, wenn `fuer_arbeit` für seine Marke nicht `None` gab. Ohne Marke oder bei `None` fehlt der Schlüssel. Aufgabe 2 liest `werk["setup"]["stimme"]` und `werk["setup"]["nicht_lesbar"]`.

- [ ] **Step 1: Tests schreiben** (im Stil der vorhandenen Tests zu `arbeit` in dieser Datei; `video_setup.fuer_arbeit` per `monkeypatch` ersetzen und die Aufrufe zählen):
  - `test_arbeit_haengt_setup_der_marke_an`: `fuer_arbeit` gibt `{"stimme": "konto:AbCdEfGh12", "figur": None}` → das Werk trägt genau dieses dict unter `setup`.
  - `test_arbeit_ohne_117_kein_setup`: `fuer_arbeit` gibt `None` → der Schlüssel `setup` fehlt im Werk.
  - `test_arbeit_setup_nicht_lesbar_geht_durch`: `fuer_arbeit` gibt `{"nicht_lesbar": True}` → `werk["setup"] == {"nicht_lesbar": True}`.
  - `test_arbeit_liest_setup_einmal_je_marke`: zwei Werke derselben Marke, ein drittes ohne Marke → `fuer_arbeit` genau einmal aufgerufen; das dritte Werk hat keinen Schlüssel `setup`; die beiden ersten tragen je ein eigenes dict (nicht dasselbe Objekt).
- [ ] **Step 2: Tests laufen lassen, sie müssen scheitern** (`KeyError: 'setup'` oder falsche Anzahl).
- [ ] **Step 3: Umsetzen.** In `arbeit` je Marke einmal `video_setup.fuer_arbeit` rufen (Zwischenspeicher im Aufruf, wie `aussprache`), das Ergebnis als Kopie unter `setup` an das Werk hängen. `api/video_setup.py` importiert `api/marke.py`; entsteht ein Kreis-Import, den Import in die Funktion legen. Docstring von `arbeit` um einen Satz zu `setup` ergänzen.
- [ ] **Step 4: Tests laufen lassen:** die vier neuen und die ganze Datei `test_werkbank_api.py`, dazu `test_chat_sperre_werkbank.py`. Erwartet: alle grün.
- [ ] **Step 5: Commit** `feat(marketing): Werkbank-Arbeit traegt das Video-Setup der Marke`.

### Task 2: Arbeiter bestimmt die Stimme mit der Stufe der Marke

**Files:**
- Modify: `spaces/marketing/workers/werkbank_arbeiter.py` (`_Lauf.__init__`, `stimme_bestimmen` etwa Zeile 1388, `_stimme_fehlt` etwa Zeile 1439, die drei Aufrufer von `stimme_bestimmen` etwa Zeile 1653, 1698, 1711, Konstanten bei Zeile 66)
- Test: `spaces/marketing/workers/tests/test_werkbank_arbeiter.py`

**Interfaces:**
- Consumes: `werk["setup"]` aus Aufgabe 1; `spaces.marketing.claw.video_setup.stimme_fuer(werk, szene, namen, konto, *, standard_ersatz=False) -> tuple[str, bool]`, `video_setup.KONTO_PRAEFIX`, `video_setup.KONTO_MUSTER`, `video_setup.SETUP_NICHT_LESBAR`.
- Produces: `_Lauf.konto: frozenset[str] | None`, Vorgabe `frozenset()` (keine Stimme des Kontos bekannt; `None` = nicht feststellbar). Aufgabe 3 füllt es. `stimme_bestimmen(werk, szene, stimmen, konto=frozenset()) -> tuple[str, bool]`.

- [ ] **Step 1: Tests schreiben:**
  - `test_stimme_bestimmen_nimmt_die_stimme_der_marke`: `werk = {"stimme": "anna", "setup": {"stimme": "konto:AbCdEfGh12"}}`, `konto = frozenset({"AbCdEfGh12"})` → `("konto:AbCdEfGh12", False)`.
  - `test_stimme_bestimmen_wahl_am_werk_geht_vor_marke`: zusätzlich `werk["stimme_wahl"] = "berta"`, `stimmen.namen` enthält `berta` → `("berta", False)`; die Wahl der Szene geht vor beiden.
  - `test_stimme_bestimmen_unbekannte_konto_stimme_wartet`: Kennung nicht in `konto` → `(..., True)`; mit `konto=None` ebenfalls `True`; mit der Vorgabe `frozenset()` ebenfalls `True`.
  - `test_stimme_bestimmen_ohne_setup_wie_bisher`: die Fälle der vorhandenen Tests zu `stimme_bestimmen` gelten unverändert (Markenprofil, `standard_ersatz`).
  - `test_konto_stimme_fehlt_gibt_hinweis_und_spricht_nicht` (Durchlauf-Test im Stil der vorhandenen Tests zur Stimmwahl): Werk mit `setup.stimme = "konto:AbCdEfGh12"`, `c.konto = frozenset()` → kein Aufruf von `sprechen`, kein `szene_nehmen`, keine Buchung im Tageszähler, genau ein Hinweis mit dem Satz `SATZ_KONTO_STIMME`; ein zweiter Durchlauf am selben Tag schreibt keinen zweiten Hinweis.
  - `test_setup_nicht_lesbar_wartet_und_spricht_nicht`: Werk mit `setup = {"nicht_lesbar": True}` und Markenprofil-Stimme → kein `sprechen`, kein `szene_nehmen`, keine Buchung, ein Hinweis mit `SATZ_SETUP_NICHT_LESBAR` (einmal je Werk und Tag).
  - `test_konto_stimme_wird_gesprochen`: `c.konto` enthält die Kennung → `sprechen` bekommt als Stimme genau `"konto:AbCdEfGh12"`, und dieselbe Zeichenkette wird der API als gesprochene Stimme gemeldet.
- [ ] **Step 2: Tests laufen lassen, sie müssen scheitern.**
- [ ] **Step 3: Umsetzen.**
  - `stimme_bestimmen` ruft `video_setup.stimme_fuer(werk, szene, stimmen.namen, konto, standard_ersatz=stimmen.standard_ersatz)`. Die drei Aufrufer übergeben `c.konto`.
  - `_Lauf.__init__` setzt `self.konto = frozenset()`.
  - Neue Konstanten neben `SATZ_STIMME`: `SATZ_KONTO_STIMME = "Die für die Marke gewählte Stimme kennt der Sprech-Rechner gerade nicht. Das Video wartet, bis sie wieder gemeldet ist oder an der Marke eine andere gewählt wird."` und `SATZ_SETUP_NICHT_LESBAR = "Die Video-Einstellungen der Marke lassen sich gerade nicht lesen. Das Video wartet."` (Schreibweise der Umlaute wie bei `SATZ_STIMME` in der Datei).
  - `_stimme_fehlt`: beginnt der Name mit `KONTO_PRAEFIX` und genügt der Rest `KONTO_MUSTER`, Hinweis `SATZ_KONTO_STIMME` unter dem Schlüssel `stimme_konto_<JJJJ_MM_TT>_<kennung kleingeschrieben, erste 24 Zeichen>` (die API nimmt Schlüssel bis 60 Zeichen); Rückgabe weiter `"stimme_fehlt"`.
  - Setup nicht lesbar: an der Stelle, an der heute vor Tagesgrenze und Nehmen die Stimmwahl geprüft wird (etwa Zeile 1697), zuerst prüfen, ob `werk.get("setup")` ein dict mit `nicht_lesbar is True` ist; dann `_tag_hinweis` mit Schlüssel `setup_nicht_lesbar_<JJJJ_MM_TT>` und `SATZ_SETUP_NICHT_LESBAR`, Rückgabe `"wartet"`. Dieselbe Prüfung nach `szene_nehmen` ist nicht nötig, weil davor nichts genommen wird.
- [ ] **Step 4: Tests laufen lassen:** die ganze Datei `test_werkbank_arbeiter.py`. Erwartet: alle grün.
- [ ] **Step 5: Commit** `feat(marketing): Werkbank spricht mit der Stimme der Marke`.

### Task 3: Arbeiter liest und meldet die Stimmenliste des Kontos

**Files:**
- Modify: `spaces/marketing/workers/werkbank_arbeiter.py` (`_Lauf.__init__`, neue Funktion `_konto_feststellen`, Aufruf neben `_stimmen_feststellen` etwa Zeile 1855, Vorgabe im Gedächtnis `_gedaechtnis`)
- Modify: `spaces/marketing/workers/werkbank_api.py` (neue Methode neben `stimmen`, etwa Zeile 114)
- Modify: `docs/operations/2026-12-16-video-setup-je-marke-ausrollen.md` (neuer Abschnitt am Ende)
- Test: `spaces/marketing/workers/tests/test_werkbank_arbeiter.py`, `spaces/marketing/workers/tests/test_werkbank_api_client.py`

**Interfaces:**
- Consumes: `_Lauf.konto` aus Aufgabe 2; `spaces.marketing.workers.konto_stimmen.liste() -> list[dict]` (wirft `konto_stimmen.KontoFehler`), `konto_stimmen.kennungen(stimmen) -> frozenset[str]`; `spaces.marketing.claw.video_setup.konto_stimmen_melden(api, schluessel, stimmen, oeffnen=None) -> bool`; `video_stimme.direkt_elevenlabs() -> bool`; `werkbank_arbeiter.nur_lokal() -> bool`.
- Produces: `WerkbankApi.konto_stimmen(stimmen: list[dict]) -> bool`; `_Lauf(..., konto_stimmen=None)` (einspritzbare Quelle `() -> list[dict]`); `_konto_feststellen(c) -> None`; Konstanten `KONTO_ABSTAND_S = 3600`, `KONTO_FEHLER_ABSTAND_S = 600`, `KONTO_MELDEN_MAX = 500`.

- [ ] **Step 1: Tests schreiben.** Arbeiter (Quelle und Uhr eingespritzt, wie die vorhandenen Tests `jetzt` einspritzen):
  - `test_konto_liste_beim_ersten_durchlauf_gelesen_und_gemeldet`: Quelle gibt zwei Stimmen → `c.konto` enthält beide Kennungen, `api.konto_stimmen` bekam genau diese Liste.
  - `test_konto_liste_hoechstens_einmal_je_stunde`: zweiter Durchlauf 3599 s später → Quelle nicht erneut gerufen, `c.konto` unverändert; bei 3600 s wird neu gelesen.
  - `test_konto_liste_fehler_laesst_die_alte_stehen`: erst Erfolg, eine Stunde später wirft die Quelle `KontoFehler` → `c.konto` behält die alten Kennungen, `api.konto_stimmen` wird nicht gerufen; der nächste Versuch kommt nach 600 s, nicht früher.
  - `test_konto_liste_nie_gelesen_ist_nicht_feststellbar`: die Quelle wirft schon beim ersten Mal → `c.konto is None`; ein Werk mit `setup.stimme = "konto:AbCdEfGh12"` wartet mit Hinweis, kein `sprechen`, keine Buchung.
  - `test_konto_liste_nicht_auf_dem_weg_ueber_den_sprech_dienst`: `direkt_elevenlabs()` falsch → Quelle nie gerufen, `c.konto == frozenset()`.
  - `test_konto_liste_nicht_bei_nur_lokal`: Schalter `WERKBANK_STIMME_NUR_LOKAL=1` → Quelle nie gerufen, `c.konto == frozenset()`.
  - `test_konto_melden_scheitert_kostet_den_durchlauf_nicht`: `api.konto_stimmen` wirft oder gibt `False` → `c.konto` ist trotzdem gesetzt, der Durchlauf läuft weiter, eine Logzeile je Wechsel, keine zweite beim gleichen Fehler.
  - `test_konto_log_ohne_schluessel`: der Text einer Ausnahme der Quelle enthält eine Zeichenkette, die wie ein Schlüssel aussieht → sie steht in keiner Logzeile (`caplog`); geloggt wird nur der Name der Ausnahmeklasse.
  - `test_ohne_eingespritzte_quelle_und_eingespritztem_sprechen_kein_abruf`: `_Lauf` mit eingespritztem `sprechen` und ohne `konto_stimmen` → keine Quelle, `c.konto == frozenset()` (so ruft kein vorhandener Test den Anbieter).

  API-Zugang: `test_konto_stimmen_meldet_ueber_video_setup` (im Stil des Tests zu `stimmen`): die Methode ruft den Weg `video_setup.PFAD_KONTO_STIMMEN` mit `{"stimmen": [...]}` und dem Schlüssel des Arbeiters und gibt `True` bei Status 200, `False` bei einem Fehler (wirft nicht).
- [ ] **Step 2: Tests laufen lassen, sie müssen scheitern.**
- [ ] **Step 3: Umsetzen.**
  - `WerkbankApi.konto_stimmen`: reicht an `claw.video_setup.konto_stimmen_melden` durch, mit Adresse und Schlüssel dieses Zugangs.
  - `_Lauf.__init__`: Parameter `konto_stimmen=None`; im Betrieb (`sprechen is szene_sprechen` und nichts eingespritzt) die Quelle `konto_stimmen.liste`.
  - `_konto_feststellen(c)`: ohne Quelle, nicht auf dem direkten Weg oder bei `nur_lokal()` bleibt `c.konto = frozenset()` und es wird nichts gelesen. Sonst Stand im Gedächtnis des Arbeiters (überlebt die Durchläufe): gelesen wird beim ersten Mal und wenn `c.jetzt()` den vermerkten nächsten Zeitpunkt erreicht hat. Erfolg: Kennungen merken, höchstens `KONTO_MELDEN_MAX` Stimmen melden, nächster Zeitpunkt `+ KONTO_ABSTAND_S`. Fehler beim Lesen: alte Kennungen behalten (nie gelesen: `None`), nichts melden, nächster Zeitpunkt `+ KONTO_FEHLER_ABSTAND_S`. Logzeilen nur mit dem Namen der Ausnahmeklasse, eine je Wechsel (wie `stimmen_fehler`). Am Ende `c.konto` aus dem Gedächtnis setzen. Die Funktion wirft nie.
  - Aufruf direkt nach `_stimmen_feststellen(c)`.
  - Ausroll-Liste: neuer Abschnitt „Nachtrag 23.12.2026: Stimme je Marke angeschlossen“ mit: was neu wirkt (eine an der Marke gewählte Stimme gilt ab dem Neustart für alle bezahlt vertonten Videos der Marke), Reihenfolge (API am Rechner der Datenbank und am PC neu starten, danach Werkbank-Arbeiter), dass der erste Durchlauf des Arbeiters die Stimmenliste beim Anbieter liest (lesender Aufruf, danach höchstens einmal je Stunde) und das Ja des Betreibers braucht, Prüfung (Markenseite zeigt die Stimmen in der Auswahlliste) und Rückweg (Stimme an der Marke auf „wie im Markenprofil“ stellen wirkt sofort; ganz zurück: vorigen Stand auschecken und dieselben Dienste neu starten; keine Datenbank-Schritte).
- [ ] **Step 4: Tests laufen lassen:** `test_werkbank_arbeiter.py`, `test_werkbank_api_client.py`, `test_konto_stimmen.py`, `spaces/marketing/claw/tests/test_video_setup.py`. Erwartet: alle grün.
- [ ] **Step 5: Commit** `feat(marketing): Werkbank meldet die Stimmenliste des Kontos`.

### Task 4: Markenseite zeigt die Stimmen als Auswahlliste mit Hörprobe

**Files:**
- Modify: `spaces/marketing/api/oberflaeche/marke_video.py` (`_stimme` etwa Zeile 403, `_radio`, `STIMMEN_OFFEN_MAX`, `TEXTE` deutsch und englisch)
- Test: `spaces/marketing/tests/test_oberflaeche_marke_video.py`

**Interfaces:**
- Consumes: `_option(wert, text, aktuell) -> str`, `probe_adresse(firma, kennung) -> str | None`, `video_setup.STIMME_MUSTER`, das Formularfeld `stimme` (unverändert; `speichern` bleibt, wie es ist).
- Produces: nur HTML. Das Feld heißt weiter `stimme`, die Werte sind weiter `""` und `konto:<kennung>`.

- [ ] **Step 1: Tests schreiben** (im Stil der vorhandenen Tests dieser Datei; vorhandene Tests, die Radioknöpfe prüfen, auf die Auswahlliste umstellen):
  - `test_stimme_ist_eine_auswahlliste`: der Abschnitt enthält genau ein `<select name="stimme">` und kein `type="radio"` mit `name="stimme"`; erste Option Wert `""` mit dem Text „wie im Markenprofil“; je gemeldeter Stimme eine Option mit Wert `konto:<kennung>` und Beschriftung „Name · Art · Sprache“.
  - `test_gewaehlte_stimme_ist_ausgewaehlt`: `setup.stimme = "konto:<kennung>"` → genau diese Option trägt `selected`; ohne Stimme im Setup trägt die leere Option `selected`.
  - `test_unbekannte_gewaehlte_stimme_bleibt_waehlbar`: `setup.stimme = "anna"` (nicht in der Liste) → eigene Option mit Wert `anna`, `selected`; genau eine Option trägt `selected`.
  - `test_hoerproben_stehen_unter_der_auswahl`: Stimmen mit `hoerprobe is True` haben in einem `<details>` mit der Überschrift „Hörproben“ je ein `<audio controls preload="none">` mit der signierten Adresse und dem Namen daneben; Stimmen ohne Hörprobe stehen dort nicht; gibt es keine einzige Hörprobe, fehlt das `<details>`.
  - `test_ohne_gemeldete_stimmen`: die Auswahlliste hat nur die leere Option (und gegebenenfalls die gewählte unbekannte), darunter der vorhandene Satz `keine_stimmen`.
  - `test_namen_werden_maskiert`: ein Stimmname mit `<b>"x"` erscheint in Option und Hörprobe nur maskiert.
  - Englisch: `test_stimme_auswahl_englisch`: Überschrift der Hörproben „Voice samples“, erste Option „as in the brand profile“.
- [ ] **Step 2: Tests laufen lassen, sie müssen scheitern.**
- [ ] **Step 3: Umsetzen.** `_stimme` baut `<label><span>Stimme</span> <select name="stimme">…</select></label>` wie `_foliensatz`, darunter das `<details class="aufklapp">` mit den Hörproben (`<ul class="stimmen">`, je Zeile Name und `<audio>`), im selben `<fieldset class="kp-wahl stimmen">` mit der vorhandenen `<legend>`. Kein Skript. `_radio` und `STIMMEN_OFFEN_MAX` entfernen, wenn nichts sie mehr nutzt; neue Texte `hoerproben` in beiden Sprachen, der Text `stimmen_alle` entfällt, wenn ungenutzt. Docstring von `_stimme` an die neue Form anpassen.
- [ ] **Step 4: Tests laufen lassen:** `test_oberflaeche_marke_video.py` und `test_oberflaeche_einlass.py`. Erwartet: alle grün.
- [ ] **Step 5: Commit** `feat(marketing): Stimme der Marke als Auswahlliste mit Hoerprobe`.

### Task 5: Prüfseite zeigt die beiden neuen Hinweise

Nachtrag beim Bau: Die Prüfseite der Werkbank zeigt nur Hinweis-Arten, die sie kennt. Ohne diese Aufgabe stünden die Hinweise aus Aufgabe 2 in der Datenbank, aber nie auf der Seite.

**Files:**
- Modify: `spaces/marketing/api/oberflaeche/werkbank_pruefen.py` (`gespeicherte_hinweise` und die Muster davor, etwa Zeile 1145 bis 1205)
- Test: `spaces/marketing/tests/test_oberflaeche_werkbank_pruefen.py`

**Interfaces:**
- Consumes: die Schlüssel aus Aufgabe 2, wie der Arbeiter sie schreibt: `setup_nicht_lesbar_<JJJJ_MM_TT>` und `stimme_konto_<JJJJ_MM_TT>_<kennung klein, höchstens 24 Zeichen aus a-z0-9>`; der Satz steht am Hinweis (`satz`).
- Produces: nur Anzeige. `gespeicherte_hinweise(d: dict) -> list[str]` gibt die Sätze dieser beiden Arten am selben Tag zurück.

- [ ] **Step 1: Tests schreiben** (im Stil der vorhandenen Tests zu `gespeicherte_hinweise` und `stimme_nur_lokal`; das Datum über die vorhandene Stelle für „heute“ festlegen):
  - `test_hinweis_konto_stimme_am_selben_tag_gezeigt`: Hinweis `stimme_konto_<heute>_abcdefgh12` mit Satz → der Satz steht in `gespeicherte_hinweise` und auf der Seite, maskiert.
  - `test_hinweis_konto_stimme_von_gestern_nicht_gezeigt`.
  - `test_hinweis_setup_nicht_lesbar_am_selben_tag_gezeigt` und `test_hinweis_setup_nicht_lesbar_von_gestern_nicht_gezeigt`.
  - `test_hinweis_konto_stimme_zaehlt_nicht_als_fehlende_stimme`: derselbe Hinweis erzeugt keinen Eintrag in `stimmen_fehlen_heute` (kein zweiter Satz „Die Stimme … ist am Sprech-Rechner nicht eingetragen“).
  - `test_gleicher_satz_zweier_konto_hinweise_nur_einmal`: zwei Hinweise mit verschiedenen Kennungen und gleichem Satz → der Satz steht einmal da.
- [ ] **Step 2: Tests laufen lassen, sie müssen scheitern.**
- [ ] **Step 3: Umsetzen.** Zwei Muster neben `_NUR_LOKAL` (`_SETUP_NICHT_LESBAR`, `_KONTO_STIMME`), in `gespeicherte_hinweise` gelten beide wie `stimme_nur_lokal` nur am selben Tag; die Prüfung des Tages einmal schreiben, nicht dreimal. Docstring der Funktion um die beiden Arten ergänzen.
- [ ] **Step 4: Tests laufen lassen:** die ganze Datei `test_oberflaeche_werkbank_pruefen.py`. Erwartet: alle grün.
- [ ] **Step 5: Commit** `feat(marketing): Pruefseite zeigt Hinweise zur Stimme der Marke`.
