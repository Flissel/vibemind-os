"""Datenblock eines Song-Reels lesen und pruefen (02.01.2027).

Eine Konzeptseite traegt im Datenblock ``rowboat-konzept`` neben ``"art": "konzept"`` und ``bezuege`` das Objekt ``song``:
die Auftragsdatei des Zeichenprogramms (``songfilm``). Dieses Modul holt sie aus der Seite und prueft sie streng: nur
bekannte Schluessel, Szenen-Arten und Zeichen, Hoechstlaengen, nur Rollen, die es gibt.

VENDORING-REGEL wie bei ``strich_lesen``: Diese Datei wird BYTE-GLEICH kopiert (Sales, Rowboat-Dienst). Deshalb: genau eine
Datei, nur Standardbibliothek, keine Importe aus diesem Repo, keine Ein-/Ausgabe, reines ASCII (Umlaute als ``\\uXXXX``).
Aenderungen nur hier (vibemind-os ``spaces/marketing/workers/``) und danach erneut kopieren. Das Lesen des Blocks kommt aus
``konzept_lesen`` (``kl``), als Argument gereicht.

Die Auftragsdatei::

  {"titel", "thema"?, "song": <Kennung des Songs im Musik-Space>,
   "rollen":  {"saenger": FIGUR, "partner"?: FIGUR oder null, "gaeste"?: [FIGUR, ...]},
   "schauplatz"?: ORT oder null,
   "szenen":  [{"ab_zeile": 0, SZENE}, {"ab_zeile": 2, SZENE}, ...],
   "vorspiel"?: {SZENE}, "zwischenspiel"?: {SZENE},
   "schluss": {"gross", "klein"?: [Zeile, ...], "marke"?}}

  FIGUR und ORT sind Dateinamen ohne Endung im Figuren-Ordner (``songfiguren``): a-z, 0-9, "-" und "_".
  SZENE: "art" aus ARTEN; bei "nah" und "allein" freiwillig "wer" ("saenger" oder "partner", Vorgabe "saenger"); bei
  "nah" freiwillig "zeichen" (herz, frage, ausruf). Arten aus MIT_PARTNER brauchen einen Partner.
  "ab_zeile" zaehlt ab 0 in den Textzeilen, die der Musik-Space zum Song liefert (``textzeilen``). Die erste Szene beginnt
  bei 0, jede weitere spaeter. Eine Szene gilt bis zur naechsten. Der Songtext selbst steht nie in der Auftragsdatei; ob es
  die Zeile gibt, prueft erst der Planer.

Oeffentlich: ``lesen(html, kl)``, ``pruefen(auftrag)`` (alle Fehlersaetze, leer heisst gueltig; wirft nie), ``figuren`` und
``partner`` (nur fuer geprueften Inhalt) und die Grenzen."""
from __future__ import annotations

import re

ARTEN = ("spiel", "tanz", "nah", "beide_nah", "allein", "party", "wolke")
MIT_PARTNER = ("spiel", "tanz", "beide_nah", "party", "wolke")
MIT_WER = ("nah", "allein")
WER = ("saenger", "partner")
ZEICHEN = ("herz", "frage", "ausruf")
SZENEN_MAX = 80
GAESTE_MAX = 4
ZEILE_MAX = 400                          # groesste Zeilennummer, die eine Szene nennen darf
TITEL_MIN, TITEL_MAX = 3, 40
THEMA_MIN, THEMA_MAX = 3, 300
GROSS = (3, 26)                          # Zeilen, Zeichen je Zeile
KLEIN = (3, 40)                          # Eintraege, Zeichen je Eintrag
MARKE_MAX = 24
SONG_MAX = 128

_SONG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")          # wie die Kennungen im Bestand des Musik-Space
_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
_STEUERZEICHEN = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff]")

_OBEN = ("titel", "thema", "song", "rollen", "schauplatz", "szenen", "vorspiel", "zwischenspiel", "schluss")
_ROLLEN = ("saenger", "partner", "gaeste")
_SZENE = ("art", "wer", "zeichen")
_SCHLUSS = ("gross", "klein", "marke")


class _Fehler(Exception):
    pass


# --- lesen ------------------------------------------------------------------------------------------------

def lesen(html: str, kl) -> tuple[dict | None, str | None]:
    """Objekt ``song`` aus dem Datenblock der Seite: ``(objekt, None)``, ``(None, satz)`` bei unbrauchbarem Block,
    ``(None, None)`` ohne Datenblock. Das Objekt ist ungeprueft."""
    roh = kl._block_finden(html)
    if roh is None:
        return None, None
    if len(roh) > kl.BLOCK_MAX or kl.utf16_laenge(roh) > kl.BLOCK_MAX:
        return None, f"Der Datenblock ist l\u00e4nger als {kl.BLOCK_MAX} Zeichen und wird ignoriert."
    try:
        geparst = kl._json_parse(roh)
    except ValueError:
        return None, "Der Datenblock enth\u00e4lt kein g\u00fcltiges JSON und wird ignoriert."
    if not isinstance(geparst, dict):
        return None, "Der Datenblock muss ein JSON-Objekt sein und wird ignoriert."
    if geparst.get("art") != "konzept":
        return None, 'Im Datenblock fehlt "art" mit dem Wert "konzept".'
    bezuege = geparst.get("bezuege")
    if not isinstance(bezuege, list) or not all(isinstance(b, str) for b in bezuege):
        return None, 'Im Datenblock muss "bezuege" eine Liste von Zeichenketten sein.'
    song = geparst.get("song")
    if not isinstance(song, dict):
        return None, 'Im Datenblock fehlt das Objekt "song".'
    return song, None


# --- Auskunft ueber einen geprueften Auftrag ----------------------------------------------------------------

def partner(auftrag: dict) -> str | None:
    return auftrag["rollen"].get("partner")


def figuren(auftrag: dict) -> list[str]:
    """Alle Figuren: Saenger, Partner (wenn es einen gibt), Gaeste."""
    r = auftrag["rollen"]
    return [r["saenger"], *([r["partner"]] if r.get("partner") else []), *r.get("gaeste", [])]


# --- pruefen ------------------------------------------------------------------------------------------------

def _oder(werte: tuple[str, ...]) -> str:
    return ", ".join(werte[:-1]) + " oder " + werte[-1]


def _nur(d, erlaubt: tuple[str, ...], was: str) -> None:
    if not isinstance(d, dict):
        raise _Fehler(f"{was} muss ein Objekt sein.")
    for k in d:
        if k not in erlaubt:
            raise _Fehler(f'{was} kennt kein Feld "{str(k)[:30]}".')


def _einzeilig(w, kleinst: int, groesst: int) -> bool:
    return (isinstance(w, str) and kleinst <= len(w.strip()) and len(w) <= groesst and "\n" not in w
            and _STEUERZEICHEN.search(w) is None)


def _name(w, was: str) -> None:
    if not isinstance(w, str) or _NAME.fullmatch(w) is None:
        raise _Fehler(f'{was} muss ein Name aus 1 bis 40 Kleinbuchstaben, Ziffern, "-" oder "_" sein.')


def _kopf(a: dict) -> None:
    _nur(a, _OBEN, "Der Auftrag")
    if not _einzeilig(a.get("titel"), TITEL_MIN, TITEL_MAX):
        raise _Fehler(f'"titel" muss eine Zeile mit {TITEL_MIN} bis {TITEL_MAX} Zeichen sein.')
    if "thema" in a and not _einzeilig(a["thema"], THEMA_MIN, THEMA_MAX):
        raise _Fehler(f'"thema" muss eine Zeile mit {THEMA_MIN} bis {THEMA_MAX} Zeichen sein.')
    song = a.get("song")
    if not isinstance(song, str) or len(song) > SONG_MAX or _SONG.fullmatch(song) is None:
        raise _Fehler('"song" muss die Kennung eines Songs im Musik-Space sein.')
    if a.get("schauplatz") is not None:
        _name(a["schauplatz"], '"schauplatz"')


def _rollen(r) -> None:
    _nur(r, _ROLLEN, '"rollen"')
    _name(r.get("saenger"), '"rollen": "saenger"')
    if r.get("partner") is not None:
        _name(r["partner"], '"rollen": "partner"')
    gaeste = r.get("gaeste", [])
    if not isinstance(gaeste, list) or len(gaeste) > GAESTE_MAX:
        raise _Fehler(f'"rollen": "gaeste" muss eine Liste mit h\u00f6chstens {GAESTE_MAX} Figuren sein.')
    for g in gaeste:
        _name(g, '"rollen": Ein Gast')
    alle = figuren({"rollen": r})
    if len(set(alle)) != len(alle):
        raise _Fehler('"rollen": Jede Figur darf nur einmal vorkommen.')


def _szene(s, hat_partner: bool, was: str, dazu: tuple[str, ...] = ()) -> None:
    _nur(s, dazu + _SZENE, was)
    art = s.get("art")
    if not isinstance(art, str) or art not in ARTEN:
        raise _Fehler(f'{was}: "art" muss einer von {_oder(ARTEN)} sein.')
    if "wer" in s:
        if art not in MIT_WER:
            raise _Fehler(f'{was}: "wer" gibt es nur bei {_oder(MIT_WER)}.')
        if not isinstance(s["wer"], str) or s["wer"] not in WER:
            raise _Fehler(f'{was}: "wer" muss {_oder(WER)} sein.')
    if "zeichen" in s:
        if art != "nah":
            raise _Fehler(f'{was}: "zeichen" gibt es nur bei nah.')
        if not isinstance(s["zeichen"], str) or s["zeichen"] not in ZEICHEN:
            raise _Fehler(f'{was}: "zeichen" muss einer von {_oder(ZEICHEN)} sein.')
    if not hat_partner and (art in MIT_PARTNER or s.get("wer") == "partner"):
        raise _Fehler(f'{was} braucht einen "partner" in "rollen".')


def _szenen(szenen, hat_partner: bool) -> None:
    davor = -1
    for nr, s in enumerate(szenen, start=1):
        was = f"Szene {nr}"
        _szene(s, hat_partner, was, ("ab_zeile",))
        ab = s.get("ab_zeile")
        if not isinstance(ab, int) or isinstance(ab, bool) or not 0 <= ab <= ZEILE_MAX:
            raise _Fehler(f'{was}: "ab_zeile" muss eine ganze Zahl von 0 bis {ZEILE_MAX} sein.')
        if nr == 1 and ab != 0:
            raise _Fehler('Szene 1: "ab_zeile" muss 0 sein.')
        if ab <= davor:
            raise _Fehler(f'{was}: "ab_zeile" muss gr\u00f6\u00dfer sein als in der Szene davor.')
        davor = ab


def _schluss(s) -> None:
    _nur(s, _SCHLUSS, '"schluss"')
    gross = s.get("gross")
    zeilen = gross.split("\n") if isinstance(gross, str) else []
    if not 1 <= len(zeilen) <= GROSS[0] or not all(_einzeilig(z, 1, GROSS[1]) for z in zeilen):
        raise _Fehler(f'"schluss": "gross" muss 1 bis {GROSS[0]} Zeilen mit je h\u00f6chstens {GROSS[1]} Zeichen haben.')
    klein = s.get("klein", [])
    if not isinstance(klein, list) or len(klein) > KLEIN[0] or not all(_einzeilig(z, 1, KLEIN[1]) for z in klein):
        raise _Fehler(f'"schluss": "klein" muss eine Liste mit h\u00f6chstens {KLEIN[0]} Zeilen zu je h\u00f6chstens '
                      f'{KLEIN[1]} Zeichen sein.')
    if "marke" in s and not _einzeilig(s["marke"], 1, MARKE_MAX):
        raise _Fehler(f'"schluss": "marke" muss eine Zeile mit h\u00f6chstens {MARKE_MAX} Zeichen sein.')


def pruefen(auftrag) -> list[str]:
    """Alle Fehlersaetze in fester Reihenfolge (Kopf, Rollen, Szenen, Vorspiel, Zwischenspiel, Schluss; je Teil der
    erste Fund); leer heisst gueltig. Wirft nie."""
    if not isinstance(auftrag, dict):
        return ["Der Auftrag muss ein Objekt sein."]
    fehler: list[str] = []

    def lauf(pruefung, *argumente) -> bool:
        try:
            pruefung(*argumente)
            return True
        except _Fehler as e:
            fehler.append(str(e))
        except Exception:  # noqa: BLE001 - unlesbarer Inhalt ist ein Fehler des Auftrags, kein Absturz
            fehler.append("Der Inhalt ist nicht lesbar.")
        return False

    lauf(_kopf, auftrag)
    rollen_ok = lauf(_rollen, auftrag.get("rollen"))
    szenen = auftrag.get("szenen")
    if not isinstance(szenen, list) or not 1 <= len(szenen) <= SZENEN_MAX:
        fehler.append(f'"szenen" muss eine Liste mit 1 bis {SZENEN_MAX} Szenen sein.')
        szenen = None
    if rollen_ok:                        # ohne gueltige Rollen waere jeder Satz zu einer Szene ein Folgefehler
        hat_partner = partner(auftrag) is not None
        if szenen is not None:
            lauf(_szenen, szenen, hat_partner)
        for k in ("vorspiel", "zwischenspiel"):
            if k in auftrag:
                lauf(_szene, auftrag[k], hat_partner, f'"{k}"')
    lauf(_schluss, auftrag.get("schluss"))
    return fehler
