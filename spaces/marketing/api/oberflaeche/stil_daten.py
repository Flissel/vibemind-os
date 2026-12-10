"""Datenzugang der Markenseite fuer Kaestchen und Stilprofil (Plan Unterlagen als Stilvorlage, 10.12.2026).

Eigenes Modul neben daten.py, das gerade eine andere Sitzung aendert; spaeter kann es dort hinein. Es ruft die
Pult-Funktionen von api/marke.py genauso wie daten.py (daten._rufen: Pult-Schluessel aus der Umgebung, Fehler als
daten.DatenFehler, Saetze der API als "abgelehnt" mit Grund). Kein eigenes SQL.

Die Kaestchen je Unterlage (zwecke, zwecke_von, frage) reicht daten.marke_unterlagen schon mit den Eintraegen durch;
den Block "stil" laesst es weg. Den holt stil() mit einem zweiten Aufruf derselben Route."""
from __future__ import annotations

from spaces.marketing.api.oberflaeche import daten


def stil(mandant: str) -> dict:
    """Block "stil" der Unterlagen (GET /api/pult/marke/unterlagen): {"kurz": {"erstellt_am", "teile"} oder None,
    "aktiv": bool, "veraltet": [Anzeigename]}. teile je Kennung der Unterlage (nie ein Plattenname), nur Objekte;
    die Felder eines Teils prueft erst die Anzeige. Ohne verlaessliche Gestalt: DatenFehler nicht_erreichbar."""
    from spaces.marketing.api import marke as _marke
    antwort = daten._rufen(_marke.marke_unterlagen, mandant=mandant)
    roh = antwort.get("stil") if isinstance(antwort, dict) else None
    if not (isinstance(roh, dict) and isinstance(roh.get("aktiv"), bool)
            and (roh.get("kurz") is None or isinstance(roh.get("kurz"), dict))):
        raise daten.DatenFehler("nicht_erreichbar")
    kurz = None
    if isinstance(roh.get("kurz"), dict):
        teile = roh["kurz"].get("teile")
        erstellt = roh["kurz"].get("erstellt_am")
        kurz = {"erstellt_am": erstellt if isinstance(erstellt, str) and erstellt else None,
                "teile": {str(k): v for k, v in teile.items() if isinstance(v, dict)} if isinstance(teile, dict)
                else {}}
    veraltet = roh.get("veraltet")
    return {"kurz": kurz, "aktiv": roh["aktiv"],
            "veraltet": [v for v in veraltet if isinstance(v, str) and v] if isinstance(veraltet, list) else []}


def unterlage_zwecke(mandant: str, uid: str, zwecke: list[str], von: str) -> None:
    """Kaestchen einer Unterlage setzen (POST /api/pult/marke/unterlagen/zwecke); nur ok true ist Erfolg. Saetze
    der Datenbank (unbekanntes Kaestchen, Avatar bei einem Nicht-Bild) kommen als DatenFehler abgelehnt."""
    from spaces.marketing.api import marke as _marke
    antwort = daten._rufen(_marke.marke_unterlage_zwecke,
                           payload={"mandant": mandant, "id": uid, "zwecke": list(zwecke), "von": von})
    if not (isinstance(antwort, dict) and antwort.get("ok") is True):
        raise daten.DatenFehler("nicht_erreichbar")


def stil_aktiv(mandant: str, aktiv: bool, von: str) -> None:
    """Marken-Schalter "Unterlagen als Stilvorlage fuer Videos" (POST /api/pult/marke/stil/aktiv)."""
    from spaces.marketing.api import marke as _marke
    antwort = daten._rufen(_marke.marke_stil_aktiv, payload={"mandant": mandant, "aktiv": bool(aktiv), "von": von})
    if not (isinstance(antwort, dict) and antwort.get("ok") is True):
        raise daten.DatenFehler("nicht_erreichbar")


def stil_neu(mandant: str, von: str) -> str:
    """Knopf "Stilprofil neu erstellen" (POST /api/pult/marke/stil/neu) -> Kennung des Auftrags. Ohne angehakte
    Unterlage lehnt die API mit STIL_KEINE ab (DatenFehler abgelehnt)."""
    from spaces.marketing.api import marke as _marke
    return daten._auftrag_id(daten._rufen(_marke.marke_stil_neu, payload={"mandant": mandant, "von": von}))
