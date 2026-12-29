"""Mitschriften-Lauf: freigegebene Mitschriften aus sales-claw als Notizen nach Rowboat (CLI).

Quelle ist allein `sales.rowboat_mitschriften`; was dort fehlt, verschwindet auch hier. Ziel ist
`Mitschriften/<Art>/<JJJJ-MM-TT> <Titel>.md`.

- Eigene Dateien sind nur solche mit `erzeugt_von: rowboat-mitschriften` im Kopf, auch wenn sie jemand in einen
  anderen Ordner gezogen hat (dort wird nur entfernt, nie geaendert). Alles andere wird nie ueberschrieben,
  verschoben oder entfernt; vor jedem Schreiben und Entfernen wird der Kopf erneut gelesen.
  `Mitschriften/Anmerkungen/` gehoert dem Menschen und wird nicht einmal gelesen. Symlinks werden nie verfolgt.
- Reihenfolge: entfernen (ohne Obergrenze, Datenschutz zuerst), beide `.gitignore` pflegen, umziehen (hoechstens
  fuenf je Lauf, denn jeder Umzug ist fuer den Wissens-Spiegel eine Loeschung), schreiben. Ohne gepflegte
  `.gitignore` wird nur entfernt: Notizen duerfen nie in Rowboats Versionsgeschichte landen.
- Von einer noch freigegebenen Mitschrift bleibt immer mindestens eine Kopie liegen.
- Der Wissens-Spiegel legt Kopien an (`... (Konflikt ...).md` daneben, `_konflikte/<Tag>/...`, dort auch mit
  Endung `.md.1`). Sie tragen denselben Kopf und werden mit aufgeraeumt.

Protokoll nur mit Zahlen, gekuerzten Kennungen und Fehlertypen. Exit-Codes: 0 ok, ausgeschaltet oder Sperre
belegt; 1 Abweichung (fremde Datei am Ziel, `.gitignore` fremd, Dateifehler) oder Konfig-Fehler; 2 DB-Fehler,
nichts geaendert.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

_HIER = Path(__file__).resolve().parent
for _ordner in (_HIER.parents[2], _HIER.parent / "scripts", _HIER):  # Repo-Wurzel, wissens_spiegel, Module
    if str(_ordner) not in sys.path:
        sys.path.insert(0, str(_ordner))

from ablage import KOPF_MAX, TMP_ENDUNG, _kopf, _lesen, _loeschen, _pfad, _schreiben_atomar  # noqa: E402
from laeden import env_werte  # noqa: E402
from lauf import gitignore_pflegen  # noqa: E402
from namen import MAIL_MUSTER, dateistamm, eindeutig  # noqa: E402
from quelle import BERLIN, UUID_MUSTER, DbFehler, Mitschrift, PsqlQuelle  # noqa: E402
from sperre import SPERRE_STANDARD, sperre  # noqa: E402
from termine import _einzeilig  # noqa: E402
from wissens_spiegel import KONFLIKTE, besitzer, ist_konfliktdatei  # noqa: E402

ERZEUGT_VON = "rowboat-mitschriften"
SCHALTER = "ROWBOAT_MITSCHRIFTEN"
ORDNER = "Mitschriften"
ANMERKUNGEN = "Anmerkungen"
UMZUEGE = 5
WARTEN_S = 60
MAX_TITEL = 200
# Namen so kurz, dass der ganze Pfad samt Kennung und Konfliktzusatz unter `MAX_PFAD` bleibt und jeder Name
# auch als Zwischendatei unter 255 Byte (Grenze auf der Zentrale; ein Emoji zaehlt dort vier).
MAX_ART = 50
MAX_STAMM = 80
MAX_STAMM_BYTES = 160
_ZAEHLER = ("geschrieben", "verschoben", "entfernt", "unveraendert", "zurueckgestellt", "abweichung")
_ZUERST = datetime.min.replace(tzinfo=timezone.utc)
_NOTIZ = re.compile(r"\.md(\.\d+)?$", re.IGNORECASE)
_NOTIZ_DRAUSSEN = re.compile(r"\.md$", re.IGNORECASE)
_PUNKTE = re.compile(r"\.{2,}")
# Zeichen, die YAML oder UTF-8 nicht tragen (Zeilenumbrueche macht `_einzeilig` zu Leerzeichen).
_UNDRUCKBAR = re.compile("[^\t\n\r\x20-\x7e\x85\xa0-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_ENTITAET = re.compile(r"&(?=#?\w+;)")  # `&#91;&#91;` wuerde im Editor zu `[[`
# Was am Zeilenanfang einen Block eroeffnet: Ueberschrift, Liste, Linie, Codezaun.
_BLOCKANFANG = re.compile(r"#{1,6}(?:\s|$)|[-+*](?:\s|$)|---|~~~|([*_])(?:\s*\1){2,}\s*$")
_NUMMER = re.compile(r"^(\d{1,9})([.)])(?=\s|$)")
log = logging.getLogger("geschaeftsdaten")


# --- Notiz ------------------------------------------------------------------------------------------

def _wert(roh: Any, max_len: int | None = None) -> str:
    """Fremdtext fuer den Kopf: einzeilig, ohne E-Mail-Adressen, Links und Agentenbefehle."""
    if not isinstance(roh, str):
        return ""
    return _einzeilig(MAIL_MUSTER.sub("[E-Mail entfernt]", _UNDRUCKBAR.sub(" ", roh)), max_len) or ""


def _text(roh: Any, max_len: int | None = None) -> str:
    """Fremdtext fuer den Rumpf: wie `_wert`, dazu ohne Markdown-Bloecke und HTML-Entitaeten."""
    s = _ENTITAET.sub(r"\\&", _wert(roh, max_len))
    return "\\" + s if _BLOCKANFANG.match(s) else _NUMMER.sub(r"\1\\\2", s)


def _punkt(roh: Any) -> str:
    """Listenpunkt aus einem Text oder aus `{text, datum}`; leer bleibt leer."""
    text = _text(roh.get("text") if isinstance(roh, dict) else roh)
    if not text:
        return ""
    try:
        bis = f" (bis {date.fromisoformat(roh['datum']):%d.%m.%Y})" if isinstance(roh, dict) else ""
    except (KeyError, TypeError, ValueError):
        bis = ""
    return f"- {text}{bis}"


def _liste(roh: Any) -> list:
    return roh if isinstance(roh, list) else []


def _themen(roh: Any) -> str:
    bloecke: list[str] = []
    for t in _liste(roh):
        if not isinstance(t, dict):
            continue
        thema, inhalt = _text(t.get("thema")), _text(t.get("inhalt"))
        if thema or inhalt:
            bloecke += [f"### {thema or 'Ohne Titel'}", *([inhalt] if inhalt else [])]
    return "\n\n".join(bloecke)


def notiz(m: Mitschrift) -> str:
    """Die ganze Notiz; ohne leere Abschnitte und ohne Zeitpunkt des Laufs (sonst schriebe jeder Lauf neu)."""
    beginn = m.beginn.astimezone(BERLIN)
    kopf = ["---", f"erzeugt_von: {ERZEUGT_VON}", "quelle: sales-claw", f"schluessel: {m.id}",
            # JSON-Zeichenketten sind gueltiges YAML in Anfuehrungszeichen.
            f"art: {json.dumps(_wert(m.art, MAX_TITEL), ensure_ascii=False)}",
            f"titel: {json.dumps(_wert(m.titel, MAX_TITEL) or 'Termin', ensure_ascii=False)}",
            f"datum: {beginn.date().isoformat()}", f'uhrzeit: "{beginn:%H:%M}"', *(["handbuch: ja"] if m.handbuch else []), "---"]

    def punkte(feld: str) -> str:
        return "\n".join(p for p in map(_punkt, _liste(m.inhalt.get(feld))) if p)

    abschnitte = [
        ("Kurzfassung", _text(m.inhalt.get("kurzfassung"))),
        ("Entscheidungen", punkte("entscheidungen")),
        ("Meine Zusagen", punkte("zusagen_eigene")),
        ("Zusagen der Gegenseite", punkte("zusagen_andere")),
        ("Nächste Schritte", punkte("naechste_schritte")),
        ("Offene Fragen", punkte("offene_fragen")),
        ("Themen", _themen(m.inhalt.get("themen"))),
        ("Ideen", punkte("ideen")),
        ("Beteiligte", punkte("beteiligte")),
    ]
    rumpf = [f"# {_text(m.titel, MAX_TITEL) or 'Termin'}",
             f"{_text(m.art, MAX_TITEL) or 'Ohne Art'} · {beginn:%d.%m.%Y, %H:%M}"]
    for titel, inhalt in abschnitte:
        if inhalt:
            rumpf += [f"## {titel}", inhalt]
    return "\n".join(kopf) + "\n\n" + "\n\n".join(rumpf) + "\n"


# --- Namen ------------------------------------------------------------------------------------------

def _stamm(roh: str, ersatz: str, max_len: int) -> str:
    # Klammern wie im Text der Notiz (kein `[[...]]` im Namen); Adressen fallen in Namen ganz weg.
    s = dateistamm(_einzeilig(MAIL_MUSTER.sub(" ", _UNDRUCKBAR.sub(" ", roh))), ersatz, max_len)
    s = _PUNKTE.sub("…", s)  # Rowboat oeffnet keinen Pfad, in dem irgendwo `..` steht
    return s.encode("utf-8")[:MAX_STAMM_BYTES].decode("utf-8", errors="ignore").rstrip(" .") or ersatz


def _wunschpfade(zeilen: list[Mitschrift], wissen: Path) -> dict[str, str]:
    """Kennung -> Pfad ohne Endung und ohne Zusatz bei gleichem Namen.

    Ein Ordner behaelt seine vorhandene Schreibweise, auch wenn er leer ist: `Kurse/` neben `kurse/` waere am
    PC derselbe Ordner, und der Wissens-Spiegel uebergeht solche Pfade."""
    wurzel = wissen / ORDNER
    ordner: dict[str, str] = {}
    if wurzel.is_dir() and not wurzel.is_symlink():
        for p in sorted(wurzel.iterdir()):
            if p.is_dir() and not p.is_symlink():
                ordner.setdefault(_gleich(p.name), p.name)
    wuensche = {}
    for m in zeilen:
        art = _stamm(m.art, "Ohne Art", MAX_ART)
        if _gleich(art) == _gleich(ANMERKUNGEN):
            art += " (Art)"
        art = ordner.setdefault(_gleich(art), art)
        tag = m.beginn.astimezone(BERLIN).date().isoformat()
        wuensche[m.id] = f"{ORDNER}/{art}/{tag} {_stamm(m.titel, 'Termin', MAX_STAMM)}"
    return wuensche


def _gleich(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def _pfade(zeilen: list[Mitschrift], wuensche: dict[str, str], liegt: dict[str, str]) -> dict[str, str]:
    """Kennung -> eindeutiger Pfad ohne Endung. Bei gleichem Namen behaelt ihn, wer schon so auf der Platte
    liegt (`liegt`), sonst der frueheste Beginn; alle weiteren bekommen ihre Kennung dazu."""
    eintraege = []
    for m in zeilen:
        wunsch = wuensche[m.id]
        hat_ihn = liegt.get(m.id, "").casefold() == f"{wunsch}.md".casefold()
        eintraege.append((m.id, wunsch, _ZUERST if hat_ihn else m.beginn))
    return eindeutig(eintraege)


# --- Bestand ----------------------------------------------------------------------------------------

def _anfang(pfad: Path) -> bytes | None:
    """Der Anfang einer Datei, so viel wie fuer den Kopf noetig; None, wenn es keine gewoehnliche Datei ist."""
    if pfad.is_symlink() or not pfad.is_file():
        return None
    try:
        with open(pfad, "rb") as f:
            return f.read(KOPF_MAX)
    except FileNotFoundError:  # inzwischen weg
        return None


def _ohne_anfuehrung(wert: str) -> str:
    return wert[1:-1] if len(wert) >= 2 and wert[0] == wert[-1] and wert[0] in "\"'" else wert


def _eigener(pfad: Path, *, wie_geschrieben: bool = False) -> str | None:
    """Schluessel einer eigenen Datei (leer, wenn er im Kopf fehlt), sonst None. Wirft OSError, wenn sie nicht
    lesbar ist. BOM, Leerzeilen davor und Anfuehrungszeichen um den Wert (Spuren anderer Programme) machen
    eine Notiz nicht fremd; der Wert von `erzeugt_von` muss genau stimmen. Mit `wie_geschrieben` muss er auch
    in der ersten Zeile des Kopfes stehen: Sonst koennte es eine Notiz des Menschen sein, die mit einer Trennlinie
    beginnt und unseren Kopf nur zitiert."""
    daten = _anfang(pfad)
    if daten is None:
        return None
    daten = daten.removeprefix(b"\xef\xbb\xbf").lstrip(b" \t\r\n")
    kopf = _kopf(daten)
    if not kopf or _ohne_anfuehrung(kopf.get("erzeugt_von", "")) != ERZEUGT_VON:
        return None
    if wie_geschrieben:
        erste = daten.decode("utf-8", errors="replace").splitlines()[1]
        if erste.partition(":")[0].rstrip() != "erzeugt_von":
            return None
    return _ohne_anfuehrung(kopf.get("schluessel", ""))


def _bestand(wissen: Path, z: dict[str, int], trocken: bool) -> tuple[dict[str, str], dict[str, tuple[str, bool]]]:
    """Eigene Dateien (Pfad ab knowledge/ -> Schluessel): die unter `Mitschriften/` und `_konflikte/`, und die,
    die jemand von dort in andere Ordner gezogen hat (dazu, ob ihr Kopf `wie_geschrieben` ist). Ohne
    jedes `Mitschriften/Anmerkungen/`. Raeumt dabei Zwischendateien eines abgebrochenen Laufs weg."""
    def fehler(e: OSError) -> None:
        log.warning("Datei oder Ordner nicht zugaenglich (%s)", type(e).__name__)
        z["abweichung"] += 1

    drinnen: dict[str, str] = {}
    draussen: dict[str, tuple[str, bool]] = {}
    for ort, ordner, namen in os.walk(wissen, followlinks=False, onerror=fehler):
        basis = Path(ort)
        teile = basis.relative_to(wissen).parts
        eigener_bereich = bool(teile) and teile[0] in (ORDNER, KONFLIKTE)
        in_mitschriften = bool(teile) and _gleich(teile[-1]) == _gleich(ORDNER)
        ordner[:] = sorted(
            o for o in ordner
            if not (in_mitschriften and _gleich(o) == _gleich(ANMERKUNGEN))
            and (eigener_bereich or not o.startswith(".")) and not (basis / o).is_symlink())
        for name in namen:
            pfad = basis / name
            try:
                if teile[:1] == (ORDNER,) and name.startswith(".") and name.endswith(TMP_ENDUNG):
                    if not trocken and not pfad.is_symlink():
                        _loeschen(pfad)
                elif (_NOTIZ if eigener_bereich else _NOTIZ_DRAUSSEN).search(name):
                    schluessel = _eigener(pfad)
                    if schluessel is None:
                        continue
                    rel = pfad.relative_to(wissen).as_posix()
                    if eigener_bereich:
                        drinnen[rel] = schluessel
                    else:
                        draussen[rel] = schluessel, _eigener(pfad, wie_geschrieben=True) is not None
            except OSError as e:
                fehler(e)
    return drinnen, draussen


def _hauptdateien(wuensche: dict[str, str], dateien: dict[str, str]) -> dict[str, str]:
    """Kennung -> die eine Datei, die bleibt: am liebsten am richtigen Ort, zuletzt eine Kopie in `_konflikte/`."""
    je_schluessel: dict[str, list[str]] = {}
    for rel, schluessel in dateien.items():
        je_schluessel.setdefault(schluessel, []).append(rel)
    haupt: dict[str, str] = {}
    for k, pfad in wuensche.items():
        wunsch = pfad.casefold()
        if k in je_schluessel:
            haupt[k] = min(je_schluessel[k], key=lambda r: (
                not r.startswith(f"{ORDNER}/"), r.casefold() != f"{wunsch}.md", ist_konfliktdatei(r),
                not r.casefold().startswith(wunsch), r))
    return haupt


# --- Abgleich ---------------------------------------------------------------------------------------

def _versionsgeschichte_zu(wissen: Path, trocken: bool) -> bool:
    """True, wenn beide `.gitignore` die Mitschriften aus Rowboats Versionsgeschichte heraushalten.

    Die in `Mitschriften/` gilt auch dann noch, wenn ein aelterer Stand dieses Codes den Block in der anderen ohne
    `Mitschriften/` neu schreibt. Eine mit anderem Inhalt wird nie angefasst."""
    try:
        if gitignore_pflegen(wissen, trocken=trocken) == "fremd":
            log.warning(".gitignore im Wissensordner ist fremd, keine Mitschrift geschrieben (Abhilfe im README)")
            return False
        eigene = _pfad(wissen, f"{ORDNER}/.gitignore")
        if eigene is not None and not eigene.exists():
            if not trocken:
                _schreiben_atomar(eigene, "*\n")
            return True
        if eigene is not None and (_lesen(eigene) or b"").strip() == b"*":
            return True
        log.warning("%s/.gitignore ist nicht die des Laufs, keine Mitschrift geschrieben (Abhilfe im README)", ORDNER)
    except (OSError, ValueError) as e:
        log.warning(".gitignore nicht gepflegt (%s), keine Mitschrift geschrieben", type(e).__name__)
    return False


def _naechster_umzug(offen: dict[str, str], ziel: dict[str, str], belegt: dict[str, str]) -> tuple[str, str] | None:
    """(Kennung, Ziel) des naechsten moeglichen Umzugs: der erste mit freiem Ziel. Warten Umzuege im Kreis
    aufeinander (getauschte Titel), weicht einer auf einen Namen mit voller Kennung aus. Sonst None."""
    for k in offen:
        if ziel[k].casefold() not in belegt:
            return k, ziel[k]
    for start in offen:
        k, gesehen = start, set()
        while k in offen and k not in gesehen:
            gesehen.add(k)
            k = belegt[ziel[k].casefold()]
        if k == start:
            ausweich = f"{ziel[k].removesuffix('.md')} ({k}).md"
            if ausweich.casefold() not in belegt:
                return k, ausweich
    return None


def abgleich(zeilen: list[Mitschrift], wissen: Path, *, trocken: bool = False, umzuege: int = UMZUEGE) -> dict[str, int]:
    """Bringt die Notizen unter `wissen` (= knowledge/) auf den Stand von `zeilen`. `trocken` zaehlt nur."""
    z = dict.fromkeys(_ZAEHLER, 0)
    soll = {m.id: m for m in zeilen}
    dateien, draussen = _bestand(wissen, z, trocken)
    wuensche = _wunschpfade(zeilen, wissen)
    haupt = _hauptdateien(wuensche, dateien)

    def entfernen(rel: str, schluessel: str, *, wie_geschrieben: bool = False) -> bool:
        if trocken:
            return True
        try:
            pfad = _pfad(wissen, rel)
            if pfad is not None and _eigener(pfad, wie_geschrieben=wie_geschrieben) == schluessel:
                _loeschen(pfad)
                return True
            grund = "inzwischen geaendert"
        except OSError as e:
            grund = type(e).__name__
        log.warning("Mitschrift %s: Datei nicht entfernt (%s)", schluessel[:8], grund)
        z["abweichung"] += 1
        return False

    def ablegen(rel: str, schluessel: str) -> bool:
        try:
            pfad = _pfad(wissen, rel)
            if pfad is not None and (not pfad.exists() or _eigener(pfad) is not None):
                if not trocken:
                    _schreiben_atomar(pfad, notiz(soll[schluessel]))
                return True
            grund = "Ziel gehoert nicht dem Lauf"
        except OSError as e:
            grund = type(e).__name__
        log.warning("Mitschrift %s nicht geschrieben (%s)", schluessel[:8], grund)
        z["abweichung"] += 1
        return False

    for rel, schluessel in sorted(dateien.items()):
        bleibt = haupt.get(schluessel)
        # Liegt nur noch eine Kopie in `_konflikte/`, bleibt sie, bis die Notiz wieder da ist.
        if bleibt is not None and (rel == bleibt or not bleibt.startswith(f"{ORDNER}/")):
            continue
        if entfernen(rel, schluessel):
            z["entfernt"] += 1
            del dateien[rel]
    for rel, (schluessel, wie_geschrieben) in sorted(draussen.items()):
        if schluessel in soll:
            continue
        # Aus einem Ordner des PC spielte der Spiegel die Datei sofort zurueck. Ohne gueltige Kennung oder
        # mit anderem Kopf, als der Lauf ihn schreibt, ist nicht sicher, dass es eine Mitschrift ist.
        gueltig = bool(UUID_MUSTER.fullmatch(schluessel))
        if gueltig and wie_geschrieben and besitzer(rel) == "vm":
            z["entfernt"] += entfernen(rel, schluessel, wie_geschrieben=True)
        else:
            log.warning("Mitschrift %s: Notiz ausserhalb des eigenen Ordners bitte von Hand pruefen (README)",
                        schluessel[:8] if gueltig else "ohne Kennung")
            z["abweichung"] += 1

    schreiben_erlaubt = _versionsgeschichte_zu(wissen, trocken)
    if not schreiben_erlaubt:
        z["abweichung"] += 1

    liegt = {k: rel for k, rel in haupt.items() if rel.startswith(f"{ORDNER}/")}
    belegt = {rel.casefold(): k for rel, k in dateien.items()}
    ziel = {k: f"{p}.md" for k, p in _pfade(zeilen, wuensche, liegt).items()}
    # Nur andere Gross-/Kleinschreibung: am PC derselbe Pfad, deshalb bleibt der vorhandene Name.
    ziel |= {k: rel for k, rel in liegt.items() if rel.casefold() == ziel[k].casefold()}

    offen = {k: rel for k, rel in sorted(liegt.items(), key=lambda e: e[1]) if rel != ziel[k]}
    fertig: set[str] = set()  # umgezogen oder am fremden Ziel gescheitert
    rest = umzuege if schreiben_erlaubt else 0
    while rest > 0 and (naechster := _naechster_umzug(offen, ziel, belegt)) is not None:
        k, nach = naechster
        if not ablegen(nach, k):
            del offen[k]
            fertig.add(k)
            continue
        rest -= 1
        belegt[nach.casefold()] = k
        if entfernen(offen[k], k):
            z["verschoben"] += 1
            belegt.pop(offen[k].casefold(), None)
        if nach == ziel[k]:
            del offen[k]
            fertig.add(k)
        else:
            offen[k] = nach

    for k in sorted(soll, key=lambda k: ziel[k]):
        if k in fertig:
            continue
        if k in offen:
            z["zurueckgestellt"] += 1
        elif k in liegt and _lesen(wissen / ziel[k]) == notiz(soll[k]).encode("utf-8"):
            z["unveraendert"] += 1
        elif not schreiben_erlaubt or belegt.get(ziel[k].casefold(), k) != k:
            z["zurueckgestellt"] += 1
        elif ablegen(ziel[k], k):
            z["geschrieben"] += 1
    return z


# --- CLI --------------------------------------------------------------------------------------------

def _eingeschaltet(env_datei: Path) -> bool:
    try:
        wert = env_werte(env_datei, frozenset({SCHALTER})).get(SCHALTER, "")
    except OSError:
        return False
    # Docker Compose liest dieselbe Zeile und schneidet einen Kommentar nach Leerraum ab.
    return re.split(r"\s#", wert, maxsplit=1)[0].strip().strip("\"'") == "an"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Freigegebene Mitschriften aus sales-claw nach Rowboat")
    parser.add_argument("--trocken", action="store_true", help="nur planen und zaehlen, nichts schreiben")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if not _eingeschaltet(Path(os.environ.get("GESCHAEFTSDATEN_SALES_CLAW", "/home/debian/sales-claw")) / ".env"):
        log.info("Mitschriften ausgeschaltet (%s)", SCHALTER)
        return 0
    with sperre(Path(os.environ.get("GESCHAEFTSDATEN_SPERRE", SPERRE_STANDARD)), warten_s=WARTEN_S) as frei:
        if not frei:
            log.info("Geschaeftsdaten-Lauf aktiv, Mitschriften ausgesetzt")
            return 0
        wissen = Path(os.environ.get("GESCHAEFTSDATEN_WISSEN", "/home/debian/rowboat-data/knowledge"))
        if not wissen.is_dir():
            log.error("Wissensordner fehlt")
            return 1
        try:
            zeilen = PsqlQuelle(os.environ.get("GESCHAEFTSDATEN_DB_CONTAINER", "debian-supabase-db-1")).mitschriften()
            z = abgleich(zeilen, wissen, trocken=args.trocken)
        except DbFehler as e:
            log.error("DB-Fehler (%s), nichts geaendert", e)
            return 2
        except Exception as e:  # noqa: BLE001 - nur der Typ wird gemeldet
            log.error("Mitschriften abgebrochen (%s)", type(e).__name__)
            return 1
        log.info("Mitschriften: %s%s", " ".join(f"{k}={v}" for k, v in z.items()), " (trocken)" if args.trocken else "")
        return 1 if z["abweichung"] else 0


if __name__ == "__main__":
    sys.exit(main())
