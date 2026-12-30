"""Statische Tests der Ausroll-Dateien des Zugangsdienstes (kein Docker, kein Netz).

Muster: spaces/auftragsbuch/tests/test_deploy.py. Geprueft wird nur der Text der Dateien: Compose
bindet nur an Loopback und reicht Geheimnisse nur als Dateien, das Abbild laeuft nicht als root,
nichts Privates steht im Ordner, die Anleitung haelt ihre Regeln ein.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from spaces.zugang.deploy import db_zugang

DIENST = Path(__file__).resolve().parents[1]
COMPOSE = DIENST / "docker-compose.yml"
DOCKERFILE = DIENST / "Dockerfile"
RUNBOOK = DIENST / "deploy" / "ausrollen.md"
SKRIPT = DIENST / "deploy" / "db_zugang.sh"
BEISPIEL = DIENST / "deploy" / "werte.beispiel.env"

JA = "**Eigenes Ja des Betreibers:**"
SELBST = "**Diesen Schritt führt der Betreiber selbst aus:**"
LIEST = "Dieser Schritt liest nur und ändert nichts."
PROBE_004 = ("`( printf 'BEGIN;\\n'; cat db/004_firmendaten.sql db/verify_004.sql"
             " db/rueckweg/004_firmendaten_zurueck.sql | tr -d '\\r' | grep -v -x -e 'BEGIN;' -e 'COMMIT;'"
             " -e 'ROLLBACK;'; printf 'ROLLBACK;\\n' ) | <psql>`")


@pytest.fixture(scope="module")
def dienst_compose() -> dict:
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    assert compose["name"] == "zugang" and list(compose["services"]) == ["zugang"]
    assert not {"networks", "volumes", "secrets"} & set(compose)
    return compose["services"]["zugang"]


# --- Compose und Abbild --------------------------------------------------------------------------

def test_compose_nur_loopback_im_host_netz(dienst_compose: dict) -> None:
    assert dienst_compose["network_mode"] == "host"
    assert "ports" not in dienst_compose and "networks" not in dienst_compose
    assert dienst_compose["environment"]["ZUGANG_HOST"] == "127.0.0.1"
    assert dienst_compose["environment"]["ZUGANG_PORT"] == "8173"
    assert dienst_compose["container_name"] == "zugang"


def test_compose_geheimnisse_nur_als_datei(dienst_compose: dict) -> None:
    umgebung = dienst_compose["environment"]
    for name, wert in umgebung.items():
        if re.search(r"DSN|SCHLUESSEL|PASSWORT|KEY|TOKEN|SECRET", name):
            assert name.endswith("_FILE") and str(wert).startswith("/run/secrets/"), name
    assert {u for u in umgebung if u.endswith("_FILE")} == {"ZUGANG_DSN_FILE", "ZUGANG_SUPABASE_SCHLUESSEL_FILE"}
    ziele = set()
    for eintrag in dienst_compose["volumes"]:
        quelle, ziel, modus = eintrag.split(":")
        assert quelle.startswith("./laufzeit/") and modus == "ro", eintrag
        ziele.add(ziel)
    assert ziele == {umgebung["ZUGANG_DSN_FILE"], umgebung["ZUGANG_SUPABASE_SCHLUESSEL_FILE"]}
    assert dienst_compose["env_file"] == ["./laufzeit/werte.env"]


def test_compose_eng_gefasst(dienst_compose: dict) -> None:
    assert dienst_compose["mem_limit"] == "256m" and dienst_compose["read_only"] is True
    assert dienst_compose["cap_drop"] == ["ALL"] and "no-new-privileges:true" in dienst_compose["security_opt"]
    assert "privileged" not in dienst_compose and "pid" not in dienst_compose
    assert dienst_compose["user"] == "${ZUGANG_UID:-1000}:${ZUGANG_GID:-1000}"
    assert dienst_compose["image"].startswith("zugang/dienst:${ZUGANG_TAG:?")
    assert dienst_compose["build"] == {"context": "../..", "dockerfile": "spaces/zugang/Dockerfile"}


def test_abbild_laeuft_nicht_als_root_und_enthaelt_seiten_und_proben() -> None:
    text = DOCKERFILE.read_text(encoding="utf-8")
    zeilen = [z for z in text.splitlines() if z and not z.startswith("#")]
    assert zeilen[0] == "FROM python:3.12-slim"
    assert "USER zugang" in zeilen and zeilen.index("USER zugang") > max(i for i, z in enumerate(zeilen) if "COPY" in z)
    assert 'CMD ["python", "-m", "spaces.zugang.dienst"]' in zeilen
    assert "ZUGANG_HOST=127.0.0.1" in text and "127.0.0.1:8173/gesund" in text and "0.0.0.0" not in text
    for teil in ("spaces/zugang/web/", "speicher_probe.py", "supabase_probe.py", "rauchprobe.py", "spaces/__init__.py"):
        assert teil in text, teil
    assert "laufzeit" not in text and "tests" not in text and "db_zugang" not in text


def test_dockerignore_laesst_nur_durch_was_das_abbild_braucht() -> None:
    zeilen = [z for z in (DIENST / "Dockerfile.dockerignore").read_text(encoding="utf-8").splitlines()
              if z and not z.startswith("#")]
    assert zeilen[0] == "*"
    erlaubt = [z[1:] for z in zeilen if z.startswith("!")]
    assert all(e.startswith("spaces/") for e in erlaubt)
    assert not any("laufzeit" in e or "tests" in e or e.endswith(".env") for e in erlaubt)
    kopiert = re.findall(r"(?<![\w/])spaces/[\w/.*-]+", "\n".join(
        z for z in DOCKERFILE.read_text(encoding="utf-8").splitlines() if not z.startswith("#")))
    for pfad in (k for k in kopiert if not k.startswith("spaces/zugang/web")):
        assert pfad in erlaubt, pfad


def test_abhaengigkeiten_fest_gepinnt() -> None:
    zeilen = [z for z in (DIENST / "requirements.txt").read_text(encoding="utf-8").splitlines()
              if z and not z.startswith("#")]
    assert all(re.fullmatch(r"[A-Za-z0-9_.\[\]-]+==[0-9][0-9.]*", z) for z in zeilen), zeilen
    namen = {z.split("==")[0].split("[")[0].lower() for z in zeilen}
    assert {"fastapi", "uvicorn", "psycopg", "psycopg-pool", "pyjwt", "cryptography", "httpx"} <= namen


def test_gitignore_haelt_laufzeit_und_compose_env_fern() -> None:
    assert {"laufzeit/", ".env"} <= set((DIENST / ".gitignore").read_text(encoding="utf-8").split())


# --- Einstellungen und Skript ------------------------------------------------------------------

def test_werte_beispiel_nennt_alle_werte_mit_platzhaltern() -> None:
    werte = db_zugang.werte_lesen(BEISPIEL)
    assert set(werte) == {"ZUGANG_SUPABASE_URL", "ZUGANG_AUSSTELLER", "ZUGANG_OEFFENTLICHE_ADRESSE",
                          "ZUGANG_BETREIBER", "ZUGANG_CUSTOM_SCHLUESSEL", *db_zugang.DB_WERTE}
    assert werte.pop("ZUGANG_BETREIBER") == "" and werte.pop("ZUGANG_CUSTOM_SCHLUESSEL") == ""
    assert all(re.fullmatch(r"<[A-Z-]+>", w) for w in werte.values()), werte
    quelle = (DIENST / "einstellungen.py").read_text(encoding="utf-8")
    gelesen = set(re.findall(r'"(ZUGANG_[A-Z_]+)"', quelle))
    in_compose = set(yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]["zugang"]["environment"])
    vorgabe = {"ZUGANG_ZIELGRUPPE", "ZUGANG_SCHLUESSEL_VORSATZ"}
    assert gelesen - in_compose - vorgabe <= set(werte) | {"ZUGANG_BETREIBER", "ZUGANG_CUSTOM_SCHLUESSEL"}


def test_skript_ohne_crlf_und_ohne_ausgabe_des_passworts() -> None:
    roh = SKRIPT.read_bytes()
    assert roh.startswith(b"#!/usr/bin/env bash\n") and b"\r" not in roh
    code = [z for z in roh.decode("utf-8").splitlines() if not z.lstrip().startswith("#")]
    text = "\n".join(code)
    assert "set -euo pipefail" in text and "umask 077" in text and "unset passwort" in text
    assert not re.search(r"\bset\s+-[a-z]*x", text)
    erlaubt = re.compile(r"""printf '%s\\n' "\$passwort" \| python3 deploy/db_zugang\.py (?:sql|dsn-schreiben)\b""")
    for zeile in code:
        if "$passwort" in zeile or "${passwort" in zeile:
            assert erlaubt.search(zeile) and not re.search(r"\becho\b|\btee\b|>&|<<", zeile), zeile
    assert not re.search(r"\$\{?[1-9@*]", text), "keine Argumente aus der Kommandozeile"
    assert "-U supabase_admin" in text and "> /dev/null" in text


def test_jede_datei_kommt_mit_lf_auf_dem_linux_rechner_an() -> None:
    """`git archive` wandelt nach den Attributen um: Jede Datei des Ordners muss auf LF gepinnt sein."""
    import subprocess

    wurzel = DIENST.parents[1]
    dateien = [p for p in sorted(DIENST.rglob("*"))
               if p.is_file() and "__pycache__" not in p.parts and "laufzeit" not in p.parts]
    assert [p.name for p in dateien if b"\r" in p.read_bytes()] == []
    try:
        aus = subprocess.run(["git", "check-attr", "eol", "--", *[str(p.relative_to(wurzel)) for p in dateien]],
                             cwd=wurzel, capture_output=True, text=True, timeout=30, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        pytest.skip("git nicht verfuegbar")
    zeilen = [z for z in aus.splitlines() if z.strip()]
    assert len(zeilen) == len(dateien)
    assert [z for z in zeilen if not z.endswith(": eol: lf")] == []


def test_keine_privaten_werte_im_ordner() -> None:
    muster = {
        "IP-Adresse": re.compile(r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b"),
        "Tailnet-Name": re.compile(r"\.ts\.net"),
        "Token": re.compile(r"\beyJ[A-Za-z0-9_-]{10,}"),
        "Supabase-Schluessel": re.compile(r"\bsb_(?:secret|publishable)_"),
        "Mail-Adresse": re.compile(r"[\w.+-]+@(?!example\.invalid\b)[\w-]+\.[a-z]{2,}"),
        "DSN mit Passwort": re.compile(r"postgres(?:ql)?://[^\s:/{]+:[^\s@{<]+@"),
    }
    funde = []
    for pfad in sorted(DIENST.rglob("*")):
        if not pfad.is_file() or "__pycache__" in pfad.parts or "laufzeit" in pfad.parts or "tests" in pfad.parts:
            continue
        text = pfad.read_text(encoding="utf-8")
        for name, regel in muster.items():
            for treffer in regel.findall(text):
                funde.append((pfad.name, name, treffer))
    assert funde == []


# --- Anleitung -----------------------------------------------------------------------------------

def _abschnitte() -> dict[str, str]:
    teile = re.split(r"^## (.+)$", RUNBOOK.read_text(encoding="utf-8"), flags=re.M)
    return {"": teile[0], **dict(zip(teile[1::2], teile[2::2]))}


def _schritte(text: str, anfang: str) -> list[str]:
    """Zerlegt einen Abschnitt in seine Listenpunkte (nummeriert oder mit Strich)."""
    punkte: list[str] = []
    for zeile in text.splitlines():
        if re.match(anfang, zeile):
            punkte.append(zeile)
        elif punkte and zeile.startswith("  "):
            punkte[-1] += " " + zeile.strip()
    return punkte


def test_runbook_stufen_in_der_richtigen_reihenfolge() -> None:
    assert list(_abschnitte())[1:] == [
        "Stufe 1: Prüfen, Code übertragen, Probe gegen die Anmeldung", "Stufe 2: Datenbank",
        "Stufe 3: Dienst starten und erreichbar machen", "Stufe 4: Erste Organisation und Betreiber",
        "Ergänzung 003: Teams und Kanäle", "Ergänzung 004: Firmendaten", "Rückweg", "Nicht geprüft, offene Punkte"]
    kopf = _abschnitte()[""]
    assert "002_Koordination_Live.md" in kopf and "WORKBOARD.md" in kopf and "öffentlich" in kopf


def test_runbook_jeder_schritt_traegt_genau_eine_kennzeichnung() -> None:
    anzahl = 0
    for name, text in _abschnitte().items():
        if not name.startswith(("Stufe", "Ergänzung")):
            continue
        schritte = _schritte(text, r"\d+\. ")
        assert [int(s.split(".")[0]) for s in schritte] == list(range(1, len(schritte) + 1)), name
        for schritt in schritte:
            marken = [m for m in (JA, SELBST, LIEST) if m in schritt]
            assert len(marken) == 1, (name, schritt[:60])
            if marken[0] != LIEST:
                assert schritt.split(". ", 1)[1].startswith(marken[0]), (name, schritt[:60])
            anzahl += 1
    assert anzahl >= 20


def test_runbook_lese_schritte_aendern_wirklich_nichts() -> None:
    aendert = re.compile(r"docker compose (?:up|build|run|down)|tailscale serve --|<psql> <|db_zugang\.sh|\brm \b|"
                         r"\bINSERT INTO\b|\bUPDATE \w|\bDELETE FROM\b|\bALTER \w|\bDROP \w|\bCREATE \w|"
                         r"supabase_probe|speicher_probe|einrichten")
    for name, text in _abschnitte().items():
        for schritt in _schritte(text, r"\d+\. "):
            if LIEST in schritt:
                assert not aendert.search(schritt), (name, schritt[:60])


def test_runbook_schluessel_und_link_bleiben_beim_betreiber() -> None:
    selbst = [s for text in _abschnitte().values() for s in _schritte(text, r"\d+\. ") if SELBST in s]
    assert len(selbst) == 3
    assert "laufzeit/supabase-schluessel" in selbst[0] and "cut -d= -f2-" in selbst[0]
    assert "spaces.zugang.einrichten organisation" in selbst[1]
    assert "Team-Auskunft" in selbst[2] and "nie in Chat, Log oder Repo" in selbst[2]
    text = RUNBOOK.read_text(encoding="utf-8")
    assert text.count("einrichten organisation") == 1 and text.count("> laufzeit/supabase-schluessel") == 1


def test_runbook_jeder_compose_befehl_setzt_den_tag() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    befehle = re.findall(r"`([^`]*docker compose [a-z][^`]*)`", text)
    assert len(befehle) >= 5
    for befehl in befehle:
        assert re.match(r"ZUGANG_TAG=<[^>]+> docker compose ", befehl), befehl
        if " up " in befehl or " build " in befehl or " run " in befehl or " ps " in befehl:
            assert befehl.rstrip().split()[-1] == "zugang" or " zugang python -m " in befehl, befehl


def test_runbook_nennt_keine_verbotenen_befehle() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    for verboten in ("tailscale serve reset", "docker service", "docker system prune", "down -v", "--volumes",
                     "--force", "--no-verify", "docker compose up -d\n", "docker compose up -d`", "git push",
                     "docker restart", "systemctl"):
        assert verboten not in text, verboten


def test_runbook_reihenfolge_der_gefaehrlichen_schritte() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    folge = ["ss -ltnH", "git archive", "laufzeit/supabase-schluessel", "docker compose build zugang",
             "supabase_probe", "ROLLBACK;", "<psql> < db/001_zugang.sql", "bash deploy/db_zugang.sh",
             "speicher_probe", "docker compose up -d --no-deps zugang", "tailscale serve --bg --https=8173",
             "einrichten organisation", "## Rückweg"]
    orte = [text.index(stelle) for stelle in folge]
    assert orte == sorted(orte)


def test_runbook_rueckweg_ist_eine_liste_mit_ja_an_jedem_punkt() -> None:
    punkte = _schritte(_abschnitte()["Rückweg"], r"- ")
    assert len(punkte) == 8 and all(p.startswith("- " + JA) for p in punkte)
    folge = ["db/rueckweg/004_firmendaten_zurueck.sql", "db/rueckweg/003_teams_zurueck.sql",
             "tailscale serve --https=8173 off", "docker compose down", "NOLOGIN PASSWORD NULL",
             "db/rueckweg/001_zugang_zurueck.sql", "Konten entfernen", "~/zugang-build"]
    for punkt, stelle in zip(punkte, folge):
        assert stelle in punkt, stelle
    assert "**alle**" in punkte[5]
    # 004: erst die Abrechnung, die Firmendaten liest, dann der Dienst auf den Stand davor, dann die Tabelle; mit
    # Firmendaten verweigert das SQL.
    neuester = re.sub(r"\s+", " ", punkte[0])
    abrechnung = "(`spaces/abrechnung/deploy/ausrollen.md`, „Migration 004“, Rückweg)"
    anleitung = (DIENST.parent / "abrechnung/deploy/ausrollen.md").read_text(encoding="utf-8")
    assert "\nRückweg, " in anleitung.split("\n## Migration 004\n")[1].split("\n## ")[0]
    assert (neuester.index(abrechnung) < neuester.index("docker compose up -d --no-deps zugang")
            < neuester.index("<psql> < db/rueckweg/004_firmendaten_zurueck.sql"))
    assert "verweigert" in neuester
    # Erst nur die Team-Schluessel widerrufen, dann der Dienst auf den Stand vor 003, dann der Rest der
    # Datenbank. Der Satz zum Widerrufen ist derselbe wie im Rueckweg-SQL.
    widerrufen = next(z for z in (DIENST / "db/rueckweg/003_teams_zurueck.sql").read_text(encoding="utf-8").splitlines()
                      if z.startswith("UPDATE zugang.schluessel SET widerrufen_am"))
    erster = re.sub(r"\s+", " ", punkte[1])
    assert f"`printf '%s\\n' '{widerrufen}' | <psql>`" in erster
    assert (erster.index(widerrufen) < erster.index("docker compose up -d --no-deps zugang")
            < erster.index("<psql> < db/rueckweg/003_teams_zurueck.sql"))
    assert "weil" in erster


def test_runbook_ergaenzung_003_in_der_richtigen_reihenfolge() -> None:
    text = _abschnitte()["Ergänzung 003: Teams und Kanäle"]
    schritte = _schritte(text, r"\d+\. ")
    assert "ROLLBACK;" in schritte[0] and "db/003_teams.sql" in schritte[0]
    assert "<psql> < db/003_teams.sql" in schritte[1] and "**bevor**" in schritte[1]
    assert LIEST in schritte[2] and "kanal_code" in schritte[2]
    assert "docker compose build zugang" in schritte[3] and "docker compose up -d --no-deps zugang" in schritte[3]
    assert "speicher_probe" in schritte[4]
    assert SELBST in schritte[5] and "Team-Auskunft" in schritte[5] and len(schritte) == 6
    assert "003 ist nie auf der echten Datenbank gelaufen." in _abschnitte()["Nicht geprüft, offene Punkte"]


def test_runbook_ergaenzung_004_in_der_richtigen_reihenfolge() -> None:
    schritte = _schritte(_abschnitte()["Ergänzung 004: Firmendaten"], r"\d+\. ")
    assert len(schritte) == 5 and all(JA in s for s in schritte)
    for teil in (PROBE_004, "in **einer** Transaktion", "`verify_004 ok`", "letzte Zeile `ROLLBACK`",
                 "fünf Sekunden", "nichts einspielen"):
        assert teil in schritte[0], teil
    assert "<psql> < db/004_firmendaten.sql" not in schritte[0]
    assert "<psql> < db/004_firmendaten.sql" in schritte[1] and "**bevor**" in schritte[1]
    assert "<psql> < db/verify_004.sql" in schritte[2] and "verify_004 ok" in schritte[2]
    assert "docker compose build zugang" in schritte[3] and "docker compose up -d --no-deps zugang" in schritte[3]
    assert "speicher_probe" in schritte[4]
    assert "004 ist nie auf der echten Datenbank gelaufen." in _abschnitte()["Nicht geprüft, offene Punkte"]


def test_runbook_probe_004_fuegt_die_dateien_richtig_zusammen() -> None:
    """Der Befehl laesst genau die Zeilen weg, die auch der Test gegen Postgres weglaesst
    (`test_004_probe_in_einer_transaktion`), in derselben Reihenfolge der Dateien."""
    dateien = re.findall(r"db/[\w/]+\.sql", PROBE_004)
    assert dateien == ["db/004_firmendaten.sql", "db/verify_004.sql", "db/rueckweg/004_firmendaten_zurueck.sql"]
    rein = [z for d in dateien for z in (DIENST / d).read_text(encoding="utf-8").splitlines()
            if z not in re.findall(r"-e '(\w+;)'", PROBE_004)]
    assert not [z for z in rein if re.match(r"\s*(commit|rollback(?! to savepoint))\b", z, flags=re.I)]


def test_runbook_nennt_nur_dateien_die_es_gibt() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    for pfad in set(re.findall(r"\b((?:db|deploy)/[\w/.-]+\.(?:sql|sh|py|env|md))", text)):
        assert (DIENST / pfad).is_file(), pfad
    for modul in set(re.findall(r"python -m (spaces\.zugang[\w.]*)", text)):
        assert (DIENST.parents[1] / (modul.replace(".", "/") + ".py")).is_file(), modul
