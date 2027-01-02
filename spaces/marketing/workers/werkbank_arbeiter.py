"""Werkbank-Arbeiter am PC (Video-Werkbank Stufe 1, 11.11.2026). Holt Video-Auftraege ueber die Marketing-API der VM
(/api/werkbank/arbeiter, X-Bild-Key), sammelt Kontext, laesst Claude ueber die eigene Shim :8154 Gliederung und
Szenentexte schreiben, prueft jede Szene mechanisch gegen ihre Quellen, spricht und rendert freigegebene Szenen und
laedt die Clips in Teilen hoch. Versendet wird nichts. Gestartet von marketing-dienste-starten.ps1; Gesundheits-Port 8155.

Regeln, die hier gelten:
- Hoechstens eine Szene je Werk und Durchlauf, und nie zwei Renders gleichzeitig (der PC hat wenig RAM, die GPU
  gehoert auch anderen Diensten).
- Jeder Modellaufruf wird je Werk gezaehlt (`aufruf`), auch ein unbrauchbarer.
- Jede Ausnahme einer Szene (Sprechen, Rendern, Hochladen) ist der Fehler genau dieser Szene: ein kurzer deutscher
  Satz nach Fehlerklasse, nie der Ausnahmetext. Die anderen Werke laufen weiter.
- Hinweise an den Betreiber (`api.hinweis`) tragen einen stabilen Schluessel, damit dasselbe Problem nur einmal
  gemeldet wird. Sie nennen nie Prompt-, Dokument- oder Sprechtext und keine Pfade. Die Schluessel der API duerfen
  nur a-z, 0-9 und _ enthalten."""
from __future__ import annotations

import copy
import fnmatch
import json
import logging
import math
import os
import re
import shutil
import stat
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import MappingProxyType

from spaces.marketing.claw import (markenprofil, markenwissen, stil_werkbank, ton_dienst, video_anrede, video_bild,
                                   video_code, video_figuren, video_kontext, video_quellen, video_setup,
                                   video_slides, video_steuerung, video_texte, video_vorgabe)
from spaces.marketing.claw.werkbank_grenzen import REEL_SATZ
from spaces.marketing.workers import konto_stimmen as konto_liste
from spaces.marketing.workers import (kurzform_probe, lippen, strich_stimmen, strichfilm, video_rendern, video_stimme,
                                      video_takt, werkbank_ablage, werkbank_kurzform, werkbank_song, werkbank_strich)
from spaces.marketing.workers.werkbank_kurzform import SATZ_LAENGE, SATZ_UNBAUBAR, KurzformFehler, hinweis_fehlend
from spaces.marketing.workers.bild_worker import ApiFehler, umgebung_laden
from spaces.marketing.workers.chat_worker import MODELL, LlmFehler
from spaces.marketing.workers.video_rendern import szene_rendern
from spaces.marketing.workers.video_stimme import (STIMME_NAME, Stimmen, Tageszaehler, ZaehlerFehler,
                                                   bekannte_stimmen, direkt_elevenlabs, szene_sprechen, tagesgrenze)
from spaces.marketing.workers.video_stimme import stimme_bereit as dienst_stimme_bereit
from spaces.marketing.workers.video_zusammen import fertigstellen as video_fertigstellen
from spaces.marketing.workers.werkbank_api import WerkbankApi

LOG = logging.getLogger("werkbank_arbeiter")
PORT = 8155
TAKT_S = 30
LLM_URL = os.environ.get("MARKETING_WERKBANK_LLM_URL", "http://127.0.0.1:8154/v1")
LLM_ZEITLIMIT_S = 900            # wie --timeout der Shim
BLOCK = video_texte.BLOCK
NOCH_EINMAL_PAUSE_S = 5          # zwischen einer unbrauchbaren Antwort und der Nachfrage
BUDGET_PAUSE_S = 900             # so lange wird nach einer Budget-Absage nicht erneut gefragt
ANTWORT_MAX = 12000              # Zeichen der letzten Antwort, die bei der Nachfrage mitgehen
STAND: dict = {"letzter_lauf": None, "letztes_ergebnis": None}

SATZ_BUDGET = "Das Tagesbudget für Modell-Aufrufe ist aufgebraucht – morgen geht es weiter."
STALE_CLIP = "keinen Clip an"          # Teil der 409-Meldung der API, wenn die Variante/der Stand nicht mehr passt
SATZ_GLIEDERUNG = "Die Gliederung ließ sich nicht schreiben."
GRUND_GLIEDERUNG = "Die Gliederung ließ sich nicht schreiben – bitte Wunsch ergänzen."
SATZ_DECKEL = ("Für diese Fassung sind alle Modell-Aufrufe verbraucht. Weiter geht es mit „Verbessern“ oder "
               "„Ganz neu ab Gliederung“.")
SATZ_TAGESGRENZE = "Tagesgrenze für ElevenLabs erreicht ({n} Szenen heute). Die Szene wartet bis morgen."
SATZ_ZAEHLER = "Der Zähler für ElevenLabs ist gerade nicht nutzbar. Die Szene wartet."
SATZ_STIMME = "Die Stimme \u201a{name}\u2018 ist am Sprech-Rechner nicht eingetragen. Die Szene wartet."
SATZ_KONTO_STIMME = ("Die für die Marke gewählte Stimme kennt der Sprech-Rechner gerade nicht. Das Video wartet, bis "
                     "sie wieder gemeldet ist oder an der Marke eine andere gewählt wird.")
SATZ_SETUP_NICHT_LESBAR = "Die Video-Einstellungen der Marke lassen sich gerade nicht lesen. Das Video wartet."
KONTO_HINWEIS_ZEICHEN = 24       # so viel der Kennung steht im Schluessel: die API nimmt hoechstens 60 Zeichen
STIMMEN_MELDEN_MAX = 20          # so viele Namen nimmt die API an (Brief 9)
KONTO_ABSTAND_S = 3600           # die Stimmenliste des Kontos hoechstens einmal je Stunde lesen
KONTO_FEHLER_ABSTAND_S = 600     # nach einem Fehler beim Lesen der naechste Versuch
KONTO_MELDEN_MAX = 500           # so viele Stimmen des Kontos werden gemeldet (wie konto_stimmen.HOECHSTENS)
ORDNER_ABSTAND_S = 3600          # unveraenderte Ordner-Namen hoechstens einmal je Stunde erneut melden
ORDNER_FEHLER_ABSTAND_S = 600    # nach einer gescheiterten Meldung der naechste Versuch
# "1": nur die Ordner, die der Marke zugeteilt sind (Video-Setup-Anschluss); sonst alle Ordner wie bisher
ORDNER_AUS_SETUP_ENV = "WERKBANK_ORDNER_AUS_SETUP"
SATZ_ORDNER_NICHT_ZUGETEILT = ("Der Marke sind noch keine Bild- und Code-Ordner zugeteilt. Das Video wartet, bis der "
                               "Betreiber sie an der Marke zuteilt (auch „keine“ ist eine Zuteilung).")
SATZ_SZENE_ORDNER = ("Die Szene nennt ein Bild oder Code aus einem Ordner, der der Marke nicht zugeteilt ist. Sie wurde "
                     "nicht gesprochen. Schreibe die Szene neu oder teile der Marke den Ordner zu, dann „Nochmal "
                     "versuchen“.")
# welche Arten von Stimmen des Kontos der Arbeiter durchlaesst: die Art, wie die Liste sie im Feld `art` liefert
KONTO_ARTEN_ENV = "WERKBANK_KONTO_STIMMEN_ARTEN"
KONTO_ARTEN_VORGABE = ("premade",)
NUR_LOKAL_ENV = "WERKBANK_STIMME_NUR_LOKAL"
SATZ_NUR_LOKAL = ("Die Werkbank soll nur lokal sprechen, aber der Sprech-Dienst liegt nicht auf diesem Rechner oder "
                  "die bezahlte Stimme ist direkt eingestellt. Gesprochen wird nichts.")
SATZ_BEZAHLT_TROTZ_SCHALTER = ("Der Sprech-Dienst hat trotz Schalter mit der bezahlten Stimme gesprochen. Die Szene ist "
                               "angehalten.")
SATZ_BILDERZEUGUNG = "Die Bilderzeugung lief in der Wartezeit nicht. Fehlende Bilder holst du mit „Bild neu“ nach."
SATZ_MOTIVE_BESTELLEN = ("Die Werkbank konnte die Bilder für dieses Reel nicht bestellen. Gib das Konzept neu an die "
                         "Werkbank.")
SATZ_BILD_NEU_GESCHEITERT = "Das neue Bild für Abschnitt {abschnitt} ist nicht gelungen. Das bisherige bleibt."
SATZ_KURZFORM_ABGELEHNT = "Die Werkbank nahm das Reel nicht an: {grund}"     # 422 der Route kurzform: aufgegeben
SATZ_KURZFORM_DATENBANK = "Die Datenbank nimmt das Reel gerade nicht an. Die Werkbank versucht es weiter."   # 5xx
# 5xx beim Schreiben der Bildauftraege (anlegen, erledigt, abschliessen, einsetzen): einmal je Auftrag
SATZ_MOTIVE_DATENBANK = "Die Datenbank nimmt die Bilder gerade nicht an. Die Werkbank versucht es weiter."
# Figur der Marke aus dem Setup (Plan 2026-12-24, Aufgabe 9): eine Person spricht mit bewegten Lippen
SATZ_LIPPEN_WARTET = "Die Lippen-Bewegung für die Figur der Marke läuft gerade nicht. Das Video wartet."
SATZ_PERSON_NICHT_BEREIT = ("Der Clip der Figur lässt sich gerade nicht holen oder nicht vorbereiten. Das Video "
                            "wartet.")
SATZ_LIPPEN_AUSGEFALLEN = "Eine Szene zeigt die Figur ohne Lippen-Bewegung, weil der Lauf scheiterte."
SATZ_LIPPEN_GEKAPPT = ("Eine Szene zeigt die Figur teils ohne Lippen-Bewegung, weil die Obergrenze je Szene erreicht "
                       "war.")
SATZ_FIGUR_NICHT_BEREIT = "Die Figur der Marke ließ sich gerade nicht holen. Dieses Video entsteht ohne sie."
# Video-Setup-Anschluss: "warten" = fehlt das Bild der Figur der Marke, wartet das Werk; sonst ("ohne", Vorgabe, und
# jeder unbekannte Wert) entsteht das Video ohne sie wie bisher
FIGUR_FEHLT_ENV = "WERKBANK_FIGUR_FEHLT"
SATZ_FIGUR_FEHLT_WARTET = ("Die Figur der Marke ließ sich gerade nicht holen. Das Video wartet, bis sie wieder da ist, "
                           "und entsteht nicht ohne sie.")
# am fertigen Video (Schlusswelle F19): eine Person darin ist nicht mehr gueltig, oder das liess sich nicht pruefen
SATZ_PERSON_WIDERRUFEN = ("Dieses Video zeigt eine Person, deren Einwilligung inzwischen widerrufen ist. Prüfe es vor "
                          "der Freigabe oder verwirf es.")
SATZ_PERSON_UNGEPRUEFT = ("Ob die Person in diesem Video noch eingewilligt hat, ließ sich gerade nicht prüfen. Prüfe "
                          "es vor der Freigabe.")
PERSONEN_ABSTAND_S = 3600        # die Liste der Personen hoechstens einmal je Stunde lesen und aufraeumen
PERSONEN_FEHLER_ABSTAND_S = 600  # nach einer nicht lesbaren Liste der naechste Versuch
# eine Person, deren Clip sich nicht holen oder vorbereiten liess, so lange nicht neu versuchen (je Kennung, Fassung
# und Ausschnitt; eine neue Fassung oder ein neuer Ausschnitt wird sofort versucht)
PERSON_NICHT_BEREIT_S = 600
LIPPEN_RESTE_S = 3600            # so alt: ein Lippen-Clip in einem Arbeitsordner ist ein Rest (Absturz)
# Ordner zum Zusammenfuegen (video_zusammen.arbeitsordner: <wurzel>/<aid8>/video) nach einem Absturz: so alt (die
# neueste echte Datei darin) ist er ein Rest und wird geleert
ZUSAMMEN_RESTE_S = 24 * 3600
ZUSAMMEN_ORDNER = "video"
LIPPEN_CLIPS = "lippen-*.mp4"    # Kopien der Lippen-Clips im Ordner einer Szene (video_rendern._lippen_einsetzen)
PERSON_MARKE = video_rendern.PERSON_MARKE   # leere Datei: der Ordner dieser Szene wird fuer eine Person gerendert
SPIEGEL_WURZEL: Path | None = None  # None: video_rendern.WERKBANK (die Spiegel des Renderers); Tests lenken es um
SZENE_TON = ("*.wav", werkbank_ablage.ABLAUF_DATEI)   # bleibt beim Leeren des Ordners einer Szene (Ton der Szene)


class BudgetErschoepft(Exception):
    """Die Shim hat den Aufruf wegen der Tagesgrenze des Agenten abgelehnt (HTTP 429, type budget)."""


class GrenzeErreicht(Exception):
    """Das Werk hat in dieser Fassung alle Modell-Aufrufe verbraucht (Deckel je Fassung, 112)."""


def aufruf_grenze(szenen: int) -> int:
    """Hoechstzahl der Modell-Aufrufe je Werk und Fassung: je Block bis zu drei (Frage, Nachfrage, Reserve), zwei
    fuer die Gliederung und je Szene einer, weil Wunsch-Szenen einzeln gefragt werden."""
    return math.ceil(szenen / BLOCK) * 3 + 2 + szenen


def _budget_typ(e: urllib.error.HTTPError) -> bool:
    try:
        fehler = json.loads(e.read() or b"{}").get("error")
        return isinstance(fehler, dict) and fehler.get("type") == "budget"
    except (ValueError, OSError, AttributeError):
        return False


def shim_fragen(system: str, nachricht: str) -> str:
    """Eine Frage an Claude ueber die Werkbank-Shim (ohne Werkzeuge, nicht streamend). HTTP 429 mit type budget
    wird BudgetErschoepft, alles andere LlmFehler (nur mit Typname)."""
    koerper = {"model": MODELL, "marketing_ohne_werkzeuge": True,
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": nachricht}]}
    req = urllib.request.Request(LLM_URL.rstrip("/") + "/chat/completions",
                                 data=json.dumps(koerper).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=LLM_ZEITLIMIT_S) as r:
            text = json.loads(r.read())["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as e:
        if e.code == 429 and _budget_typ(e):
            raise BudgetErschoepft from None
        raise LlmFehler(f"HTTP {e.code}") from None
    except (OSError, TimeoutError, ValueError, KeyError, IndexError, TypeError) as e:
        raise LlmFehler(type(e).__name__) from None
    if not isinstance(text, str) or not text.strip():
        raise LlmFehler("Leere Antwort")
    return text


def arbeitsordner(aid8: str, nr: int) -> Path:
    """%LOCALAPPDATA%\\VibeMind\\werkbank\\<aid8>\\s<nr>"""
    wurzel = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(wurzel) / "VibeMind" / "werkbank" / aid8 / f"s{nr}"


def _brief() -> str:
    return (Path(video_texte.__file__).parent / "video_brief.md").read_text(encoding="utf-8")


_STIL_MANDANT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")      # wie Mandanten in stilprofil


def _werk_mandant(werk: dict) -> str:
    try:
        return str(werk.get("mandant") or "")
    except Exception:  # noqa: BLE001
        return ""


def _stil_eintrag(werk: dict) -> tuple[str, bool] | None:
    """(Mandant des Stilprofils der Erklaer-Marke, Fakten erlaubt) oder None (= Stil des Werk-Mandanten)."""
    if not erklaer_an(werk):                 # nur mit Erklaer-Rahmen (Brief 3)
        return None
    eintrag = _erklaer_eintrag(werk)
    kandidat = eintrag[0].strip().casefold() if eintrag else ""
    if kandidat and _STIL_MANDANT.fullmatch(kandidat) and stil_werkbank.hat_profil(kandidat):
        return kandidat, eintrag[3]
    return None


def firmen_aussprache(werk: dict) -> dict[str, str]:
    """Aussprache der Firma des Werks (Brief 6): das Feld `aussprache`, das /arbeit je Werk mitliefert. Es gilt der
    Mandant des Werks (`werk["mandant"]`), nie die Erklaer-Marke; ein Mandant ausserhalb des Musters bekommt keine
    Liste. Ungueltige Eintraege fallen weg (ton_dienst.aussprache_firma). Wirft nie."""
    try:
        if not _STIL_MANDANT.fullmatch(_werk_mandant(werk)):
            return {}
        return ton_dienst.aussprache_firma(werk.get("aussprache"))
    except Exception:  # noqa: BLE001 - ohne Liste spricht die Szene wie bisher
        return {}


def stil_mandant(werk: dict) -> str:
    """Mandant, dessen Stilprofil (Ton, Grund) fuer dieses Werk gilt (15.12.): bei eingeschaltetem Erklaer-Rahmen
    (`erklaer_an`) der Ordner der Erklaer-Marke (`erklaer_marke`, also nur fuer Mandanten in deren Liste)
    kleingeschrieben, wenn er ein gueltiger Mandant ist und die Ablage fuer ihn ein Stilprofil hat; sonst der
    Mandant des Werks. So schreibt ein Video im Aussehen einer anderen Firma auch in deren Ton. Wirft nie."""
    try:
        stil = _stil_eintrag(werk)
        if stil:
            return stil[0]
    except Exception:  # noqa: BLE001 - dann gilt der Mandant des Werks
        pass
    return _werk_mandant(werk)


def fakten_mandant(werk: dict) -> str:
    """Mandant, dessen Fakten (Unterlagen aus dem Stilprofil) in den Kontext duerfen: der von `stil_mandant` nur,
    wenn der Mandant des Werks in der Liste der Erklaer-Marke den Zusatz "+fakten" hat; sonst der Mandant des
    Werks. So fliessen Fakten einer Firma nie ungewollt in das Video eines anderen Mandanten. Wirft nie."""
    try:
        stil = _stil_eintrag(werk)
        if stil and stil[1]:
            return stil[0]
    except Exception:  # noqa: BLE001 - dann gilt der Mandant des Werks
        pass
    return _werk_mandant(werk)


@dataclass(frozen=True)
class Vorgaben:
    """Video-Steuerung eines Werks: die acht Werte (video_steuerung) und wer zuschaut (eine Zeile, "" = unbekannt).
    Alle Schritte eines Durchlaufs teilen sie sich, darum sind auch die Werte nicht aenderbar."""
    steuerung: Mapping[str, str]
    zielgruppe: str

    def __post_init__(self):
        object.__setattr__(self, "steuerung", MappingProxyType(dict(self.steuerung)))


def marken_profil_lesen(mandant: str, name: str) -> markenprofil.Profil:
    """Das Profil aus der Marke.md am PC, gefunden ueber Kennung oder Name der Marke."""
    return markenprofil.lesen(markenwissen.wurzel(), mandant, name)


def _gleicher_mandant(a: str, b: str) -> bool:
    return a.strip().casefold() == b.strip().casefold()


def _marken_profil(c: _Lauf, werk: dict, mandant: str) -> markenprofil.Profil:
    """Profil der Marke `mandant`; leer ohne Leser (Tests) und wenn er scheitert. Der Name der Marke aus /arbeit
    gehoert zum Mandanten des Werks, nie zu einer fremden Erklaer-Marke."""
    if c.marken_profil is None:
        return markenprofil.Profil()
    name = str(werk.get("mandant_name") or "").strip() if _gleicher_mandant(mandant, _werk_mandant(werk)) else ""
    try:
        return c.marken_profil(mandant, name or mandant)
    except Exception as e:  # noqa: BLE001 - ohne Marke geht es weiter; nie der Text: er koennte einen Pfad tragen
        LOG.warning("Profil der Marke nicht lesbar: %s", type(e).__name__)
        return markenprofil.Profil()


def _vorgaben(c: _Lauf, werk: dict) -> Vorgaben | None:
    """Was fuer dieses Werk gilt: die Steuerung aus dem Konzept, sonst aus der Marke, und die Zielgruppe (Konzept,
    Auftrag, Abschnitt der Marke). None = nichts gesetzt (alles wie bisher) oder ein Reel (sein Text kommt woertlich aus
    dem Konzept). Je Auftrag und Durchlauf einmal festgestellt (auch ein Fehler), damit alle Schritte dasselbe sehen.
    Wirft nie."""
    if _ist_reel(werk):
        return None
    aid, gemerkt = str(werk.get("auftrag")), getattr(c, "vorgaben", {})
    if aid not in gemerkt:
        try:
            gemerkt[aid] = _vorgaben_feststellen(c, werk)
        except Exception as e:  # noqa: BLE001 - dann schreibt die Werkbank wie bisher
            LOG.warning("Video-Vorgaben nicht feststellbar: %s", type(e).__name__)
            gemerkt[aid] = None
    return gemerkt[aid]


def _vorgaben_feststellen(c: _Lauf, werk: dict) -> Vorgaben | None:
    """Die Werte kommen aus der Marke, in deren Stil das Video entsteht (`stil_mandant`). Ihr Abschnitt Zielgruppe ist
    freier Text: er gilt nur, wenn auch ihre Fakten erlaubt sind (`fakten_mandant`), sonst der der eigenen Marke."""
    eingabe = werk.get("eingabe") if isinstance(werk.get("eingabe"), dict) else {}
    konzept = eingabe.get("konzept") if isinstance(eingabe.get("konzept"), dict) else {}
    if "steuerung" in konzept and not video_steuerung.gueltig(konzept["steuerung"]):
        LOG.warning("Steuerung im Konzept ungueltig, sie zaehlt als nicht vorhanden")
    stil = stil_mandant(werk)
    profil = _marken_profil(c, werk, stil)
    steuerung = video_steuerung.aufloesen(konzept.get("steuerung"), profil.werte)
    if steuerung is None:
        return None
    zielgruppe = _eine_zeile(konzept.get("zielgruppe")) or _eine_zeile(eingabe.get("zielgruppe"))
    if not zielgruppe:
        fakten = fakten_mandant(werk)
        if not _gleicher_mandant(fakten, stil):
            profil = _marken_profil(c, werk, fakten)
        zielgruppe = _eine_zeile(profil.abschnitte.get("Zielgruppe"))
    return Vorgaben(steuerung, zielgruppe)


def _eine_zeile(wert: object) -> str:
    return " ".join(wert.split()) if isinstance(wert, str) else ""


def _brief_mit_stil(c, werk: dict) -> str:
    """Schreibvorgabe plus Ton und Hooks aus dem Stilprofil der Marke (leer ohne Profil: wie vorher). Mit Vorgaben
    aus Konzept oder Marke kommt sie aus Kern und Bausteinen (video_vorgabe), sonst aus video_brief.md."""
    v = _vorgaben(c, werk)
    if v is None:
        text, zusatz = c.brief(), stil_werkbank.schreibvorgabe(stil_mandant(werk))
    else:
        text = video_vorgabe.schreibvorgabe(v.steuerung, v.zielgruppe)
        zusatz = stil_werkbank.schreibvorgabe(stil_mandant(werk), v.steuerung)
    return text + ("\n\n" + zusatz if zusatz else "")


def _aufbau(c: _Lauf, werk: dict) -> str:
    """Aufbau-Zeilen fuer den Prompt der Gliederung; "" ohne Vorgaben (dann gilt die feste Zeile wie bisher)."""
    v = _vorgaben(c, werk)
    if v is None:
        return ""
    konzept = werk["eingabe"].get("konzept") if isinstance(werk.get("eingabe"), dict) else None
    return video_vorgabe.AUFBAU_KONZEPT if konzept and isinstance(konzept, dict) else video_vorgabe.aufbau(v.steuerung)


class _Lauf:
    """Alles, was ein Durchlauf braucht (die einspritzbaren Teile und das Gedaechtnis des Arbeiters)."""

    def __init__(self, api, fragen, kontext, sprechen, rendern, fertigstellen, warte, marke, ordner, brief, jetzt, heute,
                 stimme_bereit=None, tageszaehler=None, stimmen=None, konto_stimmen=None, lippen_bereit=None,
                 figur_felder=None, personen=None, ordner_namen=None, marken_profil=None, deutsche_stimmen=None,
                 strich_zaehler=None, song_holen=None):
        self.stimme_bereit = stimme_bereit
        self.song_holen = song_holen if song_holen is not None else werkbank_song.song_holen   # nur fuer Song-Reels
        # Strich-Reel: im Betrieb (echtes szene_sprechen) die fertigen deutschen Stimmen des Anbieters und der eigene
        # Zaehler; mit eingespritztem `sprechen` (Tests) nichts davon, dann gilt keine fremde Stimme als erlaubt.
        if sprechen is szene_sprechen:
            deutsche_stimmen = deutsche_stimmen or konto_liste.deutsche_fertige
            strich_zaehler = strich_zaehler or werkbank_strich.zaehler()
        self.deutsche_stimmen, self.strich_zaehler = deutsche_stimmen, strich_zaehler
        # Profil der Marke (Video-Vorgaben, Zielgruppe): im Betrieb (echtes szene_sprechen) aus ihrer Marke.md; mit
        # eingespritztem `sprechen` ohne eingespritzten Leser (Tests) wird nichts gelesen.
        if marken_profil is None and sprechen is szene_sprechen:
            marken_profil = marken_profil_lesen
        self.marken_profil = marken_profil
        self.vorgaben: dict[str, Vorgaben | None] = {}   # Video-Vorgaben je Auftrag in diesem Durchlauf (_vorgaben)
        # Figur der Marke (Aufgabe 9): Vorgaben sind die echten Funktionen, Tests spritzen sie ein
        self.lippen_pruefen = lippen_bereit if lippen_bereit is not None else lippen_laufzeit_bereit
        self.figur_felder = figur_felder if figur_felder is not None else lippen.figur_felder
        self.personen_quelle = personen if personen is not None else (lambda: api.personen())
        self.figuren: dict[str, dict | None] = {}  # Figur je Auftrag in diesem Durchlauf (_figur)
        self.personen_felder: dict[tuple, dict] = {}   # bereite Person je (Kennung, Fassung, Ausschnitt) im Durchlauf
        self.lippen_ok: bool | None = None          # Laufzeit bereit? einmal je Durchlauf gefragt (_lippen_bereit)
        # Stimmwahl (Brief 9): im Betrieb (echtes szene_sprechen) die Namen dieses Sprech-Rechners; mit eingespritztem
        # `sprechen` ohne eingespritzte Liste (Tests) nicht feststellbar und nichts gemeldet.
        if stimmen is None and sprechen is szene_sprechen:
            stimmen = bekannte_stimmen
        self.stimmen_quelle = stimmen
        self.stimmen = Stimmen(None, False)
        # Kennungen der Stimmen des Kontos (konto:<kennung> im Setup der Marke): leer = keine bekannt, None = nicht
        # feststellbar. Eine Wahl konto:<kennung> spricht nur, wenn ihre Kennung hier steht. Quelle der Liste: im
        # Betrieb (echtes szene_sprechen) die Stimmen des Kontos; mit eingespritztem `sprechen` ohne eingespritzte
        # Quelle (Tests) wird nichts gelesen (_konto_feststellen).
        if konto_stimmen is None and sprechen is szene_sprechen:
            konto_stimmen = konto_liste.liste
        self.konto_quelle = konto_stimmen
        self.konto: frozenset[str] | None = frozenset()
        # Namen der Bild- und Code-Ordner dieses Rechners (Video-Setup-Anschluss): im Betrieb (echtes szene_sprechen)
        # aus video_bild und video_code; mit eingespritztem `sprechen` ohne eingespritzte Quelle (Tests) wird nichts
        # gelesen. ordner_lokal: (bild, code) dieses Durchlaufs, None = nicht gelesen oder nicht lesbar.
        if ordner_namen is None and sprechen is szene_sprechen:
            ordner_namen = ordner_namen_lesen
        self.ordner_quelle = ordner_namen
        self.ordner_lokal: tuple[tuple[str, ...], tuple[str, ...]] | None = None
        # Tagesgrenze fuers Sprechen ueber ElevenLabs (Brief 5): im Betrieb (echtes szene_sprechen) immer mit dem
        # Zaehler am PC; mit eingespritztem `sprechen` ohne eingespritzten Zaehler (Tests) wird nicht gezaehlt.
        if tageszaehler is None and sprechen is szene_sprechen:
            tageszaehler = Tageszaehler()
        self.tageszaehler = tageszaehler
        self.api, self.fragen, self.kontext, self.sprechen, self.rendern = api, fragen, kontext, sprechen, rendern
        self.fertigstellen, self.warte, self.marke, self.ordner = fertigstellen, warte, marke, ordner
        self.brief, self.jetzt, self.heute = brief, jetzt, heute
        self.gedaechtnis = _gedaechtnis(api)
        self.budget = jetzt() < self.gedaechtnis.get("budget_bis", 0.0)
        self.zaehler: dict[str, int] = {}           # Modell-Aufrufe je Werk in diesem Takt (fuer den Deckel)
        self.motive_offen: set[str] = set()         # Reels, die in diesem Takt nicht weitergegeben werden (_motive)

    def gezaehlt(self, aid: str) -> None:
        self.zaehler[aid] = self.zaehler.get(aid, 0) + 1
        try:
            self.api.aufruf(aid)
        except Exception as e:  # noqa: BLE001 - die Antwort ist da, das Zaehlen darf sie nicht kosten
            LOG.warning("Aufruf zaehlen scheiterte: %s", type(e).__name__)

    def gezaehlt_fuer(self, aid: str) -> int:
        """Modell-Aufrufe fuer dieses Werk in diesem Takt (das `aufrufe` aus arbeit() kennt sie noch nicht)."""
        return self.zaehler.get(aid, 0)

    def selbst(self, aid: str) -> int:
        """Alle lebenden Vorschlaege des Werks selbst entscheiden (passt, Weg selbst). Ein Fehler kostet den Takt
        nie: 404/409 (Werk weg oder anderer Stand) still, alles andere mit Typname im Log; Rueckgabe dann 0."""
        try:
            return int(self.api.selbst(aid) or 0)
        except Exception as e:  # noqa: BLE001
            if not (isinstance(e, ApiFehler) and e.code in (404, 409)):
                LOG.warning("Selbst entscheiden scheiterte: %s", type(e).__name__)
            return 0

    def lease(self, aid: str) -> bool:
        """Lease erneuern; False = der Auftrag ist nicht (mehr) in Arbeit (oder die Antwort ging verloren)."""
        try:
            return bool(self.api.weiter(aid))
        except Exception as e:  # noqa: BLE001
            LOG.warning("Lease erneuern scheiterte: %s", type(e).__name__)
            return False

    def hinweis(self, aid: str, key: str, satz: str) -> None:
        try:
            self.api.hinweis(aid, key, satz)
        except Exception as e:  # noqa: BLE001
            LOG.warning("Hinweis scheiterte: %s", type(e).__name__)

    def aufgeben(self, melden, schluessel: tuple) -> None:
        """Die Aufgabe am Server festhalten (dort sieht der Betreiber den Grund und das Wunschfeld, und nach einem
        Neustart wird nicht neu gefragt). Scheitert das, parkt der Arbeiter sie selbst, bis sich der Wunsch aendert,
        und meldet sie in jedem weiteren Durchlauf nach, bis der Server antwortet (N1)."""
        try:
            if melden():
                return
        except Exception as e:  # noqa: BLE001
            LOG.warning("Aufgabe melden scheiterte: %s", type(e).__name__)
            if not _endgueltig(e):
                self.gedaechtnis["meldungen_offen"][schluessel] = melden
        self.gedaechtnis["aufgegeben"][schluessel] = True


def _endgueltig(e: Exception) -> bool:
    """Eine Antwort des Servers, die sich durch Wiederholen nicht aendert (4xx). Netz, Zeitlimit und 5xx nicht."""
    return isinstance(e, ApiFehler) and 400 <= e.code < 500


def _meldungen_nachholen(c: _Lauf) -> None:
    """N1: Aufgaben und gescheiterte Videos, deren Meldung scheiterte, erneut melden, bis der Server antwortet. Das
    Gedaechtnis parkt das Werkstueck derweil (kein Modellaufruf, kein Zusammenfuegen). Antwortet der Server, endet
    das Nachmelden - auch bei False/4xx (der Stand hat sich geaendert, etwa ein neuer Wunsch: dann gilt der Server).
    Nach einem Neustart ist die Liste leer; das Werkstueck wird dann neu versucht und, scheitert es wieder, dann
    gemeldet."""
    offen = c.gedaechtnis["meldungen_offen"]
    for schluessel, melden in list(offen.items()):
        try:
            melden()
        except Exception as e:  # noqa: BLE001
            if not _endgueltig(e):
                LOG.warning("Nachmelden scheiterte: %s", type(e).__name__)
                continue
            LOG.warning("Nachmelden abgelehnt: API %s", e.code)
        del offen[schluessel]


class _MeldeApi:
    """Die Api fuer `fertigstellen`: video_zusammen faengt eine gescheiterte Meldung `video_gescheitert` selbst ab
    (nur ein Logeintrag). Hier wird sie zusaetzlich fuers Nachmelden vorgemerkt (N1); alles andere geht durch."""

    def __init__(self, api, offen: dict):
        self._api, self._offen = api, offen

    def __getattr__(self, name):
        return getattr(self._api, name)

    def video_gescheitert(self, aid: str, versuch: int, grund: str):
        melden = lambda: self._api.video_gescheitert(aid, versuch, grund)   # noqa: E731
        try:
            return melden()
        except Exception as e:  # noqa: BLE001 - wird weitergereicht; video_zusammen protokolliert den Typ
            if not _endgueltig(e):
                self._offen[("video_gescheitert", aid, versuch)] = melden
            raise


def _wunsch_zusatz(wuensche) -> str:
    """Hinweis-Schluessel je Wunschrunde: nach einem neuen Wunsch wird eine neue Aufgabe wieder gemeldet."""
    n = len(wuensche) if isinstance(wuensche, list) else 0
    return f"_w{n}" if n else ""


def _gedaechtnis(api) -> dict:
    """Merkzettel je Api-Objekt: geparkte Aufgaben (bis neuer Wunsch), noch nicht gemeldete Aufgaben und Videos
    (meldungen_offen, N1), Szenenfehler zum Nachmelden, die Budget-Pause und der Stand der Stimmenliste des Kontos
    (konto_*: Kennungen, None = nie gelesen; naechster Zeitpunkt zum Lesen; die gelesene, noch nicht gemeldete Liste
    und der naechste Zeitpunkt zum Melden; letzte Fehler und die letzten Zahlen des Filters nach Art fuers Log) und
    der naechste Zeitpunkt, die Personen aufzuraeumen (personen_naechst, None = beim naechsten Durchlauf), Personen,
    deren Clip nicht bereit war, mit dem Zeitpunkt des naechsten Versuchs (person_nicht_bereit, Schluessel Kennung,
    Fassung, Ausschnitt), das Ende der Pause nach einem Zeitlimit der Lippen-Laufzeit (lippen_pause_bis, None =
    keine), die Auftraege, deren Vermerk der Personen eine Person fehlen kann, weil das Vermerken scheiterte
    (vermerk_unvollstaendig; geht mit einem Neustart verloren), und der Stand der Ordner-Meldung (ordner_*: zuletzt
    versuchte Namen, naechster Zeitpunkt zum Melden, letzte Fehler beim Melden und Lesen fuers Log). Alle Zeitpunkte
    ueber c.jetzt."""
    g = getattr(api, "_werkbank_gedaechtnis", None)
    if g is None:
        g = {"aufgegeben": {}, "budget_bis": 0.0, "budget_gemeldet": set(), "fehler_offen": {},
             "meldungen_offen": {}, "konzept_verworfen": set(), "konzept_gemeldet": set(), "deckel_gemeldet": set(),
             "tag_gemeldet": set(), "tag_dienst": None, "zaehler_kaputt": False, "stimmen_fehler": None,
             "konto_kennungen": None, "konto_naechst": None, "konto_fehler": None, "konto_melden_fehler": None,
             "konto_offen": None, "konto_melden_naechst": None, "konto_arten_zahlen": None,
             "motive_abgelehnt": set(), "bild_neu_gemeldet": set(), "ton_kaputt": set(), "motiv_weg": set(),
             "motive_abgewiesen": set(), "kurzform_datenbank": set(), "motive_datenbank": set(),
             "personen_naechst": None, "person_nicht_bereit": {}, "lippen_pause_bis": None,
             "vermerk_unvollstaendig": set(), "ordner_stand": None, "ordner_naechst": None,
             "ordner_fehler": None, "ordner_lesen_fehler": None}
        try:
            api._werkbank_gedaechtnis = g
        except AttributeError:
            pass
    return g


def _budget_getroffen(c: _Lauf, werk: dict) -> None:
    """Die Shim hat gerade abgelehnt: die Pause beginnt JETZT (nur hier, sonst schiebt jeder Lauf sie weiter)."""
    c.gedaechtnis["budget_bis"] = c.jetzt() + BUDGET_PAUSE_S
    _budget_melden(c, werk)


def _budget_melden(c: _Lauf, werk: dict) -> None:
    """Budget leer (frisch getroffen oder noch in der Pause): Lease halten, einmal je Werk und Tag den Hinweis
    und, solange der Auftrag in Arbeit ist, die Frist verlaengern. Beruehrt die Pause nicht."""
    aid, tag = str(werk["auftrag"]), c.heute().isoformat()
    c.budget = True
    in_arbeit = c.lease(aid)
    if (aid, tag) in c.gedaechtnis["budget_gemeldet"]:
        return
    c.hinweis(aid, "budget_" + tag.replace("-", "_"), SATZ_BUDGET)
    if in_arbeit:
        try:
            c.api.frist(aid)
        except Exception as e:  # noqa: BLE001
            LOG.warning("Frist verlaengern scheiterte: %s", type(e).__name__)
    c.gedaechtnis["budget_gemeldet"].add((aid, tag))


def _szenen_zahl(werk: dict) -> int:
    """Szenenzahl fuer den Deckel: vor der Gliederung (und ohne Szenen) die hoechste erlaubte."""
    szenen = werk.get("szenen") or []
    if werk.get("gliederung_stand") == "geplant" or not szenen:
        return video_texte.SZENEN_MAX
    return len(szenen)


def _deckel_pruefen(c: _Lauf, werk: dict) -> None:
    """Vor jedem Modellaufruf: Aufrufe dieser Fassung (persistent `aufrufe - aufrufe_basis`, dazu die dieses Takts)
    an der Grenze -> GrenzeErreicht. Erst "Verbessern" oder "Ganz neu" setzt aufrufe_basis neu."""
    aid = str(werk["auftrag"])
    verbraucht = int(werk.get("aufrufe") or 0) - int(werk.get("aufrufe_basis") or 0) + c.gezaehlt_fuer(aid)
    if verbraucht >= aufruf_grenze(_szenen_zahl(werk)):
        raise GrenzeErreicht


def _deckel_melden(c: _Lauf, werk: dict) -> None:
    """Einmal je Werk, Fassung und Basis den Hinweis an den Betreiber (der Server haelt ihn ueber Neustarts)."""
    aid = str(werk["auftrag"])
    schluessel = f"deckel_f{int(werk.get('gliederung_fassung') or 0)}_b{int(werk.get('aufrufe_basis') or 0)}"
    if (aid, schluessel) in c.gedaechtnis["deckel_gemeldet"]:
        return
    c.hinweis(aid, schluessel, SATZ_DECKEL)
    c.gedaechtnis["deckel_gemeldet"].add((aid, schluessel))


def _fragen_lesen(c: _Lauf, werk: dict, system: str, nachricht: str, lesen):
    """Claude fragen und lesen. `lesen(antwort) -> (ergebnis | None, [Fehlersaetze])`. Unbrauchbar: einmal neu fragen
    mit den Fehlersaetzen (vorher Lease erneuern). Jeder Aufruf wird gezaehlt und vorher gegen den Deckel geprueft.
    Rueckgabe (ergebnis, letzte Fehler)."""
    aid = str(werk["auftrag"])
    fehler: list[str] = []
    for versuch in range(2):
        _deckel_pruefen(c, werk)
        if versuch:
            c.warte(NOCH_EINMAL_PAUSE_S)
            c.lease(aid)
            nachricht += ("\n\n# Deine letzte Antwort war nicht brauchbar\n" + antwort[:ANTWORT_MAX]
                          + "\n\n# Fehler\n" + "\n".join(f"- {f}" for f in fehler)
                          + "\nSchreibe die vollständige Antwort neu und behebe diese Fehler.")
        antwort = c.fragen(system, nachricht)
        c.gezaehlt(aid)
        ergebnis, fehler = lesen(antwort)
        if ergebnis is not None:
            return ergebnis, []
    return None, fehler


# --- Schritt 1: Gliederung -----------------------------------------------------------------------

def _quellen_der_gliederung(gliederung: dict) -> list[str]:
    gesehen: list[str] = []
    for s in video_texte.szenen_liste(gliederung):
        for q in s.get("quellen") or []:
            if q not in (video_texte.AUFTRAG, video_texte.KONZEPT) and q not in gesehen:
                gesehen.append(q)
    return gesehen


def _gliederung_schluessel(werk: dict) -> tuple:
    return ("gliederung", str(werk["auftrag"]), int(werk.get("gliederung_fassung") or 0),
            str(werk.get("gliederung_wunsch") or "").strip())


def _gliederung_geparkt(c: _Lauf, werk: dict) -> bool:
    """Zweimal unbrauchbar: aufgegeben (am Server oder, wenn die Meldung scheiterte, im Gedaechtnis) - erst ein
    neuer Wunsch (der den Grund am Server loescht) oder eine neue Fassung bringt einen neuen Versuch."""
    return bool(werk.get("gliederung_aufgegeben")) or _gliederung_schluessel(werk) in c.gedaechtnis["aufgegeben"]


def _eingebaute_wuensche(werk: dict) -> int:
    """Wuensche, die schon in die gespeicherte Gliederung eingebaut sind. Jede gespeicherte Fassung nach der ersten
    baut einen Wunsch ein, also hoechstens `gliederung_fassung - 1`; die Liste `gliederung_wuensche` kann auch den
    neuen, noch nicht gebauten Wunsch enthalten und wird deshalb damit gedeckelt."""
    wuensche = len(werk.get("gliederung_wuensche") or [])
    return max(0, min(wuensche, int(werk.get("gliederung_fassung") or 0) - 1))


def _konzept_pfad(eingabe: dict) -> str | None:
    """eingabe.konzept.pfad: die Konzeptdatei, die Rowboat mit dem Auftrag nennt (relativ zur Rowboat-Ablage).
    Gelesen wird sie nur in `video_kontext.konzept_datei`, das den Pfad auf knowledge/Konzepte/ begrenzt."""
    konzept = eingabe.get("konzept") if isinstance(eingabe, dict) else None
    pfad = konzept.get("pfad") if isinstance(konzept, dict) else None
    return pfad if isinstance(pfad, str) and pfad.strip() else None


def _gliederung(c: _Lauf, werk: dict) -> str | None:
    aid, eingabe = str(werk["auftrag"]), werk.get("eingabe") or {}
    fassung = int(werk.get("gliederung_fassung") or 0)
    wunsch = str(werk.get("gliederung_wunsch") or "").strip()
    schluessel = _gliederung_schluessel(werk)
    if werk.get("gliederung_stand") != "geplant":
        return None
    if _gliederung_geparkt(c, werk):
        return None
    if _ist_reel(werk):                   # Kurzform: vor Konzept-, Budget-, Deckel- und Modellweg
        return _kurzform(c, werk)
    if (not wunsch and not werk.get("gliederung") and fassung == 0
            and aid not in c.gedaechtnis["konzept_verworfen"]):
        # Nur die ERSTE Fassung eines Konzept-Auftrags: eins zu eins aus dem Konzept, ohne Modell.
        aus_konzept = video_texte.gliederung_aus_konzept(eingabe)
        if aus_konzept is not None:
            try:
                return _gliederung_speichern(c, werk, aus_konzept)
            except ApiFehler as e:
                if not 400 <= e.code < 500:       # 5xx: kann voruebergehend sein, wie beim Modellweg
                    raise
                LOG.warning("Gliederung aus dem Konzept abgelehnt: API %s - weiter ueber das Modell", e.code)
                c.gedaechtnis["konzept_verworfen"].add(aid)
        elif eingabe.get("konzept") and aid not in c.gedaechtnis["konzept_gemeldet"]:
            c.gedaechtnis["konzept_gemeldet"].add(aid)          # einmal je Auftrag, nicht in jedem Takt
            LOG.warning("Konzept im Auftrag nicht verwertbar - Gliederung ueber das Modell")
    if c.budget:
        _budget_melden(c, werk)
        return "budget"
    _deckel_pruefen(c, werk)              # schon vor Kontext und Lease: am Deckel kostet ein Takt nichts
    c.lease(aid)
    try:
        auftrag = video_texte.auftragstext(eingabe)
        ktx = c.kontext(str(werk.get("mandant") or ""), auftrag, konzept_pfad=_konzept_pfad(eingabe),
                        stil_mandant=fakten_mandant(werk))
        vorige = werk.get("gliederung") if wunsch and isinstance(werk.get("gliederung"), dict) and werk["gliederung"] else None
        system, nachricht = video_texte.gliederung_prompt(eingabe, ktx, _brief_mit_stil(c, werk), wunsch, vorige,
                                                      _eingebaute_wuensche(werk), aufbau=_aufbau(c, werk))
        geholt = {d.name for d in ktx.dokumente}
        konzept = video_texte.konzepttext(eingabe)
        belegtexte = [auftrag, *([konzept] if konzept else []), *(d.text for d in ktx.dokumente)]   # M11: Zahlen in Titel, Hook, Stufennamen
        gliederung, _ = _fragen_lesen(c, werk, system, nachricht,
                                      lambda a: video_texte.gliederung_lesen(a, geholt, belegtexte, bool(konzept)))
    except BudgetErschoepft:
        _budget_getroffen(c, werk)
        return "budget"
    if gliederung is None:
        c.hinweis(aid, f"gliederung_f{fassung}{_wunsch_zusatz(werk.get('gliederung_wuensche'))}", SATZ_GLIEDERUNG)
        c.aufgeben(lambda: c.api.gliederung_aufgegeben(aid, GRUND_GLIEDERUNG, wunsch), schluessel)
        return "fehler"
    return _gliederung_speichern(c, werk, gliederung)


def _gliederung_speichern(c: _Lauf, werk: dict, gliederung: dict) -> str | None:
    """Die fertige Gliederung ueber die API speichern (ins erste Tor); gemeinsam fuer Modell und Konzept."""
    aid, fassung = str(werk["auftrag"]), int(werk.get("gliederung_fassung") or 0)
    wunsch = str(werk.get("gliederung_wunsch") or "").strip()
    schluessel = _gliederung_schluessel(werk)
    c.lease(aid)                          # die Anfrage kann lange gedauert haben
    try:
        c.api.gliederung(aid, gliederung, _quellen_der_gliederung(gliederung))
    except ApiFehler as e:
        if e.code == 409:                 # die Gliederung ist gerade nicht dran (anderer Stand)
            return None
        if e.code == 422:                 # die API nimmt diese Form nie: aufgeben statt jeden Lauf neu fragen (N4)
            LOG.warning("Gliederung abgelehnt: API 422")
            c.hinweis(aid, f"gliederung_f{fassung}{_wunsch_zusatz(werk.get('gliederung_wuensche'))}", SATZ_GLIEDERUNG)
            c.aufgeben(lambda: c.api.gliederung_aufgegeben(aid, GRUND_GLIEDERUNG, wunsch), schluessel)
            return "fehler"
        raise
    c.selbst(aid)                         # Selbstlauf (112): der Vorschlag wird sofort entschieden
    return "gliederung"


# --- Kurzform: ein Reel aus dem geprueften Konzept, ohne Modell (Stufe B, 23.12.2026) -------------------------
# Traegt die Eingabe ein Objekt `kurzvideo`, baut der Arbeiter Gliederung und Szenen selbst (werkbank_kurzform) und
# gibt sie der API in einem Aufruf. Kein Modell, kein Kontext, kein Budget, kein Deckel; auch eine Szene, die
# spaeter nach `geplant` faellt, geht nie an das Modell (_texte gibt sie mit REEL_SATZ auf).

def _ist_reel(werk: dict) -> bool:
    """`eingabe` ist ein Objekt mit dem Schluessel `kurzvideo` (ob es gueltig ist, prueft erst die Kurzform)."""
    eingabe = werk.get("eingabe")
    return isinstance(eingabe, dict) and "kurzvideo" in eingabe


def _ist_strich(werk: dict) -> bool:
    """Ein Strich-Reel: ein Reel, dessen `kurzvideo` die Form `strich` nennt (werkbank_strich)."""
    return _ist_reel(werk) and werkbank_strich.ist_strich(werk["eingabe"]["kurzvideo"])


def _ist_song(werk: dict) -> bool:
    """Ein Song-Reel: ein Reel, dessen `kurzvideo` die Form `song` nennt (werkbank_song)."""
    return _ist_reel(werk) and werkbank_song.ist_song(werk["eingabe"]["kurzvideo"])


def _figur_gross_fuer(werk: dict, figur: dict | None = None) -> Callable[[int, int], bool]:
    """figur_gross(nr, anzahl) fuer die Pruefung der Kurzform: dieselbe Figur wie spaeter der Render (hochkant, mit
    `anzahl` Szenen im Werk, Bildart slide). figur: die Figur der Marke (_figur), None wie bisher."""
    def gross(nr: int, anzahl: int) -> bool:
        probe = {**werk, "szenen": [{"nr": i} for i in range(1, anzahl + 1)]}
        return _format_und_figur(probe, {"nr": nr, "format": "hoch", "bildart": "slide"}, {"bildart": "slide"},
                                 figur)[1]
    return gross


def _kurzform_bauen(c: _Lauf, werk: dict) -> werkbank_kurzform.Kurzform | None:
    """Pruefen und bauen (werkbank_kurzform.kurzform). Ein Fund wird aufgegeben (Grund am Server, bis ein neuer Wunsch
    oder eine neue Fassung kommt); dann None."""
    aid = str(werk["auftrag"])
    wunsch = str(werk.get("gliederung_wunsch") or "").strip()
    try:
        if _ist_strich(werk):
            return werkbank_strich.kurzform(werk["eingabe"]["kurzvideo"])
        if _ist_song(werk):
            return werkbank_song.kurzform(aid, werk["eingabe"]["kurzvideo"], c.song_holen)
        return werkbank_kurzform.kurzform(aid, werk["eingabe"]["kurzvideo"], _figur_gross_fuer(werk, _figur(c, werk)),
                                          bild_ordner=_ordner_der_marke(werk)[0])
    except (KurzformFehler, ValueError) as f:
        # ValueError: bauen und Pruefung widersprechen sich; der Text ist intern und geht nicht hinaus
        grund = f.satz if isinstance(f, KurzformFehler) else SATZ_UNBAUBAR
        LOG.warning("Kurzform nicht gebaut: %s", type(f).__name__)
        c.aufgeben(lambda: c.api.gliederung_aufgegeben(aid, grund, wunsch), _gliederung_schluessel(werk))
        return None


def _kurzform(c: _Lauf, werk: dict) -> str | None:
    """Reel bauen und abgeben: "gliederung" (angenommen), "fehler" (aufgegeben mit Grund am Server, bis ein neuer
    Wunsch oder eine neue Fassung kommt) oder None (409: das Reel ist gerade nicht dran; oder es wartet auf die Bilder
    seiner Motive oder auf die Person, die seine Figur ist). Ein Fund der Pruefung und ein 422 der API werden
    aufgegeben (SATZ_KURZFORM_ABGELEHNT); andere Fehler der API gehen an _schritt (der naechste Durchlauf versucht
    es), bei 5xx (die Datenbank nahm das Reel nicht an) mit einmal je Auftrag dem Hinweis kurzform_datenbank.

    Nennt das Konzept Motive (Stufe C), werden sie vor dem Bauen bestellt und entschieden (_motive_entscheiden):
    solange eines offen ist und die Frist der Datenbank nicht um ist, gibt der Durchlauf None zurueck, ohne zu schlafen
    und ohne Versuch oder Hinweis; der naechste Durchlauf nimmt das Werk wieder (es steht weiter in `geplant`). Erst
    danach wird mit den geholten Bildern noch einmal gebaut und abgegeben. Ohne Motive wie vorher, ohne weiteren
    Aufruf."""
    aid = str(werk["auftrag"])
    wunsch = str(werk.get("gliederung_wunsch") or "").strip()
    schluessel = _gliederung_schluessel(werk)
    if _ist_strich(werk):                 # keine Figur und keine Bilder der Marke: nur der Schalter zaehlt
        if not werkbank_strich.an():
            return _strich_wartet(c, aid, "aus", werkbank_strich.SATZ_AUS)
    elif _ist_song(werk):                 # ebenso
        if not werkbank_song.an():
            return _song_wartet(c, aid, "aus", werkbank_song.SATZ_AUS)
    elif _figur_fehlt_haelt(_figur(c, werk)) or _ordner_wartet(c, werk):
        # der Plan wird nur einmal gebaut: nicht gegen eine andere Figur als die spaeter gerenderte. Der naechste
        # Durchlauf versucht es (ohne eigenen Hinweis). Schon bestellte Motive laufen weiter (Frist, Holen), damit
        # kein bezahltes Bild ungenutzt verfaellt; bestellt wird dabei nichts
        if _motiv_reel(werk):
            c.lease(aid)
            _motive_verfolgen(c, werk)
        return None
    try:
        k = _kurzform_bauen(c, werk)
    except werkbank_song.SongWartet:
        return _song_wartet(c, aid, "dienst", werkbank_song.SATZ_DIENST)
    if k is None:
        return "fehler"
    liste = werkbank_kurzform.motive_aus(werk["eingabe"]["kurzvideo"])
    gesehen: list[str] = []
    if liste:
        entschieden = _motive_entscheiden(c, werk, liste)
        if not isinstance(entschieden, list):
            return entschieden            # None: warten; "fehler": aufgegeben
        gesehen = entschieden
        k = _kurzform_bauen(c, werk)      # jetzt mit den Bildern im Ordner des Auftrags
        if k is None:
            return "fehler"
    c.lease(aid)
    try:
        c.api.kurzform(aid, k.gliederung, k.szenen)
    except ApiFehler as e:
        if e.code == 409:                 # das Reel ist gerade nicht dran (anderer Stand)
            return None
        if e.code == 422:                 # die API nimmt diese Form nie: aufgeben statt jeden Lauf neu bauen (N4)
            LOG.warning("Kurzform abgelehnt: API 422")
            grund = SATZ_KURZFORM_ABGELEHNT.format(grund=str(e.grund or "")[:200]).rstrip()
            c.aufgeben(lambda: c.api.gliederung_aufgegeben(aid, grund, wunsch), schluessel)
            return "fehler"
        if isinstance(e.code, int) and e.code >= 500 and aid not in c.gedaechtnis["kurzform_datenbank"]:
            # voruebergehend: nichts geparkt, der naechste Durchlauf versucht es; einmal je Auftrag sichtbar
            c.hinweis(aid, "kurzform_datenbank", SATZ_KURZFORM_DATENBANK)
            c.gedaechtnis["kurzform_datenbank"].add(aid)
        raise
    if k.fehlend > 0:
        c.hinweis(aid, "kurzform_bilder_fehlen", hinweis_fehlend(k.fehlend))
    if gesehen:
        _motive_gesehen(c, aid, gesehen)
    c.selbst(aid)                         # Selbstlauf (112): der Vorschlag wird sofort entschieden
    return "gliederung"


# --- Bilder aus Motiven (Stufe C): bestellen, warten ohne zu schlafen, holen ---------------------------------------
# Die Frist rechnet die Datenbank (video_motive: frist_abgelaufen); der Arbeiter rechnet keine Zeit und schlaeft nie.

_MOTIV_OFFEN = ("offen", "in_arbeit")
_MOTIV_DATEI = re.compile(r"m[0-9]{2}-[0-9]-[0-9]{1,3}-[0-9]{1,2}\.jpg")    # wie video_motiv_fertig (120)
GRUND_MOTIVE = "Die Werkbank nahm die Bildaufträge nicht an:"             # 422 beim Anlegen, mit dem Satz der API


def _ganzzahl(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _motive_datenbank(c: _Lauf, aid: str, e: Exception) -> None:
    """Ein 5xx beim Schreiben der Bildauftraege (anlegen, erledigt, abschliessen, einsetzen): voruebergehend, der
    naechste Durchlauf versucht es; einmal je Auftrag sichtbar (wie kurzform_datenbank). Sonst nichts."""
    if (isinstance(e, ApiFehler) and isinstance(e.code, int) and e.code >= 500
            and aid not in c.gedaechtnis["motive_datenbank"]):
        c.hinweis(aid, "kurzform_motive_datenbank", SATZ_MOTIVE_DATENBANK)
        c.gedaechtnis["motive_datenbank"].add(aid)


def _motiv_zeilen(stand) -> list[dict]:
    """Die Zeilen aus dem Stand von `api.motive`; ein Stand ohne Liste ist ein Fehler der API (ValueError, dann
    versucht es der naechste Durchlauf)."""
    zeilen = stand.get("motive") if isinstance(stand, dict) else None
    if not isinstance(zeilen, list):
        raise ValueError("Stand der Bildauftraege ohne Liste")
    return [z for z in zeilen if isinstance(z, dict)]


def _motive_holen(c: _Lauf, aid: str, motive: list[dict], endgueltig: list[str] | None = None) -> list[str]:
    """Jede Zeile `fertig` mit `datei` nach `auftrag_ordner(aid) / motiv_name(abschnitt, bild, fassung)` laden, wenn
    sie dort noch fehlt (ueber die .teil-Datei des Clients; ein Fehler hinterlaesst nichts). Rueckgabe: ids der
    geladenen und schon vorhandenen Zeilen. Eine Zeile, die nicht geladen werden konnte, fehlt in der Rueckgabe und
    bleibt damit ungesehen; ein spaeterer Durchlauf versucht es wieder. Wirft nie.

    Mit der Liste `endgueltig` (nur _motive, nach der Gliederung): eine Zeile, deren Bild nie mehr kommen kann, landet
    dort - 4xx beim Holen, oder `datei` am Server leer und das Bild fehlt hier (dann ohne Aufruf); eine leere `datei`
    mit dem Bild hier zaehlt als vorhanden. Ohne die Liste gilt das bisherige Verhalten (Gliederung)."""
    try:
        ordner = werkbank_ablage.auftrag_ordner(aid)
    except ValueError:
        LOG.warning("Motivbilder: Kennung des Auftrags passt nicht")
        return []
    ids: list[str] = []
    for m in motive:
        if not isinstance(m, dict) or m.get("stand") != "fertig":
            continue
        mid, datei = m.get("id"), m.get("datei")
        a, b, f = m.get("abschnitt"), m.get("bild"), m.get("fassung")
        ohne_datei = endgueltig is not None and datei in (None, "")
        datei_ok = ohne_datei or (isinstance(datei, str) and _MOTIV_DATEI.fullmatch(datei) is not None)
        if not (isinstance(mid, str) and mid and datei_ok and _ganzzahl(a) and _ganzzahl(b) and _ganzzahl(f)):
            LOG.warning("Motivbild mit unpassenden Angaben")
            continue
        try:
            ziel = ordner / werkbank_kurzform.motiv_name(a, b, f)
            if not ziel.is_file():
                if ohne_datei:              # am Server weg: kein Aufruf, es kommt nie mehr
                    endgueltig.append(mid)
                    continue
                ordner.mkdir(parents=True, exist_ok=True)
                c.api.motiv_holen(aid, datei, ziel)
        except Exception as e:  # noqa: BLE001 - ein Bild, das nicht kommt, haelt die anderen nicht auf
            LOG.warning("Motivbild holen scheiterte: %s", type(e).__name__)
            if endgueltig is not None and _endgueltig(e):
                endgueltig.append(mid)
            continue
        ids.append(mid)
    return ids


def _motive_entscheiden(c: _Lauf, werk: dict, liste: list[dict]) -> list[str] | str | None:
    """Die Motive bestellen (wiederholbar) und ihren Stand lesen. Rueckgabe:

    - None: warten. Ein Motiv ist offen und die Frist ist nicht um; oder ein fertiges Bild liess sich vor der Frist
      nicht holen; oder die Datenbank nimmt die Bestellung gerade nicht an (409, anderer Stand; einmal je Werk der
      Hinweis SATZ_MOTIVE_BESTELLEN).
    - "fehler": 422 beim Anlegen, aufgegeben mit Grund am Server.
    - sonst die ids, die nach dem Setzen des Reels als gesehen gemeldet werden: geholte Bilder und gescheiterte.

    Ist die Frist um und noch etwas offen, werden die offenen beendet (abschliessen) und der Stand neu gelesen; wurde
    nie ein Motiv abgeholt, einmal der Hinweis SATZ_BILDERZEUGUNG. Andere Fehler der API gehen an _schritt."""
    aid = str(werk["auftrag"])
    c.lease(aid)
    try:
        c.api.motive_anlegen(aid, liste)
    except ApiFehler as e:
        if e.code == 409:                 # warten; ohne Zeilen gibt es keine Frist, also einmal je Werk ein Hinweis
            LOG.warning("Bildauftraege nicht angelegt: API 409")
            if aid not in c.gedaechtnis["motive_abgelehnt"]:
                c.hinweis(aid, "kurzform_motive_bestellen", SATZ_MOTIVE_BESTELLEN)
                c.gedaechtnis["motive_abgelehnt"].add(aid)
            return None
        if e.code == 422:                 # wie N4: nie wieder gleich, also aufgeben statt jeden Lauf neu bestellen
            LOG.warning("Bildauftraege abgelehnt: API 422")
            grund = f"{GRUND_MOTIVE} {str(e.grund or '')[:200]}".rstrip()
            wunsch = str(werk.get("gliederung_wunsch") or "").strip()
            c.aufgeben(lambda: c.api.gliederung_aufgegeben(aid, grund, wunsch), _gliederung_schluessel(werk))
            return "fehler"
        _motive_datenbank(c, aid, e)      # 5xx: an _schritt, der naechste Durchlauf bestellt wieder
        raise
    return _motive_verfolgen(c, werk)


def _motive_verfolgen(c: _Lauf, werk: dict) -> list[str] | None:
    """Die schon bestellten Motive weiterverfolgen, ohne etwas zu bestellen: Stand lesen, nach der Frist die offenen
    beenden, fertige Bilder holen. Rueckgabe wie _motive_entscheiden (None: warten; sonst die ids). Ohne bestellte
    Motive liest es nur den Stand. Andere Fehler der API gehen an _schritt."""
    aid = str(werk["auftrag"])
    stand = c.api.motive(aid)
    zeilen = _motiv_zeilen(stand)
    abgelaufen = stand.get("frist_abgelaufen") is True
    if any(z.get("stand") in _MOTIV_OFFEN for z in zeilen):
        if not abgelaufen:
            return None
        try:
            c.api.motive_abschliessen(aid)
        except ApiFehler as e:
            # 4xx aendert sich durch Wiederholen nicht: die Frist ist um, also mit dem bauen, was da ist (offene
            # Bilder fehlen im Reel und bleiben ungesehen). 5xx und Netz gehen an _schritt (naechster Durchlauf).
            if not _endgueltig(e):
                _motive_datenbank(c, aid, e)
                raise
            LOG.warning("Bildauftraege beenden abgelehnt: API %s", e.code)
        if stand.get("vergeben") is not True:
            c.hinweis(aid, "kurzform_bilderzeugung", SATZ_BILDERZEUGUNG)
        zeilen = _motiv_zeilen(c.api.motive(aid))     # ein Bild kann noch vor dem Beenden fertig geworden sein
    geholt = _motive_holen(c, aid, zeilen)
    fertige = [z.get("id") for z in zeilen if z.get("stand") == "fertig"]
    if not abgelaufen and any(i not in geholt for i in fertige):
        return None
    gescheitert = [z["id"] for z in zeilen
                   if z.get("stand") == "gescheitert" and isinstance(z.get("id"), str) and z["id"]]
    return geholt + gescheitert


def _motive_gesehen(c: _Lauf, aid: str, ids: list[str], fassung_von: dict | None = None) -> None:
    """Die Bildauftraege als gesehen melden. Scheitert das voruebergehend, wird es nachgemeldet (N1); das gesetzte
    Reel kostet es nicht. Lehnt die API endgueltig ab (4xx), merkt sich der Prozess je Motiv und Fassung, dass es
    gemeldet ist (`motive_abgewiesen`): _motive meldet es dann nicht in jedem Durchlauf neu. Ohne `fassung_von`
    (Gliederung) gilt Fassung 1 - "Bild neu" gibt es erst nach der Gliederung (video_motiv_neu, 120)."""
    melden = lambda: c.api.motive_erledigt(aid, ids)    # noqa: E731
    try:
        melden()
    except Exception as e:  # noqa: BLE001
        LOG.warning("Bildauftraege als gesehen melden scheiterte: %s", type(e).__name__)
        if not _endgueltig(e):
            c.gedaechtnis["meldungen_offen"][("motive_erledigt", aid)] = melden
            _motive_datenbank(c, aid, e)
        else:
            c.gedaechtnis["motive_abgewiesen"].update((aid, i, (fassung_von or {}).get(i, 1)) for i in ids)


# --- "Bild neu" nach der Gliederung: neues Bild einsetzen (Stufe C) -----------------------------------------------
# Der Betreiber bestellt ein Bild eines fertigen Reels neu (video_motiv_neu, 120). Der Auftrag steht dann wieder in
# der Werkbank, waehrend alle Szenen fertig sein koennen. _motive gibt ihn nicht weiter (_fertig), solange ein Motiv
# offen oder in Arbeit ist oder ein fertiges Bild noch nicht eingesetzt ist. frist_abgelaufen gilt nur vor der
# Gliederung und wird hier nicht gelesen. Eingesetzt in eine fertige Szene, setzt die Datenbank ton_aus_variante:
# _erzeugen rendert die Szene dann aus dem behaltenen Ton (_ton_wiederverwenden), ohne neu zu sprechen.

def _motiv_reel(werk: dict) -> bool:
    """Ein Reel, dessen Konzept Motive nennt: nur fuer solche Reels gibt es Bildauftraege, den Ordner des Auftrags
    und den behaltenen Ton. Wirft nie."""
    try:
        return _ist_reel(werk) and bool(werkbank_kurzform.motive_aus(werk["eingabe"]["kurzvideo"]))
    except Exception:  # noqa: BLE001 - ein unlesbares Konzept hat keine Motive
        return False


def _szene_mit_abschnitt(werk: dict, abschnitt: int) -> dict | None:
    """Die Szene des Werks, deren `vorgabe` den Abschnitt `abschnitt` nennt (bauen packt jeden Abschnitt in genau eine
    Szene), oder None."""
    for s in werk.get("szenen") or []:
        vorgabe = s.get("vorgabe") if isinstance(s, dict) else None
        if isinstance(vorgabe, list) and any(isinstance(v, dict) and v.get("nr") == abschnitt
                                             and _ganzzahl(v.get("nr")) for v in vorgabe):
            return s
    return None


def _zeigt(bild, datei: str) -> bool:
    """Nennt der gespeicherte Bildplan einer Szene genau diese Datei?"""
    schritte = bild.get("schritte") if isinstance(bild, dict) else None
    return isinstance(schritte, list) and any(isinstance(s, dict) and s.get("datei") == datei for s in schritte)


def _bild_neu_gescheitert(c: _Lauf, aid: str, zeile: dict) -> None:
    """Einmal je Motiv und Fassung (der Schluessel haelt es auch am Server) SATZ_BILD_NEU_GESCHEITERT."""
    mid, fassung = str(zeile.get("id")), zeile.get("fassung")
    if not (_ganzzahl(fassung) and _ganzzahl(zeile.get("abschnitt"))):
        return
    schluessel = f"motiv_neu_{mid[:8].lower()}_f{fassung}"
    if (aid, schluessel) in c.gedaechtnis["bild_neu_gemeldet"]:
        return
    c.hinweis(aid, schluessel, SATZ_BILD_NEU_GESCHEITERT.format(abschnitt=zeile["abschnitt"]))
    c.gedaechtnis["bild_neu_gemeldet"].add((aid, schluessel))


def _bild_kommt_nie(c: _Lauf, aid: str, zeile: dict) -> None:
    """Ein fertiges Bild, das nie mehr eingesetzt werden kann (Holen oder Einsetzen endgueltig abgelehnt): ein neu
    bestelltes Bild (Fassung ab 2) mit SATZ_BILD_NEU_GESCHEITERT, ein Bild der ersten Fassung mit dem Satz der
    Gliederung zu fehlenden Bildern (hinweis_fehlend(1): an seiner Stelle bleibt das Ersatzbild). Einmal je Motiv
    und Fassung."""
    fassung = zeile.get("fassung")
    if _ganzzahl(fassung) and fassung >= 2:
        _bild_neu_gescheitert(c, aid, zeile)
        return
    schluessel = f"motiv_fehlt_{str(zeile.get('id'))[:8].lower()}_f{fassung}"
    if (aid, schluessel) in c.gedaechtnis["bild_neu_gemeldet"]:
        return
    c.hinweis(aid, schluessel, hinweis_fehlend(1))
    c.gedaechtnis["bild_neu_gemeldet"].add((aid, schluessel))


def _motiv_pfad(z: dict) -> str:
    """Wie die Szene ein Motivbild nennt: auftrag/m<aa>-<b>-f<F>.jpg."""
    return f"{video_bild.AUFTRAG}/{werkbank_kurzform.motiv_name(z['abschnitt'], z['bild'], z['fassung'])}"


def _motive(c: _Lauf, werk: dict) -> str | None:
    """Neue Bilder eines Reels nach der Gliederung. Ohne Reel mit Motiven oder vor der Gliederung sofort None, ohne
    Aufruf. Sonst wird der Stand gelesen (nur Zeilen mit erledigt falsch zaehlen):

    - gescheitert, neu bestellt (Fassung ab 2): der Hinweis, dann als gesehen gemeldet; das alte Bild bleibt. Die
      erste Fassung gehoert der Gliederung (dort Hinweis und Nachmelden) und bleibt hier unberuehrt.
    - fertig: in jedem Durchlauf werden alle fertigen Bilder geholt, die hier fehlen. Ist ein neues Bild am Server
      endgueltig weg (4xx beim Holen, leere `datei`), der Hinweis (_bild_kommt_nie) und gesehen; das alte Bild
      bleibt. Nennt keine Szene den Abschnitt, gesehen (kann nie gezeigt werden). Zeigt die Szene genau diese Datei
      schon, nur gesehen; sonst das Reel neu bauen (werkbank_kurzform.bauen) und je betroffener Szene einmal
      motiv_einsetzen mit dem neuen Bild der Szene. true -> "motiv" (der Rest dieses Werks ruht bis zum naechsten
      Durchlauf, sein Stand ist veraltet); false, Holen oder Einsetzen mit 5xx/Netz -> spaeter wieder; Einsetzen
      mit 4xx -> wie oben endgueltig.
    - offen oder in_arbeit: warten, ohne Versuch und ohne zu schlafen. Ist ein neu bestelltes Bild (Fassung ab 2)
      offen, einmal je Durchlauf abschliessen (_neu_bestellt_abschliessen: die Datenbank entscheidet die Frist).

    Solange etwas wartet oder der Stand nicht lesbar ist, bleibt der Auftrag in `c.motive_offen`: _fertig gibt ihn
    nicht weiter (fuegt nicht zusammen). Rueckgabe "motiv" oder None; ein Fehler beim Lesen geht an _schritt."""
    if not _motiv_reel(werk) or werk.get("gliederung_stand") == "geplant":
        return None
    aid = str(werk["auftrag"])
    c.motive_offen.add(aid)                 # fail-closed: erst ein gelesener, erledigter Stand gibt das Werk frei
    zeilen = _motiv_zeilen(c.api.motive(aid))
    wartet = any(z.get("stand") in _MOTIV_OFFEN for z in zeilen)
    if any(z.get("stand") == "offen" and _ganzzahl(z.get("fassung")) and z["fassung"] >= 2 for z in zeilen):
        _neu_bestellt_abschliessen(c, aid)
    abgewiesen = c.gedaechtnis["motive_abgewiesen"]     # gemeldet, aber endgueltig abgelehnt: gilt als gesehen
    neu = [z for z in zeilen if z.get("erledigt") is not True and isinstance(z.get("id"), str) and z["id"]
           and (aid, z["id"], z.get("fassung")) not in abgewiesen]
    gesehen: list[str] = []
    for z in neu:
        # die erste Fassung gehoert der Gliederung (Hinweis kurzform_bilder_fehlen, Nachmelden dort): hier nur
        # ein neu bestelltes Bild (Fassung ab 2)
        if z.get("stand") == "gescheitert" and _ganzzahl(z.get("fassung")) and z["fassung"] >= 2:
            _bild_neu_gescheitert(c, aid, z)
            gesehen.append(z["id"])
    fertig = [z for z in neu if z.get("stand") == "fertig"]
    je_szene: dict[str, tuple[dict, list[dict]]] = {}
    # in jedem Durchlauf alle fertigen Bilder des Auftrags (nur fehlende werden geladen, sonst nur ein Blick auf die
    # Datei): das neue Reel und jedes neue Rendern brauchen auch die alten, und das Aufraeumen kann sie entfernt haben
    # je Auftrag, Motiv UND Fassung als endgueltig weg erkannt: diese Fassung nie wieder fragen; ein neues "Bild neu"
    # (Fassung + 1, dieselbe id) wird wieder geholt
    weg = c.gedaechtnis["motiv_weg"]
    ist_weg = lambda z: (aid, z.get("id"), z.get("fassung")) in weg    # noqa: E731
    nie: list[str] = []
    geholt = set(_motive_holen(c, aid, [z for z in zeilen if z.get("stand") == "fertig" and not ist_weg(z)], nie))
    weg.update((aid, z["id"], z.get("fassung")) for z in zeilen if z.get("id") in nie)
    for z in fertig:
        if z["id"] in nie or ist_weg(z):    # in diesem oder einem frueheren Durchlauf (dann scheiterte das Melden)
            _bild_kommt_nie(c, aid, z)      # am Server endgueltig weg: Hinweis, gesehen, das alte Bild bleibt
            gesehen.append(z["id"])
            continue
        if z["id"] not in geholt:
            wartet = True                   # 5xx oder Netz: ein spaeterer Durchlauf holt es wieder
            continue
        szene = _szene_mit_abschnitt(werk, z["abschnitt"])
        datei = _motiv_pfad(z)
        if szene is None or not _ganzzahl(szene.get("nr")):
            LOG.warning("Motivbild ohne passende Szene - als gesehen gemeldet")    # keine Szene kann es je zeigen
            gesehen.append(z["id"])
        elif _zeigt(szene.get("bild"), datei):
            gesehen.append(z["id"])         # schon eingesetzt (etwa wenn das Melden scheiterte): nicht noch einmal
        else:
            je_szene.setdefault(str(szene.get("id")), (szene, []))[1].append(z)
    gesetzt = False
    if je_szene:
        neues = werkbank_kurzform.bauen(aid, werk["eingabe"]["kurzvideo"])
        for sid, (szene, liste) in je_szene.items():
            ergebnis = _motiv_einsetzen(c, aid, sid, szene, liste, neues)
            if ergebnis is True:
                gesetzt = True
            elif ergebnis is False:
                wartet = True
            else:
                gesehen += ergebnis         # endgueltig abgelehnt: gemeldet, das alte Bild bleibt
    if gesehen:
        _motive_gesehen(c, aid, gesehen, {z["id"]: z.get("fassung") for z in neu})
    if not wartet and not gesetzt:
        c.motive_offen.discard(aid)
    return "motiv" if gesetzt else None


def _neu_bestellt_abschliessen(c: _Lauf, aid: str) -> None:
    """Ein neu bestelltes Bild (Fassung ab 2) ist offen: die Datenbank beendet es, wenn seine Frist um ist
    (video_motive_abschliessen, 14 Minuten ab "Bild neu"; der Arbeiter rechnet keine Zeit und schlaeft nicht). Einmal
    je Durchlauf und Auftrag, die Zahl wird nicht gebraucht und der Stand nicht neu gelesen: der naechste Durchlauf
    sieht es als gescheitert (Hinweis, gesehen, das alte Bild bleibt). Ein Fehler kostet den Durchlauf nicht; der
    naechste fragt wieder (5xx: einmal je Auftrag der Hinweis). Wirft nie."""
    try:
        c.api.motive_abschliessen(aid)
    except Exception as e:  # noqa: BLE001
        LOG.warning("Neu bestelltes Bild beenden scheiterte: %s", type(e).__name__)
        _motive_datenbank(c, aid, e)


def _motiv_einsetzen(c: _Lauf, aid: str, sid: str, szene: dict, zeilen: list[dict],
                     neues: werkbank_kurzform.Kurzform) -> bool | list[str]:
    """Das neue Bild der Szene (aus dem neu gebauten Reel) einsetzen. True = eingesetzt; False = spaeter wieder
    (die Szene nimmt es gerade nicht, das Bild fehlt im neuen Plan, oder ein voruebergehender Fehler); eine Liste =
    endgueltig abgelehnt (4xx): je Motiv der Hinweis, die ids gehen als gesehen zurueck. Wirft nie."""
    nr = szene["nr"]
    ids = [z["id"] for z in zeilen]
    bild = neues.szenen[nr - 1].get("bild") if 1 <= nr <= len(neues.szenen) else None
    if not all(_zeigt(bild, _motiv_pfad(z)) for z in zeilen):
        LOG.warning("Neues Bild fehlt im neu gebauten Plan der Szene %d - spaeter wieder", nr)
        return False
    try:
        return c.api.motiv_einsetzen(sid, bild, ids) is True
    except Exception as e:  # noqa: BLE001 - ein Bild, das nicht kommt, haelt die anderen Szenen nicht auf
        LOG.warning("Bild einsetzen scheiterte: %s", type(e).__name__)
        if not _endgueltig(e):
            _motive_datenbank(c, aid, e)
            return False
    for z in zeilen:
        _bild_kommt_nie(c, aid, z)
    return ids


def _reel_szenen_aufgeben(c: _Lauf, werk: dict) -> None:
    """Jede Szene eines Reels in `geplant` (noch nicht aufgegeben) einmal mit REEL_SATZ aufgeben: ein Reel wird im
    Konzept geaendert, nie hier ueber das Modell."""
    for s in werk.get("szenen") or []:
        sid, wunsch = str(s.get("id")), str(s.get("wunsch") or "")
        if (s.get("stand") != "geplant" or s.get("aufgegeben")
                or ("szene", sid, wunsch) in c.gedaechtnis["aufgegeben"]):
            continue
        c.aufgeben(lambda sid=sid, wunsch=wunsch: c.api.szene_aufgegeben(sid, REEL_SATZ, wunsch),
                   ("szene", sid, wunsch))


def _reel_laenge_pruefen(c: _Lauf, werk: dict) -> None:
    """Nach dem Zusammenfuegen eines Reels: weicht die Summe der Szenendauern um mehr als ein Viertel von
    kurzvideo.sekunden ab, ein Hinweis an den Betreiber (ohne Neubau). Ohne lesbare Zahlen nichts. Wirft nie."""
    try:
        soll = werk["eingabe"]["kurzvideo"].get("sekunden")
        dauern = [s.get("dauer_s") for s in werk.get("szenen") or [] if isinstance(s, dict)]
        if (not isinstance(soll, (int, float)) or isinstance(soll, bool) or soll <= 0 or not dauern
                or not all(isinstance(d, (int, float)) and not isinstance(d, bool) for d in dauern)):
            return
        ist = sum(dauern)
        if abs(ist - soll) > soll / 4:
            soll_text = int(soll) if float(soll).is_integer() else soll     # 30.0 heisst "30"
            c.hinweis(str(werk["auftrag"]), "kurzform_laenge", SATZ_LAENGE.format(ist=round(ist), soll=soll_text))
    except Exception as e:  # noqa: BLE001 - der Hinweis darf das fertige Video nicht kosten
        LOG.warning("Laenge des Reels nicht pruefbar: %s", type(e).__name__)


# --- Schritt 2: Szenentexte ----------------------------------------------------------------------

def _belege(szene: dict) -> list[dict]:
    """Die gepruefte Zuordnung Aussage -> Quelle der Szene (I3), so wie die API sie nimmt."""
    return [{"aussage": b["aussage"].strip(), "quelle": b["quelle"].strip()} for b in szene.get("belege") or []
            if isinstance(b, dict) and isinstance(b.get("aussage"), str) and b["aussage"].strip()
            and isinstance(b.get("quelle"), str) and b["quelle"].strip()]


def _belegquellen(szene: dict) -> list[str]:
    gesehen: list[str] = []
    for b in _belege(szene):
        if b["quelle"] not in gesehen:
            gesehen.append(b["quelle"])
    return gesehen


def _ziel_fuer(zeilen: list[dict], ziel: int | None) -> int | None:
    """Das Laengenziel gilt nur fuer neue Szenen: bei einer zurueckgegebenen geht der Wunsch vor ("kürzer", nur
    ein neues Bild)."""
    return None if any(z.get("rueckgabe_von") for z in zeilen) else ziel


def _szenen_fragen(c: _Lauf, werk: dict, ktx, zeilen: list[dict], fehler_je_nr: dict[int, list[str]] | None,
                   ziel: int | None = None):
    """Eine Frage fuer bis zu BLOCK Szenen. Rueckgabe {nr: Szene} der lesbaren Antwort ({} bei Muell).
    Mit `fehler_je_nr` ist es die Nachfrage: Fehlersaetze und die bisherigen Szenen gehen mit. `ziel` ist das
    Laengenziel je Szene (Woerter) oder None; mit einer zurueckgegebenen Szene im Stapel faellt es weg."""
    ziel = _ziel_fuer(zeilen, ziel)
    bild_ordner, code_ordner = _ordner_der_marke(werk)       # None (alle wie bisher) ohne Schalter
    system, nachricht = video_texte.szenen_prompt(werk.get("eingabe") or {}, werk.get("gliederung") or {},
                                                  zeilen, ktx, _brief_mit_stil(c, werk), ziel=ziel,
                                                  bild_ordner=bild_ordner, code_ordner=code_ordner)
    if fehler_je_nr:
        zeilen_text = "\n".join(f"Szene {nr}: " + " ".join(f) for nr, f in sorted(fehler_je_nr.items()))
        nachricht += ("\n\n# Deine letzte Antwort war bei diesen Szenen nicht brauchbar\n" + zeilen_text
                      + "\nSchreibe genau diese Szenen vollständig neu und behebe die Fehler.")
    aid = str(werk["auftrag"])
    _deckel_pruefen(c, werk)
    antwort = c.fragen(system, nachricht)
    c.gezaehlt(aid)
    gelesen = video_texte.szenen_lesen(antwort) or []
    return {s["nr"]: s for s in gelesen}


def _anrede_der_szene(v: Vorgaben | None, werk: dict, zeile: dict) -> str | None:
    """Die Anrede, auf die der neue Text der Szene geprueft wird; None = nicht pruefen. Was der Betreiber selbst gesagt
    oder schon bekommen hat, geht der Vorgabe vor: sein Wunsch zur Szene, die vorige Fassung (ein frueherer Wunsch hat
    ihre Anrede geaendert), ohne Konzept der Auftrag und die Wuensche zur Gliederung, und ein Konzept ohne eigene
    Steuerung, dessen Hook oder Schluss anders anredet. Wirft nie."""
    if v is None:
        return None
    anrede, nennt = v.steuerung["anrede"], video_anrede.wunsch_nennt_anrede
    if nennt(zeile.get("wunsch")):
        return None
    if zeile.get("rueckgabe_von") and video_anrede.anrede_fehler(zeile.get("sprechtext"), anrede):
        return None
    werk = werk if isinstance(werk, dict) else {}
    eingabe = werk.get("eingabe") if isinstance(werk.get("eingabe"), dict) else {}
    konzept = eingabe.get("konzept")
    if konzept and isinstance(konzept, dict):
        anders = not video_steuerung.gueltig(konzept.get("steuerung")) and any(
            video_anrede.anrede_fehler(konzept.get(feld), anrede) for feld in ("hook", "abschluss"))
    else:
        wuensche = werk.get("gliederung_wuensche")
        texte = [w.get("text") for w in (wuensche if isinstance(wuensche, list) else []) if isinstance(w, dict)]
        anders = any(nennt(t) for t in (eingabe.get("beschreibung"), werk.get("gliederung_wunsch"), *texte))
    return None if anders else anrede


def _bewerten(zeile: dict, szene: dict | None, auftrag: str, ktx, konzept: str = "",
              werk: dict | None = None, figur: dict | None = None, anrede: str | None = None) -> list[str]:
    """Fehlersaetze einer Szene. `anrede` kommt aus _anrede_der_szene (None = nicht pruefen); sie gilt nicht fuer einen
    alten Text, zu dem nur das Bild neu ist."""
    if szene is None:
        return ["Die Szene fehlt in der Antwort oder ist nicht lesbar."]
    if zeile.get("rueckgabe_von") == "clip" and szene.get("aendert_text") is False:
        szene["sprechtext"] = str(zeile.get("sprechtext") or "")     # nur das Bild ist neu: der Text bleibt, wie er war
        anrede = None
    # Code-Folien: die Zeilen kommen aus der Datei, nicht vom Modell (vor der Pruefung, damit die Form stimmt);
    # Bildschirm-Folien: das genannte Bild muss es in einem freigegebenen Bildordner geben (mit Schalter nur in den
    # Ordnern der Marke, _ordner_der_marke; sonst alle wie bisher)
    bild_ordner, code_ordner = _ordner_der_marke(werk)
    return (video_code.aufloesen(szene, code_ordner) + video_bild.aufloesen(szene, bild_ordner)
            + video_texte.szene_pruefen(szene, auftrag, ktx, konzept, *_format_und_figur(werk, zeile, szene, figur),
                                        anrede=anrede))


def _format_und_figur(werk: dict | None, zeile: dict, szene: dict, figur: dict | None = None) -> tuple[str, bool]:
    """Format und grosse Figur, mit denen die Szene spaeter gerendert wird (wie in _erzeugen): das Format der
    Zeile, die Figur aus erklaer_rahmen (mit der Figur der Marke `figur`, siehe _figur) mit der Bildart der Antwort;
    gross nur, wenn es ihre Bilder gibt (video_slides.figur_von, wie der Render). Quer zaehlt die Figur fuer die
    Pruefung nicht, darum wird der Rahmen nur hochkant bestimmt."""
    format_ = video_slides.format_von(zeile)
    if format_ != "hoch" or not isinstance(werk, dict):
        return format_, False
    rahmen = erklaer_rahmen(werk, {**zeile, "bildart": szene.get("bildart")}, figur)
    return format_, bool(rahmen and rahmen.get("figur_gross") and video_slides.figur_von(rahmen))


def _abgeben(c: _Lauf, aid: str, zeile: dict, szene: dict) -> bool | list[str]:
    """Eine bestandene Szene an ihr Tor geben. True = angenommen; False = die API nahm sie nicht (Stand hat sich
    geaendert). Eine Liste = 422: die API nimmt diese Form nie an. Das zaehlt wie eine durchgefallene Pruefung
    (Nachfrage, dann Aufgabe mit sichtbarem Grund) - sonst wuerde die Szene jeden Lauf neu erfragt (N4).
    Higgsfield ist fest aus (112): ein Uebergang higgsfield geht als blende hinaus."""
    sid = str(zeile["id"])
    try:
        if zeile.get("rueckgabe_von") == "clip" and szene.get("aendert_text") is False:
            c.api.szene_bild(sid, szene["bildart"], szene["bild"], _belegquellen(szene), _belege(szene))
        else:
            uebergang = "blende" if szene["uebergang"] == "higgsfield" else szene["uebergang"]
            c.api.szene_text(sid, {"sprechtext": szene["sprechtext"], "bildart": szene["bildart"], "bild": szene["bild"],
                                   "uebergang": uebergang, "quellen": _belegquellen(szene),
                                   "belege": _belege(szene)})
    except ApiFehler as e:
        LOG.warning("Szene abgelehnt: API %s", e.code)
        if e.code == 422:
            return [f"{ABGELEHNT} {str(e.grund or '')[:200]}".rstrip()]
        return False
    c.selbst(aid)                         # Selbstlauf (112): der Vorschlag wird sofort entschieden
    return True


def _abgeben_oder_durchfallen(c: _Lauf, aid: str, zeile: dict, szene: dict, durchgefallen: list) -> int:
    """1, wenn die Szene am Tor ist; ein 422 kommt mit seinem Satz zu den Durchfallern."""
    r = _abgeben(c, aid, zeile, szene)
    if isinstance(r, list):
        durchgefallen.append((zeile, r))
        return 0
    return int(r)


# Art des Problems aus den Fehlersaetzen von `szene_pruefen` (Regel 1-4 Quellen, 5 Laenge, 6 Bild). Die Saetze
# tragen kein Regelkennzeichen; sie werden an ihren festen Wendungen erkannt, alles Unbekannte bleibt neutral.
ABGELEHNT = "Die Werkbank nahm die Szene nicht an:"   # 422 der API (N4), geht an die Nachfrage
_QUELLE = re.compile(r"Quelle|Beleg|belege")
_LAENGE = re.compile(r"^Der Sprechtext (hat|fehlt)")
_BILD = re.compile(r"Bildart|Übergang|Bildplan|Ein Bild braucht|^Schritt \d|ab_satz|Bild")
SAETZE_PROBLEM = {
    "viele": "Szene {nr}: Zu viele Aussagen – bitte Wunsch ergänzen.",
    "aussage": "Szene {nr}: Eine Aussage ist zu lang – bitte Wunsch ergänzen.",
    "quellname": "Szene {nr}: Ein Quellenname ist zu lang – bitte Material prüfen.",
    "quelle": "Szene {nr}: Quelle fehlt – bitte Material ergänzen.",
    "laenge": "Szene {nr}: Der Text passt nicht in die Länge – bitte Wunsch ergänzen.",
    "bild": "Szene {nr}: Die Bildschritte ließen sich nicht bauen – bitte Wunsch ergänzen.",
    "anrede": "Szene {nr}: Die Anrede passt nicht zur Vorgabe – bitte Wunsch ergänzen.",
    "text": "Szene {nr} ließ sich nicht schreiben – bitte Wunsch ergänzen.",
}
# Vorne die Saetze mit festem Anfang (Grenzen der API, 422): sie nennen "Beleg"/"Quelle" und gingen sonst als
# "Quelle fehlt" durch. Ein 422 ist neutral ("text"), sein API-Text geht nur an die Nachfrage.
_ANFAENGE = (("viele", video_texte.GRENZE_VIELE), ("aussage", video_texte.GRENZE_AUSSAGE),
             ("quellname", video_texte.GRENZE_QUELLE), ("text", ABGELEHNT))


def _problem(fehler: list[str]) -> tuple[str, str]:
    """(Art, Satz mit {nr}) nach der ersten Regel, die gescheitert ist: Grenzen und 422 vor Quelle vor Laenge vor
    Bild vor Anrede. Die Saetze zur Anrede zitieren den Sprechtext, darum zaehlen sie bei den anderen Regeln nicht."""
    zur_anrede = [f for f in fehler if f.startswith(video_anrede.ANFANG)]
    fehler = [f for f in fehler if f not in zur_anrede]
    for art, anfang in _ANFAENGE:
        if any(f.startswith(anfang) for f in fehler):
            return art, SAETZE_PROBLEM[art]
    for art, muster in (("quelle", _QUELLE), ("laenge", _LAENGE), ("bild", _BILD)):
        if any(muster.search(f) for f in fehler):
            return art, SAETZE_PROBLEM[art]
    art = "anrede" if zur_anrede else "text"
    return art, SAETZE_PROBLEM[art]


def _fertige_folgen(werk: dict) -> dict[int, list[str]]:
    """Vorlagen-Folgen der Szenen, deren Text schon am Tor ist (nicht mehr `geplant`) und die ein Bild haben: die
    Szene direkt vor einem Block zaehlt bei der Pruefung ueber den Block mit."""
    folgen: dict[int, list[str]] = {}
    for s in werk.get("szenen") or []:
        nr = s.get("nr") if isinstance(s, dict) else None
        if isinstance(nr, int) and not isinstance(nr, bool) and s.get("stand") != "geplant":
            folge = video_texte.vorlagen_folge(s)
            if folge:
                folgen[nr] = folge
    return folgen


def _texte(c: _Lauf, werk: dict) -> str | None:
    if werk.get("gliederung_stand") != "text_ok":
        return None
    if _ist_reel(werk):                   # Kurzform: kein Modell, auch nicht fuer eine Szene in `geplant`
        _reel_szenen_aufgeben(c, werk)
        return None
    aid = str(werk["auftrag"])
    zeilen = [s for s in werk.get("szenen") or [] if s.get("stand") == "geplant" and not s.get("aufgegeben")
              and ("szene", str(s.get("id")), str(s.get("wunsch") or "")) not in c.gedaechtnis["aufgegeben"]]
    if not zeilen:
        return None
    if _ordner_wartet(c, werk):
        # mit Schalter und nie zugeteilten Ordnern: welche Bilder und welcher Code gelten, steht noch nicht fest
        return None
    if _figur_fehlt_haelt(_figur(c, werk)):
        # gegen welche Figur die Texte zu pruefen sind, steht noch nicht fest: der naechste Durchlauf versucht es
        return None
    if c.budget:
        _budget_melden(c, werk)
        return "budget"
    _deckel_pruefen(c, werk)              # schon vor Kontext und Lease: am Deckel kostet ein Takt nichts
    c.lease(aid)
    auftrag = video_texte.auftragstext(werk.get("eingabe") or {})
    konzept = video_texte.konzepttext(werk.get("eingabe") or {})
    ziel = video_texte.ziel_woerter(werk.get("eingabe") or {}, len(werk.get("szenen") or []))   # None ohne minuten
    abgegeben = 0
    durchgefallen: list[tuple[dict, list[str]]] = []
    # Szenen, die nur die Pruefung ueber den Block zurueckschickte: ihre erste Antwort hat `_bewerten` bestanden
    # und bleibt als Ersatz, falls die Nachfrage nichts Abgebbares bringt. Diese Pruefung gibt nie eine Szene auf.
    ersatz: dict[str, dict] = {}
    try:
        ktx = c.kontext(str(werk.get("mandant") or ""), auftrag,
                        konzept_pfad=_konzept_pfad(werk.get("eingabe") or {}), stil_mandant=fakten_mandant(werk))
        neu = [s for s in zeilen if not s.get("rueckgabe_von")]
        gruppen = [neu[i:i + BLOCK] for i in range(0, len(neu), BLOCK)] + [[s] for s in zeilen if s.get("rueckgabe_von")]
        folgen = _fertige_folgen(werk)                     # nr -> Vorlagen-Folge der Szenen mit Text am Tor
        figur = _figur(c, werk)                            # dieselbe Figur wie spaeter der Render
        v = _vorgaben(c, werk)
        for gruppe in gruppen:
            antworten = _szenen_fragen(c, werk, ktx, gruppe, None, ziel)
            fehler_je = {z["nr"]: _bewerten(z, antworten.get(z["nr"]), auftrag, ktx, konzept, werk, figur,
                                            _anrede_der_szene(v, werk, z))
                         for z in gruppe}
            bestanden = {nr: antworten[nr] for nr, f in fehler_je.items() if not f}
            if bestanden:                                  # nur in der ersten Runde: Abwechslung und Laenge
                fehler_je.update(video_texte.video_pruefen(bestanden, vorher=folgen.get(min(bestanden) - 1),
                                                           ziel_woerter=_ziel_fuer(gruppe, ziel)))
            for zeile in gruppe:
                nr = zeile["nr"]
                if fehler_je[nr]:
                    if nr in bestanden:
                        ersatz[str(zeile["id"])] = bestanden[nr]
                    durchgefallen.append((zeile, fehler_je[nr]))
                elif _abgeben_oder_durchfallen(c, aid, zeile, bestanden[nr], durchgefallen):
                    abgegeben += 1
                    folgen[nr] = video_texte.vorlagen_folge(bestanden[nr])
        endgueltig: list[tuple[dict, list[str]]] = []
        for i in range(0, len(durchgefallen), BLOCK):       # alle Durchfaller gesammelt, einmal zurueck
            c.warte(NOCH_EINMAL_PAUSE_S)
            c.lease(aid)
            stapel = durchgefallen[i:i + BLOCK]
            antworten = _szenen_fragen(c, werk, ktx, [z for z, _ in stapel], {z["nr"]: f for z, f in stapel}, ziel)
            for zeile, _alt in stapel:
                szene = antworten.get(zeile["nr"])
                fehler = _bewerten(zeile, szene, auftrag, ktx, konzept, werk, figur,
                                   _anrede_der_szene(v, werk, zeile))
                versuch: list[tuple[dict, list[str]]] = []
                if not fehler:
                    abgegeben += _abgeben_oder_durchfallen(c, aid, zeile, szene, versuch)
                else:
                    versuch.append((zeile, fehler))
                erste = ersatz.pop(str(zeile["id"]), None)
                if versuch and erste is not None:          # Nachfrage fehlt, faellt durch oder 422: erste Antwort
                    versuch = []
                    abgegeben += _abgeben_oder_durchfallen(c, aid, zeile, erste, versuch)
                endgueltig += versuch
    except BudgetErschoepft:
        _budget_getroffen(c, werk)
        return "budget"
    except GrenzeErreicht:
        # Deckel vor einer Frage (erste Runde oder Nachfrage): bestandene erste Antworten, die nur die Pruefung
        # ueber den Block zurueckschickte, gehen ab wie auf dem normalen Weg ohne brauchbare Nachfrage
        for zeile, _alt in durchgefallen:
            erste = ersatz.pop(str(zeile["id"]), None)
            if erste is not None:
                _abgeben_oder_durchfallen(c, aid, zeile, erste, [])
        raise
    for zeile, fehler in endgueltig:
        art, satz = _problem(fehler)
        satz = satz.format(nr=zeile["nr"])
        wunsch = str(zeile.get("wunsch") or "")
        c.hinweis(aid, f"{art}_s{zeile['nr']}_f{int(zeile.get('fassung') or 0)}{_wunsch_zusatz(zeile.get('wuensche'))}",
                  satz)
        c.aufgeben(lambda z=zeile, s=satz, w=wunsch: c.api.szene_aufgegeben(str(z["id"]), s, w),
                   ("szene", str(zeile["id"]), wunsch))
    return "texte" if abgegeben else ("fehler" if endgueltig else None)


# --- Schritt 3: eine Szene sprechen, rendern, hochladen --------------------------------------------

def _satz_fuer(phase: str, e: Exception) -> str:
    """Kurzer deutscher Satz nach Phase und Fehlerklasse; nie der Ausnahmetext (kann Text oder Pfade enthalten)."""
    art = type(e).__name__
    if isinstance(e, OrdnerPasstNicht):
        return SATZ_SZENE_ORDNER
    if isinstance(e, (strichfilm.FilmFehler, strich_stimmen.StrichStimmenFehler)):
        return e.grund                    # feste Saetze ohne Pfad und ohne Kennung
    if isinstance(e, KurzformFehler):
        return e.satz
    if phase == "sprechen" and _bezahlt_trotz_schalter(e):
        return SATZ_BEZAHLT_TROTZ_SCHALTER
    if isinstance(e, TimeoutError) or art == "TimeoutExpired":
        return {"sprechen": "Das Sprechen der Szene hat zu lange gedauert.",
                "rendern": "Das Rendern der Szene hat zu lange gedauert."}.get(phase, f"Der Schritt {phase} hat zu lange gedauert.")
    return {"sprechen": f"Die Szene ließ sich nicht sprechen ({art}).",
            "rendern": f"Die Szene ließ sich nicht rendern ({art}).",
            "hochladen": f"Der Clip ließ sich nicht hochladen ({art}).",
            "melden": f"Der Clip ließ sich nicht melden ({art})."}.get(phase, f"Die Szene scheiterte ({art}).")


def _fehler_nachmelden(c: _Lauf, werk: dict) -> None:
    """Fehler, die der Server noch nicht kennt (die Meldung scheiterte), erneut melden."""
    offen = c.gedaechtnis["fehler_offen"]
    for s in werk.get("szenen") or []:
        sid = str(s.get("id"))
        if sid in offen:
            try:
                c.api.szene_fehler(sid, offen[sid])
                del offen[sid]
            except Exception as e:  # noqa: BLE001
                LOG.warning("Fehler nachmelden scheiterte: %s", type(e).__name__)


_STIMME_STAND: dict = {"bereit": None}


def _stimme_bereit(c: _Lauf) -> bool:
    """Vor dem Nehmen einer Szene: ist die Stimme (Sprech-Dienst, Modell geladen) bereit? Nur eine Zeile
    ins Protokoll je Zustandswechsel. Ohne eingespritzte Pruefung und mit eingespritztem `sprechen` (Tests)
    wird nicht gefragt - dann gilt: bereit."""
    pruefen = c.stimme_bereit
    if pruefen is None and c.sprechen is szene_sprechen:
        pruefen = dienst_stimme_bereit
    if pruefen is None:
        return True
    try:
        bereit = bool(pruefen())
    except Exception as e:  # noqa: BLE001 - eine Pruefung darf den Durchlauf nicht kippen
        LOG.warning("Stimme-bereit-Pruefung scheiterte: %s", type(e).__name__)
        bereit = False
    if bereit != _STIMME_STAND["bereit"]:
        _STIMME_STAND["bereit"] = bereit
        LOG.info("Stimme bereit" if bereit else "Stimme nicht bereit (Modell laedt oder Dienst fehlt) - Szenen warten")
    return bereit


def nur_lokal() -> bool:
    """Schalter WERKBANK_STIMME_NUR_LOKAL = "1": die Werkbank spricht nur mit der lokalen Stimme, nie mit der
    bezahlten. Bei jedem Aufruf gelesen; Vorgabe aus."""
    return os.environ.get(NUR_LOKAL_ENV, "").strip() == "1"


def konto_arten() -> frozenset[str] | None:
    """Schalter WERKBANK_KONTO_STIMMEN_ARTEN: die Arten von Stimmen des Kontos, die gemeldet und nutzbar sind, durch
    Komma getrennt, gross/klein egal; "*" heisst jede Art, auch eine Stimme ohne Art (None). Leer oder nicht gesetzt:
    KONTO_ARTEN_VORGABE (die gemeldete Liste gilt fuer alle Marken). Bei jedem Aufruf gelesen."""
    arten = {a.strip().lower() for a in os.environ.get(KONTO_ARTEN_ENV, "").split(",")} - {""}
    if "*" in arten:
        return None
    return frozenset(arten or KONTO_ARTEN_VORGABE)


def _nur_lokal_gesperrt() -> bool:
    """Schalter an, aber die bezahlte Stimme ist direkt eingestellt oder der Sprech-Dienst liegt nicht auf diesem
    Rechner: dann wird gar nicht gesprochen."""
    return nur_lokal() and (direkt_elevenlabs() or not kurzform_probe.dienst_lokal(video_stimme.DIENST))


def _bezahlt_trotz_schalter(e: Exception) -> bool:
    """Schalter an, und der Sprech-Dienst hat trotzdem mit der bezahlten Stimme gesprochen (Merkmal von
    `kurzform_probe.lokal_senden`)."""
    return nur_lokal() and getattr(e, kurzform_probe.BEZAHLT_GESPROCHEN, False) is True


_ENDE_WEG = " \t\r\n.,;:!?…-–—/\\(|&+„‚«»\"'"     # am Ende einer gekuerzten Zeile nicht stehen lassen


def an_wortgrenze(text: str, n: int = 60) -> str:
    """`text` auf hoechstens `n` Zeichen, an der letzten Wortgrenze (Leerraum) innerhalb der Grenze gekuerzt, ohne
    Satzzeichen oder Bindestrich am Ende. Passt der Text, bleibt er unveraendert; ein einzelnes Wort ueber der
    Grenze wird hart gekuerzt."""
    if len(text) <= n:
        return text
    kopf = text[:n]
    if not text[n].isspace():
        luecke = max((i for i, z in enumerate(kopf) if z.isspace()), default=-1)
        if luecke < 0:
            return kopf
        kopf = kopf[:luecke]
    return kopf.rstrip(_ENDE_WEG) or text[:n]


# --- Tagesgrenze fuers Sprechen ueber ElevenLabs (Brief 5, 15.12.2026) ------------------------------------
# Weg "direkt" (WERKBANK_STIMME=elevenlabs): jede Szene spricht ueber ElevenLabs, also vor dem Nehmen pruefen und
# vor dem Sprechen eine Zeile buchen. Weg "dienst": ob der Sprech-Dienst ElevenLabs nimmt, zeigt erst die Antwort
# (X-Ton-Engine). Gezaehlt wird dann nach dem Sprechen; begrenzt wird, sobald der Dienst heute ueber ElevenLabs
# gesprochen hat. Eine lokale Stimme zaehlt nie und wird nie begrenzt.

def _sprech_weg(c: _Lauf) -> str | None:
    """"direkt", "dienst" oder None (ohne Zaehler oder mit dem Schalter nur lokal: nicht zaehlen, nicht
    begrenzen; die lokale Stimme zaehlt nie)."""
    if c.tageszaehler is None or nur_lokal():
        return None
    return "direkt" if direkt_elevenlabs() else "dienst"


def _zaehler_kaputt(c: _Lauf, e: Exception) -> None:
    """Warnzeile ohne Inhalt (nur der Typname), einmal je Wechsel in den kaputten Zustand."""
    if not c.gedaechtnis["zaehler_kaputt"]:
        c.gedaechtnis["zaehler_kaputt"] = True
        LOG.warning("Zaehler fuer die Tagesgrenze nicht lesbar oder schreibbar (%s) - Szenen warten",
                    type(e).__name__)


def _leihe_abgelaufen(bis, jetzt: datetime) -> bool:
    """vergeben_bis (ISO-Zeit vom Server) liegt vor `jetzt`. Fehlt der Wert oder ist er nicht lesbar: nein (wie
    `vergeben_bis < now()` mit NULL am Server)."""
    try:
        zeit = datetime.fromisoformat(str(bis))
    except (TypeError, ValueError):
        return False
    if zeit.tzinfo is None:
        zeit = zeit.replace(tzinfo=timezone.utc)
    return zeit < jetzt


def _szene_wartet(c: _Lauf, werk: dict) -> bool:
    """Hat das Werk eine Szene, die `szene_nehmen` jetzt vergeben und der Arbeiter sprechen wuerde? Wie
    video_szene_nehmen (099): text_ok ohne Fehler oder wird_erzeugt mit abgelaufener Leihe. Eine Szene mit einem
    Fehler, den der Server noch nicht kennt (fehler_offen), wird nicht gesprochen."""
    jetzt, offen = datetime.now(timezone.utc), c.gedaechtnis["fehler_offen"]
    for s in werk.get("szenen") or []:
        if not isinstance(s, dict) or str(s.get("id")) in offen:
            continue
        if s.get("stand") == "text_ok" and s.get("fehler") is None:
            return True
        if s.get("stand") == "wird_erzeugt" and _leihe_abgelaufen(s.get("vergeben_bis"), jetzt):
            return True
    return False


def _tag_hinweis(c: _Lauf, aid: str, schluessel: str, satz: str) -> None:
    """Hinweis zum Sprechen einmal je Werk und Schluessel (der Schluessel traegt den Tag)."""
    if (aid, schluessel) not in c.gedaechtnis["tag_gemeldet"]:
        c.hinweis(aid, schluessel, satz)
        c.gedaechtnis["tag_gemeldet"].add((aid, schluessel))


def _zaehler_hinweis(c: _Lauf, aid: str) -> None:
    """Zaehler nicht nutzbar und eine Szene wartet: eigener Hinweis, einmal je Werk und Tag, ohne Pfad und
    Fehlertext."""
    _tag_hinweis(c, aid, f"elevenlabs_zaehler_{c.heute():%Y_%m_%d}", SATZ_ZAEHLER)


def _tagesgrenze_frei(c: _Lauf, werk: dict, weg: str | None) -> bool | None:
    """Vor `szene_nehmen`: True = sprechen erlaubt, False = Tagesgrenze erreicht, None = Zaehler kaputt (fail-closed:
    die Szene wartet, kein Fehler, keine Leihe verbraucht). Hinweis (einmal je Werk und Tag) und False gibt es nur,
    wenn das Werk eine Szene hat, die jetzt gesprochen wuerde; sonst None ohne Hinweis (Brief 5b)."""
    if weg is None:
        return True
    z, tag = c.tageszaehler, c.heute().isoformat()
    try:
        gezaehlt, dienst = z.stand()
        dienst = dienst or c.gedaechtnis["tag_dienst"] == tag
        if weg == "direkt" or dienst:
            z.schreibbar()
    except ZaehlerFehler as e:
        _zaehler_kaputt(c, e)
        if _szene_wartet(c, werk):
            _zaehler_hinweis(c, str(werk["auftrag"]))
        return None
    c.gedaechtnis["zaehler_kaputt"] = False
    grenze = tagesgrenze()
    if gezaehlt < grenze or (weg == "dienst" and not dienst):
        return True
    if not _szene_wartet(c, werk):
        return None
    _tag_hinweis(c, str(werk["auftrag"]), f"elevenlabs_tag_{tag.replace('-', '_')}_g{grenze}",
                 SATZ_TAGESGRENZE.format(n=grenze))
    return False


# --- Stimmwahl je Auftrag und je Szene (Brief 9, Migration 116) ----------------------------------------------------
# Die Stimme einer Szene: Szene stimme_wahl, sonst Werk stimme_wahl, sonst die Stimme im Setup der Marke
# (werk["setup"]["stimme"], auch konto:<kennung>), sonst die Markenstimme (werk["stimme"] aus der API), sonst
# "standard". Ein GEWAEHLTER Name, den dieser Sprech-Rechner nicht kennt, spricht nie still mit einer anderen Stimme:
# die Szene wartet vor dem Nehmen (nichts gesprochen, nichts gezaehlt) und das Werk bekommt einen Hinweis, einmal je
# Werk und Tag. Ein Setup, das sich nicht lesen liess, laesst das Werk ebenso warten. Ohne Feld stimme_wahl und ohne
# Setup (alte API oder Datenbank ohne 116/117) bleibt alles wie bisher.

def stimme_bestimmen(werk: dict, szene: dict, stimmen: Stimmen,
                     konto: frozenset[str] | None = frozenset()) -> tuple[str, bool]:
    """(Name, wartet) nach video_setup.stimme_fuer. wartet = True: gewaehlt, aber hier nicht eingetragen (oder nicht
    feststellbar oder kein gueltiger Name); konto:<kennung> gilt als eingetragen, wenn die Kennung in `konto` steht.
    Ausnahme: nichts gewaehlt und die Markenstimme ist auf dem direkten Weg nicht eingetragen -> "standard" (so sprach
    es schon bisher; jetzt wird es auch so gemeldet)."""
    return video_setup.stimme_fuer(werk, szene, stimmen.namen, konto, standard_ersatz=stimmen.standard_ersatz)


def _stimmen_feststellen(c: _Lauf) -> None:
    """Einmal je Durchlauf: die Namen dieses Sprech-Rechners lesen und der API melden (nur Namen, hoechstens
    STIMMEN_MELDEN_MAX). Eine alte API ohne die Route oder ein Fehler kostet den Durchlauf nicht (eine Logzeile je
    Wechsel); eine unlesbare Liste heisst: nicht feststellbar."""
    if c.stimmen_quelle is None:
        return
    try:
        c.stimmen = c.stimmen_quelle()
    except Exception as e:  # noqa: BLE001
        LOG.warning("Stimmenliste nicht lesbar: %s", type(e).__name__)
        c.stimmen = Stimmen(None, False)
    namen = sorted(c.stimmen.namen or ())[:STIMMEN_MELDEN_MAX]
    try:
        c.api.stimmen(namen)
        fehler = None
    except Exception as e:  # noqa: BLE001
        fehler = type(e).__name__
    if fehler != c.gedaechtnis["stimmen_fehler"]:
        c.gedaechtnis["stimmen_fehler"] = fehler
        if fehler:
            LOG.warning("Stimmen melden scheiterte: %s", fehler)


def _konto_feststellen(c: _Lauf) -> None:
    """Je Durchlauf: c.konto = die Kennungen der Stimmen des Kontos (konto:<kennung>). Ohne Quelle, nicht auf dem
    direkten Weg oder mit dem Schalter nur lokal bleibt es leer und nichts wird gelesen. Sonst gilt der Stand im
    Gedaechtnis: gelesen wird beim ersten Mal und dann, wenn c.jetzt() den vermerkten Zeitpunkt erreicht hat. Erfolg:
    nur die Stimmen der Arten aus konto_arten() zaehlen (Vorgabe: fertige), ihre Kennungen merken, hoechstens
    KONTO_MELDEN_MAX davon melden, wieder lesen nach KONTO_ABSTAND_S; laesst der Filter keine durch, gilt das als
    gelesen (keine Kennung, leere Meldung). Scheitert die Meldung, wird bis dahin nur die gemerkte Liste alle
    KONTO_FEHLER_ABSTAND_S erneut gemeldet. Fehler oder eine leere Liste: die alten Kennungen bleiben (nie gelesen:
    None = nicht feststellbar), nichts gemeldet, neuer Versuch nach KONTO_FEHLER_ABSTAND_S. Logzeilen nur mit dem
    Namen der Ausnahmeklasse (ihr Text koennte den Schluessel tragen) oder mit Zahlen, eine je Wechsel. Wirft nie."""
    if c.konto_quelle is None or not direkt_elevenlabs() or nur_lokal():
        c.konto = frozenset()
        return
    g = c.gedaechtnis
    try:
        jetzt = c.jetzt()
        if g["konto_naechst"] is None or jetzt >= g["konto_naechst"]:
            _konto_lesen(c, jetzt)
        elif g["konto_offen"] is not None and jetzt >= (g["konto_melden_naechst"] or 0.0):
            _konto_melden(c, jetzt)
    except Exception as e:  # noqa: BLE001 - die Stimmenliste kostet den Durchlauf nie
        LOG.warning("Stimmenliste des Kontos nicht feststellbar: %s", type(e).__name__)
    c.konto = g["konto_kennungen"]


def _konto_lesen(c: _Lauf, jetzt: float) -> None:
    """Liest die Liste. Eine Liste ohne brauchbare Kennung gilt wie ein Fehler als nicht lesbar ("leer"): sonst
    loeschte sie die Liste der Markenseiten und machte jede Stimme des Kontos unbekannt. Erfolg: nur Stimmen, deren
    `art` in konto_arten() steht, bleiben (ohne Art oder mit einer, die kein Text ist, nur bei "*"): die gemeldete
    Liste gilt fuer alle Marken, eine nachgebildete Stimme waere sonst bei jeder waehlbar. Der Rest wird zur offenen
    Meldung (ersetzt eine aeltere, auch leer) und sofort gemeldet. Eine Logzeile je Wechsel der Zahlen (gemeldet,
    wegen der Art nicht), nie Namen, Kennungen oder Arten."""
    g = c.gedaechtnis
    try:
        stimmen = c.konto_quelle()
        if not isinstance(stimmen, list):
            raise TypeError("keine Liste")
        kennungen = konto_liste.kennungen(stimmen)
        fehler = None if kennungen else "leer"
    except Exception as e:  # noqa: BLE001 - jede Ausnahme der Quelle heisst: nicht lesbar
        fehler = type(e).__name__
    if fehler:
        g["konto_naechst"] = jetzt + KONTO_FEHLER_ABSTAND_S
        if fehler != g["konto_fehler"]:
            g["konto_fehler"] = fehler
            LOG.warning("Stimmenliste des Kontos nicht lesbar: %s", fehler)
        return
    arten, gelesen = konto_arten(), len(stimmen)
    if arten is not None:
        stimmen = [s for s in stimmen if isinstance(s, dict) and isinstance(s.get("art"), str)
                   and s["art"].strip().lower() in arten]
        kennungen = konto_liste.kennungen(stimmen)
    g["konto_kennungen"], g["konto_naechst"], g["konto_fehler"] = kennungen, jetzt + KONTO_ABSTAND_S, None
    g["konto_offen"] = stimmen[:KONTO_MELDEN_MAX]
    zahlen = (len(g["konto_offen"]), gelesen - len(stimmen))
    if zahlen != g["konto_arten_zahlen"]:
        g["konto_arten_zahlen"] = zahlen
        LOG.info("Stimmen des Kontos: %d durchgelassen, %d wegen ihrer Art nicht", *zahlen)
    _konto_melden(c, jetzt)


def _konto_melden(c: _Lauf, jetzt: float) -> None:
    """Meldet die offene Liste (konto_offen). Erfolg: nichts mehr offen. Fehler: die Liste bleibt offen, neuer
    Versuch nach KONTO_FEHLER_ABSTAND_S ohne neues Lesen (sonst zeigte die Markenseite eine Stunde lang keine
    Stimmen). Eine Logzeile je Wechsel des Fehlers."""
    g = c.gedaechtnis
    try:
        fehler = None if c.api.konto_stimmen(g["konto_offen"]) else "abgelehnt"
    except Exception as e:  # noqa: BLE001 - eine alte API ohne die Route oder ein Fehler kostet den Durchlauf nicht
        fehler = type(e).__name__
    if fehler:
        g["konto_melden_naechst"] = jetzt + KONTO_FEHLER_ABSTAND_S
    else:
        g["konto_offen"], g["konto_melden_naechst"] = None, None
    if fehler != g["konto_melden_fehler"]:
        g["konto_melden_fehler"] = fehler
        if fehler:
            LOG.warning("Stimmen des Kontos melden scheiterte: %s", fehler)


# --- Ordner der Marke (Video-Setup-Anschluss, Plan 2026-12-16) -----------------------------------------------------

def ordner_namen_lesen() -> tuple[list[str], list[str]]:
    """Die Namen der Bild- und Code-Ordner dieses Rechners (nur Namen nach dem Muster, nie Pfade)."""
    return video_bild.namen(), video_code.namen()


def _ordner_feststellen(c: _Lauf) -> None:
    """Je Durchlauf: die Ordner-Namen lesen (c.ordner_lokal) und der API melden, wenn sie sich seit dem letzten
    Versuch geaendert haben, beim ersten Mal, und sonst nach ORDNER_ABSTAND_S (nach einer gescheiterten Meldung nach
    ORDNER_FEHLER_ABSTAND_S). Ohne Quelle nichts. Ein Fehler beim Lesen oder Melden haelt nichts auf: eine Logzeile
    je Wechsel, nur mit dem Namen der Ausnahmeklasse (ihr Text koennte einen Pfad tragen). Wirft nie."""
    if c.ordner_quelle is None:
        return
    g = c.gedaechtnis
    try:
        roh = c.ordner_quelle()
        if not (isinstance(roh, (tuple, list)) and len(roh) == 2
                and all(isinstance(teil, (tuple, list)) for teil in roh)):
            raise TypeError("keine zwei Listen")
        lokal = (tuple(str(n) for n in roh[0]), tuple(str(n) for n in roh[1]))
        fehler = None
    except Exception as e:  # noqa: BLE001 - die Ordner kosten den Durchlauf nie
        lokal, fehler = None, type(e).__name__
    if fehler != g["ordner_lesen_fehler"]:
        g["ordner_lesen_fehler"] = fehler
        if fehler:
            LOG.warning("Ordner-Namen nicht lesbar: %s", fehler)
    c.ordner_lokal = lokal
    if lokal is None:
        return
    try:
        jetzt = c.jetzt()
        if lokal == g["ordner_stand"] and g["ordner_naechst"] is not None and jetzt < g["ordner_naechst"]:
            return
        g["ordner_stand"] = lokal
        try:
            fehler = None if c.api.ordner(list(lokal[0]), list(lokal[1])) else "abgelehnt"
        except Exception as e:  # noqa: BLE001 - eine alte API ohne die Route oder ein Fehler kostet nichts
            fehler = type(e).__name__
        g["ordner_naechst"] = jetzt + (ORDNER_FEHLER_ABSTAND_S if fehler else ORDNER_ABSTAND_S)
    except Exception as e:  # noqa: BLE001
        fehler = type(e).__name__
    if fehler != g["ordner_fehler"]:
        g["ordner_fehler"] = fehler
        if fehler:
            LOG.warning("Ordner melden scheiterte: %s", fehler)


def ordner_aus_setup() -> bool:
    """WERKBANK_ORDNER_AUS_SETUP=1: nur die zugeteilten Ordner der Marke gelten. Jeder andere Wert (Vorgabe: leer)
    heisst alle Ordner wie bisher."""
    return os.environ.get(ORDNER_AUS_SETUP_ENV, "").strip() == "1"


def _ordner_der_marke(werk: dict | None) -> tuple[frozenset[str] | None, frozenset[str] | None]:
    """(Bild-Ordner, Code-Ordner) fuer Pruefen, Prompt, Rendern, Kurzform und die Pruefung vor dem Sprechen
    (_szene_ordner_pruefen): None = alle wie bisher, nur ohne Schalter und ohne Setup am Werk (117 fehlt). Mit Schalter
    und Setup geschlossen, nie alle: die zugeteilten Namen (video_setup.werte), leer = keine; ein nicht lesbares Setup
    und eine Marke, der nie Ordner zugeteilt wurden, keine (hat dieser Rechner Ordner, wartet das Werk ohnehin,
    _ordner_wartet)."""
    setup = werk.get("setup") if isinstance(werk, dict) else None
    if not ordner_aus_setup() or not isinstance(setup, dict):
        return None, None
    if setup.get("nicht_lesbar") is not True and setup.get("ordner_zugeteilt") is not True:
        return frozenset(), frozenset()
    w = video_setup.werte(werk)
    leer: frozenset[str] = frozenset()
    return (w.bild_ordner if w.bild_ordner is not None else leer,
            w.code_ordner if w.code_ordner is not None else leer)


def _rechner_hat_ordner() -> bool:
    """Hat dieser Rechner Bild- oder Code-Ordner? Dieselben Funktionen, die Pruefen und Rendern benutzen
    (video_bild.wurzeln, video_code.wurzeln). Lassen sie sich nicht lesen, ist es offen: True (fail-closed)."""
    try:
        return bool(video_bild.wurzeln()) or bool(video_code.wurzeln())
    except Exception:  # noqa: BLE001
        return True


def _ordner_wartet(c: _Lauf, werk: dict) -> bool:
    """Mit Schalter: wurden der Marke nie Ordner zugeteilt (ordner_zugeteilt nicht True) und hat dieser Rechner
    welche (oder liessen sie sich nicht lesen), wartet das Werk vor Texten und Sprechen: Hinweis
    ordner_nicht_zugeteilt_<Tag> (einmal je Werk und Tag), True. Zugeteilt, auch leer, wartet nie. Ohne Schalter, ohne
    Setup und mit einem nicht lesbaren Setup (eigener Hinweis) False. Ob der Rechner Ordner hat, sagt
    _rechner_hat_ordner (nicht die Meldung der Ordner), also dieselbe Quelle wie Pruefen und Rendern."""
    setup = werk.get("setup")
    if not (ordner_aus_setup() and isinstance(setup, dict)) or setup.get("nicht_lesbar") is True:
        return False
    if setup.get("ordner_zugeteilt") is True:
        return False
    if not _rechner_hat_ordner():
        return False                      # dieser Rechner hat keine Ordner: es gilt die leere Menge (_ordner_der_marke)
    _tag_hinweis(c, str(werk["auftrag"]), f"ordner_nicht_zugeteilt_{c.heute():%Y_%m_%d}", SATZ_ORDNER_NICHT_ZUGETEILT)
    return True


class OrdnerPasstNicht(Exception):
    """Eine gespeicherte Szene nennt ein Bild oder Code ausserhalb der Ordner der Marke (_szene_ordner_pruefen)."""


def _szene_ordner_pruefen(werk: dict, zeile: dict, auftrag_ordner: Path | None) -> dict | None:
    """Mit Schalter, vor dem Sprechen und Rendern einer genommenen Szene: Bild und Code der gespeicherten Szene
    muessen in denselben Ordnern liegen, die jetzt fuer die Marke gelten (_ordner_der_marke). Eine Szene, die vor der
    Zuteilung oder vor dem Einschalten geschrieben wurde, kann das verfehlen; dann OrdnerPasstNicht (die Szene
    scheitert mit SATZ_SZENE_ORDNER wie andere Fehler vor dem Sprechen).

    Gibt die gepruefte Kopie zurueck: ihre Code-Schritte sind frisch aus den Ordnern der Marke gelesen
    (video_code.aufloesen, auch die verschachtelten Felder). Genau sie wird gerendert, nie die gespeicherten Zeilen;
    so laufen Pruefung und gerenderter Inhalt nicht auseinander (derselbe Pfad in zwei Ordnern, eine geaenderte Datei).
    Die gespeicherte Szene bleibt unveraendert. Ohne Schalter oder ohne Setup None: gerendert wird wie bisher."""
    bild_ordner, code_ordner = _ordner_der_marke(werk)
    if bild_ordner is None and code_ordner is None:
        return None
    geprueft = copy.deepcopy(zeile)
    if (video_code.aufloesen(geprueft, code_ordner)
            or video_bild.aufloesen(geprueft, bild_ordner, auftrag_ordner)):
        raise OrdnerPasstNicht()
    return geprueft


def _naechste_szene(c: _Lauf, werk: dict) -> dict | None:
    """Die Szene, die szene_nehmen jetzt vergeben wuerde (kleinste nr, wie video_szene_nehmen), oder None."""
    jetzt, offen = datetime.now(timezone.utc), c.gedaechtnis["fehler_offen"]
    kandidaten = []
    for s in werk.get("szenen") or []:
        if not isinstance(s, dict) or str(s.get("id")) in offen or not isinstance(s.get("nr"), int):
            continue
        if (s.get("stand") == "text_ok" and s.get("fehler") is None) or (
                s.get("stand") == "wird_erzeugt" and _leihe_abgelaufen(s.get("vergeben_bis"), jetzt)):
            kandidaten.append(s)
    return min(kandidaten, key=lambda s: s["nr"]) if kandidaten else None


def _stimme_fehlt(c: _Lauf, aid: str, name: str) -> str:
    """Hinweis zur nicht eingetragenen Stimme (einmal je Werk, Name und Tag); nur mit gueltigem Namen. Eine Stimme
    des Kontos (konto:<kennung>) bekommt ihren eigenen Satz unter stimme_konto_<JJJJ_MM_TT>_<kennung>, die Kennung
    kleingeschrieben und auf KONTO_HINWEIS_ZEICHEN gekuerzt (nicht im Muster stimme_<Tag>_<Name> der Pruefseite)."""
    kennung = name[len(video_setup.KONTO_PRAEFIX):] if name.startswith(video_setup.KONTO_PRAEFIX) else ""
    if video_setup.KONTO_MUSTER.fullmatch(kennung):
        _tag_hinweis(c, aid, f"stimme_konto_{c.heute():%Y_%m_%d}_{kennung.lower()[:KONTO_HINWEIS_ZEICHEN]}",
                     SATZ_KONTO_STIMME)
    elif STIMME_NAME.fullmatch(name):
        _tag_hinweis(c, aid, f"stimme_{c.heute():%Y_%m_%d}_{name.replace('-', '_')}", SATZ_STIMME.format(name=name))
    else:
        LOG.warning("Gewaehlte Stimme ist kein gueltiger Name - die Szene wartet")
    return "stimme_fehlt"


def _setup_wartet(c: _Lauf, werk: dict, szene: dict | None = None) -> bool:
    """Das Setup der Marke liess sich nicht lesen: das Werk wartet (Hinweis einmal je Werk und Tag), nie still mit
    einer anderen Stimme. Ebenso wartet es, wenn die Figur der Marke eine Person ist, die sich jetzt nicht bauen
    laesst (_figur_wartet). Vor und nach dem Nehmen dieselben Schluessel. Eine Szene aus dem behaltenen Ton prueft
    nur Setup und Person (_erzeugen), nie die Lippen-Laufzeit. Wartet `szene` (ein Reel mit Motiven, ton_aus_variante
    und nr ganze Zahlen), gelten ihr behaltener Ton und der Ordner des Auftrags als benutzt (_ton_auffrischen): auch
    ein Warten auf dem gewoehnlichen Weg laesst nichts Bezahltes verfallen."""
    if not (_setup_nicht_lesbar_wartet(c, werk) or _ordner_wartet(c, werk) or _figur_wartet(c, werk)):
        return False
    if (isinstance(szene, dict) and _motiv_reel(werk) and _ganzzahl(szene.get("ton_aus_variante"))
            and _ganzzahl(szene.get("nr"))):
        _ton_auffrischen(werk, szene)
    return True


def _setup_nicht_lesbar_wartet(c: _Lauf, werk: dict) -> bool:
    """Liess sich das Setup der Marke nicht lesen: Hinweis setup_nicht_lesbar_<Tag> (einmal je Werk und Tag), True.
    Gilt auch fuer eine Szene aus dem behaltenen Ton: sie entstuende sonst mit einer anderen Figur als gewaehlt."""
    setup = werk.get("setup")
    if not (isinstance(setup, dict) and setup.get("nicht_lesbar") is True):
        return False
    _tag_hinweis(c, str(werk["auftrag"]), f"{video_setup.SETUP_NICHT_LESBAR}_{c.heute():%Y_%m_%d}",
                 SATZ_SETUP_NICHT_LESBAR)
    return True


# --- Figur der Marke aus dem Setup (Plan 2026-12-24, Aufgabe 9) ------------------------------------------------------
# Die Figur eines Werks stellt lippen.figur_felder fest, je Durchlauf hoechstens einmal (am Lauf gemerkt). Ohne Setup,
# mit einem nicht lesbaren Setup oder ohne Erklaer-Rahmen bleibt alles wie heute. Eine Person, deren Clip nicht bereit
# ist oder fuer die die Lippen-Laufzeit nicht antwortet, laesst das Werk vor jedem Sprechen warten (Sprechen kostet).
# Ist der Ton gesprochen, laesst ein gescheiterter Lippen-Lauf die Szene nie scheitern oder warten: sie entsteht mit
# dem Standbild und das Werk bekommt einen Hinweis. Logzeilen nennen nie Kennung oder Namen einer Figur.

def lippen_laufzeit_bereit() -> bool:
    """Ist eine Lippen-Laufzeit eingestellt (lippen.adresse) und antwortet sie (lippen.erreichbar)? Wirft nie."""
    try:
        url = lippen.adresse()
        return url is not None and lippen.erreichbar(url)
    except Exception as e:  # noqa: BLE001 - nicht feststellbar heisst nicht bereit
        LOG.warning("Lippen-Laufzeit nicht pruefbar: %s", type(e).__name__)
        return False


def _ist_person(figur: dict | None) -> bool:
    return isinstance(figur, dict) and figur.get("figur_art") == "person" and isinstance(figur.get("figur"), str)


def _figur(c: _Lauf, werk: dict) -> dict | None:
    """Die Figur der Marke fuer dieses Werk, je Durchlauf hoechstens einmal festgestellt (Schluessel: der Auftrag).
    None = wie heute (kein Setup, ein nicht lesbares Setup oder der Erklaer-Rahmen aus); sonst das Ergebnis von
    lippen.figur_felder mit den Werten aus video_setup.werte: {} ohne Figur, ein Feld "grund", wenn sie nicht bereit
    ist, sonst die Felder der Figur. Scheitert die Feststellung, gilt sie als nicht bereit. Eine Person stellt
    _person_felder fest (nicht bereit wird gemerkt, bereit je Durchlauf einmal). Wirft nie."""
    aid = str(werk.get("auftrag"))
    if aid in c.figuren:
        return c.figuren[aid]
    figur = None
    setup = werk.get("setup")
    if isinstance(setup, dict) and setup.get("nicht_lesbar") is not True and erklaer_an(werk):
        person = False
        try:
            w = video_setup.werte(werk)
            person = w.figur_art == "person"
            if person:
                figur = _person_felder(c, w)
            else:
                figur = c.figur_felder(w, lambda k, b: c.api.figur_bild(k, b), lambda k: c.api.figur_clip(k))
            if not isinstance(figur, dict):
                raise TypeError("keine Felder")
        except Exception as e:  # noqa: BLE001 - nie der Text: er koennte Kennung oder Namen tragen
            LOG.warning("Figur der Marke nicht feststellbar: %s", type(e).__name__)
            figur = {"grund": lippen.PERSON_NICHT_BEREIT if person else lippen.FIGUR_NICHT_BEREIT}
    c.figuren[aid] = figur
    return figur


def _person_felder(c: _Lauf, w) -> dict:
    """Die Felder einer Person (lippen.figur_felder), Schluessel (Kennung, Fassung, Ausschnitt). War sie nicht bereit,
    gilt das PERSON_NICHT_BEREIT_S lang (im Gedaechtnis, ueber c.jetzt), ohne den Clip noch einmal zu holen oder
    vorzubereiten; eine neue Fassung oder ein neuer Ausschnitt ist ein neuer Schluessel und wird sofort versucht. Eine
    bereite Person wird je Durchlauf einmal festgestellt, nicht je Werk (der Clip im Zwischenspeicher wird sonst je
    Werk neu geprueft). Scheitert die Feststellung, gilt sie als nicht bereit."""
    schluessel = (str(w.figur), str(w.figur_fassung), str(w.figur_ausschnitt))
    gemerkt = c.gedaechtnis["person_nicht_bereit"]
    jetzt = c.jetzt()
    for k in [k for k, bis in gemerkt.items() if bis <= jetzt]:
        del gemerkt[k]
    if schluessel in gemerkt:
        return {"grund": lippen.PERSON_NICHT_BEREIT}
    if schluessel in c.personen_felder:
        return dict(c.personen_felder[schluessel])
    try:
        felder = c.figur_felder(w, lambda k, b: c.api.figur_bild(k, b), lambda k: c.api.figur_clip(k))
        if not isinstance(felder, dict):
            raise TypeError("keine Felder")
    except Exception as e:  # noqa: BLE001 - nie der Text: er koennte Kennung oder Namen tragen
        LOG.warning("Figur der Marke nicht feststellbar: %s", type(e).__name__)
        felder = {"grund": lippen.PERSON_NICHT_BEREIT}
    if felder.get("grund") == lippen.PERSON_NICHT_BEREIT:
        gemerkt[schluessel] = jetzt + PERSON_NICHT_BEREIT_S
    else:
        c.personen_felder[schluessel] = dict(felder)
    return dict(felder)


def _lippen_bereit(c: _Lauf) -> bool:
    """Antwortet die Lippen-Laufzeit? Einmal je Durchlauf gefragt. Bis zum Ende einer Pause nach einem Zeitlimit
    (lippen_pause_bis, _lippen_pause_merken) nicht bereit, ohne zu fragen: eine Laufzeit, die auf die Probe antwortet,
    aber am Auftrag haengt, liesse sonst jede weitere Szene sprechen (bezahlt) und dann am Zeitlimit enden.
    Wirft nie."""
    try:
        bis = c.gedaechtnis.get("lippen_pause_bis")
        if bis is not None and c.jetzt() < bis:
            return False
    except Exception as e:  # noqa: BLE001 - nicht feststellbar heisst nicht bereit
        LOG.warning("Pause der Lippen-Laufzeit nicht pruefbar: %s", type(e).__name__)
        return False
    if c.lippen_ok is None:
        try:
            c.lippen_ok = bool(c.lippen_pruefen())
        except Exception as e:  # noqa: BLE001
            LOG.warning("Lippen-Laufzeit nicht pruefbar: %s", type(e).__name__)
            c.lippen_ok = False
    return c.lippen_ok


def _figur_wartet(c: _Lauf, werk: dict) -> bool:
    """Vor jedem Weg zum Sprechen: ist die Figur der Marke eine Person, deren Clip nicht bereit ist (Hinweis
    person_nicht_bereit_<Tag>), oder antwortet die Lippen-Laufzeit nicht (Hinweis lippen_wartet_<Tag>), wartet das
    Werk; je Hinweis einmal je Werk und Tag. Eine Bildfigur, die nicht bereit ist, wartet nur mit
    WERKBANK_FIGUR_FEHLT=warten (_figur_fehlt_wartet); sonst entsteht die Szene ohne Figur wie bisher."""
    if _person_wartet(c, werk) or _figur_fehlt_wartet(c, werk):
        return True
    if _ist_person(_figur(c, werk)) and not _lippen_bereit(c):
        _tag_hinweis(c, str(werk["auftrag"]), f"lippen_wartet_{c.heute():%Y_%m_%d}", SATZ_LIPPEN_WARTET)
        return True
    return False


def _person_nicht_bereit(figur: dict | None) -> bool:
    return isinstance(figur, dict) and figur.get("grund") == lippen.PERSON_NICHT_BEREIT


def figur_fehlt_warten() -> bool:
    """WERKBANK_FIGUR_FEHLT=warten (ohne Gross-/Kleinschreibung): fehlt das Bild der Figur der Marke, wartet das Werk.
    Jeder andere Wert (Vorgabe "ohne") heisst: das Video entsteht ohne sie, wie bisher."""
    return os.environ.get(FIGUR_FEHLT_ENV, "").strip().lower() == "warten"


def _figur_fehlt_haelt(figur: dict | None) -> bool:
    """Haelt eine fehlende Figur das Werk an? Eine Person, die nicht bereit ist, immer; eine Bildfigur, die sich
    nicht holen liess, nur mit WERKBANK_FIGUR_FEHLT=warten. Fuer die stillen Wartestellen vor Texten und Kurzform."""
    return _person_nicht_bereit(figur) or (figur_fehlt_warten() and isinstance(figur, dict)
                                           and figur.get("grund") == lippen.FIGUR_NICHT_BEREIT)


def _figur_fehlt_wartet(c: _Lauf, werk: dict) -> bool:
    """Mit WERKBANK_FIGUR_FEHLT=warten: liess sich die Bildfigur der Marke nicht holen (lippen.FIGUR_NICHT_BEREIT),
    wartet das Werk vor dem Sprechen, Hinweis figur_fehlt_<Tag> (einmal je Werk und Tag), True. Keine andere Figur,
    nichts gesprochen; der naechste Durchlauf holt die Figur neu (_figur merkt sie nur je Durchlauf). Ohne Schalter,
    ohne Setup, ohne Erklaer-Rahmen und fuer eine Person (eigener Hinweis) False."""
    figur = _figur(c, werk)
    if not (figur_fehlt_warten() and isinstance(figur, dict) and figur.get("grund") == lippen.FIGUR_NICHT_BEREIT):
        return False
    _tag_hinweis(c, str(werk["auftrag"]), f"figur_fehlt_{c.heute():%Y_%m_%d}", SATZ_FIGUR_FEHLT_WARTET)
    return True


def _person_wartet(c: _Lauf, werk: dict) -> bool:
    """Die Figur der Marke ist eine Person, deren Clip nicht bereit ist: Hinweis person_nicht_bereit_<Tag> (einmal je
    Werk und Tag) und True. Gilt auch fuer eine Szene aus dem behaltenen Ton: sie zeigte sonst keine Figur, waehrend
    die anderen Szenen desselben Videos die Person zeigen."""
    if not _person_nicht_bereit(_figur(c, werk)):
        return False
    _tag_hinweis(c, str(werk["auftrag"]), f"person_nicht_bereit_{c.heute():%Y_%m_%d}", SATZ_PERSON_NICHT_BEREIT)
    return True


def _lippen_fuer(figur: dict) -> lippen.Lippen:
    """Die Lippen-Laeufe der Person fuer eine Szene (lippen.Lippen, Adresse und Obergrenze aus der Umgebung). Ohne
    erlaubte Adresse zaehlt jedes Fenster als Ausfall und bekommt das Standbild."""
    ablage = figur.get("figur_ablage")
    return lippen.Lippen(lippen.adresse() or "", figur["figur"], str(figur.get("figur_fassung") or ""),
                         Path(str(figur.get("figur_bereit") or "")), lippen.max_s(),
                         wurzel=Path(ablage) if isinstance(ablage, str) and ablage else None)


def _lippen_melden(c: _Lauf, aid: str, nr: int, lp: lippen.Lippen) -> None:
    """Nach dem Rendern: Fenster ohne Lippen-Bewegung als Hinweis (einmal je Werk und Tag), die Szene bleibt fertig."""
    if lp.ausfaelle:
        LOG.warning("Lippen-Lauf scheiterte (Szene %d, %d Fenster) - Standbild", nr, lp.ausfaelle)
        _tag_hinweis(c, aid, f"lippen_ausgefallen_{c.heute():%Y_%m_%d}", SATZ_LIPPEN_AUSGEFALLEN)
    if lp.gekappt:
        LOG.info("Lippen-Obergrenze erreicht (Szene %d, %d Fenster) - Standbild", nr, lp.gekappt)
        _tag_hinweis(c, aid, f"lippen_gekappt_{c.heute():%Y_%m_%d}", SATZ_LIPPEN_GEKAPPT)


def _lippen_pause_merken(c: _Lauf, lp) -> None:
    """Nach einer Szene: hat ihr Lippen-Objekt die Laeufe nach einem Zeitlimit oder einem aufgegebenen Warten auf die
    Sperre eingestellt (lippen.Lippen.eingestellt), pausieren die Personen bis jetzt + lippen.SPERRE_S
    (_lippen_bereit sagt bis dahin nicht bereit; die Werke warten vor dem Sprechen). Wirft nie."""
    try:
        if lp is None or getattr(lp, "eingestellt", False) is not True:
            return
        c.gedaechtnis["lippen_pause_bis"] = c.jetzt() + lippen.SPERRE_S
        LOG.warning("Lippen-Laufzeit eingestellt (Zeitlimit) - Personen warten %d s", lippen.SPERRE_S)
    except Exception as e:  # noqa: BLE001
        LOG.warning("Pause der Lippen-Laufzeit nicht gemerkt: %s", type(e).__name__)


def _lippen_clips_weg(ordner: Path) -> None:
    """Lippen-Clips (LIPPEN_CLIPS, Daten einer Person) direkt im Ordner einer Szene entfernen, auf jedem Weg aus dem
    Bau der Szene. Keine andere Datei, kein Ordner. Wirft nie."""
    try:
        with os.scandir(ordner) as eintraege:
            namen = [e.name for e in eintraege
                     if fnmatch.fnmatch(e.name, LIPPEN_CLIPS) and not e.is_dir(follow_symlinks=False)]
    except OSError:
        return
    for name in namen:
        try:
            os.remove(Path(ordner) / name)
        except FileNotFoundError:
            pass
        except OSError as e:
            LOG.warning("Lippen-Clip der Szene nicht entfernt: %s", type(e).__name__)


def _marke_auffrischen(ordner: Path) -> None:
    """Die Marke einer Person im Ordner der Szene auf jetzt setzen (fehlt sie, neu anlegen): solange die Szene
    arbeitet, haelt das stuendliche Aufraeumen eines anderen Prozesses sie nie fuer einen Rest. Wirft nie."""
    try:
        _person_marke_setzen(ordner)
    except Exception as e:  # noqa: BLE001
        LOG.warning("Marke der Szene nicht aufgefrischt: %s", type(e).__name__)


class _LippenMitMarke:
    """Das `lippen=` fuer den Renderer bei einer Person: ruft lippen.Lippen.clip und frischt danach die Marke im
    Ordner der Szene auf, auch wenn der Lauf nichts liefert. Wirft nie (eine Ausnahme zaehlt als Ausfall und gibt
    None, das Standbild). Die Zaehler bleiben die des Lippen-Objekts (ausfaelle, gekappt)."""

    def __init__(self, lp, ordner: Path):
        self.lp, self.ordner = lp, Path(ordner)

    @property
    def ausfaelle(self) -> int:
        return self.lp.ausfaelle

    @property
    def gekappt(self) -> int:
        return self.lp.gekappt

    def __call__(self, wav: Path, ab_s: float, dauer_s: float) -> Path | None:
        try:
            return self.lp.clip(wav, ab_s, dauer_s)
        except Exception as e:  # noqa: BLE001 - ein Lippen-Lauf laesst die Szene nie scheitern
            LOG.warning("Lippen-Lauf scheiterte: %s", type(e).__name__)
            try:
                self.lp.ausfaelle += 1
            except Exception:  # noqa: BLE001
                pass
            return None
        finally:
            _marke_auffrischen(self.ordner)


def _person_marke_setzen(ordner: Path) -> None:
    """Vor dem Sprechen fuer eine Person: die leere Datei PERSON_MARKE in den Ordner der Szene (frischer Zeitstempel).
    Nach einem Absturz leert das stuendliche Aufraeumen einen so markierten Ordner (_lippen_reste_aufraeumen) und
    entfernt einen so markierten Spiegel des Renderers (_spiegel_aufraeumen; der Renderer legt dort eine frische
    Marke zuerst an). Wirft OSError, wenn sie sich nicht schreiben laesst."""
    pfad = Path(ordner) / PERSON_MARKE
    pfad.write_bytes(b"")
    os.utime(pfad)


def _ist_szenen_ton(name: str) -> bool:
    return any(fnmatch.fnmatch(name, muster) for muster in SZENE_TON)


def _szene_leeren(ordner: Path, jetzt: float | None = None) -> int:
    """Alle echten Dateien direkt in `ordner` entfernen, ausser dem Ton der Szene (SZENE_TON: *.wav, ablauf.json).
    Bilder und Videos einer Person (Standbilder, Clips, Roh- und fertiges Video, Seite) sind danach weg. Echte
    Unterordner bleiben (der Renderer legt nur schriften/ an: Schriftdateien). Mit `jetzt` bleibt jede Datei, deren
    Zeitstempel nach `jetzt` liegt. PERSON_MARKE geht zuletzt und nur, wenn keine andere Datei bleiben musste (nicht
    entfernbar, Zeitstempel in der Zukunft, Verknuepfung oder keine echte Datei); sonst bleibt sie, und das naechste
    stuendliche Aufraeumen versucht es wieder. Gibt die Zahl der entfernten Dateien. Wirft nie."""
    entfernt, geblieben = 0, False
    try:
        with os.scandir(ordner) as eintraege:
            namen = [e.name for e in eintraege if not _ist_szenen_ton(e.name) and e.name != PERSON_MARKE]
    except OSError:
        return 0
    for name in namen:
        pfad = Path(ordner) / name
        try:
            st = os.lstat(pfad)
            link = video_figuren.verknuepfung(pfad)
            if stat.S_ISDIR(st.st_mode) and not link:
                continue                          # echter Unterordner: Schriften, nichts von der Person
            if not stat.S_ISREG(st.st_mode) or link or (jetzt is not None and st.st_mtime > jetzt):
                geblieben = True
                continue
            os.remove(pfad)
            entfernt += 1
        except FileNotFoundError:
            continue
        except OSError as e:
            geblieben = True
            LOG.warning("Datei der Szene nicht entfernt: %s", type(e).__name__)
    if not geblieben:
        marke = Path(ordner) / PERSON_MARKE
        try:
            if stat.S_ISREG(os.lstat(marke).st_mode) and not video_figuren.verknuepfung(marke):
                os.remove(marke)
                entfernt += 1
        except FileNotFoundError:
            pass
        except OSError as e:
            LOG.warning("Marke der Szene nicht entfernt: %s", type(e).__name__)
    return entfernt


def _marke_alt(ordner: Path, jetzt: float) -> bool:
    """Ist `ordner` ein alter markierter Ordner? Er traegt eine echte Datei PERSON_MARKE, und die Marke UND jede echte
    Datei direkt darin sind aelter als LIPPEN_RESTE_S (gemessen an der neuesten von ihnen): ein laufender Render
    schreibt noch Dateien, und der Arbeiter frischt die Marke waehrend der Szene auf. Eine Datei oder Marke mit
    Zeitstempel in der Zukunft haelt den Ordner. Nicht lesbar heisst nicht alt. Wirft nie."""
    pfad = Path(ordner) / PERSON_MARKE
    try:
        st = os.lstat(pfad)
        if not stat.S_ISREG(st.st_mode) or video_figuren.verknuepfung(pfad):
            return False
        neueste = st.st_mtime
        with os.scandir(ordner) as eintraege:
            for e in eintraege:
                if e.is_file(follow_symlinks=False):
                    neueste = max(neueste, e.stat(follow_symlinks=False).st_mtime)
    except OSError:
        return False
    return neueste <= jetzt and jetzt - neueste > LIPPEN_RESTE_S


_AID8 = re.compile(r"[0-9a-fA-F]{8}")          # Ordner eines Auftrags (arbeitsordner)
_SZENE_ORDNER = re.compile(r"s[0-9]{1,4}")      # Ordner einer Szene darin


def _echte_unterordner(eltern: Path, muster: re.Pattern) -> list[Path]:
    """Unterordner mit passendem Namen, ohne Verknuepfungen (Symlink, Junction): nichts ausserhalb wird betreten."""
    try:
        with os.scandir(eltern) as eintraege:
            namen = [e.name for e in eintraege if muster.fullmatch(e.name)]
    except OSError:
        return []
    return [eltern / n for n in namen if not video_figuren.verknuepfung(eltern / n) and (eltern / n).is_dir()]


def _lippen_reste_aufraeumen(wurzel: Path, jetzt: float) -> int:
    """Reste nach einem Absturz in den Ordnern der Szenen <wurzel>/<aid8>/s<nr>: ein Ordner mit einer Marke
    PERSON_MARKE, die mehr als LIPPEN_RESTE_S vor `jetzt` liegt, wird geleert bis auf den Ton der Szene
    (_szene_leeren, Dateien mit Zeitstempel nach `jetzt` bleiben); dazu geht in jedem Ordner jede Datei LIPPEN_CLIPS,
    deren Zeitstempel mehr als LIPPEN_RESTE_S vor `jetzt` liegt. Nur echte Dateien; keine Verknuepfung wird betreten
    oder entfernt. Ordner ohne Marke behalten alles ausser alten Lippen-Clips. Unabhaengig von der Liste der Personen
    (es sind nur Kopien fuers Rendern). Der behaltene Ton liegt in <aid8>/ton/ und passt nicht auf das Muster der
    Szenen-Ordner. Gibt die Zahl der entfernten Dateien. Wirft nie."""
    entfernt = 0
    try:
        for auftrag in _echte_unterordner(Path(wurzel), _AID8):
            for szene in _echte_unterordner(auftrag, _SZENE_ORDNER):
                if _marke_alt(szene, jetzt):
                    entfernt += _szene_leeren(szene, jetzt)
                try:
                    with os.scandir(szene) as eintraege:
                        namen = [e.name for e in eintraege if fnmatch.fnmatch(e.name, LIPPEN_CLIPS)]
                except OSError:
                    continue
                for name in namen:
                    pfad = szene / name
                    try:
                        st = os.lstat(pfad)
                        if (not stat.S_ISREG(st.st_mode) or video_figuren.verknuepfung(pfad)
                                or jetzt - st.st_mtime <= LIPPEN_RESTE_S):
                            continue
                        os.remove(pfad)
                        entfernt += 1
                    except FileNotFoundError:
                        continue
                    except OSError as e:
                        LOG.warning("Alten Lippen-Clip nicht entfernt: %s", type(e).__name__)
    except Exception as e:  # noqa: BLE001 - das Aufraeumen haelt die Werkbank nie auf
        LOG.warning("Alte Lippen-Clips aufraeumen scheiterte: %s", type(e).__name__)
    return entfernt


def _szene_ordner_weg(ordner: Path, person: bool) -> None:
    """Den Ordner einer Szene am Ende entfernen. Bei einer Person nur, wenn nach dem Leeren (_szene_leeren) keine Marke
    PERSON_MARKE mehr darin liegt: liegt sie noch, blieb eine Datei der Person (etwa gesperrt), und der Ordner bleibt
    fuer das stuendliche Aufraeumen (_lippen_reste_aufraeumen findet ihn an der Marke). Ohne Person wie bisher. Wirft
    nie."""
    if person and os.path.lexists(Path(ordner) / PERSON_MARKE):
        LOG.warning("Ordner der Szene bleibt fuer das Aufraeumen: eine Datei der Person liess sich nicht entfernen")
        return
    shutil.rmtree(ordner, ignore_errors=True)


def _zusammen_reste_aufraeumen(wurzel: Path, jetzt: float) -> int:
    """Reste nach einem Absturz beim Zusammenfuegen: video_zusammen legt die Clips der Szenen in
    <wurzel>/<aid8>/ZUSAMMEN_ORDNER und raeumt ihn nur auf einem geordneten Weg. In jedem echten Ordner eines Auftrags
    (Muster wie die Szenen, keine Verknuepfung) wird ein echter Unterordner ZUSAMMEN_ORDNER (keine Verknuepfung),
    dessen neueste echte Datei mehr als ZUSAMMEN_RESTE_S vor `jetzt` liegt, von seinen echten Dateien geleert und dann
    entfernt, wenn er leer ist. Ohne echte Datei bleibt er; eine Datei mit Zeitstempel in der Zukunft haelt ihn. Keine
    Marke: das Alter genuegt (ein Zusammenfuegen dauert Minuten). Unterordner und Verknuepfungen darin werden weder
    betreten noch entfernt. Unabhaengig von der Liste der Personen. Gibt die Zahl der entfernten Dateien. Wirft nie."""
    entfernt = 0
    try:
        for auftrag in _echte_unterordner(Path(wurzel), _AID8):
            ordner = auftrag / ZUSAMMEN_ORDNER
            try:
                if video_figuren.verknuepfung(ordner) or not stat.S_ISDIR(os.lstat(ordner).st_mode):
                    continue
                with os.scandir(ordner) as eintraege:
                    dateien = [(e.name, e.stat(follow_symlinks=False).st_mtime) for e in eintraege
                               if e.is_file(follow_symlinks=False) and not video_figuren.verknuepfung(ordner / e.name)]
            except OSError:
                continue
            if not dateien:
                continue
            neueste = max(t for _, t in dateien)
            if neueste > jetzt or jetzt - neueste <= ZUSAMMEN_RESTE_S:
                continue
            for name, _ in dateien:
                try:
                    os.remove(ordner / name)
                    entfernt += 1
                except FileNotFoundError:
                    continue
                except OSError as e:
                    LOG.warning("Datei zum Zusammenfuegen nicht entfernt: %s", type(e).__name__)
            try:
                os.rmdir(ordner)
            except OSError:
                pass                              # nicht leer (Unterordner, gesperrte Datei): bleibt
    except Exception as e:  # noqa: BLE001 - das Aufraeumen haelt die Werkbank nie auf
        LOG.warning("Reste zum Zusammenfuegen aufraeumen scheiterte: %s", type(e).__name__)
    return entfernt


def _spiegel_ort() -> tuple[Path, re.Pattern] | None:
    """Ordner und Namensmuster der Spiegel, die video_rendern.szene_rendern fuer einen Ordner ausserhalb von WERKBANK
    anlegt (WERKBANK / SPIEGEL_NAME.format(uuid4().hex), eine Kopie des Ordners der Szene). Beides aus video_rendern
    gelesen: der Text vor dem Feld ist Unterordner und Vorsilbe, die Laenge des Felds die Zahl der Hex-Zeichen. Statt
    WERKBANK gilt SPIEGEL_WURZEL, wenn gesetzt (Tests). Passt der Name nicht in diese Form, None (nichts geraeumt)."""
    vorlage = video_rendern.SPIEGEL_NAME
    leer = vorlage.format("")
    laenge = len(vorlage.format("0" * 64)) - len(leer)
    teile = leer.replace("\\", "/").split("/")
    if not 0 < laenge < 64 or len(teile) < 2 or not teile[-1] or any(t in ("", ".", "..") for t in teile[:-1]):
        return None
    basis = video_rendern.WERKBANK if SPIEGEL_WURZEL is None else SPIEGEL_WURZEL
    return (Path(basis).joinpath(*teile[:-1]),
            re.compile(re.escape(teile[-1]) + f"[0-9a-f]{{{laenge}}}"))


def _spiegel_weg(spiegel: Path) -> None:
    """Einen Spiegel ganz entfernen, PERSON_MARKE zuletzt: scheitert vorher etwas, bleibt die Marke (und das naechste
    Aufraeumen versucht es wieder). Eine Verknuepfung darin wird nur selbst entfernt, nie betreten. Wirft OSError."""
    with os.scandir(spiegel) as eintraege:
        namen = [e.name for e in eintraege if e.name != PERSON_MARKE]
    for name in namen:
        pfad = spiegel / name
        if video_figuren.verknuepfung(pfad):
            try:
                os.remove(pfad)
            except (IsADirectoryError, PermissionError):
                os.rmdir(pfad)                    # Verknuepfung auf einen Ordner: nur sie selbst
        elif stat.S_ISDIR(os.lstat(pfad).st_mode):
            shutil.rmtree(pfad)
        else:
            os.remove(pfad)
    marke = spiegel / PERSON_MARKE
    if os.path.lexists(marke):
        os.remove(marke)
    os.rmdir(spiegel)


def _spiegel_aufraeumen(jetzt: float) -> int:
    """Reste nach einem Absturz waehrend des Renderns: jeder echte Ordner (keine Verknuepfung) unter dem Ort der
    Spiegel (_spiegel_ort), dessen Name ganz auf das Muster passt und der eine Marke PERSON_MARKE aelter als
    LIPPEN_RESTE_S traegt (_marke_alt; eine Marke in der Zukunft ist nicht alt), wird ganz entfernt. Die Marke kommt
    mit, weil der Spiegel eine Kopie des Ordners der Szene ist und sie vor dem Rendern dort liegt. Ordner ohne Marke
    bleiben. Ein gescheitertes Entfernen wird gemeldet (nur die Art des Fehlers). Gibt die Zahl der entfernten
    Spiegel. Wirft nie."""
    entfernt = 0
    try:
        ort = _spiegel_ort()
        if ort is None:
            LOG.warning("Ort der Spiegel nicht bestimmbar - nichts geraeumt")
            return 0
        wurzel, muster = ort
        if not os.path.isdir(wurzel) or video_figuren.verknuepfung(wurzel):
            return 0
        for spiegel in _echte_unterordner(wurzel, muster):
            if not _marke_alt(spiegel, jetzt):
                continue
            try:
                _spiegel_weg(spiegel)
                entfernt += 1
            except OSError as e:
                LOG.warning("Spiegel einer Szene nicht entfernt: %s", type(e).__name__)
    except Exception as e:  # noqa: BLE001 - das Aufraeumen haelt die Werkbank nie auf
        LOG.warning("Spiegel aufraeumen scheiterte: %s", type(e).__name__)
    return entfernt


def _arbeitswurzel(c: _Lauf) -> Path:
    """Wurzel der Arbeitsordner: eine Szene liegt unter <wurzel>/<aid8>/s<nr> (arbeitsordner)."""
    return Path(c.ordner("0" * 8, 1)).parent.parent


def _personen_aufraeumen(c: _Lauf) -> None:
    """Am Anfang eines Durchlaufs, hoechstens einmal je PERSONEN_ABSTAND_S (Zeitstempel im Gedaechtnis, ueber
    c.jetzt): alte Lippen-Clips und alte markierte Ordner in den Arbeitsordnern leeren (_lippen_reste_aufraeumen),
    alte markierte Spiegel des Renderers entfernen (_spiegel_aufraeumen), alte Ordner zum Zusammenfuegen leeren
    (_zusammen_reste_aufraeumen) und die Liste der
    Personen lesen. Ist sie eine frozenset, raeumt video_figuren.personen_aufraeumen den Zwischenspeicher danach auf
    (Personen, deren Einwilligung zurueckgenommen ist). None, jede andere Antwort und jede Ausnahme heissen nicht
    lesbar: nichts wird geloescht, neuer Versuch nach PERSONEN_FEHLER_ABSTAND_S. Wirft nie."""
    g = c.gedaechtnis
    try:
        jetzt = c.jetzt()
        if g.get("personen_naechst") is not None and jetzt < g["personen_naechst"]:
            return
        try:
            reste = _lippen_reste_aufraeumen(_arbeitswurzel(c), time.time())
            if reste:
                LOG.info("Alte Lippen-Clips entfernt: %d", reste)
        except Exception as e:  # noqa: BLE001
            LOG.warning("Alte Lippen-Clips aufraeumen scheiterte: %s", type(e).__name__)
        spiegel = _spiegel_aufraeumen(time.time())
        if spiegel:
            LOG.info("Alte Spiegel einer Szene entfernt: %d", spiegel)
        try:
            zusammen = _zusammen_reste_aufraeumen(_arbeitswurzel(c), time.time())
            if zusammen:
                LOG.info("Alte Dateien zum Zusammenfuegen entfernt: %d", zusammen)
        except Exception as e:  # noqa: BLE001
            LOG.warning("Reste zum Zusammenfuegen aufraeumen scheiterte: %s", type(e).__name__)
        try:
            gueltig = c.personen_quelle()
            fehler = None if isinstance(gueltig, frozenset) else "nicht_lesbar"
        except Exception as e:  # noqa: BLE001 - auch RecursionError: nie loeschen, was nicht sicher gelesen ist
            gueltig, fehler = None, type(e).__name__
        if fehler:
            g["personen_naechst"] = jetzt + PERSONEN_FEHLER_ABSTAND_S
            LOG.warning("Liste der Personen nicht lesbar (%s) - nichts aufgeraeumt", fehler)
            return
        g["personen_naechst"] = jetzt + PERSONEN_ABSTAND_S
        entfernt = video_figuren.personen_aufraeumen(gueltig)
        if entfernt:
            LOG.info("Personen aufgeraeumt: %d Fassungen", entfernt)
    except Exception as e:  # noqa: BLE001 - das Aufraeumen haelt die Werkbank nie auf
        LOG.warning("Personen aufraeumen scheiterte: %s", type(e).__name__)


def _buchen(c: _Lauf, art: str, aid8: str, nr: int, weg: str, ergebnis: str) -> bool:
    try:
        c.tageszaehler.buchen(art, aid8, nr, weg, ergebnis)
        return True
    except ZaehlerFehler as e:
        LOG.warning("Zaehler buchen scheiterte (%s)", type(e).__name__)
        return False


def _sprechen_gezaehlt(c: _Lauf, weg: str | None, aid8: str, nr: int, text: str, stimme: str, ordner: Path,
                       aussprache: dict[str, str] | None = None, takt: dict | None = None):
    """`c.sprechen` mit Buchung nach dem Sprechen: direkt die Ergebniszeile (die gezaehlte Zeile steht schon),
    ueber den Dienst eine gezaehlte Zeile nur, wenn ElevenLabs sprach oder sprechen sollte. aussprache: die Liste
    der Firma (Brief 6), geht unveraendert an `c.sprechen`; an der Zaehlung aendert sie nichts. takt: Schluesselwoerter
    fuers Sprechen im Takt (`_takt_fuer`); None laesst den Aufruf wie bisher, damit jedes `sprechen` ohne diese
    Schluesselwoerter weiter passt.
    Schalter nur lokal (`nur_lokal`): zusaetzlich `senden=kurzform_probe.lokal_senden`, jeder Satz geht also mit
    der lokalen Stimme an den Sprech-Dienst; nennt die Antwort eine andere, scheitert die Szene (StimmeFehler).
    `weg` ist dann None (`_sprech_weg`): gezaehlt wird nur ein Satz, den der Dienst trotzdem bezahlt sprach, wie
    ein bezahlter Satz, der danach scheiterte. Ohne Schalter bleibt der Aufruf wortgleich wie bisher."""
    weiter = {"senden": kurzform_probe.lokal_senden} if nur_lokal() else {}
    try:
        gesprochen = c.sprechen(text, stimme, ordner, aussprache=aussprache or {}, **(takt or {}), **weiter)
    except Exception as e:
        if _bezahlt_trotz_schalter(e) and c.tageszaehler is not None:
            _dienst_buchen(c, aid8, nr, "fehler")
        elif weg == "direkt":
            _buchen(c, "ergebnis", aid8, nr, weg, "fehler")
        elif weg == "dienst" and getattr(e, "elevenlabs", False) is True:
            _dienst_buchen(c, aid8, nr, "fehler")
        raise
    if weg == "direkt":
        _buchen(c, "ergebnis", aid8, nr, weg, "ok")
    elif weg == "dienst" and str(getattr(gesprochen, "engine", "")) == "elevenlabs":
        _dienst_buchen(c, aid8, nr, "ok")
    return gesprochen


def _dienst_buchen(c: _Lauf, aid8: str, nr: int, ergebnis: str) -> None:
    """Der Dienst sprach heute ueber ElevenLabs: ab jetzt gilt die Grenze auch fuer ihn (auch wenn die Zeile
    nicht geschrieben werden konnte - dann wartet die naechste Szene, weil der Zaehler nicht schreibbar ist)."""
    c.gedaechtnis["tag_dienst"] = c.heute().isoformat()
    _buchen(c, "sprechen", aid8, nr, "dienst", ergebnis)


_FAKTEN_ZUSATZ = "+fakten"
_OHNE_LISTE_GEMELDET: set[int] = set()     # Eintraege ohne Mandantenliste: eine Warnzeile je Eintrag und Prozess


def _erklaer_eintrag(werk: dict) -> tuple[str, str, str, bool] | None:
    """(Ordner, Anzeigename, Logo-Datei, Fakten erlaubt) des ersten Eintrags, dessen Muster auf den Konzeptnamen passt
    UND dessen Mandantenliste den Mandanten des Werks nennt; sonst None. Ohne Liste gilt ein Eintrag fuer niemanden."""
    eingabe = werk.get("eingabe") if isinstance(werk.get("eingabe"), dict) else {}
    konzept = eingabe.get("konzept") if isinstance(eingabe.get("konzept"), dict) else {}
    name = str(konzept.get("name") or "").strip().casefold()
    mandant = str(werk.get("mandant") or "").strip().casefold()
    if not name or not mandant:
        return None
    for index, teil in enumerate(os.environ.get("WERKBANK_ERKLAER_MARKEN", "").split(";"), start=1):
        muster, _, ziel = teil.partition("=")
        ordner, anzeige, logo, liste = ([x.strip() for x in ziel.split("|", 3)] + ["", "", ""])[:4]
        muster = muster.strip().casefold()
        if not (muster and ordner):
            continue
        erlaubt: dict[str, bool] = {}            # Mandant -> Fakten der Erklaer-Firma erlaubt
        for eintrag in liste.split(","):
            eintrag = eintrag.strip().casefold()
            fakten = eintrag.endswith(_FAKTEN_ZUSATZ)
            eintrag = eintrag[:-len(_FAKTEN_ZUSATZ)].strip() if fakten else eintrag
            if eintrag:
                erlaubt[eintrag] = erlaubt.get(eintrag, False) or fakten
        if not erlaubt:
            if index not in _OHNE_LISTE_GEMELDET:    # nie Mandant, Ordner oder Konzeptname im Log
                _OHNE_LISTE_GEMELDET.add(index)
                LOG.warning("WERKBANK_ERKLAER_MARKEN: Eintrag %d ohne Mandantenliste gilt fuer niemanden", index)
            continue
        if mandant in erlaubt and fnmatch.fnmatchcase(name, muster):
            return ordner, an_wortgrenze(anzeige or ordner), logo, erlaubt[mandant]
    return None


def erklaer_marke(werk: dict) -> tuple[str, str, str] | None:
    """(Firmenordner, Anzeigename, Logo-Datei oder "") fuer das Erklaervideo dieses Auftrags, oder None (= Marke des
    Mandanten).

    WERKBANK_ERKLAER_MARKEN = "Muster=Ordner|Anzeigename|Logo-Datei|mandant1,mandant2;Muster2=Ordner2|||mandant3":
    das Muster (wie bei Dateinamen, * und ?, ohne Gross-/Kleinschreibung) passt auf den Namen des Konzepts
    (eingabe.konzept.name); es gilt der erste passende Eintrag, dessen Mandantenliste (viertes Feld, kommagetrennt,
    ohne Gross-/Kleinschreibung) den Mandanten des Werks nennt. Fail-closed (Brief 3, 15.12.): ein Eintrag ohne
    Liste gilt fuer keinen Mandanten. Der Zusatz "+fakten" an einem Mandanten (z. B. "firma-a+fakten") erlaubt
    zusaetzlich die Fakten der Erklaer-Firma im Kontext (`fakten_mandant`). Leere Felder dazwischen sind erlaubt.
    Der Ordner ist ein Firmenordner im Markenwissen (companys/<Ordner>/Marke.md); ohne Anzeigename steht der Ordner
    in der Kopfzeile. Die Logo-Datei (ganzer Pfad, .png oder .jpg) ist freiwillig und geht vor dem Logo des Ordners.
    So laeuft eine Videoreihe im Aussehen einer anderen Firma, ohne dass der Mandant wechselt."""
    eintrag = _erklaer_eintrag(werk)
    return eintrag[:3] if eintrag else None


def erklaer_an(werk: dict) -> bool:
    """Ist der Erklaer-Rahmen fuer dieses Werk an? Reihenfolge Auftrag vor Marke vor Rechner (video_setup.werte):
    eingabe.stil = "erklaer" schaltet ihn ein; sonst der gespeicherte Foliensatz der Marke ("erklaer" an, "standard"
    aus); ohne gespeicherte Wahl (kein Setup, Foliensatz leer oder ein Skill, Setup nicht lesbar) WERKBANK_ERKLAER=1
    fuer alle (Vorgabe: aus), wie bisher. Gilt fuer den Rahmen und fuer den Stil der Erklaer-Marke (`stil_mandant`)."""
    try:
        eingabe = werk.get("eingabe") if isinstance(werk.get("eingabe"), dict) else {}
        if eingabe.get("stil") == "erklaer":
            return True
        return video_setup.werte(werk).rahmen is True
    except Exception:  # noqa: BLE001 - kaputtes Werk: Rahmen aus
        return False


_FIGUR_ZUSATZ = ("figur_ablage", "figur_fassung", "figur_art", "kennzeichen")


def erklaer_rahmen(werk: dict, zeile: dict, figur: dict | None = None) -> dict | None:
    """Rahmen des Erklaervideos fuer eine Szene ({firma, titel, stufe, stufe_nr, stufen, figur, ...}) oder None.
    Eingeschaltet wie in `erklaer_an`.
    Ohne `figur` kommt die Figur aus eingabe.figur, sonst WERKBANK_FIGUR, sonst "tux"; in der ersten und letzten
    Szene und in Szenen mit der Bildart "avatar_gross" ist sie gross. Mit `figur` (Ergebnis von
    lippen.figur_felder, siehe _figur) kommen figur, figur_name, schild und, wenn vorhanden, figur_ablage,
    figur_fassung, figur_art und kennzeichen daraus; ein Woerterbuch ohne den Schluessel "figur" heisst: keine
    Figur (figur None)."""
    rahmen = _erklaer_rahmen_heute(werk, zeile)
    if rahmen is None or figur is None:
        return rahmen
    if "figur" not in figur:
        return {**rahmen, "figur": None, "figur_name": ""}
    rahmen.update(figur=figur["figur"], figur_name=figur.get("figur_name") or "")
    rahmen.update({k: figur[k] for k in ("schild", *_FIGUR_ZUSATZ) if k in figur})
    return rahmen


def _erklaer_rahmen_heute(werk: dict, zeile: dict) -> dict | None:
    """erklaer_rahmen ohne Figur der Marke (wie bis zum 24.12.2026)."""
    if not erklaer_an(werk):
        return None
    eingabe = werk.get("eingabe") if isinstance(werk.get("eingabe"), dict) else {}
    gliederung = werk.get("gliederung") if isinstance(werk.get("gliederung"), dict) else {}
    namen = [str(st.get("name") or st.get("titel") or "") for st in gliederung.get("stufen") or [] if isinstance(st, dict)]
    stufe = str(zeile.get("stufe") or "")
    nummern = sorted(int(s["nr"]) for s in werk.get("szenen") or [] if isinstance(s, dict) and isinstance(s.get("nr"), int))
    figur = str(eingabe.get("figur") or os.environ.get("WERKBANK_FIGUR", "") or "tux").strip().lower()
    marke = erklaer_marke(werk)
    marken_name = str(werk.get("mandant_name") or "").strip()      # Welle 1c: Name der Marke aus /arbeit
    return {"firma": marke[1] if marke else an_wortgrenze(str(eingabe.get("firma") or marken_name or werk.get("mandant") or "")),
            "titel": an_wortgrenze(str(gliederung.get("titel") or eingabe.get("thema") or "")),
            "stufe": an_wortgrenze(stufe), "stufe_nr": namen.index(stufe) + 1 if stufe in namen else None,
            "stufen": len(namen),
            "figur": figur, "figur_name": figur.capitalize(),
            "figur_gross": (bool(nummern) and zeile.get("nr") in (nummern[0], nummern[-1]))
                           or zeile.get("bildart") == "avatar_gross"}


def _layout_variante(zeile: dict, variante: int) -> int:
    """Variante, mit der die Szene gerendert wird (Folien-Layout): variante + layout_versatz (Migration 115). "Nur Ton
    neu" zaehlt variante hoch und layout_versatz herunter, das Layout bleibt also. Fehlt das Feld (alter Server) oder
    ist es keine ganze Zahl, gilt 0. Dateiname und Clip-Schutz nehmen weiter die echte variante."""
    versatz = zeile.get("layout_versatz")
    if not isinstance(versatz, int) or isinstance(versatz, bool):
        versatz = 0
    return variante + versatz


def _takt_fuer(werk: dict, zeile: dict, nr: int) -> dict | None:
    """Schluesselwoerter fuers Sprechen im Takt (22.12.2026): nur hochkant, im Format, mit dem die Szene gerendert
    wird. Die letzte Szene des Werks (hoechste nr, gezaehlt wie in erklaer_rahmen) haelt am Ende ENDHALT_S, damit das
    Video nicht mitten im Ausklang endet. Quer: None, der Aufruf bleibt wie bisher."""
    if video_slides.format_von(zeile) != "hoch":
        return None
    nummern = [s["nr"] for s in werk.get("szenen") or [] if isinstance(s, dict) and isinstance(s.get("nr"), int)]
    letzte = nr >= max([*nummern, nr])      # die eigene Szene zaehlt immer mit, auch in einer alten Momentaufnahme
    return {"takt": True, "endhalt_s": video_takt.ENDHALT_S if letzte else 0.0}


def _ton_meta(variante: int, zeile: dict, stimme: str, takt: dict | None) -> dict:
    """Was zum behaltenen Ton einer Szene gehoert, damit er spaeter nur zur selben Szene passt."""
    return {"variante": variante, "sprechtext": str(zeile.get("sprechtext") or ""), "stimme": stimme,
            "takt": takt is not None}


def _ton_wiederverwenden(c: _Lauf, werk: dict, zeile: dict, stimme: str, ordner: Path):
    """Der behaltene Ton fuer eine Reel-Szene, die nur wegen eines neuen Bildes neu gerendert wird, oder None (dann
    wird gesprochen wie immer). Einziges Zeichen ist ton_aus_variante der Zeile (120): nicht NULL heisst, der Ton der
    Variante mit genau dieser Nummer gilt. Er wird nur genommen, wenn ton.json genau diese Variante, denselben
    Sprechtext, dieselbe Stimme und den Takt nennt und die Szene jetzt im Takt gesprochen wuerde; die WAV-Dateien
    liegen danach in `ordner`. Passt er nicht, wird `ordner` wieder geleert. Wirft nie."""
    alt = zeile.get("ton_aus_variante")
    if not _ist_reel(werk) or not _ganzzahl(alt):
        return None
    try:
        nr = int(zeile["nr"])
        if _takt_fuer(werk, zeile, nr) is None:
            return None
        geladen = werkbank_ablage.ton_laden(werkbank_ablage.ton_ordner(str(werk["auftrag"]), nr), ordner)
        if geladen is None:
            LOG.warning("Behaltener Ton fehlt (Szene %d) - die Szene wird neu gesprochen", nr)
        else:
            meta, gesprochen = geladen
            erwartet = _ton_meta(alt, zeile, stimme, {})
            if (_ganzzahl(meta.get("variante")) and meta.get("takt") is True and gesprochen.takt is True
                    and all(meta.get(k) == v for k, v in erwartet.items())):
                LOG.info("Szene %d aus dem behaltenen Ton (Variante %d)", nr, alt)
                return gesprochen
            LOG.warning("Behaltener Ton passt nicht zur Szene %d - die Szene wird neu gesprochen", nr)
    except Exception as e:  # noqa: BLE001 - ohne behaltenen Ton wird gesprochen wie immer
        LOG.warning("Behaltener Ton nicht nutzbar: %s", type(e).__name__)
    shutil.rmtree(ordner, ignore_errors=True)        # nichts vom nicht passenden Ton bleibt fuers Sprechen liegen
    return None


def _ton_schluessel(aid: str, zeile: dict) -> tuple:
    return aid, zeile.get("nr"), zeile.get("ton_aus_variante")


def _ton_auffrischen(werk: dict, naechste: dict) -> None:
    """Die Szene wartet mit behaltenem Ton: ihn als benutzt vermerken (werkbank_ablage.ton_benutzt) und ebenso den
    Ordner des Auftrags mit den Bildern der Motive (werkbank_ablage.auftrag_benutzt), damit die Frist des taeglichen
    Aufraeumens ab diesem Warten zaehlt. Legt nichts an. Wirft nie."""
    try:
        aid = str(werk["auftrag"])
        if not werkbank_ablage.ton_benutzt(werkbank_ablage.ton_ordner(aid, naechste["nr"])):
            LOG.warning("Behaltener Ton beim Warten nicht als benutzt vermerkt")
        if not werkbank_ablage.auftrag_benutzt(aid):
            LOG.warning("Ordner des Auftrags beim Warten nicht als benutzt vermerkt")
    except Exception as e:  # noqa: BLE001 - das Warten haelt den Durchlauf nie auf
        LOG.warning("Behaltenen Ton auffrischen scheiterte: %s", type(e).__name__)


def _ton_vorab(c: _Lauf, werk: dict, naechste: dict) -> bool:
    """Vor den Pruefungen zum Sprechen: wird die naechste Szene aus dem behaltenen Ton gerendert? Nur ein Reel mit
    Motiven, ton_aus_variante eine ganze Zahl, und der Ton fuer genau diese Variante laedt und passt - dieselbe
    Pruefung wie nach dem Nehmen (_ton_wiederverwenden mit dem Lader der Ablage, in den Arbeitsordner der Szene, der
    danach wieder geleert wird). Ist der Ton fuer diese Szene und Variante einmal nach dem Nehmen nicht nutzbar
    gewesen (_ton_nicht_nutzbar), immer nein: dann wird mit allen Pruefungen gesprochen, nie im Kreis. Wirft nie."""
    if not _motiv_reel(werk) or not _ganzzahl(naechste.get("ton_aus_variante")) or not _ganzzahl(naechste.get("nr")):
        return False
    aid = str(werk["auftrag"])
    if _ton_schluessel(aid, naechste) in c.gedaechtnis["ton_kaputt"]:
        return False
    try:
        stimme, _ = stimme_bestimmen(werk, naechste, c.stimmen, c.konto)   # nur der Name; unbekannt hindert nicht
        ordner = Path(c.ordner(aid.replace("-", "")[:8], naechste["nr"]))
        shutil.rmtree(ordner, ignore_errors=True)
        passt = _ton_wiederverwenden(c, werk, naechste, stimme, ordner) is not None
        shutil.rmtree(ordner, ignore_errors=True)
        return passt
    except Exception as e:  # noqa: BLE001 - im Zweifel wird gesprochen wie immer
        LOG.warning("Behaltenen Ton vorab pruefen scheiterte: %s", type(e).__name__)
        return False


def _ton_nicht_nutzbar(c: _Lauf, aid: str, zeile: dict) -> None:
    """Merkt sich je Prozess: fuer diese Szene und Variante passt der behaltene Ton nicht (siehe _ton_vorab)."""
    c.gedaechtnis["ton_kaputt"].add(_ton_schluessel(aid, zeile))
    LOG.warning("Behaltener Ton fuer Szene %s nicht nutzbar - sie wird beim naechsten Mal gesprochen", zeile.get("nr"))


def _ton_behalten(aid: str, nr: int, ordner: Path, gesprochen, meta: dict) -> None:
    """Den Ton der Szene behalten (werkbank_ablage.ton_sichern), damit ein spaeteres "Bild neu" ihn wieder findet.
    Scheitert das, nur eine Warnung: die Szene ist trotzdem fertig."""
    try:
        werkbank_ablage.ton_sichern(ordner, werkbank_ablage.ton_ordner(aid, nr), gesprochen, meta)
    except Exception as e:  # noqa: BLE001
        LOG.warning("Ton der Szene %d nicht behalten: %s", nr, type(e).__name__)


def _quellenzeile(c: _Lauf, werk: dict, zeile: dict) -> str:
    """Text der Quellenzeile auf der Folie, nur bei belege = quelle_nennen; "" sonst und ohne nennbare Quelle. Sie
    entsteht beim Rendern aus den gespeicherten Belegen und wird nirgends gespeichert. Wirft nie."""
    try:
        v = _vorgaben(c, werk)
        if v is None or v.steuerung["belege"] != "quelle_nennen":
            return ""
        return video_quellen.quellenzeile(zeile.get("belege"))
    except Exception as e:  # noqa: BLE001 - eine Zugabe: der Ton ist schon bezahlt, die Szene entsteht ohne sie
        LOG.warning("Quellenzeile nicht feststellbar: %s", type(e).__name__)
        return ""


# --- Strich-Reel (31.12.2026): beide Szenen zeichnet strichfilm aus der Auftragsdatei --------------------------------
# Gesprochen wird je Rolle einmal fuer das ganze Reel, vor der ersten Szene; die zweite Szene und jeder Neubau nehmen
# denselben Ton (werkbank_ablage.strich_ordner). Alles, was fehlt (Schalter, Stimme, Tagesgrenze), laesst das Reel VOR
# dem Nehmen einer Szene warten: keine Leihe, nichts gesprochen, nichts gezaehlt.

def _strich_wartet(c: _Lauf, aid: str, grund: str, satz: str) -> str:
    """Das Reel wartet, mit einem Hinweis je Werk, Grund und Tag."""
    _tag_hinweis(c, aid, f"strich_{grund}_{c.heute():%Y_%m_%d}", satz)
    return "wartet"


def _strich_grenzen_frei(c: _Lauf, aid: str, offen: int, begonnen: bool) -> str | None:
    """None = `offen` Rollen duerfen jetzt sprechen, sonst das Ergebnis des Schritts. Zwei Grenzen: Strich-Reels am Tag
    (ein schon begonnenes zaehlt nicht noch einmal) und die gemeinsame Grenze der bezahlten Stimme. Das ganze Reel muss
    hineinpassen, damit es nicht halb gesprochen liegen bleibt. Ein kaputter Zaehler haelt an."""
    try:
        for z in (c.strich_zaehler, c.tageszaehler):
            if z is not None:
                z.schreibbar()
        reels = c.strich_zaehler.stand()[0] if c.strich_zaehler is not None and not begonnen else 0
        rollen = c.tageszaehler.stand()[0] if c.tageszaehler is not None else 0
    except ZaehlerFehler as e:
        _zaehler_kaputt(c, e)
        _zaehler_hinweis(c, aid)
        return "wartet"
    c.gedaechtnis["zaehler_kaputt"] = False
    n, grenze = werkbank_strich.tagesgrenze(), tagesgrenze()
    if c.strich_zaehler is not None and not begonnen and reels >= n:
        _strich_wartet(c, aid, f"tag_g{n}", werkbank_strich.SATZ_TAG.format(n=n))
        return "tagesgrenze"
    if c.tageszaehler is not None and rollen + offen > grenze:
        _strich_wartet(c, aid, f"stimme_g{grenze}", SATZ_TAGESGRENZE.format(n=grenze))
        return "tagesgrenze"
    return None


def _strich_fertige(c: _Lauf) -> frozenset:
    """Die fertigen deutschen Stimmen des Anbieters, hoechstens alle KONTO_FEHLER_ABSTAND_S gelesen (auch nach einem
    Fehler): ein wartendes Reel fragt sonst in jedem Durchlauf nach."""
    stand = c.gedaechtnis.get("strich_fertige")
    if stand is None or c.jetzt() - stand[0] >= KONTO_FEHLER_ABSTAND_S:
        try:
            liste = frozenset(c.deutsche_stimmen()) if c.deutsche_stimmen is not None else None
        except Exception as e:  # noqa: BLE001 - ohne Liste spricht keine fremde Stimme
            LOG.warning("Liste der fertigen Stimmen nicht lesbar: %s", type(e).__name__)
            liste = None
        stand = c.gedaechtnis["strich_fertige"] = (c.jetzt(), liste)
    if stand[1] is None:
        raise LookupError("Stimmenliste")
    return stand[1]


def _strich_stimmen_bereit(c: _Lauf, aid: str, auftrag: dict, ordner: Path) -> tuple[dict[str, str], str | None]:
    """(Stimme je Rolle, None), wenn jetzt gesprochen werden darf oder der Ton schon da ist; sonst ({}, Ergebnis)."""
    try:
        offen = strich_stimmen.offene_rollen(auftrag, ordner)
    except strich_stimmen.StrichStimmenFehler:
        return {}, None                   # unklar bezahlt: die Szene wird genommen und scheitert mit diesem Satz
    if not offen:
        return {}, None
    if nur_lokal() or not direkt_elevenlabs():
        return {}, _strich_wartet(c, aid, "stimmweg", werkbank_strich.SATZ_WEG)
    if c.sprechen is szene_sprechen and not video_stimme._schluessel_laden():   # sonst scheiterte es nach dem Vermerk
        return {}, _strich_wartet(c, aid, "schluessel", werkbank_strich.SATZ_SCHLUESSEL)
    wartet = _strich_grenzen_frei(c, aid, len(offen), strich_stimmen.begonnen(auftrag, ordner))
    if wartet is not None:
        return {}, wartet
    try:
        return strich_stimmen.stimmen_fuer(auftrag, lambda: _strich_fertige(c)), None
    except strich_stimmen.StrichStimmenFehler as e:
        return {}, _strich_wartet(c, aid, "stimme", e.grund + " Das Reel wartet.")


def _erzeugen_strich(c: _Lauf, werk: dict) -> str | None:
    """Hoechstens eine Szene eines Strich-Reels: sprechen, was noch fehlt, den Teil zeichnen, hochladen, melden."""
    aid = str(werk["auftrag"])
    _fehler_nachmelden(c, werk)
    if _naechste_szene(c, werk) is None:
        return None
    if not werkbank_strich.an():
        return _strich_wartet(c, aid, "aus", werkbank_strich.SATZ_AUS)
    ton, stimmen, auftrag, fehler = werkbank_ablage.strich_ordner(aid), {}, None, None
    try:
        auftrag = werkbank_strich.auftrag(werk["eingabe"]["kurzvideo"])
    except KurzformFehler as e:           # etwa eine inzwischen kleinere Zeichengrenze: die Szene scheitert mit dem Satz
        fehler = e
    else:
        stimmen, wartet = _strich_stimmen_bereit(c, aid, auftrag, ton)
        if wartet is not None:
            return wartet
    zeile = c.api.szene_nehmen(aid)
    if not zeile:
        return None
    sid, nr, variante = str(zeile["id"]), int(zeile["nr"]), int(zeile.get("variante") or 0)
    if sid in c.gedaechtnis["fehler_offen"]:
        return "fehler"
    if fehler is not None:
        return _szene_scheitert(c, sid, "vorbereiten", fehler)
    aid8 = aid.replace("-", "")[:8]
    ordner = Path(c.ordner(aid8, nr))
    ziel = ordner / f"wb-{aid8}-s{nr:02d}-f{variante}.mp4"
    begonnen = strich_stimmen.begonnen(auftrag, ton)

    def buchen(rolle: int) -> None:
        """Vor jedem Aufruf der bezahlten Stimme; ohne gebuchte Zeile geht nichts hinaus."""
        if rolle == 1 and not begonnen and c.strich_zaehler is not None:
            c.strich_zaehler.buchen("sprechen", aid8, nr, "strich", "begonnen")
        if c.tageszaehler is not None:
            c.tageszaehler.buchen("sprechen", aid8, nr, "direkt", "begonnen")

    phase = "vorbereiten"
    try:
        texte = strichfilm.sprechtexte(auftrag)
        if nr not in (1, 2) or str(zeile.get("sprechtext") or "") != texte[nr - 1]:
            raise KurzformFehler(werkbank_strich.SATZ_TEXT)
        shutil.rmtree(ordner, ignore_errors=True)   # hoechstens der letzte Versuch je Szene bleibt liegen
        ordner.mkdir(parents=True, exist_ok=True)
        phase = "sprechen"
        aufnahmen = strich_stimmen.sprechen(auftrag, ton, stimmen, c.sprechen, buchen, firmen_aussprache(werk))
        phase = "rendern"
        plan = strichfilm.planen(auftrag, aufnahmen)
        dauer = strichfilm.rendern(plan, ziel, nr, str(werk.get("mandant_name") or "").strip())
        phase = "hochladen"
        c.api.hochladen(aid, ziel.name, ziel)
        phase = "melden"
        c.api.szene_clip(sid, variante, ziel.name, round(dauer, 2), werkbank_strich.FORM, "elevenlabs")
        c.selbst(aid)                     # Selbstlauf (112): der Clip-Vorschlag wird sofort entschieden
    except ZaehlerFehler as e:            # nicht gebucht, also nicht gesendet: die Szene wartet, ihre Leihe laeuft ab
        _zaehler_kaputt(c, e)
        _zaehler_hinweis(c, aid)
        return None
    except Exception as e:  # noqa: BLE001 - jede Ausnahme gehoert dieser einen Szene
        if phase == "melden" and isinstance(e, ApiFehler) and e.code == 409 and STALE_CLIP in e.grund:
            LOG.warning("Clip nicht mehr gebraucht (409)")
            shutil.rmtree(ordner, ignore_errors=True)
            return None
        return _szene_scheitert(c, sid, phase, e)
    shutil.rmtree(ordner, ignore_errors=True)
    return "clip"


# --- Song-Reel (02.01.2027): die Szenen zeichnet songfilm aus Auftragsdatei und Song-Daten ------------------------------
# Gesprochen und bezahlt wird nichts. Schalter und Musik-Dienst werden VOR dem Nehmen einer Szene geprueft.

def _song_wartet(c: _Lauf, aid: str, grund: str, satz: str) -> str:
    """Das Reel wartet, mit einem Hinweis je Werk, Grund und Tag."""
    _tag_hinweis(c, aid, f"song_{grund}_{c.heute():%Y_%m_%d}", satz)
    return "wartet"


def _erzeugen_song(c: _Lauf, werk: dict) -> str | None:
    """Hoechstens eine Szene eines Song-Reels: den Teil zeichnen, hochladen, melden."""
    aid = str(werk["auftrag"])
    _fehler_nachmelden(c, werk)
    if _naechste_szene(c, werk) is None:
        return None
    if not werkbank_song.an():
        return _song_wartet(c, aid, "aus", werkbank_song.SATZ_AUS)
    auftrag, daten, fehler = None, None, None
    try:
        auftrag = werkbank_song.auftrag(werk["eingabe"]["kurzvideo"])
        daten = werkbank_song.song_daten(aid, auftrag, c.song_holen)
    except werkbank_song.SongWartet:
        return _song_wartet(c, aid, "dienst", werkbank_song.SATZ_DIENST)
    except KurzformFehler as e:           # die Szene scheitert mit dem Satz
        fehler = e
    zeile = c.api.szene_nehmen(aid)
    if not zeile:
        return None
    sid, nr, variante = str(zeile["id"]), int(zeile["nr"]), int(zeile.get("variante") or 0)
    if sid in c.gedaechtnis["fehler_offen"]:
        return "fehler"
    if fehler is not None:
        return _szene_scheitert(c, sid, "vorbereiten", fehler)
    aid8 = aid.replace("-", "")[:8]
    ordner = Path(c.ordner(aid8, nr))
    ziel = ordner / f"wb-{aid8}-s{nr:02d}-f{variante}.mp4"
    phase = "rendern"
    try:
        shutil.rmtree(ordner, ignore_errors=True)   # hoechstens der letzte Versuch je Szene bleibt liegen
        ordner.mkdir(parents=True, exist_ok=True)
        ergebnis = werkbank_song.teil_bauen(auftrag, daten, nr, str(zeile.get("sprechtext") or ""), ziel,
                                            str(werk.get("mandant_name") or "").strip())
        phase = "hochladen"
        c.api.hochladen(aid, ziel.name, ziel)
        phase = "melden"
        c.api.szene_clip(sid, variante, ziel.name, round(ergebnis.dauer_s, 2), werkbank_song.FORM, werkbank_song.FORM)
        c.selbst(aid)                     # Selbstlauf (112): der Clip-Vorschlag wird sofort entschieden
    except Exception as e:  # noqa: BLE001 - jede Ausnahme gehoert dieser einen Szene
        if phase == "melden" and isinstance(e, ApiFehler) and e.code == 409 and STALE_CLIP in e.grund:
            LOG.warning("Clip nicht mehr gebraucht (409)")
            shutil.rmtree(ordner, ignore_errors=True)
            return None
        return _szene_scheitert(c, sid, phase, e)
    shutil.rmtree(ordner, ignore_errors=True)
    if ergebnis.hinweise:                 # Ersatzfiguren, entfallene Szenen: einmal je Werk; die API nimmt 300 Zeichen
        _tag_hinweis(c, aid, "song_ersatz", " ".join(ergebnis.hinweise)[:300])
    return "clip"


def _erzeugen(c: _Lauf, werk: dict) -> str | None:
    if _ist_strich(werk):
        return _erzeugen_strich(c, werk)
    if _ist_song(werk):
        return _erzeugen_song(c, werk)
    aid = str(werk["auftrag"])
    _fehler_nachmelden(c, werk)
    naechste = _naechste_szene(c, werk)
    # "Bild neu" (Stufe C): wird die naechste Szene aus dem behaltenen Ton gerendert, gibt es keinen Weg zum Sprechen,
    # also auch keine der vier Pruefungen davor (keine Anfrage an den Sprech-Dienst, keine Tagesgrenze)
    wieder = naechste is not None and _ton_vorab(c, werk, naechste)
    if wieder and (_setup_nicht_lesbar_wartet(c, werk) or _ordner_wartet(c, werk) or _person_wartet(c, werk)
                   or _figur_fehlt_wartet(c, werk)):
        # Setup nicht lesbar oder die Person nicht bereit: die Szene entstuende mit einer anderen Figur als die
        # anderen des Videos. Vor dem Nehmen: keine Leihe, nichts gesprochen; der behaltene Ton bleibt in der Ablage
        # und gilt als benutzt (die Frist des taeglichen Aufraeumens zaehlt ab diesem Warten)
        _ton_auffrischen(werk, naechste)
        return "wartet"
    weg = None
    if not wieder:
        # Sperre nur lokal vor der Bereitschaftspruefung: mit Schalter und fremdem Sprech-Dienst geht keine Anfrage
        # hinaus. Vor dem Nehmen: keine Leihe, nichts gesprochen, nichts gebucht
        if _nur_lokal_gesperrt():
            if not _szene_wartet(c, werk):
                return None
            _tag_hinweis(c, aid, f"stimme_nur_lokal_{c.heute():%Y_%m_%d}", SATZ_NUR_LOKAL)    # einmal je Werk und Tag
            return "wartet"
        if not _stimme_bereit(c):   # Szene bleibt liegen, kein Fehler, kein Hinweis: der Durchlauf in 30 s fragt erneut
            return None
        if naechste is not None:    # Stimmwahl (Brief 9): vor Tagesgrenze und Nehmen, also nichts gezaehlt
            if _setup_wartet(c, werk, naechste):
                return "wartet"
            name, wartet = stimme_bestimmen(werk, naechste, c.stimmen, c.konto)
            if wartet:
                return _stimme_fehlt(c, aid, name)
        weg = _sprech_weg(c)
        frei = _tagesgrenze_frei(c, werk, weg)     # vor dem Nehmen: ueber der Grenze wird keine Leihe verbraucht
        if frei is not True:
            return None if frei is None else "tagesgrenze"
    zeile = c.api.szene_nehmen(aid)
    if not zeile:
        return None
    sid, nr = str(zeile["id"]), int(zeile["nr"])
    if sid in c.gedaechtnis["fehler_offen"]:        # der Server kennt ihren Fehler noch nicht: nicht noch einmal rendern
        return "fehler"
    if not wieder and _setup_wartet(c, werk, zeile):    # auch ohne Kandidat vor dem Nehmen: weder sprechen noch buchen
        return "wartet"
    stimme, wartet = stimme_bestimmen(werk, zeile, c.stimmen, c.konto)     # die frisch genommene Zeile zaehlt
    if wartet and not wieder:
        # inzwischen umgestellt: nicht sprechen, nicht buchen; die Leihe laeuft ab und die Szene wird neu vergeben
        return _stimme_fehlt(c, aid, stimme)
    variante = int(zeile.get("variante") or 0)
    aid8 = aid.replace("-", "")[:8]
    name = f"wb-{aid8}-s{nr:02d}-f{variante}.mp4"
    ordner = Path(c.ordner(aid8, nr))
    shutil.rmtree(ordner, ignore_errors=True)       # hoechstens der letzte Versuch je Szene bleibt liegen
    motiv_reel = _motiv_reel(werk)
    gesprochen = _ton_wiederverwenden(c, werk, zeile, stimme, ordner)
    if gesprochen is None and wieder:
        # ohne die Pruefungen genommen, der Ton passt aber doch nicht: nicht sprechen, die Szene scheitert nicht. Die
        # Leihe laeuft ab; _ton_vorab sagt fuer diese Szene und Variante ab jetzt nein, gesprochen wird mit Pruefungen.
        _ton_nicht_nutzbar(c, aid, zeile)
        return None
    try:
        # mit Schalter: passt die gespeicherte Szene nicht mehr zu den Ordnern der Marke, endet sie hier, ohne Sprechen
        geprueft = _szene_ordner_pruefen(werk, zeile, werkbank_ablage.auftrag_ordner(aid) if motiv_reel else None)
        # eine Person: die Marke liegt, bevor irgendetwas bezahlt oder gebucht wird. Laesst sie sich nicht schreiben,
        # endet die Szene hier, ohne Sprechen (wie andere Fehler vor dem Sprechen)
        figur = _figur(c, werk)
        person = _ist_person(figur) and erklaer_rahmen(werk, zeile, figur) is not None
        if person:
            ordner.mkdir(parents=True, exist_ok=True)
            _person_marke_setzen(ordner)
    except Exception as e:  # noqa: BLE001
        return _szene_scheitert(c, sid, "vorbereiten", e)
    if isinstance(figur, dict) and figur.get("grund") == lippen.FIGUR_NICHT_BEREIT:
        # eine Bildfigur, die sich nicht holen laesst: die Szene entsteht ohne sie (kein Warten); das Werk erfaehrt es
        _tag_hinweis(c, aid, f"figur_nicht_bereit_{c.heute():%Y_%m_%d}", SATZ_FIGUR_NICHT_BEREIT)
    if gesprochen is None and weg == "direkt" and not _buchen(c, "sprechen", aid8, nr, weg, "begonnen"):
        # fail-closed: ohne gebuchte Zeile kein Sprechen. Die Szene wartet; ihre Leihe laeuft ab und sie wird neu
        # vergeben (kein Fehler, den erst "Nochmal versuchen" loest).
        _zaehler_kaputt(c, ZaehlerFehler())
        _zaehler_hinweis(c, aid)
        return None
    phase = "sprechen"
    lp = None
    try:
        try:
            ordner.mkdir(parents=True, exist_ok=True)
            takt = _takt_fuer(werk, zeile, nr)
            if gesprochen is None:
                gesprochen = _sprechen_gezaehlt(c, weg, aid8, nr, str(zeile.get("sprechtext") or ""), stimme, ordner,
                                                firmen_aussprache(werk), takt)
                if getattr(gesprochen, "worte_quelle", "") == "geschaetzt":   # Untertitel ungenauer, Szene geht weiter
                    LOG.warning("Wort-Zeiten geschaetzt (Szene %d)", nr)
            phase = "rendern"
            ziel = ordner / name
            figur = _figur(c, werk)       # dieselbe wie vor dem Sprechen (am Lauf gemerkt)
            rahmen = erklaer_rahmen(werk, zeile, figur)
            # mit Schalter genau der gepruefte Inhalt (_szene_ordner_pruefen), sonst die gespeicherte Szene wie bisher
            szene = {**(geprueft or zeile), "variante": _layout_variante(zeile, variante)}     # nur fuers Layout (115)
            if rahmen is not None:
                szene["erklaer"] = rahmen
            quelle = _quellenzeile(c, werk, zeile)
            if quelle:                    # nur an der gerenderten Szene, nie im gespeicherten Bildplan
                szene["quellenzeile"] = quelle
            bild_ordner = _ordner_der_marke(werk)[0]
            if bild_ordner is not None:   # nur mit Schalter: die Ordner der Marke (video_rendern._bild_ordner)
                szene["bild_ordner"] = sorted(bild_ordner)
            eigene = erklaer_marke(werk) if rahmen is not None else None      # Aussehen einer anderen Firma
            marke = c.marke(eigene[0] if eigene else str(werk.get("mandant") or ""))
            if eigene and eigene[2] and os.path.isfile(eigene[2]):
                marke = {**(marke if isinstance(marke, dict) else {}), "logo": eigene[2]}
            if isinstance(marke, dict) and not marke.get("grund_art"):   # Grund aus dem Stilprofil (stil_mandant)
                grund = stil_werkbank.grund_art(stil_mandant(werk))
                marke = {**marke, "grund_art": grund} if grund else marke
            # nur eine Person bekommt lippen=; jeder andere Aufruf bleibt wie bisher. Ein gescheiterter Lippen-Lauf
            # laesst die Szene beim Standbild (der Ton ist schon bezahlt), er wird nur als Hinweis gemeldet
            lp = _lippen_fuer(figur) if person and rahmen is not None else None
            weiter = {"lippen": _LippenMitMarke(lp, ordner)} if lp is not None else {}
            if person:                    # das Sprechen kann lange dauern: die Marke direkt vor dem Render frisch
                _marke_auffrischen(ordner)
            if motiv_reel:                    # Bilder aus Motiven liegen im Ordner des Auftrags (auftrag/...)
                dauer = c.rendern(szene, gesprochen, marke, ordner, ziel, werkbank_ablage.auftrag_ordner(aid), **weiter)
            else:
                dauer = c.rendern(szene, gesprochen, marke, ordner, ziel, **weiter)
            if lp is not None:
                _lippen_melden(c, aid, nr, lp)
            if not isinstance(dauer, (int, float)) or isinstance(dauer, bool):
                dauer = gesprochen.dauer_s
            phase = "hochladen"
            c.api.hochladen(aid, name, ziel)
            phase = "melden"
            engine = "chatterbox" if gesprochen.rueckfall else str(gesprochen.engine)
            if person:      # VOR der Meldung: geht die Antwort verloren, steht die Person doch im Vermerk (wirft nie)
                _person_vermerken(c, aid, figur)
            c.api.szene_clip(sid, variante, name, round(float(dauer), 2), stimme, engine)
            _clip_figur_melden(c, sid, variante, rahmen)      # wirft nie: die Szene ist gemeldet
            c.selbst(aid)                     # Selbstlauf (112): der Clip-Vorschlag wird sofort entschieden
        except ApiFehler as e:
            if phase == "melden" and e.code == 409 and STALE_CLIP in e.grund:
                # die Szene nimmt keinen Clip mehr an (neue Variante, anderer Stand): der Clip wird nicht mehr gebraucht
                LOG.warning("Clip nicht mehr gebraucht (409)")
                if person:                # zuerst leeren: bleibt eine Datei der Person, bleibt auch die Marke
                    _szene_leeren(ordner)
                _szene_ordner_weg(ordner, person)
                return None
            return _szene_scheitert(c, sid, phase, e)
        except Exception as e:  # noqa: BLE001 - jede Ausnahme gehoert dieser einen Szene (auch HTTPException)
            return _szene_scheitert(c, sid, phase, e)
    finally:
        _lippen_clips_weg(ordner)         # Daten einer Person: auf keinem Weg bleiben sie im Ordner der Szene
        if person:
            # auch Standbilder, Seite und Videos der Person nicht; der Ton der Szene bleibt (_ton_behalten liest ihn
            # gleich danach, und ein neuer Versuch leert den Ordner ohnehin zuerst)
            _szene_leeren(ordner)
        _lippen_pause_merken(c, lp)       # nach einem Zeitlimit warten die Personen vor dem Sprechen
    if motiv_reel:                        # unter der neuen Variante: ein weiteres "Bild neu" findet ihn wieder
        _ton_behalten(aid, nr, ordner, gesprochen, _ton_meta(variante, zeile, stimme, takt))
    _szene_ordner_weg(ordner, person)
    return "clip"


def _clip_figur_melden(c: _Lauf, sid: str, variante: int, rahmen: dict | None) -> None:
    """Video-Setup-Anschluss (F15): direkt nach der Meldung des Clips, mit welcher Figur er gebaut wurde
    (api.clip_figur -> video_clip_figur_setzen): die Figur des Rahmens, wenn der Clip sie zeigt
    (video_slides.figur_von), sonst None. Schreibt nur diese Spalte, aendert an keinem Video etwas. Scheitert es (auch
    eine API ohne die Meldung), bleibt die Szene fertig; die Logzeile kommt einmal je Fehlerart (Gedaechtnis
    clip_figur_fehler) und nennt nie Kennung oder Namen der Figur. Wirft nie."""
    fehler = None
    try:
        figur = rahmen.get("figur") if isinstance(rahmen, dict) and video_slides.figur_von(rahmen) else None
        if not c.api.clip_figur(sid, variante, figur if isinstance(figur, str) else None):
            fehler = "abgelehnt"
    except Exception as e:  # noqa: BLE001
        fehler = type(e).__name__
    gemeldet = c.gedaechtnis.setdefault("clip_figur_fehler", set())
    if fehler and fehler not in gemeldet:
        gemeldet.add(fehler)
        LOG.warning("Figur am Clip nicht gemeldet: %s", fehler)


def _szene_scheitert(c: _Lauf, sid: str, phase: str, e: Exception) -> str:
    LOG.warning("Szene scheitert beim %s: %s", phase, type(e).__name__)
    satz = _satz_fuer(phase, e)
    try:
        c.api.szene_fehler(sid, satz)
    except Exception as e2:  # noqa: BLE001 - nicht melden zu koennen darf die Szene nicht wieder freigeben
        LOG.warning("Szenenfehler melden scheiterte: %s", type(e2).__name__)
        c.gedaechtnis["fehler_offen"][sid] = satz
    return "fehler"


# --- ein Werk, ein Durchlauf -------------------------------------------------------------------------

def _schritt(werk: dict, schritt, c: _Lauf) -> str | None:
    """Einen Teilschritt fuer sich absichern: ein Fehler hier laesst die naechsten Teilschritte laufen. Nur der
    Deckel (GrenzeErreicht) geht durch: ein_durchlauf haelt damit die Modell-Schritte dieses Werks an."""
    try:
        return schritt(c, werk)
    except GrenzeErreicht:
        raise
    except Exception as e:  # noqa: BLE001 - Typname genuegt; Texte koennen Prompts enthalten
        LOG.warning("%s scheiterte: %s", schritt.__name__.strip("_"), type(e).__name__)
        return "fehler"


def _person_vermerken(c: _Lauf, aid: str, figur: object) -> None:
    """Die Person einer Szene im Vermerk des Auftrags (werkbank_ablage.person_vermerken), VOR der Meldung des Clips:
    nur Kennung und Fassung. Scheitert das, wird die Szene trotzdem gemeldet (ihr Ton ist bezahlt), und das
    Gedaechtnis merkt den Auftrag als unvollstaendig vermerkt (vermerk_unvollstaendig): _personen_pruefen gibt dann
    person_ungeprueft. Das Gedaechtnis geht mit einem Neustart verloren. Wirft nie."""
    try:
        if isinstance(figur, dict) and werkbank_ablage.person_vermerken(aid, figur.get("figur"),
                                                                         figur.get("figur_fassung")):
            return
        LOG.warning("Person der Szene nicht vermerkt")
    except Exception as e:  # noqa: BLE001
        LOG.warning("Person der Szene nicht vermerkt (%s)", type(e).__name__)
    try:
        c.gedaechtnis["vermerk_unvollstaendig"].add(aid)
    except Exception as e:  # noqa: BLE001
        LOG.warning("Unvollstaendigen Vermerk nicht gemerkt (%s)", type(e).__name__)


def _vermerke_auffrischen(werke: list) -> None:
    """Je Auftrag dieses Durchlaufs (arbeit()) die Zeit seines Vermerks der Personen auffrischen
    (werkbank_ablage.personen_benutzt): solange der Arbeiter den Auftrag hat, loescht ihn das taegliche Aufraeumen
    nicht. Legt nie etwas an. Wirft nie."""
    for werk in werke if isinstance(werke, list) else []:
        try:
            werkbank_ablage.personen_benutzt(str(werk["auftrag"]))
        except Exception as e:  # noqa: BLE001
            LOG.info("Vermerk nicht aufgefrischt (%s)", type(e).__name__)


def _hinweis_nachholbar(c: _Lauf, aid: str, key: str, satz: str) -> None:
    """Ein Hinweis, der nicht verloren gehen darf: scheitert er (Netz, Zeitlimit, 5xx), kommt er in die Meldungen zum
    Nachholen (meldungen_offen, N1) und wird in jedem weiteren Durchlauf neu geschickt, bis der Server antwortet. Eine
    Ablehnung (4xx) aendert sich durch Wiederholen nicht und steht nur im Log. Wirft nie."""
    melden = lambda: c.api.hinweis(aid, key, satz)   # noqa: E731
    try:
        melden()
    except Exception as e:  # noqa: BLE001
        LOG.warning("Hinweis am Video scheiterte: %s", type(e).__name__)
        if not _endgueltig(e):
            c.gedaechtnis["meldungen_offen"][("hinweis", aid, key)] = melden


def _personen_pruefen(c: _Lauf, werk: dict) -> None:
    """Vor dem Zusammenfuegen (Schlusswelle F19): sind die vermerkten Personen des Auftrags noch gueltig? Dieselbe
    Regel wie _personen_aufraeumen: c.personen_quelle() als frozenset ist lesbar; None, jede andere Antwort und jede
    Ausnahme heissen nicht lesbar. n = die Fassung des Videos, das gleich entsteht (die Pruefseite zeigt den Hinweis,
    solange das Video diese Fassung ist).
    - Eine vermerkte Person, die nicht mehr gueltig ist (auch eine andere Fassung): person_widerrufen_f<n>.
    - Sonst person_ungeprueft_f<n>, wenn die Liste nicht lesbar ist, der Vermerk da, aber nicht lesbar ist
      (werkbank_ablage.VERMERK_UNLESBAR; nie "widerrufen", denn niemand weiss, wer darin stand) oder das Vermerken
      einer Szene scheiterte (vermerk_unvollstaendig).
    Ohne Vermerk und ohne gescheitertes Vermerken wird nichts gefragt. Die Hinweise gehen ueber _hinweis_nachholbar.
    Nur ein Hinweis: das Video wird trotzdem zusammengefuegt und gemeldet. Wirft nie."""
    try:
        aid = str(werk["auftrag"])
        stand, vermerkt = werkbank_ablage.vermerk_lesen(aid)
        unsicher = stand == werkbank_ablage.VERMERK_UNLESBAR or aid in c.gedaechtnis["vermerk_unvollstaendig"]
        if not vermerkt and not unsicher:
            return
        n = int(werk.get("video_fassung") or 0) + 1
        gueltig = None
        if vermerkt:
            try:
                gueltig = c.personen_quelle()
            except Exception as e:  # noqa: BLE001 - auch RecursionError: nicht lesbar
                LOG.warning("Liste der Personen vor dem Video nicht lesbar (%s)", type(e).__name__)
        lesbar = isinstance(gueltig, frozenset)
        if lesbar and vermerkt - gueltig:
            LOG.warning("Video zeigt eine Person, die nicht mehr gueltig ist")
            _hinweis_nachholbar(c, aid, f"person_widerrufen_f{n}", SATZ_PERSON_WIDERRUFEN)
        elif unsicher or not lesbar:
            LOG.warning("Personen im Video nicht pruefbar")
            _hinweis_nachholbar(c, aid, f"person_ungeprueft_f{n}", SATZ_PERSON_UNGEPRUEFT)
    except Exception as e:  # noqa: BLE001 - die Pruefung haelt das Video nie auf
        LOG.warning("Personen vor dem Video nicht geprueft (%s)", type(e).__name__)


def _fertig(c: _Lauf, werk: dict) -> str | None:
    if c.fertigstellen is None or not werk.get("alle_fertig"):
        return None
    if str(werk["auftrag"]) in c.motive_offen:      # ein Bild aus "Bild neu" steht noch aus (_motive)
        return None
    if werk.get("hf_blockiert"):      # ein Higgsfield-Uebergang wartet auf Vorschlag, Freigabe oder Clip (Migration 102)
        return None
    if int(werk.get("video_fassung") or 0) != 0 and not werk.get("video_veraltet"):
        return None
    # Ein Video, das nicht zusammenging, wird nicht alle 30 s neu versucht. Der Grund steht am Server (video_fehler,
    # gemeldet von fertigstellen) und haelt auch ueber einen Neustart; "Video neu zusammenfügen" (video_versuch +1)
    # oder eine geoeffnete Szene loescht ihn. Das Gedaechtnis parkt je (Fassung, Versuch, Clips), falls die Meldung
    # scheiterte.
    if werk.get("video_fehler"):
        return None
    schluessel = ("video", str(werk["auftrag"]), int(werk.get("video_fassung") or 0), int(werk.get("video_versuch") or 0),
                  tuple((str(s.get("id")), s.get("variante"), s.get("clip_datei"), s.get("fassung"))
                        for s in werk.get("szenen") or []),
                  tuple(str(u.get("datei")) for u in werk.get("hf_uebergaenge") or [] if isinstance(u, dict)))
    if schluessel in c.gedaechtnis["aufgegeben"]:
        return None
    _personen_pruefen(c, werk)            # nur ein Hinweis, haelt nichts auf (wirft nie)
    try:
        ergebnis = c.fertigstellen(_MeldeApi(c.api, c.gedaechtnis["meldungen_offen"]), werk)
    except Exception:
        c.gedaechtnis["aufgegeben"][schluessel] = True
        raise
    if ergebnis == "fehler":
        c.gedaechtnis["aufgegeben"][schluessel] = True
        return "fehler"
    if _ist_reel(werk):                   # nur ein Hinweis, kein Neubau
        _reel_laenge_pruefen(c, werk)
    return "video"


def ein_durchlauf(api, fragen=shim_fragen, kontext=video_kontext.holen, sprechen=szene_sprechen, rendern=szene_rendern,
                  fertigstellen=video_fertigstellen, warte=time.sleep, *, marke=video_slides.marke_fuer, ordner=arbeitsordner,
                  brief=_brief, jetzt=time.monotonic, heute=date.today, stimme_bereit=None, tageszaehler=None,
                  stimmen=None, konto_stimmen=None, lippen_bereit=None, figur_felder=None, personen=None,
                  ordner_namen=None, marken_profil=None, deutsche_stimmen=None, strich_zaehler=None,
                  song_holen=None) -> str:
    """Offene Vorschlaege nachholen, neuen Auftrag uebernehmen, dann jedes Werk der Reihe nach: Gliederung,
    Szenentexte, neue Bilder eines Reels einsetzen (_motive), hoechstens eine Szene erzeugen, fertigstellen.
    Rueckgabe: das letzte Ergebnis - leer, gliederung, texte, motiv, clip, video, wartet, deckel, tagesgrenze,
    stimme_fehlt, budget oder fehler (budget gewinnt, wenn die
    Tagesgrenze der Modell-Aufrufe im Durchlauf getroffen wurde; tagesgrenze = die Szene wartet auf den naechsten Tag
    fuers Sprechen; stimme_fehlt = die gewaehlte Stimme ist am Sprech-Rechner nicht eingetragen). Am Deckel haelt nur
    das Werk seine Modell-Schritte an; Rendern und Zusammenfuegen laufen. `stimmen`: liefert die bekannten
    Stimmnamen (Brief 9; im Betrieb bekannte_stimmen). `konto_stimmen`: liefert die Stimmen des Kontos (im Betrieb
    konto_stimmen.liste, siehe _konto_feststellen). Figur der Marke (Aufgabe 9), einspritzbar fuer Tests:
    `lippen_bereit()` -> bool (Vorgabe lippen_laufzeit_bereit), `figur_felder(werte, holen_bild, holen_clip)` (Vorgabe
    lippen.figur_felder) und `personen()` -> frozenset oder None (Vorgabe api.personen, siehe _personen_aufraeumen).
    `deutsche_stimmen()` und `strich_zaehler`: Stimmenliste und Tageszaehler der Strich-Reels (_erzeugen_strich).
    `song_holen(kennung)`: Song-Daten eines Song-Reels (im Betrieb werkbank_song.song_holen, der Musik-Dienst).
    `ordner_namen()` -> (Bild-Namen, Code-Namen) dieses Rechners (im Betrieb ordner_namen_lesen, siehe
    _ordner_feststellen). `marken_profil(mandant, name)` -> markenprofil.Profil (im Betrieb marken_profil_lesen, siehe
    _vorgaben)."""
    c = _Lauf(api, fragen, kontext, sprechen, rendern, fertigstellen, warte, marke, ordner, brief, jetzt, heute,
              stimme_bereit, tageszaehler, stimmen, konto_stimmen, lippen_bereit, figur_felder, personen,
              ordner_namen, marken_profil, deutsche_stimmen, strich_zaehler, song_holen)
    _personen_aufraeumen(c)          # vor jedem Schritt eines Auftrags; hoechstens stuendlich, wirft nie
    _stimmen_feststellen(c)
    _konto_feststellen(c)
    _ordner_feststellen(c)           # wirft nie
    _meldungen_nachholen(c)          # N1: vor dem Lesen, damit arbeit() den gemeldeten Grund schon zeigt
    werke = api.arbeit()
    # Selbstlauf (112): Vorschlaege, die ein Absturz offen liess, vor dem ersten Modellaufruf entscheiden
    if sum(c.selbst(str(werk["auftrag"])) for werk in werke) > 0:
        werke = api.arbeit()
    _vermerke_auffrischen(werke)     # B1: der Vermerk der Personen geht nicht, solange der Auftrag in Arbeit ist
    for werk in werke:       # erst alle Leases, dann naechster: ein abgelaufener Auftrag wuerde sonst neu vergeben
        if (werk.get("gliederung_stand") == "geplant" and not werk.get("gliederung")
                and not _gliederung_geparkt(c, werk)):                                  # in_arbeit = vor der ersten Gliederung
            c.lease(str(werk["auftrag"]))
    try:
        neu = api.naechster()      # ein neuer Auftrag erscheint ab jetzt unter arbeit()
    except Exception as e:  # noqa: BLE001 - die laufenden Werke warten nicht auf einen neuen Auftrag
        neu = None
        LOG.warning("naechster scheiterte: %s", type(e).__name__)
    if neu:
        werke = api.arbeit()
    ergebnis = "wartet" if werke else "leer"
    for werk in werke:
        gedeckelt = False
        for schritt in (_gliederung, _texte, _motive, _erzeugen, _fertig):
            if gedeckelt and schritt in (_gliederung, _texte):
                continue
            try:
                r = _schritt(werk, schritt, c)
            except GrenzeErreicht:
                _deckel_melden(c, werk)
                gedeckelt, r = True, "deckel"
            if r:
                ergebnis = r
            # Der Stand dieses Werks ist veraltet: ein Bild ist eingesetzt (motiv), oder die Kurzform eines Reels legte
            # die Szenen an, fertig fuers Sprechen (gliederung). Wer weiter mit ihm arbeitet, sieht die Szenen nicht:
            # so nahm _erzeugen nach der Kurzform schon Szene 1, und _takt_fuer hielt sie fuer die letzte (Halt am
            # Ende mitten im Reel). Der naechste Durchlauf liest den Stand neu. Die Langform bleibt wie bisher (ihre
            # Szenen brauchen nach der Gliederung erst Texte).
            if r == "motiv" or (r == "gliederung" and _ist_reel(werk)):
                break
    return "budget" if c.budget else ergebnis


class _Gesundheit(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        rumpf = json.dumps(STAND, default=str).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(rumpf)

    def log_message(self, *_):
        pass


_AUFGERAEUMT: dict = {"tag": None}


def _taeglich_aufraeumen(heute: date, jetzt: float) -> None:
    """Einmal am Tag je Prozess alte Ordner `ton` und `auftrag` der Ablage und den Vermerk der Personen, den seit der
    Frist kein Durchlauf aufgefrischt hat (_vermerke_auffrischen), loeschen (werkbank_ablage.aufraeumen).
    Nur zwischen zwei Durchlaeufen gerufen, also nie mitten im Schritt eines Auftrags. Ein Fehler steht nur im Log;
    versucht wird es erst am naechsten Tag wieder."""
    if _AUFGERAEUMT["tag"] == heute:
        return
    _AUFGERAEUMT["tag"] = heute
    try:
        geloescht = werkbank_ablage.aufraeumen(jetzt)
        if geloescht:
            LOG.info("Ablage aufgeraeumt: %d alte Ordner", geloescht)
    except Exception as e:  # noqa: BLE001 - das Aufraeumen darf die Werkbank nie aufhalten
        LOG.warning("Ablage aufraeumen scheiterte: %s", type(e).__name__)


def main() -> None:
    umgebung_laden()
    basis, schluessel = os.environ.get("MARKETING_BILD_URL", ""), os.environ.get("MARKETING_BILD_KEY", "")
    if not basis or not schluessel:
        raise SystemExit("MARKETING_BILD_URL/MARKETING_BILD_KEY fehlen in Vibemind_V1/.env")
    api = WerkbankApi(basis, schluessel)
    threading.Thread(target=HTTPServer(("127.0.0.1", PORT), _Gesundheit).serve_forever, daemon=True).start()
    while True:
        _taeglich_aufraeumen(date.today(), time.time())       # zwischen zwei Durchlaeufen, nie mitten im Schritt
        try:
            STAND["letztes_ergebnis"] = ein_durchlauf(api)
        except Exception as e:  # noqa: BLE001 - nichts darf die Schleife toeten (auch http.client.HTTPException)
            STAND["letztes_ergebnis"] = f"fehler: {type(e).__name__}"
        STAND["letzter_lauf"] = time.strftime("%Y-%m-%d %H:%M:%S")
        print(STAND, flush=True)
        time.sleep(TAKT_S)


if __name__ == "__main__":
    main()
