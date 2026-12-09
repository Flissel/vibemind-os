"""Neue Marke mit Unterlagen gleich beim Anlegen (Markenseite Stufe 3, Task 1): marke.marke_neu_mit_unterlagen
(keine Route) und daten.marke_neu_mit_unterlagen. Falsche DB und Ablage wie test_marke_unterlagen_api (Fixture umg,
dazu ihr Waechter gegen selbst schreibendes SQL). Nur erfundene Daten (Marke blumen, "Beispiel Blumenladen")."""
import json
import logging
import os

import pytest
from fastapi import HTTPException

from spaces.marketing.api import chat, marke, unterlagen_ablage
from spaces.marketing.api.pult import lit
from spaces.marketing.claw import einrichtung
from spaces.marketing.tests.test_marke_unterlagen_api import (  # noqa: F401 - umg ist die Fixture
    AUFTRAG, NEU, PDF, PDF_PLATTE, PK, PNG, PNG_PLATTE, U1, U2, _abgelehnt, _dateien, _db_fehler, _ordner, _zeile, umg)

NAME = "Beispiel Blumenladen"
WEB = "https://beispiel-blumen.example"
EINGERICHTET = {"id": "blumen", "name": NAME, "fortgesetzt": False}
START = f"{einrichtung.START_NACHRICHT} {NAME}"
LEER = {"abgelegt": [], "gegeben": 0, "abgelehnt": [], "uebergabe": None}
ARBEITET = "Der Assistent arbeitet gerade"


def _neu(unterlagen=(), name=NAME, webseite=WEB, von="Anna", key=PK):
    return marke.marke_neu_mit_unterlagen(name, webseite, list(unterlagen), von, x_pult_key=key)


def _eingerichtet(**mehr):
    return [{"e": {**EINGERICHTET, **mehr}}]


def _uid(i: int) -> str:
    return f"7777777{i}-7777-7777-7777-777777777777"


def _pdf(i: int) -> bytes:
    return PDF + f" Nummer {i}".encode()


def _gelesen(*eintraege):
    """Antwort der Lesung in _unterlagen_geben: (id, plattenname, art, anzeigename)."""
    return [{"id": i, "dateiname": d, "art": a, "anzeigename": n} for i, d, a, n in eintraege]


def _geben_sql(ids, nachricht):
    liste = ", ".join(f"'{i}'::uuid" for i in ids)
    return f"SELECT marketing.pult_unterlagen_geben('blumen', ARRAY[{liste}]::uuid[], {lit(nachricht)}) AS ergebnis"


# ─── ohne Unterlagen: genau wie heute ───────────────────────────────────


def test_ohne_unterlagen_wie_heute(umg):
    f, ablage, _ = umg
    f.antworten += [_eingerichtet(), [{"id": AUFTRAG}]]
    aus = _neu()
    assert aus == {"auftrag": AUFTRAG, "einrichtung": EINGERICHTET, "unterlagen": LEER}
    assert len(f.sql) == 2
    assert f.sql[0] == f"SELECT marketing.pult_mandant_einrichten({lit(NAME)}, 'Anna') AS e"
    assert f.sql[1] == (f"SELECT marketing.pult_marke_anlegen('blumen', {lit(START + ' Webseite: ' + WEB)}, "
                        f"{lit(json.dumps({'skill': 'marke-neu'}))}::jsonb) AS id")
    assert not any("pult_unterlagen_geben" in s for s in f.sql)
    assert _dateien(ablage) == []


def test_ohne_unterlagen_ohne_webseite(umg):
    f, _, _ = umg
    f.antworten += [_eingerichtet(), [{"id": AUFTRAG}]]
    assert _neu(webseite="")["auftrag"] == AUFTRAG
    assert f.sql[1].startswith(f"SELECT marketing.pult_marke_anlegen('blumen', {lit(START)}, ")


def test_ohne_unterlagen_assistent_arbeitet_kein_auftrag(umg):
    """Task 3, Teil A: auch ohne Unterlage sagt uebergabe "spaeter", dass die erste Runde nicht lief."""
    f, _, _ = umg
    f.antworten += [_eingerichtet(fortgesetzt=True)]
    f.fehler += [None, _db_fehler(ARBEITET)]
    aus = _neu()
    assert aus == {"auftrag": None, "einrichtung": {**EINGERICHTET, "fortgesetzt": True},
                   "unterlagen": {**LEER, "uebergabe": "spaeter"}}


@pytest.mark.parametrize("fehler", [RuntimeError("db weg"), _db_fehler("Etwas anderes ging schief")],
                         ids=["db_weg", "andere_ablehnung"])
def test_ohne_unterlagen_erste_runde_gestoert_meldet_die_einrichtung(umg, fehler):
    """Task 3, Teil A: steht die Einrichtung, wirft eine gestoerte erste Runde nie; die Antwort nennt die
    Einrichtung, auftrag None und uebergabe "fehler"."""
    f, ablage, _ = umg
    f.antworten += [_eingerichtet()]
    f.fehler += [None, fehler]
    aus = _neu()
    assert aus == {"auftrag": None, "einrichtung": EINGERICHTET, "unterlagen": {**LEER, "uebergabe": "fehler"}}
    assert len(f.sql) == 2 and "pult_marke_anlegen" in f.sql[1]
    assert _dateien(ablage) == []


@pytest.mark.parametrize("fehler, uebergabe", [(RuntimeError("db weg"), "fehler"), (_db_fehler(ARBEITET), "spaeter")],
                         ids=["fehler", "spaeter"])
def test_alle_abgelehnt_und_erste_runde_gestoert_behaelt_die_gruende(umg, fehler, uebergabe):
    f, _, _ = umg
    f.antworten += [_eingerichtet()]
    f.fehler += [None, fehler]
    aus = _neu([("C:\\ordner\\programm.exe", b"MZ erfunden")])
    assert aus == {"auftrag": None, "einrichtung": EINGERICHTET, "unterlagen": {
        "abgelegt": [], "gegeben": 0, "uebergabe": uebergabe,
        "abgelehnt": [{"name": "programm.exe", "grund": marke.UNTERLAGE_ABGELEHNT["art"]}]}}


def test_chat_weg_wirft_bei_gestoerter_erster_runde_wie_bisher(umg):
    """Der Chat-Weg (_marke_neu) bleibt, wie er ist: eine gestoerte erste Runde geht als 503 durch."""
    f, _, _ = umg
    f.antworten += [_eingerichtet()]
    f.fehler += [None, RuntimeError("db weg")]
    with pytest.raises(HTTPException) as e:
        marke._marke_neu(NAME, {}, {"von": "Anna"})
    assert e.value.status_code == 503


def test_ohne_unterlagen_stoerung_ohne_namen_im_protokoll(umg, caplog):
    f, _, _ = umg
    caplog.set_level(logging.DEBUG)
    f.antworten += [_eingerichtet()]
    f.fehler += [None, RuntimeError("db weg blumen")]
    _neu()
    eigene = [r for r in caplog.records if not r.name.startswith(("httpx", "httpcore"))]
    text = "\n".join(r.getMessage() for r in eigene)
    assert any("Neue Marke" in r.getMessage() for r in eigene)
    for verboten in ("blumen", "Blumenladen", "Anna", "beispiel"):
        assert verboten not in text, verboten


# ─── mit Unterlagen: ein Aufruf pult_unterlagen_geben ───────────────────


def test_zwei_unterlagen_eine_runde_mit_beiden(umg, monkeypatch):
    f, ablage, _ = umg
    geprueft = []
    echt = marke._nachricht_und_kontext
    monkeypatch.setattr(marke, "_nachricht_und_kontext", lambda p: geprueft.append(p) or echt(p))
    f.antworten += [_eingerichtet(),
                    NEU, _zeile(U1, "leitfaden.pdf", "pdf"),
                    NEU, _zeile(U2, "logo.png", "bild"),
                    _gelesen((U2, PNG_PLATTE, "bild", "logo.png"), (U1, PDF_PLATTE, "pdf", "leitfaden.pdf")),
                    [{"ergebnis": AUFTRAG}]]
    aus = _neu([("leitfaden.pdf", PDF), ("logo.png", PNG)], name="  Beispiel   Blumenladen ")
    assert aus == {"auftrag": AUFTRAG, "einrichtung": EINGERICHTET,
                   "unterlagen": {"abgelegt": [U1, U2], "gegeben": 2, "abgelehnt": [], "uebergabe": None}}
    # Reihenfolge: einrichten, zweimal ablegen (Lesung + Zeile) mit der Kennung der Datenbank, lesen, EIN geben
    assert f.sql[0] == f"SELECT marketing.pult_mandant_einrichten({lit(NAME)}, 'Anna') AS e"
    assert "id = 'blumen'" in f.sql[1] and "id = 'blumen'" in f.sql[3]
    assert f.sql[2].startswith(f"SELECT marketing.pult_unterlage_anlegen('blumen', '{PDF_PLATTE}', 'leitfaden.pdf'")
    assert f.sql[4].startswith(f"SELECT marketing.pult_unterlage_anlegen('blumen', '{PNG_PLATTE}', 'logo.png'")
    assert "WHERE mandant = 'blumen'" in f.sql[5]
    nachricht = START + " Webseite: " + WEB
    assert f.sql[6] == _geben_sql([U1, U2], nachricht)
    assert len(f.sql) == 7
    assert not any("pult_marke_anlegen" in s for s in f.sql)
    # die Startnachricht wurde vor dem Anlegen geprueft, dann mit den echten Anhaengen (wie die Datenbank sie baut)
    assert geprueft[-1] == {"nachricht": nachricht, "kontext": {"anhaenge": [
        {"art": "dokument", "name": PDF_PLATTE, "titel": "leitfaden.pdf"},
        {"art": "bild", "name": PNG_PLATTE, "titel": "logo.png"}]}}
    assert (_ordner(ablage) / PDF_PLATTE).read_bytes() == PDF
    assert (_ordner(ablage) / PNG_PLATTE).read_bytes() == PNG


def test_sieben_unterlagen_die_ersten_fuenf_in_die_runde(umg):
    f, ablage, _ = umg
    ids = [_uid(i) for i in range(7)]
    platten = [unterlagen_ablage.plattenname(_pdf(i), ".pdf") for i in range(7)]
    f.antworten += [_eingerichtet()]
    for i in range(7):
        f.antworten += [NEU, _zeile(ids[i], f"teil-{i}.pdf", "pdf")]
    f.antworten += [_gelesen(*[(ids[i], platten[i], "pdf", f"teil-{i}.pdf") for i in range(5)]),
                    [{"ergebnis": AUFTRAG}]]
    aus = _neu([(f"teil-{i}.pdf", _pdf(i)) for i in range(7)])
    assert aus["unterlagen"] == {"abgelegt": ids, "gegeben": chat.ANHAENGE_MAX, "abgelehnt": [], "uebergabe": None}
    assert chat.ANHAENGE_MAX == 5
    assert f.sql[-1] == _geben_sql(ids[:5], START + " Webseite: " + WEB)
    assert len(_dateien(ablage)) == 7


def test_gleiche_datei_zweimal_einmal_gegeben(umg):
    f, _, _ = umg
    f.antworten += [_eingerichtet(), NEU, _zeile(U1), [{"n": 1, "vorhanden": True}], _zeile(U1, neu=False),
                    _gelesen((U1, PDF_PLATTE, "pdf", "leitfaden.pdf")), [{"ergebnis": AUFTRAG}]]
    aus = _neu([("leitfaden.pdf", PDF), ("kopie.pdf", PDF)])
    assert aus["unterlagen"] == {"abgelegt": [U1], "gegeben": 1, "abgelehnt": [], "uebergabe": None}
    assert f.sql[-1] == _geben_sql([U1], START + " Webseite: " + WEB)


def test_alle_abgelehnt_erste_runde_wie_ohne(umg):
    f, ablage, _ = umg
    f.antworten += [_eingerichtet(), [{"id": AUFTRAG}]]
    aus = _neu([("C:\\ordner\\programm.exe", b"MZ erfunden"), ("leer.pdf", b"")])
    assert aus == {"auftrag": AUFTRAG, "einrichtung": EINGERICHTET, "unterlagen": {
        "abgelegt": [], "gegeben": 0, "uebergabe": None, "abgelehnt": [
            {"name": "programm.exe", "grund": marke.UNTERLAGE_ABGELEHNT["art"]},
            {"name": "leer.pdf", "grund": marke.UNTERLAGE_ABGELEHNT["leer"]}]}}
    assert len(f.sql) == 2 and "pult_marke_anlegen" in f.sql[1] and '"skill": "marke-neu"' in f.sql[1]
    assert _dateien(ablage) == []


def test_eine_abgelehnt_die_andere_gegeben(umg):
    f, _, _ = umg
    f.antworten += [_eingerichtet(), NEU, _zeile(U1),
                    _gelesen((U1, PDF_PLATTE, "pdf", "leitfaden.pdf")), [{"ergebnis": AUFTRAG}]]
    aus = _neu([("bild.pdf", PNG), ("leitfaden.pdf", PDF)])
    assert aus["auftrag"] == AUFTRAG
    assert aus["unterlagen"] == {"abgelegt": [U1], "gegeben": 1, "uebergabe": None, "abgelehnt": [
        {"name": "bild.pdf", "grund": marke.UNTERLAGE_ABGELEHNT["inhalt"]}]}


def test_ablehnung_der_datenbank_haelt_die_anderen_nicht_auf(umg):
    """Grenze je Marke (Lesung) und eine gestoerte Zeile: je ein Satz, die naechste Datei kommt trotzdem dran."""
    f, _, _ = umg
    voll = [{"n": unterlagen_ablage.JE_MARKE_MAX, "vorhanden": False}]
    # ein Fehler verbraucht keine vorbereitete Antwort (FalscheDB): Zeile und Nachlesen der zweiten scheitern
    f.antworten += [_eingerichtet(), voll, NEU, NEU, _zeile(U2, "logo.png", "bild"),
                    _gelesen((U2, PNG_PLATTE, "bild", "logo.png")), [{"ergebnis": AUFTRAG}]]
    f.fehler += [None, None, None, RuntimeError("db weg"), RuntimeError("db weg")]
    aus = _neu([("leitfaden.pdf", PDF), ("noch-einer.pdf", _pdf(1)), ("logo.png", PNG)])
    assert aus["unterlagen"]["abgelegt"] == [U2] and aus["unterlagen"]["gegeben"] == 1
    assert aus["unterlagen"]["abgelehnt"] == [{"name": "leitfaden.pdf", "grund": marke.UNTERLAGEN_GRENZE},
                                              {"name": "noch-einer.pdf", "grund": marke._NICHT_ERREICHBAR}]


def test_ohne_ablage_jede_datei_mit_satz(umg, monkeypatch):
    f, _, _ = umg
    monkeypatch.delenv("MARKETING_FIRMEN_ABLAGE")
    f.antworten += [_eingerichtet(), [{"id": AUFTRAG}]]
    aus = _neu([("leitfaden.pdf", PDF)])
    assert aus["auftrag"] == AUFTRAG
    assert aus["unterlagen"]["abgelehnt"] == [{"name": "leitfaden.pdf", "grund": marke.UNTERLAGEN_ABLAGE_FEHLT}]


# ─── Uebergabe gestoert: Einrichtung und Unterlagen bleiben ─────────────


def _mit_einer(f, fehler_beim_geben, **mehr):
    f.antworten += [_eingerichtet(**mehr), NEU, _zeile(U1), _gelesen((U1, PDF_PLATTE, "pdf", "leitfaden.pdf"))]
    f.fehler += [None, None, None, None, fehler_beim_geben]


def test_assistent_arbeitet_spaeter(umg):
    f, ablage, _ = umg
    _mit_einer(f, _db_fehler(ARBEITET), fortgesetzt=True)
    aus = _neu([("leitfaden.pdf", PDF)])
    assert aus == {"auftrag": None, "einrichtung": {**EINGERICHTET, "fortgesetzt": True},
                   "unterlagen": {"abgelegt": [U1], "gegeben": 0, "abgelehnt": [], "uebergabe": "spaeter"}}
    assert "pult_unterlagen_geben" in f.sql[-1] and not any("pult_marke_anlegen" in s for s in f.sql)
    assert (_ordner(ablage) / PDF_PLATTE).read_bytes() == PDF
    assert not any("DELETE" in s.upper() or "entfernen" in s for s in f.sql)


@pytest.mark.parametrize("fehler", [RuntimeError("db weg"), _db_fehler("Etwas anderes ging schief")],
                         ids=["db_weg", "andere_ablehnung"])
def test_andere_stoerung_beim_geben_fehler(umg, fehler):
    f, ablage, _ = umg
    _mit_einer(f, fehler)
    aus = _neu([("leitfaden.pdf", PDF)])
    assert aus["auftrag"] is None and aus["einrichtung"] == EINGERICHTET
    assert aus["unterlagen"] == {"abgelegt": [U1], "gegeben": 0, "abgelehnt": [], "uebergabe": "fehler"}
    assert (_ordner(ablage) / PDF_PLATTE).is_file()


def test_lesung_vor_dem_geben_gestoert_fehler(umg):
    f, _, _ = umg
    f.antworten += [_eingerichtet(), NEU, _zeile(U1)]
    f.fehler += [None, None, None, RuntimeError("db weg")]
    aus = _neu([("leitfaden.pdf", PDF)])
    assert aus["auftrag"] is None and aus["unterlagen"]["uebergabe"] == "fehler"
    assert not any("pult_unterlagen_geben" in s for s in f.sql)


@pytest.mark.parametrize("antwort", [[], [{"ergebnis": None}], [{"ergebnis": ""}]], ids=["keine", "null", "leer"])
def test_geben_ohne_auftrag_fehler(umg, antwort):
    f, _, _ = umg
    f.antworten += [_eingerichtet(), NEU, _zeile(U1), _gelesen((U1, PDF_PLATTE, "pdf", "leitfaden.pdf")), antwort]
    aus = _neu([("leitfaden.pdf", PDF)])
    assert aus["auftrag"] is None and aus["unterlagen"]["uebergabe"] == "fehler"


# ─── Ablehnungen vor dem Anlegen ────────────────────────────────────────


@pytest.mark.parametrize("name", ["", "   ", "a<b", "x" * 81])
def test_name_ungueltig_vor_dem_ablegen(umg, name):
    f, ablage, _ = umg
    f.fehler += [_db_fehler("Ungültiger Firmenname")]
    e = _abgelehnt(lambda: _neu([("leitfaden.pdf", PDF)], name=name))
    assert e.status_code == 422 and e.detail == "Ungültiger Firmenname"
    assert len(f.sql) == 1 and "pult_mandant_einrichten" in f.sql[0]
    assert _dateien(ablage) == []


def test_aktive_marke_gleichen_namens_vor_dem_ablegen(umg):
    f, ablage, _ = umg
    grund = "Diese Marke gibt es schon – bitte im normalen Marken-Chat weiterarbeiten"
    f.fehler += [_db_fehler(grund)]
    e = _abgelehnt(lambda: _neu([("leitfaden.pdf", PDF)]))
    assert e.status_code == 422 and e.detail == grund
    assert len(f.sql) == 1 and _dateien(ablage) == []


def test_datenbank_weg_beim_einrichten_503(umg):
    f, ablage, _ = umg
    f.fehler += [RuntimeError("db weg")]
    assert _abgelehnt(lambda: _neu([("leitfaden.pdf", PDF)])).status_code == 503
    f.antworten += [[{"e": None}]]
    assert _abgelehnt(lambda: _neu([("leitfaden.pdf", PDF)])).status_code == 503
    assert _dateien(ablage) == []


def test_zu_lang_vor_dem_anlegen_abgelehnt(umg):
    """Entscheidung: Startnachricht ueber chat.NACHRICHT_MAX -> 422 mit eigenem Satz, BEVOR etwas angelegt oder
    abgelegt wird (nie gekuerzt). Genau an der Grenze geht es noch."""
    f, ablage, _ = umg
    rest = chat.NACHRICHT_MAX - len(START + " Webseite: https://beispiel.example/")
    lang = "https://beispiel.example/" + "x" * (rest + 1)
    e = _abgelehnt(lambda: _neu([("leitfaden.pdf", PDF)], webseite=lang))
    assert e.status_code == 422 and e.detail == marke.NEUE_MARKE_ZU_LANG
    assert f.sql == [] and _dateien(ablage) == []
    genau = lang[:-1]
    assert len(START + " Webseite: " + genau) == chat.NACHRICHT_MAX
    f.antworten += [_eingerichtet(), [{"id": AUFTRAG}]]
    assert _neu(webseite=genau)["auftrag"] == AUFTRAG


@pytest.mark.parametrize("webseite", ["beispiel-blumen.example", "ftp://beispiel.example", "https://bei spiel.example",
                                      "https://beispiel.example/a\nb", 5],
                         ids=["ohne_schema", "ftp", "leerzeichen", "umbruch", "zahl"])
def test_webseite_ungueltig_vor_dem_anlegen(umg, webseite):
    f, _, _ = umg
    e = _abgelehnt(lambda: _neu(webseite=webseite))
    assert e.status_code == 422 and e.detail == marke.WEBSEITE_UNGUELTIG
    assert f.sql == []


def test_zu_langer_name_gleicher_satz_der_fuer_beide_stimmt(umg):
    """Task 3, Teil A: der Satz sagt nicht mehr nur "kuerze die Webseite" - auch ein langer Name ohne Webseite
    bekommt ihn, und er stimmt dann."""
    f, ablage, _ = umg
    e = _abgelehnt(lambda: _neu([("leitfaden.pdf", PDF)], name="x" * chat.NACHRICHT_MAX, webseite=""))
    assert e.status_code == 422 and e.detail == marke.NEUE_MARKE_ZU_LANG
    assert "Namen" in marke.NEUE_MARKE_ZU_LANG and "Webseite" in marke.NEUE_MARKE_ZU_LANG
    assert "Bitte kürze die Webseite." not in marke.NEUE_MARKE_ZU_LANG
    assert f.sql == [] and _dateien(ablage) == []


@pytest.mark.parametrize("webseite", ["https://anna:geheim@beispiel-blumen.example/",
                                      "https://anna@beispiel-blumen.example", "HTTPS://anna:geheim@beispiel.example",
                                      "http://@beispiel.example/"],
                         ids=["name_und_passwort", "nur_name", "gross", "leer_vor_at"])
def test_webseite_mit_zugangsdaten_vor_dem_anlegen_abgelehnt(umg, webseite):
    f, ablage, _ = umg
    e = _abgelehnt(lambda: _neu([("leitfaden.pdf", PDF)], webseite=webseite))
    assert e.status_code == 422 and e.detail == marke.WEBSEITE_UNGUELTIG
    assert f.sql == [] and _dateien(ablage) == []


def test_webseite_mit_at_im_pfad_geht(umg):
    f, _, _ = umg
    f.antworten += [_eingerichtet(), [{"id": AUFTRAG}]]
    assert _neu(webseite="https://beispiel-blumen.example/team/@anna")["auftrag"] == AUFTRAG


def test_startnachricht_bleibt_byte_gleich():
    """Nachtrag Webseite-Wort: das Wort steht jetzt als einrichtung.START_WEBSEITE an einer Stelle; die Nachricht
    bleibt genau so, wie sie war."""
    assert (marke._start_nachricht("Beispiel Blumenladen", "https://beispiel-blumen.example")
            == "Neue Marke einrichten: Beispiel Blumenladen Webseite: https://beispiel-blumen.example")
    assert marke._start_nachricht("Beispiel Blumenladen", "") == "Neue Marke einrichten: Beispiel Blumenladen"
    assert marke._start_nachricht("Beispiel Blumenladen", None) == "Neue Marke einrichten: Beispiel Blumenladen"
    assert einrichtung.START_WEBSEITE == " Webseite: "


def test_satz_webseite_nennt_zugangsdaten():
    assert "Passwort" in marke.WEBSEITE_UNGUELTIG


def test_webseite_aussen_getrimmt(umg):
    f, _, _ = umg
    f.antworten += [_eingerichtet(), [{"id": AUFTRAG}]]
    _neu(webseite=f"  {WEB}  ")
    assert lit(START + " Webseite: " + WEB) in f.sql[1]


def test_von_fehlt_vor_dem_anlegen(umg):
    f, _, _ = umg
    for von in ("", "   ", None):
        assert _abgelehnt(lambda: _neu(von=von)).status_code == 422
    assert f.sql == []


@pytest.mark.parametrize("unterlagen", ["leitfaden.pdf", [("leitfaden.pdf",)], [("leitfaden.pdf", PDF, "x")],
                                        [(5, PDF)], [None], None],
                         ids=["text", "einzeln", "drei", "name_zahl", "none", "keine_liste"])
def test_unterlagen_falsche_form_vor_dem_anlegen(umg, unterlagen):
    f, _, _ = umg
    e = _abgelehnt(lambda: marke.marke_neu_mit_unterlagen(NAME, WEB, unterlagen, "Anna", x_pult_key=PK))
    assert e.status_code == 422
    assert f.sql == []


def test_ohne_schluessel_abgelehnt_wie_ablegen(umg, monkeypatch):
    f, ablage, _ = umg
    assert _abgelehnt(lambda: _neu([("leitfaden.pdf", PDF)], key=None)).status_code == 401
    assert _abgelehnt(lambda: _neu([("leitfaden.pdf", PDF)], key="falsch")).status_code == 401
    monkeypatch.delenv("MARKETING_PULT_KEY")
    assert _abgelehnt(lambda: _neu([("leitfaden.pdf", PDF)])).status_code == 503
    assert f.sql == [] and _dateien(ablage) == []


def test_keine_route_nimmt_neue_marke_mit_unterlagen():
    from spaces.marketing.api import server
    for r in server.app.routes:
        assert getattr(r, "endpoint", None) is not marke.marke_neu_mit_unterlagen


def test_chat_weg_lehnt_anhaenge_weiter_ab(umg):
    f, _, c = umg
    r = c.post("/api/pult/marke/chat", headers={"X-Pult-Key": PK},
               json={"mandant": "blumen", "nachricht": "/marke_neu Beispiel Blumenladen",
                     "kontext": {"anhaenge": [{"art": "dokument", "name": PDF_PLATTE}]}})
    assert r.status_code == 400 and r.json()["detail"] == "Dateien bitte erst in der Einrichtung schicken"
    assert f.sql == []


# ─── Protokoll ──────────────────────────────────────────────────────────


def test_kein_name_im_protokoll(umg, caplog):
    f, ablage, _ = umg
    caplog.set_level(logging.DEBUG)
    _mit_einer(f, RuntimeError("db weg blumen"))
    _neu([("geheimer-leitfaden.pdf", PDF), ("geheim.exe", b"MZ")])
    os.remove(_ordner(ablage) / PDF_PLATTE)
    f.antworten.clear()
    f.fehler.clear()
    _mit_einer(f, _db_fehler(ARBEITET))
    _neu([("geheimer-leitfaden.pdf", PDF)])
    eigene = [r for r in caplog.records if not r.name.startswith(("httpx", "httpcore"))]
    text = "\n".join(r.getMessage() for r in eigene)
    assert any("Neue Marke" in r.getMessage() for r in eigene)   # der Fehlerweg protokolliert wirklich
    for verboten in ("blumen", "Blumenladen", "geheim", "leitfaden", PDF_PLATTE[4:20], "INHALT", "Anna", U1, "beispiel"):
        assert verboten not in text, verboten


# ─── daten ──────────────────────────────────────────────────────────────


def test_daten_reicht_durch(monkeypatch):
    from spaces.marketing.api import marke as api_marke
    from spaces.marketing.api.oberflaeche import daten
    monkeypatch.setenv("MARKETING_PULT_KEY", "pult-k")
    gesehen = []
    antwort = {"auftrag": AUFTRAG, "einrichtung": EINGERICHTET,
               "unterlagen": {"abgelegt": [U1], "gegeben": 1, "abgelehnt": [], "uebergabe": None}}

    def echt(name, webseite, unterlagen, von, x_pult_key=None):
        gesehen.append((name, webseite, unterlagen, von, x_pult_key))
        return antwort
    monkeypatch.setattr(api_marke, "marke_neu_mit_unterlagen", echt)
    unterlagen = [("leitfaden.pdf", PDF)]
    assert daten.marke_neu_mit_unterlagen(NAME, WEB, unterlagen, "marketing-oberflaeche") is antwort
    assert gesehen == [(NAME, WEB, unterlagen, "marketing-oberflaeche", "pult-k")]

    def abgelehnt(*a, **k):
        raise HTTPException(422, "Ungültiger Firmenname")
    monkeypatch.setattr(api_marke, "marke_neu_mit_unterlagen", abgelehnt)
    with pytest.raises(daten.DatenFehler) as f:
        daten.marke_neu_mit_unterlagen("a<b", "", [], "marketing-oberflaeche")
    assert f.value.art == "abgelehnt" and f.value.grund == "Ungültiger Firmenname"

    for kaputt in (None, "x", {"auftrag": AUFTRAG}, {"einrichtung": {"id": ""}}):
        monkeypatch.setattr(api_marke, "marke_neu_mit_unterlagen", lambda *a, _k=kaputt, **k: _k)
        with pytest.raises(daten.DatenFehler) as f:
            daten.marke_neu_mit_unterlagen(NAME, "", [], "marketing-oberflaeche")
        assert f.value.art == "nicht_erreichbar"
