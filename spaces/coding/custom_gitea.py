"""Repository und Marke in Gitea fuer einen Custom Space.

Der geprueften Code eines Custom Space kommt in ein privates Repository der Gitea-Organisation
und bekommt dort eine Marke (``v1``, ``v2``, ...). Jede Befoerderung hat so ihren eigenen Commit
und ihre eigene Marke.

Das Token ist das einzige Geheimnis. Es reist nur in der Umgebung des git-Prozesses
(``umgebung_fuer_git``) und in der HTTP-Kopfzeile von ``_api``; es steht nie in einer
Befehlsliste, in einer Adresse, in einem Fehlertext oder in einem Rueckgabewert. Jeder Text aus
git- oder HTTP-Ausgabe laeuft durch ``_verdecken``.

Nur Standardbibliothek.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import stat
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from spaces.coding.space_form import KENNUNG_STRENG, MARKE_STRENG
from spaces.coding import prozess as prozesse

_log = logging.getLogger(__name__)

# Ueberall ausgelassen / nur im obersten Ordner des Projekts (dort liegen Testbericht und Laufzeitdaten).
AUSLASSEN = {"node_modules", ".git", "__pycache__", ".venv"}
AUSLASSEN_OBEN = {"coverage", "data"}
MAX_SEITEN = 100
MAX_DATEIEN = 5000
MAX_BYTES = 100 * 1024 * 1024
ZEIT_API_S = 20
ZEIT_GIT_S = 120

_GIT_NAME = "VibeMind Project Space"
_GIT_MAIL = "project-space@beispiel.invalid"


class GiteaFehler(Exception):
    """Ein Satz, der sagt, was in Gitea oder git nicht ging - nie mit Geheimnis."""


def einstellung() -> Tuple[str, str, str]:
    """``(url, org, token)`` aus der Umgebung; fehlt etwas, nennt der Satz nur den Namen der Variable."""
    werte = []
    for name in ("CODING_GITEA_URL", "CODING_GITEA_ORG", "CODING_GITEA_TOKEN"):
        wert = (os.environ.get(name) or "").strip()
        if not wert:
            raise GiteaFehler(f"Gitea ist nicht eingerichtet: {name} fehlt")
        if name == "CODING_GITEA_URL":
            try:
                netloc = urllib.parse.urlsplit(wert).netloc
            except ValueError:
                raise GiteaFehler(f"{name} ist keine gültige Adresse.") from None
            if "@" in netloc:
                raise GiteaFehler(f"{name} darf keine Zugangsdaten enthalten.")
        werte.append(wert)
    return werte[0].rstrip("/"), werte[1], werte[2]


def _verdecken(text: str, token: str) -> str:
    """Ersetzt das Token in ``text`` durch ``<verdeckt>``."""
    return text.replace(token, "<verdeckt>") if token else text


def _pruefen(kennung: str, marke: Optional[str] = None) -> None:
    if not isinstance(kennung, str) or not KENNUNG_STRENG.fullmatch(kennung):
        raise GiteaFehler("Die Kennung des Space ist ungültig.")
    if marke is not None and (not isinstance(marke, str) or not MARKE_STRENG.fullmatch(marke)):
        raise GiteaFehler("Die Marke ist ungültig.")


class _OhneWeiterleitung(urllib.request.HTTPRedirectHandler):
    """Folgt keiner Weiterleitung: ein 3xx bleibt als Status sichtbar (und das Token geht nie woandershin)."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # type: ignore[override]
        return None


# Ohne System-Proxy, ohne Weiterleitungen.
_OEFFNER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _OhneWeiterleitung())


def _api(methode: str, pfad: str, daten: Optional[Dict[str, Any]] = None) -> Tuple[int, Any]:
    """Ruft die Gitea-API; liefert (Status, JSON oder ``{}``). Ein HTTP-Fehlerstatus wird geliefert, nicht geworfen."""
    url, _org, token = einstellung()
    koerper = json.dumps(daten).encode("utf-8") if daten is not None else None
    anfrage = urllib.request.Request(url + pfad, data=koerper, method=methode)  # noqa: S310
    anfrage.add_header("Authorization", f"token {token}")
    anfrage.add_header("Accept", "application/json")
    if koerper is not None:
        anfrage.add_header("Content-Type", "application/json")
    try:
        with _OEFFNER.open(anfrage, timeout=ZEIT_API_S) as antwort:  # noqa: S310
            status, roh = int(antwort.status), antwort.read()
    except urllib.error.HTTPError as fehler:
        status, roh = int(fehler.code), b""
        try:
            roh = fehler.read()
        except Exception:  # noqa: BLE001
            pass
    except Exception as fehler:  # noqa: BLE001 - keine Verbindung
        raise GiteaFehler("Gitea ist nicht erreichbar: " + _verdecken(str(fehler), token)[:160]) from None
    try:
        return status, (json.loads(roh.decode("utf-8")) if roh else {})
    except (ValueError, UnicodeDecodeError):
        return status, {}


def umgebung_fuer_git(token: str) -> Dict[str, str]:
    """Umgebung fuer git: das Token reist als Kopfzeile, nicht in der Befehlszeile."""
    umgebung = dict(os.environ)
    umgebung.update({
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "http.extraHeader",
        "GIT_CONFIG_VALUE_0": f"Authorization: token {token}",
        "GIT_TERMINAL_PROMPT": "0",
    })
    return umgebung


def dateien(ziel: Path) -> List[Path]:
    """Alle Dateien unter ``ziel`` ohne Abhaengigkeiten, ``.git`` und Daten; mit Obergrenze."""
    gefunden: List[Path] = []
    gesamt = 0
    for ordner, unterordner, namen in os.walk(ziel):
        oben = Path(ordner) == Path(ziel)
        unterordner[:] = sorted(u for u in unterordner
                                if u not in AUSLASSEN and not (oben and u in AUSLASSEN_OBEN))
        for name in sorted(namen):
            pfad = Path(ordner) / name
            if pfad.is_symlink():
                continue
            gefunden.append(pfad)
            gesamt += pfad.stat().st_size
            if len(gefunden) > MAX_DATEIEN:
                raise GiteaFehler(f"Das Projekt hat mehr als {MAX_DATEIEN} Dateien und passt nicht ins Repository.")
            if gesamt > MAX_BYTES:
                raise GiteaFehler(f"Das Projekt ist größer als {MAX_BYTES // (1024 * 1024)} MB und passt nicht ins Repository.")
    return gefunden


def repo_sichern(kennung: str, titel: str, abrufen: Callable[..., Tuple[int, Any]] = _api) -> None:
    """Legt ``<org>/<kennung>`` privat an, wenn es fehlt."""
    _pruefen(kennung)
    _url, org, _token = einstellung()
    status, _ = abrufen("GET", f"/api/v1/repos/{urllib.parse.quote(org)}/{kennung}", None)
    if status == 200:
        return
    if status != 404:
        raise GiteaFehler(f"Gitea antwortet beim Prüfen des Repositorys mit Status {status}.")
    status, _ = abrufen("POST", f"/api/v1/orgs/{urllib.parse.quote(org)}/repos",
                        {"name": kennung, "description": titel, "private": True, "auto_init": False})
    if status != 201:
        raise GiteaFehler(f"Gitea hat das Repository nicht angelegt (Status {status}).")


def naechste_marke(kennung: str, abrufen: Callable[..., Tuple[int, Any]] = _api) -> str:
    """``v<hoechste vorhandene Zahl + 1>``; Marken, die nicht ``v<1-4 Ziffern>`` sind, zaehlen nicht."""
    _pruefen(kennung)
    _url, org, _token = einstellung()
    hoechste, je_seite = 0, 50
    for seite in range(1, MAX_SEITEN + 1):
        status, liste = abrufen(
            "GET", f"/api/v1/repos/{urllib.parse.quote(org)}/{kennung}/tags?page={seite}&limit={je_seite}", None)
        if status != 200 or not isinstance(liste, list):
            raise GiteaFehler(f"Gitea antwortet beim Lesen der Marken mit Status {status}.")
        for eintrag in liste:
            name = eintrag.get("name") if isinstance(eintrag, dict) else None
            if isinstance(name, str) and MARKE_STRENG.fullmatch(name):
                hoechste = max(hoechste, int(name[1:]))
        if len(liste) < je_seite:   # leere oder kurze Seite: das war die letzte
            return f"v{hoechste + 1}"
    raise GiteaFehler(f"Gitea liefert mehr als {MAX_SEITEN} Seiten Marken; das ist nicht plausibel.")


# Nur die Texte, die "leer oder noch nicht da" heissen; ein blosses "not found" (z. B. ein fehlendes Programm
# oder ein anderer Pfad) gehoert nicht dazu.
_KLON_LEER_ODER_FEHLT = (
    re.compile(r"remote branch .{1,200} not found"),
    re.compile(r"repository .{1,300} not found"),
    re.compile(r"returned error: 404"),
    re.compile(r"does not appear to be a git repository"),
    re.compile(r"empty repository"),
)


def _klon_leer_oder_fehlt(code: int, fehlertext: str) -> bool:
    """True, wenn ein gescheiterter Klon nur heisst: das Repository ist leer oder noch nicht da.

    Ein erfolgreicher Klon (Code 0, auch der eines leeren Repositorys mit Warnung) ist kein Fall dafuer.
    Erkannt werden die git-Texte: ``Remote branch ... not found``, ``repository ... not found``,
    ``returned error: 404``, ``does not appear to be a git repository``, ``empty repository``.
    """
    if code == 0:
        return False
    klein = (fehlertext or "").lower()
    return any(muster.search(klein) for muster in _KLON_LEER_ODER_FEHLT)


def _loeschen(pfad: Path) -> None:
    """Entfernt Datei oder Ordner, auch Schreibgeschuetztes (git-Objekte unter Windows)."""
    def schreibbar(funktion: Callable[[str], Any], name: str, _fehler: Any) -> None:
        os.chmod(name, stat.S_IWRITE)
        funktion(name)
    if pfad.is_dir() and not pfad.is_symlink():
        if sys.version_info >= (3, 12):   # ``onerror`` ist ab 3.12 veraltet, ``onexc`` hat dieselbe Form
            shutil.rmtree(pfad, onexc=schreibbar)
        else:
            shutil.rmtree(pfad, onerror=schreibbar)
    else:
        try:
            pfad.unlink()
        except PermissionError:
            os.chmod(pfad, stat.S_IWRITE)
            pfad.unlink()


def hochladen(ziel: Path, kennung: str, marke: str, auftrag_id: str,
              ausfuehren: Callable[..., Any] = prozesse.run) -> str:
    """Setzt den Stand von ``ziel`` als Commit mit Marke ins Repository; liefert die Commit-Kennung."""
    _pruefen(kennung, marke)
    url, org, token = einstellung()
    adresse = f"{url}/{org}/{kennung}.git"
    umgebung = umgebung_fuer_git(token)
    quellen = dateien(ziel)
    wurzel = Path(tempfile.mkdtemp(prefix="custom-gitea-"))
    arbeit = wurzel / "arbeit"

    def git(schritt: str, *args: str, cwd: Path, pflicht: bool = True) -> Any:
        befehl = ["git", "-c", "credential.helper=", "-c", f"user.name={_GIT_NAME}", "-c", f"user.email={_GIT_MAIL}", *args]
        try:
            ergebnis = ausfuehren(befehl, cwd=str(cwd), env=umgebung, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=ZEIT_GIT_S, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise GiteaFehler(f"git {schritt} hat die Zeitgrenze von {ZEIT_GIT_S} s überschritten.") from None
        except OSError as fehler:
            raise GiteaFehler(f"git {schritt} ließ sich nicht starten: " + _verdecken(str(fehler), token)[:160]) from None
        if pflicht and ergebnis.returncode != 0:
            ausgabe = _verdecken(f"{ergebnis.stderr or ''} {ergebnis.stdout or ''}".strip(), token)
            ausgabe = " ".join(ausgabe.split())[:300]
            raise GiteaFehler(f"git {schritt} ist fehlgeschlagen (Code {ergebnis.returncode}): {ausgabe}".rstrip(": "))
        return ergebnis

    try:
        geklont = git("clone", "clone", "--depth", "1", adresse, str(arbeit), cwd=wurzel, pflicht=False)
        arbeit.mkdir(parents=True, exist_ok=True)
        if geklont.returncode == 0:
            # Ein leeres Repository klont ohne Zweig; der Zweig heisst immer main.
            git("checkout", "checkout", "-B", "main", cwd=arbeit)
        elif _klon_leer_oder_fehlt(geklont.returncode, str(geklont.stderr or "")):
            git("init", "init", "-b", "main", cwd=arbeit)
            git("remote", "remote", "add", "origin", adresse, cwd=arbeit)
        else:
            ausgabe = " ".join(_verdecken(str(geklont.stderr or ""), token).split())[:300]
            raise GiteaFehler(f"git clone ist fehlgeschlagen (Code {geklont.returncode}): {ausgabe}")
        for eintrag in arbeit.iterdir():
            if eintrag.name != ".git":
                _loeschen(eintrag)
        for quelle in quellen:
            relativ = quelle.relative_to(ziel)
            stelle = arbeit / relativ
            stelle.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(quelle, stelle)
        git("add", "add", "-A", cwd=arbeit)
        git("commit", "commit", "--allow-empty", "-m", f"Stand {marke} aus Auftrag {auftrag_id}", cwd=arbeit)
        git("tag", "tag", marke, cwd=arbeit)
        git("push", "push", "origin", "main", "--tags", cwd=arbeit)
        kopf = git("rev-parse", "rev-parse", "--short", "HEAD", cwd=arbeit)
        return str(kopf.stdout or "").strip()
    finally:
        try:
            if wurzel.exists():
                _loeschen(wurzel)
        except OSError as fehler:
            _log.warning("Temp-Ordner %s blieb stehen: %s", wurzel, _verdecken(str(fehler), token))
