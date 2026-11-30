#!/usr/bin/env bash
# deploy/netz-anlegen.sh - legt das interne Docker-Netz coding-pruefung an (idempotent).
# Intern heisst: kein Weg nach draussen und keine veroeffentlichten Ports. Die Sandbox
# project-space-vorschau tritt dem Netz per `docker network connect` bei (vorschau.py),
# nicht per --network, weil sie 6090/6091 auf ihrem normalen Netz veroeffentlichen muss.
set -euo pipefail

NETZ="coding-pruefung"

if docker network inspect "$NETZ" >/dev/null 2>&1; then
  echo "Netz $NETZ existiert schon - nichts zu tun."
  exit 0
fi
docker network create --internal "$NETZ"
echo "Netz $NETZ angelegt (intern)."
