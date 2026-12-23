# Ein Video der Werkbank im Marketing-Chat ändern (Entwurf, 22.12.2026)

Baut auf `2026-12-08-marketing-chat-gemeinsam-design.md` (ein Chat, Werkzeugsatz je Bereich; dort ist ein
„vorbereiten, dann Ja“ für später vorgesehen und nicht gebaut) und auf dem Selbstlauf der Werkbank (Migration 112:
Wünsche je Szene sammeln, „Verbessern“, „Ganz neu“) auf.

## Absicht

Der Betreiber sieht ein Video auf der Prüfseite an und will im Chat daneben sagen, was anders werden soll. Der Chat
soll daraus die Änderungen machen, die die Prüfseite schon kennt, und der Betreiber bleibt derjenige, der sie auslöst.
Heute kann der Chat die Werkbank nur lesen: Der Bereich `werkbank` hat keinen eigenen Werkzeugsatz, es gibt nur
`videos_lesen` und `video_lesen`. Wer etwas ändern will, tippt die Wünsche selbst in die Felder der Prüfseite.

## Entscheidungen des Betreibers

1. 22.12.: Zielbild der Kette: Ein Auftrag geht an die Video-Strecke und wird dort „im human in the loop bearbeitet
   über einen chat“.
2. 22.12.: Die fertigen Videos sind noch nicht gut. An ihnen wird die Verbesserungsschleife erprobt, „damit wir den
   Human in the Loop quasi fertigstellen“.
3. 22.12.: Dieser Entwurf entsteht in der Koordination und geht dann zum Bauen an eine eigene Sitzung.
4. 08.12.: Marketing hat EIN Chatfenster; je Bereich gilt ein eigener Werkzeugsatz, gewählt nach der offenen Seite.
5. 22.12., auf die Frage, ob im ersten Schritt nur die Wünsche in den Chat sollen und „Verbessern“ auf der Seite
   bleibt (offener Punkt 1): „Ja-Knopf gleich mit“. Stufe 1 und das Ja in der Chatleiste werden also zusammen geplant
   und gebaut; die Empfehlung, erst nur die Wünsche zu bauen, gilt nicht mehr.

6. 22.12., auf den Hinweis der Koordination, dass jede neu gebaute Szene neu gesprochen wird und mit bezahlter Stimme
   jedes Mal kostet (Spracherkennung, von der Koordination weitergegeben): „ja, mei, das kostet halt die Generierung,
   die Videogenerierung da. So ist das halt.“ Lesart der Koordination, nicht sein Wortlaut: Er nimmt hin, dass das
   Neuerzeugen Geld kostet. Keine ausdrückliche Antwort auf den offenen Punkt 3 und keine allgemeine Freigabe für
   bezahlte Aufrufe: Die Karte zeigt den Hinweis, und nur sein Klick löst etwas aus.
7. 22.12., am Telefon mit der Sprachassistenz (Spracherkennung, nicht gegengelesen). Frage: „Soll man im Chat auch ‚Nur
   Ton neu‘ auslösen können? Dann würde bei einer Szene nur die Stimme neu gesprochen, ohne dass sie ganz neu gebaut
   wird.“ Antwort: „Ja, wäre gar nicht so schlecht.“ Lesart: Der Chat merkt „Nur Ton neu“ vor, ausgelöst wird es mit
   demselben Klick auf der Karte (F3).
8. 22.12., im selben Gespräch: „Okay, also zu den Reels noch mal. Da ist es so, dass es gut wäre, wenn wir die
   Fortschritte beziehungsweise die verschiedenen Transkripte speichern, versionieren, so nach dem Motto. Das sind dann
   später Analysedaten für den Hermes Agent. Damit er seinen Skill anpassen kann.“ Lesart: Jede Fassung des Sprechtexts
   einer Szene bleibt mit Zeitpunkt, Wunsch und Text erhalten und ist für einen späteren Auswerter lesbar. Das
   Auswerten und das Anpassen eines Skills sind nicht Teil dieses Baus. „Reels“ kann auch den getrennten Reel-Weg
   (`marketing.video_auftraege`) meinen; dieser Bau deckt nur Videos in der Werkbank ab. Das fragt der Plan ab.

9. 22.12., Nachricht aus demselben Anruf (Spracherkennung, von der Koordination weitergegeben), auf die Frage, ob sein
   Ja auch für die Änderung an der Datenbank gilt: „Ja, zu beiden“, also für „Nur Ton neu“ und für die Fassungen.
   Lesart: Die Migration darf geplant, gebaut und, wenn er den Plan gesehen hat, auf der echten Datenbank mit ROLLBACK
   geprobt werden. Eingespielt wird sie erst auf sein Ja an diesem Schritt.

## Festlegungen der Koordination

Im Auftrag des Betreibers, 22.12., von ihm nicht ausdrücklich bestätigt; er kann sie beim Lesen des Plans umwerfen.

- K1: „Hier“ meint die Szene, die im Video gerade läuft oder angehalten ist. Die Seite schickt sie mit der Nachricht
  mit. Der Chat nennt in seiner Antwort immer die Szene, die er genommen hat. Läuft kein Video oder ist die Stelle
  unklar, fragt der Chat nach der Nummer, statt zu raten. Grund: Der Betreiber soll beim Anschauen einfach sagen
  können, was anders werden soll.
- K2: Ein weiterer Wunsch zu derselben Szene ergänzt den gespeicherten. Ersetzt wird nur, wenn der Betreiber es sagt
  oder die Wünsche sich widersprechen; dann fragt der Chat vorher. Die Antwort nennt, was danach insgesamt im Feld der
  Szene steht. Passt der neue Wunsch nicht mehr in die 2000 Zeichen, lehnt der Chat mit einem Satz ab, statt zu kürzen.
- K3: Eingetragen werden die Worte des Betreibers. Der Chat löst nur Bezüge auf („hier“, „das Bild von eben“),
  formuliert nichts aus und fügt nichts hinzu.
- K4: Einen Wunsch für das ganze Video verteilt der Chat nicht von sich aus. Er fragt, welche Szenen gemeint sind, und
  nennt „Ganz neu ab Gliederung“ auf der Seite als anderen Weg. Sagt der Betreiber ausdrücklich „alle Szenen“, trägt
  er ihn überall ein und nennt die Zahl der Szenen, die dadurch neu entstehen.
- K5: Die Karte hat nur „Ja, anwenden“, kein „Verwerfen“. Zurückgenommen wird auf Zuruf. Der Chat löscht nie
  stillschweigend Text, den der Betreiber auf der Seite getippt hat: Ist nicht zu unterscheiden, was vom Chat und was
  von der Seite kam, zeigt er den ganzen Inhalt der Szene und fragt, was weg soll. Ein Test hält das fest.
- K6: Das gilt für jedes Video in der Werkbank, ohne Unterscheidung nach Länge oder Format.

## Festlegungen des Entwurfs (Vorschlag, vom Betreiber nicht ausdrücklich bestätigt)

- F1: Der Chat darf nie mehr als die Prüfseite und geht denselben Weg: dieselben Funktionen in `api/werkbank.py` und
  dieselben SQL-Funktionen. Es entsteht kein zweiter Änderungsweg mit eigenen Regeln.
- F2 (überholt durch Entscheidung 5): Zwei Stufen. Stufe 1: Der Chat trägt Wünsche je Szene als Entwurf ein; das löst nichts aus, der Betreiber drückt
  „Verbessern“ auf der Prüfseite. Stufe 2: Der Chat bereitet das Anwenden vor, zeigt Umfang und Kosten, und der
  Betreiber bestätigt mit einem Knopf in der Chatleiste.
- F3: Das Ja ist immer ein Klick des Betreibers, den der Server der Oberfläche verarbeitet. Ein getipptes „ja“, das
  das Modell deutet, löst nie etwas aus. Das Modell kann das Ja nicht selbst geben.
- F4: Welches Video gemeint ist, bestimmt die offene Seite: Der Werkzeug-Server bindet die Auftrags-Kennung aus dem
  Seitenbezug (`werk`), so wie er heute die Firma bindet. Das Modell nennt nur Szenennummer und Wunschtext. Ohne
  Prüfseite im Bezug gibt es die schreibenden Werkzeuge nicht.
- F5: Der Werkzeug-Server bekommt NICHT den Pult-Schlüssel. Er ruft neue, schmale Wege der Chat-API mit dem
  Agenten-Schlüssel, die im selben Prozess die Pult-Funktionen aufrufen (`von="marketing-chat"`). Grund: Der
  Pult-Schlüssel öffnet auch „Ganz neu“ und „An Sales“.
- F6: Nicht über den Chat, auch nicht vorbereitet: „Ganz neu“, „An Sales“, das Urteil über bezahlte Clips, jede
  Bestellung. Diese bleiben auf der Seite.
- F7: Ein gesendetes Video ist zu. Die Werkzeuge lehnen mit demselben Satz ab wie die Seite.
- F8: Die Werkzeuge rufen kein Modell. Jede Chat-Nachricht bleibt ein Aufruf wie heute.

## Ziele, Nicht-Ziele, Anti-Ziele

Ziele:
- Der Betreiber sagt im Chat „Szene 3 kürzer, der Einstieg direkter“, und die Wünsche stehen danach in den Feldern der
  Prüfseite, wörtlich nachlesbar.
- Der Chat sagt, was er eingetragen hat (Szene, Text), und was als Nächstes der Betreiber tut.
- Auf der Karte sieht der Betreiber vor dem Ja, wie viele Szenen neu entstehen und ob dabei die bezahlte Stimme spricht.

Nicht-Ziele: neue Arten von Änderungen, die die Seite nicht kennt; Schnitt, Bildwechsel oder Untertitel; das Auswerten
der aufbewahrten Fassungen oder ein Zurückholen; der getrennte Reel-Weg; die Werkbank-Liste; lange Videos von
Kurzvideos trennen.

Anti-Ziele:
- Der Chat verändert ein Video, ohne dass der Betreiber es ausgelöst hat.
- Eine Änderung über den Chat kostet Geld, ohne dass der Betreiber es vorher gesehen hat.
- Der Chat trifft ein anderes Video als das, das der Betreiber offen hat.

## Stand heute (gelesen am 22.12., `origin/master` f213391e)

- Die Prüfseite schickt Formulare an `/oberflaeche/werkbank/{aid}/...`; die rufen über `api/oberflaeche/daten.py` im
  selben Prozess die Pult-Funktionen in `api/werkbank.py` (`von="marketing-oberflaeche"`).
- `POST .../szene/{nr}/wunsch-entwurf` (`pult_wunsch_entwurf`): setzt nur `video_szenen.wunsch_entwurf`, löst nichts
  aus; leerer Text leert den Entwurf. `POST .../verbessern` (`pult_verbessern`): wendet ALLE Entwürfe auf einmal an,
  die Szenen gehen auf `geplant`, eine neue Fassung beginnt. Eine einzelne Szene mit Wunsch neu setzen geht nur so.
- Weitere Wege der Seite: `ton-neu`, `szene/{nr}/text`, `stimme`, `aussprache`, `ganz-neu` (zweistufig mit
  `bestaetigt=1`), `an-sales`. Die Seite prüft vor dem Schreiben einen Frische-Stempel gegen den aktuellen Stand.
- Kosten: Die bezahlte Stimme hängt am Arbeiter (`WERKBANK_STIMME`), begrenzt durch einen Tageszähler in einer Datei
  am Rechner des Arbeiters (`workers/video_stimme.py`, Vorgabe 40 Szenen am Tag). Die API kennt den Zählerstand
  nicht. Der Kostenschalter der Bestellungen gilt für die Werkbank nicht.
- Schlüssel: Seite über `MARKETING_UI_KEY` und ein CSRF-Feld; Pult-Wege über `X-Pult-Key`; Lese-Wege des Chats über
  `X-Agent-Key` (`api/chat_lesen.py`).
- Chat: Bereiche in `chat/bereiche.py` (`werkbank` ohne `werkzeuge`), Werkzeuge in `chat/werkzeuge.py`, Server
  `claw/chat_werkzeuge.py`. Die Firma bindet der Server; schreibend ist heute nur `plan_vorschlagen`
  (`SCHREIBEND`, meldet die Bitte vorher über `BittenApi.schreibt`). `MK_CHAT_BEZUG` kommt beim Server an, erreicht
  aber kein Werkzeug. Der Seitenbezug der Prüfseite ist `{"bereich": "werkbank", "werk": <aid>, "titel"}`.
- `video_lesen` liefert je Szene `nr, kurz, sprechtext, stand, vorschlag`, aber weder den Wunsch-Entwurf noch
  Fassung, „gesendet“ oder Frische-Stempel.
- Es gibt keinen Verlauf der Sprechtexte und kein Zurücknehmen. `alte_szenen` entsteht nur bei „Ganz neu“.

## Abgleich mit dem Code (22.12., vor dem Plan; berichtigt die Abschnitte darunter)

- Die Wege des Chats liegen unter `/api/agent/chat/...`, nicht unter `/api/chat/...`.
- Ein Wunsch-Entwurf geht auch, während das Video entsteht (`video_szene_wunsch_entwurf` nimmt jeden Stand der Szene
  und den Auftrag in `in_arbeit`, `werkbank`, `erzeugt`, `wartet_freigabe`). Abgelehnt wird nur bei gesendetem oder
  beendetem Video. Der Fehlerfall „gerade in Arbeit“ entfällt.
- Für ein gesendetes Video antwortet `pult_wunsch_entwurf` mit einem allgemeinen Satz (409), nicht mit
  `GESENDET_SATZ`. Außerdem reicht der Werkzeug-Server nur Gründe zu 400 und 422 weiter; aus 409 wird „hat nicht
  geantwortet“. Beides muss der Bau lösen, sonst kennt der Chat den Grund nicht (F7).
- Welche Werkzeuge frei sind, bestimmt auch die Modell-Tür (`claw/shim/marketing_shim.py` ruft `namen(bereich,
  quelle)`), bisher ohne Bezug. F4 betrifft also auch diese Stelle, und beim Ausrollen muss die Tür mit neu starten,
  nicht nur API und Chat-Arbeiter.
- Der Knopf „ansehen“ unter einer Antwort führt für den Bereich `werkbank` immer auf die Übersicht, nicht auf das
  Video. Für den Rückweg auf die Prüfseite muss `bereiche.adresse` das `werk` beachten.
- Die offene Prüfseite merkt nichts von einem Eintrag des Chats. „Verbessern“ nimmt ihn trotzdem mit, auch wenn das
  Feld auf der Seite noch leer ist. Lädt die Seite neu, verwirft ihr Skript einen getippten, nicht gespeicherten
  Wunsch in genau dieser Szene, weil sich der gespeicherte Entwurf geändert hat. Ein selbsttätiges Neuladen
  scheidet deshalb aus.
- Der Seitenbezug steht fest, sobald die Seite gebaut ist: Der Chat weiß, welches Video offen ist, aber nicht, welche
  Szene gerade läuft.
- Ein Entwurf trägt keinen Urheber: Ob ihn der Betreiber getippt oder der Chat eingetragen hat, ist nicht zu sehen.
- Ein Wunsch darf auch nur das Bild betreffen; dann bleibt der Sprechtext Wort für Wort (`claw/video_texte.py`).

- (Überholt durch die Entscheidungen 7 und 8, siehe „Datenbank“.) Für das Ja in der Chatleiste zeichnete sich ein Weg
  ohne Tabelle und ohne Migration ab: Das Vorhaben SIND die gespeicherten Wunsch-Entwürfe des offenen Videos. Der Server der Oberfläche liest
  sie und baut daraus die Karte samt Frische-Stempel; der Klick schickt den Stempel zurück, der Server liest neu,
  vergleicht und ruft erst dann `verbessern`. Das Modell legt kein Vorhaben an und kann das Ja nicht geben. Ablauf und
  Löschregel für eine Tabelle entfallen. „Nur Ton neu“ ließe sich so nicht vorbereiten, weil es dafür keinen
  gespeicherten Entwurf gibt.
- `verbessern` nimmt immer ALLE Entwürfe des Videos, auch die auf der Seite getippten. Die Karte muss deshalb alle
  nennen, nicht nur die aus dem Chat.

## Wege (erwogen)

- A: Der Chat trägt Wunsch-Entwürfe ein, das Ja bleibt der Knopf „Verbessern“ auf der Seite. Kleinster Schritt, keine
  Kosten, kein neuer Bestätigungsweg, passt zum Hinweistext des Bereichs („erst nach einem Ja auf der
  Werkbankseite“). Teil des gemeinsamen Baus.
- B: „Vorbereiten, dann Ja“ in der Chatleiste. Der Betreiber muss die Seite nicht mehr anfassen. Braucht eine Tabelle
  für vorbereitete Vorhaben, eine Karte in der Chatleiste und einen Weg für den Klick. Gewählt (Entscheidung 5); die Vorhaben
  stehen an den Szenen selbst, nicht in einer eigenen Tabelle.
- C: Der Werkzeug-Server bekommt den Pult-Schlüssel und ruft alles direkt. Verworfen: Das Modell wäre der, der
  bestätigt, und der Schlüssel öffnet auch Senden und Neubeginn.
- D: Der Chat bedient die Prüfseite wie ein Mensch im Browser. Verworfen: brüchig, und es gewinnt nichts gegenüber A.

## Was gebaut wird (ein Bau, seit Entscheidung 5; Einzelheiten sind Vorschlag des Bauenden)

### Datenbank (Migration 118)

- Fassungen (Entscheidung 8): Eine neue Tabelle hält jede Fassung einer Szene fest: Text, Bild, der Wunsch, der dazu
  führte, wer sie schrieb (Agent, Betreiber, nur Bild) und wann. Die Datenbank füllt sie selbst bei jeder Änderung;
  am Arbeiter ändert sich nichts. Den heutigen Text jeder Szene übernimmt die Migration als Anfangsbestand. Ältere,
  schon überschriebene Texte sind verloren. Eine lesende Funktion gibt alle Fassungen eines Videos aus.
- Abnahme (Vorschlag der Koordination, vom Betreiber nicht bestätigt): Zu jeder Fassung gehört, ob er das Ergebnis
  abgenommen hat; sonst kann ein Auswerter nicht erkennen, was besser wurde. Als Abnahme zählt „Fertig, an Sales“, sein
  einziges ausdrückliches Ja zu einem fertigen Video. Dann bekommt die letzte Fassung jeder Szene den Zeitpunkt. Er
  bleibt stehen, auch wenn das Video später wieder geändert wird. Ohne Zeitpunkt heißt „nicht abgenommen“, nicht
  „abgelehnt“. Ein Urteil je Szene gibt es nicht.
- „Nur Ton neu“ (Entscheidung 7): Ein Vermerk an der Szene, nur bei einer fertigen Szene ohne Fehler. Er löst nichts
  aus und fällt weg, sobald die Szene aus einem anderen Grund neu entsteht. Hat eine Szene Wunsch und Vermerk, zählt
  der Wunsch: Sie wird dabei ohnehin neu gesprochen.
- Eintragen für mehrere Szenen und Anwenden gegen den Stempel laufen je in EINER Datenbank-Funktion. So gibt es kein
  Fenster zwischen Prüfen und Schreiben, und das Ja gilt genau für das Gezeigte. Beide rufen die vorhandenen
  Funktionen (`video_szene_wunsch_entwurf`, `video_verbessern`, `video_szene_ton_neu`); keine davon wird ersetzt.
- Das Löschen einer Marke löscht die Fassungen mit. Dafür muss 118 `pult_mandant_loeschen` neu schreiben; danach gilt:
  094, 095, 104, 107, 108, 110 und 117 nie erneut einspielen ohne danach 118.
- Eigener Schritt: Probe auf der echten Datenbank in einer Transaktion mit ROLLBACK und Einspielen nur mit
  ausdrücklichem Ja des Betreibers. Ein Rückweg liegt bei; er verwirft die gesammelten Fassungen.

### Lesen und Eintragen

- `GET /api/agent/chat/werkbank/{aid}` liefert je Szene zusätzlich `wunsch_entwurf`, dazu am Werk `fassung`,
  `gesendet` und ob das Video gerade entsteht. `video_lesen` gibt das weiter.
- Neuer Weg `POST /api/agent/chat/werkbank/{aid}/wuensche` (Agenten-Schlüssel, `firma` wie bei den Lese-Wegen) mit
  `{szenen, wunsch, ersetzen, bisher}`. Er prüft zuerst alles (Firma, Werk, jede Szene, Länge, gesendet) und schreibt
  erst dann, über dieselbe Funktion wie `pult_wunsch_entwurf`. Ohne `ersetzen` hängt er den Wunsch als neue Zeile an.
- Ersetzen und Leeren gehen nur, wenn `bisher` genau dem gespeicherten Text entspricht. Sonst schreibt der Weg nichts
  und gibt den ganzen Inhalt zurück (K5). Das sichert, dass das Modell den Text kennt, den es ersetzt; dass es vorher
  fragt, steht in seinen Regeln und lässt sich nicht erzwingen. Die Antwort nennt auch den ersetzten Text, so bleibt
  er im Verlauf nachlesbar.
- Werkzeug `video_wunsch_eintragen(szenen, wunsch, ersetzen=False, bisher="")` im Satz des Bereichs `werkbank`, nur
  mit `werk` im Bezug. Dazu `video_ton_vormerken(szenen, zuruecknehmen=False)` über
  `POST /api/agent/chat/werkbank/{aid}/ton`, nach denselben Regeln. Die Kennung bindet der Server. Eine Liste statt einer Szene, weil eine Bitte höchstens zehn
  Einträge meldet und „alle Szenen“ ein einziger Aufruf sein soll. Rückgabe je Szene: der ganze Inhalt des Feldes.
- Das Werkzeug steht in `SCHREIBEND`; der Stopp des Betreibers greift wie bei `plan_vorschlagen`. Einen 409 der API
  gibt es mit seinem Satz weiter.
- Regeln des Arbeiters und Hinweis des Bereichs nach K1 bis K5; dazu: Erst der Knopf ändert etwas.

### Laufende Szene (K1)

- Die Chatleiste schickt beim Senden zusätzlich die Nummer der Szene im Bezug mit (`szene`, nur zusammen mit `werk`).
  Sie zählt nicht als eigenes Stück und wird auf Form geprüft.
- Die Prüfseite markiert schon beim Laden die erste Szene, ohne dass etwas läuft. Mitgeschickt wird deshalb erst,
  wenn der Betreiber abgespielt, gespult oder eine Szene angeklickt hat; sonst fehlt die Nummer und der Chat fragt.

### Karte und Ja

- Die Karte zeigt alle gespeicherten Entwürfe des offenen Videos (Szene, Text), die Vermerke „nur Ton neu“ und wie
  viele Szenen neu entstehen. Sie
  steht in der Leiste neben `vm-chat`, das unverändert bleibt, und nur auf der Prüfseite. Ohne Entwurf und Vermerk keine Karte.
- Die Oberfläche liefert die Daten der Karte samt Frische-Stempel über einen lesenden Weg. Der Stempel deckt Video,
  Gliederungsfassung und je Eintrag Nummer, Text, Vermerk, Fassung und Variante der Szene ab.
- Der Klick geht an einen eigenen Weg der Oberfläche mit Anmeldung und `X-CSRF`. Die Datenbank
  vergleicht den Stempel und wendet in derselben Transaktion an. Passt er nicht, wird nichts angewendet und die Karte
  zeigt den neuen Stand.
- Kein Werkzeug des Modells kennt diesen Weg.
- Zu den Kosten steht dort „N Szenen werden neu gesprochen, das kann Geld kosten“, ohne Tagesstand; ist die
  Tagesgrenze schon gemeldet, auch das. Vorschlag nach der Lesart von Entscheidung 6; der Plan zeigt dem Betreiber die
  Karte so, damit er widersprechen kann.

### Offene Prüfseite

- „Verbessern“ auf der Seite wendet nur Wünsche an, die die Seite gezeigt hat oder die gerade getippt wurden. Ist
  inzwischen ein anderer gespeichert, etwa aus dem Chat, geschieht nichts, und die Antwort zeigt ihn.
- Nach einem Eintrag füllt die Seite ihre Wunschfelder ohne Neuladen und zieht die Marke des Entwurfs (`ws-{nr}`) nach.
- Ein Feld mit getipptem, nicht gespeichertem Text bleibt unangetastet; daneben steht ein Hinweis auf den neuen
  gespeicherten Wunsch. Solange es solchen Text gibt, ist das Ja der Karte gesperrt und sagt, dass zuerst gespeichert
  werden muss: Sonst ginge er nach dem Anwenden verloren.

### Bekannt, außerhalb dieses Auftrags

Jede mit „Verbessern“ neu gebaute Szene wird neu gesprochen, auch wenn nur das Bild neu ist und der Text gleich bleibt
(`_erzeugen` in `workers/werkbank_arbeiter.py`). Mit bezahlter Stimme kostet das Geld. Am Arbeiter ändert dieser
Auftrag nichts.

### Später (nicht Teil dieses Entwurfs)

Eigener Sprechtext, Aussprache, Stimme wechseln; aufbewahrte Fassungen zeigen, zurückholen oder auswerten; Wünsche zur
Gliederung; dasselbe für den getrennten Reel-Weg.

## Ausrollen

Ein Plan, ein Bau. Ausrollen heißt: zuerst Migration 118 (Probe mit ROLLBACK, dann einspielen), danach API, Modell-Tür
und zuletzt den Chat-Arbeiter neu starten, je Schritt mit Ja des Betreibers.

Ohne 118 lehnen die neuen Wege ab, und die Karte bleibt weg. Auch „Verbessern“ auf der Prüfseite lehnt dann ab; Ansehen,
„Wünsche speichern“ und „Nur Ton neu“ gehen weiter. Darum kommt 118 vor dem Push nach `master`.

„Verbessern“ läuft über `video_verbessern_gesehen`: angewendet wird nur, wenn genau die Wünsche gespeichert sind, die die
Seite gezeigt hat. Diese Funktion und das Ja der Karte sperren zuerst über `_video_ganz_sperren` das ganze Video (rund
5 Sekunden lang versucht, danach `belegt`) und vergleichen erst dann.

## Fehlerfälle

- Kein `werk` im Bezug, fremde Firma, unbekannte Szene: Ablehnung ohne Schreiben, mit einem Satz für den Betreiber.
- Video gesendet oder beendet: Ablehnung mit dem Satz der Seite, nichts wird geschrieben.
- Der Betreiber stoppt die Bitte: nichts wird eingetragen (Verhalten von `BittenApi.schreibt`).
- Entwürfe seit der Karte geändert: nichts wird angewendet, die Karte zeigt den neuen Stand.
- Die API antwortet nicht: Das Werkzeug meldet das, der Chat behauptet keinen Erfolg.

## Tests

- Chat-Weg: Schlüssel, Firma gegen Werk, Länge, „gesendet“, leerer Text; dass er dieselbe Funktion wie der Pult-Weg
  ruft (`tests/test_chat_lesen.py` und `tests/test_werkbank_api.py` als Muster, falsche Datenbank wie dort).
- Werkzeug: nur im Bereich `werkbank` und nur mit `werk` im Bezug; die Kennung kommt aus dem Bezug und nie vom
  Modell; `ersetzen`; steht in `SCHREIBEND` (`claw/tests/test_chat_werkzeuge.py`, `tests/test_chat_bereiche.py`).
- Sperre: Kein Werkzeug des Chats erreicht `ganz-neu`, `an-sales` oder das Clip-Urteil.
- Ergänzen, Grenze von 2000 Zeichen, Ersetzen und Leeren nur mit passendem `bisher`; auf der Seite getippter Text geht
  nie ohne ihn verloren. Mehrere Szenen: Ist eine ungültig, wird keine geschrieben.
- Ja: ohne Anmeldung oder CSRF abgelehnt, mit altem Stempel nichts angewendet, kein Werkzeug erreicht den Weg.
- Seite: laufende Szene erst nach Abspielen oder Klick; ungespeicherter Text bleibt stehen und sperrt das Ja.
- Datenbank (Wegwerf-Postgres): jede Text- und Bildänderung ergibt genau eine Fassung, „Nur Ton neu“ keine; Vermerk nur
  bei fertiger Szene und weg nach jedem Neubau; Anwenden ganz oder gar nicht; Löschen einer Marke nimmt alles mit;
  zweimal einspielen und Rückweg gehen.
- Ein Probelauf im Browser nach dem Muster von `werkbank_probelauf.py`: Wunsch im Chat, Feld auf der Seite gefüllt.

## Offene Punkte für den Betreiber

1. (Beantwortet am 22.12., siehe Entscheidung 5.) Reicht für den Anfang Stufe 1 (Wünsche im Chat sagen, „Verbessern“ auf der Seite drücken), oder soll das Ja
   gleich in den Chat?
2. (Beantwortet am 22.12., siehe Entscheidung 7.) Soll der Chat auch „Nur Ton neu“ vorbereiten dürfen? Das kann die
   bezahlte Stimme auslösen.
3. (Vorschlag: ohne Tagesstand, siehe Entscheidung 6.) Wie viel soll die Vorschau über Kosten sagen: nur „bezahlte Stimme, N Szenen“, oder auch den Tagesstand? Für den
   Tagesstand müsste der Arbeiter seinen Zähler an die API melden.
4. (Beantwortet am 22.12., siehe Entscheidung 8: aufbewahren; das Zurückholen ist nicht gebaut.) Soll vor dem Überschreiben der alte Sprechtext aufbewahrt werden, damit sich eine Fassung zurückholen lässt?
5. (Beantwortet durch K6.) Gilt das zuerst nur für lange Videos oder auch für das Kurzvideo?
6. Meint „Reels“ in Entscheidung 8 auch den getrennten Reel-Weg? Dann braucht der einen eigenen Auftrag.

## Dem Bauenden überlassen

Namen der neuen Dateien und Funktionen, Aufbau der Karte, wie der Bezug an die
Werkzeuge gereicht wird, Wortlaut der Sätze für den Betreiber (im Hausstil der Seite).
