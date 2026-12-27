"""Eigene Oberflaeche des Marketing-Space (Stufe A, 24.11.2026): lesende Seiten unter /oberflaeche/;
seit Stufe B (25.11.) schreibend: Entwuerfe (vorlagen.py, entwuerfe.py), Plan und Kampagnen (plan.py),
Markenprofil ueber den Assistenten (marke.py); Reels und Folgen abspielen (medien.py, Tag 4); Bilder zuordnen
und Collagen bearbeiten (entwuerfe.py, Tag 5); Reels und Folgen bestellen hinter dem Kosten-Schalter
(bestellen.py, Punkt 2); lange Videos in der Werkbank abnehmen (werkbank.py, Punkt 3); fertige Reels und
Folgen als Versandauftrag an Sales teilen (teilen.py, Punkt 5; gesendet wird erst nach der Freigabe in Sales);
Reels aus Videomaterial, Kurzfassungen und KI-Reels mit Bildpruefung bestellen (bestellen.py, F5).

Die App zeigt sie im Marketing-Reiter (MARKETING_UI_URL) und haengt den Schluessel aus der Umgebung
als Bearer an (bearerEnv). Die API prueft ihn gegen MARKETING_UI_KEY. Gesendet wird hier nichts:
was hinausgeht, gibt Sales in seinen Freigaben frei. Hilfe und Aufbau: huelle.py."""
from __future__ import annotations

import logging
import threading

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response

from spaces.marketing.api.oberflaeche import (assistent, bestellen, editor, entwuerfe, huelle, marke, medien, newsletter,
                                              plan, podcast, reels, teilen, vorlagen, werkbank, loeschen, werkbank_pruefen)
from spaces.marketing.api.oberflaeche import kampagne
from spaces.marketing.api.oberflaeche import marke_ansicht                              # Marke (08.12.)
from spaces.marketing.api.oberflaeche import marken_liste                               # Alle Marken (09.12.)
from spaces.marketing.api.oberflaeche import marke_unterlagen                           # Unterlagen (09.12.)
from spaces.marketing.api.oberflaeche import marke_video                                # Video-Setup (117, 16.12.)
from spaces.marketing.api.oberflaeche import marke_vorgaben                             # Video-Vorgaben (27.12.)
from spaces.marketing.api.oberflaeche import werkbank_abgabe
from spaces.marketing.api.oberflaeche import werkbank_karte                             # Karte "Vorgemerkt" (118)
from spaces.marketing.api.oberflaeche import merkzettel                                 # Merkzettel (Stufe 2)
from spaces.marketing.api.oberflaeche import daten
from spaces.zugang import einlass as _einlass

_log = logging.getLogger(__name__)

SEITEN = (("/newsletter", newsletter), ("/entwuerfe", entwuerfe), ("/editor", editor), ("/vorlagen", vorlagen), ("/plan", plan), ("/marke", marke), ("/reels", reels),
          ("/podcast", podcast), ("/werkbank", werkbank))
# Module mit eigenem Woerterbuch (der Sprachtest prueft jedes)
MODULE_MIT_TEXTEN = (huelle, assistent, bestellen, teilen, loeschen, kampagne, werkbank_pruefen) + tuple(m for _, m in SEITEN)
MODULE_MIT_TEXTEN += (marke_ansicht, marken_liste, marke_unterlagen)                    # Marke (08./09.12.)
MODULE_MIT_TEXTEN += (merkzettel,)                                                      # Merkzettel (Stufe 2)
MODULE_MIT_TEXTEN += (marke_video,)                                                     # Video-Setup (117)
MODULE_MIT_TEXTEN += (marke_vorgaben,)                                                  # Video-Vorgaben (27.12.)
MODULE_MIT_TEXTEN += (werkbank_karte,)                                                  # Karte "Vorgemerkt" (118)

router = APIRouter(prefix=huelle.PFAD, include_in_schema=False, dependencies=[Depends(huelle.zugang_vorab)])


async def _start() -> RedirectResponse:
    return RedirectResponse(f"{huelle.PFAD}/newsletter", status_code=303)


router.add_api_route("", _start, methods=["GET"])
router.add_api_route("/", _start, methods=["GET"])
router.add_api_route("/stil.css", huelle.stil, methods=["GET"])
router.add_api_route("/sprache", huelle.sprache_setzen, methods=["POST"])
router.add_api_route("/firma", huelle.firma_setzen, methods=["POST"])
# Navigation (30.11.): die Listen von Entwuerfen und Editor sind in der Newsletter-Seite aufgegangen
ZUR_NEWSLETTER_SEITE = ("/entwuerfe", "/editor")


async def _zur_newsletter_seite(request: Request) -> Response:
    fehler = huelle.zugang_fehler(request)
    return fehler or RedirectResponse(newsletter.SEITE, status_code=303)


for _pfad, _modul in SEITEN:
    if _pfad in ZUR_NEWSLETTER_SEITE:
        router.add_api_route(_pfad, _zur_newsletter_seite, methods=["GET"])
    else:
        router.add_api_route(_pfad, huelle.seiten_route(_pfad, _modul.bauen), methods=["GET"])
# Stufe B, Tag 1: Entwurf aus Vorlage anlegen und ansehen; die Vorschau im Rahmen traegt eine Signatur
router.add_api_route("/vorlagen/anlegen", vorlagen.anlegen, methods=["POST"])
router.add_api_route("/vorlagen/entwurf/{iid}", huelle.seiten_route("/vorlagen", vorlagen.entwurf_bauen),
                     methods=["GET"])
# Stufe B, Tag 2: Entwurf bearbeiten, speichern, einreichen, zurueckziehen (Einreichen versendet nichts)
router.add_api_route("/entwuerfe/{iid}", huelle.seiten_route("/entwuerfe", entwuerfe.editor_bauen), methods=["GET"])
router.add_api_route("/entwuerfe/{iid}/speichern", entwuerfe.speichern, methods=["POST"])
router.add_api_route("/entwuerfe/{iid}/einreichen", entwuerfe.einreichen, methods=["POST"])
router.add_api_route("/entwuerfe/{iid}/zurueckziehen", entwuerfe.zurueckziehen, methods=["POST"])
router.add_api_route("/vorschau/vorlage/{ref}", vorlagen.vorschau_vorlage, methods=["GET"])
router.add_api_route("/vorschau/entwurf/{ref}", vorlagen.vorschau_entwurf, methods=["GET"])
# Stufe B, Tag 3: Plan und Kampagnen planen, Markenprofil ueber den Assistenten bearbeiten (versendet nichts)
router.add_api_route("/plan/anlegen", plan.anlegen, methods=["POST"])
router.add_api_route("/plan/aendern", plan.aendern, methods=["POST"])
router.add_api_route("/plan/kampagne", plan.kampagne_anlegen, methods=["POST"])
router.add_api_route("/plan/kampagne/status", plan.kampagne_status, methods=["POST"])
# Kampagnenplan Stufe 1: Seite je Kampagne mit einem Ja (versendet und bestellt nichts); die feste Route oben zuerst
router.add_api_route("/plan/kampagne/{kid}", kampagne.seite_route, methods=["GET"])
router.add_api_route("/plan/kampagne/{kid}/entscheiden", kampagne.entscheiden, methods=["POST"])
router.add_api_route("/plan/kampagne/{kid}/aendern", kampagne.aendern, methods=["POST"])
router.add_api_route("/plan/kampagne/{kid}/beitrag", kampagne.beitrag, methods=["POST"])
router.add_api_route("/marke/bearbeiten", marke.bearbeiten, methods=["POST"])
router.add_api_route("/marke/vorschlag", marke.vorschlag, methods=["POST"])
router.add_api_route("/marke/neu", marke.neu, methods=["POST"])                       # M3
router.add_api_route("/marke/einrichten", marke.einrichten, methods=["POST"])         # Welle 1b: Marke des Einlasses
router.add_api_route("/marke/einrichtung/abschliessen", marke.einrichtung_abschliessen, methods=["POST"])
router.add_api_route("/marke/einrichtung/abbrechen", marke.einrichtung_abbrechen, methods=["POST"])
router.add_api_route("/marke/fortsetzen", marken_liste.fortsetzen, methods=["POST"])   # Alle Marken (09.12.)
router.add_api_route("/marke/loeschen", marken_liste.loeschen, methods=["POST"])       # Marke loeschen (Task 6)
router.add_api_route("/marke/unterlagen/hochladen", marke_unterlagen.hochladen, methods=["POST"])   # Unterlagen
router.add_api_route("/marke/unterlagen/text", marke_unterlagen.text, methods=["POST"])
router.add_api_route("/marke/unterlagen/entfernen", marke_unterlagen.entfernen, methods=["POST"])
router.add_api_route("/marke/unterlagen/lesen", marke_unterlagen.lesen, methods=["POST"])
router.add_api_route("/marke/unterlagen/zwecke", marke_unterlagen.zwecke, methods=["POST"])    # Kaestchen (10.12.)
router.add_api_route("/marke/unterlagen/stil_aktiv", marke_unterlagen.stil_aktiv, methods=["POST"])
router.add_api_route("/marke/unterlagen/stil_neu", marke_unterlagen.stil_neu, methods=["POST"])
# Video-Vorgaben der Marke (27.12.): Buendel und acht Felder, als Auftrag wie "Von Hand aendern"
router.add_api_route("/marke/vorgaben", marke_vorgaben.speichern, methods=["POST"])
# Video-Setup je Marke (117, 16.12.): Foliensatz, Figur, Stimme; eigene Figuren; Hoerprobe ueber signierte Adresse
router.add_api_route("/marke/video", marke_video.speichern, methods=["POST"])
router.add_api_route("/marke/video/figur", marke_video.figur_hochladen, methods=["POST"])
router.add_api_route("/marke/video/person", marke_video.person_hochladen, methods=["POST"])   # Person (121, 24.12.)
router.add_api_route("/marke/video/figur/freigabe", marke_video.figur_freigabe, methods=["POST"])
router.add_api_route("/marke/video/figur/loeschen", marke_video.figur_loeschen, methods=["POST"])
router.add_api_route("/marke/video/vorschlag", marke_video.vorschlag, methods=["POST"])
router.add_api_route("/marke/video/stimmprobe/{kennung}", marke_video.stimmprobe, methods=["GET"])
# Stufe B, Tag 4: Reels und Folgen abspielen (signierte Adressen, ohne Bearer, Range fuers Spulen)
router.add_api_route("/medien/{name}", medien.abrufen, methods=["GET"])
# Stufe B, Tag 5: Bilder der Firma im Editor (signierte Adressen wie bei den Medien)
router.add_api_route("/bild/{name}", medien.bild_abrufen, methods=["GET"])
# Stufe B, Tag 6: Assistent zum Entwurf, Feld-Newsletter umwandeln, neue Collage (versendet nichts)
router.add_api_route("/entwuerfe/neu-collage", entwuerfe.collage_anlegen, methods=["POST"])
router.add_api_route("/entwuerfe/{iid}/umwandeln", entwuerfe.umwandeln, methods=["POST"])
router.add_api_route("/entwuerfe/{iid}/assistent", assistent.senden, methods=["POST"])
router.add_api_route("/entwuerfe/{iid}/assistent/stopp", assistent.stoppen, methods=["POST"])
router.add_api_route("/entwuerfe/{iid}/assistent/rueckgaengig", assistent.rueckgaengig, methods=["POST"])
# Stufe B, Punkt 2: Reels und Folgen bestellen (nur mit MARKETING_BESTELLEN=an), abbrechen (immer)
router.add_api_route("/reels/bestellen", bestellen.reel_bestellen, methods=["POST"])
router.add_api_route("/reels/{aid}/nochmal", bestellen.reel_nochmal, methods=["POST"])
router.add_api_route("/reels/{aid}/abbrechen", bestellen.reel_abbrechen, methods=["POST"])
router.add_api_route("/podcast/bestellen", bestellen.folge_bestellen, methods=["POST"])
router.add_api_route("/podcast/{aid}/abbrechen", bestellen.folge_abbrechen, methods=["POST"])
# Stufe B, Punkt 3: Werkbank (seit dem Selbstlauf 10.12. ohne Kosten-Schalter)
# Lange Videos (08.12.): eine Pruefseite je Video; die alte Szenenseite leitet auf ihr Sprungziel um
router.add_api_route("/werkbank/pruefen.js", werkbank_pruefen.skript, methods=["GET"])     # vor {aid}
router.add_api_route("/werkbank/karte.js", werkbank_karte.skript, methods=["GET"])         # vor {aid}
router.add_api_route("/werkbank/{aid}", huelle.seiten_route("/werkbank", werkbank_pruefen.seite_bauen),
                     methods=["GET"])
router.add_api_route("/werkbank/{aid}/szene/{nr}", werkbank_pruefen.zur_szene, methods=["GET"])
router.add_api_route("/werkbank/{aid}/szene/{nr}/nochmal", werkbank.szene_nochmal, methods=["POST"])
# Nur Ton neu (15.12.): Text bleibt, Stimme und Clip entstehen neu
router.add_api_route("/werkbank/{aid}/szene/{nr}/ton-neu", werkbank.szene_ton_neu, methods=["POST"])
router.add_api_route("/werkbank/{aid}/szene/{nr}/aussprache", werkbank.szene_aussprache, methods=["POST"])
router.add_api_route("/werkbank/{aid}/szene/{nr}/aussprache-weg", werkbank.szene_aussprache_weg,
                    methods=["POST"])
router.add_api_route("/werkbank/{aid}/neu-bauen", werkbank.neu_bauen, methods=["POST"])
# Bild neu (Migration 120): ein Bild eines Reels aus seinem Motiv neu erzeugen; die eine Aenderung, die ein Reel hat
router.add_api_route("/werkbank/{aid}/motiv/{abschnitt}/{bild}/neu", werkbank.motiv_neu, methods=["POST"])
# Stimmwahl (Brief 9, Migration 116): ganzes Video und je Szene; spricht nichts
router.add_api_route("/werkbank/{aid}/stimme", werkbank.werk_stimme, methods=["POST"])
router.add_api_route("/werkbank/{aid}/szene/{nr}/stimme", werkbank.szene_stimme, methods=["POST"])
# Selbstlauf (10.12.): Wuensche speichern, Verbessern, Ganz neu ab Gliederung, Fertig an Sales
router.add_api_route("/werkbank/{aid}/wuensche", werkbank_abgabe.wuensche, methods=["POST"])
router.add_api_route("/werkbank/{aid}/verbessern", werkbank_abgabe.verbessern, methods=["POST"])
router.add_api_route("/werkbank/{aid}/ganz-neu", werkbank_abgabe.ganz_neu, methods=["POST"])
router.add_api_route("/werkbank/{aid}/an-sales", werkbank_abgabe.an_sales, methods=["POST"])
# Karte "Vorgemerkt" (22.12.): was der Chat vorgemerkt hat, und das Ja des Betreibers dazu
router.add_api_route("/werkbank/{aid}/karte.json", werkbank_karte.stand, methods=["GET"])
router.add_api_route("/werkbank/{aid}/karte/ja", werkbank_karte.ja, methods=["POST"])
# Stufe C, Punkt 5: Teilen als Versandauftrag an Sales (nur mit MARKETING_BESTELLEN=an; versendet nichts)
router.add_api_route("/reels/{aid}/teilen", teilen.reel_teilen, methods=["POST"])
router.add_api_route("/podcast/{aid}/teilen", teilen.folge_teilen, methods=["POST"])
# F5: KI-Bilder eines Reels pruefen (neu erzeugen, freigeben; beides hinter dem Kosten-Schalter)
router.add_api_route("/reels/{aid}/ki/{bild}/neu", bestellen.reel_ki_neu, methods=["POST"])
router.add_api_route("/reels/{aid}/ki/freigeben", bestellen.reel_ki_freigeben, methods=["POST"])
# Loeschen (105): Reels und Folgen endgueltig loeschen, einzeln und alle fehlgeschlagenen (kostet nichts)
router.add_api_route("/reels/aufraeumen", loeschen.reels_aufraeumen, methods=["POST"])
router.add_api_route("/reels/{aid}/loeschen", loeschen.reel_loeschen, methods=["POST"])
router.add_api_route("/podcast/aufraeumen", loeschen.folgen_aufraeumen, methods=["POST"])
router.add_api_route("/podcast/{aid}/loeschen", loeschen.folge_loeschen, methods=["POST"])
# Projektleiter Stufe 2: Merkzettel je Firma (Vorschlaege annehmen oder verwerfen, Eintraege pflegen; versendet nichts)
router.add_api_route("/merkzettel", huelle.seiten_route(merkzettel.AKTIV, merkzettel.bauen), methods=["GET"])
router.add_api_route("/merkzettel/{aktion}", merkzettel.aktion, methods=["POST"])

# M1: Newsletter-Editor aus Sales (einzige Seite mit Skript, CSP nur dort; versendet nichts)
for _pfad, _funktion, _methode in editor.ROUTEN:
    router.add_api_route(f"/editor{_pfad}", _funktion, methods=[_methode])

# M2: Chat-Leiste mit <vm-chat> (Skript nur auf Seiten mit Leiste; versendet nichts)
# Gemeinsamer Chat (08.12.): eine Leiste je Seite mit Firma, ein Verlauf je Firma; die alten Faeden leiten weiter
router.add_api_route("/chat.json", assistent.stand, methods=["GET"])
router.add_api_route("/chat", assistent.senden_leiste, methods=["POST"])
router.add_api_route("/chat/stoppen", assistent.stoppen_leiste, methods=["POST"])    # Stufe 2; vor /chat/{faden}
router.add_api_route("/chat/{faden}.json", assistent.leiste_stand, methods=["GET"])   # vor {datei}
router.add_api_route("/chat/{datei}", assistent.skript, methods=["GET"])
router.add_api_route("/chat/{faden}", assistent.leiste_senden, methods=["POST"])

# Endpunkte, die den Zugang nie pruefen (keiner ruft zugang_fehler, _formular, formular_mit_firma, _zugang, _csrf
# oder zugang_pruefen): das Stylesheet, die Weiterleitung und die signierten Adressen (die Signatur ist dort die
# Berechtigung). Fuer sie fragt zugang_vorab den Zugangsdienst nicht.
OHNE_PRUEFUNG = frozenset({huelle.stil, _start, medien.abrufen, medien.bild_abrufen, vorlagen.vorschau_vorlage,
                           vorlagen.vorschau_entwurf, editor.vorschau_bild, editor.vorschau_bild_marke,
                           marke_video.stimmprobe})
huelle.vorab_auslassen(OHNE_PRUEFUNG)


# --- Beim Start von marketing-api (Welle 1b): Marken, die keine Organisation werden koennen ----------------------
# Der Hook haengt am Router; server.py bindet ihn ein und uebernimmt damit den Start. FastAPI ruft einen Router-Hook
# ueber include_router zweimal auf (on_startup und zusammengefuehrte lifespan): darum startet die Pruefung je Prozess
# hoechstens einmal.

def mandanten_warnungen(mandanten: list) -> list[str]:
    """Je Zeile aus marketing.mandanten, deren id kein Kurzname einer Marke ist (^[a-z][a-z0-9]{1,30}$,
    einlass.marke_kurzname_ok), eine Warnzeile: solche Marken (etwa mit _) koennen keine Organisation werden, der
    Einlass liesse sie nie als Marke der Anfrage zu. Nur lesen, nie ein Abbruch."""
    return [f"Marke {m['id']} kann keine Organisation werden" for m in mandanten
            if isinstance(m, dict) and isinstance(m.get("id"), str) and not _einlass.marke_kurzname_ok(m["id"])]


def marken_kurznamen_pruefen() -> None:
    """Liest die Marken (daten.firmen ueber den Pult-Schluessel) und schreibt je mandanten_warnungen eine Warnung.
    Jeder Fehler (Datenbank weg, Schluessel fehlt) ist nur eine Zeile im Log: der Start geht immer weiter."""
    try:
        for zeile in mandanten_warnungen(daten.firmen()):
            _log.warning("%s", zeile)
    except Exception as f:  # noqa: BLE001 - beim Start nie ein Abbruch
        _log.warning("Kurznamen der Marken beim Start nicht prüfbar (%s), es geht weiter", type(f).__name__)


_start_geprueft = threading.Event()


def _beim_start() -> None:
    """Im Hintergrund: eine langsame Datenbank haelt den Start nicht auf."""
    if _start_geprueft.is_set():
        return
    _start_geprueft.set()
    threading.Thread(target=marken_kurznamen_pruefen, name="marken-kurznamen", daemon=True).start()


router.add_event_handler("startup", _beim_start)
