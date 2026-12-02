"""Tests fuer custom_laufzeit: Abbild und Container auf der VM - ssh, docker und Netz sind nachgemacht."""

from __future__ import annotations

import io
import subprocess
import tarfile
from pathlib import Path

import pytest

from spaces.coding import custom_laufzeit


def _ok(code: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=code, stdout=stdout, stderr=stderr)


def _projekt(tmp_path: Path) -> Path:
    ziel = tmp_path / "projekt"
    (ziel / "src").mkdir(parents=True)
    (ziel / "public").mkdir()
    (ziel / "src" / "server.js").write_text("// server\n", encoding="utf-8")
    (ziel / "public" / "index.html").write_text("<p>hallo</p>\n", encoding="utf-8")
    (ziel / "package.json").write_text("{}\n", encoding="utf-8")
    (ziel / "space.vertrag.json").write_text("{}\n", encoding="utf-8")
    return ziel


@pytest.fixture
def vm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODING_VORSCHAU_VM", "beispiel-vm")


def test_befehl_anlegen_ist_gehaertet_und_bindet_nur_an_die_genannte_adresse(vm) -> None:
    argv = custom_laufzeit.befehl_anlegen("notizen", "v1", "100.64.0.1", 6201)
    assert argv[:7] == ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "--", "beispiel-vm"]
    assert len(argv) == 8
    text = argv[-1]
    for teil in ("--memory 256m", "--memory-swap 256m", "--cap-drop ALL", "--security-opt no-new-privileges",
                 "--read-only", "--tmpfs /tmp", "--network custom-platz-6201", "-p 100.64.0.1:6201:3100",
                 "--pids-limit 200", "--log-opt max-size=10m", "--log-opt max-file=3",
                 "-v custom-notizen-daten:/data", "--env-file /home/debian/custom-spaces/notizen.env",
                 "--restart unless-stopped", "custom-space/notizen:v1"):
        assert teil in text
    assert "0.0.0.0" not in text and "--privileged" not in text and " -e " not in text
    assert "bridge" not in text      # nie das Standardnetz von Docker: jeder Platz hat sein eigenes Netz
    assert "--network custom-platz-6203" in custom_laufzeit.befehl_anlegen("notizen", "v1", "100.64.0.1", 6203)[-1]


@pytest.mark.parametrize("kennung,marke,adresse,port", [
    ("notizen; rm -rf /", "v1", "100.64.0.1", 6201), ("notizen", "v1; id", "100.64.0.1", 6201),
    ("notizen", "v1", "100.64.0.1 -p 0.0.0.0:22:22", 6201), ("notizen", "v1", "100.64.0.1", 22),
    ("Notizen", "v1", "100.64.0.1", 6201), ("notizen", "latest", "100.64.0.1", 6201)])
def test_keine_einschleusung_ueber_die_werte(vm, kennung, marke, adresse, port) -> None:
    with pytest.raises(custom_laufzeit.LaufzeitFehler):
        custom_laufzeit.befehl_anlegen(kennung, marke, adresse, port)


def test_zeilenumbruch_am_ende_wird_abgelehnt(vm) -> None:
    for kennung, marke in (("notizen\n", "v1"), ("notizen", "v1\n")):
        with pytest.raises(custom_laufzeit.LaufzeitFehler):
            custom_laufzeit.befehl_anlegen(kennung, marke, "100.64.0.1", 6201)
    with pytest.raises(custom_laufzeit.LaufzeitFehler):
        custom_laufzeit.befehl_weg("notizen\n")


def test_muster_und_plaetze_kommen_von_einer_stelle() -> None:
    from spaces.coding import custom_ablage, space_form
    assert custom_laufzeit.PORTS is custom_ablage.PORTS
    assert custom_laufzeit.KENNUNG_STRENG is space_form.KENNUNG_STRENG
    assert custom_laufzeit.MARKE_STRENG is space_form.MARKE_STRENG


def test_jede_befehlsfunktion_prueft_selbst(vm) -> None:
    for fn in (custom_laufzeit.befehl_starten, custom_laufzeit.befehl_weg):
        with pytest.raises(custom_laufzeit.LaufzeitFehler):
            fn("x; id")
    with pytest.raises(custom_laufzeit.LaufzeitFehler):
        custom_laufzeit.befehl_netz("x; id", 6201)
    with pytest.raises(custom_laufzeit.LaufzeitFehler):
        custom_laufzeit.befehl_netz("notizen", 22)
    with pytest.raises(custom_laufzeit.LaufzeitFehler):
        custom_laufzeit.befehl_bauen("notizen", "v1 && id")
    with pytest.raises(custom_laufzeit.LaufzeitFehler):
        custom_laufzeit.befehl_db("loeschen", "notizen")
    with pytest.raises(custom_laufzeit.LaufzeitFehler):
        custom_laufzeit.befehl_db("anlegen", "notizen $(id)")


def test_feste_befehle(vm) -> None:
    # Je Platz ein eigenes internes Netz zur Datenbank: ueber ein gemeinsames saehen die Spaces einander.
    assert custom_laufzeit.befehl_netz("notizen", 6202)[-1] == "docker network connect custom-db-6202 custom-notizen"
    assert "custom-spaces " not in custom_laufzeit.befehl_netz("notizen", 6201)[-1]
    assert custom_laufzeit.befehl_starten("notizen")[-1] == "docker start custom-notizen"
    assert custom_laufzeit.befehl_weg("notizen")[-1] == "docker rm -f custom-notizen"
    assert custom_laufzeit.befehl_db("anlegen", "notizen")[-1] == "/home/debian/custom-spaces/bin/space-db anlegen notizen"
    assert custom_laufzeit.befehl_bauen("notizen", "v2")[-1] == (
        "DOCKER_BUILDKIT=0 docker build --memory 2g --memory-swap 2g -t custom-space/notizen:v2 -")
    assert (custom_laufzeit.abbild("notizen", "v2"), custom_laufzeit.container("notizen"),
            custom_laufzeit.volume("notizen")) == ("custom-space/notizen:v2", "custom-notizen", "custom-notizen-daten")


def test_ohne_vm_wirft_jede_funktion_denselben_satz(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("CODING_VORSCHAU_VM", raising=False)
    satz = "Die VM ist nicht eingestellt (CODING_VORSCHAU_VM)."
    for aufruf in (lambda: custom_laufzeit.befehl_weg("notizen"),
                   lambda: custom_laufzeit.befehl_anlegen("notizen", "v1", "100.64.0.1", 6201),
                   lambda: custom_laufzeit.starten("notizen", "v1", "100.64.0.1", 6201, ausfuehren=lambda a, **k: _ok()),
                   lambda: custom_laufzeit.entfernen("notizen", ausfuehren=lambda a, **k: _ok())):
        with pytest.raises(custom_laufzeit.LaufzeitFehler) as fehler:
            aufruf()
        assert str(fehler.value) == satz


def test_paket_enthaelt_dockerfile_und_nur_die_projektdateien(tmp_path) -> None:
    ziel = _projekt(tmp_path); (ziel / "node_modules").mkdir(); (ziel / "node_modules" / "x.js").write_text("x", encoding="utf-8")
    namen = sorted(tarfile.open(fileobj=io.BytesIO(custom_laufzeit.paket(ziel))).getnames())
    assert namen == ["Dockerfile", "package.json", "public/index.html", "space.vertrag.json", "src/server.js"]
    assert custom_laufzeit.paket(ziel) == custom_laufzeit.paket(ziel)               # gleiche Inhalte, gleiches Paket


def test_paket_hat_feste_metadaten_und_eigenes_dockerfile_gewinnt_nicht(tmp_path) -> None:
    ziel = _projekt(tmp_path); (ziel / "Dockerfile").write_text("FROM evil\n", encoding="utf-8")
    tar = tarfile.open(fileobj=io.BytesIO(custom_laufzeit.paket(ziel)))
    for info in tar.getmembers():
        assert (info.mode, info.uid, info.gid, info.mtime) == (0o644, 0, 0, 0)
    assert tar.getnames().count("Dockerfile") == 1
    assert tar.extractfile("Dockerfile").read().decode("utf-8") == custom_laufzeit.DOCKERFILE


def test_starten_in_fester_reihenfolge_und_bricht_beim_ersten_fehler_ab(vm) -> None:
    gesehen = []
    def ausfuehren(argv, **k):
        gesehen.append(argv[-1].split()[0:3]); return _ok(code=1 if "create" in argv[-1] else 0, stderr="kein Platz")
    with pytest.raises(custom_laufzeit.LaufzeitFehler, match="kein Platz"):
        custom_laufzeit.starten("notizen", "v1", "100.64.0.1", 6201, ausfuehren=ausfuehren)
    assert [g[0:2] for g in gesehen][-1] == ["docker", "create"] and not any(g[1] == "start" for g in gesehen)
    assert gesehen[0][0].endswith("space-db") and gesehen[1][0:2] == ["docker", "rm"]


def test_starten_ignoriert_fehler_beim_alten_container_und_laeuft_durch(vm) -> None:
    gesehen = []
    def ausfuehren(argv, **k):
        gesehen.append(argv[-1]); return _ok(code=1 if " rm " in argv[-1] else 0, stderr="No such container")
    custom_laufzeit.starten("notizen", "v1", "100.64.0.1", 6201, ausfuehren=ausfuehren)
    assert [g.split()[1] for g in gesehen] == ["anlegen", "rm", "create", "network", "start"]


def test_fehlertext_ist_letzte_zeile_und_gekuerzt(vm) -> None:
    lang = "erste\n" + "x" * 500 + "\n"
    with pytest.raises(custom_laufzeit.LaufzeitFehler) as fehler:
        custom_laufzeit.starten("notizen", "v1", "100.64.0.1", 6201, ausfuehren=lambda a, **k: _ok(code=1 if "create" in a[-1] else 0, stderr=lang))
    assert "erste" not in str(fehler.value) and "x" * 300 in str(fehler.value) and "x" * 301 not in str(fehler.value)


def test_bauen_schickt_das_paket_ueber_die_standardeingabe(vm, tmp_path) -> None:
    gesehen = {}
    def ausfuehren(argv, **k):
        gesehen.update(argv=argv, eingabe=k.get("input"), zeit=k.get("timeout")); return _ok()
    custom_laufzeit.bauen(_projekt(tmp_path), "notizen", "v1", ausfuehren=ausfuehren)
    assert gesehen["argv"][-1].endswith("-t custom-space/notizen:v1 -") and gesehen["eingabe"][:5] != b""
    assert "DOCKER_BUILDKIT=0" in gesehen["argv"][-1] and "--memory 2g" in gesehen["argv"][-1]
    assert gesehen["zeit"] == 600


def test_bauen_meldet_fehler_der_vm(vm, tmp_path) -> None:
    with pytest.raises(custom_laufzeit.LaufzeitFehler, match="Platte voll"):
        custom_laufzeit.bauen(_projekt(tmp_path), "notizen", "v1", ausfuehren=lambda a, **k: _ok(code=1, stderr="Platte voll"))


def test_entfernen_laesst_volume_und_abbild(vm) -> None:
    gesehen = []
    custom_laufzeit.entfernen("notizen", ausfuehren=lambda argv, **k: gesehen.append(argv[-1]) or _ok())
    assert gesehen == ["docker rm -f custom-notizen", "/home/debian/custom-spaces/bin/space-db sperren notizen"]


def test_entfernen_toleriert_fehlenden_container_aber_nicht_fehlerhaftes_sperren(vm) -> None:
    def ausfuehren(argv, **k):
        return _ok(code=1, stderr="No such container") if " rm " in argv[-1] else _ok()
    custom_laufzeit.entfernen("notizen", ausfuehren=ausfuehren)
    with pytest.raises(custom_laufzeit.LaufzeitFehler, match="Rolle"):
        custom_laufzeit.entfernen("notizen", ausfuehren=lambda argv, **k: _ok(code=1, stderr="Rolle fehlt") if "space-db" in argv[-1] else _ok())


def test_antwortet_wartet_und_gibt_einen_grund(monkeypatch) -> None:
    antworten = iter([0, 0, 200])
    assert custom_laufzeit.antwortet("100.64.0.1", 6201, abrufen=lambda url: next(antworten), schlafen=lambda s: None) is None
    grund = custom_laufzeit.antwortet("100.64.0.1", 6201, zeitgrenze_s=0, abrufen=lambda url: 503, schlafen=lambda s: None)
    assert grund and "/health" in grund and "503" in grund


def test_antwortet_ruft_die_geprueften_werte_ab_und_versucht_einmal_bei_null() -> None:
    urls, pausen = [], []
    custom_laufzeit.antwortet("100.64.0.1", 6201, zeitgrenze_s=0, abrufen=lambda u: urls.append(u) or 0, schlafen=pausen.append)
    assert urls == ["http://100.64.0.1:6201/health"] and pausen == []
    with pytest.raises(custom_laufzeit.LaufzeitFehler):
        custom_laufzeit.antwortet("100.64.0.1 evil", 6201, abrufen=lambda u: 200, schlafen=lambda s: None)
    with pytest.raises(custom_laufzeit.LaufzeitFehler):
        custom_laufzeit.antwortet("100.64.0.1", 80, abrufen=lambda u: 200, schlafen=lambda s: None)


def test_anlegen_ist_wortgleich_der_text_aus_dem_brief(vm) -> None:
    assert custom_laufzeit.befehl_anlegen("notizen", "v1", "100.64.0.1", 6201)[-1] == (
        "docker create --name custom-notizen --restart unless-stopped --memory 256m --memory-swap 256m --cpus 0.5 "
        "--pids-limit 200 --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp "
        "--log-opt max-size=10m --log-opt max-file=3 --network custom-platz-6201 "
        "-p 100.64.0.1:6201:3100 -v custom-notizen-daten:/data --env-file /home/debian/custom-spaces/notizen.env "
        "--label vibemind.custom=notizen --label vibemind.marke=v1 custom-space/notizen:v1")


def test_entfernen_bricht_bei_anderem_rm_fehler_ab_und_sperrt_nicht(vm) -> None:
    for code, text in ((1, "Platte kaputt"), (255, "ssh: connect refused")):
        gesehen = []
        def ausfuehren(argv, **k):
            gesehen.append(argv[-1]); return _ok(code=code, stderr=text)
        with pytest.raises(custom_laufzeit.LaufzeitFehler, match=text.split(":")[0]):
            custom_laufzeit.entfernen("notizen", ausfuehren=ausfuehren)
        assert gesehen == ["docker rm -f custom-notizen"]


def test_starten_bricht_bei_anderem_rm_fehler_ab(vm) -> None:
    gesehen = []
    def ausfuehren(argv, **k):
        gesehen.append(argv[-1]); return _ok(code=1 if " rm " in argv[-1] else 0, stderr="Daemon antwortet nicht")
    with pytest.raises(custom_laufzeit.LaufzeitFehler, match="Daemon antwortet nicht"):
        custom_laufzeit.starten("notizen", "v1", "100.64.0.1", 6201, ausfuehren=ausfuehren)
    assert [g.split()[1] for g in gesehen] == ["anlegen", "rm"]


def test_paket_laesst_dockerignore_des_projekts_weg(tmp_path) -> None:
    ziel = _projekt(tmp_path); (ziel / ".dockerignore").write_text("*\n", encoding="utf-8")
    assert ".dockerignore" not in tarfile.open(fileobj=io.BytesIO(custom_laufzeit.paket(ziel))).getnames()


def test_paketfehler_wird_ein_satz(vm, tmp_path, monkeypatch) -> None:
    ziel = _projekt(tmp_path)
    def kaputt(self):
        raise PermissionError("verboten")
    monkeypatch.setattr(Path, "read_bytes", kaputt)
    with pytest.raises(custom_laufzeit.LaufzeitFehler, match="Paket"):
        custom_laufzeit.paket(ziel)
    with pytest.raises(custom_laufzeit.LaufzeitFehler, match="Paket"):
        custom_laufzeit.bauen(ziel, "notizen", "v1", ausfuehren=lambda a, **k: _ok())


def test_db_fehler_traegt_keine_ausgabe_des_skripts(vm) -> None:
    geheim = "ALTER ROLE x PASSWORD 'geheim-123'"
    with pytest.raises(custom_laufzeit.LaufzeitFehler) as f:
        custom_laufzeit.starten("notizen", "v1", "100.64.0.1", 6201, ausfuehren=lambda a, **k: _ok(code=3, stderr=geheim))
    assert str(f.value) == "Die Datenbank des Space ließ sich nicht anlegen (Code 3)." and "geheim" not in str(f.value)
    def ausfuehren(argv, **k):
        return _ok(code=4, stderr=geheim) if "space-db" in argv[-1] else _ok()
    with pytest.raises(custom_laufzeit.LaufzeitFehler) as f:
        custom_laufzeit.entfernen("notizen", ausfuehren=ausfuehren)
    assert str(f.value) == "Die Datenbank-Rolle des Space ließ sich nicht sperren (Code 4)." and "geheim" not in str(f.value)


@pytest.mark.parametrize("kennung", ["notizen_", "meine__notizen", "abc__", "a_b__c"])
def test_kennung_die_kein_abbildname_ist_wird_frueh_abgelehnt(vm, kennung) -> None:
    with pytest.raises(custom_laufzeit.LaufzeitFehler, match="Unterstrich"):
        custom_laufzeit.befehl_anlegen(kennung, "v1", "100.64.0.1", 6201)
    with pytest.raises(custom_laufzeit.LaufzeitFehler, match="Unterstrich"):
        custom_laufzeit.abbild(kennung, "v1")
    with pytest.raises(custom_laufzeit.LaufzeitFehler, match="Unterstrich"):
        custom_laufzeit.befehl_weg(kennung)
    assert custom_laufzeit.abbild("meine_notizen", "v1") == "custom-space/meine_notizen:v1"
