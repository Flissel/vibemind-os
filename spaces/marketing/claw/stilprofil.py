"""Stilprofil je Marke: Claude-Antwort streng pruefen, Teile zusammenfuehren, am PC ablegen, Kurzfassung fuer die VM.

Ein Profil hat je Unterlage einen Teil (`teile[<dateiname>]`). `teil_pruefen` laesst aus der Antwort nur stehen, was
sich belegen laesst: Ton-Saetze, Hooks und Zitate muessen woertlich (nach `normal`) im Text der Unterlage stehen und
mindestens WOERTLICH_MIN_ZEICHEN Zeichen und WOERTLICH_MIN_WOERTER Woerter lang sein (ein Splitter wie "Wir" steht in
fast jedem Text), jede Zahl einer Aussage steht in deren Zitat und mindestens FAKT_WORTANTEIL ihrer verschiedenen
Inhaltswoerter (ab 4 Buchstaben) auch (`_wortanteil_ok`), Folien-Merkmale kommen aus der festen Auswahl. Ungueltiges
faellt weg und wird je Art einmal als Hinweis gemeldet; Hinweise nennen nur Anzahlen, nie Inhalte der Unterlage.

Ablage: `<MARKETING_STIL_ABLAGE>/<mandant>/stilprofil.json` und `bilder/<kennung>.<endung>`, nie unter dem
Rowboat-Wissensordner. `speichern` und `lesen` werfen nicht.
"""
from __future__ import annotations

import json
import os
import re
import tempfile

from spaces.marketing.claw import markenwissen as mw
from spaces.marketing.claw.stil_bilder import Bild

ZWECKE = ("folien", "design", "bilder", "ton", "hooks", "inhalt", "avatar", "stimme")
MERKMALE: dict[str, tuple[str, ...]] = {
    "grund_art": ("hell", "dunkel"),
    "titel_lage": ("oben_links", "oben_mitte", "mitte"),
    "logo_ecke": ("oben_rechts", "unten_rechts", "unten_links", "keins"),
    "dichte": ("luftig", "dicht"),
    "akzent_form": ("balken", "linie", "flaeche", "keine"),
}
ENV = "MARKETING_STIL_ABLAGE"
# Gleiche Regel wie marken_arbeiter._UNTERLAGE (ein Test haelt beide gleich; kein Import, sonst Kreisimport).
UNTERLAGE_NAME = re.compile(r"unt-[0-9a-f]{32}\.(?:pdf|docx|pptx|txt|md|png|jpg)")

DATEI = "stilprofil.json"
BILDER = "bilder"
FASSUNG = 1
SAETZE_MIN, SAETZE_MAX = 3, 6
HOOKS_MAX = 5
FAKTEN_MAX = 20
BESCHREIBUNG_MAX = 300
AUSSAGE_MAX = 300
FRAGE_MAX = 200
WOERTLICH_MIN_ZEICHEN = 20      # Ton-Saetze, Hooks, Zitate: mindestens so viele Zeichen (nach `normal`) ...
WOERTLICH_MIN_WOERTER = 4       # ... und so viele Woerter
FAKT_WORTANTEIL = 0.6           # so viel der verschiedenen Inhaltswoerter einer Aussage steht auch in ihrem Zitat
_WORTSTAMM = 5                  # gleiche erste 5 Buchstaben = dasselbe Wort ("regionalen"/"Region")
KURZ_MAX = 16 * 1024
KURZ_HINWEISE_MAX = 10
_KURZ_HINWEIS_LANG = 200
_KURZ_TON_STUFEN = (BESCHREIBUNG_MAX, 100, 0)

_MANDANT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_BILD_DATEI = re.compile(BILDER + r"/[0-9a-f]{32}\.(?:png|jpg)")
_KENNUNG = re.compile(r"[0-9a-f]{32}")
_ZAHL = re.compile(r"\d+(?:[.,]\d+)*")
_INHALTSWORT = re.compile(r"[^\W\d_]{4,}")
_ZU_KURZ = f"zu kurz (unter {WOERTLICH_MIN_ZEICHEN} Zeichen oder {WOERTLICH_MIN_WOERTER} Wörtern)."
_ANFUEHRUNG = str.maketrans({z: '"' for z in "„“”\"‚‘’'"})


def wurzel() -> str | None:
    """Wurzelordner der Ablage aus MARKETING_STIL_ABLAGE; leer oder nicht gesetzt -> None."""
    return (os.environ.get(ENV) or "").strip() or None


def normal(s: str) -> str:
    """Leerraum zu einem Leerzeichen, alle Anfuehrungszeichen zu ", getrimmt. Gross/klein bleibt."""
    return " ".join(s.translate(_ANFUEHRUNG).split())


def _einzeilig(s: str) -> str:
    return " ".join(s.split())


def _anzahl(n: int, eins: str, mehr: str) -> str:
    return f"{n} {eins if n == 1 else mehr}"


# --- Pruefen ------------------------------------------------------------------------------------------------------

def _liste(wert: object, was: str, hinweise: list[str]) -> list:
    if wert is None:
        return []
    if isinstance(wert, list):
        return wert
    hinweise.append(f"{was} hatten nicht die Form einer Liste und fallen weg.")
    return []


def _lang_genug(n: str) -> bool:
    """n (schon nach `normal`) hat mindestens WOERTLICH_MIN_ZEICHEN Zeichen und WOERTLICH_MIN_WOERTER Woerter."""
    return len(n) >= WOERTLICH_MIN_ZEICHEN and len(n.split()) >= WOERTLICH_MIN_WOERTER


def _inhaltswoerter(s: str) -> set[str]:
    return {w.casefold() for w in _INHALTSWORT.findall(s)}


def _wortanteil_ok(aussage: str, zitat: str) -> bool:
    """Mindestens FAKT_WORTANTEIL der verschiedenen Inhaltswoerter der Aussage stehen im Zitat. Ein Wort steht
    darin, wenn ein Zitat-Wort mit denselben ersten _WORTSTAMM Buchstaben beginnt (kuerzere: dasselbe Wort).
    Ohne Inhaltswort nie."""
    woerter = _inhaltswoerter(aussage)
    im_zitat = _inhaltswoerter(zitat)
    staemme = {w[:_WORTSTAMM] for w in im_zitat if len(w) >= _WORTSTAMM}
    treffer = sum(1 for w in woerter if (w[:_WORTSTAMM] in staemme if len(w) >= _WORTSTAMM else w in im_zitat))
    return bool(woerter) and treffer >= FAKT_WORTANTEIL * len(woerter)


def _woertlich(eintraege: list, quelle: str, grenze: int, eins: str, mehr: str,
               hinweise: list[str]) -> list[str]:
    """Nur nicht leere Zeichenketten, die lang genug sind (`_lang_genug`) und nach `normal` in der Quelle stehen;
    doppelte einmal; hoechstens grenze."""
    gueltig: list[str] = []
    gesehen: set[str] = set()
    fehlt = kurz = 0
    for eintrag in eintraege:
        n = normal(eintrag) if isinstance(eintrag, str) else ""
        if n and not _lang_genug(n):
            kurz += 1
        elif not n or n not in quelle:
            fehlt += 1
        elif n not in gesehen:
            gesehen.add(n)
            gueltig.append(_einzeilig(eintrag))
    if kurz:
        hinweise.append(f"{_anzahl(kurz, eins, mehr)} {_ZU_KURZ}")
    if fehlt:
        hinweise.append(f"{_anzahl(fehlt, eins, mehr)} nicht wörtlich gefunden.")
    if len(gueltig) > grenze:
        hinweise.append(f"{_anzahl(len(gueltig) - grenze, eins, mehr)} über der Grenze von {grenze} weggelassen.")
        gueltig = gueltig[:grenze]
    return gueltig


def _folien(wert: object, hinweise: list[str]) -> dict:
    if wert is None:
        return {}
    if not isinstance(wert, dict):
        hinweise.append("Die Folien-Merkmale hatten nicht die Form eines Objekts und fallen weg.")
        return {}
    folien = {k: v for k, v in wert.items() if k in MERKMALE and isinstance(v, str) and v in MERKMALE[k]}
    if len(folien) < len(wert):
        weg = len(wert) - len(folien)
        hinweise.append(f"{_anzahl(weg, 'Folien-Merkmal', 'Folien-Merkmale')} außerhalb der Auswahl weggelassen.")
    return folien


def _ton(wert: object, quelle: str, hinweise: list[str]) -> dict:
    if wert is None:
        wert = {}
    if not isinstance(wert, dict):
        hinweise.append("Der Ton hatte nicht die Form eines Objekts und fällt weg.")
        wert = {}
    beschreibung = wert.get("beschreibung")
    beschreibung = _einzeilig(beschreibung)[:BESCHREIBUNG_MAX].strip() if isinstance(beschreibung, str) else ""
    saetze = _woertlich(_liste(wert.get("saetze"), "Die Ton-Sätze", hinweise), quelle, SAETZE_MAX,
                        "Ton-Satz", "Ton-Sätze", hinweise)
    if saetze and len(saetze) < SAETZE_MIN:
        hinweise.append(f"Weniger als {SAETZE_MIN} wörtliche Ton-Sätze: der Ton hat nur die Beschreibung.")
        saetze = []
    return {"beschreibung": beschreibung, "saetze": saetze}


def _fakten(wert: object, quelle: str, hinweise: list[str]) -> list[dict]:
    fakten: list[dict] = []
    gesehen: set[tuple[str, str]] = set()
    unvollstaendig = zu_kurz = nicht_woertlich = zahl_fehlt = zu_frei = 0
    for eintrag in _liste(wert, "Die Fakten", hinweise):
        aussage = eintrag.get("aussage") if isinstance(eintrag, dict) else None
        zitat = eintrag.get("zitat") if isinstance(eintrag, dict) else None
        if not isinstance(aussage, str) or not isinstance(zitat, str) or not aussage.strip() or not zitat.strip():
            unvollstaendig += 1
            continue
        aussage = _einzeilig(aussage)[:AUSSAGE_MAX].strip()
        zitat_n = normal(zitat)
        if not _lang_genug(zitat_n):
            zu_kurz += 1
            continue
        if zitat_n not in quelle:
            nicht_woertlich += 1
            continue
        zahlen_zitat = set(_ZAHL.findall(zitat_n))
        if any(z not in zahlen_zitat for z in _ZAHL.findall(normal(aussage))):
            zahl_fehlt += 1
            continue
        if not _wortanteil_ok(aussage, zitat_n):
            zu_frei += 1
            continue
        schluessel = (normal(aussage), zitat_n)
        if schluessel not in gesehen:
            gesehen.add(schluessel)
            fakten.append({"aussage": aussage, "zitat": _einzeilig(zitat)})
    if unvollstaendig:
        hinweise.append(f"{_anzahl(unvollstaendig, 'Fakt', 'Fakten')} ohne Aussage oder Zitat weggelassen.")
    if zu_kurz:
        hinweise.append(f"{_anzahl(zu_kurz, 'Zitat', 'Zitate')} {_ZU_KURZ}")
    if nicht_woertlich:
        hinweise.append(f"{_anzahl(nicht_woertlich, 'Zitat', 'Zitate')} nicht wörtlich gefunden.")
    if zahl_fehlt:
        hinweise.append(f"{_anzahl(zahl_fehlt, 'Fakt', 'Fakten')} mit einer Zahl, die nicht im Zitat steht.")
    if zu_frei:
        hinweise.append(f"{_anzahl(zu_frei, 'Fakt', 'Fakten')} mit Wörtern, die nicht im Zitat stehen, weggelassen.")
    if len(fakten) > FAKTEN_MAX:
        hinweise.append(f"{_anzahl(len(fakten) - FAKTEN_MAX, 'Fakt', 'Fakten')} über der Grenze von "
                        f"{FAKTEN_MAX} weggelassen.")
        fakten = fakten[:FAKTEN_MAX]
    return fakten


def _zwecke(wert: object, art: str, hinweise: list[str]) -> list[str]:
    erlaubt = set(ZWECKE) if art == "bild" else set(ZWECKE) - {"avatar"}
    eintraege = _liste(wert, "Die Kästchen-Vorschläge", hinweise)
    gewaehlt = {z for z in eintraege if isinstance(z, str) and z in erlaubt}
    ungueltig = sum(1 for z in eintraege if not (isinstance(z, str) and z in erlaubt))
    if ungueltig:
        hinweise.append(f"{_anzahl(ungueltig, 'Kästchen-Vorschlag', 'Kästchen-Vorschläge')} ungültig, weggelassen.")
    return [z for z in ZWECKE if z in gewaehlt]


def teil_pruefen(roh: object, text: str, art: str) -> tuple[dict, list[str], str, list[str]]:
    """Claude-Antwort fuer EINE Unterlage -> (teil, zwecke, frage, hinweise). Wirft nicht."""
    hinweise: list[str] = []
    if not isinstance(roh, dict):
        roh = {}
        hinweise.append("Die Antwort zu dieser Unterlage war kein Objekt.")
    quelle = normal(text if isinstance(text, str) else "")
    teil = {
        "folien": _folien(roh.get("folien"), hinweise),
        "ton": _ton(roh.get("ton"), quelle, hinweise),
        "hooks": _woertlich(_liste(roh.get("hooks"), "Die Hooks", hinweise), quelle, HOOKS_MAX,
                            "Hook", "Hooks", hinweise),
        "fakten": _fakten(roh.get("fakten"), quelle, hinweise),
    }
    zwecke = _zwecke(roh.get("zwecke"), art, hinweise)
    frage = roh.get("frage")
    frage = _einzeilig(frage)[:FRAGE_MAX].strip() if isinstance(frage, str) else ""
    return teil, zwecke, frage, hinweise


# --- Zusammenfuehren ----------------------------------------------------------------------------------------------

def zusammenfuehren(alt: dict | None, neu: dict[str, dict], vorhanden: set[str], jetzt: str) -> dict:
    """Teile aus `neu` ersetzen gleichnamige, andere aus `alt` bleiben; Dateinamen ausserhalb `vorhanden` fallen weg."""
    alte = alt.get("teile") if isinstance(alt, dict) else None
    teile = dict(alte) if isinstance(alte, dict) else {}
    teile.update(neu)
    return {"fassung": FASSUNG, "erstellt_am": jetzt,
            "teile": {name: teil for name, teil in teile.items() if name in vorhanden}}


# --- Ablage -------------------------------------------------------------------------------------------------------

def _unter(pfad: str, basis: str) -> bool:
    try:
        real, basis = os.path.normcase(os.path.realpath(pfad)), os.path.normcase(os.path.realpath(basis))
        return os.path.commonpath([real, basis]) == basis
    except (OSError, ValueError):
        return False


def _ordner(wurzel_: str, mandant: object) -> str | None:
    """<wurzel>/<mandant>, nur bei gueltiger Kennung, real unter der Wurzel und ohne Verknuepfung."""
    if not wurzel_ or not isinstance(mandant, str) or not _MANDANT.fullmatch(mandant):
        return None
    try:
        basis = os.path.realpath(wurzel_)
    except (OSError, ValueError):
        return None
    ordner = os.path.join(basis, mandant)
    return ordner if mw._echt(ordner, basis, basis) else None


def _bezogen(profil: dict) -> set[str]:
    """Dateinamen in bilder/, auf die ein Teil zeigt (bilder[*].datei, avatar)."""
    teile = profil.get("teile") if isinstance(profil, dict) else None
    namen: set[str] = set()
    for teil in (teile.values() if isinstance(teile, dict) else ()):
        if not isinstance(teil, dict):
            continue
        bilder = teil.get("bilder")
        dateien = [b.get("datei") for b in bilder if isinstance(b, dict)] if isinstance(bilder, list) else []
        for datei in dateien + [teil.get("avatar")]:
            if isinstance(datei, str) and _BILD_DATEI.fullmatch(datei):
                namen.add(datei.split("/", 1)[1])
    return namen


def _ersetzen(pfad: str, roh: bytes) -> None:
    """Temp-Datei im selben Ordner + replace; das Ziel wird nie halb geschrieben."""
    fd, temp = tempfile.mkstemp(dir=os.path.dirname(pfad), prefix=".tmp-", suffix=".part")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(roh)
        os.replace(temp, pfad)
    except OSError:
        try:
            os.remove(temp)
        except OSError:
            pass
        raise


def speichern(wurzel: str, mandant: str, profil: dict, bilder: list[Bild]) -> list[str]:
    """Profil und bezogene Bilder ablegen, verwaiste Bilder loeschen. Rueckgabe: Hinweise; wirft nicht."""
    ordner = _ordner(wurzel, mandant)
    if ordner is None:
        return ["Ablage oder Mandanten-Kennung ungültig: das Stilprofil wurde nicht gespeichert."]
    if _unter(ordner, mw.wurzel()):
        return ["Die Ablage liegt im Rowboat-Wissensordner: das Stilprofil wurde nicht gespeichert."]
    try:
        roh = json.dumps(profil, ensure_ascii=False, indent=1).encode("utf-8")
    except (TypeError, ValueError, RecursionError):
        return ["Das Stilprofil ließ sich nicht als JSON schreiben."]
    bezogen = _bezogen(profil)
    ablage = os.path.join(ordner, BILDER)
    try:
        os.makedirs(ablage, exist_ok=True)
        if not mw._echt(ablage, ordner, ordner):
            return ["Der Bilderordner ist eine Verknüpfung: das Stilprofil wurde nicht gespeichert."]
        for bild in bilder:
            name = f"{bild.kennung}.{bild.endung}"
            if _KENNUNG.fullmatch(bild.kennung) and bild.endung in ("png", "jpg") and name in bezogen:
                _ersetzen(os.path.join(ablage, name), bild.roh)
        _ersetzen(os.path.join(ordner, DATEI), roh)
    except OSError:
        return ["Das Stilprofil konnte nicht gespeichert werden."]
    nicht_geloescht = 0
    try:
        with os.scandir(ablage) as alle:
            eintraege = list(alle)
    except OSError:
        eintraege = []
    for eintrag in eintraege:
        try:
            if eintrag.name not in bezogen and eintrag.is_file(follow_symlinks=False):
                os.remove(eintrag.path)
        except OSError:
            nicht_geloescht += 1
    if nicht_geloescht:
        return [f"Alte Bilder ließen sich nicht löschen ({nicht_geloescht})."]
    return []


def lesen(wurzel: str, mandant: str) -> dict | None:
    """Gespeichertes Profil oder None (fehlt, kaputt, ungueltige Kennung). Wirft nicht."""
    ordner = _ordner(wurzel, mandant)
    if ordner is None:
        return None
    pfad = os.path.join(ordner, DATEI)
    if not mw._echt(pfad, ordner, ordner):
        return None
    try:
        with open(pfad, "rb") as f:
            profil = json.loads(f.read().decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(profil, dict) or not isinstance(profil.get("teile"), dict):
        return None
    return profil


# --- Kurzfassung --------------------------------------------------------------------------------------------------

def _anz(teil: dict, schluessel: str) -> int:
    wert = teil.get(schluessel)
    return len(wert) if isinstance(wert, list) else 0


def _kurz_teil(teil: object, ton_max: int) -> dict:
    teil = teil if isinstance(teil, dict) else {}
    folien = teil.get("folien")
    folien = folien if isinstance(folien, dict) else {}
    ton = teil.get("ton")
    beschreibung = ton.get("beschreibung") if isinstance(ton, dict) else None
    beschreibung = beschreibung[:ton_max].strip() if isinstance(beschreibung, str) else ""
    return {"folien": {k: v for k, v in folien.items() if k in MERKMALE and isinstance(v, str) and v in MERKMALE[k]},
            "ton": beschreibung, "hooks": _anz(teil, "hooks"), "fakten": _anz(teil, "fakten"),
            "bilder": _anz(teil, "bilder"),
            "avatar": isinstance(teil.get("avatar"), str) and bool(teil.get("avatar"))}


def _groesse(kurz: dict) -> int:
    return len(json.dumps(kurz))       # ASCII-Form wie beim Senden: die laengste Darstellung


def kurzfassung(profil: dict, hinweise: list[str]) -> dict:
    """Kurzfassung fuer die VM, als JSON hoechstens KURZ_MAX Bytes (erst Ton, dann Hinweise, zuletzt Teile kuerzen)."""
    profil = profil if isinstance(profil, dict) else {}
    teile = profil.get("teile")
    teile = teile if isinstance(teile, dict) else {}
    erstellt = profil.get("erstellt_am")
    erstellt = erstellt[:40] if isinstance(erstellt, str) else None
    merk = [h[:_KURZ_HINWEIS_LANG] for h in hinweise if isinstance(h, str)][:KURZ_HINWEISE_MAX]

    def mit(kurz_teile: dict, merk_: list[str]) -> dict:
        return {"erstellt_am": erstellt, "teile": kurz_teile, "hinweise": merk_}

    kurz: dict = {}
    for ton_max in _KURZ_TON_STUFEN:
        kurz = mit({n: _kurz_teil(t, ton_max) for n, t in teile.items()}, merk)
        if _groesse(kurz) <= KURZ_MAX:
            return kurz
    alle = kurz["teile"]
    merk = [h[:80] for h in merk]
    kurz = mit(alle, merk)
    if _groesse(kurz) <= KURZ_MAX:
        return kurz

    # Zuletzt nur so viele Teile (in Reihenfolge), wie passen, mit einem Hinweis an letzter Stelle.
    def ohne_rest(namen: list[str]) -> dict:
        weg = _anzahl(len(alle) - len(namen), "Unterlage", "Unterlagen")
        return mit({n: alle[n] for n in namen},
                   merk[:KURZ_HINWEISE_MAX - 1] + [f"{weg} fehlen in der Kurzfassung (zu groß)."])

    rest = KURZ_MAX - _groesse(ohne_rest([]))
    namen: list[str] = []
    for n, eintrag in alle.items():
        rest -= len(json.dumps(n)) + len(json.dumps(eintrag)) + 4      # ": " und ", "
        if rest < 0:
            break
        namen.append(n)
    kurz = ohne_rest(namen)
    while namen and _groesse(kurz) > KURZ_MAX:
        namen.pop()
        kurz = ohne_rest(namen)
    return kurz
