# VibeMind Marketing-Space

> **Cockpit evidence contract:** [COCKPIT_CONTRACT.md](docs/COCKPIT_CONTRACT.md)
> is authoritative for the static inventory (migrations, event-to-tool mappings,
> pytest definitions) and for what may be called `verified_live`. Zahlen stehen
> dort und in [STATUS.md](STATUS.md); dieses README beschreibt Aufbau und Betrieb.

This space lives at `vibemind-os/spaces/marketing/`. Module laufen als
`python -m spaces.marketing...` mit Arbeitsverzeichnis `vibemind-os`. Pfadlogik:
`PKG_ROOT` (Elternordner von `spaces/`, fuer Imports) und `REPO_ROOT` (naechster
Vorfahre mit einem `vibemind-os/`-Ordner) werden aus `__file__` abgeleitet
(`claw/server.py`, Zeilen 20-27). Fehlen Schluessel in der Umgebung, laedt der
MCP-Sidecar sie aus der `.env` des aeusseren Repos nach, ohne Vorhandenes zu
ueberschreiben (`_load_env_fallback`).

Weiterfuehrend: [AGENTS.md](AGENTS.md) (Regeln und Gate-Graph fuer Agenten und
Entwickler), [STATUS.md](STATUS.md) (Stand und bekannte Luecken),
[docs/](docs/) (Plaene, DSGVO-Datenfluss, Go-Live-Notizen).

## Was ist das

Ein Space fuer Marketing-Betrieb: Kampagnen, Newsletter, Vorlagen, Bilder und
Texte entstehen hier, werden in Supabase (Schema `marketing`) gehalten und von
Menschen freigegeben. **Marketing versendet nichts selbst.** Der einzige Weg
nach draussen ist sales-claw (siehe unten).

Bausteine:

- **marketing-api** (`api/server.py`, FastAPI): Entwuerfe, Vorschlaege, Vorlagen,
  Versandauftraege, Pult-Routen fuer die Sales-Oberflaeche.
- **marketing-claw** (`claw/`): MCP-Sidecar mit den Werkzeugen des Agenten,
  eigene Shim-Instanz fuer das Modell, openclaw-Gateway (`claw/gateway/`).
- **Arbeiter** (`workers/`): Vorlagen, Bilder, Chat-Agent und weitere.
- **Newsletter-Pult**: Mandanten, Inhalte, Bloecke, Gestaltung, Bilder, Chat-Agent.
- **Kurator** (`curator/`, UI unter `/curator`) und **Mockup** (`mockup/`, unter `/mockup`).

## Dienste und Ports

Das Startskript `claw/scripts/marketing-dienste-starten.ps1` startet sieben
Host-Dienste (je Dienst Portpruefung, idempotent, `-Pruefen` nur melden):

| Dienst | Port | Code |
|---|---|---|
| marketing-api | 5510 | `api/server.py` |
| marketing-claw MCP-Sidecar | 8130 | `claw/server.py` |
| eigene Marketing-Shim-Instanz (Modell-Tuer) | 8117 | `claw/shim/marketing_shim.py` (die gemeinsame Shim-Instanz ist :8114) |
| Vorlagen-Arbeiter | 8132 | `workers/vorlagen_worker.py` |
| ComfyUI (FLUX.1-schnell) | 8188 | `claw/bild_comfy.py`, Workflows in `bilder/` |
| Bild-Arbeiter | 8133 | `workers/bild_worker.py` |
| Chat-Arbeiter (Gestaltungs-Agent) | 8134 | `workers/chat_worker.py` |

Weitere Prozesse:

- `delivered_webhook` :5512 (`workers/delivered_webhook.py`), PayPal-Webhook :5514
  (`workers/paypal_webhook_handler.py`).
- openclaw-Gateway als Container `marketing-claw` auf :18895
  (`claw/gateway/docker-compose.yml`).
- Arbeiter ohne Port, vom aeusseren Launcher gestartet: `bubble_*`,
  `laura_rowboat_export`, `export_worker`, `webhook_delivery`, `mx_worker`,
  `openfang_approval_bridge`.

### Video-Werkbank (Stufe 1, seit 12.11.2026)

Lange Erklaervideos (3 bis 5 Minuten) entstehen Szene fuer Szene. Der Auftrag kommt aus dem
Auftragsbuch (`art='video'`), die Szenen stehen in `marketing.video_werke`, `video_szenen` und
`video_vorschlaege` (`db/098_auftragsbuch_video.sql`, `db/099_video_werkbank.sql`). Jeder
Zustandswechsel ist eine SQL-Funktion `marketing.video_*`.

| Prozess | Wo | Port | Code |
|---|---|---|---|
| Werkbank-Shim (Modell-Tuer) | PC | 8154 | `claw/shim/marketing_shim.py` |
| Werkbank-Arbeiter | PC | 8155 (`/healthz`) | `workers/werkbank_arbeiter.py` |
| Higgsfield-Arbeiter (Uebergaenge, seit Migration 102) | PC | 8158 (`/healthz`) | `workers/werkbank_hf.py` |
| Stimme (Satz zu WAV) | PC | 8138 (`/satz`) | `claw/ton_dienst.py` |
| Werkbank-Bote (Vorschlaege nach Rowboat) | VM, systemd `marketing-werkbank-bote` | - | `workers/werkbank_bote.py` |
| Arbeiter- und Pult-Routen | VM, marketing-api | 5510 | `api/werkbank.py` |

- Folien: HyperFrames in `video_werkbank/` (sechs Vorlagen, 1920x1080, 30 Bilder/s). Einmalig
  `npm ci` in diesem Ordner.
- Erklaervideo (seit 26.11.2026, Vorgabe aus): mit `eingabe.stil = "erklaer"` am Auftrag oder `WERKBANK_ERKLAER=1`
  am Werkbank-Arbeiter bekommt jede Szene eine Kopfzeile mit Firma und Logo, das Schild der Stufe, die Anzeige
  „Titel · Stufe 2/4" und eine Figur im Kreis. Die Figur hat drei Mundbilder
  (`video_werkbank/figuren/<name>/zu.png`, `halb.png`, `offen.png`); der Mund folgt der Lautstaerke der Tonspur
  (`claw/video_mund.py`, ohne Modell). Figur `tux`: Tux von Larry Ewing, die Zeile gehoert in jede Videobeschreibung.
- Code-Folien (Vorlage `code`): das Modell nennt nur die Stelle (`quelle: {datei, von, bis}`), die Zeilen liest der
  Arbeiter selbst aus der Datei (`claw/video_code.py`). Erlaubt sind nur die Ordner aus `WERKBANK_CODE_WURZELN`
  (`name=pfad;...`, leer = keine Code-Folien). Zahlen im Code brauchen keinen Beleg, die Ueberschrift schon.
- Stimme ohne Sprech-Dienst (seit 29.11.2026): mit `WERKBANK_STIMME=elevenlabs` am Werkbank-Arbeiter spricht die
  Werkbank jeden Satz direkt ueber ElevenLabs (`workers/video_stimme.py`), der Sprech-Dienst :8138 und sein lokales
  Modell bleiben aus. Schluessel `ELEVENLABS_API_KEY` aus der Umgebung oder `Vibemind_V1/.env`, Stimme aus
  `TON_ELEVENLABS_STIMMEN` (`{"standard": "<voice_id>"}`), Tonformat aus `ELEVENLABS_FORMAT` (`pcm_44100` gibt es
  erst ab dem Pro-Tarif; `mp3_44100_192` geht im Creator-Tarif). Faellt ElevenLabs aus, scheitert die Szene mit
  einem klaren Satz; eine lokale Stimme gibt es in diesem Modus nicht.
- Stimm-Modell und Lebendigkeit (seit 30.12.2026): Vorgabe ist das Modell `eleven_v4` mit `voice_settings.stability`
  0,3 (kleiner = lebendiger). `ELEVENLABS_MODELL` waehlt ein anderes Modell, `ELEVENLABS_STABILITAET` einen Wert von
  0 bis 1; `aus` sendet keine Einstellung, dann gilt die der Stimme im Konto. Rueckweg auf den Klang davor:
  `ELEVENLABS_MODELL=eleven_multilingual_v2` und `ELEVENLABS_STABILITAET=aus`, danach die Arbeiter neu starten, die
  sprechen. Jeder Satz geht fuer sich hinaus; den Anschluss an die Nachbarsaetze geben `previous_text`/`next_text`.
- Strich-Reel (seit 31.12.2026, Vorgabe aus): eine Form des Kurzvideos, die der Werkbank-Arbeiter ohne Modell und ohne
  bestellte Bilder zeichnet. `workers/strich_lesen.py` (Auftragsdatei), `strichfilm.py` (Film), `strich_stimmen.py`
  (Stimme je Figur, nichts wird zweimal bezahlt), `werkbank_strich.py` (Schalter und Grenzen). Variablen und Ausrollen:
  `docs/operations/2026-12-31-strich-reel-anschluss-ausrollen.md`.
- Song-Reel (seit 02.01.2027, Vorgabe aus): eine weitere Form des Kurzvideos. Figuren singen einen fertigen Song aus dem
  Musik-Space, im Takt seiner gemessenen Schlaege; ohne Modell, ohne Stimme, ohne Kosten. `workers/song_lesen.py`,
  `songfiguren.py`, `songfilm.py`, `werkbank_song.py`. Schalter `WERKBANK_SONG`, Auftragsdatei, Figuren-Ordner und der
  Aufruf ohne Werkbank: `docs/SONG-REEL.md`.
- Tagesgrenze fuer ElevenLabs (seit 15.12.2026): `WERKBANK_ELEVENLABS_TAG` am Werkbank-Arbeiter ist die Hoechstzahl
  der Szenen am Tag ueber ElevenLabs (ganze Zahl ab 0, Standard 40; ungueltig gilt ebenfalls 40). Gezaehlt wird in
  `%LOCALAPPDATA%\VibeMind\elevenlabs_tag\<JJJJ-MM-TT>.jsonl` (eine Datei je Tag, ohne Text und Schluessel). An der
  Grenze wartet die Szene bis morgen, ohne Fehler, und das Werk bekommt einmal am Tag einen Hinweis. Fail-closed:
  Ist der Zaehler nicht lesbar oder schreibbar, wird nicht gesprochen; die Szene wartet mit eigenem Hinweis. Eine
  Ersatzstimme gibt es nicht, weder an der Grenze noch bei einem Ausfall. Hinweise kommen nur an Werke, die wirklich
  eine Szene zum Sprechen haben. Randfall im Dienst-Modus (Sprech-Dienst :8138): Ob der Dienst ElevenLabs nimmt,
  zeigt erst seine Antwort. Wechselt der Weg am selben Tag von direkt auf den Dienst, kann bei vollem Zaehler noch
  genau eine Szene durchgehen. Am PC laeuft der Direktmodus.
- Aussprache je Firma (seit 15.12.2026): An jeder Szene der Pruefseite traegt der Betreiber "Wort -> so sprechen" ein;
  das gilt fuer alle Videos dieser Firma, nie fuer eine andere. Abgelegt in
  `<MARKETING_FIRMEN_ABLAGE>/_aussprache/aussprache-<mandant>.json` (nur ueber die Pult-Routen, atomar; hoechstens 200
  Eintraege, Wort bis 60, Lautung bis 80 Zeichen). Der Arbeiter verbindet sie je Sprechen mit der gemeinsamen Liste am
  PC (`aussprache.json` des Sprech-Dienstes); die Firma geht vor. Die Lautung wird woertlich eingesetzt, die
  Untertitel behalten den Originaltext. Achtung: Auch ohne Firmenliste laeuft die gemeinsame Liste jetzt durch diese
  Verbindung. Eintraege der gemeinsamen Datei mit Wort oder Lautung ueber 200 Zeichen, und alles jenseits von 400
  Eintraegen insgesamt, fallen dabei still weg.
- Stimmwahl je Video und je Szene (seit 15.12.2026, Migration 116): Auf der Pruefseite waehlt der Betreiber im Kopf
  eine Stimme fuers ganze Video und an jeder Szene eine eigene ("wie Firma" = keine Wahl). Es gilt: Szene, sonst
  Video, sonst Markenstimme, sonst `standard`. Zur Auswahl stehen nur die SCHLUESSELNAMEN, die der Werkbank-Arbeiter
  meldet (direkter Weg: die Schluessel aus `TON_ELEVENLABS_STIMMEN`; Weg ueber den Sprech-Dienst: die `<name>.wav` in
  `TON_STIMMEN_ORDNER` plus `standard`), nie Stimmen-IDs; die API haelt hoechstens 20 Namen nur im Speicher (nach
  einem Neustart bis zur naechsten Meldung leer, dann keine Auswahl). Mit hoechstens einem Namen gibt es keine
  Auswahl. Eine Aenderung spricht nichts; die neue Stimme gilt beim naechsten Sprechen (z. B. mit "Nur Ton neu").
  Ist eine gewaehlte Stimme am Sprech-Rechner nicht eingetragen, wartet die Szene vor dem Nehmen (nichts gesprochen,
  nichts gezaehlt) mit einem Hinweis am Werk, einmal je Tag. Ausnahme auf dem direkten Weg: Ist nichts gewaehlt und
  die Markenstimme nicht eingetragen, spricht wie bisher die Standardstimme, gemeldet jetzt ehrlich als `standard`.
- Aussehen einer anderen Firma: `WERKBANK_ERKLAER_MARKEN = "Muster=Firmenordner|Anzeigename|Logo-Datei|Mandanten;..."` am Werkbank-Arbeiter.
  Das Muster (`*`, `?`, Gross-/Kleinschreibung egal) passt auf den Namen des Konzepts aus Rowboat
  (`eingabe.konzept.name`); Farbe, Schriften und Logo kommen dann aus `companys/<Firmenordner>/Marke.md`, der
  Anzeigename steht in der Kopfzeile; eine eigene Logo-Datei (ganzer Pfad, freiwillig) geht vor dem Logo des Ordners.
  Das vierte Feld (15.12.2026) nennt kommagetrennt die Mandanten, fuer die der Eintrag gilt; ohne Liste gilt er fuer
  keinen. Der Zusatz `+fakten` an einem Mandanten erlaubt auch die Fakten der Firma im Kontext, sonst nur Aussehen,
  Ton (mit Beispielsaetzen aus den Unterlagen der Firma) und Grund. Ton, Grund und Fakten der Firma gelten nur mit Erklaer-Rahmen (`eingabe.stil = "erklaer"` oder
  `WERKBANK_ERKLAER=1`).
  Der Mandant des Auftrags bleibt, wie er ist. Gilt nur im Rahmen des Erklaervideos.
- Verlinkung der Videos (Vorlage `ausgaenge`, Zusatzfeld `mehr`): die letzte Folie zeigt drei Ausgaenge (`tiefer` =
  Beispiel, `seitlich` = naechster Baustein, `zurueck` = Hauptvideo, auf Wunsch `zurueck_bei` als Zeitmarke wie
  `4:10`); an jedem anderen Schritt zeigt `mehr` die Karte „Mehr dazu im Video: <Titel>". Das Modell erfaehrt davon
  nur bei Auftraegen mit Konzept. Die Folien zeigen nur die Titel; die anklickbaren Karten und den Abspann legt man
  beim Hochladen in YouTube an.
- Higgsfield-Uebergaenge (`db/102_video_hf_clips.sql`, Tabelle `marketing.video_hf_clips`): zwischen zwei
  fertigen Szenen kann ein Clip von Higgsfield stehen. Der Higgsfield-Arbeiter schlaegt ihn nur vor (Standbilder,
  Auftragstext, Preis in Credits). Bestellt wird erst nach einem Klick auf der Sales-Seite, je Clip, mit
  aenderbarem Auftragstext; Rowboat kann diese Freigabe nicht geben. Solange ein Uebergang offen ist, wird das
  Video nicht zusammengefuegt. Seit dem Selbstlauf (10.12.2026) ist Higgsfield fest aus: der Werkbank-Arbeiter
  sieht keine Higgsfield-Uebergaenge mehr vor, eine Szene mit `higgsfield` geht als `blende` hinaus. Laufende
  Werke stellt das Einmal-Skript `scripts/werkbank_hf_abschalten.py` um. Das Programm `higgsfield` muss am PC
  angemeldet sein. Jede Bestellung steht in `%LOCALAPPDATA%\VibeMind\werkbank\hf-bestellungen.jsonl`.
- Ablauf: Gliederung, dann je Szene Text und Clip. Jedes Stueck segnet der Betreiber ab (Rowboat
  oder Sales-Seite `/marketing/werkbank`). Sind alle Clips abgenommen, fuegt der Arbeiter das
  Video zusammen (-14 LUFS) und Sales legt es in `/freigaben`.
- Kontext fuer das Modell: aus dem Markenwissen nur `Marke.md`, `Markenhandbuch.md`,
  `Newsletter/` und `Video-Material/` (`claw/video_kontext.py`). In `Video-Material/` keine
  Unterordner und keine Personennamen in Dateinamen: der Dateiname geht mit ans Modell. Aus
  Rowboat nur die Wissensquellen, die in `WERKBANK_ROWBOAT_QUELLEN` stehen (kommagetrennt,
  leer = nichts; gesetzt im Startskript).
- Budget: Agent `marketing-werkbank` in `config/agent_budget.yaml` (aeusseres Repo). Erstes
  Testvideo am 12.11.2026: 6 Modellaufrufe (2 Gliederungen, 1 fuer alle Szenentexte, 3 Rueckgaben).
- Betrieb und Stoerungen: sales-claw `docs/03_RUNBOOK.md`, Abschnitt "Video-Werkbank: Betrieb".

```mermaid
flowchart LR
    Mensch[Sales-Oberflaeche und Pult] --> API[marketing-api :5510]
    Agent[openclaw Gateway :18895] --> Shim[Marketing-Shim :8117]
    Shim --> CLI[Claude-CLI]
    CLI --> MCP[MCP-Sidecar :8130]
    MCP --> API
    API --> DB[(Supabase Schema marketing)]
    Chat[Chat-Arbeiter :8134] --> Shim
    Bild[Bild-Arbeiter :8133] --> Comfy[ComfyUI :8188]
    API --> Auftrag[Versandauftrag]
    Auftrag --> Sales[sales-claw]
    Sales --> Freigabe[Freigabe durch einen Menschen]
```

## Versandmodell

Betreiber-Entscheid 2026-09-12: **sales-claw ist der einzige Versandweg**
(Spec `docs/superpowers/specs/2026-09-12-sales-claw-einziger-versandweg.md`).

1. Das Werkzeug `versand_beauftragen` (`claw/werkzeuge.py`) sendet
   `POST /api/versandauftraege`.
2. Die API ruft `marketing.versandauftrag_anlegen` (Migration
   `db/043_marketing_versandauftraege.sql`).
3. sales-claw legt hoechstens einen offenen Entwurf an, den ein Mensch freigibt.

Kanaele, die das Werkzeug annimmt: `whatsapp`, `email`, `linkedin`,
`linkedin_post`, `bluesky_post`, `mastodon_post`, `telegram_kanal_post`,
`discord_post`, `devto_post` (Migration 092), `youtube_post` (Migration 093,
ein Reel als Short, `medien_datei` Pflicht; `VERSANDKANAELE`; Telegram nicht, obwohl das CHECK in 043 es
noch erlaubt). Die alten Versender `tools/_send_paranoid.py`,
`tools/_send_telegram.py` und `tools/_send_openfang.py` sind durch
`tools/versandsperre.py` gesperrt (Gate 0, nur im LIVE-Modus). Die Umgehung
`MARKETING_VERSAND_TROTZDEM=1` ist moeglich und schreibt eine Warnung ins Log.
Der Gateway-Agent hat keine Kanaele; seine Persona sagt "Du versendest NICHTS".

### Verteiler und Kalender-Ausfuehrung (Stufe A, gebaut 25.12.2026, nicht ausgerollt)

Spec `docs/superpowers/specs/2026-12-25-kanaele-beliefern-design.md`, Ausroll-Liste
`docs/operations/2026-12-25-kanaele-beliefern-ausrollen.md`.

- **Verteiler**: Der Auftrags-Arbeiter (`workers/auftrag_arbeiter.py`) holt fertige Stuecke
  (`GET /api/verteiler/arbeiter/stuecke`). Das sind Textbeitrag, Bildbeitrag, Newsletter-Anriss, Reel ohne
  Auftrag und eigener Reel-Auftrag. Er schreibt je passendem Kanal einen Text (`claw/kanaele.py`, eine Tabelle
  Art -> Kanaele) und gibt je Kanal genau einen Versandauftrag ab (`POST .../abgeben` ->
  `marketing.versandauftrag_anlegen`). Freigeben und Senden liegen weiter bei Sales.
- **Kalender**: faellige, bestaetigte Kampagnen-Eintraege (`GET .../kalender/faellig`) werden an ihrem Tag
  hergestellt. Je nach Art des Eintrags geschieht Folgendes:
  - `post` wird Textbeitrag oder, mit `bild`, Bildbeitrag (`POST .../kalender/{id}/bild`, Migration 122).
  - `video` wird ein eigener Reel-Auftrag, nur mit `MARKETING_BESTELLEN=an`.
  - `newsletter` wird ein Entwurf aus der Vorlage der Marke mit einer Chat-Runde. Nach der Runde und bestandener
    Schoenheitspruefung reicht `POST .../kalender/einreichen` ihn ein (Einreicher `kalender`). Freigeben bleibt von
    Hand.
  - Alle anderen Arten bekommen einen festen Vermerk (`POST .../kalender/{id}/vermerk`).
- Alle Routen unter `/api/verteiler/arbeiter/` verlangen `X-Bild-Key` (vom globalen `X-API-Key` ausgenommen).
  Dazu kommt `POST .../aufraeumen`: eigene Reel-Auftraege werden `fertig`, sobald Sales jeden Versandauftrag
  beantwortet hat.

| Einstellung (Marketing-API) | Werte | Vorgabe | Wirkung |
|---|---|---|---|
| `MARKETING_VERTEILER` | genau `an` | aus | ohne: `stuecke` leer, `abgeben` lehnt ab |
| `MARKETING_KALENDER` | genau `an` | aus | ohne: `kalender/faellig` leer, Ausfuehrung lehnt ab; Textbeitraege nur mit beiden Schaltern |
| `MARKETING_VERTEILER_AB` | ISO 8601 mit Zone | leer = nichts | Stichtag: nur Stuecke, die danach fertig wurden |
| `MARKETING_VERTEILER_MARKEN` | JSON je Firmen-ID: `kanaele`, `link` (nur `https://`), `schlagworte`, `bild` (`""`, `1:1`, `4:5`), `newsletter_vorlage` | `{}` = keine Marke | welche Marke auf welche Kanaele darf |
| `MARKETING_VERTEILER_TAG_JE_MARKE` | 0 bis 20 | 3 | Tagesgrenze je Marke in jedem Baustein |
| `MARKETING_BESTELLEN` | genau `an` (Kosten-Schalter, besteht schon) | aus | ohne: keine Kalender-Videos |

Ein Bild oder Video geht nur mit, wenn `marketing.medien_mandant` es der Marke zuordnet oder es gemeinsam ist.
Der Arbeiter braucht keine neue Einstellung.

## Pult, Gestaltung, Bilder, Chat, Mandanten

- **Pult** (`api/pult.py`, `/api/pult/*`, Header `X-Pult-Key`): Uebersicht,
  Inhalte, Newsletter-Bloecke, Vorlagen und Layouts, Entscheidungen. Datenmodell
  in den Migrationen 050-055.
- **Gestaltung** (`api/gestaltung.py`, `claw/gestaltung.py`): rechnet eine
  Gestaltung zu einem Entwurfsbild. Die Operationen des Gestaltungs-Agenten
  (17, z. B. `block_einfuegen`, `ebene_hinzufuegen`, `bild_erzeugen`) stehen in
  `claw/agent_werkzeuge.py`. Migration 060.
- **Bilder** (`api/bilder.py`, `claw/bild_*.py`): Bildauftraege mit Arbeiter-Routen
  (Header `X-Bild-Key`), Ueberarbeiten, Freistellen, Profi-Vorlagen
  (Migrationen 056-059).
- **Chat-Agent** (`api/chat.py`, `workers/chat_worker.py`): Zwischenstand,
  Vormerken und Stopp (Migration 061).
- **Mandanten**: `vibemind` und `fin2gether` (Migrationen 050, 062).
  Markenwissen wird aus `~/.rowboat/knowledge/companys/<Firma>/` gelesen
  (`claw/markenwissen.py`, Ordner per `ROWBOAT_WISSEN_ORDNER` aenderbar),
  Notizen des Agenten liegen in `<Firma>/Agent-Notizen/`. Die Zuordnung Bild zu
  Mandant steht in `marketing.medien_mandant` (`api/medien_mandant.py`).

Authentifizierung der HTTP-Schicht: global `X-API-Key` (`MARKETING_API_KEY`),
`/api/pult/*` zusaetzlich `X-Pult-Key` (`MARKETING_PULT_KEY`), Arbeiter-Routen
`X-Bild-Key` (`MARKETING_BILD_KEY`), mutierende Vorschlags-Routen
`MARKETING_PROPOSAL_API_KEY`. Fehlt ein Schluessel, antworten die Routen mit 503
(fail-closed).

## Daten

Supabase-Schema `marketing`. 62 Migrationsdateien `db/001` bis `db/062`
(`039` fehlt, zwei Dateien tragen die Nummer `013`), dazu `verify_*.sql`:

- 001-038: Grundschema, Sync, Vorschlaege, Webhooks, Tracking, Bubble-Pipeline.
- 040 Crowdfunding; 041-043 Bruecke zu sales-claw inkl. `versandauftraege`;
  044-049 Layout- und Formularvorlagen.
- 050-052 Pult (Mandanten, Inhalte); 053-055 Newsletter-Bloecke;
  056-059 Bildauftraege, Ueberarbeiten, Profi-Vorlagen, Freistellen;
  060 Gestaltung und `chat_auftraege`; 061 Chat live; 062 `medien_mandant`.
- 104 Marke loeschen raeumt auch die Video-Werkbank (`pult_mandant_loeschen`); Waechter
  `tests/test_marke_loeschen_waechter.py`.
- 122 Bildbeitrag (`verteiler_bildbeitrag_anlegen`, Huelle um `pult_bild_einsetzen`): nur Datei, nicht
  eingespielt; Rueckweg `db/rueckweg/122_bildbeitrag_zurueck.sql`, Nachweis `db/verify_122.sql`.
  Regel: 080 nie ohne danach 122.

Ob eine Migration angewendet wurde, sagen die Dateien nicht; dafuer die
`verify_*.sql` gegen die Datenbank laufen lassen.

## Starten

Vom Verzeichnis `vibemind-os` aus, mit dem gemeinsamen venv des aeusseren Repos
(`reportlab` liegt nur dort):

```powershell
# alle sieben Host-Dienste, nur fehlende werden gestartet
powershell -File spaces/marketing/claw/scripts/marketing-dienste-starten.ps1
# nur pruefen
powershell -File spaces/marketing/claw/scripts/marketing-dienste-starten.ps1 -Pruefen
# einzeln
python -m spaces.marketing.api.server
python -m spaces.marketing.claw.server
```

Das Skript legt ausserdem leere Markenwissen-Vorlagen (`Marke.md`) je Firma an,
wenn der Ordner fehlt.

## Testen

Aus `vibemind-os`:

```powershell
python -m pytest spaces/marketing -q
python -m pytest spaces/marketing/tests/test_cockpit_contract.py -q   # Drift-Waechter der Doku
```

`spaces/marketing/scripts/conftest.py` schliesst `real_case_test.py` aus (ein
Kommandozeilenwerkzeug gegen echte Postfaecher, kein Test). Messwerte (Dateien,
Definitionen) stehen in STATUS.md; ein Durchlaufergebnis ist dort nur
vermerkt, wenn es gemessen wurde.

## Zweite Instanz auf der VM

Laut Betriebsnotiz (seit 2026-09-25) laeuft marketing-api zusaetzlich auf der
Proxmox-VM aus einem Sparse-Checkout `~/marketing-os`, aktualisiert ueber
`deploy/marketing-aktualisieren.sh` in sales-claw und betrieben als systemd-Dienst
`marketing-api.service`. Sie bindet an loopback :5510 und ist im Tailnet
veroeffentlicht. Der PC-Dienst :5510 bleibt fuer die Agenten. Das Skript liegt im
Submodul sales-claw und ist aus diesem Verzeichnis nicht pruefbar.

## Beziehung zu sales-claw

sales-claw liefert die Sales-Oberflaeche, die Kontakt-Tore (Verbotsliste,
Loeschantrag, UWG-Pruefung, Kontakt-Freigabe) und stellt zu. Marketing liefert
Inhalte, Vorlagen, Bilder und Versandauftraege; die Pult-Routen
(`/api/pult/*`) und die Arbeiter-Routen sind die Schnittstelle. Marketing
liest dort nur, was die Routen herausgeben.

## Architectural decisions

| Thema | Entscheidung |
|---|---|
| Speicher | Supabase-Schema `marketing.*`, kein eigenes Postgres |
| Versand | nur ueber sales-claw (Betreiber-Entscheid 2026-09-12); eigene Versender gesperrt (`tools/versandsperre.py`) |
| Auth | globaler `X-API-Key`; `/api/pult/*` eigener `X-Pult-Key`; Arbeiter `X-Bild-Key`; fail-closed |
| Modell | Claude-CLI ueber eigene Shim-Instanz :8117 (Subscription), keine API-Schluessel im Code |
| Modelle lokal | Bilder per ComfyUI/FLUX im PC-Arbeiter; nichts davon auf der VM |
| Workflows | Python-Arbeiter; n8n-Workflows liegen als Dateien in `n8n_workflows/` (7, Nummer 06 fehlt) |
| Mandanten | `vibemind`, `fin2gether`; Markenwissen aus Rowboat |

## Weitere Ordner

`agents/` (MarketingBackendAgent mit 13 `EVENT_TO_TOOL`-Zuordnungen, `runner.py`),
`skills/newsletter-bild`, `vorlagen/newsletter`, `bilder/` (3 ComfyUI-Workflows),
`sync/` (Worker C: IMAP; Abgleich DB <-> Vault seit 076 stillgelegt), `mirofish/` (Qualitaetspruefung,
AGPL-Hinweis in `NOTICE-AGPL.md`), `tools/`, `mockup/`, `curator/`.

## Helper scripts

In `scripts/` (Verzeichnis dieses Space):

| Skript | Zweck |
|---|---|
| `vorlagen_bauen.py`, `vorlagen_einspielen.py`, `vorlagen_galerie.py` | Newsletter-Vorlagen erzeugen, einspielen, ansehen |
| `platzhalter_erzeugen.py` | Platzhalterbilder |
| `bild_probe.py`, `freistellen_probe.py`, `ueberarbeiten_probe.py` | Proben gegen den Bild-Arbeiter |
| `migration_probe.py`, `test_rls.py` | Pruefungen gegen die Datenbank |
| `real_case_test.py` | Schleife durch echte Postfaecher; nie in einem Suitelauf |

Weitere Skripte im Space: `claw/scripts/` (Dienststart) und `n8n_workflows/`
(`import.ps1`, `register_webhooks.ps1`).
