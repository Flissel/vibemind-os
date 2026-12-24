"""Fester Satz des Desktop-Space: "Öffne <Programm>" und "Hol <Programm> nach vorn".

Ohne Modell. Aus dem Satz wird nur einer der festen Schluessel (editor, chrome, explorer, word,
excel, powerpoint) und einer von zwei Modi; nichts sonst aus dem Satz erreicht den Werkzeug-Dienst. Ausgefuehrt
wird ueber den festen Aufruf ``desktop_app`` (Ereignis ``desktop.app``) mit eigenem
Laufzeit-Kontext (Spur in OpenFang), gebucht im Aufgabenbuch des Desktop-Space (Protokoll, das
die App liest). Wirkklasse ``external``: es geschieht etwas am Bildschirm.

Fenstertitel gibt es hier nicht: das Werkzeug meldet nur Programm, Modus und Ausgang.
"""
from __future__ import annotations

import itertools
import logging
import re
import time
from typing import Any, Mapping, Optional, Tuple

from .desktop_schleife import FreigabeAusstehend, WerkzeugFehler, fester_aufruf
from .desktop_schleife_contract import AGENT, ZIEL_SERVER

logger = logging.getLogger(__name__)

WERKZEUG = "desktop_app"
EREIGNIS = "desktop.app"
CAPABILITY = "desktop_app"
_ZAEHLER = itertools.count(1)

# Woerter fuer die erlaubten Programme. Mehr gibt es nicht: was hier fehlt, hat keinen festen Weg.
NAMEN = {
    "editor": ("editor", "texteditor", "text-editor", "notepad", "windows-editor"),
    "chrome": ("chrome", "google chrome", "chrome-browser", "google-chrome"),
    "explorer": ("explorer", "datei-explorer", "dateiexplorer", "windows-explorer", "file explorer"),
    "word": ("word", "microsoft word", "ms word"),
    "excel": ("excel", "microsoft excel", "ms excel"),
    "powerpoint": ("powerpoint", "power point", "microsoft powerpoint", "ms powerpoint"),
}
ANZEIGE = {"editor": "den Editor", "chrome": "Chrome", "explorer": "den Explorer",  # Akkusativ
           "word": "Word", "excel": "Excel", "powerpoint": "PowerPoint"}
NOMINATIV = {"editor": "der Editor", "chrome": "Chrome", "explorer": "der Explorer",
             "word": "Word", "excel": "Excel", "powerpoint": "PowerPoint"}

_PROGRAMM = "(?P<programm>" + "|".join(
    re.escape(n).replace(r"\ ", r"\s+") for n in sorted({n for ns in NAMEN.values() for n in ns}, key=len, reverse=True)
) + ")"
_ARTIKEL = r"(?:(?:den|das|die|dem)\s+)?"
_FENSTER = r"(?:-?fenster)?"
_ORT = r"(?:\s+(?:auf|am)\s+(?:dem\s+|meinem\s+)?desktop)?"
_BITTE = r"(?:bitte\s+)?"

_ENDE = r"(?:\s+bitte)?$"
# (Muster, Modus); "vorholen" zuerst. Jedes Muster hat genau eine Gruppe "programm".
_MUSTER = tuple((re.compile(m, re.IGNORECASE), modus) for m, modus in (
    (rf"^{_BITTE}(?:hol|hole|bring|bringe)\s+(?:mir\s+)?{_ARTIKEL}{_PROGRAMM}{_FENSTER}{_ORT}\s+"
     rf"(?:nach\s+vorn(?:e)?|in\s+den\s+vordergrund){_ENDE}", "vorholen"),
    (rf"^{_BITTE}(?:wechsle|wechsel|geh|gehe)\s+(?:zu|zum|in\s+den|ins)\s+{_ARTIKEL}{_PROGRAMM}{_FENSTER}{_ENDE}",
     "vorholen"),
    (rf"^{_BITTE}(?:öffne|oeffne|starte|start)\s+{_BITTE}(?:mir\s+)?{_ARTIKEL}{_PROGRAMM}{_ORT}{_ENDE}", "oeffnen"),
    (rf"^{_BITTE}(?:mach|mache)\s+(?:mir\s+)?{_ARTIKEL}{_PROGRAMM}\s+auf{_ORT}{_ENDE}", "oeffnen"),
))


def schluessel_aus_wort(wort: str) -> Optional[str]:
    wort = " ".join(str(wort or "").lower().split())
    for schluessel, namen in NAMEN.items():
        if wort in namen:
            return schluessel
    return None


def auftrag_aus_satz(satz: Any) -> Optional[Tuple[str, str]]:
    """("editor", "oeffnen") aus "Öffne den Editor"; ("chrome", "vorholen") aus "Hol Chrome nach vorn"."""
    if not isinstance(satz, str):
        return None
    text = " ".join(satz.split()).rstrip("?.!").strip()
    if not text or len(text) > 120:
        return None
    for muster, modus in _MUSTER:
        m = muster.match(text)
        if m:
            schluessel = schluessel_aus_wort(m.group("programm"))
            if schluessel:
                return schluessel, modus
    return None


# So versteht der Spracherkenner "Word" (gemessen 23.12.2026). Nur hinter einem Wort fuers Oeffnen: Sonst ist
# "Wort" ein gewoehnliches Wort und darf kein Programm meinen.
_VERHOERT = {"wort": "word", "wörter": "word", "woerter": "word"}
_EIN_NAME = "|".join(
    re.escape(n).replace(r"\ ", r"\s+")
    for n in sorted({*_VERHOERT, *(n for ns in NAMEN.values() for n in ns)}, key=len, reverse=True))
_OEFFNEN_NAME = f"(?P<programm>{_EIN_NAME})"
_OEFFNEN_ZIEL = r"(?:(?:den|das|die|the|my|meinen?)\s+)?(?:(?:programm|app)\s+)?" + _OEFFNEN_NAME
_HOEFLICH = r"(?:(?:bitte|für\s+mich|mal|einmal|doch|kurz|schnell|mir|jetzt|okay|ok|hey|also|ja|please|now),?\s+)*"
_FRAGE = (r"(?:(?:kannst|könntest|koenntest|würdest|wuerdest)\s+du|(?:können|könnten|koennen|koennten)\s+sie"
          r"|(?:can|could|would)\s+you|ich\s+(?:möchte|moechte|will))\s+")
_VERB = r"(?:öffne|oeffne|starte|start|open(?:\s+up)?|launch)\s+"
_VERB_HINTEN = r"\s+" + _HOEFLICH + r"(?:öffnen|oeffnen|starten|aufmachen)"
# Danach ist der Satz zu Ende, oder es folgt ein weiterer Teil des Auftrags. Alles andere ("mit geheim.txt",
# "nicht", "-Vorlagen") ist kein fester Auftrag.
_OEFFNEN_REST = (_ORT + r"(?:,?\s+(?:bitte|please|für\s+mich|for\s+me))*"
                 r"(?:\s*[.!?]*|(?P<weiter>,?\s+(?:und|dann|danach|and|then)\s+\S.*|\s*[.!;]\s+\S.*"
                 r"|,\s+(?:schreib|tipp|such|klick|geh|leg|erstell|mach|füg|fueg|trag|kopier|speicher|gib|drück|drueck|wähl|waehl"
                 r"|write|type|enter|press|search|click|go|create|add|copy|save)\w*\s+\S.*))")
# "Öffne Word und Excel bitte nicht": Bis zum "nicht" kommen nur noch Programme.
_DOCH_NICHT = re.compile(rf"\s*(?:(?:und|and|bitte|{_EIN_NAME})\s+)*(?:nicht|not)\W*", re.IGNORECASE)
_OEFFNEN = tuple(re.compile(_HOEFLICH + kern + _OEFFNEN_REST, re.IGNORECASE) for kern in (
    rf"(?:{_FRAGE})?{_HOEFLICH}{_VERB}{_HOEFLICH}{_OEFFNEN_ZIEL}",
    rf"mache?\s+{_HOEFLICH}{_OEFFNEN_ZIEL}\s+{_HOEFLICH}auf",
    rf"(?:{_FRAGE})?{_HOEFLICH}{_OEFFNEN_ZIEL}{_VERB_HINTEN}",
))


def oeffnen_aus_auftrag(satz: Any) -> Optional[Tuple[str, bool]]:
    """("word", True) aus "Kannst du bitte Word öffnen?"; False, wenn danach noch etwas zu tun ist.

    Fuer Desktop-Aufgaben, auch gesprochene. Wie bei ``auftrag_aus_satz`` kommt aus dem Satz nur ein fester
    Schluessel; der Rest des Satzes geht nicht an das Programm.
    """
    if not isinstance(satz, str):
        return None
    text = " ".join(satz.split())
    for muster in _OEFFNEN:
        m = muster.fullmatch(text)
        if m:
            wort = " ".join(m.group("programm").lower().split())
            schluessel, weiter = _VERHOERT.get(wort) or schluessel_aus_wort(wort), m.group("weiter")
            if schluessel is None or (weiter and _DOCH_NICHT.fullmatch(weiter)):
                return None
            return schluessel, weiter is None
    return None


def kontext() -> Any:
    """Eigener Laufzeit-Kontext fuer EINEN Aufruf, gebunden ueber ``desktop.app``."""
    from .capability_targets import find_registered_mcp_authority
    from .openfang_runtime_authority import RuntimeInvocationContext, runtime_invocation_id

    autoritaet = find_registered_mcp_authority(AGENT, ZIEL_SERVER, WERKZEUG)
    if autoritaet is None or autoritaet.event_id != EREIGNIS or not autoritaet.space_id:
        raise WerkzeugFehler(f"nicht_gebunden: {WERKZEUG} ist im Verzeichnis nicht ueber {EREIGNIS} gebunden")
    nummer = next(_ZAEHLER)
    plan_id = f"app-{int(time.time() * 1000)}-{nummer:04d}"
    schritt = f"s1/app/{nummer:04d}/{WERKZEUG}"
    return RuntimeInvocationContext(
        correlation_id=plan_id, plan_id=plan_id, plan_revision=1, step_id=schritt,
        space_id=autoritaet.space_id, agent_name=autoritaet.agent,
        invocation_id=runtime_invocation_id(plan_id, 1, schritt),
    )


def auftrag(value: Any, intent: Any = None) -> Optional[Tuple[str, str]]:
    """Programm und Modus: ausdrueckliche Felder (nur feste Werte), sonst der Satz, sonst ``_intent``."""
    daten = value if isinstance(value, Mapping) else {"value": value}
    programm, modus = daten.get("programm"), daten.get("modus")
    if isinstance(programm, str) and isinstance(modus, str):
        schluessel = schluessel_aus_wort(programm)
        if schluessel and modus in ("oeffnen", "vorholen"):
            return schluessel, modus
    for quelle in (daten.get("value"), daten.get("_intent"), intent):
        gefunden = auftrag_aus_satz(quelle)
        if gefunden:
            return gefunden
    return None


BELEG_ZWECK = "desktop-app-beleg-v1"  # wie in spaces/desktop/mcp_server.py


def _programm(wert: Any) -> Optional[str]:
    """Programmname aus dem Werkzeug-Dienst, nur einfache Zeichen; sonst None (nie ein Titel)."""
    name = str(wert or "").strip()
    if name == "einem anderen Programm":
        return name
    if name and len(name) <= 40 and name.isascii() and all(z.isalnum() or z in "._-" for z in name):
        return name
    return None


def _verdeckt_satz(ergebnis: Mapping[str, Any]) -> str:
    darueber = _programm(ergebnis.get("verdeckt_von"))
    if not darueber:
        return ""
    return (f" Darüber liegt aber ein Fenster von {darueber}: Tasten gehen trotzdem an das Programm darunter, "
            "du siehst es nur nicht, und Klicks landen im Fenster darüber.")


def beleg_satz(programm: str, modus: str) -> str:
    """Was gezeichnet wird. Muss mit ``spaces/desktop/mcp_server.py`` uebereinstimmen."""
    return f"desktop-app {programm} {modus}"


def beleg_fuer(programm: str, modus: str, *, umgebung: Any = None, jetzt_ts: Any = None) -> Optional[str]:
    """Zeichen des Gehirns fuer genau diesen App-Start, das der Werkzeug-Dienst prueft.

    Nur mit ``VIBEMIND_DESKTOP_NUR_GETIPPT=1`` (dann hat ``app`` die Herkunft "getippt" schon
    geprueft) und nur mit dem gemeinsamen Schluessel ``VIBEMIND_EINGABE_SCHLUESSEL``. Sonst ``None``:
    Ohne Schalter verlangt der Werkzeug-Dienst keinen Beleg, und ein Werkzeug-Dienst aelteren
    Stands kennt die Angabe nicht. Fehlt mit Schalter der Schluessel, lehnt der Werkzeug-Dienst ab.
    """
    # Gerechnet wird in core/desktop_beleg (ein Ort fuer alle handelnden Werkzeuge): abgeleiteter
    # Schluessel je Werkzeug, nie der Schluessel selbst, mit dem die App getippte Saetze zeichnet.
    from .desktop_beleg import beleg_fuer as _beleg

    return _beleg(WERKZEUG, {"programm": programm, "modus": modus}, umgebung=umgebung, jetzt_ts=jetzt_ts)


def app(value: Any = None, _intent: Any = None, **_: Any) -> dict:
    """Ziel ``direct:core.desktop_app:app``.

    Mit ``VIBEMIND_DESKTOP_NUR_GETIPPT=1`` laeuft der Start nur, wenn der Aufruf die Herkunft
    "getippt" traegt (``_eingabe_herkunft``, vom Planausfuehrer gesetzt). Ein Aufruf ohne diese
    Angabe, also jeder Weg am Planausfuehrer vorbei, ist dann zu. Gelesen wird nur die oberste
    Ebene des Aufrufs, nie ein verschachtelter Wert aus dem Plan.
    """
    from .desktop_freigabe import app_start_erlaubt
    daten = value if isinstance(value, Mapping) else {}
    if not app_start_erlaubt(daten.get("_eingabe_herkunft"), None, daten.get("_app_start_kanal")):
        logger.info("desktop_app abgelehnt: nur aus getippter Eingabe")
        return {"success": False, "error": "nur_getippt"}
    gefunden = auftrag(value, _intent)
    if gefunden is None:
        return {"success": False, "error": "auftrag_unklar"}
    schluessel, modus = gefunden
    try:
        kontext_ = kontext()
        argumente = {"programm": schluessel, "modus": modus}
        beleg = beleg_fuer(schluessel, modus)
        if beleg:
            argumente["beleg"] = beleg
        antwort = fester_aufruf(WERKZEUG, argumente, kontext_)
    except FreigabeAusstehend:
        return {"success": False, "error": "freigabe_ausstehend", "programm": schluessel, "modus": modus}
    except WerkzeugFehler as fehler:
        art = fehlerart(str(fehler))
        logger.info("desktop_app %s/%s abgelehnt: %s", schluessel, modus, art)
        return {"success": False, "error": art, "programm": schluessel, "modus": modus}
    if not isinstance(antwort, Mapping) or "getan" not in antwort:
        return {"success": False, "error": "unlesbar", "programm": schluessel, "modus": modus}
    ergebnis = {
        "success": bool(antwort.get("ok")), "programm": schluessel, "modus": modus,
        "getan": str(antwort.get("getan") or ""), "trocken": bool(antwort.get("trocken")),
        "fenster_da": antwort.get("fenster_da") if isinstance(antwort.get("fenster_da"), bool) else None,
        # Nur ein neuer Werkzeug-Dienst sagt das; None heisst: nicht gemeldet.
        "vorn": antwort.get("vorn") if isinstance(antwort.get("vorn"), bool) else None,
        "verdeckt_von": _programm(antwort.get("verdeckt_von")),
        "task_id": str(antwort.get("task_id") or "")[:40], "plan_id": kontext_.plan_id,
    }
    if not ergebnis["success"]:
        art = fehlerart(str(antwort.get("meldung") or ergebnis["getan"]))
        # Der Werkzeug-Dienst hat geantwortet und sagt selbst, ob Windows gehandelt haben kann ("echt").
        ergebnis["error"] = "nicht_ausgefuehrt" if art == "unlesbar" and antwort.get("echt") is False else art
    logger.info("desktop_app %s/%s: %s (Aufgabe %s, Spur %s)", schluessel, modus, ergebnis["getan"],
                ergebnis["task_id"], ergebnis["plan_id"])
    return ergebnis


# "Nichts geändert" darf nur dastehen, wo es sicher ist: Der Aufruf kam nicht an, oder der Werkzeug-Dienst hat mit einem
# Grund abgelehnt. Was hier fehlt, gilt als unlesbar; der Satz dazu behauptet nichts.
_FEHLERARTEN = (
    # Der Aufruf kann angekommen sein. "OpenFang unavailable at" steht bei abgelaufener Frist, Abriss und 5xx, aber
    # auch bei abgewiesener Verbindung. "werkzeug_fehler": Fehler von OpenFang auf dem Weg zum Werkzeug-Dienst.
    ("ausgang_unbekannt", ("openfang unavailable at", "outcome_unknown", "in_progress", "timed out", "timeout",
                           "werkzeug_fehler")),
    ("nur_getippt", ("nur aus getippter eingabe", "nur_getippt")),
    # Werkzeug-Dienst aelteren Stands: kennt den Beleg nicht (erst den Werkzeug-Dienst ausrollen).
    ("werkzeug_veraltet", ("unbekannte angabe beleg",)),
    ("nicht_freigegeben", ("not permitted", "nicht freigegeben", "not allowed")),
    ("freigabe_ausstehend", ("approval was not approved", "pending", "ausstehend")),
    ("nicht_gebunden", ("nicht_gebunden",)),
    ("not_aus", ("not_aus",)),
    ("aufgabe_laeuft", ("aufgabe_laeuft",)),
    ("programm_fehlt", ("programm_fehlt",)),
    ("nicht_offen", ("nicht_offen",)),
    ("nicht_vorn", ("nicht_vorn",)),
    ("fenster_unlesbar", ("fenster_unlesbar",)),
    ("start_fehlgeschlagen", ("start_fehlgeschlagen",)),
    ("dienst_aus", ("refused", "verweigert", "unreachable", "not reachable", "openfang_url", "no mcp server",
                    "not connected", "unknown server")),
    ("nicht_ausgefuehrt", (
        # vor dem Senden oder von OpenFang an der Tuer abgelehnt (core/capability_targets, openfang_runtime_authority)
        "openfang runtime ", "openfang agent resolution", "/api/agents returned", "openfang_api_key",
        "openfang request failed at", "runtime authority denied", "runtime authority context", "execution denied",
        # vom Werkzeug-Dienst abgelehnt, bevor er etwas tat (spaces/desktop/mcp_server.py)
        "eingabe_ungueltig", "aufgabenbuch_unlesbar", "konfiguration", "werkzeug_unbekannt", "start_zu_spaet")),
)


def fehlerart(meldung: str) -> str:
    text = str(meldung or "").lower()
    for art, teile in _FEHLERARTEN:
        if any(teil in text for teil in teile):
            return art
    return "unlesbar"


def _ergebnis(ergebnis: Any) -> Any:
    if isinstance(ergebnis, Mapping) and isinstance(ergebnis.get("result"), Mapping) and "getan" not in ergebnis \
            and "error" not in ergebnis:
        return ergebnis["result"]
    return ergebnis


def antwort(ergebnis: Any) -> Optional[str]:
    """Satz fuer die App bei Erfolg. ``None``: nicht lesbar."""
    try:
        ergebnis = _ergebnis(ergebnis)
        if not isinstance(ergebnis, Mapping) or ergebnis.get("success") is not True:
            return None
        name = ANZEIGE.get(str(ergebnis.get("programm")))
        if name is None:
            return None
        getan = ergebnis.get("getan")
        if getan == "trocken":
            return (f"Gebucht, aber nicht ausgeführt: {name} habe ich nicht angefasst, weil die Desktop-Steuerung "
                    "im Trockenlauf ist.")
        if getan == "vorgeholt":
            return f"Ich habe {name} nach vorn geholt." + _verdeckt_satz(ergebnis)
        if getan == "gestartet":
            if ergebnis.get("fenster_da") is False:
                return f"Ich habe {name} gestartet, aber noch kein Fenster gesehen."
            if ergebnis.get("vorn") is False:
                return (f"Ich habe {name} gestartet, aber das Fenster liegt nicht vorn. "
                        f"„Hol {name} nach vorn“ holt es.")
            return f"Ich habe {name} geöffnet." + _verdeckt_satz(ergebnis)
        return None
    except Exception:  # noqa: BLE001
        return None


FEHLERSAETZE = {
    "ausgang_unbekannt": ("Ob ich {name} {getan} habe, weiß ich nicht: Der Werkzeug-Dienst hat nicht rechtzeitig "
                          "geantwortet. Bitte sieh am Bildschirm nach."),
    "nicht_ausgefuehrt": "Das hat nicht geklappt. Ich habe {name} nicht angefasst.",
    "nicht_offen": "{nom} ist nicht offen, darum habe ich nichts nach vorn geholt. „Öffne …“ startet es.",
    "nicht_vorn": "Windows hat {name} nicht nach vorn gelassen. Geändert habe ich sonst nichts.",
    "not_aus": "Die Desktop-Steuerung ist angehalten (Not-Aus). Ich habe {name} nicht angefasst.",
    "aufgabe_laeuft": "Am Desktop läuft gerade eine andere Aufgabe. Ich habe {name} nicht angefasst.",
    "programm_fehlt": "{name} finde ich auf diesem Rechner nicht.",
    "start_fehlgeschlagen": "Windows hat {name} nicht gestartet.",
    "fenster_unlesbar": "Die Fensterliste ist auf diesem Rechner nicht lesbar; ich habe {name} nicht angefasst.",
    "nicht_freigegeben": ("Das kann ich noch nicht: OpenFang hat dem Desktop-Agenten das Werkzeug "
                          "desktop_app nicht freigegeben."),
    "freigabe_ausstehend": "Das kann ich gerade nicht: die Freigabe für den Aufruf fehlt.",
    "nicht_gebunden": "Das kann ich noch nicht: das Werkzeug desktop_app ist im Verzeichnis nicht gebunden.",
    "dienst_aus": "Das kann ich gerade nicht: der Werkzeug-Dienst des Desktop antwortet nicht.",
    "nur_getippt": ("Programme öffne oder hole ich nur aus einem getippten Satz nach vorn. "
                    "Ich habe am Desktop nichts angefasst."),
    "werkzeug_veraltet": ("Das kann ich gerade nicht: Der Werkzeug-Dienst des Desktop ist älter als das Gehirn "
                          "und kennt den Beleg für getippte Sätze nicht. Ich habe {name} nicht angefasst."),
    "auftrag_unklar": "Welches Programm? Ich kann den Editor, Chrome, den Explorer, Word, Excel und PowerPoint öffnen "
                      "oder nach vorn holen.",
}
# Fuer jeden Rest, auch eine unlesbare Antwort: Ob etwas geschah, ist dann nicht bekannt.
ALLGEMEIN = "Ob das geklappt hat, weiß ich nicht. Bitte sieh am Bildschirm nach."
_GETAN = {"oeffnen": "geöffnet", "vorholen": "nach vorn geholt"}


def fehlersatz(ergebnis: Any, fehler: Any = None) -> str:
    ergebnis = _ergebnis(ergebnis)
    art = ergebnis.get("error") if isinstance(ergebnis, Mapping) else None
    if art not in FEHLERSAETZE and fehler:
        art = fehlerart(str(fehler))
    satz = FEHLERSAETZE.get(str(art))
    if satz is None:
        return ALLGEMEIN
    angaben = ergebnis if isinstance(ergebnis, Mapping) else {}
    programm, modus = str(angaben.get("programm")), str(angaben.get("modus"))
    satz = satz.format(name=ANZEIGE.get(programm, "das Programm"), nom=NOMINATIV.get(programm, "das Programm"),
                       getan=_GETAN.get(modus, "geöffnet oder nach vorn geholt"))
    return satz[0].upper() + satz[1:]


def protokoll(ergebnis: Any) -> Optional[str]:
    """Satz fuer Plan-Verlauf und Protokolle: Programm, Modus, Ausgang, Kennung im Aufgabenbuch."""
    try:
        ergebnis = _ergebnis(ergebnis)
        if not isinstance(ergebnis, Mapping) or not ergebnis.get("programm"):
            return None
        ausgang = ergebnis.get("getan") or ergebnis.get("error") or "unbekannt"
        return (f"desktop_app {ergebnis.get('programm')}/{ergebnis.get('modus')}: {ausgang}"
                f" (Aufgabe {ergebnis.get('task_id') or '-'}).")
    except Exception:  # noqa: BLE001
        return None
