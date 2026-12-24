"""Der Bericht der Leitstelle: aus Abschlüssen wird lesbarer Text (core/desktop_bericht.py)."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from core import desktop_schleife
from core.desktop_bericht import (
    LEER, einzelbericht, eintrag_aus_abschluss, grund_satz, sammelbericht,
)

UNBEKANNT = "Der Grund ist nicht bekannt."


def buch(**anders):
    return {"id": "dt-1", "aufgabe": "Öffne den Editor", "zustand": "fertig", "trocken": False,
            "begonnen": 1000.0, "beendet": 1012.2, "schritte": [{}, {}, {}], "ergebnis": "Editor ist offen", **anders}


def abschluss(**anders):
    return {"task_id": "dt-1", "zustand": "fertig", "grund": "agent_meldet_fertig", "ergebnis": "aus der Schleife",
            "trocken": False, "geplant": ["a", "b"], "aufgabe": buch(), **anders}


def eintrag(**anders):
    return {"titel": "Öffne den Editor", "zustand": "fertig", "grund": None, "ergebnis": "Editor ist offen",
            "trocken": False, "schritte": 3, "dauer_s": 12, "task_id": "dt-1", **anders}


# --- Eintrag aus dem Abschluss -------------------------------------------------------------

def test_das_aufgabenbuch_ist_die_quelle():
    assert eintrag_aus_abschluss(abschluss()) == {
        "titel": "Öffne den Editor", "zustand": "fertig", "grund": "agent_meldet_fertig",
        "ergebnis": "Editor ist offen", "trocken": False, "schritte": 3, "dauer_s": 12, "task_id": "dt-1"}


def test_ohne_buch_gilt_der_abschluss_allein():
    ohne = {k: v for k, v in abschluss(trocken=True).items() if k != "aufgabe"}
    assert eintrag_aus_abschluss(ohne) == {
        "titel": "", "zustand": "fertig", "grund": "agent_meldet_fertig", "ergebnis": "aus der Schleife",
        "trocken": True, "schritte": 2, "dauer_s": None, "task_id": "dt-1"}


def test_was_im_buch_fehlt_kommt_aus_dem_abschluss():
    e = eintrag_aus_abschluss(abschluss(aufgabe={"aufgabe": "Öffne den Editor"}, trocken=True))
    assert (e["zustand"], e["ergebnis"], e["trocken"], e["dauer_s"]) == ("fertig", "aus der Schleife", True, None)


def test_ein_noch_offenes_buch_verdeckt_das_ende_nicht():
    e = eintrag_aus_abschluss(abschluss(zustand="abgebrochen", grund="freigabe_ausstehend",
                                        aufgabe=buch(zustand="laeuft", beendet=None, ergebnis=None)))
    assert (e["zustand"], e["grund"], e["dauer_s"]) == ("abgebrochen", "freigabe_ausstehend", None)
    assert e["ergebnis"] == "aus der Schleife"


@pytest.mark.parametrize("im_buch, grund", [("abgebrochen", "von_aussen_beendet"), ("abgelaufen", "abgelaufen")])
def test_hat_das_buch_ein_anderes_ende_gilt_das_buch_auch_beim_grund(im_buch, grund):
    # Stopp während der letzten Runde: Die Schleife meldet "fertig", das Buch war schon geschlossen.
    e = eintrag_aus_abschluss(abschluss(aufgabe=buch(zustand=im_buch)))
    assert (e["zustand"], e["grund"]) == (im_buch, grund)


def test_abgelaufen_hat_seinen_eigenen_grund():
    # Die Schleife liest "abgelaufen" im Buch und meldet dazu "von_aussen_beendet".
    e = eintrag_aus_abschluss(abschluss(zustand="abgelaufen", grund="von_aussen_beendet",
                                        aufgabe=buch(zustand="abgelaufen")))
    assert e["grund"] == "abgelaufen"
    assert einzelbericht(e) == f"Nicht geschafft: Öffne den Editor. {grund_satz('abgelaufen')} (3 Schritte, 12 s)"


def test_ein_unbekannter_zustand_gilt_nie_als_offen_oder_fertig():
    e = eintrag_aus_abschluss({"task_id": "dt-1", "zustand": "unbekannt", "grund": "von_aussen_beendet"})
    assert e["zustand"] == "fehlgeschlagen"


# --- Einzelbericht -------------------------------------------------------------------------

def test_erledigt():
    assert einzelbericht(eintrag()) == "Erledigt: Öffne den Editor. Editor ist offen. (3 Schritte, 12 s)"


def test_satzzeichen_werden_nicht_verdoppelt():
    assert einzelbericht(eintrag(titel="Öffne den Editor.", ergebnis="Editor ist offen!")) == (
        "Erledigt: Öffne den Editor. Editor ist offen! (3 Schritte, 12 s)")


def test_ohne_ergebnis_und_ohne_dauer():
    assert einzelbericht(eintrag(ergebnis="", dauer_s=None)) == "Erledigt: Öffne den Editor. (3 Schritte)"


def test_trockenlauf():
    assert einzelbericht(eintrag(trocken=True)) == (
        "Trockenlauf, nichts ausgeführt: Öffne den Editor. Editor ist offen. (3 Schritte, 12 s)")


def test_der_trockenlauf_satz_der_schleife_steht_nicht_doppelt():
    aus_der_schleife = desktop_schleife.trocken_abschluss("Fertig.", ["Editor anklicken"])
    assert einzelbericht(eintrag(trocken=True, ergebnis=aus_der_schleife, schritte=1)) == (
        "Trockenlauf, nichts ausgeführt: Öffne den Editor. Geplant war: 1. Editor anklicken. Fertig. (1 Schritt, 12 s)")
    ohne_schritt = desktop_schleife.trocken_abschluss("Fertig.", [])
    assert einzelbericht(eintrag(trocken=True, ergebnis=ohne_schritt, schritte=0)) == (
        "Trockenlauf, nichts ausgeführt: Öffne den Editor. Kein Schritt geplant. Fertig. (0 Schritte, 12 s)")


def test_nicht_geschafft():
    assert einzelbericht(eintrag(zustand="fehlgeschlagen", grund="zeitgrenze", schritte=1)) == (
        f"Nicht geschafft: Öffne den Editor. {grund_satz('zeitgrenze')} (1 Schritt, 12 s)")


def test_ein_gescheiterter_trockenlauf_ist_nicht_geschafft():
    text = einzelbericht(eintrag(zustand="fehlgeschlagen", grund="zeitgrenze", trocken=True))
    assert text.startswith("Nicht geschafft: Öffne den Editor.")


@pytest.mark.parametrize("grund", ["gestoppt", "von_aussen_beendet"])
def test_angehalten(grund):
    assert einzelbericht(eintrag(zustand="abgebrochen", grund=grund, schritte=2)) == (
        "Angehalten: Öffne den Editor. Bis dahin: 2 Schritte.")


def test_ein_anderer_ausfuehrer_als_die_schleife_steht_dabei():
    zweiter = eintrag(ausfuehrer="zweiter", schritte=4, dauer_s=20)
    assert einzelbericht(zweiter).endswith(" (zweiter Ausführer, 4 Schritte, 20 s)")
    assert einzelbericht({**zweiter, "dauer_s": None}).endswith(" (zweiter Ausführer, 4 Schritte)")
    assert "- Öffne den Editor. Editor ist offen. (zweiter Ausführer, 4 Schritte, 20 s)" in sammelbericht([zweiter])
    assert einzelbericht({**zweiter, "zustand": "abgebrochen", "grund": "gestoppt"}) == (
        "Angehalten: Öffne den Editor. Bis dahin: 4 Schritte (zweiter Ausführer).")


def test_die_schritte_des_zweiten_kommen_aus_dem_abschluss():
    # Ein fremdes Programm schreibt nicht ins Buch.
    e = eintrag_aus_abschluss(abschluss(ausfuehrer="zweiter", aufrufe=4, geplant=[], aufgabe=buch(schritte=[])))
    assert (e["ausfuehrer"], e["schritte"]) == ("zweiter", 4)


def test_reagiert_nicht_bleibt_auch_wenn_das_buch_schon_zu_war():
    e = eintrag_aus_abschluss(abschluss(zustand="fehlgeschlagen", grund="reagiert_nicht", ausfuehrer="zweiter",
                                        aufrufe=0, aufgabe=buch(zustand="abgebrochen")))
    assert (e["zustand"], e["grund"]) == ("fehlgeschlagen", "reagiert_nicht")


def test_andere_abbrueche_sind_nicht_angehalten():
    assert einzelbericht(eintrag(zustand="abgebrochen", grund="fenster_gesperrt")).startswith("Nicht geschafft: ")
    assert einzelbericht(eintrag(zustand="abgelaufen", grund="von_aussen_beendet")).startswith("Nicht geschafft: ")


def test_weiss_die_schleife_mehr_steht_ihr_hinweis_im_bericht():
    e = eintrag_aus_abschluss(abschluss(zustand="abgebrochen", grund="fenster_gesperrt", hinweis="Klick woanders hin.",
                                        aufgabe=None))
    assert "Klick woanders hin." in einzelbericht(e) and grund_satz("fenster_gesperrt") not in einzelbericht(e)


def test_ohne_hinweis_bleibt_der_feste_satz_und_das_ergebnis_draussen():
    text = einzelbericht(eintrag(zustand="abgebrochen", grund="fenster_gesperrt", ergebnis="Text vom Bildschirm"))
    assert grund_satz("fenster_gesperrt") in text and "Bildschirm" not in text


def test_ein_von_aussen_beendetes_buch_verwirft_den_hinweis():
    e = eintrag_aus_abschluss({"zustand": "fehlgeschlagen", "grund": "start_ungewiss", "hinweis": "Ungewiss.",
                               "aufgabe": {"aufgabe": "Öffne Word", "zustand": "abgebrochen"}})
    assert e["grund"] == "von_aussen_beendet" and "hinweis" not in e


def test_null_schritte():
    assert einzelbericht(eintrag(zustand="abgebrochen", grund="gestoppt", schritte=0)).endswith("Bis dahin: 0 Schritte.")


def test_titel_und_ergebnis_werden_gekuerzt():
    passt = einzelbericht(eintrag(titel="t" * 80, ergebnis="e" * 300))
    assert passt == f"Erledigt: {'t' * 80}. {'e' * 300}. (3 Schritte, 12 s)"
    zu_lang = einzelbericht(eintrag(titel="t" * 81, ergebnis="e" * 301))
    assert zu_lang == f"Erledigt: {'t' * 79}… {'e' * 299}… (3 Schritte, 12 s)"


def test_ohne_titel_bleibt_der_satz_lesbar():
    assert einzelbericht(eintrag(titel="")).startswith("Erledigt: Desktop-Aufgabe ohne lesbaren Text. ")


# --- Sammelbericht -------------------------------------------------------------------------

def test_sammelbericht_mit_allen_abschnitten_neueste_zuerst():
    text = sammelbericht([
        eintrag(titel="Eins"),
        eintrag(titel="Zwei", zustand="fehlgeschlagen", grund="zeitgrenze"),
        eintrag(titel="Drei", trocken=True),
        eintrag(titel="Vier", zustand="abgebrochen", grund="gestoppt", schritte=2),
        {"titel": "Fünf", "zustand": "laeuft"},
        {"titel": "Sechs", "zustand": "wartet"},
    ])
    assert text == "\n".join([
        "Erledigt (2)",
        "- Trockenlauf, nichts ausgeführt: Drei. Editor ist offen. (3 Schritte, 12 s)",
        "- Eins. Editor ist offen. (3 Schritte, 12 s)",
        "",
        "Nicht geschafft (2)",
        "- Angehalten: Vier. Bis dahin: 2 Schritte.",
        f"- Zwei. {grund_satz('zeitgrenze')} (3 Schritte, 12 s)",
        "",
        "Offen (2)",
        "- Fünf (läuft)",
        "- Sechs (wartet)",
    ])


def test_leere_abschnitte_entfallen():
    assert sammelbericht([{"titel": "Fünf", "zustand": "laeuft"}]) == "Offen (1)\n- Fünf (läuft)"


def test_hoechstens_die_letzten_zehn_beendeten():
    text = sammelbericht([eintrag(titel=f"Nr {n}") for n in range(12)])
    titel = re.findall(r"^- (Nr \d+)\.", text, re.M)
    assert text.startswith("Erledigt (10)\n")
    assert titel == [f"Nr {n}" for n in range(11, 1, -1)]


def test_sammelbericht_ohne_eintrag():
    assert sammelbericht([]) == LEER == "Seit dem letzten Start des Gehirns lief keine Desktop-Aufgabe."


# --- Gründe --------------------------------------------------------------------------------

def test_jeder_grund_der_schleife_hat_einen_satz():
    quelle = Path(desktop_schleife.__file__).read_text(encoding="utf-8")
    codes = set(re.findall(r'abschluss\(\s*(?:zustand|"[a-z]+"),\s*"([a-z_]+)"', quelle))
    codes |= set(re.findall(r'"grund": "([a-z_]+)"', quelle)) | set(re.findall(r'abbrechen\("([a-z_]+)"', quelle))
    assert {"budget_erschoepft", "rundengrenze", "schleife_abgebrochen", "schon_eine_aufgabe"} <= codes
    ohne_satz = sorted(c for c in codes - {"agent_meldet_fertig", "programm_geoeffnet"} if grund_satz(c).startswith(UNBEKANNT))
    assert ohne_satz == []


@pytest.mark.parametrize("code", [
    "budget_erschoepft", "zeitgrenze", "herkunft", "schon_eine_aufgabe", "beschaeftigt", "gestoppt",
    "ohne_abschluss", "start_fehler", "start_zu_spaet", "not_aus", "dienst_nicht_erreichbar", "abgelaufen", "nur_getippt",
])
def test_die_gruende_der_leitstelle_haben_einen_satz(code):
    satz = grund_satz(code)
    assert not satz.startswith(UNBEKANNT) and satz.endswith(".") and code not in satz


def test_unbekannter_grund_nennt_den_code():
    assert grund_satz("etwas_neues") == "Der Grund ist nicht bekannt. (etwas_neues)"
    assert grund_satz(None) == UNBEKANNT


@pytest.mark.parametrize(("code", "satz"), [
    ("keine_ziel_app", "Der Auftrag nennt nicht klar genau eine App als Ziel. "
                       "Am besten so: „Schreibe im Editor …“ oder „Öffne Word und …“."),
    ("braucht_bestaetigung", "Ein Schritt hätte eine Bestätigung gebraucht und wurde deshalb nicht ausgeführt."),
    ("ziel_app_startet_nicht", "Die gemeinte App ließ sich nicht öffnen."),
    ("ziel_app_nicht_offen", "Die gemeinte App ist nicht offen; im Trockenlauf wird sie nicht gestartet."),
    ("zweiter_beschaeftigt", "Der zweite Ausführer ist mit seinem letzten Lauf noch nicht zu Ende."),
    ("zweiter_unvollstaendig", "Das Programm des zweiten Ausführers ist nicht vollständig installiert."),
    ("zweiter_port_belegt", "Der Port, den der zweite Ausführer braucht, ist belegt."),
    ("zweiter_abo_nicht_erreichbar", "Der Abo-Zugang für den zweiten Ausführer antwortet nicht."),
    ("zweiter_schluessel",
     "Der zweite Ausführer nimmt den Schlüssel nicht an, oder die Uhren gehen mehr als eine Minute auseinander."),
    ("zweiter_aufruf_falsch", "Der zweite Ausführer wurde falsch aufgerufen; das ist ein Fehler im Starter."),
    ("zweiter_anderer_laeuft", "Es läuft schon ein anderes Freefall."),
    ("zweiter_abgebrochen", "Der zweite Ausführer brach unerwartet ab."),
])
def test_die_saetze_des_zweiten_sind_woertlich_vereinbart(code, satz):
    assert grund_satz(code) == satz


def test_beim_zweiten_genuegt_irgendein_gesperrtes_fenster_der_app():
    alt, neu = "Das aktive Fenster steht auf der Sperrliste.", "Ein Fenster der App steht auf der Sperrliste."
    assert [grund_satz("fenster_gesperrt", a) for a in (None, "schleife", "drittes", "zweiter")] == [alt, alt, alt, neu]
    assert grund_satz("fenster_gesperrt") == alt
    assert grund_satz("zeitgrenze", "zweiter") == grund_satz("zeitgrenze")
    gesperrt = eintrag(zustand="fehlgeschlagen", grund="fenster_gesperrt")
    assert alt in einzelbericht(gesperrt) and alt in sammelbericht([gesperrt])
    zweiter = {**gesperrt, "ausfuehrer": "zweiter"}
    assert neu in einzelbericht(zweiter) and neu in sammelbericht([zweiter]) and alt not in einzelbericht(zweiter)


HILFE = "Bleibt es dabei, hilft ein Neustart des Starters."


def test_haelt_der_zweite_nicht_an_sagt_der_satz_was_hilft():
    assert grund_satz("reagiert_nicht", "zweiter") == f"{grund_satz('reagiert_nicht')} {HILFE}"
    assert "Starter" not in grund_satz("reagiert_nicht") + grund_satz("reagiert_nicht", "schleife")
    haengt = eintrag(zustand="fehlgeschlagen", grund="reagiert_nicht", ausfuehrer="zweiter")
    assert HILFE in einzelbericht(haengt)
    assert HILFE not in einzelbericht({**haengt, "ausfuehrer": None})


@pytest.mark.parametrize("ausfuehrer", [None, "schleife", "zweiter"])
def test_ist_die_maus_nicht_frei_steht_der_ausweg_bei_jedem_auftrag(ausfuehrer):
    """Aufgehalten hat ihn immer der zweite, auch einen Auftrag für die Schleife."""
    assert grund_satz("maus_nicht_frei", ausfuehrer).endswith(f"die Maus ist nicht frei. {HILFE}")
    abgelehnt = eintrag(zustand="abgelehnt", grund="maus_nicht_frei", ausfuehrer=ausfuehrer)
    assert HILFE in einzelbericht(abgelehnt) and HILFE in sammelbericht([abgelehnt])
