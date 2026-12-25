# Sales für Teams: ein Agent je Team, Mitglieder aus der VibeMind-Anmeldung

Stand 2026-12-25. Die beiden offenen Fragen hat der Betreiber am 25.12. beantwortet; die
Koordination liest das als Freigabe des Entwurfs. Gebaut ist nichts.

## Wozu

Der Sales-Agent wird heute von genau einer Person bedient: dem Betreiber, im Chat seines
WhatsApp-Kontos mit sich selbst. Die Web-Oberfläche von Sales hat eine eigene Anmeldung mit Name
und Passwort und weiß nichts von der VibeMind-Anmeldung.

Ziel ist, dass ein ganzes Team denselben Agenten benutzt, vor allem am Handy. Jedes Mitglied
schreibt von seinem eigenen Gerät, der Agent weiß, wer schreibt, und wer zum Team gehört, steht an
einer einzigen Stelle: in der VibeMind-Anmeldung. Wer dort gesperrt wird, ist überall draußen.

## Entscheidungen des Betreibers (25.12.)

- Ein Team ist dasselbe wie heute ein Laden in Sales: eigener Agent, eigener Kalender, eigene
  Kontakte. Teams gehören zu einer Organisation, die Mitarbeiter sind Mitglieder der Organisation.
- Je Team ein Agent, den alle Mitglieder benutzen, über ihr WhatsApp oder ihr Telegram.
  Bei WhatsApp schreiben alle an eine gemeinsame Team-Nummer.
- Je Team ein gemeinsamer Kalender, in dem die Termine der einzelnen Mitglieder übereinander
  liegen.
- Es gibt nur zwei Stufen: Der Admin sieht alles, alle anderen sind Mitglieder. Eine eigene
  Freigabe-Rolle gibt es nicht.
- Die eigene Anmeldung von Sales bleibt, damit der Zugriff vom Handy im Browser weiter geht.
- Eine Sperre in der VibeMind-Anmeldung wirkt sofort.
- Der Admin sieht wirklich alles, auch private Termine der Mitglieder im Klartext.
- Es bleibt bei der heutigen Nummer des Ladens als Team-Nummer.

## Ziele, Nicht-Ziele, was nie passieren darf

Ziele:

1. Die Liste „wer gehört zu welchem Team und unter welcher Nummer oder welchem Telegram-Konto
   schreibt er" liegt im Zugangsdienst und wird dort in der Verwaltung gepflegt.
2. Ein Mitglied, das an die Team-Nummer oder den Team-Bot schreibt, wird als Bediener behandelt.
3. Jeder Entwurf gehört dem Mitglied, das ihn bestellt hat. Nur dessen „ja" schickt ihn ab.
4. Der Admin kommt mit seiner VibeMind-Anmeldung in die Web-Oberfläche jedes Teams.
5. Der Teamkalender zeigt je Mitglied dessen Termine, zusammen in einer Ansicht.

Nicht-Ziele:

- Kein Agent über mehrere Teams. Die Trennung der Läden (Schema, Container, Konto) bleibt.
- Kein Umbau der bestehenden Rollen `lesen`, `freigeben`, `kalender`. Sie bleiben für die eigene
  Anmeldung bestehen; neue Leute bekommen nur Admin oder Mitglied.
- Keine eigene WhatsApp-Kopplung je Mitglied. Niemand muss sein privates WhatsApp öffnen.

Was nie passieren darf:

- Ein Kunde bekommt Bediener-Rechte, weil er im Chat behauptet, Betreiber oder Mitglied zu sein.
  Wer Bediener ist, entscheidet der Server am Absender, nie das Sprachmodell am Text.
- Eine Nachricht eines Mitglieds an den Agenten wird als Kundenverkehr gebucht.
- Ein Mitglied gibt den Entwurf eines anderen Mitglieds frei. Der Server lehnt das ab, im Chat
  wie in der Web-Oberfläche.
- Ein Dienst-Schlüssel führt zu einer Sitzung in der Web-Oberfläche.
- Der Umbau sperrt den Betreiber aus. Sein heutiger Weg (Chat mit sich selbst, eigene Anmeldung)
  geht in jedem Zwischenstand weiter.

## Wie es heute ist

Sales (Stand `cea6f93`):

- Zwei Wege hängen am selben WhatsApp-Konto. Das Gateway des Agenten ist selbst gekoppelt und
  entscheidet über `allowFrom`, welche Absender der Agent überhaupt sieht. In dieser Liste stehen
  die Nummern des Betreibers und die Kunden, denen der Agent selbst antworten darf. Der zweite
  Weg ist der Posteingang (`sales-inbox`), der jede Nachricht in die Datenbank schreibt.
- Wer Bediener ist, steht nur in den Regeln des Agenten („der Betreiber schreibt ausschließlich
  aus seinem Chat"). Der Server prüft es nicht: `auftrag_betreiber` ist ein Schalter, den das
  Modell selbst setzt, und eine Freigabe im Chat schreibt fest `betreiber` in `approved_by`.
- Der Posteingang verwirft nur eigene Nachrichten im Chat mit sich selbst. Jede fremde Nachricht
  bucht er als Kundenantwort. Ein Mitglied, das an die Team-Nummer schreibt, wäre heute ein Kunde.
- Telegram gibt es nur nach außen (Entwürfe an Kontakte, Hinweise an den Betreiber). Eingehende
  Telegram-Nachrichten verarbeitet nichts; der Telegram-Eingang des Gateways ist ausgeschaltet.
- Kalender: `eigene_termine` gehört dem Laden, nicht einer Person. Die Handy-Termine kommen aus
  genau einem Kalender je Laden. `kalender_quellen` und `kalender_konten` kennen schon einen
  Besitzer und die Trennung geschäftlich und privat.

Zugangsdienst (vibemind-os, `spaces/zugang`):

- Es gibt Organisation, Mitglied (mit `admin`), Schlüssel und Regeln mit Bereichen. Ein Team gibt
  es nicht, und zu einem Mitglied sind weder Nummer noch Telegram-Konto hinterlegt.
- `GET /v1/zugang` beantwortet nur, ob der eine Anfragende hinein darf. Die Liste der Mitglieder
  gibt es nur für angemeldete Verwalter, nicht für einen Dienst-Schlüssel.
- Eine Sperre wirkt im Zugangsdienst sofort. Das Prüfmodul `einlass.py` merkt sich jede Antwort
  60 Sekunden; fällt der Zugangsdienst aus, gilt die letzte Antwort bis zu 12 Stunden.

## Wege, die ich geprüft habe

**A. Team-Liste im Zugangsdienst, Sales fragt dort nach (gewählt).** Mitglieder, Teams und Kanäle
liegen im Zugangsdienst. Sales hält eine Kopie für den Betrieb und fragt bei jeder Bediener-Aktion
nach. Eine Sperre wirkt überall, die Verwaltung bleibt an einem Ort. Kostet drei neue Tabellen und
eine neue Auskunft im Zugangsdienst.

**B. Team-Liste in Sales, Spalte `telefon` an `benutzer`.** Der kleinste Umbau. Aber die Liste
läge je Laden in Sales, eine Sperre in der VibeMind-Anmeldung würde den Agenten nicht erreichen,
und der Wunsch „Sales an die VibeMind-Anmeldung" wäre nur für den Browser erfüllt.

**C. Jedes Mitglied koppelt sein eigenes WhatsApp.** Jeder schreibt wie heute der Betreiber im
Chat mit sich selbst. Braucht je Person eine eigene Sitzung am Server, und der Agent läse das
private WhatsApp jedes Mitglieds mit. Der Betreiber hat die Team-Nummer gewählt.

## Der Entwurf

Die Arbeit ist zu groß für einen Plan. Sie zerfällt in einen Versuch und fünf Teile, die
nacheinander gebaut und einzeln ausgerollt werden. Jeder Teil lässt den heutigen Betrieb
unverändert, solange sein Schalter aus ist.

### Zuerst: der Versuch zum Absender

Bevor irgendetwas an einer Datenbank geändert wird, klärt ein kurzer Versuch an einer
Probe-Umgebung: Kann das Gateway dem Werkzeug-Server verlässlich mitgeben, von welchem Absender
die laufende Unterhaltung stammt (Sitzungsschlüssel, Kopfzeile oder ein vom Gateway gesetztes
Feld, das das Modell nicht überschreiben kann)?

- Geht es: alle fünf Teile in der Reihenfolge unten.
- Geht es nicht: Teil 1, Teil 3 und Teil 5 werden trotzdem gebaut; „wer hat bestellt" kommt dann
  nur aus der Web-Oberfläche. Teil 2 und Teil 4 warten, bis ein Weg gefunden ist. Eine Prüfung,
  die sich auf eine Angabe des Modells verlässt, ist keine.

Stand des Nachlesens (25.12., an einer älteren lokalen Fassung des Gateways und an dessen Doku,
nicht an der eingesetzten Fassung geprüft):

- Von sich aus gibt das Gateway bei einem Werkzeug-Aufruf nichts zur Sitzung mit; der
  Werkzeug-Server bekommt nur Name und Argumente. Feste Kopfzeilen gelten für alle Sitzungen.
- Es gibt eine Einhängestelle vor jedem Werkzeug-Aufruf (`before_tool_call`). Sie kennt den
  Sitzungsschlüssel, der bei getrennten Sitzungen je Absender aus Kanal und Absender besteht, und
  kann Argumente überschreiben oder den Aufruf sperren. Das ist der Weg für den Versuch: ein
  kleines Plugin setzt bei jedem Sales-Werkzeug ein festes Feld `bediener` und sperrt unbekannte
  Absender; was das Modell in dieses Feld schreibt, zählt nicht.
- Getrennte Agenten je Absender helfen nicht, weil die Werkzeug-Server für alle Agenten gleich
  eingestellt sind. Der Umweg über den Posteingang („letzte Nachricht vor N Sekunden") bricht bei
  zwei Mitgliedern gleichzeitig und bei Telegram.
- Der Versuch muss an der eingesetzten Fassung zeigen: Die Einhängestelle greift auch bei den
  Werkzeugen des Sales-Servers, der Absender stimmt bei zwei Handys gleichzeitig, das
  überschriebene Feld kommt an, ein unbekannter Absender wird gesperrt, und bei Zeitüberschreitung
  läuft kein Aufruf daran vorbei.
- Zusätzlich offen: Der Werkzeug-Server nimmt heute Aufrufe aus seinem ganzen Netz ohne Anmeldung
  an. Damit das Feld `bediener` etwas wert ist, darf nur das Gateway ihn erreichen, oder das Feld
  wird mit einem Schlüssel gezeichnet, den der Agent nicht lesen kann.

### Teil 1: Teams und Kanäle im Zugangsdienst

Neue Tabellen in einer Migration `003`, mit Rückweg-Datei:

- `zugang.team (org_id, kurzname, name)`: die Teams einer Organisation.
- `zugang.team_mitglied (org_id, team, konto_kennung)`: wer in welchem Team ist.
- `zugang.mitglied_kanal (org_id, konto_kennung, kanal, kennung, bestaetigt_am)`: `kanal` ist
  `whatsapp` oder `telegram`; `kennung` ist die Nummer im internationalen Format oder die
  Telegram-Kennung des Kontos. Eindeutig je `(kanal, kennung)` über alle Organisationen, damit
  eine Nummer nie zwei Personen gehört.

Verwaltung: Der Admin legt Teams an, ordnet Mitglieder zu und trägt die WhatsApp-Nummer ein. Für
Telegram erzeugt die Verwaltung einen einmaligen Code; das Mitglied schickt ihn an den Team-Bot,
damit ist sein Konto verknüpft. Eine Telegram-Kennung wird nie von Hand eingetragen.

Neue Auskunft für Dienste, nur mit einem Dienst-Schlüssel, der das neue Recht `team_auskunft` für
genau ein Team hat:

- `GET /v1/team/{org}/{team}` liefert die Mitglieder des Teams mit Konto, Anzeigename, `admin`,
  Kanälen und der wirksamen Sperre. Admins der Organisation stehen in jeder Team-Liste.
- Ein Schlüssel für Team A bekommt für Team B `403`.

### Teil 2: Mehrere Bediener über die Team-Nummer

Voraussetzung ist der gelungene Versuch zum Absender.

- **Abgleich.** Ein kleiner Dienst je Laden holt die Team-Liste alle 30 Sekunden und schreibt sie
  in eine Tabelle `team_mitglieder` im Schema des Ladens. Aus ihr und den freigegebenen Kunden
  entsteht `allowFrom` des Gateways. Die Betreiber-Nummern von heute bleiben fest darin.
- **Posteingang.** Eine Nachricht von einer Team-Nummer wird nicht als Kundenantwort gebucht,
  sondern nach dem Muster des Chats mit sich selbst verworfen. Die Auflösung der internen
  Absender-Kennung auf die Nummer läuft über denselben Weg wie heute bei Kunden.
- **Bediener-Prüfung am Server.** Jedes Werkzeug, das heute nur für den Betreiber gedacht ist,
  prüft: Der Absender der Unterhaltung steht in `team_mitglieder` und ist nicht gesperrt. Vor
  jedem Versand fragt der Server den Zugangsdienst frisch, ohne Zwischenspeicher.
- **Entwurf gehört einer Person.** `drafts` bekommt `bestellt_von`. Freigeben darf nur, wer
  bestellt hat, oder ein Admin; `approved_by` trägt das Konto statt fest `betreiber`.
- **Entwürfe ohne Besteller.** Legt der Agent von sich aus einen Entwurf an (Antwort auf einen
  Kunden, Nachfassen), bleibt `bestellt_von` leer. Einen solchen Team-Entwurf darf jedes Mitglied
  des Teams freigeben; festgehalten wird, wer es war. Der Auto-Betrieb läuft unverändert ohne
  „ja" und schreibt weiter `auto-betrieb`. Die Hinweise an den Betreiber gehen unverändert an
  die heute eingestellte Stelle.
- **Regeln des Agenten.** Der Satz zum Betreiber-Chat wird ersetzt: Bediener ist, wen der Server
  als Bediener meldet. Der Agent spricht jedes Mitglied mit Namen an und zeigt nur dessen
  Entwürfe als „deine".
- **Kontakte.** Eine Nummer der Team-Liste ist nie Kunde. Steht sie schon als Kontakt in der
  Datenbank, bleibt der Kontakt liegen, der Agent schreibt ihn nicht mehr an.

Schalter `SALES_TEAM=an` je Laden. Aus heißt: alles wie heute.

### Teil 3: Web-Oberfläche über die VibeMind-Anmeldung

Ein Einstieg wie beim Lernen: `/anmelden/vibemind` nimmt die Anmeldung der App einmal entgegen,
prüft sie über das Prüfmodul für den Bereich `sales`, lässt nur Menschen durch und setzt dann die
bestehende Sitzung von Sales. Zuordnung über eine neue Spalte `benutzer.zugang_konto`; fehlt die
Zeile, wird sie beim ersten Einstieg angelegt. Admin der Organisation wird in jedem Team mit
vollen Rechten angelegt, ein Mitglied nur in seinem Team. Die eigene Anmeldung bleibt daneben.
Jede Anfrage liest wie heute Rolle und Sperre frisch; dazu kommt die Sperre aus `team_mitglieder`.

Intern bekommt eine Zeile mit `zugang_konto` die bestehende Rolle `freigeben`; die Rollen selbst
werden nicht umgebaut. Für solche Zeilen gilt in der Web-Oberfläche dieselbe Besitz-Regel wie im
Chat: eigene Entwürfe und Team-Entwürfe ja, Entwürfe anderer Mitglieder nur als Admin. Für
Benutzer der eigenen Anmeldung ohne `zugang_konto` ändert sich nichts.

### Teil 4: Telegram als Eingang

Ein neuer Bot je Team, getrennt vom heutigen Bot des Ladens, über den Entwürfe an Kontakte und
Hinweise an den Betreiber gehen. So mischen sich Kundenverkehr und Bedienung nie. Der Telegram-Eingang des Gateways wird eingeschaltet, `allowFrom` für Telegram
kommt aus derselben Team-Liste. Der einmalige Code aus Teil 1 verknüpft das Konto. Bediener-Prüfung
und Besitz der Entwürfe sind dieselben wie in Teil 2. Kunden schreiben den Bot nicht an; wer nicht
in der Liste steht, bekommt keine Antwort.

### Teil 5: Teamkalender mit Überlagerung

`eigene_termine` bekommt `besitzer` (Konto). Jedes Mitglied kann seinen Handy-Kalender verbinden;
`kalender_konten` trägt dafür schon den Besitzer. Die Ansicht zeigt alle Mitglieder mit je einer
Farbe und einem Filter je Person. Private Termine anderer bleiben für Mitglieder wie heute verdeckt („belegt"). Der Admin sieht
sie im Klartext. Wer seinen Handy-Kalender verbindet, bekommt das vorher in einem Satz gesagt
und kann einzelne Kalender weglassen.
Legt der Agent einen Termin an, gehört er dem Mitglied, das ihn bestellt hat.

## Was „sofort" bei der Sperre heißt

- Versand und jede Freigabe: sofort, weil der Server davor frisch nachfragt.
- Der Agent antwortet einem gesperrten Mitglied nicht mehr: nach spätestens 30 Sekunden.
- Web-Oberfläche: bei der nächsten Anfrage nach dem Abgleich, also nach spätestens 30 Sekunden.
- Fällt der Zugangsdienst aus, gilt die letzte Liste weiter, aber versendet wird nur noch vom
  Betreiber über seinen heutigen Weg. Kein Mitglied kann in dieser Zeit etwas abschicken.

## Festlegungen der Koordination (vom Betreiber umzuwerfen)

- Reihenfolge: erst der Versuch zum Absender, dann die Teile 1, 2, 3, 4, 5.
- Ein Mitglied gibt nie den Entwurf eines anderen Mitglieds frei; der Server sperrt das hart.
  Team-Entwürfe ohne Besteller darf jedes Mitglied freigeben.
- Telegram bekommt je Team einen eigenen, neuen Bot.
- Ein Mitglied darf in seinem Team alles, was heute der Betreiber im Chat darf, auch versenden.
  Der Admin darf dasselbe in jedem Team.
- Das „ja" vor dem Versand bleibt. Es ist keine Rolle, sondern die Bestätigung des eigenen
  Entwurfs.
- Die heutige Nummer des Ladens gehört einer Person. Alle Unterhaltungen der Mitglieder mit dem
  Agenten liegen damit auch auf deren Handy. Jedes Mitglied bekommt das beim Eintragen seiner
  Nummer gesagt. Der Hinweis beim Verbinden eines Kalenders (Teil 5) kommt ebenfalls von der
  Koordination.
- Ein zweiter Laden ist ein zweites Team. Ob in derselben oder einer anderen Organisation, steht
  je Laden in dessen Einstellungen und muss jetzt nicht entschieden werden.
- Nummern und Telegram-Kennungen der Mitglieder sind persönliche Daten. Sie stehen nur im
  Zugangsdienst und in der Kopie des Ladens, nie in Logs, Tests oder Doku.

## Was dem Bau überlassen bleibt

- Wie das Gateway den Absender an den Werkzeug-Server gibt (Ergebnis des Versuchs in Teil 2).
- Ob der Abgleich als eigener Container läuft oder im Posteingang mitläuft.
- Namen der Routen und Spalten, soweit hier nicht festgelegt.
- Die Gestaltung der Team-Seiten in der Verwaltung und der Farben im Kalender.

## Was vor dem Ausrollen das Wort des Betreibers braucht

- Migration `003` am Zugangsdienst und die neuen Spalten je Laden (echte Datenbank).
- Der neue Dienst-Schlüssel je Team und, für Telegram, der Bot je Team (Geheimnisse).
- Jede Änderung an `allowFrom` im laufenden Gateway.
