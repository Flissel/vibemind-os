"""Stilprofil der Marke fuer die Werkbank (15.12.2026): eine Stelle, die `stilprofil.json` des Mandanten am PC
liest und fuer Texte und Folien aufbereitet. Wirft nie; ohne Ablage, ohne Profil oder bei kaputtem JSON kommen
leere Ergebnisse, und die Werkbank laeuft wie vorher.

Kaestchen und Marken-Schalter (`stil_aktiv`) leben auf der VM; das Profil am PC traegt sie nicht. Deshalb gelten
hier alle Teile des Profils.

Reihenfolge: `teile` ist ein JSON-Objekt in Einfuegereihenfolge (`stilprofil.zusammenfuehren` haengt neue
Unterlagen hinten an). Je Teil gibt es keinen eigenen Zeitstempel, deshalb gilt "zuletzt erstellt" = zuletzt in
`teile`. Fuer den Grund der Folien zaehlt die letzte Unterlage, die `folien.grund_art` hat.
"""
from __future__ import annotations

from spaces.marketing.claw import stilprofil

BEISPIELE_MAX = 6
HOOKS_MAX = 5
ABSCHNITT_MAX = 1500
HOOKS_ZIELE = ("neugier", "handeln")     # mit Video-Steuerung kommen Hooks nur bei diesen Zielen mit


def _teile(mandant: str) -> list[dict]:
    """Teile des Profils in Reihenfolge; [] ohne Ablage, Profil oder bei Fehlern."""
    try:
        wurzel = stilprofil.wurzel()
        if not wurzel or not mandant:
            return []
        profil = stilprofil.lesen(wurzel, mandant)
        teile = profil.get("teile") if isinstance(profil, dict) else None
        return [t for t in teile.values() if isinstance(t, dict)] if isinstance(teile, dict) else []
    except Exception:  # noqa: BLE001 - die Werkbank laeuft ohne Profil weiter
        return []


def hat_profil(mandant: str) -> bool:
    """True, wenn die Ablage fuer diesen Mandanten ein Stilprofil mit mindestens einem Teil hat. Wirft nie."""
    return bool(_teile(mandant))


def _texte(wert: object) -> list[str]:
    return [" ".join(s.split()) for s in wert if isinstance(s, str) and s.strip()] if isinstance(wert, list) else []


def _einmal(werte: list[str], grenze: int) -> list[str]:
    aus: list[str] = []
    for w in werte:
        if w not in aus:
            aus.append(w)
    return aus[:grenze]


def schreibvorgabe(mandant: str, steuerung: dict[str, str] | None = None) -> str:
    """Zusatzabschnitt fuer die Schreibvorgabe: Ton und Hooks aus den Unterlagen der Firma; "" wenn nichts da ist.
    Mit `steuerung` (video_steuerung.aufloesen) gelten Ton und Anrede der Video-Vorgaben vor den Beispielen, und die
    Hooks kommen nur bei einem Ziel aus HOOKS_ZIELE; ohne sie bleibt der Text wie bisher."""
    try:
        beschreibungen: list[str] = []
        saetze: list[str] = []
        hooks: list[str] = []
        for teil in _teile(mandant):
            ton = teil.get("ton") if isinstance(teil.get("ton"), dict) else {}
            b = ton.get("beschreibung")
            if isinstance(b, str) and b.strip():
                beschreibungen.append(" ".join(b.split()))
            saetze += _texte(ton.get("saetze"))
            hooks += _texte(teil.get("hooks"))
        beschreibungen = _einmal(beschreibungen, 3)
        saetze = _einmal(saetze, BEISPIELE_MAX)
        hooks = _einmal(hooks, HOOKS_MAX) if steuerung is None or steuerung.get("ziel") in HOOKS_ZIELE else []
        if not (beschreibungen or saetze or hooks):
            return ""
        vorrang = ("Die Anrede (du oder Sie) richtet sich nach Auftrag und Konzept, nicht nach diesen Beispielen."
                   if steuerung is None else
                   "Ton und Anrede der Video-Vorgaben gelten vor dieser Beschreibung und diesen Beispielen.")
        kopf = ("## Ton der Firma (aus ihren Unterlagen)\n"
                "Übernimm nur Ton und Wortwahl. Die Sätze unten sind keine Belege: nicht als Fakten verwenden "
                "und nichts daraus erfinden. " + vorrang)
        zeilen = [kopf, *beschreibungen]
        if saetze:
            zeilen.append("Beispielsätze: " + " | ".join(f"„{s}“" for s in saetze))
        if hooks:
            zeilen.append("Einstiege (Hooks) als Vorbild: " + " | ".join(f"„{h}“" for h in hooks))
        text = "\n".join(zeilen)
        while len(text) > ABSCHNITT_MAX and len(zeilen) > 1:   # von hinten kuerzen, der Kopf bleibt
            zeilen.pop()
            text = "\n".join(zeilen)
        return text if len(zeilen) > 1 else ""
    except Exception:  # noqa: BLE001
        return ""


def grund_art(mandant: str) -> str:
    """"hell" | "dunkel" aus der letzten Unterlage mit `folien.grund_art`; "" ohne Angabe."""
    try:
        for teil in reversed(_teile(mandant)):
            folien = teil.get("folien")
            wert = folien.get("grund_art") if isinstance(folien, dict) else None
            if wert in ("hell", "dunkel"):
                return wert
    except Exception:  # noqa: BLE001
        pass
    return ""


FAKTEN_NAME = "Unterlagen der Firma (Auszug)"
FAKTEN_MAX = 20


def fakten_dokument(mandant: str):
    """Fakten aus den Unterlagen als Quelle fuer den Kontext (`video_kontext.Dokument`, Herkunft "stil"): je Fakt
    eine Zeile mit Aussage und woertlichem Zitat, hoechstens FAKTEN_MAX. None, wenn nichts da ist. Wirft nie."""
    try:
        from spaces.marketing.claw.video_kontext import Dokument   # erst hier: video_kontext laedt dieses Modul
        zeilen: list[str] = []
        for teil in _teile(mandant):
            fakten = teil.get("fakten")
            for f in fakten if isinstance(fakten, list) else ():
                aussage = f.get("aussage") if isinstance(f, dict) else None
                zitat = f.get("zitat") if isinstance(f, dict) else None
                if not (isinstance(aussage, str) and aussage.strip() and isinstance(zitat, str) and zitat.strip()):
                    continue
                zeile = f"- {' '.join(aussage.split())} (wörtlich: „{' '.join(zitat.split())}“)"
                if zeile not in zeilen:
                    zeilen.append(zeile)
        zeilen = zeilen[:FAKTEN_MAX]
        return Dokument(FAKTEN_NAME, "\n".join(zeilen), "stil") if zeilen else None
    except Exception:  # noqa: BLE001
        return None
