"""Stil-Schritt des Marken-Arbeiters (Plan 2026-12-10 Unterlagen als Stilvorlage, Task 5).

Traegt ein Marken-Auftrag einen der festen Texte UNTERLAGEN_AUFTRAG oder STILPROFIL_AUFTRAG, baut `stil_erstellen` aus
seinen Unterlagen das Stilprofil der Marke: Bytes ueber den Medienweg des Auftrags, Text, Folienaufbau und Bilder ohne
Claude herausgeloest, dann EIN Lese-Aufruf (hoechstens eine Korrektur bei unlesbarer Antwort; er traegt das Bild jeder
Bild-Unterlage, hoechstens LESE_BILDER_MAX, damit ihre Kaestchen nicht am Dateinamen haengen) und bis zu drei
Bild-Aufrufe zu je cw.MAX_BILDER Bildern. Was Claude liefert, prueft `stilprofil.teil_pruefen` streng. Das Profil
landet am PC unter MARKETING_STIL_ABLAGE (`stilprofil.speichern`), Kurzfassung und Kaestchen-Vorschlaege gehen an die
VM (`api.stil`).

Jeder Fehler wird ein Hinweis, nie eine Ausnahme: der Marken-Vorschlag laeuft danach weiter. Nur cw._Verloren (die
Vergabe ist weg) geht durch. Hinweise nennen Unterlagen mit ihrem Anzeigenamen, nie mit dem Namen auf der Platte.

Der Claude-Weg ist ein eigener kleiner Helfer (`_fragen`) auf cw.frage_strom und cw.halten: `_text_holen` des
Marken-Arbeiters wiederholt bei einem fehlenden Shim bis zu drei Minuten und gibt dann den ganzen Auftrag auf; das
passt weder zur Grenze von 2 + 3 Aufrufen noch zu "Fehler bricht den Marken-Lauf nie ab". Kein Import aus
marken_arbeiter (der importiert dieses Modul).
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass

from spaces.marketing.claw import stil_bilder, stil_prompt, stilprofil, unterlagen
from spaces.marketing.workers import chat_worker as cw

# Feste Auftragstexte wie api/marke.py (der Arbeiter importiert die API nicht; ein Test haelt beide gleich).
UNTERLAGEN_AUFTRAG = "Lies diese Unterlagen und übernimm, was zur Marke gehört."
STILPROFIL_AUFTRAG = "Erstelle das Stilprofil aus diesen Unterlagen."

BILD_AUFRUFE_MAX = 3
LESE_BILDER_MAX = 5         # Bilder von Bild-Unterlagen im Lese-Aufruf (nie mehr als cw.MAX_BILDER)
AUFBAU_MAX = 2000           # Zeichen Folienaufbau je Unterlage im Lese-Aufruf

ABLAGE_FEHLT = "Die Ablage für Stilprofile ist nicht eingerichtet."
STIL_NICHT = "Das Stilprofil wurde nicht erstellt."
STIL_FEHLER = "Das Stilprofil ließ sich nicht erstellen (unerwarteter Fehler)."
KEINE_UNTERLAGEN = "Keine lesbare Unterlage für das Stilprofil."
CLAUDE_NICHT = "Stilprofil: Claude war nicht erreichbar."
LESEN_NICHT = "Stilprofil nicht erstellt, die Antwort war auch nach einer Korrektur unlesbar: "
BILDER_NICHT = "Stilprofil: einige Bilder ließen sich nicht beschreiben und fallen weg."
NICHT_GESPEICHERT = "Das Stilprofil wurde nicht gespeichert."
MELDUNG_NICHT = "Das Stilprofil ist gespeichert, die Markenseite zeigt es aber erst nach dem nächsten Lesen."
PLATTE_ERSATZ = "diese Unterlage"       # ein Plattenname ohne bekannte Unterlage
NAMEN_FEHLEN = ("Die Liste der Unterlagen war nicht abrufbar: Teile entfernter Unterlagen bleiben bis zum nächsten "
                "Lesen im Stilprofil.")


@dataclass
class StilErgebnis:
    antwort: str
    hinweise: list[str]
    teile: int


@dataclass
class _Unterlage:
    dateiname: str
    anzeigename: str
    art: str                # "bild" oder "dokument", wie der Anhang
    text: str
    aufbau: str
    bilder: list[stil_bilder.Bild]


class _KeinText(Exception):
    """Claude hat keine Antwort geliefert (Shim weg, abgelehnt, leer)."""


def _anzahl(n: int, eins: str, mehr: str) -> str:
    return f"{n} {eins if n == 1 else mehr}"


def _ohne_plattennamen(text: str, anzeige: dict[str, str], grenze: int) -> str:
    """Freitext von Claude (frage, Ton-Beschreibung) fuer die Markenseite: jeder Plattenname wird der Anzeigename
    seiner Unterlage, ein unbekannter PLATTE_ERSATZ; danach wieder hoechstens grenze Zeichen."""
    for datei, name in anzeige.items():
        text = text.replace(datei, name)
    return stilprofil.UNTERLAGE_NAME.sub(PLATTE_ERSATZ, text)[:grenze].strip()


# --- Claude --------------------------------------------------------------------------------------------------------

def _fragen(api, aid: str, fragen_strom, system: str, nachrichten: list, halten_takt_s: float, spur,
            schritt: str) -> str:
    """Ein Aufruf, ohne Websuche und ohne Wiederholung -> ganzer Antworttext. Keine Antwort -> _KeinText; Vergabe
    verloren -> cw._Verloren."""
    teile: list[str] = []
    with cw.halten(api, aid, halten_takt_s) as halter:
        spur.schritt(schritt)
        try:
            strom = iter(fragen_strom(system, nachrichten, denken=spur.denken))
            try:
                for stueck in strom:
                    if halter.verloren.is_set():
                        raise cw._Verloren
                    teile.append(stueck)
            finally:
                schliessen = getattr(strom, "close", None)
                if schliessen:
                    schliessen()
        except cw.LlmFehler:
            if halter.verloren.is_set():
                raise cw._Verloren from None
            raise _KeinText from None
    if halter.verloren.is_set():
        raise cw._Verloren
    text = "".join(teile)
    if not text.strip():
        raise _KeinText
    return text


def _lese_antwort(text: str, dateinamen: set[str]) -> dict[str, object]:
    """Antwort des Lese-Aufrufs -> dateiname -> Eintrag (der erste je Name). Wirft StilAntwortFehler."""
    d = stil_prompt.antwort_json(text)
    liste = d.get("unterlagen")
    if not isinstance(liste, list):
        raise stil_prompt.StilAntwortFehler('Das Objekt braucht eine Liste "unterlagen".')
    je: dict[str, object] = {}
    for eintrag in liste:
        if isinstance(eintrag, dict) and isinstance(eintrag.get("dateiname"), str):
            je.setdefault(eintrag["dateiname"], eintrag)
    if not dateinamen & set(je):
        raise stil_prompt.StilAntwortFehler("Keine der Unterlagen steht mit ihrem dateiname in der Antwort.")
    return je


def _lese_inhalt(liste: list[_Unterlage]) -> str | list[dict]:
    """Nutzerinhalt des Lese-Aufrufs: der Text, und haben Bild-Unterlagen ein Bild, dahinter je eines davon als
    Bildteil (wie die Bild-Aufrufe, cw._bild_als_teil), hoechstens min(LESE_BILDER_MAX, cw.MAX_BILDER). Der Text
    nennt je Bild-Unterlage die Nummer ihres Bildes."""
    platz = min(LESE_BILDER_MAX, cw.MAX_BILDER)
    bildteile: list[dict] = []
    eintraege: list[dict] = []
    for u in liste:
        nr = None
        if u.art == "bild" and u.bilder and len(bildteile) < platz:
            teil = cw._bild_als_teil(u.bilder[0].roh)
            if teil is not None:
                bildteile.append(teil)
                nr = len(bildteile)
        eintraege.append({"dateiname": u.dateiname, "anzeigename": u.anzeigename, "art": u.art, "text": u.text,
                          "aufbau": u.aufbau, "bild_nr": nr})
    text = stil_prompt.lesen_text(eintraege)
    return [{"type": "text", "text": text}, *bildteile] if bildteile else text


def _lesen(api, aid, fragen_strom, liste: list[_Unterlage], halten_takt_s, spur) -> dict[str, object]:
    """Lese-Aufruf plus hoechstens eine Korrektur. Scheitert er, _KeinText oder StilAntwortFehler."""
    nachrichten: list[dict] = [{"role": "user", "content": _lese_inhalt(liste)}]
    namen = {u.dateiname for u in liste}
    text = _fragen(api, aid, fragen_strom, stil_prompt.SYSTEM_LESEN, nachrichten, halten_takt_s, spur,
                   "Stilprofil: Frage an Claude")
    try:
        return _lese_antwort(text, namen)
    except stil_prompt.StilAntwortFehler as e:
        spur.schritt(f"Antwort geprüft: {e}")
        spur.korrektur()
        nachrichten += [{"role": "assistant", "content": text},
                        {"role": "user", "content": stil_prompt.korrektur_text(str(e))}]
    text = _fragen(api, aid, fragen_strom, stil_prompt.SYSTEM_LESEN, nachrichten, halten_takt_s, spur,
                   "Stilprofil: Frage an Claude (Korrektur)")
    return _lese_antwort(text, namen)


def _beschreiben(api, aid, fragen_strom, bilder: list[stil_bilder.Bild], halten_takt_s, spur,
                 hinweise: list[str]) -> dict[str, str]:
    """Bis zu BILD_AUFRUFE_MAX Aufrufe zu je cw.MAX_BILDER Bildern -> kennung -> Beschreibung. Ein gescheiterter
    Aufruf kostet nur seine Bilder."""
    beschreibung: dict[str, str] = {}
    gescheitert = False
    pakete = [bilder[i:i + cw.MAX_BILDER] for i in range(0, len(bilder), cw.MAX_BILDER)][:BILD_AUFRUFE_MAX]
    for nr, paket in enumerate(pakete, 1):
        teile = [(b, cw._bild_als_teil(b.roh)) for b in paket]
        teile = [(b, t) for b, t in teile if t is not None]
        if len(teile) < len(paket):
            gescheitert = True
        if not teile:
            continue
        gezeigt = [b for b, _ in teile]
        inhalt = [{"type": "text", "text": stil_prompt.bilder_text(gezeigt)}, *(t for _, t in teile)]
        try:
            text = _fragen(api, aid, fragen_strom, stil_prompt.SYSTEM_BILDER, [{"role": "user", "content": inhalt}],
                           halten_takt_s, spur, f"Stilprofil: Bilder beschreiben ({nr}/{len(pakete)})")
            d = stil_prompt.antwort_json(text)
        except (_KeinText, stil_prompt.StilAntwortFehler):
            gescheitert = True
            continue
        erlaubt = {b.kennung for b in gezeigt}
        liste = d.get("bilder") if isinstance(d.get("bilder"), list) else []
        for eintrag in liste:
            if not isinstance(eintrag, dict):
                continue
            kennung, text_ = eintrag.get("kennung"), eintrag.get("beschreibung")
            if kennung in erlaubt and isinstance(text_, str):
                text_ = " ".join(text_.split())[:stilprofil.BESCHREIBUNG_MAX].strip()
                if text_:
                    beschreibung.setdefault(kennung, text_)
        if len([k for k in erlaubt if k in beschreibung]) < len(erlaubt):
            gescheitert = True
    if gescheitert:
        hinweise.append(BILDER_NICHT)
    return beschreibung


# --- Unterlagen ----------------------------------------------------------------------------------------------------

def _unterlagen_holen(api, aid, auftrag: dict, halten_takt_s, hinweise: list[str]) -> list[_Unterlage]:
    """Anhaenge des Auftrags mit dem Namen einer Unterlage -> gelesene Unterlagen. Unlesbares wird Hinweis."""
    kontext = auftrag.get("kontext") if isinstance(auftrag.get("kontext"), dict) else {}
    anhaenge = kontext.get("anhaenge") if isinstance(kontext.get("anhaenge"), list) else []
    anhaenge = [a for a in anhaenge if isinstance(a, dict) and isinstance(a.get("name"), str)
                and stilprofil.UNTERLAGE_NAME.fullmatch(a["name"])]
    eindeutig: dict[str, dict] = {}
    for a in anhaenge:
        eindeutig.setdefault(a["name"], a)
    anhaenge = list(eindeutig.values())[:cw.MAX_ANHAENGE]
    titel = cw._titel(anhaenge)
    gelesen: list[_Unterlage] = []
    with cw.halten(api, aid, halten_takt_s) as halter:
        for i, a in enumerate(anhaenge, 1):
            name = a["name"]
            anzeige = titel.get(name) or f"Unterlage {i}"
            roh = cw._holen(api, aid, name, hinweise, anzeige)
            if halter.verloren.is_set():
                raise cw._Verloren
            if roh is None:
                continue
            text = unterlagen.text_aus(name, roh)
            bilder, bild_hinweise = stil_bilder.bilder_aus(name, roh)
            hinweise += [h.replace(name, anzeige) for h in bild_hinweise]
            aufbau = stil_bilder.folien_aufbau(roh)[:AUFBAU_MAX] if name.endswith(".pptx") else ""
            if not text and not aufbau and not bilder:
                hinweise.append(f"{anzeige}: kein lesbarer Inhalt, kein Teil im Stilprofil.")
                continue
            gelesen.append(_Unterlage(name, anzeige, "bild" if a.get("art") == "bild" else "dokument",
                                      text, aufbau, bilder))
    if halter.verloren.is_set():
        raise cw._Verloren
    return gelesen


def _vorhanden(api, mandant: str, gelesen: set[str], alt: dict | None, hinweise: list[str]) -> set[str]:
    """Dateinamen der Unterlagen, die es bei der Marke noch gibt. Ohne Namensliste (Route fehlt, Netz, Antwort
    kaputt) bleiben auch die alten Teile, mit dem Hinweis NAMEN_FEHLEN: nichts wird auf Verdacht verworfen."""
    try:
        namen = api.unterlagen_namen(mandant)
        return gelesen | {n for n in namen if isinstance(n, str)}
    except Exception:  # noqa: BLE001 - 404, Netz, Antwort kaputt: die alten Teile bleiben
        hinweise.append(NAMEN_FEHLEN)
    alte = alt.get("teile") if isinstance(alt, dict) else None
    return gelesen | (set(alte) if isinstance(alte, dict) else set())


# --- Ablauf --------------------------------------------------------------------------------------------------------

def stil_erstellen(api, aid: str, auftrag: dict, mandant: str, fragen_strom, halten_takt_s: float, spur,
                   wurzel_stil: str | None = None, jetzt=datetime.datetime.now) -> StilErgebnis:
    """Stilprofil aus den Unterlagen des Auftrags erstellen, ablegen und der VM melden. Wirft nur cw._Verloren."""
    wurzel_stil = wurzel_stil or stilprofil.wurzel()
    if not wurzel_stil:
        return StilErgebnis("", [ABLAGE_FEHLT], 0)
    try:
        return _erstellen(api, aid, auftrag, mandant, fragen_strom, halten_takt_s, spur, wurzel_stil, jetzt)
    except cw._Verloren:
        raise
    except Exception:  # noqa: BLE001 - der Stil-Schritt kippt den Marken-Lauf nie
        return StilErgebnis("", [STIL_FEHLER], 0)


def _erstellen(api, aid, auftrag, mandant, fragen_strom, halten_takt_s, spur, wurzel_stil, jetzt) -> StilErgebnis:
    hinweise: list[str] = []
    liste = _unterlagen_holen(api, aid, auftrag, halten_takt_s, hinweise)
    if not liste:
        return StilErgebnis("", hinweise + [KEINE_UNTERLAGEN], 0)
    spur.schritt(f"Stilprofil: {_anzahl(len(liste), 'Unterlage', 'Unterlagen')} gelesen")
    try:
        antwort = _lesen(api, aid, fragen_strom, liste, halten_takt_s, spur)
    except _KeinText:
        return StilErgebnis("", hinweise + [CLAUDE_NICHT], 0)
    except stil_prompt.StilAntwortFehler as e:
        return StilErgebnis("", hinweise + [LESEN_NICHT + str(e)], 0)

    stand = jetzt().isoformat(timespec="seconds")
    anzeige = {u.dateiname: u.anzeigename for u in liste}
    neu: dict[str, dict] = {}
    zwecke: list[dict] = []
    mit_teil: list[_Unterlage] = []
    for u in liste:
        if u.dateiname not in antwort:
            hinweise.append(f"{u.anzeigename}: fehlt in der Antwort, kein Teil im Stilprofil.")
            continue
        teil, z, frage, teil_hinweise = stilprofil.teil_pruefen(antwort[u.dateiname], u.text, u.art)
        frage = _ohne_plattennamen(frage, anzeige, stilprofil.FRAGE_MAX)
        teil["ton"]["beschreibung"] = _ohne_plattennamen(teil["ton"]["beschreibung"], anzeige,
                                                         stilprofil.BESCHREIBUNG_MAX)
        hinweise += [f"{u.anzeigename}: {h}" for h in teil_hinweise]
        neu[u.dateiname] = {**teil, "anzeigename": u.anzeigename, "art": u.art, "gelesen_am": stand}
        zwecke.append({"dateiname": u.dateiname, "zwecke": z, "frage": frage})
        mit_teil.append(u)
    if not neu:
        return StilErgebnis("", hinweise, 0)

    alle = list({b.kennung: b for u in mit_teil for b in u.bilder}.values())
    gewaehlt = stil_bilder.auswahl(alle, stil_bilder.BESCHREIBEN_MAX)
    if len(alle) > len(gewaehlt):
        hinweise.append(f"{_anzahl(len(alle) - len(gewaehlt), 'Bild', 'Bilder')} über der Grenze von "
                        f"{stil_bilder.BESCHREIBEN_MAX} nicht beschrieben.")
    beschreibung = (_beschreiben(api, aid, fragen_strom, gewaehlt, halten_takt_s, spur, hinweise)
                    if gewaehlt else {})
    for u in mit_teil:
        teil = neu[u.dateiname]
        teil["bilder"] = [{"kennung": b.kennung, "datei": f"{stilprofil.BILDER}/{b.kennung}.{b.endung}",
                           "herkunft": b.herkunft, "breite": b.breite, "hoehe": b.hoehe,
                           "beschreibung": beschreibung[b.kennung]}
                          for b in u.bilder if b.kennung in beschreibung]
        teil["avatar"] = (f"{stilprofil.BILDER}/{u.bilder[0].kennung}.{u.bilder[0].endung}"
                          if u.art == "bild" and u.bilder else None)

    alt = stilprofil.lesen(wurzel_stil, mandant)
    profil = stilprofil.zusammenfuehren(alt, neu, _vorhanden(api, mandant, set(neu), alt, hinweise), stand)
    hinweise += stilprofil.speichern(wurzel_stil, mandant, profil, alle)
    if stilprofil.lesen(wurzel_stil, mandant) != profil:
        return StilErgebnis("", hinweise + [NICHT_GESPEICHERT], 0)
    spur.schritt("Stilprofil gespeichert")
    try:
        api.stil(mandant, stilprofil.kurzfassung(profil, hinweise), zwecke)
    except Exception:  # noqa: BLE001 - das Profil liegt am PC, die Anzeige holt das naechste Lesen nach
        hinweise.append(MELDUNG_NICHT)

    hooks = sum(len(t["hooks"]) for t in neu.values())
    fakten = sum(len(t["fakten"]) for t in neu.values())
    bilder = sum(len(t["bilder"]) for t in neu.values())
    antwort_text = (f"Stilprofil aus {_anzahl(len(neu), 'Unterlage', 'Unterlagen')} erstellt: "
                    f"{_anzahl(hooks, 'Hook', 'Hooks')}, {_anzahl(fakten, 'Fakt', 'Fakten')}, "
                    f"{_anzahl(bilder, 'Bild', 'Bilder')}.")
    return StilErgebnis(antwort_text, hinweise, len(neu))
