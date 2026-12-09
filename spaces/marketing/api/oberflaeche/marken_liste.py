"""Reiter "Alle Marken" der Markenseite (09.12.2026): jede Marke mit Status, Vollstaendigkeit und ihren Wegen.

Bisher erreichte der Betreiber aktive Marken nur ueber die Firmenwahl im Kopf, Marken in Einrichtung nur ueber eine
kleine Hinweiszeile und abgebrochene gar nicht. Hier steht jede (Daten: GET /api/pult/marken, daten.marken_alle):
- aktiv: "Öffnen" ist der vorhandene Firmenwechsel (POST /firma) zurueck auf das Profil;
- in Einrichtung: "Fortsetzen" fuehrt auf die Einrichtungsseite, "Abbrechen" nimmt die vorhandene Route;
- abgebrochen: "Fortsetzen" startet die Einrichtung neu wie "+ Neue Marke" mit demselben Namen (/marke/fortsetzen);
- ruht (nicht aktiv, keine Einrichtung): nur angezeigt.
Vollstaendigkeit "Profil x von y" ist marke_ansicht.zaehlung, dieselbe Zahl wie die Gruppen der Markenseite (die
API liefert dieselben Quellen: Profil oder Rueckfall, Pflichtteil, Spiegel ohne Bilddaten, Logo-Regel), waehrend der
Einrichtung "n von 6 fertig" aus den Schritten 1 bis 6 (Schritt 7 ist die Bestaetigung). Darueber steht das
Formular "Neue Marke". Eine Chat-Leiste baut diese Ansicht nicht. Ein Lesefehler zeigt einen Satz statt der Liste,
nie eine leere Liste."""
from __future__ import annotations

import urllib.parse

from fastapi import Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import daten, huelle, marke, marke_ansicht
from spaces.marketing.api.oberflaeche.huelle import PFAD, Kontext, e

ANSICHT = "alle"
SCHRITTE_BIS = 6                      # Schritt 7 (Bestaetigung) ist nie vorab erledigt und zaehlt nicht
STATUS_FARBE = {"aktiv": "gut", "laeuft": "warn", "abgebrochen": "schlecht", "ruht": ""}

TEXTE = {
    "de": {
        "titel": "Marken",
        "hinweis": "Alle deine Marken: aktive, solche in Einrichtung und abgebrochene. Oben legst du eine neue an.",
        "s_aktiv": "aktiv", "s_laeuft": "in Einrichtung", "s_abgebrochen": "abgebrochen", "s_ruht": "ruht",
        "gewaehlt": "gewählt",
        "profil": "Profil {fertig} von {gesamt}",
        "schritte": "Schritte: {fertig} von {gesamt} fertig",
        "oeffnen": "Öffnen",
        "fortsetzen": "Fortsetzen",
        "abbrechen": "Abbrechen",
        "keine": "Noch keine Marken.",
        "liste_nicht_lesbar": "Die Liste der Marken ist gerade nicht lesbar. Bitte später neu laden.",
        "abgebrochen": "Die Einrichtung ist abgebrochen. Gelöscht wurde nichts: mit „Fortsetzen“ geht es später "
                       "weiter.",
        "f_fortsetzen": "Diese Einrichtung kann nicht fortgesetzt werden. Bitte die Seite neu laden.",
    },
    "en": {
        "titel": "Brands",
        "hinweis": "All your brands: active ones, ones in setup and cancelled ones. Create a new one at the top.",
        "s_aktiv": "active", "s_laeuft": "in setup", "s_abgebrochen": "cancelled", "s_ruht": "inactive",
        "gewaehlt": "selected",
        "profil": "Profile {fertig} of {gesamt}",
        "schritte": "Steps: {fertig} of {gesamt} done",
        "oeffnen": "Open",
        "fortsetzen": "Continue",
        "abbrechen": "Cancel",
        "keine": "No brands yet.",
        "liste_nicht_lesbar": "The list of brands cannot be read right now. Please reload later.",
        "abgebrochen": "The setup has been cancelled. Nothing was deleted: use “Continue” to pick it up later.",
        "f_fortsetzen": "This setup cannot be continued. Please reload the page.",
    },
}


def adresse(**werte) -> str:
    """Der Reiter "Alle Marken", weitere Parameter angehaengt (etwa abgebrochen=1)."""
    teile = [("ansicht", ANSICHT)] + [(n, str(w)) for n, w in werte.items()]
    return f"{marke.SEITE}?{urllib.parse.urlencode(teile)}"


async def alle(k: Kontext) -> list[dict]:
    """Alle Marken, je Seitenaufruf einmal gelesen (Zahl am Reiter und Liste). Wirft DatenFehler; ein Fehler wird
    nicht gemerkt."""
    gelesen = getattr(k.request.state, "marken_alle", None)
    if gelesen is None:
        gelesen = await run_in_threadpool(daten.marken_alle)
        k.request.state.marken_alle = gelesen
    return gelesen


def _dict(wert) -> dict:
    return wert if isinstance(wert, dict) else {}


def status(m: dict) -> str:
    """aktiv, laeuft, abgebrochen oder ruht (nicht aktiv ohne Einrichtung)."""
    if m.get("aktiv") is True:
        return "aktiv"
    return m["einrichtung"] if m.get("einrichtung") in ("laeuft", "abgebrochen") else "ruht"


def _stand_text(k: Kontext, m: dict, art: str) -> str:
    if art == "laeuft":
        roh = _dict(m.get("einrichtung_stand")).get("schritte")
        schritte = [s for s in roh if isinstance(s, dict) and isinstance(s.get("nr"), int)
                    and 1 <= s["nr"] <= SCHRITTE_BIS] if isinstance(roh, list) else []
        if not schritte:
            return ""
        fertig = sum(s.get("erledigt") is True for s in schritte)
        return k.t(TEXTE, "schritte", fertig=fertig, gesamt=len(schritte))
    # dieselbe Zaehlung wie die Gruppen der Markenseite, aus denselben Quellen (GET /api/pult/marken liefert sie in
    # der Form von daten.marke; das Logo hat die API mit derselben Regel schon entschieden)
    zustand = {"profil": m.get("profil"), "aktuell": m.get("aktuell"), "pflichtteil": m.get("pflichtteil"),
               "spiegel": {"gestalt": _dict(m.get("gestalt"))}}
    fertig, gesamt = marke_ansicht.zaehlung(zustand, hat_logo=m.get("hat_logo") is True)
    return k.t(TEXTE, "profil", fertig=fertig, gesamt=gesamt)


def _knopf(k: Kontext, ziel: str, felder: dict[str, str], text: str, leise: bool = False) -> str:
    versteckt = "".join(f'<input type="hidden" name="{n}" value="{e(w)}">' for n, w in felder.items())
    klasse = ' class="leise"' if leise else ""
    return (f'<form method="post" action="{ziel}" class="anlegen">{marke.csrf_feld()}{versteckt}'
            f'<button type="submit"{klasse}>{e(k.t(TEXTE, text))}</button></form>')


def _aktionen(k: Kontext, mid: str, art: str) -> str:
    """Die Wege einer Marke in einer Zeile; weitere (Loeschen) reihen sich hinten an. Kein Hauptknopf (der einzige
    der Ansicht ist "Einrichtung starten"): normale Knoepfe, Abbrechen leise."""
    if art == "aktiv":
        teile = [_knopf(k, f"{PFAD}/firma", {"firma": mid, "zurueck": marke.SEITE}, "oeffnen")]
    elif art == "laeuft":
        teile = [f'<a class="knopf" href="{e(marke.einrichtung_adresse(mid))}">{e(k.t(TEXTE, "fortsetzen"))}</a>',
                 _knopf(k, f"{marke.SEITE}/einrichtung/abbrechen", {"einrichtung": mid}, "abbrechen", leise=True)]
    elif art == "abgebrochen":
        teile = [_knopf(k, f"{marke.SEITE}/fortsetzen", {"id": mid}, "fortsetzen")]
    else:
        teile = []
    return f'<div class="marke-aktionen">{"".join(teile)}</div>' if teile else ""


def _zeile(k: Kontext, m: dict) -> str:
    mid = m["id"]
    art = status(m)
    gewaehlt = art == "aktiv" and mid == k.firma
    farbe = STATUS_FARBE[art]
    marken = f'<span class="chip{" " + farbe if farbe else ""}">{e(k.t(TEXTE, "s_" + art))}</span>'
    if gewaehlt:
        marken += f' <span class="chip akzent">{e(k.t(TEXTE, "gewaehlt"))}</span>'
    stand = _stand_text(k, m, art)
    return (f'<li class="karte marke-zeile{" gewaehlt" if gewaehlt else ""}" id="marke-{e(mid)}">'
            f'<p class="titel">{e(str(m.get("name") or mid))} {marken}</p>'
            + (f'<p class="meta">{e(stand)}</p>' if stand else "") + _aktionen(k, mid, art) + "</li>")


def _meldung(k: Kontext) -> str:
    if k.request.query_params.get("abgebrochen") == "1":
        return f'<p class="erfolg">{e(k.t(TEXTE, "abgebrochen"))}</p>'
    return ""


async def liste_html(k: Kontext) -> str:
    try:
        marken = await alle(k)
    except daten.DatenFehler:
        liste = f'<p class="fehler">{e(k.t(TEXTE, "liste_nicht_lesbar"))}</p>'
    else:
        liste = (f'<ul class="marken-liste">{"".join(_zeile(k, m) for m in marken)}</ul>' if marken
                 else f'<p class="leer">{e(k.t(TEXTE, "keine"))}</p>')
    return _meldung(k) + marke.neue_marke_html(k) + liste


async def fortsetzen(request: Request) -> Response:
    """Abgebrochene Einrichtung wieder aufnehmen: derselbe Weg wie "+ Neue Marke" mit ihrem Namen (die API setzt
    die Einrichtung fort). Nur fuer eine Marke, die die Liste als abgebrochen fuehrt."""
    fehler, s, form, _firma = await huelle.formular_mit_firma(request)
    if fehler is not None:
        return fehler
    mid = str(form.get("id") or "")
    try:
        marken = await run_in_threadpool(daten.marken_alle) if mid else []
        eintrag = next((m for m in marken if m["id"] == mid), None)
        name = " ".join(str(_dict(eintrag).get("name") or "").split())
        if eintrag is None or eintrag.get("einrichtung") != "abgebrochen" or not name:
            return huelle.abgelehnt(s, huelle._sprache.text(TEXTE, s, "f_fortsetzen"))
        ein = await run_in_threadpool(daten.marke_neu, name, "", marke.VON)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    return RedirectResponse(marke.einrichtung_adresse(ein), status_code=303)
