"""Einstellungen des Zugangsdienstes aus der Umgebung. Fehlt etwas, startet der Dienst nicht.

Geheimnisse kommen nur aus Dateien (`*_FILE`); ihr Inhalt wird mit strip() gelesen, damit ein
Zeilenende (auch CRLF) nicht Teil des Werts wird.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

_VORSATZ = re.compile(r"[a-z]{2,8}_")
_KENNUNG = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _pflicht(env: Mapping[str, str], name: str) -> str:
    wert = (env.get(name) or "").strip()
    if not wert:
        raise ValueError(f"{name} fehlt")
    return wert


def _aus_datei(env: Mapping[str, str], name: str) -> str:
    pfad = _pflicht(env, name)
    try:
        wert = Path(pfad).read_text(encoding="utf-8").strip()
    except OSError:
        raise ValueError(f"{name}: Datei nicht lesbar") from None
    if not wert:
        raise ValueError(f"{name}: Datei ist leer")
    return wert


def _adresse(env: Mapping[str, str], name: str) -> str:
    wert = _pflicht(env, name).rstrip("/")
    if not re.fullmatch(r"https?://[^\s/]+(/[^\s]*)?", wert):
        raise ValueError(f"{name} ist keine Adresse")
    return wert


def _kennungen(env: Mapping[str, str], name: str, art: str) -> frozenset[str]:
    """Kommagetrennte Kennungen (uuid), kleingeschrieben; leer heisst keine."""
    kennungen = frozenset(k.strip().lower() for k in (env.get(name) or "").split(",") if k.strip())
    for kennung in kennungen:
        if not _KENNUNG.fullmatch(kennung):
            raise ValueError(f"{name} enthaelt etwas, das keine {art} ist")
    return kennungen


@dataclass(frozen=True)
class Einstellungen:
    host: str
    port: int
    dsn: str
    supabase_url: str
    supabase_schluessel: str
    aussteller: str
    zielgruppe: str
    oeffentliche_adresse: str
    schluessel_vorsatz: str
    betreiber: frozenset[str]
    # Schluessel-Kennungen, die Custom Spaces in die Bereiche jeder Marke eintragen duerfen (Coding-Dienst).
    custom_schluessel: frozenset[str] = frozenset()

    @classmethod
    def aus_umgebung(cls, env: Mapping[str, str]) -> "Einstellungen":
        dsn = _aus_datei(env, "ZUGANG_DSN_FILE")
        supabase_schluessel = _aus_datei(env, "ZUGANG_SUPABASE_SCHLUESSEL_FILE")
        supabase_url = _adresse(env, "ZUGANG_SUPABASE_URL")
        aussteller = _pflicht(env, "ZUGANG_AUSSTELLER")
        oeffentlich = _adresse(env, "ZUGANG_OEFFENTLICHE_ADRESSE")
        try:
            port = int((env.get("ZUGANG_PORT") or "8173").strip())
        except ValueError:
            raise ValueError("ZUGANG_PORT ist keine Zahl") from None
        if not 1 <= port <= 65535:
            raise ValueError("ZUGANG_PORT ausserhalb 1 bis 65535")
        vorsatz = (env.get("ZUGANG_SCHLUESSEL_VORSATZ") or "vmk_").strip()
        if not _VORSATZ.fullmatch(vorsatz):
            raise ValueError("ZUGANG_SCHLUESSEL_VORSATZ ungueltig")
        betreiber = _kennungen(env, "ZUGANG_BETREIBER", "Konto-Kennung")
        custom_schluessel = _kennungen(env, "ZUGANG_CUSTOM_SCHLUESSEL", "Schluessel-Kennung")
        return cls(
            host=(env.get("ZUGANG_HOST") or "127.0.0.1").strip(),
            port=port,
            dsn=dsn,
            supabase_url=supabase_url,
            supabase_schluessel=supabase_schluessel,
            aussteller=aussteller,
            zielgruppe=(env.get("ZUGANG_ZIELGRUPPE") or "authenticated").strip(),
            oeffentliche_adresse=oeffentlich,
            schluessel_vorsatz=vorsatz,
            betreiber=betreiber,
            custom_schluessel=custom_schluessel,
        )
