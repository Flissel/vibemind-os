"""Tests der sieben Seiten: Auslieferung, nichts von aussen, nichts als HTML, kein Feld fuer Prozent oder Rang."""
from __future__ import annotations

import re
import warnings
from pathlib import Path

import pytest

with warnings.catch_warnings():
    # Neuere Starlette-Fassungen als die in requirements.txt gepinnte melden das beim Import.
    warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated")
    from fastapi.testclient import TestClient

from spaces.portfolio import dienst
from spaces.portfolio.dienst import SEITEN, WEB
from spaces.portfolio.tests.vorschau import vorschau_app

SEITEN_NAMEN = ("portfolio", "projekt", "eingang", "rangfolge", "hinweise", "fragen", "verwaltung")
NAVIGATION = ("/", "/eingang", "/rangfolge", "/hinweise", "/fragen", "/verwaltung")
# Skripte, die eine Seite zwischen gemeinsam.js und ihrem eigenen laedt (in dieser Reihenfolge).
DAZWISCHEN = {"eingang": ("/web/vm-chat.js", "/web/gespraech.js"), "fragen": ("/web/vm-chat.js",)}
VM_CHAT_IM_CHECKOUT = Path(__file__).resolve().parents[3] / "spaces" / "coding" / "seite" / "vm-chat.js"
SKRIPTE = tuple(d for d in SEITEN if d.endswith(".js"))
HTML = tuple(d for d in SEITEN if d.endswith(".html"))
HELFER = ("el", "melden", "zeit", "datum", "fehlerMit", "ruf", "versuchen", "laden")
ART = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
VORFUEHRUNG = "Vorführung: Die Bewertung kommt hier von einer festen Regel, nicht vom Agenten."


def _text(datei: str) -> str:
    return (WEB / datei).read_text(encoding="utf-8")


@pytest.fixture
def v():
    return TestClient(vorschau_app())


def _koepfe_stimmen(antwort) -> None:
    richtlinie = antwort.headers["content-security-policy"]
    assert "default-src 'self'" in richtlinie and "frame-ancestors 'none'" in richtlinie
    assert "unsafe" not in richtlinie
    assert antwort.headers["x-content-type-options"] == "nosniff"


def test_seiten_werden_ausgeliefert(v):
    assert len(SEITEN) == 17
    assert set(SEITEN) == {f"{n}.html" for n in SEITEN_NAMEN} | {f"{n}.js" for n in SEITEN_NAMEN} | {
        "gemeinsam.js", "gespraech.js", "stil.css"}
    assert "Portfolio" in v.get("/").text
    for weg, datei in (("/", "portfolio.html"), ("/projekt", "projekt.html"), ("/eingang", "eingang.html"),
                       ("/rangfolge", "rangfolge.html"), ("/hinweise", "hinweise.html"),
                       ("/fragen", "fragen.html"), ("/verwaltung", "verwaltung.html")):
        antwort = v.get(weg)
        assert antwort.status_code == 200, weg
        assert antwort.headers["content-type"].startswith("text/html"), weg
        assert antwort.text == _text(datei), weg
        _koepfe_stimmen(antwort)
    for d in SEITEN:
        antwort = v.get(f"/web/{d}")
        assert antwort.status_code == 200, d
        assert antwort.headers["content-type"].startswith(ART[d[d.rindex("."):]]), d
        _koepfe_stimmen(antwort)
    for weg in ("/web/../dienst.py", "/web/gibtsnicht.js", "/web/%2e%2e/dienst.py", "/web/dienst_rang.py"):
        assert v.get(weg).status_code == 404


def test_vm_chat_aus_dem_checkout(v, monkeypatch, tmp_path):
    antwort = v.get("/web/vm-chat.js")
    assert antwort.status_code == 200
    assert antwort.content == VM_CHAT_IM_CHECKOUT.read_bytes()
    assert antwort.headers["content-type"].startswith("text/javascript")
    _koepfe_stimmen(antwort)
    assert dienst.VM_CHAT == VM_CHAT_IM_CHECKOUT  # fest, unabhaengig vom Arbeitsverzeichnis

    # Fehlt die Datei im Checkout, sagt der Dienst es mit einem Satz. Der Pfad gilt ab dem Bauen der App.
    monkeypatch.setattr(dienst, "VM_CHAT", tmp_path / "fehlt" / "vm-chat.js")
    ohne = TestClient(vorschau_app())
    antwort = ohne.get("/web/vm-chat.js")
    assert antwort.status_code == 404
    assert antwort.json() == {"fehler": "Das Chat-Bauteil fehlt in diesem Checkout."}
    monkeypatch.setattr(dienst, "VM_CHAT", VM_CHAT_IM_CHECKOUT)
    assert ohne.get("/web/vm-chat.js").status_code == 404  # beim Bauen festgelegt, nicht je Anfrage


def test_nicht_gefunden_antwortet_mit_fehler(v):
    antwort = v.get("/web/gibtsnicht.js")
    assert set(antwort.json()) == {"fehler"}


@pytest.mark.parametrize("datei", sorted(SEITEN))
def test_nichts_von_aussen(datei):
    text = _text(datei)
    assert not re.search(r"https?://", text), datei
    assert not re.search(r"//[a-z0-9.-]+\.[a-z]{2,}/", text), datei
    assert not re.search(r"""(?:src|href|action)\s*=\s*["']?//|url\(\s*["']?//|@import|["'`]//""", text), datei


@pytest.mark.parametrize("datei", SKRIPTE)
def test_nichts_als_html(datei):
    text = _text(datei)
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", text), datei
    assert "setAttribute(" not in text and ".style" not in text, datei


def test_helfer_stehen_nur_einmal():
    for name in HELFER:
        fundorte = [d for d in SKRIPTE if f"function {name}(" in _text(d)]
        assert fundorte == ["gemeinsam.js"], (name, fundorte)
    gemeinsam = _text("gemeinsam.js")
    rueckgabe = gemeinsam[gemeinsam.rindex("return {"):]
    for name in HELFER:
        assert re.search(rf"\b{name}\b", rueckgabe), name


@pytest.mark.parametrize("name", SEITEN_NAMEN)
def test_jede_seite_laedt_gemeinsam_zuerst(name):
    text = _text(f"{name}.html")
    dazwischen = [f'<script src="{pfad}">' for pfad in DAZWISCHEN.get(name, ())]
    assert re.findall(r"<script[^>]*>", text) == ['<script src="/web/gemeinsam.js">', *dazwischen,
                                                  f'<script src="/web/{name}.js">']
    assert "<style" not in text and " style=" not in text and not re.search(r"\son\w+=", text)


def test_gespraech_nutzt_vm_chat():
    eingang = _text("eingang.html")
    assert '<script src="/web/vm-chat.js">' in eingang
    assert '<vm-chat id="chat" titel="Neues Vorhaben" leer="Erzähl, worum es geht." platzhalter="Deine Antwort">' \
        in eingang
    assert "Im Gespräch einreichen" in eingang and "Als Vorhaben übernehmen" in eingang
    skript = _text("gespraech.js")
    assert "connect(" in skript and "verlauf(" in skript
    # Ein Scheitern erkennt die Seite am Feld des Dienstes, nie an dessen Saetzen (die blieben sonst doppelt).
    assert "letzte_gescheitert" in skript and "ausgeschöpft" not in skript and "nicht erreichbar" not in skript
    # Auch aeltere gescheiterte Schritte tragen die Marke `fehler`, nicht `rueckfrage` (Feld je Nachricht).
    assert 'n.gescheitert ? "fehler" : "rueckfrage"' in skript
    # Ob das Feld frei ist, sagt der Dienst (darf_senden, auch nach einem liegen gebliebenen Schritt), nicht der Stand.
    assert "chat.gesperrt = !g.darf_senden" in skript and 'stand !== "offen"' not in skript


@pytest.mark.parametrize("datei", [d for d in SEITEN if d.endswith((".html", ".js"))])
def test_kein_feld_fuer_prozent_oder_rang(datei):
    text = _text(datei)
    assert not re.search(r"""\b(?:name|id)\s*[=:]\s*["']?(?:prozent|rang|empfehlung|fortschritt)\b""", text), datei
    assert not re.search(r"""["'](?:prozent|fortschritt|rang|empfehlung)["']\s*:""", text), datei


@pytest.mark.parametrize("name", SEITEN_NAMEN)
def test_navigation_auf_allen_seiten(name):
    text = _text(f"{name}.html")
    for ziel in NAVIGATION:
        assert f'href="{ziel}"' in text, (name, ziel)
    assert len(re.findall(r'aria-current="page"', text)) == (0 if name == "projekt" else 1), name


def test_hinweis_auf_die_vorfuehrung():
    assert VORFUEHRUNG in _text("eingang.js")


def test_jede_verlaufsart_hat_ein_wort():
    """Jede Art, die der Speicher in den Verlauf schreibt, hat auf der Seite Projekt ein Wort."""
    speicher = (WEB.parent / "speicher.py").read_text(encoding="utf-8")
    # Ohne die Arten des Verlaufs der Organisation (`_org_anhaengen`): die stehen an keinem Projekt.
    org_arten = set(re.findall(r'_org_anhaengen\([^()]*?jetzt,\s*"([a-z_]+)",', speicher))
    assert {"abteilung_angelegt", "ziel_beendet", "anwaerter_gemeldet", "eingeordnet"} <= org_arten
    arten = set(re.findall(r'jetzt,\s*"([a-z_]+)",', speicher)) - org_arten
    assert {"aus_gespraech", "plan_vorgeschlagen", "plan_gescheitert", "plan_anteil_bestaetigt", "plan_bestaetigt",
            "plan_verworfen", "plan_gilt", "entscheidung"} <= arten
    projekt = _text("projekt.js")
    woerter = projekt[projekt.index("const AENDERUNG"):projekt.index("};", projekt.index("const AENDERUNG"))]
    for art in arten:
        assert re.search(rf"\b{art}:", woerter), art


def test_plan_vorschlag_mit_knoepfen_nur_nach_darf():
    """Den Vorschlag zeigen Hinweise und Projekt mit demselben Helfer; Verwerfen nur mit Grund."""
    gemeinsam = _text("gemeinsam.js")
    teil = gemeinsam[gemeinsam.index("function planTeil("):gemeinsam.index("return {", gemeinsam.index("function planTeil("))]
    for wort in ("Anteil bestätigen", "Plan bestätigen", "Verwerfen", "könnte ein Space leisten", "a.darf_bestaetigen",
                 "p.darf_ganz", "p.darf_verwerfen", "if (!grund.value.trim()) throw"):
        assert wort in teil, wort
    assert "planTeil(" in _text("hinweise.js") and "grund_satz" in _text("hinweise.js")


def test_plan_am_projekt():
    skript = _text("projekt.js")
    for wort in ("planTeil(", '"/plaene"', "Neuen Vorschlag verlangen", "darf_verlangen"):
        assert wort in skript, wort


def test_beteiligen_nur_nach_darf_beteiligen():
    """Regel R12: das Formular "Beteiligen" zeigt die Seite nur, wenn der Dienst es mit darf_beteiligen erlaubt
    (Recht und Stand); vor dem Start entstehen Anteile ueber den Plan."""
    skript = _text("projekt.js")
    assert '$("beteiligen-teil").hidden = !p.darf_beteiligen;' in skript
    assert "if (p.darf_beteiligen) beteiligenVorbereiten(" in skript
    assert "p.darf_fuehren" not in skript


def test_gescheiterter_plan_zeigt_seinen_grund_als_text():
    gemeinsam = _text("gemeinsam.js")
    teil = gemeinsam[gemeinsam.index("function planTeil("):gemeinsam.index("return {", gemeinsam.index("function planTeil("))]
    assert 'p.stand === "gescheitert" && p.grund_satz' in teil
    assert 'textContent: p.grund_satz' in teil


def test_ueberbucht_steht_als_wort_da():
    text = _text("rangfolge.js")
    assert "überbucht" in text and "nicht gepflegt" in text


@pytest.mark.parametrize("weg", ["/", "/projekt", "/eingang", "/rangfolge", "/hinweise", "/fragen", "/verwaltung"])
def test_hinweis_auf_vorschau_und_umschalter_auf_jeder_seite(v, weg):
    """Der Hinweis der Vorschau steht auf jeder Seite, aber nur verborgen; sichtbar macht ihn gemeinsam.js."""
    text = v.get(weg).text
    assert re.search(r'<p id="vorschau-hinweis" class="hinweis" hidden>[^<]*Der Umschalter ist kein Schutz\.</p>',
                     text), weg
    # Kein sichtbarer fester Vorschau-Text mehr: jedes `class="hinweis"` traegt eine Kennung und `hidden`.
    for absatz in re.findall(r'<p\b[^>]*\bclass="hinweis"[^>]*>', text):
        assert re.search(r'\bid="[\w-]+"', absatz) and re.search(r'\bhidden\b', absatz), (weg, absatz)
    assert text.count("Der Umschalter ist kein Schutz.") == 1, weg
    assert 'id="sicht-als"' in text and 'id="sicht-als-feld"' in text


def test_vorschau_hinweis_nur_wenn_die_vorschau_antwortet():
    """Wie der Umschalter: Antwortet /vorschau/personen, zeigt gemeinsam.js den Hinweis; scheitert der Weg
    (im Betrieb gibt es ihn nicht), bleibt er verborgen."""
    gemeinsam = _text("gemeinsam.js")
    teil = gemeinsam[gemeinsam.index("async function personenLaden("):gemeinsam.index("\n  }\n", gemeinsam.index(
        "async function personenLaden("))]
    fehler = teil[teil.index("} catch (f) {"):teil.index("return;", teil.index("} catch (f) {"))]
    erfolg = teil[teil.index("return;", teil.index("} catch (f) {")):]
    assert '$("vorschau-hinweis").hidden = false;' in erfolg
    assert '$("vorschau-hinweis").hidden = true;' in fehler
    assert gemeinsam.count('$("vorschau-hinweis").hidden = false;') == 1
    # Nur der Eingang hat noch einen zweiten Hinweis (die Vorfuehrung); der bleibt wie er war.
    assert '<p id="vorfuehrung" class="hinweis" hidden></p>' in _text("eingang.html")


def test_seite_hat_eigenen_dunklen_hintergrund():
    """In der App steht die Seite in einer durchsichtigen Ansicht ueber der dunklen 3D-Welt: ohne eigenen
    Hintergrund schiene sie durch. Wie die Verwaltung des Zugangsdienstes (Aussehen der App): html mit dem
    undurchsichtigen Grund der App und hellem Text; das Farbschema bleibt fest dunkel, weil stil.css dunkle
    Flaechen fest setzt (Panels, Tabellen, Hinweis)."""
    stil = _text("stil.css")
    assert re.search(r"(?m)^html\s*\{\s*background:\s*#0a0812;\s*color:\s*#f0e8ff;\s*\}", stil)
    assert re.search(r":root\s*\{[^}]*color-scheme:\s*dark;", stil)
    assert "light dark" not in stil
    # Keine hellen Flaechen mehr, die auf dem dunklen Grund grell stuenden (frueher Hinweis und Tabellenzellen).
    for hell in ("#fff6d8", "Canvas;", "#777"):
        assert hell not in stil, hell


@pytest.mark.parametrize("name", SEITEN_NAMEN)
def test_jede_kennung_im_skript_gibt_es_auf_der_seite(name):
    seite = _text(f"{name}.html")
    vorhanden = set(re.findall(r'id="([\w-]+)"', seite))
    eigene = [pfad.removeprefix("/web/") for pfad in DAZWISCHEN.get(name, ()) if pfad.removeprefix("/web/") in SEITEN]
    for skript in (f"{name}.js", "gemeinsam.js", *eigene):
        benutzt = set(re.findall(r'\$\("([\w-]+)"\)', _text(skript)))
        assert benutzt and benutzt <= vorhanden, (skript, benutzt - vorhanden)


def test_jeder_weg_im_skript_ist_ein_weg_der_vorschau():
    wege = {r.path for r in vorschau_app().routes}
    for name in SKRIPTE:
        skript = _text(name)
        anfaenge = set(re.findall(r'"(/(?:v1|vorschau)/[a-z/-]*)"', skript))
        assert anfaenge, name
        for anfang in anfaenge:
            assert any(weg.startswith(anfang.rstrip("/")) for weg in wege), (name, anfang)


def test_verwaltung_nur_fuer_die_geschaeftsfuehrung_in_der_navigation():
    """Der Punkt "Verwaltung" steht auf jeder Seite, verborgen; sichtbar macht ihn nur die Stufe aus /v1/ich."""
    for name in SEITEN_NAMEN:
        assert re.search(r'<a href="/verwaltung"[^>]*\bid="nav-verwaltung"[^>]*\bhidden\b', _text(f"{name}.html")), name
    assert '$("nav-verwaltung").hidden = ich.stufe !== "geschaeftsfuehrung";' in _text("gemeinsam.js")


def test_fragen_nutzt_vm_chat():
    fragen = _text("fragen.html")
    assert '<vm-chat id="chat" titel="Fragen an den Agenten" leer="Frag nach Projekten, Rangfolge oder Kapazität." ' \
        'platzhalter="Deine Frage">' in fragen
    skript = _text("fragen.js")
    assert "connect(" in skript and '"/v1/auskunft"' in skript
    # Frage und hoechstens die letzten 6 Nachrichten; der Verlauf lebt nur in der Seite.
    assert "VERLAUF_MAX = 6" in skript and ".slice(-VERLAUF_MAX)" in skript
    assert 'marke: "fertig"' in skript and 'marke: "fehler"' in skript
    assert "localStorage" not in skript and "sessionStorage" not in skript


def test_vertraulicher_verweis_nur_auf_der_seite_projekt():
    for datei in SKRIPTE:
        if datei != "projekt.js":
            assert "vertrag_verweis" not in _text(datei), datei
    assert "vertrag_verweis" in _text("projekt.js")


def test_anwaerter_sieht_nur_melden_oder_warten():
    """403 mit `anwaerter`: der Inhalt verschwindet; ohne Meldung das Formular, sonst der Satz."""
    skript = _text("gemeinsam.js")
    for wort in ("Wie heißt du?", "Melden", '"/v1/ich/melden"', "Die Geschäftsführung ordnet dich noch ein.",
                 'typeof daten.anwaerter === "boolean"', "seite.leeren()"):
        assert wort in skript, wort
    assert "nur-anmeldung" in skript and "body.nur-anmeldung" in _text("stil.css")


def test_nicht_eingerichtete_marke_zeigt_den_satz_statt_melden():
    """`/v1/ich` mit `eingerichtet: false`: statt des Formulars steht nur der Satz des Dienstes da, denn Melden
    ginge ins Leere (404 mit demselben Satz)."""
    skript = _text("gemeinsam.js")
    assert f'const NICHT_EINGERICHTET = "{dienst.NICHT_EINGERICHTET}";' in skript
    assert "antwort.eingerichtet !== false" in skript
    teil = skript[skript.index("function anmeldungZeigen("):skript.index("function knopf(")]
    # Der Satz kommt vor dem Warten und vor dem Formular und endet den Block.
    satz = teil.index("if (!eingerichtet) {")
    assert satz < teil.index("if (anwaerter) {") < teil.index('"/v1/ich/melden"')
    zweig = teil[satz:teil.index("if (anwaerter) {")]
    assert "textContent: NICHT_EINGERICHTET" in zweig and "return;" in zweig
    # Auch ein 403 mit `anwaerter` aus einem anderen Weg reicht `eingerichtet` weiter.
    assert "anmeldungZeigen(f.anwaerter, f.eingerichtet !== false);" in skript


def test_projekt_vertrag_und_pflege_nur_nach_darf():
    skript = _text("projekt.js")
    for wort in ("p.darf_vertrag", "p.darf_pflegen", "p.darf_projektleitung", '"/vertrag"', '"/angaben"',
                 '"/projektleitung"', '"leer"', "kein Termin"):
        assert wort in skript, wort
    seite = _text("projekt.html")
    for kennung in ("vertrag-teil", "pflege-teil", "leitung-teil"):
        assert f'id="{kennung}" hidden' in seite, kennung


def test_jede_art_im_verlauf_der_organisation_hat_ein_wort():
    speicher = (WEB.parent / "speicher.py").read_text(encoding="utf-8")
    arten = set(re.findall(r'_org_anhaengen\([^()]*?jetzt,\s*"([a-z_]+)",', speicher))
    assert {"abteilung_angelegt", "ziel_beendet", "anwaerter_gemeldet", "eingeordnet",
            "erste_geschaeftsfuehrung"} <= arten
    skript = _text("verwaltung.js")
    woerter = skript[skript.index("const ORG_AENDERUNG"):skript.index("};", skript.index("const ORG_AENDERUNG"))]
    for art in arten:
        assert re.search(rf"\b{art}:", woerter), art


def test_verwaltung_nutzt_die_wege_der_verwaltung():
    skript = _text("verwaltung.js")
    for weg in ('"/v1/anwaerter"', '"/v1/mitglieder"', '"/v1/abteilungen"', '"/v1/ziele"', '"/v1/zugriffe"',
                '"/v1/verwaltung/verlauf"', '"/einordnen"', '"/ablehnen"', '"/einordnung"', '"/name"', '"/beenden"'):
        assert weg in skript, weg
