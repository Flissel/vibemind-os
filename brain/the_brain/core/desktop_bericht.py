"""Der Bericht der Desktop-Leitstelle: aus Abschlüssen wird lesbarer Text.

Reine Textarbeit ohne Zustand, Netz und Modell. Ein "Eintrag" ist das Ende EINER Aufgabe in der
Form von ``eintrag_aus_abschluss``; der Sammelbericht nimmt dazu offene Aufgaben (``titel``,
``zustand`` "laeuft" oder "wartet"). Die Texte enthalten Auftragssätze und gehören nie in ein Log.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Optional, Sequence

from .desktop_antwort import MAX_AUFTRAG_ZITAT, MAX_ERGEBNIS_ZITAT, _mehrzahl, _zitat

ENDZUSTAENDE = ("fertig", "fehlgeschlagen", "abgebrochen", "abgelaufen", "abgelehnt")
# "von_aussen_beendet": So meldet die Schleife, dass jemand ihre Aufgabe im Buch geschlossen hat.
ANGEHALTEN = ("gestoppt", "von_aussen_beendet")
MAX_IM_BERICHT = 10
MAX_GRUND_ZEICHEN = 60
LEER = "Seit dem letzten Start des Gehirns lief keine Desktop-Aufgabe."
OHNE_TITEL = "Desktop-Aufgabe ohne lesbaren Text"
GRUND_UNBEKANNT = "Der Grund ist nicht bekannt."

_ERLEDIGT = "Erledigt: "
_NICHT_GESCHAFFT = "Nicht geschafft: "
_OFFEN = {"laeuft": "läuft", "wartet": "wartet"}
# So beginnt das Ergebnis eines Trockenlaufs (``desktop_schleife.trocken_abschluss``); der Bericht sagt es selbst.
_TROCKEN_VORSATZ = re.compile(r"^Trockenlauf – nichts ausgeführt[.,]\s*")

# Die Schleife ist der Regelfall und wird nicht genannt.
_FREMD = {"zweiter": "zweiter Ausführer"}

# Nur feste Texte: Der Rahmen für Probeaufgaben liest diese Tabelle aus dem Quelltext.
_GRUND = {
    # Leitstelle und Start
    "gestoppt": "Die Aufgabe wurde angehalten.",
    "herkunft": "Der Satz war weder als getippt noch als gesprochen belegt.",
    "schon_eine_aufgabe": "Es lief schon eine andere Desktop-Aufgabe.",
    "beschaeftigt": "Das Gehirn war zu lange mit anderen Aufträgen beschäftigt.",
    "start_fehler": "Der Start der Aufgabe ist gescheitert.",
    "start_zu_spaet": "Der Rechner hat den Start nicht bestätigt; getan wurde nichts. "
                      "Gib den Auftrag bitte noch einmal.",
    "ohne_abschluss": "Die Aufgabe endete ohne Abschluss; ob sie fertig wurde, ist nicht bekannt.",
    "dienst_nicht_erreichbar": "Der Desktop-Dienst läuft gerade nicht.",
    "abgelaufen": "Die Aufgabe wurde nicht rechtzeitig abgeschlossen.",
    # Der Dienst verlangt einen Beleg des Gehirns (``desktop_beleg``) und bekam keinen gültigen.
    "nur_getippt": "Der Desktop-Dienst hat den Beleg des Gehirns nicht angenommen; vermutlich fehlt der Schlüssel "
                   "für belegte Desktop-Aufgaben, oder er ist nicht auf beiden Seiten derselbe.",
    # Schleife (``desktop_schleife``)
    "not_aus": "Der Not-Aus ist gesetzt, deshalb wird nichts ausgeführt.",
    "von_aussen_beendet": "Die Aufgabe wurde von außen beendet.",
    "budget_erschoepft": "Das Tagesbudget des Desktop-Agenten ist aufgebraucht.",
    "aufrufgrenze": "Die Grenze der Modellaufrufe für eine Aufgabe ist erreicht.",
    "zeitgrenze": "Die Zeitgrenze für eine Aufgabe ist erreicht.",
    "rundengrenze": "Nach der höchsten Zahl an Runden war die Aufgabe nicht fertig.",
    "aufgabenbuch_nicht_lesbar": "Das Aufgabenbuch des Desktops war nicht lesbar.",
    "bildschirm_nicht_lesbar": "Der Bildschirm konnte nicht gelesen werden.",
    "fenster_gesperrt": "Das aktive Fenster steht auf der Sperrliste.",
    "programm_fehlt": "Das Programm ist auf diesem Rechner nicht zu finden.",
    "start_fehlgeschlagen": "Windows hat das Programm nicht gestartet.",
    "start_ungewiss": "Ob das Programm geöffnet wurde, ist ungewiss.",
    "falsches_fenster": "Das gemeinte Programm war nicht das aktive Fenster.",
    "auswahl_nicht_bestaetigt": "Der gewählte Eintrag war danach nicht ausgewählt.",
    "schritt_zu_spaet": "Der Rechner war zu langsam; der letzte Schritt wurde nicht mehr ausgeführt.",
    "tippen_ohne_wirkung": "Der getippte Text kam am Bildschirm nicht an.",
    "kein_textziel": "Kein Textfeld hatte den Fokus.",
    "punkt_verdeckt": "Über dem Ziel lag ein anderes Fenster.",
    "punkt_nicht_pruefbar": "Welches Fenster unter dem Ziel lag, war nicht bestimmbar.",
    "beleg_abgelehnt": "Der Desktop-Dienst hat den Beleg für einen Schritt nicht angenommen.",
    "schritt_abgelehnt": "Der Desktop-Dienst hat einen Schritt abgelehnt.",
    "schritt_fehlgeschlagen": "Ein Schritt ist fehlgeschlagen.",
    "vorschlaege_abgelehnt": "Die Vorschläge des Agenten waren nicht zulässig.",
    "verlauf_nicht_leerbar": "Der Verlauf des Agenten ließ sich vor der Aufgabe nicht leeren.",
    "agent_hat_werkzeug_benutzt": "Der Agent hat selbst ein Werkzeug angesetzt.",
    "agent_nicht_erreichbar": "Der Desktop-Agent hat nicht geantwortet.",
    "agent_bricht_ab": "Der Desktop-Agent hat die Aufgabe abgebrochen.",
    "freigabe_ausstehend": "Ein Schritt wartete auf eine Freigabe.",
    "schleife_abgebrochen": "Die Ausführung brach unerwartet ab.",
    # Zweiter Ausführer (``desktop_ausfuehrer``)
    "ausfuehrer_unbekannt": "Der eingestellte Ausführer ist nicht bekannt.",
    "zweiter_nicht_eingerichtet": "Der zweite Ausführer ist nicht eingerichtet.",
    "zweiter_adresse_unzulaessig": "Die Adresse des zweiten Ausführers ist nicht zulässig.",
    "zweiter_nicht_erreichbar": "Der zweite Ausführer läuft nicht.",
    "zweiter_anbindung_fehlt": "Der zweite Ausführer läuft, ist aber noch nicht angebunden.",
    "trockenlauf_nicht_moeglich": "Der zweite Ausführer kann keinen Trockenlauf; echte Klicks sind aus.",
    "klicks_ausgeschaltet": "Echte Klicks wurden ausgeschaltet, darum wurde der Auftrag angehalten.",
    "zweiter_gescheitert": "Der zweite Ausführer hat die Aufgabe nicht geschafft.",
    "keine_ziel_app": "Der Auftrag nennt nicht klar genau eine App als Ziel. "
                      "Am besten so: „Schreibe im Editor …“ oder „Öffne Word und …“.",
    "braucht_bestaetigung": "Ein Schritt hätte eine Bestätigung gebraucht und wurde deshalb nicht ausgeführt.",
    "ziel_app_startet_nicht": "Die gemeinte App ließ sich nicht öffnen.",
    "ziel_app_nicht_offen": "Die gemeinte App ist nicht offen; im Trockenlauf wird sie nicht gestartet.",
    "zweiter_beschaeftigt": "Der zweite Ausführer ist mit seinem letzten Lauf noch nicht zu Ende.",
    "zweiter_unvollstaendig": "Das Programm des zweiten Ausführers ist nicht vollständig installiert.",
    "zweiter_port_belegt": "Der Port, den der zweite Ausführer braucht, ist belegt.",
    "zweiter_abo_nicht_erreichbar": "Der Abo-Zugang für den zweiten Ausführer antwortet nicht.",
    "zweiter_schluessel": "Der zweite Ausführer nimmt den Schlüssel nicht an, oder die Uhren gehen mehr als eine "
                          "Minute auseinander.",
    "zweiter_aufruf_falsch": "Der zweite Ausführer wurde falsch aufgerufen; das ist ein Fehler im Starter.",
    "zweiter_anderer_laeuft": "Es läuft schon ein anderes Freefall.",
    "zweiter_abgebrochen": "Der zweite Ausführer brach unerwartet ab.",
    "reagiert_nicht": "Der zweite Ausführer hat nicht angehalten; bis er endet, startet keine neue Desktop-Aufgabe.",
    # Trifft jeden weiteren Auftrag, auch einen für die Schleife. Darum steht der Ausweg hier für alle.
    "maus_nicht_frei": "Der zweite Ausführer hat noch nicht angehalten, die Maus ist nicht frei. "
                       "Bleibt es dabei, hilft ein Neustart des Starters.",
}

# Fährt ein fremdes Programm, genügt irgendein gesperrtes Fenster der App. Hält es nicht an, endet es mit dem Starter.
_GRUND_FREMD = {
    "fenster_gesperrt": "Ein Fenster der App steht auf der Sperrliste.",
    "reagiert_nicht": _GRUND["reagiert_nicht"] + " Bleibt es dabei, hilft ein Neustart des Starters.",
}


def grund_satz(grund: Optional[str], ausfuehrer: Optional[str] = None) -> str:
    """Der Grund als Satz; ein unbekannter Code steht in Klammern dahinter."""
    satz = (_GRUND_FREMD.get(str(grund)) if ausfuehrer in _FREMD else None) or _GRUND.get(str(grund or ""))
    if satz:
        return satz
    code = _zitat(grund, MAX_GRUND_ZEICHEN)
    return f"{GRUND_UNBEKANNT} ({code})" if code else GRUND_UNBEKANNT


def _zeit(wert: Any) -> Optional[float]:
    return float(wert) if isinstance(wert, (int, float)) and not isinstance(wert, bool) else None


def eintrag_aus_abschluss(abschluss: Mapping[str, Any]) -> dict[str, Any]:
    """Das Ende einer Aufgabe in fester Form. Quelle ist das Aufgabenbuch, der Abschluss ergänzt es.

    Das Ergebnis trägt immer einen Endzustand: Diese Aufgabe läuft nicht mehr, auch wenn ihr
    Eintrag im Buch offen blieb oder der gemeldete Zustand unbekannt ist.
    """
    buch = abschluss.get("aufgabe")
    buch = buch if isinstance(buch, Mapping) else {}
    zustand, grund = abschluss.get("zustand"), abschluss.get("grund")
    im_buch = buch.get("zustand")
    if im_buch in ENDZUSTAENDE and im_buch != zustand and grund != "reagiert_nicht":
        # Das Buch war schon geschlossen (Stopp in der letzten Runde). Dann erklärt der Grund der
        # Schleife dieses Ende nicht, etwa "agent_meldet_fertig" bei "abgebrochen". Ein Programm, das
        # nicht reagiert, ist dagegen auch dann nicht angehalten, wenn das Buch es sagt.
        zustand = im_buch
        grund = "von_aussen_beendet" if im_buch == "abgebrochen" else grund
    if zustand not in ENDZUSTAENDE:
        zustand = "fehlgeschlagen"
    if zustand == "abgelaufen":
        grund = "abgelaufen"     # die Schleife meldet auch das als "von_aussen_beendet"
    schritte = buch.get("schritte", abschluss.get("geplant"))
    anzahl = len(schritte) if isinstance(schritte, (list, tuple)) else 0
    fremd = {}
    if abschluss.get("ausfuehrer") in _FREMD:
        # Ein fremdes Programm schreibt nicht ins Buch; gezählt sind die Schritte, die es selbst nennt.
        fremd, anzahl = {"ausfuehrer": abschluss["ausfuehrer"]}, int(abschluss.get("aufrufe") or 0)
    if grund == abschluss.get("grund") and abschluss.get("hinweis"):
        fremd["hinweis"] = str(abschluss["hinweis"])    # eigener Satz der Schleife, genauer als der feste zum Grund
    begonnen, beendet = _zeit(buch.get("begonnen")), _zeit(buch.get("beendet"))
    # Unbekannt bleibt None: Wer den Stand liest, darf es nie für echte Klicks halten.
    trocken = next((t for t in (buch.get("trocken"), abschluss.get("trocken")) if isinstance(t, bool)), None)
    return {
        "titel": str(buch.get("aufgabe") or ""),
        "zustand": zustand,
        "grund": grund,
        "ergebnis": str(buch.get("ergebnis") or abschluss.get("ergebnis") or ""),
        "trocken": trocken,
        "schritte": anzahl,
        "dauer_s": None if begonnen is None or beendet is None else max(0, round(beendet - begonnen)),
        "task_id": abschluss.get("task_id") or buch.get("id"),
        **fremd,
    }


def _satz(text: Any, hoechstens: int) -> str:
    kurz = _zitat(text, hoechstens)
    return kurz if not kurz or kurz[-1] in ".!?…" else kurz + "."


def _titel(eintrag: Mapping[str, Any]) -> str:
    return _zitat(eintrag.get("titel"), MAX_AUFTRAG_ZITAT) or OHNE_TITEL


def _ergebnis(eintrag: Mapping[str, Any]) -> str:
    text = str(eintrag.get("ergebnis") or "")
    if eintrag.get("trocken") is True:
        text = _TROCKEN_VORSATZ.sub("", text)
        text = text[:1].upper() + text[1:]
    return _satz(text, MAX_ERGEBNIS_ZITAT)


def _teile(eintrag: Mapping[str, Any]) -> tuple[str, str]:
    """Vorsatz und Rest des Einzelberichts, getrennt für die Abschnitte des Sammelberichts."""
    titel = _satz(_titel(eintrag), MAX_AUFTRAG_ZITAT)
    schritte = _mehrzahl(int(eintrag.get("schritte") or 0), "Schritt", "Schritte")
    dauer = eintrag.get("dauer_s")
    fremd = _FREMD.get(str(eintrag.get("ausfuehrer")))
    umfang = f"({', '.join(teil for teil in (fremd, schritte, None if dauer is None else f'{dauer} s') if teil)})"
    if eintrag.get("zustand") == "fertig":
        vorsatz = "Trockenlauf, nichts ausgeführt: " if eintrag.get("trocken") is True else _ERLEDIGT
        return vorsatz, " ".join(teil for teil in (titel, _ergebnis(eintrag), umfang) if teil)
    if eintrag.get("zustand") == "abgebrochen" and eintrag.get("grund") in ANGEHALTEN:
        return "Angehalten: ", f"{titel} Bis dahin: {schritte}{f' ({fremd})' if fremd else ''}."
    warum = (_satz(eintrag.get("hinweis"), MAX_ERGEBNIS_ZITAT)
             or grund_satz(eintrag.get("grund"), eintrag.get("ausfuehrer")))
    return _NICHT_GESCHAFFT, f"{titel} {warum} {umfang}"


def einzelbericht(eintrag: Mapping[str, Any]) -> str:
    """Der Bericht zu einer beendeten Aufgabe, eine Zeile."""
    return "".join(_teile(eintrag))


def _zeile(eintrag: Mapping[str, Any]) -> str:
    vorsatz, rest = _teile(eintrag)
    # Was die Überschrift schon sagt, steht nicht noch einmal in der Zeile.
    return rest if vorsatz in (_ERLEDIGT, _NICHT_GESCHAFFT) else vorsatz + rest


def sammelbericht(eintraege: Sequence[Mapping[str, Any]]) -> str:
    """Alle Aufgaben in einem Text. ``eintraege`` steht in zeitlicher Reihenfolge, älteste zuerst."""
    beendet = [e for e in eintraege if e.get("zustand") in ENDZUSTAENDE][-MAX_IM_BERICHT:][::-1]
    offen = [e for e in eintraege if e.get("zustand") not in ENDZUSTAENDE]
    abschnitte = (
        ("Erledigt", [_zeile(e) for e in beendet if e["zustand"] == "fertig"]),
        ("Nicht geschafft", [_zeile(e) for e in beendet if e["zustand"] != "fertig"]),
        ("Offen", [f"{_titel(e)} ({_OFFEN.get(str(e.get('zustand')), 'offen')})" for e in offen]),
    )
    bloecke = ["\n".join([f"{name} ({len(zeilen)})", *(f"- {z}" for z in zeilen)])
               for name, zeilen in abschnitte if zeilen]
    return "\n\n".join(bloecke) or LEER
