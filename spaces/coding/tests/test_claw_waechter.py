"""Waechter fuer OpenClaw-Automationen: nur erfundene Ausgaben, kein Docker, kein ssh, keine echte Meldung."""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import pytest

from spaces.coding.claw.waechter import automationen as w

BREITEN = [("ID", 37), ("Declaration", 25), ("Name", 25), ("Schedule", 33), ("Next", 11), ("Last", 11),
           ("Status", 20), ("Target", 10), ("Delivery", 65), ("Agent ID", 11), ("Owner", 25), ("Model", 0)]


def _zelle(text: str, breite: int) -> str:
    if breite == 0:
        return text
    if len(text) > breite - 1:
        text = text[: breite - 4] + "..."
    return text.ljust(breite)


def tabelle(*jobs: Tuple[str, str, str], folge: Optional[str] = None) -> str:
    """Baut eine Ausgabe wie ``openclaw cron list --all`` (feste Spalten, Kuerzung mit "...")."""
    zeilen = ["".join(_zelle(n, b) for n, b in BREITEN).rstrip()]
    for name, plan, status in jobs:
        werte = [str(uuid.uuid4()), "-", name, plan, "in 2h", "-", status, "isolated", "not requested",
                 "beispiel", "-", "-"]
        zeilen.append("".join(_zelle(v, b) for v, (_, b) in zip(werte, BREITEN)).rstrip())
        if folge:
            zeilen.append("  " + folge)
    return "\n".join(zeilen) + "\n"


class Laeufer:
    def __init__(self, antworten: dict) -> None:
        self.antworten = antworten
        self.aufrufe: List[List[str]] = []

    def __call__(self, cmd: Sequence[str]) -> Tuple[int, str, str]:
        self.aufrufe.append(list(cmd))
        container = cmd[cmd.index("exec") + 1]
        return self.antworten.get(container, (1, "", "Error response from daemon: No such container: x"))


class Melder:
    def __init__(self, ok: bool = True) -> None:
        self.texte: List[str] = []
        self.ok = ok

    def __call__(self, text: str) -> bool:
        self.texte.append(text)
        return self.ok


ERLAUBT = {"laden-a-claw": ["auftrag-eins", "auftrag-zwei", "bericht-frueh", "tages-digest"]}
_PFAD: dict = {}


@pytest.fixture(autouse=True)
def _erlaubt_datei(tmp_path: Path) -> None:
    pfad = tmp_path / "erlaubt.json"
    pfad.write_text(json.dumps(ERLAUBT), encoding="utf-8")
    _PFAD["erlaubt"] = str(pfad)


def _lauf(antworten: dict, container: Sequence[str], melder: Optional[Melder] = None,
          env: Optional[dict] = None) -> Tuple[int, Laeufer]:
    lf = Laeufer(antworten)
    code = w.main(["--container", ",".join(container), "--erlaubt", _PFAD["erlaubt"]], laeufer=lf, melder=melder,
                  env=env or {})
    return code, lf


# --- Lesen ------------------------------------------------------------------------------------------------

def test_liest_das_format_aus_der_doku() -> None:
    text = (
        "ID                                   Declaration              Name                     Schedule"
        "                         Next       Last       Status              Target    Delivery"
        "                                                         Agent ID   Owner                    Model\n"
        "11111111-2222-4333-8444-555555555555 beispiel-plugin:traum... Naechtliche Beforderu... "
        "cron 0 3 * * * (exact)           in 14h     <1m ago    ok                  isolated  "
        "not requested (not requested)                                    beispiel   -                        -\n"
        "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee -                        Regelmaessiger Blick ... "
        "every 30m                        -          -          disabled            sessio... "
        "announce -> last (owner has\n"
        "  policies: idle only=true; delivery target=owner; skip if scratch empty=true\n"
    )
    jobs = w.lesen(text)
    assert [(a.name, a.zeitplan, a.status, a.aktiv) for a in jobs] == [
        ("Naechtliche Beforderu...", "cron 0 3 * * * (exact)", "ok", True),
        ("Regelmaessiger Blick ...", "every 30m", "disabled", False),
    ]


def test_verrutschte_zeile_ueber_rueckfall_oder_fehler() -> None:
    kopf = tabelle().splitlines()[0]
    zeile = tabelle(("Nachtlauf", "every 1h", "ok")).splitlines()[1]
    # Zelle "Declaration" laenger als ihre Spalte: feste Grenzen passen nicht mehr, Trennung an 2+ Leerzeichen schon
    verrutscht = zeile[:37] + "zu-langer-Eintrag-ohne-Luecke-" + zeile[37:]
    jobs = w.lesen(kopf + "\n" + verrutscht + "\n")
    assert [(a.name, a.zeitplan, a.status) for a in jobs] == [("Nachtlauf", "every 1h", "ok")]
    # Passt beides nicht (Zellen kleben aneinander), gibt es einen Fehler statt einer Entwarnung
    kaputt = zeile[:62] + "X" * 60 + zeile[62:].replace("  ", " ")
    with pytest.raises(w.LeseFehler):
        w.lesen(kopf + "\n" + kaputt + "\n")


def test_folgezeilen_gehoeren_zur_vorigen_zeile() -> None:
    jobs = w.lesen(tabelle(("eins", "every 5m", "ok"), ("zwei", "every 1h", "ok"),
                           folge="policies: Status  disabled  irrelevant"))
    assert [a.name for a in jobs] == ["eins", "zwei"] and all(a.aktiv for a in jobs)


def test_pausiert_gilt_als_inaktiv() -> None:
    assert not w.Automation("x", "every 1h", "paused").aktiv
    assert w.Automation("x", "every 1h", "error").aktiv


def test_leere_liste() -> None:
    assert w.lesen(tabelle()) == []
    assert w.lesen("No automations found.\n") == []
    assert w.lesen("No cron jobs.\n") == []


def test_unklare_ausgabe_ist_fehler() -> None:
    with pytest.raises(w.LeseFehler):
        w.lesen("")
    with pytest.raises(w.LeseFehler):
        w.lesen("etwas ganz anderes\n")


def test_rueckfall_ohne_feste_spalten() -> None:
    kopf = "ID  Declaration  Name  Schedule  Next  Last  Status  Target  Delivery  Agent ID  Owner  Model"
    zeile = (f"{uuid.uuid4()}  -  Wochenbericht  cron 0 8 * * 1  in 3d  -  ok  isolated  announce  beispiel"
             "  -  -")
    jobs = w.lesen(kopf + "\n" + zeile + "\n")
    assert [(a.name, a.zeitplan, a.status) for a in jobs] == [("Wochenbericht", "cron 0 8 * * 1", "ok")]


# --- Erlaubt-Liste ----------------------------------------------------------------------------------------

def test_erlaubt_nur_im_eigenen_container_und_mit_kuerzung() -> None:
    assert w.ist_erlaubt("laden-a-claw", "auftrag-eins", ERLAUBT)
    assert w.ist_erlaubt("laden-a-claw", "auftrag-zw...", ERLAUBT)
    assert w.ist_erlaubt("laden-a-claw", "tages-digest", ERLAUBT)
    assert not w.ist_erlaubt("laden-b-claw", "auftrag-eins", ERLAUBT)
    assert not w.ist_erlaubt("coding-claw", "tages-digest", ERLAUBT)
    assert not w.ist_erlaubt("laden-a-claw", "Memory Dreaming Promo...", ERLAUBT)
    assert not w.ist_erlaubt("laden-a-claw", "...", ERLAUBT)


def test_beispiel_datei_im_repo_ist_lesbar() -> None:
    assert w.erlaubt_laden(w.BEISPIEL_DATEI) == {"laden-a-claw": ["auftrag-eins", "auftrag-zwei"]}


# --- Ablauf -----------------------------------------------------------------------------------------------

def test_aktive_nicht_erlaubte_automation_ist_befund(capsys: pytest.CaptureFixture[str]) -> None:
    m = Melder()
    code, _ = _lauf({"laden-b-claw": (0, tabelle(("Memory Dreaming Promotion", "cron 0 3 * * *", "ok")), "")},
                    ["laden-b-claw"], m)
    assert code == 1 and len(m.texte) == 1
    assert "laden-b-claw: Memory Dreaming Promo... | cron 0 3 * * * | ok" in m.texte[0]


def test_abgeschaltete_automation_ist_kein_befund() -> None:
    m = Melder()
    code, _ = _lauf({"laden-b-claw": (0, tabelle(("Memory Dreaming Promotion", "cron 0 3 * * *", "disabled")), "")},
                    ["laden-b-claw"], m)
    assert code == 0 and m.texte == []


def test_erlaubte_automation_im_besitzer_container_ist_kein_befund() -> None:
    m = Melder()
    ausgabe = tabelle(("auftrag-eins", "every 15m", "ok"), ("auftrag-zwei", "cron 0 20 * * *", "ok"),
                      ("bericht-frueh", "cron 0 7 * * *", "ok"), ("tages-digest", "cron 30 6 * * *", "ok"))
    code, _ = _lauf({"laden-a-claw": (0, ausgabe, "")}, ["laden-a-claw"], m)
    assert code == 0 and m.texte == []


def test_gleicher_name_in_anderem_container_ist_befund() -> None:
    m = Melder()
    code, _ = _lauf({"laden-a-claw": (0, tabelle(("auftrag-eins", "every 15m", "ok")), ""),
                     "laden-c-claw": (0, tabelle(("auftrag-eins", "every 15m", "ok")), "")},
                    ["laden-a-claw", "laden-c-claw"], m)
    assert code == 1 and len(m.texte) == 1
    assert "laden-c-claw: auftrag-eins" in m.texte[0] and "laden-a-claw:" not in m.texte[0]


def test_gekuerzter_unbekannter_name_ist_befund() -> None:
    m = Melder()
    code, _ = _lauf({"laden-a-claw": (0, tabelle(("bericht-frueh-zusatz-mit-sehr-langem-namen", "every 1h",
                                                         "ok")), "")}, ["laden-a-claw"], m)
    # "bericht-frueh-zusatz-mit..." beginnt mit dem erlaubten Namen -> per Anfang erlaubt (bewusst so)
    assert code == 0
    code, _ = _lauf({"laden-a-claw": (0, tabelle(("Proactive check (app-tester)", "every 30m", "ok")), "")},
                    ["laden-a-claw"], m)
    assert code == 1 and "Proactive check (app-..." in m.texte[-1]


def test_leere_liste_ist_alles_in_ordnung(capsys: pytest.CaptureFixture[str]) -> None:
    m = Melder()
    code, _ = _lauf({"laden-e-claw": (0, "No automations.\n", "")}, ["laden-e-claw"], m)
    assert code == 0 and m.texte == []
    assert "Alles in Ordnung" in capsys.readouterr().out


def test_befehl_scheitert_ist_fehler_nicht_entwarnung(capsys: pytest.CaptureFixture[str]) -> None:
    m = Melder()
    code, _ = _lauf({"coding-claw": (1, "", "openclaw: geheimes-detail-xyz")}, ["coding-claw"], m)
    assert code == 2 and len(m.texte) == 1
    assert "coding-claw: fehler - Auslesen gescheitert (Exit 1)" in m.texte[0]
    assert "geheimes-detail-xyz" not in m.texte[0] + capsys.readouterr().out


def test_unlesbare_ausgabe_ist_fehler() -> None:
    m = Melder()
    code, _ = _lauf({"coding-claw": (0, "Warnung: etwas Unbekanntes\n", "")}, ["coding-claw"], m)
    assert code == 2 and "Ausgabe unlesbar" in m.texte[0]


def test_container_nicht_erreichbar_ohne_absturz() -> None:
    m = Melder()
    code, _ = _lauf({"laden-b-claw": (0, tabelle(), "")}, ["laden-d-claw", "laden-b-claw"], m)
    assert code == 2 and len(m.texte) == 1
    assert "laden-d-claw: nicht erreichbar" in m.texte[0]
    m2 = Melder()
    code, _ = _lauf({"laden-c-claw": (1, "", "Error response from daemon: container abc is not running")},
                    ["laden-c-claw"], m2)
    assert code == 2 and "laden-c-claw: nicht erreichbar" in m2.texte[0]


def test_laeufer_wirft_ist_fehler() -> None:
    def kaputt(cmd: Sequence[str]) -> Tuple[int, str, str]:
        raise RuntimeError("boom")

    assert w.pruefe_container("coding-claw", kaputt).zustand == "fehler"


def test_meldung_genau_einmal_und_nur_namen() -> None:
    m = Melder()
    ausgaben = {c: (0, tabelle(("Memory Dreaming Promotion", "cron 0 3 * * *", "ok"),
                               ("Proactive check", "every 30m", "disabled")), "")
                for c in ("laden-b-claw", "laden-c-claw", "laden-f-claw")}
    code, lf = _lauf(ausgaben, list(ausgaben), m)
    assert code == 1 and len(m.texte) == 1
    text = m.texte[0]
    for c in ausgaben:
        assert f"{c}: Memory Dreaming Promo..." in text
    assert "Proactive check" not in text
    for spur in ("isolated", "not requested", "beispiel", "in 2h"):
        assert spur not in text
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", text)


def test_ohne_melder_ausgabe_und_nicht_null(capsys: pytest.CaptureFixture[str]) -> None:
    code, _ = _lauf({"laden-b-claw": (0, tabelle(("Neue Automation", "every 1h", "ok")), "")}, ["laden-b-claw"], None)
    aus = capsys.readouterr().out
    assert code == 1 and "Kein Melder eingerichtet" in aus and "laden-b-claw: Neue Automation" in aus


def test_melder_scheitert_ist_fehler() -> None:
    code, _ = _lauf({"laden-b-claw": (0, tabelle(("Neue Automation", "every 1h", "ok")), "")}, ["laden-b-claw"],
                    Melder(ok=False))
    assert code == 2


# --- Befehle und Konfiguration ----------------------------------------------------------------------------

def test_befehl_lokal_und_per_ssh() -> None:
    assert w.befehl("coding-claw") == ["docker", "exec", "coding-claw", "openclaw", "cron", "list", "--all"]
    assert w.befehl("coding-claw", "beispiel-vm") == [
        "ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "beispiel-vm",
        "docker", "exec", "coding-claw", "openclaw", "cron", "list", "--all"]
    for boese in ("a;rm -rf /", "-x", "a b"):
        with pytest.raises(ValueError):
            w.befehl(boese)
    with pytest.raises(ValueError):
        w.befehl("coding-claw", "-oProxyCommand=x")


def test_ssh_und_container_aus_umgebung() -> None:
    lf = Laeufer({"eins": (0, tabelle(), ""), "zwei": (0, tabelle(), "")})
    code = w.main([], laeufer=lf, melder=Melder(), env={w.VAR_SSH: "beispiel-vm", w.VAR_CONTAINER: "eins, zwei",
                                                        w.VAR_ERLAUBT: _PFAD["erlaubt"]})
    assert code == 0
    assert [c[5] for c in lf.aufrufe] == ["beispiel-vm", "beispiel-vm"]
    assert [c[c.index("exec") + 1] for c in lf.aufrufe] == ["eins", "zwei"]


def test_ohne_container_fehler_und_kein_aufruf(capsys: pytest.CaptureFixture[str]) -> None:
    lf = Laeufer({})
    assert w.main([], laeufer=lf, melder=Melder(), env={w.VAR_ERLAUBT: _PFAD["erlaubt"]}) == 2
    assert lf.aufrufe == [] and w.VAR_CONTAINER in capsys.readouterr().err


def test_ohne_erlaubt_liste_fehler_und_kein_aufruf(capsys: pytest.CaptureFixture[str]) -> None:
    lf = Laeufer({})
    assert w.main(["--container", "laden-a-claw"], laeufer=lf, melder=Melder(), env={}) == 2
    assert lf.aufrufe == [] and w.VAR_ERLAUBT in capsys.readouterr().err
    assert w.main(["--container", "laden-a-claw", "--erlaubt", "fehlt.json"], laeufer=lf, melder=Melder(),
                  env={}) == 2
    assert lf.aufrufe == []


def test_falscher_aufruf_ist_fehler() -> None:
    lf = Laeufer({})
    assert w.main(["--container", "a;b", "--erlaubt", _PFAD["erlaubt"]], laeufer=lf, melder=Melder(), env={}) == 2
    assert lf.aufrufe == []
