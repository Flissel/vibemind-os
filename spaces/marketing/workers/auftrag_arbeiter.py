"""Auftrags-Arbeiter am PC (M8 Stufe A, Auftragsbuch). Holt Marketing-Auftraege (Reel) ueber die Marketing-API der VM
(/api/auftrag/arbeiter, X-Bild-Key), laesst Claude ueber den lokalen Shim :8117 das Drehbuch schreiben, legt das
KI-Reel an und meldet nach dem Render die Beitragstexte zurueck. Sales macht daraus Kanal-Entwuerfe.
Dazu je Takt zwei weitere Schritte (Kanaele beliefern, Stufe A), beide per Schalter an der API: der Verteiler gibt
ein fertiges Stueck je Kanal als Versandauftrag ab (/api/verteiler/arbeiter), die Kalender-Ausfuehrung stoesst
faellige Kampagnen-Eintraege an. Versendet wird nichts. Gestartet von marketing-dienste-starten.ps1;
Gesundheits-Port 8147."""
from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

from spaces.marketing.claw import auftrag_texte, kanaele, markenwissen
from spaces.marketing.workers.bild_worker import ApiFehler, _grund, tls_kontext, umgebung_laden
from spaces.marketing.workers.chat_worker import MODELL, frage

LOG = logging.getLogger("auftrag_arbeiter")
PORT = 8147
TAKT_S = 30
NOCH_EINMAL_PAUSE_S = 5
LLM_URL = os.environ.get("MARKETING_AUFTRAG_LLM_URL", "http://127.0.0.1:8117/v1")
STAND: dict = {"letzter_lauf": None, "letztes_ergebnis": None}


class _Api:
    """Gemeinsamer Weg zur Marketing-API der VM: X-Bild-Key, JSON, HTTP-Fehler als ApiFehler."""
    PRAEFIX = ""

    def __init__(self, basis: str, schluessel: str):
        self.basis, self.schluessel = basis.rstrip("/"), schluessel
        self.tls = tls_kontext()

    def _anfrage(self, methode: str, pfad: str, daten: dict | None = None) -> dict:
        koerper = json.dumps(daten, ensure_ascii=False).encode("utf-8") if daten is not None else None
        req = urllib.request.Request(self.basis + self.PRAEFIX + pfad, data=koerper, method=methode,
                                     headers={"Content-Type": "application/json"})
        req.add_unredirected_header("X-Bild-Key", self.schluessel)
        try:
            with urllib.request.urlopen(req, timeout=60, context=self.tls) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise ApiFehler(e.code, _grund(e)) from None


class AuftragApi(_Api):
    """Die Auftrags-Routen der Marketing-API (Task 3); jede Methode entspricht einer Route."""
    PRAEFIX = "/api/auftrag/arbeiter"

    def naechster(self) -> dict | None:
        return self._anfrage("POST", "/naechster").get("auftrag")

    def laufend(self) -> list[dict]:
        return self._anfrage("GET", "/laufend").get("auftraege") or []

    def weiter(self, aid: str) -> bool:
        return bool(self._anfrage("POST", f"/{aid}/weiter").get("ok"))

    def reel_anlegen(self, aid: str, drehbuch: dict) -> str:
        return self._anfrage("POST", f"/{aid}/reel", drehbuch).get("video", "")

    def reel_lesen(self, aid: str) -> dict:
        return self._anfrage("GET", f"/{aid}/reel")

    def erzeugt(self, aid: str, texte: dict) -> bool:
        return bool(self._anfrage("POST", f"/{aid}/erzeugt", texte).get("ok"))

    def fehler(self, aid: str, grund: str) -> bool:
        return bool(self._anfrage("POST", f"/{aid}/fehler", {"grund": grund}).get("ok"))


class VerteilerApi(_Api):
    """Die Verteiler- und Kalender-Routen der Marketing-API (api/verteiler.py), gleicher Schluessel und Weg."""
    PRAEFIX = "/api/verteiler/arbeiter"

    def stand(self) -> dict:
        return self._anfrage("GET", "/stand")

    def stuecke(self, limit: int = 5) -> list[dict]:
        return self._anfrage("GET", f"/stuecke?limit={int(limit)}").get("stuecke") or []

    def abgeben(self, art: str, kennung: str, kanal: str, nachricht: str, betreff: str) -> dict:
        return self._anfrage("POST", "/abgeben", {"art": art, "kennung": kennung, "kanal": kanal,
                                                  "nachricht": nachricht, "betreff": betreff})

    def abgeschlossen(self, art: str, kennung: str) -> dict:
        return self._anfrage("POST", "/abgeschlossen", {"art": art, "kennung": kennung})

    def aufraeumen(self) -> dict:
        return self._anfrage("POST", "/aufraeumen")

    def faellig(self, limit: int = 10) -> list[dict]:          # = EINTRAEGE_JE_RUNDE
        return self._anfrage("GET", f"/kalender/faellig?limit={int(limit)}").get("eintraege") or []

    def bild(self, pid: str) -> dict:
        return self._anfrage("POST", f"/kalender/{pid}/bild")

    def video(self, pid: str) -> dict:
        return self._anfrage("POST", f"/kalender/{pid}/video")

    def newsletter(self, pid: str) -> dict:
        return self._anfrage("POST", f"/kalender/{pid}/newsletter")

    def vermerk(self, pid: str, satz: str) -> dict:
        return self._anfrage("POST", f"/kalender/{pid}/vermerk", {"satz": satz})

    def einreichen(self) -> dict:
        return self._anfrage("POST", "/kalender/einreichen")


def shim_fragen(system: str, nachricht: str) -> str:
    """Eine Frage an Claude ueber den Shim (ohne Werkzeuge, nicht streamend)."""
    return frage(system, [{"role": "user", "content": nachricht}], url=LLM_URL, modell=MODELL)


def marke_laden(mandant: str, thema: str) -> str:
    """Markenwissen der Firma als Prompt-Text; leer, wenn es keins gibt (wirft nie)."""
    try:
        return markenwissen.laden(markenwissen.wurzel(), mandant, mandant, thema).text
    except Exception:  # noqa: BLE001 - ohne Markenwissen schreibt Claude trotzdem
        return ""


class _Verloren(Exception):
    """Die Lease ist weg: der Auftrag gehoert uns nicht mehr."""


def _antwort(fragen, warte, system: str, nachricht: str, lesen, weiter=None):
    """Claude fragen und lesen; bei unbrauchbarer Antwort einmal neu fragen (vorher Lease erneuern), danach None."""
    for versuch in range(2):
        if versuch:
            warte(NOCH_EINMAL_PAUSE_S)
            if weiter is not None and not weiter():
                raise _Verloren
        ergebnis = lesen(fragen(system, nachricht))
        if ergebnis is not None:
            return ergebnis
    return None


def _neu(api, auftrag: dict, fragen, warte, marke) -> str:
    """Schritt 1: Drehbuch erfragen, Reel anlegen."""
    aid, mandant = auftrag["id"], str(auftrag.get("mandant") or "")
    if auftrag.get("art") != "reel":
        return _fehler_melden(api, aid, "Unbekannte Art")
    thema = str((auftrag.get("eingabe") or {}).get("thema") or "").strip()
    if not api.weiter(aid):
        return "leer"                      # Lease verloren: der Auftrag gehoert uns nicht mehr
    if not thema:
        return _fehler_melden(api, aid, "Kein Thema im Auftrag")
    system, nachricht = auftrag_texte.drehbuch_prompt(thema, marke(mandant, thema))
    try:
        drehbuch = _antwort(fragen, warte, system, nachricht, auftrag_texte.drehbuch_lesen,
                            lambda: api.weiter(aid))
    except _Verloren:
        return "leer"
    if drehbuch is None:
        return _fehler_melden(api, aid, "Drehbuch unbrauchbar")
    drehbuch["thema"] = thema[:auftrag_texte.THEMA_MAX]
    if not api.weiter(aid):                # die Anfrage an Claude kann lange dauern
        return "leer"
    try:
        api.reel_anlegen(aid, drehbuch)
    except ApiFehler as e:
        if e.code == 409:                  # hat schon ein Video oder ist nicht mehr in Arbeit
            return "leer"
        raise
    return "reel_beauftragt"


def _laufend(api, auftrag: dict, fragen, warte, marke) -> str:
    """Schritt 2: Stand des Reels lesen; fertig -> Beitragstexte, gescheitert -> Fehler, sonst warten."""
    aid, mandant = auftrag["id"], str(auftrag.get("mandant") or "")
    reel = api.reel_lesen(aid)
    status = reel.get("status")
    if status in ("fehler", "abgebrochen"):
        return _fehler_melden(api, aid, f"Reel: {reel.get('befund') or status}")
    if status != "fertig":
        return "wartet"
    thema = str((auftrag.get("eingabe") or {}).get("thema") or "").strip()
    drehbuch = (auftrag.get("ergebnis") or {}).get("drehbuch")    # steht seit POST reel im Ergebnis
    if isinstance(drehbuch, dict):
        thema = str(drehbuch.get("thema") or thema).strip()
        sprechertext = str(drehbuch.get("sprechertext") or "")
    else:
        sprechertext = ""
    system, nachricht = auftrag_texte.beitrag_prompt(thema, sprechertext, marke(mandant, thema))
    texte = _antwort(fragen, warte, system, nachricht, auftrag_texte.beitrag_lesen)
    if texte is None:
        return _fehler_melden(api, aid, "Beitragstext unbrauchbar")
    if not api.erzeugt(aid, texte):
        LOG.warning("erzeugt abgelehnt: Auftrag nicht mehr in Arbeit")
        return "leer"
    return "erzeugt"


def _fehler_melden(api, aid: str, grund: str) -> str:
    """Auftrag als gescheitert melden; False = der Stand war schon weg (dann kein Fehler gemeldet)."""
    if api.fehler(aid, grund):
        return "fehler"
    LOG.warning("fehler abgelehnt: Auftrag nicht mehr in Arbeit")
    return "leer"


def _isoliert(api, auftrag: dict, schritt, *args) -> str:
    """Einen Auftrag fuer sich bearbeiten: ein Fehler hier darf die anderen nicht aufhalten.
    API-4xx (ausser 409 = nicht mehr unser) -> der Auftrag scheitert mit kurzem Grund; Netz-, Shim-, 5xx- und
    sonstige Fehler werden nur mit dem Typnamen geloggt, der Auftrag bleibt (Lease/Frist regeln es)."""
    aid = str(auftrag.get("id") or "")
    try:
        return schritt(api, auftrag, *args)
    except ApiFehler as e:
        if e.code == 409:
            return "leer"
        if 400 <= e.code < 500:
            LOG.warning("Auftrag abgelehnt: API %s", e.code)
            try:
                return _fehler_melden(api, aid, f"Auftrag nicht verarbeitbar (API {e.code})")
            except Exception as e2:  # noqa: BLE001
                LOG.warning("fehler melden scheiterte: %s", type(e2).__name__)
                return "fehler"
        LOG.warning("API-Fehler %s, Auftrag bleibt", e.code)
        return "fehler"
    except Exception as e:  # noqa: BLE001 - Typname genuegt; Texte koennen Prompts enthalten
        LOG.warning("Auftrag bleibt liegen: %s", type(e).__name__)
        return "fehler"

def ein_durchlauf(api, fragen=shim_fragen, warte=time.sleep, jetzt=time.monotonic, marke=marke_laden) -> str:  # noqa: ARG001 - jetzt: Signatur laut Plan
    """Erst alle laufenden Reels pruefen, dann hoechstens einen neuen Auftrag uebernehmen.
    Rueckgabe: Ergebnis des letzten Schritts - leer, reel_beauftragt, wartet, erzeugt oder fehler."""
    ergebnis = "leer"
    for auftrag in api.laufend():
        ergebnis = _isoliert(api, auftrag, _laufend, fragen, warte, marke)
    auftrag = api.naechster()
    if auftrag:    # naechster liefert nie einen Auftrag mit Video (SQL), der wartet unter laufend
        return _isoliert(api, auftrag, _neu, fragen, warte, marke)
    return ergebnis


# ---------------------------------------------------------------- Verteiler (Kanaele beliefern, Spec 7.4)

STUECKE_JE_RUNDE = 5          # so viele Stuecke liest eine Runde, um eins mit nicht gemerkten Kanaelen zu finden
# Absagen wegen des Inhalts: der feste Ersatztext bekommt einen Versuch (Haertung 2)
INHALT_GRUENDE = ("fremder_link", "ki_zeile_fehlt")
FESTE_GRUENDE = ("aus", "unbekannt", "kanal_nicht_erlaubt", "zu_lang", "schon_da", "tagesgrenze", "offen",
                 "fremder_link", "ki_zeile_fehlt")
# (Tag, Art, Kennung, Kanal): Absagen der API fuer heute gemerkt (7.9) - kein neuer Versuch bis morgen oder bis
# zum Neustart des Arbeiters. Nur der eine Arbeiter schreibt hier, ein Durchlauf zur Zeit.
GEMERKT: set[tuple[str, str, str, str]] = set()
# (Tag, Marke): die API hat heute "tagesgrenze" gesagt - bis zum Tageswechsel kein Modellaufruf mehr fuer die Marke
GRENZE_ERREICHT: set[tuple[str, str]] = set()
ZONE = "Europe/Berlin"          # wie die Tagesgrenze der API (api/verteiler.ZONE)


def _heute() -> str:
    """Der Tag in Europe/Berlin - derselbe Tag, an dem die API ihre Tagesgrenze zaehlt."""
    try:
        from zoneinfo import ZoneInfo
        return _dt.datetime.now(ZoneInfo(ZONE)).date().isoformat()
    except Exception:  # noqa: BLE001 - ohne Zeitzonendaten der lokale Tag
        return _dt.date.today().isoformat()


def _grenze_merken(marke: str) -> None:
    heute = _heute()
    for alt in [g for g in GRENZE_ERREICHT if g[0] != heute]:
        GRENZE_ERREICHT.discard(alt)
    GRENZE_ERREICHT.add((heute, marke))


def _an_der_grenze(marke: str) -> bool:
    return (_heute(), marke) in GRENZE_ERREICHT


def _gemerkt(art: str, kennung: str, kanal: str) -> bool:
    return (_heute(), art, kennung, kanal) in GEMERKT


def _merken(art: str, kennung: str, kanal: str) -> None:
    heute = _heute()
    for alt in [g for g in GEMERKT if g[0] != heute]:
        GEMERKT.discard(alt)
    GEMERKT.add((heute, art, kennung, kanal))


def _grund_fuer_log(grund) -> str:
    """Nur feste Woerter ins Protokoll; ein Grund der DB-Funktion koennte Teile der Eingabe wiederholen."""
    return grund if grund in FESTE_GRUENDE else "db"


def _offene(st: dict) -> list[dict]:
    art, kennung = str(st.get("art") or ""), str(st.get("kennung") or "")
    return [k for k in (st.get("kanaele") or []) if isinstance(k, dict) and isinstance(k.get("kanal"), str)
            and k["kanal"] in kanaele.KANAELE and not _gemerkt(art, kennung, k["kanal"])]


def kanaltexte_fragen(stueck: dict, fragen=shim_fragen, marke=marke_laden, warte=time.sleep) -> dict[str, dict]:
    """EIN Aufruf fuer alle offenen Kanaele; bei unbrauchbarer Antwort einer nach NOCH_EINMAL_PAUSE_S.
    Jede Ausnahme (Tuer aus, Budget leer, Zeitlimit) ergibt {} - dann nimmt der Aufrufer den Ersatz."""
    try:
        mandant = str(stueck.get("marke") or "")
        system, nachricht = auftrag_texte.kanaltexte_prompt(stueck, marke(mandant, str(stueck.get("titel") or "")))
        for versuch in range(2):
            if versuch:
                warte(NOCH_EINMAL_PAUSE_S)
            texte = auftrag_texte.kanaltexte_lesen(fragen(system, nachricht), stueck.get("kanaele") or [],
                                                   link=str(stueck.get("link") or ""))
            if texte:
                return texte
    except Exception as e:  # noqa: BLE001 - Typname genuegt; nie blockieren
        LOG.warning("Kanaltexte ohne Modell (%s): Ersatz", type(e).__name__)
        return {}
    LOG.warning("Kanaltexte unbrauchbar: Ersatz")
    return {}


def _getrennt(texte, link: str) -> dict:
    """Ausgangstexte mit getrenntem Punkt vor grossem Wort (Haertung 2/1), vor dem Kuerzen - die Grenze gilt danach."""
    if not isinstance(texte, dict):
        return {}
    return {f: auftrag_texte.punkt_trennen(w, link) if isinstance(w, str) else w for f, w in texte.items()}


def _kanaltext(st: dict, k: dict, modell: dict[str, dict]) -> tuple[str, str] | None:
    """(nachricht, betreff) fuer einen Kanal: Modelltext oder Ersatz, danach abgeschlossen (Hausstil, Link,
    Schlagworte, KI-Zeile). None ohne Ausgangstext."""
    kanal, mit = k["kanal"], k.get("mit_medium") is True
    link = str(st.get("link") or "")
    roh = modell.get(kanal)
    if not roh:
        roh = kanaele.ersatz(kanal, _getrennt(st.get("texte") or {}, link), mit)
        # Beim eigenen Reel-Auftrag sind die Ausgangstexte selbst Modellausgabe (Beitragstexte): dieselbe Pruefung
        # wie fuer die Kanaltexte; faellt der Ersatz durch, gilt der Kanal als ohne Ausgangstext
        if roh and st.get("art") == "auftrag" and (
                auftrag_texte.fremd(roh["nachricht"], str(st.get("link") or ""))
                or auftrag_texte.fremd(roh.get("betreff") or "", str(st.get("link") or ""))):
            roh = None
    if not roh:
        return None
    grenze = kanaele.grenze(kanal, mit)
    nachricht = kanaele.abschliessen(roh["nachricht"], grenze, link=str(st.get("link") or ""),
                                     schlagworte=st.get("schlagworte") or (),
                                     ki_zeile=st.get("zeigt_person") is True)
    titel = auftrag_texte.punkt_trennen(str(st.get("titel") or (st.get("texte") or {}).get("titel") or ""), link)
    betreff = str(roh.get("betreff") or "").strip() if kanaele.KANAELE[kanal].titel_max else ""
    if not betreff:
        betreff = kanaele.betreff_fuer(kanal, titel, nachricht)
    return nachricht, betreff


def verteiler_runde(vapi, fragen=shim_fragen, marke=marke_laden, warte=time.sleep) -> str:
    """Hoechstens ein Stueck: Texte fuer alle offenen Kanaele (ein Modellaufruf, sonst Ersatz), je Kanal abgeben,
    danach abgeschlossen melden. Rueckgabe leer | verteilt | fehler. Protokolliert nie Texte."""
    try:
        st = next((s for s in vapi.stuecke(STUECKE_JE_RUNDE) if isinstance(s, dict) and _offene(s)
                   and not _an_der_grenze(str(s.get("marke") or ""))), None)
        if st is None:
            return "leer"
        art, kennung = str(st.get("art")), str(st.get("kennung"))
        offen = _offene(st)
        modell = kanaltexte_fragen({**st, "kanaele": offen}, fragen, marke, warte)
        abgegeben, aufhoeren = 0, False
        for k in offen:
            kanal = k["kanal"]
            text = _kanaltext(st, k, modell)
            if text is None:
                LOG.info("Kein Ausgangstext: art=%s kennung=%s kanal=%s", art, kennung, kanal)
                continue
            try:
                r = vapi.abgeben(art, kennung, kanal, text[0], text[1])
                if r.get("ok") is not True and r.get("grund") in INHALT_GRUENDE and modell.get(kanal):
                    # Haertung 2: der Server lehnt den Modelltext wegen des Inhalts ab - einmal mit dem festen
                    # Ersatztext, ohne neuen Modellaufruf; faellt auch der durch, vermerkt unten _merken den Kanal
                    ersatz = _kanaltext(st, k, {})
                    LOG.warning("Abgabe ohne Auftrag (%s), Ersatztext: art=%s kennung=%s kanal=%s",
                                _grund_fuer_log(r.get("grund")), art, kennung, kanal)
                    if ersatz is not None and ersatz != text:
                        r = vapi.abgeben(art, kennung, kanal, ersatz[0], ersatz[1])
            except ApiFehler as e:
                if 400 <= e.code < 500 and e.code not in (401, 403):
                    LOG.warning("Abgabe abgelehnt: API %s art=%s kennung=%s kanal=%s", e.code, art, kennung, kanal)
                    _merken(art, kennung, kanal)
                    continue
                raise
            if r.get("ok") is True:
                abgegeben += 1
                if r.get("wiederholung") is True:
                    # derselbe Text lag in 24 h schon auf dem Kanal: kein Auftrag mit der quelle des Stuecks, also
                    # haelt nur das Gedaechtnis den Kanal fuer heute als erledigt (ohne neue Spalte, Behebungsrunde)
                    _merken(art, kennung, kanal)
                    LOG.info("Wiederholung: art=%s kennung=%s kanal=%s", art, kennung, kanal)
                    continue
                LOG.info("Abgegeben: art=%s kennung=%s kanal=%s", art, kennung, kanal)
                continue
            grund = r.get("grund")
            LOG.warning("Abgabe ohne Auftrag (%s): art=%s kennung=%s kanal=%s", _grund_fuer_log(grund), art,
                        kennung, kanal)
            if grund in ("aus", "tagesgrenze"):
                if grund == "tagesgrenze":
                    _grenze_merken(str(st.get("marke") or ""))
                aufhoeren = True
                break
            if grund == "schon_da":
                abgegeben += 1          # liegt schon auf dem Kanal: fuer das Stueck erledigt
                continue
            _merken(art, kennung, kanal)
        if not aufhoeren:
            vapi.abgeschlossen(art, kennung)
        return "verteilt" if abgegeben else "leer"
    except ApiFehler as e:
        LOG.warning("Verteiler: API-Fehler %s", e.code)
        return "fehler"
    except Exception as e:  # noqa: BLE001 - Typname genuegt; Texte koennen Prompts enthalten
        LOG.warning("Verteiler: %s", type(e).__name__)
        return "fehler"


def aufraeumen_runde(vapi) -> str:
    """Eigene Reel-Auftraege, deren Versandauftraege Sales alle beantwortet hat, auf fertig setzen (die API prueft
    alles in einer Anweisung). Rueckgabe leer | fertig | fehler."""
    try:
        r = vapi.aufraeumen()
    except ApiFehler as e:
        LOG.warning("Aufraeumen: API-Fehler %s", e.code)
        return "fehler"
    except Exception as e:  # noqa: BLE001 - Typname genuegt
        LOG.warning("Aufraeumen: %s", type(e).__name__)
        return "fehler"
    n = r.get("fertig") if isinstance(r, dict) and r.get("ok") is True else 0
    if isinstance(n, int) and n > 0:
        LOG.info("Aufraeumen: %d eigene Auftraege fertig", n)
        return "fertig"
    return "leer"


# ---------------------------------------------------------------- Kalender-Ausfuehrung (Spec 7.5)

EINTRAEGE_JE_RUNDE = 10       # so viele faellige Eintraege liest eine Runde, um einen nicht gemerkten zu finden
KALENDER_GRUENDE = ("aus", "nicht_eingerichtet", "nicht_faellig", "kostenschalter", "keine_vorlage", "schon_da",
                    "tagesgrenze", "schoenheit")
# Art -> (Methode der VerteilerApi, Ergebnis, {Grund der Absage: Vermerk am Eintrag})
KALENDER_SCHRITTE = {
    "video": ("video", "video", {"kostenschalter": "kostenschalter"}),
    "newsletter": ("newsletter", "newsletter", {"keine_vorlage": "keine_vorlage"}),
}
NICHT_AUTOMATISCH = ("podcast", "aktion", "sales", "sonstiges")


def _kalender_log(grund) -> str:
    return grund if grund in KALENDER_GRUENDE else "db"


def kalender_runde(vapi) -> str:
    """Hoechstens ein faelliger Eintrag je Takt: post einer Marke mit Bild -> Bildbeitrag, video -> eigener
    Reel-Auftrag (nur mit Kosten-Schalter, sonst Vermerk), newsletter -> Entwurf mit Chat-Runde (ohne Vorlage
    Vermerk), podcast/aktion/sales/sonstiges -> Vermerk "nicht automatisch". Jeden Eintrag versucht der Arbeiter
    hoechstens einmal am Tag (gemerkt), damit einer mit Absage die anderen nicht verdraengt.
    Rueckgabe leer | bild | video | newsletter | vermerk | fehler. Protokolliert nie Titel oder Notizen."""
    try:
        for e in vapi.faellig(EINTRAEGE_JE_RUNDE):
            if not isinstance(e, dict) or not isinstance(e.get("id"), str):
                continue
            art, pid = str(e.get("art") or ""), e["id"]
            if _gemerkt("kalender:" + art, pid, ""):
                continue
            if art == "post":
                if e.get("bild"):
                    return _kalender_schritt(vapi, vapi.bild, "bild", art, pid,
                                             {"nicht_eingerichtet": "bild_nicht_eingerichtet"})
                continue                                    # Textbeitrag: macht der Verteiler
            if art in KALENDER_SCHRITTE:
                methode, ergebnis, vermerke = KALENDER_SCHRITTE[art]
                return _kalender_schritt(vapi, getattr(vapi, methode), ergebnis, art, pid, vermerke)
            if art in NICHT_AUTOMATISCH:
                return _vermerken(vapi, art, pid, "nicht_automatisch")
        return "leer"
    except ApiFehler as e:
        LOG.warning("Kalender: API-Fehler %s", e.code)
        return "fehler"
    except Exception as e:  # noqa: BLE001 - Typname genuegt
        LOG.warning("Kalender: %s", type(e).__name__)
        return "fehler"


def _vermerken(vapi, art: str, pid: str, satz: str) -> str:
    """Festen Satz an den Eintrag; schon da zaehlt wie geschrieben. Fuer heute gemerkt."""
    _merken("kalender:" + art, pid, "")
    r = vapi.vermerk(pid, satz)
    if r.get("ok") is True or r.get("grund") == "schon_da":
        LOG.info("Kalender vermerkt (%s): art=%s kennung=%s", satz, art, pid)
        return "vermerk"
    LOG.info("Kalender ohne Vermerk (%s): art=%s kennung=%s", _kalender_log(r.get("grund")), art, pid)
    return "leer"


def _kalender_schritt(vapi, aufruf, ergebnis: str, art: str, pid: str, vermerke: dict[str, str]) -> str:
    try:
        r = aufruf(pid)
    except ApiFehler as e:
        if 400 <= e.code < 500 and e.code not in (401, 403):
            _merken("kalender:" + art, pid, "")
        raise
    if r.get("ok") is True:
        _merken("kalender:" + art, pid, "")
        LOG.info("Kalender ausgefuehrt: %s art=%s kennung=%s", ergebnis, art, pid)
        return ergebnis
    grund = r.get("grund")
    if grund in vermerke:
        return _vermerken(vapi, art, pid, vermerke[grund])
    LOG.info("Kalender ohne Ausfuehrung (%s): art=%s kennung=%s", _kalender_log(grund), art, pid)
    if grund != "aus":
        _merken("kalender:" + art, pid, "")
    return "leer"


def einreichen_runde(vapi) -> str:
    """Einen fertig geschriebenen Newsletter aus dem Kalender einreichen lassen (die API prueft Schoenheit und alles
    Uebrige; freigeben bleibt beim Menschen). Rueckgabe leer | eingereicht | fehler."""
    try:
        r = vapi.einreichen()
    except ApiFehler as e:
        LOG.warning("Einreichen: API-Fehler %s", e.code)
        return "fehler"
    except Exception as e:  # noqa: BLE001 - Typname genuegt
        LOG.warning("Einreichen: %s", type(e).__name__)
        return "fehler"
    if isinstance(r, dict) and r.get("ok") is True:
        LOG.info("Newsletter aus dem Kalender eingereicht: kennung=%s", r.get("inhalt"))
        return "eingereicht"
    grund = r.get("grund") if isinstance(r, dict) else None
    if grund not in ("nicht_faellig", "aus"):
        LOG.info("Einreichen ohne Erfolg (%s)", _kalender_log(grund))
    return "leer"


def takt(api, vapi, fragen=shim_fragen, marke=marke_laden, warte=time.sleep) -> dict[str, str]:
    """Ein Takt: Auftraege, Verteiler, Kalender - jeder Schritt in eigenem try, ein Fehler haelt die anderen nicht
    auf."""
    ergebnis: dict[str, str] = {}
    schritte = (("auftrag", lambda: ein_durchlauf(api, fragen, warte, marke=marke)),
                ("verteiler", lambda: verteiler_runde(vapi, fragen, marke, warte)),
                ("aufraeumen", lambda: aufraeumen_runde(vapi)),
                ("kalender", lambda: kalender_runde(vapi)),
                ("einreichen", lambda: einreichen_runde(vapi)))
    for name, schritt in schritte:
        try:
            ergebnis[name] = schritt()
        except Exception as e:  # noqa: BLE001 - nichts darf die Schleife toeten
            ergebnis[name] = f"fehler: {type(e).__name__}"
    return ergebnis


class _Gesundheit(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        rumpf = json.dumps(STAND, default=str).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(rumpf)

    def log_message(self, *_):
        pass


class Gesundheitsserver(HTTPServer):
    """Der Gesundheitsport ist zugleich die Sperre gegen einen zweiten Arbeiter. Unter Windows laesst SO_REUSEADDR
    (HTTPServer setzt es) einen zweiten Prozess denselben Port binden - dann liefen zwei Arbeiter still
    nebeneinander. Darum dort ohne SO_REUSEADDR und mit SO_EXCLUSIVEADDRUSE; andere Systeme unveraendert."""
    allow_reuse_address = False if sys.platform == "win32" else HTTPServer.allow_reuse_address

    def server_bind(self) -> None:
        exklusiv = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if sys.platform == "win32" and exklusiv is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, exklusiv, 1)
        super().server_bind()


def main() -> None:
    umgebung_laden()
    basis, schluessel = os.environ.get("MARKETING_BILD_URL", ""), os.environ.get("MARKETING_BILD_KEY", "")
    if not basis or not schluessel:
        raise SystemExit("MARKETING_BILD_URL/MARKETING_BILD_KEY fehlen in Vibemind_V1/.env")
    api, vapi = AuftragApi(basis, schluessel), VerteilerApi(basis, schluessel)
    threading.Thread(target=Gesundheitsserver(("127.0.0.1", PORT), _Gesundheit).serve_forever, daemon=True).start()
    while True:
        try:
            STAND["letztes_ergebnis"] = takt(api, vapi)
        except Exception as e:  # noqa: BLE001 - nichts darf die Schleife toeten (auch http.client.HTTPException)
            STAND["letztes_ergebnis"] = f"fehler: {type(e).__name__}"
        STAND["letzter_lauf"] = time.strftime("%Y-%m-%d %H:%M:%S")
        print(STAND, flush=True)
        time.sleep(TAKT_S)


def stand_zeigen() -> int:
    """`--stand`: GET /stand mit Adresse und Schluessel dieses Arbeiters. Belegt, welche API der Arbeiter meint und
    was sie liest; druckt nur, was die Route liefert (Namen und Zaehlungen), nie Adresse oder Schluessel."""
    umgebung_laden()
    basis, schluessel = os.environ.get("MARKETING_BILD_URL", ""), os.environ.get("MARKETING_BILD_KEY", "")
    if not basis or not schluessel:
        print("MARKETING_BILD_URL/MARKETING_BILD_KEY fehlen")
        return 2
    try:
        print(json.dumps(VerteilerApi(basis, schluessel).stand(), ensure_ascii=False, sort_keys=True))
    except ApiFehler as e:
        print(f"API-Fehler {e.code}")
        return 1
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--stand"]:
        raise SystemExit(stand_zeigen())
    main()
