"""Wegwerf-Heimordner von Hermes, einer je Sitzung der Regie oder des Pruefers.

``heim_bauen`` schreibt ``config.yaml`` und ``SOUL.md`` aus der Vorlage ``profile/video-<rolle>/`` in einen leeren
Ordner. Der Aufrufer nimmt dafuer ``<lauf>/heim/<rolle>-<n>`` und setzt danach ``HERMES_HOME`` darauf; ein neuer Ordner
ist ein frisches Gespraech.

Der Werkzeug-Server bekommt seine Umgebung nur aus der ``config.yaml`` (Hermes reicht ihm sonst nur Namen des Systems
weiter). Darum steht darin alles, was er liest, und nie ein Geheimnis: ``UMGEBUNG_NAMEN`` ist eine Erlaubnisliste.
"""

from __future__ import annotations

import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from spaces.marketing.claw.stilprofil import ENV as STIL_VAR
from spaces.video.regie.probe.hermes_heim import MODELL, zugang_pruefen
from spaces.video.regie.skills.ablage import ABLAGE_VAR
from spaces.video.regie.skills.grenzen import SZENEN_MAX

from .lauf import ARBEIT_VAR, DECKEL, Lauf, deckel
from .server import LAUF_VAR, ROLLE_VAR, ROLLEN, SERVER_NAME, dienst_fuer, werkzeuge
from .vorgaben import WURZEL

# So viele Runden stehen in den Vorlagen: der Deckel fuer den laengsten Lauf. ``heim_bauen`` setzt den der Sitzung.
MAX_TURNS_VORLAGE = {rolle: deckel(rolle, SZENEN_MAX) for rolle in DECKEL}

# Was der Server beim Lesen, Annehmen und fuer Standbilder liest; Sprechen, Rendern und die Marketing-API macht er
# nie. Nie einen Namen aufnehmen, dessen Wert auf eine Schluesseldatei zeigt: ``GEHEIM`` prueft nur Namen, und mit dem
# Pfad kaeme der Server an das Geheimnis. Geschrieben wird genau diese Schreibweise, gross wie in ``os.environ``.
UMGEBUNG_NAMEN: tuple[str, ...] = (
    ARBEIT_VAR, ABLAGE_VAR, STIL_VAR, "WERKBANK_BILD_WURZELN", "WERKBANK_CODE_WURZELN",
    "PATH", "SYSTEMROOT", "LOCALAPPDATA", "TEMP", "USERPROFILE")
GEHEIM = ("KEY", "TOKEN", "SECRET", "PASS")

_PROFILE = Path(__file__).resolve().parents[1] / "profile"


def _umgebung(rolle: str, lauf: Lauf, umgebung: Mapping[str, str]) -> dict[str, str]:
    """Die Umgebung des Servers. ``PYTHONPATH`` kommt nie von aussen, sonst liefe womoeglich ein anderer Stand."""
    gesetzt = {name.upper(): wert for name, wert in umgebung.items() if wert}     # wie Windows ohne Gross und klein
    werte = {name: gesetzt[name.upper()] for name in UMGEBUNG_NAMEN if name.upper() in gesetzt}
    werte |= {"PYTHONPATH": str(WURZEL), "PYTHONUTF8": "1", LAUF_VAR: str(lauf.ordner), ROLLE_VAR: rolle}
    if any(wort in name.upper() for name in werte for wort in GEHEIM):
        raise ValueError("Ein Name in der Umgebung des Werkzeug-Servers steht für ein Geheimnis.")
    return werte


def heim_bauen(ziel: Path, *, rolle: str, lauf: Lauf, zugang_url: str, python: str, max_turns: int,
               umgebung: Mapping[str, str]) -> Path:
    """Schreibt ``ziel/config.yaml`` und ``ziel/SOUL.md`` und gibt ``ziel`` zurueck.

    ``python`` startet den Werkzeug-Server; aus ``umgebung`` kommt nur, was in ``UMGEBUNG_NAMEN`` steht. ``ValueError``,
    bevor etwas geschrieben ist: unbekannte Rolle, keine Runde, ein Zugang, der nicht mit ``http`` auf
    ``127.0.0.1`` zeigt, oder ein ``ziel``, das schon etwas enthaelt.
    """
    if rolle not in ROLLEN:
        raise ValueError(f"Die Rolle ist {' oder '.join(ROLLEN)}.")
    if max_turns < 1:
        raise ValueError("Eine Sitzung braucht mindestens eine Runde.")
    zugang_pruefen(zugang_url)
    neu = not ziel.exists()
    if not neu and (not ziel.is_dir() or any(ziel.iterdir())):
        raise ValueError("Der Heimordner ist nicht leer.")
    profil = _PROFILE / f"video-{rolle}"
    config: dict[str, Any] = yaml.safe_load((profil / "config.yaml").read_text(encoding="utf-8"))
    config["model"].update(default=MODELL, base_url=zugang_url)
    config["agent"]["max_turns"] = max_turns
    server = config["mcp_servers"][SERVER_NAME]
    server.update(command=python, env=_umgebung(rolle, lauf, umgebung))
    nur_aussagen = dienst_fuer(lauf, rolle).nur_aussagen        # wie der Server beim Start dieser Sitzung
    server["tools"]["include"] = [werkzeug["name"] for werkzeug in
                                  werkzeuge(rolle, lauf.daten.bildweg, nur_aussagen=nur_aussagen)]
    if neu:
        ziel.mkdir(parents=True)      # ist er inzwischen da, gehoert er einer anderen Sitzung: FileExistsError
    text = yaml.safe_dump(config, sort_keys=False, allow_unicode=True, default_flow_style=False)
    (ziel / "config.yaml").write_text(text, encoding="utf-8")
    shutil.copyfile(profil / "SOUL.md", ziel / "SOUL.md")
    return ziel
