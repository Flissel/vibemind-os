"""Song-Reel in der Werkbank (02.01.2027): Schalter, Song-Daten und der Weg vom Auftrag zu Gliederung, Szenen und Ton.

Das Song-Reel ist eine Form des Kurzvideos und laeuft auf demselben Weg wie das Strich-Reel: ``eingabe.kurzvideo`` traegt
``{"form": "song", "song": <Auftragsdatei>, "pfad", "name", "marke"?}``. Gliederung und Szenen entstehen ohne Modell. Die
Szenen der Werkbank sind die Teile des Films (``songfilm.Plan.teile``, 2 bis 6); ihr Sprechtext ist der gesungene Text. Ihr
Bildplan nennt nur die Vorlage ``avatar``, weil die Datenbank einen Bildplan verlangt.

Die Song-Daten kommen vom Musik-Dienst (``MUSIK_STUDIO_URL``, ``video_claw/musik_studio``). Beim Anlegen der Szenen legt der
Arbeiter sie beim Auftrag ab (``werkbank_ablage.song_datei``): Alle Teile, jeder Neubau und der Ton des fertigen Videos
nehmen denselben Stand, auch wenn der Song inzwischen neu gemessen wurde. Ohne diese Datei wird neu geholt.

Gesprochen und bezahlt wird nichts, darum gibt es keine Tagesgrenze. Umgebung am PC: ``WERKBANK_SONG`` = "1" schaltet die
Form ein (Vorgabe aus), ``MARKETING_SONG_FIGUREN_ORDNER`` nennt den Ordner der Figuren (``songfiguren``)."""
from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable
from pathlib import Path

from spaces.marketing.video_claw import musik_studio
from spaces.marketing.workers import song_lesen, songfiguren, songfilm, werkbank_ablage
from spaces.marketing.workers.strichfilm import FilmFehler
from spaces.marketing.workers.werkbank_kurzform import (BILDART, KURZ_WORTE, STUFE, UEBERGABE_FELDER, Kurzform,
                                                        KurzformFehler)

LOG = logging.getLogger("werkbank_song")

FORM = "song"
AN_ENV = "WERKBANK_SONG"
SATZ_AUS = "Song-Reels sind an der Werkbank noch nicht eingeschaltet. Das Reel wartet."
SATZ_DIENST = "Der Musik-Dienst antwortet nicht. Das Reel wartet, bis er wieder läuft."
SATZ_UNBEKANNT = "Der Musik-Space kennt diesen Song nicht oder kann ihn nicht liefern."
SATZ_TEXT = "Der Song passt nicht mehr zu dieser Szene. Gib das Konzept neu in Auftrag."


class SongWartet(Exception):
    """Der Musik-Dienst ist gerade nicht erreichbar; spaeter noch einmal versuchen."""


def ist_song(kurzvideo) -> bool:
    return isinstance(kurzvideo, dict) and kurzvideo.get("form") == FORM


def an() -> bool:
    return os.environ.get(AN_ENV, "").strip() == "1"


def auftrag(kurzvideo: dict) -> dict:
    """Die gepruefte Auftragsdatei; KurzformFehler mit dem ersten Fund."""
    for feld in kurzvideo:
        if feld not in ("form", FORM, *UEBERGABE_FELDER):
            raise KurzformFehler(f'Unbekanntes Feld "{str(feld)[:30]}" im Song-Reel.')
    fehler = song_lesen.pruefen(kurzvideo.get(FORM))
    if fehler:
        raise KurzformFehler(fehler[0])
    return kurzvideo[FORM]


# --- Song-Daten ----------------------------------------------------------------------------------------------------

def song_holen(song_id: str) -> dict:
    """Die Song-Daten vom Musik-Dienst. SongWartet, wenn er nicht antwortet; KurzformFehler, wenn er den Song nicht hat."""
    daten = musik_studio.song_fuer_video(song_id)
    if daten.get("ok"):
        return daten
    LOG.warning("Song-Daten nicht geholt (%s)", "Dienst fehlt" if daten.get("unerreichbar") else "abgelehnt")
    if daten.get("unerreichbar"):
        raise SongWartet
    raise KurzformFehler(SATZ_UNBEKANNT)


def _ablegen(aid: str, daten: dict) -> None:
    ziel = werkbank_ablage.song_datei(aid)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    teil = ziel.with_suffix(".teil")
    teil.write_text(json.dumps(daten, ensure_ascii=False), encoding="utf-8")
    os.replace(teil, ziel)


def song_daten(aid: str, a: dict, holen: Callable[[str], dict]) -> dict:
    """Die abgelegten Song-Daten dieses Auftrags, sonst frisch geholte (die dann abgelegt werden)."""
    try:
        daten = json.loads(werkbank_ablage.song_datei(aid).read_text(encoding="utf-8"))
        if isinstance(daten, dict) and daten.get("id") == a["song"]:
            return daten
    except (OSError, ValueError):
        pass
    daten = holen(a["song"])
    _ablegen(aid, daten)
    return daten


# --- Gliederung und Szenen --------------------------------------------------------------------------------------------

def _szenen_satz(plan: songfilm.Plan, teil: songfilm.Teil) -> str:
    arten = [s.angabe["art"] for s in plan.szenen if s.ab < teil.bis and s.bis > teil.ab]
    return "Szenen: " + ", ".join(x for i, x in enumerate(arten) if i == 0 or arten[i - 1] != x)


def kurzform(aid: str, kurzvideo: dict, holen: Callable[[str], dict]) -> Kurzform:
    """Gliederung und Szenen; holt die Song-Daten frisch und legt sie ab. KurzformFehler, wenn Auftrag oder Song nicht
    taugen, SongWartet, wenn der Musik-Dienst nicht antwortet."""
    a = auftrag(kurzvideo)
    daten = holen(a["song"])
    try:
        plan = songfilm.planen(a, daten)
    except FilmFehler as e:
        raise KurzformFehler(e.grund) from None
    _ablegen(aid, daten)
    szenen, nr = [], 0
    for teil, text in zip(plan.teile, songfilm.sprechtexte(plan)):
        punkte = [_szenen_satz(plan, teil), f"Gesungen: {text}"]
        if teil is plan.teile[0]:
            punkte.insert(0, f"Kopfzeile: {a['titel']}")
        if teil is plan.teile[-1]:
            s = a["schluss"]
            punkte.append("Schlusskarte: " + " ".join(" ".join([s["gross"], *s.get("klein", [])]).split()))
        vorgabe = [{"nr": nr + k, "sagt": p, "bild": "avatar"} for k, p in enumerate(punkte, start=1)]
        nr += len(punkte)
        szenen.append({"kurz": " ".join(text.split()[:KURZ_WORTE]), "sprechtext": text,
                       "bild": {"schritte": [{"vorlage": "avatar", "ab_satz": 0}, {"vorlage": "avatar", "ab_satz": 1}]},
                       "vorgabe": vorgabe})
    gliederung = {"titel": a.get("thema") or a["titel"], "hook": plan.song.zeilen[0].text or a["titel"],
                  "stufen": [{"name": STUFE, "szenen": [{"kurz": s["kurz"], "bildart": BILDART} for s in szenen]}],
                  "fehlt": []}
    return Kurzform(gliederung=gliederung, szenen=szenen, fehlend=0)


# --- Film ---------------------------------------------------------------------------------------------------------------

def teil_bauen(a: dict, daten: dict, nr: int, sprechtext: str, ziel: Path, marke: str = "") -> songfilm.Ergebnis:
    """Teil `nr` (ab 1) des Reels. KurzformFehler, wenn der Text der Szene nicht zu den Song-Daten passt."""
    plan = songfilm.planen(a, daten)
    texte = songfilm.sprechtexte(plan)
    if not 1 <= nr <= len(texte) or sprechtext != texte[nr - 1]:
        raise KurzformFehler(SATZ_TEXT)
    return songfilm.rendern(songfilm.film_vorbereiten(plan, songfiguren.ordner_aus_umgebung(), marke), ziel, nr)


def ton_des_ganzen(werk: dict, ziel: Path, holen: Callable[[str], dict] = song_holen) -> Path | None:
    """Fuer das Zusammenfuegen: der Ton eines Song-Reels aus einem Guss als WAV `ziel`; None bei jeder anderen Form.
    FilmFehler mit einem Satz, wenn er sich nicht schreiben laesst."""
    eingabe = werk.get("eingabe")
    kurzvideo = eingabe.get("kurzvideo") if isinstance(eingabe, dict) else None
    if not ist_song(kurzvideo):
        return None
    try:
        a = auftrag(kurzvideo)
        plan = songfilm.planen(a, song_daten(str(werk["auftrag"]), a, holen))
    except KurzformFehler as e:
        raise FilmFehler(e.satz) from None
    except SongWartet:
        raise FilmFehler("Der Musik-Dienst antwortet nicht.") from None
    return songfilm.ton_schreiben(plan, ziel)
