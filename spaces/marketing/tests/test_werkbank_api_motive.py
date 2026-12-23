"""Arbeiter-Wege des Bild-Arbeiters fuer Bilder aus Motiven (Migration 120) ohne echte DB. Die Motivbilder liegen
in einem eigenen Unterordner des Medienordners und sind nie Markenbilder: keine Zuordnung zu einer Firma, nichts
oben im Medienordner, nichts in der Bildauswahl einer Marke."""
import io
import json
import re

import pytest

from spaces.marketing.api import medien_mandant, server, video, werkbank
from spaces.marketing.tests.test_werkbank_api import (A, AID, B, GESENDET_NEIN, KOPF_OK, P, PW, SID,  # noqa: F401
                                                      SZENE_OK, c, db)                             # (Fixtures)

MID = "0123abcd-8888-8888-8888-888888888888"


def _jpeg(w: int = 96, h: int = 160) -> bytes:
    from PIL import Image
    puffer = io.BytesIO()
    Image.new("RGB", (w, h), (40, 90, 120)).save(puffer, "JPEG", quality=80)
    return puffer.getvalue()


# Ein echtes JPEG: _jpeg_pruefen dekodiert das Bild ganz, ein Kopf mit Nullen dahinter ist "kaputt" (422).
JPEG = _jpeg()
ZEILE = {"auftrag": AID, "abschnitt": 3, "bild": 1, "fassung": 2, "versuche": 1, "stand": "in_arbeit"}
LESEN = (f"SELECT auftrag, abschnitt, bild, fassung, versuche, stand FROM marketing.video_motive "
         f"WHERE id = '{MID}'::uuid")
FERTIG = f"SELECT marketing.video_motiv_fertig('{MID}'::uuid, 'm03-1-2-1.jpg') AS ok"
JH = {**B, "Content-Type": "image/jpeg"}
SICHT_LEER = {"name": "Testmarke", "eigene": [], "fremde": [], "gemeinsam": []}


def _hochladen(c, roh=JPEG, mid=MID, kopf=JH):
    return c.post(f"{A}/motiv/{mid}", content=roh, headers=kopf)


def _alle_dateien(ordner):
    return sorted(p.relative_to(ordner).as_posix() for p in ordner.rglob("*") if p.is_file())


# ─── Hochladen ───────────────────────────────────────────────────────────


def test_motivbild_nie_in_der_markenauswahl(db, c, monkeypatch):
    zugeordnet = []
    monkeypatch.setattr(medien_mandant, "zuordnen", lambda *a, **k: zugeordnet.append(a))
    db.antworten = [[ZEILE], [{"ok": True}]]
    r = _hochladen(c)
    assert r.status_code == 200 and r.json() == {"name": "m03-1-2-1.jpg"}
    assert db.sql == [LESEN, FERTIG]
    assert db.sql[-1] == FERTIG
    assert (db.ordner / "_motive" / AID / "m03-1-2-1.jpg").read_bytes() == JPEG
    assert zugeordnet == [] and db.psql.sql == [] and not list(db.ordner.glob("*.jpg"))   # oben liegt nichts
    assert _alle_dateien(db.ordner) == [f"_motive/{AID}/m03-1-2-1.jpg"]                   # auch kein .teil
    db.antworten = [[SICHT_LEER]]                                     # medien_mandant.sicht der Marke
    assert "m03-1-2-1.jpg" not in json.dumps(video._medienbilder(KOPF_OK["mandant"]))


def test_motivbild_abgelehnt_datei_weg(db, c):
    db.antworten = [[ZEILE], [{"ok": False}]]
    r = _hochladen(c)
    assert r.status_code == 409 and r.json()["detail"] == "Der Bildauftrag nimmt kein Bild mehr an"
    ziel = db.ordner / "_motive" / AID / "m03-1-2-1.jpg"
    assert not ziel.exists() and not ziel.with_name("m03-1-2-1.jpg.teil").exists()
    assert _alle_dateien(db.ordner) == []
    assert db.sql[1] == FERTIG and "FROM marketing.video_motive WHERE id = " in db.sql[2]


def test_motivbild_abgelehnt_aber_schon_fertig_mit_diesem_namen_bleibt(db, c):
    """Wie beim Reel-Bild: hat ein paralleler Upload desselben Versuchs die Zeile mit genau diesem Namen fertig
    gemeldet, gehoert die Datei zur Zeile und bleibt."""
    db.antworten = [[ZEILE], [{"ok": False}], [{"stand": "fertig", "datei": "m03-1-2-1.jpg"}]]
    assert _hochladen(c).status_code == 409
    assert (db.ordner / "_motive" / AID / "m03-1-2-1.jpg").read_bytes() == JPEG


def test_motivbild_ablehnung_der_db_aber_schon_fertig_mit_diesem_namen_bleibt(db, c):
    """Zwei Uploads desselben Versuchs bauen denselben Namen; der zweite hat die Datei des ersten schon ersetzt. Lehnt
    die DB den zweiten mit einem Fehler ab (statt false), ist die Zeile fertig und die Datei muss bleiben."""
    db.antworten = [[ZEILE], [{"stand": "fertig", "datei": "m03-1-2-1.jpg"}]]
    db.fehler = [None, RuntimeError("ERROR:  Motiv nicht in Arbeit")]
    r = _hochladen(c)
    assert r.status_code == 409 and r.json()["detail"] == "Der Bildauftrag nimmt kein Bild mehr an"
    assert (db.ordner / "_motive" / AID / "m03-1-2-1.jpg").read_bytes() == JPEG
    assert db.sql[1] == FERTIG and db.sql[2] == f"SELECT stand, datei FROM marketing.video_motive WHERE id = '{MID}'::uuid"


def test_motivbild_ablehnung_der_db_datei_weg_ausgang_unbekannt_bleibt(db, c):
    db.antworten = [[ZEILE], [{"stand": "in_arbeit", "datei": None}]]
    db.fehler = [None, RuntimeError("ERROR:  Motiv passt nicht")]
    r = _hochladen(c)
    assert r.status_code == 409 and r.json()["detail"] == "Der Bildauftrag nimmt kein Bild mehr an"
    assert _alle_dateien(db.ordner) == [] and "SELECT stand, datei FROM marketing.video_motive" in db.sql[2]
    db.sql.clear()
    db.antworten = [[ZEILE]]
    db.fehler = [None, RuntimeError("Verbindung weg")]               # 503: ob die Zeile fertig ist, weiss niemand
    assert _hochladen(c).status_code == 503
    assert _alle_dateien(db.ordner) == [f"_motive/{AID}/m03-1-2-1.jpg"]


def test_motivbild_nicht_in_arbeit_409_ohne_schreiben(db, c):
    db.antworten = [[{**ZEILE, "stand": "fertig"}]]
    r = _hochladen(c)
    assert r.status_code == 409 and r.json()["detail"] == "Der Bildauftrag nimmt kein Bild mehr an"
    assert db.sql == [LESEN] and _alle_dateien(db.ordner) == []


def test_motivbild_kein_jpeg_oder_zu_gross(db, c):
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 200
    assert _hochladen(c, roh=png).status_code == 422
    assert _hochladen(c, roh=b"\xff\xd8\xff\xe0" + b"\x00" * 200).status_code == 422    # Kopf allein reicht nicht
    assert _hochladen(c, roh=b"\xff" * (werkbank.HF_BILD_MAX + 1)).status_code == 413
    assert db.sql == [] and _alle_dateien(db.ordner) == []


def test_motivbild_zu_gross_ohne_content_length(db, c):
    """Ohne brauchbare Content-Length (gestreamt in Stuecken) greift die Grenze beim Lesen."""
    def stuecke():
        for _ in range(werkbank.HF_BILD_MAX // 65536 + 2):
            yield b"\xff" * 65536
    r = _hochladen(c, roh=stuecke())
    assert "content-length" not in {k.lower() for k in r.request.headers}
    assert r.status_code == 413
    assert db.sql == [] and _alle_dateien(db.ordner) == []


def test_motivbild_unbekannt_404(db, c):
    db.antworten = [[]]
    r = _hochladen(c)
    assert r.status_code == 404 and r.json()["detail"] == "Unbekanntes Bild"
    assert db.sql == [LESEN] and _alle_dateien(db.ordner) == []


def test_motiv_id_aus_dem_pfad_nie_ungeprueft(db, c):
    for mid in ("kein-uuid", "..%2F..%2Fx", "0123abcd-8888-8888-8888-88888888888g"):
        r = _hochladen(c, mid=mid)
        assert r.status_code == 404, mid
        assert c.post(f"{A}/motiv/{mid}/weiter", headers=B).status_code == 404
        assert c.post(f"{A}/motiv/{mid}/fehler", json={"befund": ["x"]}, headers=B).status_code == 404
    assert db.sql == [] and _alle_dateien(db.ordner) == []


def test_motivbild_name_nur_aus_der_zeile(db, c):
    """Unpassende Werte in der Zeile ergeben keinen Namen und keine Datei; der Auftrag der Zeile ist der Ordner."""
    for zeile in ({**ZEILE, "auftrag": "../x"}, {**ZEILE, "abschnitt": 100}, {**ZEILE, "bild": 10},
                  {**ZEILE, "fassung": "2/../../x"}, {**ZEILE, "versuche": True}):
        db.antworten = [[zeile]]
        assert _hochladen(c).status_code == 409, zeile
    assert _alle_dateien(db.ordner) == [] and not any("video_motiv_fertig" in s for s in db.sql)


# ─── Naechster, weiter, Fehler ───────────────────────────────────────────


def test_naechster_weiter_fehler(db, c):
    db.antworten = [[{"m": {"id": MID, "auftrag": AID, "abschnitt": 3, "bild": 1, "motiv": "Ein Feld im Nebel",
                            "fassung": 1, "versuch": 1}}]]
    assert c.post(f"{A}/motiv/naechster", headers=B).json()["motiv"]["id"] == MID
    assert db.sql[-1] == "SELECT marketing.video_motiv_naechster('10 minutes'::interval) AS m"
    db.antworten = [[{"ok": False}]]
    assert c.post(f"{A}/motiv/{MID}/weiter", headers=B).status_code == 409
    db.antworten = [[{"ok": True}]]
    assert c.post(f"{A}/motiv/{MID}/fehler", json={"befund": ["Schrift im Bild"]}, headers=B).status_code == 200
    assert db.sql[-1] == f"SELECT marketing.video_motiv_fehler('{MID}'::uuid, 'Schrift im Bild') AS ok"


def test_naechster_leer_und_weiter_ok(db, c):
    db.antworten = [[{"m": None}]]
    assert c.post(f"{A}/motiv/naechster", headers=B).json() == {"motiv": None}
    db.antworten = [[{"ok": True}]]
    r = c.post(f"{A}/motiv/{MID}/weiter", headers=B)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert db.sql[-1] == f"SELECT marketing.video_motiv_verlaengern('{MID}'::uuid, '10 minutes'::interval) AS ok"
    db.antworten = [[{"ok": False}]]
    r = c.post(f"{A}/motiv/{MID}/weiter", headers=B)
    assert r.status_code == 409 and r.json()["detail"] == "Der Bildauftrag nimmt kein Bild mehr an"


def test_fehler_befund_formen(db, c):
    db.antworten = [[{"ok": False}]]
    r = c.post(f"{A}/motiv/{MID}/fehler", json={"befund": ["x" * 500, "zweiter"]}, headers=B)
    assert r.status_code == 200 and r.json() == {"ok": False}
    assert db.sql[-1] == f"SELECT marketing.video_motiv_fehler('{MID}'::uuid, '{'x' * 300}') AS ok"
    for body, text in (({"befund": "  als Text  "}, "als Text"), ({"befund": []}, ""), ({}, ""), (None, "")):
        db.antworten = [[{"ok": True}]]
        r = c.post(f"{A}/motiv/{MID}/fehler", headers=B, **({"json": body} if body is not None else {}))
        assert r.status_code == 200 and r.json() == {"ok": True}, body
        assert db.sql[-1] == f"SELECT marketing.video_motiv_fehler('{MID}'::uuid, '{text}') AS ok"
    n = len(db.sql)
    for body in ({"befund": 5}, {"befund": [5]}):
        assert c.post(f"{A}/motiv/{MID}/fehler", json=body, headers=B).status_code == 422
    assert len(db.sql) == n


def test_ohne_schluessel_401_ohne_sql(db, c):
    for kopf in ({}, {"X-Bild-Key": "falsch"}):
        assert c.post(f"{A}/motiv/naechster", headers=kopf).status_code == 401
        assert c.post(f"{A}/motiv/{MID}/weiter", headers=kopf).status_code == 401
        assert c.post(f"{A}/motiv/{MID}/fehler", json={"befund": ["x"]}, headers=kopf).status_code == 401
        assert _hochladen(c, kopf={**kopf, "Content-Type": "image/jpeg"}).status_code == 401
    assert db.sql == [] and _alle_dateien(db.ordner) == []


# ─── Reihenfolge der Wege ────────────────────────────────────────────────


def test_motiv_wege_werden_nicht_verdeckt():
    wege = [(w.path, m) for w in werkbank.arbeiter_router.routes for m in w.methods]
    for i, (pfad, methode) in enumerate(wege):
        if "/motiv" in pfad:
            frueher = [w for w in werkbank.arbeiter_router.routes[:i] if methode in w.methods]
            assert not any(w.path_regex.match(pfad.replace("{mid}", MID).replace("{aid}", AID)) for w in frueher)


def _beispiel(pfad: str) -> str:
    return re.sub(r"\{[^}]+\}", lambda m: MID if m.group(0) in ("{mid}", "{aid}", "{sid}", "{hid}") else "x1", pfad)


def test_motiv_wege_verdecken_nichts_und_werden_in_der_app_nicht_verdeckt():
    """Beide Richtungen, ueber alle Wege der App: kein frueherer Weg faengt einen Motiv-Weg ab, und kein Motiv-Weg
    faengt einen spaeteren Weg ab."""
    routen = [r for r in server.app.routes if getattr(r, "methods", None) and hasattr(r, "path_regex")]
    motiv = [i for i, r in enumerate(routen) if r.path.startswith(f"{A}/motiv")]
    assert sorted(routen[i].path for i in motiv) == sorted(
        [f"{A}/motiv/naechster", f"{A}/motiv/{{mid}}/weiter", f"{A}/motiv/{{mid}}/fehler", f"{A}/motiv/{{mid}}"])
    for i in motiv:
        r = routen[i]
        for j, anderer in enumerate(routen):
            if j == i or not (r.methods & anderer.methods):
                continue
            if j < i:
                assert not anderer.path_regex.match(_beispiel(r.path)), (anderer.path, r.path)
            else:
                assert not r.path_regex.match(_beispiel(anderer.path)), (r.path, anderer.path)


# ─── Werkbank-Arbeiter: Bildaufträge anlegen, lesen, holen, einsetzen (Task 3) ─

MOTIVE = [{"abschnitt": 1, "bild": 0, "motiv": "Ein Feld im Nebel"}, {"abschnitt": 2, "bild": 1, "motiv": "Hände im Teig"}]
KOPF_REEL = {**KOPF_OK, "form": "kurz"}
BILD_HOCH = {"schritte": [{"vorlage": "avatar", "ab_satz": 0},
                          {"vorlage": "bildszene", "ab_satz": 1, "datei": "auftrag/m01-0-f2.jpg"}]}
STAND_LEER = {"motive": [], "frist_abgelaufen": False, "vergeben": False}


def test_motive_anlegen(db, c):
    db.antworten = [[KOPF_OK], [{"n": 2}]]
    r = c.post(f"{A}/{AID}/motive", json={"motive": MOTIVE}, headers=B)
    assert r.status_code == 200 and r.json() == {"anzahl": 2}
    assert db.sql[1].startswith(f"SELECT marketing.video_motive_anlegen('{AID}'::uuid, ")
    assert db.sql[1].endswith("::jsonb) AS n") and len(db.sql) == 2
    assert "an = 'marketing'" in db.sql[0] and "art = 'video'" in db.sql[0]


@pytest.mark.parametrize("motive, satz", [([], "Bildaufträge brauchen 1 bis 20 Motive"),
                                          (MOTIVE * 11, "Bildaufträge brauchen 1 bis 20 Motive"),
                                          ([{"abschnitt": 0, "bild": 0, "motiv": "x"}], "Motiv 1: Abschnitt, Bild oder Text passt nicht"),
                                          ([{"abschnitt": 1, "bild": 0, "motiv": " "}], "Motiv 1: Abschnitt, Bild oder Text passt nicht")])
def test_motive_grenzen_422_ohne_schreiben(db, c, motive, satz):
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{A}/{AID}/motive", json={"motive": motive}, headers=B)
    assert r.status_code == 422 and r.json()["detail"] == satz and len(db.sql) == 1


@pytest.mark.parametrize("motive, satz", [
    (None, "Bildaufträge brauchen 1 bis 20 Motive"),
    ("Ein Feld", "Bildaufträge brauchen 1 bis 20 Motive"),
    ([MOTIVE[0], {"abschnitt": 100, "bild": 0, "motiv": "x"}], "Motiv 2: Abschnitt, Bild oder Text passt nicht"),
    ([{"abschnitt": True, "bild": 0, "motiv": "x"}], "Motiv 1: Abschnitt, Bild oder Text passt nicht"),
    ([{"abschnitt": 1.0, "bild": 0, "motiv": "x"}], "Motiv 1: Abschnitt, Bild oder Text passt nicht"),
    ([{"abschnitt": 1, "bild": 10, "motiv": "x"}], "Motiv 1: Abschnitt, Bild oder Text passt nicht"),
    ([{"abschnitt": 1, "bild": -1, "motiv": "x"}], "Motiv 1: Abschnitt, Bild oder Text passt nicht"),
    ([{"abschnitt": 1, "bild": 0, "motiv": "x" * 601}], "Motiv 1: Abschnitt, Bild oder Text passt nicht"),
    ([{"abschnitt": 1, "bild": 0}], "Motiv 1: Abschnitt, Bild oder Text passt nicht"),
    ([MOTIVE[0], "kein Objekt"], "Motiv 2: Abschnitt, Bild oder Text passt nicht"),
    ([MOTIVE[0], {**MOTIVE[0], "motiv": "anderes"}], "Motiv 2: Abschnitt, Bild oder Text passt nicht")])  # Paar doppelt
def test_motive_weitere_grenzen_422(db, c, motive, satz):
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{A}/{AID}/motive", json={"motive": motive}, headers=B)
    assert r.status_code == 422 and r.json()["detail"] == satz and len(db.sql) == 1


def test_motive_text_geht_getrimmt_und_nur_gequotet_ins_sql(db, c):
    boese = "  a'); DROP TABLE x; --  "
    db.antworten = [[KOPF_OK], [{"n": 1}]]
    r = c.post(f"{A}/{AID}/motive", json={"motive": [{"abschnitt": 1, "bild": 0, "motiv": boese, "extra": 1}]},
               headers=B)
    assert r.status_code == 200
    assert boese.strip() not in db.sql[1] and "a''); DROP TABLE x; --" in db.sql[1] and "extra" not in db.sql[1]


def test_motive_abgelehnt_409(db, c):
    db.antworten = [[KOPF_OK], [{"n": None}]]
    r = c.post(f"{A}/{AID}/motive", json={"motive": MOTIVE}, headers=B)
    assert r.status_code == 409 and r.json()["detail"] == "Die Bildaufträge passen nicht zu diesem Auftrag"


def test_motive_fremder_auftrag_404_und_ohne_schluessel_401(db, c):
    db.antworten = [[]]
    assert c.post(f"{A}/{AID}/motive", json={"motive": MOTIVE}, headers=B).status_code == 404
    assert len(db.sql) == 1 and "SELECT marketing.video_" not in db.sql[0]
    db.sql.clear()
    for kopf in ({}, {"X-Bild-Key": "falsch"}):
        assert c.post(f"{A}/{AID}/motive", json={"motive": MOTIVE}, headers=kopf).status_code == 401
        assert c.get(f"{A}/{AID}/motive", headers=kopf).status_code == 401
        assert c.get(f"{A}/{AID}/motiv/m01-0-1-1.jpg", headers=kopf).status_code == 401
        assert c.post(f"{A}/{AID}/motive/erledigt", json={"ids": [MID]}, headers=kopf).status_code == 401
        assert c.post(f"{A}/{AID}/motive/abschliessen", headers=kopf).status_code == 401
        assert c.post(f"{A}/szene/{SID}/motiv-bild", json={"bild": BILD_HOCH, "ids": []}, headers=kopf).status_code == 401
    for pfad in ("motive", "motive/abschliessen"):
        assert c.post(f"{A}/kein-uuid/{pfad}", json={"motive": MOTIVE}, headers=B).status_code == 404
    assert c.get(f"{A}/kein-uuid/motive", headers=B).status_code == 404
    assert c.post(f"{A}/szene/kein-uuid/motiv-bild", json={"bild": BILD_HOCH, "ids": []}, headers=B).status_code == 404
    assert db.sql == []


def test_motive_lesen(db, c):
    stand = {"motive": [{"id": MID, "abschnitt": 1, "bild": 0, "stand": "fertig", "datei": "m01-0-1-1.jpg"}],
             "frist_abgelaufen": False, "vergeben": True}
    db.antworten = [[KOPF_OK], [{"m": stand}]]
    r = c.get(f"{A}/{AID}/motive", headers=B)
    assert r.status_code == 200 and r.json() == stand
    assert db.sql[1] == f"SELECT marketing.video_motive('{AID}'::uuid) AS m"
    db.antworten = [[KOPF_OK], [{"m": None}]]
    assert c.get(f"{A}/{AID}/motive", headers=B).json() == STAND_LEER


def test_motiv_holen_nur_aus_dem_eigenen_ordner(db, c):
    (db.ordner / "_motive" / AID).mkdir(parents=True)
    (db.ordner / "_motive" / AID / "m01-0-1-1.jpg").write_bytes(JPEG)
    (db.ordner / "m01-0-1-1.jpg").write_bytes(b"fremd")
    db.antworten = [[KOPF_OK]]
    assert c.get(f"{A}/{AID}/motiv/m01-0-1-1.jpg", headers=B).content == JPEG
    for name in ("..%2Fm01-0-1-1.jpg", "bild.png", "m1-0-1-1.jpg"):
        db.antworten = [[KOPF_OK]]
        assert c.get(f"{A}/{AID}/motiv/{name}", headers=B).status_code == 404


def test_motiv_holen_name_vor_jedem_sql_und_fehlende_datei_404(db, c):
    for name in ("bild.png", "m01-0-1-1.jpg.teil", "m01-0-1-1.JPG", "%2E%2E", "m01-0-1-1.jpg%00"):
        r = c.get(f"{A}/{AID}/motiv/{name}", headers=B)
        assert r.status_code == 404, name
    assert db.sql == []
    db.antworten = [[KOPF_OK]]
    r = c.get(f"{A}/{AID}/motiv/m01-0-1-1.jpg", headers=B)
    assert r.status_code == 404 and r.json()["detail"] == "Unbekanntes Bild" and len(db.sql) == 1
    (db.ordner / "_motive" / AID).mkdir(parents=True)
    (db.ordner / "_motive" / AID / "m01-0-1-1.jpg").write_bytes(JPEG)
    db.antworten = [[]]                                               # fremder Auftrag: 404, die Datei bleibt zu
    assert c.get(f"{A}/{AID}/motiv/m01-0-1-1.jpg", headers=B).status_code == 404
    andere = "0123abcd-9999-9999-9999-999999999999"                    # Ordner nur zur geprueften Kennung
    db.antworten = [[KOPF_OK]]
    assert c.get(f"{A}/{andere}/motiv/m01-0-1-1.jpg", headers=B).status_code == 404


def test_motive_erledigt(db, c):
    zwei = "0123abcd-9999-9999-9999-999999999999"
    db.antworten = [[KOPF_OK], [{"n": 2}]]
    r = c.post(f"{A}/{AID}/motive/erledigt", json={"ids": [MID, zwei.upper(), MID]}, headers=B)
    assert r.status_code == 200 and r.json() == {"anzahl": 2}
    assert db.sql[1] == (f"SELECT marketing.video_motive_erledigt('{AID}'::uuid, "
                         f"ARRAY['{MID}'::uuid, '{zwei}'::uuid]::uuid[]) AS n")
    db.antworten = [[KOPF_OK], [{"n": 0}]]
    assert c.post(f"{A}/{AID}/motive/erledigt", json={"ids": []}, headers=B).json() == {"anzahl": 0}
    assert db.sql[-1] == f"SELECT marketing.video_motive_erledigt('{AID}'::uuid, ARRAY[]::uuid[]) AS n"


@pytest.mark.parametrize("ids", [None, "x", [MID] * 21, ["kein-uuid"], [5], [f"{MID}'); --"]])
def test_motive_erledigt_ids_422_ohne_schreiben(db, c, ids):
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{A}/{AID}/motive/erledigt", json={"ids": ids}, headers=B)
    assert r.status_code == 422 and len(db.sql) == 1


def test_motive_abschliessen(db, c):
    db.antworten = [[KOPF_OK], [{"n": 2}]]
    r = c.post(f"{A}/{AID}/motive/abschliessen", headers=B)
    assert r.status_code == 200 and r.json() == {"anzahl": 2}
    assert db.sql[1] == f"SELECT marketing.video_motive_abschliessen('{AID}'::uuid) AS n"
    db.antworten = [[KOPF_OK], [{"n": None}]]                         # Gliederung nicht mehr geplant: nichts beendet
    assert c.post(f"{A}/{AID}/motive/abschliessen", headers=B).json() == {"anzahl": 0}


def test_einsetzen_prueft_das_bild_und_meldet_false(db, c):
    zu_viel = {"schritte": [{"vorlage": "avatar", "ab_satz": n} for n in range(17)]}
    db.antworten = [[SZENE_OK]]
    r = c.post(f"{A}/szene/{SID}/motiv-bild", json={"bild": zu_viel, "ids": [MID]}, headers=B)
    assert r.status_code == 422 and r.json()["detail"] == "Szene 1: Ein Bild der Kurzform braucht 2 bis 16 Schritte"
    assert len(db.sql) == 1 and "FROM marketing.video_szenen s" in db.sql[0]
    db.antworten = [[{**SZENE_OK, "nr": 3}]]
    quer = {"schritte": [{"vorlage": "avatar"}, {"vorlage": "agenda"}]}
    r = c.post(f"{A}/szene/{SID}/motiv-bild", json={"bild": quer, "ids": [MID]}, headers=B)
    assert r.status_code == 422 and r.json()["detail"] == "Szene 3: Schritt 2 hat keine Vorlage des Hochformats"
    db.sql.clear()
    db.antworten = [[SZENE_OK], [{"ok": False}]]
    r = c.post(f"{A}/szene/{SID}/motiv-bild", json={"bild": BILD_HOCH, "ids": [MID]}, headers=B)
    assert r.status_code == 200 and r.json() == {"ok": False}
    assert db.sql[1].startswith(f"SELECT marketing.video_reel_bild_einsetzen('{SID}'::uuid, '")
    assert db.sql[1].endswith(f"'::jsonb, ARRAY['{MID}'::uuid]::uuid[]) AS ok")
    assert json.dumps(BILD_HOCH, ensure_ascii=False) in db.sql[1]
    db.antworten = [[SZENE_OK], [{"ok": True}]]
    assert c.post(f"{A}/szene/{SID}/motiv-bild", json={"bild": BILD_HOCH, "ids": []}, headers=B).json() == {"ok": True}


def test_einsetzen_ids_und_groesse_422_ohne_schreiben(db, c):
    for koerper in ({"bild": BILD_HOCH, "ids": ["kein-uuid"]}, {"bild": BILD_HOCH, "ids": [MID] * 21},
                    {"bild": BILD_HOCH}, {"bild": None, "ids": []},
                    {"bild": {**BILD_HOCH, "rest": "x" * (werkbank.JSON_MAX + 1)}, "ids": []}):
        db.sql.clear()
        db.antworten = [[SZENE_OK]]
        assert c.post(f"{A}/szene/{SID}/motiv-bild", json=koerper, headers=B).status_code == 422, koerper
        assert len(db.sql) == 1
    db.sql.clear()
    db.antworten = [[]]                                               # fremde Szene: 404 vor jeder Pruefung
    assert c.post(f"{A}/szene/{SID}/motiv-bild", json={"bild": None}, headers=B).status_code == 404
    assert len(db.sql) == 1


def test_kurzform_bild_pruefen_gleiche_saetze():
    for bild, satz in ((None, "Szene 4: Ein Bild der Kurzform braucht 2 bis 16 Schritte"),
                       ({"schritte": [{"vorlage": "avatar"}]}, "Szene 4: Ein Bild der Kurzform braucht 2 bis 16 Schritte"),
                       ({"schritte": [{"vorlage": "avatar"}, "x"]}, "Szene 4: Schritt 2 hat keine Vorlage des Hochformats")):
        with pytest.raises(werkbank.HTTPException) as e:
            werkbank._kurzform_bild_pruefen(bild, 4)
        assert e.value.status_code == 422 and e.value.detail == satz
    assert werkbank._kurzform_bild_pruefen(BILD_HOCH, 1) is None


# ─── Pult: Bild neu, Motive in der Antwort des Werks ─────────────────────

NEU_BODY = {"mandant": KOPF_OK["mandant"], "von": "seite"}


def test_pult_bild_neu(db, c):
    db.antworten = [[KOPF_REEL], GESENDET_NEIN, [{"ok": True}]]
    r = c.post(f"{PW}/{AID}/motiv/3/1/neu", json={"mandant": KOPF_OK["mandant"], "von": "seite"}, headers=P)
    assert r.status_code == 200 and db.sql[-1] == f"SELECT marketing.video_motiv_neu('{AID}'::uuid, 3, 1) AS ok"
    assert r.json() == {"ok": True} and len(db.sql) == 3 and "marketing._video_gesendet" in db.sql[1]


def test_pult_bild_neu_fremde_firma_404_zuerst_lange_form_404_abgelehnt_409(db, c):
    db.antworten = [[{**KOPF_REEL, "mandant": "andere-firma"}]]
    r = c.post(f"{PW}/{AID}/motiv/3/1/neu", json=NEU_BODY, headers=P)
    assert r.status_code == 404 and r.json()["detail"] == "Unbekannter Auftrag" and len(db.sql) == 1
    db.sql.clear()
    db.antworten = [[]]                                               # gibt es nicht: dieselbe Antwort
    r = c.post(f"{PW}/{AID}/motiv/3/1/neu", json=NEU_BODY, headers=P)
    assert r.status_code == 404 and r.json()["detail"] == "Unbekannter Auftrag" and len(db.sql) == 1
    for kopf in (KOPF_OK, {**KOPF_OK, "form": "lang"}, {**KOPF_OK, "form": None}):
        db.sql.clear()
        db.antworten = [[kopf]]
        r = c.post(f"{PW}/{AID}/motiv/3/1/neu", json=NEU_BODY, headers=P)
        assert r.status_code == 404 and r.json()["detail"] == "Unbekanntes Bild" and len(db.sql) == 1
    db.sql.clear()
    db.antworten = [[KOPF_REEL], GESENDET_NEIN, [{"ok": False}]]
    r = c.post(f"{PW}/{AID}/motiv/3/1/neu", json=NEU_BODY, headers=P)
    assert r.status_code == 409 and r.json()["detail"] == "Das Bild kann gerade nicht neu erzeugt werden"


def test_pult_bild_neu_gesendet_409(db, c):
    db.antworten = [[KOPF_REEL], [{"gesendet": True}]]
    r = c.post(f"{PW}/{AID}/motiv/3/1/neu", json=NEU_BODY, headers=P)
    assert r.status_code == 409 and r.json()["detail"] == werkbank.GESENDET_SATZ
    assert len(db.sql) == 2 and not any("video_motiv_neu" in s for s in db.sql)


def test_pult_bild_neu_schluessel_kennung_und_zahlen_vor_jedem_sql(db, c):
    for kopf in ({}, {"X-Pult-Key": "falsch"}):
        assert c.post(f"{PW}/{AID}/motiv/3/1/neu", json=NEU_BODY, headers=kopf).status_code == 401
    assert c.post(f"{PW}/kein-uuid/motiv/3/1/neu", json=NEU_BODY, headers=P).status_code == 404
    for a, b in (("0", "1"), ("100", "1"), ("01", "1"), ("x", "1"), ("-1", "1"), ("1", "10"), ("1", "-1"),
                 ("1", "a"), ("1.0", "1"), ("1", " 1")):
        r = c.post(f"{PW}/{AID}/motiv/{a}/{b}/neu", json=NEU_BODY, headers=P)
        assert r.status_code == 404 and r.json()["detail"] == "Unbekanntes Bild", (a, b)
    assert db.sql == []
    r = c.post(f"{PW}/{AID}/motiv/99/9/neu", json={"mandant": KOPF_OK["mandant"]}, headers=P)   # von fehlt
    assert r.status_code == 422 and db.sql == []


def test_pult_werk_motive_nur_beim_reel(db, c):
    stand = {"motive": [{"id": MID, "abschnitt": 2, "bild": 1, "stand": "fertig"}],
             "frist_abgelaufen": False, "vergeben": True}
    db.antworten = [[KOPF_REEL], [{"w": {"auftrag": AID}, "motive": stand}]]
    r = c.get(f"{PW}/{AID}?mandant={KOPF_OK['mandant']}", headers=P)
    assert r.status_code == 200 and r.json()["motive"] == stand and r.json()["reel"] is True
    assert len(db.sql) == 2 and f", marketing.video_motive('{AID}'::uuid) AS motive" in db.sql[1]
    reel_sql = db.sql[1]
    db.sql.clear()
    db.antworten = [[KOPF_REEL], [{"w": {"auftrag": AID}, "motive": None}]]
    assert c.get(f"{PW}/{AID}?mandant={KOPF_OK['mandant']}", headers=P).json()["motive"] == STAND_LEER
    for kopf in (KOPF_OK, {**KOPF_OK, "form": "lang"}, {**KOPF_OK, "form": None}):   # lange Form wie vorher
        db.sql.clear()
        db.antworten = [[kopf], [{"w": {"auftrag": AID}}]]
        r = c.get(f"{PW}/{AID}?mandant={KOPF_OK['mandant']}", headers=P)
        assert r.status_code == 200 and "motive" not in r.json()
        assert len(db.sql) == 2 and not any("video_motive" in s for s in db.sql)
        assert db.sql[1] == reel_sql.replace(f", marketing.video_motive('{AID}'::uuid) AS motive", "")


# ─── Datenbankfehler in den Schreibwegen der Bildaufträge (Schlusswelle Plan C) ─
# Wie der Weg kurzform: der Weg hat den Körper selbst geprüft, ein Fehler der Datenbank (Ablehnung mit ERROR:, keine
# Verbindung, keine Zeile) ist 503 mit einem festen Satz, nie die rohe Zeile. Der Arbeiter versucht es dann neu; ein
# 422 hielte er für endgültig.

DB_FEHLER = [
    RuntimeError("psql: ERROR:  deadlock detected\nDETAIL:  Process 7 waits for ShareLock on transaction 9"),
    RuntimeError("psql: ERROR:  function marketing.video_motive_anlegen(uuid, jsonb) does not exist"),
    RuntimeError("psql: ERROR:  canceling statement due to lock timeout"),
    RuntimeError("ssh: Verbindung abgebrochen"),
    None]                                                            # keine Zeile zurueck
SCHREIBWEGE = [
    ("motive", {"motive": MOTIVE}, [KOPF_OK], "video_motive_anlegen("),
    ("motive/erledigt", {"ids": [MID]}, [KOPF_OK], "video_motive_erledigt("),
    ("motive/abschliessen", None, [KOPF_OK], "video_motive_abschliessen("),
    ("szene/{sid}/motiv-bild", {"bild": BILD_HOCH, "ids": [MID]}, [SZENE_OK], "video_reel_bild_einsetzen("),
]


def _schreibweg(c, pfad, koerper):
    url = f"{A}/{pfad.format(sid=SID)}" if "{sid}" in pfad else f"{A}/{AID}/{pfad}"
    return c.post(url, json=koerper, headers=B) if koerper is not None else c.post(url, headers=B)


@pytest.mark.parametrize("fehler", DB_FEHLER, ids=["deadlock", "ohne_120", "sperrfrist", "verbindung", "keine_zeile"])
@pytest.mark.parametrize("pfad, koerper, kopf, funktion", SCHREIBWEGE, ids=[w[0] for w in SCHREIBWEGE])
def test_motiv_schreibwege_datenbankfehler_503_mit_festem_satz(db, c, pfad, koerper, kopf, funktion, fehler):
    db.antworten = [kopf, []]
    db.fehler = [None, fehler]
    r = _schreibweg(c, pfad, koerper)
    assert r.status_code == 503 and r.json()["detail"] == werkbank.MOTIV_DB_FEHLER
    assert werkbank.MOTIV_DB_FEHLER == "Die Datenbank hat die Bilder gerade nicht angenommen."
    for roh in ("deadlock", "does not exist", "lock timeout", "ssh", "video_motive", "ERROR"):
        assert roh not in r.text, roh
    assert len(db.sql) == 2 and db.sql[1].startswith(f"SELECT marketing.{funktion}")


@pytest.mark.parametrize("pfad, koerper", [
    ("motive", {"motive": [{"abschnitt": 1, "bild": 0, "motiv": "Ein Feld\x00im Nebel"}]}),
    ("szene/{sid}/motiv-bild", {"bild": {**BILD_HOCH, "schritte": [
        BILD_HOCH["schritte"][0], {**BILD_HOCH["schritte"][1], "bewegung": "rein\x00"}]}, "ids": [MID]})])
def test_motiv_schreibwege_nul_bleibt_422_ohne_schreiben(db, c, pfad, koerper):
    db.antworten = [[SZENE_OK] if "{sid}" in pfad else [KOPF_OK]]
    r = _schreibweg(c, pfad, koerper)
    assert r.status_code == 422 and r.json()["detail"] == "Ungueltige Eingabe (unzulaessiges Zeichen)"
    assert len(db.sql) == 1


def test_motiv_schreibwege_eigene_antworten_behalten_ihre_codes(db, c):
    """NULL -> 409 (anlegen), false -> {"ok": false} (einsetzen), Zahlen bleiben Zahlen; NULL beim Beenden zaehlt 0."""
    db.antworten = [[KOPF_OK], [{"n": None}]]
    assert c.post(f"{A}/{AID}/motive", json={"motive": MOTIVE}, headers=B).status_code == 409
    db.antworten = [[SZENE_OK], [{"ok": False}]]
    r = c.post(f"{A}/szene/{SID}/motiv-bild", json={"bild": BILD_HOCH, "ids": [MID]}, headers=B)
    assert r.status_code == 200 and r.json() == {"ok": False}
    db.antworten = [[KOPF_OK], [{"n": 3}]]
    assert c.post(f"{A}/{AID}/motive/erledigt", json={"ids": [MID]}, headers=B).json() == {"anzahl": 3}
    db.antworten = [[KOPF_OK], [{"n": None}]]
    assert c.post(f"{A}/{AID}/motive/abschliessen", headers=B).json() == {"anzahl": 0}


# ─── Keine Weitergabe, solange ein Bild aussteht (Schlusswelle Plan C) ──────
# Ein Reel liest beim Weitergeben neben "gesendet" den Stand seiner Bildaufträge (dieselbe Abfrage, keine zusätzliche).
# Wartet ein Bild (offen, in Arbeit, oder fertig und noch nicht eingesetzt), 409 mit dem Satz der Seite.

AN_SALES = {"mandant": KOPF_OK["mandant"], "von": "seite", "fassung": 2}
GESENDET_REEL = (f"SELECT marketing._video_gesendet('{AID}'::uuid) AS gesendet, "
                 f"marketing.video_motive('{AID}'::uuid) AS motive")


def _stand(*zeilen) -> dict:
    return {"motive": [{"id": MID, "abschnitt": 1, "bild": i, "fassung": 2, **z} for i, z in enumerate(zeilen)],
            "frist_abgelaufen": True, "vergeben": True}


@pytest.mark.parametrize("zeile", [{"stand": "offen", "erledigt": False}, {"stand": "in_arbeit", "erledigt": False},
                                   {"stand": "fertig", "erledigt": False}, {"stand": "fertig"}],
                         ids=["offen", "in_arbeit", "fertig_ungesehen", "fertig_ohne_feld"])
def test_an_sales_reel_wartet_auf_ein_bild_409(db, c, zeile):
    db.antworten = [[KOPF_REEL], [{"gesendet": False, "motive": _stand({"stand": "gescheitert"}, zeile)}]]
    r = c.post(f"{PW}/{AID}/an-sales", json=AN_SALES, headers=P)
    assert r.status_code == 409 and r.json()["detail"] == werkbank.SATZ_BILD_KOMMT
    assert werkbank.SATZ_BILD_KOMMT == ("Ein Bild wird noch neu erzeugt. Sobald es eingesetzt ist, kannst du das "
                                        "Video weitergeben.")
    assert db.sql[1] == GESENDET_REEL and len(db.sql) == 2
    assert not any("video_an_sales" in s or "video_abnahme_merken" in s for s in db.sql)


@pytest.mark.parametrize("motive", [STAND_LEER, _stand({"stand": "fertig", "erledigt": True},
                                                       {"stand": "gescheitert", "erledigt": False},
                                                       {"stand": "gescheitert", "erledigt": True})],
                         ids=["ohne_motive", "alle_erledigt_oder_gescheitert"])
def test_an_sales_reel_ohne_wartendes_bild_gibt_weiter(db, c, motive):
    db.antworten = [[KOPF_REEL], [{"gesendet": False, "motive": motive}], [{"ok": True}], [{"n": 1}]]
    r = c.post(f"{PW}/{AID}/an-sales", json=AN_SALES, headers=P)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert db.sql[1:] == [GESENDET_REEL, f"SELECT marketing.video_an_sales('{AID}'::uuid, 2) AS ok",
                          f"SELECT marketing.video_abnahme_merken('{AID}'::uuid) AS n"]      # so viele wie vorher


@pytest.mark.parametrize("fehler, zeile", [(RuntimeError("weg"), []), (None, [{"gesendet": False}]),
                                           (None, [{"gesendet": False, "motive": None}]),
                                           (None, [{"gesendet": False, "motive": {"motive": "kaputt"}}]),
                                           (None, [{"gesendet": False, "motive": "x"}])],
                         ids=["lesen_scheitert", "ohne_spalte", "null", "liste_kaputt", "kein_objekt"])
def test_an_sales_reel_stand_unklar_503_nie_weiter(db, c, fehler, zeile):
    db.antworten = [[KOPF_REEL], zeile]
    db.fehler = [None, fehler]
    r = c.post(f"{PW}/{AID}/an-sales", json=AN_SALES, headers=P)
    assert r.status_code == 503 and r.json()["detail"] == "Marketing-Datenbank nicht erreichbar"
    assert not any("video_an_sales" in s for s in db.sql)


def test_an_sales_reel_gesendet_zuerst(db, c):
    db.antworten = [[KOPF_REEL], [{"gesendet": True, "motive": _stand({"stand": "offen", "erledigt": False})}]]
    r = c.post(f"{PW}/{AID}/an-sales", json=AN_SALES, headers=P)
    assert r.status_code == 409 and r.json()["detail"] == werkbank.GESENDET_SATZ


def test_an_sales_lange_form_wie_vorher(db, c):
    """Lange Form ('lang', NULL ohne 119): dieselben Abfragen wie vorher, keine nach den Bildaufträgen."""
    for kopf in (KOPF_OK, {**KOPF_OK, "form": None}, {**KOPF_OK, "form": "lang"}):
        db.sql.clear()
        db.antworten = [[kopf], GESENDET_NEIN, [{"ok": True}], [{"n": 1}]]
        r = c.post(f"{PW}/{AID}/an-sales", json=AN_SALES, headers=P)
        assert r.status_code == 200 and len(db.sql) == 4
        assert db.sql[1:] == [f"SELECT marketing._video_gesendet('{AID}'::uuid) AS gesendet",
                              f"SELECT marketing.video_an_sales('{AID}'::uuid, 2) AS ok",
                              f"SELECT marketing.video_abnahme_merken('{AID}'::uuid) AS n"]


# ─── Reihenfolge der neuen Wege (beide Richtungen, ganze App) ─────────────

NEUE_WEGE = {("POST", f"{A}/{{aid}}/motive"), ("GET", f"{A}/{{aid}}/motive"), ("GET", f"{A}/{{aid}}/motiv/{{name}}"),
             ("POST", f"{A}/{{aid}}/motive/erledigt"), ("POST", f"{A}/{{aid}}/motive/abschliessen"),
             ("POST", f"{A}/szene/{{sid}}/motiv-bild"), ("POST", f"{PW}/{{aid}}/motiv/{{abschnitt}}/{{bild}}/neu")}


def _beispiel_neu(pfad: str) -> str:
    werte = {"{mid}": MID, "{aid}": AID, "{sid}": SID, "{hid}": MID, "{name}": "m01-0-1-1.jpg",
             "{abschnitt}": "3", "{bild}": "1", "{nr}": "2"}
    return re.sub(r"\{[^}]+\}", lambda m: werte.get(m.group(0), "x1"), pfad)


def test_neue_wege_verdecken_nichts_und_werden_nicht_verdeckt():
    routen = [r for r in server.app.routes if getattr(r, "methods", None) and hasattr(r, "path_regex")]
    neu = [i for i, r in enumerate(routen) if any((m, r.path) in NEUE_WEGE for m in r.methods)]
    assert {(m, routen[i].path) for i in neu for m in routen[i].methods if (m, routen[i].path) in NEUE_WEGE} == NEUE_WEGE
    for i in neu:
        r = routen[i]
        for j, anderer in enumerate(routen):
            if j == i or not (r.methods & anderer.methods):
                continue
            if j < i:
                assert not anderer.path_regex.match(_beispiel_neu(r.path)), (anderer.path, r.path)
            else:
                assert not r.path_regex.match(_beispiel_neu(anderer.path)), (r.path, anderer.path)
