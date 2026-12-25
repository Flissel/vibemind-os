"""Form der Anfrage an den Dienst zum Erkennen und seiner Antwort. Die einzige Stelle, die diese Form kennt.

Ein anderer Dienst heißt: nur diese Datei tauschen. Hier geht nichts ins Netz; das macht ``erkenner_dienst``.
Gesendet wird ein Formular mit dem Modell und dem Ton als 16 Bit PCM, 16 kHz, mono, little-endian. Keine Sprache: Der
Dienst rät sie, damit ein englischer Befehl englisch bleibt. Keine Fachwörter: Sie können extra kosten.
"""
from __future__ import annotations

import math
import numbers
import re
import uuid
from dataclasses import dataclass, field

SCHLUESSEL_KOPF = "xi-api-key"
TON_FORMAT = "pcm_s16le_16"
# ohne Geräusche wie „(Lachen)“ im Text, ohne Sprecher, mit Wörtern: Nur die tragen eine Wahrscheinlichkeit
_FELDER = (("file_format", TON_FORMAT), ("tag_audio_events", "false"), ("diarize", "false"),
           ("timestamps_granularity", "word"))
# Dreistellige Codes für die Sprachen, die der Dienst sonst kennt (einstellungen.SPRACHEN), samt den bibliografischen.
SPRACHEN = {"deu": "de", "ger": "de", "eng": "en", "fra": "fr", "fre": "fr", "spa": "es", "ita": "it", "por": "pt",
            "nld": "nl", "dut": "nl", "pol": "pl", "tur": "tr", "rus": "ru", "ukr": "uk", "ara": "ar"}
_SPRACHE = re.compile(r"[a-z]{2,3}")


class FormFehler(Exception):
    """Die Antwort hat nicht die erwartete Gestalt. Der Text nennt nie ihren Inhalt."""


@dataclass(frozen=True)
class Antwort:
    text: str = field(repr=False)    # nie im repr, wie bei Erkannt
    sprache: str                     # zweistellig, wo bekannt; leer, wenn der Dienst keine oder eine seltsame nennt
    anteil: float                    # wie sicher der Dienst bei der Sprache ist, 0 bis 1
    sicherheit: float                # mittlere Log-Wahrscheinlichkeit der Wörter, wie bei Erkannt
    kein_ton: float                  # 1.0 ohne ein einziges Wort, sonst 0.0


def anfrage(pcm: bytes, modell: str) -> tuple[dict[str, str], bytes]:
    """Köpfe ohne den Schlüssel, und der Körper. Die Grenze ist neu je Anfrage und kommt im Ton nicht vor."""
    grenze = uuid.uuid4().hex
    while grenze.encode("ascii") in pcm:
        grenze = uuid.uuid4().hex
    teile = [_feld(grenze, "model_id", modell.encode("ascii"))]
    teile += [_feld(grenze, name, wert.encode("ascii")) for name, wert in _FELDER]
    teile.append(_feld(grenze, "file", pcm, datei="ton.pcm"))
    koerper = b"".join(teile) + f"--{grenze}--\r\n".encode("ascii")
    return {"Content-Type": f"multipart/form-data; boundary={grenze}"}, koerper


def _feld(grenze: str, name: str, inhalt: bytes, *, datei: str | None = None) -> bytes:
    kopf = f'--{grenze}\r\nContent-Disposition: form-data; name="{name}"'
    if datei is not None:
        kopf += f'; filename="{datei}"\r\nContent-Type: application/octet-stream'
    return kopf.encode("ascii") + b"\r\n\r\n" + inhalt + b"\r\n"


def antwort(daten: object) -> Antwort:
    """Aus dem gelesenen JSON. Fehlen dürfen Sprache, Anteil und Wörter; was da ist, muss passen."""
    if not isinstance(daten, dict) or not isinstance(daten.get("text"), str):
        raise FormFehler("kein Text in der Antwort")
    code = daten.get("language_code")
    if code is not None and not isinstance(code, str):
        raise FormFehler("Sprache in falscher Gestalt")
    anteil = daten.get("language_probability")
    if anteil is None:
        anteil = 0.0
    elif not _zahl(anteil) or not 0.0 <= anteil <= 1.0:
        raise FormFehler("Anteil der Sprache in falscher Gestalt")
    woerter = daten.get("words")
    if woerter is None:
        woerter = []
    if not isinstance(woerter, list) or not all(isinstance(w, dict) and isinstance(w.get("type"), str)
                                                for w in woerter):
        raise FormFehler("Wörter in falscher Gestalt")
    wahrscheinlich = [w.get("logprob") for w in woerter if w["type"] == "word"]
    if not all(_zahl(p) for p in wahrscheinlich):
        raise FormFehler("Wahrscheinlichkeit eines Wortes in falscher Gestalt")
    if wahrscheinlich:
        sicherheit, kein_ton = sum(wahrscheinlich) / len(wahrscheinlich), 0.0
    else:
        sicherheit, kein_ton = -9.0, 1.0        # wie der lokale Erkenner ohne Abschnitte
    return Antwort(text=daten["text"].strip(), sprache=_sprache(code or ""), anteil=float(anteil),
                   sicherheit=float(sicherheit), kein_ton=kein_ton)


def _zahl(wert: object) -> bool:
    """bool zählt nicht, nan und unendlich auch nicht."""
    return isinstance(wert, numbers.Real) and not isinstance(wert, bool) and math.isfinite(wert)


def _sprache(code: str) -> str:
    """Sie steht in Log und Protokoll. Darum nur zwei oder drei Buchstaben, sonst gilt sie als unbekannt."""
    code = code.strip().lower()
    if not _SPRACHE.fullmatch(code):
        return ""
    return SPRACHEN.get(code, code)
