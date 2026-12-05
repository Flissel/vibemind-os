#!/usr/bin/env bash
# deploy/db_abrechnung.sh -- Datenbank-Zugang der Abrechnung, in einem Lauf.
# Laeuft auf dem Mini-PC im Ordner spaces/abrechnung (egal von wo aufgerufen), wiederholbar:
#
#   bash deploy/db_abrechnung.sh
#
# Keine Argumente. Vorher ist db/001_abrechnung.sql eingespielt (sonst bricht das SQL ab).
# 1. prueft die Datenbank-Werte, bevor etwas geaendert wird,
# 2. erzeugt ein Passwort (openssl rand -hex 24) nur in einer Shell-Variable,
# 3. erlaubt der Rolle abrechnung_dienst die Anmeldung und setzt ihr Passwort neu. Das SQL baut
#    deploy/db_abrechnung.py und schickt es ueber stdin an psql im Datenbank-Container; darin steht nur
#    der SCRAM-Verifier, nie das Passwort,
# 4. schreibt laufzeit/dsn (Modus 600, laufzeit/ mit 700).
# Datenbank-Container, Host, Port und Name der Datenbank stehen in laufzeit/werte.env (Vorlage
# deploy/werte.beispiel.env). Das Passwort steht nie als Argument, nie in einer Ausgabe und
# verlaesst den Mini-PC nie. Ein laufender Dienst braucht danach einen Neustart (er liest die DSN
# nur beim Start).
set -euo pipefail
umask 077

cd "$(dirname "$0")/.."

if [ "$#" -ne 0 ]; then
  echo "db_abrechnung: keine Argumente" >&2
  exit 2
fi
if [ ! -f laufzeit/werte.env ]; then
  echo "db_abrechnung: laufzeit/werte.env fehlt (Vorlage deploy/werte.beispiel.env)" >&2
  exit 2
fi
container=$(python3 deploy/db_abrechnung.py wert ABRECHNUNG_DB_CONTAINER)
datenbank=$(python3 deploy/db_abrechnung.py wert ABRECHNUNG_DB_NAME)
python3 deploy/db_abrechnung.py wert ABRECHNUNG_DB_HOST > /dev/null
python3 deploy/db_abrechnung.py wert ABRECHNUNG_DB_PORT > /dev/null
chmod 700 laufzeit

passwort=$(openssl rand -hex 24)
printf '%s\n' "$passwort" | python3 deploy/db_abrechnung.py sql \
  | docker exec -i "$container" psql -X -q -v ON_ERROR_STOP=1 -U supabase_admin -d "$datenbank" > /dev/null
printf '%s\n' "$passwort" | python3 deploy/db_abrechnung.py dsn-schreiben
unset passwort

echo "db_abrechnung: Rolle abrechnung_dienst darf sich anmelden, laufzeit/dsn geschrieben"
