"""Einlass: so prueft ein Dienst von VibeMind, wer anfragt.

Ein Dienst reicht den Wert weiter, den eine Anfrage mitbringt (die Anmeldung eines Menschen oder
den Schluessel eines Programms), und fragt damit die Auskunft des Zugangsdienstes. Die Antwort
merkt sich der Einlass kurz. Ob eine Ablehnung wirkt, sagt die Stufe des Dienstes:

    aus      alles bleibt, wie der Dienst es bisher prueft; die Auskunft wird nicht gefragt
    melden   der bisherige Weg gilt weiter, zusaetzlich gilt eine gueltige Anmeldung;
             was `scharf` ablehnen wuerde, steht gebuendelt im Log
    scharf   nur was die Auskunft erlaubt, kommt hinein

Nur Standardbibliothek, damit jeder Dienst das Modul laden kann. Kein Wert, keine Adresse und
kein Weg einer Anfrage steht in einer Meldung.

Einstellungen (Umgebung des Dienstes):
    VIBEMIND_ZUGANG_URL             Adresse des Zugangsdienstes (https, oder http nur zum eigenen Rechner)
    VIBEMIND_ZUGANG_ORGANISATION    Kurzname der Organisation, fuer die der Dienst laeuft
    VIBEMIND_ZUGANG_STUFE_<DIENST>  aus | melden | scharf; fehlt sie, gilt aus; Unbekanntes gilt als scharf
"""
from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from typing import Mapping

STUFEN = ("aus", "melden", "scharf")

_KURZNAME = re.compile(r"[a-z][a-z0-9-]{1,62}")
_EIGENER_RECHNER = {"127.0.0.1", "localhost", "::1"}


@dataclass(frozen=True)
class Einstellungen:
    dienst: str         # steht im Log, z. B. "marketing"
    stufe: str          # eine aus STUFEN
    adresse: str        # ohne Schraegstrich am Ende; "" wenn leer oder ungueltig
    organisation: str   # Kurzname; "" wenn leer oder ungueltig

    @property
    def vollstaendig(self) -> bool:
        return bool(self.adresse and self.organisation)


def _stufe(roh: str) -> str:
    wert = roh.strip().lower()
    if not wert:
        return "aus"
    return wert if wert in STUFEN else "scharf"


def _adresse(roh: str) -> str:
    text = roh.strip()
    if not text:
        return ""
    try:
        teile = urllib.parse.urlsplit(text)
        host = teile.hostname or ""
        teile.port  # wirft bei einem Port, der keine Zahl ist
    except ValueError:
        return ""
    if not host or teile.username is not None or teile.password is not None or teile.query or teile.fragment:
        return ""
    if "?" in text or "#" in text:
        return ""
    if teile.scheme != "https" and not (teile.scheme == "http" and host in _EIGENER_RECHNER):
        return ""
    return urllib.parse.urlunsplit((teile.scheme, teile.netloc, teile.path.rstrip("/"), "", ""))


def einstellungen_lesen(env: Mapping[str, str], dienst: str) -> Einstellungen:
    """Liest die Einstellungen eines Dienstes. Falsches wird leer, nie geraten."""
    name = dienst.strip().lower()
    organisation = (env.get("VIBEMIND_ZUGANG_ORGANISATION") or "").strip()
    return Einstellungen(
        dienst=name,
        stufe=_stufe(env.get("VIBEMIND_ZUGANG_STUFE_" + name.upper()) or ""),
        adresse=_adresse(env.get("VIBEMIND_ZUGANG_URL") or ""),
        organisation=organisation if _KURZNAME.fullmatch(organisation) else "",
    )
