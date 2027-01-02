"""Stimmen des ElevenLabs-Kontos (Video-Setup je Marke, 16.12.2026): liest die Liste seitenweise ueber
GET /v2/voices und bringt jede Stimme in die feste Form {kennung, name, art, sprache, probe}, die die Markenseite
zur Auswahl zeigt (gemeldet ueber claw/video_setup.konto_stimmen_melden). Gesprochen wird eine solche Stimme als
konto:<kennung> (claw/ton_dienst.elevenlabs_stimme).

Der Schluessel geht nur in den Kopf `xi-api-key` (nicht weitergeleitet), nie in Adresse, Log oder Fehlertext; einer
mit Zeichen ausserhalb von 0x21 bis 0x7e wird gar nicht gesendet. Eine kaputte Stimme faellt weg oder bekommt leere
Angaben; die Liste scheitert nur an Schluessel, HTTP, JSON oder einer fehlenden Stimmenliste. Name, Art und Sprache
verlieren Steuer- und einzelne Ersatzzeichen, Art und Sprache werden auf die Grenze der Datenbank gekuerzt (Migration
117: 40), die Hoerprobe nur als https-Adresse aus druckbarem ASCII bis 500 Zeichen durchgereicht - sonst kippte eine
einzige Stimme die ganze Meldung."""
from __future__ import annotations

import http.client
import json
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator

from spaces.marketing.workers import video_stimme

ADRESSE = "https://api.elevenlabs.io/v2/voices"
SEITE = 100                    # page_size je Abruf
HOECHSTENS = 500               # Stimmen insgesamt (wie STIMMEN_MAX der API)
ZEIT_S = 20
SEITEN_MAX = 10
NAME_MAX = 60                  # wie api/video_setup.NAME_MAX
ANGABE_MAX = 40                # art, sprache (Migration 117)
PROBE_MAX = 500
KENNUNG_MUSTER = re.compile(r"[A-Za-z0-9]{8,64}")     # wie ton_dienst.elevenlabs_stimme und Migration 117
_PROBE_MUSTER = re.compile(r"https://[!-~]+")          # nur druckbares ASCII, kein Leerzeichen
_SCHLUESSEL_MUSTER = re.compile(r"[\x21-\x7e]+")       # was in einen HTTP-Kopf passt; sonst gar nicht senden


class KontoFehler(Exception):
    """Die Liste liess sich nicht lesen. Text: nur die Art des Fehlers oder der HTTP-Status."""


def _text(wert) -> str:
    """Fremder Text ohne Steuerzeichen (Cc) und einzelne Ersatzzeichen (Cs), die die Meldung als UTF-8 kippten."""
    if not isinstance(wert, str):
        return ""
    return "".join(z for z in wert if unicodedata.category(z) not in ("Cc", "Cs")).strip()


def _sprache(roh: dict) -> str:
    """labels.language, sonst die erste gueltige verified_languages[].language, sonst ""."""
    labels = roh.get("labels")
    sprache = _text(labels.get("language")) if isinstance(labels, dict) else ""
    if not sprache and isinstance(roh.get("verified_languages"), list):
        sprache = next((_text(v.get("language")) for v in roh["verified_languages"]
                        if isinstance(v, dict) and _text(v.get("language"))), "")
    return sprache[:ANGABE_MAX]


def _probe(wert) -> str:
    return wert if isinstance(wert, str) and len(wert) <= PROBE_MAX and _PROBE_MUSTER.fullmatch(wert) else ""


def _stimme(roh) -> dict | None:
    if not isinstance(roh, dict):
        return None
    kennung = roh.get("voice_id")
    if not isinstance(kennung, str) or not KENNUNG_MUSTER.fullmatch(kennung):
        return None
    return {"kennung": kennung, "name": _text(roh.get("name"))[:NAME_MAX].strip(),
            "art": _text(roh.get("category"))[:ANGABE_MAX], "sprache": _sprache(roh),
            "probe": _probe(roh.get("preview_url"))}


def _seite(oeffnen, schluessel: str, token: str) -> dict:
    felder = {"page_size": SEITE}
    if token:
        felder["next_page_token"] = token
    anfrage = urllib.request.Request(ADRESSE + "?" + urllib.parse.urlencode(felder), method="GET",
                                     headers={"Accept": "application/json"})
    anfrage.add_unredirected_header("xi-api-key", schluessel)     # geht bei einer Weiterleitung nicht mit
    try:
        with oeffnen(anfrage, timeout=ZEIT_S) as antwort:
            roh = antwort.read()
    except urllib.error.HTTPError as e:
        raise KontoFehler(f"ElevenLabs HTTP {e.code}") from None
    except OSError as e:
        raise KontoFehler(f"ElevenLabs nicht erreichbar ({type(e).__name__})") from None
    except (http.client.HTTPException, ValueError) as e:
        # ihr Text kann Kopf oder Antwort wiedergeben: nur die Art, ohne Kette
        raise KontoFehler(f"ElevenLabs-Antwort kaputt ({type(e).__name__})") from None
    try:
        daten = json.loads(roh)
    except ValueError:
        raise KontoFehler("ElevenLabs lieferte kein JSON") from None
    if not isinstance(daten, dict) or not isinstance(daten.get("voices"), list):
        raise KontoFehler("ElevenLabs lieferte keine Stimmenliste")
    return daten


def _rohe_stimmen(oeffnen, schluessel: str | None) -> Iterator[object]:
    """Die Eintraege der Stimmenliste, wie die API sie liefert, Seite fuer Seite (hoechstens SEITEN_MAX)."""
    schluessel = (schluessel or "").strip()
    if not schluessel:
        if not video_stimme._schluessel_laden():
            raise KontoFehler("Der ElevenLabs-Schluessel fehlt (ELEVENLABS_API_KEY).")
        schluessel = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not _SCHLUESSEL_MUSTER.fullmatch(schluessel):
        raise KontoFehler("Der ElevenLabs-Schluessel hat ungueltige Zeichen.")
    oeffnen = oeffnen or urllib.request.urlopen
    token = ""
    for _ in range(SEITEN_MAX):
        daten = _seite(oeffnen, schluessel, token)
        yield from daten["voices"]
        token = _text(daten.get("next_page_token"))
        if daten.get("has_more") is not True or not token:
            return


def liste(oeffnen=None, schluessel: str | None = None) -> list[dict]:
    """Alle Stimmen des Kontos, je {kennung, name, art, sprache, probe}, in der Reihenfolge der API, jede Kennung
    einmal, hoechstens HOECHSTENS Stimmen aus hoechstens SEITEN_MAX Seiten. Schluessel aus dem Parameter, sonst aus
    der Umgebung (wie video_stimme: ELEVENLABS_API_KEY, notfalls aus Vibemind_V1/.env)."""
    stimmen, gesehen = [], set()
    for roh in _rohe_stimmen(oeffnen, schluessel):
        s = _stimme(roh)
        if s is None or s["kennung"] in gesehen:
            continue
        gesehen.add(s["kennung"])
        stimmen.append(s)
        if len(stimmen) >= HOECHSTENS:
            break
    return stimmen


def _deutsch(roh: dict) -> bool:
    """Weist der Anbieter die Stimme fuer Deutsch aus: labels.language oder ein Eintrag in verified_languages."""
    labels, geprueft = roh.get("labels"), roh.get("verified_languages")
    sprachen = [labels.get("language")] if isinstance(labels, dict) else []
    sprachen += [v.get("language") for v in geprueft if isinstance(v, dict)] if isinstance(geprueft, list) else []
    return any(_text(s).lower().split("-")[0] in ("de", "german", "deutsch") for s in sprachen)


def deutsche_fertige(oeffnen=None, schluessel: str | None = None) -> frozenset[str]:
    """Kennungen der fertigen Stimmen des Anbieters (Art premade), die fuer Deutsch ausgewiesen sind. Geklonte und
    entworfene Stimmen sind nie dabei. `liste` sagt das nicht: sie nennt je Stimme nur eine Sprache."""
    return frozenset(s["kennung"] for roh in _rohe_stimmen(oeffnen, schluessel)
                     if (s := _stimme(roh)) is not None and s["art"].lower() == "premade" and _deutsch(roh))


def kennungen(stimmen: list[dict]) -> frozenset[str]:
    """Die gueltigen Kennungen einer Liste aus `liste` (fuer video_setup.stimme_fuer)."""
    return frozenset(s["kennung"] for s in stimmen if isinstance(s, dict) and isinstance(s.get("kennung"), str)
                     and KENNUNG_MUSTER.fullmatch(s["kennung"]))
