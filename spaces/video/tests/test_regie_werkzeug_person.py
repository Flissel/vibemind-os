"""Die Person einer Marke im Film: ohne Adresse alles wie bisher, nie doppelt sprechen, nie eine fremde oder gesperrte
Person, und nach dem Bauen bleiben keine Zwischenbilder von ihr liegen.

Kein Netz, keine Lippen-Laufzeit, kein echter Mensch: Die Person ist ein einfarbiges Bild, ihr Clip ein paar Bytes.
"""
from __future__ import annotations

import dataclasses
import io
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from spaces.marketing.claw import video_figuren, video_setup
from spaces.marketing.workers import lippen, video_rendern, werkbank_arbeiter
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.skills.stilblatt import stilblatt_pruefen
from spaces.video.regie.werkzeuge import bauen
from spaces.video.regie.werkzeuge import person as person_modul
from spaces.video.regie.werkzeuge.bauen import (Angehalten, alle_bauen, bestand_holen, szene_bauen, ton_vorab,
                                                video_zusammenfuegen)
from spaces.video.regie.werkzeuge.lauf import ZUSAMMENFUEGEN, Lauf, LaufFehler
from spaces.video.regie.werkzeuge.person import PERSON_DATEI, Personen
from spaces.video.regie.werkzeuge.vorgaben import EIGENE_FIGUR, vorgaben
from spaces.video.tests.regie_werkzeug_hilfe import (MANDANT, BauteileAttrappe, PersonenAttrappe, bildlauf, bis_bauen,
                                                     lauf_anlegen, lauf_vorbereiten, umgebung_leeren)

ADRESSE = "http://127.0.0.1:59991"
KENNUNG, FASSUNG, ANDERE = "person_a", "a" * 64, "b" * 64


@pytest.fixture(autouse=True)
def umgebung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    umgebung_leeren(tmp_path, monkeypatch)
    for name in ("WERKBANK_ELEVENLABS_TAG", "MARKETING_VIDEO_MUSIK_ORDNER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(video_rendern, "WERKBANK", tmp_path / "werkbank")
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")


@pytest.fixture
def an(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(lippen.URL_ENV, ADRESSE)


def neuer_lauf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, figur: str | None = None, *, eigene: bool = True,
               **daten: Any) -> Lauf:
    """Acht Szenen mit Text; ``figur`` ist die der Vorgaben, bei einer Marke mit eigener Figur (``eigene``) keine."""
    lauf = lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch, **({"stimme": "setup"} | daten)))
    lauf.schreiben_json("vorgaben.json", vorgaben(lauf) | {"figur": figur,
                                                               "hinweise": [EIGENE_FIGUR] if eigene else []})
    return bis_bauen(lauf)


@pytest.fixture
def lauf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Lauf:
    return neuer_lauf(tmp_path, monkeypatch)


@pytest.fixture
def teile(tmp_path: Path) -> BauteileAttrappe:
    return BauteileAttrappe(tmp_path / "zaehler", personen=PersonenAttrappe(felder=felder(tmp_path)))


def felder(tmp_path: Path, fassung: str = FASSUNG) -> dict[str, Any]:
    """Was ``Personen.felder`` fuer eine bereite Person liefert, mit ihren Dateien in einer Ablage."""
    ordner = tmp_path / "figuren" / KENNUNG / fassung
    ordner.mkdir(parents=True, exist_ok=True)
    strom = io.BytesIO()
    Image.new("RGB", (64, 64), "#336699").save(strom, "PNG")
    for name in video_figuren.BILDER:
        (ordner / f"{name}.png").write_bytes(strom.getvalue())
    (ordner / video_figuren.BEREIT).write_bytes(b"bereit")
    return {"figur": KENNUNG, "figur_name": "Name", "schild": "Schildtext", "figur_art": "person",
            "figur_ablage": str(tmp_path / "figuren"), "figur_fassung": fassung, "figur_ausschnitt": "mitte",
            "figur_bereit": str(ordner / video_figuren.BEREIT), "kennzeichen": lippen.KENNZEICHEN}


@pytest.fixture(autouse=True)
def bilder_der_person(monkeypatch: pytest.MonkeyPatch) -> None:
    """Die Ablage prueft Bilder gegen die Pruefsumme des Clips; hier zaehlt nur, dass sie da sind."""
    def vorhandene(kennung: str, fassung: str, wurzel: Path) -> dict[str, Path]:
        bilder = {name: wurzel / kennung / fassung / f"{name}.png" for name in video_figuren.BILDER}
        return bilder if all(bild.is_file() for bild in bilder.values()) else {}

    monkeypatch.setattr(video_figuren, "vorhandene", vorhandene)


def seite(teile: BauteileAttrappe, nr: int = -1) -> str:
    return teile.seiten[nr]["index.html"].decode("utf-8")


def clip(lauf: Lauf, nr: int) -> dict:
    return lauf.stand()["szenen"][nr - 1]["clip"]


def haelt(lauf: Lauf, teile: BauteileAttrappe, nr: int = 1) -> dict:
    with pytest.raises(Angehalten):
        szene_bauen(lauf, nr, teile.bauteile())
    return lauf.stand()["halt"]


def weiter(lauf: Lauf) -> None:
    lauf.aendern(lambda stand: stand.update(halt=None))


# --- Ohne Adresse, ohne Person: wie bisher -------------------------------------------------------


@pytest.mark.parametrize("adresse", [None, "", "http://localhost:59991", "https://127.0.0.1:59991",
                                     "http://192.0.2.7:59991"])
def test_ohne_erlaubte_adresse_wie_bisher(lauf: Lauf, teile: BauteileAttrappe, monkeypatch: pytest.MonkeyPatch,
                                          adresse: str | None) -> None:
    """Die Marke haette eine Person, aber niemand fragt danach: gleiche Seite, gleicher Stand, gleiche Dateien."""
    if adresse is None:
        monkeypatch.delenv(lippen.URL_ENV, raising=False)
    else:
        monkeypatch.setenv(lippen.URL_ENV, adresse)
    alle_bauen(lauf, teile.bauteile())
    assert teile.personen.aufrufe == [] and lauf.stand()["halt"] is None
    assert not (lauf.ordner / PERSON_DATEI).exists()
    for nr in range(1, 9):
        assert set(clip(lauf, nr)) == {"datei", "dauer_s", "engine", "stimme"}
        daneben = teile.seiten[nr - 1]
        assert video_rendern.PERSON_MARKE not in daneben and not [n for n in daneben if n.startswith(("figur_", "lip"))]
        assert 'class="kennzeichen"' not in seite(teile, nr - 1)


@pytest.mark.parametrize("figur, eigene", [(None, False), ("tux", False), (None, True)])
def test_mit_adresse_ohne_person_dieselbe_seite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                teile: BauteileAttrappe, figur: str | None,
                                                eigene: bool) -> None:
    """Eine Marke mit Hausfigur, eigener Bildfigur oder ohne Figur merkt nichts von der Adresse; nur bei einer eigenen
    Figur wird nachgesehen, ob sie eine Person ist."""
    lauf, zweiter = (neuer_lauf(tmp_path, monkeypatch, figur, eigene=eigene) for _ in range(2))
    teile.personen.felder = {}
    alle_bauen(lauf, teile.bauteile())
    ohne = teile.seiten[:]
    monkeypatch.setenv(lippen.URL_ENV, ADRESSE)
    teile.seiten.clear()
    alle_bauen(zweiter, teile.bauteile())
    assert teile.seiten == ohne and len(ohne) == 8
    assert {name for name, *_ in teile.personen.aufrufe} == ({"felder"} if eigene else set())
    assert not (zweiter.ordner / PERSON_DATEI).exists()
    assert [clip(zweiter, nr) for nr in range(1, 9)] == [clip(lauf, nr) for nr in range(1, 9)]


def test_begonnener_lauf_bleibt_ohne_person(lauf: Lauf, teile: BauteileAttrappe,
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """Sonst traete sie mitten im Film zum ersten Mal auf."""
    szene_bauen(lauf, 1, teile.bauteile())
    monkeypatch.setenv(lippen.URL_ENV, ADRESSE)
    szene_bauen(lauf, 2, teile.bauteile())
    assert teile.personen.aufrufe == [] and "figur_zu.png" not in teile.seiten[1]


def test_ohne_marke_keine_person(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe,
                                 an: None) -> None:
    lauf = neuer_lauf(tmp_path, monkeypatch, mandant="allgemein", stimme="stumm", eigene=False)
    szene_bauen(lauf, 1, teile.bauteile())
    assert teile.personen.aufrufe == []


# --- Mit Person ----------------------------------------------------------------------------------


def test_person_spricht_in_der_ersten_szene(lauf: Lauf, teile: BauteileAttrappe, an: None) -> None:
    szene_bauen(lauf, 1, teile.bauteile())
    assert teile.personen.von("felder") == [(MANDANT,)]
    ((wav, ab_s, dauer_s),) = teile.personen.von("clip")
    assert wav.name == "ton.wav" and ab_s == 0 and dauer_s == pytest.approx(clip(lauf, 1)["dauer_s"])
    daneben, text = teile.seiten[0], seite(teile)
    assert daneben["lippen-0.mp4"] == b"lippen" and 'src="lippen-0.mp4"' in text
    assert f'<div class="kennzeichen">{lippen.KENNZEICHEN}</div>' in text
    assert "figur_zu.png" in daneben and 'class="figurname' not in text and "Schildtext" not in text
    assert "lippen" not in clip(lauf, 1) and lauf.stand()["halt"] is None


def test_kleine_figur_ohne_lauf(lauf: Lauf, teile: BauteileAttrappe, an: None) -> None:
    """Zwischen erster und letzter Szene steht die Person klein in der Ecke, dafuer laeuft keine Lippen-Bewegung."""
    szene_bauen(lauf, 2, teile.bauteile())
    assert teile.personen.von("clip") == [] and "figur_zu.png" in teile.seiten[0]
    assert 'class="kennzeichen"' in seite(teile)


def test_kein_skill_erreicht_das_kennzeichen() -> None:
    assert stilblatt_pruefen(".kennzeichen { color: var(--text); }") != []


@pytest.mark.parametrize("scheitert", [False, True])
def test_keine_bilder_der_person_bleiben_liegen(tmp_path: Path, lauf: Lauf, teile: BauteileAttrappe, an: None,
                                                scheitert: bool) -> None:
    if scheitert:
        teile.render_fehler = RenderFehler("HyperFrames-Render ist fehlgeschlagen.")
        assert haelt(lauf, teile)["grund"] == "bau"
    else:
        szene_bauen(lauf, 1, teile.bauteile())
    assert video_rendern.PERSON_MARKE in teile.seiten[0]            # raeumt nach einem Absturz die Werkbank auf
    assert list((tmp_path / "werkbank" / "renders").iterdir()) == []
    assert {p.name for p in (lauf.ordner / "szenen" / "s1-r0").iterdir()} == (
        {"ton.wav", "gesprochen.json"} | (set() if scheitert else {"clip.mp4"}))


def test_stummer_lauf_zeigt_sie_ohne_lippen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe,
                                            an: None) -> None:
    teile.personen.laeuft = False
    lauf = neuer_lauf(tmp_path, monkeypatch, stimme="stumm")
    szene_bauen(lauf, 1, teile.bauteile())
    assert {name for name, *_ in teile.personen.aufrufe} == {"felder"} and "figur_zu.png" in teile.seiten[0]


# --- Vor und nach dem Sprechen -------------------------------------------------------------------


def test_laufzeit_antwortet_nicht_vor_dem_sprechen(lauf: Lauf, teile: BauteileAttrappe, an: None) -> None:
    teile.personen.laeuft = False
    assert haelt(lauf, teile) == {"grund": "lippen", "satz": person_modul.SATZ_LIPPEN}
    assert teile.von("sprechen") == [] and not list(teile.ordner.glob("*.jsonl"))

    teile.personen.laeuft = True
    weiter(lauf)
    szene_bauen(lauf, 1, teile.bauteile())
    assert len(teile.von("sprechen")) == 1 and "lippen-0.mp4" in teile.seiten[0]


def test_ton_ist_da_die_laufzeit_nicht(lauf: Lauf, teile: BauteileAttrappe, an: None) -> None:
    teile.render_fehler = RenderFehler("HyperFrames-Render ist fehlgeschlagen.")
    haelt(lauf, teile)
    teile.render_fehler, teile.personen.laeuft, teile.personen.grund = None, False, "ausgefallen"
    weiter(lauf)
    szene_bauen(lauf, 1, teile.bauteile())
    assert len(teile.von("sprechen")) == 1                          # nie noch einmal
    assert clip(lauf, 1)["lippen"] == ["ausfaelle"]
    assert "lippen-0.mp4" not in teile.seiten[-1] and "figur_zu.png" in teile.seiten[-1]


@pytest.mark.parametrize("grund", ["ausgefallen", "gekappt"])
def test_ohne_lippen_clip_standbild_und_hinweis(lauf: Lauf, teile: BauteileAttrappe, an: None, grund: str) -> None:
    teile.personen.grund, zaehler = grund, "gekappt" if grund == "gekappt" else "ausfaelle"
    alle_bauen(lauf, teile.bauteile())
    assert lauf.stand()["halt"] is None
    assert clip(lauf, 1)["lippen"] == clip(lauf, 8)["lippen"] == [zaehler] and "lippen" not in clip(lauf, 2)
    satz = {"ausgefallen": werkbank_arbeiter.SATZ_LIPPEN_AUSGEFALLEN,
            "gekappt": werkbank_arbeiter.SATZ_LIPPEN_GEKAPPT}[grund]
    assert bauen._lippen_hinweise(lauf.stand()["szenen"]) == [satz]


def test_nach_einem_zeitlimit_wartet_die_naechste_szene(lauf: Lauf, teile: BauteileAttrappe, an: None) -> None:
    """Eine Laufzeit, die antwortet, aber am Auftrag haengt, liesse sonst jede Szene sprechen und dann scheitern."""
    teile.personen.grund = "eingestellt"
    szene_bauen(lauf, 1, teile.bauteile())
    assert clip(lauf, 1)["lippen"] == ["ausfaelle"]
    assert haelt(lauf, teile, 2)["grund"] == "lippen" and len(teile.von("sprechen")) == 1

    teile.uhr += timedelta(seconds=lippen.SPERRE_S + 1)
    teile.personen.grund = None
    weiter(lauf)
    szene_bauen(lauf, 2, teile.bauteile())
    assert len(teile.von("sprechen")) == 2


def test_mit_dem_echten_lippen_baustein(tmp_path: Path, lauf: Lauf, teile: BauteileAttrappe, an: None) -> None:
    """Nur die Laufzeit ist eine Attrappe. Derselbe Ton geht nach einem gescheiterten Render nicht noch einmal hin."""
    laeufe: list[Path] = []

    def bewegen(url: str, bereit: Path, ton: Path, ziel: Path) -> object:
        laeufe.append(bereit)
        if len(laeufe) > 1:
            return lippen.ZEITLIMIT
        ziel.write_bytes(b"bewegt")
        return True

    bauteile = teile.bauteile()
    bauteile.personen.laeufe = lambda person: lippen.Lippen(
        ADRESSE, person["figur"], person["figur_fassung"], Path(person["figur_bereit"]), 40.0,
        wurzel=Path(person["figur_ablage"]), bewegen=bewegen)
    teile.render_fehler = RenderFehler("HyperFrames-Render ist fehlgeschlagen.")
    with pytest.raises(Angehalten):
        szene_bauen(lauf, 1, bauteile)
    teile.render_fehler = None
    weiter(lauf)
    szene_bauen(lauf, 1, bauteile)
    assert [s["lippen-0.mp4"] for s in teile.seiten] == [b"bewegt"] * 2 and len(laeufe) == 1
    assert "lippen" not in clip(lauf, 1) and len(teile.von("sprechen")) == 1

    def laenger(stand: dict) -> None:                               # sonst waere es derselbe Ton wie in Szene 1
        text = stand["szenen"][7]["text"]
        text["sprechtext"] = f"Also {text['sprechtext']}"

    lauf.aendern(laenger)
    szene_bauen(lauf, 8, bauteile)                                  # Zeitlimit: Standbild, danach Pause
    assert clip(lauf, 8)["lippen"] == ["ausfaelle"] and "lippen-0.mp4" not in teile.seiten[-1]
    with pytest.raises(Angehalten):
        szene_bauen(lauf, 2, bauteile)
    assert len(teile.von("sprechen")) == 2


# --- Nur die eigene, nur mit Einwilligung ---------------------------------------------------------


def test_person_nicht_bereit_haelt_vor_dem_sprechen(lauf: Lauf, teile: BauteileAttrappe, an: None) -> None:
    teile.personen.felder = {"grund": lippen.PERSON_NICHT_BEREIT}
    assert haelt(lauf, teile) == {"grund": "figur", "satz": person_modul.SATZ_PERSON}
    assert teile.von("sprechen") == [] and teile.seiten == []


@pytest.mark.parametrize("danach", ["weg", "andere fassung", "anderer ausschnitt"])
def test_geaenderte_oder_gesperrte_person_haelt(tmp_path: Path, lauf: Lauf, teile: BauteileAttrappe, an: None,
                                                danach: str) -> None:
    szene_bauen(lauf, 1, teile.bauteile())
    teile.personen.felder = {"weg": {}, "andere fassung": felder(tmp_path, ANDERE),
                             "anderer ausschnitt": felder(tmp_path) | {"figur_ausschnitt": "ende"}}[danach]
    assert haelt(lauf, teile, 2) == {"grund": "figur", "satz": person_modul.SATZ_GEAENDERT}
    assert len(teile.von("sprechen")) == 1 and len(teile.seiten) == 1


def test_freigabe_weg_vor_dem_zusammenfuegen(lauf: Lauf, teile: BauteileAttrappe, an: None,
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    alle_bauen(lauf, teile.bauteile())
    monkeypatch.setattr(Lauf, "schritt", lambda _: ZUSAMMENFUEGEN)
    teile.personen.felder = {}
    with pytest.raises(Angehalten):
        video_zusammenfuegen(lauf, teile.bauteile())
    assert lauf.stand()["halt"] == {"grund": "figur", "satz": person_modul.SATZ_GEAENDERT}
    assert teile.von("zusammenfuegen") == [] and not list(lauf.ordner.glob("*.mp4"))


def test_adresse_verschwindet_mitten_im_lauf(lauf: Lauf, teile: BauteileAttrappe,
                                             monkeypatch: pytest.MonkeyPatch, an: None) -> None:
    szene_bauen(lauf, 1, teile.bauteile())
    monkeypatch.delenv(lippen.URL_ENV)
    assert haelt(lauf, teile, 2)["grund"] == "lippen" and len(teile.von("sprechen")) == 1


# --- Die echte Person: Setup, Clip, Adresse, alles ohne Netz -------------------------------------


@pytest.fixture
def setup_holen(monkeypatch: pytest.MonkeyPatch) -> Callable[[dict | None], None]:
    def setzen(setup: dict | None) -> None:
        monkeypatch.setattr(person_modul.vorgaben, "_setup_holen", lambda mandant: setup)
    return setzen


def _setup(**figur: Any) -> dict:
    return {"figuren_gesperrt": [], "figur": {"kennung": KENNUNG, "name": "Name", "quelle": "ablage", "art": "person",
                                              "fassung": FASSUNG, "ausschnitt": "ende"} | figur}


def test_echte_felder_einer_person(setup_holen: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    gefragt: list[Any] = []

    def figur_felder(werte: Any, bild: Any, clip_holen: Any) -> dict:
        gefragt.append((werte.figur, werte.figur_art, clip_holen(KENNUNG)))
        return {"figur": KENNUNG, "figur_art": "person"}

    monkeypatch.setenv("MARKETING_BILD_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("MARKETING_BILD_KEY", "k")
    monkeypatch.setattr(lippen, "figur_felder", figur_felder)
    monkeypatch.setattr(video_setup, "figur_clip_holen", lambda url, key, kennung: (url, key, kennung))
    setup_holen(_setup())
    assert Personen.echt().felder(MANDANT) == {"figur": KENNUNG, "figur_art": "person", "figur_ausschnitt": "ende"}
    assert gefragt == [(KENNUNG, "person", ("http://127.0.0.1:1", "k", KENNUNG))]


@pytest.mark.parametrize("setup", [None, {}, _setup(art="mundbilder"), _setup() | {"ohne_figur": True},
                                   {"figuren_gesperrt": [KENNUNG], "hinweise": ["figur_nicht_mehr_erlaubt"]}])
def test_echte_felder_ohne_person(setup_holen: Any, monkeypatch: pytest.MonkeyPatch, setup: dict | None) -> None:
    monkeypatch.setattr(lippen, "figur_felder", lambda *_: pytest.fail("keine Person, nichts zu holen"))
    setup_holen(setup)
    assert Personen.echt().felder(MANDANT) == {}


def test_setup_nicht_lesbar(setup_holen: Any) -> None:
    setup_holen({"nicht_lesbar": True})
    with pytest.raises(LaufFehler, match="Video-Setup"):
        Personen.echt().felder(MANDANT)


def test_echte_laeufe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(lippen.URL_ENV, ADRESSE)
    monkeypatch.setenv(lippen.MAX_S_ENV, "12")
    lp = Personen.echt().laeufe(felder(tmp_path))
    assert isinstance(lp, lippen.Lippen)
    assert (lp.url, lp.kennung, lp.fassung, lp.max_s, lp.wurzel) == (ADRESSE, KENNUNG, FASSUNG, 12.0,
                                                                     tmp_path / "figuren")
    assert lp.bereit.read_bytes() == b"bereit"


def test_kein_personen_teil_hat_eine_vorgabe() -> None:
    assert all(feld.default is dataclasses.MISSING and feld.default_factory is dataclasses.MISSING
               for feld in dataclasses.fields(Personen))


def test_hinweis_steht_im_fertigen_video(lauf: Lauf, teile: BauteileAttrappe, an: None,
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    teile.personen.grund = "ausgefallen"
    alle_bauen(lauf, teile.bauteile())
    monkeypatch.setattr(Lauf, "schritt", lambda _: ZUSAMMENFUEGEN)
    assert video_zusammenfuegen(lauf, teile.bauteile())["hinweise"] == [werkbank_arbeiter.SATZ_LIPPEN_AUSGEFALLEN]


# --- Bildfilm ------------------------------------------------------------------------------------


def test_bildfilm_fragt_nie_nach_der_person(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teile: BauteileAttrappe,
                                            an: None) -> None:
    """Er zeigt sie nicht: Weder ihre fehlende Freigabe noch die stehende Lippen-Laufzeit haelt ihn."""
    film = bildlauf(tmp_path, monkeypatch, stimme="setup")
    film.schreiben_json("vorgaben.json", vorgaben(film) | {"hinweise": [EIGENE_FIGUR]})
    bis_bauen(film, szenen=6)
    teile.personen.felder, teile.personen.laeuft = {"grund": lippen.PERSON_NICHT_BEREIT}, False
    ton_vorab(film, teile.bauteile())
    bestand_holen(film, teile.bauteile())
    alle_bauen(film, teile.bauteile())
    film.aendern(lambda stand: stand["befunde"].append({"konzept": "getroffen"}))
    video_zusammenfuegen(film, teile.bauteile())
    assert film.schritt() == "fertig" and len(teile.von("sprechen")) == 6
    assert teile.personen.aufrufe == [] and not (film.ordner / PERSON_DATEI).exists()
