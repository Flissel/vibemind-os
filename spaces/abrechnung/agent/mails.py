"""Regeln, die aus Sales-Mails Hinweise fuer offene Angebote machen (Werkzeug `mails_pruefen`).

Ein Hinweis entsteht, wenn eine Mail klingt, als wolle der Kontakt ein Angebot zurueckziehen
(`zurueckziehen`) oder berichtigt haben (`berichtigen`). Geprueft werden Betreff und Textanfang nach
`normalisieren`; Treffer zaehlen nur an Wortgrenzen.

Betreff und Text sind fremder Text und koennen Anweisungen an eine KI enthalten. Dieses Modul sucht
darin nur Muster. In den Hinweis kommen der Betreff (auf `BETREFF_MAX` Zeichen gekuerzt), das Datum,
die Art und die bereinigte, auf `FUND_MAX` Zeichen begrenzte Fundstelle, nie der Text der Mail.

Reine Funktionen ohne Ein- und Ausgabe, nur Standardbibliothek.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone

BETREFF_MAX = 200
FUND_MAX = 80

_WEICHES_TRENNZEICHEN = "­"
_TRENNPUNKTE = "̈"   # kombinierendes Trema (zerlegtes ä/ö/ü)
_ERSETZEN = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}


def _muster(*wendungen: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(wendungen) + r")\b")


# (Art, Muster). Die Muster laufen auf dem normalisierten Text: nur Kleinbuchstaben, Umlaute
# ausgeschrieben, Leerraum als ein Leerzeichen.
REGELN: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("zurueckziehen", _muster(
        "zurueckziehen", "zurueckgezogen",
        # hoechstens drei Woerter dazwischen, getrennt durch Leerzeichen oder Komma; die Klassen
        # [ ,] und [^ ,] sind disjunkt, darum kein katastrophales Zurueckgehen
        r"ziehen\b(?:[ ,]+[^ ,]{1,40}){0,3}[ ,]+zurueck",
        "absagen", "absage", "sagen ab", "sage ab", "doch nicht", "stornieren")),
    ("berichtigen", _muster(
        "aendern", "aenderung", "korrigieren", "korrektur",
        "anderer betrag", "anderen betrag", "falscher betrag", "falsch berechnet")),
)

_OFFEN = ("gesendet", "angenommen")


def _normalisiert(text: str) -> tuple[str, list[int]]:
    """Normalisierter Text und je Zeichen die Stelle im Original, aus der es stammt."""
    aus: list[str] = []
    herkunft: list[int] = []
    for i, zeichen in enumerate(text):
        if zeichen == _WEICHES_TRENNZEICHEN:
            continue
        if zeichen.isspace():
            if aus and aus[-1] != " ":
                aus.append(" ")
                herkunft.append(i)
            continue
        for z in zeichen.casefold():
            if z == _TRENNPUNKTE and aus and aus[-1] in "aou":
                z = "e"
            for teil in _ERSETZEN.get(z, z):
                aus.append(teil)
                herkunft.append(i)
    if aus and aus[-1] == " ":
        aus.pop()
        herkunft.pop()
    return "".join(aus), herkunft


def normalisieren(text: str) -> str:
    """casefold, ä→ae, ö→oe, ü→ue, ß→ss, weiche Trennzeichen entfernt, Leerraum zu einem Leerzeichen."""
    return _normalisiert(text)[0]


def _bereinigt(fund: str) -> str:
    """Fundstelle fuer den Hinweis: Format-Zeichen (Kategorie Cf, z. B. weiche Trennzeichen) entfernt,
    jeder Leerraum zu einem Leerzeichen, hoechstens `FUND_MAX` Zeichen (gekuerzt endet sie mit „…“)."""
    ohne_cf = "".join(z for z in fund if unicodedata.category(z) != "Cf")
    kurz = " ".join(ohne_cf.split())
    return kurz if len(kurz) <= FUND_MAX else kurz[:FUND_MAX - 1] + "…"


def _fundstelle(muster: re.Pattern[str], text: str) -> str | None:
    """Die erste Fundstelle des Musters, aus dem Original geschnitten und bereinigt, oder None."""
    norm, herkunft = _normalisiert(text)
    treffer = muster.search(norm)
    if treffer is None:
        return None
    return _bereinigt(text[herkunft[treffer.start()]:herkunft[treffer.end() - 1] + 1])


def offene_angebote(angebote: list[dict]) -> dict[str, list[dict]]:
    """`kontakt_ref` → offene Angebote `{id, nummer, stand}` in gelieferter Reihenfolge.

    Offen ist ein gesendetes Angebot (auch abgelaufen) oder ein angenommenes ohne Vertrag. Angebote
    ohne nicht leeren `kontakt_ref` bleiben aussen vor."""
    offen: dict[str, list[dict]] = {}
    for a in angebote:
        if not isinstance(a, dict):
            continue
        ref, stand = a.get("kontakt_ref"), a.get("stand")
        if not isinstance(ref, str) or not ref.strip() or stand not in _OFFEN:
            continue
        if stand == "angenommen" and a.get("vertrag") is not None:
            continue
        offen.setdefault(ref, []).append({"id": a.get("id"), "nummer": a.get("nummer"), "stand": stand})
    return offen


def _zeitpunkt(wert: str) -> datetime | None:
    try:
        t = datetime.fromisoformat(wert)
    except ValueError:
        return None
    return t if t.tzinfo is not None else t.replace(tzinfo=timezone.utc)


def mails_aus(antwort: object, seit: datetime | None = None) -> list[dict]:
    """Die Mails aus der Antwort von `GET /v1/quellen/kontakte/{ref}/mails` (Teil B).

    Die einzige Stelle, die diese Form kennt: `{"kontakt_ref", "tage", "mails": [{"betreff": str,
    "datum": str (ISO) | null, "anfang": str | null}]}`. Ungueltige Eintraege fallen weg, ebenso mit
    `seit` Mails mit aelterem `datum`. Zeitpunkte ohne Zone gelten als UTC. Eine Mail ohne `datum`
    (null oder fehlend) hat ein unbekanntes Alter: Sie bleibt, wird nicht nach Alter gefiltert und steht
    nach den datierten (beide Gruppen in gelieferter Reihenfolge). Es bleiben nur die drei Felder."""
    if not isinstance(antwort, dict) or not isinstance(antwort.get("mails"), list):
        return []
    grenze = None
    if seit is not None:
        grenze = seit if seit.tzinfo is not None else seit.replace(tzinfo=timezone.utc)
    mails: list[dict] = []
    ohne_datum: list[dict] = []
    for m in antwort["mails"]:
        if not isinstance(m, dict):
            continue
        betreff, datum, anfang = m.get("betreff"), m.get("datum"), m.get("anfang")
        if not isinstance(betreff, str):
            continue
        if anfang is not None and not isinstance(anfang, str):
            continue
        if datum is None:
            ohne_datum.append({"betreff": betreff, "datum": None, "anfang": anfang})
            continue
        if not isinstance(datum, str):
            continue
        zeitpunkt = _zeitpunkt(datum)
        if zeitpunkt is None or (grenze is not None and zeitpunkt < grenze):
            continue
        mails.append({"betreff": betreff, "datum": datum, "anfang": anfang})
    return mails + ohne_datum


def hinweise(kontakt_ref: str, angebote: list[dict], mails: list[dict]) -> list[dict]:
    """Je Mail und Art hoechstens ein Hinweis, die erste Fundstelle zaehlt (Betreff vor Text).

    Ist `anfang` None, wird nur der Betreff geprueft. Der Hinweis traegt nie den Text der Mail."""
    ergebnis: list[dict] = []
    for m in mails:
        betreff, anfang = m.get("betreff"), m.get("anfang")
        if not isinstance(betreff, str):
            continue
        orte = [(betreff, "Betreff")]
        if isinstance(anfang, str):
            orte.append((anfang, "Text"))
        for art, muster in REGELN:
            for text, ort in orte:
                fund = _fundstelle(muster, text)
                if fund is not None:
                    ergebnis.append({
                        "kontakt_ref": kontakt_ref,
                        "angebote": [dict(a) for a in angebote],
                        "betreff": betreff[:BETREFF_MAX],
                        "datum": m.get("datum"),
                        "art": art,
                        "grund": f"„{fund}“ im {ort}",
                    })
                    break
    return ergebnis
