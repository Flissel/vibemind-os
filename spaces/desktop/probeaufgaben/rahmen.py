"""Messrahmen für Probeaufgaben: Ist der zweite Ausführer besser als die Schleife?

``python -m spaces.desktop.probeaufgaben [--echt] [--nur ID] [--ausgabe DATEI]``

Ohne ``--echt`` geht nichts hinaus. Mit der Angabe geht jede Aufgabe aus ``aufgaben.yaml`` erst mit der Schleife, dann
mit dem zweiten Ausführer an die Leitstelle. Die Fragen am Terminal stellt der Rahmen dem, der misst; ob eine
Aufgabe geschafft ist, entscheidet er und nicht der Ausführer.

Nur was belegt ist, zählt: Eine Messung gilt als Trockenlauf, solange die Leitstelle nicht ausdrücklich etwas anderes
sagt, und eine gescheiterte Aufgabe nur dann als Niederlage, wenn ihr Grund am Ausführer liegt. Eine Übergabe wird nie
wiederholt. Ist nicht sicher, dass eine Aufgabe zu Ende ist, startet keine weitere.

Rückgabe: 0 alles gemessen (oder ohne ``--echt`` gezeigt), 1 vorher beendet, 2 falscher Aufruf.
"""
from __future__ import annotations

import argparse
import json
import re
import signal
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, Callable, Iterator, Sequence

import yaml

from spaces.desktop.sprache import einstellungen
from spaces.desktop.sprache.ablauf import ABGELEHNT as ABLEHNUNGEN
from spaces.desktop.sprache.ablauf import HOECHSTENS_ZEICHEN
from spaces.desktop.sprache.probe import halte_an, verfolge
from spaces.desktop.sprache.uebergabe import Klient, LeitstelleSagtNein, LeitstelleWeg

SCHLEIFE, ZWEITER = AUSFUEHRER = ("schleife", "zweiter")     # so heißen sie im Gehirn
HOECHSTENS_ECHTE = 10
ABFRAGE_S = 0.5             # so genau ist jede Dauer; ein Unterschied bis zum Doppelten zählt nicht als langsamer

# Zustände, die der Rahmen selbst vergibt; dazu kommen die Gründe aus OHNE_WERT. Alle anderen nennt die Leitstelle.
ABGELEHNT, ANDERER, GRUND_UNBEKANNT = "abgelehnt", "anderer_ausfuehrer", "grund_unbekannt"
NICHT_ERREICHBAR, UNGEWISS, REAGIERT_NICHT = "nicht_erreichbar", "ungewiss", "reagiert_nicht"

# Über jeden Grund, mit dem eine Aufgabe im Gehirn scheitern kann, ist hier entschieden (core/desktop_bericht.py).
# Diese liegen am Ausführer: Er kam nicht zurecht, wurde nicht fertig oder hat aufgegeben.
NIEDERLAGEN = (
    "agent_bricht_ab", "vorschlaege_abgelehnt", "agent_hat_werkzeug_benutzt", "rundengrenze", "aufrufgrenze",
    "zeitgrenze", "abgelaufen", "falsches_fenster", "auswahl_nicht_bestaetigt", "tippen_ohne_wirkung", "kein_textziel",
    "punkt_verdeckt", "punkt_nicht_pruefbar", "zweiter_gescheitert", "keine_ziel_app", "braucht_bestaetigung",
)
# Alles andere sagt nichts darüber, wie gut ein Ausführer ist. Auch was im Zweifel an der Technik lag, steht hier.
OHNE_WERT = {
    ABGELEHNT: "von der Leitstelle abgelehnt",
    ANDERER: "ein anderer Ausführer fuhr, oder es ist nicht belegt, wer",
    GRUND_UNBEKANNT: "gescheitert, Grund unbekannt",
    NICHT_ERREICHBAR: "Gehirn nicht erreichbar",
    UNGEWISS: "Ausgang ungewiss",
    # Start
    "herkunft": "Auftrag nicht belegt",
    "nur_getippt": "Beleg nicht angenommen",
    "schon_eine_aufgabe": "eine andere Aufgabe lief",
    "beschaeftigt": "Gehirn beschäftigt",
    "start_fehler": "Start gescheitert",
    "start_zu_spaet": "Start nicht bestätigt",
    "dienst_nicht_erreichbar": "Desktop-Dienst nicht erreichbar",
    "ausfuehrer_unbekannt": "Ausführer unbekannt",
    "klicks_ausgeschaltet": "echte Klicks unterwegs ausgeschaltet",
    "zweiter_nicht_eingerichtet": "Ausführer nicht eingerichtet",
    "zweiter_adresse_unzulaessig": "Adresse des Ausführers nicht zulässig",
    "zweiter_nicht_erreichbar": "Ausführer nicht erreichbar",
    "zweiter_anbindung_fehlt": "Ausführer nicht angebunden",
    "zweiter_beschaeftigt": "Ausführer noch mit dem letzten Lauf beschäftigt",
    "zweiter_unvollstaendig": "Ausführer nicht vollständig installiert",
    "zweiter_port_belegt": "Port des Ausführers belegt",
    "zweiter_abo_nicht_erreichbar": "Abo-Zugang des Ausführers nicht erreichbar",
    "zweiter_schluessel": "Schlüssel vom Ausführer nicht angenommen",
    "zweiter_aufruf_falsch": "Ausführer falsch aufgerufen",
    "zweiter_anderer_laeuft": "fremdes Programm lief schon",
    "zweiter_abgebrochen": "Ausführer unerwartet abgebrochen",
    "ziel_app_startet_nicht": "gemeinte App ließ sich nicht öffnen",
    "ziel_app_nicht_offen": "gemeinte App nicht offen",
    "trockenlauf_nicht_moeglich": "Trockenlauf nicht möglich",
    "maus_nicht_frei": "Maus nicht frei",
    # angehalten
    "gestoppt": "angehalten",
    "von_aussen_beendet": "von außen beendet",
    "not_aus": "Not-Aus gesetzt",
    "fenster_gesperrt": "gesperrtes Fenster vorn",
    REAGIERT_NICHT: "Ausführer hielt nicht an",
    # Umgebung
    "budget_erschoepft": "Tagesbudget aufgebraucht",
    "agent_nicht_erreichbar": "Agent nicht erreichbar",
    "verlauf_nicht_leerbar": "Verlauf des Agenten nicht leerbar",
    "aufgabenbuch_nicht_lesbar": "Aufgabenbuch nicht lesbar",
    "bildschirm_nicht_lesbar": "Bildschirm nicht lesbar",
    "programm_fehlt": "Programm nicht installiert",
    "start_fehlgeschlagen": "Programm nicht gestartet",
    "start_ungewiss": "Programmstart ungewiss",
    "freigabe_ausstehend": "wartete auf eine Freigabe",
    "beleg_abgelehnt": "Beleg nicht angenommen",
    "schritt_zu_spaet": "Rechner zu langsam",
    # Hinter diesen kann der Ausführer stecken oder ein Ausfall der Technik; der Grund sagt nicht, was es war.
    "schritt_abgelehnt": "Schritt abgelehnt, Ursache offen",
    "schritt_fehlgeschlagen": "Schritt gescheitert, Ursache offen",
    "schleife_abgebrochen": "unerwarteter Abbruch",
    "ohne_abschluss": "Ende ohne Abschluss",
}
LAUF_ENDET = (NICHT_ERREICHBAR, UNGEWISS, REAGIERT_NICHT)

_ID = re.compile(r"[a-z0-9-]{3,40}")        # nur mit fullmatch

Frage = Callable[[str], str]


@dataclass(frozen=True)
class Probeaufgabe:
    id: str
    auftrag: str            # dieser Satz geht an die Leitstelle
    geschafft_wenn: str     # daran entscheidet der, der misst
    vorher: str             # Ausgangszustand, vor jeder Messung derselbe
    beispiel: bool          # zählt nie für das Urteil


@dataclass
class Messung:
    aufgabe: str            # Kennung der Aufgabe
    ausfuehrer: str
    geschafft: bool
    dauer_s: float
    eingriffe: int | None   # None: nicht gefragt
    trocken: bool           # True auch, wenn echte Klicks nicht belegt sind
    zustand: str            # ein Endzustand der Leitstelle oder ein Schlüssel aus OHNE_WERT


# --- Liste ----------------------------------------------------------------------------------


def laden(pfad: str | Path | None = None) -> list[Probeaufgabe]:
    """Alle Aufgaben der Liste. ``ValueError`` nennt Eintrag und Feld und darf angezeigt werden."""
    datei = Path(__file__).with_name("aufgaben.yaml") if pfad is None else Path(pfad)
    try:
        eintraege = yaml.safe_load(datei.read_text(encoding="utf-8"))
    except yaml.YAMLError as fehler:
        stelle = getattr(fehler, "problem_mark", None)
        raise ValueError(f"{datei.name} ist kein lesbares YAML"
                         f"{f' (Zeile {stelle.line + 1})' if stelle else ''}.") from None
    if not isinstance(eintraege, list) or not eintraege:
        raise ValueError(f"{datei.name} enthält keine Liste von Aufgaben.")
    aufgaben: list[Probeaufgabe] = []
    for nummer, eintrag in enumerate(eintraege, 1):
        aufgabe = _aufgabe(nummer, eintrag)
        if any(a.id == aufgabe.id for a in aufgaben):
            raise _falsch(nummer, "id", "gibt es schon")
        if not aufgabe.beispiel and sum(not a.beispiel for a in aufgaben) >= HOECHSTENS_ECHTE:
            raise _falsch(nummer, "beispiel", f"höchstens {HOECHSTENS_ECHTE} Aufgaben ohne beispiel: true")
        aufgaben.append(aufgabe)
    return aufgaben


def _falsch(nummer: int, feld: str, was: str) -> ValueError:
    return ValueError(f"Eintrag {nummer}, Feld {feld}: {was}.")


def _aufgabe(nummer: int, eintrag: Any) -> Probeaufgabe:
    if not isinstance(eintrag, dict):
        raise ValueError(f"Eintrag {nummer} ist keine Aufgabe mit Feldern.")
    namen = [f.name for f in fields(Probeaufgabe)]
    for feld in eintrag:
        if feld not in namen:
            raise _falsch(nummer, feld, "unbekannt")
    werte: dict[str, Any] = {}
    for feld in namen:
        if feld not in eintrag:
            raise _falsch(nummer, feld, "fehlt")
        wert = eintrag[feld]
        if feld == "beispiel":
            if not isinstance(wert, bool):
                raise _falsch(nummer, feld, "erlaubt sind true und false")
        elif not isinstance(wert, str) or not wert.strip():
            raise _falsch(nummer, feld, "gebraucht wird ein Text")
        elif feld == "id":
            if not _ID.fullmatch(wert):
                raise _falsch(nummer, feld, "erlaubt sind 3 bis 40 Zeichen aus a-z, 0-9 und -")
        else:
            wert = " ".join(wert.split())       # so liest ihn auch das Gehirn
        werte[feld] = wert
    if len(werte["auftrag"]) > HOECHSTENS_ZEICHEN:
        raise _falsch(nummer, "auftrag", f"höchstens {HOECHSTENS_ZEICHEN} Zeichen")
    return Probeaufgabe(**werte)


# --- Messen ---------------------------------------------------------------------------------


def messen(aufgabe: Probeaufgabe, ausfuehrer: str, *, klient: Klient, frage: Frage, uhr: Callable[[], float],
           warten: Callable[[float], None]) -> Messung:
    """Eine Aufgabe mit einem Ausführer. Kehrt erst zurück, wenn sie zu Ende ist oder ihr Zustand in ``LAUF_ENDET``
    steht. Strg+C hält an und kommt danach als ``KeyboardInterrupt``."""
    print(f"\n{aufgabe.id} mit {ausfuehrer}{' (Beispiel, zählt nie)' if aufgabe.beispiel else ''}\n"
          f"Auftrag:         {aufgabe.auftrag}\n"
          f"Ausgangszustand: {aufgabe.vorher}")
    while not _ja_nein(frage, "Ausgangszustand hergestellt? (j/n) "):
        print("Bitte erst herstellen. Beenden: Strg+C")

    stand, dauer = _fahren(klient, aufgabe.auftrag, ausfuehrer, uhr, warten)
    if stand.get("nachfragen"):
        _anhalten_anbieten(klient, frage)
    zustand, trocken = _einordnen(stand, ausfuehrer)
    ohne_wert = _ohne_wert(zustand, trocken)
    if ohne_wert is not None:
        print(f"Ohne Wert für das Urteil: {ohne_wert}.")
        return Messung(aufgabe.id, ausfuehrer, False, dauer, None, trocken, zustand)
    print(f"Geschafft heißt: {aufgabe.geschafft_wenn}")
    geschafft = _ja_nein(frage, "Geschafft? (j/n) ")
    return Messung(aufgabe.id, ausfuehrer, geschafft, dauer, _anzahl(frage, "Wie oft musstest du eingreifen? "),
                   False, zustand)


def _fahren(klient: Klient, auftrag: str, ausfuehrer: str, uhr: Callable[[], float],
            warten: Callable[[float], None]) -> tuple[dict[str, Any], float]:
    """Übergibt einmal und verfolgt bis zum Ende. Gibt den letzten Stand oder einen eigenen, dazu die Dauer.

    Die Uhr läuft ab der Übergabe. Ist der Auftrag wartend zu sehen, beginnt sie neu, sobald er es nicht mehr ist.
    """
    uebergeben = beginn = uhr()
    gewartet = False

    def wechsel(zustand: Any) -> None:
        nonlocal beginn, gewartet
        if zustand == "wartet":
            gewartet = True
        elif gewartet:
            beginn, gewartet = uhr(), False
            print(f"Gewartet: {_sekunden(beginn - uebergeben)}, zählt nicht zur Dauer.")

    with _strg_c_gemerkt() as gedrueckt:
        try:
            kennung = klient.auftrag(auftrag, ausfuehrer)["id"]
        except LeitstelleSagtNein as nein:
            print(ABLEHNUNGEN.get(nein.grund, f"Die Leitstelle hat abgelehnt ({nein.grund})."))
            return {"zustand": ABGELEHNT}, 0.0
        except LeitstelleWeg as weg:
            if not weg.ungewiss:
                print("Das Gehirn ist nicht erreichbar. Nichts gestartet.")
                return {"zustand": NICHT_ERREICHBAR}, 0.0
            print("Das Gehirn hat nicht geantwortet. Ob die Aufgabe läuft, ist ungewiss. "
                  "Sie wird nicht noch einmal übergeben.")
            if gedrueckt.is_set():
                halte_an(klient)
            return {"zustand": UNGEWISS, "nachfragen": True}, 0.0
        print("Übergeben. Anhalten: Strg+C")
        try:
            stand = verfolge(klient, kennung, abbruch=gedrueckt.is_set, takt_s=ABFRAGE_S, uhr=uhr, warten=warten,
                             wechsel=wechsel)
        except KeyboardInterrupt:
            halte_an(klient)
            raise
        except (LeitstelleSagtNein, LeitstelleWeg):
            verloren = "Das Gehirn antwortet nicht mehr"
        else:
            if stand is not None:
                return stand, round(uhr() - beginn, 1)
            verloren = "Das Gehirn kennt den Auftrag nicht mehr (neu gestartet?)"
        print(f"{verloren}, darum wird angehalten.")
        halte_an(klient)
        return {"zustand": UNGEWISS}, round(uhr() - beginn, 1)


@contextmanager
def _strg_c_gemerkt() -> Iterator[threading.Event]:
    """Strg+C wird nur gemerkt, damit eine Übergabe oder ein Stopp zu Ende geht, und danach nachgeholt."""
    gedrueckt = threading.Event()
    vorher = signal.signal(signal.SIGINT, lambda *_: gedrueckt.set())
    try:
        yield gedrueckt
    finally:
        signal.signal(signal.SIGINT, vorher)
    if gedrueckt.is_set():
        raise KeyboardInterrupt


def _anhalten_anbieten(klient: Klient, frage: Frage) -> None:
    abbruch: BaseException | None = None
    try:
        anhalten = _ja_nein(frage, "Jetzt anhalten? (j/n) ")
    except (EOFError, KeyboardInterrupt) as ende:       # keine Antwort heißt anhalten
        anhalten, abbruch = True, ende
    if anhalten:
        with _strg_c_gemerkt():
            halte_an(klient)
    else:
        print("Nicht angehalten. Bitte selbst nachsehen, ob am Bildschirm noch etwas läuft.")
    if abbruch is not None:
        raise abbruch


def _einordnen(stand: dict[str, Any], ausfuehrer: str) -> tuple[str, bool]:
    """Zustand der Messung und ob sie als Trockenlauf gilt: immer, wenn nicht ausdrücklich das Gegenteil dasteht."""
    zustand, trocken = str(stand.get("zustand")), stand.get("trocken") is not False
    grund = str(stand.get("grund"))
    if zustand in OHNE_WERT:
        return zustand, trocken
    if grund in OHNE_WERT:
        return grund, trocken
    if not trocken and stand.get("ausfuehrer") != ausfuehrer:
        return ANDERER, trocken
    if zustand != "fertig" and grund not in NIEDERLAGEN:
        return GRUND_UNBEKANNT, trocken
    return zustand, trocken


def _ohne_wert(zustand: str, trocken: bool) -> str | None:
    """Warum eine Messung nichts belegt; ``None``, wenn sie zählt."""
    return OHNE_WERT.get(zustand) or ("Trockenlauf, oder echte Klicks sind nicht belegt" if trocken else None)


def _ja_nein(frage: Frage, text: str) -> bool:
    while True:
        antwort = frage(text).strip().casefold()
        if antwort in ("j", "ja", "n", "nein"):
            return antwort[0] == "j"
        print("Bitte j oder n eingeben.")


def _anzahl(frage: Frage, text: str) -> int:
    while True:
        antwort = frage(text).strip()
        if re.fullmatch(r"[0-9]{1,3}", antwort):
            return int(antwort)
        print("Bitte eine ganze Zahl eingeben, 0 für gar nicht.")


# --- Vergleich ------------------------------------------------------------------------------


def vergleich(aufgaben: Sequence[Probeaufgabe], messungen: Sequence[Messung]) -> dict[str, Any]:
    """``urteil``, ``gruende`` und ``tabelle`` (eine Zeile je Aufgabe und Ausführer). Beispiele zählen nie."""
    letzte = {(m.aufgabe, m.ausfuehrer): m for m in messungen}
    tabelle = [_zeile(a, name, letzte.get((a.id, name))) for a in aufgaben for name in AUSFUEHRER]
    urteil, gruende = _urteil([a.id for a in aufgaben if not a.beispiel], letzte)
    return {"urteil": urteil, "gruende": gruende, "tabelle": tabelle}


def _zeile(aufgabe: Probeaufgabe, ausfuehrer: str, messung: Messung | None) -> dict[str, Any]:
    zeile = {"aufgabe": aufgabe.id, "beispiel": aufgabe.beispiel, "ausfuehrer": ausfuehrer}
    if messung is None:
        return {**zeile, "ergebnis": "nicht gemessen", "dauer_s": None, "eingriffe": None}
    ergebnis = "geschafft" if messung.geschafft else "nicht geschafft"
    ohne_wert = _ohne_wert(messung.zustand, messung.trocken)
    return {**zeile, "ergebnis": f"ohne Wert: {ohne_wert}" if ohne_wert else ergebnis,
            "dauer_s": messung.dauer_s, "eingriffe": messung.eingriffe}


def _urteil(echte: list[str], letzte: dict[tuple[str, str], Messung]) -> tuple[str, list[str]]:
    if not echte:
        return "offen", ["Es gibt noch keine echte Aufgabe. Beispiele zählen nie."]
    luecken = []
    for kennung in echte:
        for name in AUSFUEHRER:
            messung = letzte.get((kennung, name))
            warum = "nicht gemessen" if messung is None else _ohne_wert(messung.zustand, messung.trocken)
            if warum is not None:
                luecken.append(f"{kennung} mit {name}: {warum}.")
    if luecken:
        return "offen", luecken
    paare = [(kennung, letzte[kennung, SCHLEIFE], letzte[kennung, ZWEITER]) for kennung in echte]
    erste, zweite = sum(s.geschafft for _, s, _ in paare), sum(z.geschafft for _, _, z in paare)
    gruende = [f"Geschafft von {len(echte)}: {SCHLEIFE} {erste}, {ZWEITER} {zweite}."]
    langsamer = [f"{kennung}: {ZWEITER} war langsamer ({_sekunden(z.dauer_s)} statt {_sekunden(s.dauer_s)})."
                 for kennung, s, z in paare
                 if s.geschafft and z.geschafft and round(z.dauer_s - s.dauer_s, 1) > 2 * ABFRAGE_S]
    return "besser" if zweite > erste and not langsamer else "nicht_besser", gruende + langsamer


def _sekunden(wert: float) -> str:
    return f"{wert:.1f} s".replace(".", ",")


def _zeigen(ergebnis: dict[str, Any]) -> None:
    zeilen = [("Aufgabe", "Art", "Ausführer", "Dauer", "Eingriffe", "Ergebnis")]
    for z in ergebnis["tabelle"]:
        zeilen.append((z["aufgabe"], "Beispiel, zählt nie" if z["beispiel"] else "echt", z["ausfuehrer"],
                       "-" if z["dauer_s"] is None else _sekunden(z["dauer_s"]),
                       "-" if z["eingriffe"] is None else str(z["eingriffe"]), z["ergebnis"]))
    breiten = [max(map(len, spalte)) for spalte in zip(*zeilen)]
    print()
    for zeile in zeilen:
        print("  ".join(teil.ljust(breite) for teil, breite in zip(zeile, breiten)).rstrip())
    wort = {"besser": "besser. Der zweite Ausführer ist nach der Regel besser als die Schleife.",
            "nicht_besser": "nicht besser. Der zweite Ausführer ist nach der Regel nicht besser als die Schleife.",
            "offen": "offen. Ein Urteil ist noch nicht möglich."}
    print(f"\nUrteil: {wort[ergebnis['urteil']]}")
    for grund in ergebnis["gruende"]:
        print(f"- {grund}")


# --- Aufruf ---------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    zerlegen = argparse.ArgumentParser(
        prog="python -m spaces.desktop.probeaufgaben",
        description="Vergleicht die beiden Ausführer an Probeaufgaben. Ohne --echt wird nichts gesendet.")
    zerlegen.add_argument("--echt", action="store_true", help="Aufträge an die Leitstelle im Gehirn übergeben und messen")
    zerlegen.add_argument("--nur", metavar="ID", help="nur diese Aufgabe")
    zerlegen.add_argument("--ausgabe", metavar="DATEI", help="das Ergebnis als JSON in diese neue Datei schreiben")
    angaben = zerlegen.parse_args(argv)
    if angaben.ausgabe is not None and not angaben.echt:
        zerlegen.error("--ausgabe geht nur mit --echt")
    sys.stdout.reconfigure(errors="replace")    # umgeleitet kennt Windows nicht jede Schrift
    try:
        aufgaben = laden()
    except (OSError, ValueError) as fehler:
        return _fehler(str(fehler), 2)
    dran = [a for a in aufgaben if angaben.nur in (None, a.id)]
    if not dran:
        return _fehler(f"Diese Aufgabe gibt es nicht. Vorhanden: {', '.join(a.id for a in aufgaben)}", 2)
    if not angaben.echt:
        _vorschau(dran)
        return 0
    ausgabe = None if angaben.ausgabe is None else Path(angaben.ausgabe)
    if ausgabe is not None and (ausgabe.exists() or not ausgabe.parent.is_dir()):     # vor dem Messen, nicht danach
        return _fehler("Die Datei für --ausgabe darf es noch nicht geben, ihr Ordner muss da sein.", 2)
    try:
        werte = einstellungen.laden()
    except einstellungen.EinstellungsFehler as fehler:
        return _fehler(str(fehler), 2)
    if not werte.schluessel:
        return _fehler("Es gibt keinen gültigen Schlüssel. Bitte VIBEMIND_SPRACHE_SCHLUESSEL_FILE setzen "
                       "(spaces/desktop/sprache/README.md).", 2)

    if not _einverstanden():
        print("Nichts gesendet.")
        return 1

    messungen: list[Messung] = []
    fertig = _messreihe(dran, Klient(werte.brain_url, werte.schluessel), messungen)
    if not messungen:
        print("\nNichts gemessen.")
        return 1
    ergebnis = vergleich(aufgaben, messungen)       # über alle: Eine Auswahl allein ergibt kein Urteil
    _zeigen(ergebnis)
    if ausgabe is not None:
        try:
            with ausgabe.open("x", encoding="utf-8") as datei:
                json.dump({**ergebnis, "messungen": [asdict(m) for m in messungen]}, datei, ensure_ascii=False, indent=2)
        except OSError as fehler:
            return _fehler(f"Das Ergebnis ließ sich nicht schreiben ({type(fehler).__name__}).")
    return 0 if fertig else 1


def _vorschau(aufgaben: Sequence[Probeaufgabe]) -> None:
    for a in aufgaben:
        print(f"{a.id} ({'Beispiel, zählt nie' if a.beispiel else 'echt'})\n"
              f"  Vorher:    {a.vorher}\n  Auftrag:   {a.auftrag}\n  Geschafft: {a.geschafft_wenn}\n"
              f"  Läuft mit: {', dann '.join(AUSFUEHRER)}")
    print("\nNichts gesendet. Gemessen wird erst mit --echt.")


def _einverstanden() -> bool:
    print("Achtung: Steht beim Werkzeug-Dienst VIBEMIND_DESKTOP_AUSFUEHREN=1, bedienen diese Aufträge wirklich Maus und "
          "Tastatur.\nDer Messrahmen setzt den Schalter nicht und kann ihn von hier nicht sehen. Ist er aus, werden es "
          "Trockenläufe, und das Urteil bleibt offen.")
    try:
        return _ja_nein(input, "Echte Klicks sind möglich. Trotzdem starten? (j/n) ")
    except (EOFError, KeyboardInterrupt):
        print()
        return False


def _messreihe(aufgaben: Sequence[Probeaufgabe], klient: Klient, messungen: list[Messung]) -> bool:
    """Misst der Reihe nach und legt jede Messung sofort ab. ``False``, wenn die Reihe vorher endet."""
    try:
        for aufgabe in aufgaben:
            for ausfuehrer in AUSFUEHRER:
                messung = messen(aufgabe, ausfuehrer, klient=klient, frage=input, uhr=time.monotonic, warten=time.sleep)
                messungen.append(messung)
                if messung.zustand in LAUF_ENDET:
                    print("Die Messreihe endet hier. Bitte erst klären, was los ist, dann neu beginnen.")
                    return False
    except (EOFError, KeyboardInterrupt):
        print("\nMessreihe beendet.")
        return False
    return True


def _fehler(text: str, rueckgabe: int = 1) -> int:
    print(text, file=sys.stderr)
    return rueckgabe
