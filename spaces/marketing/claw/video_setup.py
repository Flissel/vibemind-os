"""Werte einer Marke am PC (Video-Setup je Marke, Plan 2026-12-16, Aufgabe 6).

Die Marketing-API liefert je Marke ein Setup (video_setup_lesen aus 117: foliensatz, figur, ohne_figur, stimme,
bild_ordner, code_ordner, skills, hinweise, figuren_gesperrt); am Werk steht es unter werk["setup"], ohne Werk holt
es `holen`. `werte` macht daraus feste Werte fuer ein Video, `stimme_fuer` die Stimme einer Szene. Ohne Setup (117
fehlt in der Datenbank, die API liefert {"setup": null}) gilt genau das Verhalten von heute: Rahmen und Figur aus Auftrag und Umgebung des Startskripts, alle
Ordner.

Ein Setup, das sich nicht lesen liess, ist das Zeichen {"nicht_lesbar": True} (api/video_setup.fuer_arbeit, `holen`).
`werte` schliesst dann: keine Ordner, keine Figur, keine Stimme aus dem Setup, Hinweis setup_nicht_lesbar. Traegt
`hinweise` setup_nicht_lesbar, laesst der Aufrufer das Werk warten.

Reihenfolge fuer Rahmen und Figur: Auftrag vor Marke vor Vorgabe des Rechners (WERKBANK_ERKLAER, WERKBANK_FIGUR,
sonst tux). Ein Auftrag schaltet den Rahmen nur ein. Eine Figur aus dem Auftrag gilt nur, wenn sie die Figur des
Setups ist oder tux und das Setup keine Figur ausschliesst. Die Datenbank prueft Besitz und Freigabe; was die Marke
nicht mehr nutzen darf, kommt als null mit Hinweis (dann ohne Figur). tux aus dem Auftrag und die Vorgabe des Rechners
gelten nur, wenn sie nicht in figuren_gesperrt stehen (Figuren des Hauses, die die Marke nicht nutzen darf); eine
Figur, die die Datenbank nicht kennt, steht dort nie. Fehlt das Feld oder hat es eine falsche Form, gelten beide
nicht. Ordner: nur die zugeteilten Namen, leer heisst keine.

Figur aus der Ablage (hochgeladen, Zwischenspeicher video_figuren): Ablage und Fassung gehen nur an
video_slides.figur_dateien, wenn `figur_ablage` sie liefert (Quelle ablage, Fassung nach dem Muster, in diesem Lauf
vollstaendig geholter und geprueft abgelegter Satz genau dieser Fassung). Sonst wird figur_dateien ohne beides gerufen
und liefert allein das Repository, nie eine andere Fassung derselben Kennung (eine Kennung kann nach dem Loeschen einer
anderen Marke gehoeren).

Fuer den Anschluss:
- Die vier Aufrufer von video_slides.figur_dateien (drei in claw/video_slides.py: Erklaer-Rahmen, grosse Figur,
  Bewegung; einer in workers/video_rendern.py) reichen das Ergebnis von `figur_ablage` weiter, je Werk einmal geholt.
- Figur am Clip: marketing.video_clip_figur_setzen direkt nach video_szene_clip_setzen, ueber die Route /clip-figur
  (`clip_figur_melden`); der Werkbank-Arbeiter meldet sie gleich nach dem Clip (die Figur des Rahmens, wenn der Clip
  sie zeigt, sonst null). Scheitert die Meldung, bleibt die Szene fertig.
- Stimmen des Kontos (konto:<kennung>) nur auf dem direkten Weg (siehe `stimme_fuer`); der direkte Weg ruft
  `stimme_fuer` mit standard_ersatz=True.
- setup_nicht_lesbar in `hinweise` heisst: das Werk wartet.
- Die API mit der Route wird vor dem PC ausgerollt: `holen` schliesst auch bei Status 404, ein 404 heisst warten.

Aufrufe der API: Arbeiter-Routen unter /api/marke/arbeiter/video-setup, Kopf X-Bild-Key wie werkbank_api. Kein Aufruf
wirft; ein Fehler gibt False, None oder (bei `holen`) das Zeichen nicht_lesbar und eine Logzeile ohne Schluessel und
ohne Inhalte. Das Oeffnen ist austauschbar (`oeffnen`), damit kein Test eine Verbindung oeffnet."""
from __future__ import annotations

import json
import logging
import os
import re
import ssl
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass

from pathlib import Path

from spaces.marketing.claw import video_figuren, video_foliensatz

log = logging.getLogger("video_setup")

# Pfade der Arbeiter-Routen an EINER Stelle (sie koennen umziehen); Aufrufer benutzen nur die Funktionen
PRAEFIX = "/api/marke/arbeiter/video-setup"
PFAD_MARKE = PRAEFIX + "/marke/{mandant}"
PFAD_KONTO_STIMMEN = PRAEFIX + "/konto-stimmen"
PFAD_ORDNER = PRAEFIX + "/ordner"
PFAD_FOLIENSAETZE = PRAEFIX + "/foliensaetze"
PFAD_FIGUR_VORSCHLAG = PRAEFIX + "/figur-vorschlag"
PFAD_FIGUR_BILD = PRAEFIX + "/figuren/{kennung}/{bild}"
PFAD_FIGUR_CLIP = PRAEFIX + "/figuren/{kennung}/clip"
PFAD_PERSONEN = PRAEFIX + "/personen"
PFAD_CLIP_FIGUR = PRAEFIX + "/clip-figur"

ZEIT_S = 60                              # wie WerkbankApi._senden
ANTWORT_MAX = 1024 * 1024                # JSON-Antwort; das Setup ist klein
FIGUR_BYTES_MAX = 4 * 1024 * 1024        # wie api/video_setup.FIGUR_BYTES_MAX
CLIP_BYTES_MAX = 48 * 1024 * 1024        # wie api/video_setup.PERSON_BYTES_MAX
CLIP_ZEIT_S = 300                        # ein Clip ist bis zu 48 MB gross
FIGUR_BILDER = ("zu", "halb", "offen")
FIGUR_ARTEN = ("mundbilder", "person")   # wie 121 (video_figuren.art); die erste ist die Vorgabe
AUSSCHNITTE = ("anfang", "mitte", "ende")
AUSSCHNITT_VORGABE = "mitte"
SCHILD_VORGABE = "KI-Figur"
FIGUR_VORGABE = "tux"
FIGUR_NICHT_MEHR_ERLAUBT = "figur_nicht_mehr_erlaubt"
SETUP_NICHT_LESBAR = "setup_nicht_lesbar"
NICHT_LESBAR = {"nicht_lesbar": True}    # Zeichen wie api/video_setup.NICHT_LESBAR; `holen` gibt eine Kopie

# Muster wie 117 und api/video_setup: Kennung einer Figur und Name eines Ordners, Skill, Marke (medienablage.firma_ok),
# Stimme (video_stimme.STIMME_NAME, Migration 116), Stimme des Kontos konto:<kennung>
KENNUNG_MUSTER = re.compile(r"[a-z0-9_]{1,30}")
SKILL_MUSTER = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
MANDANT_MUSTER = re.compile(r"[a-z][a-z0-9_-]{0,40}")
STIMME_MUSTER = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
KONTO_MUSTER = re.compile(r"[A-Za-z0-9]{8,64}")
KONTO_PRAEFIX = "konto:"


@dataclass(frozen=True)
class Werte:
    """Feste Werte einer Marke fuer ein Video. foliensatz "" = keiner gewaehlt (foliensatz_art "vorgabe"). figur None
    = ohne Figur (dann figur_name, schild, nennung, figur_fassung, figur_quelle, figur_art, figur_ausschnitt leer).
    schild "" = kein Schild. figur_art "mundbilder" oder "person", figur_ausschnitt "anfang", "mitte" oder "ende";
    jeder andere gelieferte Wert und jede Figur ohne Eintrag im Setup gilt als "mundbilder" bzw. "mitte".
    stimme: die Stimme im Setup (None = keine). bild_ordner/code_ordner None = alle wie heute (ohne Setup), eine
    Menge = nur diese Namen, leer = keine."""
    foliensatz: str
    foliensatz_art: str
    rahmen: bool
    figur: str | None
    figur_name: str
    schild: str
    nennung: str
    figur_fassung: str
    figur_quelle: str
    figur_art: str
    figur_ausschnitt: str
    stimme: str | None
    bild_ordner: frozenset[str] | None
    code_ordner: frozenset[str] | None
    skills: dict
    hinweise: tuple[str, ...]


def _text(wert) -> str:
    return wert if isinstance(wert, str) else ""


def _menge(wert) -> frozenset[str]:
    """Ordner-Namen nach dem Muster; jede andere Form heisst keine (nie alle)."""
    if not isinstance(wert, list):
        return frozenset()
    return frozenset(n for n in wert if isinstance(n, str) and KENNUNG_MUSTER.fullmatch(n))


def _foliensatz(wert) -> str:
    if isinstance(wert, str) and (wert in video_foliensatz.HAUS or SKILL_MUSTER.fullmatch(wert)):
        return wert
    return ""


def _figur_werte(figur: str | None, eintrag: dict | None) -> dict:
    """figur_name, schild, nennung, figur_fassung, figur_quelle, figur_art, figur_ausschnitt: aus dem Eintrag des
    Setups, sonst wie heute (eine Bildfigur, Ausschnitt mitte)."""
    if figur is None:
        return {"figur_name": "", "schild": "", "nennung": "", "figur_fassung": "", "figur_quelle": "",
                "figur_art": "", "figur_ausschnitt": ""}
    if eintrag is not None and eintrag.get("kennung") == figur:
        schild, art, ausschnitt = eintrag.get("schild"), eintrag.get("art"), eintrag.get("ausschnitt")
        return {"figur_name": _text(eintrag.get("name")).strip() or figur.capitalize(),
                "schild": schild if isinstance(schild, str) else SCHILD_VORGABE,
                "nennung": _text(eintrag.get("nennung")), "figur_fassung": _text(eintrag.get("fassung")),
                "figur_quelle": _text(eintrag.get("quelle")),
                "figur_art": art if art in FIGUR_ARTEN else FIGUR_ARTEN[0],
                "figur_ausschnitt": ausschnitt if ausschnitt in AUSSCHNITTE else AUSSCHNITT_VORGABE}
    return {"figur_name": figur.capitalize(), "schild": SCHILD_VORGABE, "nennung": "", "figur_fassung": "",
            "figur_quelle": "haus", "figur_art": FIGUR_ARTEN[0], "figur_ausschnitt": AUSSCHNITT_VORGABE}


def _gesperrt(setup: dict) -> frozenset[str] | None:
    """figuren_gesperrt als Menge; None = unbekannt (Feld fehlt oder falsche Form), dann gilt keine davon als frei."""
    roh = setup.get("figuren_gesperrt")
    if not isinstance(roh, list):
        return None
    return frozenset(k.strip().lower() for k in roh if isinstance(k, str))


def werte(werk: dict, umgebung: Mapping[str, str] | None = None) -> Werte:
    """Werte des Werks. umgebung: die Umgebung des Rechners (None = os.environ); gelesen werden WERKBANK_ERKLAER und
    WERKBANK_FIGUR. Ohne werk["setup"] (kein Objekt) wie heute; ein nicht lesbares Setup schliesst (Hinweis
    setup_nicht_lesbar), siehe Modulkopf."""
    env = os.environ if umgebung is None else umgebung
    werk = werk if isinstance(werk, dict) else {}          # kaputtes Werk: wie ein leeres
    eingabe = werk.get("eingabe") if isinstance(werk.get("eingabe"), dict) else {}
    stil = eingabe.get("stil") == "erklaer"
    vorgabe_rahmen = str(env.get("WERKBANK_ERKLAER", "")).strip() == "1"
    setup = werk.get("setup")
    if not isinstance(setup, dict):
        # wie werkbank_arbeiter.erklaer_an und erklaer_rahmen
        figur = str(eingabe.get("figur") or env.get("WERKBANK_FIGUR", "") or FIGUR_VORGABE).strip().lower()
        return Werte(foliensatz="", foliensatz_art="vorgabe", rahmen=stil or vorgabe_rahmen, figur=figur,
                     **_figur_werte(figur, None), stimme=None, bild_ordner=None, code_ordner=None, skills={},
                     hinweise=())
    if setup.get("nicht_lesbar") is True:
        # nicht lesbar ist kein leeres Setup: nichts oeffnen, das Werk wartet
        return Werte(foliensatz="", foliensatz_art=video_foliensatz.art(None),
                     rahmen=stil or video_foliensatz.rahmen_an(None, vorgabe_rahmen), figur=None,
                     **_figur_werte(None, None), stimme=None, bild_ordner=frozenset(), code_ordner=frozenset(),
                     skills={}, hinweise=(SETUP_NICHT_LESBAR,))

    roh_hinweise = setup.get("hinweise") if isinstance(setup.get("hinweise"), list) else []
    hinweise = tuple(h for h in roh_hinweise if isinstance(h, str))        # auch unbekannte, unveraendert
    foliensatz = _foliensatz(setup.get("foliensatz"))
    eintrag = setup.get("figur") if isinstance(setup.get("figur"), dict) else None
    gewaehlt = _text(eintrag.get("kennung")) if eintrag is not None else ""
    if not KENNUNG_MUSTER.fullmatch(gewaehlt):
        eintrag, gewaehlt = None, ""
    auftrag = str(eingabe.get("figur") or "").strip().lower()
    vorgabe_figur = str(env.get("WERKBANK_FIGUR", "") or FIGUR_VORGABE).strip().lower() or None
    gesperrt = _gesperrt(setup)

    def frei(kennung: str) -> bool:
        return gesperrt is not None and kennung not in gesperrt

    figur: str | None
    if setup.get("ohne_figur") is True:
        figur = None
    elif auftrag and (auftrag == gewaehlt or (auftrag == FIGUR_VORGABE and frei(auftrag))):
        figur = auftrag
    elif gewaehlt:
        figur = gewaehlt
    elif FIGUR_NICHT_MEHR_ERLAUBT in hinweise:
        # die gewaehlte Figur darf die Marke nicht mehr nutzen: das Video laeuft ohne Figur (wie Seite und 117)
        figur = None
    else:
        figur = vorgabe_figur if vorgabe_figur and frei(vorgabe_figur) else None
    skills = setup.get("skills") if isinstance(setup.get("skills"), dict) else {}
    stimme = setup.get("stimme")
    return Werte(foliensatz=foliensatz, foliensatz_art=video_foliensatz.art(foliensatz or None),
                 rahmen=stil or video_foliensatz.rahmen_an(foliensatz or None, vorgabe_rahmen), figur=figur,
                 **_figur_werte(figur, eintrag), stimme=stimme if isinstance(stimme, str) and stimme else None,
                 bild_ordner=_menge(setup.get("bild_ordner")), code_ordner=_menge(setup.get("code_ordner")),
                 skills={k: v for k, v in skills.items() if isinstance(k, str) and isinstance(v, str)},
                 hinweise=hinweise)


# --- Stimme -------------------------------------------------------------------------------------------------------

def _bekannt(wahl: str, namen: frozenset[str] | None, konto: frozenset[str] | None) -> bool:
    if wahl.startswith(KONTO_PRAEFIX):
        kennung = wahl[len(KONTO_PRAEFIX):]
        return KONTO_MUSTER.fullmatch(kennung) is not None and konto is not None and kennung in konto
    return STIMME_MUSTER.fullmatch(wahl) is not None and namen is not None and wahl in namen


def stimme_fuer(werk: dict, szene: dict, namen: frozenset[str] | None, konto: frozenset[str] | None, *,
                standard_ersatz: bool = False) -> tuple[str, bool]:
    """(Stimme, wartet). Reihenfolge: Wahl der Szene, Wahl am Werk, Stimme im Setup, Stimme im Markenprofil
    (werk["stimme"]), "standard". Die ersten drei sind ausdrueckliche Wahlen: hier nicht eingetragen, nicht
    feststellbar (namen bzw. konto None) oder ungueltig -> sie wartet und spricht nie still mit einer anderen.
    konto:<kennung> ist bekannt, wenn die Kennung in `konto` steht. Die Markenstimme wartet nie; mit standard_ersatz
    wird eine hier nicht eingetragene als "standard" gemeldet.
    werkbank_arbeiter.stimme_bestimmen ruft diese Funktion. Pflichten des Aufrufers: Der direkte Weg
    (video_stimme.Stimmen.standard_ersatz) MUSS standard_ersatz=True uebergeben, sonst weicht die Markenstimme vom
    bisherigen Verhalten ab.
    Stimmen des Kontos spricht nur der direkte Weg. Auf dem Weg ueber den Sprech-Dienst (/satz, kennt nur Stimmnamen)
    uebergibt der Aufrufer eine leere Menge fuer `konto`; dann gilt eine Wahl konto:<kennung> als unbekannt und die
    Szene wartet."""
    setup = werk.get("setup") if isinstance(werk.get("setup"), dict) else {}
    if setup.get("nicht_lesbar") is True:
        setup = {}                          # keine Stimme aus einem Setup, das sich nicht lesen liess
    for wahl in (szene.get("stimme_wahl"), werk.get("stimme_wahl"), setup.get("stimme")):
        if isinstance(wahl, str) and wahl:
            return wahl, not _bekannt(wahl, namen, konto)
    marke = str(werk.get("stimme") or "standard")
    if standard_ersatz and namen is not None and marke not in namen:
        return "standard", False
    return marke, False


# --- Figur aus der Ablage -----------------------------------------------------------------------------------------

def figur_ablage(w: Werte, holen) -> tuple[Path, str] | None:
    """(Ablage, Fassung) fuer video_slides.figur_dateien(w.figur, ablage, fassung), oder None: dann figur_dateien
    ohne beides rufen (allein das Repository). Nur wenn die Figur aus der Ablage kommt (figur_quelle "ablage"), die
    Fassung dem Muster genuegt und video_figuren.dateien in DIESEM Aufruf einen vollstaendigen, gegen die Fassung
    geprueften Satz geliefert hat. holen(kennung, bild) -> bytes, etwa
    lambda k, b: figur_bild_holen(api, schluessel, k, b). Wirft nie."""
    if (w.figur is None or w.figur_quelle != "ablage"
            or not video_figuren.FASSUNG_MUSTER.fullmatch(w.figur_fassung or "")):
        return None
    bilder = video_figuren.dateien(w.figur, w.figur_fassung, holen)
    if set(bilder) != set(video_figuren.BILDER):
        return None
    # die Ablage, in der dateien den Satz eben abgelegt hat: <ablage>/<kennung>/<fassung>/<bild>.png
    return bilder["zu"].parent.parent.parent, w.figur_fassung


# --- Aufrufe der API ----------------------------------------------------------------------------------------------

def _tls() -> ssl.SSLContext:
    """Wie bild_worker.tls_kontext (dort begruendet): das certifi-Buendel, wenn es da ist."""
    try:
        import certifi
    except ImportError:
        return ssl.create_default_context()
    return ssl.create_default_context(cafile=certifi.where())


def _urlopen(req, timeout):
    return urllib.request.urlopen(req, timeout=timeout, context=_tls())


def _antwort(api: str, schluessel: str, methode: str, pfad: str, daten: dict | None, oeffnen,
             grenze: int = ANTWORT_MAX, zeit: int = ZEIT_S) -> tuple[int | None, bytes | None]:
    """(Status, Rumpf): der Rumpf nur bei Status 200 (hoechstens `grenze` Bytes), sonst None; Status None ohne
    Antwort (Netz, Zeitlimit von `zeit` Sekunden). Wirft nie; die Logzeile nennt nur Pfad-Art und Fehlerklasse bzw.
    Status (nie Schluessel, Adresse oder Inhalte)."""
    was = pfad[len(PRAEFIX) + 1:].split("/")[0]       # marke, ordner, figuren ...: nie Marke oder Kennung
    try:
        koerper = json.dumps(daten, ensure_ascii=False).encode("utf-8") if daten is not None else None
        req = urllib.request.Request(str(api).rstrip("/") + pfad, data=koerper, method=methode,
                                     headers={"Content-Type": "application/json"})
        req.add_unredirected_header("X-Bild-Key", str(schluessel or "").strip())
        with (oeffnen or _urlopen)(req, timeout=zeit) as antwort:
            status = getattr(antwort, "status", None)
            if status != 200:
                log.warning("Video-Setup: %s abgelehnt (Status %s)", was, status)
                return (status if isinstance(status, int) else None), None
            roh = antwort.read(grenze + 1)
    except urllib.error.HTTPError as e:
        log.warning("Video-Setup: %s abgelehnt (Status %s)", was, e.code)
        return (e.code if isinstance(e.code, int) else None), None
    except Exception as e:  # noqa: BLE001 - kein Aufruf wirft (Netz, Zeitlimit, kaputte Antwort, fremdes oeffnen)
        log.warning("Video-Setup: %s gescheitert (%s)", was, type(e).__name__)
        return None, None
    if not isinstance(roh, bytes) or len(roh) > grenze:
        log.warning("Video-Setup: %s mit zu grosser oder falscher Antwort", was)
        return 200, None
    return 200, roh


def _anfrage(api: str, schluessel: str, methode: str, pfad: str, daten: dict | None, oeffnen,
             grenze: int = ANTWORT_MAX) -> bytes | None:
    """Rumpf der Antwort mit Status 200 (hoechstens `grenze` Bytes), sonst None. Wirft nie (siehe _antwort)."""
    return _antwort(api, schluessel, methode, pfad, daten, oeffnen, grenze)[1]


def _json(roh: bytes | None) -> dict | None:
    if roh is None:
        return None
    try:
        daten = json.loads(roh or b"{}")
    except ValueError:
        log.warning("Video-Setup: Antwort ist kein JSON")
        return None
    return daten if isinstance(daten, dict) else None


def _gemeldet(api: str, schluessel: str, pfad: str, daten: dict, oeffnen) -> bool:
    antwort = _json(_anfrage(api, schluessel, "POST", pfad, daten, oeffnen))
    return antwort is not None and antwort.get("ok") is True


def holen(api: str, schluessel: str, mandant: str, oeffnen=None) -> dict | None:
    """Setup einer Marke ohne Werk (Hermes-Weg): der Inhalt von {"setup": ...}. None (kein Setup, wie heute) nur bei
    Status 200 mit {"setup": null} (117 fehlt). Jeder andere Fall gibt das Zeichen {"nicht_lesbar": True}, auch Status
    404 (ein fremder Dienst, ein Proxy oder eine falsche Basisadresse antworten ebenso), anderer Status, Netz,
    kaputte Antwort und eine Kennung, die nicht dem Muster der Marken genuegt: `werte` schliesst damit, das Werk
    wartet."""
    if not isinstance(mandant, str) or not MANDANT_MUSTER.fullmatch(mandant):
        log.warning("Video-Setup: ungueltige Kennung einer Marke, nichts geholt")
        return dict(NICHT_LESBAR)
    antwort = _json(_anfrage(api, schluessel, "GET", PFAD_MARKE.format(mandant=mandant), None, oeffnen))
    if antwort is not None and "setup" in antwort:
        setup = antwort["setup"]
        if setup is None:
            return None
        if isinstance(setup, dict):
            return setup
    log.warning("Video-Setup: Setup nicht lesbar, das Werk wartet")
    return dict(NICHT_LESBAR)


def foliensaetze_melden(api: str, schluessel: str, saetze: list[dict], oeffnen=None) -> bool:
    """Die freigegebenen Skills, die als Foliensatz taugen: je {name, format, fuehrt_zu, mandant}, durchgereicht wie
    sie kommen (ein fehlendes mandant lehnt die API ab -> False). Die Meldung ersetzt die ganze Liste."""
    return _gemeldet(api, schluessel, PFAD_FOLIENSAETZE, {"saetze": saetze}, oeffnen)


def ordner_melden(api: str, schluessel: str, bild: list[str], code: list[str], oeffnen=None) -> bool:
    """Die Namen der Bild- und Code-Ordner dieses Rechners (video_bild.namen, video_code.namen), nie Pfade."""
    return _gemeldet(api, schluessel, PFAD_ORDNER, {"bild": bild, "code": code}, oeffnen)


def clip_figur_melden(api: str, schluessel: str, szene: str, variante: int, figur: str | None, oeffnen=None) -> bool:
    """Mit welcher Figur der Clip der Szene in dieser Variante gebaut wurde (None: ohne Figur), direkt nach der
    Meldung des Clips; die API setzt es mit video_clip_figur_setzen. True, wenn es gesetzt wurde."""
    return _gemeldet(api, schluessel, PFAD_CLIP_FIGUR, {"szene": szene, "variante": variante, "figur": figur}, oeffnen)


def konto_stimmen_melden(api: str, schluessel: str, stimmen: list[dict], oeffnen=None) -> bool:
    """Die Stimmen des Kontos: je {kennung, name, art, sprache, probe}."""
    return _gemeldet(api, schluessel, PFAD_KONTO_STIMMEN, {"stimmen": stimmen}, oeffnen)


def figur_vorschlagen(api: str, schluessel: str, mandant: str, beschreibung: str, wozu: str, preis_hinweis: str,
                      oeffnen=None) -> bool:
    """Vorschlag des Agenten fuer eine Figur der Marke; bestellt nichts. True, wenn die API ihn angelegt hat."""
    antwort = _json(_anfrage(api, schluessel, "POST", PFAD_FIGUR_VORSCHLAG,
                             {"mandant": mandant, "beschreibung": beschreibung, "wozu": wozu,
                              "preis_hinweis": preis_hinweis}, oeffnen))
    vid = antwort.get("id") if antwort is not None else None
    return isinstance(vid, str) and bool(vid)


def figur_bild_holen(api: str, schluessel: str, kennung: str, bild: str, oeffnen=None) -> bytes | None:
    """Ein Bild (zu, halb, offen) einer hochgeladenen Figur, fuer video_figuren.dateien. Kennung und Bild gehen erst
    nach der Pruefung in die Adresse; ohne Status 200, leer oder groesser als 4 MB: None."""
    if not isinstance(kennung, str) or not KENNUNG_MUSTER.fullmatch(kennung) or bild not in FIGUR_BILDER:
        log.warning("Video-Setup: ungueltige Figur oder ungueltiges Bild, nichts geholt")
        return None
    roh = _anfrage(api, schluessel, "GET", PFAD_FIGUR_BILD.format(kennung=kennung, bild=bild), None, oeffnen,
                   grenze=FIGUR_BYTES_MAX)
    return roh or None


def figur_clip_holen(api: str, schluessel: str, kennung: str, oeffnen=None) -> bytes | None:
    """Der Clip einer hochgeladenen Person, fuer video_figuren.person_dateien (das prueft ftyp und Fassung). Die
    Kennung geht erst nach der Pruefung in die Adresse; ohne Status 200, leer oder groesser als CLIP_BYTES_MAX: None.
    Zeitlimit CLIP_ZEIT_S. Wirft nie."""
    if not isinstance(kennung, str) or not KENNUNG_MUSTER.fullmatch(kennung):
        log.warning("Video-Setup: ungueltige Figur, kein Clip geholt")
        return None
    roh = _antwort(api, schluessel, "GET", PFAD_FIGUR_CLIP.format(kennung=kennung), None, oeffnen,
                   grenze=CLIP_BYTES_MAX, zeit=CLIP_ZEIT_S)[1]
    if not roh:
        log.warning("Video-Setup: kein Clip geholt")
        return None
    return roh


def _person(eintrag) -> tuple[str, str] | None:
    if not isinstance(eintrag, dict):
        return None
    kennung, fassung = eintrag.get("kennung"), eintrag.get("fassung")
    if (isinstance(kennung, str) and KENNUNG_MUSTER.fullmatch(kennung)
            and isinstance(fassung, str) and video_figuren.FASSUNG_MUSTER.fullmatch(fassung)):
        return kennung, fassung
    return None


def personen_holen(api: str, schluessel: str, oeffnen=None) -> frozenset[tuple[str, str]] | None:
    """Die Personen-Figuren aller Marken als Menge von (kennung, fassung), fuer video_figuren.personen_aufraeumen
    (das loescht jede Person, die nicht in der Menge steht). Eine Menge nur bei Status 200 mit {"personen": [...]},
    in der JEDER Eintrag ein Objekt mit Kennung und Fassung nach dem Muster ist; {"personen": []} ist die leere Menge.
    Jeder andere Fall heisst nicht lesbar: None, nie eine leere oder gekuerzte Menge (anderer Status, Netz, kein
    JSON, personen fehlt oder ist keine Liste, ein einziger falscher Eintrag). Wirft nie."""
    antwort = _json(_anfrage(api, schluessel, "GET", PFAD_PERSONEN, None, oeffnen))
    liste = antwort.get("personen") if antwort is not None else None
    if isinstance(liste, list):
        paare = [_person(e) for e in liste]
        if all(p is not None for p in paare):
            return frozenset(paare)
    log.warning("Video-Setup: Liste der Personen nicht lesbar")
    return None
