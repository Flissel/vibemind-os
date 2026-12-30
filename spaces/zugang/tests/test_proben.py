"""Tests der Proben: Speicher-Probe, Rauchprobe, Aussteller-Zusatz der Supabase-Probe."""
from __future__ import annotations

import inspect
import json

import httpx
import pytest

from spaces.zugang.deploy import rauchprobe as rauch
from spaces.zugang.deploy import speicher_probe, supabase_probe
from spaces.zugang.speicher import Speicher
from spaces.zugang.tests.hilfen import AUSSTELLER, SpeicherImGedaechtnis, Welt
from spaces.zugang.tests.test_supabase_probe import BASIS, SCHLUESSEL, FalscheSupabase


class Mitschreiber:
    """Reicht alles an den Speicher durch und merkt sich, welche Methoden gerufen wurden."""

    def __init__(self, innen) -> None:
        self._innen, self.gerufen = innen, set()

    def __getattr__(self, name):
        self.gerufen.add(name)
        return getattr(self._innen, name)


# --- Speicher-Probe ------------------------------------------------------------------------------

def test_speicher_probe_gruen_und_ohne_reste():
    speicher = SpeicherImGedaechtnis()
    ergebnis = speicher_probe.probe(speicher)
    assert len(ergebnis) > 20 and all(ok for _, ok in ergebnis), [n for n, ok in ergebnis if not ok]
    assert speicher.organisationen() == [] and speicher._mitglieder == {} and speicher._regeln == {}
    assert speicher._schluessel == {} and speicher._einladungen == {}
    assert speicher._teams == {} and speicher._team_mitglieder == set()
    assert speicher._kanaele == {} and speicher._kanal_codes == {} and speicher._firmendaten == {}


def test_speicher_probe_ruft_jede_methode_des_speichers():
    alle = {n for n, w in vars(Speicher).items() if inspect.isfunction(w) and not n.startswith("_")}
    speicher = Mitschreiber(SpeicherImGedaechtnis())
    speicher_probe.probe(speicher)
    assert alle - speicher.gerufen == set()


def test_speicher_probe_meldet_einen_fehler_und_raeumt_auf(monkeypatch):
    speicher = SpeicherImGedaechtnis()
    monkeypatch.setattr(speicher, "schluessel_widerrufen", lambda *a: None)      # tut nichts
    ergebnis = speicher_probe.probe(speicher)
    assert ergebnis[-2] == ("widerrufen wirkt", False) and ergebnis[-1] == ("aufgeraeumt", True)
    assert speicher.organisationen() == []


def test_speicher_probe_nennt_nur_die_art_eines_unerwarteten_fehlers(monkeypatch):
    speicher = SpeicherImGedaechtnis()

    def kaputt(*a):
        raise RuntimeError("geheimer text aus der datenbank")

    monkeypatch.setattr(speicher, "mitglieder", kaputt)
    ergebnis = speicher_probe.probe(speicher)
    assert ("unerwarteter fehler: RuntimeError", False) in ergebnis
    assert "geheimer" not in json.dumps(ergebnis) and speicher.organisationen() == []


# --- Rauchprobe ----------------------------------------------------------------------------------

def test_rauchprobe_gruen_gegen_den_dienst():
    w = Welt()
    ergebnis = rauch.rauchprobe(w.client)
    assert len(ergebnis) == 8 and all(ok for _, ok in ergebnis), ergebnis


def test_rauchprobe_mit_echtem_schluessel():
    w = Welt()
    klartext = w.client.post("/v1/verwaltung/acme/schluessel", json={"name": "probe"},
                             headers=w.als(w.ada)).json()["klartext"]
    ergebnis = rauch.rauchprobe(w.client, "", klartext, "acme")
    assert ergebnis[-1] == ("auskunft mit echtem schluessel", True)
    assert rauch.rauchprobe(w.client, "", klartext, "andere")[-1][1] is False
    assert klartext not in json.dumps(ergebnis)


def test_rauchprobe_rot_wenn_der_dienst_nicht_antwortet():
    def weg(anfrage: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("weg")

    ergebnis = rauch.rauchprobe(httpx.Client(transport=httpx.MockTransport(weg)), "http://dienst.example.invalid")
    assert ergebnis and not any(ok for _, ok in ergebnis)


def test_rauchprobe_rot_wenn_ein_fremder_dienst_antwortet():
    fremd = httpx.Client(transport=httpx.MockTransport(lambda a: httpx.Response(200, json={"ok": True})))
    ergebnis = rauch.rauchprobe(fremd, "http://dienst.example.invalid")
    assert not any(ok for _, ok in ergebnis)


def test_rauchprobe_main_ohne_adresse(monkeypatch, capsys):
    monkeypatch.delenv("ZUGANG_ADRESSE", raising=False)
    assert rauch.main() == 2 and "ZUGANG_ADRESSE" in capsys.readouterr().err


# --- Supabase-Probe: Aussteller ------------------------------------------------------------------

def _client(supabase: FalscheSupabase) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(supabase))


@pytest.mark.parametrize("erwartet,passt", [(AUSSTELLER, True), (AUSSTELLER + "/", False), (None, None)])
def test_probe_vergleicht_den_aussteller_ohne_ihn_zu_nennen(erwartet, passt):
    merken: dict = {}
    ergebnis = supabase_probe.probe(BASIS, SCHLUESSEL, _client(FalscheSupabase()), erwarteter_aussteller=erwartet,
                                    merken=merken)
    assert ergebnis["aussteller_passt"] is passt and merken == {"aussteller": AUSSTELLER}
    assert AUSSTELLER not in json.dumps(ergebnis)


def _main(tmp_path, monkeypatch, capsys, *zusatz, aussteller=None):
    datei = tmp_path / "schluessel"
    datei.write_text(SCHLUESSEL + "\r\n", encoding="utf-8")
    monkeypatch.setenv("ZUGANG_SUPABASE_URL", BASIS)
    if aussteller is None:
        monkeypatch.delenv("ZUGANG_AUSSTELLER", raising=False)
    else:
        monkeypatch.setenv("ZUGANG_AUSSTELLER", aussteller)
    code = supabase_probe.main(["probe", str(datei), *zusatz], _client(FalscheSupabase()))
    return code, capsys.readouterr().out


def test_main_zeigt_den_aussteller_nur_auf_wunsch(tmp_path, monkeypatch, capsys):
    code, aus = _main(tmp_path, monkeypatch, capsys)
    assert code == 0 and AUSSTELLER not in aus and SCHLUESSEL not in aus
    code, aus = _main(tmp_path, monkeypatch, capsys, "--aussteller-zeigen")
    assert code == 0 and aus.rstrip().endswith("aussteller: " + AUSSTELLER) and SCHLUESSEL not in aus


def test_main_rot_wenn_der_eingestellte_aussteller_nicht_passt(tmp_path, monkeypatch, capsys):
    assert _main(tmp_path, monkeypatch, capsys, aussteller=AUSSTELLER)[0] == 0
    assert _main(tmp_path, monkeypatch, capsys, aussteller="https://anders.example.invalid/auth/v1")[0] == 1


def test_main_lehnt_unbekannte_zusaetze_ab(tmp_path, monkeypatch, capsys):
    assert supabase_probe.main(["probe"]) == 2
    assert supabase_probe.main(["probe", "datei", "--anderes"]) == 2
