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
  Rechner (`127.0.0.1`, `localhost`, `::1`). Eine andere Adresse gilt als leer.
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
- `scharf`: Nur wen der Zugangsdienst erlaubt, kommt hinein. Der Schlüssel allein öffnet die Oberfläche nicht mehr.
  Fehlt die Adresse oder die Organisation, ist die Oberfläche zu: 503 für jede Anfrage. Antwortet der Zugangsdienst
  nicht, gilt für eine Anmeldung seine letzte Antwort weiter, bis die Anmeldung abläuft (höchstens 12 Stunden); ohne
  eine solche Antwort gibt es 503.

`MARKETING_UI_KEY` bleibt auf jeder Stufe gesetzt, auch auf `scharf`. Formularmarke und signierte Adressen hängen an
ihm. Ohne ihn ist die Oberfläche auf jeder Stufe zu (503).

Der Dienst merkt sich eine Antwort des Zugangsdienstes 60 Sekunden lang. Ein entzogener Bereich wirkt darum spätestens
nach einer Minute.

## Die App

Mit `VIBEMIND_ANMELDUNG=an` meldet sich die App beim Start an. Dafür braucht sie auch selbst `VIBEMIND_ZUGANG_URL`.
Der Marketing-Reiter (`MARKETING_UI_URL`) bekommt dann bei jeder Anfrage die Anmeldung statt `MARKETING_UI_KEY`. Ist
die Anmeldung aus, bekommt er den Schlüssel wie bisher.

Die Marketing-Adresse der App muss mit https beginnen oder auf den eigenen Rechner zeigen (`127.0.0.1`, `localhost`,
`[::1]`). Sonst schickt die App bei eingeschalteter Anmeldung gar nichts mit (eine Zeile im Log der App, ohne
Adresse). Der Marketing-Dienst antwortet dann mit 401 „Nicht angemeldet“, und der Reiter zeigt statt der Oberfläche
die Statuskarte der App.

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
5. **Eigenes Ja des Betreibers:** erst dann `VIBEMIND_ZUGANG_STUFE_MARKETING=scharf` setzen und den Marketing-Dienst
   neu starten.

Schritt 3 vor Schritt 2 lässt den Marketing-Reiter mit „Nicht angemeldet“ stehen: Auf `aus` kennt der Dienst nur den
Schlüssel, die App schickt ihn nicht mehr, und der Dienst antwortet mit 401.

## Was `melden` ins Log schreibt

Eine Zeile im Log des Marketing-Dienstes (Logger `zugang.einlass`, Stufe WARNING):

```
zugang-einlass dienst=marketing stufe=melden art=<art> ueber=<alt|-> anzahl=<n>
```

- `art`: warum der Zugangsdienst die Anfrage nicht erlaubt: `kein_wert` (nichts mitgeschickt), `unbekannt`, `fremd`
  (andere Organisation), `gesperrt`, `bereich_fehlt`, `nicht_erreichbar`, `nicht_eingerichtet` (Adresse oder
  Organisation fehlt).
- `ueber=alt`: Die Anfrage kam nur über den alten Schlüssel hinein. `scharf` würde sie ablehnen.
- `ueber=-`: Die Anfrage wurde schon jetzt abgelehnt.
- `anzahl`: wie viele solche Anfragen seit der letzten Zeile mit derselben `art` und demselben `ueber` kamen, diese
  eingeschlossen.

Gebündelt: Je Paar aus `art` und `ueber` steht höchstens eine Zeile in 60 Sekunden. Was dazwischen kommt, zählt die
nächste Zeile dieses Paars mit. Kommt danach keine Anfrage mehr, erscheint diese Zählung nicht. Eine Anfrage, die über
die Anmeldung hineinkommt, schreibt keine Zeile. Kein Wert und keine Adresse steht in einer Zeile.

Woran man erkennt, dass `scharf` niemanden aussperren würde: Über mehrere Tage, in denen die App mit eingeschalteter
Anmeldung den Marketing-Reiter benutzt, steht keine Zeile mit `ueber=alt` im Log. Jede solche Zeile heißt: Jemand kam
nur mit dem Schlüssel hinein, etwa eine App mit ausgeschalteter Anmeldung. Erst klären, wer das ist, dann `scharf`.
Zeilen mit `art=nicht_erreichbar` heißen: Der Zugangsdienst hat nicht geantwortet. Auf `scharf` wäre das ein 503.

## Rückweg

- **Eigenes Ja des Betreibers:** `VIBEMIND_ZUGANG_STUFE_MARKETING=aus` setzen (oder die Zeile entfernen) und den
  Marketing-Dienst neu starten. Danach öffnet wieder nur `MARKETING_UI_KEY`; der Zugangsdienst wird nicht gefragt.
- **Eigenes Ja des Betreibers:** in der App die Anmeldung ausschalten (`VIBEMIND_ANMELDUNG=aus` oder die Zeile
  entfernen) und die App neu starten. Bis dahin steht der Marketing-Reiter mit „Nicht angemeldet“, weil die App die
  Anmeldung statt des Schlüssels schickt.

Wer nur `scharf` zurücknehmen will, setzt `melden` und startet den Dienst neu (eigenes Ja). Dann öffnen Schlüssel und
Anmeldung beide.

## Nicht geprüft

- Diese Anleitung ist noch nie gelaufen. Geprüft ist der Einlass nur in Tests gegen die Vorschau des Zugangsdienstes,
  nicht gegen den echten Zugangsdienst und nicht im laufenden Marketing-Dienst.
