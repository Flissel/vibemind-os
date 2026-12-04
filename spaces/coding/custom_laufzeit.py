"""Abbild und Container eines Custom Space auf der VM.

Dieses Modul spricht nie selbst mit Docker: es baut nur ``ssh``-Befehlslisten und gibt sie an einen
austauschbaren Ausfuehrer (``prozesse.run``; in Tests nachgemacht). Das letzte Element jeder Liste
ist **ein** Text, den die Shell der VM zerlegt. Er besteht nur aus den festen Texten dieses Moduls und
aus Werten, die vorher geprueft wurden (Kennung, Marke, IPv4-Adresse, Port aus der festen Liste) -
die Pruefung laeuft in jeder ``befehl_*``-Funktion selbst.

Kein Passwort, kein Token: die Zugangsdaten der Datenbank liegen in einer Datei auf der VM, die der
Container ueber ``--env-file`` liest (das Hilfsskript ``space-db`` legt sie an).

Nur Standardbibliothek.
"""

from __future__ import annotations

import io
import ipaddress
import subprocess
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, List, Optional

from spaces.coding import custom_gitea, vorschau
from spaces.coding.custom_ablage import PORTS
from spaces.coding.space_form import KENNUNG_STRENG, MARKE_STRENG, kennung_fuer_abbild
from spaces.coding import prozess as prozesse

AKTIONEN = ("anlegen", "sperren")

ZEIT_BAUEN_S = 600
ZEIT_BEFEHL_S = 90
MAX_FEHLER = 300

DOCKERFILE = """FROM node:20-slim
WORKDIR /app
COPY . /app
RUN mkdir -p /data && chown -R node:node /app /data
USER node
ENV PORT=3100 HOST=0.0.0.0 DATA_DIR=/data NODE_ENV=production
EXPOSE 3100
CMD ["node", "src/server.js"]
"""

_SPACE_DB = "/home/debian/custom-spaces/bin/space-db"
_ENV_ORDNER = "/home/debian/custom-spaces"


class LaufzeitFehler(Exception):
    """Ein Satz, der sagt, was auf der VM nicht ging - nie mit Geheimnis."""


# --- Pruefungen -------------------------------------------------------------------------------

def _kennung(kennung: str) -> str:
    if not isinstance(kennung, str) or not KENNUNG_STRENG.fullmatch(kennung):
        raise LaufzeitFehler("Die Kennung des Space ist ungültig.")
    if not kennung_fuer_abbild(kennung):   # kein gueltiger Abbildname (``kennung()`` macht solche nie)
        raise LaufzeitFehler("Die Kennung des Space ist ungültig: kein Unterstrich am Ende und kein doppelter.")
    return kennung


def _marke(marke: str) -> str:
    if not isinstance(marke, str) or not MARKE_STRENG.fullmatch(marke):
        raise LaufzeitFehler("Die Marke des Space ist ungültig.")
    return marke


def _adresse(adresse: str) -> str:
    try:
        if not isinstance(adresse, str):
            raise ValueError(adresse)
        return str(ipaddress.IPv4Address(adresse))
    except ValueError:
        raise LaufzeitFehler("Die Adresse der VM ist keine gültige IPv4-Adresse.") from None


def _port(port: int) -> int:
    if isinstance(port, bool) or not isinstance(port, int) or port not in PORTS:
        raise LaufzeitFehler("Der Port gehört nicht zu den Plätzen der Custom Spaces.")
    return port


def _ssh(rest: str) -> List[str]:
    """Die vollstaendige ssh-Liste; ``rest`` ist nur aus geprueften Werten zusammengesetzt."""
    ziel = vorschau.vm_ziel()
    if ziel is None:
        raise LaufzeitFehler("Die VM ist nicht eingestellt (CODING_VORSCHAU_VM).")
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "--", ziel, rest]


# --- Namen ------------------------------------------------------------------------------------

def abbild(kennung: str, marke: str) -> str:
    return f"custom-space/{_kennung(kennung)}:{_marke(marke)}"


def container(kennung: str) -> str:
    return f"custom-{_kennung(kennung)}"


def volume(kennung: str) -> str:
    return f"custom-{_kennung(kennung)}-daten"


# --- Befehlslisten ----------------------------------------------------------------------------

def befehl_bauen(kennung: str, marke: str) -> List[str]:
    return _ssh(f"DOCKER_BUILDKIT=0 docker build --memory 2g --memory-swap 2g -t {abbild(kennung, marke)} -")


def befehl_anlegen(kennung: str, marke: str, adresse: str, port: int) -> List[str]:
    """Gehaerteter Container im eigenen Netz seines Platzes (``custom-platz-<port>``, legt der Betreiber mit
    Firewall-Regel an), nie im Standardnetz von Docker; danach kommt er zusaetzlich ins Datenbank-Netz seines Platzes (``befehl_netz``)."""
    k, m, a, p = _kennung(kennung), _marke(marke), _adresse(adresse), _port(port)
    return _ssh(
        f"docker create --name custom-{k} --restart unless-stopped --memory 256m --memory-swap 256m --cpus 0.5 "
        f"--pids-limit 200 --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp "
        f"--log-opt max-size=10m --log-opt max-file=3 --network custom-platz-{p} "
        f"-p {a}:{p}:3100 -v custom-{k}-daten:/data --env-file {_ENV_ORDNER}/{k}.env "
        f"--label vibemind.custom={k} --label vibemind.marke={m} custom-space/{k}:{m}")


def befehl_netz(kennung: str, port: int) -> List[str]:
    """Haengt den Container ins interne Datenbank-Netz seines Platzes (``custom-db-<port>``).

    Je Platz ein eigenes Netz, in dem nur dieser Space und die Datenbank sitzen: ueber ein gemeinsames Netz
    erreichten die Spaces einander, und die Trennung der Platz-Netze waere umgangen."""
    return _ssh(f"docker network connect custom-db-{_port(port)} custom-{_kennung(kennung)}")


def befehl_starten(kennung: str) -> List[str]:
    return _ssh(f"docker start custom-{_kennung(kennung)}")


def befehl_weg(kennung: str) -> List[str]:
    return _ssh(f"docker rm -f custom-{_kennung(kennung)}")


def befehl_db(aktion: str, kennung: str) -> List[str]:
    if aktion not in AKTIONEN:
        raise LaufzeitFehler("Die Aktion für die Datenbank ist ungültig.")
    return _ssh(f"{_SPACE_DB} {aktion} {_kennung(kennung)}")


# --- Paket ------------------------------------------------------------------------------------

def paket(ziel: Path) -> bytes:
    """Ein tar mit ``Dockerfile`` und den Projektdateien; feste Metadaten, damit gleiche Inhalte gleiche Pakete ergeben."""
    try:
        pfade = custom_gitea.dateien(ziel)
    except custom_gitea.GiteaFehler as fehler:
        raise LaufzeitFehler(str(fehler)) from None
    eintraege = {"Dockerfile": DOCKERFILE.encode("utf-8")}   # das feste Dockerfile gewinnt immer
    try:
        for pfad in pfade:
            name = pfad.relative_to(ziel).as_posix()
            if name not in ("Dockerfile", ".dockerignore"):      # beides darf der Bau nicht aus dem Projekt bekommen
                eintraege[name] = pfad.read_bytes()
    except (OSError, ValueError) as fehler:
        raise LaufzeitFehler(f"Das Paket für die VM ließ sich nicht zusammenstellen ({type(fehler).__name__}).") from None
    puffer = io.BytesIO()
    with tarfile.open(fileobj=puffer, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for name in sorted(eintraege):
            info = tarfile.TarInfo(name)
            info.size = len(eintraege[name])
            info.mode, info.uid, info.gid, info.uname, info.gname, info.mtime = 0o644, 0, 0, "", "", 0
            tar.addfile(info, io.BytesIO(eintraege[name]))
    return puffer.getvalue()


# --- Ausfuehren -------------------------------------------------------------------------------

def _text(wert: Any) -> str:
    if isinstance(wert, bytes):
        return wert.decode("utf-8", errors="replace")
    return wert if isinstance(wert, str) else ""


def _letzte_zeile(stderr: Any) -> str:
    zeilen = [z.strip() for z in _text(stderr).splitlines() if z.strip()]
    return (zeilen[-1] if zeilen else "")[:MAX_FEHLER]


def _lauf(ausfuehren: Callable[..., Any], argv: List[str], zeit_s: int, eingabe: Optional[bytes] = None) -> Any:
    """Fuehrt einen Befehl aus; Rueckgabe das Ergebnis des Ausfuehrers. Fehler beim Starten werden ein Satz."""
    aufruf: dict = {"capture_output": True, "timeout": zeit_s}
    if eingabe is not None:
        aufruf["input"] = eingabe
    try:
        return ausfuehren(argv, **aufruf)
    except subprocess.TimeoutExpired:
        raise LaufzeitFehler(f"Der Befehl auf der VM brauchte länger als {zeit_s} Sekunden.") from None
    except (OSError, subprocess.SubprocessError) as fehler:
        raise LaufzeitFehler(f"Die VM ließ sich nicht erreichen: {type(fehler).__name__}") from None


def _pruefen(ergebnis: Any, was: str) -> None:
    if ergebnis.returncode != 0:
        grund = _letzte_zeile(ergebnis.stderr)
        raise LaufzeitFehler(f"{was} ist gescheitert" + (f": {grund}" if grund else "."))


def _rm_harmlos(ergebnis: Any) -> bool:
    """Ein ``docker rm -f`` ist nur dann unbedenklich, wenn es klappte oder es den Container nicht gab."""
    return ergebnis.returncode == 0 or "No such container" in _text(ergebnis.stderr)


def _rm_pruefen(ergebnis: Any) -> None:
    if not _rm_harmlos(ergebnis):
        _pruefen(ergebnis, "Das Entfernen des Containers")


def _db_pruefen(ergebnis: Any, aktion: str) -> None:
    """Ohne Ausgabe des Skripts: sein stderr koennte Zugangsdaten enthalten."""
    if ergebnis.returncode != 0:
        satz = ("Die Datenbank des Space ließ sich nicht anlegen" if aktion == "anlegen"
                else "Die Datenbank-Rolle des Space ließ sich nicht sperren")
        raise LaufzeitFehler(f"{satz} (Code {ergebnis.returncode}).")


def bauen(ziel: Path, kennung: str, marke: str, ausfuehren: Callable[..., Any] = prozesse.run) -> None:
    argv = befehl_bauen(kennung, marke)
    _pruefen(_lauf(ausfuehren, argv, ZEIT_BAUEN_S, paket(ziel)), "Das Bauen des Abbilds")


def starten(kennung: str, marke: str, adresse: str, port: int,
            ausfuehren: Callable[..., Any] = prozesse.run) -> None:
    """Datenbank anlegen, alten Container entfernen, anlegen, ans Netz haengen, starten."""
    _db_pruefen(_lauf(ausfuehren, befehl_db("anlegen", kennung), ZEIT_BEFEHL_S), "anlegen")
    _rm_pruefen(_lauf(ausfuehren, befehl_weg(kennung), ZEIT_BEFEHL_S))   # noch nicht vorhanden ist kein Fehler
    for argv, was in ((befehl_anlegen(kennung, marke, adresse, port), "Das Anlegen des Containers"),
                      (befehl_netz(kennung, port), "Das Verbinden mit dem Datennetz"),
                      (befehl_starten(kennung), "Das Starten des Containers")):
        _pruefen(_lauf(ausfuehren, argv, ZEIT_BEFEHL_S), was)


def antwortet(adresse: str, port: int, zeitgrenze_s: float = 40,
              abrufen: Optional[Callable[[str], int]] = None,
              schlafen: Callable[[float], Any] = time.sleep) -> Optional[str]:
    """None, wenn ``GET /health`` 200 liefert; sonst ein Satz mit dem letzten Status."""
    url = f"http://{_adresse(adresse)}:{_port(port)}/health"
    abruf = abrufen or _abrufen
    ende = time.monotonic() + max(0.0, zeitgrenze_s)
    letzter = 0
    while True:
        letzter = abruf(url)
        if letzter == 200:
            return None
        if time.monotonic() >= ende:
            break
        schlafen(2)
    wie = "keine Verbindung" if letzter == 0 else f"Status {letzter}"
    return f"Der Space hat GET /health nicht mit 200 beantwortet ({wie})."


def entfernen(kennung: str, ausfuehren: Callable[..., Any] = prozesse.run) -> None:
    """Container weg, Datenbank-Rolle sperren; Volume und Abbild bleiben."""
    _rm_pruefen(_lauf(ausfuehren, befehl_weg(kennung), ZEIT_BEFEHL_S))   # schon weg ist kein Fehler
    _db_pruefen(_lauf(ausfuehren, befehl_db("sperren", kennung), ZEIT_BEFEHL_S), "sperren")


# --- Abruf ohne Proxy und ohne Weiterleitung -----------------------------------------------------

class _OhneWeiterleitung(urllib.request.HTTPRedirectHandler):
    """Folgt keiner Weiterleitung: ein 3xx bleibt als Status sichtbar."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # type: ignore[override]
        return None


_OEFFNER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _OhneWeiterleitung())


def _abrufen(url: str) -> int:
    """HTTP-Status von ``GET url``; bei Verbindungsfehler 0."""
    try:
        with _OEFFNER.open(url, timeout=5) as antwort:  # noqa: S310
            return int(antwort.status)
    except urllib.error.HTTPError as fehler:
        return int(fehler.code)
    except Exception:  # noqa: BLE001 - keine Verbindung
        return 0
