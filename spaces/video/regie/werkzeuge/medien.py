"""Bilder und Clips fuer die Einschuebe beschaffen: bezahlt bis zur Obergrenze, sonst am PC, sonst bleibt die Folie.

Das macht das Programm vor dem Bauen, nie der Agent; der Aufrufer haelt dabei die Bausperre. Alles liegt in ``medien/``
im Ordner des Laufs, verwendet wird nur, was die Sichtpruefung bestanden hat. Ein Medium, das es nicht gibt, haelt den
Lauf nie an.

``bestellbuch.json`` haelt unter ``bestellungen`` jeden Versuch, auch die am PC (Preis 0), mit einem Zustand:

- ``bestellt``: eingetragen, das Ergebnis steht aus. So steht jeder bezahlte Auftrag da, bevor er abgeht; stirbt das
  Programm danach, wird nur noch nach ihm gesucht und nie noch einmal bestellt.
- ``bestanden``, ``durchgefallen``: geprueft. ``gescheitert``: Higgsfield konnte ihn nicht erfuellen.
- ``nicht_bestellt``: ging sicher nicht ab. Nur dieser zaehlt weder als Versuch noch als ausgegeben.

``hinweise`` nennt je Motiv, warum es zuletzt nicht weiterging. Ein Bild hat ``VERSUCHE_MAX`` Versuche, ein Clip einen.
"""

from __future__ import annotations

import contextlib
import io
import math
import os
import random
import tempfile
import time
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar

from PIL import Image, ImageDraw

from spaces.marketing.claw import bild_comfy
from spaces.marketing.workers import higgsfield_cli as hf
from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.skills.bildpruefung import BILD_BREITE, BILD_HOEHE

from . import mischung, sichtpruefung
from .lauf import Lauf, LaufFehler, _bei_zugriff_wiederholen
from .sichtpruefung import Augen, PruefungFehlt

T = TypeVar("T")

MEDIEN_ORDNER, BUCH_DATEI = "medien", "medien/bestellbuch.json"
BUCH_VERSION = 1
VERSUCHE_MAX = 2
VERSUCHE = {"bild": VERSUCHE_MAX, "clip": 1}

BESTELLT, BESTANDEN, DURCHGEFALLEN = "bestellt", "bestanden", "durchgefallen"
GESCHEITERT, NICHT_BESTELLT = "gescheitert", "nicht_bestellt"
ZUSTAENDE = (BESTELLT, BESTANDEN, DURCHGEFALLEN, GESCHEITERT, NICHT_BESTELLT)
WEGE = ("bezahlt", "lokal", "muster")

BILD_MODELL = "nano_banana_2"
BILD_ZEITLIMIT_S = 300
CLIP_S = 5
LOKAL_BREITE, LOKAL_HOEHE = 1536, 864
LOKAL_FEHLER_MAX = 2                # nach so vielen Fehlern in Folge bleibt der PC fuer diesen Durchgang aus
BILD_BYTES_MAX, CLIP_BYTES_MAX = 40 * 1024 ** 2, 200 * 1024 ** 2
TAKT_S = 15
CLIP_WARTEN_S = 25 * 60             # ab der Bestellung
SUCHEN_S = 120                      # so lange wird auf ein Bild oder nach einer verlorenen Auftragsnummer gesehen
LADEN_ZEITLIMIT_S = 60

BILD_STIL = ("Candid documentary photograph, natural daylight, true-to-life neutral colours, 35mm lens, shallow depth "
             "of field, calm uncluttered composition with quiet space in the lower third. No text, no letters, no "
             "numbers, no logos, no watermark.")
CLIP_STIL = "Natural calm movement, realistic, steady camera, no text appears."
# Higgsfields Auftragsliste laesst sich nur nach dem Text durchsuchen: Jeder Auftrag im Buch braucht einen eigenen
ZUSATZ = " Slightly different framing."

SATZ_PC_AUS = "Die Bilderzeugung am PC läuft nicht."
SATZ_PC_FEHLER = "Die Bilderzeugung am PC ist fehlgeschlagen."
SATZ_REST = "Der Rest der Obergrenze reicht dafür nicht."
SATZ_PREIS = "Higgsfield nannte keinen brauchbaren Preis."
SATZ_NICHT_BESTELLT = "Higgsfield nahm die Bestellung nicht an."
SATZ_OFFEN = "Bei Higgsfield ist noch eine Bestellung offen."
SATZ_GESCHEITERT = "Higgsfield konnte den Auftrag nicht erfüllen."
SATZ_WEG = "Die Datei ist nicht mehr da."
SATZ_NOCH_NICHT = "Dafür wurde noch nichts beschafft."
SATZ_NUR_BEZAHLT = "Clips gibt es nur bezahlt."
SATZ_ZU_VIELE = f"Im Video gibt es höchstens {mischung.CLIPS_MAX} Clips."


# --- Quellen -------------------------------------------------------------------------------------------------------


@dataclass
class Quellen:
    """Alles, was nach aussen wirkt; Tests setzen Attrappen ein.

    ``bild_bestellen`` und ``clip_bestellen`` kosten Credits: ``HfFehler`` heisst sicher nicht bestellt, ``HfUnklar``
    und jede andere Ausnahme heisst offen."""

    augen: Augen
    bild_preis: Callable[[str], float]
    bild_bestellen: Callable[[str], tuple[str | None, str | None]]      # Nummer und Adresse
    clip_preis: Callable[[str, Path], float]
    clip_bestellen: Callable[[str, Path], str]
    nummer_suchen: Callable[[str, str, str], str | None]                # Text, seit (UTC), Modell
    stand: Callable[[str], dict]
    laden: Callable[[str], bytes]
    lokal_laeuft: Callable[[], bool]
    lokal_bild: Callable[[str, int], bytes]
    lokal_freigeben: Callable[[], None]
    muster_bild: Callable[[int], bytes]
    muster_clip: Callable[[Path], None]
    schlafen: Callable[[float], None]
    jetzt: Callable[[], datetime]                                       # mit Zeitzone UTC

    @classmethod
    def echt(cls) -> Quellen:
        return cls(augen=Augen.echt(), bild_preis=_bild_preis, bild_bestellen=_bild_bestellen,
                   clip_preis=lambda prompt, bild: hf.preis(prompt, bild, None, CLIP_S),
                   clip_bestellen=lambda prompt, bild: hf.bestellen(prompt, bild, None, CLIP_S),
                   nummer_suchen=hf.nummer_suchen, stand=hf.stand, laden=_laden, lokal_laeuft=bild_comfy.laeuft,
                   lokal_bild=lambda prompt, seed: bild_comfy.erzeugen(prompt, LOKAL_BREITE, LOKAL_HOEHE, seed),
                   lokal_freigeben=_lokal_speicher_leeren, muster_bild=_muster_bild, muster_clip=_muster_clip,
                   schlafen=time.sleep, jetzt=lambda: datetime.now(UTC))


def _bild_argumente(befehl: str, prompt: str, *schalter: str) -> list[str]:
    return ["generate", befehl, BILD_MODELL, f"--prompt={prompt}", "--aspect_ratio", hf.FORMAT, *schalter, "--json"]


def _bild_preis(prompt: str) -> float:
    code, text = hf._lauf(_bild_argumente("cost", prompt), hf.ZEIT_KURZ_S)
    daten = hf._json(text)
    if code != 0 or not isinstance(daten, dict):
        raise hf.HfFehler(SATZ_PREIS)
    return daten.get("credits")         # ob das ein Preis ist, prueft ``_Beschaffung._bezahlbar``


def _bild_bestellen(prompt: str) -> tuple[str | None, str | None]:
    """KOSTET CREDITS. Wie ``hf.bestellen``, wartet aber auf das Bild. Laeuft das Programm einmal, ist jeder Fehler
    ``HfUnklar``: Der Auftrag kann angekommen sein."""
    hf.programm()
    try:
        _, text = hf._lauf(_bild_argumente("create", prompt, "--wait"), BILD_ZEITLIMIT_S)
    except hf.HfFehler as fehler:
        raise hf.HfUnklar(fehler.grund) from None
    daten = hf._json(text)
    nummer = hf._nummer_finden(daten)
    if isinstance(daten, list) and daten:
        daten = daten[0]
    url = daten.get("result_url") if isinstance(daten, dict) else None
    if nummer is None and not url:
        raise hf.HfUnklar("Higgsfield gab nach dem Bestellen keine Auftragsnummer zurück.")
    return nummer, url if isinstance(url, str) and url else None


def _nur_https(url: str) -> None:
    if not url.lower().startswith("https://"):
        raise ValueError("Geladen wird nur über https.")


class _NurHttps(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        _nur_https(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _laden(url: str) -> bytes:
    """Hoechstens ein Byte mehr als ``CLIP_BYTES_MAX``; daran sieht der Aufrufer, dass die Datei zu gross ist."""
    _nur_https(url)
    anfrage = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})    # sonst lehnt der Speicher ab
    with urllib.request.build_opener(_NurHttps).open(anfrage, timeout=LADEN_ZEITLIMIT_S) as antwort:
        return antwort.read(CLIP_BYTES_MAX + 1)


def _lokal_speicher_leeren() -> None:
    """Dieselbe Anfrage wie in ``bild_comfy``; deren Name ist in diesem Paket der Freigabe von Skills vorbehalten
    (``test_regie_skill_freigabe``)."""
    bild_comfy._http("POST", "/free", {"unload_models": True, "free_memory": True})


def _muster_bild(nummer: int) -> bytes:
    """Verlauf mit drei Kreisen, je Nummer anders, ohne Schrift."""
    wuerfel = random.Random(nummer)
    farben = [tuple(wuerfel.randrange(40, 200) for _ in range(3)) for _ in range(5)]
    maske = Image.linear_gradient("L").resize((BILD_BREITE, BILD_HOEHE))
    bild = Image.composite(*(Image.new("RGB", maske.size, farbe) for farbe in farben[:2]), maske)
    stift = ImageDraw.Draw(bild)
    for farbe in farben[2:]:
        x, y, r = wuerfel.randrange(BILD_BREITE), wuerfel.randrange(BILD_HOEHE), wuerfel.randrange(120, 360)
        stift.ellipse((x - r, y - r, x + r, y + r), fill=farbe)
    strom = io.BytesIO()
    bild.save(strom, "JPEG", quality=90)
    return strom.getvalue()


def _muster_clip(ziel: Path) -> None:
    args = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
            f"gradients=s={BILD_BREITE}x{BILD_HOEHE}:r={video_rendern.FPS}:d={CLIP_S}:speed=0.02:nb_colors=2:"
            "c0=0x2b4c6f:c1=0xd9b382", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(ziel)]
    if video_rendern._lauf(args, 120, None, dict(os.environ)) != 0:
        raise RenderFehler("Der Musterclip ließ sich nicht erzeugen.")


# --- Bestellbuch ---------------------------------------------------------------------------------------------------


def _preis_gilt(preis: object) -> bool:
    return isinstance(preis, (int, float)) and not isinstance(preis, bool) and math.isfinite(preis) and preis >= 0


def _eintrag_gilt(eintrag: object) -> bool:
    if not isinstance(eintrag, dict) or not _preis_gilt(eintrag.get("preis")):
        return False
    texte = [eintrag.get(feld) for feld in ("motiv", "prompt", "modell", "datei", "grund", "zeit")]
    nummer = eintrag.get("nummer")
    return (all(isinstance(text, str) for text in texte) and (nummer is None or isinstance(nummer, str))
            and eintrag.get("art") in VERSUCHE and eintrag.get("weg") in WEGE and eintrag.get("zustand") in ZUSTAENDE
            and datetime.fromisoformat(eintrag["zeit"]).tzinfo is not None)


def _buch_lesen(lauf: Lauf) -> dict:
    """Das Bestellbuch, ein leeres nur, wenn es noch keines gibt. Ein kaputtes ist ``LaufFehler``: Sonst wuerde
    vergessen, was schon bezahlt ist."""
    buch = lauf.lesen_json(BUCH_DATEI)
    if buch is None:
        return {"version": BUCH_VERSION, "bestellungen": [], "hinweise": {}}
    with contextlib.suppress(ValueError):
        if (buch.get("version") == BUCH_VERSION and isinstance(buch.get("bestellungen"), list)
                and isinstance(buch.get("hinweise"), dict) and all(map(_eintrag_gilt, buch["bestellungen"]))):
            return buch
    raise LaufFehler("Das Bestellbuch des Laufs ist nicht lesbar.")


def _summe(buch: dict) -> float:
    return sum(eintrag["preis"] for eintrag in buch["bestellungen"] if eintrag["zustand"] != NICHT_BESTELLT)


def ausgegeben(lauf: Lauf) -> float:
    """Credits aller Bestellungen, von denen nicht sicher ist, dass sie nie abgingen."""
    return _summe(_buch_lesen(lauf))


def _versuche(buch: dict, schluessel: str, art: str) -> list[dict]:
    return [eintrag for eintrag in buch["bestellungen"]
            if (eintrag["motiv"], eintrag["art"]) == (schluessel, art) and eintrag["zustand"] != NICHT_BESTELLT]


def _fertig(lauf: Lauf, buch: dict, schluessel: str, art: str) -> dict | None:
    """Der bestandene Versuch, dessen Datei da ist."""
    return next((eintrag for eintrag in _versuche(buch, schluessel, art)
                 if eintrag["zustand"] == BESTANDEN and lauf.pfad(eintrag["datei"]).is_file()), None)


# --- Motive des Laufs ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Motiv:
    """Ein Medium, das der Stand verlangt. ``offen``: Eine Szene damit ist noch nicht gebaut. ``clip``: Es darf ein Clip
    werden; ein Clip ueber ``CLIPS_MAX`` hinaus wird behandelt wie ein Bild."""

    schluessel: str
    nr: int
    einschub: dict
    offen: bool
    clip: bool


def _motive(stand: dict) -> list[_Motiv]:
    """Nach Szene, jedes Motiv einmal."""
    gefunden: dict[str, _Motiv] = {}
    clips = 0
    for zeile in sorted(stand["szenen"], key=lambda zeile: zeile["nr"]):
        for einschub in (zeile["text"] or {}).get("mischung") or []:
            if einschub["art"] == "figur":
                continue
            schluessel, offen = mischung.motiv_schluessel(einschub), zeile["clip"] is None
            if schluessel in gefunden:
                alt = gefunden[schluessel]
                gefunden[schluessel] = _Motiv(schluessel, alt.nr, alt.einschub, alt.offen or offen, alt.clip)
                continue
            clip = einschub["art"] == "clip" and clips < mischung.CLIPS_MAX
            clips += clip
            gefunden[schluessel] = _Motiv(schluessel, zeile["nr"], einschub, offen, clip)
    return list(gefunden.values())


# --- Beschaffen ----------------------------------------------------------------------------------------------------


@contextlib.contextmanager
def _ablage() -> Iterator[None]:
    try:
        yield
    except OSError:
        raise LaufFehler("Ein Bild oder Clip des Laufs ließ sich nicht ablegen.") from None


def _satzende(text: object) -> str:
    text = " ".join(str(text).split())
    return text if text.endswith((".", "!", "?")) else f"{text}."


class _Beschaffung:
    """Ein Durchgang. ``buch`` ist das Bestellbuch im Speicher, ``sichern`` schreibt es."""

    def __init__(self, lauf: Lauf, q: Quellen, buch: dict, bezahlt: bool) -> None:
        self.lauf, self.q, self.buch, self.bezahlt = lauf, q, buch, bezahlt
        self._lokal_an: bool | None = None          # gefragt wird erst, wenn es darauf ankommt
        self._lokal_fehler = 0
        self._lokal_benutzt = False

    def sichern(self) -> None:
        """Schreibt das Buch und legt beim ersten Mal den Ordner an."""
        with _ablage():
            self.lauf.pfad(MEDIEN_ORDNER).mkdir(exist_ok=True)
        self.lauf.schreiben_json(BUCH_DATEI, self.buch)

    def fertig(self, m: _Motiv, art: str) -> dict | None:
        return _fertig(self.lauf, self.buch, m.schluessel, art)

    def fehlt(self, m: _Motiv) -> bool:
        """Laesst sich fuer dieses Motiv noch etwas tun? Ist der Clip da, braucht es sein Startbild nicht mehr."""
        if m.clip:
            if self.fertig(m, "clip") is not None:
                return False
            if self._offene(m, "clip"):
                return True
        if self.fertig(m, "bild") is None:
            return len(_versuche(self.buch, m.schluessel, "bild")) < VERSUCHE_MAX or bool(self._offene(m, "bild"))
        return m.clip and self.bezahlt and not _versuche(self.buch, m.schluessel, "clip")

    def verlorene(self, m: _Motiv) -> None:
        """Bestandenes, dessen Datei weg ist: Bezahltes wird noch einmal geholt, am PC Erzeugtes noch einmal erzeugt."""
        for eintrag in [e for art in VERSUCHE for e in _versuche(self.buch, m.schluessel, art)]:
            if eintrag["zustand"] == BESTANDEN and not self.lauf.pfad(eintrag["datei"]).is_file():
                if eintrag["weg"] == "bezahlt":
                    eintrag["zustand"] = BESTELLT
                else:
                    self.buch["bestellungen"].remove(eintrag)
                self.sichern()

    def hinweis(self, m: _Motiv, art: str, *saetze: str) -> None:
        self.buch["hinweise"].setdefault(m.schluessel, {}).setdefault(art, []).extend(saetze)

    def _offene(self, m: _Motiv, art: str) -> list[dict]:
        return [e for e in _versuche(self.buch, m.schluessel, art) if e["zustand"] == BESTELLT]

    def _fragen(self, fn: Callable[..., T], *angaben: Any) -> T | None:
        """Eine Frage nach aussen; scheitert sie, ist die Antwort ``None``. Fremder Text kommt nirgends hin."""
        try:
            return fn(*angaben)
        except Exception as fehler:  # noqa: BLE001
            self.lauf.protokoll("medienfehler", ausnahme=type(fehler).__name__)
            return None

    # -- eintragen und bestellen --

    def eintrag(self, m: _Motiv, art: str, weg: str, prompt: str = "", preis: float = 0) -> dict:
        """Ein neuer Versuch, noch nicht im Buch."""
        nummer = len(_versuche(self.buch, m.schluessel, art)) + 1
        endung = "jpg" if art == "bild" else "mp4"
        return {"motiv": m.schluessel, "art": art, "weg": weg, "zustand": BESTELLT, "preis": preis, "nummer": None,
                "zeit": self.q.jetzt().astimezone(UTC).isoformat(timespec="seconds"), "prompt": prompt,
                "modell": {"bild": BILD_MODELL, "clip": hf.MODELL}[art] if weg == "bezahlt" else "", "grund": "",
                "datei": f"{MEDIEN_ORDNER}/{m.schluessel}-{nummer}.{endung}"}

    def aufnehmen(self, eintrag: dict) -> None:
        self.buch["bestellungen"].append(eintrag)
        self.sichern()

    def _setzen(self, eintrag: dict, **felder: Any) -> None:
        eintrag.update(felder)
        self.sichern()
        self.lauf.protokoll("medium", **{feld: eintrag[feld] for feld in ("motiv", "weg", "zustand", "preis", "grund")},
                            medium=eintrag["art"])

    def _text(self, m: _Motiv, feld: str, stil: str) -> str:
        prompt = f"{_satzende(m.einschub[feld])} {stil}"
        vergeben = {e["prompt"] for e in self.buch["bestellungen"] if e["zustand"] != NICHT_BESTELLT}
        while prompt in vergeben:
            prompt += ZUSATZ
        return prompt

    def _bezahlen(self, m: _Motiv, art: str, prompt: str, preis_von: Callable[[], object],
                  bestellen: Callable[[], tuple[str | None, str | None]]) -> tuple[dict, str | None] | None:
        """Fragt den Preis und bestellt, wenn er in den Rest der Obergrenze passt. Eintrag und Adresse, wenn der Auftrag
        abging oder das offen ist, sonst ``None``. Der einzige Weg, auf dem Credits ausgegeben werden."""
        preis = self._fragen(preis_von)
        if not _preis_gilt(preis):
            self.hinweis(m, art, SATZ_PREIS)
            return None
        if not _summe(self.buch) + preis <= self.lauf.daten.credits:
            self.hinweis(m, art, SATZ_REST)
            return None
        eintrag = self.eintrag(m, art, "bezahlt", prompt, preis)
        self.aufnehmen(eintrag)             # erst ins Buch, dann abschicken
        nummer = url = None
        try:
            nummer, url = bestellen()
        except hf.HfUnklar:
            pass
        except hf.HfFehler:
            self._setzen(eintrag, zustand=NICHT_BESTELLT)
            self.hinweis(m, art, SATZ_NICHT_BESTELLT)
            return None
        except Exception as fehler:  # noqa: BLE001 - offen, ob der Auftrag ankam
            self.lauf.protokoll("medienfehler", ausnahme=type(fehler).__name__)
        self._setzen(eintrag, nummer=nummer)
        return eintrag, url

    # -- holen und pruefen --

    def _nachsehen(self, eintrag: dict) -> bytes | None:
        """Sieht einmal nach einer offenen Bestellung; ``None``, solange nichts da ist. Kostet nichts."""
        if eintrag["nummer"] is None:
            nummer = self._fragen(self.q.nummer_suchen, eintrag["prompt"], eintrag["zeit"], eintrag["modell"])
            if nummer is None or any(e["nummer"] == nummer for e in self.buch["bestellungen"]):
                return None
            self._setzen(eintrag, nummer=nummer)
        antwort = self._fragen(self.q.stand, eintrag["nummer"]) or {}
        if antwort.get("zustand") == "gescheitert":
            self._setzen(eintrag, zustand=GESCHEITERT)
        if antwort.get("zustand") != "fertig":
            return None
        return self._fragen(self.q.laden, antwort["url"])

    def warten(self, offen: list[tuple[_Motiv, dict]]) -> None:
        """Sieht nach offenen Bestellungen, bis sie da sind oder ihre Zeit um ist; einmal immer."""
        beginn = self.q.jetzt()

        def geduld(eintrag: dict) -> bool:
            ende = datetime.fromisoformat(eintrag["zeit"]) + timedelta(seconds=CLIP_WARTEN_S)
            if eintrag["art"] == "bild" or eintrag["nummer"] is None:
                ende = min(ende, beginn + timedelta(seconds=SUCHEN_S))
            return self.q.jetzt() < ende

        for _ in range(CLIP_WARTEN_S // TAKT_S):        # auch dann endlich, wenn die Uhr verstellt wird
            for m, eintrag in offen:
                roh = self._nachsehen(eintrag)
                if roh is not None:
                    self._pruefen(m, eintrag, roh)
            offen = [(m, eintrag) for m, eintrag in offen if eintrag["zustand"] == BESTELLT and geduld(eintrag)]
            if not offen:
                return
            self.q.schlafen(TAKT_S)

    def _urteil(self, m: _Motiv, eintrag: dict, roh: bytes) -> list[str]:
        """Legt das Medium ab und nennt seine Maengel."""
        ziel = self.lauf.pfad(eintrag["datei"])
        with _ablage():
            if eintrag["art"] == "clip":
                if len(roh) > CLIP_BYTES_MAX:
                    return ["Der Clip ist zu groß."]
                teil = ziel.with_name(f"{ziel.name}.teil")
                teil.write_bytes(roh)
                _bei_zugriff_wiederholen(lambda: os.replace(teil, ziel))
                with tempfile.TemporaryDirectory(prefix="clip-", ignore_cleanup_errors=True) as ordner:
                    return sichtpruefung.clip_maengel(ziel, Path(ordner), self.q.augen)
            if len(roh) > BILD_BYTES_MAX:
                return ["Das Bild ist zu groß."]
            mangel = sichtpruefung.bild_zurichten(roh, ziel)
            if mangel is not None:
                return [mangel]
            andere = [datei for e in self.buch["bestellungen"] if e["art"] == "bild" and e["zustand"] == BESTANDEN
                      and (datei := self.lauf.pfad(e["datei"])) != ziel and datei.is_file()]
            return sichtpruefung.bild_maengel(ziel, m.einschub["motiv"], andere, self.q.augen)

    def _pruefen(self, m: _Motiv, eintrag: dict, roh: bytes) -> None:
        """Faellt die Pruefung selbst aus, bleibt der Eintrag, wie er ist."""
        maengel = self._urteil(m, eintrag, roh)
        if eintrag not in self.buch["bestellungen"]:
            self.buch["bestellungen"].append(eintrag)       # am PC Erzeugtes steht erst mit seinem Urteil im Buch
        self._setzen(eintrag, zustand=DURCHGEFALLEN if maengel else BESTANDEN, grund=" ".join(maengel))

    # -- Bild und Clip --

    def bild(self, m: _Motiv) -> bool:
        """Das Bild zum Motiv, beim Clip sein Startbild; ``True``, wenn eines bestanden hat."""
        if self.fertig(m, "bild") is None and self._offene(m, "bild"):
            self.warten([(m, eintrag) for eintrag in self._offene(m, "bild")])
        while self.fertig(m, "bild") is None and len(_versuche(self.buch, m.schluessel, "bild")) < VERSUCHE_MAX:
            if not (self._bild_bezahlt(m) or self._bild_lokal(m)):
                break
        return self.fertig(m, "bild") is not None

    def _bild_bezahlt(self, m: _Motiv) -> bool:
        """``True``, wenn das ein Versuch war. Solange eine Bestellung des Motivs offen ist, wird keine zweite
        bezahlt."""
        if not self.bezahlt or self._offene(m, "bild"):
            return False
        prompt = self._text(m, "motiv", BILD_STIL)
        bestellung = self._bezahlen(m, "bild", prompt, lambda: self.q.bild_preis(prompt),
                                    lambda: self.q.bild_bestellen(prompt))
        if bestellung is None:
            return False
        eintrag, url = bestellung
        roh = None if url is None else self._fragen(self.q.laden, url)
        if roh is not None:
            self._pruefen(m, eintrag, roh)
        else:
            self.warten([(m, eintrag)])
        return True

    def _bild_lokal(self, m: _Motiv) -> bool:
        if self._lokal_an is None:
            self._lokal_an = bool(self._fragen(self.q.lokal_laeuft))
        if not self._lokal_an:
            self.hinweis(m, "bild", SATZ_PC_FEHLER if self._lokal_fehler else SATZ_PC_AUS)
            return False
        prompt = self._text(m, "motiv", BILD_STIL)
        self._lokal_benutzt = True          # vor dem Erzeugen: Auch danach ist der Speicher belegt, wenn es scheitert
        roh = self._fragen(self.q.lokal_bild, prompt, random.randrange(2 ** 31))
        if roh is None:
            self._lokal_fehler += 1
            self._lokal_an = self._lokal_fehler < LOKAL_FEHLER_MAX
            self.hinweis(m, "bild", SATZ_PC_FEHLER)
            return False
        self._lokal_fehler = 0
        self._pruefen(m, self.eintrag(m, "bild", "lokal", prompt), roh)
        return True

    def speicher_leeren(self) -> None:
        if self._lokal_benutzt:
            self._fragen(self.q.lokal_freigeben)

    def clip_bestellen(self, m: _Motiv) -> None:
        """Bestellt den Clip zum bestandenen Startbild, wenn es nicht schon geschehen ist; gewartet wird spaeter."""
        startbild = self.fertig(m, "bild")
        if not self.bezahlt or startbild is None or _versuche(self.buch, m.schluessel, "clip"):
            return
        prompt, bild = self._text(m, "bewegung", CLIP_STIL), self.lauf.pfad(startbild["datei"])
        self._bezahlen(m, "clip", prompt, lambda: self.q.clip_preis(prompt, bild),
                       lambda: (self.q.clip_bestellen(prompt, bild), None))

    def alles(self, motive: list[_Motiv]) -> None:
        """Clips samt Startbild zuerst, dann die Bilder nach Szene; auf die Clips wartet es am Ende."""
        clips = [m for m in motive if m.clip]
        try:
            for m in clips:
                if self.bild(m):
                    self.clip_bestellen(m)
            for m in motive:
                if not m.clip:
                    self.bild(m)
        finally:
            self.speicher_leeren()
        self.warten([(m, eintrag) for m in clips for eintrag in self._offene(m, "clip")])

    def muster(self, motive: list[_Motiv]) -> None:
        """Trockenlauf: gezeichnete Bilder und ein gezeichneter Clip, ungeprueft."""
        for i, m in enumerate(motive):
            for art in ("bild", "clip") if m.clip else ("bild",):
                if self.fertig(m, art) is not None:
                    continue
                eintrag = self.eintrag(m, art, "muster")
                ziel = self.lauf.pfad(eintrag["datei"])
                with _ablage():
                    if art == "bild":
                        ziel.write_bytes(self.q.muster_bild(i))
                    else:
                        self.q.muster_clip(ziel)
                self.aufnehmen(eintrag | {"zustand": BESTANDEN})


def beschaffen(lauf: Lauf, q: Quellen, *, mit_kosten: bool) -> None:
    """Beschafft, was offene Szenen noch brauchen. Bezahlt wird nur mit ``mit_kosten`` und einer Obergrenze ueber 0; nach
    frueher Bestelltem sieht es immer. Was nicht zu haben ist, nennt ``zusammenfassung``."""
    stand = lauf.stand()
    motive = [m for m in _motive(stand) if m.offen]
    if not motive:
        return
    b = _Beschaffung(lauf, q, _buch_lesen(lauf), mit_kosten and lauf.daten.credits > 0)
    for m in motive:
        b.verlorene(m)
    if stand.get("trocken"):
        b.sichern()
        b.muster(motive)
        return
    motive = [m for m in motive if b.fehlt(m)]
    if not motive:
        return
    for m in motive:
        b.buch["hinweise"].pop(m.schluessel, None)
    b.sichern()
    satz = sichtpruefung.bereit(q.augen)
    if satz is None:
        try:
            b.alles(motive)
        except PruefungFehlt as fehler:
            satz = str(fehler)
    if satz is not None:
        for m in motive:
            if b.fehlt(m):
                b.hinweis(m, "bild" if b.fertig(m, "bild") is None else "clip", satz)
    b.sichern()


# --- Auskunft ------------------------------------------------------------------------------------------------------


def _verwendet(lauf: Lauf, buch: dict, m: _Motiv) -> dict | None:
    """Was von diesem Motiv ins Video kommt: der Clip, sonst sein Bild, sonst nichts."""
    clip = _fertig(lauf, buch, m.schluessel, "clip") if m.clip else None
    return clip or _fertig(lauf, buch, m.schluessel, "bild")


def fertige(lauf: Lauf) -> dict[str, tuple[str, str]]:
    """Je Motiv Vorlage und Datei im Ordner des Laufs, wie ``mischung.mischen`` sie nimmt; nur Dateien, die da sind."""
    motive = _motive(lauf.stand())
    buch = _buch_lesen(lauf) if motive else {}
    return {m.schluessel: ("clipszene" if eintrag["art"] == "clip" else "bildszene", eintrag["datei"])
            for m in motive if (eintrag := _verwendet(lauf, buch, m)) is not None}


def _gruende(buch: dict, m: _Motiv, art: str) -> str:
    je_zustand = {BESTELLT: SATZ_OFFEN, GESCHEITERT: SATZ_GESCHEITERT, BESTANDEN: SATZ_WEG}
    saetze = [eintrag["grund"] or je_zustand.get(eintrag["zustand"], "")
              for eintrag in _versuche(buch, m.schluessel, art)]
    saetze += buch["hinweise"].get(m.schluessel, {}).get(art, [])
    return " ".join(dict.fromkeys(filter(None, saetze)))


def zusammenfassung(lauf: Lauf) -> dict:
    """Fuer den Bericht: ``bilder`` und ``clips`` je Weg, ``credits``, ``grenze`` und in ``entfallen`` je Einschub ohne
    sein Medium ein Satz mit Szene, Schlagwort und Grund."""
    buch = _buch_lesen(lauf)
    zahlen = {"bild": dict.fromkeys(WEGE, 0), "clip": dict.fromkeys(WEGE, 0)}
    entfallen = []
    for m in _motive(lauf.stand()):
        eintrag = _verwendet(lauf, buch, m)
        anfang = f"Szene {m.nr}, „{' '.join(m.einschub['schlagwort'].split())}“:"
        if eintrag is None:
            entfallen.append(f"{anfang} Der Einschub entfällt. {_gruende(buch, m, 'bild') or SATZ_NOCH_NICHT}")
            continue
        zahlen[eintrag["art"]][eintrag["weg"]] += 1
        if m.einschub["art"] == "clip" and eintrag["art"] == "bild":
            grund = _gruende(buch, m, "clip") or SATZ_NUR_BEZAHLT if m.clip else SATZ_ZU_VIELE
            entfallen.append(f"{anfang} Statt des Clips steht dort sein Startbild. {grund}")
    return {"bilder": zahlen["bild"], "clips": zahlen["clip"], "credits": _summe(buch), "grenze": lauf.daten.credits,
            "entfallen": entfallen}
