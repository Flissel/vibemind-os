"""Einsammeln: Dateien des Werkzeugs landen geprueft in einem neuen Ordner, alles andere wird vermerkt."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from spaces.entwurf import einsammeln as modul
from spaces.entwurf.einsammeln import Abgebrochen, KeineStartseite, einsammeln
from spaces.entwurf.tests.platzhalter import Platzhalter
from spaces.entwurf.werkzeug import Datei, Werkzeug, WerkzeugFehler

INDEX = b"<!doctype html>\r\n<title>Stadtfest</title>\n"


class Attrappe:
    """Dateiliste und Abruf im Speicher; `groessen` ueberschreibt die Groesse in der Liste."""

    def __init__(self, dateien: dict[str, bytes] | list[tuple[str, bytes]], groessen: dict | None = None) -> None:
        self.eintraege = list(dateien.items()) if isinstance(dateien, dict) else dateien
        self.groessen = groessen or {}
        self.geholt: list[str] = []

    def dateien(self, projekt: str) -> list[Datei]:
        return [Datei(pfad, self.groessen.get(pfad, len(inhalt))) for pfad, inhalt in self.eintraege]

    def datei_holen(self, projekt: str, pfad: str, grenze: int) -> bytes | None:
        pfad.encode()  # wie das echte Werkzeug: einzelne Surrogate werfen
        self.geholt.append(pfad)
        inhalt = dict(self.eintraege)[pfad]
        return inhalt if len(inhalt) <= grenze else None


@pytest.fixture
def ziel(tmp_path) -> Path:
    return tmp_path / "auftrag" / "fassung-1.teil"


def sammeln(werkzeug, ziel: Path) -> list[str]:
    return einsammeln(werkzeug, "projekt", ziel, lambda: False)


def liegt(ziel: Path) -> dict[str, bytes]:
    return {p.relative_to(ziel).as_posix(): p.read_bytes() for p in ziel.rglob("*") if p.is_file()}


def test_ueber_http_byte_gleich(ziel):
    dateien = {"css/a.css": b"a{}\r\n", "index.html": INDEX, "tokens.css": b":root{}\n", "bild/logo 1.png": b"\x89\x00"}
    with Platzhalter() as platzhalter:
        werkzeug = Werkzeug(platzhalter.url, platzhalter.token)
        projekt = werkzeug.projekt_anlegen("a" * 16, "Stadtfest")
        werkzeug.hochladen(projekt, dateien)
        assert einsammeln(werkzeug, projekt, ziel, lambda: False) == []
    assert liegt(ziel) == dateien


def test_startseite_zuerst(ziel):
    werkzeug = Attrappe({"a.css": b"", "index.html": INDEX, "b.css": b""})
    sammeln(werkzeug, ziel)
    assert werkzeug.geholt == ["index.html", "a.css", "b.css"]


def test_ziel_muss_neu_sein(ziel):
    ziel.mkdir(parents=True)
    werkzeug = Attrappe({"index.html": INDEX})
    with pytest.raises(FileExistsError):
        sammeln(werkzeug, ziel)
    assert werkzeug.geholt == []


def test_design_still_andere_endungen_mit_vermerk(ziel):
    werkzeug = Attrappe({"DESIGN.md": b"x", "index.html": INDEX, "app.ts": b"x", "README": b"x"})
    assert sammeln(werkzeug, ziel) == ["Endung nicht erlaubt: 2 Dateien (app.ts, README)"]
    assert liegt(ziel) == {"index.html": INDEX}
    assert werkzeug.geholt == ["index.html"]


def test_versteckte_dateien_werden_nicht_geholt(ziel):
    versteckt = [".claude/settings.json", ".git/config", ".env.json", ".env", "css/.alt/a.css", "..a.html"]
    werkzeug = Attrappe({**dict.fromkeys(versteckt, b"x"), "index.html": INDEX, "css/a.b.css": b""})
    assert sammeln(werkzeug, ziel) == [
        "Versteckte Datei: 6 Dateien (.claude/settings.json, .git/config, .env.json, .env, css/.alt/a.css, …)"]
    assert werkzeug.geholt == ["index.html", "css/a.b.css"]
    assert set(liegt(ziel)) == {"index.html", "css/a.b.css"}


def test_versteckte_dateien_verbrauchen_die_grenze_nicht(ziel):
    werkzeug = Attrappe({**{f".git/{n}.json": b"" for n in range(600)}, **{f"{n}.css": b"" for n in range(499)},
                         "index.html": INDEX})
    [vermerk] = sammeln(werkzeug, ziel)
    assert vermerk.startswith("Versteckte Datei: 600 Dateien (")
    assert len(liegt(ziel)) == 500


def test_ausbruch_wird_nicht_geschrieben(ziel, tmp_path):
    boese = ["../boese.html", "/boese.html", "C:/boese.html", "a\\..\\boese.html", "con.html", "a\ud800.html", ""]
    werkzeug = Attrappe({"index.html": INDEX, **dict.fromkeys(boese, b"x")})
    vermerke = sammeln(werkzeug, ziel)
    assert len(vermerke) == 1 and vermerke[0].startswith("Name nicht erlaubt: 7 Dateien (../boese.html, ")
    assert werkzeug.geholt == ["index.html"]
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == [ziel / "index.html"]


def test_vermerke_kurz_und_sauber(ziel):
    namen = ["a\x00\n\x1b\x85.html", "b\ud800\u202e\u2028.html", "c" * 300 + ".html", *(f"{n}.ts/" for n in range(9))]
    vermerke = sammeln(Attrappe({"index.html": INDEX, **dict.fromkeys(namen, b"")}), ziel)
    assert vermerke == [f"Name nicht erlaubt: 12 Dateien (a????.html, b???.html, {'c' * 80}, 0.ts/, 1.ts/, …)"]
    json.dumps(vermerke, ensure_ascii=False).encode()


def test_zu_grosse_dateien(ziel, monkeypatch):
    assert modul.DATEI_MAX == 5 * 1024 * 1024
    monkeypatch.setattr(modul, "DATEI_MAX", 100)
    werkzeug = Attrappe({"index.html": INDEX, "liste.css": b"x", "inhalt.css": b"x" * 101, "passt.css": b"x" * 100},
                        {"liste.css": 101, "inhalt.css": None, "passt.css": None})
    assert sammeln(werkzeug, ziel) == ["Zu groß: 2 Dateien (liste.css, inhalt.css)"]
    assert set(liegt(ziel)) == {"index.html", "passt.css"}
    assert "liste.css" not in werkzeug.geholt


def test_fassung_voll_startseite_trotzdem_dabei(ziel, monkeypatch):
    assert modul.FASSUNG_MAX == 50 * 1024 * 1024
    monkeypatch.setattr(modul, "FASSUNG_MAX", 100)
    werkzeug = Attrappe({"a.css": b"x" * 50, "b.css": b"x" * 40, "c.css": b"x" * 40, "d.css": b"",
                         "index.html": b"x" * 30}, {"c.css": None})
    assert sammeln(werkzeug, ziel) == ["Fassung zu groß: 2 Dateien (b.css, c.css)"]
    assert set(liegt(ziel)) == {"index.html", "a.css", "d.css"}
    assert werkzeug.geholt == ["index.html", "a.css", "c.css", "d.css"]


def test_zu_viele_dateien(ziel):
    assert modul.DATEIEN_MAX == 500
    werkzeug = Attrappe({**{f"{n}.css": b"" for n in range(502)}, "index.html": INDEX})
    assert sammeln(werkzeug, ziel) == ["Zu viele Dateien: 3 Dateien (499.css, 500.css, 501.css)"]
    assert len(liegt(ziel)) == 500 and (ziel / "index.html").exists()


def test_schreibweisen_erste_gewinnt(ziel):
    werkzeug = Attrappe({"Index.html": b"falsch", "index.html": INDEX, "CSS/a.css": b"1", "css/A.css": b"2",
                         "css/b.css": b"3"})
    assert sammeln(werkzeug, ziel) == ["Name doppelt: 2 Dateien (Index.html, css/A.css)"]
    assert (ziel / "index.html").read_bytes() == INDEX
    assert (ziel / "css/a.css").read_bytes() == b"1"
    assert (ziel / "css/b.css").read_bytes() == b"3"


def test_gleiche_datei_trotz_verschiedener_kleinschreibung(ziel):
    # lower() macht aus dem grossen Sigma am Wortende ein anderes Zeichen als Windows.
    werkzeug = Attrappe({"index.html": INDEX, "\u0391\u03a3/a.css": b"1", "\u03b1\u03c3/a.css": b"2"})
    assert sammeln(werkzeug, ziel) == ["Nicht speicherbar: 1 Datei (\u03b1\u03c3/a.css)"]
    assert liegt(ziel) == {"index.html": INDEX, "\u0391\u03a3/a.css": b"1"}


def test_nur_andere_schreibweise_ist_keine_startseite(ziel):
    with pytest.raises(KeineStartseite):
        sammeln(Attrappe({"Index.html": INDEX}), ziel)


def test_datei_trifft_ordner(ziel):
    werkzeug = Attrappe({"index.html": INDEX, "INDEX.html/x.css": b"", "a.css": b"1", "a.css/b.css": b"2",
                         "c.css/d.css": b"3", "c.css": b"4"})
    assert sammeln(werkzeug, ziel) == ["Nicht speicherbar: 3 Dateien (INDEX.html/x.css, a.css/b.css, c.css)"]
    assert liegt(ziel) == {"index.html": INDEX, "a.css": b"1", "c.css/d.css": b"3"}


def test_name_fuer_windows_zu_lang(ziel):
    lang = "\U0001f3aa" * 130 + ".html"  # 135 Zeichen, aber 265 UTF-16-Einheiten
    vermerke = sammeln(Attrappe({"index.html": INDEX, lang: b"x", "a.css": b"1"}), ziel)
    assert vermerke == [f"Nicht speicherbar: 1 Datei ({lang[:80]})"]
    assert set(liegt(ziel)) == {"index.html", "a.css"}


class VolleDatei:
    """Schreibt den Anfang und scheitert dann, wie bei voller Platte."""

    def __init__(self, datei) -> None:
        self.datei = datei

    def __enter__(self):
        return self

    def __exit__(self, *_: object) -> None:
        self.datei.close()

    def write(self, inhalt: bytes) -> int:
        self.datei.write(inhalt[:1])
        raise OSError(28, "No space left on device")


def platte_voll_bei(monkeypatch, name: str) -> None:
    echt = Path.open
    monkeypatch.setattr(Path, "open", lambda self, *a, **k: VolleDatei(echt(self, *a, **k)) if self.name == name
                        else echt(self, *a, **k))


def test_halbe_datei_bleibt_nicht_liegen(ziel, monkeypatch):
    platte_voll_bei(monkeypatch, "a.css")
    assert sammeln(Attrappe({"index.html": INDEX, "a.css": b"123", "b.css": b"4"}), ziel) == [
        "Nicht speicherbar: 1 Datei (a.css)"]
    assert liegt(ziel) == {"index.html": INDEX, "b.css": b"4"}


def test_startseite_nicht_speicherbar_ist_kein_erfolg(ziel, monkeypatch):
    platte_voll_bei(monkeypatch, "index.html")
    werkzeug = Attrappe({"index.html": INDEX, "a.css": b"1"})
    with pytest.raises(KeineStartseite) as fehler:
        sammeln(werkzeug, ziel)
    assert fehler.value.vermerke[0] == "Nicht speicherbar: 1 Datei (index.html)"
    assert werkzeug.geholt == ["index.html"]


def test_groesse_weicht_ab(ziel):
    werkzeug = Attrappe({"index.html": INDEX, "a.css": b"x" * 12, "b.css": b"x"}, {"a.css": 10, "b.css": None})
    assert sammeln(werkzeug, ziel) == ["Größe weicht ab: 1 Datei (a.css)"]
    assert (ziel / "a.css").read_bytes() == b"x" * 12


def test_ohne_startseite(ziel):
    werkzeug = Attrappe({"start.html": INDEX, "app.ts": b""})
    with pytest.raises(KeineStartseite) as fehler:
        sammeln(werkzeug, ziel)
    assert fehler.value.vermerke == ["Endung nicht erlaubt: 1 Datei (app.ts)",
                                     "Ohne index.html nicht geholt: 1 Datei (start.html)"]
    assert werkzeug.geholt == []


def test_leere_liste(ziel):
    with pytest.raises(KeineStartseite) as fehler:
        sammeln(Attrappe({}), ziel)
    assert fehler.value.vermerke == []


def test_startseite_zu_gross(ziel, monkeypatch):
    monkeypatch.setattr(modul, "DATEI_MAX", 5)
    with pytest.raises(KeineStartseite) as fehler:
        sammeln(Attrappe({"index.html": INDEX}), ziel)
    assert fehler.value.vermerke == ["Zu groß: 1 Datei (index.html)"]


def test_abbruch_nach_der_zweiten_datei(ziel):
    werkzeug = Attrappe({"index.html": INDEX, "a.css": b"", "b.css": b""})
    with pytest.raises(Abgebrochen):
        einsammeln(werkzeug, "projekt", ziel, lambda: len(werkzeug.geholt) >= 2)
    assert werkzeug.geholt == ["index.html", "a.css"]


@pytest.mark.parametrize("dateien", [{"index.html": INDEX, "a.css": b""}, {"start.html": b""}])
def test_abbruch_waehrend_der_letzten_datei(ziel, dateien):
    werkzeug = Attrappe(dateien)
    holbar = len(dateien) if "index.html" in dateien else 0
    with pytest.raises(Abgebrochen):
        einsammeln(werkzeug, "projekt", ziel, lambda: len(werkzeug.geholt) == holbar)


def stolpern(werkzeug: Attrappe, name: str, *arten: str) -> list[tuple]:
    """Die ersten Aufrufe von `name` scheitern mit diesen Arten. Gibt die Liste aller Aufrufe zurueck."""
    echt, offen, rufe = getattr(werkzeug, name), list(arten), []

    def rufen(*angaben):
        rufe.append(angaben)
        if offen:
            raise WerkzeugFehler(offen.pop(0), "kaputt")
        return echt(*angaben)

    setattr(werkzeug, name, rufen)
    return rufe


@pytest.mark.parametrize("art", ["nicht_erreichbar", "antwort"])
@pytest.mark.parametrize("name", ["dateien", "datei_holen"])
def test_ein_aussetzer_wird_wiederholt(ziel, name, art):
    werkzeug = Attrappe({"index.html": INDEX, "a.css": b"1"})
    rufe, pausen = stolpern(werkzeug, name, art), []
    assert einsammeln(werkzeug, "projekt", ziel, lambda: False, lambda: pausen.append(len(rufe))) == []
    assert rufe[0] == rufe[1] and pausen == [1]
    assert liegt(ziel) == {"index.html": INDEX, "a.css": b"1"}


def test_jede_datei_darf_einmal_stolpern(ziel):
    werkzeug = Attrappe({"index.html": INDEX, "a.css": b"1"})
    echt, gesehen = werkzeug.datei_holen, set()

    def holen(projekt, pfad, grenze):
        if pfad not in gesehen:
            gesehen.add(pfad)
            raise WerkzeugFehler("nicht_erreichbar", "kurz weg")
        return echt(projekt, pfad, grenze)

    werkzeug.datei_holen = holen
    assert sammeln(werkzeug, ziel) == []
    assert set(liegt(ziel)) == {"index.html", "a.css"}


def test_wiederholungen_verbrauchen_die_grenze_nicht(ziel, monkeypatch):
    monkeypatch.setattr(modul, "DATEIEN_MAX", 2)
    werkzeug = Attrappe({"index.html": INDEX, "a.css": b"1"})
    stolpern(werkzeug, "datei_holen", "nicht_erreichbar")
    assert sammeln(werkzeug, ziel) == []


@pytest.mark.parametrize("name", ["dateien", "datei_holen"])
@pytest.mark.parametrize("arten", [["abgelehnt"], ["nicht_erreichbar"] * 2, ["nicht_erreichbar", "abgelehnt"]])
def test_werkzeugfehler_geht_an_den_aufrufer(ziel, name, arten):
    werkzeug = Attrappe({"index.html": INDEX})
    rufe = stolpern(werkzeug, name, *arten)
    with pytest.raises(WerkzeugFehler) as fehler:
        sammeln(werkzeug, ziel)
    assert fehler.value.art == arten[-1] and len(rufe) == len(arten)


@pytest.mark.parametrize("name", ["dateien", "datei_holen"])
def test_abbruch_zwischen_zwei_versuchen(ziel, name):
    werkzeug = Attrappe({"index.html": INDEX})
    rufe, abgebrochen = stolpern(werkzeug, name, "nicht_erreichbar"), []
    with pytest.raises(Abgebrochen):
        einsammeln(werkzeug, "projekt", ziel, lambda: bool(abgebrochen), lambda: abgebrochen.append(True))
    assert len(rufe) == 1
