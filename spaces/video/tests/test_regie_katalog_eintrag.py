"""Katalog der Vorbild-Videos: Eintraege anlegen, lesen, auflisten, hingelegte Videos annehmen.

Kein Modell, kein Netz, kein Prozess: geprueft werden nur winzige Dateien in ``tmp_path``.
"""
from __future__ import annotations

import ast
import json
import os
import sys
from datetime import date
from pathlib import Path

import pytest

from spaces.video.regie.katalog import eintrag
from spaces.video.regie.katalog.eintrag import (
    ABLEHNUNG,
    ENDUNGEN,
    HolenAbgelehnt,
    KatalogFehler,
    KeinDownload,
    aus_adresse,
    aus_datei,
    eintraege,
    eintrag_lesen,
    hingelegt_annehmen,
    naechstes_kuerzel,
    quelle_schreiben,
    video_datei,
)
from spaces.video.regie.skills import ablage

HEUTE = date(2026, 12, 16)
INHALT = b"\x00\x00\x00\x18ftypmp42 winziges Testvideo"


def _katalog(wurzel: Path) -> Path:
    return ablage.katalog_ordner(wurzel)


def _eingang_datei(wurzel: Path, name: str = "Mein Titel.mp4", inhalt: bytes = INHALT) -> Path:
    eingang = ablage.eingang_ordner(wurzel)
    eingang.mkdir(parents=True, exist_ok=True)
    datei = eingang / name
    datei.write_bytes(inhalt)
    return datei


def _hinlegen(wurzel: Path, kuerzel: str, *namen: str) -> Path:
    ordner = _katalog(wurzel) / kuerzel
    ordner.mkdir(parents=True, exist_ok=True)
    for name in namen:
        (ordner / name).write_bytes(INHALT)
    return ordner


def _leer(ordner: Path) -> bool:
    """Fehlt der Ordner oder ist er leer?"""
    return not ordner.exists() or not any(ordner.iterdir())


def _quelle(ordner: Path) -> dict:
    return json.loads((ordner / "quelle.json").read_text(encoding="utf-8-sig"))


def _verknuepfen(link: Path, ziel: Path) -> None:
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(ziel), str(link))
    else:
        os.symlink(ziel, link, target_is_directory=True)


def _verknuepfung_loesen(link: Path) -> None:
    os.rmdir(link) if sys.platform == "win32" else link.unlink()


def _datei_verknuepfen(link: Path, ziel: Path) -> None:
    try:
        os.symlink(ziel, link)
    except OSError:
        pytest.skip("Datei-Verknuepfungen sind hier nicht erlaubt")


# --- Kuerzel ---------------------------------------------------------------------------------


def test_kuerzel_laufende_nummer(tmp_path: Path) -> None:
    katalog = _katalog(tmp_path)
    assert naechstes_kuerzel(katalog, "erklaervideo") == "erklaer-001"     # Katalog fehlt noch
    katalog.mkdir(parents=True)
    assert naechstes_kuerzel(katalog, "erklaervideo") == "erklaer-001"
    for name in ("erklaer-001", "erklaer-004", "reel-002", "notiz"):
        (katalog / name).mkdir()
    (katalog / "erklaer-001" / "video.mp4").write_bytes(INHALT)
    assert naechstes_kuerzel(katalog, "erklaervideo") == "erklaer-005"
    assert naechstes_kuerzel(katalog, "reel") == "reel-003"
    assert naechstes_kuerzel(katalog, "podcast") == "podcast-001"


def test_kuerzel_grenzen(tmp_path: Path) -> None:
    katalog = _katalog(tmp_path)
    katalog.mkdir(parents=True)
    with pytest.raises(KatalogFehler):
        naechstes_kuerzel(katalog, "kinofilm")
    (katalog / "erklaer-999").mkdir()
    with pytest.raises(KatalogFehler):
        naechstes_kuerzel(katalog, "erklaervideo")


def test_kuerzel_ohne_gross_und_klein(tmp_path: Path) -> None:
    """Ein Ordner ERKLAER-003 belegt auf Windows auch erklaer-003; er zaehlt mit, sonst stiesse jedes neue Kuerzel
    an ihn und das Anlegen scheiterte mit einem falschen Satz."""
    katalog = _katalog(tmp_path)
    katalog.mkdir(parents=True)
    (katalog / "ERKLAER-003").mkdir()
    (katalog / "Reel-001").mkdir()
    assert naechstes_kuerzel(katalog, "erklaervideo") == "erklaer-004"
    assert naechstes_kuerzel(katalog, "reel") == "reel-002"
    ordner = aus_datei(_eingang_datei(tmp_path), rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    assert ordner.name == "erklaer-004"


def test_kuerzel_bei_zusammenstoss_die_naechste_nummer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    datei = _eingang_datei(tmp_path)
    katalog = _katalog(tmp_path)
    katalog.mkdir(parents=True)
    echt = eintrag.naechstes_kuerzel

    def zu_spaet(katalog_: Path, format_: str) -> str:
        kuerzel = echt(katalog_, format_)
        if kuerzel == "erklaer-001":       # ein zweiter Aufruf legt den Ordner genau jetzt an
            (katalog_ / kuerzel).mkdir()
        return kuerzel

    monkeypatch.setattr(eintrag, "naechstes_kuerzel", zu_spaet)
    ordner = aus_datei(datei, rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    assert ordner.name == "erklaer-002"
    assert list((katalog / "erklaer-001").iterdir()) == []


# --- aus_datei -------------------------------------------------------------------------------


def test_aus_datei_legt_eintrag_an(tmp_path: Path) -> None:
    datei = _eingang_datei(tmp_path)
    ordner = aus_datei(datei, rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    assert ordner == _katalog(tmp_path) / "erklaer-001"
    assert (ordner / "video.mp4").read_bytes() == INHALT
    assert (ordner / "bilder").is_dir()
    assert datei.read_bytes() == INHALT
    assert sorted(p.name for p in ordner.iterdir()) == ["bilder", "quelle.json", "video.mp4"]
    assert _quelle(ordner) == {"kuerzel": "erklaer-001", "format": "erklaervideo",
                               "herkunft": {"art": "datei", "name": "Mein Titel.mp4"},
                               "geholt_am": "2026-12-16", "rechte": "eigenes Video", "auswertung": "offen"}
    assert eintrag_lesen(ordner) == _quelle(ordner)
    assert video_datei(ordner) == ordner / "video.mp4"


def test_aus_datei_mit_umlaut_grosser_endung_und_format(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    datei = _eingang_datei(tmp_path, "Übersicht. Teil 2 – fertig.MOV")
    monkeypatch.setenv(ablage.ABLAGE_VAR, str(tmp_path))
    ordner = aus_datei(datei, rechte="Rechte liegen vor", format="reel", heute=HEUTE)
    assert ordner.name == "reel-001"
    assert (ordner / "video.mov").read_bytes() == INHALT
    quelle = _quelle(ordner)
    assert quelle["herkunft"] == {"art": "datei", "name": "Übersicht. Teil 2 – fertig.MOV"}
    assert quelle["format"] == "reel"
    text = (ordner / "quelle.json").read_bytes()
    assert "Übersicht".encode("utf-8") in text and b"\r\n" not in text and text.endswith(b"\n")


def test_unbekannte_endung(tmp_path: Path) -> None:
    datei = _eingang_datei(tmp_path, "notiz.txt")
    with pytest.raises(KatalogFehler, match="Endung"):
        aus_datei(datei, rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    assert _leer(_katalog(tmp_path))


def test_ohne_rechte(tmp_path: Path) -> None:
    datei = _eingang_datei(tmp_path)
    for rechte in ("  ", ""):
        with pytest.raises(KatalogFehler, match="Rechte"):
            aus_datei(datei, rechte=rechte, wurzel=tmp_path, heute=HEUTE)
    assert _leer(_katalog(tmp_path))


def test_aus_datei_nur_echte_dateien(tmp_path: Path) -> None:
    ordner_mit_endung = ablage.eingang_ordner(tmp_path) / "x.mp4"
    ordner_mit_endung.mkdir(parents=True)
    with pytest.raises(KatalogFehler):
        aus_datei(ordner_mit_endung, rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    with pytest.raises(KatalogFehler):
        aus_datei(ablage.eingang_ordner(tmp_path) / "fehlt.mp4", rechte="eigenes Video", wurzel=tmp_path,
                  heute=HEUTE)
    echt = _eingang_datei(tmp_path, "clip.mp4")
    link = ablage.eingang_ordner(tmp_path) / "verweis.mp4"
    _datei_verknuepfen(link, echt)
    with pytest.raises(KatalogFehler):
        aus_datei(link, rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    assert _leer(_katalog(tmp_path))


def test_aus_datei_raeumt_bei_fehler_auf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    datei = _eingang_datei(tmp_path)

    def bricht_ab(*_args: object, **_kwargs: object) -> None:
        raise OSError("Platte voll")

    monkeypatch.setattr(eintrag.shutil, "copyfileobj", bricht_ab)
    with pytest.raises(KatalogFehler) as fehler:
        aus_datei(datei, rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    assert "Mein Titel" not in str(fehler.value)
    assert list(_katalog(tmp_path).iterdir()) == []
    assert datei.read_bytes() == INHALT


# --- aus_adresse -----------------------------------------------------------------------------


def test_aus_adresse_lehnt_ab_ohne_spuren(tmp_path: Path) -> None:
    with pytest.raises(HolenAbgelehnt) as fehler:
        aus_adresse("ftp://beispiel.invalid/video", rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    assert str(fehler.value) == ABLEHNUNG
    assert isinstance(fehler.value, KatalogFehler)
    assert _leer(_katalog(tmp_path))
    ziel = tmp_path / "ziel"
    ziel.mkdir()
    with pytest.raises(HolenAbgelehnt) as direkt:
        KeinDownload().holen("ftp://beispiel.invalid/video", ziel)
    assert str(direkt.value) == ABLEHNUNG
    assert _leer(ziel)


class _Attrappe:
    def __init__(self) -> None:
        self.aufrufe: list[tuple[str, Path]] = []

    def holen(self, adresse: str, ziel_ordner: Path) -> Path:
        self.aufrufe.append((adresse, ziel_ordner))
        datei = ziel_ordner / "geholt.webm"
        datei.write_bytes(INHALT)
        return datei


def test_holer_ist_austauschbar(tmp_path: Path) -> None:
    holer = _Attrappe()
    ordner = aus_adresse("ftp://beispiel.invalid/video", rechte="Lizenz liegt vor", holer=holer, wurzel=tmp_path,
                         heute=HEUTE)
    assert ordner == _katalog(tmp_path) / "erklaer-001"
    assert (ordner / "video.webm").read_bytes() == INHALT
    assert (ordner / "bilder").is_dir()
    assert _quelle(ordner) == {"kuerzel": "erklaer-001", "format": "erklaervideo",
                               "herkunft": {"art": "adresse", "adresse": "ftp://beispiel.invalid/video"},
                               "geholt_am": "2026-12-16", "rechte": "Lizenz liegt vor", "auswertung": "offen"}
    (adresse, ziel), = holer.aufrufe
    assert adresse == "ftp://beispiel.invalid/video"
    assert ziel.parent == _katalog(tmp_path) and not ziel.exists()
    assert sorted(p.name for p in _katalog(tmp_path).iterdir()) == ["erklaer-001"]


def test_holer_der_wirft_hinterlaesst_nichts(tmp_path: Path) -> None:
    class Wirft:
        def holen(self, adresse: str, ziel_ordner: Path) -> Path:
            (ziel_ordner / "halb.mp4").write_bytes(b"x")
            raise RuntimeError("abgebrochen")

    with pytest.raises(RuntimeError):
        aus_adresse("ftp://beispiel.invalid/video", rechte="eigenes Video", holer=Wirft(), wurzel=tmp_path)
    assert list(_katalog(tmp_path).iterdir()) == []


def test_holer_mit_falscher_datei(tmp_path: Path) -> None:
    draussen = tmp_path / "draussen.mp4"
    draussen.write_bytes(INHALT)

    class Daneben:
        def holen(self, adresse: str, ziel_ordner: Path) -> Path:
            return draussen

    with pytest.raises(KatalogFehler):
        aus_adresse("ftp://beispiel.invalid/video", rechte="eigenes Video", holer=Daneben(), wurzel=tmp_path)
    assert list(_katalog(tmp_path).iterdir()) == []


# --- Lesen und Schreiben ---------------------------------------------------------------------


def test_eintrag_lesen_prueft_quelle(tmp_path: Path) -> None:
    ordner = aus_datei(_eingang_datei(tmp_path), rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    gut = _quelle(ordner)
    datei = ordner / "quelle.json"
    for kaputt in ("{", "[]", '{"kuerzel": NaN}', json.dumps({**gut, "rechte": ""}),
                   json.dumps({**gut, "kuerzel": "erklaer-002"}), json.dumps({**gut, "geholt_am": "2026-13-40"}),
                   json.dumps({**gut, "herkunft": {"art": "datei"}}), json.dumps({**gut, "format": "kinofilm"})):
        datei.write_text(kaputt, encoding="utf-8")
        with pytest.raises(KatalogFehler) as fehler:
            eintrag_lesen(ordner)
        assert "Mein Titel" not in str(fehler.value)
    datei.write_bytes(b" " * (eintrag.QUELLE_MAX_BYTES + 1))
    with pytest.raises(KatalogFehler):
        eintrag_lesen(ordner)
    datei.write_bytes(b"\xef\xbb\xbf" + json.dumps(gut).encode("utf-8"))      # BOM ist erlaubt
    assert eintrag_lesen(ordner) == gut


def test_eintrag_lesen_verweigert_verknuepfte_quelle(tmp_path: Path) -> None:
    ordner = aus_datei(_eingang_datei(tmp_path), rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    draussen = tmp_path / "draussen.json"
    (ordner / "quelle.json").replace(draussen)
    _datei_verknuepfen(ordner / "quelle.json", draussen)
    with pytest.raises(KatalogFehler, match="Verknüpfung"):
        eintrag_lesen(ordner)


def test_eintrag_lesen_ohne_quelle_nennt_den_weg(tmp_path: Path) -> None:
    ordner = _hinlegen(tmp_path, "erklaer-002", "clip.mp4")
    with pytest.raises(KatalogFehler, match="hingelegt_annehmen") as fehler:
        eintrag_lesen(ordner)
    assert "clip" not in str(fehler.value)


def test_quelle_schreiben_atomar_und_nur_im_katalog(tmp_path: Path) -> None:
    ordner = aus_datei(_eingang_datei(tmp_path), rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    quelle = {**eintrag_lesen(ordner), "fehler": "Messung brach ab", "laura": {"projekt": "p-1"}}
    quelle_schreiben(ordner, quelle)
    assert eintrag_lesen(ordner) == quelle
    text = (ordner / "quelle.json").read_text(encoding="utf-8")
    assert list(json.loads(text)) == ["kuerzel", "format", "herkunft", "geholt_am", "rechte", "auswertung", "laura",
                                      "fehler"]
    assert sorted(p.name for p in ordner.iterdir()) == ["bilder", "quelle.json", "video.mp4"]

    fremd = tmp_path / "erklaer-001"                       # Name passt, liegt aber nicht im Katalog
    fremd.mkdir()
    with pytest.raises(KatalogFehler):
        quelle_schreiben(fremd, quelle)
    assert not (fremd / "quelle.json").exists()
    with pytest.raises(KatalogFehler):
        quelle_schreiben(_katalog(tmp_path) / "notiz", quelle)
    with pytest.raises(KatalogFehler):
        quelle_schreiben(ordner, {**quelle, "kuerzel": "erklaer-009"})
    with pytest.raises(KatalogFehler):
        quelle_schreiben(ordner, {**quelle, "fehler": float("nan")})
    assert eintrag_lesen(ordner) == quelle

    draussen = tmp_path / "draussen"
    draussen.mkdir()
    link = _katalog(tmp_path) / "erklaer-005"
    _verknuepfen(link, draussen)
    try:
        with pytest.raises(KatalogFehler):
            quelle_schreiben(link, {**quelle, "kuerzel": "erklaer-005"})
    finally:
        _verknuepfung_loesen(link)
    assert list(draussen.iterdir()) == []


def test_ohne_ablage(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(ablage.ABLAGE_VAR, raising=False)
    datei = _eingang_datei(tmp_path)
    for aufruf in (lambda: aus_datei(datei, rechte="eigenes Video"),
                   lambda: aus_adresse("ftp://beispiel.invalid/video", rechte="eigenes Video"),
                   lambda: hingelegt_annehmen("erklaer-001", rechte="eigenes Video"),
                   lambda: eintraege()):
        with pytest.raises(KatalogFehler, match="^keine Ablage$"):
            aufruf()
    monkeypatch.setenv(ablage.ABLAGE_VAR, str(tmp_path / "fehlt"))
    with pytest.raises(KatalogFehler, match="^keine Ablage$"):
        aus_datei(datei, rechte="eigenes Video")
    assert not (tmp_path / "fehlt").exists()


# --- Hingelegte Videos und Liste -------------------------------------------------------------


def test_eintraege_vertraegt_fehlende_quelle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _hinlegen(tmp_path, "erklaer-001")
    _hinlegen(tmp_path, "erklaer-002", "clip.mp4")
    katalog = _katalog(tmp_path)
    erzeugt = aus_datei(_eingang_datei(tmp_path), rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    assert erzeugt.name == "erklaer-003"
    _hinlegen(tmp_path, "erklaer-004", "clip.mp4")
    (katalog / "erklaer-004" / "quelle.json").write_text("{", encoding="utf-8")
    (katalog / "notiz").mkdir()
    monkeypatch.setenv(ablage.ABLAGE_VAR, str(tmp_path))
    erwartet = [
        {"kuerzel": "erklaer-001", "stand": "leer", "video": False},
        {"kuerzel": "erklaer-002", "stand": "ohne quelle", "video": True},
        {"kuerzel": "erklaer-003", "stand": "offen", "video": True},
        {"kuerzel": "erklaer-004", "stand": "kaputt", "video": True},
    ]
    assert eintraege() == erwartet
    assert eintraege(tmp_path) == erwartet
    assert (katalog / "erklaer-002" / "clip.mp4").exists()
    (tmp_path / "anders").mkdir()
    assert eintraege(tmp_path / "anders") == []                      # Ablage ohne Katalog
    with pytest.raises(KatalogFehler, match="^keine Ablage$"):
        eintraege(tmp_path / "fehlt")


def test_eintraege_wirft_nie_wegen_seltsamer_ordner(tmp_path: Path) -> None:
    katalog = _katalog(tmp_path)
    _hinlegen(tmp_path, "erklaer-001", "  Ein sehr langer Name mit Ümlauten und . Punkten " + "x" * 120 + ".m4v")
    leer_video = _hinlegen(tmp_path, "erklaer-002")
    (leer_video / "x.mp4").mkdir()                                       # Ordner mit Video-Endung
    (leer_video / "unter").mkdir()
    (leer_video / "unter" / "tief.mp4").write_bytes(INHALT)             # nur direkt im Ordner zaehlt
    (leer_video / "null.mp4").write_bytes(b"")                          # null Bytes sind kein Video
    _hinlegen(tmp_path, "erklaer-003", "a.mp4", "b.mov")                # zwei Videos
    nicht_objekt = _hinlegen(tmp_path, "reel-001", "clip.mkv")
    (nicht_objekt / "quelle.json").write_text("[1, 2]", encoding="utf-8")
    ordner_quelle = _hinlegen(tmp_path, "reel-002", "clip.mkv")
    (ordner_quelle / "quelle.json").mkdir()
    (katalog / "podcast-001").write_bytes(b"keine Ordner")              # Datei mit Kuerzel-Namen
    draussen = tmp_path / "draussen"
    draussen.mkdir()
    (draussen / "video.mp4").write_bytes(INHALT)
    _verknuepfen(katalog / "podcast-002", draussen)
    try:
        assert eintraege(tmp_path) == [
            {"kuerzel": "erklaer-001", "stand": "ohne quelle", "video": True},
            {"kuerzel": "erklaer-002", "stand": "leer", "video": False},
            {"kuerzel": "erklaer-003", "stand": "ohne quelle", "video": True},
            {"kuerzel": "podcast-002", "stand": "kaputt", "video": False},
            {"kuerzel": "reel-001", "stand": "kaputt", "video": True},
            {"kuerzel": "reel-002", "stand": "kaputt", "video": True},
        ]
        with pytest.raises(KatalogFehler):
            video_datei(katalog / "podcast-002")
    finally:
        _verknuepfung_loesen(katalog / "podcast-002")
    assert (draussen / "video.mp4").exists()


def test_hingelegt_annehmen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ordner = _hinlegen(tmp_path, "erklaer-002", "clip.mp4")
    monkeypatch.setenv(ablage.ABLAGE_VAR, str(tmp_path))
    assert hingelegt_annehmen("erklaer-002", rechte=" eigenes Video ", heute=HEUTE) == ordner
    assert _quelle(ordner) == {"kuerzel": "erklaer-002", "format": "erklaervideo",
                               "herkunft": {"art": "hingelegt", "name": "clip.mp4"},
                               "geholt_am": "2026-12-16", "rechte": "eigenes Video", "auswertung": "offen"}
    assert video_datei(ordner) == ordner / "clip.mp4"
    assert (ordner / "clip.mp4").read_bytes() == INHALT
    assert (ordner / "bilder").is_dir()
    assert sorted(p.name for p in ordner.iterdir()) == ["bilder", "clip.mp4", "quelle.json"]
    assert eintraege() == [{"kuerzel": "erklaer-002", "stand": "offen", "video": True}]
    with pytest.raises(KatalogFehler):
        hingelegt_annehmen("erklaer-002", rechte="eigenes Video", heute=HEUTE)

    podcast = _hinlegen(tmp_path, "podcast-004", "Folge 1.m4v")
    hingelegt_annehmen("podcast-004", rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    assert _quelle(podcast)["format"] == "podcast"
    assert _quelle(podcast)["herkunft"] == {"art": "hingelegt", "name": "Folge 1.m4v"}


def test_hingelegt_leer_oder_mehrere_abgelehnt(tmp_path: Path) -> None:
    _hinlegen(tmp_path, "erklaer-001")
    with pytest.raises(KatalogFehler, match="kein Video"):
        hingelegt_annehmen("erklaer-001", rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    mehrere = _hinlegen(tmp_path, "erklaer-003", "a.mp4", "b.webm")
    with pytest.raises(KatalogFehler, match="mehr als ein Video"):
        hingelegt_annehmen("erklaer-003", rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    with pytest.raises(KatalogFehler):
        hingelegt_annehmen("erklaer-009", rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)   # Ordner fehlt
    with pytest.raises(KatalogFehler):
        hingelegt_annehmen("../erklaer-001", rechte="eigenes Video", wurzel=tmp_path, heute=HEUTE)
    _hinlegen(tmp_path, "erklaer-004", "clip.mp4")
    with pytest.raises(KatalogFehler, match="Rechte"):
        hingelegt_annehmen("erklaer-004", rechte=" ", wurzel=tmp_path, heute=HEUTE)
    assert not (_katalog(tmp_path) / "erklaer-004" / "quelle.json").exists()
    assert sorted(p.name for p in mehrere.iterdir()) == ["a.mp4", "b.webm"]
    assert not (_katalog(tmp_path) / "erklaer-001" / "bilder").exists()


def test_video_datei_bevorzugt_video_name(tmp_path: Path) -> None:
    ordner = _hinlegen(tmp_path, "erklaer-001", "video.mp4", "clip.mov")
    assert video_datei(ordner) == ordner / "video.mp4"
    assert ENDUNGEN == (".mp4", ".mov", ".mkv", ".webm", ".m4v")


# --- Kein Netz, kein Prozess -----------------------------------------------------------------


def test_modul_kann_nichts_aus_dem_netz_laden() -> None:
    quelltext = Path(eintrag.__file__).read_text(encoding="utf-8")
    baum = ast.parse(quelltext)
    module: set[str] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            module |= {alias.name.split(".")[0] for alias in knoten.names}
        elif isinstance(knoten, ast.ImportFrom) and knoten.level == 0 and knoten.module:
            module.add(knoten.module.split(".")[0])
    assert module <= {"__future__", "datetime", "json", "os", "pathlib", "re", "shutil", "tempfile", "typing",
                      "spaces"}, module
    klein = quelltext.lower()
    for verboten in ("urllib", "requests", "httpx", "http", "yt_dlp", "youtube", "subprocess", "socket", "ftplib",
                     "popen", "spawn", "system(", "startfile", "exec", "eval(", "__import__", "importlib",
                     "webbrowser", "asyncio", "ctypes"):
        assert verboten not in klein, verboten


# --- Pruefung der Vorbild-Uebernahme, Fund 1 ---------------------------------------------------


def test_aus_adresse_nennt_den_ordner_vor_dem_kopieren(tmp_path: Path) -> None:
    gesehen: list[tuple[str, list[str]]] = []

    def angelegt(ordner: Path) -> None:
        gesehen.append((ordner.name, sorted(p.name for p in ordner.iterdir())))

    ordner = aus_adresse("https://beispiel.invalid/v", rechte="eigenes Video", format="reel", holer=_Attrappe(),
                         wurzel=tmp_path, heute=HEUTE, angelegt=angelegt, vorsatz=".holen-probe-")
    assert gesehen == [(ordner.name, [])]


def test_wirft_angelegt_bleibt_nichts(tmp_path: Path) -> None:
    def angelegt(ordner: Path) -> None:
        raise OSError("Zustand nicht schreibbar")

    with pytest.raises(KatalogFehler):
        aus_adresse("https://beispiel.invalid/v", rechte="eigenes Video", format="reel", holer=_Attrappe(),
                    wurzel=tmp_path, heute=HEUTE, angelegt=angelegt)
    assert _leer(_katalog(tmp_path))


@pytest.mark.parametrize("vorsatz", ["", "holen-", ".holen", ".holen-../", ".holen-A-", ".x-"])
def test_vorsatz_nur_in_eigener_form(tmp_path: Path, vorsatz: str) -> None:
    with pytest.raises(KatalogFehler):
        aus_adresse("https://beispiel.invalid/v", rechte="eigenes Video", holer=_Attrappe(), wurzel=tmp_path,
                    vorsatz=vorsatz)
