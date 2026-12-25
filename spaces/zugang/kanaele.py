"""Kanaele eines Mitglieds: WhatsApp-Nummer, Telegram-Kennung und der Code zum Verknuepfen.

Nummern und Kennungen sind persoenliche Daten: Keine Meldung dieses Moduls nennt die Eingabe.
Die Muster stehen gleich in db/003_teams.sql (Pruefung mitglied_kanal_form); ein Test haelt
beide im Gleichstand.
"""
from __future__ import annotations

import re
import secrets

from spaces.zugang.schluessel import hash_von

KANAELE = ("whatsapp", "telegram")
NUMMER = re.compile(r"\+[1-9][0-9]{6,14}")
TELEGRAM_KENNUNG = re.compile(r"[1-9][0-9]{0,15}")

_NUMMER_ZEICHEN = frozenset("0123456789+-/(). ")
_NUMMER_TRENNER = str.maketrans("", "", " -/().")

CODE_ZEICHEN = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LAENGE = 10
CODE_GILT_SEKUNDEN = 900
_CODE = re.compile("[" + CODE_ZEICHEN + "]{" + str(CODE_LAENGE) + "}")


class NummerUngueltig(ValueError):
    """Keine Nummer in internationaler Schreibweise. Die Meldung nennt die Eingabe nie."""

    def __init__(self) -> None:
        super().__init__("Keine Telefonnummer in internationaler Schreibweise")


def nummer_normalisieren(roh: str) -> str:
    """Eine Nummer in die Form +<Laendervorwahl><Rest>, ohne Trenner; sonst NummerUngueltig.

    Erlaubt sind Ziffern, '+', '-', '/', '(', ')', '.' und das Leerzeichen. "(0)" faellt weg, "00" am
    Anfang wird zu "+".
    """
    if not isinstance(roh, str) or any(z not in _NUMMER_ZEICHEN for z in roh):
        raise NummerUngueltig()
    rest = roh.replace("(0)", "").translate(_NUMMER_TRENNER)
    if rest.startswith("00"):
        rest = "+" + rest[2:]
    if not NUMMER.fullmatch(rest):
        raise NummerUngueltig()
    return rest


def telegram_kennung_gueltig(wert: object) -> bool:
    return isinstance(wert, str) and TELEGRAM_KENNUNG.fullmatch(wert) is not None


def code_erzeugen() -> tuple[str, str]:
    """Liefert (Anzeige XXXXX-XXXXX, hash_von der 10 Zeichen ohne Strich)."""
    rumpf = "".join(secrets.choice(CODE_ZEICHEN) for _ in range(CODE_LAENGE))
    halb = CODE_LAENGE // 2
    return rumpf[:halb] + "-" + rumpf[halb:], hash_von(rumpf)


def code_normalisieren(roh: object) -> str | None:
    """Leerzeichen und '-' weg, gross; None, wenn danach nicht genau 10 Zeichen aus CODE_ZEICHEN."""
    if not isinstance(roh, str):
        return None
    wert = roh.replace(" ", "").replace("-", "").upper()
    return wert if _CODE.fullmatch(wert) else None
