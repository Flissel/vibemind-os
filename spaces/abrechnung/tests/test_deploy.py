"""Statische Tests der Ausroll-Dateien der Abrechnung (kein Docker, kein Netz).

Muster: spaces/zugang/tests/test_deploy.py. Geprueft wird der Text der Dateien: Compose bindet nur
am eigenen Rechner und reicht Geheimnisse nur als Dateien, das Abbild laeuft nicht als root und
enthaelt nur, was der Dienst braucht, nichts Privates steht im Ordner, die Beispiel-Dateien passen
zur Schnittstelle, die Anleitung haelt ihre Regeln ein.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import fields
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from spaces.abrechnung import beispiel, einstellungen, zutritt
from spaces.abrechnung.aussteller import FIRMENDATEN_WEG
from spaces.abrechnung.deploy import db_abrechnung, einspielen, quellen_probe, speicher_probe
from spaces.abrechnung.deploy import rauchprobe as rauch
from spaces.abrechnung.dienst import app_bauen
from spaces.abrechnung.druck import Aussteller
from spaces.abrechnung.speicher import AUSSTELLER_MAX, SpeicherImGedaechtnis
from spaces.abrechnung.tests.hilfen import Holen, einlass_fuer

DIENST = Path(__file__).resolve().parents[1]
SPACES = DIENST.parent
WURZEL = SPACES.parent
COMPOSE = DIENST / "docker-compose.yml"
DOCKERFILE = DIENST / "Dockerfile"
DOCKERIGNORE = DIENST / "Dockerfile.dockerignore"
RUNBOOK = DIENST / "deploy" / "ausrollen.md"
SCHEMA = DIENST / "db" / "001_abrechnung.sql"
SCHEMA_002 = DIENST / "db" / "002_projekt_und_vertrag.sql"
SKRIPT = DIENST / "deploy" / "db_abrechnung.sh"
WERTE = DIENST / "deploy" / "werte.beispiel.env"
PREISLISTE = DIENST / "deploy" / "preisliste.beispiel.json"
AUSSTELLER = DIENST / "deploy" / "aussteller.beispiel.json"
UID = 10004

JA = "**Eigenes Ja des Betreibers:**"
SELBST = "**Diesen Schritt führt der Betreiber selbst aus:**"
LIEST = "Dieser Schritt liest nur und ändert nichts."
GEHEIM = {"ABRECHNUNG_DSN_FILE": "/run/secrets/abrechnung-dsn",
          "ABRECHNUNG_SCHLUESSEL_FILE": "/run/secrets/abrechnung-schluessel",
          "ABRECHNUNG_AUSSTELLER_FILE": "/run/secrets/abrechnung-aussteller",
          "ABRECHNUNG_PM_TOKEN_FILE": "/run/secrets/abrechnung-pm-token"}


@pytest.fixture(scope="module")
def dienst_compose() -> dict:
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    assert compose["name"] == "abrechnung" and list(compose["services"]) == ["abrechnung"]
    assert not {"networks", "volumes", "secrets"} & set(compose)
    return compose["services"]["abrechnung"]


def _ohne_kommentar(text: str) -> list[str]:
    return [z for z in text.splitlines() if z.strip() and not z.lstrip().startswith("#")]


# --- Compose -------------------------------------------------------------------------------------

def test_compose_nur_am_eigenen_rechner_im_host_netz(dienst_compose: dict) -> None:
    assert dienst_compose["network_mode"] == "host"
    assert "ports" not in dienst_compose and "networks" not in dienst_compose and "expose" not in dienst_compose
    assert dienst_compose["environment"]["ABRECHNUNG_HOST"] == "127.0.0.1"
    assert dienst_compose["environment"]["ABRECHNUNG_PORT"] == "8176"
    assert dienst_compose["container_name"] == "abrechnung"


def test_compose_geheimnisse_nur_als_datei(dienst_compose: dict) -> None:
    umgebung = dienst_compose["environment"]
    for name, wert in umgebung.items():
        if re.search(r"DSN|SCHLUESSEL|AUSSTELLER|PASSWORT|KEY|TOKEN|SECRET", name):
            assert name.endswith("_FILE") and str(wert).startswith("/run/secrets/"), name
    assert {u: w for u, w in umgebung.items() if u.endswith("_FILE")} == GEHEIM
    ziele = {}
    for eintrag in dienst_compose["volumes"]:
        quelle, ziel, modus = eintrag.split(":")
        assert quelle.startswith("./laufzeit/") and modus == "ro", eintrag
        ziele[ziel] = quelle
    assert ziele == {GEHEIM["ABRECHNUNG_DSN_FILE"]: "./laufzeit/dsn",
                     GEHEIM["ABRECHNUNG_SCHLUESSEL_FILE"]: "./laufzeit/schluessel",
                     GEHEIM["ABRECHNUNG_AUSSTELLER_FILE"]: "./laufzeit/aussteller.json",
                     GEHEIM["ABRECHNUNG_PM_TOKEN_FILE"]: "./laufzeit/pm-token"}
    assert dienst_compose["env_file"] == ["./laufzeit/werte.env"]
    assert umgebung["TZ"] == "Europe/Berlin"


def test_compose_eng_gefasst(dienst_compose: dict) -> None:
    assert dienst_compose["mem_limit"] == "256m" and dienst_compose["read_only"] is True
    assert dienst_compose["restart"] == "unless-stopped" and dienst_compose["init"] is True
    assert dienst_compose["cap_drop"] == ["ALL"] and "no-new-privileges:true" in dienst_compose["security_opt"]
    assert "privileged" not in dienst_compose and "pid" not in dienst_compose and "cap_add" not in dienst_compose
    assert dienst_compose["user"] == "${ABRECHNUNG_UID:-1000}:${ABRECHNUNG_GID:-1000}"
    assert re.fullmatch(r"abrechnung/dienst:\$\{ABRECHNUNG_TAG:\?[^}]+\}", dienst_compose["image"])
    assert dienst_compose["build"] == {"context": "../..", "dockerfile": "spaces/abrechnung/Dockerfile"}


# --- Abbild --------------------------------------------------------------------------------------

def _copy_quellen() -> list[str]:
    """Die Quellen aller COPY-Zeilen (Fortsetzungszeilen eingeschlossen), ohne das Ziel."""
    text = DOCKERFILE.read_text(encoding="utf-8").replace("\\\n", " ")
    quellen: list[str] = []
    for zeile in _ohne_kommentar(text):
        teile = zeile.split()
        if teile[0] == "COPY":
            quellen += teile[1:-1]
    return quellen


def test_abbild_laeuft_nicht_als_root() -> None:
    zeilen = _ohne_kommentar(DOCKERFILE.read_text(encoding="utf-8"))
    assert zeilen[0] == "FROM python:3.12-slim"
    assert "USER abrechnung" in zeilen
    assert zeilen.index("USER abrechnung") > max(i for i, z in enumerate(zeilen) if z.startswith(("COPY", "RUN")))
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert f"--uid {UID}" in text and f"--gid {UID}" in text
    assert "EXPOSE 8176" in zeilen
    assert 'CMD ["python", "-m", "spaces.abrechnung.dienst"]' in zeilen
    assert "ABRECHNUNG_HOST=127.0.0.1" in text and "127.0.0.1:8176/gesund" in text and "0.0.0.0" not in text
    assert any(z.startswith("HEALTHCHECK") for z in zeilen)


def test_uid_hat_kein_anderes_dockerfile_unter_spaces() -> None:
    fremde = []
    for ordner, unterordner, dateien in os.walk(SPACES):
        unterordner[:] = [u for u in unterordner if u not in {"node_modules", ".git", "__pycache__", ".venv"}]
        for datei in dateien:
            pfad = Path(ordner) / datei
            if datei.startswith("Dockerfile") and not datei.endswith(".dockerignore") and pfad != DOCKERFILE:
                if re.search(rf"\b{UID}\b", pfad.read_text(encoding="utf-8", errors="replace")):
                    fremde.append(str(pfad.relative_to(SPACES)))
    assert fremde == []


def test_abbild_nimmt_aus_dem_zugangsdienst_nur_den_einlass() -> None:
    """Der Einlass und das eine Modul, das er laedt (vertrauen.py: gegen welche Wurzeln er TLS prueft)."""
    quellen = _copy_quellen()
    assert sorted(q for q in quellen if q.startswith("spaces/zugang")) == [
        "spaces/zugang/__init__.py", "spaces/zugang/einlass.py", "spaces/zugang/vertrauen.py"]


def test_abbild_ohne_tests_beispiel_und_laufzeit() -> None:
    quellen = _copy_quellen()
    assert not any("tests" in q or "beispiel" in q or "laufzeit" in q or "*" in q or "db_abrechnung" in q
                   for q in quellen), quellen
    assert "spaces/abrechnung/web/" in quellen and "spaces/__init__.py" in quellen
    for probe in ("einspielen.py", "speicher_probe.py", "rauchprobe.py", "quellen_probe.py", "__init__.py"):
        assert f"spaces/abrechnung/deploy/{probe}" in quellen, probe


def _importe(pfad: Path) -> set[str]:
    """Die Module unter spaces.abrechnung und spaces.zugang, die eine Datei importiert."""
    text = pfad.read_text(encoding="utf-8")
    module: set[str] = set()
    for paket, rest in re.findall(r"^\s*from (spaces\.(?:abrechnung|zugang)(?:\.\w+)*) import ([^\n(]+(?:\([^)]*\))?)",
                                  text, flags=re.M):
        namen = [n.strip().split(" as ")[0] for n in rest.strip("()\n ").replace("\n", " ").split(",") if n.strip()]
        for name in namen:
            kandidat = WURZEL / (paket.replace(".", "/") + f"/{name}.py")
            module.add(f"{paket}.{name}" if kandidat.is_file() else paket)
    return module


def test_abbild_enthaelt_jedes_modul_das_der_dienst_und_die_proben_laden() -> None:
    quellen = set(_copy_quellen())
    offen = ["spaces.abrechnung.dienst", "spaces.abrechnung.deploy.einspielen",
             "spaces.abrechnung.deploy.speicher_probe", "spaces.abrechnung.deploy.rauchprobe",
             "spaces.abrechnung.deploy.quellen_probe"]
    gesehen: set[str] = set()
    while offen:
        modul = offen.pop()
        if modul in gesehen:
            continue
        gesehen.add(modul)
        pfad = WURZEL / (modul.replace(".", "/") + ".py")
        if not pfad.is_file():
            pfad = WURZEL / modul.replace(".", "/") / "__init__.py"
        assert pfad.is_file(), modul
        quelle = str(pfad.relative_to(WURZEL)).replace("\\", "/")
        assert quelle in quellen, quelle
        offen += sorted(_importe(pfad))
        teile = modul.split(".")
        offen += [".".join(teile[:i]) for i in range(2, len(teile))]
    assert "spaces.abrechnung.beispiel" not in gesehen and "spaces.abrechnung.pg_speicher" in gesehen


def test_dockerignore_laesst_nur_durch_was_das_abbild_braucht() -> None:
    zeilen = _ohne_kommentar(DOCKERIGNORE.read_text(encoding="utf-8"))
    assert zeilen[0] == "*"
    erlaubt = [z[1:] for z in zeilen if z.startswith("!")]
    assert all(e.startswith("spaces/") for e in erlaubt)
    assert not any("laufzeit" in e or "tests" in e or "beispiel" in e or e.endswith(".env") for e in erlaubt)
    assert "spaces/abrechnung/laufzeit/" in zeilen
    for pfad in _copy_quellen():
        if pfad == "spaces/abrechnung/web/":
            assert "spaces/abrechnung/web/*" in erlaubt
        else:
            assert pfad in erlaubt, pfad


def test_abhaengigkeiten_fest_gepinnt() -> None:
    zeilen = _ohne_kommentar((DIENST / "requirements.txt").read_text(encoding="utf-8"))
    assert all(re.fullmatch(r"[A-Za-z0-9_.\[\]-]+==[0-9][0-9.]*", z) for z in zeilen), zeilen
    namen = {z.split("==")[0].split("[")[0].lower() for z in zeilen}
    assert {"fastapi", "uvicorn", "httpx", "psycopg", "psycopg-pool", "tzdata"} <= namen


def test_gitignore_haelt_laufzeit_und_compose_env_fern() -> None:
    assert {"laufzeit/", ".env"} <= set((DIENST / ".gitignore").read_text(encoding="utf-8").split())


# --- Beispiel-Dateien ----------------------------------------------------------------------------

def test_werte_beispiel_nennt_alle_werte_mit_platzhaltern(dienst_compose: dict) -> None:
    werte = db_abrechnung.werte_lesen(WERTE)
    assert set(werte) == {"VIBEMIND_ZUGANG_ORGANISATION", "VIBEMIND_ZUGANG_URL", "VIBEMIND_ZUGANG_STUFE_ABRECHNUNG",
                          "VIBEMIND_ZUGANG_UEBER", "ABRECHNUNG_PM_URL", "ABRECHNUNG_SALES_SCHEMA",
                          *db_abrechnung.DB_WERTE}
    assert werte.pop("VIBEMIND_ZUGANG_STUFE_ABRECHNUNG") == "aus"
    assert werte.pop("VIBEMIND_ZUGANG_URL") == ""
    assert werte.pop("VIBEMIND_ZUGANG_UEBER") == ""              # leer = nur die eingestellte Organisation
    assert werte.pop("ABRECHNUNG_PM_URL") == ""                  # leer = pm-claw aus
    assert werte.pop("ABRECHNUNG_SALES_SCHEMA") == "sales"
    assert all(re.fullmatch(r"<[A-Z-]+>", w) for w in werte.values()), werte
    # Was der Dienst liest, setzt Compose, die Werte-Datei oder die Vorgabe im Code.
    gelesen = set(re.findall(r'"((?:ABRECHNUNG|VIBEMIND)_[A-Z_]+)"', (DIENST / "einstellungen.py").read_text(
        encoding="utf-8")))
    gelesen |= {"VIBEMIND_ZUGANG_URL", "VIBEMIND_ZUGANG_ORGANISATION", "VIBEMIND_ZUGANG_STUFE_ABRECHNUNG"}
    assert gelesen - set(dienst_compose["environment"]) - set(db_abrechnung.werte_lesen(WERTE)) == set()


def test_preisliste_beispiel_sind_die_beispieldaten() -> None:
    daten = json.loads(PREISLISTE.read_text(encoding="utf-8"))
    assert daten["gueltig_ab"] == beispiel.GUELTIG_AB.isoformat()
    assert daten["positionen"] == [{"schluessel": p.schluessel, "name": p.name, "einheit": p.einheit,
                                    "preis_cent": p.preis_cent, "text": p.text} for p in beispiel.POSITIONEN]
    pakete = beispiel.beispiel(datetime.now(timezone.utc)).pakete(beispiel.ORG)
    assert daten["pakete"] == [{"name": p.name, "zeilen": [{"schluessel": z.schluessel,
                                                            "menge_hundertstel": z.menge_hundertstel}
                                                           for z in p.zeilen]} for p in pakete]


def test_preisliste_beispiel_spielt_sich_fehlerfrei_ein(tmp_path, capsys) -> None:
    schluessel = "dienst-schluessel-0123456789abcdefghij"      # erfunden
    (tmp_path / "schluessel").write_text(schluessel, encoding="utf-8")
    speicher = SpeicherImGedaechtnis()
    wer = zutritt.wer_bauen(einlass_fuer("aus", "beispiel", Holen()), "beispiel", schluessel)
    client = TestClient(app_bauen(speicher, wer, Aussteller("x", "", "", ""), seiten_offen=False))
    code = einspielen.main(["preisliste", str(PREISLISTE)], env={"ABRECHNUNG_SCHLUESSEL_FILE": str(tmp_path / "schluessel")},
                           client=client)
    assert code == 0, capsys.readouterr()
    [f] = speicher.fassungen("beispiel")
    assert f.positionen == beispiel.POSITIONEN
    assert [p.name for p in speicher.pakete("beispiel")] == ["Einstieg"]


def test_aussteller_beispiel_passt_zu_den_einstellungen() -> None:
    daten = json.loads(AUSSTELLER.read_text(encoding="utf-8"))
    assert list(daten) == [f.name for f in fields(Aussteller)]
    assert einstellungen._aussteller({"ABRECHNUNG_AUSSTELLER_FILE": str(AUSSTELLER)}) == Aussteller(**daten)
    assert daten["name"] == "Beispiel-Betrieb" and "Beispielstadt" in daten["anschrift"]
    assert re.fullmatch(r"<[^<>]+>", daten["hinweis"])


def test_keine_privaten_werte_im_ordner() -> None:
    muster = {
        "IP-Adresse": re.compile(r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b"),
        "Tailnet-Name": re.compile(r"\.ts\.net"),
        "Token": re.compile(r"\beyJ[A-Za-z0-9_-]{10,}"),
        "Supabase-Schluessel": re.compile(r"\bsb_(?:secret|publishable)_"),
        "Mail-Adresse": re.compile(r"[\w.+-]+@(?![\w-]+\.(?:invalid|test)\b)(?!example\.invalid\b)[\w-]+\.[a-z]{2,}"),
        "DSN mit Passwort": re.compile(r"postgres(?:ql)?://[^\s:/{]+:[^\s@{<]+@"),
        "langer Hex-Wert": re.compile(r"\b[0-9a-f]{32,}\b"),
    }
    funde = []
    for pfad in sorted(DIENST.rglob("*")):
        if not pfad.is_file() or {"__pycache__", "laufzeit", "tests"} & set(pfad.parts):
            continue
        text = pfad.read_text(encoding="utf-8")
        for name, regel in muster.items():
            for treffer in regel.findall(text):
                funde.append((pfad.name, name, treffer))
    assert funde == []


# --- Skript und Zeilenenden ----------------------------------------------------------------------

def test_skript_ohne_crlf_und_ohne_ausgabe_des_passworts() -> None:
    roh = SKRIPT.read_bytes()
    assert roh.startswith(b"#!/usr/bin/env bash\n") and b"\r" not in roh
    code = [z for z in roh.decode("utf-8").splitlines() if not z.lstrip().startswith("#")]
    text = "\n".join(code)
    assert "set -euo pipefail" in text and "umask 077" in text and "unset passwort" in text
    assert not re.search(r"\bset\s+-[a-z]*x", text)
    erlaubt = re.compile(r"""printf '%s\\n' "\$passwort" \| python3 deploy/db_abrechnung\.py (?:sql|dsn-schreiben)\b""")
    for zeile in code:
        if "$passwort" in zeile or "${passwort" in zeile:
            assert erlaubt.search(zeile) and not re.search(r"\becho\b|\btee\b|>&|<<", zeile), zeile
    assert not re.search(r"\$\{?[1-9@*]", text), "keine Argumente aus der Kommandozeile"
    assert "-U supabase_admin" in text and "> /dev/null" in text
    for name in db_abrechnung.DB_WERTE:
        assert f"deploy/db_abrechnung.py wert {name}" in text, name


def test_skripte_sind_kopien_des_zugangsdienstes_mit_den_neuen_namen() -> None:
    """Gewollt kein gemeinsames Modul: Die Kopie weicht nur in den Namen ab."""
    def ohne_namen(text: str) -> str:
        for alt, neu in (("ZUGANG_", "X_"), ("ABRECHNUNG_", "X_"), ("zugang_dienst", "x_dienst"),
                         ("abrechnung_dienst", "x_dienst"), ("db_zugang", "db_x"), ("db_abrechnung", "db_x"),
                         ("001_zugang", "001_x"), ("001_abrechnung", "001_x"), ("ZugangsFehler", "XFehler"),
                         ("AbrechnungsFehler", "XFehler"), ("spaces/zugang", "spaces/x"),
                         ("spaces/abrechnung", "spaces/x")):
            text = text.replace(alt, neu)
        return "\n".join(z for z in text.splitlines() if not z.lstrip().startswith("#"))

    zugang = SPACES / "zugang" / "deploy"
    assert ohne_namen(SKRIPT.read_text(encoding="utf-8")) == ohne_namen(
        (zugang / "db_zugang.sh").read_text(encoding="utf-8"))
    code = (DIENST / "deploy" / "db_abrechnung.py").read_text(encoding="utf-8")
    assert "spaces/zugang/deploy/db_zugang.py" in code.split('"""')[1]
    rumpf = code.split('"""', 2)[2]
    vorlage = (zugang / "db_zugang.py").read_text(encoding="utf-8").split('"""', 2)[2]
    assert ohne_namen(rumpf) == ohne_namen(vorlage)


def test_jede_datei_kommt_mit_lf_auf_dem_linux_rechner_an() -> None:
    """`git archive` wandelt nach den Attributen um: Jede Datei des Ordners muss auf LF gepinnt sein."""
    dateien = [p for p in sorted(DIENST.rglob("*"))
               if p.is_file() and "__pycache__" not in p.parts and "laufzeit" not in p.parts]
    assert [p.name for p in dateien if b"\r" in p.read_bytes()] == []
    try:
        aus = subprocess.run(["git", "check-attr", "eol", "--", *[str(p.relative_to(WURZEL)) for p in dateien]],
                             cwd=WURZEL, capture_output=True, text=True, timeout=30, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        pytest.skip("git nicht verfuegbar")
    zeilen = [z for z in aus.splitlines() if z.strip()]
    assert len(zeilen) == len(dateien)
    assert [z for z in zeilen if not z.endswith(": eol: lf")] == []


# --- Anleitung -----------------------------------------------------------------------------------

STUFEN = ["Stufe 1: Prüfen und Code übertragen", "Stufe 2: Datenbank", "Stufe 3: Aussteller, Schlüssel und Dienst",
          "Stufe 4: Preisliste einspielen", "Stufe 5: Bereich und Einlass", "Migration 002", "Lesewege",
          "Migration 003 und Sales-Anbindung", "Rückweg der Migration 003 und der Sales-Anbindung", "Migration 004",
          "Rückweg", "Teil E: Druck für Sales", "Nicht geprüft, offene Punkte"]
MIGRATION_003 = "Migration 003 und Sales-Anbindung"
RUECKWEG_003 = "Rückweg der Migration 003 und der Sales-Anbindung"
# Abschnitte mit nummerierten Schritten, von denen jeder genau eine Kennzeichnung traegt.
MIT_SCHRITTEN = ("Stufe", "Migration", "Lesewege", "Teil")
# Dateien, die die Anleitung nennt, die aber in einem anderen Repo liegen (sales-claw).
FREMDE_DATEIEN = {"db/abrechnung-bruecke.sql"}


def _abschnitte() -> dict[str, str]:
    teile = re.split(r"^## (.+)$", RUNBOOK.read_text(encoding="utf-8"), flags=re.M)
    return {"": teile[0], **dict(zip(teile[1::2], teile[2::2]))}


def _schritte(text: str, anfang: str) -> list[str]:
    """Zerlegt einen Abschnitt in seine Listenpunkte (nummeriert oder mit Strich)."""
    punkte: list[str] = []
    offen = False
    for zeile in text.splitlines():
        if re.match(anfang, zeile):
            punkte.append(zeile)
            offen = True
        elif offen and zeile.startswith("  "):
            punkte[-1] += " " + zeile.strip()
        elif zeile.strip():
            offen = False       # ein Absatz ohne Einzug beendet den Punkt
    return punkte


def test_runbook_stufen_in_der_richtigen_reihenfolge() -> None:
    assert list(_abschnitte())[1:] == STUFEN
    kopf = _abschnitte()[""]
    assert "002_Koordination_Live.md" in kopf and "WORKBOARD.md" in kopf and "öffentlich" in kopf


def test_runbook_jeder_schritt_traegt_genau_eine_kennzeichnung() -> None:
    anzahl = 0
    for name, text in _abschnitte().items():
        if not name.startswith(MIT_SCHRITTEN):
            continue
        schritte = _schritte(text, r"\d+\. ")
        assert schritte, name
        assert [int(s.split(".")[0]) for s in schritte] == list(range(1, len(schritte) + 1)), name
        for schritt in schritte:
            marken = [m for m in (JA, SELBST, LIEST) if m in schritt]
            assert len(marken) == 1, (name, schritt[:70])
            if marken[0] != LIEST:
                assert schritt.split(". ", 1)[1].startswith(marken[0]), (name, schritt[:70])
            anzahl += 1
    assert anzahl >= 25


def test_runbook_teil_e_druck_fuer_sales() -> None:
    text = " ".join(_abschnitte()["Teil E: Druck für Sales"].split())
    assert "keine Migration" in text
    assert "„Angebot per Mail (Pipeline Teil E)“" in text and "docs/03_RUNBOOK.md" in text
    probe = next(s for s in _schritte(_abschnitte()["Teil E: Druck für Sales"], r"\d+\. ") if "Rauchprobe des neuen Wegs" in s)
    for status in ("`200`", "`401`", "`403`"):
        assert status in probe, status
    rueckweg = text.split("Rückweg, jeder Punkt")[1]
    assert "Abbild des vorigen Stands" in rueckweg and "ABRECHNUNG_TAG=<voriger-Tag>" in rueckweg


def test_runbook_lese_schritte_aendern_wirklich_nichts() -> None:
    aendert = re.compile(r"docker compose (?:up|build|run|down)|docker run|tailscale serve --|<psql> <|"
                         r"db_abrechnung\.sh|\brm \b|\bcp \b|>\s*laufzeit/|\bINSERT INTO\b|\bUPDATE \w|\bDELETE FROM\b|"
                         r"\bALTER \w|\bDROP \w|\bCREATE \w|einspielen (?:preisliste|pakete)|speicher_probe")
    for name, text in _abschnitte().items():
        for schritt in _schritte(text, r"\d+\. "):
            if LIEST in schritt:
                assert not aendert.search(schritt), (name, schritt[:70])


def test_runbook_schluessel_und_daten_des_betreibers_bleiben_bei_ihm() -> None:
    selbst = [s for text in _abschnitte().values() for s in _schritte(text, r"\d+\. ") if SELBST in s]
    assert len(selbst) == 4
    assert "laufzeit/aussteller.json" in selbst[0]
    assert "laufzeit/schluessel" in selbst[1] and "openssl rand -hex 32" in selbst[1]
    assert "laufzeit/preisliste.json" in selbst[2]
    assert "laufzeit/pm-token" in selbst[3] and "openssl rand -hex 32" in selbst[3]
    text = RUNBOOK.read_text(encoding="utf-8")
    assert text.count("> laufzeit/schluessel") == 1 and text.count("> laufzeit/pm-token") == 1
    for datei in ("laufzeit/aussteller.json", "laufzeit/preisliste.json", "laufzeit/pm-token"):
        assert re.search(rf"{re.escape(datei)}[^.]*nie ins Repo|nie ins Repo[^.]*{re.escape(datei)}", text), datei


def test_runbook_nennt_die_grenzen_des_ausstellers(tmp_path: Path) -> None:
    """Die Grenzen im Runbook sind die des Kerns, und der Befehl prueft genau sie, ohne einen Wert zu nennen."""
    schritt = next(s for s in _schritte(_abschnitte()["Stufe 3: Aussteller, Schlüssel und Dienst"], r"\d+\. ")
                   if "aussteller.beispiel.json" in s)
    assert "keine Tabulatoren und keine anderen Steuerzeichen" in schritt and "Zeilenumbrüche sind in Ordnung" in schritt
    [befehl] = re.findall(r"`python3 -c \"([^`]*)\"`", schritt)
    assert all(f"('{feld}', {grenze})" in befehl for feld, grenze in AUSSTELLER_MAX.items())

    def pruefen(**felder: str) -> list[str]:
        (tmp_path / "laufzeit").mkdir(exist_ok=True)
        (tmp_path / "laufzeit" / "aussteller.json").write_text(json.dumps(felder), encoding="utf-8")
        lauf = subprocess.run([sys.executable, "-c", befehl], cwd=tmp_path, capture_output=True, text=True, timeout=60)
        assert (lauf.returncode, lauf.stderr) == (0, "")
        return lauf.stdout.splitlines()

    voll = {feld: "x" * grenze for feld, grenze in AUSSTELLER_MAX.items()}
    assert pruefen(**{**voll, "anschrift": "Zeile 1\r\nZeile 2\n"}) == [f"{feld} ok" for feld in AUSSTELLER_MAX]
    for feld in AUSSTELLER_MAX:
        for falsch in (voll[feld] + "x", "a\tb", "a\x85b"):
            assert pruefen(**{**voll, feld: falsch}) == [f"{f} {'passt nicht' if f == feld else 'ok'}"
                                                        for f in AUSSTELLER_MAX]


def test_runbook_jeder_compose_befehl_setzt_den_tag() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    befehle = re.findall(r"`([^`]*docker compose [a-z][^`]*)`", text)
    # Befehle im Ordner von pm-claw gehoeren zu dessen Compose-Projekt, nicht zu diesem.
    pm_claw = [b for b in befehle if "<pm-claw-ordner>" in b]
    assert pm_claw and all(b.startswith("cd <pm-claw-ordner> && docker compose ") for b in pm_claw), pm_claw
    befehle = [b for b in befehle if b not in pm_claw]
    assert len(befehle) >= 8
    for befehl in befehle:
        assert re.match(r"ABRECHNUNG_TAG=<[^>]+> docker compose ", befehl), befehl
        if re.search(r" (?:up|build|run|ps) ", befehl + " "):
            assert befehl.rstrip().split()[-1] == "abrechnung" or " abrechnung python -m " in befehl, befehl


def test_runbook_nennt_keine_verbotenen_befehle() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    for verboten in ("tailscale serve reset", "docker service", "docker system prune", "down -v", "--volumes",
                     "--force", "--no-verify", "docker compose up -d\n", "docker compose up -d`", "git push",
                     "docker restart", "systemctl", "set -x"):
        assert verboten not in text, verboten


def test_runbook_reihenfolge_der_gefaehrlichen_schritte() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    folge = ["ss -ltnH 'sport = :8176'", "git archive", "docker compose build abrechnung", "ROLLBACK;",
             "<psql> < db/001_abrechnung.sql", "<psql> < db/002_projekt_und_vertrag.sql",
             "<psql> < db/003_vertrag_weitergabe.sql", "<psql> < db/004_aussteller_abbild.sql", "role_table_grants",
             "bash deploy/db_abrechnung.sh", "laufzeit/aussteller.json",
             "openssl rand -hex 32", "speicher_probe", "docker compose up -d --no-deps abrechnung",
             "rauchprobe --mit-schluessel", "laufzeit/preisliste.json", "einspielen preisliste",
             "VIBEMIND_ZUGANG_STUFE_ABRECHNUNG=melden", "tailscale serve --bg --https=8176",
             "VIBEMIND_ZUGANG_STUFE_ABRECHNUNG=scharf", "## Rückweg"]
    orte = [text.index(stelle) for stelle in folge]
    assert orte == sorted(orte)


def test_runbook_preisliste_vor_scharf_und_scharf_erst_nach_melden() -> None:
    abschnitte = _abschnitte()
    assert "einspielen preisliste" in abschnitte["Stufe 4: Preisliste einspielen"]
    for name in STUFEN[:4]:
        assert "=scharf" not in abschnitte[name] and "=melden" not in abschnitte[name], name
    stufe5 = _schritte(abschnitte["Stufe 5: Bereich und Einlass"], r"\d+\. ")
    melden = [i for i, s in enumerate(stufe5) if "STUFE_ABRECHNUNG=melden" in s]
    scharf = [i for i, s in enumerate(stufe5) if "STUFE_ABRECHNUNG=scharf" in s]
    assert melden and scharf and max(melden) < min(scharf)
    for i in melden + scharf:
        assert stufe5[i].split(". ", 1)[1].startswith(JA)


def test_runbook_prueft_die_adresse_des_zugangsdienstes_vor_dem_wechsel() -> None:
    stufe5 = _schritte(_abschnitte()["Stufe 5: Bereich und Einlass"], r"\d+\. ")
    neustart = [i for i, s in enumerate(stufe5) if "up -d --no-deps abrechnung" in s]
    pruefung = [i for i, s in enumerate(stufe5) if LIEST in s and "VIBEMIND_ZUGANG_URL" in s]
    assert neustart and pruefung and min(pruefung) < min(neustart)


def test_runbook_prueft_die_adresse_unmittelbar_vor_scharf_noch_einmal() -> None:
    """Ein eigener Lese-Schritt direkt vor dem Wechsel auf `scharf`, nicht nur der vor `melden`."""
    stufe5 = _schritte(_abschnitte()["Stufe 5: Bereich und Einlass"], r"\d+\. ")
    [scharf] = [i for i, s in enumerate(stufe5) if "STUFE_ABRECHNUNG=scharf" in s]
    davor = stufe5[scharf - 1]
    assert LIEST in davor and "VIBEMIND_ZUGANG_URL" in davor and "/gesund" in davor and "scharf" in davor


def test_runbook_erste_pruefung_der_datenbank_mit_fester_ausgabe() -> None:
    stufe1 = _schritte(_abschnitte()["Stufe 1: Prüfen und Code übertragen"], r"\d+\. ")
    [schritt] = [s for s in stufe1 if "pg_roles" in s]
    assert "| <psql> -At`" in schritt and "`0|0`" in schritt and LIEST in schritt


def test_runbook_einspielen_im_laufenden_container_ueber_stdin() -> None:
    """Neben dem laufenden Dienst kein zweiter Container: Einspielen und zweite Probe per docker exec.
    Adresse (Vorgabe) und Schluessel-Datei kommen aus der Umgebung des Containers (Compose)."""
    stufe4 = _abschnitte()["Stufe 4: Preisliste einspielen"]
    assert "docker compose" not in stufe4
    for befehl in ("preisliste", "pakete"):
        assert (f"`docker exec -i abrechnung python -m spaces.abrechnung.deploy.einspielen {befehl} /dev/stdin "
                "< laufzeit/preisliste.json`") in stufe4, befehl
    assert "`docker exec abrechnung python -m spaces.abrechnung.deploy.speicher_probe; echo \"Rückgabe $?\"`" in stufe4
    compose = yaml.safe_load((DIENST / "docker-compose.yml").read_text(encoding="utf-8"))["services"]["abrechnung"]
    assert compose["environment"]["ABRECHNUNG_SCHLUESSEL_FILE"] and compose["environment"]["ABRECHNUNG_PORT"] == "8176"
    assert compose["environment"]["ABRECHNUNG_HOST"] == "127.0.0.1" and compose["network_mode"] == "host"
    assert einspielen.ADRESSE_VORGABE == "http://127.0.0.1:8176" and compose["container_name"] == "abrechnung"


def test_runbook_beschreibt_die_sperren_der_datenbank() -> None:
    stufe2 = " ".join(_abschnitte()["Stufe 2: Datenbank"].split())
    for teil in ("auch für den Verwalter", "nur in der Transaktion, die ihre Fassung anlegt",
                 "nur als Entwurf in Version 1", "TRUNCATE", "nur, solange es ein Entwurf ist",
                 "Ein Vertrag entsteht nur zu einem angenommenen Angebot", "nie geändert oder gelöscht",
                 "Ein Angebot mit Vertrag ändert sich nicht mehr, auch nicht durch Berichtigen",
                 "Angebotszeilen und Vertrag gesperrt"):
        assert teil in stufe2, teil


def test_runbook_dienst_schluessel_nie_in_der_app() -> None:
    """Der Reiter der App arbeitet nur mit ihrer Anmeldung; der Dienst-Schluessel bleibt auf dem Mini-PC."""
    assert "ABRECHNUNG_UI_KEY" not in RUNBOOK.read_text(encoding="utf-8")
    offen = " ".join(_abschnitte()["Nicht geprüft, offene Punkte"].split())
    assert "Der Dienst-Schlüssel verlässt `laufzeit/` auf dem Mini-PC nie. Er wird nie in der App" in offen
    assert ("nur mit eingeschalteter Anmeldung der App (`VIBEMIND_ANMELDUNG=an`) und nur auf den Stufen `melden` und "
            "`scharf`; auf `aus` gar nicht") in offen
    schluessel = next(s for s in _schritte(_abschnitte()["Stufe 3: Aussteller, Schlüssel und Dienst"], r"\d+\. ")
                      if "openssl rand" in s)
    assert "verlässt `laufzeit/` auf dem Mini-PC nie" in schluessel and "nie in der App gesetzt" in schluessel


def test_runbook_nennt_startoptionen_und_was_gesperrt_belegt() -> None:
    offen = " ".join(_abschnitte()["Nicht geprüft, offene Punkte"].split())
    assert "Startoptionen" in offen and "ungeprüft" in offen
    assert "„gesperrt“ zeigt dort nur, dass der Rolle die Rechte fehlen" in offen
    assert "nur durch die Tests gegen PostgreSQL 17 belegt" in offen


def test_runbook_datenbank_probelauf_vor_dem_einspielen_und_rechte_danach() -> None:
    stufe2 = _schritte(_abschnitte()["Stufe 2: Datenbank"], r"\d+\. ")
    probelauf = next(i for i, s in enumerate(stufe2) if "ROLLBACK" in s)
    einspielen_ = next(i for i, s in enumerate(stufe2) if "<psql> < db/001_abrechnung.sql" in s)
    einspielen_002 = next(i for i, s in enumerate(stufe2) if "<psql> < db/002_projekt_und_vertrag.sql" in s)
    rechte = next(i for i, s in enumerate(stufe2) if "role_table_grants" in s)
    assert probelauf < einspielen_ < einspielen_002 < rechte
    assert JA in stufe2[probelauf] and JA in stufe2[einspielen_] and LIEST in stufe2[rechte]
    assert stufe2[einspielen_002].split(". ", 1)[1].startswith(JA)


ZAHLWORT = {4: "vier", 8: "acht", 9: "neun", 10: "zehn", 11: "elf", 12: "zwölf", 13: "dreizehn", 14: "vierzehn",
            15: "fünfzehn", 16: "sechzehn", 19: "neunzehn", 20: "zwanzig", 21: "einundzwanzig", 22: "zweiundzwanzig",
            24: "vierundzwanzig", 25: "fünfundzwanzig", 26: "sechsundzwanzig", 27: "siebenundzwanzig",
            28: "achtundzwanzig", 29: "neunundzwanzig"}


def tabellen_im_schema(datei: Path = SCHEMA) -> list[str]:
    return re.findall(r"^CREATE TABLE abrechnung\.(\w+) \(", datei.read_text(encoding="utf-8"), flags=re.M)


def rechte_im_schema() -> dict[str, str]:
    """Die Rechte der Dienst-Rolle je Tabelle, wie die GRANT-Zeilen von 001 und 002 sie vergeben, in der Form
    der Abfrage aus der Anleitung (sortiert, mit Komma)."""
    text = SCHEMA.read_text(encoding="utf-8")
    grants = re.findall(r"^GRANT .+;$", text, flags=re.M)
    assert grants[:2] == ["GRANT USAGE ON SCHEMA abrechnung TO abrechnung_dienst;",
                          "GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA abrechnung TO abrechnung_dienst;"]
    rechte = {t: {"INSERT", "SELECT"} for t in tabellen_im_schema()}
    for grant in grants[2:]:
        treffer = re.fullmatch(r"GRANT (UPDATE|DELETE) ON ([\w., ]+) TO abrechnung_dienst;", grant)
        assert treffer, grant
        for tabelle in treffer[2].split(","):
            rechte[tabelle.strip().removeprefix("abrechnung.")].add(treffer[1])
    # 002 vergibt Rechte nur an seiner neuen Tabelle, je Tabelle in einer Zeile.
    for grant in re.findall(r"^GRANT .+;$", SCHEMA_002.read_text(encoding="utf-8"), flags=re.M):
        treffer = re.fullmatch(r"GRANT ([A-Z, ]+) ON abrechnung\.(\w+) TO abrechnung_dienst;", grant)
        assert treffer and treffer[2] in tabellen_im_schema(SCHEMA_002) and treffer[2] not in rechte, grant
        rechte[treffer[2]] = {r.strip() for r in treffer[1].split(",")}
    return {t: ",".join(sorted(r)) for t, r in rechte.items()}


def rechte_in_der_anleitung() -> dict[str, str]:
    """Was der Pruefschritt der Rechte (Stufe 2) fuer `abrechnung_dienst` erwartet, je Tabelle."""
    stufe2 = _schritte(_abschnitte()["Stufe 2: Datenbank"], r"\d+\. ")
    [schritt] = [s for s in stufe2 if "role_table_grants" in s]
    satz = schritt.split("Für `abrechnung_dienst` steht dort genau:", 1)[1].split(". Zeilen", 1)[0]
    rechte: dict[str, str] = {}
    for gruppe, recht in re.findall(r"((?:`\w+`(?:,? und |, )?)+) mit `([A-Z,]+)`", satz):
        for tabelle in re.findall(r"`(\w+)`", gruppe):
            assert tabelle not in rechte, tabelle
            rechte[tabelle] = recht
    return rechte


def test_runbook_nennt_jede_tabelle_mit_den_rechten_der_dienst_rolle() -> None:
    assert len(tabellen_im_schema()) == 11 and tabellen_im_schema(SCHEMA_002) == ["vertrag"]
    assert rechte_in_der_anleitung() == rechte_im_schema()
    assert rechte_im_schema()["vertrag"] == "INSERT,SELECT"
    stufe2 = " ".join(_abschnitte()["Stufe 2: Datenbank"].split())
    assert f"{ZAHLWORT[len(tabellen_im_schema())]} neue Tabellen" in stufe2
    assert "eine weitere Tabelle `vertrag`" in stufe2


def test_runbook_beschreibt_die_neuen_sperren_der_datenbank() -> None:
    stufe2 = " ".join(_abschnitte()["Stufe 2: Datenbank"].split())
    for teil in ("`fassung_verworfen`", "`paket_ausgeblendet`", "noch nicht gilt", "zurückziehen",
                 "berichtigt", "zurückgezogenes", "READ COMMITTED", "`default_transaction_isolation`",
                 "eine neue ersetzt höchstens eine", "Ein Paket und seine Zeilen ändern sich nie",
                 "Paket, Paketzeile"):
        assert teil in stufe2, teil


def test_runbook_und_schema_nennen_was_die_datenbank_nicht_prueft() -> None:
    """Die Bestaetigung beim Annehmen nach Ablauf und die Sperre fuer ausgeblendete Pakete prueft nur
    der Dienst; Anleitung und Kopf des Schemas sagen das."""
    stufe2 = " ".join(_abschnitte()["Stufe 2: Datenbank"].split())
    [satz] = [s for s in stufe2.split(". ") if s.startswith("Was die Datenbank nicht prüft")]
    for teil in ("Bestätigung beim Annehmen eines abgelaufenen Angebots", "ausgeblendeten Paket", "Mensch oder Agent"):
        assert teil in satz, teil
    kopf = " ".join(z.removeprefix("--").strip() for z in SCHEMA.read_text(encoding="utf-8").split("BEGIN;")[0]
                    .splitlines())
    assert "Nur Kern und Schnittstelle pruefen, nicht die Datenbank" in kopf
    for teil in ("die Bestaetigung beim Annehmen nach Ablauf", "aus einem ausgeblendeten Paket"):
        assert teil in kopf, teil


def test_runbook_nennt_die_zeilen_der_proben() -> None:
    """Wie viele Zeilen die Proben ausgeben, steht in der Anleitung als Wort; gezaehlt aus den Proben selbst."""
    lesen = len(speicher_probe._lesen(None, "beispiel"))  # type: ignore[arg-type]  (ruft noch nichts)
    leeren = len(speicher_probe._LEEREN) + len(speicher_probe._LEEREN_002)
    # Aendern und Loeschen je Tabelle mit Eintrag: Verlauf und Fassung nach der Preisliste, dazu der Vertrag.
    aendern = 2 * len(speicher_probe._AENDERN)
    # Am Vertrag dazu der Wechsel des Kunden (zusaetzlich zu Aendern und Loeschen).
    aendern_002 = 2 * len(speicher_probe._AENDERN_002) + len(speicher_probe._WEITERE_VERSUCHE)
    fest = 4 + len(speicher_probe._RECHTE_003)      # Isolation, Schema 002, 003 und 004, Spaltenrechte aus 003
    abschnitte = {n: _schritte(t, r"\d+\. ") for n, t in _abschnitte().items() if n.startswith(MIT_SCHRITTEN)}
    [erste] = [s for s in abschnitte["Stufe 3: Aussteller, Schlüssel und Dienst"] if "speicher_probe" in s]
    assert f"{ZAHLWORT[lesen + fest + leeren]} Zeilen mit `ok`, drei Zeilen mit `OFFEN`" in erste
    assert "`ok schema_002 eingespielt`" in erste and "`FEHLER schema_002 eingespielt`" in erste
    assert "`ok schema_003 eingespielt`" in erste and "`FEHLER schema_003 eingespielt`" in erste
    for schritt in (erste, *(s for n in ("Migration 002", MIGRATION_003) for s in abschnitte[n]
                             if "speicher_probe" in s)):
        assert "`ok schema_004 eingespielt`" in schritt and "`FEHLER schema_004 eingespielt`" in schritt
    [zweite] = [s for s in abschnitte["Stufe 4: Preisliste einspielen"] if "speicher_probe" in s]
    offen_vertrag = f"`OFFEN {speicher_probe.NICHT_PRUEFBAR}vertrag aendern und loeschen (noch kein Eintrag)`"
    assert f"{ZAHLWORT[lesen + fest + aendern + leeren]} Zeilen mit `ok`" in zweite
    assert offen_vertrag in zweite and "`Rückgabe 3`" in zweite
    for name in ("isolation read committed", "schema_002 eingespielt", "schema_004 eingespielt",
                 "verlauf aendern gesperrt",
                 "fassung loeschen gesperrt", "fassung_verworfen leeren gesperrt", "paket_ausgeblendet leeren gesperrt",
                 "vertrag leeren gesperrt"):
        assert f"`{name}`" in zweite, name
    [dritte] = [s for s in abschnitte["Migration 002"] if "speicher_probe" in s]
    assert f"{ZAHLWORT[lesen + fest + aendern + leeren]} Zeilen mit `ok`" in dritte
    assert f"{ZAHLWORT[lesen + fest + aendern + aendern_002 + leeren]} Zeilen mit `ok`" in dritte
    assert offen_vertrag in dritte and "`Rückgabe 3`" in dritte and "`Rückgabe 0`" in dritte
    [vierte] = [s for s in abschnitte[MIGRATION_003] if "speicher_probe" in s]
    assert f"{ZAHLWORT[lesen + fest + aendern + leeren]} Zeilen mit `ok`" in vierte
    assert f"{ZAHLWORT[lesen + fest + aendern + aendern_002 + leeren]} Zeilen mit `ok`" in vierte
    assert offen_vertrag in vierte and "`Rückgabe 3`" in vierte and "`Rückgabe 0`" in vierte
    for name in ("schema_003 eingespielt", *(speicher_probe._recht_name(s, d) for s, d in speicher_probe._RECHTE_003),
                 "vertrag kunde aendern gesperrt"):
        assert f"`ok {name}`" in vierte, name

    schluessel = "dienst-schluessel-0123456789abcdefghij"      # erfunden
    wer = zutritt.wer_bauen(einlass_fuer("aus", "beispiel", Holen()), "beispiel", schluessel)
    welt = TestClient(app_bauen(SpeicherImGedaechtnis(), wer, Aussteller("x", "", "", ""), seiten_offen=False))
    mit, ohne = len(rauch.rauchprobe(welt, "", schluessel)), len(rauch.rauchprobe(welt, "", None))
    schritte = [s for alle in abschnitte.values() for s in alle if "deploy.rauchprobe" in s]
    assert len(schritte) == 5
    for schritt in schritte:
        n = mit if "rauchprobe --mit-schluessel" in schritt else ohne
        assert f"{ZAHLWORT[n]} Zeilen mit `ok`" in schritt, schritt[:80]


def test_runbook_migration_002_schritte() -> None:
    """Der Abschnitt fuer eine Abrechnung, die mit 001 schon laeuft: Sicherung, 002 einspielen, Abbild
    bauen, Container neu erzeugen, Probe des Speichers, Rauchprobe, jeder Schritt mit eigenem Ja. Davor
    der Code (das Abbild und die Datei 002 brauchen ihn) und das Anhalten des Dienstes (002 verlangt es),
    noch vor der Sicherung: Dann schreibt zwischen Sicherung und 002 niemand mehr."""
    schritte = _schritte(_abschnitte()["Migration 002"], r"\d+\. ")

    def schritt(stelle: str) -> int:
        [i] = [i for i, s in enumerate(schritte) if stelle in s]
        return i

    folge = ["git archive --format=tar <commit>", "docker compose stop abrechnung", "pg_dump",
             "<psql> < db/002_projekt_und_vertrag.sql", "Stufe 2, Schritt 4",
             "`ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose build abrechnung`",
             "`ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps abrechnung`",
             "deploy.speicher_probe", "deploy.rauchprobe"]
    orte = [schritt(stelle) for stelle in folge]
    assert orte == list(range(len(schritte)))
    for i, s in enumerate(schritte):
        if i == schritt("Stufe 2, Schritt 4"):
            assert LIEST in s and JA not in s, s[:70]
        else:
            assert s.split(". ", 1)[1].startswith(JA), s[:70]
    sicherung = schritte[schritt("pg_dump")]
    for teil in ("--schema=abrechnung", "$(date +%F)", "umask 077", "> laufzeit/", "-U supabase_admin",
                 "<db-container>", "<db-name>", "nie ins Repo"):
        assert teil in sicherung, teil
    einspielen_ = schritte[schritt("<psql> < db/002_projekt_und_vertrag.sql")]
    assert "`docker exec -i <db-container> psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d <db-name>`" in einspielen_
    for teil in ("„schon eingespielt“", "„doppelte Sales-Kontakte“", "`COMMIT`"):
        assert teil in einspielen_, teil
    for text in (SCHEMA_002.read_text(encoding="utf-8"),):
        assert "schon eingespielt" in text and "doppelte Sales-Kontakte" in text
    rechte = schritte[schritt("Stufe 2, Schritt 4")]
    assert "`vertrag` mit `INSERT,SELECT`" in rechte
    stufe2 = _schritte(_abschnitte()["Stufe 2: Datenbank"], r"\d+\. ")
    assert "role_table_grants" in stufe2[3]
    stopp = schritte[schritt("docker compose stop abrechnung")]
    assert "`ABRECHNUNG_TAG=<voriger-Tag> docker compose stop abrechnung`" in stopp and "<voriger-Tag>" in stopp
    # Genau der Container `abrechnung`, nicht jeder, dessen Name das Wort enthaelt.
    assert "`docker ps --filter 'name=^abrechnung$' --format '{{.Image}}'`" in stopp
    assert "--filter name=abrechnung" not in RUNBOOK.read_text(encoding="utf-8")
    # Unter „Rückweg“ stehen zuerst die drei Punkte der Lesewege, dann die drei der Migration 002.
    probe = schritte[schritt("deploy.speicher_probe")]
    assert "„Rückweg“" in probe and "die drei Punkte der Migration 002 (vierter bis sechster)" in probe
    assert "`FEHLER schema_002 eingespielt`" in probe and "nur der vierte und der sechste" in probe
    for i in (schritt("pg_dump"), schritt("<psql> < db/002_projekt_und_vertrag.sql")):
        assert "(Rückweg, sechster Punkt)" in schritte[i] and "dritter Punkt" not in schritte[i], i
    rueckweg = _schritte(_abschnitte()["Rückweg"], r"- ")
    assert "docker compose stop abrechnung" in rueckweg[3] and "002_projekt_und_vertrag_zurueck.sql" in rueckweg[4]
    assert "<voriger-Tag> docker compose up -d --no-deps abrechnung" in rueckweg[5]
    assert "Den Dienst vorher stoppen." in SCHEMA_002.read_text(encoding="utf-8")
    kopf = " ".join(_abschnitte()["Migration 002"].split("\n1. ")[0].split())
    assert "Stufe 2 (Schritt 3)" in kopf and "„Rückweg“ (der vierte bis sechste Punkt)" in kopf
    assert f"Von Schritt {schritt('stop abrechnung') + 1} bis Schritt {schritt('up -d --no-deps') + 1}" in kopf


def test_runbook_lesewege_schritte() -> None:
    """Die Lesewege zu pm-claw und Sales: erst pruefen, ob Sales in derselben Datenbank liegt und die
    Rolle da ist, dann das Skript aus sales-claw einspielen, Rechte pruefen, Stand von pm-claw pruefen,
    Token (vom Betreiber selbst), pm-mcp bauen, neu erzeugen und pruefen, Adresse eintragen, Code, Abbild,
    Container, Probe der Quellen, Rauchprobe. Jeder Schritt mit genau der Kennzeichnung, die zu ihm passt.
    Ohne Bau erzeugte `up` pm-mcp nur aus dem alten Abbild, und ein zu alter Stand von pm-claw reicht das
    Token nicht an den Container weiter: Die Voraussetzung und die Pruefung der Compose-Datei stehen vor
    dem Token."""
    schritte = _schritte(_abschnitte()["Lesewege"], r"\d+\. ")

    def schritt(stelle: str) -> int:
        [i] = [i for i, s in enumerate(schritte) if stelle in s]
        return i

    folge = [("pg_namespace", LIEST), ("pg_roles", LIEST), ("db/abrechnung-bruecke.sql", JA),
             ("has_function_privilege", LIEST), ("<pm-claw-ordner>/docker-compose.yml", LIEST),
             ("laufzeit/pm-token", SELBST), ("docker compose up -d --no-deps pm-mcp", JA), ("`401`", LIEST), ("ABRECHNUNG_PM_URL=", JA),
             ("wie Migration 002, Schritt 1", JA),
             ("`ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose build abrechnung`", JA),
             ("`ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps abrechnung`", JA),
             ("deploy.quellen_probe", LIEST), ("<bekannter-projekt-slug>", LIEST),
             ("Rauchprobe wie Migration 002, Schritt 9", JA)]
    assert [schritt(stelle) for stelle, _ in folge] == list(range(len(schritte)))
    for (_, marke), s in zip(folge, schritte):
        assert marke in s, s[:70]

    datenbank = schritte[schritt("pg_namespace")]
    assert "`abrechnung,<sales-schema>`" in datenbank and "| <psql> -At`" in datenbank
    rolle = schritte[schritt("pg_roles")]
    assert "rolname = 'abrechnung_dienst'" in rolle and "liefert `1`" in rolle

    bruecke = schritte[schritt("db/abrechnung-bruecke.sql")]
    assert ("`git -C <SALES-CHECKOUT> cat-file blob <sales-commit>:db/abrechnung-bruecke.sql | ssh <mini-pc> "
            "'docker exec -i <db-container> psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d <db-name> "
            "-v schema=<sales-schema> -v besitzer=<post-besitzer>'`") in bruecke
    assert "autocrlf" in bruecke and "`COMMIT`" in bruecke and "„abrechnung-bruecke:“" in bruecke
    for meldung in ("Rolle abrechnung_dienst fehlt", "besitzer=<Post-Besitzer> fehlt", "unzulaessige Zeichen",
                    "kein zulaessiger Schemaname", ".leads fehlt", "post_mails fehlt oder ist alt"):
        assert meldung in bruecke, meldung

    rechte = schritte[schritt("has_function_privilege")]
    for teil in ("'abrechnung_dienst'", "'sales_app'", "`t|f`", "<sales-schema>.lead_fuer_abrechnung(uuid)",
                 "<sales-schema>.mails_fuer_abrechnung(uuid, integer)",
                 "has_table_privilege('abrechnung_dienst', '<sales-schema>.leads', 'SELECT')",
                 "information_schema.routine_privileges"):
        assert teil in rechte, teil

    token = schritte[schritt("laufzeit/pm-token")]
    assert "`( umask 077; openssl rand -hex 32 > laufzeit/pm-token )`" in token
    assert "PM_TOKEN_ABRECHNUNG" in token and "<pm-claw-ordner>/.env" in token and "nie ins Repo" in token
    # Endet die `.env` ohne Zeilenende, klebte das Token an der letzten Zeile: erst das Zeilenende, dann das
    # Token, in einem Befehl, der nichts ausgibt.
    assert ("`[ -z \"$(tail -c1 <pm-claw-ordner>/.env)\" ] || echo >> <pm-claw-ordner>/.env; "
            "printf 'PM_TOKEN_ABRECHNUNG=%s\\n' \"$(cat laufzeit/pm-token)\" >> <pm-claw-ordner>/.env`") in token
    # Der Hinweis in der Rechtepruefung nennt nur den zweiten Punkt des Rueckwegs (REVOKE).
    assert "den zweiten Punkt des Rückwegs (`REVOKE`)" in rechte and "ersten und zweiten" not in rechte

    stand = schritte[schritt("<pm-claw-ordner>/docker-compose.yml")]
    assert "`grep -c '^ *PM_TOKEN_ABRECHNUNG:' <pm-claw-ordner>/docker-compose.yml` liefert `1`" in stand
    assert "zu alt" in stand and "anhalten" in stand
    pm_mcp = schritte[schritt("docker compose up -d --no-deps pm-mcp")]
    bau = "`cd <pm-claw-ordner> && docker compose build pm-mcp`"
    up = "`cd <pm-claw-ordner> && docker compose up -d --no-deps pm-mcp`"
    assert bau in pm_mcp and up in pm_mcp and pm_mcp.index(bau) < pm_mcp.index(up) and "smoke.sh" in pm_mcp
    assert "Rückweg dafür" in pm_mcp and "<voriger-pm-claw-stand>" in pm_mcp
    antwortet = schritte[schritt("`401`")]
    assert "http://127.0.0.1:<pm-mcp-port>/mcp" in antwortet
    adresse = schritte[schritt("ABRECHNUNG_PM_URL=")]
    assert "`ABRECHNUNG_PM_URL=http://127.0.0.1:<pm-mcp-port>/mcp`" in adresse
    assert "`ABRECHNUNG_SALES_SCHEMA=<sales-schema>`" in adresse

    probe = schritte[schritt("deploy.quellen_probe")]
    assert "`docker exec abrechnung python -m spaces.abrechnung.deploy.quellen_probe; echo \"Rückgabe $?\"`" in probe
    assert "drei Zeilen mit `ok`" in probe and "`Rückgabe 0`" in probe
    # Die Zeilen, die die Anleitung nennt, gibt es in der Probe so.
    for zeile in ("ok pm-claw digest", "AUS pm-claw nicht eingerichtet", "FEHLER pm-claw digest",
                  "FEHLER sales kontakt lesen", "FEHLER sales mails lesen"):
        assert f"`{zeile}`" in probe, zeile
        wort, name = zeile.split(" ", 1)
        assert (wort, name) in quellen_probe.ZEILEN, zeile
    # Der Fehler bei pm-claw nennt auch Stand und Bau von pm-claw als Ursache, nicht nur das Token.
    pm_fehler = probe[probe.index("`FEHLER pm-claw digest`"):probe.index("`FEHLER sales kontakt lesen`")]
    stand_nr, bau_nr = schritt("<pm-claw-ordner>/docker-compose.yml") + 1, schritt("build pm-mcp") + 1
    assert f"Schritt {stand_nr} und {bau_nr}: Stand zu alt oder nicht neu gebaut" in pm_fehler
    assert "Voraussetzung oben" in pm_fehler
    url_nr, up_nr = schritt("ABRECHNUNG_PM_URL=") + 1, schritt("up -d --no-deps abrechnung") + 1
    assert f"(Schritt {url_nr} oder {up_nr} fehlt)" in probe
    kopf = " ".join(_abschnitte()["Lesewege"].split("\n1. ")[0].split())
    assert "Migration 002" in kopf and "„Rückweg“" in kopf and "Stufe 5" in kopf
    # Voraussetzung: pm-claw auf einem Stand mit der Rolle `abrechnung`, pm-mcp daraus gebaut.
    assert "Voraussetzung für pm-claw" in kopf and "Stand mit der Rolle `abrechnung`" in kopf
    assert "pm-claw `main` nach dem Merge von Teil B" in kopf and "`<voriger-pm-claw-stand>`" in kopf
    assert f"pm-mcp wird aus diesem Stand gebaut (Schritt {bau_nr})" in kopf
    assert f"Schritt {stand_nr} prüft den Stand, bevor ein Token entsteht" in kopf
    # Die Seite von Hand: ein vorhandener Entwurf an ein Projekt, nichts senden oder speichern, bei einem
    # Fehler die Hinweise der Probe der Quellen.
    seite = schritte[schritt("<bekannter-projekt-slug>")]
    assert "von Hand" in seite and "„Vorausgefüllt aus Sales und Aufträge. Bitte prüfen.“" in seite
    assert "„Teilweise vorausgefüllt“" in seite and "Nicht auf „Senden“ klicken und nichts speichern" in seite
    assert f"`FEHLER`-Zeilen aus Schritt {schritt('deploy.quellen_probe') + 1} klären" in seite
    assert "ein Entwurf wird dafür nicht angelegt" in seite
    assert "- `<bekannter-projekt-slug>`:" in _abschnitte()["Lesewege"]
    rueckweg = " ".join(_abschnitte()["Rückweg"].split())
    assert f"den Bau aus Lesewege, Schritt {bau_nr} nimmt" in rueckweg
    # Verweise aus den offenen Punkten zeigen auf die richtigen Schritte.
    offen = " ".join(_abschnitte()["Nicht geprüft, offene Punkte"].split())
    assert f"(Lesewege, Schritt {schritt('`401`') + 1})" in offen
    assert f"Vor Lesewege, Schritt {schritt('laufzeit/pm-token') + 1} muss" in offen


def test_runbook_prueft_die_isolation_der_dienst_rolle_vor_dem_start() -> None:
    """Stellen Rolle oder Datenbank eine strengere Isolation ein, scheitert jedes Anlegen einer Fassung;
    die Probe fragt das als Dienst-Rolle, bevor der Dienst startet."""
    assert speicher_probe._ISOLATION == "show default_transaction_isolation"
    stufe3 = _schritte(_abschnitte()["Stufe 3: Aussteller, Schlüssel und Dienst"], r"\d+\. ")
    probe = next(i for i, s in enumerate(stufe3) if "speicher_probe" in s)
    start = next(i for i, s in enumerate(stufe3) if "up -d --no-deps abrechnung" in s)
    assert probe < start
    for teil in ("`show default_transaction_isolation`", "als Rolle des Dienstes", "`ok isolation read committed`",
                 "REPEATABLE READ", "SERIALIZABLE", "den Dienst nicht starten"):
        assert teil in stufe3[probe], teil


def test_runbook_pflege_ueber_die_seite_erste_preisliste_per_datei() -> None:
    stufe4 = " ".join(_abschnitte()["Stufe 4: Preisliste einspielen"].split())
    assert "Die erste Preisliste kommt per Datei" in stufe4 and "`/pflege`" in stufe4
    for teil in ("Kunden", "Pakete", "nur Menschen", "ersetzt", "ausgeblendet"):
        assert teil in stufe4, teil
    stufe5 = _schritte(_abschnitte()["Stufe 5: Bereich und Einlass"], r"\d+\. ")
    [scharf] = [s for s in stufe5 if "STUFE_ABRECHNUNG=scharf" in s]
    assert "`/pflege`" in scharf
    offen = " ".join(_abschnitte()["Nicht geprüft, offene Punkte"].split())
    assert "`/pflege`" in offen and "default_transaction_isolation" in offen


def test_runbook_rueckweg_ist_eine_liste_mit_ja_an_jedem_punkt() -> None:
    punkte = _schritte(_abschnitte()["Rückweg"], r"- ")
    assert len(punkte) >= 13 and all(p.startswith("- " + JA) for p in punkte), punkte
    # Zuerst die Lesewege (sie kamen zuletzt): pm-claw aus, Rechte in Sales zurueck, Token weg.
    assert "`ABRECHNUNG_PM_URL=`" in punkte[0]
    assert "`ABRECHNUNG_TAG=<laufender-Tag> docker compose up -d --no-deps abrechnung`" in punkte[0]
    assert "REVOKE EXECUTE ON FUNCTION <sales-schema>.lead_fuer_abrechnung(uuid)" in punkte[1]
    assert "<sales-schema>.mails_fuer_abrechnung(uuid, integer) FROM abrechnung_dienst" in punkte[1]
    assert "REVOKE USAGE ON SCHEMA <sales-schema> FROM abrechnung_dienst" in punkte[1]
    assert "PM_TOKEN_ABRECHNUNG" in punkte[2] and "pm-mcp" in punkte[2] and "`rm laufzeit/pm-token`" in punkte[2]
    assert punkte[2].index("pm-mcp") < punkte[2].index("rm laufzeit/pm-token")
    kopf = " ".join(_abschnitte()["Rückweg"].split("\n- ")[0].split())
    assert "Die ersten drei Punkte nehmen nur die Lesewege zurück" in kopf
    assert "die nächsten drei nur die Migration 002" in kopf
    folge = ["`ABRECHNUNG_TAG=<laufender-Tag> docker compose stop abrechnung`",
             "`<psql> < db/rueckweg/002_projekt_und_vertrag_zurueck.sql`",
             "`ABRECHNUNG_TAG=<voriger-Tag> docker compose up -d --no-deps abrechnung`",
             "STUFE_ABRECHNUNG=", "tailscale serve --https=8176 off", "abrechnung", "docker compose down",
             "NOLOGIN PASSWORD NULL", "db/rueckweg/001_abrechnung_zurueck.sql", "~/abrechnung-build"]
    ort = 0
    for stelle in folge:
        treffer = next(i for i in range(ort, len(punkte)) if stelle in punkte[i])
        ort = treffer
    assert any("**alle**" in p and "001_abrechnung_zurueck.sql" in p for p in punkte)
    [zurueck_002] = [p for p in punkte if "002_projekt_und_vertrag_zurueck.sql" in p]
    assert "weigert sich" in zurueck_002 and "Vertrag" in zurueck_002 and "Steuernummer" in zurueck_002
    # Das Fenster fuer diesen Punkt schliesst das erste Angebot an ein Projekt, auch ein verworfener Entwurf.
    assert "verworfener Entwurf" in zurueck_002 and "mit dem ersten Angebot an ein Projekt" in zurueck_002
    # Die Verweise auf Migration 002 zeigen auf die Schritte, die es dort tun.
    m002 = _schritte(_abschnitte()["Migration 002"], r"\d+\. ")
    sicherung = next(i for i, s in enumerate(m002) if "pg_dump" in s) + 1
    stopp = next(i for i, s in enumerate(m002) if "docker compose stop abrechnung" in s) + 1
    assert f"Die Sicherung aus Migration 002, Schritt {sicherung} bleibt" in zurueck_002
    [start] = [p for p in punkte if "`ABRECHNUNG_TAG=<voriger-Tag> docker compose up -d --no-deps abrechnung`" in p]
    assert f"aus Migration 002, Schritt {stopp})" in start
    offen = " ".join(_abschnitte()["Nicht geprüft, offene Punkte"].split())
    assert f"aus Migration 002, Schritt {sicherung} " in offen


def test_runbook_nennt_die_offenen_punkte() -> None:
    text = _abschnitte()["Nicht geprüft, offene Punkte"]
    for teil in ("kein Abbild gebaut", "kein Container gestartet", "PostgreSQL 17", "Supabase", "Passwort",
                 "503", "VIBEMIND_ZUGANG_URL", "ABRECHNUNG_UI_URL", "Reiter", "Migration 002", "pg_dump",
                 "pm-token", "post_mails"):
        assert teil in text, teil
    offen = " ".join(text.split())
    for teil in ("Der Weg lief noch nie gegen pm-mcp und Sales auf dem Mini-PC",
                 "Fehlt `laufzeit/pm-token`, legt Docker", "ein Verzeichnis an", "`richtung`",
                 "nur vom `<post-besitzer>`", "nach Stufe 5",
                 "Private Sales-Kontakte", "unklaren Absender"):
        assert teil in offen, teil


def test_runbook_nennt_nur_dateien_die_es_gibt() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    muster = r"(?<![\w/.-])((?:spaces/\w+/)?(?:db|deploy|tests)/[\w/.-]+\.(?:sql|sh|py|env|md|json))"
    genannt = set(re.findall(muster, text))
    assert FREMDE_DATEIEN <= genannt and not (DIENST / "db" / "abrechnung-bruecke.sql").exists()
    for pfad in genannt - FREMDE_DATEIEN:
        assert ((WURZEL if pfad.startswith("spaces/") else DIENST) / pfad).is_file(), pfad
    for modul in set(re.findall(r"python -m (spaces\.abrechnung[\w.]*)", text)):
        assert (WURZEL / (modul.replace(".", "/") + ".py")).is_file(), modul


def test_runbook_nennt_nur_variablen_die_es_gibt(dienst_compose: dict) -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    bekannt = set(dienst_compose["environment"]) | set(db_abrechnung.werte_lesen(WERTE))
    bekannt |= {"ABRECHNUNG_TAG", "ABRECHNUNG_UID", "ABRECHNUNG_GID"}          # Compose
    bekannt |= {"ABRECHNUNG_ADRESSE"}                                          # einspielen.py, rauchprobe.py
    bekannt |= {"ABRECHNUNG_UI_URL", "VIBEMIND_ANMELDUNG"}                     # liest die App (voice)
    genannt = set(re.findall(r"\b((?:ABRECHNUNG|VIBEMIND)_[A-Z_]*[A-Z])\b", text))
    # Die Einstellungen des Basis-Ladens von sales-claw liest die Abrechnung nie: Sie stehen nur dort, wo sales-claw
    # sie braucht (test_runbook_sales_claw_variablen_nur_bei_sales_claw).
    assert genannt - bekannt - SALES_CLAW_VARIABLEN == set()
    for name in ("ABRECHNUNG_ADRESSE",):
        assert f'"{name}"' in (DIENST / "deploy" / "einspielen.py").read_text(encoding="utf-8")


def test_runbook_ohne_echte_werte() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    assert not re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", text.replace("127.0.0.1", ""))
    assert ".ts.net" not in text and "@" not in text.replace("`@`", "")
    for zahl in re.findall(r"\b\d{4,}\b", text):
        assert (zahl in {"8176", "8173", "2026", "10004", "0600"} or zahl.startswith("001")
                or int(zahl) in AUSSTELLER_MAX.values()), zahl


# --- Migration 003 und Sales-Anbindung -----------------------------------------------------------

def test_runbook_migration_003_jeder_schritt_mit_eigenem_ja() -> None:
    """Jeder nummerierte Schritt des Abschnitts aendert etwas im Betrieb und braucht ein eigenes Ja."""
    schritte = _schritte(_abschnitte()[MIGRATION_003], r"\d+\. ")
    assert len(schritte) >= 10
    for s in schritte:
        assert "eigenes ja des betreibers" in s.lower(), s[:70]
        assert s.split(". ", 1)[1].startswith(JA), s[:70]
        assert SELBST not in s and LIEST not in s, s[:70]


def test_runbook_migration_003_ohne_echte_werte() -> None:
    """Keine Rechnernamen, keine Adressen ausser dem eigenen Rechner, kein Schluessel, keine Kennung."""
    text = _abschnitte()[MIGRATION_003] + _abschnitte()[RUECKWEG_003]
    assert "ts.net" not in text
    assert not re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", text.replace("127.0.0.1", ""))
    assert not re.search(r"[A-Za-z0-9_-]{40,}", text) and "vmk_" not in text
    for platzhalter in ("<TAILNET-NAME>", "<pm-claw-ordner>"):
        assert platzhalter in text, platzhalter
    assert "ABRECHNUNG_SALES_KENNUNG" in WERTE.read_text(encoding="utf-8")


def test_runbook_migration_003_reihenfolge() -> None:
    """pm-claw zuerst, dann Dienst anhalten, Sicherung, 003 mit Rechten, Abbild und Container, Probe, dann
    der Schluessel von Sales, seine Kennung, sales-claw und zuletzt die App."""
    schritte = _schritte(_abschnitte()[MIGRATION_003], r"\d+\. ")

    def schritt(stelle: str) -> int:
        [i] = [i for i, s in enumerate(schritte) if stelle in s]
        return i

    folge = ["`provision.sql`", "git archive --format=tar <commit>", "docker compose stop abrechnung", "pg_dump",
             "db/003_vertrag_weitergabe.sql", "docker compose build abrechnung", "deploy.speicher_probe",
             "Programm-Schlüssel", "`ABRECHNUNG_SALES_KENNUNG=", "ABRECHNUNG_SCHLUESSEL_HOST", "die App"]
    orte = [schritt(stelle) for stelle in folge]
    assert orte == sorted(orte) and len(set(orte)) == len(orte), orte

    pm = schritte[schritt("`provision.sql`")]
    for teil in ("`pm_test`", "`pm`", "Teil D", "Teil F", "<pm-claw-ordner>",
                 "`cd <pm-claw-ordner> && docker compose build pm-mcp`",
                 "`cd <pm-claw-ordner> && docker compose up -d --no-deps pm-mcp`",
                 "`grep -c '^PM_TOKEN_ABRECHNUNG=.\\+' <pm-claw-ordner>/.env` liefert `1`"):
        assert teil in pm, teil
    sicherung = schritte[schritt("pg_dump")]
    for teil in ("--schema=abrechnung", "$(date +%F)", "umask 077", "nie ins Repo"):
        assert teil in sicherung, teil
    einspielen_ = schritte[schritt("db/003_vertrag_weitergabe.sql")]
    assert ("`docker exec -i <db-container> psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d <db-name>`"
            in einspielen_)
    for teil in ("`<psql> < db/003_vertrag_weitergabe.sql`", "`COMMIT`", "„schon eingespielt“",
                 "„zuerst 002 einspielen“", "Stufe 2, Schritt 4", "has_column_privilege", "`t|t|t|f`"):
        assert teil in einspielen_, teil
    bau = schritte[schritt("docker compose build abrechnung")]
    assert "`ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose build abrechnung`" in bau
    assert "`ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps abrechnung`" in bau

    schluessel = schritte[schritt("Programm-Schlüssel")]
    for teil in ("`abrechnung`", "nur einmal", "Modus 400", "sales-ui", "nie in ein Log", "Ticket"):
        assert teil in schluessel, teil
    kennung = schritte[schritt("`ABRECHNUNG_SALES_KENNUNG=")]
    # Die Kennung steht in ./.env neben ABRECHNUNG_UID (Compose ueberdeckt laufzeit/werte.env), und der Schritt
    # ersetzt nur seine eigene Zeile.
    for teil in ("`.env`", "ABRECHNUNG_UID", "laufzeit/werte.env", "sed -i '/^ABRECHNUNG_SALES_KENNUNG=/d' .env",
                 ">> .env", "`grep -c '^ABRECHNUNG_SALES_KENNUNG=.\\+' .env` liefert `1`",
                 "`Sales-Schlüssel: an (Kennung gesetzt)`",
                 "`GET /v1/sales/kontakte/<erfundene-uuid>/angebote`", "`200`", "`{\"angebote\":[]}`",
                 "`GET /v1/ich`", "`403`"):
        assert teil in kennung, teil
    assert "Sales-Schlüssel: %s" in (DIENST / "dienst.py").read_text(encoding="utf-8")
    sales = schritte[schritt("ABRECHNUNG_SCHLUESSEL_HOST")]
    for teil in ("`ABRECHNUNG_URL=https://<TAILNET-NAME>:8176`", "`ABRECHNUNG_SCHLUESSEL_HOST=<pfad>`",
                 "Basis-Laden", "sales-ui", "„Angebote“"):
        assert teil in sales, teil


def test_runbook_env_wird_nie_ueberschrieben() -> None:
    """`./.env` haelt UID, GID und die Kennung von Sales; kein Schritt schreibt sie mit `>` neu, sonst
    loeschte ein wiederholter Schritt eine gesetzte Kennung. Auch nicht ohne Leerzeichen oder mit `./`."""
    text = RUNBOOK.read_text(encoding="utf-8")
    ueberschreibt = re.compile(r"(?<!>)>\s*(?:\./)?\.env\b")
    for beispiel in ("x > .env", "x >.env", "x > ./.env", "x >./.env"):
        assert ueberschreibt.search(beispiel), beispiel
    for beispiel in ("x >> .env", "x >>.env", "x >> ./.env", "echo >> <pm-claw-ordner>/.env"):
        assert not ueberschreibt.search(beispiel), beispiel
    assert not ueberschreibt.search(text)
    [stufe1] = [s for s in _schritte(_abschnitte()["Stufe 1: Prüfen und Code übertragen"], r"\d+\. ")
                if "ABRECHNUNG_UID" in s]
    assert "sed -i '/^ABRECHNUNG_[UG]ID=/d' .env" in stufe1 and ">> .env" in stufe1


def test_runbook_rueckweg_der_migration_003() -> None:
    """Erst sales-ui ohne die beiden Variablen, dann Kennung leeren und Schluessel widerrufen, dann den Dienst
    anhalten, erst danach Rueckweg 003 (das neue Abbild liefert ohne 003 `Gestoert`), dann das vorige Abbild."""
    punkte = _schritte(_abschnitte()[RUECKWEG_003], r"- ")
    assert punkte and all(p.startswith("- " + JA) for p in punkte), punkte
    folge = ["sales-ui", "ABRECHNUNG_SALES_KENNUNG", "docker compose stop abrechnung",
             "`<psql> < db/rueckweg/003_vertrag_weitergabe_zurueck.sql`",
             "`ABRECHNUNG_TAG=<voriger-Tag> docker compose up -d --no-deps abrechnung`", "pm-claw"]
    orte = [next(i for i, p in enumerate(punkte) if stelle in p) for stelle in folge]
    assert orte == sorted(orte) and len(set(orte)) == len(orte), orte
    assert "widerrufen" in punkte[orte[1]]
    zurueck = punkte[orte[3]]
    assert "auch mit Daten" in zurueck and "noch einmal" in zurueck and "`neu: false`" in zurueck
    assert "Spalte bleibt" in punkte[orte[5]]
    kopf = " ".join(_abschnitte()["Rückweg"].split("\n- ")[0].split())
    assert f"„{RUECKWEG_003}“" in kopf


# --- Korrekturrunde 1 (Review Aufgabe 9) ---------------------------------------------------------

SALES_CLAW_VARIABLEN = {"ABRECHNUNG_URL", "ABRECHNUNG_SCHLUESSEL_HOST"}


def test_runbook_sales_claw_variablen_nur_bei_sales_claw(dienst_compose: dict) -> None:
    """Die beiden Einstellungen von sales-claw stehen nur im Schritt, der sales-claw anschliesst, und im Punkt des
    Rueckwegs, der es trennt; nie in der Umgebung der Abrechnung und nie in ihrer Vorlage `werte.beispiel.env`."""
    text = RUNBOOK.read_text(encoding="utf-8")
    [anschluss] = [s for s in _schritte(_abschnitte()[MIGRATION_003], r"\d+\. ") if "Basis-Ladens" in s]
    trennen = _schritte(_abschnitte()[RUECKWEG_003], r"- ")[0]
    werte = WERTE.read_text(encoding="utf-8")
    for name in sorted(SALES_CLAW_VARIABLEN):
        muster = rf"\b{name}\b"
        assert len(re.findall(muster, anschluss)) == 1 and len(re.findall(muster, trennen)) == 1, name
        assert len(re.findall(muster, text)) == 2, name
        assert name not in dienst_compose["environment"] and not re.search(muster, werte), name


def test_runbook_migration_002_rueckweg_mit_003() -> None:
    """Migration 002 spielt 003 mit ein. Scheitert die Probe, nennt Schritt 8 zuerst den Rueckweg von 003 und erst
    dann den von 002 (die Datei 002 verweigert sich sonst), und sagt, was bei `FEHLER schema_003` gilt."""
    schritte = _schritte(_abschnitte()["Migration 002"], r"\d+\. ")
    [probe] = [s for s in schritte if "deploy.speicher_probe" in s]
    assert "`FEHLER schema_003 eingespielt`" in probe
    zuerst = probe.index(f"„{RUECKWEG_003}“")
    assert zuerst < probe.index("die drei Punkte der Migration 002 (vierter bis sechster)")
    assert "verweigert sich" in probe
    nach_003 = probe[probe.index("Bei `FEHLER schema_003 eingespielt`"):]
    assert "entfällt der Rückweg von 003" in nach_003
    # Bricht 003 in Schritt 4 ab, startet der vorige Stand wieder, wie beim Abbruch von 002.
    [einspielen_] = [s for s in schritte if "<psql> < db/002_projekt_und_vertrag.sql" in s]
    nach_003 = einspielen_[einspielen_.index("`<psql> < db/003_vertrag_weitergabe.sql`"):]
    assert "`<voriger-Tag>` wieder starten (Rückweg, sechster Punkt)" in nach_003
    # Der Kopf sagt, wann der Nachholer startet, dass eine offene Weitergabe harmlos ist und dass der Rueckstand
    # mit je einem Telegram nachgemeldet wird.
    kopf = " ".join(_abschnitte()["Migration 002"].split("\n1. ")[0].split())
    for teil in ("`ABRECHNUNG_PM_URL`", "Nachholer", "offen", "harmlos", "Telegram", "Schritt 1"):
        assert teil in kopf, teil
    assert "kommen erst mit" not in kopf
    m003_kopf = " ".join(_abschnitte()[MIGRATION_003].split("\n1. ")[0].split())
    assert "lässt Schritt 2 bis 7 aus" in m003_kopf and "Telegram" in m003_kopf


def test_runbook_rueckweg_003_auch_nach_migration_002() -> None:
    """Der Rueckweg von 003 gilt auch, wenn 003 mit Migration 002 kam: Nie erreichte Punkte entfallen, und
    `<voriger-Tag>` und die Sicherung kommen dann aus Migration 002."""
    abschnitt = _abschnitte()[RUECKWEG_003]
    kopf = " ".join(abschnitt.split("\n- ")[0].split())
    assert "nie erreicht" in kopf and "entfällt" in kopf
    m002 = _schritte(_abschnitte()["Migration 002"], r"\d+\. ")
    stopp = next(i for i, s in enumerate(m002) if "docker compose stop abrechnung" in s) + 1
    sicherung = next(i for i, s in enumerate(m002) if "pg_dump" in s) + 1
    m003 = _schritte(_abschnitte()[MIGRATION_003], r"\d+\. ")
    stopp_003 = next(i for i, s in enumerate(m003) if "docker compose stop abrechnung" in s) + 1
    sicherung_003 = next(i for i, s in enumerate(m003) if "pg_dump" in s) + 1
    punkte = _schritte(abschnitt, r"- ")
    [start] = [p for p in punkte if "`ABRECHNUNG_TAG=<voriger-Tag> docker compose up -d --no-deps abrechnung`" in p]
    assert f"„{MIGRATION_003}“, Schritt {stopp_003}" in start and f"Migration 002, Schritt {stopp}" in start
    [zurueck] = [p for p in punkte if "003_vertrag_weitergabe_zurueck.sql" in p]
    assert f"„{MIGRATION_003}“, Schritt {sicherung_003}" in zurueck and f"Migration 002, Schritt {sicherung}" in zurueck


def test_runbook_schluessel_ohne_echo() -> None:
    """Der Klartext des Sales-Schluessels kommt ohne Echo in eine Variable (`read -rs`), von dort per Builtin in die
    Datei und wird danach geloescht: Er steht weder im Scrollback noch auf einer Kommandozeile."""
    [schluessel] = [s for s in _schritte(_abschnitte()[MIGRATION_003], r"\d+\. ") if "Programm-Schlüssel" in s]
    for teil in ("`sudo -v`", "read -rs schluessel", "printf '%s' \"$schluessel\" | sudo sh -c 'umask 377; cat > <pfad>'",
                 "sudo chown <sales-ui-uid> <pfad>", "unset schluessel", "Scrollback"):
        assert teil in schluessel, teil
    assert "Strg-D" not in schluessel and "einfügen und mit" not in schluessel


# --- Migration 004 -------------------------------------------------------------------------------

MIGRATION_004 = "Migration 004"
SCHEMA_004 = DIENST / "db" / "004_aussteller_abbild.sql"
PROBE_004 = ("`( printf 'BEGIN;\\n'; cat db/004_aussteller_abbild.sql db/verify_004.sql"
             " db/rueckweg/004_aussteller_abbild_zurueck.sql | tr -d '\\r' | grep -v -x -e 'BEGIN;' -e 'COMMIT;'"
             " -e 'ROLLBACK;'; printf 'ROLLBACK;\\n' ) | <psql>`")


def test_runbook_migration_004_schritte() -> None:
    """Code, Dienst anhalten, Sicherung, Probe in einer Transaktion, Einspielen, Pruefung, Dienst starten, je mit
    eigenem Ja. Angehalten wird wie bei 002 und 003 vor der Sicherung: Dann schreibt danach niemand mehr."""
    schritte = _schritte(_abschnitte()[MIGRATION_004], r"\d+\. ")

    def schritt(stelle: str) -> int:
        [i] = [i for i, s in enumerate(schritte) if stelle in s]
        return i

    folge = ["wie Migration 002, Schritt 1", "`ABRECHNUNG_TAG=<voriger-Tag> docker compose stop abrechnung`", "pg_dump",
             PROBE_004, "`<psql> < db/004_aussteller_abbild.sql`", "`<psql> < db/verify_004.sql`",
             "`ABRECHNUNG_TAG=<voriger-Tag> docker compose up -d --no-deps abrechnung`"]
    starten = folge.pop()
    assert [schritt(stelle) for stelle in folge] == list(range(len(schritte) - 1))
    assert starten in schritte[-1]
    for s in schritte:
        assert s.split(". ", 1)[1].startswith(JA), s[:70]

    stopp = schritte[1]
    assert "`docker ps --filter 'name=^abrechnung$' --format '{{.Image}}'`" in stopp
    sicherung = schritte[2]
    for teil in ("--schema=abrechnung", "$(date +%F)", "umask 077", "> laufzeit/", "`Rückgabe 0`", "nie ins Repo"):
        assert teil in sicherung, teil
    probe = schritte[3]
    for teil in ("in **einer** Transaktion", "`verify_004 ok`", "letzte Zeile `ROLLBACK`", "nichts einspielen",
                 "fünf Sekunden"):
        assert teil in probe, teil
    einspielen_ = schritte[4]
    for teil in ("letzte Zeile `COMMIT`", "„schon eingespielt“", "„zuerst 003 einspielen“"):
        assert teil in einspielen_, teil
    sql = SCHEMA_004.read_text(encoding="utf-8")
    assert "schon eingespielt" in sql and "zuerst 003 einspielen" in sql and "Den Dienst vorher stoppen." in sql
    assert "`verify_004 ok`" in schritte[5] and "Rückweg" in schritte[5]
    # Bricht einer der Schritte dazwischen ab, laeuft der vorige Stand wieder an.
    for s in schritte[2:5]:
        assert "(Schritt 7)" in s, s[:70]
    kopf = " ".join(_abschnitte()[MIGRATION_004].split("\n1. ")[0].split())
    assert "Von Schritt 2 bis Schritt 7 ist die Abrechnung nicht erreichbar" in kopf
    assert "003" in kopf and "Der vorige Stand des Dienstes läuft mit 004 weiter" in kopf


def test_runbook_probe_004_fuegt_die_dateien_richtig_zusammen() -> None:
    """Der Befehl laesst genau die Zeilen weg, die auch der Test gegen Postgres weglaesst
    (`test_004_probe_in_einer_transaktion`), in derselben Reihenfolge der Dateien."""
    dateien = re.findall(r"db/[\w/]+\.sql", PROBE_004)
    assert dateien == ["db/004_aussteller_abbild.sql", "db/verify_004.sql",
                       "db/rueckweg/004_aussteller_abbild_zurueck.sql"]
    rein = [z for d in dateien for z in (DIENST / d).read_text(encoding="utf-8").splitlines()
            if z not in re.findall(r"-e '(\w+;)'", PROBE_004)]
    assert not [z for z in rein if re.match(r"\s*(commit|rollback(?! to savepoint))\b", z, flags=re.I)]


def test_runbook_rueckweg_der_migration_004() -> None:
    """Erst den Dienst anhalten (der neue Stand liest die Spalten), dann 004 zuruecknehmen, dann der vorige
    Stand. Weigert sich die Datei, bleibt 004 einfach stehen. Der Rueckweg von 004 kommt vor dem von 003 und
    002."""
    abschnitte = _abschnitte()
    punkte = _schritte(abschnitte[MIGRATION_004].split("Rückweg, jeder Punkt")[1], r"- ")
    assert len(punkte) == 3 and all(p.startswith("- " + JA) for p in punkte), punkte
    assert "`ABRECHNUNG_TAG=<laufender-Tag> docker compose stop abrechnung`" in punkte[0]
    assert "`<psql> < db/rueckweg/004_aussteller_abbild_zurueck.sql`" in punkte[1]
    assert "weigert sich" in punkte[1] and "bleibt 004 eingespielt" in punkte[1]
    assert "Sicherung aus Schritt 3 bleibt" in punkte[1]
    assert "keine Druckansicht eines gesendeten Angebots weitergeben" in punkte[1]
    assert "`ABRECHNUNG_TAG=<voriger-Tag> docker compose up -d --no-deps abrechnung`" in punkte[2]
    for name in (RUECKWEG_003, "Rückweg"):
        kopf = " ".join(abschnitte[name].split("\n- ")[0].split())
        assert f"„{MIGRATION_004}“" in kopf, name
    zurueck_002 = (DIENST / "db" / "rueckweg" / "002_projekt_und_vertrag_zurueck.sql").read_text(encoding="utf-8")
    assert "zuerst den Rueckweg 004 einspielen" in zurueck_002


def test_runbook_aussteller_erst_der_zugangsdienst_dann_die_abrechnung() -> None:
    """Der neue Stand liest die Firmendaten beim Zugangsdienst. Die Reihenfolge und wer eigene Firmendaten braucht,
    steht vor den Schritten von Stufe 3; jeder Weg auf den neuen Stand verweist darauf."""
    abschnitte = _abschnitte()
    stufe3 = " ".join(abschnitte["Stufe 3: Aussteller, Schlüssel und Dienst"].split("\n1. ")[0].split())
    assert (f"`GET {FIRMENDATEN_WEG}`" in stufe3 and "Jede andere Marke braucht eigene Firmendaten" in stufe3
            and "409" in stufe3 and "503" in stufe3)
    folge = ["zuerst den Zugangsdienst", "Firmendaten der anderen Marken eintragen",
             "diesen Stand der Abrechnung starten"]
    assert [stufe3.index(teil) for teil in folge] == sorted(stufe3.index(teil) for teil in folge)
    zugang = (SPACES / "zugang" / "deploy" / "ausrollen.md").read_text(encoding="utf-8")
    assert "„Ergänzung 004: Firmendaten“" in stufe3 and "\n## Ergänzung 004: Firmendaten\n" in zugang
    for name in ("Migration 002", MIGRATION_003, MIGRATION_004):
        assert "was Stufe 3 oben zum Aussteller sagt" in " ".join(abschnitte[name].split()), name


def test_runbook_004_gehoert_zu_jedem_weg_auf_den_neuen_stand() -> None:
    """Das Abbild dieses Stands braucht 004: Ein neues Ausrollen und die Migrationen 002 und 003 spielen es mit
    ein, je nach 003."""
    abschnitte = _abschnitte()
    for name in ("Stufe 2: Datenbank", "Migration 002", MIGRATION_003):
        [s] = [s for s in _schritte(abschnitte[name], r"\d+\. ") if "`<psql> < db/004_aussteller_abbild.sql`" in s]
        assert s.index("`<psql> < db/003_vertrag_weitergabe.sql`") < s.index("`<psql> < db/004_aussteller_abbild.sql`")
        assert JA in s
        if name != "Stufe 2: Datenbank":     # hier steht der Dienst: Bricht 004 ab, laeuft der vorige Stand wieder an
            abbruch = " ".join(s.split("`<psql> < db/004_aussteller_abbild.sql`")[1].split())
            assert "anhalten, klären und den Dienst mit `<voriger-Tag>` wieder starten" in abbruch, name
    stufe2 = " ".join(abschnitte["Stufe 2: Datenbank"].split())
    assert "Mit 004 kommt dazu" in stufe2 and "nur beim Senden" in stufe2
    assert "Migration 004 lief nur in den Tests" in " ".join(abschnitte["Nicht geprüft, offene Punkte"].split())
