"""Telegram-Code ueber den Team-Schluessel einloesen: POST /v1/team/{org}/{team}/telegram.

Der Bot eines Teams schickt Telegram-Kennung und Code; der Code kommt aus der Verwaltung. Welt wie in
test_team_auskunft.py: acme mit ada (Admin) und ben, Teams laden1 (ben) und laden2 (leer). Alle
Kennungen sind erkennbar erfunden.
"""
from __future__ import annotations

import logging

import pytest

from spaces.zugang.kanaele import code_erzeugen
from spaces.zugang.speicher import Kanal
from spaces.zugang.tests.hilfen import UeberWelt, Welt
from spaces.zugang.tests.test_team_auskunft import frage, team_schluessel

T1, T2 = "1000000001", "1000000002"


@pytest.fixture
def w() -> Welt:
    welt = Welt()
    s = welt.speicher
    s.team_anlegen(welt.acme.id, "laden1", "Laden 1")
    s.team_anlegen(welt.acme.id, "laden2", "Laden 2")
    s.team_mitglied_setzen(welt.acme.id, "laden1", welt.ben)
    welt.laden1 = team_schluessel(welt, "laden1")[0]
    welt.laden2 = team_schluessel(welt, "laden2")[0]
    return welt


def code_fuer(w: Welt, konto: str, org: str = "acme", kopf: dict | None = None) -> str:
    antwort = w.client.post(f"/v1/verwaltung/{org}/mitglieder/{konto}/kanaele/telegram/code",
                            headers=kopf or w.als(w.ada))
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["code"]


def einloesen(w: Welt, schluessel: str, kennung: str, code: str, team: str = "laden1", org: str = "acme"):
    return w.client.post(f"/v1/team/{org}/{team}/telegram", json={"kennung": kennung, "code": code},
                         headers=w.mit(schluessel))


def telegram_von(w: Welt, konto: str, org_id: str | None = None) -> list[str]:
    return [k.kennung for k in w.speicher.kanaele(org_id or w.acme.id)
            if k.konto_kennung == konto and k.kanal == "telegram"]


def test_code_verknuepft_das_konto(w):
    code = code_fuer(w, w.ben)
    antwort = einloesen(w, w.laden1, T1, " " + code.lower().replace("-", " ") + " ")
    assert antwort.status_code == 200
    assert antwort.json() == {"konto": w.ben, "name": "ben@example.invalid"}
    ben = frage(w, w.mit(w.laden1)).json()["mitglieder"][1]
    assert ben["kanaele"] == [{"kanal": "telegram", "kennung": T1, "bestaetigt_am": int(w.zeit[0])}]


def test_zweites_einloesen_410(w):
    code = code_fuer(w, w.ben)
    assert einloesen(w, w.laden1, T1, code).status_code == 200
    antwort = einloesen(w, w.laden1, T1, code)
    assert antwort.status_code == 410 and antwort.json() == {"detail": "Dieser Code gilt nicht mehr"}


def test_abgelaufen_410(w):
    code = code_fuer(w, w.ben)
    w.zeit[0] += 901
    assert einloesen(w, w.laden1, T1, code).status_code == 410
    assert telegram_von(w, w.ben) == []


def test_alter_code_nach_neuem_410(w):
    alt = code_fuer(w, w.ben)
    neu = code_fuer(w, w.ben)
    assert einloesen(w, w.laden1, T1, alt).status_code == 410
    assert einloesen(w, w.laden1, T1, neu).status_code == 200


@pytest.mark.parametrize("roh", ["ABCDE-FGHJ", "OOOOO-OOOOO", "frisch"])
def test_unbekannt_oder_falsche_form_404(w, roh):
    code_fuer(w, w.ben)
    wert = code_erzeugen()[0] if roh == "frisch" else roh
    antwort = einloesen(w, w.laden1, T1, wert)
    assert antwort.status_code == 404 and antwort.json() == {"detail": "Diesen Code gibt es nicht"}
    assert telegram_von(w, w.ben) == []


def test_person_ausserhalb_des_teams_404_code_bleibt_offen(w):
    dora = w.auth.konto("dora@example.invalid", Welt.PASSWORT)
    w.speicher.mitglied_anlegen(w.acme.id, dora, "dora@example.invalid", False, True)
    code = code_fuer(w, dora)
    antwort = einloesen(w, w.laden1, T1, code)
    assert antwort.status_code == 404 and antwort.json() == {"detail": "Diesen Code gibt es nicht"}
    w.speicher.team_mitglied_setzen(w.acme.id, "laden1", dora)
    antwort = einloesen(w, w.laden1, T1, code)
    assert antwort.status_code == 200 and antwort.json() == {"konto": dora, "name": "dora@example.invalid"}


def test_alter_code_ausserhalb_des_teams_404_wie_ein_frischer(w):
    # Erst die Person, dann der Zustand des Codes: Der Schluessel eines anderen Teams erfaehrt nicht, ob ein
    # Code abgelaufen oder verbraucht ist. Ben ist nur in laden1.
    abgelaufen = code_fuer(w, w.ben)
    w.zeit[0] += 901
    verbraucht = code_fuer(w, w.ben)
    assert einloesen(w, w.laden1, T1, verbraucht).status_code == 200
    for code in (abgelaufen, verbraucht):
        antwort = einloesen(w, w.laden2, T2, code, team="laden2")
        assert antwort.status_code == 404 and antwort.json() == {"detail": "Diesen Code gibt es nicht"}
    assert einloesen(w, w.laden1, T1, verbraucht).status_code == 410          # im eigenen Team weiter 410


def test_admin_code_gilt_in_jedem_team(w):
    code = code_fuer(w, w.ada)
    antwort = einloesen(w, w.laden2, T1, code, team="laden2")
    assert antwort.status_code == 200 and antwort.json()["konto"] == w.ada


def test_kennung_eines_anderen_409_code_bleibt(w):
    w.speicher.kanal_setzen(w.acme.id, w.ben, "telegram", T1, w.zeit[0])
    code = code_fuer(w, w.ada)
    antwort = einloesen(w, w.laden1, T1, code)
    assert antwort.status_code == 409
    assert antwort.json() == {"detail": "Dieses Telegram-Konto ist schon einem anderen Konto zugeordnet"}
    assert T1 not in antwort.text
    assert einloesen(w, w.laden1, T2, code).status_code == 200
    assert telegram_von(w, w.ada) == [T2] and telegram_von(w, w.ben) == [T1]


def test_neu_verknuepfen_ersetzt(w):
    assert einloesen(w, w.laden1, T1, code_fuer(w, w.ben)).status_code == 200
    assert einloesen(w, w.laden1, T2, code_fuer(w, w.ben)).status_code == 200
    assert telegram_von(w, w.ben) == [T2]


@pytest.mark.parametrize("kennung", ["0", "01", "abc", "1" * 17, " 1000000001", "-1"])
def test_kennung_in_falscher_form_422(w, kennung):
    code = code_fuer(w, w.ben)
    antwort = einloesen(w, w.laden1, kennung, code)
    assert antwort.status_code == 422
    assert kennung.strip() not in antwort.text and code not in antwort.text
    assert w.speicher.kanaele(w.acme.id) == []
    assert einloesen(w, w.laden1, T1, code).status_code == 200            # der Code ist noch offen


def test_nur_mit_dem_schluessel_des_teams(w):
    code = code_fuer(w, w.ben)
    antwort = w.client.post("/v1/team/acme/laden1/telegram", json={"kennung": T1, "code": code},
                            headers=w.als(w.ada))
    assert antwort.status_code == 403
    antwort = einloesen(w, w.laden2, T1, code, team="laden2")           # ben ist nicht in laden2
    assert antwort.status_code == 404
    assert einloesen(w, w.laden2, T1, code, team="laden1").status_code == 403
    frei = w.client.post("/v1/verwaltung/acme/schluessel", json={"name": "frei"},
                         headers=w.als(w.ada)).json()["klartext"]
    assert einloesen(w, frei, T1, code).status_code == 403
    assert einloesen(w, w.laden1, T1, code, org="andere").status_code == 403
    assert telegram_von(w, w.ben) == []
    assert einloesen(w, w.laden1, T1, code).status_code == 200


def test_code_einer_anderen_organisation_gibt_es_nicht(w):
    w.speicher.team_anlegen(w.andere.id, "laden1", "Laden 1")
    fremd = team_schluessel(w, "laden1", org="andere", kopf=w.als(w.cas))[0]
    code = code_fuer(w, w.ben)
    assert einloesen(w, fremd, T1, code, org="andere").status_code == 404
    assert einloesen(w, w.laden1, T1, code).status_code == 200


def test_bremse_je_telegram_kennung(w):
    code = code_fuer(w, w.ben)
    for _ in range(5):
        assert einloesen(w, w.laden1, T1, code_erzeugen()[0]).status_code == 404
    antwort = einloesen(w, w.laden1, T1, code)
    assert antwort.status_code == 429
    assert antwort.json() == {"detail": "Zu viele Versuche. Bitte in einigen Minuten erneut."}
    assert einloesen(w, w.laden1, T2, code).status_code == 200


def test_bremse_vergisst_nach_erfolg(w):
    for _ in range(4):
        einloesen(w, w.laden1, T1, code_erzeugen()[0])
    assert einloesen(w, w.laden1, T1, code_fuer(w, w.ben)).status_code == 200
    for _ in range(4):
        assert einloesen(w, w.laden1, T1, code_erzeugen()[0]).status_code == 404


def test_bremse_je_schluessel(w):
    for i in range(30):
        assert einloesen(w, w.laden1, f"20000000{i:02d}", code_erzeugen()[0]).status_code == 404
    assert einloesen(w, w.laden1, "3000000001", code_fuer(w, w.ben)).status_code == 429
    # Der Schluessel eines anderen Teams hat seine eigene Bremse.
    assert einloesen(w, w.laden2, "3000000001", code_fuer(w, w.ada), team="laden2").status_code == 200
    w.zeit[0] += 3600
    assert einloesen(w, w.laden1, "3000000002", code_fuer(w, w.ben)).status_code == 200


def test_kein_code_und_keine_kennung_im_log(w, caplog):
    caplog.set_level(logging.DEBUG)
    codes = []
    codes.append(code_fuer(w, w.ben))
    assert einloesen(w, w.laden1, T1, codes[-1]).status_code == 200
    assert einloesen(w, w.laden1, T1, codes[-1]).status_code == 410
    assert einloesen(w, w.laden1, T2, "ABCDE-FGHJK").status_code == 404
    codes.append(code_fuer(w, w.ada))
    assert einloesen(w, w.laden1, T1, codes[-1]).status_code == 409
    text = caplog.text
    for code in codes:
        assert code not in text and code.replace("-", "") not in text
    assert "ABCDE" not in text and T1 not in text and T2 not in text
    assert "Telegram verknuepft: org=acme team=laden1 konto=" + w.ben in text
    assert "durch=schluessel:" in text


def test_admin_der_uebergeordneten_verknuepft_ueber_die_marke():
    # Entscheidung des Betreibers 25.12.: team_personen entscheidet, wer zum Team gehoert; die Kanaele der
    # Admins der uebergeordneten pflegt die uebergeordnete Organisation, also liegt auch ihr Code dort.
    u = UeberWelt()
    s = u.speicher
    s.mitglied_anlegen(u.markeb.id, u.cas, "cas@example.invalid", True, True)
    s.team_anlegen(u.markeb.id, "laden1", "Laden 1")
    schluessel = team_schluessel(u, "laden1", org="markeb", kopf=u.als(u.cas))[0]
    code = code_fuer(u, u.ben, org="plattform", kopf=u.als(u.ben))
    antwort = einloesen(u, schluessel, T1, code, org="markeb")
    assert antwort.status_code == 200 and antwort.json() == {"konto": u.ben, "name": "ben@example.invalid"}
    assert s.kanaele(u.plattform.id) == [Kanal(u.plattform.id, u.ben, "telegram", T1, u.zeit[0])]
    assert s.kanaele(u.markeb.id) == []
    assert frage(u, u.mit(schluessel), org="markeb").json()["mitglieder"][1]["kanaele"][0]["kennung"] == T1


def test_ohne_mitarbeit_gilt_der_code_der_uebergeordneten_nicht():
    u = UeberWelt()
    s = u.speicher
    s.mitglied_anlegen(u.markeb.id, u.cas, "cas@example.invalid", True, True)
    s.team_anlegen(u.markeb.id, "laden1", "Laden 1")
    schluessel = team_schluessel(u, "laden1", org="markeb", kopf=u.als(u.cas))[0]
    code = code_fuer(u, u.ben, org="plattform", kopf=u.als(u.ben))
    s.ueber_mitarbeit_setzen(u.markeb.id, False)
    assert einloesen(u, schluessel, T1, code, org="markeb").status_code == 404
    s.ueber_mitarbeit_setzen(u.markeb.id, True)
    dora = u.auth.konto("dora@example.invalid", Welt.PASSWORT)
    s.mitglied_anlegen(u.plattform.id, dora, "dora@example.invalid", False, True)     # gewoehnlich, oben
    code_dora = code_fuer(u, dora, org="plattform", kopf=u.als(u.ben))
    assert einloesen(u, schluessel, T2, code_dora, org="markeb").status_code == 404
    assert einloesen(u, schluessel, T1, code, org="markeb").status_code == 200
