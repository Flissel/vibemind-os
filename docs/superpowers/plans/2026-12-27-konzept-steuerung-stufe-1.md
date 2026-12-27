# Konzept-Steuerung Stufe 1: Bauplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Acht Auswahlfelder („Steuerung“) lenken Ton, Aufbau und Belege eines Videos; die Marke gibt den Standard, das Konzept darf abweichen, und wer nichts einstellt, bekommt Zeichen für Zeichen das heutige Verhalten.

**Architecture:** Ein reiner Baustein (`claw/video_steuerung.py`) kennt Werte, Bündel, Grundsatz und Auflösung. `claw/video_vorgabe.py` setzt daraus die Schreibvorgabe zusammen. Der Werkbank-Arbeiter am PC liest die Marke lokal aus `Marke.md` und das Konzept aus `eingabe.konzept.steuerung`; ist beides leer, läuft der alte Weg unverändert. Die Konzeptprüfung gibt es in vier Kopien (Rowboat-Dienst, Marketing, Sales, Fork), sie bekommen dieselbe Regel und dieselben Prüfvektoren.

**Tech Stack:** Python 3 (Standardbibliothek, FastAPI, pytest), TypeScript mit vitest im Rowboat-Fork, HTML/CSS der Folien.

**Spec:** `docs/superpowers/specs/2026-12-27-konzept-steuerung-und-auswertungsschleife-design.md` (Abschnitt 5 Stufe 1, Abschnitt 6)

## Global Constraints

- Schlüssel in dieser Reihenfolge: `vorwissen`, `ziel`, `ton`, `anrede`, `humor`, `spannung`, `erzaehlform`, `belege`.
- Werte: `vorwissen` = `laie`, `praktiker`, `fachperson`; `ziel` = `neugier`, `entscheiden`, `lernen`, `handeln`; `ton` = `locker`, `freundlich_sachlich`, `nuechtern`; `anrede` = `du`, `sie`; `humor` = `keiner`, `leicht`, `deutlich`; `spannung` = `ruhig`, `mittel`, `aufregend`; `erzaehlform` = `erklaerung`, `fallgeschichte`, `frage_antwort`, `schritt_fuer_schritt`; `belege` = `unterlagen`, `quelle_nennen`.
- Bündel (Werte in Schlüssel-Reihenfolge): `bisher` = kein Wert; `fortbildung` = fachperson, lernen, freundlich_sachlich, sie, keiner, ruhig, erklaerung, quelle_nennen; `entscheider` = praktiker, entscheiden, nuechtern, sie, keiner, mittel, erklaerung, unterlagen; `jung_locker` = laie, neugier, locker, du, deutlich, aufregend, fallgeschichte, unterlagen.
- Grundsatz für nicht gesetzte Felder: laie, entscheiden, freundlich_sachlich, sie, leicht, mittel, erklaerung, unterlagen.
- Rangfolge je Feld: Konzept, dann Marke (`video_<schluessel>`), dann Bündel der Marke (`video_buendel`), dann `bisher`.
- Kein Wert gesetzt: Schreibvorgabe, `gliederung_prompt`, `szenen_prompt` und das HTML der Szene sind byte-gleich zu `ad4bcb33`.
- `steuerung` fehlt = gültig. Vorhanden = alle acht Schlüssel da und gültig. Beim Kurzvideo ist bei `belege` nur `unterlagen` erlaubt.
- Keine Datenbank-Ergänzung. Keine Änderung an `spaces/rowboat/rowboat` (Kopie des Forks, nie von Hand) und an Submodul-Zeigern.
- Kein Push, Merge, Ausrollen, Dienst-Start; kein Modellaufruf; keine `.env` lesen; kein `ssh`.
- Öffentliche Repos: keine Namen von Personen, Kunden oder Marken, keine Adressen, Nummern, Schlüssel. „Betreiber“; Beispielwerte neutral (`firma-a`, „Muster GmbH“).
- Dateien einzeln stagen; nie `git add -A`, `commit -a`, `--no-verify`, stash, reset.
- Python: `C:/Users/User/Desktop/Vibemind_V1/.venv/Scripts/python.exe -m pytest <pfad> -q --basetemp=C:/Users/User/AppData/Local/Temp/kst-pytest`, Arbeitsverzeichnis = Wurzel des Arbeitsbaums, nie `--env-file`.
- Commit-Nachrichten: Conventional Commits, letzte Zeile `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.
- Deutsche Texte für Menschen und Modell mit echten Umlauten; Kommentare im Stil der Nachbardatei. `konzept_lesen.py` und `kurzvideo_lesen.py` bleiben reines ASCII und nur Standardbibliothek.

## Arbeitsbäume

| Repo | Ort | Zweig | Basis und Grund |
|---|---|---|---|
| vibemind-os | `C:/Users/User/ClaudeWork/wt-konzept-steuerung` | `cc/konzept-steuerung` | `fd67a04a` (Auftrag) |
| Rowboat-Fork | `C:/Users/User/ClaudeWork/wt-konzept-steuerung-fork` | `cc/konzept-steuerung` | `a432c07e4`: läuft in der PC-Oberfläche, enthält den Server-Stand `af90c8c95`; der Konzept-Skill ist in beiden gleich |
| Sales | `C:/Users/User/ClaudeWork/wt-konzept-steuerung-sales` | `cc/konzept-steuerung` | `27c3ef3`: der laufende Stand, neuer als die Zeiger in vibemind-os |

## Festlegungen

1. **Keine Datenbank-Ergänzung.** Formular, Vorschlag und Profil der Marke sind in der Datenbank freies JSON; die Erlaubnislisten stehen nur im Code. `eingabe` geht als Ganzes zum Arbeiter.
2. **Markenwerte liest der Arbeiter direkt aus `Marke.md`** am PC (wie `marke_fuer`), nicht über die Arbeitsabfrage. Die Konzeptwerte kommen über die Arbeitsabfrage in `eingabe.konzept.steuerung`.
3. **Das Formular „Video-Vorgaben“ läuft ohne Modell.** Es ist ein eigenes Formular `{"video": {...}}` und wird im Marken-Arbeiter direkt zum Vorschlag; danach klickt der Betreiber wie gewohnt „Übernehmen“. Grund: Auswahlwerte braucht kein Modell zu „übernehmen“, und der Modellweg verlangt einen vollständigen Vorschlag samt Farben.
4. **Im Vorschlag stehen die Werte flach** (`video_buendel`, `video_ton` …), leerer Text = entfernen. Sie zählen als Werte (nicht als Abschnitte), darum gelten sie nie „direkt“ und haben kein Rückgängig.
5. **Ein offener Vorschlag geht nicht verloren:** die Video-Werte werden zu ihm gemischt, und ein neuer Chat-Vorschlag behält offene Video-Werte (wie heute die Pflichtangaben).
6. **Der Marken-Chat kann die Video-Vorgaben in Stufe 1 nicht ändern**; sein Prompt bleibt unverändert.
7. **Neue Prüfvektoren in eigener Datei** `steuerung_vektoren.json`. `konzept_vektoren.json` bleibt unverändert, weil ein Test es mit der nicht von Hand änderbaren Fork-Kopie vergleicht.
8. **Zielgruppe:** Konzept, sonst Feld `zielgruppe` des Auftrags, sonst Abschnitt „Zielgruppe“ der Marke; eine Zeile, höchstens 300 Zeichen. Gibt es keine, entfällt die Zeile. Entsteht ein Video im Stil einer fremden Marke, kommen nur deren Auswahlwerte herüber. Ihr Abschnitt „Zielgruppe“ ist freier Text und gilt nur mit dem Zusatz `+fakten`, sonst zählt der Abschnitt der eigenen Marke (nachgetragen nach der Sicherheitsprüfung).
9. **Gliederung mit Konzept und Wunsch:** Die feste Aufbau-Zeile weicht der Zeile „Der Aufbau folgt dem Konzept.“ Ohne Konzept steht dort der Baustein aus `ziel` und `erzaehlform`.
10. **Anrede-Prüfung zählt nur Eindeutiges.** Bei `sie`: die Wörter du, dich, dir, dein (alle Formen), euch, euer (alle Formen). Bei `du`: großes Sie, Ihnen, Ihr (alle Formen) mitten im Satz; am Satzanfang ist es mehrdeutig und zählt nicht. Text in Anführungszeichen (wörtliche Rede) zählt nicht. Nicht geprüft wird, wenn nur das Bild neu ist oder der Wunsch des Betreibers selbst die Anrede nennt (Wunsch vor Konzept).
11. **Quellenzeile entsteht beim Rendern**, nicht im gespeicherten Bildplan: ein Element im freien Streifen unter der Leuchtlinie. Die Vorlagen und die Zahlenprüfung bleiben unberührt. Nicht genannt werden `auftrag`, `konzept`, `konzept-datei` und `Marke.md`. Angezeigt wird der letzte Teil des Dokumentnamens ohne Dateiendung, höchstens drei Quellen.
12. **Ungültige `steuerung` am Arbeiter** (kann nur an der Prüfung vorbei entstehen) zählt als nicht vorhanden; eine Logzeile ohne Inhalt.
13. **Reels** (Eingabe mit `kurzvideo`) bleiben in der Werkbank unberührt: ihr Text kommt wörtlich aus dem Konzept.
14. **Unbekannte Schlüssel in `steuerung`:** im Videokonzept geduldet (wie überall dort), aber nie weitergereicht; im Kurzvideo ein Fehler (wie überall dort). `null` ist ungültig.
15. **Die Video-Zeilen der `Marke.md` gehen nie als Material an ein Modell** (Werkbank, Markenwissen, Marken-Chat), auch nicht als Hinweis auf einen ungültigen Wert.
16. **Nie als Quelle genannt**, weder auf der Folie noch im Sprechtext: Auftrag, Konzept, `Marke.md` samt früheren Fassungen, alle Notizen unter `bezug/` und das Sammeldokument „Unterlagen der Firma (Auszug)“. Das sind interne Notizen, sie können Kundennamen tragen.
17. **Die Anrede-Prüfung ruht**, wenn der Betreiber es anders gesagt hat: im Wunsch zur Szene, in einer früheren Fassung der Szene, ohne Konzept auch im Auftrag oder in einem Wunsch zur Gliederung, und bei einem Konzept ohne eigene `steuerung`, dessen Hook oder Schluss die andere Form nutzt. Offen: Ein Wunsch zur Gliederung geht wie bisher nur an die Gliederung, nicht an den Schreiber der Szenen. „Bitte duzen“ gehört darum an die Szene, in den Auftrag oder in die Vorgabe.
18. **Das Formular der Markenseite** geht vom Profil samt offenem Vorschlag aus, lehnt eine veraltete Seite ab und ist gesperrt, solange der Assistent arbeitet.

## Review Focus

1. Marke mit nur einem gesetzten Feld: die sieben anderen kommen aus dem Grundsatz, nicht aus `bisher` (Aufgabe 1, 5).
2. Handgeschriebener Tippfehler in `Marke.md` (`video_ton: lustig`): Hinweis „Marke.md: video_ton ungültig“, der Rest gilt, kein Absturz (Aufgabe 3).
3. „Sie“ für dritte Person am Satzanfang bei `anrede = du` („Sie spart Zeit.“): kein Fehlalarm (Aufgabe 6).
4. Szene ohne nennbare Quelle bei `quelle_nennen`: keine leere Zeile „Quelle:“ (Aufgabe 7).
5. Altes Konzept ohne `steuerung` durch alle Stationen: gleiche Bytes, gleicher Hash, kein neuer Schlüssel (Aufgabe 8, 9).

---

### Task 1: Vergleichstexte vom heutigen Stand und Steuerungs-Baustein

**Files:**
- Create: `spaces/marketing/claw/tests/steuerung_bestand_golden.json`, `spaces/marketing/claw/tests/test_steuerung_bestand.py`
- Create: `spaces/marketing/claw/video_steuerung.py`, `spaces/marketing/claw/tests/test_video_steuerung.py`

**Interfaces:**
- Consumes: `video_texte.gliederung_prompt`, `video_texte.szenen_prompt`, `werkbank_arbeiter._brief`, `_brief_mit_stil`, `stil_werkbank.schreibvorgabe`, `video_slides.komposition` (alle wie heute)
- Produces in `video_steuerung.py` (nur Standardbibliothek, keine Importe aus `spaces`):
  - `SCHLUESSEL: tuple[str, ...]`, `WERTE: dict[str, tuple[str, ...]]`, `BUENDEL: dict[str, dict[str, str]]` (`bisher` = `{}`), `GRUNDSATZ: dict[str, str]`, `MARKE_BUENDEL = "video_buendel"`, `MARKE_SCHLUESSEL: tuple[str, ...]` (`video_buendel` und die acht `video_<schluessel>`)
  - `marke_wert_gueltig(schluessel: str, wert: object) -> bool` (für `MARKE_SCHLUESSEL`; `bisher` ist gültig)
  - `gueltig(roh: object) -> bool` (alle acht Schlüssel da und gültig; weitere Schlüssel stören nicht)
  - `aufloesen(konzept: object, marke: dict | None) -> dict[str, str] | None`: `marke` sind Kopfteil-Werte von `Marke.md`; `None` = Zustand `bisher`, sonst genau die acht Schlüssel in Reihenfolge

- [ ] **Step 1: Vergleichstexte erzeugen, bevor irgendetwas geändert wird.** `test_steuerung_bestand.py` baut feste neutrale Eingaben und vergleicht mit der Golden-Datei: `brief` (`_brief()`), `brief_mit_stil` (mit Stilprofil mit Ton, Sätzen, Hooks in `tmp_path`), `gliederung_ohne_konzept`, `gliederung_mit_konzept`, `gliederung_mit_wunsch`, `gliederung_konzept_wunsch`, `szenen_ohne_konzept`, `szenen_mit_konzept`, `szenen_zurueckgegeben`, `komposition_quer`, `komposition_erklaer` (je `[system, nutzer]` bzw. Text). Gespeichert wird je Fall SHA-256 und bei Prompts der volle Text. Die Golden-Datei entsteht aus einem kleinen Schreibmodus des Tests (`python -m ...test_steuerung_bestand --schreiben`), nie automatisch.
- [ ] **Step 2: Gegenprobe gegen den Ausgangs-Commit.** `git worktree add --detach C:/Users/User/ClaudeWork/wt-konzept-steuerung-basis ad4bcb33`, Test und Golden dorthin kopieren, dort laufen lassen. Erwartet: PASS. Kopien danach dort wieder löschen. Commit `test(marketing): Vergleichstexte der Werkbank-Prompts vom heutigen Stand`.
- [ ] **Step 3: Tests für den Baustein** (`test_video_steuerung.py`), rot:

```python
def test_nichts_gesetzt_ist_bisher():
    assert aufloesen(None, None) is None
    assert aufloesen(None, {}) is None
    assert aufloesen(None, {"video_buendel": "bisher", "akzent": "#112233"}) is None

def test_ein_feld_der_marke_rest_grundsatz():
    assert aufloesen(None, {"video_ton": "locker"}) == {**GRUNDSATZ, "ton": "locker"}

def test_rangfolge_konzept_marke_buendel():
    marke = {"video_buendel": "fortbildung", "video_anrede": "du"}
    assert aufloesen(None, marke) == {**BUENDEL["fortbildung"], "anrede": "du"}
    konzept = dict(BUENDEL["jung_locker"])
    assert aufloesen(konzept, marke) == konzept

def test_ungueltiges_zaehlt_nicht():
    assert aufloesen({"ton": "locker"}, None) is None           # unvollstaendig
    assert aufloesen(None, {"video_ton": "lustig"}) is None
    assert aufloesen([], {"video_buendel": 3}) is None
    assert gueltig({**GRUNDSATZ, "ton": ["locker"]}) is False    # nicht hashbar, wirft nie
```

  Dazu je ein Test, der `WERTE`, `BUENDEL` und `GRUNDSATZ` wörtlich gegen die Global Constraints hält und prüft, dass `aufloesen` die Schlüssel in Reihenfolge liefert und die Konstanten nie verändert.
- [ ] **Step 4:** Baustein bauen, Tests grün, Commit `feat(marketing): Baustein Video-Steuerung mit Werten, Bündeln und Rangfolge`.

### Task 2: Zusammengesetzte Schreibvorgabe und Aufbau der Gliederung

**Files:**
- Create: `spaces/marketing/claw/video_vorgabe_kern.md`, `spaces/marketing/claw/video_vorgabe.py`, `spaces/marketing/claw/tests/test_video_vorgabe.py`
- Modify: `spaces/marketing/claw/video_texte.py` (`gliederung_prompt`)

**Interfaces:**
- Consumes: `video_steuerung.SCHLUESSEL/WERTE/GRUNDSATZ/BUENDEL`
- Produces in `video_vorgabe.py`: `BAUSTEINE: dict[str, dict[str, str]]` (je Schlüssel und Wert ein Text), `AUFBAU_ZIEL`, `AUFBAU_FORM: dict[str, str]`, `AUFBAU_KONZEPT: str`; `schreibvorgabe(steuerung: dict[str, str], zielgruppe: str = "") -> str`; `aufbau(steuerung: dict[str, str]) -> str` (Zeilen mit `- `, ohne Zeilenende)
- Produces: `gliederung_prompt(eingabe, kontext, brief, wunsch="", vorige=None, fruehere_wuensche=0, *, aufbau: str = "")`; mit `aufbau` ersetzt es genau die feste Zeile „- Die erste Stufe heißt …“, leer = byte-gleich wie heute

**Inhalt.** `video_brief.md` bleibt unberührt. Der Kern enthält: eine Einleitung ohne Zielgruppe (Erklärvideo, ehrlich, alles aus Material oder Auftrag), aus Abschnitt 1 die Regeln „Aussage und Bild in derselben Sekunde“ und „Erfinde keinen Einwand“, aus Abschnitt 2 „Stufen statt Kapitel“ und „Ehrliche Grenzen“, aus Abschnitt 3 alles, was nicht an Ton, Vorwissen oder Spannung hängt (Wortzahlen, ein Gedanke pro Satz, Sprechsprache, keine Werbesprache, höchstens 4 Sekunden Standbild, 2 bis 5 Bildschritte), Abschnitt 4 und 5 wörtlich, dazu eine Checkliste nur mit Punkten, die für jede Steuerung stimmen. Was je Baustein drinstehen muss (Anleitung ans Modell, 2 bis 5 kurze Zeilen, konkret, je mit einem kurzen Beispielsatz, wo es hilft):

| Feld | Wert: Kern der Anweisung |
|---|---|
| vorwissen | laie: jeder Fachbegriff beim ersten Vorkommen in einem Halbsatz erklärt, Alltagsvergleich; praktiker: übliche Begriffe des Fachs ohne Erklärung, seltene kurz, Beispiele aus dem Arbeitstag; fachperson: Fachsprache frei und genau, keine Grundlagen, keine vereinfachenden Vergleiche |
| ziel | neugier: starker Hook, Twist, eine Frage offen halten und auflösen; entscheiden: Ergebnis, Aufwand, Nutzen, Einwand, Grenzen, damit man wählen kann; lernen: Lernziel am Anfang nennen, je Stufe ein Merksatz, am Ende die Lernpunkte wiederholen; handeln: auf genau einen nächsten Schritt zulaufen und ihn am Ende klar nennen, nur Schritte aus Auftrag oder Material |
| ton | locker: wie im Gespräch, kurze Alltagswörter, keine Jugendsprache; freundlich_sachlich: zugewandt, ruhig, klar; nuechtern: knapp, ohne Ausrufe und wertende Wörter |
| anrede | du: durchgehend du, dich, dir, dein, nie Sie; sie: durchgehend Sie, Ihnen, Ihr, nie du |
| humor | keiner: keine Pannen, kein Augenzwinkern; leicht: höchstens ein bis zwei Stellen im Video, aus belegten Situationen; deutlich: in mehreren Szenen, Pannen und trockene Beobachtungen; immer: nur Belegtes, nie auf Kosten von Personen |
| spannung | ruhig: sachlicher Einstieg, Sätze dürfen etwas länger sein (bis etwa 18 Wörter), 2 bis 3 Bildschritte; mittel: Ergebnis zuerst, Wechsel aus kurzen und mittleren Sätzen, 3 bis 4 Bildschritte; aufregend: überraschende belegte Aussage im ersten Satz, sehr kurze Sätze (meist unter 10 Wörtern), 4 bis 5 Bildschritte |
| erzaehlform | erklaerung: Stufe für Stufe, je Stufe erst Ergebnis, dann Weg; fallgeschichte: ein Fall aus dem Material trägt das Video (Ausgangslage, Problem, Weg, Ergebnis), ohne belegten Fall eine als solche benannte gedachte Situation ohne Zahlen und Namen; frage_antwort: jede Stufe beginnt mit einer Frage des Zuschauers und beantwortet sie sofort; schritt_fuer_schritt: Handgriffe in der Reihenfolge der Ausführung, je Schritt, woran man merkt, dass er sitzt |
| belege | unterlagen: Aussagen belegen, Quelle im Text nur nennen, wo sie dem Zuschauer hilft; quelle_nennen: wichtige Aussagen im Satz einordnen („Laut der Leitlinie …“), die Quellenzeile auf der Folie setzt die Werkbank selbst, nicht in die Folientexte schreiben |

`aufbau()` = `AUFBAU_FORM[erzaehlform]` und `AUFBAU_ZIEL[ziel]`, beide passend zu 8 bis 15 Szenen, mit ehrlichen Grenzen vor dem Schluss. Reihenfolge in `schreibvorgabe`: Kern, dann `## Für dieses Video` mit Zeile `Zielgruppe: …` (nur wenn vorhanden, Leerraum zusammengezogen, höchstens 300 Zeichen, als Angabe und nicht als Anweisung gekennzeichnet), dann je Feld `### <Name>` und Baustein, danach ein Satz: Bei Widerspruch gelten diese Vorgaben vor den allgemeinen Regeln, der Wunsch des Auftraggebers gilt vor beiden.

- [ ] **Step 1: Tests, rot:** `BAUSTEINE` hat genau alle Schlüssel und Werte; je Wert steht nur sein Baustein im Ergebnis (alle 24 Werte parametrisiert); Zielgruppe mit Zeilenumbruch und 400 Zeichen wird eine Zeile mit höchstens 300 Zeichen, leere Zielgruppe ergibt keine Zeile; „34 und älter“ kommt nirgends vor; kein Baustein bei `anrede=sie` enthält in seinen Beispielsätzen eine Du-Anrede und umgekehrt (Prüfung über alle anderen Bausteine und den Kern: sie sprechen den Zuschauer in Beispielen gar nicht an); Abschnitte „Bildarten“ und „Übergänge“ sind wortgleich mit `video_brief.md`; `aufbau` je Ziel und Form enthält das Wort „Grenzen“; `gliederung_prompt(..., aufbau="- X")` enthält `- X` und nicht „Die erste Stufe heißt“, sonst ist der Prompt zeichengleich; ohne `aufbau` greift Task 1.
- [ ] **Step 2:** Texte und Code schreiben, Tests grün, auch `test_steuerung_bestand.py` und `test_video_texte.py`. `GLIEDERUNG_FORM` nennt „Einstieg“ nur als Beispiel: mit `aufbau` steht dort `"name": "Name der Stufe"`.
- [ ] **Step 3:** Commit `feat(marketing): Schreibvorgabe aus Kern und Bausteinen je Steuerungsfeld`.

### Task 3: Marke.md und Marken-Arbeiter

**Files:**
- Modify: `spaces/marketing/claw/markenprofil.py`, `spaces/marketing/claw/marken_prompt.py`, `spaces/marketing/workers/marken_arbeiter.py`; `spaces/marketing/claw/wissen_prompt.py` nur, wenn sein Prompt sonst Video-Schlüssel zeigte
- Test: `spaces/marketing/claw/tests/test_markenprofil.py`, `test_marken_prompt.py`, `spaces/marketing/tests/test_marken_arbeiter.py`

**Interfaces:**
- Consumes: `video_steuerung.MARKE_SCHLUESSEL`, `marke_wert_gueltig`
- Produces: `KOPF_REIHENFOLGE` mit den neun Schlüsseln nach `webseite`, vor `stand`; `marken_prompt.AENDERUNG_WERTE` enthält sie (Vorschlag trägt sie flach, `""` = entfernen); `marken_prompt.video_werte_pruefen(v: dict) -> dict[str, str]` (nur vorhandene Schlüssel, `""` erlaubt, sonst `AntwortFehler`); Arbeiter-`PROFIL_WERTE` enthält sie; Auftrag `bearbeitung` mit `kontext.formular == {"video": {"video_buendel": …, "video_ton": …, …}}` wird ohne Modell zum Vorschlag

- [ ] **Step 1: Tests, rot.** Lesen: `video_buendel: fortbildung` und `video_ton: locker` stehen in `werte`; `video_ton: lustig` gibt Hinweis „Marke.md: video_ton ungültig“ und die übrigen Werte gelten. Schreiben: Werte bleiben beim Schreiben erhalten, ungültiger Wert wirft `MarkenFehler`, `""` entfernt die Zeile, eine Marke ohne Video-Werte wird byte-gleich geschrieben wie vorher. `fuer_prompt` und die Prompts des Marken-Chats enthalten nie `video_`. `vorschlag_pruefen` lehnt `video_ton` vom Modell weiter ab. `aenderungen` nennt `{"feld": "video_ton", "vorher": "", "nachher": "locker"}`, `wirksam` legt es nicht unter `abschnitte`, `ist_direkt` ist falsch.
- [ ] **Step 2: Arbeiter-Tests, rot.** Formular `{"video": …}`: kein Aufruf von `fragen_strom`, Vorschlag mit nur den Video-Werten, `aenderungen`, `direkt: False`, Antwortsatz „Video-Vorgaben vorgemerkt. Mit „Übernehmen“ gelten sie.“; mit offenem Vorschlag bleiben dessen Felder und Änderungen drin; ungültiger Wert ist `_Aufgeben` mit Satz; neuer Chat-Vorschlag und Formular-Vorschlag behalten offene Video-Werte. Übernehmen: ein Vorschlag nur mit Video-Werten ändert keine Farbe, keinen Abschnitt, kein Logo; mit `pflichtteil` und Video-Werten greift die Abkürzung „nur Pflichtangaben“ nicht; `""` entfernt. `profil_daten` meldet gesetzte Video-Werte.
- [ ] **Step 3:** Bauen, die drei Testdateien und `test_steuerung_bestand.py` grün, Commit `feat(marketing): Video-Vorgaben im Kopfteil der Marke.md und im Marken-Arbeiter`.

### Task 4: Block „Video-Vorgaben“ auf der Markenseite

**Files:**
- Create: `spaces/marketing/api/oberflaeche/marke_vorgaben.py`, `spaces/marketing/tests/test_oberflaeche_marke_vorgaben.py`
- Modify: `spaces/marketing/api/marke.py` (`PROFIL_WERTE`, `_formular`, Fehlersätze), `spaces/marketing/api/oberflaeche/marke.py` (`bauen`, Route, Tabelle der Änderungen), Routenliste dort, wo `marke_video.speichern` eingetragen ist

**Interfaces:**
- Consumes: Task 1 Konstanten; Formular-Form aus Task 3
- Produces: `_formular(roh)` nimmt entweder die bisherige Form oder genau `{"video": {alle neun Schlüssel: "" | gültiger Wert}}`; `marke_vorgaben.abschnitt_html(k, d) -> str`; `POST /oberflaeche/marke/vorgaben`

- [ ] **Step 1: Tests, rot.** API: gültiges Video-Formular legt einen Auftrag an, gemischte Form, fehlender Schlüssel oder fremder Wert ist 422 vor jedem SQL; bisherige Form unverändert; `_profil_pruefen` und `_profil_lesen` nehmen Video-Werte an, fremde Werte dort 422 bzw. weg; `_nur_abschnitte` ist bei `video_ton` falsch. Seite: Abschnitt mit Überschrift „Video-Vorgaben“, ein Satz wozu, neun Auswahllisten mit aktuellem Wert vorgewählt, leere Auswahl heißt „wie bisher“ (Bündel) und „wie im Bündel“ (Felder), lesbare Namen statt Schlüssel (`fachperson` → „Fachperson“, `nuechtern` → „nüchtern“), CSRF und Feld `firma` wie `marke_video`; Absenden ohne Änderung führt zu `?unveraendert=1` ohne Auftrag; Absenden mit Änderung ruft `daten.marke_bearbeiten(firma, {"video": …})`; fremde Marke oder ungültiger Wert wird abgelehnt; Vorschlagstabelle zeigt lesbare Feldnamen und Werte; Seite einer Einrichtung und „Alle Marken“ zeigen den Block nicht; Deutsch und Englisch vollständig. Die Zählung „x von y“ ändert sich nicht.
- [ ] **Step 2:** Bauen nach dem Muster von `marke_video.py`, Platz direkt über dem Block „Video“. Tests der Markenseite und der API grün, Commit `feat(marketing): Block Video-Vorgaben auf der Markenseite`.

### Task 5: Arbeiter-Anschluss und Stilprofil

**Files:**
- Modify: `spaces/marketing/workers/werkbank_arbeiter.py`, `spaces/marketing/claw/stil_werkbank.py`
- Create: `spaces/marketing/workers/tests/test_werkbank_arbeiter_steuerung.py`
- Test: `spaces/marketing/claw/tests/test_stil_werkbank.py`

**Interfaces:**
- Consumes: `video_steuerung.aufloesen/gueltig`, `video_vorgabe.schreibvorgabe/aufbau/AUFBAU_KONZEPT`, `gliederung_prompt(..., aufbau=)`
- Produces: `stil_werkbank.schreibvorgabe(mandant, steuerung: dict[str, str] | None = None)`; im Arbeiter `@dataclass(frozen=True) class Vorgaben: steuerung: dict[str, str]; zielgruppe: str` und `_vorgaben(c, werk) -> Vorgaben | None` (`None` = `bisher` oder Reel; wirft nie; je Auftrag einmal je Durchlauf gelesen); `_Lauf(..., marken_profil=None)` als einspritzbare Funktion `(mandant: str, name: str) -> markenprofil.Profil`, im Betrieb `markenprofil.lesen(markenwissen.wurzel(), mandant, name)`

- [ ] **Step 1: Tests, rot.** Ohne Konzept- und Markenwert ist `_brief_mit_stil` byte-gleich, und `gliederung_prompt` bekommt kein `aufbau`. Marke mit `video_ton: locker`: System-Prompt enthält den Baustein `locker` und die Grundsatz-Bausteine, nicht den alten Zielgruppen-Satz. Konzept-Steuerung schlägt Marke. Zielgruppe nach Festlegung 8. Fremde Erklär-Marke: gelesen wird das Profil von `stil_mandant(werk)`, nicht das des Werks (Name nur beim eigenen Mandanten `mandant_name`, sonst die Kennung selbst). Profil-Leser wirft: Verhalten wie ohne Marke. Ungültige Konzept-Steuerung: Festlegung 12. Reel: `None`, Leser nicht gerufen. Gliederung ohne Konzept enthält `aufbau(...)`, mit Konzept `AUFBAU_KONZEPT`. Stilprofil: ohne `steuerung` byte-gleich; mit `steuerung` steht im Kopf statt des Anrede-Satzes, dass Ton und Anrede der Video-Vorgaben vor den Beispielen gelten, Beispielsätze bleiben, Hooks nur bei `ziel` `neugier` oder `handeln`.
- [ ] **Step 2:** Bauen, alle `test_werkbank_arbeiter*.py`, `test_stil_werkbank.py`, `test_steuerung_bestand.py` grün, Commit `feat(marketing): Werkbank schreibt nach der Steuerung aus Konzept und Marke`.

### Task 6: Anrede als mechanische Szenenprüfung

**Files:**
- Create: `spaces/marketing/claw/video_anrede.py`, `spaces/marketing/claw/tests/test_video_anrede.py`
- Modify: `video_texte.py` (`szene_pruefen`), `werkbank_arbeiter.py` (`_bewerten`, `SAETZE_PROBLEM`, `_ANFAENGE`)
- Test: `test_werkbank_arbeiter_steuerung.py`

**Interfaces:**
- Consumes: `_vorgaben(c, werk)` aus Task 5
- Produces: `video_anrede.ANFANG = "Die Anrede passt nicht:"`, `anrede_fehler(sprechtext: str, anrede: str) -> list[str]`, `wunsch_nennt_anrede(wunsch: str) -> bool`; `szene_pruefen(..., anrede: str | None = None)`

- [ ] **Step 1: Tests, rot.**

```python
@pytest.mark.parametrize("text", ["Du sparst Zeit.", "Das hilft dir.", "Prüfe deine Liste.", "Das gehört euch.", "Mit eurem Team."])
def test_sie_verbietet_du(text): assert anrede_fehler(text, "sie")

@pytest.mark.parametrize("text", ["So sparen Sie Zeit.", "Das hilft Ihnen.", "Öffnen Sie Ihre Liste.", "Wir zeigen Ihrem Team den Weg."])
def test_du_verbietet_sie(text): assert anrede_fehler(text, "du")

@pytest.mark.parametrize("text,anrede", [
    ("Sie spart Zeit.", "du"), ("Das ist gut. Ihre Arbeit bleibt.", "du"), ("Fazit: Sie hält.", "du"),
    ("Er fragt: „Haben Sie Zeit?“", "du"), ("Sie fragt: „Hast du Zeit?“", "sie"),
    ("Die Firma und ihr Team.", "sie"), ("Das Duell dauert.", "sie"), ("Die Software deinstallieren.", "sie")])
def test_kein_fehlalarm(text, anrede): assert anrede_fehler(text, anrede) == []
```

  Der Fehlersatz nennt das erste gefundene Wort und die verlangte Form und beginnt mit `ANFANG`; höchstens ein Satz je Szene. `szene_pruefen` ohne `anrede` byte-gleich. Arbeiter: Verstoß → eine Nachfrage mit dem Fehlersatz → zweiter Verstoß → Hinweis „Szene {nr}: Die Anrede passt nicht zur Vorgabe – bitte Wunsch ergänzen.“ und Aufgabe wie bei anderen Prüfungen; `aendert_text: false` bei Rückgabe vom Clip prüft nicht; Wunsch „bitte duzen“ prüft nicht; ohne Steuerung nie geprüft.
- [ ] **Step 2:** Bauen, Tests grün, Commit `feat(marketing): Anrede als Szenenprüfung`.

### Task 7: Quellenzeile auf den Folien

**Files:**
- Create: `spaces/marketing/claw/video_quellen.py`, `spaces/marketing/claw/tests/test_video_quellen.py`, `spaces/marketing/video_werkbank/vorlagen/quellen.css`
- Modify: `video_slides.py` (`komposition`), `werkbank_arbeiter.py` (`_erzeugen`), README der `video_werkbank` (Feld im Schema)

**Interfaces:**
- Consumes: `_vorgaben(c, werk)`; `zeile["belege"]` = `[{"aussage", "quelle"}]`
- Produces: `quellenzeile(belege: object) -> str` (`""` ohne nennbare Quelle, sonst `Quelle: A` oder `Quellen: A · B · C`, höchstens 110 Zeichen, Schnitt an der Wortgrenze mit „…“); `komposition` liest `szene["quellenzeile"]` und setzt `<div class="quellenzeile">…</div>` samt `quellen.css` nur bei nicht leerem Text und Querformat

- [ ] **Step 1: Tests, rot.** `auftrag`, `konzept`, `konzept-datei`, `Marke.md`, `firma-a/Marke.md` erscheinen nicht; `Schulungen/Leitlinie 2024.pdf` wird „Leitlinie 2024“; „Fassung 2.1“ behält ihre Endung (nur pdf, docx, doc, md, txt, html, pptx, xlsx fallen weg); Doppelte einmal; vier Quellen → drei; Müll in `belege` wirft nie; `<b>` im Namen wird maskiert. `komposition` ohne Feld byte-gleich (Task 1), mit Feld genau ein Element über allen Schritten, auch bei Vollbild-Schritten sichtbar (z-index), hochkant keines. Arbeiter: nur bei `belege = quelle_nennen` bekommt die gerenderte Szene das Feld; eine geänderte Zeile landet nie in `bild` und nie in der Zahlenprüfung.
- [ ] **Step 2:** Bauen: links 56 px, unten 18 px, 22 px Schrift, `--leise`, eine Zeile mit Auslassung, im Streifen zwischen Leuchtlinie und Fortschrittsbalken. Tests grün.
- [ ] **Step 3: Sichtprobe.** Drei Folien (Stichpunkte im Erklär-Rahmen dunkel und hell, Bildszene ohne Rahmen) als HTML erzeugen und mit Chrome ohne Oberfläche je ein Bild machen (nicht committen); nichts überlappt. Commit `feat(marketing): Quellenzeile auf Folien bei belege quelle_nennen`.

### Task 8: Konzeptprüfungen in vibemind-os

**Files:**
- Modify (byte-gleiche Paare): `spaces/rowboat/deploy/headless/auftraege/konzept_lesen.py` = `spaces/marketing/workers/konzept_lesen.py`; `spaces/rowboat/deploy/headless/auftraege/kurzvideo_lesen.py` (Ort wie im Bestand) = `spaces/marketing/workers/kurzvideo_lesen.py`; `spaces/rowboat/deploy/headless/auftraege/server.py` (`rumpf_bauen`)
- Create: `spaces/rowboat/tests/steuerung_vektoren.json`, `spaces/rowboat/tests/test_auftraege_steuerung.py`
- Modify: `spaces/rowboat/tests/kurzvideo_vektoren.json` und Tests der Kurzvideo-Kopien

**Interfaces:**
- Produces: `konzept_lesen.STEUERUNG_WERTE: tuple[tuple[str, tuple[str, ...]], ...]`; `konzept_lesen.steuerung_fehler(roh) -> list[str]`; Aufruf in `_video_fehler` nach der Prüfung von `firma` und vor `stufen`, nur wenn der Schlüssel `steuerung` da ist. Sätze, in Schlüssel-Reihenfolge je fehlerhaftem Feld einer: `steuerung muss ein Objekt sein.` und `steuerung.<schluessel> fehlt oder ist ungültig (erlaubt: a, b, c).` (Umlaut als Escape). Für das Kurzvideo dieselben Sätze mit `belege` erlaubt: `unterlagen`, dazu `steuerung.<name> ist unbekannt.`
- Vektordatei: `{"basis": <gültiges video-Objekt>, "faelle": [{"name", "steuerung" (fehlt = Schlüssel nicht gesetzt), "fehler": [Sätze]}]}`

- [ ] **Step 1: Vektoren und Tests, rot.** Fälle: fehlt; `null`; Text; Liste; leer (acht Sätze); jedes Bündel; Grundsatz; je Schlüssel einmal fehlend, einmal falscher Wert, einmal falscher Typ (Zahl, Liste, `true`); Großschreibung `Du`; zusätzlicher Schlüssel (gültig). Ein Fall mit weiterem Fehler vor und nach der Stelle hält die Reihenfolge fest. Test: Konstanten gleich `video_steuerung.WERTE`; die Paare byte-gleich; `konzept_vektoren.json` weiter 236 Fälle und unverändert; `rumpf_bauen` ohne Steuerung byte-gleich, mit Steuerung genau die acht Schlüssel; Kurzvideo ohne Feld wie bisher gültig, `quelle_nennen` abgelehnt. Der Vergleich mit der Fork-Datei läuft, wenn `KONZEPT_VEKTOREN_FORK` oder der Fork-Arbeitsbaum da ist, sonst übersprungen mit Grund.
- [ ] **Step 2:** Bauen, `spaces/rowboat/tests` und die Kopie-Tests in Marketing grün, Commit `feat(rowboat): Konzeptprüfung nimmt steuerung an`.

### Task 9: Sales

**Files (Arbeitsbaum Sales):**
- Modify: `sales-mcp/konzept_lesen.py` (Byte-Kopie aus Task 8), `sales-mcp/video_konzept.py` (`bereinigen`), `sales-mcp/tests/test_konzept_lesen.py` (Hash), `sales-mcp/tests/test_video_konzept.py`
- Create: `sales-mcp/tests/steuerung_vektoren.json` (Byte-Kopie)

**Interfaces:**
- Consumes: Dateien aus Task 8
- Produces: `bereinigen` übernimmt `steuerung` mit genau acht Schlüsseln, nur wenn vorhanden und gültig; sie kommt damit in `eingabe.konzept` und in den Fingerabdruck des Blocks

- [ ] **Step 1: Tests, rot:** altes Konzept: gleiches Ergebnis und gleicher `block_hash` wie heute (Hash als fester Wert vorher gemessen); mit Steuerung: im Ergebnis, in der Bestellung unter `eingabe.konzept.steuerung`, anderer Hash bei anderem Wert; Zusatzschlüssel fällt weg; alle Vektoren.
- [ ] **Step 2:** Bauen, betroffene Tests ohne echte Datenbank grün, Commit `feat(video): Übergabe reicht die Steuerung des Konzepts durch`.

### Task 10: Rowboat-Fork

**Files (Arbeitsbaum Fork, unter `apps/x`):**
- Modify: `packages/shared/src/konzept.ts`, `packages/core/src/runtime/assembly/skills/konzept/skill.ts`, `vorlage.ts`, deren Tests; `apps/renderer/src/lib/konzept-lesefassung.ts` und Komponente samt Tests
- Create: `packages/shared/src/__fixtures__/steuerung_vektoren.json` (Byte-Kopie), `packages/shared/src/steuerung-vektoren.test.ts`

**Interfaces:**
- Consumes: Vektoren und Sätze aus Task 8
- Produces: `VideoKonzept.steuerung?: Steuerung`, `STEUERUNG_WERTE`, Prüfung mit denselben Sätzen an derselben Stelle

**Skill (Anweisung Englisch, Nutzertext Deutsch):** Abschnitt „Steuerung (video settings)“ mit den acht Feldern und Werten, den drei Bündeln und dem Grundsatz; Standard aus dem Kopfteil der `Marke.md` der aktiven Marke (`video_buendel`, `video_<schluessel>`, Rangfolge); Abweichung aus der Zielgruppe vorschlagen und in einem Satz nennen (Beispielsatz des Entwurfs wörtlich); `steuerung` nur schreiben, wenn die Marke Vorgaben hat oder der Betreiber Werte bestätigt, dann alle acht; ohne beides, auch in Hintergrundaufgaben, weglassen; Bausteine für `ziel` und `erzaehlform` (Inhalt wie `AUFBAU_ZIEL`, `AUFBAU_FORM` aus Task 2) für Hook, Stufen und Abschluss; mit `steuerung` gelten sie vor der bisherigen Liste „How to write it“; Checkliste ergänzt.
**Konzeptseite:** Vorlage und Lesefassung zeigen bei vorhandener `steuerung` einen Block „Steuerung“ mit acht lesbaren Paaren, nur über `textContent`; ohne `steuerung` ist die gezeichnete Seite unverändert. Der Datenblock der Vorlage bekommt keine `steuerung`.

- [ ] **Step 1: Tests, rot** (Vektoren, Skill nennt alle Schlüssel und Werte aus `STEUERUNG_WERTE`, Vorlage im DOM-Test mit und ohne Steuerung, unbekannter Wert wird als Text gezeigt und bricht nicht). **Step 2:** Bauen, vitest der drei Pakete für die berührten Dateien und Typprüfung mit dem echten Compiler grün. **Step 3:** Commit `feat(konzept): Steuerung im Videokonzept, im Skill und auf der Konzeptseite`.

### Task 11: Kurzvideo-Skill der Zentrale

**Files:** Modify `spaces/rowboat/deploy/headless/skills/kurzvideo-konzept/SKILL.md`; Test `spaces/rowboat/tests/test_kurzvideo_skill.py`

**Interfaces:** Consumes: Regel aus Task 8 (`steuerung` optional, `belege` nur `unterlagen`), Regeltext aus Task 10

- [ ] **Step 1: Tests, rot:** Skill nennt alle Schlüssel und Werte, bei `belege` nur `unterlagen`; Beispiel-Datenblock bleibt ohne `steuerung` gültig; Vorlage zeichnet die acht Werte bei vorhandener Steuerung und sonst dieselbe Seite; „Alle Schlüssel müssen da sein“ nennt die Ausnahme `steuerung`; Checkliste.
- [ ] **Step 2:** Regel wie Task 10, dazu die Bausteine aller Textfelder (`vorwissen`, `ton`, `anrede`, `humor`, `spannung`) in Kurzform, weil der Sprechtext hier entsteht; steht bei der Marke `quelle_nennen`, schreibt der Skill `unterlagen`. Commit `feat(rowboat): Kurzvideo-Konzept mit Steuerung`.

### Task 12: Probeskript mit Trockenlauf

**Files:** Create `spaces/marketing/scripts/steuerung_probe.py`, `spaces/marketing/scripts/steuerung_testkonzept.json`, `spaces/marketing/tests/test_steuerung_probe.py`

**Interfaces:**
- Consumes: `video_vorgabe`, `gliederung_prompt`, `szenen_prompt`, `gliederung_aus_konzept`, `werkbank_arbeiter._brief`, `werkbank_arbeiter.shim_fragen` (Modell-Tür der Werkbank mit ihrer Tagesgrenze, wie im Entwurf)
- Produces: `python -m spaces.marketing.scripts.steuerung_probe --ziel <Ordner>` = Trockenlauf (Vorgabe): je Bündel (`bisher`, `fortbildung`, `entscheider`, `jung_locker`) `<bündel>/gliederung.md` (Auftrag ohne Konzept) und `<bündel>/szenen.md` (Testkonzept), je System und Nutzertext, dazu `uebersicht.md`. `--echt` fragt je Bündel die ersten drei Szenen über `shim_fragen` und legt `probetexte.md` nebeneinander ab; ohne `--echt` wird die Modell-Tür nie importiert oder gerufen. Kopf des Skripts und `--echt` nennen, dass jeder Lauf vier Anfragen braucht und das Wort des Betreibers.

- [ ] **Step 1: Tests, rot:** Trockenlauf schreibt neun Dateien, ruft `shim_fragen` nie (Attrappe wirft); `bisher` ist gleich dem heutigen Prompt; die vier Szenen-Prompts unterscheiden sich nur in der Schreibvorgabe; `--echt` mit Attrappe fragt genau viermal. **Step 2:** Bauen, Tests grün, Trockenlauf nach `C:/Users/User/ClaudeWork/konzept-steuerung-probe/` ausführen (nicht committen), Commit `feat(marketing): Probeskript je Bündel mit Trockenlauf`.

---

## Betriebsnotiz

**Ausrollen, in dieser Reihenfolge. Erst jede Prüfung, zuletzt die Skills.**

1. Rowboat-Dienst `rowboat-auftraege` (Zentrale): neue `konzept_lesen.py`, `server.py`. (`kurzvideo_lesen.py` nutzt dort nur der Abnahmetest, sie kommt mit Schritt 3 an den PC.)
2. Sales (Übergabe).
3. PC: Marken-Arbeiter und Werkbank-Arbeiter zusammen (ein Betriebsstand). Sie verstehen jetzt Video-Werte, es gibt aber noch keine.
4. VM: Marketing-API und Markenseite. Erst jetzt kann jemand etwas einstellen. Nie vor Schritt 3: ein alter Marken-Arbeiter schickte das Formular ans Modell und löschte `video_*` beim nächsten Schreiben der `Marke.md`.
5. PC-Oberfläche von Rowboat (Lesefassung, Prüfung in TypeScript). Vorher `SHIM_RESULT_LIMIT` prüfen: Es muss überall, wo ein Skill über den Shim geladen wird, mindestens 60000 sein. Der Videokonzept-Skill steckt schon in diesem Bau und ist jetzt rund 37.000 Zeichen lang; die Vorgabe des Shims sind 20000, dann fehlt ein Teil der Seitenvorlage. In `compose.yml` steht 60000, der Startbefehl des Shims am PC setzt nichts.
6. Zuletzt die Skills: `rowboat-server.cjs` mit dem Videokonzept-Skill und der Ordner `kurzvideo-konzept` auf der Zentrale.

Bekannt und nicht gebaut: Die Sales-Oberfläche zeigt einen Marken-Vorschlag, der nur Video-Vorgaben enthält, als leere Karte. Bis das ergänzt ist, Video-Vorgaben auf der Markenseite im Marketing übernehmen.

Gut zu wissen: Die Werkbank liest `Marke.md` bei jedem Durchlauf neu. Eine geänderte Vorgabe wirkt darum auch auf laufende Videos und auf einzelne Szenen, die in einem älteren Video neu entstehen; schon fertige Szenen bleiben, wie sie sind. Bei „Quelle nennen“ stehen die Dateinamen der Unterlagen im Film.

Vor Schritt 4 die Probe je Bündel zeigen: `steuerung_probe --echt`, nur auf das Wort des Betreibers (vier Modellanfragen).

**Zurück.** Ohne Rückbau: auf der Markenseite das Bündel auf „wie bisher“ stellen, alle Einzelfelder leeren und den Vorschlag übernehmen; dann gilt für diese Marke wieder der alte Weg. Ein Konzept mit eigener `steuerung` behält sie. Mit Rückbau zuerst die `video_*`-Zeilen aller Marken notieren, dann die Vorgaben so leeren und eine von Hand geschriebene Zeile `video_buendel: bisher` aus der `Marke.md` löschen (sonst weist die alte API jedes Profil mit `video_*` ab), danach in umgekehrter Reihenfolge: Skills, PC-Oberfläche, Markenseite, Arbeiter am PC, Sales, Dienst. Konzepte mit `steuerung` bleiben für das Videokonzept auch auf altem Stand gültig (das Feld wird übergangen); Kurzvideo-Konzepte mit `steuerung` lehnt die alte Prüfung ab.
