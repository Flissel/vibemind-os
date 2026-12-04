"""OpenFang-Anbindung eines Custom Space: Integrations-Vorlage, Integration und Agent anlegen und wieder entfernen.

Beim Befoerdern eines Space schreibt ``anbinden`` eine Vorlage (``<id>.toml``) in den Vorlagen-Ordner, den
OpenFang liest, laesst OpenFang die Vorlagen neu laden, legt die Integration an und erzeugt den Agenten
``space-<kennung>``. ``abbinden`` raeumt alles wieder weg. Die Pfade und Formen der HTTP-Schnittstelle stammen
aus OpenFangs ``server.rs``/``routes.rs`` (siehe Bericht zu Aufgabe 4).

Umgebung (nie ausgegeben, Meldungen nennen nur Namen):
  OPENFANG_URL              nur ``http(s)://127.0.0.1[:Port]`` oder ``localhost[:Port]``, ohne Pfad
                            (Vorgabe ``http://127.0.0.1:4200`` wie in dienst und pipeline)
  OPENFANG_API_KEY          Bearer-Schluessel; wird nur im Aufruf-Kopf benutzt, nie geloggt
  CODING_OPENFANG_VORLAGEN  Ordner der Integrations-Vorlagen (muss es geben, liegt ausserhalb des Repos)
  CODING_SPACE_AGENT_MODELL Datei mit nur dem ``[model]``-Block fuer den Agenten

Nur Standardbibliothek.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import re
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from spaces.coding.space_form import KENNUNG_STRENG

_log = logging.getLogger(__name__)

ZEITLIMIT_S = 20
MAX_ANTWORT = 2 * 1024 * 1024   # API-Antworten (Agentenliste); die 64 KB gelten fuer Werkzeugantworten, nicht hier
MAX_MODELL = 4096

ERLAUBTE_HOSTS = ("127.0.0.1", "localhost")
# OpenFangs IntegrationCategory kennt kein "custom" (nur devtools, productivity, ..., design); eine Vorlage mit
# unbekannter Kategorie wird nicht geladen. "devtools" ist die nuechternste gueltige.
KATEGORIE = "devtools"

MAX_TITEL = 80
GRUND_MCP = "OpenFang erreicht den MCP-Weg des Space nicht."
_URL = re.compile(r"https?://[A-Za-z0-9.-]{1,100}(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]{0,100})?")
_WORT = re.compile(r"[A-Za-z0-9_-]{1,60}")
_MODELL_VERBOTEN = re.compile(r"api[_-]?key|secret|password|passwort|authorization|bearer|sk-[A-Za-z0-9]{8,}",
                              re.IGNORECASE)

Senden = Callable[[str, str, Optional[Dict[str, Any]]], Tuple[Optional[int], str]]


class AnbindungFehler(Exception):
    """Ein Satz, der sagt, was bei OpenFang nicht ging - nie mit Werten aus der Umgebung."""


# --- Namen -------------------------------------------------------------------------------------

def _kennung(kennung: Any) -> str:
    if not isinstance(kennung, str) or not KENNUNG_STRENG.fullmatch(kennung):
        raise AnbindungFehler("Die Kennung des Space ist ungültig.")
    return kennung


def integration_id(kennung: str) -> str:
    """``custom-<kennung>``. OpenFang erlaubt in Vorlagen-Kennungen nur a-z, 0-9 und ``-``: der Unterstrich der
    Kennung wird zum Bindestrich (der Werkzeugname macht ihn wieder zum Unterstrich, siehe ``voller_name``)."""
    return "custom-" + _kennung(kennung).replace("_", "-")


def agent_name(kennung: str) -> str:
    return "space-" + _kennung(kennung)


def voller_name(kennung: str, wort: str) -> str:
    """Voller OpenFang-Name eines Werkzeugs: ``mcp_custom_<kennung>_<wort>``, klein, ``-`` wird ``_``."""
    if not isinstance(wort, str) or not _WORT.fullmatch(wort):
        raise AnbindungFehler("Der Name eines Werkzeugs ist ungültig.")
    return f"mcp_custom_{_kennung(kennung)}_{wort}".lower().replace("-", "_")


# --- TOML --------------------------------------------------------------------------------------

def _toml_text(wert: str) -> str:
    """Ein TOML-Basis-String; Anfuehrungszeichen, Backslash und Steuerzeichen werden maskiert."""
    teile: List[str] = []
    for zeichen in wert:
        if zeichen == "\\":
            teile.append("\\\\")
        elif zeichen == '"':
            teile.append('\\"')
        elif zeichen == "\n":
            teile.append("\\n")
        elif 0xD800 <= ord(zeichen) <= 0xDFFF:
            teile.append("�")   # einzelnes Surrogat: ersetzen, nie als \uD8xx ausgeben
        elif ord(zeichen) < 0x20 or ord(zeichen) == 0x7F:
            teile.append(f"\\u{ord(zeichen):04x}")
        else:
            teile.append(zeichen)
    return '"' + "".join(teile) + '"'


def _titel(kennung: str, titel: Any) -> str:
    """Der Titel fuer die Vorlage: druckbarer Text mit 1 bis ``MAX_TITEL`` Zeichen (``_toml_text`` maskiert
    Anfuehrungszeichen und Backslash); sonst die Kennung - ein Titel verhindert nie die Anbindung."""
    if isinstance(titel, str) and 0 < len(titel) <= MAX_TITEL and titel.isprintable() and titel.strip():
        return titel
    return kennung


def vorlage_text(kennung: str, titel: str, url: str) -> str:
    """Die Integrations-Vorlage (TOML). Die Adresse nur aus erlaubten Zeichen, sonst ``AnbindungFehler``; ein
    Titel, der nicht passt, wird durch die Kennung ersetzt."""
    kennung_id = integration_id(kennung)
    titel = _titel(kennung, titel)
    if not isinstance(url, str) or not _URL.fullmatch(url):
        raise AnbindungFehler("Die Adresse des Space-Dienstes ist für die Vorlage nicht erlaubt.")
    return (f"id = {_toml_text(kennung_id)}\n"
            f"name = {_toml_text(titel)}\n"
            f"description = {_toml_text('Custom Space ' + titel)}\n"
            f"category = {_toml_text(KATEGORIE)}\n"
            f"\n[transport]\ntype = \"http\"\nurl = {_toml_text(url)}\n"
            f"\n[catalog]\nadmission = \"admitted\"\n")


def _modell_pruefen(modell_toml: Any) -> str:
    """Der ``[model]``-Block als Text: nur diese eine Tabelle, gueltiges TOML, kein Schluessel."""
    if not isinstance(modell_toml, str) or not modell_toml.strip() or len(modell_toml) > MAX_MODELL:
        raise AnbindungFehler("Der Modellblock des Agenten fehlt oder ist zu groß.")
    text = modell_toml.strip()
    kopfzeilen = [z.strip() for z in text.splitlines() if z.strip().startswith("[")]
    if kopfzeilen != ["[model]"] or not text.startswith("[model]"):
        raise AnbindungFehler("Der Modellblock des Agenten muss genau die Tabelle [model] enthalten.")
    if _MODELL_VERBOTEN.search(text):
        raise AnbindungFehler("Der Modellblock des Agenten darf keinen Schlüssel enthalten.")
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        raise AnbindungFehler("Der Modellblock des Agenten ist kein gültiges TOML.") from None
    return text


def manifest_text(kennung: str, vorschau: Dict[str, Any], modell_toml: str) -> str:
    """Das Agenten-Manifest (TOML) mit den vollen Werkzeugnamen und genau dem einen MCP-Server des Space."""
    name = agent_name(kennung)
    server = integration_id(kennung)
    auftrag = vorschau.get("auftrag") if isinstance(vorschau, dict) else None
    werkzeuge = vorschau.get("werkzeuge") if isinstance(vorschau, dict) else None
    if not isinstance(auftrag, str) or not auftrag.strip() or not isinstance(werkzeuge, list):
        raise AnbindungFehler("Die Vorschau des Agenten ist unvollständig.")
    namen = [voller_name(kennung, w.get("name") if isinstance(w, dict) else None) for w in werkzeuge]
    modell = _modell_pruefen(modell_toml)
    tags = ["vibemind", "brain-routed", f"space:custom.{kennung}"]
    return (f"name = {_toml_text(name)}\n"
            f"version = \"0.1.0\"\n"
            f"description = {_toml_text(auftrag.strip())}\n"
            f"author = \"vibemind\"\n"
            f"module = \"builtin:chat\"\n"
            f"tags = [{', '.join(_toml_text(t) for t in tags)}]\n"
            f"mcp_servers = [{_toml_text(server)}]\n"
            f"\n{modell}\n"
            f"\n[capabilities]\n"
            f"tools = [{', '.join(_toml_text(n) for n in namen)}]\n"
            f"network = []\n")


# --- Umgebung ----------------------------------------------------------------------------------

OPENFANG_VORGABE = "http://127.0.0.1:4200"

def konfiguration(umgebung: Mapping[str, str]) -> Tuple[str, str]:
    """(Basisadresse, Schluessel) aus der Umgebung; Meldungen nennen nur den Variablennamen.

    Ohne ``OPENFANG_URL`` gilt dieselbe Vorgabe wie in ``dienst`` und ``pipeline`` (``OPENFANG_VORGABE``)."""
    if not umgebung.get("OPENFANG_API_KEY", "").strip():
        raise AnbindungFehler("OPENFANG_API_KEY fehlt.")
    adresse = (umgebung.get("OPENFANG_URL", "").strip() or OPENFANG_VORGABE).rstrip("/")
    try:
        teile = urllib.parse.urlsplit(adresse)
        host = teile.hostname
        _ = teile.port   # loest bei ungueltigem Port ValueError aus
    except ValueError:
        raise AnbindungFehler("OPENFANG_URL ist keine gültige Adresse.") from None
    if (teile.scheme not in ("http", "https") or host not in ERLAUBTE_HOSTS or teile.username is not None
            or teile.password is not None or teile.path or teile.query or teile.fragment):
        raise AnbindungFehler("OPENFANG_URL: nur http(s)://127.0.0.1[:Port] oder localhost[:Port] ohne Pfad ist erlaubt.")
    return adresse, umgebung["OPENFANG_API_KEY"].strip()


def _vorlagen_ordner() -> Path:
    roh = os.environ.get("CODING_OPENFANG_VORLAGEN", "").strip()
    if not roh:
        raise AnbindungFehler("CODING_OPENFANG_VORLAGEN fehlt.")
    ordner = Path(roh)
    if not ordner.is_dir():
        raise AnbindungFehler("CODING_OPENFANG_VORLAGEN zeigt auf keinen vorhandenen Ordner.")
    return ordner


def _modell_lesen() -> str:
    roh = os.environ.get("CODING_SPACE_AGENT_MODELL", "").strip()
    if not roh:
        raise AnbindungFehler("CODING_SPACE_AGENT_MODELL fehlt.")
    try:
        return Path(roh).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise AnbindungFehler("CODING_SPACE_AGENT_MODELL ist nicht lesbar.") from None


# --- Aufrufe -----------------------------------------------------------------------------------

class _KeinRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


def _standard_senden() -> Senden:
    """Das echte ``senden`` nach ``konfiguration(os.environ)``: kein Proxy, keine Weiterleitung, 20 s."""
    basis, schluessel = konfiguration(os.environ)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _KeinRedirect())

    def senden(methode: str, pfad: str, koerper: Optional[Dict[str, Any]] = None) -> Tuple[Optional[int], str]:
        kopf = {"Accept": "application/json", "Authorization": f"Bearer {schluessel}"}
        daten = None
        if koerper is not None:
            daten = json.dumps(koerper).encode("utf-8")
            kopf["Content-Type"] = "application/json"
        anfrage = urllib.request.Request(f"{basis}{pfad}", data=daten, headers=kopf, method=methode)
        try:
            with opener.open(anfrage, timeout=ZEITLIMIT_S) as antwort:
                return antwort.status, antwort.read(MAX_ANTWORT).decode("utf-8", errors="replace")
        except urllib.error.HTTPError as fehler:
            try:
                return fehler.code, fehler.read(MAX_ANTWORT).decode("utf-8", errors="replace")
            finally:
                fehler.close()
        except (OSError, ValueError, http.client.HTTPException):
            return None, ""

    return senden


def _fehler(schritt: str, status: Optional[int]) -> AnbindungFehler:
    """Ein Satz ohne Antworttext (der koennte Werte enthalten): nur Schritt und Status."""
    if status is None:
        return AnbindungFehler(f"OpenFang ist nicht erreichbar ({schritt}).")
    if status in (401, 403):
        return AnbindungFehler(f"OpenFang lehnt den Schlüssel ab (OPENFANG_API_KEY; {schritt}).")
    return AnbindungFehler(f"OpenFang antwortet mit Status {status} ({schritt}).")


def _json(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return None


def _agenten_mit_name(senden: Senden, name: str) -> List[str]:
    """Kennnummern aller Agenten dieses Namens. ``GET /api/agents``: bare Liste (oder Objekt mit ``agents``)."""
    status, text = senden("GET", "/api/agents", None)
    if status != 200:
        raise _fehler("Agentenliste", status)
    daten = _json(text)
    liste = daten.get("agents") if isinstance(daten, dict) else daten
    if not isinstance(liste, list):
        raise AnbindungFehler("OpenFang liefert keine gültige Agentenliste.")
    treffer: List[str] = []
    for agent in liste:
        if isinstance(agent, dict) and str(agent.get("name") or "").lower() == name.lower():
            nummer = agent.get("id")
            if isinstance(nummer, str) and nummer.strip():
                treffer.append(nummer.strip())
    return treffer


def _ids(senden: Senden, pfad: str, feld: str) -> List[str]:
    """Die ``id`` aller Eintraege der Liste ``feld`` unter ``pfad`` (GET); leer bei jedem Fehler."""
    status, text = senden("GET", pfad, None)
    daten = _json(text) if status == 200 else None
    liste = daten.get(feld) if isinstance(daten, dict) else None
    if not isinstance(liste, list):
        return []
    return [e["id"] for e in liste if isinstance(e, dict) and isinstance(e.get("id"), str)]


def _vorlage_bekannt(senden: Senden, integration: str) -> bool:
    """Kennt OpenFang die Vorlage (``GET /api/integrations/available``, nur lesen)?"""
    return integration in _ids(senden, "/api/integrations/available", "integrations")


def _installiert(senden: Senden, integration: str) -> bool:
    """Ist die Integration installiert (``GET /api/integrations``, nur lesen)?"""
    return integration in _ids(senden, "/api/integrations", "installed")


def _agenten_loeschen(senden: Senden, name: str) -> None:
    for nummer in _agenten_mit_name(senden, name):
        status, _text = senden("DELETE", "/api/agents/" + urllib.parse.quote(nummer, safe=""), None)
        if status not in (200, 204, 404):   # 404 = schon weg
            raise _fehler("Agent entfernen", status)


def _vorlage_schreiben(ziel: Path, text: str) -> None:
    """Atomar: Temp-Datei im selben Ordner (Endung ``.tmp``, OpenFang liest nur ``.toml``), dann ``os.replace``."""
    temp = ziel.with_name(f".{ziel.name}.tmp")
    try:
        temp.write_text(text, encoding="utf-8", newline="\n")
        os.replace(temp, ziel)
    except OSError:
        try:
            temp.unlink()
        except OSError:
            pass
        raise AnbindungFehler("Die Integrations-Vorlage konnte nicht geschrieben werden.") from None


# --- Offentlich --------------------------------------------------------------------------------

def anbinden(kennung: str, titel: str, url: str, vorschau: Dict[str, Any],
             senden: Optional[Senden] = None) -> Dict[str, Any]:
    """Vorlage schreiben, Vorlagen neu laden, Integration anlegen, alten Agenten gleichen Namens ersetzen.
    Gibt ``{"integration", "agent", "agent_id"}`` zurueck. Erreicht OpenFang den MCP-Weg nicht (``GRUND_MCP``)
    oder scheitert danach ein Schritt, entsteht kein Agent und die Integration wird wieder abgeraeumt."""
    _kennung(kennung)
    ordner = _vorlagen_ordner()
    integration = integration_id(kennung)
    name = agent_name(kennung)
    vorlage = vorlage_text(kennung, titel, url)
    manifest = manifest_text(kennung, vorschau, _modell_lesen())
    senden = senden or _standard_senden()

    _vorlage_schreiben(ordner / f"{integration}.toml", vorlage)
    # OpenFang liest Vorlagen-Ordner nur beim Start und bei /reload; ohne Neuladen ist die Vorlage unbekannt (404).
    # Reload liest zuerst die Ordner und verbindet danach jeden noch nicht verbundenen MCP-Server, nacheinander und
    # ohne eigenes Zeitlimit: ein haengender fremder Server laesst den Aufruf in ``ZEITLIMIT_S`` laufen. Dann zaehlt,
    # ob die Vorlage trotzdem bekannt ist.
    status, _text = senden("POST", "/api/integrations/reload", None)
    if status is None and _vorlage_bekannt(senden, integration):
        _log.warning("OpenFang: Neuladen ohne Antwort, die Vorlage %s ist aber geladen", integration)
    elif status != 200:
        raise _fehler("Vorlagen neu laden", status)
    status, text = senden("POST", "/api/integrations/add", {"id": integration})
    if status is None and _installiert(senden, integration):
        # ``add`` installiert zuerst und verbindet danach wie reload; ohne Antwort weiter wie "schon installiert":
        # reconnect verbindet nur diese Integration.
        _log.warning("OpenFang: Anlegen ohne Antwort, die Integration %s ist aber installiert", integration)
        status, text = 409, ""
    if status == 409 and "not_admitted" in text:
        raise AnbindungFehler("OpenFang hat die Integration nicht zugelassen.")
    if status not in (200, 201, 409):
        raise _fehler("Integration anlegen", status)
    try:
        _verbindung_pruefen(senden, integration, status, text, len(_werkzeuge_der_vorschau(vorschau)))
        _agenten_loeschen(senden, name)
        status, text = senden("POST", "/api/agents", {"manifest_toml": manifest})
        if status not in (200, 201):
            raise _fehler("Agent anlegen", status)
        daten = _json(text)
        nummer = daten.get("agent_id") if isinstance(daten, dict) else None
        if not isinstance(nummer, str) or not nummer.strip():
            raise AnbindungFehler("OpenFang hat keine Kennnummer für den Agenten geliefert.")
    except AnbindungFehler:
        # Die Integration steht in OpenFang und zeigt auf den Space; ohne Agent soll nichts davon bleiben.
        try:
            abbinden(kennung, senden)
        except AnbindungFehler as weg:
            _log.warning("OpenFang: Abräumen von %s nach dem Fehler gescheitert: %s", integration, weg)
        raise
    _log.info("OpenFang: %s und %s angelegt", integration, name)
    return {"integration": integration, "agent": name, "agent_id": nummer.strip()}


def _werkzeuge_der_vorschau(vorschau: Dict[str, Any]) -> List[Any]:
    """Die Werkzeuge der Vorschau (die ``manifest_text`` schon geprueft hat)."""
    werkzeuge = vorschau.get("werkzeuge") if isinstance(vorschau, dict) else None
    return list(werkzeuge) if isinstance(werkzeuge, list) else []


def _verbindung_pruefen(senden: Senden, integration: str, status: Optional[int], text: str, soll: int) -> None:
    """Erreicht OpenFang den MCP-Weg? Neu angelegt (201): ``connected`` darf nicht ``false`` sein. Schon
    installiert (409): reload verbindet nur noch nicht verbundene Server, Werkzeuge und Adresse aendern sich nur
    ueber reconnect (200 ``{"status", "tool_count"}``); eine genannte Werkzeugzahl muss ``soll`` sein."""
    if status == 409:
        status, text = senden("POST", f"/api/integrations/{urllib.parse.quote(integration, safe='')}/reconnect", None)
        if status != 200:
            raise _fehler("Integration neu verbinden", status)
        antwort = _json(text)
        zahl = antwort.get("tool_count") if isinstance(antwort, dict) else None
        if isinstance(zahl, int) and not isinstance(zahl, bool) and zahl != soll:
            _log.warning("OpenFang: Integration %s meldet %d statt %d Werkzeuge", integration, zahl, soll)
            raise AnbindungFehler(GRUND_MCP)
        return
    antwort = _json(text)
    if isinstance(antwort, dict) and antwort.get("connected") is False:
        _log.warning("OpenFang: Integration %s ist nicht verbunden", integration)
        raise AnbindungFehler(GRUND_MCP)


def abbinden(kennung: str, senden: Optional[Senden] = None) -> None:
    """Agent loeschen, Integration entfernen, Vorlage loeschen. Was schon fehlt, ist gut."""
    _kennung(kennung)
    integration = integration_id(kennung)
    senden = senden or _standard_senden()

    _agenten_loeschen(senden, agent_name(kennung))
    status, _text = senden("DELETE", "/api/integrations/" + urllib.parse.quote(integration, safe=""), None)
    if status not in (200, 204, 404):
        raise _fehler("Integration entfernen", status)
    try:
        roh = os.environ.get("CODING_OPENFANG_VORLAGEN", "").strip()
        if roh:
            (Path(roh) / f"{integration}.toml").unlink(missing_ok=True)
    except OSError:
        raise AnbindungFehler("Die Integrations-Vorlage konnte nicht gelöscht werden.") from None
    _log.info("OpenFang: %s und %s entfernt", integration, agent_name(kennung))
