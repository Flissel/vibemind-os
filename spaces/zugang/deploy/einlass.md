# Einlass im Betrieb

Der Einlass (`spaces/zugang/einlass.py`) lässt einen Dienst von VibeMind beim Zugangsdienst fragen, wer anfragt.
Bisher nutzt ihn nur die Marketing-Oberfläche (`spaces/marketing/api/oberflaeche/huelle.py`). Diese Anleitung sagt,
wie er dort eingeschaltet, beobachtet und zurückgenommen wird. Nichts davon ist ausgerollt oder eingeschaltet.

Jeder Schritt, der etwas ändert, startet oder stoppt, trägt den Marker **Eigenes Ja des Betreibers:** und braucht sein
eigenes Ja. Das gilt auch für jeden Schritt des Rückwegs. Ein Ja für einen anderen Schritt gilt nicht. Reine
Leseschritte sagen das mit dem Satz „Dieser Schritt liest nur und ändert nichts.“

Das Repo ist öffentlich: Diese Anleitung nennt keine Adressen, Namen oder Schlüssel. Platzhalter stehen in `<…>`.

## Die drei Einstellungen

In der Umgebung des Marketing-Dienstes:

- `VIBEMIND_ZUGANG_URL`: die Adresse des Zugangsdienstes. Sie muss mit https beginnen; http gilt nur zum eigenen
  Rechner (`127.0.0.1`, `localhost`, `::1`). Eine andere Adresse gilt als leer. Für den eigenen Rechner besser
  `127.0.0.1` als `localhost` schreiben: `localhost` muss erst aufgelöst werden, und die Zeit dafür zählt gegen die
  Zeitgrenze von 3 Sekunden.
  Läuft der Dienst unter Windows, prüft der Einlass das Zertifikat des Zugangsdienstes nur gegen die Wurzeln des
  Rechners (Speicher ROOT), nicht gegen die dort abgelegten Zwischenzertifikate (Speicher CA). Windows lässt in CA
  abgelaufene Kopien liegen; Python lehnte damit am 08.12.2026 ein gültiges Zertifikat als abgelaufen ab. Das steckt
  in `spaces/zugang/vertrauen.py`. Der Einlass lädt diese Datei; wer ihn einzeln einpackt, nimmt beide mit.
- `VIBEMIND_ZUGANG_ORGANISATION`: der Kurzname der Organisation, für die der Dienst läuft. Ein ungültiger Kurzname
  gilt als leer.
- `VIBEMIND_ZUGANG_STUFE_MARKETING`: `aus`, `melden` oder `scharf`.
  - Fehlt sie oder ist sie leer, gilt `aus`.
  - Groß- und Kleinschreibung und Leerzeichen am Rand zählen nicht.
  - Jeder andere Wert gilt als `scharf`, auch ein Tippfehler.

Was die Stufen tun:

- `aus`: wie bisher. Nur der feste Schlüssel `MARKETING_UI_KEY` öffnet die Oberfläche; der Zugangsdienst wird nicht
  gefragt.
- `melden`: Der Schlüssel öffnet weiter. Zusätzlich öffnet eine gültige Anmeldung, wenn der Zugangsdienst für sie den
  Bereich `marketing` nennt. Was `scharf` ablehnen würde, steht gebündelt im Log (unten).
- `scharf`: Nur wen der Zugangsdienst erlaubt, kommt hinein. Der Schlüssel allein öffnet die Seiten und JSON-Wege
  unter `/oberflaeche/` nicht mehr. Fehlt die Adresse oder die Organisation, ist die Oberfläche zu: 503 für jede
  Anfrage. Antwortet der Zugangsdienst nicht, gilt für eine Anmeldung seine letzte Antwort weiter, bis die Anmeldung
  abläuft (höchstens 12 Stunden); ohne eine solche Antwort gibt es 503.

Der feste Schlüssel selbst geht auf keiner Stufe an den Zugangsdienst.

`MARKETING_UI_KEY` bleibt auf jeder Stufe gesetzt, auch auf `scharf`. Formularmarke und signierte Adressen hängen an
ihm. Ohne ihn ist die Oberfläche auf jeder Stufe zu (503).

**Was `scharf` nicht schließt: die signierten Adressen.** Medien (Reels, Folgen), Bilder, Vorschauen und die Bilder
der Editor-Vorschau werden über signierte Adressen geholt (`medien.py`, `vorlagen.py`, Bildweg in `editor.py`). Diese
Adressen prüfen keine Anmeldung; ihre Signatur ist mit `MARKETING_UI_KEY` gerechnet. Wer diesen Wert kennt, kann auch
auf `scharf` selbst solche Adressen ausstellen. Heute hält jede Installation der App den Wert. Darum gehört zum
Umschalten auf `scharf` ein neuer `MARKETING_UI_KEY` (Schritt 5 unten).

Wie schnell ein Entzug wirkt:

- Der Dienst merkt sich eine Antwort des Zugangsdienstes 60 Sekunden lang. Ein entzogener Bereich oder eine Sperre
  wirkt darum innerhalb einer Minute, solange der Zugangsdienst antwortet.
- Antwortet er nicht, gilt eine alte Antwort weiter, wie oben beschrieben.
- Signierte Adressen, die schon ausgestellt sind, gelten bis zu ihrem Ablauf (Medien bis zu 2 Stunden, Vorschauen
  und Editor-Bilder 15 Minuten), solange `MARKETING_UI_KEY` gleich bleibt. Ein neuer Schlüssel macht sie sofort
  ungültig.

Zwei Grenzen gegen einen hängenden Zugangsdienst:

- Eine Anfrage wartet höchstens 3 Sekunden auf ihn, alles zusammen; danach zählt er als nicht erreichbar.
- Scheitert eine Frage, weil er nicht erreichbar ist (keine Antwort, Zeitgrenze oder Status ab 500), werden 5 Sekunden
  lang Anmeldungen ohne alte Antwort sofort abgewiesen, ohne ihn zu fragen. Eine alte Antwort gilt nur für eine Anmeldung, deren eigene Prüfung gerade gescheitert ist.

## Die App

Mit `VIBEMIND_ANMELDUNG=an` meldet sich die App beim Start an. Dafür braucht sie auch selbst `VIBEMIND_ZUGANG_URL`.
Der Marketing-Reiter (`MARKETING_UI_URL`) bekommt dann bei jeder Anfrage die Anmeldung statt `MARKETING_UI_KEY`. Ist
die Anmeldung aus, bekommt er den Schlüssel wie bisher.

Die Marketing-Adresse der App muss mit https beginnen oder auf den eigenen Rechner zeigen (`127.0.0.1`, `localhost`,
`[::1]`). Sonst schickt die App bei eingeschalteter Anmeldung gar nichts mit (eine Zeile im Log der App, ohne
Adresse). Der Marketing-Dienst antwortet dann mit 401 (seine eigene Seite heißt „Nicht angemeldet“), und der Reiter
zeigt statt der Oberfläche die Statuskarte der App.

## Reihenfolge beim Einschalten

1. **Eigenes Ja des Betreibers:** den Zugangsdienst ausrollen, nach `ausrollen.md`. Jeder Schritt dort braucht wieder
   sein eigenes Ja.
2. **Eigenes Ja des Betreibers:** den Marketing-Dienst mit diesen Einstellungen neu starten:
   `VIBEMIND_ZUGANG_URL=<adresse-des-zugangsdienstes>`, `VIBEMIND_ZUGANG_ORGANISATION=<kurzname>`,
   `VIBEMIND_ZUGANG_STUFE_MARKETING=melden`. `MARKETING_UI_KEY` bleibt, wie er ist. Für die App ändert sich dadurch
   nichts: Ihr Schlüssel öffnet weiter.
3. **Eigenes Ja des Betreibers:** in der App die Anmeldung einschalten (`VIBEMIND_ANMELDUNG=an`) und die App neu
   starten.
4. Einige Tage das Log des Marketing-Dienstes beobachten (unten). Dieser Schritt liest nur und ändert nichts.
5. **Eigenes Ja des Betreibers:** erst dann `VIBEMIND_ZUGANG_STUFE_MARKETING=scharf` setzen, im selben Schritt einen
   NEUEN Wert für `MARKETING_UI_KEY` setzen und den Marketing-Dienst neu starten. Den alten Wert danach von den
   Rechnern entfernen, auf denen die App läuft (mit eingeschalteter Anmeldung schickt die App ihn nicht mehr). Ohne
   neuen Schlüssel kann jeder mit dem alten Wert weiter signierte Adressen ausstellen (oben). Offene Seiten müssen
   danach neu laden, weil auch die Formularmarke am Schlüssel hängt.

Schritt 3 vor Schritt 2 lässt den Marketing-Reiter bei der Statuskarte der App stehen (HTTP 401): Auf `aus` kennt der
Dienst nur den Schlüssel, die App schickt ihn nicht mehr, und der Dienst antwortet mit seiner Seite „Nicht
angemeldet“.

## Was `melden` ins Log schreibt

Eine Zeile im Log des Marketing-Dienstes (Logger `zugang.einlass`, Stufe WARNING). Auf `scharf` steht dieselbe Zeile
mit `stufe=scharf`:

```
zugang-einlass dienst=marketing stufe=melden art=<art> ueber=<alt|-> anzahl=<n>
```

- `art`: warum die Anfrage nicht über die Anmeldung hineinkommt: `kein_wert` (nichts mitgeschickt), `unbekannt`,
  `fremd` (andere Organisation), `gesperrt`, `bereich_fehlt`, `nicht_erreichbar`, `nicht_eingerichtet` (Adresse oder
  Organisation fehlt), `alter_schluessel` (die Anfrage brachte den festen Schlüssel `MARKETING_UI_KEY`; er wird nicht
  an den Zugangsdienst geschickt).
- `ueber=alt`: Die Anfrage kam nur über den alten Schlüssel hinein. `scharf` würde sie ablehnen.
- `ueber=-`: Die Anfrage wurde abgelehnt, auf einem Weg, der den Zugang prüft.
- `anzahl`: wie viele solche Anfragen seit der letzten Zeile mit derselben `art` und demselben `ueber` kamen, diese
  eingeschlossen.

Gebündelt: Je Paar aus `art` und `ueber` steht höchstens eine Zeile in 60 Sekunden. Was dazwischen kommt, zählt die
nächste Zeile dieses Paars mit. Kommt danach keine Anfrage mehr, erscheint diese Zählung nicht. Eine Anfrage, die über
die Anmeldung hineinkommt, schreibt keine Zeile. Kein Wert und keine Adresse steht in einer Zeile. Das Stylesheet und
die signierten Adressen prüfen den Zugang nicht und schreiben darum keine Zeile.

Woran man erkennt, dass `scharf` niemanden aussperren würde: Über mehrere Tage, in denen die App mit eingeschalteter
Anmeldung den Marketing-Reiter benutzt, steht keine Zeile mit `ueber=alt` im Log. Jede solche Zeile heißt: Jemand kam
nur mit dem Schlüssel hinein, etwa eine App mit ausgeschalteter Anmeldung (dann meist `art=alter_schluessel`). Erst
klären, wer das ist, dann `scharf`. Wer das war, sagt die Zeile nicht; dafür das Zugriffslog des Marketing-Dienstes
zur selben Zeit lesen. Zeilen mit `art=nicht_erreichbar` heißen: Der Zugangsdienst hat nicht geantwortet. Auf `scharf`
wäre das ein 503.

## Rückweg

- **Eigenes Ja des Betreibers:** `VIBEMIND_ZUGANG_STUFE_MARKETING=aus` setzen (oder die Zeile entfernen) und den
  Marketing-Dienst neu starten. Danach öffnet wieder nur `MARKETING_UI_KEY`; der Zugangsdienst wird nicht gefragt.
- **Eigenes Ja des Betreibers:** in der App die Anmeldung ausschalten (`VIBEMIND_ANMELDUNG=aus` oder die Zeile
  entfernen) und die App neu starten. Bis dahin zeigt der Marketing-Reiter die Statuskarte der App (HTTP 401; der
  Dienst antwortet mit seiner Seite „Nicht angemeldet“), weil die App die Anmeldung statt des Schlüssels schickt.
  Wurde in Schritt 5 ein neuer `MARKETING_UI_KEY` gesetzt, braucht die App diesen neuen Wert (eigenes Ja).

Wer nur `scharf` zurücknehmen will, setzt `melden` und startet den Dienst neu (eigenes Ja). Dann öffnen Schlüssel und
Anmeldung beide.

## Nicht geprüft

- Diese Anleitung ist noch nie gelaufen. Geprüft ist der Einlass nur in Tests gegen die Vorschau des Zugangsdienstes,
  nicht gegen den echten Zugangsdienst und nicht im laufenden Marketing-Dienst.
