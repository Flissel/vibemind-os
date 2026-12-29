"""Bildfilm der Video-Regie: die Ebenen der Einblendungen, der Clip einer Szene, Quellenkarte und Aufdruck. Mit ffmpeg
wird nur gerendert, was sich an den Argumenten nicht zeigt; jeder Clip entsteht einmal je Datei."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageChops, ImageDraw, ImageFont

from spaces.marketing.workers import video_rendern
from spaces.marketing.workers.video_rendern import RenderFehler
from spaces.video.regie.werkzeuge import bauen, bauteile, bildbau, bildpaar
from spaces.video.regie.werkzeuge.bildbau import BREITE, HOEHE, RAND, Ebene
from spaces.video.regie.werkzeuge.bildfilm import Auftritt
from spaces.video.regie.werkzeuge.bildpaar import Paarplan
from spaces.video.tests.regie_werkzeug_hilfe import BauteileAttrappe, ton_dauer

braucht_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                                    reason="ffmpeg fehlt")
GRAU = (120, 120, 120)
ORANGE = (200, 110, 40)


def musterbild(ordner: Path, farbe: tuple[int, int, int] = GRAU) -> Path:
    """Eine Flaeche in ``farbe``, in deren oberer Haelfte ein helles Feld liegt."""
    bild = Image.new("RGB", (BREITE, HOEHE), farbe)
    ImageDraw.Draw(bild).rectangle((800, 100, 1100, 300), fill=(230, 230, 230))
    ziel = ordner / "bild.jpg"
    bild.save(ziel, "JPEG", quality=95)
    return ziel


def titel(text: str = "Wie Holz hält", unterzeile: str = "") -> dict[str, Any]:
    return {"einblendung": {"art": "titel", "titel": text, "unterzeile": unterzeile}}


def reihe(*woerter: str) -> dict[str, Any]:
    return {"einblendung": {"art": "wortreihe", "ab_satz": 0, "woerter": list(woerter)}}


def tafel(*punkte: str, ueberschrift: str = "Drei Dinge") -> dict[str, Any]:
    return {"einblendung": {"art": "tafel", "ab_satz": 0, "ueberschrift": ueberschrift, "punkte": list(punkte)}}


def ebene(ordner: Path, plan: Mapping[str, Any], stufe: int) -> Image.Image:
    """Das Bild zu einer einzelnen Stufe."""
    auftritt = Auftritt(plan["einblendung"]["art"], stufe, 0.4, 1.6)
    (eine,) = bildbau.ebenen(plan, musterbild(ordner), [auftritt], ordner)
    with Image.open(eine.datei) as offen:
        return offen.copy()


def unterschied(a: Image.Image, b: Image.Image) -> tuple[int, int, int, int] | None:
    """Das kleinste Rechteck um alles, worin sich zwei Ebenen unterscheiden, Deckkraft eingeschlossen."""
    felder = [ImageChops.difference(x, y).getbbox() for x, y in zip(a.split(), b.split(), strict=True)]
    felder = [feld for feld in felder if feld]
    if not felder:
        return None
    links, oben, rechts, unten = zip(*felder)
    return min(links), min(oben), max(rechts), max(unten)


# --- Ebenen --------------------------------------------------------------------------------------------------------


def test_je_stufe_der_wortreihe_ein_bild_mit_ihrer_zeit(tmp_path: Path) -> None:
    plan = reihe("Wärme", "Druck", "Ruhe")
    a = [Auftritt("wortreihe", 1, 1.4, 3.6), Auftritt("wortreihe", 2, 3.6, 5.7), Auftritt("wortreihe", 3, 5.7, 5.9)]
    e = bildbau.ebenen(plan, musterbild(tmp_path), a, tmp_path)
    assert [(x.start_s, x.ende_s) for x in e] == [(1.4, 3.6), (3.6, 5.7), (5.7, 5.9)]
    bilder = [Image.open(x.datei) for x in e]
    assert all(b.size == (1920, 1080) and b.mode == "RGBA" for b in bilder)
    assert bilder[0].tobytes() != bilder[1].tobytes() != bilder[2].tobytes()


def test_ohne_einblendung_keine_ebene(tmp_path: Path) -> None:
    assert bildbau.ebenen({"einblendung": None}, musterbild(tmp_path), [], tmp_path) == []


def test_tafel_deckt_und_titel_und_wortreihe_lassen_oben_frei(tmp_path: Path) -> None:
    assert ebene(tmp_path, tafel("Wärme"), 0).getchannel("A").getextrema() == (255, 255)
    for plan, stufe in ((titel(), 0), (reihe("Wärme", "Druck"), 1)):
        deckkraft = ebene(tmp_path, plan, stufe).getchannel("A")
        assert deckkraft.crop((0, 0, BREITE, HOEHE // 2)).getextrema() == (0, 0)
        assert deckkraft.getpixel((5, HOEHE - 1)) == 200


def test_tafel_zeigt_das_bild_dunkel_im_grund(tmp_path: Path) -> None:
    assert ebene(tmp_path, tafel("Wärme"), 0).getpixel((1500, 900)) == pytest.approx((46, 46, 46, 255), abs=2)


def test_eine_stufe_aendert_nur_das_neue(tmp_path: Path) -> None:
    """Sonst flackerte beim Wechsel, was stehen bleibt."""
    plan = reihe("Wärme", "Druck", "Ruhe")
    eins, zwei, drei = (ebene(tmp_path, plan, stufe) for stufe in (1, 2, 3))
    zweites, drittes = unterschied(eins, zwei), unterschied(zwei, drei)
    assert zweites and drittes and zweites[2] < drittes[0]
    plan = tafel("Wärme", "Druck")
    null, eins, zwei = (ebene(tmp_path, plan, stufe) for stufe in (0, 1, 2))
    erster, zweiter = unterschied(null, eins), unterschied(eins, zwei)
    assert erster and zweiter and 400 <= erster[1] and erster[3] < 478 <= zweiter[1]


def test_punkte_der_tafel_stehen_im_festen_abstand(tmp_path: Path) -> None:
    null, eins, zwei, drei = (ebene(tmp_path, tafel("Wärme", "Wärme", "Wärme"), stufe) for stufe in range(4))
    felder = [unterschied(null, eins), unterschied(eins, zwei), unterschied(zwei, drei)]
    assert felder[0]
    links, oben, rechts, unten = felder[0]
    assert felder == [(links, oben + k * 78, rechts, unten + k * 78) for k in range(3)]


def test_blasse_woerter_scheinen_ueber_dem_verlauf(tmp_path: Path) -> None:
    """Ein blasses Wort liegt auf dem Verlauf und macht ihn dort nicht durchsichtiger."""
    blass = ebene(tmp_path, reihe("IIII", "Druck"), 1).getchannel("A")
    grund = ebene(tmp_path, titel("x"), 0).getchannel("A")
    zeile = (300, 850, BREITE, 940)                       # links davon steht der Titel
    assert ImageChops.subtract(grund.crop(zeile), blass.crop(zeile)).getbbox() is None


LANG = "W" * 60
UNTEN = HOEHE - 80                       # darunter liegt der Aufdruck


@pytest.mark.parametrize(("lang", "kurz", "stufe"), [
    (titel(LANG), titel("i"), 0), (titel(LANG, "W" * 90), titel("i"), 0), (titel("i", "Wort " * 18), titel("i"), 0),
    (tafel(LANG, LANG, LANG, ueberschrift="W" * 40), tafel("i", "i", "i", ueberschrift="i"), 3),
    (reihe(*["W" * 24] * 4), titel("i"), 4), (reihe("ein langes Wort mit Raum", "W" * 24), titel("i"), 2)])
def test_kein_text_laeuft_aus_dem_bild(tmp_path: Path, lang: dict, kurz: dict, stufe: int) -> None:
    feld = unterschied(ebene(tmp_path, lang, stufe), ebene(tmp_path, kurz, stufe if "punkte" in kurz["einblendung"]
                                                           else 0))
    assert feld is not None
    assert RAND - 5 <= feld[0] and feld[2] <= BREITE - RAND and feld[3] <= UNTEN
    assert feld[1] >= 200


@pytest.mark.parametrize("groesste", [(72, 44), (32, 32), (42, 34)])
@pytest.mark.parametrize("text", [LANG, "W" * 90, "Ein " + LANG + " Ende", "𒐫" * 60, "🙂" * 60])
def test_umbruch_verliert_nichts_und_passt(text: str, groesste: tuple[int, int]) -> None:
    schrift, zeilen = bildbau._einpassen(text, groesste, 1500, 2)
    assert "".join(zeilen).replace(" ", "") == text.replace(" ", "")
    assert len(zeilen) <= 2 and all(schrift.getlength(zeile) <= 1500 for zeile in zeilen)


def test_schrift_wird_erst_kleiner_und_dann_umbrochen() -> None:
    schrift, zeilen = bildbau._einpassen("Wie Holz hält", (72, 44), 1740, 3)
    assert (schrift.size, zeilen) == (72, ["Wie Holz hält"])
    schrift, zeilen = bildbau._einpassen("Warum eine gute Fuge ohne Nagel und ohne Schraube hält", (72, 44), 1740, 3)
    assert 44 <= schrift.size < 72 and (72 - schrift.size) % 4 == 0 and len(zeilen) == 1
    schrift, zeilen = bildbau._einpassen("Wort " * 24, (72, 44), 1740, 3)
    assert schrift.size == 44 and len(zeilen) == 2 and all(zeile.startswith("Wort") for zeile in zeilen)


def test_zeichen_ohne_glyphe_wirft_nicht(tmp_path: Path) -> None:
    ebene(tmp_path, titel("Holz 🙂 hält", "🙂"), 0)
    ebene(tmp_path, reihe("🙂", "Druck"), 1)
    ebene(tmp_path, tafel("🙂", ueberschrift="🙂\nzwei"), 1)
    bildbau.karte_bild(["🙂 (2024): Leitfaden Beispiel\nzweite Zeile", ""], tmp_path / "karte.png")


def test_schrift_der_umgebung_geht_vor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gefragt: list[str] = []

    def fehlt(name: str, groesse: int) -> ImageFont.FreeTypeFont:
        gefragt.append(Path(name).name)
        raise OSError("cannot open resource")

    monkeypatch.setenv(bildbau.SCHRIFT_UMGEBUNG, str(tmp_path / "gibt-es-nicht.ttf"))
    ebene(tmp_path, titel(), 0)
    monkeypatch.setattr(bildbau.ImageFont, "truetype", fehlt)
    monkeypatch.setattr(bildbau.ImageFont, "load_default", lambda size: ("eingebaut", size))
    assert bildbau._schrift(40) == ("eingebaut", 40)
    assert gefragt == ["gibt-es-nicht.ttf", "segoeui.ttf", "DejaVuSans.ttf"]
    gefragt.clear()
    monkeypatch.delenv(bildbau.SCHRIFT_UMGEBUNG)
    bildbau._schrift(40, halbfett=True)
    assert gefragt == ["seguisb.ttf", "DejaVuSans-Bold.ttf"]


def test_aufdruck_liegt_unten_links_und_unter_jeder_einblendung(tmp_path: Path) -> None:
    with Image.open(bildbau.aufdruck_bild(tmp_path / "aufdruck.png")) as bild:
        assert bild.size == (BREITE, HOEHE) and bild.mode == "RGBA"
        links, oben, rechts, unten = bild.getchannel("A").getbbox()
    assert 40 <= links < 60 and UNTEN < oben < HOEHE - 50 and rechts < 700 and unten < HOEHE


def helligkeit(farben: np.ndarray) -> np.ndarray:
    """Relative Leuchtdichte nach WCAG, 0 bis 1."""
    anteile = farben[..., :3] / 255
    linear = np.where(anteile <= 0.04045, anteile / 12.92, ((anteile + 0.055) / 1.055) ** 2.4)
    return linear @ np.array([0.2126, 0.7152, 0.0722])


@pytest.mark.parametrize("grund", ["weiss", "schwarz", "grau", "streifen"])
def test_aufdruck_ist_auf_jedem_bild_gross_und_hebt_sich_ab(tmp_path: Path, grund: str) -> None:
    """Mindestens 28 Bildpunkte hoch, und jeder Grund rund um die Schrift mindestens 7:1 dunkler als sie."""
    farbe = {"weiss": (255, 255, 255), "schwarz": (0, 0, 0)}.get(grund, GRAU)
    unter = Image.new("RGBA", (BREITE, HOEHE), farbe)
    if grund == "streifen":
        for x in range(0, BREITE, 8):
            ImageDraw.Draw(unter).rectangle((x, 0, x + 3, HOEHE), fill=(255, 255, 255))
    with Image.open(bildbau.aufdruck_bild(tmp_path / "aufdruck.png")) as aufdruck:
        links, oben, rechts, unten = aufdruck.getchannel("A").getbbox()
        unter.alpha_composite(aufdruck)
    innen = (links + 3, oben + 3, rechts - 3, unten - 3)        # ohne die runden Ecken der Platte
    platte = helligkeit(np.asarray(unter.crop(innen)).astype(float))
    schrift = platte > 0.8
    zeilen, spalten = np.nonzero(schrift)
    assert schrift.any() and zeilen.max() - zeilen.min() + 1 >= 28
    streifen = platte[:zeilen.min() - 1, spalten.min():spalten.max()]       # ueber der Schrift liegt nur Platte
    assert streifen.shape[0] >= 3
    assert (platte[schrift].min() + 0.05) / (streifen.max() + 0.05) >= 7


def test_schrift_des_aufdrucks_ist_mindestens_28_punkte_gross(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    groessen: list[int] = []
    schrift = bildbau._schrift
    monkeypatch.setattr(bildbau, "_schrift", lambda groesse, **angaben: groessen.append(groesse) or
                        schrift(groesse, **angaben))
    bildbau.aufdruck_bild(tmp_path / "aufdruck.png")
    assert groessen and min(groessen) >= 28


def kartenfeld(ordner: Path, eintraege: Sequence[str]) -> tuple[int, int, int, int]:
    """Das kleinste Rechteck um alles, was auf der Karte steht."""
    with Image.open(bildbau.karte_bild(eintraege, ordner / "karte.png")) as karte:
        assert karte.size == (BREITE, HOEHE) and karte.getpixel((0, 0)) == (0, 0, 0)
        feld = karte.getbbox()
    assert feld is not None
    return feld


def test_quellenkarte_ist_schwarz_mit_ihren_zeilen(tmp_path: Path) -> None:
    links, oben, rechts, unten = kartenfeld(tmp_path, ["Muster GmbH (2024): Leitfaden Beispiel"] * 5 + ["W" * 70])
    assert 145 <= links <= 160 and 330 <= oben <= 370 and rechts <= BREITE - RAND and unten < 450 + 6 * 64


@pytest.mark.parametrize("anzahl", [1, 4, 6, 8, 12])
@pytest.mark.parametrize(("herausgeber", "titel"), [
    ("Musterverband der Betriebe und Werkstätten " * 11, "Übergabe am Morgen und am Abend " * 15),
    ("Muster GmbH", "WWWWWWWW " * 55), ("W" * 500, "W" * 500), ("Muster GmbH", "Leitfaden")],
    ids=["beide lang", "langer titel", "ohne wortgrenze", "kurz"])
def test_volle_quellenkarte_bleibt_im_bild_und_ueber_dem_aufdruck(tmp_path: Path, anzahl: int, herausgeber: str,
                                                                  titel: str) -> None:
    kopf = {"herausgeber": herausgeber, "jahr": "2024", "titel": titel}
    eintraege = bauen.karten_zeilen([kopf] * anzahl)
    assert len(eintraege) == min(anzahl, 6) and all(eintrag.count("\n") <= 1 for eintrag in eintraege)
    for zeile in "\n".join(eintraege).split("\n"):        # sonst schnitte ``karte_bild`` den Rest still weg
        assert bildbau.karten_umbruch(zeile) == [zeile]
    links, oben, rechts, unten = kartenfeld(tmp_path, eintraege)
    with Image.open(bildbau.aufdruck_bild(tmp_path / "aufdruck.png")) as aufdruck:
        platte = aufdruck.getchannel("A").getbbox()
    assert links >= 145 and rechts <= BREITE - RAND and oben >= 100 and platte is not None and unten < platte[1]


def test_zweite_zeile_steht_naeher_als_der_naechste_eintrag(tmp_path: Path) -> None:
    def unterkante(*eintraege: str) -> int:
        return kartenfeld(tmp_path, eintraege)[3]

    eins = unterkante("H")
    assert 0 < unterkante("H\nH") - eins < unterkante("H", "H") - eins


# --- Argumente -----------------------------------------------------------------------------------------------------


def filtertext(args: list[str]) -> str:
    return args[args.index("-filter_complex") + 1]


def folge(*zeiten: float) -> list[Ebene]:
    """Lueckenlos aneinander: ``zeiten`` sind die Grenzen."""
    return [Ebene(Path(f"e{nr}.png"), a, b) for nr, (a, b) in enumerate(zip(zeiten, zeiten[1:]))]


def test_szene_ohne_einblendung_hat_kein_overlay() -> None:
    args = bildbau.szene_argumente(Path("b.jpg"), [], Path("t.wav"), 8.0, Path("z.mp4"))
    assert "overlay" not in " ".join(args) and args.count("-i") == 2 and "-loop" not in args


def test_szene_argumente(tmp_path: Path) -> None:
    ordner = tmp_path / "a, b'[c]"
    ebenen = [Ebene(ordner / f"e{nr}.png", a, b) for nr, (a, b) in enumerate([(1.4, 3.6), (3.6, 5.7), (5.7, 7.6)])]
    args = bildbau.szene_argumente(ordner / "b.jpg", ebenen, ordner / "t.wav", 8.0, ordner / "z.mp4")
    assert isinstance(args, list) and all(isinstance(arg, str) for arg in args)
    assert args[0] == "ffmpeg" and args[-1] == str(ordner / "z.mp4")
    text = filtertext(args)
    assert ("scale=3840:2160:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv444p,"
            "zoompan=z='1+0.05*on/240':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            ":d=240:s=1920x1080:fps=30") in text
    assert "fade=t=in:st=0:d=0.350,fade=t=out:st=7.650:d=0.350,setsar=1" in text
    assert "a, b" not in text and "png" not in text
    for wert in ("libx264", "yuv420p", "48000", "aac", "+faststart", "8.000"):
        assert wert in args
    assert all(args.count(str(eine.datei)) == 1 for eine in ebenen)
    assert args.index(str(ordner / "b.jpg")) == args.index("-i") + 1 and "-loop" not in args[:args.index("-i")]


def test_paarszene_ist_eine_bildszene_mit_dem_clip_als_bild() -> None:
    ebenen = [*folge(1.0, 3.0, 5.0), Ebene(Path("e9.png"), 5.5, 7.6)]
    szene, paar = (bauer(Path("quelle"), ebenen, Path("t.wav"), 8.0, Path("z.mp4"))
                   for bauer in (bildbau.szene_argumente, bildbau.paarszene_argumente))
    ort = szene.index("-filter_complex") + 1
    kopf, rest = szene[ort].split("[szene];", 1)
    kopf_paar, rest_paar = paar[ort].split("[szene];", 1)
    assert "zoompan" in kopf and "zoompan" not in kopf_paar and "scale" not in kopf_paar
    assert rest_paar == rest and "end_frame=240" in kopf_paar
    assert paar[:ort] == szene[:ort] and paar[ort + 1:] == szene[ort + 1:]
    assert paar[paar.index("-i") + 1] == "quelle" and "-loop" not in paar[:paar.index("-i")]


def test_einheitsformat_wie_ein_folienclip() -> None:
    """Alles, was ``normal_argumente`` ueber die Ausgabe sagt, sagen auch die vier eigenen Laeufe."""
    soll = video_rendern.normal_argumente(Path("a"), Path("z.mp4"))
    paare = {(soll[i], soll[i + 1]) for i, arg in enumerate(soll) if arg in ("-r", "-c:v", "-pix_fmt", "-c:a", "-ar",
                                                                          "-ac", "-movflags")}
    assert len(paare) == 7
    for args in (bildbau.szene_argumente(Path("b"), [], Path("t"), 2.0, Path("z.mp4")),
                 bildbau.paarszene_argumente(Path("c"), [], Path("t"), 2.0, Path("z.mp4")),
                 bildbau.karte_argumente(Path("k"), Path("z.mp4")),
                 bildbau.abschluss_argumente(Path("f"), Path("k"), Path("a"), Path("z.mp4"))):
        assert paare <= set(zip(args, args[1:])) and "setsar=1" in filtertext(args)


def test_eine_einzelne_ebene_blendet_ein_und_aus() -> None:
    text = filtertext(bildbau.szene_argumente(Path("b"), folge(0.4, 3.4), Path("t"), 8.0, Path("z")))
    assert "fade=t=in:st=0.400:d=0.600:alpha=1,fade=t=out:st=3.000:d=0.400:alpha=1" in text
    assert "overlay=0:0:enable='between(t,0.400,3.400)'" in text and "xfade" not in text


def test_bis_zum_szenenende_blendet_keine_ebene_aus() -> None:
    text = filtertext(bildbau.szene_argumente(Path("b"), folge(0.4, 8.0), Path("t"), 8.0, Path("z")))
    assert text.count("alpha=1") == 1


def test_eine_folge_blendet_nur_an_ihren_enden() -> None:
    text = filtertext(bildbau.szene_argumente(Path("b"), folge(1.0, 3.0, 5.0, 7.6), Path("t"), 8.0, Path("z")))
    assert text.count("alpha=1") == 2 and text.count("overlay=") == 1
    assert "fade=t=in:st=1.000:d=0.600:alpha=1,fade=t=out:st=7.200:d=0.400:alpha=1" in text
    assert re.findall(r"xfade=transition=fade:duration=([\d.]+):offset=([\d.]+)", text) == [("0.600", "2.000"),
                                                                                         ("0.600", "4.000")]


def test_kurze_stufen_blenden_kuerzer() -> None:
    text = filtertext(bildbau.szene_argumente(Path("b"), folge(1.0, 1.2, 3.0, 3.2, 3.4), Path("t"), 4.0, Path("z")))
    assert "fade=t=in:st=1.000:d=0.200:alpha=1,fade=t=out:st=3.300:d=0.100:alpha=1" in text
    assert re.findall(r"duration=([\d.]+)", text) == ["0.200", "0.200", "0.100"]
    text = filtertext(bildbau.szene_argumente(Path("b"), folge(1.0, 1.2), Path("t"), 4.0, Path("z")))
    assert "fade=t=in:st=1.000:d=0.100:alpha=1,fade=t=out:st=1.100:d=0.100:alpha=1" in text


def test_ebenen_mit_luecke_blenden_jede_fuer_sich() -> None:
    ebenen = [Ebene(Path("e0"), 1.0, 2.0), Ebene(Path("e1"), 3.0, 4.0)]
    text = filtertext(bildbau.szene_argumente(Path("b"), ebenen, Path("t"), 8.0, Path("z")))
    assert text.count("overlay=") == 2 and text.count("alpha=1") == 4 and "xfade" not in text


# --- Bauteile ------------------------------------------------------------------------------------------------------


def test_echte_bauteile_zeichnen_rufen_ffmpeg_und_raeumen_auf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gerufen: list[list[str]] = []
    code = 0

    def lauf(args: list[str], *_: Any) -> int:
        eingaben = [Path(args[i + 1]) for i, arg in enumerate(args) if arg == "-i"]
        assert all(datei.is_file() for datei in eingaben if datei.suffix == ".png")
        gerufen.append(args)
        return code

    monkeypatch.setattr(video_rendern, "_lauf", lauf)
    echt = bauteile.Bauteile.echt()
    bild, ton, film, karte, ziel = (tmp_path / name for name in ("b.jpg", "t.wav", "f.mp4", "k.mp4", "z.mp4"))

    def alle() -> list[Any]:
        return [lambda: echt.bildszene(bild, [], ton, 2.0, ziel), lambda: echt.karte(["Muster GmbH"], ziel),
                lambda: echt.abschliessen(film, karte, ziel), lambda: echt.paarszene(film, [], ton, 2.0, ziel)]

    for bauteil in alle():
        bauteil()
    assert gerufen[0] == bildbau.szene_argumente(bild, [], ton, 2.0, ziel)
    assert gerufen[3] == bildbau.paarszene_argumente(film, [], ton, 2.0, ziel)
    assert [args[-1] for args in gerufen] == [str(ziel)] * 4
    assert str(film) in gerufen[2] and str(karte) in gerufen[2]
    code = 1
    for bauteil in alle():
        with pytest.raises(RenderFehler):
            bauteil()
    assert list(tmp_path.iterdir()) == []


def test_attrappe_haelt_die_dauern(tmp_path: Path) -> None:
    attrappe = BauteileAttrappe(tmp_path)
    teile = attrappe.bauteile()
    ton = bauteile.stille_sprechen("Ein kurzer Satz.", tmp_path / "ton").wav
    bild, clip, karte, ziel = (tmp_path / name for name in ("b.jpg", "c.mp4", "k.mp4", "z.mp4"))
    teile.bildszene(bild, folge(0.4, 1.0), ton, 1.2, clip)
    teile.karte(["Muster GmbH"], karte)
    teile.abschliessen(clip, karte, ziel)
    plan = Paarplan("erscheinen", (0.5,), ((400, 500),))
    teile.paarclip(bild, bild, plan, 1.2, tmp_path / "p.mp4")
    teile.paarszene(tmp_path / "p.mp4", [], ton, 1.2, tmp_path / "s.mp4")
    assert ton_dauer(tmp_path / "s.mp4") == ton_dauer(ton)
    assert attrappe.von("paarclip") == [(bild, bild, plan, 1.2, tmp_path / "p.mp4")]
    assert ton_dauer(clip) == ton_dauer(ton) and ton_dauer(karte) == bildbau.KARTE_S
    assert ton_dauer(ziel) == pytest.approx(ton_dauer(ton) + 5.0)
    assert [name for name, *_ in attrappe.aufrufe] == ["bildszene", "karte", "abschliessen", "paarclip", "paarszene"]
    assert attrappe.von("abschliessen") == [(clip, karte, ziel)]
    attrappe.bild_fehler, attrappe.abschluss_fehler = RenderFehler("Bild"), RenderFehler("Abschluss")
    with pytest.raises(RenderFehler, match="Bild"):
        teile.bildszene(bild, [], ton, 1.2, clip)
    with pytest.raises(RenderFehler, match="Abschluss"):
        teile.abschliessen(clip, karte, ziel)


# --- Mit ffmpeg ----------------------------------------------------------------------------------------------------


def ffmpeg(*args: object) -> bytes:
    return subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, args)], check=True, capture_output=True,
                          stdin=subprocess.DEVNULL).stdout


def stroeme(clip: Path) -> dict[str, dict[str, Any]]:
    lauf = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(clip)], check=True,
                          capture_output=True, text=True, stdin=subprocess.DEVNULL)
    alle = json.loads(lauf.stdout)["streams"]
    assert len(alle) == 2
    return {strom["codec_type"]: strom for strom in alle}


def format_von(clip: Path) -> dict[str, Any]:
    bild, ton = (stroeme(clip)[art] for art in ("video", "audio"))
    zaehler, nenner = map(int, bild["avg_frame_rate"].split("/"))
    return {"breite": bild["width"], "hoehe": bild["height"], "bilder_je_s": round(zaehler / nenner),
            "video": bild["codec_name"], "ton": ton["codec_name"], "abtastrate": int(ton["sample_rate"]),
            "kanaele": ton["channels"]}


def feld(clip: Path, kasten: tuple[int, int, int, int]) -> np.ndarray:
    """Der Kasten (links, oben, rechts, unten) in Farbe, je Bild des Clips."""
    links, oben, rechts, unten = kasten
    schnitt = f"format=rgb24,crop={rechts - links}:{unten - oben}:{links}:{oben}"
    roh = ffmpeg("-i", clip, "-vf", schnitt, "-f", "rawvideo", "-pix_fmt", "rgb24", "-")
    return np.frombuffer(roh, np.uint8).reshape(-1, unten - oben, rechts - links, 3).astype(np.float64)


def ton_datei(ordner: Path, dauer_s: float) -> Path:
    ziel = ordner / "ton.wav"
    ffmpeg("-f", "lavfi", "-i", f"sine=frequency=440:duration={dauer_s}", "-ar", "24000", ziel)
    return ziel


def szene_rendern(ordner: Path, dauer_s: float, plan: Mapping[str, Any], auftritte: Sequence[Auftritt],
                  farbe: tuple[int, int, int] = GRAU) -> Path:
    bild, ziel = musterbild(ordner, farbe), ordner / "clip.mp4"
    ebenen = bildbau.ebenen(plan, bild, auftritte, ordner)
    bauteile.Bauteile.echt().bildszene(bild, ebenen, ton_datei(ordner, dauer_s), dauer_s, ziel)
    return ziel


def paar_rendern(ordner: Path, dauer_s: float, plan: Mapping[str, Any], auftritte: Sequence[Auftritt]) -> Path:
    """Wie ``szene_rendern``, aber das graue Musterbild bekommt nach einer halben Sekunde eine Scheibe."""
    a, b, ziel = musterbild(ordner), ordner / "b.jpg", ordner / "paar-clip.mp4"
    with Image.open(a) as offen:
        bild = offen.convert("RGB")
    ImageDraw.Draw(bild).ellipse((360, 460, 440, 540), fill=(250, 250, 240))
    bild.save(b, "JPEG", quality=95)
    echt, zwischen = bauteile.Bauteile.echt(), ordner / "paar.mp4"
    echt.paarclip(a, b, Paarplan("erscheinen", (0.5,), ((400, 500),)), dauer_s, zwischen)
    echt.paarszene(zwischen, bildbau.ebenen(plan, b, auftritte, ordner), ton_datei(ordner, dauer_s), dauer_s, ziel)
    return ziel


@pytest.fixture(scope="module")
def titelclip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return szene_rendern(tmp_path_factory.mktemp("titel"), 2.0, titel(), [Auftritt("titel", 0, 0.4, 1.6)], ORANGE)


@pytest.fixture(scope="module")
def folienclip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Ein Clip, wie ihn der Folienfilm ablegt."""
    ordner = tmp_path_factory.mktemp("folie")
    roh, ziel = ordner / "roh.mp4", ordner / "clip.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=1", "-pix_fmt", "yuv420p", roh)
    bauteile._normalisieren(roh, ziel, ton_datei(ordner, 1.0))
    return ziel


@pytest.fixture(scope="module")
def kartenclip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    ziel = tmp_path_factory.mktemp("karte") / "karte.mp4"
    bauteile.Bauteile.echt().karte(["Muster GmbH (2024): Leitfaden Beispiel"], ziel)
    return ziel


@braucht_ffmpeg
def test_szene_hat_das_format_eines_folienclips_und_laesst_sich_anhaengen(tmp_path: Path, titelclip: Path,
                                                                         folienclip: Path) -> None:
    assert format_von(titelclip) == {"breite": 1920, "hoehe": 1080, "bilder_je_s": 30, "video": "h264", "ton": "aac",
                                     "abtastrate": 48000, "kanaele": 2}
    gleich = {"video": ("codec_name", "profile", "level", "pix_fmt", "width", "height", "sample_aspect_ratio",
                        "r_frame_rate", "time_base", "refs", "has_b_frames"),
              "audio": ("codec_name", "profile", "sample_fmt", "sample_rate", "channels", "channel_layout",
                        "time_base")}
    szene, folie = stroeme(titelclip), stroeme(folienclip)
    for art, namen in gleich.items():
        assert {name: szene[art].get(name) for name in namen} == {name: folie[art].get(name) for name in namen}
    assert szene["video"].get("color_range") in (None, "tv")
    assert video_rendern.pruefen(titelclip)["dauer_s"] == pytest.approx(2.0, abs=0.1)
    zwei = tmp_path / "zwei.mp4"
    bauteile._zusammenfuegen([titelclip, titelclip], zwei, None, True)
    assert video_rendern.pruefen(zwei)["dauer_s"] == pytest.approx(4.0, abs=0.2)
    gemischt = tmp_path / "gemischt.mp4"
    bauteile._zusammenfuegen([folienclip, titelclip], gemischt, None, True)
    ffmpeg("-xerror", "-i", gemischt, "-f", "null", "-")
    assert feld(gemischt, (100, 100, 200, 200))[30 + 30].mean(axis=(0, 1)) == pytest.approx(ORANGE, abs=6)


@braucht_ffmpeg
def test_paarszene_mit_wortreihe(tmp_path: Path) -> None:
    auftritte = [Auftritt("wortreihe", 1, 0.6, 1.6), Auftritt("wortreihe", 2, 1.6, 2.6)]
    clip = paar_rendern(tmp_path, 3.0, reihe("Wärme", "Druck"), auftritte)
    assert format_von(clip) == {"breite": 1920, "hoehe": 1080, "bilder_je_s": 30, "video": "h264", "ton": "aac",
                                "abtastrate": 48000, "kanaele": 2}
    gemessen = video_rendern.pruefen(clip)
    assert gemessen["dauer_s"] == pytest.approx(3.0, abs=0.2) and gemessen["ton"] is True
    stelle = feld(clip, (375, 475, 405, 505)).mean(axis=(1, 2, 3))
    assert len(stelle) == 90 and stelle[0] < 5 and stelle[14] == pytest.approx(120, abs=6) and stelle[70] > 225
    worte = feld(clip, (700, 860, 1220, 930)).max(axis=(1, 2, 3))
    assert worte[60] > worte[14] + 60


@braucht_ffmpeg
@pytest.mark.parametrize("dauer_s", [1.516, 1.55])
def test_paarszene_ist_so_lang_wie_eine_bildszene_und_laesst_sich_verbinden(tmp_path: Path, dauer_s: float) -> None:
    """Dauern, die auf kein ganzes Bild fallen."""
    for name in ("paar", "bild"):
        (tmp_path / name).mkdir()
    paar = paar_rendern(tmp_path / "paar", dauer_s, {}, [])
    bild = szene_rendern(tmp_path / "bild", dauer_s, {}, [], ORANGE)
    gleich = ("codec_name", "profile", "level", "pix_fmt", "width", "height", "sample_aspect_ratio", "r_frame_rate",
              "time_base", "refs", "has_b_frames", "color_range", "sample_fmt", "sample_rate", "channels",
              "channel_layout", "nb_frames", "duration", "start_time")
    eins, zwei = stroeme(paar), stroeme(bild)
    for art in ("video", "audio"):
        assert {name: eins[art].get(name) for name in gleich} == {name: zwei[art].get(name) for name in gleich}
    beide = tmp_path / "beide.mp4"
    bauteile._zusammenfuegen([paar, bild], beide, None, True)
    ffmpeg("-xerror", "-i", beide, "-f", "null", "-")
    assert video_rendern.pruefen(beide)["dauer_s"] == pytest.approx(2 * dauer_s, abs=0.1)
    ecke = feld(beide, (100, 100, 200, 200)).mean(axis=(1, 2))
    assert int(stroeme(beide)["video"]["nb_frames"]) == 2 * int(eins["video"]["nb_frames"])
    assert ecke[22] == pytest.approx(GRAU, abs=6) and ecke[-22] == pytest.approx(ORANGE, abs=6)


@braucht_ffmpeg
def test_ein_zu_kurzer_clip_haelt_sein_letztes_bild(tmp_path: Path) -> None:
    kurz, ziel = tmp_path / "kurz.mp4", tmp_path / "ziel.mp4"
    ffmpeg("-f", "lavfi", "-i", "color=c=0x787878:s=1920x1080:r=30:d=1", "-pix_fmt", "yuv420p", kurz)
    bauteile.Bauteile.echt().paarszene(kurz, [], ton_datei(tmp_path, 1.2), 1.2, ziel)
    ecke = feld(ziel, (100, 100, 200, 200)).mean(axis=(1, 2, 3))
    assert len(ecke) == 36 and ecke[31] > 10


@braucht_ffmpeg
def test_szene_zeigt_das_bild_in_seinen_farben_mit_zoom_und_blende(titelclip: Path) -> None:
    ecke = feld(titelclip, (100, 100, 200, 200)).mean(axis=(1, 2))
    assert len(ecke) == 60 and ecke[0].max() < 5 and ecke[-1].max() < 40
    assert ecke[30] == pytest.approx(ORANGE, abs=6)
    helle = [(bild.mean(axis=2) > 180).sum() for bild in feld(titelclip, (700, 50, 1200, 400))[[12, 48]]]
    assert 1.03 < helle[1] / helle[0] < 1.10


@braucht_ffmpeg
def test_was_zwei_stufen_gleich_zeigen_flackert_beim_wechsel_nicht(tmp_path: Path) -> None:
    grenzen = (0.4, 1.0, 1.2, 2.2)
    auftritte = [Auftritt("wortreihe", nr, a, b) for nr, (a, b) in enumerate(zip(grenzen, grenzen[1:]), 1)]
    clip = szene_rendern(tmp_path, 2.6, reihe("Wärme", "Druck", "Ruhe"), auftritte)
    bilder = [ebene(tmp_path, reihe("Wärme", "Druck", "Ruhe"), stufe) for stufe in (1, 2, 3)]
    zweites, drittes = unterschied(bilder[0], bilder[1]), unterschied(bilder[1], bilder[2])
    assert zweites and drittes
    ab, bis = 31, 53                                       # ganz eingeblendet bis kurz vor dem Ausblenden
    verlauf = feld(clip, (100, 980, 300, 1060)).mean(axis=(1, 2, 3))[ab:bis]
    erstes = feld(clip, (zweites[0] - 260, 860, zweites[0] - 60, 930)).mean(axis=(1, 2, 3))[ab:bis]
    assert np.ptp(verlauf) < 2 and np.ptp(erstes) < 2 and erstes.mean() > verlauf.mean() + 5
    for kasten, davor, danach in ((zweites, 30, 40), (drittes, 36, 52)):
        hell = feld(clip, kasten).mean(axis=(1, 2, 3))
        assert hell[danach] > hell[davor] + 10
        assert (np.diff(hell[davor:danach]) > -1).all()


@braucht_ffmpeg
def test_karte_dauert_fuenf_sekunden_und_hat_eine_stille_tonspur(kartenclip: Path) -> None:
    gemessen = video_rendern.pruefen(kartenclip)
    assert gemessen["dauer_s"] == pytest.approx(5.0, abs=0.1) and gemessen["ton"] is True
    assert set(format_von(kartenclip).values()) == {1920, 1080, 30, "h264", "aac", 48000, 2}
    schrift = feld(kartenclip, (150, 330, 500, 410)).mean(axis=(1, 2, 3))
    assert schrift[0] < 1 and schrift[75] > 10 and schrift[-1] < schrift[75] / 2


@braucht_ffmpeg
@pytest.mark.parametrize("art", ["titelclip", "folienclip"])
def test_abschluss_haengt_die_karte_an_und_legt_den_aufdruck_ueber_alles(
        tmp_path: Path, kartenclip: Path, art: str, request: pytest.FixtureRequest) -> None:
    film, ziel = request.getfixturevalue(art), tmp_path / "film.mp4"
    lang = video_rendern.pruefen(film)["dauer_s"]
    bauteile.Bauteile.echt().abschliessen(film, kartenclip, ziel)
    assert video_rendern.pruefen(ziel)["dauer_s"] == pytest.approx(lang + 5.0, abs=0.2)
    assert format_von(ziel) == format_von(film)
    unten, oben = (40, 1000, 700, 1070), (100, 100, 200, 200)
    stelle = round(lang * 30 / 2)
    vorher, nachher = feld(film, unten)[stelle], feld(ziel, unten)
    assert np.abs(vorher - nachher[stelle]).mean() > 3
    assert feld(ziel, oben)[stelle].mean(axis=(0, 1)) == pytest.approx(feld(film, oben)[stelle].mean(axis=(0, 1)),
                                                                       abs=4)
    assert nachher[-30].max() > 60 and nachher[-1].max() > 60           # auch ueber der Karte und ihrer Blende
    assert [datei.name for datei in tmp_path.iterdir()] == ["film.mp4"]
