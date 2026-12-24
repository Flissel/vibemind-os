"""Fester Satz "Öffne <Programm>" / "Hol <Programm> nach vorn" (core/desktop_app.py).

Ohne Netz und ohne Bildschirm: Satz, Weg in der Tabelle der festen Saetze, Antworten. Der Weg
ueber den echten Executor und den Werkzeug-Dienst steht in tests/test_desktop_schleife.py.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import desktop_app as d  # noqa: E402
from core import verstehen as v  # noqa: E402

WURZEL = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("satz,erwartet", [
    ("Öffne den Editor", ("editor", "oeffnen")),
    ("öffne notepad", ("editor", "oeffnen")),
    ("Bitte starte Chrome!", ("chrome", "oeffnen")),
    ("Starte Google Chrome", ("chrome", "oeffnen")),
    ("Öffne den Datei-Explorer", ("explorer", "oeffnen")),
    ("Öffne den Explorer auf dem Desktop", ("explorer", "oeffnen")),
    ("Mach den Editor auf", ("editor", "oeffnen")),
    ("Hol den Editor nach vorn", ("editor", "vorholen")),
    ("Hole das Chrome-Fenster nach vorne", ("chrome", "vorholen")),
    ("Bring den Explorer in den Vordergrund", ("explorer", "vorholen")),
    ("Wechsle zu Chrome", ("chrome", "vorholen")),
    ("Hol mir den Editor nach vorn bitte.", ("editor", "vorholen")),
    ("Öffne Word", ("word", "oeffnen")),
    ("Starte Microsoft Excel", ("excel", "oeffnen")),
    ("Hol PowerPoint nach vorn", ("powerpoint", "vorholen")),
])
def test_saetze_ergeben_nur_feste_schluessel(satz, erwartet):
    assert d.auftrag_aus_satz(satz) == erwartet


@pytest.mark.parametrize("satz", [
    "Öffne den Taschenrechner", "Öffne cmd", "Starte powershell", "Öffne C:/Windows/notepad.exe",
    "Öffne den Editor mit geheim.txt", "Öffne den Editor und tippe Hallo", "Starte Chrome --incognito",
    "Öffne die Datei", "Hol den Editor", "Öffne den Video-Editor", "Was ist ein Editor?", "", None, 5,
])
def test_alles_andere_hat_keinen_festen_weg(satz):
    assert d.auftrag_aus_satz(satz) is None


@pytest.mark.parametrize("satz, erwartet", [
    ("Öffne Word.", ("word", True)),
    ("Kannst du bitte Word öffnen?", ("word", True)),
    ("Kannst du bitte das Wort öffnen?", ("word", True)),       # so kam es am 23.12.2026 an
    ("Open the word.", ("word", True)),                         # ebenso
    ("Öffne Wörter!", ("word", True)),                          # so versteht das Modell „Öffne Word“
    ("Word starten", ("word", True)),
    ("Mach mal bitte Excel auf", ("excel", True)),
    ("Can you please open PowerPoint?", ("powerpoint", True)),
    ("Okay, öffne mal schnell Word", ("word", True)),
    ("Bitte, öffne Word.", ("word", True)),
    ("Öffne Word, bitte.", ("word", True)),
    ("Öffne das Programm Excel für mich, bitte.", ("excel", True)),
    ("Ich möchte Word öffnen", ("word", True)),
    ("Können Sie Word öffnen?", ("word", True)),
    ("Could you open up Word, please?", ("word", True)),
    ("Öffne Word, schreib Hallo", ("word", False)), ("Öffne Word, gib Hallo ein", ("word", False)),
    ("Open Word, enter hello", ("word", False)),
    ("Öffne Word und schreibe das geht so nicht", ("word", False)), ("Öffne Word und schreibe nicht", ("word", False)),
    ("Kannst du für mich Word öffnen?", ("word", True)),
    ("Bitte öffne Excel und lege eine neue Tabelle an.", ("excel", False)),
    ("Öffne den Editor und schreibe Hallo Welt", ("editor", False)),
    ("Öffne Word, dann schreib Hallo", ("word", False)),
    ("Open the editor and type hello", ("editor", False)),
])
def test_ein_auftrag_der_mit_dem_oeffnen_beginnt(satz, erwartet):
    assert d.oeffnen_aus_auftrag(satz) == erwartet


@pytest.mark.parametrize("satz", [
    "Öffne nicht Word", "Bitte öffne Word nicht", "Öffne Word und Excel nicht", "Öffne Word und Excel bitte nicht",
    "Öffne Word, Excel und PowerPoint nicht", "Öffne Word, nein, öffne Excel", "Öffne Word, aber erst morgen", "Ich möchte Word nicht öffnen",
    "Schreibe Hallo und öffne Word", "Öffne die Datei Word", "Öffne Word-Vorlagen", "Öffne Chrome --incognito", "Schreib Hallo in Word",
    "Öffne C:/Windows/notepad.exe", "Öffne den Editor mit geheim.txt", "Das Wort öffnen heißt auf Englisch open",
    "Kannst du sagen, ob Word offen ist?", "Schließe Word", "Öffne cmd", "", None, 5,
])
def test_alles_andere_oeffnet_nichts(satz):
    assert d.oeffnen_aus_auftrag(satz) is None


def test_ausdrueckliche_felder_nur_mit_festen_werten():
    assert d.auftrag({"programm": "Notepad", "modus": "vorholen"}) == ("editor", "vorholen")
    assert d.auftrag({"programm": "cmd", "modus": "oeffnen"}) is None
    assert d.auftrag({"programm": "editor", "modus": "schliessen"}) is None
    assert d.auftrag("", "Öffne Chrome") == ("chrome", "oeffnen")
    assert d.app({"programm": "cmd", "modus": "oeffnen"}) == {"success": False, "error": "auftrag_unklar"}


@pytest.mark.parametrize("satz,space,erwartet", [
    ("Öffne den Editor", "desktop", "desktop_app"),
    ("Öffne den Editor", None, "desktop_app"),
    ("Hol Chrome nach vorn", "desktop", "desktop_app"),
    # Ohne Desktop im Satz nicht in fremden Reitern: im Video Studio kann "Editor" etwas anderes sein.
    ("Öffne den Editor", "video", None),
    ("Öffne Chrome", "ideas", None),
    # Nennt der Satz den Desktop, gilt er ueberall.
    ("Öffne den Editor auf dem Desktop", "video", "desktop_app"),
    ("Öffne Chrome auf dem Desktop", "ideas", "desktop_app"),
    # Vorher ging "Öffne Chrome" an die Desktop-Schleife (desktop_skill, Modell); jetzt fest.
    ("Öffne Chrome", "desktop", "desktop_app"),
])
def test_weg_in_der_tabelle_der_festen_saetze(satz, space, erwartet):
    gefunden = v.feste_lesefrage(satz, space)
    assert (gefunden or {}).get("capability") == erwartet


def test_antworten_fehler_und_protokoll():
    ok = {"success": True, "programm": "editor", "modus": "oeffnen", "getan": "gestartet", "fenster_da": True,
          "task_id": "dt-20261124-180000-abcdef"}
    assert v.FESTE_ANTWORTEN["desktop_app"](ok) == "Ich habe den Editor geöffnet."
    assert d.antwort({**ok, "getan": "vorgeholt", "programm": "chrome"}) == "Ich habe Chrome nach vorn geholt."
    assert d.antwort({**ok, "fenster_da": False}) == "Ich habe den Editor gestartet, aber noch kein Fenster gesehen."
    assert d.antwort({**ok, "getan": "trocken"}).startswith("Gebucht, aber nicht ausgeführt")
    assert d.antwort({"result": ok}) == "Ich habe den Editor geöffnet."
    assert d.antwort({"success": False, "error": "nicht_offen"}) is None
    nicht_offen = {"success": False, "error": "nicht_offen", "programm": "explorer", "modus": "vorholen"}
    assert d.fehlersatz(nicht_offen).startswith("Der Explorer ist nicht offen")
    assert d.fehlersatz({"success": False, "error": "not_aus", "programm": "editor"}).startswith(
        "Die Desktop-Steuerung ist angehalten")
    assert d.fehlersatz({}, "connection refused") == "Das kann ich gerade nicht: der Werkzeug-Dienst des Desktop antwortet nicht."
    assert d.fehlersatz({"success": False, "error": "irgendwas"}) == d.ALLGEMEIN
    assert d.protokoll(ok) == "desktop_app editor/oeffnen: gestartet (Aufgabe dt-20261124-180000-abcdef)."
    from core.feste_lesesaetze import fehlersaetze, protokolle
    assert "desktop_app" in fehlersaetze() and "desktop_app" in protokolle()


def test_faehigkeit_wirkklasse_und_verzeichnis():
    faehigkeiten = yaml.safe_load((WURZEL / "data" / "capabilities.yaml").read_text(encoding="utf-8"))
    eintrag = next(c for c in faehigkeiten if c["capability"] == "desktop_app")
    assert eintrag["execution_target"] == "direct:core.desktop_app:app" and eintrag["space"] == "desktop"
    wirkung = yaml.safe_load((WURZEL / "data" / "capability_effects.yaml").read_text(encoding="utf-8"))
    assert wirkung["effects"]["desktop_app"] == "external"
    from core.capability_targets import find_registered_mcp_authority
    raum = find_registered_mcp_authority("brain-desktop", "spaces-desktop", "desktop_app")
    assert raum is not None and raum.event_id == "desktop.app"


# ── Nach dem Start: liegt das Fenster vorn? (am Geraet gesehen, 01.12.2026) ──────────────────────


def test_gestartet_aber_nicht_vorn_wird_gesagt():
    basis = {"success": True, "programm": "editor", "modus": "oeffnen", "getan": "gestartet", "fenster_da": True}
    assert d.antwort({**basis, "vorn": False}) == (
        "Ich habe den Editor gestartet, aber das Fenster liegt nicht vorn. „Hol den Editor nach vorn“ holt es.")
    assert d.antwort({**basis, "vorn": True}) == "Ich habe den Editor geöffnet."
    assert d.antwort({**basis, "vorn": None}) == "Ich habe den Editor geöffnet."   # alter Werkzeug-Dienst
    assert d.antwort(basis) == "Ich habe den Editor geöffnet."


# ── Beleg fuer den Werkzeug-Dienst (nur getippte Saetze bedienen den Rechner) ────────────────────

_TESTSCHLUESSEL = "erfundener-testschluessel-mit-mehr-als-32-zeichen"


def _server_laden():
    import importlib.util
    from pathlib import Path
    wurzel = Path(__file__).resolve().parents[3]
    spec = importlib.util.spec_from_file_location("spaces_desktop_mcp_server_beleg", wurzel / "spaces/desktop/mcp_server.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def test_ohne_schalter_oder_ohne_schluessel_gibt_es_keinen_beleg():
    assert d.beleg_fuer("editor", "oeffnen", umgebung={}) is None
    assert d.beleg_fuer("editor", "oeffnen", umgebung={"VIBEMIND_EINGABE_SCHLUESSEL": _TESTSCHLUESSEL}) is None
    assert d.beleg_fuer("editor", "oeffnen", umgebung={"VIBEMIND_DESKTOP_NUR_GETIPPT": "1"}) is None
    assert d.beleg_fuer("editor", "oeffnen", umgebung={"VIBEMIND_DESKTOP_NUR_GETIPPT": "1",
                                                       "VIBEMIND_EINGABE_SCHLUESSEL": "zu-kurz"}) is None


def test_der_beleg_des_gehirns_gilt_im_werkzeug_dienst_und_nur_fuer_diesen_start(tmp_path):
    """Beide Seiten rechnen getrennt: Das Zeichen aus dem Gehirn muss der Werkzeug-Dienst annehmen."""
    server = _server_laden()
    umgebung = {"VIBEMIND_DESKTOP_NUR_GETIPPT": "1", "VIBEMIND_EINGABE_SCHLUESSEL": _TESTSCHLUESSEL,
                "VIBEMIND_DESKTOP_AUFGABEN_DIR": str(tmp_path)}
    assert d.BELEG_ZWECK == server.BELEG_ZWECK
    assert d.beleg_satz("editor", "oeffnen") == server.beleg_satz("editor", "oeffnen")
    zeichen = d.beleg_fuer("editor", "oeffnen", umgebung=umgebung, jetzt_ts=1_800_000_000)
    assert isinstance(zeichen, str) and zeichen.startswith("1800000000.") and _TESTSCHLUESSEL not in zeichen
    assert server.beleg_gueltig("chrome", "oeffnen", zeichen, umgebung, jetzt=1_800_000_010) is False
    assert server.beleg_gueltig("editor", "vorholen", zeichen, umgebung, jetzt=1_800_000_010) is False
    assert server.beleg_gueltig("editor", "oeffnen", zeichen, umgebung, jetzt=1_800_000_010) is True
    assert server.beleg_gueltig("editor", "oeffnen", zeichen, umgebung, jetzt=1_800_000_011) is False   # nur einmal
    spaet = d.beleg_fuer("editor", "oeffnen", umgebung=umgebung, jetzt_ts=1_800_000_000 + 1)
    assert server.beleg_gueltig("editor", "oeffnen", spaet, umgebung, jetzt=1_800_000_000 + 62) is False  # zu alt


def test_ein_zeichen_der_app_ueber_den_wortlaut_des_belegs_gilt_nicht(tmp_path):
    """Schluessel-Trennung: Die App zeichnet getippte Saetze mit dem Schluessel selbst, der Beleg mit einem abgeleiteten."""
    from core.desktop_tagesrest import eingabe_zeichen
    server = _server_laden()
    umgebung = {"VIBEMIND_DESKTOP_NUR_GETIPPT": "1", "VIBEMIND_EINGABE_SCHLUESSEL": _TESTSCHLUESSEL,
                "VIBEMIND_DESKTOP_AUFGABEN_DIR": str(tmp_path)}
    zeit = 1_800_000_000
    app_zeichen = eingabe_zeichen(_TESTSCHLUESSEL, d.beleg_satz("editor", "oeffnen"), zeit)
    beleg = d.beleg_fuer("editor", "oeffnen", umgebung=umgebung, jetzt_ts=zeit)
    assert app_zeichen != beleg
    assert server.beleg_gueltig("editor", "oeffnen", app_zeichen, umgebung, jetzt=zeit + 1) is False
    assert server.beleg_gueltig("editor", "oeffnen", beleg, umgebung, jetzt=zeit + 1) is True
    # und umgekehrt: Der Beleg ist kein Zeichen fuer einen getippten Satz
    from core.desktop_tagesrest import herkunft_pruefen
    getippt = {"eingabe": "getippt"}
    satz = d.beleg_satz("editor", "oeffnen")
    assert herkunft_pruefen(getippt, satz, beleg, plan_vom_aufrufer=False, umgebung=umgebung, jetzt_ts=zeit + 1) is None
    assert herkunft_pruefen(getippt, satz, app_zeichen, plan_vom_aufrufer=False, umgebung=umgebung,
                            jetzt_ts=zeit + 1) == "getippt"   # Gegenprobe: das App-Zeichen ist echt


def test_der_feste_aufruf_traegt_den_beleg_nur_mit_schalter(monkeypatch, tmp_path):
    monkeypatch.setenv("VIBEMIND_DESKTOP_AUFGABEN_DIR", str(tmp_path))
    from types import SimpleNamespace
    aufrufe = []

    def fester_aufruf(werkzeug, argumente, kontext):
        aufrufe.append(dict(argumente))
        return {"ok": True, "getan": "gestartet", "trocken": False, "fenster_da": True, "vorn": True, "task_id": "dt-test"}

    monkeypatch.setattr(d, "fester_aufruf", fester_aufruf)
    monkeypatch.setattr(d, "kontext", lambda: SimpleNamespace(plan_id="plan-test"))
    monkeypatch.setenv("VIBEMIND_EINGABE_SCHLUESSEL", _TESTSCHLUESSEL)
    monkeypatch.delenv("VIBEMIND_EINGABE_SCHLUESSEL_FILE", raising=False)
    monkeypatch.delenv("VIBEMIND_DESKTOP_NUR_GETIPPT", raising=False)
    assert d.app("Öffne den Editor")["success"] is True
    assert aufrufe[-1] == {"programm": "editor", "modus": "oeffnen"}
    monkeypatch.setenv("VIBEMIND_DESKTOP_NUR_GETIPPT", "1")
    assert d.app({"value": "Öffne den Editor", "_eingabe_herkunft": "getippt"})["success"] is True
    assert set(aufrufe[-1]) == {"programm", "modus", "beleg"}
    server = _server_laden()
    assert server.beleg_gueltig("editor", "oeffnen", aufrufe[-1]["beleg"], dict(__import__("os").environ)) is True
    # ohne Herkunft kommt es gar nicht zum Aufruf, also auch zu keinem Beleg
    davor = len(aufrufe)
    assert d.app("Öffne den Editor") == {"success": False, "error": "nur_getippt"} and len(aufrufe) == davor


def test_ablehnung_des_werkzeug_dienstes_hat_einen_satz():
    assert d.fehlerart("nur_getippt: der App-Start laeuft nur mit einem Beleg des Gehirns") == "nur_getippt"
    assert d.fehlerart("eingabe_ungueltig: unbekannte Angabe beleg") == "werkzeug_veraltet"
    satz = d.fehlersatz({"success": False, "error": "werkzeug_veraltet", "programm": "editor"})
    assert satz.startswith("Das kann ich gerade nicht: Der Werkzeug-Dienst des Desktop ist älter")


# ── Fenster darueber (am Geraet gesehen: ein Fenster lag "immer im Vordergrund" ueber dem Editor) ──


def test_liegt_ein_fenster_ueber_dem_programm_sagt_die_antwort_welches_programm():
    basis = {"success": True, "programm": "editor", "modus": "oeffnen", "getan": "gestartet", "fenster_da": True, "vorn": True}
    satz = d.antwort({**basis, "verdeckt_von": "electron"})
    assert satz == ("Ich habe den Editor geöffnet. Darüber liegt aber ein Fenster von electron: Tasten gehen trotzdem "
                    "an das Programm darunter, du siehst es nur nicht, und Klicks landen im Fenster darüber.")
    vor = d.antwort({**basis, "getan": "vorgeholt", "modus": "vorholen", "verdeckt_von": "electron"})
    assert vor.startswith("Ich habe den Editor nach vorn geholt. Darüber liegt aber ein Fenster von electron")
    assert d.antwort({**basis, "verdeckt_von": None}) == "Ich habe den Editor geöffnet."
    # ein Titel statt eines Programmnamens kommt nie in die Antwort
    assert d.antwort({**basis, "verdeckt_von": "Geheimer Titel – Bank"}) == "Ich habe den Editor geöffnet."
    assert "einem anderen Programm" in d.antwort({**basis, "verdeckt_von": "einem anderen Programm"})


def test_der_feste_aufruf_reicht_nur_einen_programmnamen_durch(monkeypatch):
    from types import SimpleNamespace
    antworten = [{"ok": True, "getan": "gestartet", "fenster_da": True, "vorn": True, "verdeckt_von": "electron", "task_id": "dt-1"},
                 {"ok": True, "getan": "gestartet", "fenster_da": True, "vorn": True, "verdeckt_von": "Titel mit Leerzeichen", "task_id": "dt-2"}]
    monkeypatch.setattr(d, "fester_aufruf", lambda w, a, k: antworten.pop(0))
    monkeypatch.setattr(d, "kontext", lambda: SimpleNamespace(plan_id="plan-test"))
    monkeypatch.delenv("VIBEMIND_DESKTOP_NUR_GETIPPT", raising=False)
    assert d.app("Öffne den Editor")["verdeckt_von"] == "electron"
    assert d.app("Öffne den Editor")["verdeckt_von"] is None


@pytest.mark.parametrize("schalter, getan", [("1", "nichts"), ("", "trocken")])
def test_not_aus_kurz_vor_dem_start_nennt_die_antwort_beim_namen(monkeypatch, tmp_path, schalter, getan):
    """Der echte Werkzeug-Dienst: STOP kommt erst nach dem Buchen; das Programm wird nicht angefasst."""
    from types import SimpleNamespace
    monkeypatch.setenv("VIBEMIND_DESKTOP_AUFGABEN_DIR", str(tmp_path))
    monkeypatch.setenv("VIBEMIND_DESKTOP_AUSFUEHREN", schalter)
    monkeypatch.delenv("VIBEMIND_DESKTOP_NUR_GETIPPT", raising=False)
    server = _server_laden()
    gestartet, beginnen = [], server.aufgaben.schritt_beginnen

    def mit_stop(*a, **k):
        gebucht = beginnen(*a, **k)
        (tmp_path / "STOP").write_text("", encoding="utf-8")
        return gebucht

    monkeypatch.setattr(server.aufgaben, "schritt_beginnen", mit_stop)
    monkeypatch.setattr(server.app_start, "ausfuehren", lambda *a: gestartet.append(a))
    monkeypatch.setattr(d, "fester_aufruf", lambda werkzeug, argumente, kontext: server.call_tool(werkzeug, argumente))
    monkeypatch.setattr(d, "kontext", lambda: SimpleNamespace(plan_id="plan-test"))
    ergebnis = d.app("Öffne den Editor")
    assert gestartet == [] and (ergebnis["success"], ergebnis["error"], ergebnis["getan"]) == (False, "not_aus", getan)
    assert d.antwort(ergebnis) is None
    assert d.fehlersatz(ergebnis).startswith("Die Desktop-Steuerung ist angehalten (Not-Aus).")
