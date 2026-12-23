"""Pruefseite, Karte "Vorgemerkt" (22.12.2026): Geruest ueber dem Chat, karte.json, das Ja des Betreibers, dazu
"Verbessern" nur mit gesehenen Wuenschen. Ohne Datenbank: daten.* sind die Attrappen aus test_oberflaeche_werkbank; die
letzten Tests gehen von der Seite bis in ein Wegwerf-Postgres (nur mit MARKETING_TEST_PG_BIN), dessen Weg wie unter
Windows aus jedem LF ein CRLF macht. Firmen, Videos und Texte sind erfunden."""
from __future__ import annotations

import html
import json
import re
from html.parser import HTMLParser

import pytest

from spaces.marketing.api import oberflaeche
from spaces.marketing.api import werkbank as werkbank_api
from spaces.marketing.api.oberflaeche import daten, huelle, werkbank_abgabe, werkbank_karte, werkbank_pruefen
from spaces.marketing.tests.test_chat_werkbank import _chat, werk  # noqa: F401 (Fixture werk)
from spaces.marketing.tests.test_migration_118 import _OHNE_PG, _Sitzung, _warte_bis, pg  # noqa: F401 (Fixture pg)
from spaces.marketing.tests.test_oberflaeche_werkbank import (  # noqa: F401 (Fixtures a, c)
    AID, C, FREMD, H, KEY, _get, _post, a, c)

SEITE = f"/oberflaeche/werkbank/{AID}"
KARTE, JA, VERBESSERN = f"{SEITE}/karte.json", f"{SEITE}/karte/ja", f"{SEITE}/verbessern"
EN = {**H, "cookie": "mk_firma=alpha; sprache=en"}
GEAENDERT = "Inzwischen hat sich etwas geändert. Bitte sieh die Karte noch einmal an."
BELEGT = "Gerade wird an diesem Video gearbeitet. Bitte versuch es gleich noch einmal."
ANDERER = ("In Szene {nr} ist inzwischen ein anderer Wunsch gespeichert. Sieh ihn dir an und drück dann noch einmal "
           "„Verbessern“.")
BOESE = '<b>„Ä“ & "x"</b>'


def _vorgemerkt(*szenen: tuple, gesendet: bool = False) -> dict:
    """Wie pult_vorgemerkt: szenen als (nr, kurz, wunsch, ton); alle nennt jede Szene."""
    zeilen = [{"nr": nr, "kurz": kurz, "wunsch": wunsch, "ton": ton} for nr, kurz, wunsch, ton in szenen]
    return {"marke": "m-1", "gesendet": gesendet, "szenen": [z for z in zeilen if z["wunsch"] or z["ton"]],
            "alle": [{"nr": z["nr"], "wunsch": z["wunsch"]} for z in zeilen]}


@pytest.fixture
def k(monkeypatch, a):  # noqa: F811
    """Attrappe a, dazu die zwei Wege der Karte: k.vorgemerkt ist die Antwort, k.ergebnis die des Anwendens."""
    a.vorgemerkt = _vorgemerkt((1, "Der Teig ruht", "kürzer", False), (2, "Im Ofen", None, False),
                               (3, "Anschnitt", None, True))
    a.ergebnis = {"ok": True, "szenen": 2}

    def weg(name, holen):
        def f(*werte):
            a.aufrufe.append((name, *werte))
            if name in a.fehler:
                raise a.fehler[name]
            return holen()
        monkeypatch.setattr(daten, name, f, raising=False)
    weg("werk_vorgemerkt", lambda: a.vorgemerkt)
    weg("werk_vorgemerkt_anwenden", lambda: a.ergebnis)
    return a


def _ja(c, koerper=None, csrf=True, kopf=None, pfad=JA):  # noqa: F811
    return c.post(pfad, headers={**(H if kopf is None else kopf), **C,
                                 **({"X-CSRF": huelle.csrf_marke()} if csrf else {})},
                  content=json.dumps({"marke": "m-1"} if koerper is None else koerper))


def _karte_tag(t: str) -> str:
    return re.search(r'<section class="chat-karte"[^>]*>', t).group(0)


# --- Geruest auf der Seite ---------------------------------------------------------------------------------------

def test_karte_nur_auf_der_pruefseite_eines_offenen_videos(c, k):
    t = _get(c, SEITE).text
    tag = _karte_tag(t)
    assert t.count("data-karte=") == 1 and f'data-karte="{KARTE}"' in tag and f'data-ja="{JA}"' in tag
    assert f'data-csrf="{huelle.csrf_marke()}"' in tag and tag.endswith(" hidden>") and KEY not in t
    aside = t[t.index('<aside class="chat-leiste"'):]
    karte = aside[aside.index("<section"):aside.index("<vm-chat")]
    assert karte.endswith("</section>") and "Vorgemerkt" in karte
    assert '<button type="button" class="karte-ja">Ja, anwenden</button>' in karte
    assert not k.von("werk_vorgemerkt")                       # die Seite selbst liest nichts Vorgemerktes
    en = c.get(SEITE, headers=EN).text
    assert ">Noted</h2>" in en and ">Yes, apply</button>" in en and "Vorgemerkt" not in en
    assert "chat-karte" not in _get(c, "/oberflaeche/werkbank").text
    assert "chat-karte" not in _get(c, "/oberflaeche/marke").text
    for stand in ("abgebrochen", "fehler", "abgelaufen", "fertig"):
        k.stand = stand
        assert "chat-karte" not in _get(c, SEITE).text, stand
    k.stand, k.gesendet = "werkbank", True
    assert "chat-karte" not in _get(c, SEITE).text
    k.gesendet, k.werk = False, {}                            # der Auftrag steht in der Liste, hat aber noch kein Werk
    t = _get(c, SEITE)
    assert t.status_code == 200 and "chat-karte" not in t.text


def test_stil_nur_die_zeilen_rollen_und_das_chatfenster_weicht():
    stil = huelle.STIL
    regel = re.search(r"(?m)^\.chat-karte \{([^}]*)\}", stil).group(1)
    assert "max-height: max(40vh, " in regel and "flex-direction: column" in regel
    zeilen = re.search(r"(?m)^\.chat-karte \.karte-zeilen \{([^}]*)\}", stil).group(1)
    assert "overflow-y: auto" in zeilen and "flex: 0 1 auto" in zeilen
    assert ".chat-karte[hidden], .mit-chat.zu .chat-karte { display: none; }" in stil


def test_saetze_des_skripts_stehen_im_geruest(c, k):
    """Das Skript kennt keinen Satz: Sperren, Fehler und Anfuehrungszeichen kommen in der Sprache der Seite mit."""
    tag = _karte_tag(_get(c, SEITE).text)
    assert ('data-t-w="Auf der Seite steht noch ein Wunsch, der nicht gespeichert ist. '
            'Drück erst „Wünsche speichern“."') in tag
    assert 'data-t-t="Auf der Seite steht noch ein eigener Text. Drück dort „Verbessern“ oder nimm ihn zurück."' in tag
    assert 'data-t-wunsch="„{wunsch}“"' in tag
    assert 'data-t-geaendert="Inzwischen hat sich etwas geändert. Bitte sieh die Karte noch einmal an."' in tag
    assert 'data-t-c="Im Chat steht noch Text, der nicht abgeschickt ist.' in tag
    assert 'data-t-cf="Deine Bitte im Chat kam nicht an.' in tag
    en = c.get(SEITE, headers=EN).text
    tag = _karte_tag(en)
    assert 'data-t-w="There is an unsaved wish on the page. Press “Save wishes” first."' in tag
    assert 'data-t-t="There is a text of your own on the page. Press “Improve” there or undo it."' in tag
    assert 'data-t-c="There is text in the chat that has not been sent.' in tag
    assert 'data-t-cf="Your message in the chat did not go through.' in tag
    assert "Now saved: “{wunsch}”. Saving your text replaces it." in en and "The saved wish was withdrawn." in en


def test_skript_der_karte_nur_mit_karte(c, k):
    tag = f'<script src="{werkbank_karte.SKRIPT}" defer></script>'
    t = _get(c, SEITE).text
    assert t.count(tag) == 1 and t.index("/werkbank/pruefen.js") < t.index(tag)       # pruefen.js hoert dann schon zu
    k.gesendet = True
    assert tag not in _get(c, SEITE).text
    r = _get(c, werkbank_karte.SKRIPT)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    assert r.headers["cache-control"] == "no-cache" and r.headers["x-content-type-options"] == "nosniff"
    assert c.get(werkbank_karte.SKRIPT).status_code == 401
    for verboten in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", ".style", "http:",
                     "https:", "console.", "setInterval"):
        assert verboten not in r.text, verboten


# --- karte.json --------------------------------------------------------------------------------------------------

def test_karte_json_zeilen_kosten_marken(c, k):
    k.vorgemerkt = _vorgemerkt((1, BOESE, "A\n" + BOESE, False), (2, "Im Ofen", None, False), (3, None, None, True))
    r = _get(c, KARTE)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    m = werkbank_pruefen.text_marke
    assert r.json() == {
        "marke": "m-1",
        "zeilen": [{"nr": 1, "titel": BOESE, "text": "A\n" + BOESE, "ton": False},
                   {"nr": 3, "titel": "", "text": "Nur Ton neu", "ton": True}],
        "kosten": "2 Szenen werden neu gesprochen, das kann Geld kosten.", "grenze": "",
        "entwuerfe": [{"nr": 1, "wunsch": "A\n" + BOESE, "marke": m("A\r\n" + BOESE)},
                      {"nr": 2, "wunsch": "", "marke": m(None)}, {"nr": 3, "wunsch": "", "marke": m("")}]}
    assert k.von("werk_vorgemerkt") == [("alpha", AID)] and not k.schreibend() - {"werk_vorgemerkt"}
    en = c.get(KARTE, headers=EN).json()
    assert en["zeilen"][1]["text"] == "Voice only, again"
    assert en["kosten"] == "2 scenes will be spoken again, this can cost money."


def test_karte_json_marke_wie_im_versteckten_feld_der_seite(c, k):
    """entwuerfe[].marke ist der Wert, den die Pruefseite als ws-{nr} traegt."""
    k.werk["szenen"][0]["wunsch_entwurf"] = "A\r\nB"
    k.vorgemerkt = _vorgemerkt((1, "Der Teig ruht", "A\nB", False))
    marke = _get(c, KARTE).json()["entwuerfe"][0]["marke"]
    assert f'name="ws-1" value="{marke}"' in _get(c, SEITE).text


def test_karte_json_leer_und_gesendet_ohne_zeilen(c, k):
    k.vorgemerkt = _vorgemerkt((1, "Eins", None, False))
    leer = _get(c, KARTE).json()
    assert leer["zeilen"] == [] and leer["kosten"] == leer["grenze"] == "" and len(leer["entwuerfe"]) == 1
    k.vorgemerkt = _vorgemerkt((1, "Eins", "kürzer", True), gesendet=True)
    zu = _get(c, KARTE).json()
    assert zu["zeilen"] == [] and zu["kosten"] == zu["grenze"] == "" and zu["entwuerfe"][0]["wunsch"] == "kürzer"


def test_einzahl_und_tagesgrenze(c, k, monkeypatch):
    """Ob die Grenze heute erreicht ist, liest tagesgrenze_heute (dort geprueft) aus demselben daten.werk."""
    monkeypatch.setattr(werkbank_pruefen, "tagesgrenze_heute", lambda d: (d.get("werkbank") or {}).get("probe"))
    k.vorgemerkt = _vorgemerkt((3, "Anschnitt", None, True))
    d = _get(c, KARTE).json()
    assert d["kosten"] == "1 Szene wird neu gesprochen, das kann Geld kosten." and d["grenze"] == ""
    k.zaehler = {"probe": 40}
    assert _get(c, KARTE).json()["grenze"] == (
        "Die Tagesgrenze fürs Sprechen ist heute erreicht; die Szenen warten bis morgen.")
    en = c.get(KARTE, headers=EN).json()
    assert en["kosten"] == "1 scene will be spoken again, this can cost money."
    assert en["grenze"] == "Today's speaking limit is reached; the scenes wait until tomorrow."


def test_wunsch_und_vermerk_eine_zeile(c, k):
    k.vorgemerkt = _vorgemerkt((3, "Anschnitt", "heller", True))
    d = _get(c, KARTE).json()
    assert d["zeilen"] == [{"nr": 3, "titel": "Anschnitt", "text": "heller", "ton": False}]
    assert d["kosten"].startswith("1 Szene ")


def test_karte_json_nur_mit_zugang(c, k):
    assert c.get(KARTE, headers=C).status_code == 401
    assert _get(c, KARTE.replace(AID, "kein-auftrag")).status_code == 404
    assert not k.von("werk_vorgemerkt")


# --- Das Ja ------------------------------------------------------------------------------------------------------

def test_ja_ohne_anmeldung_oder_csrf_ruft_nichts(c, k):
    assert _ja(c, kopf={}).status_code == 401
    assert _ja(c, csrf=False).status_code == 403
    assert _ja(c, kopf={**H, "X-CSRF": "falsch"}, csrf=False).status_code == 403
    assert _ja(c, kopf={**H, "Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert _ja(c, pfad=JA.replace(AID, "kein-auftrag")).status_code == 404
    for koerper in ({}, {"marke": ""}, {"marke": " "}, {"marke": None}, {"marke": 5}, {"marke": "x" * 65}, ["m-1"]):
        assert _ja(c, koerper).status_code == 422, koerper
    assert not k.von("werk_vorgemerkt_anwenden")


def test_ja_reicht_die_marke_durch_und_nennt_das_ziel(c, k):
    r = _ja(c, {"marke": "m-1", "mandant": "beta", "firma": "beta"})     # die Firma kommt nie aus dem Koerper
    assert r.status_code == 200 and r.json() == {"ziel": f"{SEITE}?m=verbessern&n=2"}
    assert k.von("werk_vorgemerkt_anwenden") == [("alpha", AID, "m-1")]
    assert "2 Szenen werden neu gebaut." in _get(c, r.json()["ziel"]).text


def test_geaendert_409_mit_satz(c, k):
    for grund, satz in (("geaendert", GEAENDERT), ("leer", GEAENDERT), ("belegt", BELEGT)):
        k.ergebnis = {"ok": False, "grund": grund}
        r = _ja(c)
        assert r.status_code == 409 and r.json() == {"grund": satz}, grund
    en = c.post(JA, headers={**EN, "X-CSRF": huelle.csrf_marke()}, json={"marke": "m-1"})
    assert en.json() == {"grund": "This video is being worked on right now. Please try again in a moment."}
    for satz in (werkbank_api.GESENDET_SATZ, werkbank_api.BEENDET_SATZ):
        k.fehler["werk_vorgemerkt_anwenden"] = daten.DatenFehler("abgelehnt", satz, 409)
        r = _ja(c)
        assert r.status_code == 409 and r.json() == {"grund": "Dieses Video lässt sich nicht mehr ändern."}


def test_ja_datenbank_lehnt_ab_oder_ist_weg_503(c, k):
    k.fehler["werk_vorgemerkt_anwenden"] = daten.DatenFehler("abgelehnt", "118: Szene 3 liess sich nicht", 422)
    r = _ja(c)
    assert r.status_code == 503 and "118" not in r.text and r.json()["grund"]
    k.fehler["werk_vorgemerkt_anwenden"] = daten.DatenFehler("nicht_erreichbar")
    r = _ja(c)
    assert r.status_code == 503 and r.json()["grund"]
    k.fehler.clear()
    k.ergebnis = {}                                           # unbekannte Antwort ist kein Erfolg
    assert _ja(c).status_code == 503


def test_fremde_firma_404(c, monkeypatch):
    """Bis in die Pult-Route: der Auftrag gehoert beta, in der Sitzung steht alpha."""
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    monkeypatch.setenv(daten.PULT_ENV, "pult")
    monkeypatch.setattr(daten, "firmen", lambda: [{"id": "alpha", "name": "Alpha", "aktiv": True}])
    monkeypatch.setattr(werkbank_api, "_lesen_einer", lambda bauen: bauen() and {"mandant": "beta"})
    monkeypatch.setattr(werkbank_api, "_schreiben", lambda bauen: pytest.fail("nichts schreiben"))
    r = _get(c, KARTE.replace(AID, FREMD))
    assert r.status_code == 404 and r.json()["grund"] and "beta" not in r.text
    r = _ja(c, pfad=JA.replace(AID, FREMD))
    assert r.status_code == 404 and r.json()["grund"] and "beta" not in r.text


def test_ohne_118_ist_die_karte_503_und_die_seite_200(c, a, monkeypatch):
    monkeypatch.setenv(daten.PULT_ENV, "pult")

    def lesen(sql, *_, **__):
        if "video_vorgemerkt" in sql:
            raise RuntimeError("psql failed: ERROR:  function marketing.video_vorgemerkt(uuid) does not exist")
        return {"mandant": "alpha", "stand": "werkbank", "gesendet": False}
    monkeypatch.setattr("spaces.marketing.sync._db.query_one", lesen)
    r = _get(c, KARTE)
    assert r.status_code == 503 and set(r.json()) == {"grund"} and "psql" not in r.text
    seite = _get(c, SEITE)
    assert seite.status_code == 200 and 'id="wb-abgabe"' in seite.text
    assert _karte_tag(seite.text).endswith(" hidden>")


def test_daten_der_karte_rufen_die_pult_routen(monkeypatch):
    monkeypatch.delenv(daten.PULT_ENV, raising=False)
    gesehen = []
    monkeypatch.setattr(werkbank_api, "pult_vorgemerkt", lambda **w: gesehen.append(w) or {"marke": "m"})
    monkeypatch.setattr(werkbank_api, "pult_vorgemerkt_anwenden", lambda **w: gesehen.append(w) or {"ok": True})
    assert daten.werk_vorgemerkt("alpha", AID) == {"marke": "m"}
    assert daten.werk_vorgemerkt_anwenden("alpha", AID, "m") == {"ok": True}
    assert gesehen == [{"aid": AID, "mandant": "alpha", "x_pult_key": ""},
                       {"aid": AID, "x_pult_key": "",
                        "payload": {"mandant": "alpha", "von": daten.VON, "marke": "m"}}]


# --- Verbessern wendet nur Gesehenes an --------------------------------------------------------------------------

def _drei(a):  # noqa: F811
    """Drei Szenen, Szene 2 mit gespeichertem Wunsch."""
    a.werk.update({"gliederung_stand": "text_ok", "szenen": [
        {"nr": 1, "stand": "fertig", "fassung": 1, "sprechtext": "Alt eins.", "text_selbst_fassung": None},
        {"nr": 2, "stand": "text_ok", "fassung": 1, "sprechtext": "Alt zwei.", "text_selbst_fassung": None,
         "wunsch_entwurf": "kürzer"},
        {"nr": 3, "stand": "fertig", "fassung": 1, "sprechtext": "Alt drei.", "text_selbst_fassung": None}]})


class _Felder(HTMLParser):
    """Was ein Browser aus form#wb-abgabe schickt: versteckte Felder und Textfelder (Zeilenenden CRLF)."""

    def __init__(self, t: str):
        super().__init__()
        self.werte, self.drin, self.name = {}, False, None
        self.feed(t)

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == "form":
            self.drin = d.get("id") == "wb-abgabe"
        elif self.drin and tag == "input" and d.get("type") == "hidden":
            self.werte[d["name"]] = d["value"]
        elif self.drin and tag == "textarea":
            self.name = d["name"]
            self.werte[self.name] = ""

    def handle_endtag(self, tag):
        self.drin = self.drin and tag != "form"
        self.name = None if tag == "textarea" else self.name

    def handle_data(self, data):
        if self.name:
            self.werte[self.name] += data.replace("\n", "\r\n")


def _geladen(c, seite=SEITE, kopf=None) -> dict:  # noqa: F811
    r = c.get(seite, headers=kopf or {**H, **C})
    assert r.status_code == 200
    return _Felder(r.text).werte


def test_verbessern_nimmt_keinen_ungesehenen_wunsch_mit(c, a):  # noqa: F811
    _drei(a)
    form = _geladen(c)
    a.werk["szenen"][0]["wunsch_entwurf"] = "aus dem Chat " + BOESE
    a.werk["szenen"][1]["wunsch_entwurf"] = "kürzer\nund lauter"
    r = _post(c, VERBESSERN, {**form, "t-1": "Mein <i>eins</i>.", "w-3": "heller"})
    assert r.status_code == 409 and not a.schreibend()
    t = r.text
    assert ANDERER.format(nr=1) in t and ANDERER.format(nr=2) in t and ANDERER.format(nr=3) not in t
    assert html.escape("aus dem Chat " + BOESE) in t and "<b>" not in t and "kürzer\nund lauter</textarea>" in t
    assert ">Mein &lt;i&gt;eins&lt;/i&gt;.</textarea>" in t and ">heller</textarea>" in t   # Getipptes zum Kopieren
    assert "Verbindung" not in t                             # nichts ist abgebrochen
    en = c.post(VERBESSERN, headers=EN, data=form, follow_redirects=False)
    assert en.status_code == 409
    assert "Scene 1 now has a different saved wish. Have a look and then press “Improve” again." in en.text


def test_verbessern_geleertes_feld_und_neue_szene_zaehlen_als_ungesehen(c, a):  # noqa: F811
    _drei(a)
    form = _geladen(c)
    a.werk["szenen"][1]["wunsch_entwurf"] = "inzwischen anders"
    r = _post(c, VERBESSERN, {**form, "w-2": ""})            # geleert wurde "kürzer", nicht der neue
    assert r.status_code == 409 and ANDERER.format(nr=2) in r.text and not a.schreibend()
    a.werk["szenen"][1]["wunsch_entwurf"] = "kürzer"
    a.werk["szenen"].append({"nr": 4, "stand": "geplant", "wunsch_entwurf": "aus dem Chat"})
    r = _post(c, VERBESSERN, form)                           # Szene 4 gab es auf der Seite noch nicht
    assert r.status_code == 409 and ANDERER.format(nr=4) in r.text and not a.schreibend()


def test_verbessern_ersetzt_ungesehenen_durch_getippten(c, a):  # noqa: F811
    _drei(a)
    form = _geladen(c)
    a.werk["szenen"][0]["wunsch_entwurf"] = "aus dem Chat"
    a.verbessert = 2
    r = _post(c, VERBESSERN, {**form, "w-1": "ruhiger"})
    assert r.status_code == 303 and r.headers["location"].endswith("?m=verbessern&n=2")
    assert a.von("werk_wunsch_entwurf") == [("alpha", AID, 1, "ruhiger")]
    assert a.von("werk_verbessern") == [("alpha", AID, {1: "ruhiger", 2: "kürzer", 3: ""})]


def test_verbessern_wie_bisher_wenn_alles_gezeigt_war(c, a):  # noqa: F811
    _drei(a)
    a.verbessert = 1
    r = _post(c, VERBESSERN, {**_geladen(c), "w-2": "", "t-2": "Mein zwei.", "w-3": "heller"})
    assert r.status_code == 303 and r.headers["location"].endswith("?m=verbessern&n=2")
    assert a.von("werk_wunsch_entwurf") == [("alpha", AID, 2, ""), ("alpha", AID, 3, "heller")]
    assert a.von("werk_text_selbst") == [("alpha", AID, 2, "Mein zwei.", 1)]
    assert a.von("werk_verbessern") == [("alpha", AID, {1: "", 2: "", 3: "heller"})]


def test_wuensche_speichern_bleibt_ohne_die_neue_regel(c, a):  # noqa: F811
    _drei(a)
    form = _geladen(c)
    a.werk["szenen"][0]["wunsch_entwurf"] = "aus dem Chat"
    r = _post(c, f"{SEITE}/wuensche", {**form, "w-3": "heller"})
    assert r.status_code == 303 and a.von("werk_wunsch_entwurf") == [("alpha", AID, 3, "heller")]


def test_verbessern_nach_abgelehntem_speichern(c, a):  # noqa: F811
    """Stand vorher nichts, bleibt die Szene draussen und der Rest laeuft wie bisher. Stand dort ein anderer Wunsch,
    muss weiter der getippte dastehen: der ersetzte wird nie an seiner Stelle angewendet."""
    _drei(a)
    a.fehler["werk_wunsch_entwurf"] = daten.DatenFehler("abgelehnt", "nein")
    r = _post(c, VERBESSERN, {**_geladen(c), "w-1": "ruhiger"})
    assert r.status_code == 409 and ">ruhiger</textarea>" in r.text
    assert a.von("werk_verbessern") == [("alpha", AID, {1: "", 2: "kürzer", 3: ""})]
    a.aufrufe.clear()
    _post(c, VERBESSERN, {**_geladen(c), "w-2": "länger"})
    assert a.von("werk_verbessern") == [("alpha", AID, {1: "", 2: "länger", 3: ""})]


def test_verbessern_zweiter_vergleich_zeigt_die_szenen_in_der_sprache_der_seite(c, a):  # noqa: F811
    """Was die Datenbank unter ihrer Sperre fand: je Szene der neue Wunsch, der getippte zum Kopieren. Ist der erwartete
    Wunsch weg, hat sich die Szene geaendert."""
    _drei(a)
    a.fehler["werk_verbessern"] = daten.DatenFehler("abgelehnt", ANDERER.format(nr=1), 409, {
        "ok": False, "grund": "geaendert",
        "szenen": [{"nr": 1, "wunsch": "neu " + BOESE}, {"nr": 2, "wunsch": None}, {"nr": 3, "wunsch": "dazu"}]})
    form = {**_geladen(c), "w-1": "ruhiger", "w-2": "länger"}
    r = _post(c, VERBESSERN, form)
    assert r.status_code == 409 and "neu gebaut" not in r.text and "Das ganze Video" not in r.text
    t = r.text
    assert ANDERER.format(nr=1) in t and ANDERER.format(nr=3) in t and ANDERER.format(nr=2) not in t
    assert html.escape("neu " + BOESE) in t and "<b>" not in t and ">dazu</textarea>" in t
    assert ">ruhiger</textarea>" in t and ">länger</textarea>" in t and "hat sich inzwischen geändert" in t
    en = c.post(VERBESSERN, headers=EN, data={"csrf": huelle.csrf_marke(), **form}, follow_redirects=False).text
    assert "Scene 1 now has a different saved wish." in en and "Scene 3 now has a different saved wish." in en
    assert "In Szene" not in en


def test_verbessern_belegt_in_der_sprache_der_seite(c, a):  # noqa: F811
    _drei(a)
    a.fehler["werk_verbessern"] = daten.DatenFehler("abgelehnt", BELEGT, 409, {"ok": False, "grund": "belegt"})
    form = _geladen(c)
    r = _post(c, VERBESSERN, form)
    assert r.status_code == 409 and r.text.count(BELEGT) == 1 and "neu gebaut" not in r.text
    assert "Inzwischen anders entschieden" not in r.text
    en = c.post(VERBESSERN, headers=EN, data={"csrf": huelle.csrf_marke(), **form}, follow_redirects=False)
    assert en.status_code == 409 and BELEGT not in en.text and "This video is being worked on right now." in en.text


def test_zurueckgehaltenes_leeren_hat_einen_eigenen_satz(c, a):  # noqa: F811
    _drei(a)
    form = _geladen(c)
    a.werk["szenen"][0]["wunsch_entwurf"] = "aus dem Chat"
    r = _post(c, VERBESSERN, {**form, "w-2": "", "w-3": "heller"})
    assert r.status_code == 409 and not a.schreibend()
    zwei, drei = (r.text.split(f"<h2>Szene {nr}</h2>")[1].split("</section>")[0] for nr in (2, 3))
    assert "Der Wunsch ist noch nicht gelöscht." in zwei and "Noch nicht gespeichert." not in zwei
    assert "Noch nicht gespeichert." in drei and "gelöscht" not in drei
    en = c.post(VERBESSERN, headers=EN, data={"csrf": huelle.csrf_marke(), **form, "w-2": ""}, follow_redirects=False)
    assert "The wish has not been deleted yet." in en.text


def test_erwartet_nimmt_den_gespeicherten_text_woertlich():
    """Nur die Datenbankseite vereinheitlicht: ein gespeicherter Wunsch geht unveraendert als erwartet mit."""
    roh = "A  \r\nB"
    d = {"werk": {"szenen": [{"nr": 1, "stand": "fertig", "wunsch_entwurf": roh}]}}
    form = {"w-1": "A  \r\nB", "ws-1": werkbank_pruefen.text_marke(roh)}
    plan = werkbank_abgabe.planen(form, d, AID, True, "de")
    assert plan.handlungen == [] and plan.posten == [] and plan.erwartet == {1: roh}


# --- Texte -------------------------------------------------------------------------------------------------------

def test_texte_de_und_en_vollstaendig():
    assert werkbank_karte in oberflaeche.MODULE_MIT_TEXTEN
    de, en = werkbank_karte.TEXTE["de"], werkbank_karte.TEXTE["en"]
    assert set(de) == set(en) and all(str(x).strip() for x in (*de.values(), *en.values()))
    for satz in ("Vorgemerkt", "Nur Ton neu", "Ja, anwenden", GEAENDERT, BELEGT,
                 "{n} Szenen werden neu gesprochen, das kann Geld kosten."):
        assert satz in de.values(), satz
    for satz in ("Noted", "Voice only, again", "Yes, apply",
                 "Something has changed in the meantime. Please check the card again."):
        assert satz in en.values(), satz
    for s in ("de", "en"):                       # auf der Karte heisst es wie der Knopf der Seite
        assert werkbank_karte.TEXTE[s]["nur_ton"] == werkbank_pruefen.TEXTE[s]["ton_neu"]
    assert werkbank_pruefen.TEXTE["de"]["e_ungesehen"] == ANDERER == werkbank_api.ANDERER_WUNSCH_SATZ
    assert werkbank_pruefen.TEXTE["de"]["e_belegt"] == BELEGT == werkbank_api.BELEGT_SATZ


# --- Von der Seite bis ins Wegwerf-Postgres ----------------------------------------------------------------------

FIRMA_A = {**H, "cookie": "mk_firma=firma-a"}


@pytest.fixture
def seite(werk, monkeypatch):  # noqa: F811
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    return f"/oberflaeche/werkbank/{werk}"


def _ab(c, pfad, werte):  # noqa: F811
    return c.post(pfad, headers=FIRMA_A, data={"csrf": huelle.csrf_marke(), **werte}, follow_redirects=False)


def _staende(pg, aid) -> str:  # noqa: F811
    return pg.ausfuehren("\\pset tuples_only on\n\\pset format unaligned\n"
                         f"SELECT string_agg(stand, ',' ORDER BY nr) FROM marketing.video_szenen "
                         f"WHERE auftrag = '{aid}';").strip()


@pytest.fixture
def cs():
    from fastapi.testclient import TestClient

    from spaces.marketing.api import server
    return TestClient(server.app)


@_OHNE_PG
@pytest.mark.parametrize("getippt", ["A\r\nB", "  A \r\n\r\nB\t\r\n", "Größer: 'so' \\ und\r\n\"zweite\" Zeile"])
def test_verbessern_mehrzeilig_ueber_windows(cs, seite, werk, pg, getippt):  # noqa: F811
    """Gespeichert steht CRLF in der Datenbank. Erst in einem Zug getippt und angewendet, dann gespeichert, neu
    geladen und angewendet: beides darf der Vergleich nicht ablehnen."""
    r = _ab(cs, f"{seite}/verbessern", {**_geladen(cs, seite, FIRMA_A), "w-1": getippt})
    assert r.status_code == 303 and r.headers["location"].endswith("&n=1"), r.text
    assert _ab(cs, f"{seite}/wuensche", {**_geladen(cs, seite, FIRMA_A), "w-2": getippt}).status_code == 303
    r = _ab(cs, f"{seite}/verbessern", _geladen(cs, seite, FIRMA_A))
    assert r.status_code == 303 and r.headers["location"].endswith("&n=1"), r.text
    assert _staende(pg, werk) == "geplant,geplant,fertig"


@_OHNE_PG
def test_verbessern_vergleicht_beim_anwenden_noch_einmal(cs, seite, werk, pg, monkeypatch):  # noqa: F811
    """Der Chat traegt ein, nachdem die Abgabe frisch gelesen hat: die Datenbank merkt es, nichts entsteht neu."""
    form = {**_geladen(cs, seite, FIRMA_A), "w-1": "ruhiger"}
    echt = daten.werk_verbessern

    def dazwischen(*werte):
        assert _chat(cs, "wuensche", {"szenen": [2], "wunsch": "aus dem Chat"}, aid=werk).json()["ok"] is True
        return echt(*werte)
    monkeypatch.setattr(daten, "werk_verbessern", dazwischen)
    r = _ab(cs, f"{seite}/verbessern", form)
    assert r.status_code == 409 and ANDERER.format(nr=2) in r.text and _staende(pg, werk) == "fertig,fertig,fertig"
    monkeypatch.setattr(daten, "werk_verbessern", echt)
    r = _ab(cs, f"{seite}/verbessern", form)                 # die alte Seite noch einmal: jetzt schon beim Planen
    assert r.status_code == 409 and ">aus dem Chat</textarea>" in r.text
    r = _ab(cs, f"{seite}/verbessern", _geladen(cs, seite, FIRMA_A))
    assert r.status_code == 303 and r.headers["location"].endswith("&n=2")
    assert _staende(pg, werk) == "geplant,geplant,fertig"


@_OHNE_PG
def test_verbessern_nimmt_nichts_mit_was_beim_warten_dazukommt(cs, seite, werk, pg, monkeypatch):  # noqa: F811
    """Das Werk ist gesperrt, "Verbessern" wartet darauf; dabei traegt der Chat einen Wunsch zu Szene 2 ein."""
    form = {**_geladen(cs, seite, FIRMA_A), "w-1": "ruhiger"}
    echt, andere = daten.werk_verbessern, []

    def gesperrt(*werte):
        andere.append(_Sitzung(pg, "BEGIN;\n"
                               f"SELECT 1 FROM marketing.video_werke WHERE auftrag = '{werk}' FOR UPDATE;\n"
                               "SELECT pg_sleep(3);\nSELECT 'erst=' || (marketing.video_wuensche_eintragen("
                               f"'{werk}', '{{2}}', 'aus dem Chat', false, NULL)->>'ok');\nCOMMIT;\n"))
        _warte_bis(pg, andere[0], 1, "query LIKE 'SELECT pg_sleep(%'")
        return echt(*werte)
    monkeypatch.setattr(daten, "werk_verbessern", gesperrt)
    try:
        r = _ab(cs, f"{seite}/verbessern", form)
    finally:
        for s in andere:
            s.join(60)
    assert "erst=true" in andere[0].aus, andere[0].aus
    assert r.status_code == 409 and ANDERER.format(nr=2) in r.text and ">aus dem Chat</textarea>" in r.text
    assert _staende(pg, werk) == "fertig,fertig,fertig"


@_OHNE_PG
def test_karte_und_ja_gegen_postgres(cs, seite, werk, pg):  # noqa: F811
    assert _chat(cs, "wuensche", {"szenen": [1], "wunsch": "A\nB"}, aid=werk).json()["ok"] is True
    alt = cs.get(f"{seite}/karte.json", headers=FIRMA_A).json()
    assert alt["zeilen"] == [{"nr": 1, "titel": alt["zeilen"][0]["titel"], "text": "A\nB", "ton": False}]
    assert alt["entwuerfe"][0]["marke"] == _geladen(cs, seite, FIRMA_A)["ws-1"] and len(alt["entwuerfe"]) == 3
    assert _chat(cs, "ton", {"szenen": [3]}, aid=werk).json()["ok"] is True

    def ja(marke):
        return cs.post(f"{seite}/karte/ja", headers={**FIRMA_A, "X-CSRF": huelle.csrf_marke()}, json={"marke": marke})
    r = ja(alt["marke"])
    assert r.status_code == 409 and r.json() == {"grund": GEAENDERT} and _staende(pg, werk) == "fertig,fertig,fertig"
    r = ja(cs.get(f"{seite}/karte.json", headers=FIRMA_A).json()["marke"])
    assert r.status_code == 200 and r.json() == {"ziel": f"{seite}?m=verbessern&n=2"}
    assert _staende(pg, werk) == "geplant,fertig,text_ok"
