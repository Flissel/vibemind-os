"""Einmalige Umstellung der Video-Notizen: genau eine Zeile, Sicherung zuerst, zweiter Lauf ohne Wirkung."""
from __future__ import annotations

import pytest

from spaces.marketing.workers import video_notizen_umstellen as u
from spaces.marketing.workers.video_rueckweg import Fertig, notiz_text

AID = "0b5e7c1a-4d2f-4a8b-9c3e-6f1d2a7b8c90"
URL = f"https://x.test:8446/oberflaeche/werkbank/{AID}"
KOPF = "# Video: Quitte\n\nKonzept: [[Konzepte/Quitte.html]]\nLänge: 2:59\n"
ALT = f"{KOPF}Ansehen: {URL}\n".encode()
NEU = f"{KOPF}[Video ansehen]({URL})\n".encode()


def test_umstellen_ergibt_genau_die_neue_form_des_boten():
    f = Fertig(auftrag_id=AID, konzept_pfad="knowledge/Konzepte/Quitte.html", datei="d.mp4", fassung=1, dauer_s=179.0,
               fertig_um="17.12.2026 18:30", angelegt_ts=1.0)
    neu = notiz_text(f, "Quitte", "https://x.test:8446").encode()
    alt = neu.replace(f"[Video ansehen]({URL})".encode(), f"Ansehen: {URL}".encode())
    assert alt != neu and u.umstellen(alt) == neu


def test_umstellen_laesst_alles_andere_gleich():
    assert u.umstellen(ALT) == NEU
    assert u.umstellen(ALT + b"Eigener Satz.\n") == NEU + b"Eigener Satz.\n"
    assert u.umstellen(ALT.replace(b"\n", b"\r\n")) == NEU.replace(b"\n", b"\r\n")
    assert u.umstellen(ALT.rstrip(b"\n")) == NEU.rstrip(b"\n")


@pytest.mark.parametrize("inhalt", [
    b"", NEU, ALT + ALT, ALT + NEU, KOPF.encode(),
    f"{KOPF}Ansehen: https://x.test/anderes/{AID}\n".encode(),
    f"{KOPF}Ansehen: {URL} und mehr\n".encode(),
    f"{KOPF}Ansehen: ftp://x.test/oberflaeche/werkbank/{AID}\n".encode(),
    f"{KOPF}Ansehen: https://x.test/a)(b/oberflaeche/werkbank/{AID}\n".encode(),
])
def test_umstellen_laesst_zweifelhaftes_liegen(inhalt):
    assert u.umstellen(inhalt) is None


@pytest.fixture
def ordner(tmp_path):
    o = tmp_path / "Konzepte"
    (o / "Unter").mkdir(parents=True)
    (o / "Quitte – Video.md").write_bytes(ALT)
    (o / "Birne – Video.md").write_bytes(NEU)
    (o / "Notiz.md").write_bytes(ALT)
    (o / "Quitte.html").write_bytes(ALT)
    (o / "Unter" / "Apfel – Video.md").write_bytes(ALT)
    (o / "Gross – Video.md").write_bytes(ALT + b"x" * u.GROESSE_MAX)
    return o


def _stand(o):
    return {p.relative_to(o).as_posix(): p.read_bytes() for p in o.rglob("*") if p.is_file()}


def test_probe_aendert_nichts(ordner, capsys):
    vorher = _stand(ordner)
    assert u.main([str(ordner)]) == 0
    assert _stand(ordner) == vorher
    aus = capsys.readouterr().out
    assert "'umzustellen': 1" in aus and "Quitte" not in aus and "x.test" not in aus


def test_umstellung_sichert_zuerst_und_aendert_nur_die_eine_datei(ordner, tmp_path):
    vorher, sich = _stand(ordner), tmp_path / "sich"
    assert u.lauf(ordner, sich) == {"notizen": 3, "umzustellen": 1, "umgestellt": 1, "inzwischen_anders": 0}
    assert _stand(sich) == {"Quitte – Video.md": ALT}
    assert _stand(ordner) == {**vorher, "Quitte – Video.md": NEU}
    assert u.lauf(ordner, tmp_path / "zweite")["umzustellen"] == 0
    assert not (tmp_path / "zweite").exists()


def test_voller_sicherungsordner_haelt_an(ordner, tmp_path):
    sich = tmp_path / "sich"
    sich.mkdir()
    (sich / "da").write_text("x")
    vorher = _stand(ordner)
    with pytest.raises(SystemExit):
        u.lauf(ordner, sich)
    assert _stand(ordner) == vorher


def test_fehler_beim_ersetzen_laesst_die_notiz_stehen(ordner, tmp_path, monkeypatch):
    vorher = _stand(ordner)

    def kaputt(*_a):
        raise OSError("voll")
    monkeypatch.setattr(u.os, "replace", kaputt)
    with pytest.raises(OSError):
        u.lauf(ordner, tmp_path / "sich")
    assert _stand(ordner) == vorher
