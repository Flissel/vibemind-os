# Starter für den zweiten Ausführer

Das Gehirn kann eine Desktop-Aufgabe mit seiner eigenen Schleife erledigen oder von einem fremden Programm erledigen
lassen, dem zweiten Ausführer. Dieses Programm heißt Freefall. Der Starter ist der kleine Dienst dazwischen: Er läuft an
dem PC, der bedient wird, nimmt vom Gehirn einen Auftrag an, startet Freefall dafür, wacht darüber und beendet es wieder.

**Stand:** gebaut und bis zu einem Stellvertreter-Programm getestet, nicht ausgerollt. Mit dem echten Freefall lief noch
nichts ([Nicht geprüft](#nicht-geprüft)).

```text
Auftrag → Gehirn (Leitstelle) → Starter, Port 8183 → Freefall mit eigenem Gehirn, Port 8184 → Word, Excel oder Editor
                                                             ↓
                                                 Abo-Zugang auf diesem PC → Modell
```

- **Ein Auftrag nennt genau eine App:** Word, Excel oder den Editor. Nennt er keine oder zwei, startet nichts. Die App gehört
  an den Anfang, vor den Text, und der Satz muss ein Befehl oder eine Bitte sein: „Schreibe im Editor Hallo Welt“. Steht sie nur
  dahinter („Schreibe Hallo, die Zahlen stehen in Excel“), ist es eine Aussage („In Excel findest du die Zahlen“), ist der
  Befehl verneint („Öffne Word nicht“) oder kommt eine zweite irgendwo vor, startet im Zweifel auch nichts. Enthält der Text ein
  „nicht“, hilft ein Doppelpunkt davor: „Schreibe in Word: ich komme nicht“.
- **Es läuft höchstens ein Auftrag.** Kann Freefall nicht, endet die Aufgabe mit einem Grund. Die Schleife springt nicht ein.
- **Der Starter installiert nichts,** sucht nichts und beendet nur, was er selbst gestartet hat.

Drei Wörter kommen öfter vor. Die **Schleife** ist der eingebaute Weg des Gehirns, einen Schritt nach dem anderen. Der
**Werkzeug-Dienst** führt das Aufgabenbuch und bedient für die Schleife Maus und Tastatur. Der **Abo-Zugang** ist ein Dienst auf
diesem PC, über den ein Programm das Modell aus dem Abo fragt.

## Zuerst: Sind echte Klicks an?

**Im Betrieb sind echte Klicks normalerweise an.** Einen Trockenlauf gibt es nur, wenn sie jemand vorher ausschaltet.
Entschieden wird das allein am Werkzeug-Dienst (Eintrag `spaces-desktop` in OpenFang): Steht dort
`VIBEMIND_DESKTOP_AUSFUEHREN` auf `1`, bedient jeder Auftrag wirklich Programme. Im Starter gibt es dafür keinen Schalter,
und im PowerShell-Fenster hat er keine Wirkung.

So siehst du nach, ohne einen Auftrag zu geben: Frage im Chat **„Läuft der Desktop-Dienst?“**

| In der Antwort steht | Bedeutung |
|---|---|
| „Trockenlauf“ | Die Schleife fasst nichts an, und Freefall bekommt jeden Auftrag als Trockenlauf |
| „echte Klicks an“ | **Hier aufhören.** Der nächste Auftrag klickt und tippt echt |

Kommt keine von beiden Antworten, ebenfalls aufhören. **Ohne diese Prüfung keinen Auftrag geben.**

Der Schalter gilt für alle Desktop-Aufgaben, auch für die der Schleife. Ihn umzulegen ist eine eigene Entscheidung des
Betreibers und kein Schritt dieser Anleitung. Danach hier noch einmal fragen.

## Einstellungen

### Am Starter

Alle kommen aus der Umgebung. Ein falscher Wert beendet den Start mit einem Satz und Rückgabe 2. Nur beim Schlüssel nicht: Ist
er zu kurz oder seine Datei nicht lesbar, startet der Dienst, aber es gilt keiner, und er lehnt jede Anfrage ab.

| Name | Vorgabe | Erlaubt |
|---|---|---|
| `VIBEMIND_DESKTOP_STARTER_PORT` | `8183` | 1024 bis 65535, nicht 8765 und 8766, nicht derselbe wie der nächste |
| `VIBEMIND_DESKTOP_FREEFALL_PORT` | `8184` | ebenso; hier läuft das mitgelieferte Gehirn von Freefall |
| `VIBEMIND_DESKTOP_FREEFALL_EXE` | leer | vollständiger Pfad zu `freefall-windows.exe` |
| `VIBEMIND_DESKTOP_FREEFALL_ABO_URL` | leer | nur `http://127.0.0.1:<Port>/v1`, ohne Schrägstrich am Ende |
| `VIBEMIND_DESKTOP_FREEFALL_MODELL` | `sonnet` | höchstens 60 Zeichen aus `a-z`, `A-Z`, Ziffern, Punkt, Unterstrich, Bindestrich |
| `VIBEMIND_DESKTOP_FREEFALL_RUNDEN` | `10` | 1 bis 30 Planungsrunden je Auftrag; jede ist ein Aufruf des Abos |
| `VIBEMIND_SPRACHE_SCHLUESSEL_FILE` oder `VIBEMIND_SPRACHE_SCHLUESSEL` | leer | mindestens 32 Zeichen; die Datei geht vor |

Dazu `VIBEMIND_DESKTOP_AUFGABEN_DIR`, der Aufgaben-Ordner. Es muss derselbe sein wie beim Werkzeug-Dienst, sonst sieht der
Starter den [Not-Aus](../sprache/README.md#not-aus) nicht. Ohne die Angabe gilt `%LOCALAPPDATA%\VibeMind\desktop-aufgaben`.

### Am Gehirn

| Name | Wert |
|---|---|
| `VIBEMIND_DESKTOP_ZWEITER_URL` | `http://127.0.0.1:8183`. Läuft das Gehirn im Container: `http://host.docker.internal:8183` |
| `VIBEMIND_SPRACHE_SCHLUESSEL_FILE` oder `VIBEMIND_SPRACHE_SCHLUESSEL` | derselbe Schlüssel wie am Starter |
| `VIBEMIND_DESKTOP_AUSFUEHRER` | nicht setzen. Mit `zweiter` ginge **jede** Desktop-Aufgabe an Freefall. Ohne die Angabe nur ein Auftrag, der es ausdrücklich verlangt |

Der Schlüssel ist derselbe wie beim Sprachdienst: [so wird er angelegt](../sprache/README.md#schlüssel-anlegen). Er geht
nie über die Leitung. Die Uhren von Gehirn und Starter dürfen höchstens 60 Sekunden auseinander gehen.

## Ausprobieren ohne Freefall

Hier wird nichts bedient und kein Auftrag gegeben. Gebraucht wird Windows und dasselbe Python wie für den Sprachdienst,
aber weder Mikrofon noch Gehirn.

### 1. Vorbereiten

Ein PowerShell-Fenster öffnen, beide Pfade anpassen:

```powershell
$python = "C:\Pfad\zur\Umgebung\Scripts\python.exe"
Set-Location "C:\Pfad\zu\vibemind-os"
$env:VIBEMIND_SPRACHE_SCHLUESSEL_FILE = "$env:LOCALAPPDATA\VibeMind\sprache-schluessel.txt"
```

### 2. Starten

```powershell
& $python -m spaces.desktop.starter
```

Zu sehen sind drei Sätze:

```text
Starter läuft auf http://127.0.0.1:8183. Beenden: Strg+C.
Das fremde Programm ist nicht eingerichtet. Seinen Ort nennt VIBEMIND_DESKTOP_FREEFALL_EXE.
Der Abo-Zugang ist nicht eingerichtet. Seine Adresse nennt VIBEMIND_DESKTOP_FREEFALL_ABO_URL.
```

Steht dort auch „Es gilt kein Schlüssel“, stimmt der Pfad zur Schlüsseldatei nicht, oder der Schlüssel darin hat weniger als
32 Zeichen. „Port 8183 ist belegt“ heißt meistens:
Der Starter läuft schon.

### 3. Den Stand lesen

In einem **zweiten** PowerShell-Fenster zuerst Schritt 1 wiederholen. Dann diesen Block einfügen. Er zeigt den Schlüssel
nicht an:

```powershell
$stand = @'
import http.client, json, time
from spaces.desktop.starter.dienst import KOPF, zeichen
from spaces.desktop.starter.einstellungen import laden
e = laden()
kopf = {KOPF: zeichen(e.schluessel, "GET", "/stand", b"", int(time.time()))}
leitung = http.client.HTTPConnection("127.0.0.1", e.port, timeout=10)
leitung.request("GET", "/stand", headers=kopf)
print(json.dumps(json.loads(leitung.getresponse().read()), indent=2))
'@
$stand | & $python -
```

Zu sehen ist:

```text
{
  "ok": true,
  "dienst": "desktop-starter",
  "grund": "zweiter_nicht_eingerichtet",
  "lauf": null
}
```

`grund` nennt das erste Hindernis ([was die Gründe heißen](#gründe-und-was-hilft)); `null` heißt bereit. `lauf` ist der
letzte Auftrag. Steht dort `zweiter_schluessel`, benutzen die beiden Fenster nicht denselben Schlüssel. Endet der Block mit
`ConnectionRefusedError`, läuft der Starter nicht.

### 4. Beenden

Im ersten Fenster Strg+C. Es erscheint „Starter wird beendet. …“, und nach höchstens einigen Sekunden ist die Eingabe
wieder frei.

## Ausprobieren mit Freefall, im Trockenlauf

Im Trockenlauf soll Freefall die App nur lesen und planen, aber weder klicken noch tippen. Geprüft hat das noch niemand,
darum nur mit einem leeren Editor probieren. Auch im Trockenlauf [verlässt etwas den Rechner](#was-den-rechner-verlässt),
und jede Planungsrunde kostet einen Aufruf des Abos.

**Der Trockenlauf schützt nicht vor fremdem Text.** Auch hier liest das Modell, was in der App steht. Steht dort eine Anweisung,
kann es ihr folgen. Darum darf es auf diesem PC keine Werkzeuge haben ([Schritt 2](#2-prüfen-was-der-abo-zugang-zulässt)).

Vorher muss da sein:

- **Freefall 0.3.0,** vom Betreiber selbst installiert. Neben dem Ordner `bin` mit `freefall-windows.exe` muss der Ordner
  `brain` liegen, darin `python\python.exe`.
- **Eine eigene Instanz des Abo-Zugangs** mit eigenem Budget, und zwar in der Textfassung und ohne Werkzeuge. Es gibt sie noch
  nicht. [Was dafür zu tun ist](#was-zum-ausrollen-gehört-und-nicht-getan-ist), steht am Ende; auch die Frage nach den Konnektoren
  in Schritt 4 dort muss geklärt sein.
- **Das Gehirn** mit den [Einstellungen von oben](#am-gehirn), einem Prozess (`BRAIN_HTTP_WORKERS=1`) und danach neu gestartet.

Bitte in dieser Reihenfolge, und erst weiter, wenn ein Schritt klappt.

### 1. Prüfen, dass echte Klicks aus sind

[Wie oben](#zuerst-sind-echte-klicks-an): Die Antwort muss „Trockenlauf“ enthalten. Sonst hier aufhören.

### 2. Prüfen, was der Abo-Zugang zulässt

Er muss Bilder wegwerfen und dem Modell die eingebauten Werkzeuge der Claude-CLI nehmen. Beides zu prüfen kostet keinen Aufruf
des Modells. **MCP-Werkzeuge und Konnektoren zeigt diese Prüfung nicht.** Dafür gibt es nur die Startdatei
([Ausroll-Schritt 3](#was-zum-ausrollen-gehört-und-nicht-getan-ist)) und Ausroll-Schritt 4.

**a) Welche Datei läuft, und wie?** Der Abo-Zugang nennt die Datei beim Start in seiner ersten Zeile. Je nach Start
steht sie in seinem Fenster oder in seiner Log-Datei. Es muss `desktop-freefall` dastehen und am Ende `claude_code_openai_shim.py`:

```text
budget-waechter aktiv fuer desktop-freefall (shim: C:\…\.local\bin\claude_code_openai_shim.py)
```

Ob die Werkzeuge aus sind, zeigt er beim Start **nicht**. Das steht nur in seiner Startdatei: Sie muss alle Zeilen aus
[Ausroll-Schritt 3](#was-zum-ausrollen-gehört-und-nicht-getan-ist) enthalten. Am Log zu sehen ist es erst nach dem ersten
Auftrag ([Schritt 7](#7-der-erste-auftrag)).

**b) Was tut diese Datei?** Im zweiten Fenster, nach Schritt 1 „Vorbereiten“ von oben. In der letzten Zeile des Blocks
muss derselbe Pfad stehen wie eben:

```powershell
$bildprobe = @'
import http.client, json, os, sys, threading
from http.server import ThreadingHTTPServer
from pathlib import Path
for name in [n for n in os.environ if n.upper().startswith(("SHIM_", "VIBEMIND_"))]:
    del os.environ[name]
sys.dont_write_bytecode = True
datei = Path(sys.argv[1])
sys.path.insert(0, str(datei.parent))
shim = __import__(datei.stem)
beim_modell = []
def statt_modell(**was):
    beim_modell.append((was["transcript"], was.get("disable_builtin_tools") is True))
    raise shim.ShimError("nur eine Probe")
shim.run_claude = statt_modell
dienst = ThreadingHTTPServer(("127.0.0.1", 0), shim.Handler)
threading.Thread(target=dienst.serve_forever, daemon=True).start()
teile = [{"type": "text", "text": "Nur Text"},
         {"type": "image_url", "image_url": {"url": "data:image/png;base64,QUJD"}}]
anfrage = json.dumps({"stream": True, "messages": [{"role": "user", "content": teile}]})
for schalter in ("1", ""):
    os.environ["SHIM_TOOL_CALLS"] = schalter
    leitung = http.client.HTTPConnection("127.0.0.1", dienst.server_port, timeout=20)
    leitung.request("POST", "/v1/chat/completions", anfrage)
    leitung.getresponse().read()
    [(text, ohne_werkzeuge)] = beim_modell
    beim_modell.clear()
    print("mit SHIM_TOOL_CALLS=1:" if schalter else "ohne den Schalter:",
          "Bild verworfen," if text == "User: Nur Text" else "BILD GEHT WEITER,",
          "eingebaute Werkzeuge aus" if ohne_werkzeuge else "EINGEBAUTE WERKZEUGE AN")
'@
$bildprobe | & $python - "$env:USERPROFILE\.local\bin\claude_code_openai_shim.py"
```

Der Block startet die Datei für einen Augenblick auf einem freien Port, schickt ihr einen Text mit einem erfundenen Bild und
zeigt, was beim Modell angekommen wäre. Statt des Modells antwortet er selbst. Zwischen anderen Zeilen müssen diese stehen:

```text
mit SHIM_TOOL_CALLS=1: Bild verworfen, eingebaute Werkzeuge aus
ohne den Schalter: Bild verworfen, EINGEBAUTE WERKZEUGE AN
```

Die erste zählt, so soll der Dienst laufen. Die zweite zeigt, warum der Schalter Pflicht ist. **Steht in der ersten etwas
anderes, hier aufhören.** Wird der Abo-Zugang geändert oder neu gestartet, noch einmal prüfen.

Das prüft die Datei, nicht den laufenden Dienst. Ihn selbst zu fragen geht nicht ohne Aufruf des Modells, denn beide Fassungen
melden sich gleich. Darum braucht es a) und b).

### 3. Freefall und den Abo-Zugang nennen

Im ersten Fenster, nach Schritt 1 „Vorbereiten“ von oben. Pfad und Port anpassen:

```powershell
$env:VIBEMIND_DESKTOP_FREEFALL_EXE = "C:\Pfad\zu\Freefall\bin\freefall-windows.exe"
$env:VIBEMIND_DESKTOP_FREEFALL_ABO_URL = "http://127.0.0.1:8185/v1"
& $python -m spaces.desktop.starter
```

Jetzt darf nur noch der Satz „Starter läuft auf …“ erscheinen.

### 4. Den Stand lesen

Im zweiten Fenster, Block von oben. Jetzt muss `"grund": null` dastehen.

### 5. Den Editor vorbereiten

Alles speichern, was offen ist. Den Editor öffnen und leer lassen. Im Trockenlauf startet der Starter keine App, sie muss
schon offen sein.

### 6. Noch einmal prüfen, diesmal über den ganzen Weg

Im zweiten Fenster diesen Block einfügen. Er merkt sich nur, wie ein Auftrag an Freefall geht, und sendet noch nichts. Läuft
das Gehirn nicht unter `http://127.0.0.1:5000`, vorher `$env:VIBEMIND_SPRACHE_BRAIN_URL` setzen.

```powershell
$bestelle = @'
import sys, time
from spaces.desktop.sprache.einstellungen import laden
from spaces.desktop.sprache.uebergabe import Klient
e = laden()
klient = Klient(e.brain_url, e.schluessel)
kennung = klient.auftrag(sys.argv[1], "zweiter")["id"]
while not (stand := klient.stand(kennung))["fertig"]:
    time.sleep(1)
print("trocken:", stand["trocken"])
print("grund:", stand["grund"])
print(stand["bericht"])
'@
```

Jetzt geht der erste Satz hinaus, und zwar einer ohne App. Damit fährt Freefall gar nicht los, auch wenn echte Klicks an
wären. Die Antwort verrät aber, ob sie an sind:

```powershell
$bestelle | & $python - "Sage nur, ob echte Klicks an sind"
```

Es muss dastehen:

```text
trocken: True
grund: keine_ziel_app
Nicht geschafft: Sage nur, ob echte Klicks an sind. Der Auftrag nennt nicht klar genau eine App als Ziel. …
```

**Steht bei `trocken` `False` oder `None`, hier aufhören.** Steht dort ein anderer Grund, hilft die
[Tabelle](#gründe-und-was-hilft).

Der Block kann auch mit einem Fehler enden:

- `nicht_belegt`: Das Gehirn hat einen anderen Schlüssel. Es hat nichts angenommen.
- `LeitstelleWeg`: Das Gehirn läuft nicht, oder es hat nicht rechtzeitig geantwortet. Dann kann der Auftrag trotzdem
  angenommen sein: zuerst [anhalten](#anhalten), dann neu versuchen.

**Strg+C beendet nur das Warten, nicht den Auftrag.** Er läuft weiter, bis er fertig ist oder jemand ihn
[anhält](#anhalten).

### 7. Der erste Auftrag

Der Schalter kann seit eben umgelegt worden sein. Darum den Satz ohne App aus Schritt 6 **unmittelbar vorher noch einmal**
schicken, und nur bei `trocken: True` gleich danach:

```powershell
$bestelle | & $python - "Schreibe im Editor Hallo Welt"
```

Das kann einige Minuten dauern. Danach steht `trocken: True` da und ein Bericht, der mit „Trockenlauf, nichts ausgeführt“
oder „Nicht geschafft“ beginnt. **Steht dort `trocken: False`, hier aufhören:** Dann lief dieser
Auftrag schon mit echten Klicks. Der Editor muss immer noch leer sein. Steht etwas darin, nicht weitermachen.

**Dann ins Log des Abo-Zugangs sehen.** Seit diesem Auftrag muss dort eine Zeile stehen, die mit `round:` beginnt. Fehlt sie,
nicht weitermachen: Dann waren die eingebauten Werkzeuge an, oder es kam keine Antwort des Modells zustande. Ob Freefall mit der
gestreamten Antwort zurechtkommt, zeigt sich ebenfalls hier: Endet der Auftrag trotz dieser Zeile mit „Nicht geschafft“, kann es
daran liegen.

Echte Klicks gehören nicht in diese Anleitung. Darüber entscheidet der Betreiber, wenn der Trockenlauf samt Anhalten
geklappt hat.

## Anhalten

- **Über das Gehirn,** hält alle Desktop-Aufträge an, auch wartende, und auch einen Auftrag, den Freefall noch von vor einem
  Neustart des Gehirns fährt: Dazu fragt es den Starter. `ok` ist nur `True`, wenn das Anhalten bestätigt ist. Sonst sofort den
  Not-Aus setzen:

  ```powershell
  Invoke-RestMethod -Method Post http://127.0.0.1:5000/api/desktop/stopp
  ```

- **Not-Aus:** die Datei `STOP` im Aufgaben-Ordner ([Befehle](../sprache/README.md#not-aus)). Der Starter sieht auch dann
  danach, wenn das Gehirn ausfällt.
- **Echte Klicks ausschalten** (`VIBEMIND_DESKTOP_AUSFUEHREN` am Werkzeug-Dienst) hält einen echten Auftrag an, aber erst,
  wenn der Werkzeug-Dienst **neu gestartet** ist, denn er liest den Schalter nur beim Start. Danach merkt es das Gehirn in
  etwa 5 Sekunden. Hängt der Dienst, wartet eine Frage bis zum HTTP-Limit des Gehirns (`CAPABILITY_HTTP_TIMEOUT_S`, Vorgabe
  60 Sekunden), und erst danach kommt die nächste: Dann dauert es gut eine Minute. Kann das Gehirn das Aufgabenbuch nicht selbst
  lesen, endet der Auftrag bei einem hängenden Dienst früher, nach zwei Fehlversuchen von je höchstens 5 Sekunden, mit
  `aufgabenbuch_nicht_lesbar`. Wenn es eilt, einen der beiden Wege darüber nehmen. Wer echte Klicks einschaltet, ändert an einem
  laufenden Trockenlauf nichts.
- **Den Starter beenden** (Strg+C): Er hält den Auftrag an. Das Programm kann dabei noch bis zu 4 Sekunden weiterlaufen.
  Wird der Starter abgeschossen, endet das Programm sofort mit ihm.
- **Zweimal Esc** sehen Freefall und der Sprachdienst. Der Sprachdienst hält damit nur an, was er selbst übergeben hat, und
  mit dem echten Freefall ist es nicht geprüft. Also nicht darauf verlassen.

Reißt nur die Verbindung zum Gehirn ab, beendet der Starter den Auftrag spätestens nach 30 Sekunden selbst.

## Wenn der Desktop belegt bleibt

Bestätigt der Starter das Anhalten nicht, startet das Gehirn keine neue Desktop-Aufgabe, auch keine für die Schleife. Das
geschieht nur, wenn Freefall oder eines seiner Kinder sich nicht beenden lässt, der Starter hängt oder den Schlüssel nicht
annimmt. Belegt bloß ein anderes Programm Port 8184, sperrt das nichts: Der nächste Auftrag an Freefall endet mit
`zweiter_port_belegt`, die Schleife arbeitet weiter.

Ist der Desktop belegt, endet jeder Auftrag mit „Der zweite Ausführer hat noch nicht angehalten, die Maus ist nicht frei. …“.
So steht es im Fenster des Sprachdienstes, im Block oben und im Chat. Das hilft:

1. **Den Starter neu starten:** Strg+C, dann wieder `& $python -m spaces.desktop.starter`. Das Programm endet mit ihm, und
   das Gehirn gibt den Platz nach wenigen Sekunden frei.
2. **Wurde der Schlüssel getauscht?** Dann nimmt der Starter auch das Anhalten nicht an. Auf beiden Seiten denselben
   Schlüssel eintragen und den Starter neu starten. Liest das Gehirn ihn aus der Datei, merkt es den neuen von selbst. Steht
   er in seiner Umgebung, muss auch das Gehirn neu starten.

**Ist der Schlüssel falsch oder fehlt er, sperrt schon ein Stopp den ganzen Desktop.** Ist am Gehirn die Adresse des Starters
gesetzt, fragt es bei jedem Stopp auch dort nach. Nimmt der Starter den Schlüssel nicht an, gilt kein Stopp als bestätigt, auch
wenn nur die Schleife lief. Nach „Stopp“ oder zweimal Esc setzt der Sprachdienst dann den Not-Aus, und kein Auftrag läuft
mehr, bis die Datei `STOP` von Hand gelöscht ist. Fehlt der Schlüssel am Gehirn und läuft es im Container, geschieht das auch
ohne laufenden Starter. Dasselbe geschieht, wenn die Uhren von Gehirn und Starter mehr als 60 Sekunden auseinander gehen; dann
hilft es, die Uhr zu stellen, nicht der Schlüssel. Erst die Ursache beheben, dann
[`STOP` löschen](../sprache/README.md#not-aus), sonst setzt der nächste Stopp sie wieder.

## Gründe und was hilft

Links steht, was die Blöcke oben als `grund` zeigen. Der Bericht sagt dasselbe als Satz. Hier steht, was auf dem Weg über
Freefall entstehen kann; andere Gründe betreffen jede Desktop-Aufgabe.

| Grund | Was hilft |
|---|---|
| `zweiter_nicht_erreichbar` | Starter starten; `VIBEMIND_DESKTOP_ZWEITER_URL` am Gehirn prüfen |
| `zweiter_adresse_unzulaessig` | `VIBEMIND_DESKTOP_ZWEITER_URL` zeigt nicht auf diesen Rechner; [so muss sie lauten](#am-gehirn) |
| `trockenlauf_nicht_moeglich` | Am Gehirn fehlt `VIBEMIND_DESKTOP_ZWEITER_URL`, oder die Adresse zeigt nicht auf diesen Rechner |
| `zweiter_nicht_eingerichtet` | Adresse am Gehirn, Pfad zu Freefall oder Adresse des Abo-Zugangs fehlt oder stimmt nicht |
| `zweiter_unvollstaendig` | Der Ordner `brain` neben `bin` fehlt; Freefall neu installieren |
| `zweiter_schluessel` | Verschiedene Schlüssel, oder die Uhren gehen mehr als 60 Sekunden auseinander |
| `zweiter_port_belegt` | Auf Port 8184 läuft etwas anderes, etwa ein offenes Freefall oder die Vorschau des Portfolio-Space |
| `zweiter_abo_nicht_erreichbar` | Die eigene Instanz des Abo-Zugangs starten |
| `zweiter_beschaeftigt` | Der letzte Auftrag ist noch nicht zu Ende; warten oder anhalten |
| `zweiter_anderer_laeuft` | Ein von Hand geöffnetes Freefall beenden |
| `keine_ziel_app` | Im Auftrag genau eine App nennen, und zwar am Anfang: „In Word schreibe …“, „Schreibe im Editor …“, „Öffne Excel und …“. Ohne Verneinung und mit höchstens 2000 Zeichen |
| `ziel_app_nicht_offen` | Trockenlauf: Die App vorher selbst öffnen. Sonst: Sie ging gleich nach dem Start wieder zu; selbst öffnen |
| `ziel_app_startet_nicht` | Die App von Hand öffnen und den Auftrag noch einmal geben. Ist sie schon offen, ließen sich die Fenster gerade nicht lesen: noch einmal versuchen |
| `fenster_gesperrt` | Ein Fenster der App steht auf der Sperrliste; dieses Fenster schließen. Findet sich keines, ließ sich irgendein Fenster gerade nicht auslesen: noch einmal versuchen |
| `zweiter_gescheitert` | Freefall hat es nicht geschafft. Am Bildschirm nachsehen, wie weit es kam, dann einfacher sagen oder von Hand erledigen |
| `zweiter_abgebrochen` | Starter oder Freefall endete mitten im Auftrag, oder das Gehirn meldete sich 30 Sekunden lang nicht. Läuft der Starter noch? Am Bildschirm nachsehen, dann neu versuchen |
| `zweiter_aufruf_falsch` | Ein Fehler im Starter oder eine andere Fassung von Freefall als 0.3.0; Fassung prüfen, sonst melden |
| `zeitgrenze` | Der Auftrag dauerte zu lange, möglich sind höchstens etwa 7 Minuten; in kleinere Aufträge teilen |
| `not_aus` | Die Datei `STOP` liegt im Aufgaben-Ordner; [so wird der Not-Aus aufgehoben](../sprache/README.md#not-aus) |
| `gestoppt`, `von_aussen_beendet` | Jemand hat den Auftrag angehalten; nichts zu tun |
| `klicks_ausgeschaltet` | Jemand hat echte Klicks ausgeschaltet, während der Auftrag lief. Am Bildschirm nachsehen, wie weit er kam |
| `aufgabenbuch_nicht_lesbar` | Der Werkzeug-Dienst antwortet nicht; läuft er? |
| `freigabe_ausstehend` | Der Auftrag wartet in OpenFang auf eine Freigabe |
| `schleife_abgebrochen` | Ein unerwarteter Fehler im Gehirn; in dessen Log nachsehen |
| `braucht_bestaetigung` | [Siehe unten](#bestätigungen) |
| `reagiert_nicht`, `maus_nicht_frei` | [Der Desktop bleibt belegt](#wenn-der-desktop-belegt-bleibt) |
| `budget_erschoepft` | Das Tagesbudget für Freefall ist aufgebraucht |

## Was den Rechner verlässt

Freefall plant mit einem Modell. Dorthin gehen über den Abo-Zugang:

- der Auftrag,
- Namen und Werte der Bedienelemente der **einen** App, die der Auftrag nennt, also auch Text, der dort in Feldern steht,
- die Antworten des Modells, als Verlauf bei jeder weiteren Runde.

**Auch im Trockenlauf.** Ton und Text aus anderen Fenstern gehören nicht dazu.

**Freefall schickt aber auch ein Bild des Bildschirms mit.** Es bleibt nur dann auf diesem PC, wenn dort die Textfassung des
Abo-Zugangs läuft (`claude_code_openai_shim.py`): Sie wirft Bilder weg und reicht nur Text weiter. Der Abo-Zugang des Marketings
(`marketing_shim.py`) gibt Bilder an das Modell. Mit ihm verließe alles den Rechner, was auf dem Bildschirm zu sehen ist. Der
Starter merkt den Unterschied nicht. Darum vorher [selbst prüfen](#2-prüfen-was-der-abo-zugang-zulässt).

Freefall fragt vor dem ersten Mal nach einer Zustimmung dazu. Der Starter gibt sie bei jedem Aufruf
mit (`--yes`), und Freefall merkt sie sich im Benutzerordner. Wer das nicht will, darf Freefall hier nicht eintragen.

Den Auftrag und die Ausgabe von Freefall schreibt der Starter in kein Log. Auftrag und Bericht stehen im Aufgabenbuch auf
diesem PC, wie bei der Schleife. Freefall bekommt von ihm weder unseren Schlüssel
noch andere Zugangsdaten aus der Umgebung.

## Bestätigungen

Vor Senden, Löschen, Bezahlen und Zugangsdaten fragt Freefall nach. Hier sitzt niemand, der antwortet, darum lautet die
Antwort immer Nein. Der Schritt geschieht nicht, und die Aufgabe endet mit „Ein Schritt hätte eine Bestätigung gebraucht und
wurde deshalb nicht ausgeführt.“, auch wenn Freefall selbst Erfolg meldet. Solche Schritte von Hand erledigen. Von selbst
bestätigt niemand etwas; das bleibt so, bis der Sprachdienst prüfen kann, wer spricht.

Welcher Schritt eine Bestätigung braucht, entscheidet Freefall, nicht wir.

## Grenzen

**Was Freefall in der App tut, prüft niemand Schritt für Schritt.** Die Regeln der Schleife (nur Text aus dem Auftrag tippen,
heikle Knöpfe meiden) gelten hier nicht.

**Ungespeicherte Arbeit kann verloren gehen.**

- Öffnet Freefall selbst ein Programm, wird es am Ende des Auftrags hart beendet, ohne zu speichern.
- Die App, die der Auftrag nennt, bleibt offen, gleich ob sie schon offen war oder der Starter sie geöffnet hat. Beim Anhalten
  kann halb getippter Text darin stehen bleiben.

**Die Sperrliste schützt nur zum Teil.** Vor dem Start sieht der Starter die Titel aller Fenster der App durch. Steht eines auf
der Sperrliste (Kennwörter, Bank, Privates), startet nichts, auch wenn es minimiert ist. Nicht bemerkt werden:

- Fenster, die zu einem anderen gehören (etwa ein Kennwort-Dialog), und Fenster auf einem anderen virtuellen Desktop,
- Fenster ohne Titel oder ohne Programmnamen,
- Reiter, die gerade nicht vorn sind,
- ein gesperrtes Fenster, das erst während des Auftrags aufgeht. Öffnet der Starter die App selbst, wartet er nach ihrem Fenster
  2 Sekunden und sieht unmittelbar vor Freefall noch einmal alle Fenster durch. Ein altes Dokument, das noch später
  aufgeht, bemerkt er nicht.

**Sonst noch:**

- Tastenkürzel mit Strg, Alt oder Umschalt lehnt Freefall in dieser Betriebsart ab. Aufgaben, die nur so gehen, schafft es nicht.
- „Fertig“ ist die Meldung von Freefall. Auch ein Auftrag, der mit einer Rückfrage endete, kann so gemeldet werden. Am
  Bildschirm nachsehen.
- „Nie zwei zugleich“ gilt je Gehirn-Prozess. Der Starter selbst nimmt immer nur einen Auftrag an.
- Öffnet der Starter die App, wartet er bis zu 25 Sekunden auf ihr Fenster. Diese Zeit fehlt dem Auftrag. Der Not-Aus wirkt
  so lange erst danach, also bis zu 27 Sekunden später. Freefall startet dann nicht mehr.
- Fällt der Starter mitten im Auftrag aus, stehen 0 Schritte im Bericht, auch wenn schon etwas geschehen ist.
- Jeder Auftrag an den Starter gilt nur einmal und nur 60 Sekunden lang. Nach seinem Neustart weiß er nicht mehr, welche schon
  da waren; ein mitgelesener ließe sich in dieser Minute noch einmal schicken.
- Port 8184 ist auch die Vorgabe der Vorschau in `spaces/portfolio/tests/vorschau.py`. Beides zugleich geht nur, wenn eines
  einen anderen Port bekommt.

## Nicht geprüft

Getestet ist der ganze Weg vom Auftrag bis zum Bericht mit einem Stellvertreter für Freefall, auch Anhalten, falscher
Schlüssel und ein Starter, der mitten im Auftrag stirbt. Fenster, App-Start und Abo-Zugang waren dabei Attrappen. Offen ist:

- **alles mit dem echten Freefall:** ob es mit unseren Einstellungen startet, was es ausgibt, wie es anhält, ob ein
  Trockenlauf wirklich nichts anfasst
- ob der Abo-Zugang die Anfragen von Freefall annimmt, ob es ohne Bild zurechtkommt, und wie lange eine Runde dauert
- ob Freefall mit der gestreamten Antwort zurechtkommt, die der Abo-Zugang mit `SHIM_TOOL_CALLS=1` gibt
- ob das Modell trotz allem Konnektoren des Abo-Kontos (Post, Kalender, Ablage) als Werkzeuge bekommt; vor dem ersten Lauf zu
  prüfen, siehe [Ausroll-Schritt 4](#was-zum-ausrollen-gehört-und-nicht-getan-ist)
- der echte Start von Word, Excel und Editor: Ob das Programmfenster von Word und Excel wirklich an seiner Fensterklasse zu
  erkennen ist und das Ladebild nicht zählt, und ob 2 Sekunden reichen, bis eine wiederhergestellte Sitzung ihre Dokumente zeigt
- der Weg aus dem Container als Ganzes. Gemessen ist dort nur ein einzelner Ruf an einen Starter, der nicht läuft: Er wird in
  etwa 10 Millisekunden abgewiesen
- der Starter im Dauerbetrieb, mit Ruhezustand und Bildschirmsperre

## Was zum Ausrollen gehört und nicht getan ist

1. **Zwei Zeilen in die Port-Registry** `vibemind.config.json` (die für 8182 und 8183 stehen schon darin). 8185 ist ein
   Vorschlag:

   ```json
   "desktop_freefall_gehirn": 8184,
   "desktop_freefall_shim": 8185,
   ```

2. **Ein Eintrag im Budget** unter `agenten`, in der Datei, auf die `VIBEMIND_BUDGET_CONFIG` zeigt. Mit 10 Runden je Auftrag
   reichen 150 Aufrufe für mindestens 15 Aufträge am Tag:

   ```yaml
   desktop-freefall: {bereich: betrieb, klasse: auftrag, modell: sonnet, tagesgrenze: 150, wrapper: shim}
   ```

3. **Eine eigene Instanz des Abo-Zugangs** auf Port 8185, nur an `127.0.0.1`. Es muss die Textfassung sein:
   `scripts/brain_devops_shim.py` aus dem äußeren Repo. Sie bucht das Budget und lädt `.local\bin\claude_code_openai_shim.py` aus
   dem Benutzerordner. **Nicht nehmen:** `spaces/marketing/claw/shim/marketing_shim.py`, denn sie gibt Bilder an das Modell.
   In die Startdatei gehören alle diese Zeilen:

   ```bat
   set "VIBEMIND_AGENT=desktop-freefall"
   set "SHIM_TOOL_CALLS=1"
   set "ENABLE_CLAUDEAI_MCP_SERVERS=false"
   set "SHIM_EXTRA_MCP_CONFIG="
   set "CAPTAIN_ARTIFACT_ROOT="
   set "SHIM_MODUL="
   set "SHIM_DUMP_DIR="
   ```

   **`SHIM_TOOL_CALLS=1` ist Pflicht:** Nur damit verliert das Modell die eingebauten Werkzeuge der Claude-CLI (Dateien, Befehle,
   Netz), und es liest hier fremden Text. Die vier leeren Zeilen löschen geerbte Werte: Die ersten beiden gäben dem Modell wieder
   Werkzeuge, `SHIM_MODUL` lüde eine andere Datei, `SHIM_DUMP_DIR` legte jede Anfrage samt Bild auf der Platte ab.

   Danach die Zeile, die ihn startet, beide Pfade angepasst. Ohne `--port` nähme er 8114, und der gehört einem anderen Dienst:

   ```bat
   "C:\Pfad\zur\Umgebung\Scripts\python.exe" "C:\Pfad\zum\aeusseren-Repo\scripts\brain_devops_shim.py" --host 127.0.0.1 --port 8185
   ```
4. **Vor dem ersten Lauf die Konnektoren des Abo-Kontos klären:** `SHIM_TOOL_CALLS=1` nimmt sie nicht weg. In der Umgebung des
   Dienstes `claude mcp list` aufrufen; dort darf keiner stehen (Post, Kalender, Ablage). `ENABLE_CLAUDEAI_MCP_SERVERS=false` soll
   sie sperren. Ob Freefall die gestreamte Antwort versteht, muss vorher niemand klären: Das zeigt der erste Trockenlauf.
5. **Freefall 0.3.0 installieren.** Das macht der Betreiber selbst.
6. **Den Schlüssel** am Gehirn und am Starter hinterlegen, dazu `VIBEMIND_DESKTOP_ZWEITER_URL` am Gehirn.
7. **Starter und Abo-Zugang in die Startliste** des Betriebs aufnehmen. Es gibt keine geplante Aufgabe und keinen Autostart.

Ob Freefall besser ist als die Schleife, misst danach der Rahmen für [Probeaufgaben](../probeaufgaben/README.md).
