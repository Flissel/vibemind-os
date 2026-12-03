# Waechter fuer OpenClaw-Automationen

## Zweck

Ein Update von OpenClaw kann still eigene Automationen ("cron"-Jobs) anlegen, die ohne Freigabe ein
bezahltes Modell aufrufen. Der Waechter liest in jedem OpenClaw-Container `openclaw cron list --all` und
meldet jede **aktive** Automation, die fuer diesen Container nicht auf der Erlaubt-Liste steht. Ebenso
gemeldet werden: Container fehlt oder laeuft nicht ("nicht erreichbar"), Aufruf gescheitert, Ausgabe
unlesbar. Das gilt nie als "alles in Ordnung".

Aktiv ist eine Automation, solange ihr Status nicht `disabled` oder `paused` ist.

## Nur lesen

- Schaltet nichts ab und aendert nichts; der einzige Befehl im Container ist `openclaw cron list --all`.
- Ruft kein Modell.
- Ausgabe und Meldung enthalten nur Containername, Name, Zeitplan und Status. Keine IDs, keine Config,
  keine Fehlertexte aus dem Container oder vom Melder (die koennten Zugangsdaten enthalten).
- Nur Python-Standardbibliothek; `automationen.py` laeuft auch als einzelne Datei.

## Aufruf

Auf der VM (direkt `docker exec`):

```
python3 spaces/coding/claw/waechter/automationen.py --container laden-a-claw,laden-b-claw \
    --erlaubt /pfad/ausserhalb/erlaubt.json
```

Vom PC aus (`ssh <alias> docker exec ...`, der Alias steht in der eigenen ssh-Config, nie im Repo):

```
python spaces/coding/claw/waechter/automationen.py --ssh beispiel-vm --container laden-a-claw,laden-b-claw \
    --erlaubt C:/pfad/ausserhalb/erlaubt.json
```

Optionen (jeweils auch als Variable):

| Option        | Variable                    | Bedeutung                                              |
|---------------|-----------------------------|--------------------------------------------------------|
| `--container` | `CODING_WAECHTER_CONTAINER` | Komma-Liste der Container; **Pflicht**                 |
| `--erlaubt`   | `CODING_WAECHTER_ERLAUBT`   | Pfad zur Erlaubt-Liste (JSON); **Pflicht**             |
| `--ssh`       | `CODING_WAECHTER_SSH`       | ssh-Alias der VM; leer = lokal auf der VM              |
| `--melder`    | `CODING_WAECHTER_MELDER`    | Pfad zum Melde-Skript, z. B. `scripts/notify_telegram.py` |

Im Repo stehen bewusst keine echten Container- oder Auftragsnamen. Fehlt die Container-Liste oder die
Erlaubt-Liste, bricht der Waechter mit Exit `2` und einem Hinweis ab, ohne einen Container anzufragen.

Der Melder wird als `python <pfad>` mit dem Meldetext auf stdin gestartet (so wie `notify_telegram.py`
ihn liest) - hoechstens eine Meldung je Lauf. Ohne Melder steht die Meldung nur in der Ausgabe, und der
Exit-Code ist trotzdem ungleich 0. Das Melde-Skript braucht seine eigenen Zugangsdaten dort, wo es liegt.

Einen Zeitplan (Aufgabenplanung, cron) richtet der Waechter nicht selbst ein; das entscheidet der Betreiber.

## Erlaubt-Liste

Vorlage: `erlaubt.beispiel.json` (erfundene Namen). Die echte Liste liegt ausserhalb des Repos und wird per
`--erlaubt` oder `CODING_WAECHTER_ERLAUBT` angegeben. Aufbau: je Container eine Liste von Namen. Ein Name gilt als erlaubt, wenn er mit einem Eintrag
beginnt; bei gekuerzten Namen (`...` am Ende) auch, wenn ein Eintrag mit dem sichtbaren Teil beginnt. Die
Liste gilt nur fuer den genannten Container - derselbe Name in einem anderen Container wird gemeldet.
Schluessel mit `_` am Anfang sind Hinweise und werden ignoriert.

## Exit-Codes

- `0` - alles in Ordnung
- `1` - Befund: mindestens eine aktive, nicht erlaubte Automation
- `2` - Fehler: Container nicht erreichbar, Aufruf gescheitert, Ausgabe unlesbar, Meldung gescheitert
  oder falscher Aufruf (hat Vorrang vor `1`)

Tests: `python -m pytest spaces/coding/tests/test_claw_waechter.py -q -p no:cacheprovider`
