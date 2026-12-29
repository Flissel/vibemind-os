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
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageChops

from spaces.marketing.claw import bild_comfy
from spaces.marketing.workers import higgsfield_cli as hf
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.werkzeuge import bericht, bildmotive, bildpaar, medien, sichtpruefung
from spaces.video.regie.werkzeuge.lauf import Lauf, LaufFehler
from spaces.video.regie.werkzeuge.medien import (BUCH_DATEI, Quellen, ausgegeben, beschaffen, fertige,
                                                 film_ausgegeben, kann_kosten, kopieren, startbild, zusammenfassung)
from spaces.video.regie.werkzeuge.mischung import bild_schluessel, motiv_schluessel
from spaces.video.regie.werkzeuge.sichtpruefung import Augen, PruefungFehlt
from spaces.video.tests.regie_werkzeug_hilfe import (bildlauf, einschub, lauf_anlegen, lauf_vorbereiten, szene_bild,
                                                      szene_text, umgebung_leeren)

BILD_PREIS, CLIP_PREIS = 2.0, 8.75
GLATT: tuple[BaseException | None, bool] = (None, True)
FOLGEN = 40                         # der Zufallsprobe
BEZAHLTE_RUFE = ("bild_preis", "bild_preis_mit", "bild_bestellen", "bild_bestellen_mit", "clip_preis",
                 "clip_bestellen")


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
    ankommt; danach laeuft alles glatt. ``urteile``: Motivwerte der Reihe nach. Was mit der n-ten Bestellung geschieht,
    sagen ``bild_bleibt_offen``, ``scheitert`` und ``unklar``."""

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
        self.vorlagen: bool | None = True               # ob das Programm ein Vorlagenbild annimmt
        self.lokal_an = True
        self.lokal_fehler: list[BaseException] = []
        self.pruefung_fehlt: str | None = None
        self.clip_angaben = {"breite": 1920, "hoehe": 1080, "dauer_s": 5.0}
        self.clip_lesen: Callable[[Path], dict] = lambda _: dict(self.clip_angaben)
        self.bilder = 0
        self.geplant: dict[int, str] = {}               # je Bestellung, gezaehlt ab 1: offen, gescheitert oder unklar
        self.eigene_bilder: list[bytes] = []            # was die naechsten Bestellungen liefern, danach je ein neues
        self.geprueft = 0                               # so oft stimmte, was ``beim_bestellen`` verlangt
        self._beim_bestellen: Callable[[], bool] = lambda: True
        self.geschickt: list[bytes | None] = []         # je Bestellung die Bytes des Vorlagenbildes
        self.verglichen: list[str] = []                 # je Motivvergleich der Text

    def bild_bleibt_offen(self, n: int) -> None:
        self.geplant[n] = "offen"

    def scheitert(self, n: int) -> None:
        self.geplant[n] = "gescheitert"

    def unklar(self, n: int) -> None:
        """Der Auftrag kommt an, seine Nummer nicht zurueck, und in der Liste steht er nicht."""
        self.geplant[n] = "unklar"

    def beim_bestellen(self, stimmt: Callable[[], bool]) -> None:
        self._beim_bestellen = stimmt

    def quellen(self) -> Quellen:
        return Quellen(
            augen=Augen(schrift=self._schrift, stellen=lambda bilder: [0] * len(bilder), motiv=self._motiv,
                        clip=lambda datei: self.clip_lesen(datei),
                        clipbild=lambda _, sekunde, ziel: ziel.write_bytes(bild_bytes(round(sekunde * 100)))),
            bild_preis=lambda _: self._preis("bild"), bild_bestellen=self._bild_bestellen,
            bild_preis_mit=lambda _, vorlage: self._preis("bild", vorlage),
            bild_bestellen_mit=self._bild_bestellen_mit, vorlagen_moeglich=lambda: self.vorlagen,
            clip_preis=lambda *_: self._preis("clip"), clip_bestellen=self._clip_bestellen,
            nummer_suchen=self._suchen, stand=self._stand, laden=self._laden, lokal_laeuft=self._lokal_laeuft,
            lokal_bild=self._lokal_bild, lokal_freigeben=lambda: self.aufrufe.append("freigeben"),
            muster_bild=self._muster_bild, muster_clip=self._muster_clip, schlafen=self._schlafen,
            jetzt=lambda: self.uhr)

    def zahl(self, name: str) -> int:
        return self.aufrufe.count(name)

    def bezahltes(self) -> list[str]:
        return [name for name in self.aufrufe if name in BEZAHLTE_RUFE]

    def _merken(self, name: str, vorlage: Path | None) -> None:
        """Mit Vorlage steht hinter dem Namen des Rufs der ihrer Datei."""
        self.aufrufe.extend([name] if vorlage is None else [f"{name}_mit", vorlage.name])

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
        self.verglichen.append(motiv)
        return self.urteile.pop(0) if self.urteile else 0.3

    def _preis(self, art: str, vorlage: Path | None = None) -> float:
        self._merken(f"{art}_preis", vorlage)
        preis = self.preise[art]
        if isinstance(preis, Exception):
            raise preis
        return preis

    def _annehmen(self, art: str, prompt: str, vorlage: Path | None = None) -> dict:
        self._merken(f"{art}_bestellen", vorlage)
        eintrag = buch(self.lauf)[-1]
        fordern((eintrag["art"], eintrag["prompt"], eintrag["preis"]) == (art, prompt, self.preise[art])
                and (eintrag["zustand"], eintrag["nummer"]) == ("bestellt", None), "bestellt, aber nicht so im Buch")
        fordern(datetime.fromisoformat(eintrag["zeit"]) == self.uhr and "+00:00" in eintrag["zeit"], "falsche Zeit")
        fordern(self._beim_bestellen(), "beim Bestellen stimmt etwas nicht")
        self.geprueft += 1
        self.bestellt.append((art, prompt))
        self.geschickt.append(None if vorlage is None else vorlage.read_bytes())
        plan = self.geplant.get(len(self.bestellt), "fertig")
        self.uhr += timedelta(seconds=2)
        auftrag = {"nummer": f"auftrag-{len(self.konto) + 1}", "prompt": prompt, "zeit": self.uhr - self.vorlauf, "art": art,
                   "modell": medien.BILD_MODELL if art == "bild" else hf.MODELL,
                   "bytes": b"clip" if art == "clip" else
                   self.eigene_bilder.pop(0) if self.eigene_bilder else self._neues_bild(), "zustand": plan}
        fehler, angekommen = self.antworten.pop(0) if self.antworten else GLATT
        if plan == "unklar":
            fehler = hf.HfUnklar("Keine Nummer.")
        if angekommen:
            self.konto.append(auftrag)
        if fehler is not None:
            raise fehler
        return auftrag

    def _bild_bestellen(self, prompt: str, vorlage: Path | None = None) -> tuple[str | None, str | None]:
        auftrag = self._annehmen("bild", prompt, vorlage)
        nummer = auftrag["nummer"]
        return nummer, f"https://ablage.example/{nummer}" if auftrag["zustand"] == "fertig" else None

    def _bild_bestellen_mit(self, prompt: str, vorlage: Path) -> tuple[str | None, str | None]:
        fordern(vorlage.is_file(), "bestellt ohne Vorlagenbild")
        return self._bild_bestellen(prompt, vorlage)

    def _clip_bestellen(self, prompt: str, startbild: Path) -> str:
        fordern(startbild.is_file() and startbild.suffix == ".jpg", "Clip ohne Startbild")
        return self._annehmen("clip", prompt)["nummer"]

    def _suchen(self, prompt: str, seit_iso: str, modell: str) -> str | None:
        self.aufrufe.append("nummer_suchen")
        treffer = [a["nummer"] for a in self.konto if self.liste_sichtbar and a["zustand"] != "unklar"
                   and a["prompt"] == prompt and a["modell"] == modell and a["zeit"].isoformat()[:19] >= seit_iso[:19]]
        return treffer[0] if len(treffer) == 1 else None

    def _stand(self, nummer: str) -> dict:
        self.aufrufe.append("stand")
        auftrag = next(auftrag for auftrag in self.konto if auftrag["nummer"] == nummer)
        zustand = self.clip_zustand if auftrag["art"] == "clip" else auftrag["zustand"]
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
    assert welt.bezahltes() == []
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
    assert welt.bezahltes() == [] and film_ausgegeben(lauf) is None and kann_kosten(lauf) is False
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
    assert welt.bezahltes() == [] and zusammenfassung(andere)["film"] is None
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


# --- Bestellbuch Version 2 -----------------------------------------------------------------------


MOTIV_TEXT = "A tidy workbench seen from the front"
SUMME = "a" * 64
STIL = bildmotive.Stil("werkstatt-hell", "Clean product photo, soft light.", (), False)
# In der Form von Stufe 2, Feld fuer Feld ausgeschrieben: So liegen Buecher aelterer Laeufe auf der Platte
BUCH_V1: dict[str, Any] = {
    "version": 1,
    "bestellungen": [
        {"motiv": "0123456789abcdef", "art": "bild", "weg": "bezahlt", "zustand": "gescheitert", "preis": 2.0,
         "nummer": "auftrag-alt", "zeit": "2026-12-23T18:00:00+00:00", "prompt": "A quiet shelf. Candid photograph.",
         "modell": "nano_banana_2", "grund": "", "ladeversuche": 0, "pruefsumme": "",
         "datei": "medien/0123456789abcdef-1.jpg"},
        {"motiv": "fedcba9876543210", "art": "bild", "weg": "lokal", "zustand": "durchgefallen", "preis": 0,
         "nummer": None, "zeit": "2026-12-23T18:01:00+00:00", "prompt": "A quiet drawer. Candid photograph.",
         "modell": "", "grund": "Im Bild steht Schrift.", "ladeversuche": 0, "pruefsumme": "",
         "datei": "medien/fedcba9876543210-1.jpg"}],
    "hinweise": {"0123456789abcdef": {"bild": ["Die Bilderzeugung am PC läuft nicht."]}}}
FESTE_VORLAGE = {"motiv": None, "datei": "medien/vorlage.jpg", "pruefsumme": SUMME, "fest": True}


def neuer_eintrag(text: str = MOTIV_TEXT, vorlage: str = "", **felder: Any) -> dict[str, Any]:
    """Ein bezahlter, noch offener Eintrag der neuen Art."""
    motiv = bildmotive.schluessel(text, STIL.name, vorlage)
    return {"motiv": motiv, "art": "bild", "weg": "bezahlt", "zustand": "bestellt", "preis": 2.0,
            "nummer": f"auftrag-{motiv}", "zeit": "2026-12-29T12:00:00+00:00",
            "prompt": bildmotive.auftrag(text, STIL, "mit_vorlage" if vorlage else "vorlage"),
            "modell": medien.BILD_MODELL, "grund": "", "ladeversuche": 0, "pruefsumme": "",
            "datei": f"medien/{motiv}-1.jpg", "stil": STIL.name, "vorlage": vorlage, "dauer_s": 0, "szene": 1,
            "text": bildmotive.einheitlich(text)} | felder


def abgelegt(lauf: Lauf, eintrag: dict[str, Any], roh: bytes) -> dict[str, Any]:
    """Derselbe Eintrag, bestanden, und seine Datei liegt im Lauf."""
    lauf.pfad("medien").mkdir(exist_ok=True)
    lauf.pfad(eintrag["datei"]).write_bytes(roh)
    return eintrag | {"zustand": "bestanden", "pruefsumme": hashlib.sha256(roh).hexdigest()}


def als_vorlage(eintrag: dict[str, Any]) -> dict[str, Any]:
    return {"motiv": eintrag["motiv"], "datei": eintrag["datei"], "pruefsumme": eintrag["pruefsumme"], "fest": False}


def ganzes_buch(lauf: Lauf) -> dict[str, Any]:
    return json.loads((lauf.ordner / BUCH_DATEI).read_text(encoding="utf-8"))


def buch_setzen(lauf: Lauf, *eintraege: dict[str, Any], version: Any = 2, **felder: Any) -> None:
    lauf.pfad("medien").mkdir(exist_ok=True)
    lauf.schreiben_json(BUCH_DATEI, {"version": version, "bestellungen": list(eintraege), "hinweise": {}} | felder)


def beschaffung(lauf: Lauf, welt: Welt) -> medien._Beschaffung:
    daten = medien._buch_lesen(lauf)
    return medien._Beschaffung(lauf, welt.quellen(), daten, *medien._fassungen(lauf, daten), True)


def neuer_einschub(eintrag: dict[str, Any], text: str = MOTIV_TEXT) -> dict[str, Any]:
    return {"art": "bild", "motiv": text, medien.EINSCHUB_SCHLUESSEL: eintrag["motiv"]}


def bildmotiv(eintrag: dict[str, Any]) -> medien._Motiv:
    return medien._Motiv(eintrag["motiv"], 1, neuer_einschub(eintrag), True, False, True)


@pytest.fixture
def bildlauf_mit_vorlage(neu: Any) -> tuple[Lauf, dict[str, Any]]:
    """Ein Lauf, dessen erstes bestelltes Bild bestanden hat und seine Vorlage ist, und dieser Eintrag."""
    lauf, _ = neu(40)
    eintrag = abgelegt(lauf, neuer_eintrag(), b"vorlage")
    buch_setzen(lauf, eintrag, vorlage=als_vorlage(eintrag))
    return lauf, eintrag


def test_ein_buch_der_version_1_wird_gelesen_wie_bisher(neu: Any) -> None:
    lauf, _ = neu(20, [bild("a")])
    buch_setzen(lauf, **BUCH_V1)
    assert medien.bestellungen(lauf) == BUCH_V1["bestellungen"] and ausgegeben(lauf) == 2.0
    assert medien.vorlage(lauf) is None


def test_beschaffen_schreibt_ein_buch_der_version_1_wieder_so(neu: Any) -> None:
    lauf, welt = neu(20, [bild("a")])
    buch_setzen(lauf, **BUCH_V1)
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    daten = ganzes_buch(lauf)
    assert list(daten) == ["version", "bestellungen", "hinweise", "film"] and daten["version"] == 1
    assert daten["bestellungen"][:2] == BUCH_V1["bestellungen"] and len(daten["bestellungen"]) == 3
    assert list(daten["bestellungen"][2]) == ["motiv", "art", "weg", "zustand", "preis", "nummer", "zeit", "prompt",
                                              "modell", "grund", "ladeversuche", "pruefsumme", "datei"]
    assert daten["hinweise"] == BUCH_V1["hinweise"] and ausgegeben(lauf) == 4.0


@pytest.mark.parametrize("nur_vorlage", [False, True])
def test_version_2_bleibt_beim_schreiben_samt_unbekannten_feldern(neu: Any, nur_vorlage: bool) -> None:
    lauf, _ = neu(20)
    alte, neue = BUCH_V1["bestellungen"], [] if nur_vorlage else [neuer_eintrag(zuerst=SUMME)]
    vorlage = FESTE_VORLAGE if nur_vorlage else None
    buch_setzen(lauf, *alte, *neue, vorlage=vorlage)
    medien.bestand_eintragen(lauf, "regal", bild_bytes(1, 1920, 1080))
    daten = ganzes_buch(lauf)
    assert daten["version"] == 2 and daten["vorlage"] == medien.vorlage(lauf) == vorlage
    assert daten["bestellungen"][:-1] == [*alte, *neue]


def test_ohne_eintrag_der_neuen_art_ist_es_version_1(neu: Any) -> None:
    lauf, _ = neu(20)
    buch_setzen(lauf, *BUCH_V1["bestellungen"], vorlage=None)
    medien.bestand_eintragen(lauf, "regal", bild_bytes(1, 1920, 1080))
    daten = ganzes_buch(lauf)
    assert list(daten) == ["version", "bestellungen", "hinweise", "film"] and daten["version"] == 1


@pytest.mark.parametrize(("version", "felder"), [
    (3, {}), (0, {}), ("2", {}), (None, {}), (1, {"bestellungen": [neuer_eintrag()]}), (1, {"vorlage": FESTE_VORLAGE})],
    ids=["3", "0", "text", "keine", "neuer Eintrag in 1", "Vorlage in 1"])
def test_falsche_version_ist_ein_fehler(neu: Any, version: Any, felder: dict[str, Any]) -> None:
    lauf, _ = neu(20)
    buch_setzen(lauf, version=version, **felder)
    with pytest.raises(LaufFehler) as fehler:
        medien.bestellungen(lauf)
    assert str(fehler.value) == medien.SATZ_BUCH


@pytest.mark.parametrize(("feld", "wert"), [
    ("stil", None), ("stil", ""), ("stil", []), ("vorlage", "a" * 10), ("vorlage", None), ("vorlage", f"{SUMME}\n"),
    ("vorlage", "A" * 64), ("dauer_s", -1), ("dauer_s", True), ("dauer_s", 0.5), ("szene", 0), ("szene", "1"),
    ("szene", True), ("text", ""), ("text", 5)])
def test_solche_werte_gelten_bei_der_neuen_art_nicht(neu: Any, feld: str, wert: Any) -> None:
    lauf, _ = neu(20)
    buch_setzen(lauf, neuer_eintrag())
    assert len(medien.bestellungen(lauf)) == 1
    buch_setzen(lauf, neuer_eintrag() | {feld: wert})
    with pytest.raises(LaufFehler, match="Bestellbuch"):
        medien.bestellungen(lauf)


@pytest.mark.parametrize("feld", ["stil", "vorlage", "dauer_s", "szene", "text"])
def test_der_neuen_art_fehlt_kein_feld(neu: Any, feld: str) -> None:
    """Auch nicht ``stil``: Sonst gaelte der Eintrag als alt, und sein Motiv wuerde noch einmal bestellt."""
    lauf, _ = neu(20)
    eintrag = neuer_eintrag()
    del eintrag[feld]
    buch_setzen(lauf, eintrag)
    with pytest.raises(LaufFehler, match="Bestellbuch"):
        medien.bestellungen(lauf)


@pytest.mark.parametrize("felder", [
    {"datei": "vorlage.jpg"}, {"datei": "../medien/vorlage.jpg"}, {"datei": "medien/../vorlage.jpg"},
    {"datei": "medien/unter/vorlage.jpg"}, {"datei": "C:/medien/vorlage.jpg"}, {"datei": "medien\\vorlage.jpg"},
    {"datei": "medien/vorlage.mp4"}, {"datei": "medien/vorlage.jpg\n"}, {"datei": None}, {"pruefsumme": ""},
    {"pruefsumme": "a" * 10}, {"pruefsumme": None}, {"motiv": "x"}, {"motiv": 5}, {"motiv": "0" * 16},
    {"fest": 1}, {"fest": None}, {"fest": False}], ids=str)
def test_solche_vorlagen_gelten_nicht(neu: Any, felder: dict[str, Any]) -> None:
    """Eine feste Vorlage hat kein Motiv, eine bestellte immer: Sonst faende sie ihren eigenen Auftrag nicht."""
    lauf, _ = neu(20)
    buch_setzen(lauf, vorlage=FESTE_VORLAGE)
    assert medien.vorlage(lauf) == FESTE_VORLAGE
    ohne = {feld: wert for feld, wert in FESTE_VORLAGE.items() if feld not in felder}
    for kaputt in (FESTE_VORLAGE | felder, ohne, []):
        buch_setzen(lauf, vorlage=kaputt)
        with pytest.raises(LaufFehler, match="Bestellbuch"):
            medien.vorlage(lauf)


def schluessel_im_film(lauf: Lauf, text: str, bezug: str | None = None) -> tuple[str, str]:
    """Schluessel und Rolle, wie der Bildfilm sie aus dem Buch des Laufs nimmt."""
    return medien._schluessel_im_buch(medien._buch_lesen(lauf), text, STIL, bezug)


def test_das_vorlagenbild_behaelt_seinen_schluessel_wenn_es_vorlage_geworden_ist(bildlauf_mit_vorlage: Any) -> None:
    lauf, eintrag = bildlauf_mit_vorlage
    assert schluessel_im_film(lauf, MOTIV_TEXT) == (eintrag["motiv"], "vorlage")
    assert eintrag["motiv"] == bildmotive.schluessel(MOTIV_TEXT, STIL.name, "")


def test_schluessel_und_rolle_folgen_vorlage_und_bezug(bildlauf_mit_vorlage: Any) -> None:
    lauf, eintrag = bildlauf_mit_vorlage
    summe, anderes = eintrag["pruefsumme"], "A shelf full of boxes in soft light"
    mit = bildmotive.schluessel(anderes, STIL.name, summe)
    assert schluessel_im_film(lauf, anderes) == (mit, "mit_vorlage")
    assert schluessel_im_film(lauf, anderes, summe) == (mit, "bezug")      # gewollt derselbe Schluessel
    assert schluessel_im_film(lauf, MOTIV_TEXT, SUMME) == (
        bildmotive.schluessel(MOTIV_TEXT, STIL.name, SUMME), "bezug")
    with pytest.raises(ValueError):                             # so meldet ``_pruefsumme`` eine unlesbare Datei
        schluessel_im_film(lauf, MOTIV_TEXT, "")
    buch_setzen(lauf)
    assert schluessel_im_film(lauf, anderes) == (
        bildmotive.schluessel(anderes, STIL.name, ""), "vorlage")
    buch_setzen(lauf, vorlage=FESTE_VORLAGE)
    assert schluessel_im_film(lauf, MOTIV_TEXT) == (
        bildmotive.schluessel(MOTIV_TEXT, STIL.name, SUMME), "mit_vorlage")


def test_alte_und_neue_art_treffen_einander_nie() -> None:
    folie = bild("a", motiv=MOTIV_TEXT)
    rahmen = bildmotive.Stil(bildmotive.STIL_OHNE, medien.BILD_STIL, (), False)
    eintrag = neuer_eintrag(prompt=bildmotive.auftrag(MOTIV_TEXT, rahmen, "vorlage"))
    assert eintrag["prompt"].startswith(f"{MOTIV_TEXT}. {medien.BILD_STIL}")
    eigener = neuer_einschub(eintrag)
    assert medien.gehoert_zu(eintrag, eigener) and not medien.gehoert_zu(eintrag, folie)
    assert not medien.gehoert_zu(eintrag | {"motiv": bild_schluessel(folie)}, folie)
    assert not medien.gehoert_zu(neuer_eintrag(vorlage=SUMME), eigener)         # derselbe Text, ein anderes Bild
    alt = BUCH_V1["bestellungen"][0] | {"prompt": eintrag["prompt"]}
    assert medien.gehoert_zu(alt, folie) and not medien.gehoert_zu(alt, eigener)
    assert not medien.gehoert_zu(alt | {"motiv": eintrag["motiv"]}, eigener)


def test_folienfilm_bestellt_neben_einem_eintrag_der_neuen_art_wie_sonst(neu: Any) -> None:
    lauf, welt = neu(40, [bild("a", motiv=MOTIV_TEXT)])
    eintrag = abgelegt(lauf, neuer_eintrag(prompt=f"{MOTIV_TEXT}. {medien.BILD_STIL}"), bild_bytes(5))
    buch_setzen(lauf, eintrag)
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert len(welt.bestellt) == 1 and buch(lauf)[0] == eintrag and ganzes_buch(lauf)["version"] == 2


def test_kopieren_nimmt_neue_eintraege_und_vorlage_mit(neu: Any) -> None:
    lauf, _ = neu(40)
    eintrag = abgelegt(lauf, neuer_eintrag(zuerst=SUMME), b"vorlage")
    buch_setzen(lauf, *BUCH_V1["bestellungen"], eintrag, vorlage=als_vorlage(eintrag))
    fassung = vertonung(lauf)
    assert buch(fassung) == [*BUCH_V1["bestellungen"], eintrag] and medien.vorlage(fassung) == als_vorlage(eintrag)
    assert ganzes_buch(fassung)["version"] == 2 and film_im_buch(fassung) == lauf.kennung
    assert fassung.pfad(eintrag["datei"]).read_bytes() == b"vorlage"
    assert film_ausgegeben(fassung) == film_ausgegeben(lauf) == 4.0


def test_die_summe_zaehlt_beide_arten_in_allen_fassungen(neu: Any) -> None:
    stumm, _ = neu(40)
    eine, andere = vertonung(stumm), vertonung(stumm)
    gemeinsam, teurer = neuer_eintrag(), neuer_eintrag(vorlage=SUMME, preis=3.5)
    buch_setzen(stumm, **BUCH_V1)
    buch_setzen(eine, gemeinsam, film=stumm.kennung)
    buch_setzen(andere, BUCH_V1["bestellungen"][0], gemeinsam, teurer, film=stumm.kennung)
    assert [film_ausgegeben(lauf) for lauf in (stumm, eine, andere)] == [7.5] * 3
    assert [ausgegeben(lauf) for lauf in (stumm, eine, andere)] == [2.0, 2.0, 7.5]


def test_fassung_uebernimmt_eintrag_und_vorlage_auch_wenn_der_dateiname_vergeben_ist(neu: Any) -> None:
    stumm, welt = neu(40)
    fassung = vertonung(stumm)
    eintrag = abgelegt(stumm, neuer_eintrag(zuerst=SUMME), b"vorlage")
    buch_setzen(stumm, eintrag, vorlage=als_vorlage(eintrag))
    eigener = abgelegt(fassung, neuer_eintrag("Another shelf in soft light", datei=eintrag["datei"]), b"eigenes")
    buch_setzen(fassung, eigener, film=stumm.kennung)
    beschaffung(fassung, welt).uebernehmen(bildmotiv(eintrag))
    assert buch(fassung) == [eigener, eintrag | {"datei": f"medien/{eintrag['motiv']}-2.jpg"}]
    assert fassung.pfad(eigener["datei"]).read_bytes() == b"eigenes"
    assert medien.vorlage(fassung) == als_vorlage(eintrag) | {"datei": medien.VORLAGE_DATEI}
    assert fassung.pfad(medien.VORLAGE_DATEI).read_bytes() == b"vorlage"
    assert schluessel_im_film(fassung, MOTIV_TEXT) == (eintrag["motiv"], "vorlage")
    assert welt.bezahltes() == []


def test_die_vorlage_kommt_auch_ohne_ihr_motiv_und_ersetzt_keine_eigene(neu: Any) -> None:
    """Ohne sie haette jedes weitere Motiv der Fassung einen anderen Schluessel und wuerde noch einmal bezahlt."""
    stumm, welt = neu(40)
    ohne, mit = vertonung(stumm), vertonung(stumm)
    eintrag = abgelegt(stumm, neuer_eintrag(), b"vorlage")
    buch_setzen(stumm, eintrag, vorlage=als_vorlage(eintrag))
    beschaffung(ohne, welt).vorlage_uebernehmen()
    assert medien.vorlage(ohne)["pruefsumme"] == eintrag["pruefsumme"] and buch(ohne) == []
    buch_setzen(mit, vorlage=FESTE_VORLAGE, film=stumm.kennung)
    beschaffung(mit, welt).vorlage_uebernehmen()
    assert medien.vorlage(mit) == FESTE_VORLAGE and not mit.pfad(medien.VORLAGE_DATEI).exists()


def test_eine_verlorene_vorlage_wird_ohne_datei_eingetragen(neu: Any) -> None:
    """Wer sie braucht, haelt an der Pruefsumme an, statt eine zweite zu bestellen. Hat eine andere Fassung sie noch,
    kommt sie von dort."""
    stumm, welt = neu(40)
    fassung, dritte = vertonung(stumm), vertonung(stumm)
    eintrag = abgelegt(stumm, neuer_eintrag(), b"vorlage")
    buch_setzen(stumm, eintrag, vorlage=als_vorlage(eintrag))
    stumm.pfad(eintrag["datei"]).write_bytes(b"beschaedigt")
    beschaffung(fassung, welt).vorlage_uebernehmen()
    assert medien.vorlage(fassung)["pruefsumme"] == eintrag["pruefsumme"]
    assert not fassung.pfad(medien.VORLAGE_DATEI).exists()
    kopie = abgelegt(fassung, eintrag, b"vorlage")
    buch_setzen(fassung, kopie, vorlage=als_vorlage(kopie), film=stumm.kennung)
    beschaffung(dritte, welt).vorlage_uebernehmen()
    assert dritte.pfad(medien.VORLAGE_DATEI).read_bytes() == b"vorlage"


@pytest.mark.parametrize("zustand", ["bestellt", "durchgefallen"])
@pytest.mark.parametrize("verloren", [False, True])
def test_unbekannte_felder_kommen_auch_zu_einem_eigenen_eintrag(neu: Any, zustand: str, verloren: bool) -> None:
    stumm, welt = neu(40)
    fassung = vertonung(stumm)
    fremd = abgelegt(stumm, neuer_eintrag(zuerst=SUMME), b"bild")
    buch_setzen(stumm, fremd)
    if verloren:
        stumm.pfad(fremd["datei"]).unlink()
    eigener = neuer_eintrag(zustand=zustand, eigenes="bleibt")
    buch_setzen(fassung, eigener, film=stumm.kennung)
    beschaffung(fassung, welt).uebernehmen(bildmotiv(fremd))
    assert buch(fassung) == [(eigener if verloren else fremd) | {"zuerst": SUMME, "eigenes": "bleibt"}]


def test_unvollstaendiger_eintrag_kommt_nie_ins_buch(bildlauf_mit_vorlage: Any) -> None:
    lauf, _ = bildlauf_mit_vorlage
    vorher = lauf.pfad(BUCH_DATEI).read_bytes()
    eintrag = neuer_eintrag("A shelf full of boxes in soft light", vorlage=SUMME)
    del eintrag["szene"]
    for fehler in ({"bestellungen": [eintrag]}, {"vorlage": FESTE_VORLAGE | {"datei": "../vorlage.jpg"}}):
        b = beschaffung(lauf, Welt(lauf))
        b.buch.update(fehler)
        with pytest.raises(LaufFehler) as gemeldet:
            b.sichern()
        assert str(gemeldet.value) == medien.SATZ_EINTRAG and lauf.pfad(BUCH_DATEI).read_bytes() == vorher


@pytest.mark.parametrize("felder", [{}, {"stil": STIL.name}], ids=["keines", "nur stil"])
def test_was_spaeter_niemand_faende_wird_nicht_bestellt(neu: Any, monkeypatch: pytest.MonkeyPatch,
                                                        felder: dict[str, Any]) -> None:
    """Ein Eintrag zu einem Bildfilm-Motiv ohne die neuen Felder: Er gaelte als alt, und es wuerde neu bestellt."""
    lauf, welt = neu(40)
    b, bauen = beschaffung(lauf, welt), medien._Beschaffung.eintrag
    monkeypatch.setattr(medien._Beschaffung, "eintrag", lambda *angaben: bauen(*angaben) | felder)
    with pytest.raises(LaufFehler):
        b._bild_bezahlt(bildmotiv(neuer_eintrag()))
    assert welt.bestellt == [] and not lauf.pfad(BUCH_DATEI).exists()


def test_altes_buch_mit_allem_was_heute_gilt_laesst_sich_schreiben(neu: Any) -> None:
    lauf, _ = neu(20)
    alt, lokal = BUCH_V1["bestellungen"]
    eintraege = [alt | {"war_bestanden": True, "preis": 2, "nummer": None}, lokal | {"notiz": {"von": "Hand"}},
                 alt | {"motiv": "", "prompt": "", "nummer": "", "zustand": "nicht_bestellt"}]
    buch_setzen(lauf, *eintraege, version=1, vorlage=None)
    fassung = vertonung(lauf)                                   # ``kopieren`` traegt den Film nach
    medien.bestand_eintragen(lauf, "regal", bild_bytes(1, 1920, 1080))
    assert buch(fassung) == eintraege == buch(lauf)[:-1]
    assert [ganzes_buch(wo)["version"] for wo in (lauf, fassung)] == [1, 1]


@pytest.mark.parametrize("felder", [{"motiv": "0" * 16}, {"text": "another shelf."}, {"stil": "anders"},
                                    {"vorlage": SUMME}, {"dauer_s": 5}], ids=str)
def test_der_schluessel_eines_eintrags_passt_zu_seinen_feldern(neu: Any, felder: dict[str, Any]) -> None:
    lauf, _ = neu(20)
    buch_setzen(lauf, neuer_eintrag() | felder)
    with pytest.raises(LaufFehler, match="Bestellbuch"):
        medien.bestellungen(lauf)


def test_ein_leerer_schluessel_im_einschub_gilt_ueberall_als_neue_art() -> None:
    m = medien._Motiv("", 1, bild("a", **{medien.EINSCHUB_SCHLUESSEL: ""}), True, False, True)
    alt = BUCH_V1["bestellungen"][0] | {"motiv": bild_schluessel(m.einschub)}
    assert m.name("bild") == "" and not medien.gehoert_zu(alt, m.einschub)


@pytest.mark.parametrize("schaden", [None, b"beschaedigt"], ids=["fehlt", "beschaedigt"])
@pytest.mark.parametrize("woher", ["eigener Eintrag", "Vorlage der Fassung", "Eintrag der Fassung"])
def test_die_eigene_vorlage_wird_nur_mit_ihrer_pruefsumme_geheilt(neu: Any, woher: str, schaden: bytes | None) -> None:
    lauf, welt = neu(40)
    andere = vertonung(lauf)
    eintrag = abgelegt(andere, neuer_eintrag(), b"vorlage")
    falsche = abgelegt(andere, neuer_eintrag("Another shelf in soft light"), b"eine andere")
    vorlage = als_vorlage(eintrag) | {"datei": medien.VORLAGE_DATEI}
    lauf.pfad("medien").mkdir()
    if schaden is not None:
        lauf.pfad(medien.VORLAGE_DATEI).write_bytes(schaden)

    def heilen(eigene: list[dict], fremde: list[dict], fremde_vorlage: dict[str, Any]) -> bytes | None:
        buch_setzen(lauf, *eigene, vorlage=vorlage)
        buch_setzen(andere, *fremde, vorlage=fremde_vorlage, film=lauf.kennung)
        beschaffung(lauf, welt).vorlage_uebernehmen()
        assert medien.vorlage(lauf) == vorlage and buch(lauf) == eigene
        datei = lauf.pfad(medien.VORLAGE_DATEI)
        return datei.read_bytes() if datei.exists() else None

    assert heilen([], [falsche], als_vorlage(falsche)) == schaden               # die einzige andere heilt nicht
    if woher == "eigener Eintrag":
        assert heilen([abgelegt(lauf, eintrag, b"vorlage")], [falsche], als_vorlage(falsche)) == b"vorlage"
    elif woher == "Vorlage der Fassung":
        assert heilen([], [falsche], als_vorlage(eintrag)) == b"vorlage"
    else:
        assert heilen([], [falsche, eintrag], als_vorlage(falsche)) == b"vorlage"


def test_geheilt_wird_neben_dem_neu_geladenen_bild_der_vorlage(neu: Any) -> None:
    """Das bezahlte Bild kam mit anderen Bytes wieder: Es bleibt, die Vorlage liegt danach in ihrer eigenen Datei."""
    lauf, welt = neu(40)
    andere = vertonung(lauf)
    alt = abgelegt(andere, neuer_eintrag(), b"vorlage")
    buch_setzen(andere, alt, vorlage=als_vorlage(alt), film=lauf.kennung)
    geladen = abgelegt(lauf, neuer_eintrag(), b"neu geladen")
    buch_setzen(lauf, geladen, vorlage=als_vorlage(alt))
    beschaffung(lauf, welt).vorlage_uebernehmen()
    assert medien.vorlage(lauf) == als_vorlage(alt) | {"datei": medien.VORLAGE_DATEI}
    assert lauf.pfad(medien.VORLAGE_DATEI).read_bytes() == b"vorlage"
    assert buch(lauf) == [geladen] and lauf.pfad(geladen["datei"]).read_bytes() == b"neu geladen"


def test_ein_muster_ist_nie_die_vorlage_einer_anderen_fassung(neu: Any) -> None:
    stumm, welt = neu(40)
    fassung = vertonung(stumm)
    muster = abgelegt(stumm, neuer_eintrag(weg="muster", preis=0, nummer=None), b"muster")
    buch_setzen(stumm, muster, vorlage=als_vorlage(muster))
    beschaffung(fassung, welt).vorlage_uebernehmen()
    assert not fassung.pfad(BUCH_DATEI).exists()
    echt = abgelegt(stumm, neuer_eintrag(datei=f"medien/{muster['motiv']}-2.jpg"), b"echt")
    buch_setzen(stumm, muster, echt, vorlage=als_vorlage(echt))         # derselbe Schluessel, danach echt bestellt
    beschaffung(fassung, welt).vorlage_uebernehmen()
    assert medien.vorlage(fassung)["pruefsumme"] == echt["pruefsumme"]


def test_bilder_unter_einer_fremden_vorlage_zaehlen_aber_treffen_nicht(neu: Any) -> None:
    eine, welt = neu(40)
    andere = vertonung(eine)
    zweites = "A shelf full of boxes in soft light"
    buecher = []
    for lauf, erstes, roh in ((eine, MOTIV_TEXT, b"eine"), (andere, "A drawer with tools seen from above", b"andere")):
        vorlage = abgelegt(lauf, neuer_eintrag(erstes), roh)
        mit = abgelegt(lauf, neuer_eintrag(zweites, vorlage["pruefsumme"]), roh + b" mit")
        buch_setzen(lauf, vorlage, mit, vorlage=als_vorlage(vorlage), film=eine.kennung)
        buecher.append([vorlage, mit])
    schluessel, rolle = schluessel_im_film(eine, zweites)
    assert (schluessel, rolle) == (buecher[0][1]["motiv"], "mit_vorlage") and schluessel != buecher[1][1]["motiv"]
    b = beschaffung(eine, welt)
    for text in (MOTIV_TEXT, zweites):
        motiv = schluessel_im_film(eine, text)[0]
        einschub_neu = {"art": "bild", "motiv": text, medien.EINSCHUB_SCHLUESSEL: motiv}
        m = medien._Motiv(motiv, 1, einschub_neu, True, False, True)
        b.uebernehmen(m)
        assert [e["motiv"] for e in medien._versuche_im_film(eine, b.buch, b.andere, einschub_neu, "bild")] == [motiv]
    assert [buch(eine), buch(andere)] == buecher and medien.vorlage(eine) == als_vorlage(buecher[0][0])
    assert film_ausgegeben(eine) == film_ausgegeben(andere) == 8.0 and ausgegeben(eine) == 4.0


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


AUFTRAG = json.dumps({"id": "abc-123456", "result_url": "https://x.example/1.png"})
HILFE = ("Media flags: --image-references, --video-references, --audio-references, --start-image, --end-image.\n"
         "Short aliases: --image, --video, --audio.\n")


@pytest.fixture
def vorlagenbild(tmp_path: Path) -> Path:
    datei = tmp_path / "vorlage.jpg"
    datei.write_bytes(bild_bytes(1))
    return datei


def test_das_vorlagenbild_steht_als_schalter_vor_json(programm: dict[str, Any], vorlagenbild: Path) -> None:
    programm["antwort"] = 0, '{"credits": 2}'
    assert Quellen.echt().bild_preis_mit("A tidy workbench.", vorlagenbild) == 2
    rahmen = ["nano_banana_2", "--prompt=A tidy workbench.", "--aspect_ratio", "16:9", "--image-references",
              str(vorlagenbild)]
    assert programm["args"] == ["generate", "cost", *rahmen, "--json"] and programm["zeitlimit_s"] == hf.ZEIT_KURZ_S
    programm["antwort"] = 0, AUFTRAG
    assert Quellen.echt().bild_bestellen_mit("A tidy workbench.", vorlagenbild) == (
        "abc-123456", "https://x.example/1.png")
    assert programm["args"] == ["generate", "create", *rahmen, "--wait", "--json"]
    assert programm["zeitlimit_s"] == medien.BILD_ZEITLIMIT_S


def test_der_pfad_der_vorlage_ist_nie_ein_schalter(programm: dict[str, Any], tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    name = "--wait nicht.jpg"
    Path(name).write_bytes(bild_bytes(1))
    for ruf, antwort in ((medien._bild_preis_mit, '{"credits": 2}'), (medien._bild_bestellen_mit, AUFTRAG)):
        programm["antwort"] = 0, antwort
        ruf("x", Path(name))
        args = programm["args"]
        assert args[args.index(medien.VORLAGEN_SCHALTER) + 1] == str(tmp_path / name)


@pytest.mark.parametrize("antwort", [(1, '{"credits": 2}'), (0, "[]"), (0, ""), hf.HfFehler("Zeitlimit")])
def test_preis_mit_vorlage_ohne_brauchbare_antwort(programm: dict[str, Any], vorlagenbild: Path, antwort: Any) -> None:
    programm["antwort"] = antwort
    with pytest.raises(hf.HfFehler):
        medien._bild_preis_mit("x", vorlagenbild)


@pytest.mark.parametrize("antwort", [(0, ""), (1, "{}"), (0, "[]"), (0, '{"id": 5}'), hf.HfFehler("Zeitlimit")])
def test_mit_vorlage_ist_nach_dem_start_alles_unklar(programm: dict[str, Any], vorlagenbild: Path,
                                                     antwort: Any) -> None:
    programm["antwort"] = antwort
    with pytest.raises(hf.HfUnklar):
        medien._bild_bestellen_mit("x", vorlagenbild)
    assert "args" in programm


@pytest.mark.parametrize("fehlt", ["programm", "datei", "ordner statt datei"])
def test_mit_vorlage_vor_dem_start_sicher_nicht_bestellt(programm: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
                                                         vorlagenbild: Path, fehlt: str) -> None:
    def kein_programm() -> str:
        raise hf.HfFehler("Das Programm fehlt.")

    programm["antwort"] = 0, AUFTRAG
    if fehlt == "programm":
        monkeypatch.setattr(hf, "programm", kein_programm)
    else:
        vorlagenbild.unlink()
    if fehlt == "ordner statt datei":
        vorlagenbild.mkdir()
    with pytest.raises(hf.HfFehler) as gefangen:
        medien._bild_bestellen_mit("x", vorlagenbild)
    assert not isinstance(gefangen.value, hf.HfUnklar) and "args" not in programm
    assert vorlagenbild.name not in gefangen.value.grund


def test_vorlagen_sind_moeglich_wenn_die_hilfe_den_schalter_nennt(programm: dict[str, Any]) -> None:
    programm["antwort"] = 0, HILFE
    assert Quellen.echt().vorlagen_moeglich() is True
    assert programm["args"] == ["generate", "create", "nano_banana_2", "--help"]
    assert programm["zeitlimit_s"] == hf.ZEIT_KURZ_S


@pytest.mark.parametrize("antwort", [
    (0, "--prompt  --aspect_ratio"), (0, "--image-references-max"), (0, "--no--image-references"), (0, "--image")])
def test_ohne_schalter_in_der_hilfe_sind_vorlagen_nicht_moeglich(programm: dict[str, Any], antwort: Any) -> None:
    programm["antwort"] = antwort
    assert medien._vorlagen_moeglich() is False


@pytest.mark.parametrize("antwort", [
    (0, ""), (1, HILFE), hf.HfFehler("Das Programm fehlt."), hf.HfFehler("Nicht rechtzeitig geantwortet."),
    OSError("weg")])
def test_ohne_brauchbare_hilfe_ist_der_schalter_nur_unbekannt(programm: dict[str, Any], antwort: Any) -> None:
    programm["antwort"] = antwort
    assert medien._vorlagen_moeglich() is None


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
        for name in ("bild_preis", "bild_bestellen", "bild_preis_mit", "bild_bestellen_mit", "clip_preis",
                     "clip_bestellen", "nummer_suchen", "stand", "laden", "lokal_laeuft", "lokal_bild",
                     "lokal_freigeben", "schlafen"):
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

    def _annehmen(self, art: str, prompt: str, vorlage: Path | None = None) -> dict:
        motiv, da = buch(self.lauf)[-1]["motiv"], [a["nummer"] for a in self.konto if a["art"] == art]
        fordern(motiv not in map(self._motiv_zu, da) or art == "bild" and motiv in self.erlaubt,
                "ohne Grund noch einmal bestellt")
        self.antworten = [self.wuerfel.choice([GLATT, GLATT, GLATT, (hf.HfUnklar("x"), True), (OSError("x"), True),
                                               (hf.HfUnklar("x"), False), (hf.HfFehler("x"), False)])]
        return super()._annehmen(art, prompt, vorlage)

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


# --- Bestellte Bilder im Bildfilm ----------------------------------------------------------------


MOTIV_A, MOTIV_B = MOTIV_TEXT, "A steel shelf with folded cloths"
MOTIV_C = "A row of hand tools on a wooden wall"
AENDERUNG = "The top drawer stands open"
VORLAGE_ZUERST = ["bild_preis", "bild_bestellen"]
MIT_VORLAGE = ["bild_preis_mit", "bild_bestellen_mit"]


def plaene_setzen(lauf: Lauf, texte: dict[int, str | None], bezug: dict[int, int] | None = None,
                  gebaut: tuple[int, ...] = ()) -> None:
    """Je Nummer eine Szene mit ihrem Motiv, ``None``: das Bild ``regal`` aus dem Bestand; ``bezug``: Nummer auf
    Nummer; ``gebaut``: die Szenen mit Clip."""
    zeilen = [{"nr": nr, "runde": 0, "clip": {"datei": "x"} if nr in gebaut else None, "bisher": None,
               "text": szene_bild(nr, "regal", motiv_text=text, bezug=(bezug or {}).get(nr))}
              for nr, text in sorted(texte.items())]
    lauf.aendern(lambda stand: stand.update(szenen=zeilen))


@pytest.fixture
def welt() -> Welt:
    return Welt(None)                                           # type: ignore[arg-type]    # den Lauf setzt der Test


@pytest.fixture
def bildlauf_bestellt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, welt: Welt) -> Callable[..., Lauf]:
    """Ein Bildfilm mit Credits bis zum Bauen; ``vorgabe`` ergaenzt seine Vorgaben."""
    def anlegen(texte: dict[int, str | None], bezug: dict[int, int] | None = None, credits: int = 40,
                **vorgabe: Any) -> Lauf:
        lauf = bildlauf(tmp_path, monkeypatch, credits=credits)
        lauf.schreiben_json("vorgaben.json", lauf.lesen_json("vorgaben.json") | vorgabe)
        plaene_setzen(lauf, texte, bezug)
        welt.lauf = lauf
        return lauf

    return anlegen


def holen(lauf: Lauf, welt: Welt, *, mit_kosten: bool = True) -> list[str]:
    """Ein Durchgang; zurueck kommt, was er beim Bilddienst Bezahltes rief. Den PC fragt der Bildfilm nie."""
    welt.lauf = lauf
    welt.aufrufe.clear()
    medien.bilder_beschaffen(lauf, welt.quellen(), mit_kosten=mit_kosten)
    assert not {"lokal_laeuft", "lokal_bild", "freigeben"} & set(welt.aufrufe)
    return welt.bezahltes()


def zu_szene(lauf: Lauf, nr: int) -> list[dict]:
    return [eintrag for eintrag in buch(lauf) if eintrag.get("szene") == nr]


def zeigt(lauf: Lauf, *nummern: int) -> list[str]:
    return [medien.szenenbild(lauf, nr).art for nr in nummern]


def andere_fassung(stumm: Lauf) -> Lauf:
    """Eine Vertonung des Bildfilms, wie ``vertonen.anlegen`` sie hinterlaesst: alles kopiert, nichts gebaut."""
    neu = Lauf.anlegen(replace(stumm.daten, stimme="setup"))
    neu.schreiben_json("vorgaben.json", stumm.lesen_json("vorgaben.json"))
    kopieren(stumm, neu)
    szenen = [zeile | {"clip": None} for zeile in stumm.stand()["szenen"]]
    neu.aendern(lambda stand: stand.update(vertont_von=stumm.kennung, szenen=szenen))
    return neu


def pixel_anders(eines: Path, anderes: Path) -> float:
    """Der Anteil der Pixel, die sich deutlich unterscheiden."""
    with Image.open(eines) as a, Image.open(anderes) as b:
        assert a.size == b.size
        werte = ImageChops.difference(a.convert("L"), b.convert("L")).histogram()
    return sum(werte[40:]) / sum(werte)


def test_die_vorlage_wird_zuerst_und_allein_bestellt(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B, 3: MOTIV_C})
    welt.bild_bleibt_offen(1)                                   # der Dienst antwortet auf das erste Bild noch nicht
    assert holen(lauf, welt) == VORLAGE_ZUERST and medien.vorlage(lauf) is None
    assert holen(lauf, welt) == [] and medien.szenenbild(lauf, 2).datei is None
    welt.konto[0]["zustand"] = "fertig"
    assert holen(lauf, welt) == MIT_VORLAGE * 2 and zeigt(lauf, 1, 2, 3) == ["bestellt"] * 3
    assert medien.vorlage(lauf)["motiv"] == zu_szene(lauf, 1)[0]["motiv"]


def test_die_kleinste_szene_ohne_bezug_wird_vorlage(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: None, 2: AENDERUNG, 3: MOTIV_B, 4: MOTIV_C}, {2: 1})
    assert holen(lauf, welt) == VORLAGE_ZUERST + MIT_VORLAGE
    assert [e["szene"] for e in buch(lauf) if e["weg"] == "bezahlt"] == [3, 4]      # Szene 2: Das Regal fehlt im Lauf
    assert medien.vorlage(lauf)["datei"] == zu_szene(lauf, 3)[0]["datei"]


def test_jede_bestellung_steht_vor_dem_aufruf_im_buch(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    welt.beim_bestellen(lambda: [e["zustand"] for e in medien.bestellungen(lauf)][-1] == medien.BESTELLT)
    holen(lauf, welt)
    assert welt.geprueft == 2 and welt.aufrufe.count("bild_bestellen_mit") == 1


def test_ein_auftrag_traegt_schluessel_szene_stil_und_vorlage(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG}, {3: 2})
    holen(lauf, welt)
    stil = bildmotive.Stil(bildmotive.STIL_OHNE, medien.BILD_STIL, (), False)
    eins, zwei, drei = buch(lauf)
    for eintrag, text, davor, rolle in ((eins, MOTIV_A, "", "vorlage"),
                                        (zwei, MOTIV_B, eins["pruefsumme"], "mit_vorlage"),
                                        (drei, AENDERUNG, zwei["pruefsumme"], "bezug")):
        assert eintrag["motiv"] == bildmotive.schluessel(text, stil.name, davor)
        assert (eintrag["vorlage"], eintrag["stil"], eintrag["dauer_s"]) == (davor, stil.name, 0)
        assert eintrag["text"] == bildmotive.einheitlich(text) and eintrag["preis"] == BILD_PREIS
        assert eintrag["prompt"] == bildmotive.auftrag(text, stil, rolle)
    assert [e["szene"] for e in (eins, zwei, drei)] == [1, 2, 3]
    dateien = [lauf.pfad(e["datei"]).read_bytes() for e in (eins, zwei)]
    assert welt.geschickt == [None, *dateien]                   # der Reihe nach: nichts, die Vorlage, das Bezugsbild
    assert welt.verglichen == [MOTIV_A, MOTIV_B]                # der Text einer Aenderung beschreibt das Bild nicht


@pytest.mark.parametrize("wie", ["gescheitert", "unklar", "offen"])
def test_ohne_ergebnis_keine_zweite_bestellung_und_ersatz(bildlauf_bestellt: Any, welt: Welt, wie: str) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    welt.geplant[2] = wie
    gerufen = [name for _ in range(3) for name in [*holen(lauf, welt), *welt.aufrufe]]
    assert len(welt.bestellt) == 2 and ("nummer_suchen" in gerufen) is (wie == "unklar")
    bild = medien.szenenbild(lauf, 2)
    assert (bild.art, bild.datei) == ("ersatz", medien.vorlage(lauf)["datei"])
    assert bild.grund == {"gescheitert": medien.SATZ_GESCHEITERT, "unklar": medien.SATZ_NICHT_ZU_FINDEN,
                          "offen": medien.SATZ_OFFEN}[wie]
    assert set(medien.gesperrte_motive(lauf)) == {2}
    assert ("das Bild für Szene 2" in medien.steht_aus(lauf)) is (wie == "offen")
    assert wie == "offen" or medien.steht_aus(lauf) == ""


def test_es_steht_aus_was_eine_offene_szene_noch_braucht(bildlauf_bestellt: Any, welt: Welt) -> None:
    """Auch das Bezugsbild einer gebauten Szene, das neu geladen wird, aber nichts, was niemand mehr zeigt."""
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG}, {3: 2})
    welt.bild_bleibt_offen(2)
    holen(lauf, welt)
    satz = medien.steht_aus(lauf)
    assert "Szene 2" in satz and "Szene 1" not in satz and "Szene 3" not in satz
    assert "bestellt nichts davon noch einmal" in satz and "neuer Lauf" in satz and medien.SATZ_AUSWEG not in satz
    welt.konto[1]["zustand"] = "fertig"
    assert holen(lauf, welt) == MIT_VORLAGE and medien.steht_aus(lauf) == ""
    lauf.pfad(zu_szene(lauf, 2)[0]["datei"]).unlink()
    welt.konto[1]["zustand"] = "laeuft"
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_B, 3: "The lamp is lit"}, {3: 2}, gebaut=(1, 2))
    assert holen(lauf, welt) == [] and "Szene 2" in medien.steht_aus(lauf)
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_B, 3: MOTIV_C}, gebaut=(1, 2))
    assert holen(lauf, welt) == MIT_VORLAGE and medien.steht_aus(lauf) == ""


def test_vor_einem_vorhandenen_bezugsbild_steht_nichts_aus(bildlauf_bestellt: Any, welt: Welt) -> None:
    """Szene 4 aendert das Bild von Szene 3, und das ist da; auf das von Szene 2 wartet dafuer niemand."""
    texte = {1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG}
    lauf = bildlauf_bestellt(texte, {3: 2})
    holen(lauf, welt)
    lauf.pfad(zu_szene(lauf, 2)[0]["datei"]).unlink()
    welt.konto[1]["zustand"] = "laeuft"
    welt.scheitert(4)
    plaene_setzen(lauf, texte | {4: "The lamp is lit"}, {3: 2, 4: 3}, gebaut=(1, 2, 3))
    assert holen(lauf, welt) == MIT_VORLAGE and zeigt(lauf, 3, 4) == ["bestellt", "ersatz"]
    assert zu_szene(lauf, 2)[0]["zustand"] == "bestellt" and medien.steht_aus(lauf) == ""


@pytest.mark.parametrize("wo", ["hier", "in einer anderen Fassung"])
def test_nach_dem_offenen_auftrag_einer_gebauten_bezugsszene_wird_nachgesehen(bildlauf_bestellt: Any, welt: Welt,
                                                                              wo: str) -> None:
    """Szene 2 wurde mit Ersatz gebaut, erst danach ist ihr Auftrag zu finden. Nur nachsehen, nie noch einmal
    bestellen; kommt das Bild, laesst sich seine Aenderung in Szene 3 bestellen."""
    lauf = bildlauf_bestellt({1: MOTIV_A})
    holen(lauf, welt)
    dran = lauf if wo == "hier" else andere_fassung(lauf)
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_B}, gebaut=(1,))
    welt.bild_bleibt_offen(2)
    holen(lauf, welt)
    plaene_setzen(dran, {1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG}, {3: 2}, gebaut=(1, 2))
    for mit_kosten in (False, True):
        assert holen(dran, welt, mit_kosten=mit_kosten) == [] and "stand" in welt.aufrufe
        assert "das Bild für Szene 2" in medien.steht_aus(dran)
    welt.konto[1]["zustand"] = "fertig"
    assert holen(dran, welt) == MIT_VORLAGE and medien.steht_aus(dran) == "" and len(welt.bestellt) == 3
    assert zeigt(dran, 2, 3) == ["bestellt"] * 2 and AENDERUNG in welt.bestellt[-1][1]


def test_auch_ein_auftrag_zu_einem_frueheren_bezug_haelt_nicht_fuer_immer(bildlauf_bestellt: Any,
                                                                          welt: Welt) -> None:
    """Derselbe Text wurde als Aenderung von Szene 2 bestellt. Sein Bild gehoert nicht zu Szene 3, wie sie jetzt ist."""
    texte = {1: MOTIV_A, 2: MOTIV_C, 3: MOTIV_B}
    lauf = bildlauf_bestellt(texte, {3: 2})
    welt.bild_bleibt_offen(3)
    holen(lauf, welt)
    plaene_setzen(lauf, texte | {4: AENDERUNG}, {4: 3}, gebaut=(1, 2, 3))
    assert holen(lauf, welt) == [] and "das Bild für Szene 3" in medien.steht_aus(lauf)
    welt.konto[2]["zustand"] = "fertig"
    assert holen(lauf, welt) == [] and medien.steht_aus(lauf) == "" == medien.noch_bestellbar(lauf)
    assert zeigt(lauf, 3, 4) == ["ersatz"] * 2


def test_scheitert_der_offene_auftrag_der_bezugsszene_geht_es_mit_ersatz_weiter(bildlauf_bestellt: Any,
                                                                               welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    welt.bild_bleibt_offen(2)
    holen(lauf, welt)
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG}, {3: 2}, gebaut=(1, 2))
    welt.konto[1]["zustand"] = "gescheitert"
    assert holen(lauf, welt) == [] and medien.steht_aus(lauf) == "" == medien.noch_bestellbar(lauf)
    assert medien.szenenbild(lauf, 3).grund == medien.SATZ_BEZUG_FEHLT.format(nr=2)
    assert medien.bilder_offen(lauf) is False


def ausfall(lauf: Lauf, welt: Welt, wie: str) -> str:
    """Ab jetzt faellt das Bestellen aus; zurueck kommt, was der Halt dazu sagt."""
    if wie == "preis":
        welt.preise["bild"] = hf.HfFehler("nein")
        return medien.SATZ_PREIS
    if wie == "nicht_bestellt":
        welt.antworten = [(hf.HfFehler("nein"), False)] * 9
        return medien.SATZ_NICHT_BESTELLT
    fremd = lauf.ordner.parent / "20260101-0000-abcd"
    (fremd / "medien").mkdir(parents=True)
    (fremd / BUCH_DATEI).write_text("{", encoding="utf-8")
    return medien.SATZ_UNKLAR.format(kennung=fremd.name)


@pytest.mark.parametrize("wie", ["preis", "nicht_bestellt", "gesperrt"])
def test_noch_bestellbar_ist_was_nur_gerade_nicht_ging(bildlauf_bestellt: Any, welt: Welt, wie: str) -> None:
    """Szene 3 fehlt nur, weil Szene 2 fehlt; genannt wird die fruehere. Szene 4 hat denselben Grund wie Szene 2."""
    lauf = bildlauf_bestellt({1: MOTIV_A})
    holen(lauf, welt)
    grund, preis = ausfall(lauf, welt, wie), BILD_PREIS
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG, 4: MOTIV_C}, {3: 2})
    for _ in range(2):
        holen(lauf, welt)
        satz = medien.noch_bestellbar(lauf)
        assert f"Szene 2, 4: {grund}" in satz and satz.count(grund) == 1
        assert "Szene 1" not in satz and "Szene 3" not in satz and "Fortsetzen" in satz
        # Liegt es am Dienst, steht der Ausweg da; eine unlesbare Fassung nennt ihren eigenen
        assert satz.endswith(medien.SATZ_DIENST_PRUEFEN) is (wie != "gesperrt")
        assert ("Anmeldung" in satz and "neuer Lauf" in satz) is (wie != "gesperrt")
        assert medien.steht_aus(lauf) == "" and zeigt(lauf, 1, 2, 3, 4) == ["bestellt"] + ["ersatz"] * 3
    welt.preise["bild"], welt.antworten = preis, []
    if wie == "gesperrt":
        (lauf.ordner.parent / "20260101-0000-abcd" / BUCH_DATEI).unlink()
        (lauf.ordner.parent / "20260101-0000-abcd" / "medien").rmdir()
        (lauf.ordner.parent / "20260101-0000-abcd").rmdir()
    assert holen(lauf, welt) == MIT_VORLAGE * 3 and medien.noch_bestellbar(lauf) == ""


@pytest.mark.parametrize("wie", ["gescheitert", "unklar", "durchgefallen", "rest"])
def test_was_endgueltig_fehlt_ist_nicht_mehr_bestellbar(bildlauf_bestellt: Any, welt: Welt, wie: str) -> None:
    """Auch nicht die Abwandlung davon: Ihr Bezugsbild ist selbst Ersatz."""
    lauf = bildlauf_bestellt({1: MOTIV_A}, credits=3 if wie == "rest" else 40)
    holen(lauf, welt)
    if wie == "durchgefallen":
        welt.urteile = [0.1, 0.1]
    elif wie != "rest":
        welt.geplant[2] = wie
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG}, {3: 2})
    holen(lauf, welt)
    assert zeigt(lauf, 1, 2, 3) == ["bestellt", "ersatz", "ersatz"]
    assert medien.noch_bestellbar(lauf) == "" and medien.steht_aus(lauf) == ""


def test_ist_der_deckel_ausgeschoepft_ist_nichts_mehr_bestellbar(bildlauf_bestellt: Any, welt: Welt) -> None:
    """Auch wenn die Preisfrage gerade ausfiel: Bezahlen ginge ohnehin nicht mehr."""
    lauf = bildlauf_bestellt({1: MOTIV_A}, credits=2)
    holen(lauf, welt)
    ausfall(lauf, welt, "preis")
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_B})
    holen(lauf, welt)
    assert zeigt(lauf, 2) == ["ersatz"] and medien.noch_bestellbar(lauf) == ""


def test_im_trockenlauf_ist_nichts_bestellbar(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A})
    assert medien.noch_bestellbar(lauf) != ""
    lauf.aendern(lambda stand: stand.update(trocken=True))
    assert medien.noch_bestellbar(lauf) == ""


def test_die_vorlage_steht_aus_oder_ist_nicht_zu_finden(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    welt.unklar(1)
    assert holen(lauf, welt) == VORLAGE_ZUERST
    assert medien.steht_aus(lauf) == f"{medien.SATZ_VORLAGE_NICHT_ZU_FINDEN} {medien.SATZ_AUSWEG}"
    welt.konto[0]["zustand"] = "laeuft"                         # jetzt fuehrt ihn die Liste
    assert holen(lauf, welt) == [] and "das Bild für Szene 1" in medien.steht_aus(lauf)
    welt.konto[0]["zustand"] = "fertig"
    assert holen(lauf, welt) == MIT_VORLAGE and medien.steht_aus(lauf) == ""


def test_auch_eine_verlorene_vorlage_steht_aus(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A})
    holen(lauf, welt)
    lauf.pfad(medien.vorlage(lauf)["datei"]).unlink()
    welt.konto[0]["zustand"] = "laeuft"
    plaene_setzen(lauf, {1: MOTIV_C})
    assert holen(lauf, welt) == [] and "das Vorlagenbild (Szene 1)" in medien.steht_aus(lauf)
    welt.konto[0]["zustand"] = "fertig"
    assert holen(lauf, welt) == MIT_VORLAGE and medien.steht_aus(lauf) == ""


@pytest.mark.parametrize("wie", ["gescheitert", "unklar"])
def test_die_sperre_haengt_am_text_im_ganzen_film(bildlauf_bestellt: Any, welt: Welt, wie: str) -> None:
    """Ein anderer Bezug, eine andere Szene und eine andere Fassung geben denselben Text nicht wieder frei."""
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    welt.geplant[2] = wie
    holen(lauf, welt)
    fast_gleich = f"  {MOTIV_B.upper()}. "
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_C, 3: fast_gleich, 4: MOTIV_B}, {3: 2})
    assert holen(lauf, welt) == MIT_VORLAGE and welt.bestellt[-1][1].count(MOTIV_C) == 1
    assert ("nummer_suchen" in welt.aufrufe) is (wie == "unklar")
    assert zeigt(lauf, 2, 3, 4) == ["bestellt", "ersatz", "ersatz"]
    assert set(medien.gesperrte_motive(lauf)) == {2, 3, 4}
    fassung = andere_fassung(lauf)
    assert holen(fassung, welt) == [] and set(medien.gesperrte_motive(fassung)) == {2, 3, 4}


def test_die_sperre_gilt_auch_aus_einer_anderen_fassung(bildlauf_bestellt: Any, welt: Welt) -> None:
    """Die andere bestellte erst, als diese ihr Buch schon hatte."""
    stumm = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_C, 3: MOTIV_B})
    fassung = andere_fassung(stumm)
    welt.scheitert(3)
    holen(stumm, welt)
    assert set(medien.gesperrte_motive(fassung)) == {3}
    plaene_setzen(fassung, {1: MOTIV_A, 2: MOTIV_C, 3: MOTIV_B}, {3: 2})
    assert holen(fassung, welt) == [] and zeigt(fassung, 1, 2, 3) == ["bestellt", "bestellt", "ersatz"]


def test_kommt_ein_offenes_bild_doch_noch_an_ist_der_text_wieder_frei(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_C, 3: MOTIV_B})
    welt.bild_bleibt_offen(3)
    holen(lauf, welt)
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_C, 3: MOTIV_B}, {3: 2})   # derselbe Text, jetzt als Aenderung von Szene 2
    assert holen(lauf, welt) == [] and zeigt(lauf, 3) == ["ersatz"]
    welt.konto[2]["zustand"] = "fertig"
    assert holen(lauf, welt) == MIT_VORLAGE and set(medien.gesperrte_motive(lauf)) == set()
    assert zeigt(lauf, 3) == ["bestellt"] and len(zu_szene(lauf, 3)) == 2


def test_ein_zweiter_durchgang_bestellt_und_fragt_nichts(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG}, {3: 2})
    holen(lauf, welt)
    vorher = ganzes_buch(lauf)
    assert holen(lauf, welt) == [] and welt.aufrufe == [] and ganzes_buch(lauf) == vorher
    assert zeigt(lauf, 1, 2, 3) == ["bestellt"] * 3 and film_ausgegeben(lauf) == 6


def test_eine_vertonung_bestellt_nichts_und_zeigt_dieselben_bilder(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG}, {3: 1})
    holen(lauf, welt)
    fassung = andere_fassung(lauf)
    assert holen(fassung, welt) == [] and welt.aufrufe == []
    for nr in (1, 2, 3):
        hier, dort = (wo.pfad(medien.szenenbild(wo, nr).datei).read_bytes() for wo in (fassung, lauf))
        assert hier == dort and zeigt(fassung, nr) == ["bestellt"]
    assert film_ausgegeben(fassung) == film_ausgegeben(lauf) == 6


@pytest.mark.parametrize("anders", [False, True])
def test_eine_fassung_nimmt_die_vorlage_der_anderen(bildlauf_bestellt: Any, welt: Welt, anders: bool) -> None:
    """Sie wurde angelegt, bevor die andere bestellte; ohne deren Vorlage bezahlte sie eine zweite."""
    stumm = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    fassung = andere_fassung(stumm)
    holen(stumm, welt)
    if anders:
        plaene_setzen(fassung, {1: MOTIV_C, 2: MOTIV_B})
    assert holen(fassung, welt) == (MIT_VORLAGE if anders else [])
    assert medien.vorlage(fassung)["pruefsumme"] == medien.vorlage(stumm)["pruefsumme"]
    assert zeigt(fassung, 1, 2) == ["bestellt"] * 2


def test_ein_anderes_motiv_fuer_szene_1_laesst_die_vorlage_stehen(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    holen(lauf, welt)
    vorlage = medien.vorlage(lauf)
    plaene_setzen(lauf, {1: MOTIV_C, 2: MOTIV_B}, gebaut=(2,))
    assert holen(lauf, welt) == MIT_VORLAGE and medien.vorlage(lauf) == vorlage
    assert welt.geschickt[-1] == lauf.pfad(vorlage["datei"]).read_bytes() and zeigt(lauf, 1, 2) == ["bestellt"] * 2


def test_reicht_der_rest_nicht_gibt_es_ersatz(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B}, credits=3)
    assert holen(lauf, welt) == [*VORLAGE_ZUERST, "bild_preis_mit"]
    assert medien.szenenbild(lauf, 2) == medien.Szenenbild(medien.vorlage(lauf)["datei"], "ersatz", medien.SATZ_REST)
    fassung = andere_fassung(lauf)                              # der Deckel gilt fuer den Film, nicht je Fassung
    plaene_setzen(fassung, {1: MOTIV_A, 2: MOTIV_C})
    assert holen(fassung, welt) == ["bild_preis_mit"] and film_ausgegeben(fassung) == 2


def test_ist_die_obergrenze_erreicht_ist_das_auch_ohne_erlaubnis_der_grund(bildlauf_bestellt: Any,
                                                                            welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B}, credits=4)
    holen(lauf, welt)
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_C})
    assert holen(lauf, welt, mit_kosten=False) == [] and medien.szenenbild(lauf, 2).grund == medien.SATZ_REST
    assert medien.noch_bestellbar(lauf) == ""                   # der Film wird mit Ersatz fertig


@pytest.mark.parametrize("vorlage_da", [True, False])
def test_unzaehlbare_fassungen_sperren_jede_bestellung(bildlauf_bestellt: Any, welt: Welt, vorlage_da: bool) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A})
    if vorlage_da:
        holen(lauf, welt)
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_B})
    (andere_fassung(lauf).ordner / BUCH_DATEI).parent.mkdir(exist_ok=True)
    for ordner in lauf.ordner.parent.iterdir():
        if ordner.name != lauf.kennung and (ordner / "medien").is_dir():
            (ordner / BUCH_DATEI).write_text("{", encoding="utf-8")
    if vorlage_da:
        assert holen(lauf, welt) == [] and medien.szenenbild(lauf, 2).grund == medien.SATZ_GESPERRT
        return
    with pytest.raises(LaufFehler, match=medien.SATZ_GESPERRT) as gefangen:
        holen(lauf, welt)
    assert welt.bezahltes() == [] and medien.sperrsatz(lauf) != ""
    assert str(gefangen.value).endswith(medien.sperrsatz(lauf))         # er nennt den Lauf, an dem es liegt


def test_ohne_erlaubnis_nennt_der_satz_die_sperre_oder_den_schalter(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A})
    holen(lauf, welt)
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_B, 3: MOTIV_C})
    holen(lauf, welt, mit_kosten=False)
    satz = medien.noch_bestellbar(lauf)
    assert f"Szene 2, 3: {medien.SATZ_OHNE_ERLAUBNIS}" in satz and medien.SATZ_DIENST_PRUEFEN not in satz
    sperre = ausfall(lauf, welt, "gesperrt")
    holen(lauf, welt, mit_kosten=False)
    assert f"Szene 2, 3: {sperre}" in medien.noch_bestellbar(lauf)
    assert medien.SATZ_NOCH_NICHT not in medien.noch_bestellbar(lauf)
    lauf.aendern(lambda stand: stand.update(trocken=True))
    assert medien.noch_bestellbar(lauf) == ""


def test_mit_erreichter_obergrenze_haelt_auch_eine_unlesbare_fassung_nichts_auf(bildlauf_bestellt: Any,
                                                                               welt: Welt) -> None:
    """Bestellen liesse sich ohnehin nichts mehr; das sagt schon das eigene Buch."""
    lauf = bildlauf_bestellt({1: MOTIV_A}, credits=2)
    holen(lauf, welt)
    ausfall(lauf, welt, "gesperrt")
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_B})
    holen(lauf, welt, mit_kosten=False)
    assert medien.noch_bestellbar(lauf) == "" and medien.szenenbild(lauf, 2).grund == medien.SATZ_REST


def test_ohne_erlaubnis_wird_nichts_gefragt_und_nichts_bestellt(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: AENDERUNG}, {2: 1})
    welt.vorlagen = False                                       # danach fragt nur, wer bestellen will
    assert holen(lauf, welt, mit_kosten=False) == [] and welt.aufrufe == [] and medien.bestellungen(lauf) == []
    assert medien.szenenbild(lauf, 1) == medien.Szenenbild(None, "ersatz", medien.SATZ_NOCH_NICHT)
    assert medien.szenenbild(lauf, 2).datei is None


def test_ohne_schalter_kommt_nicht_einmal_eine_preisfrage(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A})
    welt.vorlagen = False
    with pytest.raises(LaufFehler) as gefangen:
        holen(lauf, welt)
    assert str(gefangen.value) == medien.SATZ_KEIN_SCHALTER and welt.bezahltes() == [] == medien.bestellungen(lauf)


def test_ohne_antwort_des_programms_heisst_es_nicht_der_schalter_fehle(bildlauf_bestellt: Any, welt: Welt) -> None:
    """Es haelt genauso, sagt aber, was zu pruefen ist."""
    lauf = bildlauf_bestellt({1: MOTIV_A})
    welt.vorlagen = None
    with pytest.raises(LaufFehler) as gefangen:
        holen(lauf, welt)
    satz = str(gefangen.value)
    assert satz == medien.SATZ_KEINE_ANTWORT and "nimmt" not in satz and "installiert" in satz
    assert welt.bezahltes() == [] == medien.bestellungen(lauf)


@pytest.mark.parametrize("texte", [{1: MOTIV_A}, {1: None, 2: AENDERUNG}])
def test_ohne_sichtpruefung_haelt_es_vor_der_bestellung(bildlauf_bestellt: Any, welt: Welt,
                                                        texte: dict[int, str | None]) -> None:
    """Auch wenn nur eine Aenderung offen ist: Deren Urteil fragt das Messmodell nicht."""
    lauf = bildlauf_bestellt(texte, {2: 1})
    medien.bestand_eintragen(lauf, "regal", bild_bytes(7))
    welt.pruefung_fehlt = sichtpruefung.SATZ_SCHRIFT_FEHLT
    with pytest.raises(LaufFehler) as gefangen:
        holen(lauf, welt)
    assert sichtpruefung.SATZ_SCHRIFT_FEHLT in str(gefangen.value) and welt.bezahltes() == []


def test_faellt_die_pruefung_mittendrin_aus_bleibt_der_auftrag(bildlauf_bestellt: Any, welt: Welt,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A})
    urteil = sichtpruefung.bild_maengel

    def ausfall(*_: Any) -> list[str]:
        welt.pruefung_fehlt = sichtpruefung.SATZ_SCHRIFT_FEHLT
        raise PruefungFehlt(sichtpruefung.SATZ_SCHRIFT_FEHLT)

    monkeypatch.setattr(sichtpruefung, "bild_maengel", ausfall)
    with pytest.raises(LaufFehler, match="Schrift|Text"):
        holen(lauf, welt)
    assert zustaende(lauf) == [("bild", "bezahlt", "bestellt")]
    monkeypatch.setattr(sichtpruefung, "bild_maengel", urteil)
    welt.pruefung_fehlt = None
    assert holen(lauf, welt) == [] and zeigt(lauf, 1) == ["bestellt"]


def test_nach_einem_trockenlauf_wird_die_vorlage_echt_bestellt(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    lauf.aendern(lambda stand: stand.update(trocken=True))
    assert holen(lauf, welt) == [] and medien.vorlage(lauf) is not None
    lauf.aendern(lambda stand: stand.update(trocken=False))
    assert holen(lauf, welt) == VORLAGE_ZUERST + MIT_VORLAGE
    assert {e["weg"] for e in buch(lauf)} == {"bezahlt"}
    assert welt.geschickt == [None, lauf.pfad(zu_szene(lauf, 1)[0]["datei"]).read_bytes()]


def test_ohne_vorlage_wird_nichts_weiter_bestellt(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    welt.scheitert(1)
    satz = f"{medien.SATZ_VORLAGE_FEHLT.format(grund=medien.SATZ_GESCHEITERT)} {medien.SATZ_AUSWEG}"
    for _ in range(3):
        with pytest.raises(LaufFehler) as gefangen:
            holen(lauf, welt)
        assert str(gefangen.value) == satz
    assert len(welt.bestellt) == 1 and medien.szenenbild(lauf, 2).datei is None


def test_eine_vorlage_ohne_rest_nennt_den_grund(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A}, credits=1)
    with pytest.raises(LaufFehler, match=medien.SATZ_REST) as gefangen:
        holen(lauf, welt)
    assert welt.bestellt == [] and str(gefangen.value).endswith(medien.SATZ_AUSWEG_CREDITS)
    assert "mit mehr Credits" in medien.SATZ_AUSWEG_CREDITS and "Credits" not in medien.SATZ_AUSWEG


def test_eine_zweimal_durchgefallene_vorlage_nennt_den_ausweg(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    welt.urteile = [0.1, 0.1]
    for _ in range(2):
        with pytest.raises(LaufFehler) as gefangen:
            holen(lauf, welt)
        assert str(gefangen.value).endswith(medien.SATZ_AUSWEG) and len(welt.bestellt) == 2


def test_ist_der_deckel_ausgeschoepft_haelt_die_fehlende_vorlage_auch_ohne_erlaubnis(bildlauf_bestellt: Any,
                                                                                    welt: Welt) -> None:
    """Der Start verlangt den Schalter dann nicht mehr; still ohne Bild weiterzubauen waere falsch."""
    lauf = bildlauf_bestellt({1: MOTIV_A}, credits=2)
    welt.urteile = [0.1]
    with pytest.raises(LaufFehler, match=medien.SATZ_REST):
        holen(lauf, welt)
    assert kann_kosten(lauf) is False
    with pytest.raises(LaufFehler, match=medien.SATZ_REST) as gefangen:
        holen(lauf, welt, mit_kosten=False)
    assert str(gefangen.value).endswith(medien.SATZ_AUSWEG_CREDITS) and len(welt.bestellt) == 1


@pytest.mark.parametrize("wie", ["preis", "nicht_bestellt", "gesperrt"])
def test_was_sich_noch_geben_kann_nennt_keinen_ausweg(bildlauf_bestellt: Any, welt: Welt, wie: str) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A})
    if wie == "preis":
        welt.preise["bild"] = None
    elif wie == "nicht_bestellt":
        welt.antworten = [(hf.HfFehler("nein"), False)]
    else:
        fremd = lauf.ordner.parent / "20260101-0000-abcd"
        (fremd / "medien").mkdir(parents=True)
        (fremd / BUCH_DATEI).write_text("{", encoding="utf-8")
    with pytest.raises(LaufFehler, match="seine Vorlage") as gefangen:
        holen(lauf, welt)
    satz = str(gefangen.value)
    assert medien.SATZ_AUSWEG not in satz and medien.SATZ_AUSWEG_CREDITS not in satz
    assert satz.endswith(medien.sperrsatz(lauf) if wie == "gesperrt" else medien.SATZ_DIENST_PRUEFEN)


def feste_vorlage(tmp_path: Path) -> dict[str, str]:
    datei = tmp_path / "vorlage-des-betreibers.jpg"
    datei.write_bytes(bild_bytes(77))
    return {"quelle": str(datei), "pruefsumme": hashlib.sha256(datei.read_bytes()).hexdigest()}


def test_mit_fester_vorlage_geht_schon_das_erste_bild_mit_ihr(bildlauf_bestellt: Any, welt: Welt,
                                                             tmp_path: Path) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B}, vorlage=feste_vorlage(tmp_path))
    assert holen(lauf, welt) == MIT_VORLAGE * 2
    vorlage, roh = medien.vorlage(lauf), lauf.pfad("medien/vorlage.jpg").read_bytes()
    assert vorlage == {"motiv": None, "datei": "medien/vorlage.jpg", "fest": True,
                       "pruefsumme": hashlib.sha256(roh).hexdigest()}
    assert welt.geschickt == [roh, roh] and welt.bestellt[0][1].startswith(bildmotive.VORLAGE_SATZ)


@pytest.mark.parametrize("schaden", ["weg", "anders"])
@pytest.mark.parametrize("fassung", [False, True])
def test_eine_verlorene_feste_vorlage_kommt_neu_aus_ihrer_quelle(bildlauf_bestellt: Any, welt: Welt, tmp_path: Path,
                                                                monkeypatch: pytest.MonkeyPatch, schaden: str,
                                                                fassung: bool) -> None:
    """Auch wenn die Bildbibliothek sie inzwischen anders schreibt: Fuer die Schluessel gilt die erste Pruefsumme."""
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B}, vorlage=feste_vorlage(tmp_path))
    holen(lauf, welt)
    erste, zurichten = medien.vorlage(lauf)["pruefsumme"], sichtpruefung.bild_zurichten

    def anders(roh: bytes, ziel: Path, **angaben: bool) -> str | None:
        mangel = zurichten(roh, ziel, **angaben)
        with Image.open(ziel) as offen:
            bild = offen.convert("RGB")
        bild.save(ziel, "JPEG", quality=80)
        return mangel

    monkeypatch.setattr(sichtpruefung, "bild_zurichten", anders)
    datei = lauf.pfad("medien/vorlage.jpg")
    datei.unlink() if schaden == "weg" else datei.write_bytes(bild_bytes(78))
    if fassung:
        lauf = andere_fassung(lauf)
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_B, 3: MOTIV_C})
    assert holen(lauf, welt) == MIT_VORLAGE and zeigt(lauf, 1, 2, 3) == ["bestellt"] * 3     # nur das neue Motiv
    vorlage = medien.vorlage(lauf)
    assert vorlage["zuerst"] == erste != vorlage["pruefsumme"] and vorlage["fest"] is True
    assert zu_szene(lauf, 3)[0]["vorlage"] == erste
    assert welt.geschickt[-1] == lauf.pfad("medien/vorlage.jpg").read_bytes()
    assert holen(lauf, welt) == [] and welt.aufrufe == []


@pytest.mark.parametrize("wert", ["", "abc", None, 5])
def test_eine_vorlage_mit_kaputter_erster_pruefsumme_gilt_nicht(bildlauf_bestellt: Any, welt: Welt, tmp_path: Path,
                                                                wert: Any) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A}, vorlage=feste_vorlage(tmp_path))
    holen(lauf, welt)
    kaputt = ganzes_buch(lauf)
    kaputt["vorlage"]["zuerst"] = wert
    lauf.schreiben_json(BUCH_DATEI, kaputt)
    with pytest.raises(LaufFehler, match="Bestellbuch"):
        medien.vorlage(lauf)


def test_eine_veraenderte_vorlage_haelt_an(bildlauf_bestellt: Any, welt: Welt, tmp_path: Path) -> None:
    """Auch die Quelle des Betreibers ist nicht mehr dieselbe; stellt er sie wieder her, geht es weiter."""
    angabe = feste_vorlage(tmp_path)
    lauf = bildlauf_bestellt({1: MOTIV_A}, vorlage=angabe)
    holen(lauf, welt)
    lauf.pfad("medien/vorlage.jpg").write_bytes(bild_bytes(78))
    Path(angabe["quelle"]).write_bytes(bild_bytes(79))
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_B})
    with pytest.raises(LaufFehler) as gefangen:
        holen(lauf, welt)
    satz = str(gefangen.value)
    assert satz.startswith(medien.SATZ_VORLAGE_VERAENDERT) and "wiederherstellen" in satz and welt.bezahltes() == []
    Path(angabe["quelle"]).write_bytes(bild_bytes(77))
    assert holen(lauf, welt) == MIT_VORLAGE


def test_eine_verlorene_bestellte_vorlage_wird_geladen_nicht_bestellt(bildlauf_bestellt: Any, welt: Welt) -> None:
    """Auch wenn ihre Szene laengst etwas anderes zeigt. Kommt sie mit anderen Bytes, gilt fuer die Schluessel weiter
    die erste Pruefsumme."""
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    holen(lauf, welt)
    vorlage, welt.konto[0]["bytes"] = medien.vorlage(lauf), bild_bytes(5)
    lauf.pfad(vorlage["datei"]).unlink()
    plaene_setzen(lauf, {1: MOTIV_C, 2: MOTIV_B})
    assert holen(lauf, welt) == MIT_VORLAGE                     # nur das neue Motiv
    eintrag = buch(lauf)[0]
    assert medien.vorlage(lauf)["pruefsumme"] == eintrag["zuerst"] == vorlage["pruefsumme"] != eintrag["pruefsumme"]
    assert zu_szene(lauf, 1)[-1]["vorlage"] == vorlage["pruefsumme"] and zeigt(lauf, 1, 2) == ["bestellt"] * 2
    assert welt.geschickt[-1] == lauf.pfad(eintrag["datei"]).read_bytes()
    assert holen(lauf, welt) == [] and welt.aufrufe == []


def test_eine_neu_geladene_vorlage_gilt_auch_in_einer_anderen_fassung(bildlauf_bestellt: Any, welt: Welt) -> None:
    """Die andere zeigt das Motiv der Vorlage gar nicht mehr und kennt deren Auftrag nur aus dem fremden Buch."""
    stumm = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    fassung = andere_fassung(stumm)
    holen(stumm, welt)
    lauf_vorlage, welt.konto[0]["bytes"] = medien.vorlage(stumm), bild_bytes(5)
    stumm.pfad(lauf_vorlage["datei"]).unlink()
    holen(stumm, welt)
    plaene_setzen(fassung, {1: MOTIV_C, 2: MOTIV_B})
    assert holen(fassung, welt) == MIT_VORLAGE and zeigt(fassung, 1, 2) == ["bestellt"] * 2
    assert medien.vorlage(fassung)["pruefsumme"] == lauf_vorlage["pruefsumme"]


def test_laesst_sich_die_vorlage_nicht_mehr_laden_haelt_es_an(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A})
    holen(lauf, welt)
    lauf.pfad(medien.vorlage(lauf)["datei"]).unlink()
    welt.konto[0]["zustand"] = "gescheitert"
    plaene_setzen(lauf, {1: MOTIV_C})
    with pytest.raises(LaufFehler) as gefangen:
        holen(lauf, welt)
    assert str(gefangen.value) == f"{medien.SATZ_VORLAGE_VERAENDERT} {medien.SATZ_AUSWEG}" and welt.bezahltes() == []


@pytest.mark.parametrize("fassung", [False, True])
def test_neu_geladene_bilder_behalten_den_schluessel_ihrer_abwandlungen(bildlauf_bestellt: Any, welt: Welt,
                                                                       fassung: bool) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG}, {3: 2})
    holen(lauf, welt)
    lauf.pfad(zu_szene(lauf, 2)[0]["datei"]).unlink()
    welt.konto[1]["bytes"] = bild_bytes(5)
    if fassung:
        lauf = andere_fassung(lauf)
    assert holen(lauf, welt) == [] and zeigt(lauf, 1, 2, 3) == ["bestellt"] * 3 and len(welt.bestellt) == 3
    assert zu_szene(lauf, 3)[0]["vorlage"] == zu_szene(lauf, 2)[0]["zuerst"]


@pytest.mark.parametrize("wert", ["", "abc", None, 5])
def test_eine_kaputte_erste_pruefsumme_gilt_nicht(neu: Any, wert: Any) -> None:
    lauf, _ = neu(40)
    vom_bestand = neuer_eintrag(zuerst=wert, weg="bestand", zustand="bestanden", preis=0, nummer=None)
    for feld in ("stil", "vorlage", "dauer_s", "szene", "text"):
        del vom_bestand[feld]
    for eintrag in (neuer_eintrag(zuerst=wert), vom_bestand):
        buch_setzen(lauf, eintrag)
        with pytest.raises(LaufFehler, match="Bestellbuch"):
            medien.bestellungen(lauf)


def test_bezug_auf_ein_bestandsbild_schickt_dessen_datei(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: None, 2: AENDERUNG}, {2: 1})
    datei = medien.bestand_eintragen(lauf, "regal", bild_bytes(7))
    assert medien.szenenbild(lauf, 1) == medien.Szenenbild(datei, "bestand", "")
    assert holen(lauf, welt) == MIT_VORLAGE and welt.geschickt == [lauf.pfad(datei).read_bytes()]
    assert "bestand-regal.jpg" in welt.aufrufe and medien.vorlage(lauf) is None     # ohne eigenes Motiv keine Vorlage
    assert zeigt(lauf, 2) == ["bestellt"]


@pytest.mark.parametrize("fassung", [False, True])
def test_ein_neu_abgelegtes_bestandsbild_behaelt_den_schluessel_seiner_abwandlung(bildlauf_bestellt: Any, welt: Welt,
                                                                                 fassung: bool) -> None:
    """Es kommt nach einem Verlust neu in den Lauf, und die Bildbibliothek schreibt es inzwischen anders."""
    lauf = bildlauf_bestellt({1: None, 2: AENDERUNG}, {2: 1})
    medien.bestand_eintragen(lauf, "regal", bild_bytes(7))
    holen(lauf, welt)
    erste = buch(lauf)[0]["pruefsumme"]
    if fassung:
        lauf = andere_fassung(lauf)
    for saat in (8, 9):
        lauf.pfad("medien/bestand-regal.jpg").unlink()
        datei = medien.bestand_eintragen(lauf, "regal", bild_bytes(saat))
        assert buch(lauf)[0]["zuerst"] == erste != buch(lauf)[0]["pruefsumme"]
        assert holen(lauf, welt) == [] and zeigt(lauf, 1, 2) == ["bestand", "bestellt"]
    plaene_setzen(lauf, {1: None, 2: AENDERUNG, 3: "The lamp is lit"}, {2: 1, 3: 1})
    assert holen(lauf, welt) == MIT_VORLAGE and zu_szene(lauf, 3)[0]["vorlage"] == erste
    assert welt.geschickt[-1] == lauf.pfad(datei).read_bytes()


def test_ein_film_nur_aus_dem_bestand_schreibt_sein_buch_wie_bisher(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = bildlauf(tmp_path, monkeypatch)
    for saat in (7, 8):
        medien.bestand_eintragen(lauf, "regal", bild_bytes(saat))
    (eintrag,) = buch(lauf)
    assert "zuerst" not in eintrag and ganzes_buch(lauf)["version"] == 1


def test_bezug_auf_einen_ersatz_bestellt_nichts(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG, 4: "The lamp is lit"}, {3: 2, 4: 3})
    welt.scheitert(2)
    for _ in range(2):
        holen(lauf, welt)
    assert len(welt.bestellt) == 2 and zeigt(lauf, 2, 3, 4) == ["ersatz"] * 3
    bilder = [medien.szenenbild(lauf, nr) for nr in (3, 4)]
    assert [bild.datei for bild in bilder] == [medien.vorlage(lauf)["datei"]] * 2
    assert "Szene 2" in bilder[0].grund and "Szene 3" in bilder[1].grund


def test_faellt_eine_aenderung_aus_zeigt_die_szene_das_bezugsbild(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG}, {3: 2})
    welt.scheitert(3)
    holen(lauf, welt)
    assert medien.szenenbild(lauf, 3) == medien.Szenenbild(zu_szene(lauf, 2)[0]["datei"], "ersatz",
                                                           medien.SATZ_GESCHEITERT)


def test_ein_verlorenes_bezugsbild_einer_gebauten_szene_wird_nur_geladen(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    holen(lauf, welt)
    lauf.pfad(zu_szene(lauf, 2)[0]["datei"]).unlink()
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG}, {3: 2}, gebaut=(1, 2))
    assert holen(lauf, welt) == MIT_VORLAGE and welt.zahl("laden") == 2 and zeigt(lauf, 2, 3) == ["bestellt"] * 2


def test_ein_unwiederbringliches_bezugsbild_wird_nicht_durch_die_vorlage_ersetzt(bildlauf_bestellt: Any,
                                                                                welt: Welt) -> None:
    """Die Aenderung ist fuer das Bild von Szene 2 gemeint, nicht fuer deren Ersatz."""
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    holen(lauf, welt)
    lauf.pfad(zu_szene(lauf, 2)[0]["datei"]).unlink()
    welt.konto[1]["zustand"] = "gescheitert"
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG}, {3: 2}, gebaut=(1, 2))
    assert holen(lauf, welt) == [] and zeigt(lauf, 2, 3) == ["ersatz"] * 2
    assert medien.szenenbild(lauf, 3).grund == medien.SATZ_BEZUG_FEHLT.format(nr=2)


def test_durchgefallen_genau_ein_zweiter_versuch_im_bildfilm(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    welt.urteile = [0.3, 0.1, 0.1]
    for _ in range(3):
        holen(lauf, welt)
    erster, zweiter = zu_szene(lauf, 2)
    assert zweiter["prompt"] == erster["prompt"] + medien.ZWEITER_VERSUCH and len(welt.bestellt) == 3
    assert zweiter["motiv"] == erster["motiv"] and medien.ZUSATZ not in zweiter["prompt"]
    assert medien.szenenbild(lauf, 2).grund == "Das Bild zeigt das Motiv nicht." and zeigt(lauf, 2) == ["ersatz"]
    assert set(medien.gesperrte_motive(lauf)) == set()


def test_auch_die_vorlage_hat_einen_zweiten_versuch(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    welt.urteile = [0.1]
    assert holen(lauf, welt) == VORLAGE_ZUERST * 2 + MIT_VORLAGE
    assert medien.vorlage(lauf)["datei"] == zu_szene(lauf, 1)[1]["datei"]


def test_gleiche_auftragstexte_bekommen_den_zusatz(bildlauf_bestellt: Any, welt: Welt) -> None:
    """Zwei Szenen mit derselben Aenderung an verschiedenen Bildern: Der Dienst findet einen Auftrag nur am Text."""
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG, 4: AENDERUNG}, {3: 1, 4: 2})
    welt.urteile = [0.3, 0.3]
    holen(lauf, welt)
    (drei,), (vier,) = zu_szene(lauf, 3), zu_szene(lauf, 4)
    assert vier["prompt"] == drei["prompt"] + medien.ZWEITER_VERSUCH and drei["motiv"] != vier["motiv"]
    lauf.aendern(lambda stand: stand["szenen"].append(
        {"nr": 5, "runde": 0, "clip": None, "bisher": None, "text": szene_bild(5, motiv_text=AENDERUNG, bezug=3)}))
    holen(lauf, welt)
    assert zu_szene(lauf, 5)[0]["prompt"] == drei["prompt"] + 2 * medien.ZWEITER_VERSUCH


def test_doppelt_ist_nur_was_dem_ersten_versuch_gleicht(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B, 3: MOTIV_C})
    gleich, anderes = bild_bytes(1), bild_bytes(2)
    welt.eigene_bilder = [gleich, gleich, anderes, anderes]     # Szene 2 gleicht der Vorlage: Das ist in Ordnung
    welt.urteile = [0.3, 0.3, 0.1]
    holen(lauf, welt)
    assert zeigt(lauf, 1, 2, 3) == ["bestellt", "bestellt", "ersatz"]
    assert [e["grund"] for e in zu_szene(lauf, 3)] == [
        "Das Bild zeigt das Motiv nicht.",
        "Das Bild sieht fast gleich aus wie das erste zu diesem Motiv, und das fiel schon durch."]


def test_im_folienfilm_heisst_doppelt_weiter_ein_anderes_im_video(neu: Any) -> None:
    lauf, welt = neu(40, [bild("a")], [bild("b")])
    welt.eigene_bilder = [bild_bytes(1), bild_bytes(1)]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert [e["grund"] for e in buch(lauf)][:2] == ["", "Das Bild sieht fast gleich aus wie ein anderes im Video."]


@pytest.mark.parametrize("dunkel", [False, True])
def test_der_stil_stellt_die_pruefung_auf_dunkel(bildlauf_bestellt: Any, welt: Welt, monkeypatch: pytest.MonkeyPatch,
                                                 dunkel: bool) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A}, bildstil={
        "name": "werkstatt", "bild_rahmen": "Soft light.", "verbote": ["people"], "dunkel": dunkel})
    gesehen, zurichten = [], sichtpruefung.bild_zurichten
    monkeypatch.setattr(sichtpruefung, "bild_zurichten", lambda *a, **k: (gesehen.append(k), zurichten(*a, **k))[1])
    holen(lauf, welt)
    assert gesehen == [{"dunkel": dunkel}] and "Avoid: people." in welt.bestellt[0][1]
    assert buch(lauf)[0]["stil"] == "werkstatt"


def test_trocken_gibt_es_muster_in_derselben_reihenfolge(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: AENDERUNG, 2: MOTIV_A, 3: MOTIV_B, 4: AENDERUNG, 5: MOTIV_C}, {4: 3})
    lauf.aendern(lambda stand: stand.update(trocken=True))
    welt.vorlagen, welt.pruefung_fehlt = False, "Die Prüfung fehlt."
    assert holen(lauf, welt) == [] and welt.aufrufe == ["muster_bild"] * 4
    assert zeigt(lauf, 1, 2, 3, 4, 5) == ["bestellt"] * 5 and ausgegeben(lauf) == 0
    assert [e["szene"] for e in buch(lauf)] == [1, 2, 3, 5, 4] and {e["weg"] for e in buch(lauf)} == {"muster"}
    assert medien.vorlage(lauf)["datei"] == zu_szene(lauf, 1)[0]["datei"]
    drei, vier = (lauf.pfad(zu_szene(lauf, nr)[0]["datei"]) for nr in (3, 4))
    assert 0.001 < pixel_anders(drei, vier) < 0.03
    vorher = ganzes_buch(lauf)
    assert holen(lauf, welt) == [] and welt.aufrufe == [] and ganzes_buch(lauf) == vorher


@pytest.mark.parametrize("stellen", range(1, 7))
def test_das_muster_hat_so_viele_scheiben_wie_das_bildpaar_stellen(bildlauf_bestellt: Any, welt: Welt,
                                                                   stellen: int) -> None:
    """Mit den echten Musterbildern: So wird auch im Trockenlauf wirklich ein Paar gerechnet."""
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B, 3: AENDERUNG, 4: AENDERUNG}, {3: 1, 4: 2})
    paar = {"form": "erscheinen", "ab_satz": 0, "stellen": stellen, "folge": "links"}

    def setzen(stand: dict) -> None:
        stand["trocken"] = True
        for zeile in stand["szenen"][2:]:
            zeile["text"]["bildplan"] |= {"bewegung": "bildpaar", "paar": paar}

    lauf.aendern(setzen)
    quellen = welt.quellen()
    quellen.muster_bild = Quellen.echt().muster_bild
    medien.bilder_beschaffen(lauf, quellen, mit_kosten=False)
    for a, b in ((1, 3), (2, 4)):
        bilder = [bildpaar.laden(lauf.pfad(medien.szenenbild(lauf, nr).datei)) for nr in (a, b)]
        plan = bildpaar.planen(*bilder, paar, [1.0] * stellen)
        assert isinstance(plan, bildpaar.Paarplan), plan
        assert len(plan.orte) == len(bildpaar.flecken(*bilder)) == stellen


def paar_ist_offen(stand: dict) -> None:
    """Gebaut ist alles bis auf Szene 3, ein Bildpaar auf Szene 2."""
    for zeile in stand["szenen"][:2]:
        zeile["clip"] = {"datei": "x"}
    stand["szenen"][2]["text"]["bildplan"] |= {
        "bewegung": "bildpaar", "bezug_auf_szene": 2,
        "paar": {"form": "erscheinen", "ab_satz": 0, "stellen": 1, "folge": "links"}}


def test_das_bild_einer_gebauten_bezugsszene_kommt_aus_einer_anderen_fassung(bildlauf_bestellt: Any,
                                                                             welt: Welt) -> None:
    stumm = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B, 3: None})
    holen(stumm, welt)
    neu = andere_fassung(stumm)
    neu.aendern(paar_ist_offen)
    datei = neu.pfad(medien.szenenbild(neu, 2).datei)
    inhalt = datei.read_bytes()
    datei.unlink()
    assert holen(neu, welt, mit_kosten=False) == [] and welt.aufrufe == [] and datei.read_bytes() == inhalt


def test_geladen_wird_nur_das_bild_mit_dem_das_paar_beginnt(bildlauf_bestellt: Any, welt: Welt) -> None:
    """Szene 2 ist selbst eine Aenderung von Szene 1; fehlen beide Dateien, steht der Schluessel von 2 trotzdem fest."""
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: AENDERUNG, 3: None}, {2: 1})
    holen(lauf, welt)
    lauf.aendern(paar_ist_offen)
    for nr in (1, 2):
        lauf.pfad(zu_szene(lauf, nr)[0]["datei"]).unlink()
    assert holen(lauf, welt) == [] and welt.aufrufe.count("laden") == 1 and zeigt(lauf, 2) == ["bestellt"]
    assert medien.steht_aus(lauf) == "" and len(buch(lauf)) == 2


@pytest.mark.parametrize("vorlage", [False, True])
def test_trocken_wird_das_muster_einer_gebauten_bezugsszene_neu_gezeichnet(bildlauf_bestellt: Any, welt: Welt,
                                                                           vorlage: bool) -> None:
    lauf = bildlauf_bestellt({1: None if vorlage else MOTIV_A, 2: MOTIV_B, 3: None})
    lauf.aendern(lambda stand: stand.update(trocken=True))
    holen(lauf, welt)
    lauf.aendern(paar_ist_offen)
    lauf.pfad(medien.szenenbild(lauf, 2).datei).unlink()
    assert holen(lauf, welt) == [] and welt.aufrufe == ["muster_bild"] and zeigt(lauf, 2) == ["bestellt"]


def test_im_trockenlauf_gibt_es_die_feste_vorlage_auch(bildlauf_bestellt: Any, welt: Welt, tmp_path: Path) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A}, vorlage=feste_vorlage(tmp_path))
    lauf.aendern(lambda stand: stand.update(trocken=True))
    assert holen(lauf, welt) == [] and medien.vorlage(lauf)["fest"] is True and zeigt(lauf, 1) == ["bestellt"]


def test_sicher_nicht_bestellt_ist_kein_versuch_und_kostet_nichts(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    welt.antworten = [GLATT, *[(hf.HfFehler("nein"), False)] * 3]
    for _ in range(3):
        assert holen(lauf, welt)[-2:] == MIT_VORLAGE
        assert medien.szenenbild(lauf, 2).grund == medien.SATZ_NICHT_BESTELLT and film_ausgegeben(lauf) == 2
        assert set(medien.gesperrte_motive(lauf)) == set()
    assert holen(lauf, welt) == MIT_VORLAGE and zeigt(lauf, 2) == ["bestellt"] and film_ausgegeben(lauf) == 4


def test_absturz_zwischen_eintrag_und_antwort_bestellt_nie_neu(bildlauf_bestellt: Any, welt: Welt) -> None:
    for angekommen in (False, True):
        lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
        welt.antworten, welt.konto, welt.bestellt = [(KeyboardInterrupt(), angekommen)], [], []
        with pytest.raises(KeyboardInterrupt):
            holen(lauf, welt)
        assert zustaende(lauf) == [("bild", "bezahlt", "bestellt")]
        assert holen(lauf, welt) == (MIT_VORLAGE if angekommen else [])     # nur gesucht, nie noch einmal bestellt
        assert zeigt(lauf, 1, 2) == ["bestellt" if angekommen else "ersatz"] * 2


@pytest.mark.parametrize("stelle", ["_pruefen", "vorlage_nachtragen"])
def test_absturz_nach_dem_laden_bestellt_nie_neu(bildlauf_bestellt: Any, welt: Welt, monkeypatch: pytest.MonkeyPatch,
                                                 stelle: str) -> None:
    """Vor dem Urteil und zwischen dem Urteil und dem Eintrag der Vorlage."""
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B})
    monkeypatch.setattr(Lauf, "schritt", lambda _: "bauen")
    lauf.aendern(lambda stand: stand["befunde"].append({}))

    def absturz(selbst: Any, *_: Any) -> None:
        if welt.bestellt:
            raise KeyboardInterrupt

    with monkeypatch.context() as kurz:
        kurz.setattr(medien._Beschaffung, stelle, absturz)
        with pytest.raises(KeyboardInterrupt):
            holen(lauf, welt)
    assert len(welt.bestellt) == 1 and medien.vorlage(lauf) is None and kann_kosten(lauf) is True
    assert holen(lauf, welt) == MIT_VORLAGE and zeigt(lauf, 1, 2) == ["bestellt"] * 2


def test_kann_kosten_im_bildfilm_solange_ein_bild_offen_ist(bildlauf_bestellt: Any, welt: Welt,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: AENDERUNG}, {2: 1})
    monkeypatch.setattr(Lauf, "schritt", lambda _: "bauen")
    lauf.aendern(lambda stand: stand["befunde"].append({}))     # danach gibt der Pruefer nichts mehr zurueck
    assert kann_kosten(lauf) is True and medien.zu_beschaffen(lauf) is True
    holen(lauf, welt)
    assert kann_kosten(lauf) is False and medien.zu_beschaffen(lauf) is False
    plaene_setzen(lauf, {1: MOTIV_A, 2: MOTIV_B}, gebaut=(1,))  # der Aenderungswunsch bringt ein neues Motiv
    assert kann_kosten(lauf) is True
    welt.scheitert(3)
    holen(lauf, welt)
    assert kann_kosten(lauf) is False and zeigt(lauf, 2) == ["ersatz"]
    plaene_setzen(lauf, {1: MOTIV_A, 2: None}, gebaut=(1,))
    assert kann_kosten(lauf) is False


def test_eine_wieder_offene_bezugsszene_oeffnet_auch_die_kosten(bildlauf_bestellt: Any, welt: Welt,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = bildlauf_bestellt({1: MOTIV_A, 2: AENDERUNG, 3: "The lamp is lit"}, {2: 1, 3: 2})
    holen(lauf, welt)
    monkeypatch.setattr(Lauf, "schritt", lambda _: "bauen")
    lauf.aendern(lambda stand: stand["befunde"].append({}))
    plaene_setzen(lauf, {1: MOTIV_C, 2: AENDERUNG, 3: "The lamp is lit"}, {2: 1, 3: 2}, gebaut=(2, 3))
    assert medien.wieder_offen(lauf.stand()) == [1, 2, 3] and kann_kosten(lauf) is True
    assert holen(lauf, welt) == MIT_VORLAGE * 3 and zeigt(lauf, 1, 2, 3) == ["bestellt"] * 3


def test_wieder_offen_folgt_dem_bezug_ueber_mehrere_stufen(bildlauf_bestellt: Any) -> None:
    lauf = bildlauf_bestellt({1: None})
    plaene_setzen(lauf, dict.fromkeys(range(1, 6)), {3: 2, 4: 3, 5: 1}, gebaut=(1, 3, 4, 5))
    assert medien.wieder_offen(lauf.stand()) == [2, 3, 4]       # auch Bildpaare aus dem Bestand
    plaene_setzen(lauf, dict.fromkeys(range(1, 6)), {3: 2, 4: 3, 5: 1}, gebaut=(1, 2, 3, 4, 5))
    assert medien.wieder_offen(lauf.stand()) == []


def test_ohne_motiv_als_text_ruehrt_der_bildfilm_nichts_an(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: None, 2: None})
    assert holen(lauf, welt) == [] and not (lauf.ordner / BUCH_DATEI).exists() and welt.aufrufe == []


def test_im_folienfilm_gibt_es_nach_gescheitert_nur_noch_den_pc(neu: Any) -> None:
    lauf, welt = neu(40, [bild("a")], [bild("b")])
    welt.scheitert(1)
    welt.urteile = [0.3]
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert zustaende(lauf) == [("bild", "bezahlt", "gescheitert"), ("bild", "lokal", "bestanden"),
                               ("bild", "bezahlt", "bestanden")]
    ohne_pc, welt = neu(40, [bild("a")])
    welt.lokal_an = False
    welt.scheitert(1)
    for _ in range(3):
        beschaffen(ohne_pc, welt.quellen(), mit_kosten=True)
    assert len(welt.bestellt) == 1 and medien.SATZ_GESCHEITERT in " ".join(zusammenfassung(ohne_pc)["entfallen"])


def test_nach_gescheitert_verlangt_der_folienfilm_die_kosten_nicht_umsonst(neu: Any,
                                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    lauf, welt = neu(40, [bild("a")])
    welt.lokal_an = False
    welt.scheitert(1)
    monkeypatch.setattr(Lauf, "schritt", lambda _: "bauen")
    lauf.aendern(lambda stand: stand["befunde"].append({}))
    assert kann_kosten(lauf) is True
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert kann_kosten(lauf) is False and medien.bezahlbar(lauf) is False
    welt.lokal_an, welt.urteile = True, [0.3]                   # der Weg ueber den PC bleibt
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    assert zustaende(lauf)[-1] == ("bild", "lokal", "bestanden")


def test_zu_einem_gescheiterten_startbild_bleibt_der_clip_bezahlbar(neu: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Der PC kann das Startbild noch erzeugen, und dann kostet der Clip."""
    lauf, welt = neu(40, [clip("a")])
    welt.lokal_an = False
    welt.scheitert(1)
    monkeypatch.setattr(Lauf, "schritt", lambda _: "bauen")
    lauf.aendern(lambda stand: stand["befunde"].append({}))
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert zustaende(lauf) == [("bild", "bezahlt", "gescheitert")] and kann_kosten(lauf) is True


def test_zufallsprobe_im_bildfilm(bildlauf_bestellt: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Abstuerze, offene und gescheiterte Auftraege, durchgefallene Bilder, neue Motive und Bezuege in zwei Fassungen:
    Nie wird ein Text bestellt, dessen Auftrag offen oder gescheitert ist, nie derselbe Schluessel ein drittes Mal oder
    nach einem bestandenen Bild, nie zweimal derselbe Auftragstext und nie mehr als der Deckel."""
    for saat in range(FOLGEN // 2):
        wuerfel = random.Random(saat)
        welt = Welt(None)                                       # type: ignore[arg-type]
        lauf = bildlauf_bestellt({1: MOTIV_A}, credits=20)
        fassungen = [lauf, andere_fassung(lauf)]
        welt.geplant = {n: wuerfel.choice(["fertig"] * 6 + ["gescheitert", "offen", "unklar"]) for n in range(2, 40)}
        welt.urteile = [wuerfel.choice([0.3, 0.3, 0.1]) for _ in range(60)]

        def stimmt(welt: Welt = welt, fassungen: list[Lauf] = fassungen) -> bool:
            neuer = buch(welt.lauf)[-1]
            je_auftrag: dict[tuple[str, str], list[dict]] = {}      # derselbe Auftrag steht in beiden Buechern
            for e in (e for f in fassungen if (f.ordner / BUCH_DATEI).exists() for e in buch(f)):
                if e["zustand"] != "nicht_bestellt" and not medien._derselbe(e, neuer):
                    je_auftrag.setdefault((e["prompt"], e["zeit"]), []).append(e)
            gesperrt = [e[0]["text"] for e in je_auftrag.values()
                        if {x["zustand"] for x in e} in ({"bestellt"}, {"gescheitert"}, {"bestellt", "gescheitert"})]
            gleiche = [{x["zustand"] for x in e} for e in je_auftrag.values() if e[0]["motiv"] == neuer["motiv"]]
            return (neuer["text"] not in gesperrt and len(gleiche) <= 1
                    and all("durchgefallen" in zustaende for zustaende in gleiche)
                    and neuer["prompt"] not in {prompt for prompt, _ in je_auftrag}
                    and film_ausgegeben(welt.lauf) <= welt.lauf.daten.credits)

        welt.beim_bestellen(stimmt)
        for _ in range(wuerfel.randrange(4, 9)):
            dran = wuerfel.choice(fassungen)
            texte = {nr: wuerfel.choice([MOTIV_A, MOTIV_B, MOTIV_C, AENDERUNG]) for nr in range(1, 5)}
            plaene_setzen(dran, texte, {nr: wuerfel.randrange(1, nr) for nr in (2, 3, 4) if wuerfel.random() < 0.5})
            for datei in dran.ordner.glob("medien/*.jpg"):
                if wuerfel.random() < 0.1:
                    datei.unlink()
            welt.lauf, quellen = dran, welt.quellen()
            for name in ("bild_preis", "bild_preis_mit", "bild_bestellen", "bild_bestellen_mit", "laden", "stand"):
                setattr(quellen, name, abstuerzend(getattr(quellen, name), wuerfel))
            try:
                medien.bilder_beschaffen(dran, quellen, mit_kosten=True)
            except (KeyboardInterrupt, LaufFehler):
                pass
            for nr in texte:
                bild = medien.szenenbild(dran, nr)
                assert bild.datei is None or dran.pfad(bild.datei).is_file(), saat
        assert len(welt.bestellt) * BILD_PREIS <= 20


def abstuerzend(fn: Callable[..., Any], wuerfel: random.Random) -> Callable[..., Any]:
    """Stirbt manchmal vor und manchmal nach dem Ruf."""
    def ruf(*angaben: Any) -> Any:
        wurf = wuerfel.random()
        if wurf < 0.03:
            raise KeyboardInterrupt
        ergebnis = fn(*angaben)
        if wurf > 0.97:
            raise KeyboardInterrupt
        return ergebnis

    return ruf


# --- Bericht zu bestellten Bildern ---------------------------------------------------------------


def bericht_text(lauf: Lauf) -> str:
    bericht.schreiben(lauf)
    return lauf.pfad(bericht.BERICHT_TEXT).read_text(encoding="utf-8")


def machart(lauf: Lauf) -> list[str]:
    """Die Zeilen des Berichts von der Machart bis zum Abschnitt Skill."""
    kopf = bericht_text(lauf).split("\n\n## ")[0].split("\n")
    return kopf[next(i for i, zeile in enumerate(kopf) if zeile.startswith("- Machart")):]


def fertig(lauf: Lauf) -> None:
    """Alle Szenen gebaut, ein Befund und das Video."""
    szenen = [zeile | {"clip": {"datei": f"szenen/s{zeile['nr']}-r0/clip.mp4", "dauer_s": 20.0, "engine": "stumm",
                                "stimme": "stumm"}} for zeile in lauf.stand()["szenen"]]
    fertig_gebaut(lauf, szene_bild(1))
    lauf.aendern(lambda stand: stand.update(szenen=szenen))


@pytest.fixture
def bildfilm_fertig(bildlauf_bestellt: Any, welt: Welt) -> Callable[..., Lauf]:
    """Ein fertiger Film mit sechs Szenen: ``bestellt`` haben ein bestelltes Bild, die Szenen aus ``rueckfall`` und
    ``gerechnet`` sind Bildpaare auf ihre Vorgaengerin, zu denen aus ``ersatz`` ging keine Bestellung ab. Was nicht
    bestellt ist, zeigt das Bild ``regal``."""
    def bauen_(bestellt: int = 0, rueckfall: dict[int, str] | None = None, gerechnet: tuple[int, ...] = (),
               ersatz: frozenset[int] | set[int] = frozenset(), *, trocken: bool = False) -> Lauf:
        rueckfall = rueckfall or {}
        nummern = [nr for nr in (1, 3, 4, 2, 6, 5) if nr not in ersatz][:bestellt]
        texte = {nr: f"{MOTIV_TEXT}, view {nr}" if nr in nummern else None for nr in range(1, 7)}
        lauf = bildlauf_bestellt(texte)
        lauf.aendern(lambda stand: stand.update(trocken=True) if trocken else None)
        holen(lauf, welt)
        if ersatz:
            welt.preise["bild"] = hf.HfFehler("nein")
            plaene_setzen(lauf, texte | {nr: f"{MOTIV_TEXT}, view {nr}" for nr in ersatz})
            holen(lauf, welt)
        paare = {nr: {"form": "erscheinen", "gerechnet": nr in gerechnet, "rueckfall": rueckfall.get(nr),
                      "deckung": None} for nr in (*gerechnet, *rueckfall)}

        def setzen(stand: dict) -> None:
            for nr in paare:
                stand["szenen"][nr - 1]["text"]["bildplan"]["bewegung"] = "bildpaar"

        lauf.aendern(setzen)
        lauf.schreiben_json("bildpaare.json", paare)
        fertig(lauf)
        return lauf

    return bauen_


def test_bericht_ohne_bestellung_sagt_den_heutigen_satz(bildlauf_bestellt: Any, welt: Welt) -> None:
    lauf = bildlauf_bestellt({1: None, 2: None})
    lauf.aendern(lambda stand: stand["szenen"][1]["text"]["bildplan"].update(motiv={"bestand": "werkbank-nah"}))
    holen(lauf, welt)
    fertig(lauf)
    assert machart(lauf) == ["- Machart: Bildfilm. 2 Bilder aus dem Bestand, nichts bestellt."]
    assert "bestellt" not in lauf.lesen_json(bericht.BERICHT_DATEN)


def test_bericht_nennt_bestellte_bilder_rueckfall_und_ersatz(bildfilm_fertig: Any) -> None:
    lauf = bildfilm_fertig(bestellt=3, rueckfall={4: "Die beiden Bilder\n# decken sich nicht."}, gerechnet=(3,),
                           ersatz={5})
    assert machart(lauf) == [
        "- Machart: Bildfilm. 1 Bild aus dem Bestand, 3 bestellt für 6 Credits. 1 Bildpaar gerechnet.",
        "- Szene 4: Bildpaar nicht gerechnet. Die beiden Bilder # decken sich nicht.",
        f"- Szene 5: Ersatzbild. {medien.SATZ_PREIS}"]


def test_bericht_eines_films_mit_bildpaar_ohne_bestellung(bildfilm_fertig: Any) -> None:
    assert machart(bildfilm_fertig(gerechnet=(2, 4))) == [
        "- Machart: Bildfilm. 1 Bild aus dem Bestand, nichts bestellt. 2 Bildpaare gerechnet."]


def test_bericht_im_trockenlauf_spricht_von_mustern(bildfilm_fertig: Any) -> None:
    text = bericht_text(bildfilm_fertig(bestellt=3, trocken=True))
    assert "- Machart: Bildfilm. 1 Bild aus dem Bestand, 3 Musterbilder, nichts bestellt.\n" in text
    assert "Credits" not in text


def test_bericht_einer_vertonung_nennt_die_credits_des_stummen_laufs(bildfilm_fertig: Any, welt: Welt) -> None:
    stumm = bildfilm_fertig(bestellt=2)
    fassung = andere_fassung(stumm)
    fassung.schreiben_json("material.json", stumm.lesen_json("material.json"))
    fertig(fassung)
    assert machart(fassung)[0] == ("- Machart: Bildfilm. 1 Bild aus dem Bestand, 2 für den Film bestellt, 4 Credits "
                                   "mit denen des stummen Laufs.")
    plaene_setzen(stumm, {1: f"{MOTIV_TEXT}, view 1", 2: MOTIV_C, 3: f"{MOTIV_TEXT}, view 3"})
    assert holen(stumm, welt) == MIT_VORLAGE
    assert machart(fassung)[0].endswith("des stummen Laufs, 6 Credits mit allen Fassungen dieses Films.")


@pytest.mark.parametrize("inhalt", [None, "{", "[]", '{"2": 7, "4": {"gerechnet": "ja"}, "6": {"gerechnet": true}}',
                                    '{"2": {"gerechnet": false, "rueckfall": null}}'])
def test_bericht_stuerzt_an_der_datei_der_bildpaare_nicht_ab(bildfilm_fertig: Any, inhalt: str | None) -> None:
    """Szene 6 ist kein Bildpaar mehr, ihr Eintrag zaehlt nicht."""
    lauf = bildfilm_fertig(gerechnet=(2, 4))
    if inhalt is None:
        lauf.pfad("bildpaare.json").unlink()
    else:
        lauf.pfad("bildpaare.json").write_text(inhalt, encoding="utf-8")
    zeilen = machart(lauf)
    assert zeilen[0].endswith("nichts bestellt.") and len(zeilen) == 3
    assert zeilen[2] == "- Szene 4: Ob das Bildpaar gerechnet wurde, ist nicht vermerkt."
    assert zeilen[1].startswith("- Szene 2: ")


def vermerken(lauf: Lauf, *nummern: int) -> None:
    """Wie der Bau: neben den Clip, womit die Szene jetzt gebaut wird."""
    for nr in nummern:
        lauf.pfad(f"szenen/s{nr}-r0").mkdir(parents=True, exist_ok=True)
        lauf.schreiben_json(f"szenen/s{nr}-r0/{medien.BILD_VERMERK}", asdict(medien.szenenbild(lauf, nr)))


@pytest.mark.parametrize("neu_gebaut", [False, True])
def test_ein_spaeter_verlorenes_bild_ist_kein_ersatz(bildfilm_fertig: Any, welt: Welt, neu_gebaut: bool) -> None:
    """Fehlt nur die Datei, zeigt der Clip das Bild noch. Danach neu gebaut, zeigt er den Ersatz."""
    lauf = bildfilm_fertig(bestellt=3)
    vermerken(lauf, 1, 3, 4)
    lauf.pfad(zu_szene(lauf, 3)[0]["datei"]).unlink()
    if neu_gebaut:
        lauf.aendern(lambda stand: stand["szenen"][2].update(clip=None))
        welt.konto[1]["zustand"] = "gescheitert"
        holen(lauf, welt)
        vermerken(lauf, 3)
        fertig(lauf)
    assert medien.szenenbild(lauf, 3).art == "ersatz"
    arten = {nr: bild.art for nr, bild in medien.gebaute_bilder(lauf).items()}
    assert arten == {1: "bestellt", 3: "ersatz" if neu_gebaut else "bestellt", 4: "bestellt"}
    assert machart(lauf) == ([
        "- Machart: Bildfilm. 1 Bild aus dem Bestand, 2 bestellt für 4 Credits.",
        "- Bezahlt, aber nicht im Video: 1 Bild, zusammen 2 Credits.", f"- Szene 3: Ersatzbild. {medien.SATZ_WEG}"]
        if neu_gebaut else ["- Machart: Bildfilm. 1 Bild aus dem Bestand, 3 bestellt für 6 Credits."])


@pytest.mark.parametrize("inhalt", [
    None, "{", "[]", "{}", '{"datei": 7, "art": "ersatz", "grund": ""}', '{"datei": "x", "art": [], "grund": ""}',
    '{"datei": "x", "art": "bestand", "grund": ""}', '{"datei": "x", "art": "ersatz", "grund": null}'])
def test_ohne_brauchbaren_vermerk_gilt_das_bestellbuch(bildfilm_fertig: Any, inhalt: str | None) -> None:
    lauf = bildfilm_fertig(bestellt=2)
    ordner = lauf.pfad("szenen/s3-r0")
    ordner.mkdir(parents=True)
    if inhalt is None:
        (ordner / medien.BILD_VERMERK).mkdir()                  # so laesst er sich nicht einmal oeffnen
    else:
        (ordner / medien.BILD_VERMERK).write_text(inhalt, encoding="utf-8")
    datei = zu_szene(lauf, 3)[0]["datei"]
    assert medien.gebaute_bilder(lauf)[3] == medien.Szenenbild(datei, "bestellt", "")
    assert machart(lauf)[0].endswith("2 bestellt für 4 Credits.")


def test_gebaute_bilder_nennt_nur_gebaute_szenen(bildfilm_fertig: Any) -> None:
    lauf = bildfilm_fertig(bestellt=2)
    lauf.aendern(lambda stand: stand["szenen"][0].update(clip=None))
    assert set(medien.gebaute_bilder(lauf)) == {3}


def test_bezahlt_und_nicht_im_film(bildfilm_fertig: Any) -> None:
    lauf = bildfilm_fertig(bestellt=2)
    plaene_setzen(lauf, dict.fromkeys(range(1, 7)))
    fertig(lauf)
    assert machart(lauf) == ["- Machart: Bildfilm. 1 Bild aus dem Bestand, kein bestelltes im Film.",
                             "- Bezahlt, aber nicht im Video: 2 Bilder, zusammen 4 Credits."]


@pytest.fixture
def zwei_bestellt(bildlauf_bestellt: Any, welt: Welt) -> Callable[..., Lauf]:
    """Szene 1 ist die Vorlage, Szene 2 hat das zweite bestellte Bild, Szene 3 zeigt den Bestand. ``danach``: die
    Motive nach dem ersten Durchgang."""
    def anlegen(danach: dict[int, str | None] | None = None) -> Lauf:
        lauf = bildlauf_bestellt({1: MOTIV_A, 2: MOTIV_B, 3: None})
        holen(lauf, welt)
        if danach is not None:
            plaene_setzen(lauf, danach)
            holen(lauf, welt)
        fertig(lauf)
        return lauf

    return anlegen


UEBRIG = "- Bezahlt, aber nicht im Video: 1 Bild, zusammen 2 Credits."


def test_ein_zweiter_versuch_steht_eigens_da(zwei_bestellt: Any, welt: Welt) -> None:
    welt.urteile = [0.3, 0.1]
    lauf = zwei_bestellt()
    assert ausgegeben(lauf) == 6
    assert machart(lauf) == ["- Machart: Bildfilm. 1 Bild aus dem Bestand, 2 bestellt für 4 Credits.", UEBRIG]
    assert lauf.lesen_json(bericht.BERICHT_DATEN)["bestellt"]["credits"] == 6


def test_ein_ersetztes_motiv_steht_eigens_da(zwei_bestellt: Any) -> None:
    lauf = zwei_bestellt({1: MOTIV_A, 2: MOTIV_C, 3: None})
    assert machart(lauf) == ["- Machart: Bildfilm. 1 Bild aus dem Bestand, 2 bestellt für 4 Credits.", UEBRIG]


def test_eine_vorlage_ohne_szene_zaehlt_zu_den_uebrigen(zwei_bestellt: Any) -> None:
    lauf = zwei_bestellt({1: None, 2: MOTIV_B, 3: None})
    assert medien.vorlage(lauf) is not None
    assert machart(lauf) == ["- Machart: Bildfilm. 1 Bild aus dem Bestand, 1 bestellt für 2 Credits.", UEBRIG]


@pytest.mark.parametrize(("wie", "satz", "grund"), [
    ("gescheitert", UEBRIG, medien.SATZ_GESCHEITERT),
    ("unklar", "- Bestellt, Ausgang offen: 1 Bild, zusammen 2 Credits.", medien.SATZ_NICHT_ZU_FINDEN)])
def test_ohne_ergebnis_steht_der_preis_eigens_da(zwei_bestellt: Any, welt: Welt, wie: str, satz: str,
                                                 grund: str) -> None:
    """Was offen ist, heisst nicht bezahlt."""
    welt.geplant[2] = wie
    assert machart(zwei_bestellt()) == [
        "- Machart: Bildfilm. 1 Bild aus dem Bestand, 1 bestellt für 2 Credits.", satz,
        f"- Szene 2: Ersatzbild. {grund}"]


def test_ein_bild_das_nur_als_ersatz_zu_sehen_ist(zwei_bestellt: Any, welt: Welt) -> None:
    """Die Vorlage hat keine eigene Szene mehr, Szene 2 zeigt sie statt ihres Bildes: im Video ist sie also."""
    welt.geplant[2] = "gescheitert"
    assert machart(zwei_bestellt({1: None, 2: MOTIV_B, 3: None})) == [
        "- Machart: Bildfilm. 1 Bild aus dem Bestand, bestellte nur als Ersatz.",
        "- Bezahlt und nur als Ersatzbild im Video: 1 Bild, zusammen 2 Credits.", UEBRIG,
        f"- Szene 2: Ersatzbild. {medien.SATZ_GESCHEITERT}"]


def test_eine_vertonung_nennt_die_uebrigen_auch(zwei_bestellt: Any, welt: Welt) -> None:
    welt.urteile = [0.3, 0.1]
    stumm = zwei_bestellt()
    fassung = andere_fassung(stumm)
    fassung.schreiben_json("material.json", stumm.lesen_json("material.json"))
    fertig(fassung)
    assert machart(fassung)[:2] == ["- Machart: Bildfilm. 1 Bild aus dem Bestand, 2 für den Film bestellt, 4 Credits "
                                    "mit denen des stummen Laufs.", UEBRIG]


def test_die_vorlage_zaehlt_auch_als_kopie_zum_film(zwei_bestellt: Any) -> None:
    lauf = zwei_bestellt()
    lauf.pfad("szenen/s1-r0").mkdir(parents=True)
    lauf.schreiben_json(f"szenen/s1-r0/{medien.BILD_VERMERK}",
                        {"datei": medien.VORLAGE_DATEI, "art": "bestellt", "grund": ""})
    assert machart(lauf) == ["- Machart: Bildfilm. 1 Bild aus dem Bestand, 2 bestellt für 4 Credits."]
