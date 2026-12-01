"""Etagen-Ansicht der Entscheidungen (Plan 28.11.2026, Baustufe A).

Geprueft wird: die Zuordnung Stufe/Weg -> Etage und Ausgang, dass beide Felder an der
Entscheidung haengen und auch ausserhalb der Ansicht hinausgehen (nur Kennungen), dass die
Seite eingebunden ist und die Dateien da sind, und die Logik der Seite ueber node.
Was nur in der laufenden App pruefbar ist (Bild, Speicher des Grafikkontexts), steht im Commit.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))

from core import decision_graph as dgmod  # noqa: E402
from core import entscheidung_graph as eg  # noqa: E402
from web.routers import introspection as intro  # noqa: E402

STATISCH = WURZEL / "web" / "static" / "etagen"
SEITE = WURZEL / "web" / "templates" / "unified_brain_dashboard.html"


@pytest.mark.parametrize("stufe, weg, etage", [
    ("abkuerzung-regex", "plan-executor", "muster"),
    ("ideen-fest", "plan-executor", "muster"),
    ("lesesatz-fest", "plan-executor", "muster"),
    ("desktop-fest", "plan-executor", "muster"),
    ("ideen-lokal", "ideen-lokal", "muster"),
    ("lesen-fehlt", "lesen-fehlt", "muster"),
    ("planer", "plan-executor", "planung"),
    ("som-planner", "som-planner", "planung"),
    ("easy-chat", "easy-chat", "planung"),
    ("chat", "chat", "planung"),
    ("meta-reject", "meta-reject", "einordnung"),
    ("no-plan", "no-plan", "einordnung"),
    ("hoeflichkeit", "hoeflichkeit", "gespraech"),
    ("ideen-rueckfrage", "ideen-rueckfrage", "gespraech"),
    ("recherche-gestartet", "recherche-gestartet", "gespraech"),
    ("coding-fehler", "coding-fehler", "gespraech"),
    ("sales", "sales", "gespraech"),
    ("plan", "ganz-neuer-weg", "unbekannt"),
    ("", "", "unbekannt"),
    (None, None, "unbekannt"),
])
def test_etage_aus(stufe, weg, etage):
    assert eg.etage_aus(stufe, weg) == etage
    assert etage in eg.ETAGEN or etage == "unbekannt"


def test_die_stufe_aus_der_plan_id_schlaegt_den_weg():
    # Ein fester Weg fuehrt einen Einschritt-Plan aus: der Weg heisst dann "plan-executor".
    assert eg.etage_aus("ideen-fest", "plan-executor") == "muster"
    # Unbekannte Vorsilbe ("plan"), aber bekannter Weg: der Weg entscheidet.
    assert eg.etage_aus("plan", "plan-executor") == "planung"


def test_jede_stufe_aus_einer_plan_id_hat_eine_etage():
    for _vorsilbe, stufe in eg._STUFE_NACH_VORSILBE:
        assert eg.etage_aus(stufe, "plan-executor") != "unbekannt", stufe


@pytest.mark.parametrize("weg, ok, ausgang", [
    ("plan-executor", True, "erledigt"),
    ("plan-executor", False, "fehler"),
    ("ideen-rueckfrage", True, "rueckfrage"),
    ("sales", None, "rueckfrage"),
    ("meta-reject", True, "absage"),
    ("lesen-fehlt", False, "absage"),
    ("recherche-fehler", None, "fehler"),
    ("recherche-gestartet", True, "angenommen"),
    ("hoeflichkeit", True, "antwort"),
    ("easy-chat", True, "antwort"),
    ("ohne-weg", None, "antwort"),
])
def test_ausgang_aus(weg, ok, ausgang):
    assert eg.ausgang_aus(weg, ok) == ausgang


def test_entscheidung_traegt_etage_und_ausgang():
    nodes, edges = [], []
    dgmod.DecisionGraph._entscheidung_teil([
        {"eid": "ent_aa11bb22", "trace_id": "aa11bb22", "weg": "plan-executor", "stufe": "ideen-fest",
         "ok": True, "bereich": "ideas", "text": "Leg eine Notiz zu Thema A an", "ts": 1.0},
        {"eid": "ent_cc33dd44", "trace_id": "cc33dd44", "weg": "meta-reject", "stufe": "meta-reject",
         "ok": True, "ts": 2.0},
    ], nodes, edges)
    ents = {n["data"]["id"]: n["data"] for n in nodes if n["data"]["type"] == "entscheidung"}
    assert (ents["ent_aa11bb22"]["etage"], ents["ent_aa11bb22"]["ausgang"]) == ("muster", "erledigt")
    assert (ents["ent_cc33dd44"]["etage"], ents["ent_cc33dd44"]["ausgang"]) == ("einordnung", "absage")


def test_etage_und_ausgang_gehen_auch_ohne_text_hinaus():
    nodes, edges = [], []
    dgmod.DecisionGraph._entscheidung_teil([
        {"eid": "ent_aa11bb22", "trace_id": "aa11bb22", "weg": "plan-executor", "stufe": "planer",
         "ok": False, "bereich": "ideas", "text": "Plane drei Schritte fuer das Beispielprojekt", "ts": 1.0},
    ], nodes, edges)
    sicher = intro._ohne_text({"connected": True, "nodes": nodes, "edges": edges})
    ent = next(n["data"] for n in sicher["nodes"] if n["data"]["type"] == "entscheidung")
    assert (ent["etage"], ent["ausgang"]) == ("planung", "fehler")
    assert "Beispielprojekt" not in str(sicher)


def test_dateien_der_ansicht_sind_da():
    for name in ("etagen-logik.js", "etagen-flach.js", "etagen-ansicht.js", "three.min.js", "OrbitControls.js"):
        assert (STATISCH / name).is_file(), name
    assert "SPDX-License-Identifier: MIT" in (STATISCH / "three.min.js").read_text(encoding="utf-8")[:300]


def test_seite_bindet_die_ansicht_ein():
    html = SEITE.read_text(encoding="utf-8")
    assert '/static/etagen/etagen-logik.js' in html
    assert '/static/etagen/etagen-ansicht.js' in html
    assert 'id="wsEtagen"' in html and 'id="wsEtagenKnopf"' in html
    assert "window.EtagenAnsicht.daten(data)" in html
    # three.js kommt nicht mit der Seite, sondern erst beim Oeffnen der Ansicht.
    assert "three.min.js" not in html


def test_ansicht_schreibt_nur_maskierten_text_in_die_seite():
    """Der Satztext kommt nur an einer Stelle in die Seite, und dort maskiert."""
    import re

    # Seit Baustufe A (01.12.2026) zeichnet etagen-flach.js den Satz; die Ansicht selbst fasst
    # weder Satztext noch Rueckmeldung an.
    ansicht = (STATISCH / "etagen-ansicht.js").read_text(encoding="utf-8")
    assert re.findall(r"[^\n]*\b\w+\.text\b(?!Content)[^\n]*", ansicht) == []
    assert ".rueckmeldung" not in ansicht
    js = (STATISCH / "etagen-flach.js").read_text(encoding="utf-8")
    stellen = re.findall(r"[^\n]*\b\w+\.text\b(?!Content)[^\n]*", js)
    assert len(stellen) == 1, stellen
    assert "b.text ? '„' + esc(b.text) + '“'" in stellen[0]
    # Die Rueckmeldung wird nur in der einen Funktion gelesen und dort maskiert ausgegeben.
    rueck = js[js.index("function rueckmeldung(b, kurz)"): js.index("function balken(")]
    assert "esc(text)" in rueck
    rest = js.replace(rueck, "")
    assert re.findall(r"[^\n]*\+\s*\w+\.rueckmeldung\b(?!Laenge|\.length)[^\n]*", rest) == []


def test_logik_der_seite_unter_node():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node nicht installiert")
    lauf = subprocess.run(  # noqa: S603
        [node, "--test", str(Path(__file__).with_name("etagen_logik.test.js")),
         str(Path(__file__).with_name("etagen_flach.test.js"))],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120,
        text=True, encoding="utf-8", errors="replace",
    )
    assert lauf.returncode == 0, lauf.stdout[-3000:]


# ── Baustufe A (Entwurf 01.12.2026): die Ansicht laedt selbst und hat drei Stufen ─────────

def test_die_ansicht_laedt_ihre_daten_selbst_und_kennt_drei_stufen():
    ansicht = (STATISCH / "etagen-ansicht.js").read_text(encoding="utf-8")
    assert "/api/decision_graph/etagen?seit_s=" in ansicht and "/api/decision_graph/satz/" in ansicht
    assert "EtagenFlach.weg(" in ansicht and "EtagenFlach.satz(" in ansicht
    assert "visibilityState" in ansicht and "zaehlText(" in ansicht and "befehleAusZeilen(" in ansicht
    assert "http://" not in ansicht and "https://" not in ansicht        # nur relative Pfade (Text-Regel)
    assert "L.FENSTER" in ansicht and "alle geladenen" not in ansicht
    assert "seitS: 86400" in ansicht
    assert "15000" in ansicht and "60000" in ansicht                     # Auffrischen 15 s und 60 s
    assert "neuLaden" in ansicht


def test_die_flache_datei_ist_da_und_vor_der_ansicht_eingebunden():
    assert (STATISCH / "etagen-flach.js").is_file()
    seite = SEITE.read_text(encoding="utf-8")
    assert '/static/etagen/etagen-flach.js' in seite
    assert (seite.index('/static/etagen/etagen-logik.js') < seite.index('/static/etagen/etagen-flach.js')
            < seite.index('/static/etagen/etagen-ansicht.js'))


def test_die_ansicht_entschaerft_nicht_doppelt_und_kennt_den_text_der_stufen():
    ansicht = (STATISCH / "etagen-ansicht.js").read_text(encoding="utf-8")
    assert "L.ladeMeldung(" in ansicht
    assert "Abfrage gescheitert" in (STATISCH / "etagen-logik.js").read_text(encoding="utf-8")
    assert "data-zurueck" in ansicht and "data-mehr" in ansicht
    liesmich = (STATISCH / "LIESMICH.md").read_text(encoding="utf-8")
    assert "etagen-flach.js" in liesmich and "/api/decision_graph/etagen" in liesmich


# ── Reiter "Decisions": Etagen als Einstieg, der alte flache Graph ausgeblendet ───────────

def _element(seite: str, kennung: str) -> str:
    stelle = seite.index(f'id="{kennung}"')
    return seite[seite.rindex("<", 0, stelle): seite.index(">", stelle) + 1]


@pytest.mark.parametrize("kennung", [
    "wsDecisionsQuery", "wsDtRefreshKnopf", "wsDtAllesKnopf", "wsEtagenKnopf", "wsDtGraph", "wsDtEmpty",
    "wsDtLegende", "wsDecisionsList", "wsDtConn", "wsDtCounts",
])
def test_der_alte_flache_graph_ist_ausgeblendet_nicht_geloescht(kennung):
    kopf = _element(SEITE.read_text(encoding="utf-8"), kennung)
    assert " hidden" in kopf and 'data-ausgeblendet="2026-12-01"' in kopf


def test_ausgeblendetes_bleibt_auch_mit_eigener_display_angabe_unsichtbar():
    seite = SEITE.read_text(encoding="utf-8")
    assert "[data-ausgeblendet] { display: none !important; }" in seite


def test_die_etagen_sind_sichtbar_und_die_buehne_hat_eine_spalte():
    seite = SEITE.read_text(encoding="utf-8")
    etagen = _element(seite, "wsEtagen")
    assert "display:none" not in etagen and " hidden" not in etagen
    assert "grid-template-columns: 1fr;" in _element(seite, "wsDecisionsBody")
    assert "Klick auf einen Weg öffnet alle Sätze, die ihn genommen haben." in seite


def test_decisions_oeffnet_die_etagen_und_fragt_den_alten_graphen_nicht_mehr_ab():
    seite = SEITE.read_text(encoding="utf-8")
    zweig = seite[seite.index("if (name === 'decisions')"): seite.index("if (name === 'self')")]
    assert "EtagenAnsicht.oeffnen" in zweig and "_wsDtPollStart" not in zweig and "wsLoadDecisions" not in zweig
    assert "function wsLoadDecisions" in seite and "function _wsDtPollStart" in seite      # Code bleibt
    assert "function _wsEtagenUmschalten" in seite


def test_der_zaehler_am_reiter_zaehlt_die_saetze_der_letzten_24_stunden():
    seite = SEITE.read_text(encoding="utf-8")
    assert "/api/decision_graph/etagen?seit_s=86400&limit=1" in seite
    # Die alte Abfrage (hoechstens 50 Saetze) schreibt den Zaehler nicht mehr.
    assert "decBadge.textContent = stats.entscheidungen" not in seite


# ── Die anderen Reiter: in Worten beschriftet, drei leere oder kaputte ausgeblendet ───────

@pytest.mark.parametrize("reiter", ["chat", "events", "thoughts"])
def test_drei_reiter_sind_ausgeblendet_und_ihr_bereich_bleibt(reiter):
    seite = SEITE.read_text(encoding="utf-8")
    stelle = seite.index(f'data-ws="{reiter}"')
    kopf = seite[seite.rindex("<button", 0, stelle): seite.index(">", stelle) + 1]
    assert " hidden" in kopf and 'data-ausgeblendet="2026-12-01"' in kopf
    assert f'data-pane="{reiter}"' in seite


@pytest.mark.parametrize("reiter", ["brain", "routing", "kg", "decisions", "self"])
def test_die_anderen_reiter_bleiben_sichtbar(reiter):
    seite = SEITE.read_text(encoding="utf-8")
    stelle = seite.index(f'data-ws="{reiter}"')
    kopf = seite[seite.rindex("<button", 0, stelle): seite.index(">", stelle) + 1]
    assert " hidden" not in kopf


def test_beschriftungen_in_worten():
    seite = SEITE.read_text(encoding="utf-8")
    for text in ("Satz testen", "Der Satz wird wirklich ausgeführt.", "seit dem letzten Neustart des Gehirns",
                 "Selbstbild", "Was das Gehirn über sich gelernt hat",
                 "Art des Satzes / Fähigkeit", "Zutrauen", "Anzahl"):
        assert text in seite, text


def test_der_verweis_auf_die_leere_cluster_seite_ist_ausgeblendet():
    seite = SEITE.read_text(encoding="utf-8")
    stelle = seite.index('href="/klotski3d"')
    verweis = seite[seite.rindex("<a", 0, stelle): seite.index(">", stelle) + 1]
    assert " hidden" in verweis and 'data-ausgeblendet="2026-12-01"' in verweis
    assert 'id="seedRowboatBtn"' in seite and 'id="cteToggle"' in seite        # unveraendert da


def test_ausgeblendete_reiter_oeffnen_sich_nicht_ueber_die_adresse():
    seite = SEITE.read_text(encoding="utf-8")
    assert "const known = ['brain','routing','kg','decisions','self'];" in seite
    assert "'chat','routing'" not in seite


# ── Wissens-Sammlungen: eine Tabelle, die sagt, was es gibt ───────────────────────────────

def test_die_sammlungen_haben_eine_tabelle_und_einen_ehrlichen_platzhalter():
    seite = SEITE.read_text(encoding="utf-8")
    assert 'id="wsKgSammlungen"' in seite and "WS_SAMMLUNGEN" in seite and "/api/kg/stats" in seite
    assert "noch nicht beschrieben" in seite
    # Keine Zahl raten: scheitert eine Sammlung, steht ein Strich da, keine Null.
    assert "nicht erreichbar" in seite
    tabelle = seite[seite.index("async function wsKgSammlungenLaden"): seite.index("// Ende wsKgSammlungenLaden")]
    assert "_wsEsc(" in tabelle and "/api/kg/search" not in tabelle          # keine Inhalte, nur Zahlen
    assert "wsKgSammlungenLaden()" in seite[seite.index("function wsKgInit"):][:900]


# ── Nachbesserung nach dem Gegenlesen (01.12.2026) ────────────────────────────────────────

def test_wechsel_auf_brain_schliesst_die_etagen_vor_der_fruehen_rueckkehr():
    seite = SEITE.read_text(encoding="utf-8")
    funktion = seite[seite.index("function wsSwitchTab(name)"):][:2500]
    assert "EtagenAnsicht.schliessen()" in funktion
    # Der Reiter Brain kehrt frueh zurueck; das Schliessen muss davor stehen, sonst laufen
    # Grafikkontext und Abfragetakt im Hintergrund weiter.
    assert funktion.index("EtagenAnsicht.schliessen()") < funktion.index("if (name === 'brain')")


def test_die_ansicht_verwirft_veraltete_antworten_und_zeigt_bei_fehlern_keine_alten_daten():
    ansicht = (STATISCH / "etagen-ansicht.js").read_text(encoding="utf-8")
    assert "L.antwortPasst(antwort, meins.seitS)" in ansicht       # Antwort fuer ein altes Fenster faellt weg
    assert "L.fensterNameAus(z.antwort.fenster_s)" in ansicht       # Beschriftung aus der Antwort, nicht aus der Auswahl
    assert "L.ladeMeldung(" in ansicht
    laden = ansicht[ansicht.index("async function laden("): ansicht.index("function takten()")]
    assert "z.antwort = null" in laden and "z.alle = []" in laden   # Fehler: keine alte Ansicht
    assert "z.stufe > 1" in laden                                    # in Stufe 2 und 3 nicht unter den Haenden neu zeichnen
    baum = ansicht[ansicht.index("async function baumLaden"): ansicht.index("function flachZeigen()")]
    assert "z.baumSpur = null" in baum                               # gescheitertes Laden wird nicht gemerkt


# Die Saetze, die der Betreiber fuer die Tabelle der Wissens-Sammlungen freigegeben hat (01.12.2026,
# zwoelf auf einmal, ideen_karten einzeln am selben Tag). Ein neuer Satz kommt erst hierher, wenn er
# freigegeben ist; bis dahin zeigt die Seite fuer die Sammlung "noch nicht beschrieben".
FREIGEGEBENE_SAETZE = {
    "episodic": "Was das Gehirn erlebt hat: Gedanken, Antworten und je ausgeführtem Plan eine Zusammenfassung.",
    "semantic": "Was das Gehirn weiß: einzelne Fakten und Begriffe.",
    "procedural": "Was das Gehirn tun kann: die Bereiche und die Arten von Ereignissen.",
    "state": "Momentaufnahmen des inneren Zustands des Gehirns.",
    "artifacts": "Dinge von außen, auf die es verweist: Bubbles, Ideen und Wissensdokumente.",
    "aggregated": "Themen, Befunde und Entscheidungen, die aus Gesprächen verdichtet wurden.",
    "mirofish": "Spiegel der Einträge aus MiroFish, nur zum Lesen.",
    "decisions": "Frühere Pläne mit ihrem Ausgang, um ähnliche Fälle wiederzufinden.",
    "self": "Das Selbstbild: je Art von Satz und Fähigkeit, wie oft sie gelang.",
    "episodic_archive": "Ältere Erlebnisse, aus der normalen Suche herausgenommen, nicht gelöscht.",
    "semantic_archive": "Älteres Wissen, aus der normalen Suche herausgenommen, nicht gelöscht.",
    "execlog": "Das Ausführungsprotokoll: je Schritt, was behauptet und was geprüft wurde.",
    "ideen_karten": "Die Texte der Ideen-Karten für die Suche nach Bedeutung. Nur diese Suche liest sie.",
}


def _tabelle_der_sammlungen() -> str:
    seite = SEITE.read_text(encoding="utf-8")
    return seite[seite.index("const WS_SAMMLUNGEN = {"): seite.index("async function wsKgSammlungenLaden")]


def test_die_freigegebenen_saetze_stehen_woertlich_in_der_seite():
    tabelle = _tabelle_der_sammlungen()
    for name, satz in FREIGEGEBENE_SAETZE.items():
        assert f"    {name}: '{satz}'," in tabelle, name


def test_in_der_tabelle_steht_kein_satz_der_nicht_freigegeben_ist():
    """Wer einen Satz in die Seite schreibt, muss ihn auch hier eintragen. Das ist der Moment, in dem
    die Freigabe des Betreibers gefragt ist."""
    eintraege = re.findall(r"^    (\w+): '", _tabelle_der_sammlungen(), flags=re.MULTILINE)
    assert sorted(eintraege) == sorted(FREIGEGEBENE_SAETZE)
    assert "nicht vom Betreiber freigegeben" not in _tabelle_der_sammlungen()


def test_eine_neue_sammlung_braucht_keinen_satz():
    """Bis 01.12.2026 verlangte dieser Test fuer JEDE Sammlung einen Eintrag. Eine neue Sammlung
    (ideen_karten) erzwang so einen Satz, den der Betreiber nicht gesehen hatte. Die Seite hat dafuer
    den Platzhalter; der Test verlangt nur noch, dass es ihn gibt."""
    from core.qdrant_kg import COLLECTIONS

    seite = SEITE.read_text(encoding="utf-8")
    assert "WS_SAMMLUNGEN[name] || 'noch nicht beschrieben'" in seite
    # Jeder freigegebene Name ist eine echte Sammlung (oder das Ausfuehrungsprotokoll); kein Satz haengt in der Luft.
    assert set(FREIGEGEBENE_SAETZE) <= set(COLLECTIONS) | {"execlog"}


def test_die_flache_ansicht_beginnt_unter_der_leiste():
    """Bricht die Leiste bei schmalem Fenster um, darf sie den Kopf von Stufe 2 und 3 nicht verdecken."""
    ansicht = (STATISCH / "etagen-ansicht.js").read_text(encoding="utf-8")
    assert "function flachOben()" in ansicht
    koerper = ansicht.split("function flachOben()")[1].split("\n  }")[0]
    assert "offsetHeight" in koerper and "z.flach.style.top" in koerper
    assert ansicht.count("flachOben();") >= 3            # beim Stufenwechsel, nach dem Zählen, bei neuer Größe


def test_die_ansicht_sagt_der_flachen_stufe_ob_der_baum_laedt_oder_fehlt():
    """Ohne das stand in Stufe 3 "Der Bereich hat nichts zurückgemeldet", solange die Abfrage lief
    oder nachdem sie gescheitert war."""
    ansicht = (STATISCH / "etagen-ansicht.js").read_text(encoding="utf-8")
    assert "baumStand" in ansicht and "baumFehler" in ansicht
    assert "'laedt'" in ansicht and "'fehler'" in ansicht
