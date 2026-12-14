"""Das Portfolio folgt der Marke der Anfrage (Welle 1a, Aufgabe 3).

Die Marke kommt nur aus dem Ergebnis des Einlass (`organisation_der_anfrage`), gewaehlt mit dem Kopf
`X-VibeMind-Organisation`. Ohne Kopf gilt die eingestellte Organisation `firma` wie bisher. Ein Datensatz einer
anderen Marke ist fuer die Anfrage nicht da: 404 auf jedem Weg mit seiner Kennung, und eine fremde Kennung im
Rumpf wirkt wie eine unbekannte. Eine Marke, die die Auskunft nicht erlaubt hat, ist 403, nie still die Daten der
eingestellten. Die Laeufe der Agenten (Pruefer, Fuehrer, Planer, Auskunft) bekommen nur Daten der Marke der
Anfrage und schreiben nur dort. Eine Marke entsteht nur ueber `verwalten --organisation`, nie durch eine Anfrage.

Der Einlass fragt nie das Netz, sondern `hilfen.Holen`. Alle Werte sind erfunden.
"""
from __future__ import annotations

import re
import uuid
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from spaces.portfolio import verwalten, zutritt
from spaces.portfolio.beispiel import BeispielPruefer
from spaces.portfolio.dienst import KEIN_ZUGANG, NICHT_ANGEMELDET, NICHT_EINGERICHTET, RUMPF_MAX, app_bauen
from spaces.portfolio.gespraech import FuehrerAntwort
from spaces.portfolio.lauf import LAEUFE
from spaces.portfolio.pg_speicher import PgSpeicher
from spaces.portfolio.plan import BeispielPlaner, PlanAnteil, PlanPaket
from spaces.portfolio.speicher import SpeicherImGedaechtnis
from spaces.portfolio.tests.hilfen import (ORG, T, Holen, auskunft, bewertet, einlass_fuer, firma, kennung,
                                           speicher_fixture, vorhaben)
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.zugang.einlass import KOPF_ORGANISATION

MARKE = "markeb"            # eine andere Marke unter derselben uebergeordneten Organisation; ORG ist die Heim-Marke
UEBER = "plattform"
PERSONEN = ("Ida", "Ilja", "Gesa", "Kira", "Kemal", "Mara", "Milo")     # wie hilfen.firma
GRETA = "wert-greta"        # die erste Geschaeftsfuehrung von markeb, angelegt mit verwalten
GRUND = "Der Vertrag mit dem Kunden verlangt es bis März."
DSN = "postgresql://portfolio_dienst:geheimes-wort@127.0.0.1:5432/postgres"


def wert(person: str) -> str:
    return f"wert-{person.lower()}"


def holen_beide() -> Holen:
    """Jede Person der Firma darf in beiden Marken ins Portfolio, mit derselben Kennung `member:<vorname klein>`;
    Greta (`member:greta`) nur in markeb."""
    antworten: dict[str | tuple[str, str], tuple[int, bytes]] = {}
    for person in PERSONEN:
        antworten[(ORG, wert(person))] = auskunft(ORG, kennung=person.lower())
        antworten[(MARKE, wert(person))] = auskunft(MARKE, kennung=person.lower(), ueber=UEBER)
    antworten[(MARKE, GRETA)] = auskunft(MARKE, kennung="greta", ueber=UEBER)
    return Holen(antworten)


class Agenten:
    """Pruefer, Fuehrer, Planer und Auskunft, die jede Unterlage mitschreiben. Pruefer und Planer antworten wie
    die Beispiele, der Fuehrer und die Auskunft mit festem Text."""

    kennung = "spion"   # nicht "vorfuehrung": jeder Lauf bucht wie im Betrieb

    def __init__(self) -> None:
        self.unterlagen: dict[str, list[object]] = {"pruefer": [], "fuehrer": [], "planer": [], "auskunft": []}

    def laeufe(self) -> dict[str, int]:
        return {art: len(liste) for art, liste in self.unterlagen.items() if liste}

    def bewerten(self, unterlage):
        self.unterlagen["pruefer"].append(unterlage)
        return BeispielPruefer().bewerten(unterlage)

    def vorschlagen(self, unterlage):
        self.unterlagen["planer"].append(unterlage)
        return BeispielPlaner().vorschlagen(unterlage)

    def antwort_fuer(self, art: str, unterlage) -> object:
        self.unterlagen[art].append(unterlage)
        return FuehrerAntwort("Was ist das Ziel?", {}) if art == "fuehrer" else "Zwei Projekte laufen."


class _Rolle:
    """Ein Agent der Art `art` ueber den gemeinsamen `Agenten` (Fuehrer und Auskunft heissen beide `antworten`)."""

    kennung = Agenten.kennung

    def __init__(self, agenten: Agenten, art: str) -> None:
        self.agenten, self.art = agenten, art

    def antworten(self, unterlage):
        return self.agenten.antwort_fuer(self.art, unterlage)


def welt(stufe: str = "scharf", holen: Holen | None = None, ueber: str = UEBER, s=None,
         seiten_offen: bool = True) -> SimpleNamespace:
    """Ein Speicher (Vorgabe: im Gedaechtnis) und die App darueber, mit dem echten Zutritt, einem Einlass ohne Netz
    und Agenten, die jeden Lauf mitschreiben. Eingestellt ist `ORG`."""
    s = SpeicherImGedaechtnis() if s is None else s
    holen = holen if holen is not None else holen_beide()
    agenten = Agenten()
    wer = zutritt.wer_bauen(einlass_fuer(holen, stufe, ORG, ueber), ORG, s)
    app = app_bauen(s, wer, uhr=lambda: T, pruefer=agenten, fuehrer=_Rolle(agenten, "fuehrer"), planer=agenten,
                    auskunft=_Rolle(agenten, "auskunft"), seiten_offen=seiten_offen)
    return SimpleNamespace(s=s, holen=holen, app=app, agenten=agenten)


def client(w: SimpleNamespace, wert_: str, kopf: str | None = None) -> TestClient:
    koepfe = {"authorization": f"Bearer {wert_}"}
    if kopf is not None:
        koepfe[KOPF_ORGANISATION] = kopf
    return TestClient(w.app, headers=koepfe)


def als(w: SimpleNamespace, org: str, person: str = "Gesa") -> TestClient:
    """Eine Anfrage von `person` fuer `org`: die Heim-Marke ohne Kopf, jede andere mit Kopf."""
    return client(w, wert(person), None if org == ORG else org)


def organisationen(s) -> list[str]:
    """Die Organisationen, die es im Speicher gibt: in Postgres die Zeilen von portfolio.organisation."""
    if isinstance(s, PgSpeicher):
        with s._lesen() as conn:
            return [z[0] for z in conn.execute("select org from portfolio.organisation order by org").fetchall()]
    return sorted(s._orgs)


def einrichten(s, org: str) -> dict[str, str]:
    """Die Firma in `org`, direkt im Speicher, mit je einem Datensatz jeder Art, die ein Weg ueber ihre Kennung
    erreicht: Ziel, Anwaerter, ein bewertetes Vorhaben mit Beleg, ein angenommenes Projekt mit offenem Plan, ein
    laufendes externes Projekt mit Anteil, Paket und Vorziehen, ein Gespraech von Milo. Gibt die Kennungen."""
    firma(s, org)
    k = {name: kennung(s, name, org) for name in ("IT", "Kundenservice", "Marketing", "Ida", "Ilja", "Gesa", "Kira",
                                                  "Milo", "Mara")}
    ziel = s.ziel_anlegen(org, "Weniger Anrufe", k["Gesa"], T)
    anwaerter = s.anwaerter_melden(org, "member:nora", "Nora", T)
    _, vorhaben_id = vorhaben(s, org=org)
    bewertet(s, vorhaben_id, 5, org=org)
    beleg = s.belege(org, vorhaben_id)[0]
    angenommen = s.projekt_anlegen(org, "Neue Kasse", "intern", "Kundenservice", k["Kira"], k["Kira"], T,
                                   stand="angenommen")
    plan = s.plan_anlegen(org, angenommen.id, T)
    s.plan_fuellen(org, plan.id, (
        PlanAnteil(k["IT"], "2027-01", "2027-03", (PlanPaket("Vorbereitung", 4, False),)),
        PlanAnteil(k["Marketing"], "2027-02", "2027-04", (PlanPaket("Kampagne", 8, False),))),
        "Je Abteilung ein Anteil.", T)
    laufend = s.projekt_anlegen(org, f"Neues Lager {org}", "extern", "Lager GmbH", k["Kira"], k["Milo"], T)
    anteil = s.anteil_anlegen(org, laufend.id, k["Kundenservice"], "2027-01", "2027-03", k["Kira"], T)
    paket = s.paket_anlegen(org, anteil.id, "Regale aufbauen", 5, k["Kira"], T)
    s.vorziehen_setzen(org, laufend.id, GRUND, k["Gesa"], T)
    gespraech = s.gespraech_beginnen(org, k["Milo"], T)
    return {"it": k["IT"], "kundenservice": k["Kundenservice"], "marketing": k["Marketing"], "ida": k["Ida"],
            "ilja": k["Ilja"], "kira": k["Kira"], "ziel": ziel.id, "anwaerter": anwaerter.id,
            "vorhaben": vorhaben_id, "beleg": beleg.id, "angenommen": angenommen.id, "plan": plan.id,
            "projekt": laufend.id, "anteil": anteil.id, "paket": paket.id, "gespraech": gespraech.id}


KENNUNGEN = ("it", "kundenservice", "marketing", "ida", "ilja", "kira", "ziel", "anwaerter", "vorhaben", "beleg",
             "angenommen", "plan", "projekt", "anteil", "paket", "gespraech")     # die Schluessel von `einrichten`


def unbekannt() -> dict[str, str]:
    """Kennungen in der richtigen Form, die es in keiner Marke gibt."""
    return {name: uuid.uuid4().hex for name in KENNUNGEN}


def stand(s) -> tuple:
    """Alles, was eine Anfrage in einer der beiden Marken aendern koennte, auch Protokoll und gebuchte Laeufe."""
    def je(org: str) -> tuple:
        projekte = s.projekte(org)
        return (s.abteilungen(org), s.mitglieder(org), projekte, s.anwaerter(org), s.ziele(org), s.org_verlauf(org),
                s.kapazitaeten(org), s.vorgezogen(org), s.zugriffe(org), s.schwelle(org),
                [(s.anteile(org, p.id), s.pakete(org, p.id), s.verlauf(org, p.id), s.einreichung(org, p.id),
                  s.belege(org, p.id), s.bewertungen(org, p.id), s.pruefauftrag(org, p.id),
                  s.entscheidungen(org, p.id), s.plaene(org, p.id)) for p in projekte],
                [s.gespraeche_von(org, m.id) for m in s.mitglieder(org)],
                [s.lauf_stand(org, lauf, T) for lauf in LAEUFE])
    return je(ORG), je(MARKE)


def _fuellen(wert_: object, ids: dict[str, str]) -> object:
    if isinstance(wert_, str):
        for name, kennung_ in ids.items():
            wert_ = wert_.replace("{" + name + "}", kennung_)
        return wert_
    if isinstance(wert_, dict):
        return {k: _fuellen(v, ids) for k, v in wert_.items()}
    if isinstance(wert_, list):
        return [_fuellen(v, ids) for v in wert_]
    return wert_


def _antwort(r) -> tuple[int, object]:
    return r.status_code, r.json()


# --- Mit Kopf arbeitet die Anfrage in der Marke --------------------------------------------------

ANGABEN = {
    "name": "Rücksendung im Kundenportal", "art": "intern", "auftraggeber": "Kundenservice",
    "ziel": "Kunden melden Rücksendungen selbst im Portal an.", "nutzen": "Weniger Anrufe im Kundenservice.",
    "profiteure": "Kundenservice und Kunden", "abbruchkriterien": "Nach drei Monaten nutzen weniger als 10 %.",
    "wunschtermin": "2027-06-30", "folge_bei_verzug": "", "risiken": "", "ziel_id": "{ziel}",
    "aufwaende": [{"abteilung_id": "{marketing}", "aufwand_pt": 20, "start_monat": "2027-01", "end_monat": "2027-03"}],
}

speicher = speicher_fixture()


def test_nur_verwalten_richtet_eine_neue_marke_ein(speicher, tmp_path):
    """Eine Anfrage legt keine Marke an, auch nicht ihr Melden. Bis `verwalten --organisation markeb` die erste
    Geschaeftsfuehrung anlegt, sagt `/v1/ich` `eingerichtet: false`, und Melden antwortet 404 mit dem Satz dazu.
    Danach gibt es die Organisation, im Gedaechtnis wie in Postgres (`umfang.anlegen`): Greta legt mit dem Kopf ein
    Vorhaben an und liest es, und es steht nur unter markeb."""
    s = firma(speicher)
    w = welt(s=s)
    assert organisationen(s) == [ORG]
    assert (s.eingerichtet(ORG), s.eingerichtet(MARKE)) == (True, False)
    greta = client(w, GRETA, MARKE)
    assert greta.get("/v1/ich").json() == {"eingeordnet": False, "anwaerter": False, "eingerichtet": False}
    r = greta.post("/v1/ich/melden", json={"name": "Greta"})
    assert (r.status_code, r.json()) == (404, {"fehler": "Das Portfolio ist für diese Marke noch nicht eingerichtet."})
    assert r.json()["fehler"] == NICHT_EINGERICHTET
    assert organisationen(s) == [ORG] and not s.eingerichtet(MARKE)

    (tmp_path / "dsn").write_text(DSN, encoding="utf-8")
    umgebung = {"PORTFOLIO_DSN_FILE": str(tmp_path / "dsn"), "VIBEMIND_ZUGANG_ORGANISATION": ORG}
    befehl = ["erste-geschaeftsfuehrung", "--kennung", "member:greta", "--name", "Greta", "--abteilung", "Betrieb",
              "--organisation", MARKE]
    assert verwalten.main(befehl, umgebung=umgebung, oeffnen=lambda dsn: nullcontext(s), uhr=lambda: T) == 0
    assert organisationen(s) == [ORG, MARKE] and s.eingerichtet(MARKE)
    assert greta.get("/v1/ich").json()["eingerichtet"] is True
    # Eine weitere Person in markeb kann sich jetzt melden.
    neu = client(w, "wert-ole", MARKE)
    w.holen.antworten[(MARKE, "wert-ole")] = auskunft(MARKE, kennung="ole", ueber=UEBER)
    assert neu.get("/v1/ich").json() == {"eingeordnet": False, "anwaerter": False, "eingerichtet": True}
    assert neu.post("/v1/ich/melden", json={"name": "Ole"}).status_code == 201

    angaben = _fuellen(ANGABEN, {"marketing": kennung(s, "Betrieb", MARKE)}) | {"ziel_id": None}
    r = greta.post("/v1/vorhaben", json=angaben)
    assert r.status_code == 201, r.text
    projekt = r.json()["id"]
    assert greta.get(f"/v1/vorhaben/{projekt}").json()["name"] == "Rücksendung im Kundenportal"
    assert s.projekt(MARKE, projekt) is not None and s.projekt(ORG, projekt) is None
    assert als(w, ORG).get(f"/v1/vorhaben/{projekt}").status_code == 404
    assert organisationen(s) == [ORG, MARKE]


@pytest.mark.parametrize("eigen, fremd", [(ORG, MARKE), (MARKE, ORG)], ids=["firma-daten", "markeb-daten"])
def test_marke_ohne_eintraege_liest_leer(eigen, fremd):
    """Eine Marke ohne eigene Projekte liest jede Liste ohne einen Datensatz der anderen; ein einzelnes Projekt der
    anderen ist 404."""
    w = welt()
    ids = einrichten(w.s, eigen)
    firma(w.s, fremd)
    f = als(w, fremd)
    for adresse in LISTEN:
        r = f.get(adresse)
        assert r.status_code == 200, adresse
        assert not [name for name, kennung_ in ids.items() if kennung_ in r.text], adresse
        for text in ("Neue Kasse", "Neues Lager", "Rücksendung", "Weniger Anrufe", "Nora"):
            assert text not in r.text, (adresse, text)
    assert f.get("/v1/eingang").json()["vorhaben"] == []
    assert (f.get("/v1/gespraeche").json(), f.get("/v1/ziele").json(), f.get("/v1/anwaerter").json()) == \
        ([], [], [])
    assert f.get(f"/v1/portfolios/{kennung(w.s, 'Kundenservice', fremd)}").json()["projekte"] == []
    for adresse in (f"/v1/projekte/{ids['projekt']}", f"/v1/vorhaben/{ids['vorhaben']}",
                    f"/v1/projekte/{ids['angenommen']}/plaene"):
        assert f.get(adresse).status_code == 404, adresse
    assert w.agenten.laeufe() == {}


# Jede Liste ohne Kennung im Weg (test_jeder_weg_steht_in_einer_tabelle prueft, dass keine fehlt).
LISTEN = ("/v1/ich", "/v1/abteilungen", "/v1/eingang", "/v1/rangfolge", "/v1/hinweise", "/v1/gespraeche",
          "/v1/mitglieder", "/v1/anwaerter", "/v1/ziele", "/v1/verwaltung/verlauf", "/v1/zugriffe")


# --- Ein Datensatz der anderen Marke ist nicht da: 404 auf jedem Weg ------------------------------

_KAPAZITAET = {"abteilung_id": "{it}", "monat": "2027-01", "tage": 10}

# (Weg in der App, Methode, Adresse mit Platzhaltern, Rumpf, Person). Jeder Weg mit einer Kennung im Weg oder im
# Rumpf steht hier; die Kennungen stammen aus der Marke, die die Anfrage NICHT nennt. Agentenlaeufe: Bewertung
# (Pruefer), Entscheidung (Annahme stoesst den Planer an), Nachricht (Fuehrer), Plan verlangen (Planer).
FREMDE_WEGE = [
    ("/v1/portfolios/{abteilung_id}", "GET", "/v1/portfolios/{kundenservice}", None, "Gesa"),
    ("/v1/projekte/{projekt_id}", "GET", "/v1/projekte/{projekt}", None, "Gesa"),
    ("/v1/projekte/{projekt_id}/anteile", "POST", "/v1/projekte/{projekt}/anteile",
     {"abteilung_id": "{marketing}", "start_monat": "2027-01", "end_monat": "2027-03"}, "Kira"),
    ("/v1/projekte/{projekt_id}/vertrag", "POST", "/v1/projekte/{projekt}/vertrag",
     {"stand": "unterschrieben", "verweis": "Vertrag Nr. 7"}, "Kira"),
    ("/v1/projekte/{projekt_id}/angaben", "POST", "/v1/projekte/{projekt}/angaben", {"name": "Lager Nord"}, "Kira"),
    ("/v1/projekte/{projekt_id}/projektleitung", "POST", "/v1/projekte/{projekt}/projektleitung",
     {"mitglied_id": "{ida}", "begruendung": "Kira ist im Urlaub."}, "Gesa"),
    ("/v1/anteile/{anteil_id}/arbeitspakete", "POST", "/v1/anteile/{anteil}/arbeitspakete",
     {"titel": "Etiketten", "aufwand_pt": 3}, "Kira"),
    ("/v1/arbeitspakete/{paket_id}/stand", "PUT", "/v1/arbeitspakete/{paket}/stand", {"stand": "erledigt"}, "Kira"),
    ("/v1/arbeitspakete/{paket_id}/aufwand", "PUT", "/v1/arbeitspakete/{paket}/aufwand", {"aufwand_pt": 4}, "Kira"),
    ("/v1/vorhaben", "POST", "/v1/vorhaben", ANGABEN, "Milo"),
    ("/v1/vorhaben/{projekt_id}", "GET", "/v1/vorhaben/{vorhaben}", None, "Milo"),
    ("/v1/vorhaben/{projekt_id}", "PUT", "/v1/vorhaben/{vorhaben}", ANGABEN, "Milo"),
    ("/v1/vorhaben/{projekt_id}/belege", "POST", "/v1/vorhaben/{vorhaben}/belege",
     {"zu": "nutzen", "beschreibung": "Umfrage", "verweis": "Ablage"}, "Milo"),
    ("/v1/belege/{beleg_id}/zurueckziehen", "POST", "/v1/belege/{beleg}/zurueckziehen", {}, "Milo"),
    ("/v1/belege/{beleg_id}/gesehen", "POST", "/v1/belege/{beleg}/gesehen", {}, "Gesa"),
    ("/v1/vorhaben/{projekt_id}/bestaetigen", "POST", "/v1/vorhaben/{vorhaben}/bestaetigen", {}, "Milo"),
    ("/v1/projekte/{projekt_id}/bewertung", "POST", "/v1/projekte/{vorhaben}/bewertung", {}, "Gesa"),
    ("/v1/vorhaben/{projekt_id}/entscheidung", "POST", "/v1/vorhaben/{vorhaben}/entscheidung",
     {"art": "angenommen", "projektleitung_id": "{kira}"}, "Gesa"),
    ("/v1/gespraeche/{gespraech_id}", "GET", "/v1/gespraeche/{gespraech}", None, "Milo"),
    ("/v1/gespraeche/{gespraech_id}/nachrichten", "POST", "/v1/gespraeche/{gespraech}/nachrichten",
     {"text": "Wir brauchen ein Rücksendeformular."}, "Milo"),
    ("/v1/gespraeche/{gespraech_id}/uebernehmen", "POST", "/v1/gespraeche/{gespraech}/uebernehmen", {}, "Milo"),
    ("/v1/projekte/{projekt_id}/plaene", "GET", "/v1/projekte/{angenommen}/plaene", None, "Kira"),
    ("/v1/projekte/{projekt_id}/plaene", "POST", "/v1/projekte/{angenommen}/plaene", {}, "Kira"),
    ("/v1/plaene/{plan_id}/anteil", "POST", "/v1/plaene/{plan}/anteil", {"abteilung_id": "{marketing}"}, "Mara"),
    ("/v1/plaene/{plan_id}/ganz", "POST", "/v1/plaene/{plan}/ganz", {}, "Kira"),
    ("/v1/plaene/{plan_id}/verwerfen", "POST", "/v1/plaene/{plan}/verwerfen", {"grund": "Zu groß."}, "Kira"),
    ("/v1/kapazitaet", "PUT", "/v1/kapazitaet", _KAPAZITAET, "Ida"),
    ("/v1/projekte/{projekt_id}/vorziehen", "POST", "/v1/projekte/{projekt}/vorziehen", {"grund": GRUND}, "Gesa"),
    ("/v1/projekte/{projekt_id}/vorziehen/entfernen", "POST", "/v1/projekte/{projekt}/vorziehen/entfernen",
     {"grund": GRUND}, "Gesa"),
    ("/v1/abteilungen/{abteilung_id}/name", "POST", "/v1/abteilungen/{it}/name", {"name": "Technik"}, "Gesa"),
    ("/v1/ziele/{ziel_id}/beenden", "POST", "/v1/ziele/{ziel}/beenden", {"grund": "Erreicht."}, "Gesa"),
    ("/v1/anwaerter/{anwaerter_id}/einordnen", "POST", "/v1/anwaerter/{anwaerter}/einordnen",
     {"abteilung_id": "{it}", "stufe": "mitarbeit"}, "Gesa"),
    ("/v1/anwaerter/{anwaerter_id}/ablehnen", "POST", "/v1/anwaerter/{anwaerter}/ablehnen",
     {"grund": "Unbekannte Person."}, "Gesa"),
    ("/v1/mitglieder/{mitglied_id}/einordnung", "POST", "/v1/mitglieder/{ilja}/einordnung",
     {"abteilung_id": "{marketing}", "stufe": "mitarbeit"}, "Gesa"),
]
# Ohne Kennung eines Datensatzes: Diese Wege legen etwas in der Marke der Anfrage an oder fragen nur sie.
# test_auskunft_kennt_nur_die_marke_der_anfrage prueft die Auskunft.
OHNE_FREMDE_KENNUNG = {("POST", "/v1/ich/melden"), ("POST", "/v1/gespraeche"), ("POST", "/v1/abteilungen"),
                       ("POST", "/v1/ziele"), ("POST", "/v1/auskunft")}

# Eine Kennung der anderen Marke im Rumpf eines Wegs in der eigenen Marke: (Weg, Methode, Adresse, Rumpf, Person).
# Die Adresse nimmt Kennungen der anfragenden Marke, der Rumpf die der anderen.
FREMDE_RUEMPFE = [
    ("/v1/projekte/{projekt_id}/anteile", "POST", "/v1/projekte/{projekt}/anteile",
     {"abteilung_id": "{marketing}", "start_monat": "2027-01", "end_monat": "2027-03"}, "Kira"),
    ("/v1/projekte/{projekt_id}/projektleitung", "POST", "/v1/projekte/{projekt}/projektleitung",
     {"mitglied_id": "{ida}", "begruendung": "Kira ist im Urlaub."}, "Gesa"),
    ("/v1/vorhaben", "POST", "/v1/vorhaben", ANGABEN, "Milo"),
    ("/v1/vorhaben/{projekt_id}", "PUT", "/v1/vorhaben/{vorhaben}", ANGABEN, "Milo"),
    ("/v1/vorhaben/{projekt_id}/entscheidung", "POST", "/v1/vorhaben/{vorhaben}/entscheidung",
     {"art": "angenommen", "projektleitung_id": "{kira}"}, "Gesa"),
    ("/v1/plaene/{plan_id}/anteil", "POST", "/v1/plaene/{plan}/anteil", {"abteilung_id": "{marketing}"}, "Mara"),
    ("/v1/kapazitaet", "PUT", "/v1/kapazitaet", _KAPAZITAET, "Ida"),
    ("/v1/anwaerter/{anwaerter_id}/einordnen", "POST", "/v1/anwaerter/{anwaerter}/einordnen",
     {"abteilung_id": "{it}", "stufe": "mitarbeit"}, "Gesa"),
    ("/v1/mitglieder/{mitglied_id}/einordnung", "POST", "/v1/mitglieder/{ilja}/einordnung",
     {"abteilung_id": "{marketing}", "stufe": "mitarbeit"}, "Gesa"),
]
_PLATZHALTER = re.compile(r"\{[a-z]+\}")     # ein Platzhalter fuer eine Kennung, etwa {marketing}


def test_jeder_weg_steht_in_einer_tabelle():
    w = welt()
    wege = {(m, r.path) for r in w.app.routes if isinstance(r, APIRoute) and r.path.startswith("/v1")
            for m in r.methods}
    mit_kennung = {(m, p) for m, p in wege if "{" in p or m != "GET"}
    assert mit_kennung - {(m, weg) for weg, m, *_ in FREMDE_WEGE} == OHNE_FREMDE_KENNUNG
    assert {p for m, p in wege - mit_kennung} == set(LISTEN)
    # Jeder Rumpf mit einer Kennung eines Datensatzes steht auch in FREMDE_RUEMPFE.
    assert {(m, weg) for weg, m, _, rumpf, _ in FREMDE_WEGE if _PLATZHALTER.search(str(rumpf))} == \
        {(m, weg) for weg, m, *_ in FREMDE_RUEMPFE}


@pytest.mark.parametrize("eigen, fremd", [(ORG, MARKE), (MARKE, ORG)], ids=["firma-daten", "markeb-daten"])
@pytest.mark.parametrize("weg, methode, adresse, rumpf, person", FREMDE_WEGE,
                         ids=[f"{m} {a}" for _, m, a, *_ in FREMDE_WEGE])
def test_fremdes_projekt_ist_404(eigen, fremd, weg, methode, adresse, rumpf, person):
    """Lesen, Aendern und die Laeufe der Agenten mit Kennungen der anderen Marke: dieselbe Antwort wie fuer eine
    Kennung, die es nirgends gibt (mit Kennung im Weg 404), keine Marke aendert sich, kein Agent laeuft. Dieselbe
    Anfrage aus der eigenen Marke bekommt eine andere Antwort."""
    w = welt()
    ids = einrichten(w.s, eigen)
    einrichten(w.s, fremd)                     # die anfragende Marke hat eigene Daten derselben Art
    vorher = stand(w.s)
    leer = unbekannt()
    nirgends = als(w, fremd, person).request(methode, _fuellen(adresse, leer), json=_fuellen(rumpf, leer))
    r = als(w, fremd, person).request(methode, _fuellen(adresse, ids), json=_fuellen(rumpf, ids))
    assert _antwort(r) == _antwort(nirgends)
    if "{" in weg:
        assert r.status_code == 404, r.text
    assert stand(w.s) == vorher
    assert w.agenten.laeufe() == {}
    eigene = als(w, eigen, person).request(methode, _fuellen(adresse, ids), json=_fuellen(rumpf, ids))
    assert eigene.status_code != r.status_code, eigene.text


@pytest.mark.parametrize("eigen, fremd", [(ORG, MARKE), (MARKE, ORG)], ids=["firma-daten", "markeb-daten"])
@pytest.mark.parametrize("weg, methode, adresse, rumpf, person", FREMDE_RUEMPFE,
                         ids=[f"{m} {a}" for _, m, a, *_ in FREMDE_RUEMPFE])
def test_fremde_kennung_im_rumpf_ist_unbekannt(eigen, fremd, weg, methode, adresse, rumpf, person):
    """Ein Weg in der eigenen Marke mit einer Abteilung, einem Mitglied oder Ziel der anderen im Rumpf: dieselbe
    Antwort wie fuer eine Kennung, die es nirgends gibt, und nichts aendert sich. Mit eigenen Kennungen geht er."""
    w = welt()
    ids = einrichten(w.s, eigen)
    eigene_ids = einrichten(w.s, fremd)
    vorher = stand(w.s)
    pfad = _fuellen(adresse, eigene_ids)
    nirgends = als(w, fremd, person).request(methode, pfad, json=_fuellen(rumpf, unbekannt()))
    r = als(w, fremd, person).request(methode, pfad, json=_fuellen(rumpf, ids))
    assert _antwort(r) == _antwort(nirgends)
    assert r.status_code >= 400
    assert stand(w.s) == vorher
    assert w.agenten.laeufe() == {}
    mit_eigenen = als(w, fremd, person).request(methode, pfad, json=_fuellen(rumpf, eigene_ids))
    assert mit_eigenen.status_code < 300, mit_eigenen.text


# --- Die Agenten bekommen nur die Marke der Anfrage und schreiben nur dort ------------------------

def test_auskunft_kennt_nur_die_marke_der_anfrage():
    w = welt()
    heim = einrichten(w.s, ORG)
    marke = einrichten(w.s, MARKE)
    r = als(w, MARKE).post("/v1/auskunft", json={"frage": "Welche Projekte laufen gerade?"})
    assert r.status_code == 200, r.text
    [unterlage] = w.agenten.unterlagen["auskunft"]
    text = repr(unterlage)
    assert marke["projekt"] in text and marke["angenommen"] in text
    assert not [name for name, kennung_ in heim.items() if kennung_ in text]
    assert (w.s.lauf_stand(MARKE, "fuehren", T), w.s.lauf_stand(ORG, "fuehren", T)) == (1, 0)


def test_agentenlaeufe_bleiben_in_der_marke():
    """Bewertung, Nachricht im Gespraech und Annahme (stoesst den Plan an) in markeb: Jeder Agent bekommt das
    Projekt oder Gespraech aus markeb, und nur dort entsteht etwas. Die Heim-Marke bleibt, wie sie war."""
    w = welt()
    einrichten(w.s, ORG)
    ids = einrichten(w.s, MARKE)
    _, neu = vorhaben(w.s, org=MARKE)               # noch nicht bewertet
    heim_vorher = stand(w.s)[0]
    b = als(w, MARKE)
    assert b.post(f"/v1/projekte/{neu}/bewertung", json={}).status_code == 202
    milo = als(w, MARKE, "Milo")
    assert milo.post(f"/v1/gespraeche/{ids['gespraech']}/nachrichten",
                     json={"text": "Wir brauchen ein Rücksendeformular."}).status_code == 202
    r = b.post(f"/v1/vorhaben/{ids['vorhaben']}/entscheidung", json={"art": "angenommen",
                                                                    "projektleitung_id": ids["kira"]})
    assert r.status_code == 200, r.text
    assert w.agenten.laeufe() == {"pruefer": 1, "fuehrer": 1, "planer": 1}
    assert "Neues Lager markeb" in repr(w.agenten.unterlagen["pruefer"][0])
    assert "Neues Lager firma" not in repr(w.agenten.unterlagen["pruefer"][0])
    assert len(w.s.bewertungen(MARKE, neu)) == 1
    assert [n.rolle for n in w.s.gespraech(MARKE, ids["gespraech"]).nachrichten] == ["person", "agent"]
    assert [p.stand for p in w.s.plaene(MARKE, ids["vorhaben"])] == ["offen"]
    assert stand(w.s)[0] == heim_vorher


# --- Eine Marke ohne Erlaubnis: 403, nie die Daten der eingestellten ------------------------------

@pytest.mark.parametrize("ueber, antwort", [
    (UEBER, (403, b"")),                                                # die Auskunft sagt fremd
    (UEBER, auskunft(ORG, kennung="gesa", ueber=UEBER)),                # sie nennt die eingestellte
    (UEBER, auskunft(MARKE, kennung="gesa")),                           # ohne uebergeordnete Organisation
    (UEBER, auskunft(MARKE, kennung="gesa", ueber="andere")),           # mit einer anderen uebergeordneten
    ("", auskunft(MARKE, kennung="gesa", ueber=UEBER)),                 # der Dienst kennt keine uebergeordnete
], ids=["403", "eingestellte", "ohne-ueber", "anderes-ueber", "dienst-ohne-ueber"])
def test_fremde_marke_ohne_erlaubnis_403(ueber, antwort):
    holen = Holen({(ORG, wert("Gesa")): auskunft(ORG, kennung="gesa"), (MARKE, wert("Gesa")): antwort})
    w = welt("scharf", holen, ueber)
    ids = einrichten(w.s, ORG)
    firma(w.s, MARKE)
    vorher = stand(w.s)
    for methode, adresse, rumpf in (("GET", "/v1/eingang", None), ("GET", "/v1/ich", None),
                                    ("GET", f"/v1/projekte/{ids['projekt']}", None),
                                    ("POST", "/v1/ich/melden", {"name": "Gesa"}),
                                    ("POST", "/v1/auskunft", {"frage": "Was läuft?"}),
                                    ("POST", f"/v1/projekte/{ids['vorhaben']}/bewertung", {})):
        r = client(w, wert("Gesa"), MARKE).request(methode, adresse, json=rumpf)
        assert (r.status_code, r.json()) == (403, {"fehler": KEIN_ZUGANG}), adresse
    assert stand(w.s) == vorher
    assert w.agenten.laeufe() == {}
    assert client(w, wert("Gesa")).get(f"/v1/projekte/{ids['projekt']}").status_code == 200   # ohne Kopf wie bisher


@pytest.mark.parametrize("kopf", ["", "MarkeB", "m", "x" * 40, "markeb,firma", "1markeb"])
def test_ungueltiger_kopf_ist_403(kopf):
    w = welt()
    einrichten(w.s, ORG)
    r = client(w, wert("Gesa"), kopf).get("/v1/eingang")
    assert (r.status_code, r.json()) == (403, {"fehler": KEIN_ZUGANG})
    assert w.holen.werte == []


@pytest.mark.parametrize("stufe", ["aus", "melden"])
def test_stufe_aus_mit_fremdem_kopf_ohne_daten(stufe):
    """Review Focus 1 (im Plan: test_stufe_aus_mit_fremdem_kopf_403). Das Portfolio hat keinen eigenen Schluessel
    und keinen alten Weg: Auf `aus` laesst der Einlass niemanden ohne Auskunft hinein, auf `melden` keinen Wert, den
    die Auskunft nicht erlaubt. Beides ist 401 schon vor der Marke, mit Kopf wie ohne; nie die Daten der
    eingestellten Marke."""
    holen = Holen({(ORG, wert("Gesa")): auskunft(ORG, kennung="gesa"), (MARKE, wert("Gesa")): (403, b"")})
    w = welt(stufe, holen)
    ids = einrichten(w.s, ORG)
    for kopf in (MARKE, "Kaputt!"):
        for adresse in ("/v1/eingang", f"/v1/projekte/{ids['projekt']}"):
            r = client(w, wert("Gesa"), kopf).get(adresse)
            assert (r.status_code, r.json()) == (401, {"fehler": NICHT_ANGEMELDET}), (kopf, adresse)
    assert w.agenten.laeufe() == {}
    if stufe == "aus":
        assert holen.werte == []                    # auf aus fragt niemand die Auskunft
        assert client(w, wert("Gesa")).get("/v1/eingang").status_code == 401
    else:
        assert client(w, wert("Gesa")).get("/v1/eingang").status_code == 200


# --- Die Seiten nehmen dieselbe Organisation an ---------------------------------------------------

def test_seiten_zutritt_mit_kopf():
    """Mit `seiten_offen=False` verlangen die Seiten dieselbe Anmeldung wie /v1, auch fuer die Marke: Mit erlaubter
    Marke kommen sie, mit einer Marke ohne Erlaubnis oder ungueltigem Kopf 403."""
    holen = holen_beide()
    holen.antworten[(MARKE, "wert-fremd")] = (403, b"")
    holen.antworten[(ORG, "wert-fremd")] = auskunft(ORG, kennung="fremd")
    w = welt(holen=holen, seiten_offen=False)
    firma(w.s, ORG)
    firma(w.s, MARKE)
    for seite in ("/", "/projekt", "/verwaltung", "/web/stil.css"):
        assert client(w, wert("Gesa")).get(seite).status_code == 200, seite
        assert client(w, wert("Gesa"), MARKE).get(seite).status_code == 200, seite
        assert client(w, "wert-fremd").get(seite).status_code == 200, seite     # wie bisher: eingeordnet egal
        for wert_, kopf in (("wert-fremd", MARKE), (wert("Gesa"), "Kaputt!")):
            r = client(w, wert_, kopf).get(seite)
            assert (r.status_code, r.json()) == (403, {"fehler": KEIN_ZUGANG}), (seite, kopf)


# --- Kein Zwischenspeicher ueber Marken hinweg ----------------------------------------------------

def _vary(r) -> list[str]:
    return [t.strip().lower() for t in r.headers.get("vary", "").split(",") if t.strip()]


def test_antworten_sind_nie_zwischengespeichert_und_variieren_mit_der_marke():
    """Die App speichert Antworten nach der Adresse; den Kopf der Marke setzt sie erst danach. Darum sagt jede
    Antwort `no-store` und `Vary: X-VibeMind-Organisation`, die Wege unter /v1 wie die Seiten, auch Fehler
    (401, 403, 404, 503), damit nie die Antwort einer Marke fuer eine andere gilt."""
    w = welt()
    ids = einrichten(w.s, ORG)
    firma(w.s, MARKE)
    antworten = [als(w, ORG).get("/v1/eingang"), als(w, MARKE).get("/v1/eingang"),
                 als(w, ORG).get(f"/v1/projekte/{ids['projekt']}"), als(w, MARKE).get("/v1/ich"),
                 client(w, wert("Gesa"), "Kaputt!").get("/v1/eingang"),
                 als(w, ORG).get("/v1/projekte/gibt-es-nicht"), client(w, "wert-unbekannt").get("/v1/ich"),
                 als(w, MARKE).get("/"), als(w, ORG).get("/web/stil.css"),
                 als(w, MARKE).post("/v1/ich/melden", content=b" " * (RUMPF_MAX + 1),
                                    headers={"content-type": "application/json"})]
    assert [r.status_code for r in antworten] == [200, 200, 200, 200, 403, 404, 503, 200, 200, 413]
    for r in antworten:
        assert r.headers["cache-control"] == "no-store", r.url
        assert _vary(r).count(KOPF_ORGANISATION.lower()) == 1, r.url


def test_vary_wird_ergaenzt_nicht_ersetzt():
    """Setzt eine Antwort selbst `Vary` oder `Cache-Control`, haengt das Portfolio nur an bzw. laesst es."""
    from fastapi import Response

    w = welt()

    @w.app.get("/v1/test-vary")
    def _mit_vary() -> Response:
        return Response("x", headers={"Vary": f"Accept-Encoding, {KOPF_ORGANISATION.lower()}",
                                      "Cache-Control": "private, max-age=5"})

    @w.app.get("/v1/test-vary-ohne")
    def _ohne_marke() -> Response:
        return Response("x", headers={"Vary": "Accept-Encoding"})

    r = TestClient(w.app).get("/v1/test-vary")
    assert _vary(r) == ["accept-encoding", KOPF_ORGANISATION.lower()], "schon da: nicht doppelt"
    assert r.headers["cache-control"] == "private, max-age=5"
    r = TestClient(w.app).get("/v1/test-vary-ohne")
    assert _vary(r) == ["accept-encoding", KOPF_ORGANISATION.lower()]
    assert r.headers["cache-control"] == "no-store"
