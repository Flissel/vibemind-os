"""Bilder und Clips beschaffen: Obergrenze, Bestellbuch, Reihenfolge, zweiter Versuch und was der Bericht erfaehrt.

Kein Higgsfield, kein Netz, kein Modell, keine Bilderzeugung: ``Welt`` spielt alles, was nach aussen wirkt, und zaehlt
mit. Sie prueft bei jeder Bestellung, dass sie schon mit Preis im Bestellbuch steht.
"""
from __future__ import annotations

import io
import json
import random
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from spaces.marketing.claw import bild_comfy
from spaces.marketing.workers import higgsfield_cli as hf
from spaces.video.regie.werkzeuge import medien
from spaces.video.regie.werkzeuge.lauf import Lauf, LaufFehler
from spaces.video.regie.werkzeuge.medien import (BUCH_DATEI, Quellen, ausgegeben, beschaffen, fertige,
                                                 zusammenfassung)
from spaces.video.regie.werkzeuge.mischung import motiv_schluessel
from spaces.video.regie.werkzeuge.sichtpruefung import Augen, PruefungFehlt
from spaces.video.tests.regie_werkzeug_hilfe import einschub, lauf_anlegen

BILD_PREIS, CLIP_PREIS = 2.0, 8.75
GLATT: tuple[BaseException | None, bool] = (None, True)


def bild_bytes(saat: int) -> bytes:
    zufall = random.Random(saat)
    klein = Image.new("RGB", (9, 6))
    klein.putdata([tuple(zufall.randrange(256) for _ in range(3)) for _ in range(54)])
    strom = io.BytesIO()
    klein.resize((1376, 768), Image.Resampling.BICUBIC).save(strom, "JPEG")
    return strom.getvalue()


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
        self.lokal_an = True
        self.lokal_fehler: list[BaseException] = []
        self.pruefung_fehlt: str | None = None
        self.clip_angaben = {"breite": 1920, "hoehe": 1080, "dauer_s": 5.0}
        self.bilder = 0

    def quellen(self) -> Quellen:
        return Quellen(
            augen=Augen(schrift=self._schrift, motiv=self._motiv, clip=lambda _: dict(self.clip_angaben),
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
        assert (eintrag["art"], eintrag["prompt"], eintrag["preis"]) == (art, prompt, self.preise[art])
        assert (eintrag["zustand"], eintrag["nummer"]) == ("bestellt", None)
        assert datetime.fromisoformat(eintrag["zeit"]) == self.uhr and "+00:00" in eintrag["zeit"]
        self.bestellt.append((art, prompt))
        self.uhr += timedelta(seconds=2)
        auftrag = {"nummer": f"auftrag-{len(self.konto) + 1}", "prompt": prompt, "zeit": self.uhr, "art": art,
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
        assert startbild.is_file() and startbild.suffix == ".jpg"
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

    def _laden(self, url: str) -> bytes:
        self.aufrufe.append("laden")
        return next(auftrag["bytes"] for auftrag in self.konto if url.endswith(f"/{auftrag['nummer']}"))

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
        with pytest.raises(LaufFehler):
            ruf()
    assert welt.aufrufe == [] and datei.read_text(encoding="utf-8") == inhalt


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


@pytest.mark.parametrize("preis", [float("nan"), float("inf"), -1.0, "2", None, True, hf.HfFehler("x"),
                                   RuntimeError("x")])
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
    lauf, welt = neu(40, [bild("a"), bild("b")], [clip("c")], None, [bild("d"), clip("e")])
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    folge = [(art, next(n for n in "abcde" if f" {n} " in text or f" {n}." in text)) for art, text in welt.bestellt]
    assert folge == [("bild", "c"), ("clip", "c"), ("bild", "e"), ("clip", "e"), ("bild", "a"), ("bild", "b"),
                     ("bild", "d")]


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
    monkeypatch.setattr(medien, "BILD_BYTES_MAX", 100)
    szenen_setzen(lauf, [bild("b")])
    beschaffen(lauf, welt.quellen(), mit_kosten=False)
    assert "zu groß" in zusammenfassung(lauf)["entfallen"][0]


def test_pruefung_nicht_bereit_also_nichts(neu: Any) -> None:
    lauf, welt = neu(40, [clip("a")])
    welt.pruefung_fehlt = "Die Texterkennung fehlt."
    beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert welt.aufrufe == [] and buch(lauf) == [] and fertige(lauf) == {}
    assert zusammenfassung(lauf)["entfallen"] == ["Szene 1, „Clip a“: Der Einschub entfällt. Die Texterkennung fehlt."]


@pytest.mark.parametrize("credits", [0, 40])
def test_pruefung_faellt_mittendrin_aus(neu: Any, credits: int) -> None:
    """Das Bild ist da, aber ungeprueft: nicht verwendet, nicht verworfen, nichts Weiteres bestellt."""
    lauf, welt = neu(credits, [bild("a")], [bild("b")])
    quellen, rufe = welt.quellen(), []

    def schrift(bilder: list[Path]) -> list[str]:
        rufe.append(bilder)
        if len(rufe) == 2:                                              # der erste Ruf ist ``bereit``
            raise PruefungFehlt("Ausgefallen.")
        return [""] * len(bilder)

    quellen.augen.schrift = schrift
    beschaffen(lauf, quellen, mit_kosten=True)
    assert fertige(lauf) == {} and len(zusammenfassung(lauf)["entfallen"]) == 2
    assert all("Ausgefallen." in satz for satz in zusammenfassung(lauf)["entfallen"])
    assert zustaende(lauf) == ([("bild", "bezahlt", "bestellt")] if credits else [])
    beschaffen(lauf, quellen, mit_kosten=True)
    assert vorlagen(lauf, bild("a"), bild("b")) == ["bildszene"] * 2 and len(welt.bestellt) == (2 if credits else 0)


def test_laden_scheitert_und_gelingt_spaeter(neu: Any) -> None:
    lauf, welt = neu(40, [bild("a")])
    welt.lokal_an = False
    kaputt = welt.quellen()

    def laden(_: str) -> bytes:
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
        Quellen.echt().laden(url)


def test_weiterleitung_nur_auf_https() -> None:
    anfrage, weiter = urllib.request.Request("https://x.example/a"), medien._NurHttps()
    ziel = weiter.redirect_request(anfrage, io.BytesIO(), 302, "", {}, "https://y.example/b")
    assert ziel is not None and ziel.full_url == "https://y.example/b"
    with pytest.raises(ValueError):
        weiter.redirect_request(anfrage, io.BytesIO(), 302, "", {}, "http://y.example/b")


def test_laden_mit_gewoehnlichem_kopf_und_grenze(monkeypatch: pytest.MonkeyPatch) -> None:
    gesehen: list[Any] = []

    def oeffnen(_: Any, anfrage: Any, *, timeout: float) -> io.BytesIO:
        gesehen.append(anfrage.get_header("User-agent"))
        return io.BytesIO(b"x" * 50)

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", oeffnen)
    monkeypatch.setattr(medien, "CLIP_BYTES_MAX", 20)
    assert len(Quellen.echt().laden("https://x.example/a")) == 21       # eines zu viel verraet: zu gross
    assert gesehen == ["Mozilla/5.0"]


def test_lokales_bild_in_festen_massen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bild_comfy, "erzeugen", lambda *angaben: repr(angaben).encode())
    assert Quellen.echt().lokal_bild("x", 7) == b"('x', 1536, 864, 7)"


def test_speicher_leeren_wie_bild_comfy(monkeypatch: pytest.MonkeyPatch) -> None:
    anfragen: list[tuple] = []
    monkeypatch.setattr(bild_comfy, "_http", lambda *angaben: anfragen.append(angaben))
    bild_comfy.freigeben()
    Quellen.echt().lokal_freigeben()
    assert len(anfragen) == 2 and anfragen[0] == anfragen[1]


def test_musterbilder_sind_verschieden_und_voll_gross() -> None:
    bilder = [Quellen.echt().muster_bild(nummer) for nummer in range(3)]
    assert len(set(bilder)) == 3
    for roh in bilder:
        with Image.open(io.BytesIO(roh)) as offen:
            assert (offen.format, offen.size) == ("JPEG", (1920, 1080))
