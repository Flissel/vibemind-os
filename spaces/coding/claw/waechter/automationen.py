"""Waechter fuer Automationen ("cron"-Jobs) in den OpenClaw-Containern - nur lesen.

Liest je Container ``openclaw cron list --all`` (auf der VM direkt per ``docker exec``, vom PC aus per
``ssh <host> docker exec``) und meldet jede AKTIVE Automation, die fuer diesen Container nicht auf der
Erlaubt-Liste steht. Ein Container, der fehlt oder nicht laeuft, und eine Ausgabe, die sich nicht lesen
laesst, werden ebenfalls gemeldet - nie als "alles in Ordnung".

Garantien: schaltet nichts ab, ruft kein Modell, gibt nur Containername, Name, Zeitplan und Status aus
(keine IDs, keine Config, keine Fehlertexte aus dem Container).

Exit-Codes: 0 alles in Ordnung, 1 Befund (nicht erlaubte aktive Automation), 2 Fehler (Container nicht
erreichbar, Ausgabe unlesbar, Meldung gescheitert, falscher Aufruf).

Nur Standardbibliothek; laeuft auch als einzelne Datei: ``python3 automationen.py --hilfe``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Tuple

# Keine Standardliste im Repo: Container und Erlaubt-Liste kommen nur aus Umgebung oder Argument
# (Vorlage: erlaubt.beispiel.json mit erfundenen Namen).
BEISPIEL_DATEI = Path(__file__).with_name("erlaubt.beispiel.json")

VAR_CONTAINER = "CODING_WAECHTER_CONTAINER"  # Komma-Liste, Pflicht
VAR_SSH = "CODING_WAECHTER_SSH"  # ssh-Alias der VM; leer = lokal auf der VM
VAR_MELDER = "CODING_WAECHTER_MELDER"  # Pfad zu notify_telegram.py (oder gleichwertig: Text auf stdin)
VAR_ERLAUBT = "CODING_WAECHTER_ERLAUBT"  # Pfad zur Erlaubt-Liste (JSON), Pflicht

ZEITGRENZE_S = 60.0
INAKTIV = ("disabled", "paused")

_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_SPALTE = re.compile(r"\S+(?: \S+)*")  # Kopfzellen sind durch 2+ Leerzeichen getrennt ("Agent ID" bleibt ganz)
_TRENNER = re.compile(r" {2,}")
_STATUS = re.compile(r"^[a-z][a-z0-9 ()_-]*$", re.IGNORECASE)
_NAME_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_LEER = re.compile(r"^\s*no\b.*\b(automations?|cron|jobs?)\b", re.IGNORECASE)
_NICHT_DA = ("no such container", "is not running", "is paused", "is restarting")

# (Befehl) -> (Exit-Code, stdout, stderr)
Laeufer = Callable[[Sequence[str]], Tuple[int, str, str]]
# (Text) -> True, wenn abgesetzt
Melder = Callable[[str], bool]


class LeseFehler(ValueError):
    """Die Ausgabe von ``cron list`` laesst sich nicht sicher lesen."""


@dataclass(frozen=True)
class Automation:
    name: str
    zeitplan: str
    status: str

    @property
    def aktiv(self) -> bool:
        s = self.status.strip().lower()
        return not any(s.startswith(w) for w in INAKTIV)


@dataclass
class Ergebnis:
    container: str
    zustand: str  # "ok" | "nicht erreichbar" | "fehler"
    automationen: List[Automation] = field(default_factory=list)
    grund: str = ""  # kurz und fest formuliert, nie Text aus dem Container


# --- Lesen -----------------------------------------------------------------------------------------------

def _kopf(zeilen: Sequence[str]) -> Optional[int]:
    for i, z in enumerate(zeilen):
        zellen = [m.group(0) for m in _SPALTE.finditer(z)]
        if zellen and zellen[0] == "ID" and "Name" in zellen and "Status" in zellen:
            return i
    return None


def _zelle(zeile: str, start: int, ende: Optional[int]) -> str:
    return zeile[start:ende].strip() if ende is not None else zeile[start:].strip()


def _zeile_lesen(zeile: str, namen: List[str], starts: List[int]) -> Automation:
    i_name, i_plan, i_status = namen.index("Name"), namen.index("Schedule"), namen.index("Status")

    def fest(i: int) -> str:
        ende = starts[i + 1] if i + 1 < len(starts) else None
        return _zelle(zeile, starts[i], ende)

    # 1. Weg: feste Spaltenbreiten aus dem Kopf. Gueltig nur, wenn die Grenzen der drei gelesenen Spalten
    # auf einem Leerzeichen liegen.
    grenzen = {starts[j] for i in (i_name, i_plan, i_status) for j in (i, i + 1) if j < len(starts)}
    grenzen_sauber = all(s == 0 or s > len(zeile) or zeile[s - 1] == " " for s in grenzen)
    name, plan, status = fest(i_name), fest(i_plan), fest(i_status)
    if grenzen_sauber and name and plan and _STATUS.match(status):
        return Automation(name=name, zeitplan=plan, status=status)
    # 2. Weg: Zellen an 2+ Leerzeichen trennen, nur wenn die Zahl passt. Die ID (immer 36 Zeichen) steht oft
    # nur mit einem Leerzeichen vor der naechsten Zelle und wird deshalb vorher abgetrennt.
    uuid_treffer = _UUID.match(zeile)
    rest = zeile[uuid_treffer.end():] if uuid_treffer and namen[0] == "ID" else None
    zellen = ["ID", *_TRENNER.split(rest.strip())] if rest is not None else _TRENNER.split(zeile.strip())
    if len(zellen) == len(namen) and _STATUS.match(zellen[i_status]):
        return Automation(name=zellen[i_name], zeitplan=zellen[i_plan], status=zellen[i_status])
    raise LeseFehler("Zeile passt nicht zum Kopf")


def lesen(text: str) -> List[Automation]:
    """Liest die Tabelle von ``openclaw cron list --all``. Wirft ``LeseFehler``, wenn sie unklar ist."""
    zeilen = (text or "").replace("\r\n", "\n").replace("\t", "    ").split("\n")
    if not any(z.strip() for z in zeilen):
        raise LeseFehler("leere Ausgabe")
    k = _kopf(zeilen)
    if k is None:
        if any(_LEER.match(z) for z in zeilen):
            return []
        raise LeseFehler("kein Tabellenkopf")
    kopf = zeilen[k]
    treffer = list(_SPALTE.finditer(kopf))
    namen, starts = [m.group(0) for m in treffer], [m.start() for m in treffer]
    if "Schedule" not in namen:
        raise LeseFehler("Spalte Schedule fehlt")
    ergebnis: List[Automation] = []
    for zeile in zeilen[k + 1:]:
        if not zeile.strip() or zeile[:1].isspace():
            continue  # leer oder Folgezeile der vorigen Automation (z. B. "policies: ...")
        if not _UUID.match(zeile):
            if len(_TRENNER.split(zeile.strip())) * 2 >= len(namen):
                raise LeseFehler("Zeile ohne ID")  # sieht aus wie eine Automation - lieber melden als uebersehen
            continue  # Fusszeile o. ae.
        ergebnis.append(_zeile_lesen(zeile, namen, starts))
    return ergebnis


# --- Erlaubt-Liste ---------------------------------------------------------------------------------------

def erlaubt_laden(pfad: Path) -> Dict[str, List[str]]:
    roh = json.loads(pfad.read_text(encoding="utf-8"))
    if not isinstance(roh, dict):
        raise ValueError("Erlaubt-Liste muss ein JSON-Objekt sein")
    aus: Dict[str, List[str]] = {}
    for container, namen in roh.items():
        if container.startswith("_"):
            continue
        if not isinstance(namen, list) or not all(isinstance(n, str) and n.strip() for n in namen):
            raise ValueError("Erlaubt-Liste: je Container eine Liste von Namen")
        aus[container] = [n.strip() for n in namen]
    return aus


def ist_erlaubt(container: str, name: str, erlaubt: Mapping[str, Sequence[str]]) -> bool:
    """Name (oder sein Anfang) steht fuer genau diesen Container auf der Liste. Gekuerzte Namen ("...") zaehlen
    als erlaubt, wenn ein Listeneintrag mit dem sichtbaren Teil beginnt."""
    n = name.strip().lower()
    gekuerzt = n.endswith("...")
    basis = n[:-3].rstrip() if gekuerzt else n
    for eintrag in erlaubt.get(container, ()):
        e = eintrag.strip().lower()
        if not e:
            continue
        if basis.startswith(e) or (gekuerzt and basis and e.startswith(basis)):
            return True
    return False


# --- Auslesen ---------------------------------------------------------------------------------------------

def befehl(container: str, ssh_host: Optional[str] = None) -> List[str]:
    if not _NAME_OK.match(container):
        raise ValueError("ungueltiger Containername")
    innen = ["docker", "exec", container, "openclaw", "cron", "list", "--all"]
    if not ssh_host:
        return innen
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.@-]*$", ssh_host):
        raise ValueError("ungueltiger ssh-Alias")
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", ssh_host, *innen]


def subprozess_laeufer(cmd: Sequence[str]) -> Tuple[int, str, str]:
    try:
        p = subprocess.run(list(cmd), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=ZEITGRENZE_S, stdin=subprocess.DEVNULL, check=False)
    except FileNotFoundError:
        return 127, "", "befehl nicht gefunden"
    except subprocess.TimeoutExpired:
        return 124, "", "zeitgrenze"
    return p.returncode, p.stdout or "", p.stderr or ""


def pruefe_container(container: str, laeufer: Laeufer, ssh_host: Optional[str] = None) -> Ergebnis:
    try:
        code, aus, err = laeufer(befehl(container, ssh_host))
    except Exception:  # noqa: BLE001 - ein Container darf den Lauf nie abbrechen
        return Ergebnis(container, "fehler", grund="Aufruf gescheitert")
    if code != 0:
        if any(w in (err or "").lower() for w in _NICHT_DA):
            return Ergebnis(container, "nicht erreichbar", grund="Container fehlt oder laeuft nicht")
        if code == 255 and ssh_host:
            return Ergebnis(container, "fehler", grund="ssh-Verbindung gescheitert")
        return Ergebnis(container, "fehler", grund=f"Auslesen gescheitert (Exit {code})")
    try:
        return Ergebnis(container, "ok", automationen=lesen(aus))
    except LeseFehler as f:
        return Ergebnis(container, "fehler", grund=f"Ausgabe unlesbar ({f})")


# --- Auswerten und melden --------------------------------------------------------------------------------

def befunde(ergebnisse: Sequence[Ergebnis], erlaubt: Mapping[str, Sequence[str]]) -> List[Tuple[str, Automation]]:
    return [(e.container, a) for e in ergebnisse for a in e.automationen
            if a.aktiv and not ist_erlaubt(e.container, a.name, erlaubt)]


def nachricht(ergebnisse: Sequence[Ergebnis], gefunden: Sequence[Tuple[str, Automation]]) -> str:
    zeilen = ["OpenClaw-Waechter: bitte pruefen (nichts wurde abgeschaltet)."]
    if gefunden:
        zeilen.append("Aktive Automationen, nicht erlaubt:")
        zeilen += [f"- {c}: {a.name} | {a.zeitplan} | {a.status}" for c, a in gefunden]
    probleme = [e for e in ergebnisse if e.zustand != "ok"]
    if probleme:
        zeilen.append("Nicht geprueft:")
        zeilen += [f"- {e.container}: {e.zustand} - {e.grund}" for e in probleme]
    return "\n".join(zeilen)


def bericht(ergebnisse: Sequence[Ergebnis], erlaubt: Mapping[str, Sequence[str]]) -> str:
    zeilen: List[str] = []
    for e in ergebnisse:
        if e.zustand != "ok":
            zeilen.append(f"{e.container}: {e.zustand} - {e.grund}")
            continue
        if not e.automationen:
            zeilen.append(f"{e.container}: keine Automationen")
        for a in e.automationen:
            if not a.aktiv:
                marke = "inaktiv"
            elif ist_erlaubt(e.container, a.name, erlaubt):
                marke = "erlaubt"
            else:
                marke = "NICHT ERLAUBT"
            zeilen.append(f"{e.container}: {a.name} | {a.zeitplan} | {a.status} -> {marke}")
    return "\n".join(zeilen)


def subprozess_melder(skript: str) -> Melder:
    """Ruft ``python <skript>`` mit dem Text auf stdin (wie ``notify_telegram.py``). Dessen Ausgaben werden
    nicht weitergegeben - sie koennten Fehlertexte mit Zugangsdaten enthalten."""

    def melden(text: str) -> bool:
        try:
            p = subprocess.run([sys.executable, skript], input=text.encode("utf-8"), capture_output=True,
                               timeout=30, check=False)
        except Exception:  # noqa: BLE001
            return False
        return p.returncode == 0

    return melden


# --- CLI --------------------------------------------------------------------------------------------------

def _argumente(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="automationen", add_help=False,
                                description="Meldet aktive OpenClaw-Automationen, die nicht erlaubt sind (nur lesen).")
    p.add_argument("--hilfe", "-h", action="help", help="diese Hilfe")
    p.add_argument("--container", help=f"Komma-Liste der Container (sonst ${VAR_CONTAINER}; Pflicht)")
    p.add_argument("--ssh", help=f"ssh-Alias der VM (sonst ${VAR_SSH}; leer = lokal auf der VM)")
    p.add_argument("--melder", help=f"Pfad zum Melde-Skript (sonst ${VAR_MELDER})")
    p.add_argument("--erlaubt", help=f"Pfad zur Erlaubt-Liste, JSON (sonst ${VAR_ERLAUBT}; Pflicht)")
    return p.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None, *, laeufer: Optional[Laeufer] = None,
         melder: Optional[Melder] = None, env: Optional[Mapping[str, str]] = None) -> int:
    umgebung = os.environ if env is None else env
    try:
        args = _argumente(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    roh = args.container or umgebung.get(VAR_CONTAINER, "")
    container = [c.strip() for c in roh.split(",") if c.strip()]
    if not container:
        print(f"Fehler: keine Container angegeben - {VAR_CONTAINER} setzen oder --container nutzen "
              "(Komma-Liste).", file=sys.stderr)
        return 2
    erlaubt_pfad = (args.erlaubt or umgebung.get(VAR_ERLAUBT, "")).strip()
    if not erlaubt_pfad:
        print(f"Fehler: keine Erlaubt-Liste angegeben - {VAR_ERLAUBT} setzen oder --erlaubt nutzen "
              f"(Vorlage: {BEISPIEL_DATEI.name}).", file=sys.stderr)
        return 2
    ssh_host = (args.ssh or umgebung.get(VAR_SSH, "")).strip() or None
    try:
        erlaubt = erlaubt_laden(Path(erlaubt_pfad))
        for c in container:
            befehl(c, ssh_host)  # prueft Namen und Alias vor dem ersten Aufruf
    except (OSError, ValueError) as f:
        print(f"Fehler: {type(f).__name__}: Aufruf oder Erlaubt-Liste ungueltig", file=sys.stderr)
        return 2
    if melder is None:
        skript = (args.melder or umgebung.get(VAR_MELDER, "")).strip()
        melder = subprozess_melder(skript) if skript else None

    lauf = laeufer or subprozess_laeufer
    ergebnisse = [pruefe_container(c, lauf, ssh_host) for c in container]
    gefunden = befunde(ergebnisse, erlaubt)
    fehler = any(e.zustand != "ok" for e in ergebnisse)
    print(bericht(ergebnisse, erlaubt))
    if not gefunden and not fehler:
        print("Alles in Ordnung.")
        return 0
    code = 2 if fehler else 1
    text = nachricht(ergebnisse, gefunden)
    if melder is None:
        print("Kein Melder eingerichtet - Meldung nur hier:")
        print(text)
        return code
    if melder(text):
        print("Meldung abgesetzt.")
        return code
    print("Meldung NICHT abgesetzt - Text:", file=sys.stderr)
    print(text, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
