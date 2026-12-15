"""Kennung einer neuen Marke vorgeben (114): marke._einrichten, /marke_neu mit kontext["kennung"] und
marke.marke_neu_mit_unterlagen(kennung=). Falsche DB wie test_pult_api (Fixture umg aus test_marke_api).
Nur erfundene Daten (Marke markeb, "Marke B")."""
from pathlib import Path

import pytest
from fastapi import HTTPException

from spaces.marketing.api import marke
from spaces.marketing.tests.test_marke_api import AID, H, PK, umg  # noqa: F401 - umg ist die Fixture

EINGERICHTET = {"id": "markeb", "name": "Marke B", "fortgesetzt": False}
UNGUELTIG = ("marke_b", "Mb", "m", "1marke", "marke-b", "a" * 32, "", " markeb", 7, ["markeb"], {"k": 1})


def _chat(c, nachricht, **mehr):
    return c.post("/api/pult/marke/chat", headers=H, json={"mandant": "radhaus", "nachricht": nachricht, **mehr})


def test_einrichten_mit_kennung_ruft_drei_argumente(umg):
    f, _, _ = umg
    f.antworten += [[{"e": EINGERICHTET}]]
    assert marke._einrichten("Marke B", "Anna", "markeb") == EINGERICHTET
    assert f.sql == ["SELECT marketing.pult_mandant_einrichten('Marke B', 'Anna', 'markeb') AS e"]


def test_einrichten_ohne_kennung_zwei_argumente(umg):
    f, _, _ = umg
    f.antworten += [[{"e": EINGERICHTET}], [{"e": EINGERICHTET}]]
    marke._einrichten("Marke B", "Anna")
    marke._einrichten("Marke B", "Anna", None)
    assert f.sql == ["SELECT marketing.pult_mandant_einrichten('Marke B', 'Anna') AS e"] * 2


def test_marke_neu_kennung_aus_kontext(umg):
    f, _, c = umg
    f.antworten += [[{"e": EINGERICHTET}], [{"id": AID}]]
    r = _chat(c, "/marke_neu Marke B", von="Anna", kontext={"kennung": "markeb"})
    assert r.status_code == 200, r.text
    assert r.json() == {"auftrag": AID, "einrichtung": EINGERICHTET}
    assert "marketing.pult_mandant_einrichten('Marke B', 'Anna', 'markeb')" in f.sql[0]
    assert "marketing.pult_marke_anlegen('markeb', 'Neue Marke einrichten: Marke B'" in f.sql[1]
    assert len(f.sql) == 2


@pytest.mark.parametrize("kennung", UNGUELTIG)
def test_marke_neu_kennung_ungueltig_400_ohne_sql(umg, kennung):
    f, _, c = umg
    r = _chat(c, "/marke_neu Marke B", kontext={"kennung": kennung})
    assert r.status_code == 400 and r.json()["detail"] == "Ungültige Kennung"
    assert f.sql == []


def test_marke_neu_ohne_kennung_wie_bisher(umg):
    f, _, c = umg
    for kontext in ({}, {"kennung": None}):
        f.sql.clear()
        f.antworten += [[{"e": EINGERICHTET}], [{"id": AID}]]
        r = _chat(c, "/marke_neu Marke B", von="Anna", kontext=kontext)
        assert r.status_code == 200, r.text
        assert "marketing.pult_mandant_einrichten('Marke B', 'Anna') AS e" in f.sql[0], kontext


def test_neu_mit_unterlagen_kennung(umg):
    f, _, _ = umg
    f.antworten += [[{"e": EINGERICHTET}], [{"id": AID}]]
    aus = marke.marke_neu_mit_unterlagen("Marke B", "", [], "Anna", x_pult_key=PK, kennung="markeb")
    assert aus["einrichtung"] == EINGERICHTET and aus["auftrag"] == AID
    assert f.sql[0] == "SELECT marketing.pult_mandant_einrichten('Marke B', 'Anna', 'markeb') AS e"


def test_neu_mit_unterlagen_ohne_kennung_wie_bisher(umg):
    f, _, _ = umg
    f.antworten += [[{"e": EINGERICHTET}], [{"id": AID}]]
    marke.marke_neu_mit_unterlagen("Marke B", "", [], "Anna", x_pult_key=PK)
    assert f.sql[0] == "SELECT marketing.pult_mandant_einrichten('Marke B', 'Anna') AS e"


@pytest.mark.parametrize("kennung", UNGUELTIG)
def test_neu_mit_unterlagen_kennung_ungueltig_422_ohne_sql(umg, kennung):
    f, _, _ = umg
    with pytest.raises(HTTPException) as e:
        marke.marke_neu_mit_unterlagen("Marke B", "", [], "Anna", x_pult_key=PK, kennung=kennung)
    assert e.value.status_code == 422 and e.value.detail == "Ungültige Kennung"
    assert f.sql == []


def test_satz_gleich_in_api_und_datenbank():
    """R5: API und Datenbank (114) lehnen mit demselben Satz ab."""
    sql = (Path(__file__).resolve().parents[1] / "db" / "114_marke_kennung.sql").read_text(encoding="utf-8")
    assert marke.KENNUNG_UNGUELTIG == "Ungültige Kennung"
    assert f"RAISE EXCEPTION '{marke.KENNUNG_UNGUELTIG}'" in sql
