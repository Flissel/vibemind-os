"""Die Vorschau: Beispielfirma, Umschalter "Sicht als", nur auf 127.0.0.1."""
from __future__ import annotations

import warnings
from datetime import datetime, timezone

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio.tests import vorschau
from spaces.portfolio.tests.vorschau import COOKIE, vorschau_app

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def v():
    return TestClient(vorschau_app(T))


def sicht_als(v, name):
    kennung = next(p["id"] for p in v.get("/vorschau/personen").json() if p["name"] == name)
    assert v.post("/vorschau/sicht-als", json={"mitglied_id": kennung}).status_code == 200


def kundenportal(v):
    abteilung = v.get("/v1/ich").json()["mitglied"]["abteilung"]["id"]
    return next(p for p in v.get(f"/v1/portfolios/{abteilung}").json()["projekte"]
                if p["name"] == "Neues Kundenportal")


def projekt(v):
    return v.get(f"/v1/projekte/{kundenportal(v)['id']}").json()


def eigener_anteil(v):
    return next(a["id"] for a in projekt(v)["anteile"] if a["eigen"])


def test_personen_nach_abteilung_und_name(v):
    personen = v.get("/vorschau/personen").json()
    assert all(set(p) == {"id", "name", "stufe", "abteilung"} for p in personen)
    assert [(p["abteilung"], p["name"]) for p in personen] == [
        ("IT", "Gesa"), ("IT", "Ida"), ("IT", "Ilja"), ("Kundenservice", "Kemal"), ("Kundenservice", "Kira"),
        ("Marketing", "Mara"), ("Marketing", "Milo")]
    assert next(p for p in personen if p["name"] == "Ida")["stufe"] == "leitung"


def test_sicht_als_wechselt_die_person(v):
    personen = v.get("/vorschau/personen").json()
    assert v.get("/v1/ich").json()["mitglied"]["id"] == personen[0]["id"]
    milo = next(p for p in personen if p["name"] == "Milo")
    assert v.post("/vorschau/sicht-als", json={"mitglied_id": milo["id"]}).status_code == 200
    assert v.get("/v1/ich").json()["mitglied"]["name"] == "Milo"


def test_cookie_ist_nur_fuer_den_dienst(v):
    milo = next(p for p in v.get("/vorschau/personen").json() if p["name"] == "Milo")
    kopf = v.post("/vorschau/sicht-als", json={"mitglied_id": milo["id"]}).headers["set-cookie"].lower()
    assert kopf.startswith(COOKIE + "=") and "httponly" in kopf and "samesite=lax" in kopf and "path=/" in kopf


def test_unbekannte_person_ist_404_und_falscher_cookie_401(v):
    antwort = v.post("/vorschau/sicht-als", json={"mitglied_id": "gibtsnicht"})
    assert antwort.status_code == 404
    assert set(antwort.json()) == {"fehler"}
    v.cookies.set(COOKIE, "gibtsnicht")
    antwort = v.get("/v1/ich")
    assert antwort.status_code == 401
    assert set(antwort.json()) == {"fehler"}
    assert v.get("/vorschau/personen").status_code == 200, "der Umschalter bleibt erreichbar"
    assert v.get("/").status_code == 200


@pytest.mark.parametrize("rumpf", [{}, {"mitglied_id": 5}, {"mitglied_id": "x", "stufe": "leitung"}])
def test_falscher_rumpf_beim_umschalten_ist_422(v, rumpf):
    antwort = v.post("/vorschau/sicht-als", json=rumpf)
    assert antwort.status_code == 422
    assert set(antwort.json()) == {"fehler"}


def test_titel_mit_html_kommt_als_text_zurueck(v):
    sicht_als(v, "Ida")
    a = eigener_anteil(v)
    v.post(f"/v1/anteile/{a}/arbeitspakete", json={"titel": "<script>alert(1)</script>", "aufwand_pt": 1})
    assert "<script>alert(1)</script>" in [p["titel"] for an in projekt(v)["anteile"] for p in an["arbeitspakete"]]


def test_beispielfirma_steht_wie_im_entwurf(v):
    sicht_als(v, "Kemal")
    p = kundenportal(v)
    assert p["fortschritt"]["prozent"] == 46
    assert {a["abteilung"]["name"]: (a["prozent"], a["eigen"]) for a in p["anteile"]} == {
        "IT": (80, False), "Marketing": (20, False), "Kundenservice": (0, True)}


def test_vorschau_bewertet_mit_dem_beispiel_pruefer(v):
    sicht_als(v, "Ida")
    eingang = v.get("/v1/eingang").json()
    assert (eingang["pruefer"], eingang["schwelle"]) == ("vorfuehrung", 70)
    assert [(x["name"], x["stand"], x["prozent"]) for x in eingang["vorhaben"]] == [
        ("Rücksendung im Kundenportal", "in_pruefung", 81), ("Kundenumfrage per App", "in_pruefung", 62),
        ("Messeauftritt im Frühjahr", "vorhaben", None), ("Neues Logo", "abgelehnt", None)]


def test_vorschau_rangfolge_und_auslastung(v):
    sicht_als(v, "Milo")
    rangfolge = v.get("/v1/rangfolge").json()
    assert rangfolge["monate"][0] == "2026-12"
    assert [(p["name"], p["rang"], p["prozent"]) for p in rangfolge["projekte"]] == [
        ("Neues Kundenportal", 1, 78), ("Handbuch für Partner", 2, 74), ("Newsletter-Umzug", 3, 71)]
    marketing = next(a for a in rangfolge["auslastung"] if a["abteilung"]["name"] == "Marketing")
    assert [m["kapazitaet"] for m in marketing["monate"]] == [25] * 10 + [None, None]


# --- Stufe 3: Zugangskennungen und die Sicht als Anwaerter ------------------------------------
def test_jede_beispielperson_hat_eine_vorschau_kennung(v):
    from spaces.portfolio.beispiel import ORG, beispielfirma

    kennungen = [m.zugang_kennung for m in beispielfirma(T).mitglieder(ORG)]
    assert sorted(kennungen) == sorted(f"member:vorschau-{n}" for n in range(1, 8))


def test_sicht_als_anwaerter_bis_zur_einordnung(v):
    antwort = v.post("/vorschau/sicht-als", json={"mitglied_id": "anwaerter"})
    assert antwort.status_code == 200 and antwort.json() == {"id": "anwaerter", "name": "Neue Person"}
    assert v.get("/v1/ich").json() == {"eingeordnet": False, "anwaerter": False, "eingerichtet": True}
    for weg in ("/v1/abteilungen", "/v1/mitglieder", "/v1/rangfolge", "/v1/ziele", "/v1/eingang"):
        antwort = v.get(weg)
        assert antwort.status_code == 403, weg
        assert antwort.json() == {"fehler": "Die Geschäftsführung ordnet dich noch ein.", "anwaerter": False}
    assert v.post("/v1/ich/melden", json={"name": "Nele"}).status_code == 201
    assert v.get("/v1/abteilungen").json() == {"fehler": "Die Geschäftsführung ordnet dich noch ein.",
                                               "anwaerter": True}
    assert v.get("/").status_code == 200, "die Seite selbst bleibt erreichbar, die Daten nicht"

    sicht_als(v, "Gesa")
    # Ole aus der Beispielfirma wartet schon; die neue Person steht hinter ihm.
    ole, nele = v.get("/v1/anwaerter").json()
    assert (ole["name"], nele["name"], nele["zugang_kennung"]) == ("Ole", "Nele", "member:vorschau-anwaerter")
    it = next(a["id"] for a in v.get("/v1/abteilungen").json() if a["name"] == "IT")
    assert v.post(f"/v1/anwaerter/{nele['id']}/einordnen",
                  json={"abteilung_id": it, "stufe": "mitarbeit"}).status_code == 200

    v.post("/vorschau/sicht-als", json={"mitglied_id": "anwaerter"})
    ich = v.get("/v1/ich").json()
    assert ich["eingeordnet"] is True and ich["mitglied"]["name"] == "Nele"
    assert v.get(f"/v1/portfolios/{it}").status_code == 200


def test_vorschau_bindet_nur_loopback():
    assert vorschau.HOST == "127.0.0.1"


def test_main_startet_auf_loopback_mit_port(monkeypatch):
    import uvicorn

    gestartet = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **k: gestartet.update(k))
    vorschau.main(["--port", "8199"])
    assert (gestartet["host"], gestartet["port"]) == ("127.0.0.1", 8199)
    vorschau.main([])
    assert gestartet["port"] == vorschau.PORT == 8184
    with pytest.raises(SystemExit):
        vorschau.main(["--host", "0.0.0.0"])


# --- Stufe 2b: Kemals Gespraech und der Schalter --abo -------------------------------------------

def test_kemals_gespraech_steht_offen_und_laesst_sich_weiterfuehren(v):
    from spaces.portfolio.gespraech import FRAGE

    sicht_als(v, "Kemal")
    liste = v.get("/v1/gespraeche")
    assert liste.status_code == 200
    assert [(g["stand"], g["vorhaben_id"]) for g in liste.json()] == [("offen", None)]
    kennung = liste.json()[0]["id"]
    g = v.get(f"/v1/gespraeche/{kennung}").json()
    assert (g["darf_senden"], g["darf_uebernehmen"], g["entwurf"]["name"]) == (True, False, "Lieferstatus per SMS")
    assert g["fehlt"][0] == "mindestens ein Beleg für den Nutzen"
    assert g["nachrichten"][-1]["text"] == FRAGE["nutzen_beleg"]
    # Der Beispiel-Fuehrer der Vorschau nimmt den Faden auf: der Beleg kommt in den Entwurf, die naechste Frage folgt.
    antwort = v.post(f"/v1/gespraeche/{kennung}/nachrichten",
                     json={"text": "Anrufstatistik 2026: jeder fünfte Anruf zum Lieferstatus | Ablage Kundenservice"})
    assert antwort.status_code == 202
    g = v.get(f"/v1/gespraeche/{kennung}").json()
    assert [b["zu"] for b in g["entwurf"]["belege"]] == ["nutzen"]
    assert g["nachrichten"][-1]["text"] == FRAGE["aufwand"]


_ABO_URL = "http://127.0.0.1:9/v1"  # nie angefragt: uvicorn.run ist in diesen Tests ersetzt
_ABO_SCHLUESSEL = "nur-ein-test-schluessel-4711"


@pytest.fixture
def gestartet(monkeypatch):
    """Ersetzt uvicorn.run und vorschau_app: haelt fest, womit die Vorschau gebaut und gestartet wuerde."""
    import uvicorn

    festgehalten: dict = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **k: festgehalten.update(lauf=k))
    monkeypatch.setattr(vorschau, "vorschau_app", lambda **k: festgehalten.update(app=k) or object())
    for name in ("PORTFOLIO_ABO_URL", "PORTFOLIO_ABO_SCHLUESSEL", "PORTFOLIO_ABO_MODELL"):
        monkeypatch.delenv(name, raising=False)
    return festgehalten


def test_ohne_abo_baut_die_vorschau_mit_den_beispielen(gestartet):
    vorschau.main(["--port", "8199"])
    assert gestartet["app"] == {} and gestartet["lauf"]["host"] == "127.0.0.1"  # starten bleibt: sofort


def test_im_faden_laeuft_im_eigenen_daemon_faden():
    import threading

    fertig = threading.Event()
    gesehen: dict = {}

    def lauf():
        gesehen.update(faden=threading.current_thread())
        fertig.set()

    assert vorschau.im_faden(lauf) is None
    assert fertig.wait(5)
    assert gesehen["faden"] is not threading.main_thread() and gesehen["faden"].daemon


def test_abo_teile_geben_den_faden_mit():
    teile = vorschau.abo_teile({"PORTFOLIO_ABO_URL": _ABO_URL, "PORTFOLIO_ABO_SCHLUESSEL": _ABO_SCHLUESSEL})
    assert teile["starten"] is vorschau.im_faden
    assert vorschau.abo_teile({}) is None


def test_vorschau_app_reicht_starten_durch(monkeypatch):
    """`vorschau_app(starten=...)` gibt den Starter an den Dienst; ohne bleibt die Vorgabe (sofort)."""
    gebaut: list = []
    echt = vorschau.app_bauen
    monkeypatch.setattr(vorschau, "app_bauen", lambda *a, **k: gebaut.append(k) or echt(*a, **k))
    vorschau.vorschau_app(T, starten=vorschau.im_faden)
    vorschau.vorschau_app(T)
    assert gebaut[0]["starten"] is vorschau.im_faden and "starten" not in gebaut[1]


def test_mit_abo_kommen_pruefer_fuehrer_und_planer_aus_einem_anschluss(gestartet, monkeypatch, capsys):
    from spaces.portfolio.abo import AboAnschluss
    from spaces.portfolio.abo_pruefer import AboPruefer
    from spaces.portfolio.auskunft import AboAuskunft
    from spaces.portfolio.gespraech import AboFuehrer
    from spaces.portfolio.plan import AboPlaner

    monkeypatch.setenv("PORTFOLIO_ABO_URL", _ABO_URL)
    monkeypatch.setenv("PORTFOLIO_ABO_SCHLUESSEL", _ABO_SCHLUESSEL + "\r")  # CRLF-Umgebung
    vorschau.main(["--port", "8184", "--abo"])
    teile = gestartet["app"]
    assert set(teile) == {"pruefer", "fuehrer", "planer", "auskunft", "starten"}
    # Ein Modell braucht bis zu Minuten: die Laeufe gehen in einen eigenen Faden, nicht in die Anfrage.
    assert teile["starten"] is vorschau.im_faden
    assert tuple(type(teile[x]) for x in ("pruefer", "fuehrer", "planer", "auskunft")) == (
        AboPruefer, AboFuehrer, AboPlaner, AboAuskunft)
    anschluss = teile["pruefer"]._anschluss
    assert anschluss is teile["fuehrer"]._anschluss is teile["planer"]._anschluss is teile["auskunft"]._anschluss
    assert anschluss == AboAnschluss(url=_ABO_URL, schluessel=_ABO_SCHLUESSEL)
    assert (gestartet["lauf"]["host"], gestartet["lauf"]["port"]) == ("127.0.0.1", 8184)
    ausgabe = capsys.readouterr()
    assert _ABO_SCHLUESSEL not in ausgabe.out + ausgabe.err
    assert _ABO_SCHLUESSEL not in repr(anschluss) + repr(teile)


@pytest.mark.parametrize("umgebung, fehlt", [
    ({}, "PORTFOLIO_ABO_URL, PORTFOLIO_ABO_SCHLUESSEL"),
    ({"PORTFOLIO_ABO_URL": _ABO_URL}, "PORTFOLIO_ABO_SCHLUESSEL"),
    ({"PORTFOLIO_ABO_SCHLUESSEL": _ABO_SCHLUESSEL}, "PORTFOLIO_ABO_URL"),
    ({"PORTFOLIO_ABO_URL": "  ", "PORTFOLIO_ABO_SCHLUESSEL": _ABO_SCHLUESSEL}, "PORTFOLIO_ABO_URL"),
    # Eine Adresse, die nicht http://127.0.0.1:<port> ist, taugt nicht; genannt wird nur ihr Name.
    ({"PORTFOLIO_ABO_URL": "https://127.0.0.1:8165/v1", "PORTFOLIO_ABO_SCHLUESSEL": _ABO_SCHLUESSEL},
     "PORTFOLIO_ABO_URL"),
])
def test_mit_abo_ohne_vollstaendige_umgebung_ein_satz_und_abbruch(gestartet, monkeypatch, capsys, umgebung, fehlt):
    for name, wert in umgebung.items():
        monkeypatch.setenv(name, wert)
    with pytest.raises(SystemExit) as ende:
        vorschau.main(["--abo"])
    assert ende.value.code not in (0, None)
    assert gestartet == {}, "ohne Umgebung wird nichts gebaut und nichts gestartet"
    ausgabe = capsys.readouterr()
    assert ausgabe.out == ""
    assert ausgabe.err == vorschau.ABO_FEHLT_SATZ.format(namen=fehlt) + "\n"
    for wert in umgebung.values():
        if wert.strip():
            assert wert not in ausgabe.err


# --- Stufe 3: Auskunft, Vertrag mit Verweis und Ole ---------------------------------------------

def test_vorschau_antwortet_mit_der_beispiel_auskunft(v):
    sicht_als(v, "Kemal")
    antwort = v.post("/v1/auskunft", json={"frage": "Was läuft gerade?", "verlauf": []})
    assert antwort.status_code == 200
    assert antwort.json()["antwort"].startswith("Ich sehe ")


def test_vorschau_app_gibt_die_auskunft_weiter(monkeypatch):
    """Ohne `auskunft` die BeispielAuskunft, sonst die gegebene."""
    from spaces.portfolio.auskunft import BeispielAuskunft

    gebaut: list = []
    echt = vorschau.app_bauen
    monkeypatch.setattr(vorschau, "app_bauen", lambda *a, **k: gebaut.append(k) or echt(*a, **k))
    eigene = BeispielAuskunft()
    vorschau.vorschau_app(T)
    vorschau.vorschau_app(T, auskunft=eigene)
    assert type(gebaut[0]["auskunft"]) is BeispielAuskunft and gebaut[1]["auskunft"] is eigene


def test_abo_teile_bringen_die_abo_auskunft():
    from spaces.portfolio.auskunft import AboAuskunft

    teile = vorschau.abo_teile({"PORTFOLIO_ABO_URL": _ABO_URL, "PORTFOLIO_ABO_SCHLUESSEL": _ABO_SCHLUESSEL})
    assert type(teile["auskunft"]) is AboAuskunft
    assert teile["auskunft"]._anschluss is teile["pruefer"]._anschluss
    assert _ABO_SCHLUESSEL not in repr(teile["auskunft"])


def test_handbuch_verweis_sehen_projektleitung_beteiligte_leitung_und_geschaeftsfuehrung(v):
    sicht_als(v, "Gesa")
    handbuch = next(p["id"] for p in v.get("/v1/rangfolge").json()["projekte"]
                    if p["name"] == "Handbuch für Partner")
    for name, sieht in (("Kira", True), ("Mara", True), ("Gesa", True), ("Kemal", False), ("Ida", False),
                        ("Ilja", False), ("Milo", False)):
        sicht_als(v, name)
        p = v.get(f"/v1/projekte/{handbuch}").json()
        assert (p.get("vertrag_verweis") == "Vertrag V-2026-014, Ablage Verträge") is sieht, name


def test_sicht_als_ole_bis_zur_einordnung(v):
    sicht_als(v, "Gesa")
    [ole] = v.get("/v1/anwaerter").json()
    antwort = v.post("/vorschau/sicht-als", json={"mitglied_id": ole["id"]})
    assert antwort.status_code == 200 and antwort.json() == {"id": ole["id"], "name": "Ole"}
    assert v.get("/v1/ich").json() == {"eingeordnet": False, "anwaerter": True, "eingerichtet": True}
    sicht_als(v, "Gesa")
    it = next(a["id"] for a in v.get("/v1/abteilungen").json() if a["name"] == "IT")
    assert v.post(f"/v1/anwaerter/{ole['id']}/einordnen",
                  json={"abteilung_id": it, "stufe": "mitarbeit"}).status_code == 200
    # Derselbe Eintrag im Umschalter zeigt ihn danach als Mitglied.
    assert v.post("/vorschau/sicht-als", json={"mitglied_id": ole["id"]}).json() == {"id": ole["id"], "name": "Ole"}
    ich = v.get("/v1/ich").json()
    assert ich["eingeordnet"] is True and ich["mitglied"]["name"] == "Ole"
    assert ich["mitglied"]["id"] != ole["id"]
