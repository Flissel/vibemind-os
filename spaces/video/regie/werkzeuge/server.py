"""Die Werkzeuge der Regie und des Pruefers: ein MCP-Server ueber stdio, nur fuer einen Lauf und eine Rolle.

Hermes startet ihn je Sitzung als Kindprozess (``python -m spaces.video.regie.werkzeuge.server``); anders kommt kein
Agent an einen Lauf. Den Ordner des Laufs und die Rolle nennt die Umgebung (``LAUF_VAR``, ``ROLLE_VAR``), alles Weitere
steht im Lauf. Kein Werkzeug nimmt eine Marke, einen Skill, einen Pfad oder eine Stimme als Angabe entgegen. In den
Folien einer Szene stehen Dateinamen, aber nur relativ zu freigegebenen Ordnern; das pruefen nicht die Schemata hier,
sondern ``texte.szenen_abgeben`` und vor dem Bauen noch einmal ``bauen`` (``video_bild`` und ``video_code``).

Beginnt eine Sitzung der Regie im Schritt der Aussagenliste, hat sie bis zu ihrem Ende nur ``NUR_AUSSAGEN``, und ist die
Liste angenommen, sagt ihr auch ``auftrag_lesen`` nur noch, dass sie enden soll: Das Konzept schreibt danach eine
frische Sitzung, die den Volltext der Fachquellen nie gesehen hat.

Was ein Aufruf antwortet:

- angenommen: das Ergebnis als JSON, bei ``bild_ansehen`` davor die Bilder
- ``Abgelehnt``: ``{"abgelehnt": [Saetze]}``; der Agent soll genau diese Saetze beheben
- ``LaufFehler``: Der Lauf haelt an, ``{"angehalten": Satz}``
- jede andere Ausnahme: ``{"fehler": INTERNER_FEHLER}``; nur ihr Typ steht auf stderr und im Protokoll

Jeder Aufruf schreibt eine Zeile ins Protokoll des Laufs, nie Texte. stdout gehoert allein dem JSON-RPC: Als Programm
legt der Server es noch vor den schweren Importen beiseite.
"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import logging
import os
import re
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO


def _ausgabe_trennen() -> BinaryIO:
    """Der Weg zu Hermes, als eigener Dateideskriptor. Danach zeigen Deskriptor 1 und ``print`` auf stderr: Was fremde
    Module, C-Code und Kindprozesse ausgeben, stoert das JSON-RPC nicht."""
    ausgabe = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return ausgabe


_AUSGABE = _ausgabe_trennen() if __name__ == "__main__" else None      # vor den Importen, die ausgeben koennten

from . import bauen  # noqa: E402

# privat in befund.py; bild_ansehen gilt genau dann, wenn auch ein Befund dran ist
from .befund import (AUSSEHEN, OHNE_SKILL, TREFFER, _bereit, befund_abgeben, felder_fehler,  # noqa: E402
                     pruefstoff_lesen)
from .bauteile import Bauteile  # noqa: E402
from .lauf import AUSSAGEN, Abgelehnt, Lauf, LaufFehler  # noqa: E402
from .texte import (SZENEN_JE_ABGABE, auftrag_lesen, aussagen_abgeben, gliederung_abgeben,  # noqa: E402
                    konzept_abgeben, liste_lesen, szenen_abgeben)

LOG = logging.getLogger(__name__)

SERVER_NAME = "regie"               # unter diesem Namen steht er auch in den Profilen und in ``hermes mcp test``
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSION = "2024-11-05"
LAUF_VAR = "VIDEO_REGIE_LAUF"
ROLLE_VAR = "VIDEO_REGIE_ROLLE"

ROLLEN = {"regie": ("auftrag_lesen", "konzept_abgeben", "gliederung_abgeben", "szenen_abgeben"),
          "pruefer": ("pruefstoff_lesen", "befund_abgeben")}
NUR_AUSSAGEN = ("auftrag_lesen", "aussagen_abgeben")
NUR_MIT_BILDWEG = {"regie": (), "pruefer": ("bild_ansehen",)}

BILD_BREITE = 960
JPEG_GUETE = 85
INTERNER_FEHLER = "Interner Fehler im Werkzeug."


# --- Was das Modell sieht ------------------------------------------------------------------------------------------


def _werkzeug(name: str, beschreibung: str, **angaben: dict[str, Any]) -> dict[str, Any]:
    return {"name": name, "description": beschreibung,
            "inputSchema": {"type": "object", "properties": angaben, "required": list(angaben),
                            "additionalProperties": False}}


def _objekt(beschreibung: str, **felder: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "description": beschreibung, "properties": felder}


_TEXT, _WAHR = {"type": "string"}, {"type": "boolean"}
# Ohne ``items`` weisen Modell-Schnittstellen das Schema zurueck
_SAETZE, _OBJEKTE = {"type": "array", "items": _TEXT}, {"type": "array", "items": {"type": "object"}}

_WERKZEUGE = {werkzeug["name"]: werkzeug for werkzeug in (
    _werkzeug("auftrag_lesen", "Zuerst aufrufen. Gibt Auftrag, Material, Regeln, die Formen aller Abgaben und den "
              "Stand des Laufs zurück; naechstes sagt, was jetzt dran ist."),
    _werkzeug("aussagen_abgeben", "Die Aussagenliste zu den Quellen abgeben, wenn auftrag_lesen das verlangt. Gibt "
              "zurück, dass sie angenommen ist, oder die Sätze, die zu beheben sind.",
              liste=_objekt("Form: regeln.formen.aussagen aus auftrag_lesen.", lernziele=_SAETZE, aussagen=_OBJEKTE)),
    _werkzeug("konzept_abgeben", "Das Konzept des Videos abgeben, wenn auftrag_lesen das verlangt. Gibt zurück, was "
              "als Nächstes dran ist, oder die Sätze, die zu beheben sind.",
              konzept=_objekt("Form: regeln.formen.konzept aus auftrag_lesen.", thema=_TEXT, hook=_TEXT,
                              kernaussage=_TEXT, stufen=_OBJEKTE, abschluss=_TEXT)),
    _werkzeug("gliederung_abgeben", "Die Gliederung abgeben, wenn naechstes das verlangt; oft entsteht sie von selbst "
              "aus dem Konzept. Gibt zurück, was als Nächstes dran ist, oder die Sätze, die zu beheben sind.",
              gliederung=_objekt("Form: regeln.formen.gliederung aus auftrag_lesen.", titel=_TEXT, hook=_TEXT,
                                 stufen=_OBJEKTE, fehlt=_SAETZE)),
    _werkzeug("szenen_abgeben", f"Offene Szenen abgeben, höchstens {SZENEN_JE_ABGABE} je Aufruf. Jede wird für sich "
              "angenommen oder abgelehnt. Gibt angenommene, abgelehnte (mit Sätzen) und noch offene Nummern zurück.",
              szenen={"type": "array", "description": "Die Szenen als Liste.", "items": _objekt(
                  "Form: eine Szene aus regeln.formen.szenen in auftrag_lesen.", nr={"type": "integer"},
                  sprechtext=_TEXT, bildart=_TEXT, bild={"type": "object"}, uebergang=_TEXT, belege=_OBJEKTE,
                  ohne_sachaussage=_WAHR, aendert_text=_WAHR, mischung=_OBJEKTE | {
                      "description": "Einschübe, nur wenn auftrag_lesen die Regel mischung nennt."},
                  bildplan={"type": "object", "description": (
                      "Nur im Bildfilm: Form in regeln.formen.szenen aus auftrag_lesen. motiv.text gibt es nur wenn "
                      "der Lauf bestellt, paar nur bei der Bewegung bildpaar.")})}),
    _werkzeug("pruefstoff_lesen", "Zuerst aufrufen. Gibt Konzept, alle Szenen, die Regeln und die Form des Befunds "
              "zurück."),
    _werkzeug("befund_abgeben", "Den einen Befund abgeben, wenn jede Szene geprüft ist. Gibt die Nummern zurück, die "
              "noch einmal geschrieben werden, oder die Sätze, die am Befund zu beheben sind.",
              befund=_objekt("Form: regeln.form aus pruefstoff_lesen. Alle Felder sind Pflicht.",
                             konzept={"type": "string", "enum": [*TREFFER]},
                             skill={"type": "string", "enum": [*TREFFER, OHNE_SKILL],
                                    "description": "Urteil, wie gut das Video die Anleitung trifft."},
                             aussehen={"type": "string", "enum": [*AUSSEHEN]}, szenen=_OBJEKTE, offen=_SAETZE,
                             lehren=_SAETZE)),
    _werkzeug("bild_ansehen", f"Bilder einer gebauten Szene ansehen, bevor du über aussehen urteilst. Gibt bis zu "
              f"{bauen.STANDBILDER_MAX} Bilder in der Reihenfolge der Folien zurück; mehr gibt es je Szene nicht.",
              nr={"type": "integer", "description": "Nummer der Szene aus pruefstoff_lesen."}),
)}


def _namen(rolle: str, bildweg: str, *, nur_aussagen: bool = False) -> tuple[str, ...]:
    if nur_aussagen:
        return NUR_AUSSAGEN
    return ROLLEN[rolle] + (NUR_MIT_BILDWEG[rolle] if bildweg == "mcp" else ())


def werkzeuge(rolle: str, bildweg: str, *, nur_aussagen: bool = False) -> list[dict]:
    """Die Werkzeuge einer Rolle, wie ``tools/list`` sie nennt; sie haengen an nichts anderem. ``nur_aussagen``: die
    einer Sitzung der Regie, die im Schritt der Aussagenliste beginnt."""
    return [_WERKZEUGE[name] for name in _namen(rolle, bildweg, nur_aussagen=nur_aussagen)]


# --- Dienst --------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Dienst:
    """Ein Lauf und die Rolle, die an ihm arbeitet. ``standbilder(lauf, nr)`` macht die Bilder einer Szene.
    ``nur_aussagen`` gilt fuer die ganze Sitzung, auch wenn die Liste inzwischen angenommen ist."""

    lauf: Lauf
    rolle: str
    standbilder: Callable[[Lauf, int], list[Path]]
    nur_aussagen: bool = False

    @property
    def bildweg(self) -> str:
        return self.lauf.daten.bildweg


def _standbilder(lauf: Lauf, nr: int) -> list[Path]:
    return bauen.standbilder(lauf, nr, Bauteile.echt())


def dienst_fuer(lauf: Lauf, rolle: str) -> Dienst:
    """Der Dienst einer Sitzung, die jetzt beginnt. Ohne Fachquellen liest das keinen Stand: Ein unlesbarer meldet sich
    dann erst beim Aufruf, mit einem Satz fuer den Agenten."""
    nur_aussagen = rolle == "regie" and bool(lauf.daten.fachquellen) and lauf.schritt() == AUSSAGEN
    return Dienst(lauf, rolle, _standbilder, nur_aussagen)


# --- bild_ansehen --------------------------------------------------------------------------------------------------


def _jpeg(datei: Path) -> str:
    """Das Bild als JPEG in base64, hoechstens ``BILD_BREITE`` breit."""
    from PIL import Image       # nur hier gebraucht; die meisten Sitzungen sehen kein Bild

    with Image.open(datei) as quelle:
        bild = quelle.convert("RGB")
    if bild.width > BILD_BREITE:
        bild = bild.resize((BILD_BREITE, round(bild.height * BILD_BREITE / bild.width)))
    ausgabe = io.BytesIO()
    bild.save(ausgabe, "JPEG", quality=JPEG_GUETE)
    return base64.b64encode(ausgabe.getvalue()).decode("ascii")


def _szene_mit_rest(lauf: Lauf, stand: dict, nr: object) -> tuple[dict, int]:
    """Die Szene und wie viele Bilder von ihr in dieser Runde noch gehen; keine mehr: ``Abgelehnt``. Im Schritt
    ``pruefung`` ist jede Szene gebaut."""
    _bereit(lauf, stand)
    zeile = next((szene for szene in stand["szenen"] if type(nr) is int and szene["nr"] == nr), None)
    if zeile is None:
        raise Abgelehnt(f"nr ist die Nummer einer Szene, von 1 bis {len(stand['szenen'])}.")
    rest = bauen.STANDBILDER_MAX - zeile["bilder_gezeigt"]
    if rest <= 0:
        raise Abgelehnt(f"Von Szene {nr} hast du schon {bauen.STANDBILDER_MAX} Bilder gesehen, mehr gibt es nicht.")
    return zeile, rest


def _bild_ansehen(dienst: Dienst, nr: int) -> tuple[list[str], dict]:
    """Bilder und Text der Antwort. Gezaehlt wird erst, wenn die Bilder fertig sind, und nur, was hinausgeht."""
    lauf = dienst.lauf
    _szene_mit_rest(lauf, lauf.stand(), nr)
    bilder = [_jpeg(datei) for datei in dienst.standbilder(lauf, nr)]
    if not bilder:
        raise LaufFehler(f"Von Szene {nr} gibt es keine Bilder.")

    def zaehlen(stand: dict) -> list[str]:
        zeile, rest = _szene_mit_rest(lauf, stand, nr)
        gezeigt = bilder[:rest]
        zeile["bilder_gezeigt"] += len(gezeigt)
        if nr not in stand["bilder_pruefer"]:
            stand["bilder_pruefer"].append(nr)
        return gezeigt

    gezeigt = lauf.aendern(zaehlen)
    return gezeigt, {"nr": nr, "bilder": len(gezeigt)}


# --- Aufruf --------------------------------------------------------------------------------------------------------

_FUNKTIONEN: dict[str, Callable[..., dict]] = {
    "auftrag_lesen": auftrag_lesen, "aussagen_abgeben": aussagen_abgeben, "konzept_abgeben": konzept_abgeben,
    "gliederung_abgeben": gliederung_abgeben, "szenen_abgeben": szenen_abgeben, "pruefstoff_lesen": pruefstoff_lesen,
    "befund_abgeben": befund_abgeben}


def _einmal_lesen(wert: object) -> object:
    """Modelle geben Objekte und Listen manchmal als JSON-Text ab. Ist es keiner, bleibt der Text, wie er ist."""
    if isinstance(wert, str):
        with contextlib.suppress(ValueError, RecursionError):
            return json.loads(wert)
    return wert


def _angaben(name: str, roh: object) -> dict[str, Any]:
    """Die Angaben zum Aufruf, genau die aus dem Schema. Ist das Ganze kein Objekt, geht es als die eine Angabe weiter:
    Die Abgaben haben fuer Unlesbares selbst einen Satz und eine Zaehlung."""
    erlaubt = _WERKZEUGE[name]["inputSchema"]["properties"]
    angaben = {} if roh is None else _einmal_lesen(roh)
    if not isinstance(angaben, dict):
        if not erlaubt:
            raise Abgelehnt("Die Angaben müssen ein Objekt sein.")
        return dict.fromkeys(erlaubt, angaben)
    fehler = felder_fehler(angaben, erlaubt, erlaubt)
    if fehler:
        raise Abgelehnt(fehler)
    return {feld: _einmal_lesen(wert) if erlaubt[feld]["type"] in ("object", "array") else wert
            for feld, wert in angaben.items()}


def _ausfuehren(dienst: Dienst, name: object, roh: object) -> list[dict[str, str]]:
    """Ruft das Werkzeug; zurueck kommen die Bloecke der Antwort, erst die Bilder, dann der Text."""
    namen = _namen(dienst.rolle, dienst.bildweg, nur_aussagen=dienst.nur_aussagen)
    if name not in namen:
        raise Abgelehnt(f"Dieses Werkzeug gibt es hier nicht. Du hast: {', '.join(namen)}.")
    angaben = _angaben(name, roh)
    if name == "bild_ansehen":
        bilder, ergebnis = _bild_ansehen(dienst, **angaben)
    else:
        funktion = liste_lesen if dienst.nur_aussagen and name == "auftrag_lesen" else _FUNKTIONEN[name]
        bilder, ergebnis = [], funktion(dienst.lauf, **angaben)
    return [{"type": "image", "data": bild, "mimeType": "image/jpeg"} for bild in bilder] + [_text(ergebnis)]


def _text(daten: dict) -> dict[str, str]:
    return {"type": "text", "text": json.dumps(daten, ensure_ascii=False)}


def _anhalten(lauf: Lauf, satz: str) -> None:
    """Ist der Lauf schon angehalten, bleibt es beim ersten Grund. Geht es nicht, bekommt der Agent trotzdem seine
    Antwort."""
    try:
        lauf.halten("angehalten", satz)
    except Exception as fehler:  # noqa: BLE001
        LOG.warning("Der Lauf ließ sich nicht anhalten (%s).", type(fehler).__name__)


def _aufrufen(params: object, dienst: Dienst) -> dict[str, Any]:
    """``tools/call``: das Werkzeug, die Antwort und die Zeile im Protokoll. Wirft nie."""
    params = params if isinstance(params, Mapping) else {}
    name, beginn, ergebnis = params.get("name"), time.monotonic(), "ok"
    bekannt = name if isinstance(name, str) and name in _WERKZEUGE else "unbekannt"     # sonst Text des Modells
    zusatz: dict[str, str] = {}
    try:
        bloecke = _ausfuehren(dienst, name, params.get("arguments"))
    except Abgelehnt as fehler:
        ergebnis, bloecke = "abgelehnt", [_text({"abgelehnt": fehler.saetze})]
    except LaufFehler as fehler:
        _anhalten(dienst.lauf, str(fehler))
        ergebnis, bloecke = "angehalten", [_text({"angehalten": str(fehler)})]
    except Exception as fehler:  # noqa: BLE001 - ihr Text kann Pfade und Schluessel enthalten
        zusatz = {"ausnahme": type(fehler).__name__}
        LOG.error("%s: interner Fehler %s", bekannt, zusatz["ausnahme"])
        ergebnis, bloecke = "fehler", [_text({"fehler": INTERNER_FEHLER})]
    try:
        dienst.lauf.protokoll("werkzeug", werkzeug=bekannt, rolle=dienst.rolle,
                              dauer_s=round(time.monotonic() - beginn, 2), ergebnis=ergebnis, **zusatz)
    except Exception as fehler:  # noqa: BLE001
        LOG.warning("%s: keine Zeile im Protokoll (%s)", bekannt, type(fehler).__name__)
    return {"content": bloecke, "isError": ergebnis != "ok"}


# --- JSON-RPC ------------------------------------------------------------------------------------------------------

_ZEICHEN = re.compile(r'"(?:[^"\\]|\\.)*+"|[{}\[\]]', re.DOTALL)       # Texte und Klammern, alles andere ist egal
_NUMMER = re.compile(r'\s*:\s*(-?[0-9]{1,18}|"[^"\\\ufffd]{1,100}")\s*[,}]')


def _nummer(text: str) -> int | str | None:
    """Die ``id`` einer Anfrage, die ``json.loads`` nicht nimmt (zu tief, riesige Zahl), wenn sie ganz aussen steht und
    eine ganze Zahl oder ein kurzer Text ist. Ohne sie wartete Hermes bis zum Zeitlimit auf die Antwort."""
    tiefe = 0
    for treffer in _ZEICHEN.finditer(text):
        zeichen = treffer.group()
        if zeichen in ("{", "["):
            tiefe += 1
        elif zeichen in ("}", "]"):
            tiefe -= 1
        elif tiefe == 1 and zeichen == '"id"':
            wert = _NUMMER.match(text, treffer.end())
            if wert is not None:
                with contextlib.suppress(ValueError):       # fuehrende Null, Steuerzeichen im Text
                    return json.loads(wert.group(1))
    return None


def handle_message(nachricht: Mapping[str, Any], dienst: Dienst) -> dict[str, Any] | None:
    """Die Antwort auf eine Anfrage; ``None`` fuer eine Benachrichtigung. Schreibt nichts nach stdout."""
    if "id" not in nachricht:
        return None
    antwort: dict[str, Any] = {"jsonrpc": "2.0", "id": nachricht["id"]}
    methode = nachricht.get("method")
    if methode == "initialize":
        return antwort | {"result": {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}},
                                     "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION}}}
    if methode == "ping":
        return antwort | {"result": {}}
    if methode == "tools/list":
        return antwort | {"result": {"tools": werkzeuge(dienst.rolle, dienst.bildweg,
                                                         nur_aussagen=dienst.nur_aussagen)}}
    if methode == "tools/call":
        return antwort | {"result": _aufrufen(nachricht.get("params"), dienst)}
    return antwort | {"error": {"code": -32601, "message": "method not found"}}


def _beantworten(zeile: bytes, dienst: Dienst) -> dict[str, Any] | None:
    nummer = None
    try:
        nachricht = json.loads(zeile.decode("utf-8"))
    except (ValueError, RecursionError):
        nachricht, nummer = None, _nummer(zeile.decode("utf-8", "replace"))
    if not isinstance(nachricht, dict):
        return {"jsonrpc": "2.0", "id": nummer, "error": {"code": -32700, "message": "parse error"}}
    return handle_message(nachricht, dienst)


def _dienst_aus_umgebung() -> Dienst:
    rolle, ordner = os.environ.get(ROLLE_VAR, ""), os.environ.get(LAUF_VAR, "")
    if rolle not in ROLLEN:
        raise LaufFehler(f"{ROLLE_VAR} muss {' oder '.join(ROLLEN)} sein.")
    if not ordner:
        raise LaufFehler(f"{LAUF_VAR} fehlt.")
    return dienst_fuer(Lauf.laden(Path(ordner)), rolle)


def main() -> int:
    """Beantwortet Zeile fuer Zeile, bis die Eingabe endet. Ohne gueltige Rolle und gueltigen Lauf Rueckgabe 2.

    Bytes rein, reines ASCII raus, egal welche Codepage Windows fuer umgeleitete Ausgaben waehlt."""
    ausgabe = _ausgabe_trennen() if _AUSGABE is None else _AUSGABE
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    try:
        dienst = _dienst_aus_umgebung()
    except LaufFehler as fehler:
        LOG.error("Der Werkzeug-Server startet nicht: %s", fehler)
        return 2
    for zeile in sys.stdin.buffer:
        antwort = _beantworten(zeile, dienst) if zeile.strip() else None
        if antwort is not None:
            ausgabe.write(json.dumps(antwort, ensure_ascii=True).encode("ascii") + b"\n")
            ausgabe.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
