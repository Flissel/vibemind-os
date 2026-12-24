"""Der Messrahmen für Probeaufgaben: Liste, Lauf am Terminal und Vergleich. Gehirn und Mensch sind Attrappen."""

from __future__ import annotations

import ast
import json
import re
import signal
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from spaces.desktop.probeaufgaben import rahmen
from spaces.desktop.probeaufgaben.rahmen import Messung, Probeaufgabe, laden, messen, vergleich
from spaces.desktop.sprache import probe
from spaces.desktop.sprache.uebergabe import LeitstelleSagtNein, LeitstelleWeg

A = Probeaufgabe("aufgabe-a", "Öffne den Texteditor", "Der Texteditor ist offen.", "Alles zu.", False)
B = Probeaufgabe("aufgabe-b", "Öffne den Rechner", "Der Rechner ist offen.", "Alles zu.", False)
BEISPIEL = Probeaufgabe("beispiel-x", "Öffne den Browser", "Der Browser ist offen.", "Alles zu.", True)


# --- Liste ----------------------------------------------------------------------------------


def eintrag(**anders):
    return {"id": "aufgabe-a", "auftrag": "Öffne den Texteditor", "geschafft_wenn": "Er ist offen.",
            "vorher": "Alles zu.", "beispiel": False, **anders}


@pytest.fixture
def liste(tmp_path):
    def schreiben(inhalt):
        datei = tmp_path / "aufgaben.yaml"
        datei.write_text(inhalt if isinstance(inhalt, str) else yaml.safe_dump(inhalt, allow_unicode=True),
                         encoding="utf-8")
        return datei
    return schreiben


def test_die_mitgelieferten_aufgaben_sind_alle_als_beispiel_markiert():
    aufgaben = laden()
    assert len(aufgaben) == 3 and all(a.beispiel is True for a in aufgaben)


def test_laden_liest_alle_felder(liste):
    [aufgabe] = laden(liste([eintrag(auftrag="  Öffne den\n Texteditor ")]))
    assert aufgabe == Probeaufgabe("aufgabe-a", "Öffne den Texteditor", "Er ist offen.", "Alles zu.", False)


@pytest.mark.parametrize("feld", ["id", "auftrag", "geschafft_wenn", "vorher", "beispiel"])
def test_ein_fehlendes_feld_wird_mit_eintrag_und_feld_genannt(liste, feld):
    falsch = eintrag(id="aufgabe-b")
    del falsch[feld]
    with pytest.raises(ValueError, match=rf"Eintrag 2, Feld {feld}: fehlt"):
        laden(liste([eintrag(), falsch]))


@pytest.mark.parametrize("anders, feld", [
    ({"notiz": "x"}, "notiz"),
    ({"id": "ab"}, "id"), ({"id": "a" * 41}, "id"), ({"id": "Aufgabe"}, "id"), ({"id": "aufgabe_a"}, "id"),
    ({"id": "aufgabe-a\n"}, "id"), ({"id": 12345}, "id"),
    ({"auftrag": "a" * 501}, "auftrag"), ({"auftrag": " "}, "auftrag"), ({"auftrag": 5}, "auftrag"),
    ({"geschafft_wenn": ""}, "geschafft_wenn"), ({"vorher": None}, "vorher"),
    ({"beispiel": "ja"}, "beispiel"), ({"beispiel": 1}, "beispiel"), ({"beispiel": None}, "beispiel"),
])
def test_ein_falscher_wert_wird_mit_eintrag_und_feld_genannt(liste, anders, feld):
    with pytest.raises(ValueError, match=rf"Eintrag 1, Feld {feld}: "):
        laden(liste([eintrag(**anders)]))


def test_die_grenzen_selbst_sind_erlaubt(liste):
    aufgaben = laden(liste([eintrag(id="abc", auftrag="a" * 500), eintrag(id="a" * 40)]))
    assert [len(a.id) for a in aufgaben] == [3, 40]


def test_eine_doppelte_kennung_wird_abgelehnt(liste):
    with pytest.raises(ValueError, match="Eintrag 2, Feld id: "):
        laden(liste([eintrag(), eintrag()]))


def test_hoechstens_zehn_echte_aufgaben_beispiele_zaehlen_nicht_mit(liste):
    zehn = [eintrag(id=f"aufgabe-{n}") for n in range(10)] + [eintrag(id="beispiel-1", beispiel=True)]
    assert len(laden(liste(zehn))) == 11
    with pytest.raises(ValueError, match="Eintrag 12, Feld beispiel: "):
        laden(liste([*zehn, eintrag(id="aufgabe-10")]))


@pytest.mark.parametrize("inhalt", ["", "[]", "id: a", "- nur Text", "- [a", "- !!python/object:os.system x"])
def test_was_keine_liste_von_aufgaben_ist_wird_abgelehnt(liste, inhalt):
    with pytest.raises(ValueError):
        laden(liste(inhalt))


# --- Messen ---------------------------------------------------------------------------------


class Uhr:
    def __init__(self):
        self.zeit = 100.0

    def __call__(self):
        return self.zeit

    def warten(self, sekunden):
        self.zeit += sekunden


class Mensch:
    """Beantwortet Fragen der Reihe nach; eine Ausnahme in der Liste wird geworfen."""

    def __init__(self, *antworten):
        self.antworten, self.fragen = list(antworten), []

    def __call__(self, text):
        self.fragen.append(text)
        antwort = self.antworten.pop(0)
        if isinstance(antwort, type):
            raise antwort
        return antwort() if callable(antwort) else antwort


def stand(zustand="fertig", **anders):
    fertig = zustand not in ("wartet", "laeuft")
    return {"id": "da-1", "zustand": zustand, "fertig": fertig, "bericht": "Der Bericht." if fertig else None,
            "trocken": False if fertig else None, "grund": "agent_meldet_fertig" if zustand == "fertig" else None,
            "ausfuehrer": "schleife", **anders}


class Klient:
    """``laeufe``: je Auftrag die Folge der Antworten auf ``stand``, oder die Ausnahme des Auftrags."""

    def __init__(self, *laeufe, stopp=None, fremd=False):
        self.laeufe, self.verlauf = list(laeufe), []
        self.fremd = fremd      # True: Es fuhr nicht der gewünschte, sondern wer im Stand steht
        self.stopp_antwort = {"ok": True, "text": "Angehalten."} if stopp is None else stopp

    def auftrag(self, text, ausfuehrer=None):
        self.verlauf.append(("auftrag", text, ausfuehrer))
        lauf = self.laeufe.pop(0) if self.laeufe else [stand()]
        if isinstance(lauf, Exception):
            raise lauf
        self.ausfuehrer, self.staende = ausfuehrer, list(lauf)
        return {"ok": True, "id": "da-1"}

    def stand(self, kennung):
        assert kennung == "da-1"
        antwort = self.staende.pop(0) if len(self.staende) > 1 else self.staende[0]
        if callable(antwort):
            antwort = antwort()
        if isinstance(antwort, Exception):
            raise antwort
        if antwort is not None and antwort.get("ausfuehrer") == "schleife" and not self.fremd:
            antwort = {**antwort, "ausfuehrer": self.ausfuehrer}
        return antwort

    def stopp(self):
        self.verlauf.append("stopp")
        if isinstance(self.stopp_antwort, Exception):
            raise self.stopp_antwort
        return self.stopp_antwort

    @property
    def auftraege(self):
        return [v[1:] for v in self.verlauf if v != "stopp"]


@pytest.fixture(autouse=True)
def kein_not_aus(monkeypatch):
    monkeypatch.setattr(probe, "not_aus_setzen", lambda: pytest.fail("Not-Aus"))


def los(klient, *antworten, aufgabe=A, ausfuehrer="schleife", uhr=None):
    uhr = uhr or Uhr()
    mensch = Mensch(*antworten)
    handler = signal.getsignal(signal.SIGINT)
    try:
        return messen(aufgabe, ausfuehrer, klient=klient, frage=mensch, uhr=uhr, warten=uhr.warten)
    finally:
        assert signal.getsignal(signal.SIGINT) is handler
        assert mensch.antworten == []


def strg_c():
    signal.raise_signal(signal.SIGINT)
    return stand("laeuft")


def test_gemessen_wird_von_der_uebergabe_bis_zum_ende(capsys):
    uhr = Uhr()

    def vorbereitet():
        uhr.zeit += 60          # zählt nicht mit
        return "j"

    def ueberlegt():
        uhr.zeit += 30          # zählt auch nicht mit
        return "j"

    klient = Klient([stand("laeuft"), stand("laeuft"), stand("laeuft"), stand()])
    messung = los(klient, vorbereitet, ueberlegt, "2", uhr=uhr, ausfuehrer="zweiter")
    assert messung == Messung("aufgabe-a", "zweiter", True, 3 * rahmen.ABFRAGE_S, 2, False, "fertig")
    assert klient.verlauf == [("auftrag", A.auftrag, "zweiter")]
    aus = capsys.readouterr().out
    assert A.vorher in aus and A.geschafft_wenn in aus and "Der Bericht." in aus and "Strg+C" in aus


def test_warten_hinter_einem_fremden_auftrag_zaehlt_nicht_zur_dauer(capsys):
    klient = Klient([*[stand("wartet")] * 600, stand("laeuft"), stand("laeuft"), stand()])
    assert los(klient, "j", "j", "0").dauer_s == 2 * rahmen.ABFRAGE_S
    aus = capsys.readouterr().out
    assert aus.count("Wartet") == 1 and "Gewartet: 300,0 s" in aus


def test_wird_ein_wartender_auftrag_zwischen_zwei_abfragen_fertig_ist_die_dauer_nicht_die_wartezeit():
    assert los(Klient([*[stand("wartet")] * 100, stand()]), "j", "j", "0").dauer_s == 0.0


def test_erst_wenn_der_ausgangszustand_steht_geht_etwas_hinaus():
    klient = Klient()
    with pytest.raises(EOFError):
        los(klient, "n", "vielleicht", "", EOFError)
    assert klient.verlauf == []


def test_unsinnige_antworten_werden_noch_einmal_gefragt():
    messung = los(Klient(), "x", "J", "", "weiß nicht", " NEIN ", "", "oft", "-1", "1.5", "²", " 3 ")
    assert (messung.geschafft, messung.eingriffe) == (False, 3)


def test_ob_geschafft_entscheidet_der_mensch_nicht_der_zustand():
    assert los(Klient([stand("fehlgeschlagen", grund="zeitgrenze")]), "j", "j", "0").geschafft is True
    assert los(Klient([stand("fertig")]), "j", "n", "0").geschafft is False


@pytest.mark.parametrize("anders", [{"trocken": True}, {"trocken": None}, {"trocken": "False"}])
def test_ein_trockenlauf_zaehlt_als_nicht_geschafft_und_wird_nicht_erfragt(anders):
    messung = los(Klient([stand(**anders)]), "j")
    assert (messung.geschafft, messung.trocken, messung.eingriffe) == (False, True, None)


def test_fehlt_die_angabe_gilt_es_als_trocken():
    alt = stand()
    for feld in ("trocken", "grund", "ausfuehrer"):
        del alt[feld]
    assert los(Klient([alt]), "j").trocken is True


@pytest.mark.parametrize("lauf", [LeitstelleSagtNein("voll"), [stand("abgelehnt", trocken=None, grund="not_aus", ausfuehrer=None)]])
def test_eine_ablehnung_zaehlt_als_nicht_geschafft(lauf):
    messung = los(Klient(lauf), "j")
    assert (messung.geschafft, messung.zustand, messung.eingriffe) == (False, "abgelehnt", None)
    assert vergleich([A], [messung, gemessen(A, "zweiter")])["urteil"] == "offen"


INFRASTRUKTUR = ["budget_erschoepft", "agent_nicht_erreichbar", "verlauf_nicht_leerbar", "not_aus",
                 "dienst_nicht_erreichbar", "aufgabenbuch_nicht_lesbar", "freigabe_ausstehend", "gestoppt",
                 "von_aussen_beendet", "reagiert_nicht", "zweiter_nicht_eingerichtet", "zweiter_anbindung_fehlt",
                 "maus_nicht_frei"]


@pytest.mark.parametrize("ausfuehrer", ["schleife", "zweiter"])
@pytest.mark.parametrize("grund", INFRASTRUKTUR)
def test_was_nicht_am_ausfuehrer_lag_ist_keine_niederlage(ausfuehrer, grund):
    messung = los(Klient([stand("fehlgeschlagen", grund=grund)]), "j", ausfuehrer=ausfuehrer)   # danach keine Frage
    assert (messung.geschafft, messung.zustand, messung.eingriffe) == (False, grund, None)
    anderer = "zweiter" if ausfuehrer == "schleife" else "schleife"
    assert vergleich([A], [messung, gemessen(A, anderer)])["urteil"] == "offen"


@pytest.mark.parametrize("zustand, grund", [
    ("fehlgeschlagen", "zeitgrenze"), ("abgelaufen", "abgelaufen"), ("fehlgeschlagen", "rundengrenze"),
    ("abgebrochen", "agent_bricht_ab"), ("fehlgeschlagen", "vorschlaege_abgelehnt"),
])
def test_eine_echte_niederlage_der_schleife_zaehlt(zustand, grund):
    messung = los(Klient([stand(zustand, grund=grund)]), "j", "n", "1")
    assert (messung.geschafft, messung.zustand, messung.eingriffe) == (False, zustand, 1)
    assert vergleich([A], [messung, gemessen(A, "zweiter")])["urteil"] == "besser"


@pytest.mark.parametrize("grund", ["ganz_neuer_grund", None, ["liste"]])
def test_ein_unbekannter_grund_entscheidet_nie(grund):
    messung = los(Klient([stand("fehlgeschlagen", grund=grund)]), "j")
    assert (messung.geschafft, messung.zustand) == (False, "grund_unbekannt")
    assert vergleich([A], [messung, gemessen(A, "zweiter")])["urteil"] == "offen"


def test_ueber_jeden_grund_des_gehirns_ist_entschieden():
    # Das Gehirn lässt sich hier nicht importieren, darum aus dem Quelltext: die Sätze zu den Gründen und jeder
    # Abschluss der beiden Ausführer.
    kern = Path(__file__).parents[3] / "brain/the_brain/core"
    texte = {name: (kern / f"desktop_{name}.py").read_text(encoding="utf-8")
             for name in ("bericht", "schleife", "ausfuehrer")}
    [saetze] = [k.value for k in ast.parse(texte["bericht"]).body
                if isinstance(k, ast.Assign) and k.targets[0].id == "_GRUND"]
    bekannt = set(ast.literal_eval(saetze))
    abschluesse = {grund for name in ("schleife", "ausfuehrer")
                   for grund in re.findall(r'"(?:fehlgeschlagen|abgebrochen)", "([a-z_]+)"[,)]', texte[name])}
    assert len(abschluesse) > 20
    niederlagen, ohne_wert = set(rahmen.NIEDERLAGEN), set(rahmen.OHNE_WERT)
    assert bekannt | abschluesse <= niederlagen | ohne_wert
    assert niederlagen <= bekannt and not niederlagen & ohne_wert


@pytest.mark.parametrize("grund", [
    "ziel_app_startet_nicht", "ziel_app_nicht_offen", "fenster_gesperrt", "zweiter_beschaeftigt",
    "zweiter_unvollstaendig", "zweiter_port_belegt", "zweiter_abo_nicht_erreichbar", "zweiter_schluessel",
    "zweiter_aufruf_falsch", "zweiter_anderer_laeuft", "zweiter_abgebrochen"])
def test_was_den_zweiten_gar_nicht_fahren_liess_ist_ohne_wert(grund):
    messung = los(Klient([stand("fehlgeschlagen", grund=grund)]), "j", ausfuehrer="zweiter")
    assert (messung.geschafft, messung.zustand, messung.eingriffe) == (False, grund, None)
    assert vergleich([A], [gemessen(A, "schleife"), messung])["urteil"] == "offen"


@pytest.mark.parametrize("grund", ["keine_ziel_app", "braucht_bestaetigung", "zweiter_gescheitert"])
def test_eine_echte_niederlage_des_zweiten_zaehlt(grund):
    messung = los(Klient([stand("fehlgeschlagen", grund=grund)]), "j", "n", "0", ausfuehrer="zweiter")
    assert (messung.geschafft, messung.zustand, messung.eingriffe) == (False, "fehlgeschlagen", 0)
    assert vergleich([A], [gemessen(A, "schleife"), messung])["urteil"] == "nicht_besser"


def test_fuhr_ein_anderer_ausfuehrer_zaehlt_es_nicht():
    messung = los(Klient([stand()], fremd=True), "j", ausfuehrer="zweiter")
    assert (messung.geschafft, messung.zustand) == (False, "anderer_ausfuehrer")
    assert vergleich([A], [gemessen(A, "schleife"), messung])["urteil"] == "offen"


@pytest.mark.parametrize("antwort", ["j", "n", EOFError, KeyboardInterrupt])
def test_eine_verlorene_antwort_wird_nie_ein_zweiter_auftrag(antwort, capsys):
    klient = Klient(LeitstelleWeg("TimeoutError"))
    if isinstance(antwort, str):
        messung = los(klient, "j", antwort)
        assert (messung.geschafft, messung.trocken, messung.zustand) == (False, True, "ungewiss")
        assert vergleich([A], [messung, gemessen(A, "zweiter")])["urteil"] == "offen"
    else:
        with pytest.raises(antwort):
            los(klient, "j", antwort)
    assert klient.auftraege == [(A.auftrag, "schleife")]
    assert ("stopp" in klient.verlauf) is (antwort != "n")
    assert "nicht noch einmal" in capsys.readouterr().out


def test_ist_das_gehirn_aus_wurde_nichts_gestartet(capsys):
    klient = Klient(LeitstelleWeg("URLError", ungewiss=False))
    messung = los(klient, "j")
    assert (messung.geschafft, messung.zustand) == (False, "nicht_erreichbar") and "stopp" not in klient.verlauf
    assert "Nichts gestartet" in capsys.readouterr().out


def test_ein_aussetzer_beim_nachfragen_macht_nichts():
    klient = Klient([LeitstelleWeg("x"), stand("laeuft"), LeitstelleSagtNein("http_500"), stand()])
    assert los(klient, "j", "j", "0").geschafft is True


@pytest.mark.parametrize("danach", [LeitstelleWeg("x"), None])
def test_verliert_das_gehirn_den_auftrag_wird_angehalten(danach):
    klient = Klient([stand("laeuft"), danach])
    messung = los(klient, "j")
    assert klient.verlauf[-1] == "stopp" and (messung.geschafft, messung.zustand) == (False, "ungewiss")


def test_strg_c_laesst_die_leitstelle_anhalten():
    klient = Klient([stand("laeuft"), strg_c])
    with pytest.raises(KeyboardInterrupt):
        los(klient, "j")
    assert klient.verlauf[-1] == "stopp"


def test_strg_c_waehrend_einer_verlorenen_uebergabe_haelt_auch_an():
    class Verliert(Klient):
        def auftrag(self, text, ausfuehrer=None):
            strg_c()
            return super().auftrag(text, ausfuehrer)

    klient = Verliert(LeitstelleWeg("TimeoutError"))
    with pytest.raises(KeyboardInterrupt):
        los(klient, "j")
    assert klient.verlauf[-1] == "stopp"


@pytest.mark.parametrize("antwort", [LeitstelleWeg("x"), {"ok": False}])
def test_ohne_bestaetigten_stopp_kommt_der_not_aus(monkeypatch, antwort):
    gerufen = []
    monkeypatch.setattr(probe, "not_aus_setzen", lambda: gerufen.append(1) or True)
    with pytest.raises(KeyboardInterrupt):
        los(Klient([strg_c], stopp=antwort), "j")
    assert gerufen == [1]


# --- Vergleich ------------------------------------------------------------------------------


def gemessen(aufgabe, ausfuehrer, geschafft=True, dauer=10.0, **anders):
    return Messung(**{"aufgabe": aufgabe.id, "ausfuehrer": ausfuehrer, "geschafft": geschafft, "dauer_s": dauer,
                      "eingriffe": 0, "trocken": False, "zustand": "fertig", **anders})


def paar(aufgabe, schleife, zweiter):
    """Je Ausführer die Dauer in Sekunden; ``None`` heißt nicht geschafft."""
    return [gemessen(aufgabe, name, dauer is not None, dauer or 99.0)
            for name, dauer in (("schleife", schleife), ("zweiter", zweiter))]


@pytest.mark.parametrize("a, b, urteil", [
    ((10, 10), (None, 20), "besser"),               # mehr geschafft, gleich schnell
    ((10, 9), (None, 20), "besser"),
    ((10, 11.0), (None, 20), "besser"),             # beide Dauern sind je auf eine Abfrage genau
    ((10, 11.1), (None, 20), "nicht_besser"),       # mehr geschafft, eine langsamer
    ((10, 5), (20, 10), "nicht_besser"),            # gleich viele, nur schneller
    ((10, None), (None, 20), "nicht_besser"),       # gleich viele, andere
    ((10, 5), (20, None), "nicht_besser"),
    ((None, None), (None, None), "nicht_besser"),
])
def test_die_regel_fuer_besser(a, b, urteil):
    ergebnis = vergleich([A, B], [*paar(A, *a), *paar(B, *b)])
    assert ergebnis["urteil"] == urteil and ergebnis["gruende"]


def test_eine_langsamere_aufgabe_steht_in_den_gruenden():
    ergebnis = vergleich([A, B], [*paar(A, 10, 12.5), *paar(B, None, 20)])
    assert any("aufgabe-a" in g and "12,5 s" in g and "10,0 s" in g for g in ergebnis["gruende"])


def test_eingriffe_entscheiden_nicht_stehen_aber_in_der_tabelle():
    messungen = [*paar(A, 10, 10), gemessen(B, "schleife", False), gemessen(B, "zweiter", eingriffe=7)]
    ergebnis = vergleich([A, B], messungen)
    assert ergebnis["urteil"] == "besser" and ergebnis["tabelle"][-1]["eingriffe"] == 7


def test_nur_beispiele_ist_offen_und_die_tabelle_sagt_beispiel():
    ergebnis = vergleich([BEISPIEL], paar(BEISPIEL, None, 5))
    assert ergebnis["urteil"] == "offen"
    assert [z["beispiel"] for z in ergebnis["tabelle"]] == [True, True]


def test_beispiele_aendern_das_urteil_nie():
    echte = [*paar(A, 10, 10), *paar(B, None, 20)]
    assert vergleich([A, B, BEISPIEL], [*echte, *paar(BEISPIEL, 1, 99)])["urteil"] == "besser"
    assert vergleich([A, B, BEISPIEL], echte)["urteil"] == "besser"
    assert vergleich([A, BEISPIEL], [*paar(A, 10, 10), *paar(BEISPIEL, None, 1)])["urteil"] == "nicht_besser"


@pytest.mark.parametrize("fehlt", ["schleife", "zweiter"])
def test_fehlt_eine_messung_ist_es_offen(fehlt):
    messungen = [*paar(A, 10, 10), *(m for m in paar(B, None, 20) if m.ausfuehrer != fehlt)]
    ergebnis = vergleich([A, B], messungen)
    assert ergebnis["urteil"] == "offen" and any("aufgabe-b" in g for g in ergebnis["gruende"])
    assert len(ergebnis["tabelle"]) == 4            # die Lücke ist zu sehen


@pytest.mark.parametrize("anders", [{"trocken": True}, {"zustand": "abgelehnt"}, {"zustand": "ungewiss"}])
def test_was_nichts_belegt_macht_das_urteil_offen(anders):
    messungen = [*paar(A, 10, 10), gemessen(B, "schleife", False, **anders), gemessen(B, "zweiter")]
    assert vergleich([A, B], messungen)["urteil"] == "offen"


def test_bei_mehreren_messungen_gilt_die_letzte():
    trocken = gemessen(B, "zweiter", False, trocken=True)
    assert vergleich([A, B], [trocken, *paar(A, 10, 10), *paar(B, None, 20)])["urteil"] == "besser"
    assert vergleich([A, B], [*paar(A, 10, 10), *paar(B, None, 20), trocken])["urteil"] == "offen"


# --- Aufruf ---------------------------------------------------------------------------------


@pytest.fixture
def aufruf(monkeypatch, liste):
    """Ruft ``main`` mit zwei echten Aufgaben und einem Beispiel. Ohne ``klient`` darf nichts hinausgehen."""
    monkeypatch.setattr(rahmen, "ABFRAGE_S", 0.0)
    for name in ("PORT", "BRAIN_URL", "MODELL", "MIKROFON", "TASTE", "BEDENKZEIT", "SCHLUESSEL_FILE"):
        monkeypatch.delenv(f"VIBEMIND_SPRACHE_{name}", raising=False)
    monkeypatch.setenv("VIBEMIND_SPRACHE_SCHLUESSEL", "k" * 32)
    monkeypatch.delenv("VIBEMIND_DESKTOP_AUSFUEHREN", raising=False)
    datei = liste([eintrag(), eintrag(id="aufgabe-b"), eintrag(id="beispiel-x", beispiel=True)])
    echtes_laden = laden
    monkeypatch.setattr(rahmen, "laden", lambda: echtes_laden(datei))

    def rufen(*angaben, klient=None, antworten=()):
        mensch = Mensch(*antworten)
        monkeypatch.setattr("builtins.input", mensch)
        monkeypatch.setattr(rahmen, "Klient", lambda url, schluessel: klient or pytest.fail("darf nichts senden"))
        code = rahmen.main(list(angaben))
        assert mensch.antworten == []
        return code

    return rufen


def test_ohne_echt_wird_nichts_gesendet(aufruf, capsys):
    assert aufruf() == 0
    aus = capsys.readouterr().out
    assert "aufgabe-a" in aus and "aufgabe-b" in aus and "Nichts gesendet" in aus
    assert "Beispiel" in next(z for z in aus.splitlines() if "beispiel-x" in z)


def test_nur_waehlt_eine_aufgabe(aufruf, capsys):
    assert aufruf("--nur", "aufgabe-b") == 0
    assert "aufgabe-a" not in capsys.readouterr().out
    assert aufruf("--nur", "gibt-es-nicht") == 2


@pytest.mark.parametrize("antwort", ["n", EOFError, KeyboardInterrupt])
def test_echt_braucht_ein_ausdrueckliches_ja(aufruf, capsys, antwort):
    klient = Klient()
    assert aufruf("--echt", klient=klient, antworten=["", "ok", antwort]) == 1
    aus = capsys.readouterr().out
    assert klient.verlauf == [] and "VIBEMIND_DESKTOP_AUSFUEHREN=1" in aus and "Nichts gesendet" in aus


def test_ein_ganzer_lauf_misst_jede_aufgabe_mit_beiden_und_schreibt_json(aufruf, monkeypatch, capsys, tmp_path):
    klient, datei, uhr = Klient(), tmp_path / "ergebnis.json", Uhr()
    klient.laeufe = [[stand("laeuft"), stand("laeuft"), stand()] for _ in range(6)]
    monkeypatch.setattr(rahmen, "time", SimpleNamespace(monotonic=uhr, sleep=uhr.warten))
    monkeypatch.setattr(rahmen, "ABFRAGE_S", 0.5)
    je_messung = ["j", "j", "0"]
    a_schleife_nicht = ["j", "n", "1"]
    code = aufruf("--echt", "--ausgabe", str(datei), klient=klient,
                  antworten=["j", *a_schleife_nicht, *je_messung * 5])
    assert code == 0
    assert [ausfuehrer for _, ausfuehrer in klient.auftraege] == ["schleife", "zweiter"] * 3
    daten = json.loads(datei.read_text(encoding="utf-8"))
    assert len(daten["messungen"]) == 6 and daten["messungen"][0]["eingriffe"] == 1
    assert daten["urteil"] == "besser" and len(daten["tabelle"]) == 6
    assert {m["dauer_s"] for m in daten["messungen"]} == {1.0}
    aus = capsys.readouterr().out
    assert "Urteil:" in aus and "zählt nie" in next(z for z in aus.splitlines() if z.startswith("beispiel-x"))


def test_eine_einzelne_aufgabe_reicht_nicht_fuer_ein_urteil(aufruf, capsys):
    assert aufruf("--echt", "--nur", "aufgabe-a", klient=Klient(), antworten=["j", *["j", "j", "0"] * 2]) == 0
    aus = capsys.readouterr().out
    assert "Urteil: offen" in aus and "aufgabe-b" in aus


def test_ohne_frage_steht_kein_eingriff_in_der_tabelle(aufruf, capsys):
    klient = Klient([stand(trocken=True)], [stand(trocken=True)])
    assert aufruf("--echt", "--nur", "aufgabe-a", klient=klient, antworten=["j", "j", "j"]) == 0
    zeile = next(z for z in capsys.readouterr().out.splitlines() if z.startswith("aufgabe-a  "))
    assert re.search(r" s +- +ohne Wert: Trockenlauf", zeile)


@pytest.mark.parametrize("lauf, antworten", [
    (LeitstelleWeg("TimeoutError"), ["j", "j"]),
    (LeitstelleWeg("URLError", ungewiss=False), ["j"]),
    ([stand("fehlgeschlagen", grund="reagiert_nicht")], ["j"]),
])
def test_ist_das_ende_nicht_sicher_startet_keine_weitere_aufgabe(aufruf, capsys, lauf, antworten):
    klient = Klient(lauf)
    assert aufruf("--echt", klient=klient, antworten=["j", *antworten]) == 1
    assert len(klient.auftraege) == 1 and "Urteil: offen" in capsys.readouterr().out


def test_nach_einer_ablehnung_geht_es_weiter(aufruf):
    klient = Klient(LeitstelleSagtNein("voll"))
    assert aufruf("--echt", "--nur", "aufgabe-a", klient=klient, antworten=["j", "j", "j", "j", "0"]) == 0
    assert len(klient.auftraege) == 2


@pytest.mark.parametrize("abbruch", [EOFError, KeyboardInterrupt])
def test_ein_abbruch_mittendrin_behaelt_was_gemessen_ist(aufruf, capsys, tmp_path, abbruch):
    datei = tmp_path / "ergebnis.json"
    code = aufruf("--echt", "--ausgabe", str(datei), klient=Klient(), antworten=["j", "j", "j", "0", abbruch])
    assert code == 1 and "Urteil: offen" in capsys.readouterr().out
    assert len(json.loads(datei.read_text(encoding="utf-8"))["messungen"]) == 1


def test_eine_vorhandene_ausgabe_wird_nicht_ueberschrieben(aufruf, tmp_path):
    datei = tmp_path / "ergebnis.json"
    datei.write_text("alt", encoding="utf-8")
    assert aufruf("--echt", "--ausgabe", str(datei)) == 2
    assert aufruf("--echt", "--ausgabe", str(tmp_path / "fehlt" / "e.json")) == 2
    assert datei.read_text(encoding="utf-8") == "alt"


def test_ausgabe_ohne_echt_ist_ein_falscher_aufruf(aufruf):
    with pytest.raises(SystemExit) as ende:
        aufruf("--ausgabe", "e.json")
    assert ende.value.code == 2


def test_ohne_schluessel_wird_gar_nicht_erst_gefragt(aufruf, monkeypatch, capsys):
    monkeypatch.setenv("VIBEMIND_SPRACHE_SCHLUESSEL", "")
    assert aufruf("--echt") == 2
    assert "VIBEMIND_SPRACHE_SCHLUESSEL" in capsys.readouterr().err


def test_eine_kaputte_liste_ist_ein_satz_und_2(aufruf, monkeypatch, capsys):
    monkeypatch.setattr(rahmen, "laden", lambda: (_ for _ in ()).throw(ValueError("Eintrag 1, Feld id: fehlt.")))
    assert aufruf() == 2
    assert capsys.readouterr().err == "Eintrag 1, Feld id: fehlt.\n"
