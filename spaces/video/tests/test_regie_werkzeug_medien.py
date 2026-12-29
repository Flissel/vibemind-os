"""Bilder und Clips beschaffen: Obergrenze, Bestellbuch, Reihenfolge, zweiter Versuch und was der Bericht erfaehrt.

Kein Bilddienst, kein Netz, kein Modell, keine Bilderzeugung: ``Welt`` spielt alles, was nach aussen wirkt, und zaehlt
mit. Sie prueft bei jeder Bestellung, dass sie schon mit Preis im Bestellbuch steht. ``Stoerer`` stoert sie zufaellig.
"""
from __future__ import annotations

import functools
import hashlib
import http.client
import io
import json
import os
import random
import types
import urllib.request
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from spaces.marketing.claw import bild_comfy
from spaces.marketing.workers import higgsfield_cli as hf
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.werkzeuge import bericht, medien, sichtpruefung
from spaces.video.regie.werkzeuge.lauf import Lauf, LaufFehler
from spaces.video.regie.werkzeuge.medien import (BUCH_DATEI, Quellen, ausgegeben, beschaffen, fertige,
                                                 film_ausgegeben, kann_kosten, kopieren, startbild, zusammenfassung)
from spaces.video.regie.werkzeuge.mischung import motiv_schluessel
from spaces.video.regie.werkzeuge.sichtpruefung import Augen, PruefungFehlt
from spaces.video.tests.regie_werkzeug_hilfe import (bildlauf, einschub, lauf_anlegen, lauf_vorbereiten, szene_bild,
                                                      szene_text, umgebung_leeren)

BILD_PREIS, CLIP_PREIS = 2.0, 8.75
GLATT: tuple[BaseException | None, bool] = (None, True)
FOLGEN = 40                         # der Zufallsprobe


@functools.lru_cache(maxsize=None)
def bild_bytes(saat: int, breite: int = 1376, hoehe: int = 768) -> bytes:
    zufall = random.Random(saat)
    klein = Image.new("RGB", (9, 6))
    klein.putdata([tuple(zufall.randrange(256) for _ in range(3)) for _ in range(54)])
    strom = io.BytesIO()
    klein.resize((breite, hoehe), Image.Resampling.BICUBIC).save(strom, "JPEG")
    return strom.getvalue()


def fordern(bedingung: bool, was: str) -> None:
    """Statt ``assert`` in den Attrappen: ``medien`` faengt beim Bestellen jede ``Exception``, diese nicht."""
    if not bedingung:
        pytest.fail(was)


class Welt:
    """Alles ausserhalb des Laufs. ``bestellt`` haelt je Bestellung Art und Text, ``konto`` die angekommenen Auftraege.

    ``antworten``: was beim Bestellen der Reihe nach geschieht, je eine Ausnahme oder ``None`` und ob der Auftrag
    ankommt; danach laeuft alles glatt. ``urteile``: Motivwerte der Reihe nach."""

    def __init__(self, lauf: Lauf) -> None:
        self.lauf = lauf
        self.uhr = datetime(2026, 12, 23, 18, 0, tzinfo=UTC)
        self.preise: dict[str, Any] = {"bild": BILD_PREIS, "clip": CLIP_PREIS}
        self.antworten: list[tuple[BaseException | None, bool]] = []
        self.urteile: list[float] = []
        self.konto: list[dict] = []
        self.bestellt: list[tuple[str, str]] = []
        self.aufrufe: list[str] = []
        self.clip_zustand = "fertig"
        self.liste_sichtbar = True
        self.vorlauf = timedelta()                      # so weit geht unsere Uhr der des Bilddienstes vor
        self.kuerzen: list[int | None] = []             # so viele Bytes der naechsten Dateien kommen an; None: alle
        self.lokal_an = True
        self.lokal_fehler: list[BaseException] = []
        self.pruefung_fehlt: str | None = None
        self.clip_angaben = {"breite": 1920, "hoehe": 1080, "dauer_s": 5.0}
        self.clip_lesen: Callable[[Path], dict] = lambda _: dict(self.clip_angaben)
        self.bilder = 0

    def quellen(self) -> Quellen:
        return Quellen(
            augen=Augen(schrift=self._schrift, stellen=lambda bilder: [0] * len(bilder), motiv=self._motiv,
                        clip=lambda datei: self.clip_lesen(datei),
                        clipbild=lambda _, sekunde, ziel: ziel.write_bytes(bild_bytes(round(sekunde * 100)))),
            bild_preis=lambda _: self._preis("bild"), bild_bestellen=self._bild_bestellen,
            clip_preis=lambda *_: self._preis("clip"), clip_bestellen=self._clip_bestellen,
            nummer_suchen=self._suchen, stand=self._stand, laden=self._laden, lokal_laeuft=self._lokal_laeuft,
            lokal_bild=self._lokal_bild, lokal_freigeben=lambda: self.aufrufe.append("freigeben"),
            muster_bild=self._muster_bild, muster_clip=self._muster_clip, schlafen=self._schlafen,
            jetzt=lambda: self.uhr)

    def zahl(self, name: str) -> int:
        return self.aufrufe.count(name)

    def bezahltes(self) -> set[str]:
        return {"bild_preis", "clip_preis", "bild_bestellen", "clip_bestellen"} & set(self.aufrufe)

    def _neues_bild(self) -> bytes:
        self.bilder += 1
        return bild_bytes(1000 + self.bilder)

    def _schrift(self, bilder: list[Path]) -> list[str]:
        if self.pruefung_fehlt is not None:
            raise PruefungFehlt(self.pruefung_fehlt)
        return [""] * len(bilder)

    def _motiv(self, _: Path, motiv: str) -> float:
        if motiv.startswith("a soft grey"):         # die Probe von ``bereit``
            return 0.3
        return self.urteile.pop(0) if self.urteile else 0.3

    def _preis(self, art: str) -> float:
        self.aufrufe.append(f"{art}_preis")
        preis = self.preise[art]
        if isinstance(preis, Exception):
            raise preis
        return preis

    def _annehmen(self, art: str, prompt: str) -> dict:
        self.aufrufe.append(f"{art}_bestellen")
        eintrag = buch(self.lauf)[-1]
        fordern((eintrag["art"], eintrag["prompt"], eintrag["preis"]) == (art, prompt, self.preise[art])
                and (eintrag["zustand"], eintrag["nummer"]) == ("bestellt", None), "bestellt, aber nicht so im Buch")
        fordern(datetime.fromisoformat(eintrag["zeit"]) == self.uhr and "+00:00" in eintrag["zeit"], "falsche Zeit")
        self.bestellt.append((art, prompt))
        self.uhr += timedelta(seconds=2)
        auftrag = {"nummer": f"auftrag-{len(self.konto) + 1}", "prompt": prompt, "zeit": self.uhr - self.vorlauf, "art": art,
                   "modell": medien.BILD_MODELL if art == "bild" else hf.MODELL,
                   "bytes": self._neues_bild() if art == "bild" else b"clip"}
        fehler, angekommen = self.antworten.pop(0) if self.antworten else GLATT
        if angekommen:
            self.konto.append(auftrag)
        if fehler is not None:
            raise fehler
        return auftrag

    def _bild_bestellen(self, prompt: str) -> tuple[str | None, str | None]:
        nummer = self._annehmen("bild", prompt)["nummer"]
        return nummer, f"https://ablage.example/{nummer}"

    def _clip_bestellen(self, prompt: str, startbild: Path) -> str:
        fordern(startbild.is_file() and startbild.suffix == ".jpg", "Clip ohne Startbild")
        return self._annehmen("clip", prompt)["nummer"]

    def _suchen(self, prompt: str, seit_iso: str, modell: str) -> str | None:
        self.aufrufe.append("nummer_suchen")
        treffer = [a["nummer"] for a in self.konto if self.liste_sichtbar and a["prompt"] == prompt
                   and a["modell"] == modell and a["zeit"].isoformat()[:19] >= seit_iso[:19]]
        return treffer[0] if len(treffer) == 1 else None

    def _stand(self, nummer: str) -> dict:
        self.aufrufe.append("stand")
        art = next(auftrag["art"] for auftrag in self.konto if auftrag["nummer"] == nummer)
        zustand = self.clip_zustand if art == "clip" else "fertig"
        return {"zustand": zustand, "url": f"https://ablage.example/{nummer}" if zustand == "fertig" else None}

    def _laden(self, url: str, grenze: int) -> bytes:
        self.aufrufe.append("laden")
        auftrag = next(auftrag for auftrag in self.konto if url.endswith(f"/{auftrag['nummer']}"))
        fordern(grenze == {"bild": 40, "clip": 200}[auftrag["art"]] * 1024 ** 2, "falsche Grenze")
        return auftrag["bytes"][:self.kuerzen.pop(0) if self.kuerzen else None]

    def _lokal_laeuft(self) -> bool:
        self.aufrufe.append("lokal_laeuft")
        return self.lokal_an

    def _lokal_bild(self, prompt: str, _: int) -> bytes:
        self.aufrufe.append("lokal_bild")
        if self.lokal_fehler:
            raise self.lokal_fehler.pop(0)
        return self._neues_bild()

    def _muster_bild(self, nummer: int) -> bytes:
        self.aufrufe.append("muster_bild")
        return bild_bytes(nummer)

    def _muster_clip(self, ziel: Path) -> None:
        self.aufrufe.append("muster_clip")
        ziel.write_bytes(b"clip")

    def _schlafen(self, sekunden: float) -> None:
        self.aufrufe.append("schlafen")
        self.uhr += timedelta(seconds=sekunden)


def bild(name: str, **felder: Any) -> dict[str, Any]:
    return einschub(0, motiv=f"a quiet workshop with {name} on the table", schlagwort=f"Bild {name}") | felder


def clip(name: str, **felder: Any) -> dict[str, Any]:
    return einschub(0, "clip", motiv=f"hands sorting {name} in soft light", schlagwort=f"Clip {name}",
                    bewegung=f"the hands lift the {name}") | felder


def szenen_setzen(lauf: Lauf, *szenen: list[dict[str, Any]] | None) -> None:
    """Szene 1, 2, ... mit diesen Einschueben, noch nicht gebaut; ``None``: noch ohne Text."""
    zeilen = [{"nr": nr, "text": None if mischung is None else {"mischung": mischung}, "clip": None}
              for nr, mischung in enumerate(szenen, 1)]
    lauf.aendern(lambda stand: stand.update(szenen=zeilen))


@pytest.fixture
def neu(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., tuple[Lauf, Welt]]:
    """Ein Lauf mit Mischung und dieser Obergrenze samt seiner ``Welt``."""
    def anlegen(credits: int, *szenen: list[dict[str, Any]] | None) -> tuple[Lauf, Welt]:
        lauf = lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=credits)
        szenen_setzen(lauf, *szenen)
        return lauf, Welt(lauf)

    return anlegen


def buch(lauf: Lauf) -> list[dict]:
    return json.loads((lauf.ordner / BUCH_DATEI).read_text(encoding="utf-8"))["bestellungen"]


def zustaende(lauf: Lauf) -> list[tuple[str, str, str]]:
    return [(eintrag["art"], eintrag["weg"], eintrag["zustand"]) for eintrag in buch(lauf)]


def protokoll(lauf: Lauf) -> str:
    return (lauf.ordner / "protokoll.jsonl").read_text(encoding="utf-8")


def vorlagen(lauf: Lauf, *einschuebe: dict[str, Any]) -> list[str | None]:
    da = fertige(lauf)
    assert all((lauf.ordner / datei).is_file() for _, datei in da.values())
    return [da.get(motiv_schluessel(e), (None,))[0] for e in einschuebe]


# --- ohne Geld -----------------------------------------------------------------------------------


@pytest.mark.parametrize(("credits", "mit_kosten"), [(0, True), (0, False), (40, False)])
def test_ohne_erlaubnis_nie_eine_bezahlte_funktion(neu: Any, credits: int, mit_kosten: bool) -> None:
    lauf, welt = neu(credits, [clip("a"), bild("b")], [bild("c")])
    beschaffen(lauf, welt.quellen(), mit_kosten=mit_kosten)
    assert welt.bezahltes() == set()
    assert vorlagen(lauf, clip("a"), bild("b"), bild("c")) == ["bildszene"] * 3
    assert ausgegeben(lauf) == 0 and welt.zahl("freigeben") == 1
    bericht = zusammenfassung(lauf)
    assert bericht["bilder"] == {"bezahlt": 0, "lokal": 3, "muster": 0}
    assert len(bericht["entfallen"]) == 1 and "Szene 1, „Clip a“" in bericht["entfallen"][0]


def test_lokal_aus_ist_ein_satz_und_spaeter_geht_es(neu: Any) -> None:
    lauf, welt = neu(0, [bild("a")], [bild("b")])
    welt.lokal_an = False
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    assert fertige(lauf) == {} and lauf.stand()["halt"] is None
    assert zusammenfassung(lauf)["entfallen"] == [
        f"Szene {nr}, „Bild {name}“: Der Einschub entfällt. {medien.SATZ_PC_AUS}" for nr, name in ((1, "a"), (2, "b"))]
    assert welt.zahl("lokal_laeuft") == 1 and welt.zahl("freigeben") == 0
    welt.lokal_an = True
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    assert vorlagen(lauf, bild("a"), bild("b")) == ["bildszene"] * 2
    assert zusammenfassung(lauf)["entfallen"] == []


def test_lokaler_fehler_einmal_weiter_dann_schluss(neu: Any) -> None:
    lauf, welt = neu(0, [bild("a")], [bild("b")], [bild("c")], [bild("d")])
    welt.lokal_fehler = [bild_comfy.ComfyFehler("C:/geheim")]
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    assert vorlagen(lauf, bild("a"), bild("b"), bild("d")) == [None, "bildszene", "bildszene"]
    assert "geheim" not in json.dumps(zusammenfassung(lauf)) + protokoll(lauf)
    welt.aufrufe.clear()
    szenen_setzen(lauf, [bild("e")], [bild("f")], [bild("g")])
    welt.lokal_fehler = [OSError("weg"), bild_comfy.ComfyFehler("weg")]
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    assert welt.zahl("lokal_bild") == 2 and welt.zahl("freigeben") == 1 and fertige(lauf) == {}


def test_abbruch_beim_lokalen_erzeugen_gibt_den_speicher_frei(neu: Any) -> None:
    lauf, welt = neu(0, [bild("a")])
    welt.lokal_fehler = [KeyboardInterrupt()]
    with pytest.raises(KeyboardInterrupt):
        beschaffen(lauf, welt.quellen(), mit_kosten=False)
    assert welt.zahl("freigeben") == 1


@pytest.mark.parametrize("credits", [0, 40])
def test_kann_kosten_solange_noch_etwas_zu_bezahlen_ist(neu: Any, monkeypatch: pytest.MonkeyPatch,
                                                        credits: int) -> None:
    lauf, welt = neu(credits, [bild("a")], None)
    monkeypatch.setattr(Lauf, "schritt", lambda _: schritt)
    kann = functools.partial(kann_kosten, lauf)
    schritt = "szenen"
    assert kann() is (credits > 0)
    lauf.aendern(lambda stand: stand["befunde"].append({}))         # danach gibt der Pruefer nichts mehr zurueck
    assert kann() is (credits > 0)                                  # aber Szene 2 fehlt noch ihr Text
    szenen_setzen(lauf, [bild("a")], [bild("b")])
    schritt = "bauen"
    assert kann() is (credits > 0)
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert kann() is False
    lauf.aendern(lambda stand: stand["befunde"].clear())
    assert kann() is (credits > 0)
    for schritt in ("zusammenfuegen", "fertig"):
        assert kann() is False
    assert welt.zahl("bild_preis") == (2 if credits else 0)


def test_kann_nichts_kosten_wenn_die_obergrenze_erreicht_ist(neu: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf, welt = neu(4, [bild("a")], [bild("b")])
    monkeypatch.setattr(Lauf, "schritt", lambda _: "bauen")
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert ausgegeben(lauf) == 4 and kann_kosten(lauf) is False


# --- ein Film, mehrere Fassungen -----------------------------------------------------------------


def vertonung(stumm: Lauf, *szenen: list[dict[str, Any]]) -> Lauf:
    """Eine Vertonung, wie ``vertonen.anlegen`` sie hinterlaesst: Medien und Buch kopiert, alle Szenen ungebaut."""
    neu = Lauf.anlegen(replace(stumm.daten, stimme="setup"))
    kopieren(stumm, neu)
    neu.aendern(lambda stand: stand.update(vertont_von=stumm.kennung))
    szenen_setzen(neu, *szenen)
    return neu


def besorgen(welt: Welt, lauf: Lauf) -> None:
    welt.lauf = lauf
    beschaffen(lauf, welt.quellen(), mit_kosten=True)


def test_vertonungen_teilen_sich_die_obergrenze(neu: Any) -> None:
    stumm, welt = neu(40, [clip("a"), bild("b")], [clip("c")])
    welt.lokal_an = False
    szenen = [clip("a"), bild("b")], [clip("c")]
    eine, andere = vertonung(stumm, *szenen), vertonung(stumm, *szenen)
    besorgen(welt, eine)
    assert ausgegeben(eine) == 23.5 and len(welt.bestellt) == 5
    besorgen(welt, andere)                                      # dieselben Motive: uebernommen, nichts gekauft
    assert len(welt.bestellt) == 5 and vorlagen(andere, clip("a"), bild("b"), clip("c")) == [
        "clipszene", "bildszene", "clipszene"]
    szenen_setzen(andere, [clip("d"), bild("e")], [clip("f")])
    besorgen(welt, andere)                                      # neue Motive: nur der gemeinsame Rest von 16,5
    assert sum(welt.preise[art] for art, _ in welt.bestellt) == 38.25
    assert [film_ausgegeben(lauf) for lauf in (stumm, eine, andere)] == [38.25] * 3
    assert medien.SATZ_REST in " ".join(zusammenfassung(andere)["entfallen"])
    assert ausgegeben(stumm) == 0 and zusammenfassung(eine)["film"] == 38.25


def test_stummer_lauf_kauft_nach_einer_vertonung_nichts_doppelt(neu: Any) -> None:
    stumm, welt = neu(6, [bild("a")], [bild("b")])
    besorgen(welt, stumm)
    eine = vertonung(stumm, [bild("a")], [bild("c")])
    besorgen(welt, eine)
    assert (ausgegeben(stumm), ausgegeben(eine), film_ausgegeben(stumm)) == (4, 6, 6)      # Kopiertes zaehlt einmal
    szenen_setzen(stumm, [bild("c")], [bild("d")])
    welt.lokal_an = False
    besorgen(welt, stumm)
    assert len(welt.bestellt) == 3 and vorlagen(stumm, bild("c"), bild("d")) == ["bildszene", None]
    assert film_ausgegeben(eine) == film_ausgegeben(stumm) == 6


def test_offener_auftrag_im_geschwister_wird_uebernommen(neu: Any) -> None:
    stumm, welt = neu(40, [clip("a")])
    welt.lokal_an, welt.liste_sichtbar = False, False
    welt.antworten = [GLATT, (hf.HfUnklar("x"), True)]          # der Clip kam an, seine Nummer nicht zurueck
    eine, andere = vertonung(stumm, [clip("a")]), vertonung(stumm, [clip("a")])
    besorgen(welt, eine)
    besorgen(welt, andere)
    assert len(welt.bestellt) == 2 and film_ausgegeben(andere) == ausgegeben(andere) == 10.75
    assert vorlagen(andere, clip("a")) == ["bildszene"]
    welt.liste_sichtbar = True
    besorgen(welt, andere)
    assert vorlagen(andere, clip("a")) == ["clipszene"] and film_ausgegeben(eine) == 10.75
    welt.aufrufe.clear()
    besorgen(welt, eine)                                        # sein Eintrag ist derselbe Auftrag: Die Datei ist da
    assert vorlagen(eine, clip("a")) == ["clipszene"] and "laden" not in welt.aufrufe and len(buch(eine)) == 2
    assert film_ausgegeben(stumm) == 10.75


def test_uebernommenes_ueberschreibt_keine_eigene_datei(neu: Any) -> None:
    stumm, welt = neu(40, [bild("a")])
    eine, andere = vertonung(stumm, [bild("a")]), vertonung(stumm, [bild("a")])
    welt.urteile = [0.1, 0.1]                                   # beide Bilder vom PC taugen nichts
    beschaffen(eine, welt.quellen(), mit_kosten=False)
    assert vorlagen(eine, bild("a")) == [None]
    besorgen(welt, andere)
    besorgen(welt, eine)
    assert vorlagen(eine, bild("a")) == ["bildszene"]
    assert len({eintrag["datei"] for eintrag in buch(eine)}) == 3 and len(welt.bestellt) == 1


def test_versuche_zaehlen_fuer_den_ganzen_film(neu: Any) -> None:
    stumm, welt = neu(40, [bild("a")])
    eine, andere = vertonung(stumm, [bild("a")]), vertonung(stumm, [bild("a")])
    welt.lokal_an, welt.urteile = False, [0.1, 0.1]
    besorgen(welt, eine)
    besorgen(welt, andere)
    assert len(welt.bestellt) == 2 and vorlagen(andere, bild("a")) == [None] and film_ausgegeben(stumm) == 4


def buch_ohne_film(lauf: Lauf) -> None:
    """Ein Bestellbuch, wie es vor dem Feld ``film`` aussah."""
    pfad = lauf.ordner / BUCH_DATEI
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    daten.pop("film", None)
    pfad.write_text(json.dumps(daten), encoding="utf-8")


def verderben(lauf: Lauf, *namen: str) -> None:
    for name in namen:
        (lauf.ordner / name).write_text("{", encoding="utf-8")


def film_im_buch(lauf: Lauf) -> str | None:
    return json.loads((lauf.ordner / BUCH_DATEI).read_text(encoding="utf-8")).get("film")


def test_buch_nennt_seinen_film(neu: Any) -> None:
    stumm, welt = neu(40, [bild("a")])
    vorher = vertonung(stumm, [bild("a")])                      # noch ohne Buch
    besorgen(welt, stumm)
    besorgen(welt, vorher)
    nachher = vertonung(stumm, [bild("a")])
    buch_ohne_film(stumm)
    aus_altem = vertonung(stumm, [bild("a")])
    assert [film_im_buch(lauf) for lauf in (vorher, nachher, aus_altem)] == [stumm.kennung] * 3
    assert film_im_buch(stumm) is None                          # der stumme Lauf bleibt beim Vertonen unveraendert
    szenen_setzen(stumm, [bild("b")])
    besorgen(welt, stumm)
    assert film_im_buch(stumm) == stumm.kennung and film_ausgegeben(aus_altem) == 4


@pytest.mark.parametrize("ohne_film", [False, True])
def test_fassung_ohne_lesbaren_stand_zaehlt_mit(neu: Any, ohne_film: bool) -> None:
    """Das Buch nennt den Film; ein altes gehoert dazu, wenn der Auftrag passt, auch bei geaenderten Credits."""
    stumm, welt = neu(4, [bild("a")])
    eine, andere = vertonung(stumm, [bild("a")]), vertonung(stumm, [bild("a")], [bild("b")], [bild("c")])
    besorgen(welt, eine)
    verderben(eine, "stand.json")
    if ohne_film:
        buch_ohne_film(eine)
        pfad = eine.ordner / "lauf.json"
        pfad.write_text(json.dumps(json.loads(pfad.read_text(encoding="utf-8")) | {"credits": 90}), encoding="utf-8")
    else:
        verderben(eine, "lauf.json")
    besorgen(welt, andere)
    assert film_ausgegeben(andere) == 4 and len(welt.bestellt) == 2


def test_kaputter_fremder_lauf_sperrt_nichts(neu: Any) -> None:
    """Sein Buch nennt einen anderen Film: halb geloescht, kaputt oder von einer neueren Fassung des Programms."""
    lauf, welt = neu(4, [bild("a")])
    for schaden in ("geloescht", "kaputt", "neuer"):
        fremd, _ = neu(40, [bild("x")])
        besorgen(welt, fremd)
        if schaden == "geloescht":
            (fremd.ordner / "stand.json").unlink()
            (fremd.ordner / "lauf.json").unlink()
        else:
            verderben(fremd, "stand.json", "lauf.json")
        if schaden == "neuer":
            pfad = fremd.ordner / BUCH_DATEI
            pfad.write_text(json.dumps({"version": 9, "film": fremd.kennung, "posten": []}), encoding="utf-8")
    besorgen(welt, lauf)
    assert film_ausgegeben(lauf) == 2 and medien.sperrsatz(lauf) == ""


@pytest.mark.parametrize("kaputtes_buch", [False, True])
def test_unklarer_lauf_wird_mit_kennung_genannt(neu: Any, monkeypatch: pytest.MonkeyPatch, kaputtes_buch: bool) -> None:
    """Weder Buch noch Stand noch Auftrag sagen, wohin er gehoert: im Zweifel nichts bezahlen."""
    fremd, welt = neu(40, [bild("x")])
    besorgen(welt, fremd)
    buch_ohne_film(fremd)
    verderben(fremd, "stand.json", "lauf.json", *[BUCH_DATEI] * kaputtes_buch)
    lauf, welt = neu(4, [bild("a")])
    welt.lokal_an = False
    monkeypatch.setattr(Lauf, "schritt", lambda _: "bauen")
    besorgen(welt, lauf)
    satz = medien.sperrsatz(lauf)
    assert fremd.kennung in satz and "verschieb" in satz and "anderen Fassung" not in satz and "\\" not in satz
    assert welt.bezahltes() == set() and film_ausgegeben(lauf) is None and kann_kosten(lauf) is False
    assert medien.SATZ_GESPERRT in zusammenfassung(lauf)["entfallen"][0] and zusammenfassung(lauf)["sperre"] == satz


def test_kaputter_film_im_eigenen_buch_haelt(neu: Any) -> None:
    lauf, welt = neu(4, [bild("a")])
    besorgen(welt, lauf)
    pfad = lauf.ordner / BUCH_DATEI
    pfad.write_text(json.dumps(json.loads(pfad.read_text(encoding="utf-8")) | {"film": "../x"}), encoding="utf-8")
    with pytest.raises(LaufFehler, match="nicht lesbar"):
        besorgen(welt, lauf)


def test_zwei_versuche_teilen_sich_nie_eine_datei(neu: Any) -> None:
    """Uebernommen ist nur die offene Bestellung mit der Datei -2; das eigene Bild vom PC braucht einen anderen."""
    stumm, welt = neu(40, [bild("a")])
    eine, andere = vertonung(stumm, [bild("a")]), vertonung(stumm, [bild("a")])
    welt.lokal_an = welt.liste_sichtbar = False
    welt.antworten = [(hf.HfUnklar("x"), True)]
    besorgen(welt, eine)
    pfad = eine.ordner / BUCH_DATEI
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    (offen,) = daten["bestellungen"]
    vom_pc = offen | {"weg": "lokal", "preis": 0, "zustand": "durchgefallen", "zeit": "2026-12-23T17:00:00+00:00"}
    daten["bestellungen"] = [vom_pc, offen | {"datei": offen["datei"].replace("-1.jpg", "-2.jpg")}]
    pfad.write_text(json.dumps(daten), encoding="utf-8")
    welt.lokal_an = True
    besorgen(welt, andere)
    assert zustaende(andere) == [("bild", "bezahlt", "bestellt"), ("bild", "lokal", "bestanden")]
    assert len({eintrag["datei"] for eintrag in buch(andere)}) == 2
    gezeigt = (andere.ordner / buch(andere)[1]["datei"]).read_bytes()
    welt.liste_sichtbar = True
    besorgen(welt, andere)
    assert zustaende(andere)[0][2] == "bestanden"
    assert (andere.ordner / buch(andere)[1]["datei"]).read_bytes() == gezeigt


@pytest.mark.parametrize("fall", ["durchgefallen", "verloren"])
def test_kann_kosten_zaehlt_wie_das_beschaffen(neu: Any, monkeypatch: pytest.MonkeyPatch, fall: str) -> None:
    """Durchgefallene Bilder vom PC einer anderen Fassung und verlorene eigene sind keine Versuche mehr."""
    stumm, welt = neu(40, [bild("a")])
    andere = vertonung(stumm, [bild("a")])
    welt.urteile = [0.1, 0.1] if fall == "durchgefallen" else [0.1]
    beschaffen(stumm, welt.quellen(), mit_kosten=False)
    if fall == "verloren":
        andere = vertonung(stumm, [bild("a")])
        for lauf in (stumm, andere):
            for datei in lauf.ordner.glob("medien/*.jpg"):
                datei.unlink()
    andere.aendern(lambda stand: stand["befunde"].append({}))
    monkeypatch.setattr(Lauf, "schritt", lambda _: "bauen")
    assert kann_kosten(andere) is True
    besorgen(welt, andere)
    assert len(welt.bestellt) == 1 and kann_kosten(andere) is False


@pytest.mark.parametrize("kaputt", [["medien/bestellbuch.json"], ["medien/bestellbuch.json", "stand.json"]])
def test_unlesbare_fassung_heisst_nichts_bezahlen(neu: Any, monkeypatch: pytest.MonkeyPatch,
                                                  kaputt: list[str]) -> None:
    stumm, welt = neu(40, [bild("a")])
    eine, andere = vertonung(stumm, [bild("a")]), vertonung(stumm, [bild("b")])
    besorgen(welt, eine)
    verderben(eine, *kaputt)
    welt.aufrufe.clear()
    welt.lokal_an = False
    monkeypatch.setattr(Lauf, "schritt", lambda _: "bauen")
    assert film_ausgegeben(andere) is None and kann_kosten(andere) is False
    besorgen(welt, andere)
    assert welt.bezahltes() == set() and zusammenfassung(andere)["film"] is None
    satz, (grund,) = medien.sperrsatz(andere), zusammenfassung(andere)["entfallen"]
    assert satz == medien.SATZ_FASSUNG.format(kennung=eine.kennung) and "Sicherung" in satz and "\\" not in satz
    assert "beiseite" in satz and "zählen dann nicht mehr mit" in satz
    assert medien.SATZ_GESPERRT in grund and satz not in grund


def test_fremde_laeufe_zaehlen_nicht(neu: Any) -> None:
    """Ein anderer Film mit Ausgaben, einer mit kaputtem Buch, ein Ordner ohne Lauf."""
    teuer, welt = neu(4, [bild("x")], [bild("y")])
    besorgen(welt, teuer)
    fremd, _ = neu(4, [bild("x")])
    (fremd.ordner / "medien").mkdir()
    (fremd.ordner / BUCH_DATEI).write_text("{", encoding="utf-8")
    (teuer.ordner.parent / "notizen").mkdir()
    lauf, _ = neu(4, [bild("a")])
    besorgen(welt, lauf)
    assert film_ausgegeben(lauf) == 2 and len(welt.bestellt) == 3


def test_kann_nichts_kosten_was_eine_fassung_schon_hat(neu: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    stumm, welt = neu(40, [bild("a")])
    eine, andere = vertonung(stumm, [bild("a")]), vertonung(stumm, [bild("a")])
    for lauf in (eine, andere):
        lauf.aendern(lambda stand: stand["befunde"].append({}))
    monkeypatch.setattr(Lauf, "schritt", lambda _: "bauen")
    assert kann_kosten(andere) is True
    besorgen(welt, eine)
    assert kann_kosten(andere) is False


# --- dasselbe Motiv, andere Bewegung oder Art ----------------------------------------------------


def als_bild(e: dict[str, Any]) -> dict[str, Any]:
    return {feld: wert for feld, wert in e.items() if feld != "bewegung"} | {"art": "bild"}


def altes_buch(lauf: Lauf, *clips: dict[str, Any]) -> None:
    """Frueher stand das Startbild unter dem Schluessel seines Clips, auch im Dateinamen."""
    pfad = lauf.ordner / BUCH_DATEI
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    for e in clips:
        for eintrag in daten["bestellungen"]:
            if eintrag["art"] == "bild" and eintrag["prompt"].startswith(e["motiv"]):
                name = f"medien/{motiv_schluessel(e)}-{eintrag['datei'].rsplit('-', 1)[1]}"
                (lauf.ordner / eintrag["datei"]).rename(lauf.ordner / name)
                eintrag.update(motiv=motiv_schluessel(e), datei=name)
    pfad.write_text(json.dumps(daten), encoding="utf-8")


@pytest.mark.parametrize("alt", [False, True])
@pytest.mark.parametrize(("vorher", "nachher", "bestellt"), [
    (clip("a"), clip("a", bewegung="the hands put it down"), ["bild", "clip", "clip"]),
    (clip("a"), als_bild(clip("a")), ["bild", "clip"]), (als_bild(clip("a")), clip("a"), ["bild", "clip"])],
    ids=["bewegung", "clip-zu-bild", "bild-zu-clip"])
def test_das_bild_zum_motiv_wird_nur_einmal_bezahlt(neu: Any, monkeypatch: pytest.MonkeyPatch, vorher: dict,
                                                    nachher: dict, bestellt: list[str], alt: bool) -> None:
    lauf, welt = neu(40, [vorher], [bild("b")])
    welt.lokal_an = False
    besorgen(welt, lauf)
    if alt and vorher["art"] == "clip":
        altes_buch(lauf, vorher)
    andere = vertonung(lauf, [nachher], [bild("b")])
    for fassung in (lauf, andere):                              # dieselbe Fassung und eine zweite des Films
        szenen_setzen(fassung, [nachher], [bild("b")])
        fassung.aendern(lambda stand: stand["befunde"].append({}))
        with monkeypatch.context() as flick:
            flick.setattr(Lauf, "schritt", lambda _: "bauen")
            assert kann_kosten(fassung) is (fassung is lauf and nachher["art"] == "clip")
        besorgen(welt, fassung)
        assert vorlagen(fassung, nachher) == [f"{nachher['art']}szene"]
    assert sorted(art for art, _ in welt.bestellt) == sorted([*bestellt, "bild"])
    assert startbild(lauf, motiv_schluessel(nachher)) is not None
    dateien = [eintrag["datei"] for eintrag in buch(andere)]
    assert len(set(dateien)) == len(dateien)


def test_versuche_zaehlen_fuer_das_motiv(neu: Any) -> None:
    lauf, welt = neu(40, [clip("a")])
    welt.lokal_an, welt.urteile = False, [0.1, 0.1]
    besorgen(welt, lauf)
    for e in (clip("a", bewegung="the hands put it down"), als_bild(clip("a"))):
        szenen_setzen(lauf, [e])
        besorgen(welt, lauf)
        assert len(welt.bestellt) == 2 and vorlagen(lauf, e) == [None]
        assert "Motiv" in zusammenfassung(lauf)["entfallen"][0]


def test_dasselbe_motiv_als_clip_und_als_bild(neu: Any) -> None:
    """Die Regeln verbieten das; kommt es doch vor, ist es ein Bild und keine Wiederholung seiner selbst."""
    lauf, welt = neu(40, [clip("a")], [als_bild(clip("a"))])
    welt.liste_sichtbar = welt.lokal_an = False
    welt.antworten = [(hf.HfUnklar("x"), True)]
    besorgen(welt, lauf)
    gebaut(lauf)
    welt.liste_sichtbar = True
    welt.aufrufe.clear()
    besorgen(welt, lauf)
    assert welt.zahl("laden") == 1 and vorlagen(lauf, clip("a"), als_bild(clip("a"))) == ["bildszene"] * 2


# --- Bestellbuch ---------------------------------------------------------------------------------


@pytest.mark.parametrize("art", ["bild", "clip"])
@pytest.mark.parametrize("angekommen", [True, False])
def test_absturz_beim_bestellen_bestellt_nie_zweimal(neu: Any, art: str, angekommen: bool) -> None:
    e = clip("a") if art == "clip" else bild("a")
    lauf, welt = neu(40, [e])
    welt.lokal_an = False
    welt.antworten = [*([GLATT] if art == "clip" else []), (KeyboardInterrupt(), angekommen)]
    with pytest.raises(KeyboardInterrupt):
        beschaffen(lauf, welt.quellen(), mit_kosten=True)
    bis_dahin, geld = list(welt.bestellt), ausgegeben(lauf)
    assert geld == (BILD_PREIS if art == "bild" else BILD_PREIS + CLIP_PREIS)
    for runde in range(2):
        welt.aufrufe.clear()
        beschaffen(lauf, welt.quellen(), mit_kosten=True)
        assert welt.bestellt == bis_dahin and ausgegeben(lauf) == geld
        assert (welt.zahl("nummer_suchen") > 0) is (runde == 0 or not angekommen)
    if angekommen:
        assert vorlagen(lauf, e) == ["bildszene" if art == "bild" else "clipszene"]
    else:
        assert vorlagen(lauf, e) == [None if art == "bild" else "bildszene"]


def test_unklar_wird_gesucht_und_gefunden(neu: Any) -> None:
    lauf, welt = neu(40, [clip("a")])
    welt.antworten = [(hf.HfUnklar("x"), True), (hf.HfUnklar("x"), True)]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert vorlagen(lauf, clip("a")) == ["clipszene"] and len(welt.bestellt) == 2
    assert [eintrag["nummer"] for eintrag in buch(lauf)] == ["auftrag-1", "auftrag-2"]


def test_gesucht_wird_auch_wenn_unsere_uhr_vorgeht(neu: Any) -> None:
    lauf, welt = neu(40, [bild("a")])
    welt.lokal_an, welt.vorlauf = False, timedelta(seconds=55)
    welt.antworten = [(hf.HfUnklar("x"), True)]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert vorlagen(lauf, bild("a")) == ["bildszene"] and buch(lauf)[0]["nummer"] == "auftrag-1"


def test_unklar_ohne_treffer_zaehlt_bleibt_offen_und_kommt_spaeter(neu: Any) -> None:
    lauf, welt = neu(40, [bild("a")])
    welt.lokal_an = welt.liste_sichtbar = False
    welt.antworten = [(hf.HfUnklar("x"), True)]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert zustaende(lauf) == [("bild", "bezahlt", "bestellt")] and ausgegeben(lauf) == BILD_PREIS
    assert medien.SATZ_OFFEN in zusammenfassung(lauf)["entfallen"][0]
    welt.liste_sichtbar = True
    beschaffen(lauf, welt.quellen(), mit_kosten=False)                  # Nachsehen kostet nichts
    assert vorlagen(lauf, bild("a")) == ["bildszene"] and len(welt.bestellt) == 1


def test_unklar_ohne_treffer_nimmt_ein_lokales_bild(neu: Any) -> None:
    lauf, welt = neu(40, [bild("a")])
    welt.antworten = [(hf.HfUnklar("x"), False)]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert zustaende(lauf) == [("bild", "bezahlt", "bestellt"), ("bild", "lokal", "bestanden")]
    assert vorlagen(lauf, bild("a")) == ["bildszene"] and ausgegeben(lauf) == BILD_PREIS


def test_fremder_fehler_beim_bestellen_gilt_als_unklar(neu: Any) -> None:
    lauf, welt = neu(40, [bild("a")])
    welt.antworten = [(RuntimeError("C:/geheim"), False)]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert zustaende(lauf)[0] == ("bild", "bezahlt", "bestellt") and len(welt.bestellt) == 1
    assert "RuntimeError" in protokoll(lauf) and "geheim" not in protokoll(lauf)


def test_sicher_nicht_bestellt_zaehlt_nicht_und_geht_lokal_weiter(neu: Any) -> None:
    lauf, welt = neu(40, [clip("a")])
    welt.antworten = [(hf.HfFehler("x"), False), (hf.HfFehler("x"), False)]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert zustaende(lauf) == [("bild", "bezahlt", "nicht_bestellt"), ("bild", "lokal", "bestanden"),
                               ("clip", "bezahlt", "nicht_bestellt")]
    assert ausgegeben(lauf) == 0 and vorlagen(lauf, clip("a")) == ["bildszene"]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)                   # der Clip darf es noch einmal versuchen
    assert vorlagen(lauf, clip("a")) == ["clipszene"] and ausgegeben(lauf) == CLIP_PREIS


def test_eine_nummer_gehoert_nur_zu_einer_bestellung(neu: Any) -> None:
    """Zwei Clips mit derselben Bewegung: Ihre Auftragstexte unterscheiden sich, und keine Nummer gilt zweimal."""
    a, b = (clip(name, bewegung="the hands move slowly") for name in "ab")
    lauf, welt = neu(40, [a], [b])
    welt.antworten = [GLATT, GLATT, GLATT, (hf.HfUnklar("x"), False)]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    texte = [text for art, text in welt.bestellt if art == "clip"]
    assert len(set(texte)) == 2 and all(text.startswith("the hands move slowly") for text in texte)
    assert vorlagen(lauf, a, b) == ["clipszene", "bildszene"]
    quellen = welt.quellen()
    quellen.nummer_suchen = lambda *_: "auftrag-2"                      # gehoert schon dem ersten Clip
    beschaffen(lauf, quellen, mit_kosten=True)
    assert buch(lauf)[-1]["nummer"] is None


def test_geloeschtes_bezahltes_medium_kommt_ohne_bestellung_wieder(neu: Any) -> None:
    lauf, welt = neu(40, [clip("a")], [bild("b")])
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    for datei in [*lauf.ordner.glob("medien/*.jpg"), *lauf.ordner.glob("medien/*.mp4")]:
        datei.unlink()
    assert fertige(lauf) == {} and medien.SATZ_WEG in zusammenfassung(lauf)["entfallen"][0]
    vorher = list(welt.bestellt)
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert vorlagen(lauf, clip("a"), bild("b")) == ["clipszene", "bildszene"] and welt.bestellt == vorher


@pytest.mark.parametrize("lokal_an", [True, False])
def test_verlorenes_bezahltes_bild_wird_nie_nachgekauft(neu: Any, lokal_an: bool) -> None:
    """Die Datei ist weg, und der Bilddienst kennt den alten Auftrag nur noch als abgelaufen."""
    lauf, welt = neu(40, [bild("a")])
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    next(lauf.ordner.glob("medien/*.jpg")).unlink()
    quellen, welt.lokal_an = welt.quellen(), lokal_an
    quellen.stand = lambda _: {"zustand": "gescheitert", "url": None}
    for _ in range(2):
        beschaffen(lauf, quellen, mit_kosten=True)
    assert len(welt.bestellt) == 1 and ausgegeben(lauf) == BILD_PREIS
    assert vorlagen(lauf, bild("a")) == ["bildszene" if lokal_an else None]
    if not lokal_an:
        assert medien.SATZ_WEG in zusammenfassung(lauf)["entfallen"][0]


def test_clip_ohne_sein_startbild_braucht_kein_neues(neu: Any) -> None:
    """Der Clip ist da, sein Startbild geloescht und nicht mehr zu holen: Dafuer wird nichts mehr bezahlt."""
    lauf, welt = neu(40, [clip("a")])
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    for datei in lauf.ordner.glob("medien/*.jpg"):
        datei.unlink()
    quellen, vorher = welt.quellen(), list(welt.bestellt)
    quellen.stand = lambda _: {"zustand": "gescheitert", "url": None}
    beschaffen(lauf, quellen, mit_kosten=True)
    assert welt.bestellt == vorher and vorlagen(lauf, clip("a")) == ["clipszene"]


def test_offener_clip_wird_auch_ohne_startbild_gesucht(neu: Any) -> None:
    lauf, welt = neu(40, [clip("a")])
    welt.clip_zustand = "laeuft"
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    stand_buch = json.loads((lauf.ordner / BUCH_DATEI).read_text(encoding="utf-8"))
    erstes = stand_buch["bestellungen"][0]
    erstes.update(zustand="durchgefallen", grund="Im Bild steht Schrift.")
    stand_buch["bestellungen"].append(erstes | {"nummer": None, "prompt": "x"})         # beide Versuche verbraucht
    lauf.schreiben_json(BUCH_DATEI, stand_buch)
    welt.clip_zustand = "fertig"
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert vorlagen(lauf, clip("a")) == ["clipszene"] and len(welt.bestellt) == 2


@pytest.mark.parametrize("inhalt", [b"", b"\x00" * 5000], ids=["leer", "nullen"])
def test_beschaedigte_dateien_gelten_als_verloren(neu: Any, inhalt: bytes) -> None:
    lauf, welt = neu(40, [clip("a")], [bild("b")])
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    vorher = list(welt.bestellt)
    for datei in [*lauf.ordner.glob("medien/*.jpg"), *lauf.ordner.glob("medien/*.mp4")]:
        datei.write_bytes(inhalt)
    assert fertige(lauf) == {} and medien.SATZ_WEG in zusammenfassung(lauf)["entfallen"][0]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert vorlagen(lauf, clip("a"), bild("b")) == ["clipszene", "bildszene"] and welt.bestellt == vorher
    assert all(datei.read_bytes() != inhalt for datei in lauf.ordner.glob("medien/*.jpg"))


def test_beschaedigte_dateien_vom_pc_halten_den_lauf_nicht_an(neu: Any) -> None:
    lauf, welt = neu(0, [bild("a")], [bild("b")])
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    erste = lauf.ordner / fertige(lauf)[motiv_schluessel(bild("a"))][1]
    erste.write_bytes(erste.read_bytes()[:3000])
    szenen_setzen(lauf, [bild("a")], [bild("b")], [bild("c")])
    lauf.aendern(lambda stand: stand["szenen"][0].update(clip={"datei": "x"}))      # gebaut: nur noch Vergleichsbild
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    assert vorlagen(lauf, bild("a"), bild("b"), bild("c")) == [None, "bildszene", "bildszene"]
    szenen_setzen(lauf, [bild("a")])
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    assert vorlagen(lauf, bild("a")) == ["bildszene"] and len(buch(lauf)) == 3


@pytest.mark.parametrize("art", ["bild", "clip"])
def test_laesst_sich_nichts_ablegen_sagt_der_satz_was_zu_tun_ist(neu: Any, monkeypatch: pytest.MonkeyPatch,
                                                                 art: str) -> None:
    lauf, welt = neu(40, [clip("a") if art == "clip" else bild("a")])

    def voll(*_: Any) -> None:
        raise OSError("C:/geheim")

    monkeypatch.setattr(sichtpruefung, "datei_ablegen", voll)
    with pytest.raises(LaufFehler, match="Platz") as fehler:
        besorgen(welt, lauf)
    assert "geheim" not in str(fehler.value)


@pytest.mark.parametrize("art", ["bild", "clip"])
def test_datei_verschwindet_gleich_nach_der_pruefung(neu: Any, monkeypatch: pytest.MonkeyPatch, art: str) -> None:
    """Bezahlt und bestanden, aber nicht mehr da: Es wird neu geladen, nicht neu bestellt."""
    e = clip("a") if art == "clip" else bild("a")
    lauf, welt = neu(40, [e])
    welt.lokal_an = False
    schreiben = Lauf.protokoll

    def protokoll_und_weg(selbst: Lauf, was: str, **felder: Any) -> None:
        schreiben(selbst, was, **felder)
        for datei in selbst.ordner.glob("medien/*.jpg"):
            datei.unlink()

    with monkeypatch.context() as gestoert:
        gestoert.setattr(Lauf, "protokoll", protokoll_und_weg)
        beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert [was for was, _ in welt.bestellt] == ["bild"]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert vorlagen(lauf, e) == [f"{art}szene"]
    assert [was for was, _ in welt.bestellt] == (["bild"] if art == "bild" else ["bild", "clip"])


def test_geloeschtes_lokales_bild_wird_neu_erzeugt(neu: Any) -> None:
    lauf, welt = neu(0, [bild("a")])
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    for datei in lauf.ordner.glob("medien/*.jpg"):
        datei.unlink()
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    assert vorlagen(lauf, bild("a")) == ["bildszene"] and len(buch(lauf)) == 1


@pytest.mark.parametrize("inhalt", ["", "kein json", "[]", "{}", '{"version": 1, "bestellungen": {}}',
                                    '{"version": 1, "bestellungen": [{}], "hinweise": {}}', None])
def test_kaputtes_bestellbuch_ist_ein_fehler(neu: Any, inhalt: str | None) -> None:
    lauf, welt = neu(40, [bild("a")])
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    datei = lauf.ordner / BUCH_DATEI
    if inhalt is None:                                                  # ein Preis, der keiner ist
        inhalt = datei.read_text(encoding="utf-8").replace('"preis": 2.0', '"preis": -2.0')
    datei.write_text(inhalt, encoding="utf-8")
    welt.aufrufe.clear()
    for ruf in (lambda: beschaffen(lauf, welt.quellen(), mit_kosten=True), lambda: ausgegeben(lauf),
                lambda: fertige(lauf), lambda: zusammenfassung(lauf)):
        with pytest.raises(LaufFehler) as fehler:
            ruf()
        assert "Bestellbuch" in str(fehler.value) and "Sicherung" in str(fehler.value)      # auch bei kaputtem JSON
    assert welt.aufrufe == [] and datei.read_text(encoding="utf-8") == inhalt


@pytest.mark.parametrize("feld", ["motiv", "art", "weg", "zustand", "preis", "nummer", "zeit", "prompt", "modell",
                                  "grund", "datei", "ladeversuche", "pruefsumme"])
def test_kaputtes_feld_endet_nie_als_anderer_fehler(neu: Any, feld: str) -> None:
    lauf, welt = neu(40, [bild("a")])
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    gut = json.loads((lauf.ordner / BUCH_DATEI).read_text(encoding="utf-8"))
    for wert in ([], {}, [[]], True, 10 ** 400, -1, 0, 0.5, None, "", "x", "../x", "\0", "medien/../x.jpg", "2026-12-23",
                 "0001-01-01T00:00:00+00:00", "9999-12-31T23:59:59+00:00", "0001-01-01T00:00:00+23:00"):
        kaputt = json.loads(json.dumps(gut))
        kaputt["bestellungen"][0][feld] = wert
        lauf.schreiben_json(BUCH_DATEI, kaputt)
        welt.aufrufe.clear()
        try:
            ausgegeben(lauf)
        except LaufFehler:
            with pytest.raises(LaufFehler):
                beschaffen(lauf, welt.quellen(), mit_kosten=True)
            assert welt.aufrufe == []
        else:
            assert set(fertige(lauf)) <= {motiv_schluessel(bild("a"))}
            assert zusammenfassung(lauf)["grenze"] == 40
            beschaffen(lauf, welt.quellen(), mit_kosten=False)
    del gut["bestellungen"][0][feld]
    lauf.schreiben_json(BUCH_DATEI, gut)
    with pytest.raises(LaufFehler):
        ausgegeben(lauf)


@pytest.mark.parametrize(("feld", "wert"), [
    ("art", []), ("weg", {}), ("zustand", []), ("preis", 10 ** 400), ("preis", 0), ("ladeversuche", -1),
    ("ladeversuche", True), ("datei", "../x.jpg"), ("zeit", "0001-01-01T00:00:00+00:00")],
    ids=["art", "weg", "zustand", "riesig", "umsonst", "negativ", "wahr", "hinaus", "jahr-eins"])
def test_solche_werte_gelten_nicht(neu: Any, feld: str, wert: Any) -> None:
    lauf, welt = neu(40, [bild("a")])
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    daten = json.loads((lauf.ordner / BUCH_DATEI).read_text(encoding="utf-8"))
    daten["bestellungen"][0][feld] = wert
    lauf.schreiben_json(BUCH_DATEI, daten)
    with pytest.raises(LaufFehler, match="Bestellbuch"):
        ausgegeben(lauf)


@pytest.mark.parametrize("hinweise", [[], {"x": []}, {"x": {"bild": "Satz"}}, {"x": {"bild": [1]}}, {"x": {"y": []}}])
def test_kaputte_hinweise_sind_ein_fehler(neu: Any, hinweise: Any) -> None:
    lauf, _ = neu(40, [bild("a")])
    (lauf.ordner / "medien").mkdir()
    lauf.schreiben_json(BUCH_DATEI, {"version": 1, "bestellungen": [], "hinweise": hinweise})
    with pytest.raises(LaufFehler, match="Bestellbuch"):
        zusammenfassung(lauf)


# --- spaet Geliefertes ---------------------------------------------------------------------------


def gebaut(lauf: Lauf) -> None:
    lauf.aendern(lambda stand: [zeile.update(clip={"datei": "x"}) for zeile in stand["szenen"]])


def test_offener_clip_einer_gebauten_szene_wird_abgeholt(neu: Any) -> None:
    lauf, welt = neu(40, [clip("a")])
    welt.clip_zustand = "laeuft"
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    gebaut(lauf)
    welt.aufrufe.clear()
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert welt.aufrufe == ["stand"]                                    # einmal, ohne Warten
    welt.clip_zustand = "fertig"
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    assert vorlagen(lauf, clip("a")) == ["clipszene"] and len(welt.bestellt) == 2
    welt.aufrufe.clear()
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert welt.aufrufe == []


def test_bezahltes_bild_kommt_auch_nach_einem_lokalen(neu: Any) -> None:
    lauf, welt = neu(40, [bild("a")])
    welt.liste_sichtbar = False
    welt.antworten = [(hf.HfUnklar("x"), True)]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert zustaende(lauf) == [("bild", "bezahlt", "bestellt"), ("bild", "lokal", "bestanden")]
    welt.liste_sichtbar = True
    welt.konto[0]["bytes"] = bild_bytes(1000 + welt.bilder)             # gleicht dem lokalen: Nur eines wird gebraucht
    welt.aufrufe.clear()
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert welt.aufrufe == ["nummer_suchen", "stand", "laden"]
    assert zustaende(lauf) == [("bild", "bezahlt", "bestanden"), ("bild", "lokal", "bestanden")]
    assert zusammenfassung(lauf)["bilder"] == {"bezahlt": 1, "lokal": 0, "muster": 0}


def test_abholen_haelt_den_lauf_nicht_auf(neu: Any) -> None:
    """Haengt der Bilddienst, ist nach kurzer Zeit Schluss; faellt die Pruefung aus, bleibt alles offen."""
    lauf, welt = neu(100, [bild("a")], [bild("b")], [bild("c")])
    welt.lokal_an = welt.liste_sichtbar = False
    welt.antworten = [(hf.HfUnklar("x"), True)] * 3
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    gebaut(lauf)
    welt.liste_sichtbar = True
    quellen, beginn = welt.quellen(), welt.uhr

    def suchen(*_: str) -> None:
        welt.uhr += timedelta(seconds=180)

    quellen.nummer_suchen = suchen
    beschaffen(lauf, quellen, mit_kosten=True)
    assert welt.uhr - beginn == timedelta(seconds=180)
    welt.pruefung_fehlt = "Ausgefallen."
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert {zustand for _, _, zustand in zustaende(lauf)} == {"bestellt"} and lauf.stand()["halt"] is None
    welt.pruefung_fehlt = None
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert vorlagen(lauf, *map(bild, "abc")) == ["bildszene"] * 3 and len(welt.bestellt) == 3


def test_im_trockenlauf_wird_nichts_abgeholt(neu: Any) -> None:
    lauf, welt = neu(40, [clip("a")])
    welt.clip_zustand = "laeuft"
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    gebaut(lauf)
    lauf.aendern(lambda stand: stand.update(trocken=True))
    welt.aufrufe.clear()
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert welt.aufrufe == []


# --- Obergrenze ----------------------------------------------------------------------------------


@pytest.mark.parametrize("credits", [1, 2, 3, 4, 9, 11, 13, 20, 40])
def test_obergrenze_haelt_ueber_versuche_und_runden(neu: Any, credits: int) -> None:
    lauf, welt = neu(credits, [clip("a"), bild("b")], [bild("c")], [clip("d")])
    for runde in range(3):
        welt.urteile = [0.1, 0.3, 0.1, 0.1]
        beschaffen(lauf, welt.quellen(), mit_kosten=True)
        szenen_setzen(lauf, [clip(f"a{runde}"), bild("b")], [bild(f"c{runde}")], [clip(f"d{runde}")])
    wirklich = sum(BILD_PREIS if art == "bild" else CLIP_PREIS for art, _ in welt.bestellt)
    assert wirklich == ausgegeben(lauf) <= credits
    assert zusammenfassung(lauf)["credits"] == wirklich and zusammenfassung(lauf)["grenze"] == credits


def test_grenze_genau_erreicht_ist_erlaubt(neu: Any) -> None:
    lauf, welt = neu(4, [bild("a")], [bild("b")], [bild("c")])
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert ausgegeben(lauf) == 4
    assert zusammenfassung(lauf)["bilder"] == {"bezahlt": 2, "lokal": 1, "muster": 0}


def test_gerechnet_wird_mit_dem_preis_unmittelbar_davor(neu: Any) -> None:
    lauf, welt = neu(10, [bild("a")], [bild("b")])
    quellen, preise = welt.quellen(), [2.0, 8.5]

    def bild_preis(_: str) -> float:
        welt.preise["bild"] = preise.pop(0)
        return welt.preise["bild"]

    quellen.bild_preis = bild_preis
    beschaffen(lauf, quellen, mit_kosten=True)
    assert ausgegeben(lauf) == 2.0 and len(welt.bestellt) == 1 and preise == []


@pytest.mark.parametrize("preis", [float("nan"), float("inf"), -1.0, 0, 0.0, 10 ** 400, "2", None, True,
                                   hf.HfFehler("x"), RuntimeError("x")], ids=lambda preis: repr(preis)[:12])
def test_ohne_brauchbaren_preis_keine_bestellung(neu: Any, preis: Any) -> None:
    lauf, welt = neu(40, [clip("a")])
    welt.preise = {"bild": preis, "clip": preis}
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert welt.bestellt == [] and ausgegeben(lauf) == 0 and vorlagen(lauf, clip("a")) == ["bildszene"]
    assert medien.SATZ_PREIS in zusammenfassung(lauf)["entfallen"][0]


def test_grenze_reicht_fuer_das_startbild_aber_nicht_fuer_den_clip(neu: Any) -> None:
    lauf, welt = neu(5, [clip("a")])
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert [art for art, _ in welt.bestellt] == ["bild"] and vorlagen(lauf, clip("a")) == ["bildszene"]
    [satz] = zusammenfassung(lauf)["entfallen"]
    assert satz == f"Szene 1, „Clip a“: Statt des Clips steht dort sein Startbild. {medien.SATZ_REST}"


# --- Reihenfolge und Clips -----------------------------------------------------------------------


def test_clips_samt_startbild_zuerst_dann_bilder_nach_szene(neu: Any) -> None:
    """Von den Bildern erst je Szene das erste, das im Video kommt, dann die uebrigen."""
    lauf, welt = neu(40, [bild("b", ab_satz=2), bild("a")], [clip("c")], None, [bild("d"), clip("e", ab_satz=2)],
                     [einschub(0, "figur"), bild("f", ab_satz=1)])
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    folge = [(art, next(n for n in "abcdef" if f" {n} " in text or f" {n}." in text)) for art, text in welt.bestellt]
    assert folge == [("bild", "c"), ("clip", "c"), ("bild", "e"), ("clip", "e"), ("bild", "a"), ("bild", "d"),
                     ("bild", "f"), ("bild", "b")]


@pytest.mark.parametrize(("credits", "geld", "bilder"), [(50, 49.5, 14), (40, 39.5, 9)])
def test_reicht_es_nicht_hat_doch_jede_szene_etwas(neu: Any, credits: int, geld: float, bilder: int) -> None:
    """Die Rechnung aus der README: acht Szenen mit je zwei Einschueben, zwei davon Clips."""
    szenen = [[clip(f"a{nr}") if nr < 2 else bild(f"a{nr}"), bild(f"b{nr}", ab_satz=2)] for nr in range(8)]
    lauf, welt = neu(credits, *szenen)
    welt.lokal_an = False
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert ausgegeben(lauf) == geld and zusammenfassung(lauf)["bilder"]["bezahlt"] == bilder
    assert None not in vorlagen(lauf, *(szene[0] for szene in szenen))


def test_auftragstexte(neu: Any) -> None:
    lauf, welt = neu(40, [clip("a", motiv="y" * 400, bewegung="x" * 299 + ".")])
    welt.urteile = [0.1]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    erster, zweiter, film = (text for _, text in welt.bestellt)
    assert erster.startswith("y" * 400) and "35mm lens" in erster and "No text" in erster
    assert zweiter != erster and zweiter.startswith(erster)
    assert film.startswith("x" * 299 + ". Natural") and "no text appears" in film
    assert all(len(text) <= 1000 for text in (erster, zweiter, film))


def test_startbild_faellt_durch_also_kein_clip(neu: Any) -> None:
    lauf, welt = neu(40, [clip("a")])
    welt.urteile = [0.1, 0.1]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert [art for art, _ in welt.bestellt] == ["bild", "bild"] and "clip_preis" not in welt.aufrufe
    assert fertige(lauf) == {} and len(zusammenfassung(lauf)["entfallen"]) == 1


@pytest.mark.parametrize(("aenderung", "zustand"), [
    ({"clip_zustand": "gescheitert"}, "gescheitert"),
    ({"clip_angaben": {"breite": 1920, "hoehe": 1080, "dauer_s": 2.0}}, "durchgefallen")])
def test_missratener_clip_wird_sein_startbild(neu: Any, aenderung: dict, zustand: str) -> None:
    lauf, welt = neu(40, [clip("a")])
    for name, wert in aenderung.items():
        setattr(welt, name, wert)
    for _ in range(2):
        beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert zustaende(lauf)[-1] == ("clip", "bezahlt", zustand) and len(welt.bestellt) == 2
    assert vorlagen(lauf, clip("a")) == ["bildszene"] and ausgegeben(lauf) == BILD_PREIS + CLIP_PREIS
    assert "Startbild" in zusammenfassung(lauf)["entfallen"][0]


def test_auf_clips_wartet_es_hoechstens_25_minuten(neu: Any) -> None:
    lauf, welt = neu(40, [clip("a")], [bild("b")])
    welt.clip_zustand = "laeuft"
    beginn = welt.uhr
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert timedelta(minutes=20) < welt.uhr - beginn <= timedelta(minutes=26)
    assert vorlagen(lauf, clip("a"), bild("b")) == ["bildszene", "bildszene"]
    beginn = welt.uhr
    beschaffen(lauf, welt.quellen(), mit_kosten=True)                   # laengst bestellt: nur kurz nachsehen
    assert welt.uhr == beginn
    welt.clip_zustand = "fertig"
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert vorlagen(lauf, clip("a")) == ["clipszene"] and len(welt.bestellt) == 3


def test_warten_endet_auch_wenn_die_uhr_steht(neu: Any) -> None:
    lauf, welt = neu(40, [clip("a")])
    welt.clip_zustand = "laeuft"
    quellen = welt.quellen()
    quellen.schlafen = lambda _: welt.aufrufe.append("schlafen")
    beschaffen(lauf, quellen, mit_kosten=True)
    assert 0 < welt.zahl("schlafen") <= 100


def test_dritter_clip_ist_ein_bild(neu: Any) -> None:
    lauf, welt = neu(100, [clip("a")], [clip("a")], [clip("b")], [clip("c")])
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert vorlagen(lauf, clip("a"), clip("b"), clip("c")) == ["clipszene", "clipszene", "bildszene"]
    assert sorted(art for art, _ in welt.bestellt) == ["bild"] * 3 + ["clip"] * 2
    [satz] = zusammenfassung(lauf)["entfallen"]
    assert "Szene 4, „Clip c“" in satz and "höchstens 2 Clips" in satz
    assert zusammenfassung(lauf)["clips"] == {"bezahlt": 2, "lokal": 0, "muster": 0}


# --- Pruefung ------------------------------------------------------------------------------------


def test_durchgefallen_genau_ein_zweiter_versuch(neu: Any) -> None:
    lauf, welt = neu(40, [bild("a")], [bild("b")])
    welt.urteile = [0.1, 0.3, 0.1, 0.1]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert vorlagen(lauf, bild("a"), bild("b")) == ["bildszene", None] and len(welt.bestellt) == 4
    satz = "Szene 2, „Bild b“: Der Einschub entfällt. Das Bild zeigt das Motiv nicht."
    assert zusammenfassung(lauf)["entfallen"] == [satz]
    welt.aufrufe.clear()
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert welt.aufrufe == [] and zusammenfassung(lauf)["entfallen"] == [satz]


def test_zweiter_versuch_lokal_wenn_das_geld_nicht_reicht(neu: Any) -> None:
    lauf, welt = neu(3, [bild("a")])
    welt.urteile = [0.1, 0.3]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert zustaende(lauf) == [("bild", "bezahlt", "durchgefallen"), ("bild", "lokal", "bestanden")]


def test_gleiches_bild_im_selben_lauf_faellt_durch(neu: Any) -> None:
    lauf, welt = neu(0, [bild("a")], [bild("b")])
    quellen = welt.quellen()
    quellen.lokal_bild = lambda *_: bild_bytes(5)
    beschaffen(lauf, quellen, mit_kosten=False)
    assert vorlagen(lauf, bild("a"), bild("b")) == ["bildszene", None]


def test_unlesbares_und_zu_grosses_bild_faellt_durch(neu: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf, welt = neu(0, [bild("a")])
    quellen = welt.quellen()
    quellen.lokal_bild = lambda *_: b"kein Bild"
    beschaffen(lauf, quellen, mit_kosten=False)
    assert "lesbar" in zusammenfassung(lauf)["entfallen"][0]
    monkeypatch.setitem(medien.BYTES_MAX, "bild", 100)
    szenen_setzen(lauf, [bild("b")])
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    assert "zu groß" in zusammenfassung(lauf)["entfallen"][0]


def test_pruefung_nicht_bereit_also_nichts(neu: Any) -> None:
    lauf, welt = neu(40, [clip("a")])
    welt.pruefung_fehlt = "Die Texterkennung fehlt."
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert welt.aufrufe == [] and buch(lauf) == [] and fertige(lauf) == {}
    assert zusammenfassung(lauf)["entfallen"] == ["Szene 1, „Clip a“: Der Einschub entfällt. Die Texterkennung fehlt."]


def schrift_mit_ausfall(ausfaelle: Callable[[int], bool]) -> Callable[[list[Path]], list[str]]:
    """Faellt bei den Aufrufen aus, die ``ausfaelle`` nennt; der erste ist ``bereit``."""
    rufe: list[list[Path]] = []

    def schrift(bilder: list[Path]) -> list[str]:
        rufe.append(bilder)
        if ausfaelle(len(rufe)):
            raise PruefungFehlt("Ausgefallen.")
        return [""] * len(bilder)

    return schrift


@pytest.mark.parametrize("credits", [0, 40])
def test_pruefung_bleibt_mittendrin_weg(neu: Any, credits: int) -> None:
    """Das Bild ist da, aber ungeprueft: nicht verwendet, nicht verworfen, nichts Weiteres bestellt oder erzeugt."""
    lauf, welt = neu(credits, [bild("a")], [bild("b")])
    quellen = welt.quellen()
    quellen.augen.schrift = schrift_mit_ausfall(lambda ruf: ruf >= 2)
    beschaffen(lauf, quellen, mit_kosten=True)
    assert fertige(lauf) == {} and len(zusammenfassung(lauf)["entfallen"]) == 2
    assert all("Ausgefallen." in satz for satz in zusammenfassung(lauf)["entfallen"])
    assert zustaende(lauf) == ([("bild", "bezahlt", "bestellt")] if credits else [])
    assert len(welt.bestellt) + welt.zahl("lokal_bild") == 1
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert vorlagen(lauf, bild("a"), bild("b")) == ["bildszene"] * 2 and len(welt.bestellt) == (2 if credits else 0)


@pytest.mark.parametrize("credits", [0, 40])
def test_nach_kurzem_ausfall_geht_es_mit_dem_naechsten_motiv_weiter(neu: Any, credits: int) -> None:
    lauf, welt = neu(credits, [bild("a")], [bild("b")])
    quellen = welt.quellen()
    quellen.augen.schrift = schrift_mit_ausfall(lambda ruf: ruf == 2)
    beschaffen(lauf, quellen, mit_kosten=True)
    assert vorlagen(lauf, bild("a"), bild("b")) == [None, "bildszene"]
    assert zustaende(lauf) == ([("bild", "bezahlt", "bestellt"), ("bild", "bezahlt", "bestanden")] if credits
                               else [("bild", "lokal", "bestanden")])
    assert "Ausgefallen." in zusammenfassung(lauf)["entfallen"][0]
    beschaffen(lauf, quellen, mit_kosten=True)
    assert vorlagen(lauf, bild("a"), bild("b")) == ["bildszene"] * 2 and len(welt.bestellt) == (2 if credits else 0)


def test_kurzer_ausfall_am_ersten_clip_laesst_den_zweiten_durch(neu: Any) -> None:
    lauf, welt = neu(40, [clip("a")], [clip("b")])
    quellen = welt.quellen()
    quellen.augen.schrift = schrift_mit_ausfall(lambda ruf: ruf == 4)   # nach bereit und zwei Startbildern: Clip a
    beschaffen(lauf, quellen, mit_kosten=True)
    assert vorlagen(lauf, clip("a"), clip("b")) == ["bildszene", "clipszene"]
    beschaffen(lauf, quellen, mit_kosten=True)
    assert vorlagen(lauf, clip("a"), clip("b")) == ["clipszene"] * 2 and len(welt.bestellt) == 4


def unlesbar_melden(welt: Welt) -> None:
    """Ein Clip ist nur ganz lesbar, wie bei ffprobe; die Probe der Pruefung ist es immer."""
    def lesen(datei: Path) -> dict:
        if datei.suffix == ".mp4" and datei.read_bytes() != b"clip":
            raise RenderFehler("Video ließ sich nicht prüfen.")
        return dict(welt.clip_angaben)

    welt.clip_lesen = lesen


@pytest.mark.parametrize("kaputt", [1, 2])
@pytest.mark.parametrize("art", ["bild", "clip"])
def test_unlesbares_wird_neu_geladen_nicht_neu_bestellt(neu: Any, art: str, kaputt: int) -> None:
    e = clip("a") if art == "clip" else bild("a")
    lauf, welt = neu(40, [e])
    welt.kuerzen = [*([None] if art == "clip" else []), *[2] * kaputt]
    unlesbar_melden(welt)
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert vorlagen(lauf, e) == [f"{art}szene"] and buch(lauf)[-1]["grund"] == ""
    assert len(welt.bestellt) == (2 if art == "clip" else 1) and welt.zahl("lokal_bild") == 0


@pytest.mark.parametrize("art", ["bild", "clip"])
def test_je_durchgang_zaehlt_ein_ladeversuch(neu: Any, art: str) -> None:
    """ffprobe scheitert etwa am Speichermangel: Das verwirft nichts Bezahltes und kauft kein zweites Bild."""
    e = clip("a") if art == "clip" else bild("a")
    lauf, welt = neu(40, [e])
    welt.lokal_an = False
    welt.kuerzen = [*([None] if art == "clip" else []), *[2] * 50]
    unlesbar_melden(welt)
    bestellt = 2 if art == "clip" else 1
    for durchgang in (1, 2):
        welt.aufrufe.clear()
        beschaffen(lauf, welt.quellen(), mit_kosten=True)
        offen = buch(lauf)[-1]
        assert (offen["zustand"], offen["ladeversuche"]) == ("bestellt", durchgang)
        assert len(welt.bestellt) == bestellt
        assert welt.zahl("laden") == medien.LADEVERSUCHE_MAX + (art == "clip" and durchgang == 1)
    welt.kuerzen = []
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert vorlagen(lauf, e) == [f"{art}szene"] and len(welt.bestellt) == bestellt


@pytest.mark.parametrize("art", ["bild", "clip"])
def test_dreimal_unlesbar_ist_endgueltig_auch_ueber_neustarts(neu: Any, art: str) -> None:
    lauf, welt = neu(40, [clip("a") if art == "clip" else bild("a")])
    welt.kuerzen = [*([None] if art == "clip" else []), *[2] * 50]
    unlesbar_melden(welt)

    def schlafen(_: float) -> None:
        raise KeyboardInterrupt

    geladen = []
    for _ in range(2):
        quellen = welt.quellen()
        quellen.schlafen = schlafen
        with pytest.raises(KeyboardInterrupt):
            beschaffen(lauf, quellen, mit_kosten=True)
        offen = buch(lauf)[-1]
        assert offen["zustand"] == "bestellt" and "lesbar" in offen["grund"]
        geladen.append(offen["ladeversuche"])
    assert geladen == [1, 2]
    bestellt = len(welt.bestellt)
    assert bestellt == (1 if art == "bild" else 2)
    welt.preise["bild"] = None                                          # das zweite Bild kommt also vom PC
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    erster = buch(lauf)[bestellt - 1]
    assert (erster["zustand"], erster["ladeversuche"]) == ("durchgefallen", 3) and len(welt.bestellt) == bestellt


def test_unlesbares_vom_pc_wird_nicht_neu_geladen(neu: Any) -> None:
    lauf, welt = neu(0, [bild("a")])
    quellen = welt.quellen()
    quellen.lokal_bild = lambda *_: b"kein Bild"
    beschaffen(lauf, quellen, mit_kosten=False)
    assert zustaende(lauf) == [("bild", "lokal", "durchgefallen")] * 2 and "laden" not in welt.aufrufe


def test_laden_scheitert_und_gelingt_spaeter(neu: Any) -> None:
    lauf, welt = neu(40, [bild("a")])
    welt.lokal_an = False
    kaputt = welt.quellen()

    def laden(*_: Any) -> bytes:
        raise OSError("https://ablage.example/geheim")

    kaputt.laden = laden
    beschaffen(lauf, kaputt, mit_kosten=True)
    assert zustaende(lauf) == [("bild", "bezahlt", "bestellt")] and "geheim" not in protokoll(lauf)
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert vorlagen(lauf, bild("a")) == ["bildszene"] and len(welt.bestellt) == 1


# --- welche Szenen, Trockenlauf ------------------------------------------------------------------


def test_nur_offene_szenen(neu: Any) -> None:
    lauf, welt = neu(0, [bild("a")], [bild("b")], [einschub(0, "figur")], None)
    lauf.aendern(lambda stand: stand["szenen"][0].update(clip={"datei": "x"}))
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    assert vorlagen(lauf, bild("a"), bild("b")) == [None, "bildszene"]
    welt.aufrufe.clear()
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    assert welt.aufrufe == []


def test_lauf_ohne_einschuebe_bleibt_unberuehrt(neu: Any) -> None:
    lauf, welt = neu(0, None)
    lauf.aendern(lambda stand: stand["szenen"].append({"nr": 2, "text": {"sprechtext": "Ja."}, "clip": None}))
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    assert welt.aufrufe == [] and not (lauf.ordner / "medien").exists()
    assert fertige(lauf) == {} and ausgegeben(lauf) == 0 and zusammenfassung(lauf)["entfallen"] == []


def test_trocken_nur_muster(neu: Any) -> None:
    lauf, welt = neu(40, [clip("a"), bild("b")], [bild("c")])
    lauf.aendern(lambda stand: stand.update(trocken=True))
    welt.pruefung_fehlt = "Im Trockenlauf prüft niemand."
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert sorted(welt.aufrufe) == ["muster_bild"] * 3 + ["muster_clip"]
    assert vorlagen(lauf, clip("a"), bild("b"), bild("c")) == ["clipszene", "bildszene", "bildszene"]
    bericht = zusammenfassung(lauf)
    assert bericht["bilder"]["muster"] == 2 and bericht["clips"]["muster"] == 1 and bericht["credits"] == 0
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert len(welt.aufrufe) == 4


# --- Bilder aus dem Bestand ----------------------------------------------------------------------


REGAL = "medien/bestand-regal.jpg"


def ohne_bestand(lauf: Lauf) -> list[dict]:
    return [eintrag for eintrag in buch(lauf) if eintrag["weg"] != medien.BESTAND]


def dunkles_bild() -> bytes:
    """Fast schwarz und ohne Zeichnung, wie eine Werkstatt bei Nacht."""
    strom = io.BytesIO()
    Image.linear_gradient("L").point(lambda wert: wert // 32).resize((1920, 1080)).convert("RGB").save(strom, "JPEG")
    return strom.getvalue()


def test_bestand_steht_mit_pruefsumme_im_buch_und_kostet_nichts(tmp_path: Path) -> None:
    lauf = bildlauf(tmp_path)
    assert medien.bestand_datei(lauf, "regal") is None
    datei = medien.bestand_eintragen(lauf, "regal", bild_bytes(1, 1920, 1080))
    (eintrag,) = medien.bestellungen(lauf)
    zeit = datetime.fromisoformat(eintrag.pop("zeit"))
    assert zeit.utcoffset() == timedelta(0) and abs(datetime.now(UTC) - zeit) < timedelta(minutes=5)
    assert datei == REGAL and eintrag == {
        "motiv": hashlib.sha256(b"bestand\nregal").hexdigest()[:16], "art": "bild", "weg": "bestand",
        "zustand": "bestanden", "preis": 0, "nummer": None, "prompt": "", "modell": "", "grund": "", "ladeversuche": 0,
        "pruefsumme": hashlib.sha256(lauf.pfad(datei).read_bytes()).hexdigest(), "datei": REGAL}
    with Image.open(lauf.pfad(datei)) as fertig:
        assert (fertig.format, fertig.size) == ("JPEG", (1920, 1080))
    assert ausgegeben(lauf) == film_ausgegeben(lauf) == 0 and medien.bestand_datei(lauf, "regal") == datei
    assert medien.bestand_datei(lauf, "werkbank-nah") is None
    assert lauf.lesen_json(BUCH_DATEI)["version"] == 1 and film_im_buch(lauf) == lauf.kennung


def test_bestand_zweimal_eingetragen_ist_ein_eintrag_je_name(tmp_path: Path) -> None:
    lauf = bildlauf(tmp_path)
    for name in ("regal", "werkbank-nah", "regal"):
        medien.bestand_eintragen(lauf, name, bild_bytes(1, 1920, 1080))
    assert [eintrag["datei"] for eintrag in buch(lauf)] == [REGAL, "medien/bestand-werkbank-nah.jpg"]


@pytest.mark.parametrize("inhalt", [None, b"", bild_bytes(2, 1920, 1080)], ids=["geloescht", "leer", "anderes Bild"])
def test_verlorenes_bestandsbild_wird_neu_eingetragen(tmp_path: Path, inhalt: bytes | None) -> None:
    lauf = bildlauf(tmp_path)
    datei = lauf.pfad(medien.bestand_eintragen(lauf, "regal", bild_bytes(1, 1920, 1080)))
    vorher = datei.read_bytes()
    datei.unlink() if inhalt is None else datei.write_bytes(inhalt)
    assert medien.bestand_datei(lauf, "regal") is None
    assert medien.bestand_eintragen(lauf, "regal", bild_bytes(1, 1920, 1080)) == REGAL
    assert datei.read_bytes() == vorher and medien.bestand_datei(lauf, "regal") == REGAL
    (eintrag,) = buch(lauf)
    assert eintrag["pruefsumme"] == hashlib.sha256(vorher).hexdigest()


@pytest.mark.parametrize(("roh", "wort"), [(bild_bytes(1, 1000, 1000), "Querformat"), (b"kein Bild", "lesbar")],
                         ids=["quadrat", "text"])
def test_untaugliches_bestandsbild_kommt_nicht_ins_buch(tmp_path: Path, roh: bytes, wort: str) -> None:
    lauf = bildlauf(tmp_path)
    with pytest.raises(LaufFehler, match=wort):
        medien.bestand_eintragen(lauf, "regal", roh)
    assert medien.bestellungen(lauf) == [] and medien.bestand_datei(lauf, "regal") is None
    assert not lauf.pfad(REGAL).exists()


@pytest.mark.parametrize("name", ["", "../x", "C:\\x", "a/b", "Regal", "regal\n", "-regal", "a" * 41])
def test_ungueltiger_name_wird_nie_ein_dateiname(tmp_path: Path, name: str) -> None:
    lauf = bildlauf(tmp_path)
    with pytest.raises(LaufFehler) as fehler:
        medien.bestand_eintragen(lauf, name, bild_bytes(1, 1920, 1080))
    assert str(fehler.value) == medien.SATZ_BESTAND_NAME
    assert not (lauf.ordner / "medien").exists() and medien.bestand_datei(lauf, name) is None


def test_kaputtes_buch_haelt_auch_den_bestand(tmp_path: Path) -> None:
    lauf = bildlauf(tmp_path)
    medien.bestand_eintragen(lauf, "regal", bild_bytes(1, 1920, 1080))
    lauf.pfad(BUCH_DATEI).write_text("{}", encoding="utf-8")
    with pytest.raises(LaufFehler, match="Bestellbuch"):
        medien.bestand_eintragen(lauf, "regal", bild_bytes(1, 1920, 1080))
    assert lauf.pfad(BUCH_DATEI).read_text(encoding="utf-8") == "{}"


def test_dunkles_bild_geht_aus_dem_bestand_aber_nicht_bezahlt(tmp_path: Path, neu: Any) -> None:
    lauf = bildlauf(tmp_path)
    assert medien.bestand_eintragen(lauf, "regal", dunkles_bild()) == medien.bestand_datei(lauf, "regal") == REGAL
    lauf, welt = neu(2, [bild("a")])
    welt.lokal_an, quellen = False, welt.quellen()
    quellen.laden = lambda *_: dunkles_bild()
    beschaffen(lauf, quellen, mit_kosten=True)
    assert zustaende(lauf) == [("bild", "bezahlt", "durchgefallen")] and "einfarbig" in buch(lauf)[0]["grund"]


def test_bestand_aendert_beim_beschaffen_nichts(neu: Any) -> None:
    """Auch wenn ein bestelltes Bild dem aus dem Bestand gleicht: Dieser Film zeigt es nicht, ein zweites kostet."""
    szenen = [clip("a"), bild("b")], [bild("c")]
    ergebnisse = []
    for mit_bestand in (False, True):
        lauf, welt = neu(40, *szenen)
        if mit_bestand:
            medien.bestand_eintragen(lauf, "regal", bild_bytes(1001))       # das erste, das die ``Welt`` liefert
        beschaffen(lauf, welt.quellen(), mit_kosten=True)
        ergebnisse.append((welt.aufrufe, welt.bestellt, ohne_bestand(lauf), zusammenfassung(lauf), fertige(lauf),
                           ausgegeben(lauf), film_ausgegeben(lauf)))
    assert ergebnisse[0] == ergebnisse[1] and len(welt.bestellt) == 4
    assert medien.bestand_datei(lauf, "regal") == REGAL


def test_verlorenes_bestandsbild_loest_im_folienfilm_nichts_aus(neu: Any) -> None:
    lauf, welt = neu(40, [bild("a")])
    medien.bestand_eintragen(lauf, "regal", bild_bytes(1, 1920, 1080))
    eintrag, = buch(lauf)
    lauf.pfad(REGAL).unlink()
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert buch(lauf)[0] == eintrag and zustaende(lauf)[1:] == [("bild", "bezahlt", "bestanden")]
    welt.aufrufe.clear()
    szenen_setzen(lauf, [bild("a")])
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert welt.aufrufe == [] and buch(lauf)[0] == eintrag


@pytest.mark.parametrize("mit_bestand", [False, True])
def test_bestand_gilt_vor_dem_bau_nicht_als_medium_des_films(neu: Any, monkeypatch: pytest.MonkeyPatch,
                                                             mit_bestand: bool) -> None:
    lauf, _ = neu(40, [bild("a")])
    lauf.aendern(lambda stand: stand["szenen"][0].update(runde=0))
    if mit_bestand:
        medien.bestand_eintragen(lauf, "regal", bild_bytes(1, 1920, 1080))
    monkeypatch.setattr(Lauf, "schritt", lambda _: "bauen")
    assert medien.vor_dem_bau(lauf, bezahlt=True) == (True, True) and kann_kosten(lauf) is True


def test_kopieren_nimmt_den_bestand_mit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    quelle = bildlauf(tmp_path, monkeypatch)
    medien.bestand_eintragen(quelle, "regal", bild_bytes(1, 1920, 1080))
    neu = Lauf.anlegen(replace(quelle.daten, stimme="setup"))
    kopieren(quelle, neu)
    assert buch(neu) == buch(quelle) and medien.bestand_datei(neu, "regal") == REGAL
    assert film_im_buch(neu) == quelle.kennung and film_ausgegeben(neu) == 0


def test_andere_fassung_holt_sich_den_bestand_nicht(neu: Any) -> None:
    stumm, welt = neu(40, [bild("a")])
    besorgen(welt, stumm)
    fassung = vertonung(stumm, [bild("a")], [bild("b")])
    medien.bestand_eintragen(stumm, "regal", bild_bytes(1, 1920, 1080))
    besorgen(welt, fassung)
    assert zustaende(fassung) == [("bild", "bezahlt", "bestanden")] * 2
    assert film_ausgegeben(fassung) == film_ausgegeben(stumm) == 2 * BILD_PREIS


def fertig_gebaut(lauf: Lauf, text: dict[str, Any], **felder: Any) -> None:
    """Eine Szene mit Clip, ein Befund und das Video: Es fehlt nur noch der Bericht."""
    clip = {"datei": "szenen/s1-r0/clip.mp4", "dauer_s": 20.0, "engine": "stumm", "stimme": "stumm"} | felder
    befund = {"konzept": "getroffen", "skill": "ohne_skill", "aussehen": "nicht_geprueft", "offen": []}
    lauf.aendern(lambda stand: stand.update(szenen=[{"nr": 1, "runde": 0, "text": text, "clip": clip}],
                                            befunde=[befund]))
    lauf.schreiben_json("video.json", {"datei": "video.mp4", "dauer_s": 20.0, "probe": False, "hinweise": []})


def test_zusammenfassung_und_bericht_eines_bildfilms(tmp_path: Path) -> None:
    lauf = bildlauf(tmp_path)
    medien.bestand_eintragen(lauf, "regal", bild_bytes(1, 1920, 1080))
    fertig_gebaut(lauf, szene_bild(1, "regal"))
    auskunft = zusammenfassung(lauf)
    assert auskunft["credits"] == auskunft["film"] == 0 and auskunft["entfallen"] == []
    bericht.schreiben(lauf)
    assert "unbekannter Herkunft" not in lauf.pfad(bericht.BERICHT_TEXT).read_text(encoding="utf-8")


def test_bericht_nennt_die_machart_nur_im_bildfilm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Gezaehlt wird, was der Film zeigt: Drei Bilder liegen im Bestand, ``regal`` kommt nicht vor."""
    umgebung_leeren(tmp_path, monkeypatch)
    lauf = bildlauf(tmp_path, monkeypatch)
    fertig_gebaut(lauf, szene_bild(1))
    lauf.aendern(lambda stand: stand["szenen"].extend(
        stand["szenen"][0] | {"nr": nr, "text": szene_bild(nr, name)}
        for nr, name in ((2, "werkbank-nah"), (3, "werkbank-weit"))))
    bericht.schreiben(lauf)
    kopf = lauf.pfad(bericht.BERICHT_TEXT).read_text(encoding="utf-8").split("\n## ")[0]
    assert "- Machart: Bildfilm. 2 Bilder aus dem Bestand, nichts bestellt.\n" in kopf + "\n"

    folien = lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch))
    fertig_gebaut(folien, szene_text(1))
    bericht.schreiben(folien)
    assert "Machart" not in folien.pfad(bericht.BERICHT_TEXT).read_text(encoding="utf-8")


def test_bericht_nennt_die_herkunft_aus_dem_bestand(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    umgebung_leeren(tmp_path, monkeypatch)
    lauf = lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch, mischung=True))
    medien.bestand_eintragen(lauf, "regal", bild_bytes(1, 1920, 1080))
    fertig_gebaut(lauf, szene_text(1), bild={"schritte": [{"vorlage": "bildszene", "ab_satz": 0, "datei": REGAL}]})
    bericht.schreiben(lauf)
    text = lauf.pfad(bericht.BERICHT_TEXT).read_text(encoding="utf-8")
    assert "- Bilder: 1 aus dem Bestand\n" in text and "unbekannter Herkunft" not in text
    assert "Bezahlt, aber nicht im Video" not in text


# --- echte Quellen, ohne dass etwas hinausgeht ---------------------------------------------------


@pytest.fixture
def programm(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """``hf._lauf`` als Attrappe: ``antwort`` ist (Exit, Ausgabe) oder eine Ausnahme, ``args`` die letzten Argumente."""
    merker: dict[str, Any] = {"antwort": (0, "")}

    def lauf(args: list[str], zeitlimit_s: float) -> tuple[int, str]:
        merker.update(args=args, zeitlimit_s=zeitlimit_s)
        if isinstance(merker["antwort"], Exception):
            raise merker["antwort"]
        return merker["antwort"]

    monkeypatch.setattr(hf, "_lauf", lauf)
    monkeypatch.setattr(hf, "programm", lambda: "hf")
    return merker


@pytest.mark.parametrize("als_liste", [False, True])
def test_echtes_bild_bestellen(programm: dict[str, Any], als_liste: bool) -> None:
    auftrag = {"id": "abc-123456", "result_url": "https://x.example/1.png"}
    programm["antwort"] = 0, json.dumps([auftrag] if als_liste else auftrag)
    assert Quellen.echt().bild_bestellen("-ein Text") == ("abc-123456", "https://x.example/1.png")
    assert programm["args"] == ["generate", "create", "nano_banana_2", "--prompt=-ein Text", "--aspect_ratio",
                                "16:9", "--wait", "--json"]


@pytest.mark.parametrize("bestellt, in_der_liste", [(medien.BILD_MODELL, "nano_banana_pro"), (hf.MODELL, hf.MODELL)])
def test_verlorener_auftrag_wird_unter_dem_namen_der_auftragsliste_gesucht(
        monkeypatch: pytest.MonkeyPatch, bestellt: str, in_der_liste: str) -> None:
    """Die Auftragsliste fuehrt Bilder unter einem anderen Namen als die Bestellung (gemessen am 24.12.2026)."""
    liste = [{"id": f"{art}-0000001", "job_type": art, "params": {"prompt": "x"}, "created_at": "2026-12-24T10:00:01Z"}
             for art in ("nano_banana_pro", hf.MODELL)]
    monkeypatch.setattr(hf, "_lauf", lambda args, zeit: (0, json.dumps(liste)))
    assert Quellen.echt().nummer_suchen("x", "2026-12-24T10:00:00", bestellt) == f"{in_der_liste}-0000001"


@pytest.mark.parametrize("antwort", [(0, ""), (1, "{}"), (0, "[]"), (0, '{"id": 5}'), hf.HfFehler("Zeitlimit")])
def test_nach_dem_start_ist_alles_unklar(programm: dict[str, Any], antwort: Any) -> None:
    programm["antwort"] = antwort
    with pytest.raises(hf.HfUnklar):
        Quellen.echt().bild_bestellen("x")


def test_ohne_programm_sicher_nicht_bestellt(programm: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    def fehlt() -> str:
        raise hf.HfFehler("Das Programm fehlt.")

    monkeypatch.setattr(hf, "programm", fehlt)
    with pytest.raises(hf.HfFehler) as gefangen:
        Quellen.echt().bild_bestellen("x")
    assert not isinstance(gefangen.value, hf.HfUnklar) and "args" not in programm


def test_echter_bildpreis(programm: dict[str, Any]) -> None:
    programm["antwort"] = 0, '{"credits": 2}'
    assert Quellen.echt().bild_preis("x") == 2
    assert programm["args"] == ["generate", "cost", "nano_banana_2", "--prompt=x", "--aspect_ratio", "16:9", "--json"]
    for antwort in ((1, '{"credits": 2}'), (0, "[]"), (0, "")):
        programm["antwort"] = antwort
        with pytest.raises(hf.HfFehler):
            Quellen.echt().bild_preis("x")


def test_echter_clip_mit_startbild_und_fuenf_sekunden(programm: dict[str, Any]) -> None:
    programm["antwort"] = 0, '[{"id": "clip-123456"}]'
    assert Quellen.echt().clip_bestellen("x", Path("start.jpg")) == "clip-123456"
    args = programm["args"]
    assert args[args.index("--start-image") + 1] == "start.jpg" and args[args.index("--duration") + 1] == "5"
    assert "--end-image" not in args


@pytest.mark.parametrize("url", ["http://x.example/a", "file:///C:/a", "ftp://x.example/a", "x"])
def test_geladen_wird_nur_ueber_https(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", lambda *_, **__: pytest.fail("geöffnet"))
    with pytest.raises(ValueError):
        Quellen.echt().laden(url, 100)


def test_weiterleitung_nur_auf_https() -> None:
    anfrage, weiter = urllib.request.Request("https://x.example/a"), medien._NurHttps()
    ziel = weiter.redirect_request(anfrage, io.BytesIO(), 302, "", {}, "https://y.example/b")
    assert ziel is not None and ziel.full_url == "https://y.example/b"
    with pytest.raises(ValueError):
        weiter.redirect_request(anfrage, io.BytesIO(), 302, "", {}, "http://y.example/b")


def antwort_setzen(monkeypatch: pytest.MonkeyPatch, kopf: str, rumpf: bytes) -> list[str]:
    """Jede Antwort ist eine echte ``HTTPResponse`` an einem falschen Socket; die Liste haelt den User-Agent."""
    roh, gesehen = f"HTTP/1.1 200 OK\r\n{kopf}\r\n\r\n".encode() + rumpf, []

    def oeffnen(_: Any, anfrage: Any, *, timeout: float) -> http.client.HTTPResponse:
        gesehen.append(anfrage.get_header("User-agent"))
        buchse: Any = types.SimpleNamespace(makefile=lambda *_: io.BytesIO(roh))
        antwort = http.client.HTTPResponse(buchse)
        antwort.begin()
        return antwort

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", oeffnen)
    return gesehen


@pytest.mark.parametrize(("kopf", "rumpf"), [
    ("Content-Length: 50", b"x" * 50), ("Connection: close", b"x" * 50),
    ("Transfer-Encoding: chunked", b"32\r\n" + b"x" * 50 + b"\r\n0\r\n\r\n")], ids=["laenge", "ohne", "stuecke"])
def test_laden_ganz_und_bis_zur_grenze(monkeypatch: pytest.MonkeyPatch, kopf: str, rumpf: bytes) -> None:
    gesehen = antwort_setzen(monkeypatch, kopf, rumpf)
    laden = Quellen.echt().laden
    assert laden("https://x.example/a", 50) == b"x" * 50
    assert laden("https://x.example/a", 20) == b"x" * 21                # eines zu viel verraet: zu gross
    assert gesehen == ["Mozilla/5.0"] * 2


@pytest.mark.parametrize(("kopf", "rumpf"), [
    ("Content-Length: 50", b"x" * 49), ("Content-Length: 50", b""), ("Content-Length: 0", b""),
    ("Connection: close", b""), ("Transfer-Encoding: chunked", b"32\r\n" + b"x" * 40),
    ("Transfer-Encoding: chunked", b"32\r\n" + b"x" * 50 + b"\r\n")],
    ids=["eins-fehlt", "nichts", "null", "ohne-laenge-leer", "stueck-halb", "ohne-ende"])
def test_abgebrochener_download_ist_kein_ergebnis(monkeypatch: pytest.MonkeyPatch, kopf: str, rumpf: bytes) -> None:
    antwort_setzen(monkeypatch, kopf, rumpf)
    with pytest.raises((OSError, http.client.HTTPException)):
        Quellen.echt().laden("https://x.example/a", 100)


def test_troepfelnder_download_hat_eine_gesamtfrist(monkeypatch: pytest.MonkeyPatch) -> None:
    antwort_setzen(monkeypatch, "Content-Length: 5000000", b"x" * 5000000)
    uhr = iter(range(0, 10 ** 6, 50))                                   # zwischen zwei Blicken auf die Uhr: 50 s
    monkeypatch.setattr(medien, "time", types.SimpleNamespace(monotonic=lambda: next(uhr)))
    with pytest.raises(TimeoutError):
        medien._laden("https://x.example/a", 10 ** 7)


def test_gekuerzter_download_bestellt_nichts_neu(neu: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf, welt = neu(40, [bild("a")])
    welt.lokal_an = False
    quellen, ganz = welt.quellen(), bild_bytes(7)
    antwort_setzen(monkeypatch, f"Content-Length: {len(ganz)}", ganz[:-100])
    quellen.laden = Quellen.echt().laden
    beschaffen(lauf, quellen, mit_kosten=True)
    assert zustaende(lauf) == [("bild", "bezahlt", "bestellt")] and buch(lauf)[0]["ladeversuche"] == 0
    antwort_setzen(monkeypatch, f"Content-Length: {len(ganz)}", ganz)
    beschaffen(lauf, quellen, mit_kosten=True)
    assert vorlagen(lauf, bild("a")) == ["bildszene"] and len(welt.bestellt) == 1


def test_lokales_bild_in_festen_massen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bild_comfy, "erzeugen", lambda *angaben: repr(angaben).encode())
    assert Quellen.echt().lokal_bild("x", 7) == b"('x', 1536, 864, 7)"


def test_musterbilder_sind_verschieden_und_voll_gross() -> None:
    bilder = [Quellen.echt().muster_bild(nummer) for nummer in range(3)]
    assert len(set(bilder)) == 3
    for roh in bilder:
        with Image.open(io.BytesIO(roh)) as offen:
            assert (offen.format, offen.size) == ("JPEG", (1920, 1080))


# --- Zufallsprobe --------------------------------------------------------------------------------


class Stoerer(Welt):
    """Eine Welt, in der jeder Ruf nach aussen abstuerzen kann, davor oder danach.

    ``erlaubt`` haelt die Motive, deren bezahltes Bild wirklich nichts taugte: Nur fuer sie darf ein zweites her."""

    def __init__(self, lauf: Lauf, wuerfel: random.Random) -> None:
        super().__init__(lauf)
        self.fassungen = [lauf]
        self.wuerfel = wuerfel
        self.erlaubt: set[str] = set()
        self.halbe: dict[str, int] = {}
        self.lokal_an = wuerfel.random() < 0.5
        unlesbar_melden(self)

    def quellen(self) -> Quellen:
        q = super().quellen()
        self.liste_sichtbar = self.wuerfel.random() < 0.6           # sonst bleibt eine Bestellung den Durchgang lang offen
        for name in ("bild_preis", "bild_bestellen", "clip_preis", "clip_bestellen", "nummer_suchen", "stand", "laden",
                     "lokal_laeuft", "lokal_bild", "lokal_freigeben", "schlafen"):
            setattr(q, name, self.stoeren(getattr(q, name)))
        for name in ("schrift", "motiv", "clip", "clipbild"):
            setattr(q.augen, name, self.stoeren(getattr(q.augen, name), PruefungFehlt("Ausgefallen.")))
        return q

    def stoeren(self, fn: Callable[..., Any], ausfall: Exception | None = None) -> Callable[..., Any]:
        def ruf(*angaben: Any) -> Any:
            wurf = self.wuerfel.random()
            if wurf < 0.02:
                raise KeyboardInterrupt
            if ausfall is not None and wurf < 0.05:
                raise ausfall
            ergebnis = fn(*angaben)
            if wurf > 0.98:
                raise KeyboardInterrupt
            return ergebnis

        return ruf

    def _neues_bild(self) -> bytes:
        self.bilder += 1
        return bild_bytes(self.bilder, 160, 90)

    def _motiv_zu(self, nummer: str) -> str:
        prompt = next(auftrag["prompt"] for auftrag in self.konto if auftrag["nummer"] == nummer)
        return next(eintrag["motiv"] for lauf in self.fassungen if (lauf.ordner / BUCH_DATEI).is_file()
                    for eintrag in buch(lauf) if eintrag["prompt"] == prompt)

    def _annehmen(self, art: str, prompt: str) -> dict:
        motiv, da = buch(self.lauf)[-1]["motiv"], [a["nummer"] for a in self.konto if a["art"] == art]
        fordern(motiv not in map(self._motiv_zu, da) or art == "bild" and motiv in self.erlaubt,
                "ohne Grund noch einmal bestellt")
        self.antworten = [self.wuerfel.choice([GLATT, GLATT, GLATT, (hf.HfUnklar("x"), True), (OSError("x"), True),
                                               (hf.HfUnklar("x"), False), (hf.HfFehler("x"), False)])]
        return super()._annehmen(art, prompt)

    def _motiv(self, datei: Path, motiv: str) -> float:
        if motiv.startswith("a soft grey") or self.wuerfel.random() < 0.8:
            return 0.3
        self.erlaubt.add(datei.name.split("-")[0])
        return 0.1

    def _stand(self, nummer: str) -> dict:
        self.clip_zustand = self.wuerfel.choice(["laeuft", "fertig", "fertig", "gescheitert"])
        if self.wuerfel.random() < 0.05:
            self.erlaubt.add(self._motiv_zu(nummer))
            return {"zustand": "gescheitert", "url": None}
        return super()._stand(nummer)

    def _laden(self, url: str, grenze: int) -> bytes:
        ganz, wurf, nummer = super()._laden(url, grenze), self.wuerfel.random(), url.rsplit("/", 1)[1]
        if wurf < 0.15:
            raise OSError("abgebrochen")
        if wurf > 0.6:
            return ganz
        self.halbe[nummer] = self.halbe.get(nummer, 0) + 1
        if self.halbe[nummer] >= 3:
            self.erlaubt.add(self._motiv_zu(nummer))
        return ganz[:len(ganz) // 2]


def abwandeln(wuerfel: random.Random, e: dict[str, Any]) -> dict[str, Any]:
    """Wie eine neu geschriebene Szene: dasselbe Motiv, vielleicht mit anderer Bewegung oder als Bild."""
    wurf = wuerfel.random()
    return als_bild(e) if wurf < 0.2 else e | {"bewegung": "the hands put it down"} if wurf < 0.4 else e


def test_zufallsprobe_ueber_drei_fassungen(neu: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Der stumme Lauf und zwei Vertonungen im Wechsel, mit Abstuerzen und verlorenen Dateien: ein Topf, kein Motiv ohne
    Grund zweimal, und alle drei nennen dieselbe Summe."""
    for name, wert in (("BREITE_MIN", 160), ("BILD_BREITE", 160), ("BILD_HOEHE", 90)):
        monkeypatch.setattr(sichtpruefung, name, wert)
    monkeypatch.setattr(os, "fsync", lambda _: None)
    wuerfel = random.Random(20261224)
    schreiben = Lauf.schreiben_json
    clips = uebernommen = nein = 0
    monkeypatch.setattr(Lauf, "schritt", lambda _: "bauen")
    for folge in range(FOLGEN):
        grenze = wuerfel.choice([3, 5, 13, 25, 60])
        szenen = [clip(f"a{folge}"), bild(f"b{folge}")], [bild(f"c{folge}")]
        stumm, _ = neu(grenze, *szenen)
        fassungen = [stumm, vertonung(stumm, *szenen), vertonung(stumm, *szenen)]
        for fassung in fassungen:
            fassung.aendern(lambda stand: stand["befunde"].append({}))
        welt = Stoerer(stumm, wuerfel)
        welt.fassungen = fassungen
        for _ in range(9):
            welt.lauf = lauf = wuerfel.choice(fassungen)
            for datei in lauf.ordner.glob("medien/*.jpg"):
                if wuerfel.random() < 0.1:
                    datei.write_bytes(b"")
            szenen_setzen(lauf, [abwandeln(wuerfel, szenen[0][0]), szenen[0][1]], szenen[1])
            kann, bis_dahin = kann_kosten(lauf), len(welt.bestellt)
            with monkeypatch.context() as gestoert:
                gestoert.setattr(Lauf, "schreiben_json", welt.stoeren(schreiben))
                try:
                    beschaffen(lauf, welt.quellen(), mit_kosten=True)
                except KeyboardInterrupt:
                    pass
            assert kann or len(welt.bestellt) == bis_dahin      # nach einem Nein kostet nichts
            nein += not kann
            if (lauf.ordner / BUCH_DATEI).is_file():
                dateien = [e["datei"] for e in buch(lauf) if e["zustand"] != "nicht_bestellt"]
                assert len(set(dateien)) == len(dateien)
            bezahlt = sum(welt.preise[auftrag["art"]] for auftrag in welt.konto)
            (summe,) = {film_ausgegeben(fassung) for fassung in fassungen}
            assert bezahlt <= summe <= grenze
        clips += sum(auftrag["art"] == "clip" for auftrag in welt.konto)
        uebernommen += sum(ausgegeben(lauf) for lauf in fassungen) > summe
    assert min(clips, uebernommen, nein) >= 5


def test_zufallsprobe_nie_doppelt_nie_ueber_der_grenze(neu: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Abstuerze, auch beim Schreiben des Buchs, Neustarts, gekuerzte Downloads, beschaedigte Dateien: Beim Bilddienst
    kommt je Motiv ein Bild an (zwei, wenn das erste nichts taugte) und ein Clip, alles unter der Grenze und im Buch."""
    for name, wert in (("BREITE_MIN", 160), ("BILD_BREITE", 160), ("BILD_HOEHE", 90)):
        monkeypatch.setattr(sichtpruefung, name, wert)
    monkeypatch.setattr(os, "fsync", lambda _: None)
    wuerfel = random.Random(20261223)
    lauf, _ = neu(100, None)
    schreiben = Lauf.schreiben_json
    zahlen = dict.fromkeys(("absturz", "bild", "zweites Bild", "clip", "fertig"), 0)
    for folge in range(FOLGEN):
        (lauf.ordner / BUCH_DATEI).unlink(missing_ok=True)
        grenze = wuerfel.choice([3, 5, 13, 25, 60])
        lauf = replace(lauf, daten=replace(lauf.daten, credits=grenze))
        szenen_setzen(lauf, [clip(f"a{folge}"), bild(f"b{folge}")], [bild(f"c{folge}")])
        welt = Stoerer(lauf, wuerfel)
        for _ in range(8):
            for datei in [*lauf.ordner.glob("medien/*.jpg"), *lauf.ordner.glob("medien/*.mp4")]:
                if wuerfel.random() < 0.1:
                    datei.write_bytes(b"")
            szenen_setzen(lauf, [abwandeln(wuerfel, clip(f"a{folge}")), bild(f"b{folge}")], [bild(f"c{folge}")])
            for nr in range(2):
                fertig = {"datei": "x"} if wuerfel.random() < 0.3 else None
                lauf.aendern(lambda stand, nr=nr, fertig=fertig: stand["szenen"][nr].update(clip=fertig))
            with monkeypatch.context() as gestoert:
                gestoert.setattr(Lauf, "schreiben_json", welt.stoeren(schreiben))
                try:
                    beschaffen(lauf, welt.quellen(), mit_kosten=wuerfel.random() < 0.9)
                except KeyboardInterrupt:
                    zahlen["absturz"] += 1
            bezahlt = sum(welt.preise[auftrag["art"]] for auftrag in welt.konto)
            assert bezahlt <= ausgegeben(lauf) <= grenze
            assert all((lauf.ordner / datei).stat().st_size for _, datei in fertige(lauf).values())
        je_motiv = [(auftrag["art"], welt._motiv_zu(auftrag["nummer"])) for auftrag in welt.konto]
        for (art, motiv), zahl in {paar: je_motiv.count(paar) for paar in je_motiv}.items():
            assert zahl <= (2 if art == "bild" and motiv in welt.erlaubt else 1)
            zahlen[art] += 1
            zahlen["zweites Bild"] += zahl == 2
        zahlen["fertig"] += len(fertige(lauf))
    assert min(zahlen.values()) >= 5, zahlen                            # sonst prueft die Probe nichts
