"""Tests der zwei Seiten: Auslieferung, Sicherheits-Koepfe, keine Fremd-Quellen."""
from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from spaces.zugang.dienst import WEB
from spaces.zugang.tests.hilfen import Welt

DATEIEN = ["verwaltung.html", "einladung.html", "verwaltung.js", "einladung.js", "stil.css"]


@pytest.fixture(scope="module")
def w() -> Welt:
    return Welt()


@pytest.mark.parametrize("pfad,art", [
    ("/verwaltung", "text/html"), ("/einladung", "text/html"), ("/web/verwaltung.js", "text/javascript"),
    ("/web/einladung.js", "text/javascript"), ("/web/stil.css", "text/css"),
])
def test_auslieferung_mit_koepfen(w, pfad, art):
    antwort = w.client.get(pfad)
    assert antwort.status_code == 200
    assert antwort.headers["content-type"].startswith(art)
    richtlinie = antwort.headers["content-security-policy"]
    assert "default-src 'self'" in richtlinie and "frame-ancestors 'none'" in richtlinie
    assert "unsafe" not in richtlinie
    assert antwort.headers["cache-control"] == "no-store"
    assert antwort.headers["x-content-type-options"] == "nosniff"
    assert antwort.headers["referrer-policy"] == "no-referrer"


@pytest.mark.parametrize("pfad", ["/web/dienst.py", "/web/..%2Fdienst.py", "/web/verwaltung.html", "/web/"])
def test_nur_die_drei_dateien(w, pfad):
    assert w.client.get(pfad).status_code == 404


@pytest.mark.parametrize("name", DATEIEN)
def test_keine_fremd_quellen_und_kein_dauerhafter_speicher(name):
    text = (WEB / name).read_text(encoding="utf-8")
    for verboten in ("http://", "https://", "//cdn", "localStorage", "sessionStorage", "document.cookie",
                     "innerHTML", "outerHTML", "insertAdjacentHTML", "eval(", "document.write"):
        assert verboten not in text, (name, verboten)


@pytest.mark.parametrize("name", ["verwaltung.html", "einladung.html"])
def test_seiten_ohne_eingebettetes_skript_oder_stil(name):
    text = (WEB / name).read_text(encoding="utf-8")
    assert re.findall(r"<script[^>]*>", text) == [f'<script src="/web/{name.replace(".html", ".js")}">']
    assert "<style" not in text and " style=" not in text and not re.search(r"\son\w+=", text)


def test_einladungsseite_ist_fuer_jeden_wert_dieselbe(w):
    assert w.client.get("/einladung").text == (WEB / "einladung.html").read_text(encoding="utf-8")
    assert w.client.get("/einladung/irgendwas").status_code == 404      # der Wert steht nie im Pfad


def test_jede_kennung_im_skript_gibt_es_auf_der_seite():
    for name in ("verwaltung", "einladung"):
        seite = (WEB / f"{name}.html").read_text(encoding="utf-8")
        skript = (WEB / f"{name}.js").read_text(encoding="utf-8")
        vorhanden = set(re.findall(r'id="([\w-]+)"', seite))
        benutzt = set(re.findall(r'\$\("([\w-]+)"\)', skript)) | set(re.findall(r'getElementById\("([\w-]+)"\)', skript))
        assert benutzt and benutzt <= vorhanden, (name, benutzt - vorhanden)


def test_jeder_weg_im_skript_ist_ein_weg_des_dienstes(w):
    wege = {r.path for r in w.app.routes}
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8") + (WEB / "einladung.js").read_text(encoding="utf-8")
    for anfang in set(re.findall(r'"(/v1/[a-z/]+)"', skript)):
        assert any(weg.startswith(anfang.rstrip("/")) for weg in wege), anfang


def test_verwaltung_kennt_den_eintritt_ueber_die_app():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert "Angemeldet über die App" in skript
    assert "Die Anmeldung der App ist abgelaufen. Die App fragt gleich neu." in skript


def test_neue_organisation_braucht_keine_neue_anmeldung():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert "bitte neu anmelden" not in skript
    assert "Organisation angelegt." in skript


def _funktion(skript: str, kopf: str) -> str:
    """Der Rumpf einer Funktion (oder eines Handlers) ab `kopf` bis zur naechsten Zeile, die mit zwei
    Leerzeichen und `}` beginnt."""
    anfang = skript.index(kopf)
    return skript[anfang:skript.index("\n  }", anfang)]


def test_im_app_modus_nie_das_anmeldeformular():
    # Das Zeichen app=1 (kein Geheimnis) kommt von der App. Das Formular steht verborgen in der Seite,
    # damit es auch nicht kurz aufblitzt; nur ohne Zeichen macht das Skript es sofort sichtbar.
    seite = (WEB / "verwaltung.html").read_text(encoding="utf-8")
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert re.search(r'<form id="anmelden"[^>]*\shidden[\s>]', seite)
    assert 'new URLSearchParams(location.search).get("app") === "1"' in skript
    assert re.search(r'\$\("anmelden"\)\.hidden = appZeichen;', skript)
    # nach einer gescheiterten Probe mit Zeichen: Meldung statt Formular
    assert "Der Zugangsdienst ist gerade nicht erreichbar. Den Reiter später erneut öffnen." in skript


def test_rennen_spaete_401_meldet_eine_frische_anmeldung_nicht_ab():
    # Entscheidend ist die Anmeldung, mit der die Anfrage ging, nicht die beim Eintreffen der Antwort.
    ruf = _funktion((WEB / "verwaltung.js").read_text(encoding="utf-8"), "async function ruf(")
    assert re.search(r"const gesendet = anmeldung;", ruf)
    assert re.search(r'"Bearer " \+ gesendet\.access_token', ruf)
    zeile = next(z for z in ruf.splitlines() if "abgemeldet(" in z)
    assert "gesendet" in zeile and "&& anmeldung)" not in zeile


def test_statuszeile_steht_vor_dem_laden():
    # Scheitert das Laden, darf der Reiter nicht "Nicht angemeldet." sagen.
    betreten = _funktion((WEB / "verwaltung.js").read_text(encoding="utf-8"), "async function betreten(")
    assert betreten.index('$("wer").textContent') < betreten.index("await ")


def test_organisation_angelegt_bleibt_stehen_wenn_das_nachladen_scheitert():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    handler = skript[skript.index('$("org-neu").addEventListener'):]
    handler = handler[:handler.index("\n  });")]
    assert handler.index('melden("Organisation angelegt.", false)') < handler.index("await organisationenLaden()")
    assert '"Organisation angelegt. " + fehler.message' in handler


def test_verwaltung_ist_kein_ankreuzbarer_bereich():
    # "verwaltung" kommt nur ueber die Rolle; die Seite bietet es nie als Bereich an und sendet es nie mit.
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert 'const ROLLEN_BEREICH = "verwaltung";' in skript
    assert re.search(r"const ohneRolle = \(liste\) => liste\.filter\(\(b\) => b !== ROLLEN_BEREICH\);", skript)
    assert "orgBereiche = ohneRolle(daten.organization.bereiche);" in skript
    # Bereiche einer Organisation sind Chips statt Komma-Text: angeboten und gewaehlt nur ohne die Rolle.
    chips = _funktion(skript, "function bereichChips(")
    assert "ohneRolle(kennungen)" in chips and "ohneRolle(gewaehlt" in chips


def test_stil_setzt_hintergrund_und_schrift_selbst():
    # Ohne eigenen Hintergrund bleibt die Flaeche dahinter (z. B. der App-Reiter) hell, waehrend die
    # Schrift hell ist: weiss auf weiss. Die Seite setzt beides selbst, dunkel wie die App.
    stil = (WEB / "stil.css").read_text(encoding="utf-8")
    regel = re.search(r"(?m)^html\s*\{([^}]*)\}", stil)
    assert regel, "stil.css braucht eine Regel fuer html"
    assert re.search(r"background(-color)?\s*:\s*#0a0812\s*[;}]", regel.group(1) + ";")
    assert re.search(r"(?<![-\w])color\s*:\s*#f0e8ff\b", regel.group(1))


def _bereiche_block(skript: str) -> str:
    """Der Quelltext der Tabelle BEREICHE aus verwaltung.js."""
    anfang = skript.index("const BEREICHE = ")
    return skript[anfang:skript.index("});", anfang)]


def _bereiche_tabelle(skript: str) -> dict[str, str]:
    """Die Tabelle BEREICHE aus verwaltung.js: Kennung -> Zeile."""
    block = _bereiche_block(skript)
    return {m.group(1): m.group(0) for m in re.finditer(r'(?m)^\s+([a-z][a-z0-9_-]*): \{ name: "[^"]+", symbol: "[^"]+" \}', block)}


def test_bereiche_haben_namen_und_symbol():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    tabelle = _bereiche_tabelle(skript)
    for kennung in ("ideas", "sales", "marketing", "learning", "events", "abrechnung", "portfolio"):
        assert kennung in tabelle, kennung
    assert "verwaltung" not in tabelle
    # auch nicht in anderer Schreibweise (einfache Anfuehrungszeichen, ohne Symbol ...), die die Zeilen-
    # Suche oben nicht faengt
    assert not re.search(r"\bverwaltung\s*:", _bereiche_block(skript))


def test_organisationen_stehen_links():
    seite = (WEB / "verwaltung.html").read_text(encoding="utf-8")
    assert 'id="org-liste"' in seite and 'id="org-kopf"' in seite
    assert not re.search(r'<select[^>]*\bid="org"', seite)
    # was Teil 2 braucht: Unterreiter mit ihren Inhalten und die Chips mit Name und Symbol
    for kennung in ("reiter-mitglieder", "reiter-schluessel", "teil-mitglieder", "teil-schluessel", "reiter-teams",
                    "teil-teams"):
        assert f'id="{kennung}"' in seite, kennung
    assert "function bereichChips(kennungen, gewaehlt, { aendern" in (WEB / "verwaltung.js").read_text(encoding="utf-8")


def test_stil_ist_dunkel_wie_die_app():
    stil = (WEB / "stil.css").read_text(encoding="utf-8")
    assert re.search(r"color-scheme\s*:\s*dark\s*[;}]", stil)
    assert re.search(r"background(-color)?\s*:\s*#0a0812\b", stil)


def _knopf_handler(skript: str, text: str) -> str:
    """Der Handler des Knopfs mit `text`, gebaut ueber knopf("text", ...), bis zu seinem DELETE."""
    anfang = skript.index(f'knopf("{text}"')
    handler = skript[anfang:skript.index('"DELETE"', anfang) + len('"DELETE"')]
    assert handler.count("knopf(") == 1, text          # kein anderer Knopf dazwischen
    return handler


def test_entfernen_fragt_zurueck():
    # Eine Mitglieder-Zeile darf niemanden mit einem Klick entfernen; Entfernen und Widerrufen sind
    # abgesetzt (Gefahrenfarbe) und fragen zuerst.
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    for text in ("Entfernen", "Widerrufen", "Team löschen", "Nummer entfernen", "Telegram trennen"):
        handler = _knopf_handler(skript, text)
        assert re.match(rf'knopf\("{text}", "gefahr"', handler), text
        assert "confirm(" in handler and handler.index("confirm(") < handler.index('"DELETE"'), text


def test_mitglied_zeile_klappt_auf():
    seite = (WEB / "verwaltung.html").read_text(encoding="utf-8")
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert 'setAttribute("aria-expanded"' in skript
    # je Mitglied genau eine tr in #mitglieder, ohne Kopfzeile: die Einzelheiten stehen in derselben tr
    assert '<tbody id="mitglieder"></tbody>' in seite
    teil = seite[seite.index('id="teil-mitglieder"'):seite.index('id="teil-schluessel"')]
    assert "<thead" not in teil and "<th>" not in teil
    assert skript.count('el("tr"') == 1 and 'el("tr"' in _funktion(skript, "function klappZeile(")
    assert "klappZeile(" in _funktion(skript, "function mitgliedZeile(")
    assert "klappZeile(" in _funktion(skript, "function schluesselZeile(")
    # Einladen ist ein Knopf, der ein kleines Formular oeffnet
    assert 'id="mitglied-neu-zeigen"' in seite and re.search(r'<form id="mitglied-neu"[^>]*\shidden[\s>]', seite)
    assert 'id="schluessel-neu-zeigen"' in seite and re.search(r'<form id="schluessel-neu"[^>]*\shidden[\s>]', seite)


def test_wirksam_spalte_weg():
    seite = (WEB / "verwaltung.html").read_text(encoding="utf-8")
    assert ">Wirksam<" not in seite and "„Wirksam“" not in seite


def test_gescheiterter_start_in_der_app_laesst_eine_karte_stehen():
    # Mit app=1 gibt es kein Formular, und #innen bleibt verborgen, wenn die Probe scheitert. Eine
    # Meldung, die man wegklicken kann, liesse eine leere Seite zurueck: darum steht eine Karte da.
    seite = (WEB / "verwaltung.html").read_text(encoding="utf-8")
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert re.search(r'<section id="stoerung"[^>]*\shidden[\s>]', seite)
    assert seite.index('id="stoerung"') < seite.index('id="innen"')          # nicht in #innen
    probe = skript[skript.index("// --- Eintritt ueber die App"):]
    fang = probe[probe.index("} catch (fehler) {"):probe.index("return;", probe.index("} catch (fehler) {"))]
    assert re.search(r"if \(appZeichen\) \{?\s*stoerungZeigen\(", fang)
    assert "!== 401" not in fang                 # auch der Ablauf (401) laesst die Karte stehen
    zeigen = _funktion(skript, "function stoerungZeigen(")
    assert '$("stoerung-text").textContent' in zeigen and '$("stoerung").hidden = false' in zeigen


def test_kopf_chips_ueberleben_das_nachladen():
    # Speichern einer Zeile oder Einladen laedt nach; die noch nicht gespeicherte Chip-Wahl im Kopf
    # darf dabei nicht verloren gehen. Neu gebaut wird nur, wenn Organisation oder Bereiche wechseln.
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    kopf = _funktion(skript, "function kopfZeigen(")
    assert re.search(r"if \(erzwingen \|\| stand !== kopfStand\) \{", kopf)
    assert kopf.index("stand !== kopfStand") < kopf.index("bereichChips(")
    assert '$("bereiche-verwerfen").addEventListener("click", () => kopfZeigen(true));' in skript


def test_ein_hervorgehobener_knopf_im_kopf():
    seite = (WEB / "verwaltung.html").read_text(encoding="utf-8")
    kopf = seite[seite.index('<header id="org-kopf"'):seite.index("</header>")]
    assert kopf.count('class="haupt"') <= 1
    assert ">Bereiche speichern<" in kopf and ">Einstellungen speichern<" in kopf


def test_abmelden_vergisst_alles():
    ab = _funktion((WEB / "verwaltung.js").read_text(encoding="utf-8"), "function abgemeldet(")
    for teil in ("bekannt = {}", "kopfVon = null", "kopfStand = null", "offen.clear()"):
        assert teil in ab, teil


def test_abmelden_schliesst_die_formulare():
    # Nach dem Abmelden steht kein halb ausgefuelltes "Mitglied einladen" oder "Schluessel anlegen"
    # mehr da, wenn sich jemand anderes anmeldet.
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    ab = _funktion(skript, "function abgemeldet(")
    assert "formulareZu()" in ab
    anfang = skript.index("function formulareZu(")
    zu = skript[anfang:skript.index("\n", anfang)]              # einzeilige Funktion
    assert 'formular("team", false)' in zu


def test_ohne_organisation_sagt_es_nur_die_leere_ansicht():
    # Ein Admin ohne Organisation: die leere Ansicht sagt es schon. Eine rote Meldung mit demselben
    # Text, die erst ein Klick schliesst, waere doppelt.
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    betreten = _funktion(skript, "async function betreten(")
    assert "melden(" not in betreten
    assert skript.count("Du bist in keiner Organisation Admin.") == 1
    assert "Du bist in keiner Organisation Admin." in _funktion(skript, "function ansichtZeigen(")


def test_lange_zeilen_werden_gekuerzt_statt_abgeschnitten():
    # Eine lange Mail oder ein langer Schluesselname darf die Tabelle nicht breiter machen als ihren
    # Rahmen (der schneidet rechts ab: Pfeile, Pillen, Entfernen, Widerrufen). Mit festem Layout bleibt
    # die Tabelle so breit wie der Rahmen; der Name wird mit "..." gekuerzt, der volle Text steht im title.
    stil = (WEB / "stil.css").read_text(encoding="utf-8")
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert re.search(r"(?m)^table\.zeilen\s*\{[^}]*table-layout\s*:\s*fixed\s*[;}]", stil)
    name = re.search(r"(?m)^\.zeile-name\s*\{([^}]*)\}", stil).group(1)
    assert re.search(r"text-overflow\s*:\s*ellipsis", name) and re.search(r"min-width\s*:\s*0\b", name)
    for klasse in ("pillen", "pfeil"):
        regel = re.search(rf"(?m)^\.{klasse}\s*\{{([^}}]*)\}}", stil).group(1)
        assert re.search(r"flex-shrink\s*:\s*0\b", regel), klasse
    assert 'className: "zeile-name", textContent: m.mail, title: m.mail' in skript
    assert 'className: "zeile-name", textContent: s.name, title: s.name' in skript


def test_spaete_antwort_einer_anderen_organisation_wird_verworfen():
    laden = _funktion((WEB / "verwaltung.js").read_text(encoding="utf-8"), "async function laden(")
    assert "const fuer = org;" in laden
    nach = laden.split("await ruf(")[1:]
    assert len(nach) == 2
    for teil in nach:
        assert re.match(r"[^;]*;\s*if \(fuer !== org\) return;", teil), teil[:80]


def test_meldung_verdeckt_die_einstellungen_nicht():
    # Oben rechts lag die Meldung ueber dem Knopf "Einstellungen"; sie steht jetzt unten rechts.
    stil = (WEB / "stil.css").read_text(encoding="utf-8")
    regel = re.search(r"body\.verwaltung \.meldung \{([^}]*)\}", stil).group(1)
    assert re.search(r"(?<![-\w])bottom\s*:", regel) and not re.search(r"(?<![-\w])top\s*:", regel)


# --- Vorwahl der Organisation ueber ?app=1&org=<kurzname> ---------------------------------------

# Laeuft verwaltung.js in node mit einer Attrappe fuer DOM und fetch und gibt aus, welche Organisation
# die Seite laedt (der erste Abruf /v1/verwaltung/<kurzname>/mitglieder).
_LAUF = r"""
const fs = require("node:fs"), vm = require("node:vm");
const [skriptPfad, suche] = process.argv.slice(2);
const ding = new Proxy(function () {}, {
  get: (_, k) => (k === "then" ? undefined : k === Symbol.toPrimitive ? () => "" : ding),
  set: () => true, apply: () => ding,
});
const orgs = ["acme", "markeb", "vibemind"].map((s) => ({ id: s, slug: s, name: s, admin: true, art: "marke", via: "mitglied" }));
const wege = [];
async function fetch(pfad) {
  wege.push(pfad);
  let daten = { betreiber: false, organizations: orgs };
  const m = /^\/v1\/verwaltung\/([^/]+)\/(mitglieder|schluessel|teams)$/.exec(pfad);
  if (m && m[2] === "mitglieder") daten = { organization: { slug: m[1], name: m[1], bereiche: [], gesperrt: false, meldung: "" }, mitglieder: [] };
  if (m && m[2] === "schluessel") daten = { schluessel: [] };
  if (m && m[2] === "teams") daten = { teams: [], kanaele: [] };
  return { status: 200, ok: true, json: async () => daten };
}
const umgebung = { document: { getElementById: () => ding, createElement: () => ding }, location: { search: suche },
  URLSearchParams, fetch, setTimeout, clearTimeout, confirm: () => false, console };
vm.runInNewContext(fs.readFileSync(skriptPfad, "utf8"), umgebung);
setTimeout(() => {
  const erster = wege.find((w) => w.endsWith("/mitglieder"));
  console.log(JSON.stringify({ geladen: erster ? erster.split("/")[3] : null }));
}, 200);
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
@pytest.mark.parametrize("suche,erwartet", [
    ("?app=1&org=markeb", "markeb"),
    ("?app=1&org=vibemind", "vibemind"),
    ("?app=1", "acme"),                         # ohne Vorwahl die erste der Liste
    ("?app=1&org=gibtsnicht", "acme"),          # unbekannt: ignoriert
    ("?app=1&org=../markeb", "acme"),           # ungueltig: ignoriert
    ("?app=1&org=Markeb", "acme"),
    ("?app=1&org=", "acme"),
])
def test_app_waehlt_die_organisation_vor(tmp_path, suche, erwartet):
    lauf = tmp_path / "lauf.js"
    lauf.write_text(_LAUF, encoding="utf-8")
    fertig = subprocess.run(["node", str(lauf), str(WEB / "verwaltung.js"), suche],
                            capture_output=True, text=True, timeout=30)
    assert fertig.returncode == 0, fertig.stderr
    assert json.loads(fertig.stdout.strip().splitlines()[-1]) == {"geladen": erwartet}


def test_vorwahl_nur_mit_dem_zeichen_der_app_und_nur_aus_der_liste():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    vorwahl = skript[skript.index("const vorwahl ="):]
    vorwahl = vorwahl[:vorwahl.index("})();")]
    assert "appZeichen" in vorwahl and '.get("org")' in vorwahl
    assert "/^[a-z][a-z0-9-]{1,62}$/" in vorwahl
    betreten = _funktion(skript, "async function betreten(")
    assert betreten.index("org = vorwahl") < betreten.index("await organisationenLaden(meine)")
    # organisationenLaden behaelt eine gewaehlte Organisation nur, wenn sie in der Liste steht
    assert "orgs.some((o) => o.slug === vorher) ? vorher" in _funktion(skript, "async function organisationenLaden(")


def test_neue_organisation_nimmt_nur_einen_markennamen():
    # Der Betreiber legt hier eine Marke an: dieselbe Regel wie MARKE_KURZNAME, schon vor dem Absenden.
    seite = (WEB / "verwaltung.html").read_text(encoding="utf-8")
    assert re.search(r'<input id="org-kurzname"[^>]*\spattern="\[a-z\]\[a-z0-9\]\{1,30\}"', seite)


def test_bereich_ausserhalb_der_organisation_bleibt_erhalten():
    # Review Focus 3: eine eigene Auswahl mit einem Bereich, den die Organisation nicht mehr hat, wird
    # markiert und nicht still verworfen. Der Dienst nimmt so einen Bereich nicht neu an (422); darum
    # schickt eine Zeile ihre Bereiche nur mit, wenn die Auswahl wirklich geaendert wurde.
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert "nicht mehr in der Organisation" in skript
    chips = _funktion(skript, "function bereichChips(")
    assert "fremd" in chips
    for zeile in ("function mitgliedZeile(", "function schluesselZeile("):
        rumpf = _funktion(skript, zeile)
        assert "if (auswahl.geaendert()) koerper.bereiche = auswahl.wert();" in rumpf, zeile
        assert "bereiche: auswahl.wert()" not in rumpf, zeile


# --- Reiter Teams --------------------------------------------------------------------------------

def test_teams_reiter_auf_der_seite():
    seite = (WEB / "verwaltung.html").read_text(encoding="utf-8")
    assert '<tbody id="teams"></tbody>' in seite
    assert 'id="teams-leer"' in seite and 'id="team-neu-zeigen"' in seite and 'id="zahl-teams"' in seite
    assert re.search(r'<form id="team-neu"[^>]*\shidden[\s>]', seite)
    assert re.search(r'<section id="teil-teams"[^>]*\shidden[\s>]', seite)
    assert re.search(r'<input id="team-kurzname"[^>]*\spattern="\[a-z\]\[a-z0-9-\]\{1,30\}"', seite)
    assert re.search(r'<input id="team-kurzname"[^>]*\smaxlength="31"', seite)
    assert re.search(r'<input id="team-name"[^>]*\smaxlength="200"', seite)
    assert 'id="team-neu-abbrechen"' in seite


def test_unterreiter_kennt_teams():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert 'for (const name of ["mitglieder", "schluessel", "teams"])' in _funktion(skript, "function unterreiter(")
    assert '$("reiter-teams").addEventListener("click", () => unterreiter("teams"));' in skript


def test_nummer_hinweis_beim_eintragen():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert ('const NUMMER_HINWEIS = "Vor dem Eintragen dem Mitglied sagen: Was es an die Team-Nummer schreibt, '
            'liegt auch auf dem Handy der Person, der diese Nummer gehört.";') in skript
    assert "NUMMER_HINWEIS" in _funktion(skript, "function teamZeile(")


def test_telegram_kennung_nie_von_hand():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert not re.search(r'ruf\("PUT", [^;]*telegram', skript)
    assert '"/kanaele/telegram/code"' in skript
    # Der Code erscheint nur einmal, wie ein Schluessel oder ein Link.
    assert ('einmalZeigen("Telegram-Code für " + m.mail, neu.code, "Gilt einmal und 15 Minuten. '
            'Das Mitglied schickt ihn an den Bot seines Teams.")') in skript


def test_spaete_antwort_der_teams_wird_verworfen():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    teams = _funktion(skript, "async function teamsLaden(")
    assert "const fuer = org;" in teams
    nach = teams.split("await ruf(")[1:]
    assert len(nach) == 1
    assert re.match(r"[^;]*;\s*if \(fuer !== org\) return;", nach[0]), nach[0][:80]
    laden = _funktion(skript, "async function laden(")
    assert "mitgliederDaten = daten.mitglieder;" in laden and "await teamsLaden();" in laden


def test_team_zeile_klappt_auf_und_zeigt_admins_in_jedem_team():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    zeile = _funktion(skript, "function teamZeile(")
    assert 'klappZeile("t:" + t.kurzname' in zeile
    assert "Admins sind in jedem Team" in zeile
    for text in ("Name speichern", "Nummer speichern", "Nummer entfernen", "Telegram-Code", "Telegram trennen",
                 "Team löschen"):
        assert f'knopf("{text}"' in zeile, text
    assert "Team „" in zeile and "löschen? Seine Team-Schlüssel verfallen." in zeile
    assert '"/kanaele/whatsapp"' in zeile


def test_team_schluessel_aus_dem_team_anlegen():
    # Ergaenzung: Der Betreiber legt den Team-Schluessel in der Verwaltung an (deploy/ausrollen.md); der
    # Klartext erscheint nur einmal. Bereiche bietet die Zeile eines Team-Schluessels nicht an.
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    zeile = _funktion(skript, "function teamZeile(")
    assert "team_auskunft: t.kurzname" in zeile and "einmalZeigen(" in zeile
    assert "if (s.team_auskunft) auswahl.knoten.hidden = true;" in _funktion(skript, "function schluesselZeile(")


def test_personen_zahl_kommt_von_der_schnittstelle():
    # Die Seite zaehlt nicht selbst: Die Admins der uebergeordneten Organisation stehen nicht in ihrer
    # Mitgliederliste, zaehlen aber mit.
    zeile = _funktion((WEB / "verwaltung.js").read_text(encoding="utf-8"), "function teamZeile(")
    assert "const personen = t.personen;" in zeile
    assert "zugeordnet.has(" in zeile and ".size" not in zeile
