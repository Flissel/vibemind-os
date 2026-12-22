"""Probelauf der Pruefseite langer Videos (08.12.): nur eine Test-Hilfe, nie im Betrieb.

Baut eine App mit oberflaeche.router und erfundenen Daten (Firma alpha, drei Videos rund um Sauerteig):
- fertig: vier Szenen und das zusammengefuegte Video (Modus video),
- gemischt: neun Szenen in gemischten Staenden, eine selbst geaendert, eine mit Fehler, eine aufgegeben (Modus clips),
- texte: nur wartende Texte (Modus leer).
Die Clips (640x360, 4-6 s, Farbflaeche mit Szenennummer und Sinuston) erzeugt ffmpeg aus dem PATH, als VP9 mit Opus
im mp4-Behaelter: das Chromium von Playwright kann kein H.264/AAC abspielen.

Abgeschottet: liest keine .env, ruft keine Datenbank und keinen Dienst (jede Funktion in daten ist ersetzt, sonst
startet der Lauf nicht), legt Clips nur in den eigenen Ordner (MARKETING_FIRMEN_ABLAGE dieses Prozesses), bindet nur
127.0.0.1 und laesst nur die Wege der Werkbank durch. MARKETING_UI_KEY ist ein Zufallswert; eine Middleware haengt ihn
an jede Anfrage ohne Authorization. Schreibende Wege aendern nur die erfundenen Daten im Speicher. Seit dem Selbstlauf
(10.12.) ohne Kosten-Schalter: Wuensche speichern, Verbessern, Ganz neu und Fertig, an Sales wirken auf diese Daten.

Seit 22.12. auch die Chat-Leiste und die Karte "Vorgemerkt": der Verlauf liegt im Speicher (probe.chat), es antwortet
kein Modell (probe.antworten spielt den Arbeiter). Die Schreibwege des Agenten (api/chat_werkbank.py) laufen echt bis
zum SQL; datenbank() liest daraus den Aufruf und gibt ihn an die Probe. Ihr Schluessel ist je Lauf ein Zufallswert.

    python -m spaces.marketing.tests.werkbank_probelauf --port 8791 [--ordner PFAD]
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import copy
import hashlib
import hmac
import inspect
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from starlette.responses import PlainTextResponse, RedirectResponse

from spaces.marketing.api import chat_werkbank, medienablage, oberflaeche
from spaces.marketing.api import werkbank as werkbank_api
from spaces.marketing.api.oberflaeche import daten, huelle, werkbank
from spaces.marketing.chat import verteiler
from spaces.zugang import einlass

log = logging.getLogger(__name__)

FIRMA = "alpha"
FERTIG = "b0b0b0b0-1111-4111-8111-000000000001"
GEMISCHT = "c0c0c0c0-2222-4222-8222-000000000002"
TEXTE = "d0d0d0d0-3333-4333-8333-000000000003"
HOST = "127.0.0.1"
# Nur die Werkbank (und was ihre Seiten brauchen); alles andere der Oberflaeche ist im Probelauf zu
DURCHLASS = ("/oberflaeche/werkbank", "/oberflaeche/medien", "/oberflaeche/stil.css", "/oberflaeche/sprache",
             "/oberflaeche/chat", "/oberflaeche/chat.json", chat_werkbank.router.prefix)
AGENT_ENV = "MARKETING_AGENT_KEY"          # so liest ihn auch das Werkzeug des Chats (claw.werkzeuge._api)
OFFEN = ("in_arbeit", "werkbank", "erzeugt", "wartet_freigabe")     # Auftragsstaende, in denen 118 schreiben laesst
FARBEN = ("0x3b5b92", "0x8a4f2a", "0x2f7a52", "0x7a2f6b", "0x6b6b2f", "0x2f6b7a", "0x5b3b92", "0x925b3b", "0x3b925b")
SCHRIFTEN = ("C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
             "/Library/Fonts/Arial.ttf")
_ENV = {huelle.SCHLUESSEL_ENV, AGENT_ENV, medienablage.ENV, *medienablage.FLACHE_ENVS}


def clip_name(aid: str, nr: int, fassung: int = 1) -> str:
    return f"wb-{aid[:8]}-s{nr:02d}-f{fassung}.mp4"


def video_name(aid: str) -> str:
    return f"wb-{aid[:8]}-video-f1.mp4"


def kennung(aid: str, wo) -> str:
    """Erfundene Kennung eines lebenden Vorschlags (wb- und zehn Zeichen a-z2-7), fest je Video und Szene."""
    roh = base64.b32encode(hashlib.sha256(f"{aid}:{wo}".encode()).digest()).decode().lower()
    return "wb-" + roh[:10]


# --- Erfundene Daten -----------------------------------------------------------------------------------

# Texte mit echten Umlauten; dieser zeigt zusaetzlich, dass Anfuehrungszeichen und & escaped ankommen.
ANSCHNITT = 'Der erste Anschnitt zeigt, ob alles gepasst hat: "Brot & Butter" genügt.'

def _szene(aid: str, nr: int, kurz: str, stand: str, sprechtext: str = "", dauer: float | None = None,
           **mehr) -> dict:
    fassung = mehr.pop("fassung", 1)
    s = {"nr": nr, "kurz": kurz, "stufe": "Einstieg" if nr <= 3 else "Hauptteil", "stand": stand, "fassung": fassung,
         "sprechtext": sprechtext, "clip_datei": clip_name(aid, nr, fassung) if stand in werkbank.MIT_CLIP else None,
         "dauer_s": dauer if stand in werkbank.MIT_CLIP else None, "bildart": "slide",
         "bild": {"schritte": [{"vorlage": "titel", "titel": kurz}]},
         "belege": [{"aussage": "Sauerteig braucht Zeit.", "quelle": {"titel": "Backbuch"}}],
         "quellen": [{"titel": "Backbuch", "stelle": "S. 12"}], "wuensche": [], "wunsch": "", "fehler": None,
         "aufgegeben": None, "text_selbst_fassung": None, "wunsch_entwurf": None}
    s.update(mehr)
    return s


def _gliederung(titel: str) -> dict:
    return {"titel": titel, "hook": "Gutes Brot braucht Zeit, aber keine Zauberei.",
            "stufen": [{"name": "Einstieg", "szenen": [{"kurz": "Was Sauerteig ist"}]},
                       {"name": "Hauptteil", "szenen": [{"kurz": "Füttern, ruhen, backen"}]}]}


def erfinden() -> dict[str, dict]:
    """aid -> {zeile, werk}: drei erfundene Videos der Firma alpha."""
    a = FERTIG
    fertig = [_szene(a, 1, "Der Ansatz", "fertig", "Mehl und Wasser, mehr braucht der Ansatz nicht.", 4),
              _szene(a, 2, "Füttern", "fertig", "Jeden Tag ein Löffel Mehl, und der Ansatz wird kräftig.", 5),
              _szene(a, 3, "Die Ruhe", "fertig", "Zwölf Stunden Ruhe geben dem Teig seinen Geschmack.", 6),
              _szene(a, 4, "Backen", "fertig", "Heiß anbacken, dann sanft fertig backen.", 5)]
    g = GEMISCHT
    gemischt = [
        _szene(g, 1, "Roggen oder Weizen", "fertig", "Roggen will Sauerteig, Weizen kommt auch ohne aus.", 5),
        _szene(g, 2, "Die Schüssel", "clip_wartet", "Eine große Schüssel und ein Tuch reichen.", 4),
        _szene(g, 3, "Die Temperatur", "text_wartet", "Bei warmer Küche geht der Teig schneller."),
        _szene(g, 4, "Das Falten", "clip_wartet", "Ich falte den Teig dreimal, mit nassen Händen.", 6,
               fassung=2, text_selbst_fassung=2),
        _szene(g, 5, "Die Kruste", "text_ok", "Ein Schuss Wasser im Ofen macht die Kruste.",
               fehler="Der Clip wurde zu kurz."),
        _szene(g, 6, "Die Krume", "geplant", aufgegeben="Zweimal durchgefallen: die Zahl hatte keine Quelle."),
        _szene(g, 7, "Das Abkühlen", "wird_erzeugt", "Erst abkühlen lassen, dann anschneiden."),
        _szene(g, 8, "Der Anschnitt", "fertig", ANSCHNITT, 5),
        _szene(g, 9, "Aufbewahren", "geplant")]
    gemischt[1]["wuensche"] = [{"text": "etwas ruhiger sprechen"}]
    t = TEXTE
    texte = [_szene(t, nr, kurz, "text_wartet", satz) for nr, kurz, satz in (
        (1, "Warum Sauerteig", "Sauerteig macht Brot bekömmlich und haltbar."),
        (2, "Der erste Tag", "Am ersten Tag passiert scheinbar nichts."),
        (3, "Blasen", "Ab dem dritten Tag zeigen sich Blasen."),
        (4, "Bereit zum Backen", "Riecht er säuerlich und frisch, ist er bereit."))]
    grund = {"gliederung_stand": "text_ok", "gliederung_wunsch": "", "gliederung_aufgegeben": None,
             "quellen": [{"titel": "Backbuch", "stelle": "S. 12"}], "alle_fertig": False, "video_veraltet": False,
             "video_fehler": None, "hf_uebergaenge": []}
    return {
        FERTIG: {"zeile": {"id": FERTIG, "stand": "erzeugt", "thema": "Sauerteig in vier Schritten",
                           "angelegt": "2026-12-01T09:00:00", "datei": video_name(FERTIG), "dauer_s": 20,
                           "video_titel": "Sauerteig in vier Schritten", "beschreibung": "Vom Ansatz bis zum Brot.",
                           "zeitmarken": [{"zeit": "0:00", "name": "Der Ansatz"}, {"zeit": "0:15", "name": "Backen"}]},
                 "werk": {**copy.deepcopy(grund), "gliederung": _gliederung("Sauerteig in vier Schritten"),
                          "alle_fertig": True, "szenen": fertig}},
        GEMISCHT: {"zeile": {"id": GEMISCHT, "stand": "werkbank", "thema": "Roggenbrot mit Sauerteig",
                             "angelegt": "2026-12-05T09:00:00"},
                   "werk": {**copy.deepcopy(grund), "gliederung": _gliederung("Roggenbrot mit Sauerteig"),
                            "szenen": gemischt}},
        TEXTE: {"zeile": {"id": TEXTE, "stand": "werkbank", "thema": "Der erste eigene Sauerteig",
                          "angelegt": "2026-12-07T09:00:00"},
                "werk": {**copy.deepcopy(grund), "gliederung": _gliederung("Der erste eigene Sauerteig"),
                         "szenen": texte}},
    }


# --- Datenwege im Speicher -------------------------------------------------------------------------------

def _db_text(wert) -> str:
    """Wie 118 Texte vergleicht: Zeilenenden als LF, ohne Rand."""
    return str(wert or "").replace("\r\n", "\n").replace("\r", "\n").strip(" \t\r\n")


class Probe:
    """Die erfundenen Daten und die Datenwege der Oberflaeche, die sie lesen und aendern (nur im Speicher)."""

    def __init__(self):
        self.sperre = threading.Lock()
        self.zuruecksetzen()

    def zuruecksetzen(self) -> None:
        with self.sperre:
            self.werke = erfinden()
            self.chat: list[dict] = []           # Zeilen wie marketing.chat_verlauf
            self.bitten: list[dict] = []         # was die Leiste angelegt hat (Felder wie an marketing.chat_bitten)

    # Lesen
    def _kennungen(self, aid: str) -> dict[str, str]:
        return {str(s["nr"]): kennung(aid, s["nr"]) for s in self.werke[aid]["werk"]["szenen"]
                if s["stand"] in werkbank.WARTET}

    def _gl_kennung(self, aid: str) -> str | None:
        return kennung(aid, "g") if self.werke[aid]["werk"]["gliederung_stand"] == "text_wartet" else None

    def _zaehler(self, aid: str) -> dict:
        szenen = self.werke[aid]["werk"]["szenen"]
        je = {stand: sum(1 for s in szenen if s["stand"] == stand) for stand in werkbank.STAENDE}
        wartet = len(self._kennungen(aid)) + (1 if self._gl_kennung(aid) else 0)
        return {"szenen": len(szenen), "je_stand": je, "wartet": wartet, "hf_wartet": 0}

    def _werk(self, mandant: str, aid: str) -> dict:
        if mandant != FIRMA or aid not in self.werke:
            raise daten.DatenFehler("abgelehnt", "Unbekannter Auftrag")
        return self.werke[aid]["werk"]

    def werke_liste(self, mandant: str) -> list[dict]:
        with self.sperre:
            if mandant != FIRMA:
                return []
            zeilen = []
            for aid, eintrag in self.werke.items():
                szenen = sorted(eintrag["werk"]["szenen"], key=lambda s: s["nr"])
                clip = next((s["clip_datei"] for s in szenen if s["stand"] in werkbank.MIT_CLIP and s["clip_datei"]),
                            None)
                zeilen.append(copy.deepcopy({**eintrag["zeile"], "vorschau_clip": clip,
                                             "gliederung_stand": eintrag["werk"]["gliederung_stand"],
                                             "werkbank": self._zaehler(aid)}))
            return sorted(zeilen, key=lambda z: z["angelegt"], reverse=True)

    def werk_lesen(self, mandant: str, aid: str) -> dict:
        with self.sperre:
            werk = self._werk(mandant, aid)
            zeile = self.werke[aid]["zeile"]
            return copy.deepcopy({"werk": werk, "stand": zeile["stand"],
                                  "werkbank": self._zaehler(aid), "gliederung_kennung": self._gl_kennung(aid),
                                  "kennungen": self._kennungen(aid), "gesendet": zeile.get("gesendet") is True,
                                  "kein_kanal": False,
                                  # Stimmwahl (Brief 9) nur, wenn ein Test sie setzt: {namen, werk, da}
                                  **({"stimmwahl": self.werke[aid]["stimmwahl"]}
                                     if "stimmwahl" in self.werke[aid] else {})})

    # Schreiben
    def _ort(self, mandant: str, gesucht: str) -> tuple[str, dict | None] | None:
        """Kennung -> (aid, Szene) oder (aid, None) fuer die Gliederung."""
        if mandant != FIRMA:
            return None
        for aid in self.werke:
            if self._gl_kennung(aid) == gesucht:
                return aid, None
            for s in self.werke[aid]["werk"]["szenen"]:
                if s["stand"] in werkbank.WARTET and kennung(aid, s["nr"]) == gesucht:
                    return aid, s
        return None

    def _szene(self, mandant: str, aid: str, nr: int) -> dict | None:
        werk = self._werk(mandant, aid)
        return next((s for s in werk["szenen"] if s["nr"] == nr), None)

    @staticmethod
    def _wunsch_merken(s: dict, wunsch: str) -> None:
        if wunsch:
            s["wunsch"] = wunsch
            s["wuensche"] = [*s.get("wuensche", []), {"text": wunsch}]

    def urteil(self, mandant: str, gesucht: str, wahl: str, wunsch: str) -> bool:
        with self.sperre:
            ort = self._ort(mandant, gesucht)
            if ort is None or wahl not in ("passt", "nochmal"):
                return False
            aid, s = ort
            if s is None:
                werk = self.werke[aid]["werk"]
                werk.update({"gliederung_stand": "text_ok" if wahl == "passt" else "geplant",
                             "gliederung_wunsch": wunsch or ""})
                return True
            if wahl == "passt":
                s["stand"] = "text_ok" if s["stand"] == "text_wartet" else "fertig"
            elif s["stand"] == "clip_wartet" and not wunsch:     # wie video_entscheiden: neuer Clip, gleicher Text
                s.update({"stand": "text_ok", "variante": (s.get("variante") or 1) + 1, "clip_datei": None,
                          "dauer_s": None})
            else:                                                 # Text nochmal, oder Clip mit Wunsch: neu schreiben
                s.update({"stand": "geplant", "clip_datei": None, "dauer_s": None})
            self._wunsch_merken(s, wunsch or "")
            return True

    def wunsch(self, mandant: str, gesucht: str, wunsch: str) -> bool:
        with self.sperre:
            ort = self._ort(mandant, gesucht)
            if ort is None:
                return False
            aid, s = ort
            if s is None:
                self.werke[aid]["werk"]["gliederung_wunsch"] = wunsch
            else:
                s["wunsch"] = wunsch
            return True

    def text_selbst(self, mandant: str, aid: str, nr: int, text: str, fassung: int) -> bool:
        with self.sperre:
            s = self._szene(mandant, aid, nr)
            if s is None or s["stand"] not in ("text_wartet", "text_ok", "clip_wartet", "fertig") \
                    or s["fassung"] != fassung or not 0 < len(text) <= 4000:
                return False
            if s["stand"] == "fertig":
                self.werke[aid]["werk"]["video_veraltet"] = True
            s.update({"sprechtext": text, "fassung": fassung + 1, "text_selbst_fassung": fassung + 1,
                      "stand": "text_ok", "clip_datei": None, "dauer_s": None, "fehler": None, "aufgegeben": None,
                      "wunsch": ""})
            return True

    def oeffnen(self, mandant: str, aid: str, nr: int, wunsch: str | None = None) -> bool:
        """Mit Wunsch schreibt der Agent neu (geplant), ohne entsteht nur der Clip neu (text_ok)."""
        with self.sperre:
            s = self._szene(mandant, aid, nr)
            if s is None or s["stand"] != "fertig":
                return False
            s.update({"stand": "geplant" if wunsch else "text_ok", "clip_datei": None, "dauer_s": None})
            self._wunsch_merken(s, wunsch)
            self.werke[aid]["werk"]["video_veraltet"] = True
            return True

    def ton_neu(self, mandant: str, aid: str, nr: int) -> bool:
        with self.sperre:
            s = self._szene(mandant, aid, nr)
            return s is not None and self._ton_neu(aid, s)

    def _ton_neu(self, aid: str, s: dict) -> bool:
        """Nur Ton neu (115): wie oeffnen ohne Wunsch; das Layout bleibt (layout_versatz - 1)."""
        if s["stand"] != "fertig":
            return False
        s.update({"stand": "text_ok", "clip_datei": None, "dauer_s": None,
                  "layout_versatz": int(s.get("layout_versatz") or 0) - 1})
        self._wunsch_merken(s, None)
        self.werke[aid]["werk"]["video_veraltet"] = True
        return True

    def neu_schreiben(self, mandant: str, aid: str, nr: int | None, wunsch: str) -> bool:
        with self.sperre:
            werk = self._werk(mandant, aid)
            if nr is None:
                if werk["gliederung_stand"] != "geplant" or not werk.get("gliederung_aufgegeben"):
                    return False
                werk.update({"gliederung_aufgegeben": None, "gliederung_wunsch": wunsch})
                return True
            s = self._szene(mandant, aid, nr)
            if s is None or s["stand"] != "geplant" or not s.get("aufgegeben"):
                return False
            s["aufgegeben"] = None
            self._wunsch_merken(s, wunsch)
            return True

    def wunsch_entwurf(self, mandant: str, aid: str, nr: int, text: str) -> dict | bool:
        """Wie video_szene_wunsch_entwurf: leerer Text leert den Entwurf; nach dem Senden abgelehnt."""
        with self.sperre:
            s = self._szene(mandant, aid, nr)
            if s is None or self.werke[aid]["zeile"].get("gesendet") is True or len(text) > werkbank.WUNSCH_MAX:
                return False
            s["wunsch_entwurf"] = text.strip() or None
            return {"ok": True}

    def verbessern(self, mandant: str, aid: str, erwartet: dict[int, str] | None = None) -> dict | bool:
        """Wie video_verbessern_gesehen (118): nur, wenn genau die erwarteten Wuensche gespeichert sind."""
        with self.sperre:
            szenen = self._werk(mandant, aid)["szenen"]
            if not self._offen(aid):
                return False
            soll = {int(nr): _db_text(w) for nr, w in (erwartet or {}).items()}
            da = {s["nr"]: _db_text(s.get("wunsch_entwurf")) for s in szenen}
            falsch = [{"nr": nr, "wunsch": da.get(nr) or None} for nr in sorted({*soll, *da})
                      if da.get(nr, "") != soll.get(nr, "")]
            if falsch:
                raise daten.DatenFehler("abgelehnt", "Inzwischen ist ein anderer Wunsch gespeichert", 409,
                                        {"ok": False, "grund": "geaendert", "szenen": falsch})
            return {"ok": True, "szenen": self._verbessern(aid)}

    def _verbessern(self, aid: str) -> int:
        """Wie video_verbessern: jede Szene mit Entwurf wird mit ihm neu geschrieben (geplant) -> ihre Zahl."""
        werk, n = self.werke[aid]["werk"], 0
        for s in sorted(werk["szenen"], key=lambda s: s["nr"]):
            if not s.get("wunsch_entwurf"):
                continue
            if s["stand"] == "fertig":
                werk["video_veraltet"] = True
            s.update({"stand": "geplant", "clip_datei": None, "dauer_s": None, "fehler": None, "aufgegeben": None})
            self._wunsch_merken(s, s["wunsch_entwurf"])
            s["wunsch_entwurf"] = None
            n += 1
        return n

    def ganz_neu(self, mandant: str, aid: str, wunsch: str) -> dict | bool:
        """Wie video_ganz_neu: Szenen weg, die Gliederung mit Wunsch zurueck auf geplant."""
        with self.sperre:
            werk = self._werk(mandant, aid)
            if self.werke[aid]["zeile"].get("gesendet") is True or not wunsch.strip():
                return False
            werk.update({"szenen": [], "gliederung_stand": "geplant", "gliederung_wunsch": wunsch.strip(),
                         "gliederung_aufgegeben": None, "alle_fertig": False, "video_fehler": None})
            self.werke[aid]["zeile"]["stand"] = "werkbank"
            return {"ok": True}

    def an_sales(self, mandant: str, aid: str, fassung: int) -> dict | bool:
        """Wie video_an_sales: nur das aktuelle, fertige Rohvideo; der Auftrag geht auf erzeugt."""
        with self.sperre:
            werk = self._werk(mandant, aid)
            if fassung != werk.get("video_fassung") or werk.get("video_veraltet") or not werk.get("alle_fertig"):
                return False
            self.werke[aid]["zeile"]["stand"] = "erzeugt"
            return {"ok": True}

    def nochmal(self, mandant: str, aid: str, nr: int) -> bool:
        with self.sperre:
            s = self._szene(mandant, aid, nr)
            if s is None or not s.get("fehler"):
                return False
            s.update({"fehler": None, "stand": "wird_erzeugt"})
            return True

    def stimme(self, mandant: str, aid: str, name: str | None) -> bool:
        """Wie video_werk_stimme_setzen: nur die Wahl des Werks, gesprochen wird nichts."""
        with self.sperre:
            self._werk(mandant, aid)
            wahl = self.werke[aid].get("stimmwahl")
            if not isinstance(wahl, dict) or wahl.get("da") is not True:
                return False
            wahl["werk"] = name
            return True

    def szene_stimme(self, mandant: str, aid: str, nr: int, name: str | None) -> bool:
        """Wie video_szene_stimme_setzen: nur die Wahl der Szene, ihr Stand bleibt."""
        with self.sperre:
            s = self._szene(mandant, aid, nr)
            wahl = self.werke[aid].get("stimmwahl")
            if s is None or not isinstance(wahl, dict) or wahl.get("da") is not True:
                return False
            s["stimme_wahl"] = name
            return True

    def neu_bauen(self, mandant: str, aid: str) -> bool:
        with self.sperre:
            self._werk(mandant, aid)["video_fehler"] = None
            return True

    # Vorgemerktes (118): die Regeln der Datenbankfunktionen
    def _offen(self, aid: str) -> bool:
        zeile = self.werke[aid]["zeile"]
        return zeile["stand"] in OFFEN and zeile.get("gesendet") is not True

    def _genannte(self, aid: str, nrs: list[int]) -> tuple[list[dict], list[int]]:
        """-> (Szenen nach nr, Nummern ohne Szene)."""
        da = {s["nr"]: s for s in self.werke[aid]["werk"]["szenen"]}
        return [da[nr] for nr in sorted(set(nrs)) if nr in da], [nr for nr in sorted(set(nrs)) if nr not in da]

    def wuensche_eintragen(self, aid: str, nrs: list[int], wunsch: str, ersetzen: bool, bisher: str | None) -> dict:
        """Wie video_wuensche_eintragen: alle genannten Szenen oder keine."""
        def nein(grund: str, szenen: list[dict]) -> dict:
            return {"ok": False, "grund": grund, "szenen": szenen}
        neu = _db_text(wunsch)
        with self.sperre:
            if not self._offen(aid):
                return nein("zu", [])
            szenen, fehlen = self._genannte(aid, nrs)
            if fehlen or not szenen:
                return nein("szene", [{"nr": nr, "wunsch": None} for nr in fehlen])
            if not neu and not ersetzen:
                return nein("leer", [])
            plan = []
            for s in szenen:
                alt = _db_text(s.get("wunsch_entwurf"))
                if ersetzen or not alt:
                    text = neu
                else:                                         # nur als ganze Zeile steht er schon da
                    text = alt if f"\n{alt}".endswith(f"\n{neu}") else f"{alt}\n{neu}"
                plan.append({"nr": s["nr"], "wunsch": text or None, "vorher": alt or None})
            for grund, trifft in (("bisher", lambda p: ersetzen and (p["vorher"] or "") != _db_text(bisher)),
                                  ("zu_lang", lambda p: len(p["wunsch"] or "") > werkbank.WUNSCH_MAX)):
                falsch = [{"nr": p["nr"], "wunsch": p["vorher"]} for p in plan if trifft(p)]
                if falsch:
                    return nein(grund, falsch)
            for s, p in zip(szenen, plan):
                s["wunsch_entwurf"] = p["wunsch"]
            return {"ok": True, "szenen": plan}

    def ton_vormerken(self, aid: str, nrs: list[int], an: bool) -> dict:
        """Wie video_ton_vormerken: vormerken nur bei fertigen Szenen ohne Fehler, zuruecknehmen immer."""
        with self.sperre:
            if an and (not self._offen(aid) or self.werke[aid]["zeile"]["stand"] == "in_arbeit"):
                return {"ok": False, "grund": "zu", "szenen": []}
            szenen, fehlen = self._genannte(aid, nrs)
            if fehlen or not szenen:
                return {"ok": False, "grund": "szene", "szenen": [{"nr": nr} for nr in fehlen]}
            nicht = [{"nr": s["nr"]} for s in szenen if an and (s["stand"] != "fertig" or s.get("fehler"))]
            if nicht:
                return {"ok": False, "grund": "nicht_fertig", "szenen": nicht}
            for s in szenen:
                s["ton_vorgemerkt"] = an
            return {"ok": True, "szenen": [{"nr": s["nr"]} for s in szenen]}

    def vorgemerkt(self, mandant: str, aid: str) -> dict:
        with self.sperre:
            self._werk(mandant, aid)
            return self._vorgemerkt(aid)

    def _vorgemerkt(self, aid: str) -> dict:
        """Wie video_vorgemerkt. Ein Vermerk an einer Szene, die nicht mehr fertig ist, zaehlt nicht."""
        szenen = sorted(self.werke[aid]["werk"]["szenen"], key=lambda s: s["nr"])
        zeilen = [{"nr": s["nr"], "kurz": s["kurz"], "wunsch": s.get("wunsch_entwurf"),
                   "ton": s.get("ton_vorgemerkt") is True and s["stand"] == "fertig"} for s in szenen]
        drin = [(s, z) for s, z in zip(szenen, zeilen) if z["wunsch"] or z["ton"]]
        roh = [aid, [[s["nr"], s["fassung"], s.get("variante"), z["wunsch"], z["ton"]] for s, z in drin]]
        return {"marke": hashlib.md5(json.dumps(roh).encode()).hexdigest(),
                "gesendet": self.werke[aid]["zeile"].get("gesendet") is True, "szenen": [z for _, z in drin],
                "alle": [{"nr": z["nr"], "wunsch": z["wunsch"]} for z in zeilen]}

    def anwenden(self, mandant: str, aid: str, marke: str) -> dict:
        """Wie video_vorgemerkt_anwenden: erst alle Wuensche, dann der Ton der Szenen, die nur den Vermerk tragen."""
        with self.sperre:
            self._werk(mandant, aid)
            if not self._offen(aid):
                raise daten.DatenFehler("abgelehnt", werkbank_api.BEENDET_SATZ, 409)
            da = self._vorgemerkt(aid)
            if not da["szenen"]:
                return {"ok": False, "grund": "leer"}
            if da["marke"] != marke:
                return {"ok": False, "grund": "geaendert"}
            ton, _ = self._genannte(aid, [z["nr"] for z in da["szenen"] if not z["wunsch"]])
            n = self._verbessern(aid)
            return {"ok": True, "szenen": n + sum(self._ton_neu(aid, s) for s in ton)}

    # Chat-Leiste: die Bitten bleiben im Speicher, es antwortet kein Modell
    def chat_verlauf(self, mandant: str, limit: int = 40) -> list[dict]:
        with self.sperre:
            return copy.deepcopy(self.chat[-limit:]) if mandant == FIRMA else []

    def _anlegen(self, felder: dict) -> dict:
        bid = str(uuid.uuid4())
        with self.sperre:
            self.bitten.append(copy.deepcopy(felder))
            self.chat.append({**{n: felder[n] for n in ("bereich", "bezug", "quelle", "nachricht", "eltern")},
                              "kennung": f"bitte:{bid}", "antwort": None, "hinweise": [], "status": "wartet",
                              "angelegt": None, "kann": ["stoppen"], "erstellt_am": "2026-12-22T09:00:00+00:00"})
        return {"id": bid}

    def chat_bitte(self, mandant: str, bezug: object, nachricht: str, quelle: str = "leiste") -> str:
        return verteiler.annehmen(self._anlegen, mandant, bezug, nachricht, quelle=quelle)

    def antworten(self, text: str) -> None:
        """Jede wartende Bitte ist fertig, als haette der Arbeiter geantwortet."""
        with self.sperre:
            for z in self.chat:
                if z["status"] == "wartet":
                    z.update({"status": "fertig", "antwort": text, "kann": []})

    def wege(self) -> dict:
        """Ersatz je Funktion in daten (Name -> Funktion)."""
        return {"firmen": lambda: [{"id": FIRMA, "name": "Alpha Backstube", "aktiv": True}],
                "uebergaben": lambda mandant: {"uebergaben": [], "ohne_firma": 0, "nicht_eingerichtet": 0},
                "werke": self.werke_liste, "werk": self.werk_lesen, "werk_urteil": self.urteil,
                "werk_wunsch": self.wunsch, "werk_text_selbst": self.text_selbst, "werk_szene_oeffnen": self.oeffnen,
                "werk_szene_ton_neu": self.ton_neu, "werk_stimme": self.stimme, "werk_szene_stimme": self.szene_stimme,
                "werk_neu_schreiben": self.neu_schreiben, "werk_szene_nochmal": self.nochmal,
                "werk_neu_bauen": self.neu_bauen, "werk_wunsch_entwurf": self.wunsch_entwurf,
                "werk_verbessern": self.verbessern, "werk_ganz_neu": self.ganz_neu, "werk_an_sales": self.an_sales,
                "werk_vorgemerkt": self.vorgemerkt, "werk_vorgemerkt_anwenden": self.anwenden,
                "chat_verlauf": self.chat_verlauf, "chat_bitte": self.chat_bitte}


REIN = ("_liste",)              # Helfer in daten, die nur eine Antwort zerlegen; sie bleiben


def _gesperrt(name: str):
    def weg(*werte, **benannt):
        raise daten.DatenFehler("nicht_erreichbar")
    weg.__name__ = f"probelauf_gesperrt_{name}"
    return weg


# Was api/chat_werkbank.py an die Datenbank schickt: Funktion und ihre Werte (Text, int[], Schalter, NULL)
_AUFRUF = re.compile(r"SELECT marketing\.(\w+)\((.*)\) AS e", re.DOTALL)
_WERT = re.compile(r"(E?)'((?:[^']|'')*)'(?:::uuid)?|ARRAY\[([0-9, ]*)\]::int\[\]|(TRUE|FALSE|NULL)")


def _werte(roh: str) -> list:
    werte: list = []
    for m in _WERT.finditer(roh):
        if m.group(4):
            werte.append({"TRUE": True, "FALSE": False, "NULL": None}[m.group(4)])
        elif m.group(3) is not None:
            werte.append([int(n) for n in m.group(3).split(",")])
        else:
            text = m.group(2).replace("''", "'")
            werte.append(text.replace("\\\\", "\\") if m.group(1) else text)
    return werte


def _ohne_datenbank(*_werte, **_benannt):
    raise HTTPException(503, "Im Probelauf gibt es keine Datenbank")


def agentenwege(probe: Probe, schluessel: str) -> list[tuple]:
    """(Modul, Name, Ersatz) fuer die Schreibwege des Agenten: Route, Pruefung und SQL bleiben echt, darunter steht die
    Probe. Der Schluessel wird hier verglichen: die echte Pruefung laedt api.server, und der liest eine .env."""
    wege = {"video_wuensche_eintragen": probe.wuensche_eintragen, "video_ton_vormerken": probe.ton_vormerken}

    def datenbank(bauen) -> dict:
        aufruf = _AUFRUF.fullmatch(bauen())
        if aufruf is None or aufruf.group(1) not in wege:
            _ohne_datenbank()
        return {"e": wege[aufruf.group(1)](*_werte(aufruf.group(2)))}

    def pruefen(x_agent_key: str | None = None) -> None:
        if not hmac.compare_digest((x_agent_key or "").encode(), schluessel.encode()):
            raise HTTPException(401, "Agent-Schluessel fehlt oder falsch")

    def firma_pruefen(firma: str) -> str:
        if firma != FIRMA:
            raise HTTPException(404, "Unbekannte Firma")
        return firma

    def werk_pruefen(aid: str, mandant: str) -> dict:
        if mandant != FIRMA or aid not in probe.werke:
            raise HTTPException(404, "Unbekannter Auftrag")
        return {"mandant": mandant}

    return [(chat_werkbank, "_agent_schluessel", pruefen), (chat_werkbank, "_aktive_firma", firma_pruefen),
            (werkbank_api, "_pult_werk", werk_pruefen), (werkbank_api, "_schreiben", datenbank),
            (werkbank_api, "_gesendet", lambda aid: probe.werke[aid]["zeile"].get("gesendet") is True),
            (werkbank_api, "_lesen", _ohne_datenbank), (werkbank_api, "_lesen_einer", _ohne_datenbank)]


def daten_ersetzen(probe: Probe) -> dict:
    """Jede Funktion in daten durch eine aus dem Speicher oder eine Sperre ersetzen -> die alten (zum Zurueckholen).
    Wirft RuntimeError, wenn danach noch eine Funktion von daten selbst uebrig ist (der Lauf startet dann nicht)."""
    def offen() -> dict:
        return {n: w for n, w in vars(daten).items()
                if inspect.isfunction(w) and w.__module__ == daten.__name__ and n not in REIN}
    eigene = offen()
    wege = probe.wege()
    for name in eigene:
        setattr(daten, name, wege.get(name) or _gesperrt(name))
    uebrig = list(offen())
    if uebrig:
        daten_zurueck(eigene)
        raise RuntimeError(f"Probelauf startet nicht: daten.{', daten.'.join(uebrig)} erreicht noch echte Dienste")
    return eigene


def daten_zurueck(alt: dict) -> None:
    for name, wert in alt.items():
        setattr(daten, name, wert)


# --- Clips mit ffmpeg -----------------------------------------------------------------------------------

def _ffmpeg() -> str:
    pfad = shutil.which("ffmpeg")
    if not pfad:
        raise RuntimeError("ffmpeg fehlt im PATH: der Probelauf braucht es fuer die erfundenen Clips.")
    return pfad


def _schrift() -> str:
    """drawtext-Angabe einer vorhandenen Schrift (der Doppelpunkt im Laufwerk maskiert); ohne Schrift leer."""
    for kandidat in SCHRIFTEN:
        if os.path.isfile(kandidat):
            return "fontfile='" + kandidat.replace(":", "\\:") + "':"
    return ""


def clip_erzeugen(ziel: Path, nr: int, dauer: float) -> None:
    schrift = _schrift()
    bild = (f"drawtext={schrift}text='Szene {nr}':fontsize=72:fontcolor=white:x=(w-text_w)/2:y=(h-text_h)/2"
            if schrift else "null")
    teil = ziel.with_suffix(".teil.mp4")
    subprocess.run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", f"color=c={FARBEN[(nr - 1) % len(FARBEN)]}:s=640x360:d={dauer}:r=25",
                    "-f", "lavfi", "-i", f"sine=frequency={220 + 55 * nr}:duration={dauer}",
                    "-vf", bild, "-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", "-b:v", "300k",
                    "-pix_fmt", "yuv420p", "-c:a", "libopus", "-b:a", "48k", "-shortest", "-movflags", "+faststart",
                    str(teil)], check=True, capture_output=True, timeout=120)
    os.replace(teil, ziel)


def video_zusammenfuegen(ziel: Path, teile: list[Path]) -> None:
    liste = ziel.with_suffix(".txt")
    liste.write_text("".join(f"file '{p.as_posix()}'\n" for p in teile), encoding="utf-8")
    teil = ziel.with_suffix(".teil.mp4")
    try:
        subprocess.run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                        "-i", str(liste), "-c", "copy", "-movflags", "+faststart", str(teil)],
                       check=True, capture_output=True, timeout=120)
        os.replace(teil, ziel)
    finally:
        liste.unlink(missing_ok=True)


def clips_erzeugen(ordner: Path, werke: dict[str, dict]) -> Path:
    """Alle Clips und das fertige Video in ordner/alpha (vorhandene bleiben) -> der Firmenordner."""
    firma = ordner / FIRMA
    firma.mkdir(parents=True, exist_ok=True)
    for aid, eintrag in werke.items():
        teile = []
        for s in sorted(eintrag["werk"]["szenen"], key=lambda s: s["nr"]):
            if s["clip_datei"]:
                pfad = firma / s["clip_datei"]
                if not pfad.is_file():
                    clip_erzeugen(pfad, s["nr"], s["dauer_s"])
                teile.append(pfad)
        datei = eintrag["zeile"].get("datei")
        if datei and not (firma / datei).is_file():
            video_zusammenfuegen(firma / datei, teile)
    return firma


# --- App -------------------------------------------------------------------------------------------------

class Abschottung:
    """ASGI-Middleware: nur 127.0.0.1, nur die Wege der Werkbank; ohne Authorization haengt sie den Schluessel an."""

    def __init__(self, app, schluessel: str):
        self.app, self.kopf = app, f"Bearer {schluessel}".encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if (scope.get("client") or ("",))[0] != HOST:
            return await PlainTextResponse("Nur lokal", status_code=403)(scope, receive, send)
        pfad = scope.get("path", "")
        if pfad in ("/", "/oberflaeche", "/oberflaeche/"):
            return await RedirectResponse("/oberflaeche/werkbank", status_code=303)(scope, receive, send)
        if not any(pfad == p or pfad.startswith(p + "/") for p in DURCHLASS):
            return await PlainTextResponse("Im Probelauf nicht da", status_code=404)(scope, receive, send)
        koepfe = list(scope.get("headers") or [])
        if not any(name == b"authorization" for name, _ in koepfe):
            scope = {**scope, "headers": [*koepfe, (b"authorization", self.kopf)]}
        return await self.app(scope, receive, send)


def app_bauen(ordner: Path) -> FastAPI:
    """App mit oberflaeche.router und erfundenen Daten. Clips entstehen sofort in ordner; Umgebung, Einlass und
    daten-Wege setzt erst der Start der App (lifespan) und holt sie beim Ende zurueck."""
    ordner = Path(ordner).resolve()
    probe = Probe()
    clips_erzeugen(ordner, probe.werke)
    schluessel, agent = secrets.token_urlsafe(24), secrets.token_urlsafe(24)

    @contextlib.asynccontextmanager
    async def lauf(app: FastAPI):
        alt_env = {n: os.environ.get(n) for n in _ENV}
        alt_einlass = huelle._einlass_stueck
        alt_daten = daten_ersetzen(probe)
        neu = agentenwege(probe, agent)
        alt_wege = [(modul, name, getattr(modul, name)) for modul, name, _ in neu]
        for modul, name, wert in neu:
            setattr(modul, name, wert)
        for n in medienablage.FLACHE_ENVS:            # nie die echten Medienordner
            os.environ.pop(n, None)
        os.environ.update({huelle.SCHLUESSEL_ENV: schluessel, AGENT_ENV: agent, medienablage.ENV: str(ordner)})
        huelle.einlass_setzen(einlass.Einlass(einlass.einstellungen_lesen({}, huelle.EINLASS_DIENST)))
        try:
            yield
        finally:
            daten_zurueck(alt_daten)
            for modul, name, wert in alt_wege:
                setattr(modul, name, wert)
            huelle.einlass_setzen(alt_einlass)
            for n, w in alt_env.items():
                if w is None:
                    os.environ.pop(n, None)
                else:
                    os.environ[n] = w

    app = FastAPI(lifespan=lauf)
    app.include_router(oberflaeche.router)
    app.include_router(chat_werkbank.router)
    app.add_middleware(Abschottung, schluessel=schluessel)
    app.state.probe = probe
    return app


def adressen(port: int) -> dict[str, str]:
    basis = f"http://{HOST}:{port}/oberflaeche/werkbank"
    return {"uebersicht": basis, "fertig": f"{basis}/{FERTIG}", "gemischt": f"{basis}/{GEMISCHT}",
            "texte": f"{basis}/{TEXTE}"}


def main(argv: list[str]) -> int:
    import uvicorn
    teile = argparse.ArgumentParser(description="Probelauf der Pruefseite langer Videos (erfundene Daten)")
    teile.add_argument("--port", type=int, default=8791)
    teile.add_argument("--ordner", type=Path, default=Path(tempfile.gettempdir()) / "wb-probelauf")
    werte = teile.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    app = app_bauen(werte.ordner)
    for name, url in adressen(werte.port).items():
        log.info("%-11s %s", name, url)
    uvicorn.run(app, host=HOST, port=werte.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
