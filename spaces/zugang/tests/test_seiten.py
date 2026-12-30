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
    assert 'for (const name of ["mitglieder", "schluessel", "teams", "firmendaten"])' in _funktion(skript, "function unterreiter(")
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


# --- Reiter Firmendaten --------------------------------------------------------------------------

FIRMA_KENNUNGEN = {"firma": "firma-name", "anschrift": "firma-anschrift", "mail": "firma-mail",
                   "hinweis": "firma-hinweis", "steuernummer": "firma-steuernummer"}


def test_firmendaten_reiter_auf_der_seite():
    seite = (WEB / "verwaltung.html").read_text(encoding="utf-8")
    for kennung in ("reiter-firmendaten", "teil-firmendaten", "firmendaten-form", "firmendaten-speichern",
                    "firmendaten-leer", "firmendaten-ohne-hinweis", "firmendaten-nur-lesen", *FIRMA_KENNUNGEN.values()):
        assert seite.count(f'id="{kennung}"') == 1, kennung
    assert re.search(r'<section id="teil-firmendaten"[^>]*\shidden[\s>]', seite)
    for kennung, beschriftung, art, grenze in (
            ("firma-name", "Firma", "input", 200), ("firma-anschrift", "Anschrift", "textarea", 500),
            ("firma-mail", "Mail", "input", 200), ("firma-hinweis", "Hinweis zur Umsatzsteuer", "textarea", 1000),
            ("firma-steuernummer", "Steuernummer (steht nicht auf dem Angebot)", "input", 50)):
        assert re.search(rf'<label>{re.escape(beschriftung)} <{art} id="{kennung}"[^>]*\smaxlength="{grenze}"', seite), kennung
    # Ein Feld der Art email schriebe manche Adressen um; die Werte gehen, wie sie im Formular stehen.
    assert re.search(r'<input id="firma-mail" type="text"', seite)
    for kennung, text in (("firmendaten-leer", "Noch keine Firmendaten eingetragen."),
                          ("firmendaten-ohne-hinweis", "Ohne Umsatzsteuer-Hinweis fehlt dieser Satz auf jedem Angebot."),
                          ("firmendaten-nur-lesen", "Ändern kann das nur ein Admin dieser Organisation.")):
        assert re.search(rf'<p id="{kennung}"[^>]*\shidden>{re.escape(text)}</p>', seite), kennung
    # Bis die Daten da sind, ist Speichern aus, auch bevor das Skript laeuft.
    assert re.search(r'<button id="firmendaten-speichern"[^>]*\stype="submit" disabled>', seite)


def test_unterreiter_kennt_firmendaten():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert '"firmendaten"' in _funktion(skript, "function unterreiter(")
    assert '$("reiter-firmendaten").addEventListener("click", () => unterreiter("firmendaten"));' in skript


def _firmendaten_speichern(skript: str) -> str:
    handler = skript[skript.index('$("firmendaten-form").addEventListener("submit"'):]
    return handler[:handler.index("\n  });")]


def test_spaete_antwort_der_firmendaten_wird_verworfen():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    for stelle in (_funktion(skript, "async function firmendatenLaden("), _firmendaten_speichern(skript)):
        assert "const fuer = org, runde = firmaRunde" in stelle
        assert "const ueberholt = () => fuer !== org || runde !== firmaRunde" in stelle
        nach = stelle.split("await ruf(")[1:]
        assert len(nach) == 1
        assert re.match(r"[^;]*;\s*if \(ueberholt\(\)\) return;", nach[0]), nach[0][:80]
    assert "firmaRunde += 1;" in _funktion(skript, "function firmendatenLeeren(")
    laden = _funktion(skript, "async function laden(")
    assert laden.index("await teamsLaden();") < laden.index("await firmendatenLaden();")


def test_abmelden_leert_die_firmendaten():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    anfang = skript.index("function formulareZu(")
    assert "firmendatenLeeren();" in skript[anfang:skript.index("\n", anfang)]      # einzeilige Funktion
    assert '$("firmendaten-form").reset();' in _funktion(skript, "function firmendatenLeeren(")


def test_ohne_recht_kein_speichern():
    stand = _funktion((WEB / "verwaltung.js").read_text(encoding="utf-8"), "function firmendatenStand(")
    assert "firmaAendern" in stand
    assert '$("firmendaten-speichern").disabled =' in stand
    assert re.search(r"\$\(kennung\)\.disabled = ", stand)


def test_hinweis_fehlt_wird_gesagt():
    skript = (WEB / "verwaltung.js").read_text(encoding="utf-8")
    assert '$("firmendaten-ohne-hinweis").hidden =' in _funktion(skript, "function firmendatenStand(")
    assert "firmendatenStand();" in _funktion(skript, "function firmendatenZeigen(")
    assert 'for (const kennung of Object.values(FIRMA_FELDER)) $(kennung).addEventListener("input", firmendatenStand);' in skript


# Laeuft verwaltung.js in node mit einer kleinen Attrappe der Seite. Der Ablauf eines Tests bestimmt,
# wann welche Antwort der Firmendaten eintrifft: `offen` haelt die Anfragen, die noch warten.
_FIRMA_LAUF = r"""
const fs = require("node:fs"), vm = require("node:vm");
const FELDER = ["firma-name", "firma-anschrift", "firma-mail", "firma-hinweis", "firma-steuernummer"];
const knoten = {};
function knotenBauen(kennung) {
  const k = { hidden: false, disabled: false, checked: false, textContent: "", kinder: [], hoerer: {}, attribute: {},
    classList: { toggle() {}, add() {}, remove() {} },
    append(...x) { k.kinder.push(...x); }, replaceChildren(...x) { k.kinder = x; },
    setAttribute(n, w) { k.attribute[n] = w; }, getAttribute: (n) => k.attribute[n],
    addEventListener(art, tun) { k.hoerer[art] = tun; }, closest: () => knotenBauen(), focus() {}, scrollIntoView() {},
    reset() { if (kennung === "firmendaten-form") for (const f of FELDER) $(f).value = ""; },
    get childElementCount() { return k.kinder.length; } };
  let wert = "";
  // Wie im Browser: Ein mehrzeiliges Feld gibt Zeilenenden immer als \n zurueck, ein einzeiliges hat keine.
  Object.defineProperty(k, "value", { get: () => wert, set: (w) => {
    wert = String(w).replace(/\r\n?/g, "\n");
    if (["firma-name", "firma-mail", "firma-steuernummer"].includes(kennung)) wert = wert.replace(/\n/g, "");
  } });
  return k;
}
const $ = (kennung) => (knoten[kennung] = knoten[kennung] || knotenBauen(kennung));
let orgs = ["acme", "markeb"].map((s) => ({ slug: s, name: s, admin: true }));
let offen = [];
let teamsWarten = null;             // ein Promise haelt die Antwort der Teams zurueck
const wege = [];
const antworten = (status, daten) => ({ status, ok: status < 400, json: async () => daten });
async function fetch(pfad, { method, body } = {}) {
  wege.push(method + " " + pfad);
  const m = /^\/v1\/verwaltung\/([^/]+)\/(\w+)$/.exec(pfad);
  if (!m) return antworten(200, { betreiber: false, organizations: orgs });
  if (m[2] === "firmendaten") {
    return new Promise((fertig) => offen.push({ methode: method, org: m[1], werte: body && JSON.parse(body),
      antwort: (daten, status = 200) => { fertig(antworten(status, daten)); return ruhe(); } }));
  }
  if (m[2] === "mitglieder" && method === "POST") return antworten(200, { einladung: { link: "x" } });
  if (m[2] === "mitglieder") return antworten(200, { organization: { slug: m[1], name: m[1], bereiche: [], gesperrt: false, meldung: "" }, mitglieder: [] });
  if (m[2] === "schluessel") return antworten(200, { schluessel: [] });
  await teamsWarten;
  return antworten(200, { teams: [], kanaele: [] });
}
const ruhe = () => new Promise((f) => setTimeout(f, 5));
const holen = (methode, org) => {
  const i = offen.findIndex((o) => o.methode === methode && o.org === org);
  if (i < 0) throw new Error("keine offene Anfrage " + methode + " " + org + "; Wege: " + wege.join(", "));
  return offen.splice(i, 1)[0];
};
const zeile = (firma, mehr) => ({ firmendaten: { firma, anschrift: "Weg 1\nOrt", mail: "", hinweis: "Satz.",
  steuernummer: "", geaendert_am: 1, ...mehr }, aendern: true });
const LEER = { firmendaten: null, aendern: true };
const absenden = (form) => { $(form).hoerer.submit({ preventDefault() {} }); return ruhe(); };
const wechseln = (org) => { $("org-liste").kinder[orgs.findIndex((o) => o.slug === org)].hoerer.click(); };
const anmelden = () => absenden("anmelden");                // danach steht wieder die erste der Liste
const keine = (methode) => { if (offen.some((o) => o.methode === methode)) throw new Error("zu frueh: " + methode); };
const nachladen = () => absenden("mitglied-neu");           // jede Aktion der Seite laedt am Ende nach
const tippen = (feld, text) => { $(feld).value = text; if ($(feld).hoerer.input) $(feld).hoerer.input(); };
const bild = () => ({ werte: FELDER.map((f) => $(f).value), gesperrt: FELDER.map((f) => $(f).disabled),
  speichern: !$("firmendaten-speichern").disabled, leer: !$("firmendaten-leer").hidden,
  ohneHinweis: !$("firmendaten-ohne-hinweis").hidden, nurLesen: !$("firmendaten-nur-lesen").hidden,
  meldung: $("meldung").hidden ? "" : $("meldung").textContent });
vm.runInNewContext(fs.readFileSync(process.argv[2], "utf8"), {
  document: { getElementById: $, createElement: () => knotenBauen() }, location: { search: "?app=1" },
  URLSearchParams, fetch, setTimeout: (tun, ms) => (ms > 1000 ? 0 : setTimeout(tun, ms)), clearTimeout, confirm: () => false });
(async () => {
  await ruhe();
  const bilder = [];
  const merken = () => bilder.push(bild());
  ABLAUF
  process.stdout.write(JSON.stringify(bilder));
})().catch((fehler) => { process.stderr.write(String(fehler.stack)); process.exit(1); });
"""

mit_node = pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
NICHTS = ["", "", "", "", ""]
ALT = ["Alt", "Weg 1\nOrt", "", "Satz.", ""]


def _firma_lauf(tmp_path, ablauf: str) -> list[dict]:
    """Spielt `ablauf` (JavaScript) gegen verwaltung.js und liefert die mit merken() festgehaltenen Bilder."""
    lauf = tmp_path / "firma.js"
    lauf.write_text(_FIRMA_LAUF.replace("ABLAUF", ablauf), encoding="utf-8")
    fertig = subprocess.run(["node", str(lauf), str(WEB / "verwaltung.js")], capture_output=True, text=True,
                            encoding="utf-8", timeout=30)
    assert fertig.returncode == 0, fertig.stderr
    return json.loads(fertig.stdout)


@mit_node
def test_speichern_erst_wenn_die_firmendaten_da_sind(tmp_path):
    vorher, da = _firma_lauf(tmp_path, """
      merken();
      await holen("GET", "acme").antwort(zeile("Alt"));
      merken();""")
    assert vorher["werte"] == NICHTS and vorher["gesperrt"] == [True] * 5 and not vorher["speichern"]
    assert not (vorher["leer"] or vorher["ohneHinweis"] or vorher["nurLesen"]), "noch ist nichts bekannt"
    assert da["werte"] == ALT and da["gesperrt"] == [False] * 5 and da["speichern"]
    assert not (da["leer"] or da["ohneHinweis"] or da["nurLesen"])


@mit_node
def test_gescheitertes_laden_laesst_speichern_aus(tmp_path):
    bild, = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort({ detail: "Gestört" }, 503);
      await absenden("firmendaten-form");
      if (offen.length) throw new Error("trotzdem gespeichert");
      merken();""")
    assert bild["gesperrt"] == [True] * 5 and not bild["speichern"] and not bild["leer"]


@mit_node
def test_nachladen_ueberschreibt_keine_eingabe(tmp_path):
    getippt, unberuehrt = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(zeile("Alt", { anschrift: "Weg 1\\r\\nOrt" }));
      tippen("firma-name", "Neu");
      await nachladen();
      await holen("GET", "acme").antwort(zeile("Fremd"));
      merken();
      tippen("firma-name", "Alt");
      await nachladen();
      await holen("GET", "acme").antwort(zeile("Fremd"));
      merken();""")
    assert getippt["werte"] == ["Neu", *ALT[1:]] and getippt["speichern"]
    assert unberuehrt["werte"] == ["Fremd", *ALT[1:]], "ohne offene Eingabe gilt der neue Stand"


@mit_node
def test_wechsel_leert_sofort_und_verwirft_spaete_antworten(tmp_path):
    sofort, spaet, da = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(zeile("Alt"));
      tippen("firma-name", "Neu");
      await nachladen();
      await absenden("firmendaten-form");
      wechseln("markeb");
      merken();
      await ruhe();
      await holen("GET", "acme").antwort(zeile("Alt"));
      await holen("PUT", "acme").antwort(zeile("Neu"));
      merken();
      await holen("GET", "markeb").antwort(LEER);
      merken();""")
    for bild in (sofort, spaet):
        assert bild["werte"] == NICHTS and bild["gesperrt"] == [True] * 5 and not bild["speichern"]
        assert "gespeichert" not in bild["meldung"]
    assert da["werte"] == NICHTS and da["speichern"] and da["leer"] and not da["ohneHinweis"]


@mit_node
def test_faellt_die_gewaehlte_organisation_weg_wird_auch_geleert(tmp_path):
    # Die Liste waehlt dann selbst eine andere, ohne Klick in der linken Leiste.
    bild, = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(zeile("Alt"));
      orgs = orgs.slice(1);
      $("bereiche-speichern").hoerer.click();
      await ruhe();
      merken();
      holen("GET", "markeb");""")
    assert bild["werte"] == NICHTS and not bild["speichern"]


@mit_node
def test_abmelden_leert_sofort(tmp_path):
    bild, = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(zeile("Alt", { hinweis: "" }));
      tippen("firma-name", "Neu");
      await nachladen();
      $("abmelden").hoerer.click();
      await ruhe();
      await holen("GET", "acme").antwort(zeile("Alt"));
      merken();""")
    assert bild["werte"] == NICHTS and bild["gesperrt"] == [True] * 5 and not bild["speichern"]
    assert not bild["ohneHinweis"]


@mit_node
def test_nach_dem_abmelden_keine_abfrage_mehr(tmp_path):
    bild, = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(zeile("Alt"));
      let weiter;
      teamsWarten = new Promise((f) => { weiter = f; });
      await nachladen();
      $("abmelden").hoerer.click();
      await ruhe();
      weiter();
      await ruhe();
      if (offen.length) throw new Error("Abfrage ohne Organisation: " + offen[0].org);
      merken();""")
    assert bild["werte"] == NICHTS


@mit_node
def test_speichern_schickt_alle_fuenf_felder_wie_sie_dastehen(tmp_path):
    waehrend, danach = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(LEER);
      tippen("firma-name", " Probe ");
      tippen("firma-anschrift", "Weg 1\\r\\nOrt ");
      await absenden("firmendaten-form");
      const put = holen("PUT", "acme");
      const soll = { firma: " Probe ", anschrift: "Weg 1\\nOrt ", mail: "", hinweis: "", steuernummer: "" };
      if (JSON.stringify(put.werte) !== JSON.stringify(soll)) throw new Error(JSON.stringify(put.werte));
      merken();
      await absenden("firmendaten-form");
      if (offen.length) throw new Error("zweimal gespeichert");
      await put.antwort(zeile("Probe", { hinweis: "" }));
      merken();""")
    assert not waehrend["speichern"], "ein Speichern zur Zeit"
    assert waehrend["ohneHinweis"] and danach["ohneHinweis"]
    assert danach["werte"] == ["Probe", "Weg 1\nOrt", "", "", ""] and danach["speichern"] and not danach["leer"]
    assert danach["meldung"] == "Firmendaten gespeichert."


@mit_node
def test_gescheitertes_speichern_behaelt_die_eingabe(tmp_path):
    bild, = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(zeile("Alt"));
      tippen("firma-name", "Neu");
      await absenden("firmendaten-form");
      await holen("PUT", "acme").antwort({ detail: "Gestört" }, 503);
      await nachladen();
      await holen("GET", "acme").antwort(zeile("Alt"));
      merken();""")
    assert bild["werte"][0] == "Neu" and bild["speichern"]


@mit_node
def test_abgelehnte_firmendaten_nennen_den_grund(tmp_path):
    # Der Dienst nennt die Gruende bei 422 als Liste; die Seite sagt dazu einen festen Satz. Er gilt nur hier.
    abgelehnt, gewechselt, sonst = _firma_lauf(tmp_path, """
      const nein = { detail: [{ type: "value_error", loc: ["body"], msg: "Value error" }] };
      await holen("GET", "acme").antwort(zeile("Alt"));
      tippen("firma-name", "Neu");
      tippen("firma-anschrift", "Weg 1\\tOrt");
      await absenden("firmendaten-form");
      await holen("PUT", "acme").antwort(nein, 422);
      merken();
      await absenden("firmendaten-form");
      wechseln("markeb");
      await ruhe();
      await holen("PUT", "acme").antwort(nein, 422);
      merken();
      await holen("GET", "markeb").antwort(zeile("Alt"));
      await absenden("firmendaten-form");
      await holen("PUT", "markeb").antwort({ detail: [] }, 500);
      merken();""")
    satz = ("Firma und Anschrift brauchen sichtbaren Text. Tabulatoren, andere Steuerzeichen und besondere "
            "Zeilentrenner sind in keinem Feld erlaubt.")
    assert abgelehnt["meldung"] == satz
    assert abgelehnt["werte"] == ["Neu", "Weg 1\tOrt", "", "Satz.", ""] and abgelehnt["speichern"]
    assert gewechselt["meldung"] == "Firmendaten von „acme“ nicht gespeichert: " + satz
    assert sonst["meldung"] == "Das hat nicht geklappt (500)."


@mit_node
def test_eingabe_waehrend_des_speicherns_bleibt(tmp_path):
    # Dazu eine Abfrage, die vor dem Speichern losging und danach eintrifft: Sie kennt den neuen Stand nicht.
    weiter, spaet, zurueck = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(zeile("Alt"));
      tippen("firma-name", "Neu");
      await nachladen();
      await absenden("firmendaten-form");
      tippen("firma-name", "Neuer");
      await holen("PUT", "acme").antwort(zeile("Neu"));
      merken();
      tippen("firma-name", "Neu");
      await holen("GET", "acme").antwort(zeile("Alt"));
      merken();
      tippen("firma-name", "Alt");
      await nachladen();
      await holen("GET", "acme").antwort(zeile("Neu"));
      merken();""")
    assert weiter["werte"][0] == "Neuer" and weiter["speichern"]
    assert spaet["werte"][0] == "Neu"
    assert zurueck["werte"][0] == "Alt", "gespeichert ist inzwischen Neu, also ist Alt eine offene Eingabe"


@mit_node
def test_nur_lesen(tmp_path):
    bild, = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort({ ...zeile("Alt"), aendern: false });
      await absenden("firmendaten-form");
      if (offen.length) throw new Error("trotzdem gespeichert");
      merken();""")
    assert bild["werte"] == ALT and bild["gesperrt"] == [True] * 5 and not bild["speichern"] and bild["nurLesen"]


@mit_node
def test_hinweis_fehlt_beim_laden_und_beim_tippen(tmp_path):
    geladen, getippt, nur_leerraum = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(zeile("Alt", { hinweis: "" }));
      merken();
      tippen("firma-hinweis", "Satz.");
      merken();
      tippen("firma-hinweis", " \\n");
      merken();""")
    assert geladen["ohneHinweis"] and not getippt["ohneHinweis"] and nur_leerraum["ohneHinweis"]


@mit_node
def test_ohne_firmendaten_warnt_erst_eine_eingabe(tmp_path):
    # Unberuehrt steht nur "Noch keine Firmendaten eingetragen." da; vor dem Speichern warnt die Seite trotzdem.
    bilder = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(LEER);
      merken();
      for (const feld of FELDER) { tippen(feld, "x"); merken(); tippen(feld, ""); merken(); }""")
    assert bilder[0]["leer"] and not bilder[0]["ohneHinweis"]
    for i, kennung in enumerate(FIRMA_KENNUNGEN.values()):
        getippt, wieder_leer = bilder[1 + 2 * i], bilder[2 + 2 * i]
        assert getippt["ohneHinweis"] == (kennung != "firma-hinweis"), kennung
        assert not wieder_leer["ohneHinweis"], kennung


@mit_node
def test_zurueck_zur_organisation_waehrend_sie_noch_speichert(tmp_path):
    # Hin und zurueck: Das Laden wartet auf das Speichern, sonst kaeme der alte Stand ins Formular und das
    # naechste Speichern schriebe ihn ueber den neuen.
    wartet, gespeichert, da = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(zeile("Alt"));
      tippen("firma-hinweis", "Neuer Satz.");
      await absenden("firmendaten-form");
      wechseln("markeb");
      await ruhe();
      await holen("GET", "markeb").antwort(LEER);
      wechseln("acme");
      await ruhe();
      keine("GET");
      merken();
      await holen("PUT", "acme").antwort(zeile("Alt", { hinweis: "Neuer Satz." }));
      merken();
      await holen("GET", "acme").antwort(zeile("Alt", { hinweis: "Neuer Satz." }));
      merken();""")
    for bild in (wartet, gespeichert):
        assert bild["werte"] == NICHTS and bild["gesperrt"] == [True] * 5 and not bild["speichern"]
    assert da["werte"] == ["Alt", "Weg 1\nOrt", "", "Neuer Satz.", ""] and da["speichern"]


@mit_node
def test_laden_geht_weiter_wenn_das_speichern_davor_scheitert(tmp_path):
    bild, = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(zeile("Alt"));
      tippen("firma-name", "Neu");
      await absenden("firmendaten-form");
      wechseln("markeb");
      wechseln("acme");
      await ruhe();
      keine("GET");
      await holen("PUT", "acme").antwort({ detail: "Gestört" }, 503);
      await holen("GET", "acme").antwort(zeile("Alt"));
      merken();""")
    assert bild["werte"] == ALT and bild["speichern"]
    assert bild["meldung"] == "Firmendaten von „acme“ nicht gespeichert: Gestört"


@mit_node
def test_andere_organisation_speichert_waehrend_die_erste_noch_laeuft(tmp_path):
    offen, laeuft, fertig = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(zeile("Alt"));
      tippen("firma-name", "Neu");
      await absenden("firmendaten-form");
      wechseln("markeb");
      await ruhe();
      await holen("GET", "markeb").antwort(zeile("Andere"));
      merken();
      await absenden("firmendaten-form");
      await holen("PUT", "acme").antwort(zeile("Neu"));
      merken();
      await holen("PUT", "markeb").antwort(zeile("Andere"));
      merken();""")
    assert offen["speichern"]
    assert not laeuft["speichern"], "das Ende des ersten Speicherns gibt das zweite nicht frei"
    assert fertig["speichern"] and fertig["werte"][0] == "Andere"


@mit_node
@pytest.mark.parametrize("methode", ["GET", "PUT"])
def test_andere_person_bekommt_keine_antwort_der_vorigen(tmp_path, methode):
    spaet, da = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(zeile("Alt"));
      tippen("firma-name", "Neu");
      if ("METHODE" === "PUT") await absenden("firmendaten-form"); else await nachladen();
      const alt = holen("METHODE", "acme");
      $("abmelden").hoerer.click();
      await ruhe();
      let weiter;
      teamsWarten = new Promise((f) => { weiter = f; });      // die eigene Abfrage ist noch nicht unterwegs
      await anmelden();
      await alt.antwort(zeile("Neu"));
      merken();
      weiter();
      await ruhe();
      await holen("GET", "acme").antwort({ ...zeile("Neu"), aendern: false });
      merken();""".replace("METHODE", methode))
    assert spaet["werte"] == NICHTS and spaet["gesperrt"] == [True] * 5 and not spaet["speichern"]
    assert "gespeichert" not in spaet["meldung"]
    assert da["werte"][0] == "Neu" and da["gesperrt"] == [True] * 5 and da["nurLesen"] and not da["speichern"]


@mit_node
def test_spaete_fehler_nach_einem_wechsel(tmp_path):
    laden, speichern = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(zeile("Alt"));
      await nachladen();
      await absenden("firmendaten-form");
      wechseln("markeb");
      await ruhe();
      await holen("GET", "acme").antwort({ detail: "Gestört" }, 503);
      merken();
      await holen("PUT", "acme").antwort({ detail: "Gestört" }, 503);
      merken();
      holen("GET", "markeb");""")
    assert laden["meldung"] == "", "das Laden der vorigen geht niemanden mehr an"
    assert speichern["meldung"] == "Firmendaten von „acme“ nicht gespeichert: Gestört"


@mit_node
def test_andere_ansicht_waehrend_des_ladens_verliert_die_antwort_nicht(tmp_path):
    bild, = _firma_lauf(tmp_path, """
      $("org-neu-zeigen").hoerer.click();
      $("org-neu-abbrechen").hoerer.click();
      await holen("GET", "acme").antwort(zeile("Alt"));
      merken();""")
    assert bild["werte"] == ALT and bild["speichern"]


@mit_node
def test_wechsel_waehrend_des_wartens_fragt_nicht_mehr(tmp_path):
    bild, = _firma_lauf(tmp_path, """
      await holen("GET", "acme").antwort(zeile("Alt"));
      await absenden("firmendaten-form");
      await nachladen();
      wechseln("markeb");
      await ruhe();
      await holen("GET", "markeb").antwort(zeile("Andere"));
      await holen("PUT", "acme").antwort(zeile("Alt"));
      keine("GET");
      merken();""")
    assert bild["werte"][0] == "Andere" and bild["speichern"]
