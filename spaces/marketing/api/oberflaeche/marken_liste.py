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
nie eine leere Liste.

Loeschen (Task 6): jede Zeile hat hinten leise "Löschen", ein Verweis auf ?ansicht=alle&loeschen=<id>. Diese Seite
liest nur die Vorschau (GET /api/pult/marke/loeschen/vorschau) und zaehlt auf, was verschwindet; bei Verteiler,
laufender Arbeit oder der einzigen aktiven Marke (ohne sie geht keine Seite mehr) steht der Grund oben und es gibt
kein Formular; der POST prueft die letzte aktive frisch noch einmal. Geloescht wird nur per POST /marke/loeschen, wenn
der getippte Name dem Namen gleicht, den der Server in dem Moment liest (nie ein mitgeschicktes Feld). Jede Absage
der DB erscheint als Absage mit Grund. War die geloeschte Marke die gewaehlte, faellt das Cookie weg.

Feste Marke (Welle 1b, Kopf oder Stufe scharf): die Liste ist nur die eigene Marke, "Neue Marke" und "Fortsetzen"
gibt es nicht (eine neue Marke entsteht in der App, die eigene richtet /marke/einrichten ein), eine fremde Kennung
(Loeschen, Fortsetzen) ist 404, und das Cookie wird weder gesetzt noch geloescht."""
from __future__ import annotations

import urllib.parse

from fastapi import Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import daten, huelle, marke, marke_ansicht, sprache
from spaces.marketing.api.oberflaeche.huelle import PFAD, Kontext, e

ANSICHT = "alle"
STATUS_FARBE = {"aktiv": "gut", "laeuft": "warn", "abgebrochen": "schlecht", "ruht": ""}
# Zahlen der Loesch-Vorschau in der Reihenfolge der Seite; auftraege_offen (geschlossen, nicht geloescht) eigens
ZAHLEN = ("inhalte", "plan", "kampagnen", "reels", "folgen", "lange_videos", "vorlagen", "unterlagen")

TEXTE = {
    "de": {
        "titel": "Marken",
        "hinweis": "Alle deine Marken: aktive, solche in Einrichtung und abgebrochene. Oben legst du eine neue an.",
        "hinweis_fest": "Deine Marke mit ihrem Stand.",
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
        "andere": "Weitergeführt wurde eine andere Einrichtung mit demselben Namen. Sie steht in der Liste als „in "
                  "Einrichtung“.",
        # Loeschen (Task 6)
        "loeschen": "Löschen",
        "l_titel": "{name} löschen",
        "l_verschwindet": "Das verschwindet:",
        "l_wuerde_verschwinden": "Das würde verschwinden:",
        "l_letzte": "Das ist deine einzige aktive Marke. Ohne aktive Marke lässt sich das Marketing nicht bedienen. "
                    "Lege zuerst eine andere Marke an und schließe ihre Einrichtung ab.",
        "l_inhalte": "Newsletter und Entwürfe: {n}", "l_plan": "Einträge im Kampagnenplan: {n}",
        "l_kampagnen": "Kampagnen: {n}", "l_reels": "Reels: {n}", "l_folgen": "Podcast-Folgen: {n}",
        "l_lange_videos": "Lange Videos: {n}", "l_vorlagen": "Vorlagen und Layouts: {n}",
        "l_unterlagen": "Unterlagen: {n}",
        "l_profil": "Markenprofil und Verlauf mit dem Assistenten",
        "l_auftraege_1": "1 offener Auftrag wird geschlossen (nicht gelöscht)",
        "l_auftraege_n": "{n} offene Aufträge werden geschlossen (nicht gelöscht)",
        "l_endgueltig": "Das lässt sich nicht zurückholen.",
        "l_dateien": "Bild- und Videodateien bleiben auf dem Server. Danach kann jede Marke sie auswählen, nur die "
                     "Logos nicht. Die abgelegten Unterlagen der Marke werden dagegen mitgelöscht, auch Bilder "
                     "darunter.",
        "l_dateien_gesperrt": "Bild- und Videodateien blieben auf dem Server. Danach könnte jede Marke sie auswählen, "
                              "nur die Logos nicht. Die abgelegten Unterlagen der Marke würden dagegen mitgelöscht, "
                              "auch Bilder darunter.",
        "l_verteiler": "Diese Marke hat noch einen Verteiler mit Empfängern. Solange es ihn gibt, lässt sie sich "
                       "nicht löschen.",
        "l_laeuft": "Für diese Marke läuft gerade noch Arbeit, zum Beispiel ein Reel, eine Folge oder der "
                    "Assistent. Löschen geht, sobald sie fertig ist.",
        "l_name": "Zum Bestätigen tippe den Namen der Marke: {name}",
        "l_los": "Endgültig löschen",
        "l_doch_nicht": "Doch nicht",
        "l_zurueck": "Zurück zu allen Marken",
        "geloescht": "Die Marke ist gelöscht.",
        "f_marke_unbekannt": "Diese Marke gibt es nicht (mehr). Bitte die Liste neu laden.",
        "f_name_falsch": "Der getippte Name passt nicht zur Marke. Gelöscht wurde nichts.",
    },
    "en": {
        "titel": "Brands",
        "hinweis": "All your brands: active ones, ones in setup and cancelled ones. Create a new one at the top.",
        "hinweis_fest": "Your brand and its status.",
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
        "andere": "Another setup with the same name was continued. It is in the list as “in setup”.",
        "loeschen": "Delete",
        "l_titel": "Delete {name}",
        "l_verschwindet": "This goes away:",
        "l_wuerde_verschwinden": "This would be removed:",
        "l_letzte": "This is your only active brand. Without an active brand, marketing cannot be used. First "
                    "create another brand and finish its setup.",
        "l_inhalte": "Newsletters and drafts: {n}", "l_plan": "Entries in the campaign plan: {n}",
        "l_kampagnen": "Campaigns: {n}", "l_reels": "Reels: {n}", "l_folgen": "Podcast episodes: {n}",
        "l_lange_videos": "Long videos: {n}", "l_vorlagen": "Templates and layouts: {n}",
        "l_unterlagen": "Documents: {n}",
        "l_profil": "Brand profile and the history with the assistant",
        "l_auftraege_1": "1 open task will be closed (not deleted)",
        "l_auftraege_n": "{n} open tasks will be closed (not deleted)",
        "l_endgueltig": "This cannot be undone.",
        "l_dateien": "Image and video files stay on the server. Afterwards every brand can pick them, except the logos. "
                     "The stored documents of the brand, images among them, are deleted with it.",
        "l_dateien_gesperrt": "Image and video files would stay on the server. Afterwards every brand could pick them, "
                              "except the logos. The stored documents of the brand, images among them, would be "
                              "deleted with it.",
        "l_verteiler": "This brand still has a mailing list with recipients. As long as it exists, the brand cannot "
                       "be deleted.",
        "l_laeuft": "Work is still running for this brand, for example a reel, an episode or the assistant. You can "
                    "delete it once that is done.",
        "l_name": "To confirm, type the name of the brand: {name}",
        "l_los": "Delete for good",
        "l_doch_nicht": "Never mind",
        "l_zurueck": "Back to all brands",
        "geloescht": "The brand has been deleted.",
        "f_marke_unbekannt": "This brand does not exist (any more). Please reload the list.",
        "f_name_falsch": "The typed name does not match the brand. Nothing was deleted.",
    },
}


def tx(s: str, schluessel: str, **werte) -> str:
    """Text dieses Moduls ohne Kontext (POST-Wege), wie marke.tx fuer dessen Woerterbuch."""
    return sprache.text(TEXTE, s, schluessel, **werte)


def adresse(**werte) -> str:
    """Der Reiter "Alle Marken", weitere Parameter angehaengt (etwa abgebrochen=1)."""
    teile = [("ansicht", ANSICHT)] + [(n, str(w)) for n, w in werte.items()]
    return f"{marke.SEITE}?{urllib.parse.urlencode(teile)}"


def nur_eigene(marken: list[dict], fest: bool, firma: str | None) -> list[dict]:
    """Bei fester Marke nur ihre Zeile: jede andere ist fuer die Anfrage nicht vorhanden."""
    return [m for m in marken if m["id"] == firma] if fest else marken


async def alle(k: Kontext) -> list[dict]:
    """Alle Marken, je Seitenaufruf einmal gelesen (Zahl am Reiter und Liste); bei fester Marke nur die eigene. Wirft
    DatenFehler; ein Fehler wird nicht gemerkt."""
    gelesen = getattr(k.request.state, "marken_alle", None)
    if gelesen is None:
        gelesen = await run_in_threadpool(daten.marken_alle)
        k.request.state.marken_alle = gelesen
    return nur_eigene(gelesen, k.fest, k.firma)


def _dict(wert) -> dict:
    return wert if isinstance(wert, dict) else {}


def status(m: dict) -> str:
    """aktiv, laeuft, abgebrochen oder ruht (nicht aktiv ohne Einrichtung)."""
    if m.get("aktiv") is True:
        return "aktiv"
    return m["einrichtung"] if m.get("einrichtung") in ("laeuft", "abgebrochen") else "ruht"


def _stand_text(k: Kontext, m: dict, art: str) -> str:
    if art == "laeuft":
        fertig, gesamt = marke.einrichtung_fortschritt(m.get("einrichtung_stand"))   # dieselbe Zahl wie die Seite
        return k.t(TEXTE, "schritte", fertig=fertig, gesamt=gesamt) if gesamt else ""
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
    """Die Wege einer Marke in einer Zeile. Kein Hauptknopf (der einzige der Ansicht ist "Einrichtung starten"):
    normale Knoepfe, Abbrechen leise. Zuletzt bei jeder Marke leise "Löschen" in der Warnfarbe: nur ein Verweis auf
    die Bestaetigungsseite, geloescht wird dort erst per POST."""
    if art == "aktiv" and k.fest:                              # kein Firmenwechsel: die Marke kommt aus dem Einlass
        teile = [f'<a class="knopf" href="{e(marke.SEITE)}">{e(k.t(TEXTE, "oeffnen"))}</a>']
    elif art == "aktiv":
        teile = [_knopf(k, f"{PFAD}/firma", {"firma": mid, "zurueck": marke.SEITE}, "oeffnen")]
    elif art == "laeuft":
        teile = [f'<a class="knopf" href="{e(marke.einrichtung_adresse(mid))}">{e(k.t(TEXTE, "fortsetzen"))}</a>',
                 _knopf(k, f"{marke.SEITE}/einrichtung/abbrechen", {"einrichtung": mid}, "abbrechen", leise=True)]
    elif art == "abgebrochen":
        teile = [_knopf(k, f"{marke.SEITE}/fortsetzen", {"id": mid}, "fortsetzen")]
    else:
        teile = []
    teile.append(f'<a class="knopf leise gefahr" href="{e(adresse(loeschen=mid))}">{e(k.t(TEXTE, "loeschen"))}</a>')
    return f'<div class="marke-aktionen">{"".join(teile)}</div>'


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
    for schluessel in ("abgebrochen", "geloescht"):
        if k.request.query_params.get(schluessel) == "1":
            return f'<p class="erfolg">{e(k.t(TEXTE, schluessel))}</p>'
    if k.request.query_params.get("andere") == "1":         # Fortsetzen traf eine andere Marke gleichen Namens
        return f'<p class="fehler">{e(k.t(TEXTE, "andere"))}</p>'
    return ""


async def liste_html(k: Kontext) -> str:
    if "loeschen" in k.request.query_params:                  # Bestaetigungsseite statt der Liste
        mid = k.request.query_params.get("loeschen") or ""
        if k.fest and mid and mid != k.firma:                 # fremde Marke: fuer die Anfrage nicht vorhanden
            raise huelle.NichtVorhanden(mid)
        return await loeschen_html(k, mid)
    try:
        marken = await alle(k)
    except daten.DatenFehler:
        liste = f'<p class="fehler">{e(k.t(TEXTE, "liste_nicht_lesbar"))}</p>'
    else:
        liste = (f'<ul class="marken-liste">{"".join(_zeile(k, m) for m in marken)}</ul>' if marken
                 else f'<p class="leer">{e(k.t(TEXTE, "keine"))}</p>')
    return _meldung(k) + ("" if k.fest else marke.neue_marke_html(k)) + liste


async def fortsetzen(request: Request) -> Response:
    """Abgebrochene Einrichtung wieder aufnehmen: derselbe Weg wie "+ Neue Marke" mit ihrem Namen (die API setzt
    die Einrichtung fort). Nur fuer eine Marke, die die Liste als abgebrochen fuehrt. Bei fester Marke gibt es den
    Weg nicht (404): er setzte per Name fort, die eigene Marke richtet /marke/einrichten mit ihrer Kennung ein."""
    if huelle.fest(request):
        return huelle.nicht_vorhanden(huelle.sprache_von(request))
    fehler, s, form, _firma = await huelle.formular_mit_firma(request)
    if fehler is not None:
        return fehler
    mid = str(form.get("id") or "")
    try:
        marken = await run_in_threadpool(daten.marken_alle) if mid else []
        eintrag = next((m for m in marken if m["id"] == mid), None)
        name = _name(_dict(eintrag).get("name"))
        if eintrag is None or eintrag.get("einrichtung") != "abgebrochen" or not name:
            return huelle.abgelehnt(s, tx(s, "f_fortsetzen"))
        ein = await run_in_threadpool(daten.marke_neu, name, "", marke.VON)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    if ein != mid:                  # die API setzt per Name fort: eine andere Marke gleichen Namens, nie still dorthin
        return RedirectResponse(adresse(andere=1), status_code=303)
    return RedirectResponse(marke.einrichtung_adresse(ein), status_code=303)


# --- Loeschen (Task 6) -----------------------------------------------------------------------------------------

def _name(wert: object) -> str:
    """Name zum Vergleich: Leerraum zusammengefasst, Gross/Klein bleibt."""
    return " ".join(str(wert or "").split())


def einzige_aktive(marken: list[dict], mid: str) -> bool:
    """Ist mid die einzige aktive Marke? Ohne aktive Marke zeigt jede Seite nur "keine Firma" und kein Formular geht
    mehr (auch nicht "Neue Marke"): die letzte aktive laesst sich deshalb nicht loeschen. Nur aus der Liste des
    Servers, nie aus dem Formular."""
    aktive = [m["id"] for m in marken if m.get("aktiv") is True]
    return aktive == [mid]


def _anzahl(wert: object) -> int | None:
    return wert if isinstance(wert, int) and not isinstance(wert, bool) and wert >= 0 else None


def _vorschau_lesen(v: dict) -> tuple[dict[str, int], int, list[str]]:
    """(Zahlen je Art, offene Auftraege, Sperrgruende) aus der Vorschau. Eine fehlende oder unlesbare Zahl wird nie
    still zu 0 (sonst fehlte ihre Zeile): dann DatenFehler, die Seite zeigt kein Formular. Nur auftraege_offen darf
    fehlen und gilt dann als 0."""
    roh = v.get("zahlen") if isinstance(v.get("zahlen"), dict) else {}
    zahlen = {f: z for f in ZAHLEN if (z := _anzahl(roh.get(f))) is not None}
    offen = _anzahl(roh.get("auftraege_offen", 0))
    sperren = {g: v.get(g) for g in ("verteiler", "laeuft")}
    if len(zahlen) != len(ZAHLEN) or offen is None or not all(isinstance(w, bool) for w in sperren.values()):
        raise daten.DatenFehler("nicht_erreichbar")
    return zahlen, offen, [g for g, w in sperren.items() if w]


async def loeschen_html(k: Kontext, marke_id: str, absage: str = "") -> str:
    """Bestaetigungsseite (?ansicht=alle&loeschen=<id>), nur lesend: was verschwindet, die Saetze zur Folge und, wenn
    die DB das Loeschen nicht ablehnen wuerde, das Formular mit dem Namensfeld. Unbekannte Kennung: ein Satz.
    absage: Satz nach einem falschen Namen, direkt ueber dem Formular (das Namensfeld ist immer leer)."""
    zurueck = f'<p><a href="{e(adresse())}">{e(k.t(TEXTE, "l_zurueck"))}</a></p>'
    v = None
    if marke_id:
        try:
            v = await run_in_threadpool(daten.marke_loeschen_vorschau, marke_id)
        except daten.DatenFehler as f:
            if f.art != "abgelehnt":                          # nicht lesbar: Fehlerseite, nie ein Formular
                raise
    if not isinstance(v, dict):
        return (f'<section class="marke-loeschen"><p class="fehler">{e(k.t(TEXTE, "f_marke_unbekannt"))}</p>'
                f'{zurueck}</section>')
    zahlen, offen, sperren = _vorschau_lesen(v)
    if einzige_aktive(await alle(k), marke_id):              # Liste nicht lesbar: DatenFehler, kein Formular
        sperren.insert(0, "letzte")
    name = str(v.get("name") or marke_id)
    punkte = [k.t(TEXTE, "l_" + f, n=zahlen[f]) for f in ZAHLEN if zahlen[f] > 0] + [k.t(TEXTE, "l_profil")]
    if offen:
        punkte.append(k.t(TEXTE, "l_auftraege_1") if offen == 1 else k.t(TEXTE, "l_auftraege_n", n=offen))
    teile = [f'<h2>{e(k.t(TEXTE, "l_titel", name=name))}</h2>']
    teile += [f'<p class="fehler">{e(k.t(TEXTE, "l_" + g))}</p>' for g in sperren]     # der Grund zuerst
    kopf = "l_wuerde_verschwinden" if sperren else "l_verschwindet"
    teile.append(f'<p>{e(k.t(TEXTE, kopf))}</p><ul class="loeschen-liste">'
                 + "".join(f"<li>{e(p)}</li>" for p in punkte) + "</ul>")
    if not sperren:                                           # gesperrt: nichts zu bereuen, kein Satz dazu
        teile.append(f'<p><strong>{e(k.t(TEXTE, "l_endgueltig"))}</strong></p>')
    # Dateien ohne Zuordnung gelten als Gemeinsam (api/medien_mandant.py): jede Marke sieht sie, Logos nicht
    teile.append(f'<p class="meta">{e(k.t(TEXTE, "l_dateien_gesperrt" if sperren else "l_dateien"))}</p>')
    if absage:
        teile.append(f'<p class="loeschen-absage">{e(absage)}</p>')
    if sperren:
        teile.append(zurueck)
    else:
        teile.append(f'<form method="post" action="{marke.SEITE}/loeschen" class="anlegen">{marke.csrf_feld()}'
                     f'<input type="hidden" name="id" value="{e(marke_id)}">'
                     f'<label><span>{e(k.t(TEXTE, "l_name", name=name))}</span> '
                     '<input type="text" name="name" autocomplete="off" spellcheck="false" required></label>'
                     f'<button type="submit" class="gefahr">{e(k.t(TEXTE, "l_los"))}</button>'
                     f'<a class="knopf leise" href="{e(adresse())}">{e(k.t(TEXTE, "l_doch_nicht"))}</a></form>')
    return f'<section class="marke-loeschen" id="marke-loeschen">{"".join(teile)}</section>'


def _zur_liste(s: str) -> tuple[str, str]:
    """Rueckweg einer Fehlerseite in diese Liste statt auf die Newsletter-Seite."""
    return adresse(), tx(s, "l_zurueck")


async def _nochmal_bestaetigen(request: Request, s: str, firma: str, mid: str, marken: list[dict]) -> Response:
    """Falscher oder leerer Name: dieselbe Bestaetigungsseite noch einmal, Status 422, der Satz direkt ueber dem
    Formular, das Namensfeld leer (nie das Getippte). Geloescht ist nichts. Die Seite baut sich wie der GET
    (?ansicht=alle&loeschen=<id>), damit Sprach- und Firmenwahl dorthin zurueckfuehren statt auf diesen POST-Weg."""
    scope = {**request.scope, "method": "GET", "path": request.scope["path"].removesuffix("/loeschen"),
             "query_string": urllib.parse.urlencode([("ansicht", ANSICHT), ("loeschen", mid)]).encode()}
    gelesen = await huelle.firma_und_firmen(request)          # Firmen fuer den Umschalter; bei fest nur die eine
    if isinstance(gelesen, Response):
        return gelesen
    wahl, firmen = gelesen
    k = Kontext(request=Request(scope), sprache=s, firma=firma, firmen=firmen, fest=wahl.fest)
    k.request.state.marken_alle = marken                      # eben frisch gelesen: kein zweiter Lesezugriff
    k.hinweis = k.t(TEXTE, "hinweis_fest" if k.fest else "hinweis")
    reiter, _ = await marke.reiter_html(k, ANSICHT)
    rumpf = reiter + await loeschen_html(k, mid, absage=tx(s, "f_name_falsch"))
    antwort = huelle.seite(k, "/marke", k.t(TEXTE, "titel"), rumpf)
    antwort.status_code = 422
    return antwort


async def loeschen(request: Request) -> Response:
    """Marke endgueltig loeschen: nur eine Marke aus der Liste, und nur wenn der getippte Name dem Namen gleicht, den
    der Server jetzt liest. Die Bestaetigung fuer die DB setzt daten.marke_loeschen selbst; jede Absage der DB ist
    eine Fehlerseite mit ihrem Grund, nie ein Erfolg. Ein falscher oder leerer Name zeigt die Bestaetigung noch
    einmal (422); jede andere Absage fuehrt zurueck in die Liste. Hier wird nichts geloggt (kein Markenname im Log)."""
    fehler, s, form, firma = await huelle.formular_mit_firma(request)
    if fehler is not None:
        return fehler
    mid, getippt = str(form.get("id") or ""), _name(form.get("name"))
    fest = huelle.fest(request)
    if fest and mid != firma:                                 # fremde Marke: fuer die Anfrage nicht vorhanden
        return huelle.nicht_vorhanden(s)
    try:
        marken = nur_eigene(await run_in_threadpool(daten.marken_alle), fest, firma) if mid else []
        eintrag = next((m for m in marken if m["id"] == mid), None)
        if eintrag is None:
            return huelle.abgelehnt(s, tx(s, "f_marke_unbekannt"), ziel=_zur_liste(s))
        if einzige_aktive(marken, mid):                       # frisch gelesen: auch wenn die Seite anderes zeigte
            return huelle.abgelehnt(s, tx(s, "l_letzte"), ziel=_zur_liste(s))
        soll = _name(eintrag.get("name"))
        if not soll or getippt != soll:
            return await _nochmal_bestaetigen(request, s, firma, mid, marken)
        await run_in_threadpool(daten.marke_loeschen, mid, marke.VON)
    except daten.DatenFehler as f:
        if f.art == "abgelehnt":                              # Absage der DB: ihr Grund, Rueckweg in die Liste
            return huelle.abgelehnt(s, huelle.t(s, "f_abgelehnt_text", grund=f.grund), ziel=_zur_liste(s))
        return huelle.daten_fehlerseite(s, f)
    antwort = RedirectResponse(adresse(geloescht=1), status_code=303)
    if not fest and huelle.cookie_firma(request) == mid:      # die gewaehlte Marke ist weg: Wahl neu wie ohne Cookie
        antwort.delete_cookie(huelle.COOKIE_FIRMA, path=PFAD, httponly=True, samesite="lax")
    return antwort
