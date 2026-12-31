"""Datenblock eines Strichmaennchen-Reels lesen und pruefen (31.12.2026).

Eine Konzeptseite traegt im Datenblock ``rowboat-konzept`` neben ``"art": "konzept"`` und ``bezuege`` das Objekt
``strich``: die Auftragsdatei des Zeichenprogramms (``strichfilm``). Dieses Modul holt sie aus der Seite und prueft sie
streng: nur bekannte Schluessel, Figurenarten, Posen, Szenen und Klaenge, Hoechstlaengen, nur Namen aus ``rollen``.

VENDORING-REGEL wie bei ``kurzvideo_lesen``: Diese Datei liegt BYTE-GLEICH beim Rowboat-Dienst, im Marketing und bei
Sales. Deshalb: genau eine Datei, nur Standardbibliothek, keine Importe aus diesem Repo, keine Ein-/Ausgabe, reines
ASCII (Umlaute als ``\\uXXXX``). Aenderungen nur hier (vibemind-os ``spaces/rowboat/deploy/headless/auftraege/``) und
danach erneut kopieren. Das Lesen des Blocks kommt aus ``konzept_lesen`` (``kl``), als Argument gereicht.

Die Auftragsdatei::

  {"titel", "thema"?, "ton"?, "ziel"?,
   "rollen":  {NAME: {"art", "farbe": [r, g, b], "ton"?, "tempo"?}},
   "sketche": [{"szene"?, "figuren": {NAME: {"x", "pose"?}}, "ablauf": [Eintrag, ...], "halten"?}],
   "schluss": {"gross", "danach", "frage", "klein", "marke"?}}

  Eintrag: genau eines von {"wer", "text"}, {"tafel", "dauer"}, {"stille"}, {"knall", "dauer"}; dazu freiwillig
  "posen", "x", "blick" (je Figur), "pause", "sfx", "sfx_ende". In "gross" steht {s} fuer die Sekunden des Films.
  "ton" und "ziel" sind Reste der ersten Fassung: erlaubt, aber ohne Wirkung.

Oeffentlich: ``lesen(html, kl)``, ``pruefen(auftrag, zeichen_max)`` (alle Fehlersaetze, leer heisst gueltig; wirft nie),
``zeilen``, ``sprecher_texte`` und ``zeichen`` (nur fuer geprueften Inhalt), ``saetze_der_zeile`` und die Grenzen."""
from __future__ import annotations

import math
import re

ARTEN = ("tim", "uwe", "lisa", "arzt", "kind", "erster")
POSEN = ("normal", "jubel", "zeigen", "hoch", "handy", "selfie", "foto", "foto_runter", "foto_hoch", "schulter", "tot")
SZENEN = ("tisch", "meteor", "grab")
KLAENGE = ("plopp", "klick", "bumm")
ZEICHEN_VORGABE = 600                    # so viele gesprochene Zeichen je Reel, wenn der Ort nichts anderes einstellt
ZEICHEN_HOECHST = 2000                   # mehr nimmt das Format nie, egal was eingestellt ist
ROLLEN_MAX = 6
SKETCHE_MIN, SKETCHE_MAX = 2, 7
FIGUREN_MAX = 3
EINTRAEGE_MAX = 12
ZEILEN_MAX = 8                           # gesprochene Zeilen je Sketch
TEXT_MAX = 80                            # Zeichen je gesprochener Zeile
WORTE_MAX = 6                            # Woerter je Satz
TITEL_MIN, TITEL_MAX = 3, 40
THEMA_MIN, THEMA_MAX = 3, 300
X_MIN, X_MAX = 120, 960
SCHLUSS_FELDER = (("gross", 3, 26), ("danach", 2, 24), ("frage", 3, 30), ("klein", 3, 40), ("marke", 1, 24))
TAFEL = (3, 18)                          # Zeilen, Zeichen je Zeile
KNALL_MAX = 8

_NAME = re.compile("[A-Z\u00c4\u00d6\u00dc][A-Z0-9\u00c4\u00d6\u00dc]{1,11}")
_DATEI = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,59}(?:\.mp4)?")
# nur was sich sprechen laesst: keine Klammern (Regie-Marken des Stimm-Dienstes), keine spitzen Klammern
_SPRECHBAR = re.compile("[A-Za-z0-9\u00c4\u00d6\u00dc\u00e4\u00f6\u00fc\u00df\u00c0-\u024f .,;:!?\u2026'\u2019&%\u20ac\u2013-]+")
_SATZGRENZE = re.compile("(?<=[.!?\u2026])\\s+")
_ENDE = (".", "!", "?", "\u2026")
# Satztrenner der Werkbank (claw/video_saetze): nach einer Ordnungszahl oder Abkuerzung trennt er nicht
_KEIN_ENDE = re.compile(r"(?:(?<!\w)(?:\d{1,2}|\w|ca|nr|dr|bzw|ggf|inkl|usw))\.$", re.IGNORECASE)
_STEUERZEICHEN = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff]")

_OBEN = ("titel", "thema", "ton", "ziel", "rollen", "sketche", "schluss")
_ROLLE = ("art", "farbe", "ton", "tempo")
_SKETCH = ("szene", "figuren", "ablauf", "halten")
_FIGUR = ("x", "pose")
_KERN = ("wer", "tafel", "stille", "knall")
_ZUSATZ = ("posen", "x", "blick", "pause", "sfx", "sfx_ende")
_EINTRAG = {"wer": ("wer", "text"), "tafel": ("tafel", "dauer"), "stille": ("stille",), "knall": ("knall", "dauer")}


class _Fehler(Exception):
    pass


# --- lesen ------------------------------------------------------------------------------------------------

def lesen(html: str, kl) -> tuple[dict | None, str | None]:
    """Objekt ``strich`` aus dem Datenblock der Seite: ``(objekt, None)``, ``(None, satz)`` bei unbrauchbarem Block,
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
    strich = geparst.get("strich")
    if not isinstance(strich, dict):
        return None, 'Im Datenblock fehlt das Objekt "strich".'
    return strich, None


# --- Auskunft ueber einen geprueften Auftrag ----------------------------------------------------------------

def zeilen(auftrag: dict) -> list[tuple[str, str]]:
    """Alle gesprochenen Zeilen in der Reihenfolge des Films: (Rolle, Text)."""
    return [(e["wer"], e["text"].strip()) for s in auftrag["sketche"] for e in s["ablauf"] if "wer" in e]


def sprecher_texte(auftrag: dict) -> dict[str, str]:
    """Je Rolle ihr ganzer Text, so wie er zum Sprechen geht (Zeilen mit einem Leerzeichen verbunden)."""
    aus: dict[str, list[str]] = {}
    for wer, text in zeilen(auftrag):
        aus.setdefault(wer, []).append(text)
    return {wer: " ".join(texte) for wer, texte in aus.items()}


def zeichen(auftrag: dict) -> int:
    """So viele Zeichen gehen zum Sprechen."""
    return sum(len(t) for t in sprecher_texte(auftrag).values())


def saetze_der_zeile(text: str) -> list[str]:
    return [s for s in _SATZGRENZE.split(text.strip()) if s]


# --- pruefen ------------------------------------------------------------------------------------------------

def _oder(werte: tuple[str, ...]) -> str:
    return ", ".join(werte[:-1]) + " oder " + werte[-1]


def _zahl(w, kleinst: float, groesst: float) -> bool:
    return (isinstance(w, (int, float)) and not isinstance(w, bool) and math.isfinite(w) and kleinst <= w <= groesst)


def _komma(z: float) -> str:
    return str(z).replace(".", ",")


def _erwarte_zahl(d: dict, k: str, kleinst: float, groesst: float, pflicht: bool = False) -> None:
    if (k in d or pflicht) and not _zahl(d.get(k), kleinst, groesst):
        raise _Fehler(f'"{k}" muss eine Zahl von {_komma(kleinst)} bis {_komma(groesst)} sein.')


def _nur(d, erlaubt: tuple[str, ...], was: str) -> None:
    if not isinstance(d, dict):
        raise _Fehler(f"{was} muss ein Objekt sein.")
    for k in d:
        if k not in erlaubt:
            raise _Fehler(f'{was} kennt kein Feld "{str(k)[:30]}".')


def _einzeilig(w, kleinst: int, groesst: int) -> bool:
    return (isinstance(w, str) and kleinst <= len(w.strip()) and len(w) <= groesst and "\n" not in w
            and _STEUERZEICHEN.search(w) is None)


def _mehrzeilig(w, hoechstens: int, breite: int) -> bool:
    if not isinstance(w, str) or not w.strip() or _STEUERZEICHEN.search(w):
        return False
    teile = w.split("\n")
    return len(teile) <= hoechstens and all(1 <= len(t.strip()) and len(t) <= breite for t in teile)


def _eines_von(w, werte: tuple[str, ...]) -> bool:
    return isinstance(w, str) and w in werte


def _kopf(a: dict) -> None:
    _nur(a, _OBEN, "Der Auftrag")
    if not _einzeilig(a.get("titel"), TITEL_MIN, TITEL_MAX):
        raise _Fehler(f'"titel" muss eine Zeile mit {TITEL_MIN} bis {TITEL_MAX} Zeichen sein.')
    if "thema" in a and not _einzeilig(a["thema"], THEMA_MIN, THEMA_MAX):
        raise _Fehler(f'"thema" muss eine Zeile mit {THEMA_MIN} bis {THEMA_MAX} Zeichen sein.')
    for k in ("ton", "ziel"):
        if k in a and not (isinstance(a[k], str) and _DATEI.fullmatch(a[k])):
            raise _Fehler(f'"{k}" darf nur ein einfacher Name ohne Ordner sein.')


def _rollen(rollen) -> None:
    if not isinstance(rollen, dict) or not 1 <= len(rollen) <= ROLLEN_MAX:
        raise _Fehler(f'"rollen" muss ein Objekt mit 1 bis {ROLLEN_MAX} Figuren sein.')
    for name, r in rollen.items():
        if not isinstance(name, str) or _NAME.fullmatch(name) is None:
            raise _Fehler('"rollen": Ein Name besteht aus 2 bis 12 Gro\u00dfbuchstaben oder Ziffern.')
        was = f'Die Rolle "{name}"'
        _nur(r, _ROLLE, was)
        if not _eines_von(r.get("art"), ARTEN):
            raise _Fehler(f'{was}: "art" muss einer von {_oder(ARTEN)} sein.')
        f = r.get("farbe")
        if not (isinstance(f, list) and len(f) == 3 and all(_zahl(w, 0, 255) and float(w).is_integer() for w in f)):
            raise _Fehler(f'{was}: "farbe" muss aus drei ganzen Zahlen von 0 bis 255 bestehen.')
        try:
            _erwarte_zahl(r, "ton", -8, 12)
            _erwarte_zahl(r, "tempo", 0.7, 1.3)
        except _Fehler as e:
            raise _Fehler(f"{was}: {e}") from None
    if sum(r["art"] == "erster" for r in rollen.values()) > 1:
        raise _Fehler('"rollen": Die Art "erster" gibt es h\u00f6chstens einmal.')


def _text(text) -> None:
    if not _einzeilig(text, 1, TEXT_MAX):
        raise _Fehler(f'"text" muss eine Zeile mit 1 bis {TEXT_MAX} Zeichen sein.')
    if _SPRECHBAR.fullmatch(text) is None:
        raise _Fehler('"text" darf nur Buchstaben, Ziffern und einfache Satzzeichen haben (keine Klammern, keine '
                      'Anf\u00fchrungszeichen).')
    if not text.strip().endswith(_ENDE):
        raise _Fehler('"text" muss auf ".", "!", "?" oder "\u2026" enden.')
    for satz in saetze_der_zeile(text):
        worte = [w for w in satz.split() if any(z.isalnum() for z in w)]
        if not worte:
            raise _Fehler('"text" hat einen Satz ohne Wort.')
        if len(worte) > WORTE_MAX:
            raise _Fehler(f'"text" hat einen Satz mit {len(worte)} W\u00f6rtern; erlaubt sind {WORTE_MAX}.')
        if not (satz[0].isupper() or satz[0].isdigit()):
            raise _Fehler('"text": Jeder Satz beginnt mit einem Gro\u00dfbuchstaben oder einer Ziffer.')
        if _KEIN_ENDE.search(satz):
            raise _Fehler('"text": Schreibe Abk\u00fcrzungen und Zahlen vor einem Punkt aus.')


def _je_figur(e: dict, k: str, figuren: dict, passt, satz: str) -> None:
    if k not in e:
        return
    w = e[k]
    if not isinstance(w, dict) or not w:
        raise _Fehler(f'"{k}" muss ein Objekt mit Figuren dieses Sketches sein.')
    for name, wert in w.items():
        if name not in figuren:
            raise _Fehler(f'"{k}" nennt "{str(name)[:20]}"; die Figur steht nicht in "figuren".')
        if not passt(wert):
            raise _Fehler(f'"{k}" {satz}')


def _eintrag(e, rollen: dict, figuren: dict, nach_knall: bool) -> str:
    """Prueft einen Eintrag im Ablauf und gibt seine Art zurueck."""
    if not isinstance(e, dict):
        raise _Fehler("Ein Eintrag muss ein Objekt sein.")
    arten = [k for k in _KERN if k in e]
    if len(arten) != 1:
        raise _Fehler(f'Ein Eintrag braucht genau eines von "{_oder(_KERN)}".')
    art = arten[0]
    _nur(e, _EINTRAG[art] + _ZUSATZ, f'Ein Eintrag mit "{art}"')
    if art == "wer":
        if not isinstance(e["wer"], str) or e["wer"] not in rollen:
            raise _Fehler('"wer" muss eine Figur aus "rollen" sein.')
        ist_erster = rollen[e["wer"]]["art"] == "erster"
        if not ist_erster and e["wer"] not in figuren:
            raise _Fehler(f'"{e["wer"]}" spricht, steht aber nicht in "figuren".')
        if nach_knall and not ist_erster:
            raise _Fehler('Nach "knall" ist nur noch die Figur der Art "erster" zu sehen; sonst spricht niemand.')
        _text(e.get("text"))
    elif art == "tafel":
        if not _mehrzeilig(e["tafel"], *TAFEL):
            raise _Fehler(f'"tafel" muss 1 bis {TAFEL[0]} Zeilen mit je h\u00f6chstens {TAFEL[1]} Zeichen haben.')
    elif art == "knall":
        if nach_knall:
            raise _Fehler('"knall" gibt es je Sketch h\u00f6chstens einmal.')
        if not _einzeilig(e["knall"], 1, KNALL_MAX):
            raise _Fehler(f'"knall" muss ein Wort mit h\u00f6chstens {KNALL_MAX} Zeichen sein.')
    else:
        _erwarte_zahl(e, "stille", 0.1, 3, True)
    if art in ("tafel", "knall"):
        _erwarte_zahl(e, "dauer", 0.3, 3, True)
    _erwarte_zahl(e, "pause", 0, 2)
    _je_figur(e, "posen", figuren, lambda w: _eines_von(w, POSEN), f"kennt nur {_oder(POSEN)}.")
    _je_figur(e, "x", figuren, lambda w: _zahl(w, X_MIN, X_MAX), f"muss von {X_MIN} bis {X_MAX} gehen.")
    _je_figur(e, "blick", figuren, lambda w: _zahl(w, -1, 1) and w != 0 and float(w).is_integer(),
              "muss -1 (links) oder 1 (rechts) sein.")
    for k in ("sfx", "sfx_ende"):
        if k in e and not _eines_von(e[k], KLAENGE):
            raise _Fehler(f'"{k}" muss einer von {_oder(KLAENGE)} sein.')
    return art


def _sketch(s, rollen: dict) -> None:
    _nur(s, _SKETCH, "Ein Sketch")
    if "szene" in s and not _eines_von(s["szene"], SZENEN):
        raise _Fehler(f'"szene" muss einer von {_oder(SZENEN)} sein.')
    figuren = s.get("figuren")
    if not isinstance(figuren, dict) or not 1 <= len(figuren) <= FIGUREN_MAX:
        raise _Fehler(f'"figuren" muss ein Objekt mit 1 bis {FIGUREN_MAX} Figuren sein.')
    for name, f in figuren.items():
        if name not in rollen:
            raise _Fehler(f'"figuren" nennt "{str(name)[:20]}"; die Figur steht nicht in "rollen".')
        if rollen[name]["art"] == "erster":
            raise _Fehler(f'"{name}" steht nicht in "figuren"; die Figur springt beim Sprechen von selbst ins Bild.')
        _nur(f, _FIGUR, f'"figuren": "{name}"')
        _erwarte_zahl(f, "x", X_MIN, X_MAX, True)
        if "pose" in f and not _eines_von(f["pose"], POSEN):
            raise _Fehler(f'"pose" muss einer von {_oder(POSEN)} sein.')
    ablauf = s.get("ablauf")
    if not isinstance(ablauf, list) or not 1 <= len(ablauf) <= EINTRAEGE_MAX:
        raise _Fehler(f'"ablauf" muss eine Liste mit 1 bis {EINTRAEGE_MAX} Eintr\u00e4gen sein.')
    arten: list[str] = []
    for nr, e in enumerate(ablauf, start=1):
        try:
            arten.append(_eintrag(e, rollen, figuren, "knall" in arten))
        except _Fehler as f:
            raise _Fehler(f"Eintrag {nr}: {f}") from None
    if not 1 <= arten.count("wer") <= ZEILEN_MAX:
        raise _Fehler(f"Ein Sketch braucht 1 bis {ZEILEN_MAX} gesprochene Zeilen.")
    _erwarte_zahl(s, "halten", 0, 2)


def _schluss(s) -> None:
    _nur(s, tuple(k for k, _, _ in SCHLUSS_FELDER), '"schluss"')
    for k, hoechstens, breite in SCHLUSS_FELDER:
        if k == "marke" and k not in s:
            continue
        if not _mehrzeilig(s.get(k), hoechstens, breite):
            raise _Fehler(f'"schluss": "{k}" muss 1 bis {hoechstens} Zeilen mit je h\u00f6chstens {breite} Zeichen '
                          'haben.')
        rest = s[k].replace("{s}", "") if k == "gross" else s[k]
        if "{" in rest or "}" in rest:
            raise _Fehler(f'"schluss": "{k}" darf keine geschweiften Klammern haben (nur "gross" kennt {{s}}).')


def pruefen(auftrag, zeichen_max: int = ZEICHEN_HOECHST) -> list[str]:
    """Alle Fehlersaetze in fester Reihenfolge (Kopf, Rollen, je Sketch einer, Schluss, Laenge); leer heisst gueltig.
    Wirft nie."""
    if not isinstance(auftrag, dict):
        return ["Der Auftrag muss ein Objekt sein."]
    fehler: list[str] = []

    def lauf(pruefung, *argumente, vor: str = "") -> bool:
        try:
            pruefung(*argumente)
            return True
        except _Fehler as e:
            fehler.append(f"{vor}{e}")
        except Exception:  # noqa: BLE001 - unlesbarer Inhalt ist ein Fehler des Auftrags, kein Absturz
            fehler.append(f"{vor}Der Inhalt ist nicht lesbar.")
        return False

    lauf(_kopf, auftrag)
    rollen_ok = lauf(_rollen, auftrag.get("rollen"))
    sketche = auftrag.get("sketche")
    if not isinstance(sketche, list) or not SKETCHE_MIN <= len(sketche) <= SKETCHE_MAX:
        fehler.append(f'"sketche" muss eine Liste mit {SKETCHE_MIN} bis {SKETCHE_MAX} Sketchen sein.')
    elif rollen_ok:                      # ohne gueltige Rollen waere jeder Satz zu einem Sketch ein Folgefehler
        for nr, s in enumerate(sketche, start=1):
            lauf(_sketch, s, auftrag["rollen"], vor=f"Sketch {nr}: ")
    lauf(_schluss, auftrag.get("schluss"))
    if not fehler:
        grenze = min(int(zeichen_max), ZEICHEN_HOECHST)
        n = zeichen(auftrag)
        if n > grenze:
            fehler.append(f"Der gesprochene Text hat {n} Zeichen; erlaubt sind {grenze}.")
    return fehler
