"""Statische Tests der Ausroll-Dateien des Portfolios (kein Docker, kein Netz).

Muster: spaces/abrechnung/tests/test_deploy.py. Geprueft wird der Text der Dateien: Compose bindet nur am
eigenen Rechner und reicht Geheimnisse nur als Dateien, das Abbild laeuft nicht als root und enthaelt nur, was
der Dienst braucht, nichts Privates steht im Ordner, im Repo steht keine Zahl fuer den Port des Dienstes, die
Anleitung haelt ihre Regeln ein.

Anders als bei der Abrechnung: kein Dienst-Schluessel, keine Preisliste, kein Aussteller, kein `melden`. Der
Dienst startet nur auf `scharf`; der Port kommt aus `PORTFOLIO_PORT` (Wert aus `vibemind.config.json`).
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from spaces.portfolio import dienst as dienst_modul
from spaces.portfolio.deploy import db_portfolio, speicher_probe
from spaces.portfolio.deploy import rauchprobe as rauch

DIENST = Path(__file__).resolve().parents[1]
SPACES = DIENST.parent
WURZEL = SPACES.parent
COMPOSE = DIENST / "docker-compose.yml"
DOCKERFILE = DIENST / "Dockerfile"
DOCKERIGNORE = DIENST / "Dockerfile.dockerignore"
RUNBOOK = DIENST / "deploy" / "ausrollen.md"
SCHEMA = DIENST / "db" / "001_portfolio.sql"
SKRIPT = DIENST / "deploy" / "db_portfolio.sh"
WERTE = DIENST / "deploy" / "werte.beispiel.env"
UID = 10005

JA = "**Eigenes Ja des Betreibers:**"
SELBST = "**Diesen Schritt führt der Betreiber selbst aus:**"
LIEST = "Dieser Schritt liest nur und ändert nichts."
GEHEIM = {"PORTFOLIO_DSN_FILE": "/run/secrets/portfolio-dsn",
          "PORTFOLIO_ABO_SCHLUESSEL_FILE": "/run/secrets/portfolio-abo-schluessel"}
# Von aussen nach spaces/portfolio: nur das Paket, der Einlass (mit vertrauen.py, das er laedt) und das
# gemeinsame Chatfenster.
VON_AUSSEN = ["spaces/__init__.py", "spaces/coding/seite/vm-chat.js", "spaces/zugang/__init__.py",
              "spaces/zugang/einlass.py", "spaces/zugang/vertrauen.py"]


@pytest.fixture(scope="module")
def dienst_compose() -> dict:
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    assert compose["name"] == "portfolio" and list(compose["services"]) == ["portfolio"]
    assert not {"networks", "volumes", "secrets"} & set(compose)
    return compose["services"]["portfolio"]


def _ohne_kommentar(text: str) -> list[str]:
    return [z for z in text.splitlines() if z.strip() and not z.lstrip().startswith("#")]


# --- Compose -------------------------------------------------------------------------------------

def test_compose_nur_am_eigenen_rechner_im_host_netz(dienst_compose: dict) -> None:
    assert dienst_compose["network_mode"] == "host"
    assert "ports" not in dienst_compose and "networks" not in dienst_compose and "expose" not in dienst_compose
    assert dienst_compose["environment"]["PORTFOLIO_HOST"] == "127.0.0.1"
    assert dienst_compose["container_name"] == "portfolio"


def test_compose_port_nur_aus_der_pflicht_variable(dienst_compose: dict) -> None:
    """Keine Zahl: Compose bricht ab, wenn PORTFOLIO_PORT fehlt, und reicht ihn an Abbild und Dienst."""
    pflicht = r"\$\{PORTFOLIO_PORT:\?[^}]+\}"
    assert re.fullmatch(pflicht, dienst_compose["environment"]["PORTFOLIO_PORT"])
    assert re.fullmatch(pflicht, dienst_compose["build"]["args"]["PORTFOLIO_PORT"])
    assert "vibemind.config.json" in dienst_compose["environment"]["PORTFOLIO_PORT"]


def test_compose_geheimnisse_nur_als_datei(dienst_compose: dict) -> None:
    umgebung = dienst_compose["environment"]
    for name, wert in umgebung.items():
        if re.search(r"DSN|SCHLUESSEL|PASSWORT|KEY|TOKEN|SECRET", name):
            assert name.endswith("_FILE") and str(wert).startswith("/run/secrets/"), name
    assert {u: w for u, w in umgebung.items() if u.endswith("_FILE")} == GEHEIM
    ziele = {}
    for eintrag in dienst_compose["volumes"]:
        quelle, ziel, modus = eintrag.split(":")
        assert quelle.startswith("./laufzeit/") and modus == "ro", eintrag
        ziele[ziel] = quelle
    assert ziele == {GEHEIM["PORTFOLIO_DSN_FILE"]: "./laufzeit/dsn",
                     GEHEIM["PORTFOLIO_ABO_SCHLUESSEL_FILE"]: "./laufzeit/abo-schluessel"}
    assert dienst_compose["env_file"] == ["./laufzeit/werte.env"]
    assert umgebung["TZ"] == "Europe/Berlin"


def test_compose_eng_gefasst(dienst_compose: dict) -> None:
    assert dienst_compose["mem_limit"] == "256m" and dienst_compose["read_only"] is True
    assert dienst_compose["restart"] == "unless-stopped" and dienst_compose["init"] is True
    assert dienst_compose["cap_drop"] == ["ALL"] and "no-new-privileges:true" in dienst_compose["security_opt"]
    assert "privileged" not in dienst_compose and "pid" not in dienst_compose and "cap_add" not in dienst_compose
    assert dienst_compose["user"] == "${PORTFOLIO_UID:-1000}:${PORTFOLIO_GID:-1000}"
    assert re.fullmatch(r"portfolio/dienst:\$\{PORTFOLIO_TAG:\?[^}]+\}", dienst_compose["image"])
    assert {k: v for k, v in dienst_compose["build"].items() if k != "args"} == {
        "context": "../..", "dockerfile": "spaces/portfolio/Dockerfile"}
    assert list(dienst_compose["build"]["args"]) == ["PORTFOLIO_PORT"]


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
    assert "USER portfolio" in zeilen
    assert zeilen.index("USER portfolio") > max(i for i, z in enumerate(zeilen) if z.startswith(("COPY", "RUN")))
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert f"--uid {UID}" in text and f"--gid {UID}" in text
    assert 'CMD ["python", "-m", "spaces.portfolio.dienst"]' in zeilen
    assert "PORTFOLIO_HOST=127.0.0.1" in text and "0.0.0.0" not in text
    assert any(z.startswith("HEALTHCHECK") for z in zeilen)


def test_abbild_nimmt_den_port_aus_der_variable() -> None:
    """EXPOSE und Healthcheck ohne Zahl: EXPOSE aus dem Build-Argument (Docker setzt Variablen in EXPOSE ein), der
    Healthcheck liest PORTFOLIO_PORT erst zur Laufzeit. Ohne Argument bricht der Bau vor dem ersten COPY ab."""
    text = DOCKERFILE.read_text(encoding="utf-8")
    zeilen = _ohne_kommentar(text)
    assert "ARG PORTFOLIO_PORT" in zeilen
    assert "EXPOSE ${PORTFOLIO_PORT}" in zeilen
    assert zeilen.index("ARG PORTFOLIO_PORT") < zeilen.index("EXPOSE ${PORTFOLIO_PORT}")
    assert re.search(r"^\s+PORTFOLIO_PORT=\$\{PORTFOLIO_PORT\}", text, flags=re.M), "ENV aus dem Argument"
    pruefung = next(i for i, z in enumerate(zeilen) if z.startswith("RUN") and "PORTFOLIO_PORT" in z)
    assert pruefung < min(i for i, z in enumerate(zeilen) if z.startswith("COPY"))
    assert "exit 1" in zeilen[pruefung]
    gesund = " ".join(zeilen[next(i for i, z in enumerate(zeilen) if z.startswith("HEALTHCHECK")):][:2])
    assert "os.environ['PORTFOLIO_PORT']" in gesund and "/gesund" in gesund and "127.0.0.1:" in gesund
    # Ausser der UID steht keine Zahl mit vier oder mehr Stellen in den Anweisungen (kein Port).
    assert {z for z in re.findall(r"\b\d{4,}\b", "\n".join(zeilen))} == {str(UID)}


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


def test_abbild_nimmt_von_aussen_nur_einlass_und_chatfenster() -> None:
    quellen = _copy_quellen()
    assert sorted(q for q in quellen if not q.startswith("spaces/portfolio/")) == VON_AUSSEN


def test_abbild_ohne_tests_beispiel_und_laufzeit() -> None:
    quellen = _copy_quellen()
    assert not any("tests" in q or "beispiel" in q or "laufzeit" in q or "*" in q or "db_portfolio" in q
                   or "vorschau" in q for q in quellen), quellen
    assert "spaces/portfolio/web/" in quellen and "spaces/portfolio/verwalten.py" in quellen
    for probe in ("speicher_probe.py", "rauchprobe.py", "__init__.py"):
        assert f"spaces/portfolio/deploy/{probe}" in quellen, probe


def test_chatfenster_liegt_im_abbild_wo_der_dienst_es_sucht() -> None:
    """dienst.VM_CHAT ist `<Wurzel>/spaces/coding/seite/vm-chat.js`; im Abbild ist die Wurzel /app."""
    assert dienst_modul.VM_CHAT == WURZEL / "spaces" / "coding" / "seite" / "vm-chat.js"
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert "COPY spaces/coding/seite/vm-chat.js /app/spaces/coding/seite/vm-chat.js" in text
    assert "WORKDIR /app" in text and "PYTHONPATH=/app" in text


def _importe(pfad: Path) -> set[str]:
    """Die Module unter spaces.portfolio und spaces.zugang, die eine Datei importiert (auch in Funktionen)."""
    text = pfad.read_text(encoding="utf-8")
    module: set[str] = set()
    for paket, rest in re.findall(r"^\s*from (spaces\.(?:portfolio|zugang)(?:\.\w+)*) import ([^\n(]+(?:\([^)]*\))?)",
                                  text, flags=re.M):
        namen = [n.strip().split(" as ")[0] for n in rest.strip("()\n ").replace("\n", " ").split(",") if n.strip()]
        for name in namen:
            kandidat = WURZEL / (paket.replace(".", "/") + f"/{name}.py")
            module.add(f"{paket}.{name}" if kandidat.is_file() else paket)
    return module


def test_abbild_enthaelt_jedes_modul_das_der_dienst_und_die_proben_laden() -> None:
    quellen = set(_copy_quellen())
    offen = ["spaces.portfolio.dienst", "spaces.portfolio.verwalten", "spaces.portfolio.deploy.speicher_probe",
             "spaces.portfolio.deploy.rauchprobe"]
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
    assert "spaces.portfolio.beispiel" not in gesehen and "spaces.portfolio.pg_speicher" in gesehen


def test_abbild_enthaelt_nur_module_die_jemand_laedt() -> None:
    """Umgekehrt: Jede kopierte Python-Datei des Portfolios ist Paket, Dienst, Befehl oder Probe, oder wird
    von einem davon geladen."""
    for quelle in _copy_quellen():
        if quelle.startswith("spaces/portfolio/") and quelle.endswith(".py"):
            assert (WURZEL / quelle).is_file(), quelle
    seiten = {name for name in dienst_modul.SEITEN}
    assert {p.name for p in (DIENST / "web").iterdir() if p.is_file()} == seiten


def test_dockerignore_laesst_nur_durch_was_das_abbild_braucht() -> None:
    zeilen = _ohne_kommentar(DOCKERIGNORE.read_text(encoding="utf-8"))
    assert zeilen[0] == "*"
    erlaubt = [z[1:] for z in zeilen if z.startswith("!")]
    assert all(e.startswith("spaces/") for e in erlaubt)
    assert not any("laufzeit" in e or "tests" in e or "beispiel" in e or e.endswith(".env") for e in erlaubt)
    assert "spaces/portfolio/laufzeit/" in zeilen
    for pfad in _copy_quellen():
        if pfad == "spaces/portfolio/web/":
            assert "spaces/portfolio/web/*" in erlaubt
        else:
            assert pfad in erlaubt, pfad
    kopiert = (set(_copy_quellen()) - {"spaces/portfolio/web/"}) | {"spaces/portfolio/web/*"}
    assert set(erlaubt) == kopiert


def test_abhaengigkeiten_fest_gepinnt() -> None:
    zeilen = _ohne_kommentar((DIENST / "requirements.txt").read_text(encoding="utf-8"))
    assert all(re.fullmatch(r"[A-Za-z0-9_.\[\]-]+==[0-9][0-9.]*", z) for z in zeilen), zeilen
    namen = {z.split("==")[0].split("[")[0].lower() for z in zeilen}
    assert {"fastapi", "uvicorn", "httpx", "psycopg", "psycopg-pool", "tzdata"} <= namen
    abrechnung = _ohne_kommentar((SPACES / "abrechnung" / "requirements.txt").read_text(encoding="utf-8"))
    assert sorted(zeilen) == sorted(abrechnung), "dieselben Pins wie die Abrechnung"


def test_gitignore_haelt_laufzeit_und_compose_env_fern() -> None:
    assert {"laufzeit/", ".env"} <= set((DIENST / ".gitignore").read_text(encoding="utf-8").split())


# --- Beispiel-Werte ------------------------------------------------------------------------------

def test_werte_beispiel_nennt_alle_werte_mit_platzhaltern(dienst_compose: dict) -> None:
    werte = db_portfolio.werte_lesen(WERTE)
    assert set(werte) == {"VIBEMIND_ZUGANG_ORGANISATION", "VIBEMIND_ZUGANG_URL", "VIBEMIND_ZUGANG_STUFE_PORTFOLIO",
                          "VIBEMIND_ZUGANG_UEBER", "PORTFOLIO_ABO_URL", "PORTFOLIO_ABO_MODELL", *db_portfolio.DB_WERTE}
    assert werte.pop("VIBEMIND_ZUGANG_STUFE_PORTFOLIO") == "aus"
    for leer in ("VIBEMIND_ZUGANG_URL", "VIBEMIND_ZUGANG_UEBER", "PORTFOLIO_ABO_URL", "PORTFOLIO_ABO_MODELL"):
        assert werte.pop(leer) == "", leer
    assert all(re.fullmatch(r"<[A-Z-]+>", w) for w in werte.values()), werte
    # Was der Dienst liest, setzt Compose, die Werte-Datei oder die Vorgabe im Code. PORTFOLIO_ABO_SCHLUESSEL
    # ist nur der Name, unter dem einstellungen.py den Inhalt der Datei an abo.py weiterreicht.
    gelesen = set(re.findall(r'"((?:PORTFOLIO|VIBEMIND)_[A-Z_]*[A-Z])"', (DIENST / "einstellungen.py").read_text(
        encoding="utf-8")))
    gelesen -= {"PORTFOLIO_ABO_SCHLUESSEL", "VIBEMIND_ZUGANG_STUFE"}
    gelesen |= {"VIBEMIND_ZUGANG_URL", "VIBEMIND_ZUGANG_ORGANISATION", "VIBEMIND_ZUGANG_STUFE_PORTFOLIO"}
    assert "PORTFOLIO_PORT" in gelesen and "PORTFOLIO_ABO_URL" in gelesen
    assert gelesen - set(dienst_compose["environment"]) - set(db_portfolio.werte_lesen(WERTE)) == set()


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


def test_keine_zahl_fuer_den_port_in_den_ausroll_dateien() -> None:
    """Der Port steht nur in vibemind.config.json (Eintrag `portfolio`), nicht im oeffentlichen Repo."""
    for pfad in (COMPOSE, DOCKERFILE, DOCKERIGNORE, WERTE, RUNBOOK, DIENST / "deploy" / "rauchprobe.py",
                 DIENST / "deploy" / "speicher_probe.py"):
        text = pfad.read_text(encoding="utf-8")
        for zahl in re.findall(r"(?<![\w.])\d{4,5}(?![\w.])", text):
            erlaubt = (zahl == str(UID) and pfad == DOCKERFILE or zahl.startswith("001")
                       or zahl == "0600"                                  # Dateimodus der Geheimnisse
                       or zahl == "1000" and pfad == COMPOSE              # Vorgabe fuer UID/GID wie bei abrechnung
                       or zahl == "65535" and pfad.suffix == ".py")      # die Grenze jedes Ports, kein Port
            assert erlaubt, (pfad.name, zahl)
        assert not re.search(r"127\.0\.0\.1:\d", text), pfad.name


# --- Skript und Zeilenenden ----------------------------------------------------------------------

def test_skript_ohne_crlf_und_ohne_ausgabe_des_passworts() -> None:
    roh = SKRIPT.read_bytes()
    assert roh.startswith(b"#!/usr/bin/env bash\n") and b"\r" not in roh
    code = [z for z in roh.decode("utf-8").splitlines() if not z.lstrip().startswith("#")]
    text = "\n".join(code)
    assert "set -euo pipefail" in text and "umask 077" in text and "unset passwort" in text
    assert not re.search(r"\bset\s+-[a-z]*x", text)
    erlaubt = re.compile(r"""printf '%s\\n' "\$passwort" \| python3 deploy/db_portfolio\.py (?:sql|dsn-schreiben)\b""")
    for zeile in code:
        if "$passwort" in zeile or "${passwort" in zeile:
            assert erlaubt.search(zeile) and not re.search(r"\becho\b|\btee\b|>&|<<", zeile), zeile
    assert not re.search(r"\$\{?[1-9@*]", text), "keine Argumente aus der Kommandozeile"
    assert "-U supabase_admin" in text and "> /dev/null" in text
    for name in db_portfolio.DB_WERTE:
        assert f"deploy/db_portfolio.py wert {name}" in text, name


def test_skripte_sind_kopien_der_abrechnung_mit_den_neuen_namen() -> None:
    """Gewollt kein gemeinsames Modul: Die Kopie weicht nur in den Namen ab."""
    def ohne_namen(text: str) -> str:
        for alt, neu in (("ABRECHNUNG_", "X_"), ("PORTFOLIO_", "X_"), ("abrechnung_dienst", "x_dienst"),
                         ("portfolio_dienst", "x_dienst"), ("db_abrechnung", "db_x"), ("db_portfolio", "db_x"),
                         ("001_abrechnung", "001_x"), ("001_portfolio", "001_x"), ("AbrechnungsFehler", "XFehler"),
                         ("PortfolioFehler", "XFehler"), ("spaces/abrechnung", "spaces/x"),
                         ("spaces/portfolio", "spaces/x")):
            text = text.replace(alt, neu)
        return "\n".join(z for z in text.splitlines() if not z.lstrip().startswith("#"))

    vorlage = SPACES / "abrechnung" / "deploy"
    assert ohne_namen(SKRIPT.read_text(encoding="utf-8")) == ohne_namen(
        (vorlage / "db_abrechnung.sh").read_text(encoding="utf-8"))
    code = (DIENST / "deploy" / "db_portfolio.py").read_text(encoding="utf-8")
    assert "spaces/abrechnung/deploy/db_abrechnung.py" in code.split('"""')[1]
    rumpf = code.split('"""', 2)[2]
    assert ohne_namen(rumpf) == ohne_namen((vorlage / "db_abrechnung.py").read_text(encoding="utf-8").split('"""', 2)[2])
    assert db_portfolio.ROLLE == "portfolio_dienst"
    assert f"CREATE ROLE {db_portfolio.ROLLE} NOLOGIN" in SCHEMA.read_text(encoding="utf-8")


def test_jede_datei_kommt_mit_lf_auf_dem_linux_rechner_an() -> None:
    """`git archive` wandelt nach den Attributen um: Jede Datei des Ordners muss auf LF gepinnt sein."""
    dateien = [p for p in sorted(DIENST.rglob("*"))
               if p.is_file() and "__pycache__" not in p.parts and "laufzeit" not in p.parts]
    try:
        aus = subprocess.run(["git", "check-attr", "eol", "--", *[str(p.relative_to(WURZEL)) for p in dateien]],
                             cwd=WURZEL, capture_output=True, text=True, timeout=30, check=True).stdout
        im_index = subprocess.run(["git", "ls-files", "--eol", "--", DIENST.relative_to(WURZEL).as_posix()],
                                  cwd=WURZEL, capture_output=True, text=True, timeout=30, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        pytest.skip("git nicht verfuegbar")
    # Ausgeliefert wird der Stand im Index: Er darf kein CR tragen. Ein Arbeitsbaum mit CRLF (Windows-Checkout)
    # aendert daran nichts; neue, noch nicht erfasste Dateien werden direkt geprueft.
    index = {z.split("\t", 1)[1]: z.split()[0] for z in im_index.splitlines() if "\t" in z}
    assert sorted(n for n, eol in index.items() if eol not in ("i/lf", "i/none")) == []
    neue = [p for p in dateien if p.relative_to(WURZEL).as_posix() not in index]
    assert [p.name for p in neue if b"\r" in p.read_bytes()] == []
    zeilen = [z for z in aus.splitlines() if z.strip()]
    assert len(zeilen) == len(dateien)
    assert [z for z in zeilen if not z.endswith(": eol: lf")] == []


# --- Anleitung -----------------------------------------------------------------------------------

STUFEN = ["Stufe 1: Prüfen und Code übertragen", "Stufe 2: Datenbank", "Stufe 3: Schlüssel und Dienst",
          "Stufe 4: Weg zum Agenten", "Stufe 5: Bereich, Einlass und erste Geschäftsführung", "Rückweg",
          "Nicht geprüft, offene Punkte"]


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


def _stufe(name: str) -> list[str]:
    return _schritte(_abschnitte()[name], r"\d+\. ")


def test_runbook_stufen_in_der_richtigen_reihenfolge() -> None:
    assert list(_abschnitte())[1:] == STUFEN
    kopf = _abschnitte()[""]
    assert "002_Koordination_Live.md" in kopf and "WORKBOARD.md" in kopf and "öffentlich" in kopf
    assert "Port aus `vibemind.config.json`, Eintrag `portfolio`" in kopf


def test_runbook_jeder_schritt_traegt_genau_eine_kennzeichnung() -> None:
    anzahl = 0
    for name, text in _abschnitte().items():
        if not name.startswith("Stufe"):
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


def test_runbook_lese_schritte_aendern_wirklich_nichts() -> None:
    aendert = re.compile(r"docker compose (?:up|build|run|down)|docker run|tailscale serve --|<psql> <|"
                         r"db_portfolio\.sh|\brm \b|\bcp \b|\btouch \b|>\s*laufzeit/|\bINSERT INTO\b|\bUPDATE \w|"
                         r"\bDELETE FROM\b|\bALTER \w|\bDROP \w|\bCREATE \w|speicher_probe|verwalten|socat|"
                         r"--mit-anmeldung")
    for name, text in _abschnitte().items():
        for schritt in _schritte(text, r"\d+\. "):
            if LIEST in schritt:
                assert not aendert.search(schritt), (name, schritt[:70])


def test_runbook_schluessel_bleibt_beim_betreiber() -> None:
    """Zwei Schritte gibt niemand aus der Hand: den Schluessel des Abos ablegen und die Rauchprobe mit der eigenen
    Anmeldung. Beide Werte kommen ueber stdin, nie als Argument."""
    selbst = [s for text in _abschnitte().values() for s in _schritte(text, r"\d+\. ") if SELBST in s]
    assert len(selbst) == 2
    assert "laufzeit/abo-schluessel" in selbst[0] and "umask 077" in selbst[0]
    assert "--mit-anmeldung" in selbst[1] and "docker exec -i portfolio" in selbst[1]
    text = RUNBOOK.read_text(encoding="utf-8")
    assert text.count("> laufzeit/abo-schluessel") == 1
    assert "nie ins Repo" in selbst[0]
    # Beim Einfuegen steht der Wert nicht auf dem Bildschirm: `read -s` statt `cat >` oder einer Eingabe mit Echo, und
    # weiter nur ueber das eingebaute `printf` (in keiner Prozessliste). `&&`: scheitert `read` (abgebrochen, keine
    # Eingabe), laeuft nichts weiter, und keine leere Zeile ueberschreibt die Datei.
    lesen = r"""IFS= read -rs w && printf '%s\n' "$w" """
    assert "read -rs w;" not in text
    for schritt in selbst:
        assert lesen in schritt and "unset w )" in schritt, schritt[:80]
    assert lesen + "> laufzeit/abo-schluessel" in selbst[0]
    assert lesen + "| docker exec -i portfolio python -m spaces.portfolio.deploy.rauchprobe" in selbst[1]
    assert "cat >" not in text and "Strg-D" not in text


def test_runbook_jeder_compose_befehl_setzt_den_tag() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    befehle = re.findall(r"`([^`]*docker compose [a-z][^`]*)`", text)
    assert len(befehle) >= 6
    for befehl in befehle:
        assert re.match(r"PORTFOLIO_TAG=<[^>]+> docker compose ", befehl), befehl
        if re.search(r" (?:up|build|run|ps) ", befehl + " "):
            assert (befehl.split(";")[0].rstrip().split()[-1] == "portfolio"
                    or " portfolio python -m " in befehl), befehl


def test_runbook_nennt_keine_verbotenen_befehle() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    for verboten in ("tailscale serve reset", "docker service", "docker system prune", "down -v", "--volumes",
                     "--force", "--no-verify", "docker compose up -d\n", "docker compose up -d`", "git push",
                     "docker restart", "set -x", "=melden", "STUFE_PORTFOLIO=melden"):
        assert verboten not in text, verboten


def test_runbook_reihenfolge_der_gefaehrlichen_schritte() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    folge = ["ss -ltnH", "git archive", "docker compose build portfolio", "ROLLBACK;",
             "<psql> < db/001_portfolio.sql", "bash deploy/db_portfolio.sh", "touch laufzeit/abo-schluessel",
             "speicher_probe", "tailscale serve --bg --tcp=", "> laufzeit/abo-schluessel",
             "PORTFOLIO_ABO_URL=http://127.0.0.1:<Shim-Port>", "VIBEMIND_ZUGANG_URL=http://127.0.0.1:",
             "VIBEMIND_ZUGANG_STUFE_PORTFOLIO=scharf", "docker compose up -d --no-deps portfolio",
             "verwalten erste-geschaeftsfuehrung", "tailscale serve --bg --https=", "## Rückweg"]
    orte = [text.index(stelle) for stelle in folge]
    assert orte == sorted(orte), [s for s, o in zip(folge, orte) if o != sorted(orte)[folge.index(s)]]


def test_runbook_scharf_mit_eigenem_ja_und_ohne_melden() -> None:
    abschnitte = _abschnitte()
    for name in STUFEN[:4]:
        assert "=scharf" not in abschnitte[name], name
    stufe5 = _stufe(STUFEN[4])
    [scharf] = [i for i, s in enumerate(stufe5) if "STUFE_PORTFOLIO=scharf" in s]
    assert stufe5[scharf].split(". ", 1)[1].startswith(JA)
    davor = stufe5[scharf - 1]
    assert LIEST in davor and "VIBEMIND_ZUGANG_URL" in davor and "/gesund" in davor
    # Wechsel und Start sind zwei Schritte, jeder mit eigenem Ja und eigenem Rueckweg.
    [start] = [i for i, s in enumerate(stufe5) if "up -d --no-deps portfolio" in s]
    assert start == scharf + 1 and stufe5[start].split(". ", 1)[1].startswith(JA)
    assert "docker compose" not in stufe5[scharf] and "=scharf" not in stufe5[start]
    rueckweg = _schritte(abschnitte["Rückweg"], r"- ")
    [stoppen] = [i for i, p in enumerate(rueckweg) if "docker compose down" in p]
    [aus] = [i for i, p in enumerate(rueckweg) if "STUFE_PORTFOLIO=aus" in p]
    assert stoppen < aus and "STUFE_PORTFOLIO" not in rueckweg[stoppen] and "docker compose" not in rueckweg[aus]
    assert f"der {('erste', 'zweite', 'dritte', 'vierte')[aus]} Punkt unter „Rückweg“" in stufe5[scharf]
    assert f"der {('erste', 'zweite', 'dritte', 'vierte')[stoppen]} Punkt unter „Rückweg“" in stufe5[start]
    assert "Stufe 5, Schritt 5" in rueckweg[aus] and "Stufe 5, Schritt 6" in rueckweg[stoppen]
    werte = db_portfolio.werte_lesen(WERTE)
    assert werte["VIBEMIND_ZUGANG_STUFE_PORTFOLIO"] == "aus"


def test_runbook_dienst_startet_erst_auf_scharf() -> None:
    """Vor Stufe 5 startet kein Dienst dauerhaft; Stufe 3 zeigt nur, dass er auf `aus` den Start verweigert."""
    for name in STUFEN[:4]:
        assert "up -d" not in _abschnitte()[name], name
    stufe3 = _stufe(STUFEN[2])
    [sperre] = [s for s in stufe3 if "docker compose run --rm --no-deps portfolio;" in s]
    assert sperre.split(". ", 1)[1].startswith(JA) and "Rückgabe 2" in sperre
    from spaces.portfolio.einstellungen import NUR_SCHARF
    assert NUR_SCHARF in sperre


def test_runbook_erste_geschaeftsfuehrung_mit_platzhaltern() -> None:
    stufe5 = _stufe(STUFEN[4])
    [erste] = [s for s in stufe5 if "erste-geschaeftsfuehrung" in s]
    assert erste.split(". ", 1)[1].startswith(JA)
    assert ("`docker exec portfolio python -m spaces.portfolio.verwalten erste-geschaeftsfuehrung "
            "--kennung <member:…> --name <Name> --abteilung <Abteilung>`") in erste
    scharf = next(i for i, s in enumerate(stufe5) if "STUFE_PORTFOLIO=scharf" in s)
    bereich = next(i for i, s in enumerate(stufe5) if "Bereich `portfolio`" in s and JA in s)
    assert bereich < scharf < stufe5.index(erste)
    from spaces.portfolio.verwalten import ANGELEGT
    assert ANGELEGT.split(":")[0] in erste


def test_runbook_weg_zum_agenten_nur_mit_platzhaltern() -> None:
    text = _abschnitte()[STUFEN[3]]
    flach = " ".join(text.split())
    assert "tailscale serve --bg --tcp=<Shim-Port> tcp://127.0.0.1:<Shim-Port>" in flach
    assert "`<Shim-Port>`: Port des Portfolio-Shims aus `vibemind.config.json`" in flach
    assert "PORTFOLIO_ABO_URL=http://127.0.0.1:<Shim-Port>" in flach and "PORTFOLIO_ABO_SCHLUESSEL_FILE" in flach
    assert "Seiten und Daten" in flach and "nicht_erreichbar" in flach and "ohne Läufe des Agenten" in flach
    assert not re.search(r"\d{3,}", text.replace("127.0.0.1", "").replace("umask 077", ""))
    from spaces.portfolio.dienst_gespraech import NICHT_ERREICHBAR  # noqa: F401  (der Grund ist gebaut)


def test_runbook_platzhalter_der_datenbank_gelten_vor_den_werten() -> None:
    """`<psql>` braucht `<db-container>` und `<db-name>` schon in Stufe 1, Schritt 2; `laufzeit/werte.env` gibt es erst
    ab Schritt 5. Die Platzhalter sind darum selbst erklaert (die Datenbank der Supabase), Schritt 5 traegt sie ein."""
    kopf = " ".join(_abschnitte()[""].split())
    erklaerung = kopf.split("- `<db-container>`", 1)[1].split("- `<rest-container>`", 1)[0]
    assert "dieselben Werte wie" not in erklaerung and "`docker ps` zeigt ihn" in erklaerung
    assert "Supabase" in erklaerung and "Stufe 1, Schritt 2" in erklaerung and "erst Schritt 5" in erklaerung
    stufe1 = _stufe(STUFEN[0])
    zuerst = next(i for i, s in enumerate(stufe1) if "<psql>" in s)
    [werte] = [i for i, s in enumerate(stufe1) if "cp -n deploy/werte.beispiel.env laufzeit/werte.env" in s]
    assert zuerst < werte
    flach = " ".join(stufe1[werte].split())
    assert "`PORTFOLIO_DB_CONTAINER` ist `<db-container>`" in flach and "`PORTFOLIO_DB_NAME` ist `<db-name>`" in flach


def test_runbook_erste_pruefung_der_datenbank_mit_fester_ausgabe() -> None:
    [schritt] = [s for s in _stufe(STUFEN[0]) if "pg_roles" in s]
    assert "| <psql> -At`" in schritt and "`0|0`" in schritt and LIEST in schritt
    assert "'portfolio'" in schritt and "'portfolio_dienst'" in schritt


def test_runbook_datenbank_probelauf_vor_dem_einspielen_und_rechte_danach() -> None:
    stufe2 = _stufe(STUFEN[1])
    probelauf = next(i for i, s in enumerate(stufe2) if "ROLLBACK" in s)
    einspielen = next(i for i, s in enumerate(stufe2) if "<psql> < db/001_portfolio.sql" in s)
    rechte = next(i for i, s in enumerate(stufe2) if "role_table_grants" in s)
    assert probelauf < einspielen < rechte
    assert JA in stufe2[probelauf] and JA in stufe2[einspielen] and LIEST in stufe2[rechte]


ZAHLWORT = {4: "vier", 6: "sechs", 14: "vierzehn", 23: "dreiundzwanzig", 37: "siebenunddreißig",
            49: "neunundvierzig"}


def tabellen_im_schema() -> list[str]:
    return re.findall(r"^CREATE TABLE portfolio\.(\w+) \(", SCHEMA.read_text(encoding="utf-8"), flags=re.M)


def rechte_im_schema() -> dict[str, str]:
    """Die Rechte der Dienst-Rolle je Tabelle, wie die GRANT-Zeilen des Schemas sie vergeben, in der Form der
    Abfrage aus der Anleitung (sortiert, mit Komma)."""
    text = SCHEMA.read_text(encoding="utf-8")
    grants = re.findall(r"^GRANT .+;$", text, flags=re.M)
    assert grants[:2] == ["GRANT USAGE ON SCHEMA portfolio TO portfolio_dienst;",
                          "GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA portfolio TO portfolio_dienst;"]
    rechte = {t: {"INSERT", "SELECT"} for t in tabellen_im_schema()}
    for grant in grants[2:]:
        treffer = re.fullmatch(r"GRANT (UPDATE|DELETE) ON ([\w., ]+) TO portfolio_dienst;", grant)
        assert treffer, grant
        for tabelle in treffer[2].split(","):
            rechte[tabelle.strip().removeprefix("portfolio.")].add(treffer[1])
    return {t: ",".join(sorted(r)) for t, r in rechte.items()}


def rechte_in_der_anleitung() -> dict[str, str]:
    """Was der Pruefschritt der Rechte (Stufe 2) fuer `portfolio_dienst` erwartet, je Tabelle."""
    [schritt] = [s for s in _stufe(STUFEN[1]) if "role_table_grants" in s]
    satz = schritt.split("Für `portfolio_dienst` steht dort genau:", 1)[1].split(". Zeilen", 1)[0]
    rechte: dict[str, str] = {}
    for gruppe, recht in re.findall(r"((?:`\w+`(?:,? und |, )?)+) mit `([A-Z,]+)`", satz):
        for tabelle in re.findall(r"`(\w+)`", gruppe):
            assert tabelle not in rechte, tabelle
            rechte[tabelle] = recht
    return rechte


def test_runbook_nennt_jede_tabelle_mit_den_rechten_der_dienst_rolle() -> None:
    assert len(tabellen_im_schema()) == 23
    assert rechte_in_der_anleitung() == rechte_im_schema()
    stufe2 = " ".join(_abschnitte()[STUFEN[1]].split())
    assert f"{ZAHLWORT[len(tabellen_im_schema())]} neue Tabellen" in stufe2


def test_runbook_beschreibt_die_sperren_der_datenbank() -> None:
    stufe2 = " ".join(_abschnitte()[STUFEN[1]].split())
    for tabelle, *_ in speicher_probe.NUR_ANHAENGEN:
        assert f"`{tabelle}`" in stufe2, tabelle
    for teil in ("auch für den Verwalter", "nur angehängt", "TRUNCATE", "nie gelöscht", "`eingeordnet`",
                 "`abgelehnt`", "Was die Datenbank nicht prüft"):
        assert teil in stufe2, teil


def test_probe_prueft_genau_die_tabellen_mit_nur_anhaengen() -> None:
    nur_anhaengen = re.findall(r"^CREATE TRIGGER nur_anhaengen BEFORE UPDATE OR DELETE ON portfolio\.(\w+)$",
                               SCHEMA.read_text(encoding="utf-8"), flags=re.M)
    assert sorted(t for t, *_ in speicher_probe.NUR_ANHAENGEN) == sorted(nur_anhaengen)
    assert len(nur_anhaengen) == 6


def test_runbook_nennt_die_zeilen_der_proben() -> None:
    """Wie viele Zeilen die Proben ausgeben, steht in der Anleitung als Wort; gezaehlt aus den Proben selbst."""
    lesen = len(speicher_probe._lesen(None, "beispiel"))  # type: ignore[arg-type]  (ruft noch nichts)
    tabellen = len(speicher_probe.NUR_ANHAENGEN)
    [probe] = [s for s in _stufe(STUFEN[2]) if "speicher_probe" in s]
    assert f"{ZAHLWORT[lesen + tabellen]} Zeilen mit `ok`, {ZAHLWORT[tabellen]} Zeilen mit `OFFEN`" in probe
    assert "Rückgabe 3" in probe and "`OFFEN`" in probe
    offen = " ".join(_abschnitte()["Nicht geprüft, offene Punkte"].split())
    assert f"{ZAHLWORT[lesen + 3 * tabellen]} Zeilen mit `ok`" in offen

    ohne, mit = len(rauch.PRUEFUNGEN_OHNE_ANMELDUNG), len(rauch.PRUEFUNGEN_OHNE_ANMELDUNG + rauch.PRUEFUNGEN_MIT_ANMELDUNG)
    schritte = [s for name in STUFEN[:5] for s in _stufe(name) if "deploy.rauchprobe" in s]
    assert len(schritte) == 3
    for schritt in schritte:
        n = mit if "--mit-anmeldung" in schritt else ohne
        assert f"{ZAHLWORT[n]} Zeilen mit `ok`" in schritt, schritt[:80]


def test_runbook_rueckweg_ist_eine_liste_mit_ja_an_jedem_punkt() -> None:
    punkte = _schritte(_abschnitte()["Rückweg"], r"- ")
    assert len(punkte) >= 8 and all(p.startswith("- " + JA) for p in punkte), punkte
    folge = ["tailscale serve --https=<Portfolio-Port> off", "docker compose down", "Bereich `portfolio`",
             "PORTFOLIO_ABO_URL=", "tailscale serve --tcp=<Shim-Port> off", "NOLOGIN PASSWORD NULL",
             "db/rueckweg/001_portfolio_zurueck.sql", "~/portfolio-build"]
    ort = 0
    for stelle in folge:
        ort = next(i for i in range(ort, len(punkte)) if stelle in punkte[i])
    assert any("**alle**" in p and "001_portfolio_zurueck.sql" in p for p in punkte)


def test_runbook_nennt_die_offenen_punkte() -> None:
    text = " ".join(_abschnitte()["Nicht geprüft, offene Punkte"].split())
    for teil in ("kein Abbild gebaut", "kein Container gestartet", "PostgreSQL 17", "Supabase", "Passwort",
                 "503", "VIBEMIND_ZUGANG_URL", "Startoptionen", "EXPOSE", "tailscale serve --tcp",
                 "„gesperrt“ zeigt dort nur, dass der Rolle die Rechte fehlen"):
        assert teil in text, teil


def test_runbook_nennt_nur_dateien_die_es_gibt() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    muster = r"(?<![\w/.-])((?:spaces/\w+/(?:\w+/)*)?(?:db|deploy|tests|seite)/[\w/.-]+\.(?:sql|sh|py|env|md|json|js))"
    gefunden = set(re.findall(muster, text))
    assert "deploy/werte.beispiel.env" in gefunden and "spaces/coding/seite/vm-chat.js" in gefunden
    for pfad in gefunden:
        assert ((WURZEL if pfad.startswith("spaces/") else DIENST) / pfad).is_file(), pfad
    for modul in set(re.findall(r"python -m (spaces\.portfolio[\w.]*)", text)):
        assert (WURZEL / (modul.replace(".", "/") + ".py")).is_file(), modul
    for name in re.findall(r"`(\w+\.py)`", text):
        assert list(DIENST.rglob(name)), name


def test_runbook_nennt_nur_variablen_die_es_gibt(dienst_compose: dict) -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    bekannt = set(dienst_compose["environment"]) | set(db_portfolio.werte_lesen(WERTE))
    bekannt |= {"PORTFOLIO_TAG", "PORTFOLIO_UID", "PORTFOLIO_GID"}                 # Compose
    bekannt |= {"PORTFOLIO_ADRESSE"}                                                # rauchprobe.py
    genannt = set(re.findall(r"\b((?:PORTFOLIO|VIBEMIND)_[A-Z_]*[A-Z])\b", text))
    assert genannt - bekannt == set()
    assert '"PORTFOLIO_ADRESSE"' in (DIENST / "deploy" / "rauchprobe.py").read_text(encoding="utf-8")


def test_runbook_ohne_echte_werte() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    assert not re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", text.replace("127.0.0.1", ""))
    assert ".ts.net" not in text and "@" not in text.replace("`@`", "")
    for zahl in re.findall(r"\b\d{4,}\b", text):
        assert zahl in {"0600"} or zahl.startswith("001"), zahl
