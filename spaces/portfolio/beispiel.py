"""Die Beispielfirma: eine erfundene Organisation, die den Speicher im Arbeitsspeicher fuellt.

Vorschau und Abnahmetests laufen auf ihr. Firma und Personen sind erfunden, nur Vornamen. Jede Person hat
die Zugangskennung `member:vorschau-<n>`, gezaehlt in der Reihenfolge des Anlegens.
Alles entsteht ueber die Aufrufe des Speichers: Die Projektleitung legt die Anteile an, die
Leitung einer Abteilung ihre Arbeitspakete, und erledigt hat sie die Mitarbeit der Abteilung.
Fortschritt wird nicht eingegeben, er ergibt sich aus den erledigten Paketen.

Dazu (Stufe 2a) drei Unternehmensziele, die Schwelle, die Kapazitaet je Abteilung ab dem Monat
von `jetzt` und der Eingang: Die laufenden Projekte haben eine nachgetragene Einreichung mit
gesehenen Belegen, vier Vorhaben stehen in verschiedenen Staenden. Die Bewertungen der
Beispielfirma kommen aus der festen Tabelle `_PUNKTE` und laufen wie im Prueflauf durch
`urteil_bereinigen` (Beleg-Regel, Deckel, gerechnete Kriterien). Neue Bewertungen in der Vorfuehrung
macht der `BeispielPruefer`, eine feste Regel ohne Modell.

Dazu (Stufe 2b) ein offenes Gespraech von Kemal, "Lieferstatus per SMS": drei Nachrichten von ihm,
auf jede eine Antwort des Agenten, der Entwurf halb voll. Es entsteht ueber dieselben Aufrufe wie im
Dienst (annehmen, `entwurf_ergaenzen`, Antwort speichern) und bucht keinen Lauf. Die Ruecksendung im
Kundenportal bleibt `in_pruefung`, damit sich die Annahme mit Plan-Vorschlag vorfuehren laesst.

Dazu (Stufe 3) der Vertrag des Handbuchs mit seinem Verweis (`vertraulich`), ein beendetes viertes Ziel und Ole,
der sich mit der Kennung `member:vorschau-8` gemeldet hat und auf die Einordnung wartet. Das alles wird
eingespielt: kein Eintrag im Verlauf des Projekts oder der Organisation, kein Zugriff im Protokoll.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from itertools import count

from spaces.portfolio.bewertung import OHNE_BELEG, KriteriumUrteil, SichtUrteil, urteil_bereinigen
from spaces.portfolio.eingang import Angaben, AufwandsAngabe
from spaces.portfolio.gespraech import FERTIG, FRAGE, entwurf_ergaenzen, entwurf_fehlt
from spaces.portfolio.kapazitaet import monat_plus, monat_von
from spaces.portfolio.modell import Anlass, Art, Sicht, Stufe, Vertragsstand
from spaces.portfolio.pruefung import Unterlage, unterlage_bauen
from spaces.portfolio.raster import RASTER
from spaces.portfolio.speicher import SpeicherImGedaechtnis

ORG = "beispiel"

_START, _ENDE = "2026-11", "2027-03"

# Abteilung: (Leitung, Mitarbeit)
_ABTEILUNGEN = {
    "IT": ("Ida", "Ilja"),
    "Kundenservice": ("Kira", "Kemal"),
    "Marketing": ("Mara", "Milo"),
}

# Projekt: (Art, Auftraggeber, Vertragsstand, Projektleitung, {Abteilung: [(Titel, PT, erledigt)]})
_PROJEKTE: dict[str, tuple[Art, str, Vertragsstand, str, dict[str, list[tuple[str, int, bool]]]]] = {
    "Neues Kundenportal": ("intern", "Geschäftsführung", "kein", "Kira", {
        "IT": [("Anmeldung bauen", 10, True), ("Kundendaten anbinden", 10, True),
               ("Bestellübersicht", 10, True), ("Rechte einrichten", 10, True),
               ("Lasttest", 10, False)],
        "Marketing": [("Texte schreiben", 6, True), ("Startseite gestalten", 12, False),
                      ("Einführung bewerben", 12, False)],
        "Kundenservice": [("Fragen sammeln", 10, False), ("Team schulen", 10, False)],
    }),
    "Newsletter-Umzug": ("intern", "Marketing", "kein", "Mara", {
        "Marketing": [("Vorlagen übertragen", 5, True), ("Verteiler prüfen", 5, False)],
        "IT": [("Versand einrichten", 3, False)],
    }),
    "Handbuch für Partner": ("extern", "Beispielkunde", "unterschrieben", "Kira", {
        "Kundenservice": [("Kapitel schreiben", 8, True), ("Beispiele prüfen", 8, True)],
        "Marketing": [],
    }),
}


_ZIELE = ("Kunden erledigen Standardfälle selbst.", "Partner arbeiten ohne Rückfragen.",
          "Jede Kampagne ist messbar.")
_SCHWELLE = 70

# Stufe 3. Der Verweis ist erfunden; nur er ist `vertraulich`. Das beendete Ziel nennt kein Vorhaben.
_VERTRAG_VERWEIS = {"Handbuch für Partner": "Vertrag V-2026-014, Ablage Verträge"}
_BEENDETES_ZIEL = "Der Katalog erscheint gedruckt."
_BEENDET_VOR = timedelta(days=30)
_ANWAERTER = "Ole"  # gemeldet, wartet auf die Einordnung
_GEMELDET_VOR = timedelta(hours=3)

# Personentage je Monat fuer die zwoelf Monate ab dem Monat von `jetzt`; Marketing hat die
# letzten zwei nicht gepflegt.
_KAPAZITAET = {"IT": (20, 12), "Kundenservice": (20, 12), "Marketing": (25, 10)}  # (Tage, Monate)

# Was die laufenden Projekte nachtraeglich als Einreichung bekommen. Der Aufwand je Anteil ist der
# Aufwand aller seiner Pakete zusammen; der Marketing-Anteil des Handbuchs ist noch ungeplant, er schaetzt 4 PT.
_UNGEPLANT_PT = 4
# Projekt: (Ziel, Nutzen, Profiteure, Abbruchkriterien, Folge bei Verzug, Risiken, Unternehmensziel,
#           Belege [(Sicht, Beschreibung, Verweis)])
_LAUFENDE_ANGABEN: dict[str, tuple[str, str, str, str, str, str, int, tuple[tuple[Sicht, str, str], ...]]] = {
    "Neues Kundenportal": (
        "Kunden sehen Bestellungen und Rechnungen selbst im Portal.",
        "Ein Drittel weniger Anrufe zu Bestellständen.", "Kundenservice und Kunden",
        "Nach drei Monaten nutzen weniger als 20 % der Kunden das Portal.",
        "Das Weihnachtsgeschäft läuft wieder über das Telefon.", "Anbindung der Kundendaten dauert länger.", 0,
        (("nutzen", "Anrufstatistik 2026: 40 % der Anrufe sind Fragen zum Bestellstand", "Ablage Kundenservice"),
         ("dringlichkeit", "Beschluss: Start vor dem Frühjahrsgeschäft", "Protokoll Geschäftsführung"),
         ("risiko", "Ähnliches Portal für Händler 2025 gebaut", "Projektablage IT"),
         ("passung", "Auftrag der Geschäftsführung", "Protokoll Geschäftsführung"))),
    "Handbuch für Partner": (
        "Partner finden Abläufe und Ansprechpersonen im Handbuch.",
        "Weniger Rückfragen der Partner beim Kundenservice.", "Partner und Kundenservice",
        "Wenn nach zwei Monaten die Rückfragen nicht sinken, wird es gekürzt.",
        "Der Vertrag mit dem Beispielkunden sieht die Übergabe im März vor.", "Kapitel veralten schnell.", 1,
        (("nutzen", "Rückfragen der Partner 2026 gezählt", "Ablage Kundenservice"),
         ("dringlichkeit", "Vertrag: Übergabe bis Ende März", "Vertragsablage"),
         ("passung", "Auftrag des Beispielkunden", "Vertragsablage"),
         ("risiko", "Freigabeplan: Der Beispielkunde prüft jedes Kapitel vorab", "Vertragsablage"))),
    "Newsletter-Umzug": (
        "Der Newsletter läuft über das neue Versandwerkzeug.",
        "Öffnungen und Klicks je Kampagne werden messbar.", "Marketing",
        "Wenn der Versand zweimal scheitert, bleibt das alte Werkzeug.",
        "Das alte Werkzeug läuft weiter, die Zahlen fehlen.", "Abmeldungen gehen beim Umzug verloren.", 2,
        (("nutzen", "Auswertung: heute keine Zahlen je Kampagne", "Ablage Marketing"),
         ("risiko", "Umzug des Kundenverteilers 2024 ohne Verluste", "Ablage Marketing"),
         ("passung", "Ziel der Marketingleitung für 2027", "Jahresplan Marketing"))),
}

# Feste Punkte je Kriterium, in Raster-Reihenfolge (raster.py). `_G`: gerechnetes Kriterium, den Wert
# setzt der Dienst (urteil_bereinigen). Ein Beleg-Kriterium ohne Beleg seiner Sicht steht auf 0;
# steht es auf 0, nennt es keinen Beleg und traegt die Begruendung `OHNE_BELEG`.
# Ein Urteil in einer Sicht ohne Beleg setzt der Dienst auf hoechstens 3 (Deckel); die Kommentare
# zaehlen schon gedeckelt. Die Kundenumfrage zeigt den Deckel bei Risiko und Passung.
# Gerechnet ergibt sich am 2026-12-05: laufende je 5+5+5, Rücksendung 2+5+5 (die IT ist in
# allen vier Monaten ueberbucht), Kundenumfrage 5+5+5.
_G = None
_PUNKTE: dict[str, dict[Sicht, tuple[int | None, ...]]] = {
    # 82 + 15 = 97 Punkte -> 78 %
    "Neues Kundenportal": {"nutzen": (4, 4, 3, 4, 4), "dringlichkeit": (3, 2, 3, 4, 3),
                           "machbarkeit": (4, _G, _G, 4, 3), "risiko": (4, 3, 4, 4, 3),
                           "passung": (_G, 4, 5, 5, 5)},
    # 77 + 15 = 92 Punkte -> 74 %
    "Handbuch für Partner": {"nutzen": (4, 4, 3, 3, 4), "dringlichkeit": (4, 5, 3, 2, 4),
                             "machbarkeit": (4, _G, _G, 4, 4), "risiko": (3, 3, 4, 4, 0),
                             "passung": (_G, 3, 4, 5, 3)},
    # 74 + 15 = 89 Punkte -> 71 %
    "Newsletter-Umzug": {"nutzen": (3, 4, 3, 3, 3), "dringlichkeit": (3, 0, 0, 3, 3),
                         "machbarkeit": (4, _G, _G, 4, 4), "risiko": (4, 4, 4, 5, 4),
                         "passung": (_G, 4, 4, 4, 4)},
    # 89 + 12 = 101 Punkte -> 81 %
    "Rücksendung im Kundenportal": {"nutzen": (5, 5, 4, 4, 5), "dringlichkeit": (4, 4, 4, 2, 4),
                                    "machbarkeit": (5, _G, _G, 5, 4), "risiko": (4, 4, 4, 4, 0),
                                    "passung": (_G, 5, 4, 5, 4)},
    # 62 + 15 = 77 Punkte -> 62 %. Nur der Nutzen-Beleg: Risiko 4+5+5+5 und Passung 4+5 werden
    # gedeckelt (12 und 6); mehr als 62 geben die Urteile so nicht her.
    "Kundenumfrage per App": {"nutzen": (5, 5, 0, 5, 5), "dringlichkeit": (3, 0, 0, 3, 3),
                              "machbarkeit": (5, _G, _G, 5, 5), "risiko": (4, 5, 5, 5, 0),
                              "passung": (_G, 0, 4, 0, 5)},
}
_TABELLE_BEGRUENDUNG = "Feste Punkte der Beispielfirma."
_TABELLE_URTEIL = "Beispielfirma: feste Punkte aus einer Tabelle, kein Modell."


def _sichten_aus_tabelle(name: str, unterlage: Unterlage) -> tuple[SichtUrteil, ...]:
    """Das Urteil zu `name` aus `_PUNKTE`; jedes Beleg-Kriterium nennt den ersten Beleg seiner Sicht."""
    sichten = []
    for sicht, kriterien in RASTER.items():
        erster = next((kurz for kurz, zu, *_ in unterlage.belege if zu == sicht), None)
        urteile, todos = [], []
        for k, punkte in zip(kriterien, _PUNKTE[name][sicht], strict=True):
            if k.art == "beleg" and (erster is None or not punkte):  # kein Beleg, der diese Angabe traegt
                urteile.append(KriteriumUrteil(k.schluessel, 0, OHNE_BELEG))
                todos.append(f"Beleg nachreichen: {k.name}")
            elif k.art == "beleg":
                urteile.append(KriteriumUrteil(k.schluessel, punkte, _TABELLE_BEGRUENDUNG, (erster,)))
            else:
                urteile.append(KriteriumUrteil(k.schluessel, punkte or 0, _TABELLE_BEGRUENDUNG))
        sichten.append(SichtUrteil(sicht, tuple(urteile), _TABELLE_URTEIL, tuple(todos[:_BEISPIEL_TODOS_MAX])))
    return tuple(sichten)


def _bewerten(s: SpeicherImGedaechtnis, projekt_id: str, name: str, anlass: Anlass,
              verlangt_von_id: str | None, jetzt: datetime) -> None:
    """Wie der Prueflauf (pruefung.ausfuehren), nur mit den Punkten aus `_PUNKTE` statt eines Pruefers."""
    auftrag = s.pruefauftrag_anlegen(ORG, projekt_id, anlass, verlangt_von_id, jetzt)
    unterlage = unterlage_bauen(s, ORG, projekt_id, jetzt.date())
    sichten = urteil_bereinigen(_sichten_aus_tabelle(name, unterlage),
                                {b[0]: b[1] for b in unterlage.belege}, dict(unterlage.gerechnet))
    s.bewertung_speichern(ORG, auftrag.id, sichten, jetzt)


def _ersten_des_monats(monat: str) -> date:
    return date(int(monat[:4]), int(monat[5:7]), 1)


def beispielfirma(jetzt: datetime) -> SpeicherImGedaechtnis:
    """Ein frischer Speicher mit der Beispielfirma unter `ORG`."""
    s = _stufe_1(jetzt)
    abteilung = {a.name: a.id for a in s.abteilungen(ORG)}
    person = {m.name: m.id for m in s.mitglieder(ORG)}
    projekt = {p.name: p for p in s.projekte(ORG)}
    ziele = [s.ziel_einspielen(ORG, text).id for text in _ZIELE]
    s.ziel_einspielen(ORG, _BEENDETES_ZIEL, beendet_am=jetzt - _BEENDET_VOR)
    s.schwelle_setzen(ORG, _SCHWELLE)

    # Kapazitaet, gepflegt von der Leitung der Abteilung.
    m0 = monat_von(jetzt.date())
    for name, (tage, anzahl) in _KAPAZITAET.items():
        leiter = person[_ABTEILUNGEN[name][0]]
        for i in range(anzahl):
            s.kapazitaet_setzen(ORG, abteilung[name], monat_plus(m0, i), tage, leiter, jetzt)

    # Die laufenden Projekte: Einreichung wie ihre Anteile, gesehene Belege, Bewertung der Leitung.
    gesa = person["Gesa"]
    for name, (ziel, nutzen, profiteure, abbruch, folge, risiken, ziel_nr, belege) in _LAUFENDE_ANGABEN.items():
        p = projekt[name]
        aufwaende = []
        for anteil in s.anteile(ORG, p.id):
            geplant = sum(x.aufwand_pt for x in s.pakete(ORG, p.id) if x.anteil_id == anteil.id)
            aufwaende.append(AufwandsAngabe(anteil.abteilung_id, geplant or _UNGEPLANT_PT,
                                            anteil.start_monat, anteil.end_monat))
        ende = max(a.end_monat for a in aufwaende)
        angaben = Angaben(name=p.name, art=p.art, auftraggeber=p.auftraggeber, ziel=ziel, nutzen=nutzen,
                          profiteure=profiteure, abbruchkriterien=abbruch,
                          wunschtermin=_ersten_des_monats(monat_plus(ende, 1)) - timedelta(days=1),
                          aufwaende=tuple(aufwaende), folge_bei_verzug=folge, risiken=risiken,
                          ziel_id=ziele[ziel_nr])
        s.einreichung_einspielen(ORG, p.id, angaben, jetzt)
        for zu, beschreibung, verweis in belege:
            s.beleg_einspielen(ORG, p.id, zu, beschreibung, verweis, gesa, jetzt)
        _bewerten(s, p.id, name, "leitung", gesa, jetzt)

    _neue_vorhaben(s, jetzt, abteilung, person, ziele)
    _kemals_gespraech(s, jetzt, person["Kemal"])
    # Die naechste Kennung nach den Mitgliedern (`member:vorschau-<n>` in der Reihenfolge des Anlegens).
    s.anwaerter_einspielen(ORG, f"member:vorschau-{len(person) + 1}", _ANWAERTER, jetzt - _GEMELDET_VOR)
    return s


# Stufe 2b: Kemals offenes Gespraech. Je Nachricht Kemals die Teile, die der Agent daraus in den Entwurf
# vorschlug; geantwortet hat er jeweils mit der festen Frage des BeispielFuehrers nach der naechsten
# fehlenden Angabe. Danach fehlt noch der Nutzen-Beleg, und der BeispielFuehrer der Vorschau kann
# das Gespraech genau dort fortsetzen.
_GESPRAECH_NAME = "Lieferstatus per SMS"
_KEMALS_GESPRAECH: tuple[tuple[str, dict], ...] = (
    ("Kunden fragen oft, wo ihre Lieferung bleibt. Wir könnten ihnen den Lieferstatus per SMS schicken.",
     {"name": _GESPRAECH_NAME, "ziel": "Kunden bekommen den Lieferstatus ihrer Bestellung per SMS."}),
    ("Der Kundenservice, es ist ein internes Vorhaben.", {"auftraggeber": "Kundenservice", "art": "intern"}),
    ("Weniger Anrufe zum Lieferstatus, schätze ich ein Fünftel.",
     {"nutzen": "Ein Fünftel weniger Anrufe zum Lieferstatus."}),
)


def _kemals_gespraech(s: SpeicherImGedaechtnis, jetzt: datetime, kemal: str) -> None:
    """Ueber die Aufrufe des Speichers, wie ein Schritt des Dienstes: annehmen, ergaenzen, antworten."""
    abteilungen = {a.name: a.id for a in s.abteilungen(ORG)}
    ziele = {z.text: z.id for z in s.ziele(ORG)}
    zeit = jetzt - timedelta(days=1)
    gespraech = s.gespraech_beginnen(ORG, kemal, zeit)
    for text, teile in _KEMALS_GESPRAECH:
        zeit += timedelta(minutes=2)
        wartet = s.nachricht_annehmen(ORG, gespraech.id, kemal, text, zeit)
        entwurf = entwurf_ergaenzen(wartet.entwurf, teile, abteilungen, ziele)
        fehlt = entwurf_fehlt(entwurf)
        s.antwort_speichern(ORG, gespraech.id, FRAGE[fehlt[0]] if fehlt else FERTIG, entwurf,
                            zeit + timedelta(seconds=5), wartet.wartet_seit)


def _neues_vorhaben(s: SpeicherImGedaechtnis, angaben: Angaben, von: str, belege: tuple[tuple[Sicht, str, str], ...],
                    eingereicht: datetime, bestaetigen: bool) -> str:
    projekt = s.vorhaben_anlegen(ORG, angaben, von, eingereicht)
    for zu, beschreibung, verweis in belege:
        s.beleg_anlegen(ORG, projekt.id, zu, beschreibung, verweis, von, eingereicht)
    if bestaetigen:
        s.einreichung_bestaetigen(ORG, projekt.id, von, eingereicht)
    return projekt.id


def _neue_vorhaben(s: SpeicherImGedaechtnis, jetzt: datetime, abteilung: dict[str, str], person: dict[str, str],
                   ziele: list[str]) -> None:
    """Vier Vorhaben im Eingang; bewertet werden die zwei bestaetigten am Tag von `jetzt`."""
    m0 = monat_von(jetzt.date())
    vier_monate_spaeter = _ersten_des_monats(monat_plus(m0, 4))

    name = "Rücksendung im Kundenportal"
    pid = _neues_vorhaben(s, Angaben(
        name=name, art="intern", auftraggeber="Kundenservice",
        ziel="Kunden melden Rücksendungen selbst im Portal an.",
        nutzen="Ein Viertel weniger Anrufe zu Rücksendungen.", profiteure="Kundenservice und Kunden",
        abbruchkriterien="Nach drei Monaten nutzen weniger als 10 % das Formular.",
        wunschtermin=vier_monate_spaeter,
        aufwaende=(AufwandsAngabe(abteilung["IT"], 100, m0, monat_plus(m0, 3)),
                   AufwandsAngabe(abteilung["Kundenservice"], 10, m0, monat_plus(m0, 3))),
        folge_bei_verzug="Die Rücksendungen nach Weihnachten landen wieder am Telefon.",
        risiken="Die IT ist mit dem Kundenportal ausgelastet.", ziel_id=ziele[0]),
        person["Kemal"],
        (("nutzen", "Anrufstatistik 2026: 25 % der Anrufe zu Rücksendungen", "Ablage Kundenservice"),
         ("dringlichkeit", "Rücksendungen im Januar 2026 doppelt so hoch wie sonst", "Ablage Kundenservice"),
         ("passung", "Beschluss der Geschäftsführung: Standardfälle ins Portal", "Protokoll Geschäftsführung"),
         ("risiko", "Ausweichplan: Formular zuerst als einfache Seite ohne Portalanbindung", "Ablage Kundenservice")),
        jetzt - timedelta(days=6), bestaetigen=True)
    _bewerten(s, pid, name, "eingang", None, jetzt)

    name = "Kundenumfrage per App"
    pid = _neues_vorhaben(s, Angaben(
        name=name, art="intern", auftraggeber="Marketing",
        ziel="Kunden bewerten jede Kampagne in der App.",
        nutzen="Rückmeldung zu jeder Kampagne innerhalb einer Woche.", profiteure="Marketing",
        abbruchkriterien="Wenn nach zwei Kampagnen weniger als 100 Antworten kommen, endet es.",
        wunschtermin=vier_monate_spaeter,
        aufwaende=(AufwandsAngabe(abteilung["Marketing"], 15, monat_plus(m0, 1), monat_plus(m0, 3)),
                   AufwandsAngabe(abteilung["IT"], 12, monat_plus(m0, 1), monat_plus(m0, 3))),
        risiken="Wenige Kunden nutzen die App.", ziel_id=ziele[2]),
        person["Mara"],
        (("nutzen", "Umfrage 2026 auf Papier: 60 Antworten", "Ablage Marketing"),),
        jetzt - timedelta(days=4), bestaetigen=True)
    _bewerten(s, pid, name, "eingang", None, jetzt)

    _neues_vorhaben(s, Angaben(
        name="Messeauftritt im Frühjahr", art="intern", auftraggeber="Marketing",
        ziel="Die Firma zeigt das Kundenportal auf der Frühjahrsmesse.",
        nutzen="Neue Kontakte zu Händlern.", profiteure="Marketing und Vertrieb", abbruchkriterien="",
        wunschtermin=vier_monate_spaeter,
        aufwaende=(AufwandsAngabe(abteilung["Marketing"], 20, monat_plus(m0, 2), monat_plus(m0, 3)),),
        ziel_id=ziele[2]),
        person["Milo"],
        (("dringlichkeit", "Anmeldeschluss der Messe Ende Januar", "Einladung der Messe"),),
        jetzt - timedelta(days=1), bestaetigen=False)

    logo = _neues_vorhaben(s, Angaben(
        name="Neues Logo", art="intern", auftraggeber="Marketing", ziel="Die Firma bekommt ein neues Logo.",
        nutzen="Ein frischerer Auftritt.", profiteure="Marketing",
        abbruchkriterien="Wenn die Entwürfe nicht gefallen, bleibt das alte Logo.",
        wunschtermin=vier_monate_spaeter,
        aufwaende=(AufwandsAngabe(abteilung["Marketing"], 30, monat_plus(m0, 1), monat_plus(m0, 2)),)),
        person["Milo"],
        (("nutzen", "Zwei Kundenstimmen zum alten Logo", "Ablage Marketing"),),
        jetzt - timedelta(days=20), bestaetigen=True)
    s.entscheiden(ORG, logo, "abgelehnt", "Kein erklärtes Ziel dahinter, und das Marketing ist im Frühjahr voll.",
                  None, False, person["Ida"], jetzt - timedelta(days=18))


def _stufe_1(jetzt: datetime) -> SpeicherImGedaechtnis:
    """Abteilungen, Personen und die drei laufenden Projekte aus Stufe 1."""
    s = SpeicherImGedaechtnis()
    abteilung: dict[str, str] = {}
    leitung: dict[str, str] = {}
    mitarbeit: dict[str, str] = {}
    person: dict[str, str] = {}
    nummer = count(1)  # Zugangskennung `member:vorschau-<n>` in der Reihenfolge des Anlegens

    def anlegen(name: str, abteilung_id: str, stufe: Stufe) -> str:
        return s.mitglied_anlegen(ORG, name, abteilung_id, stufe, zugang_kennung=f"member:vorschau-{next(nummer)}").id

    for name, (leiter, mitarbeiter) in _ABTEILUNGEN.items():
        abteilung[name] = s.abteilung_einspielen(ORG, name).id
        leitung[name] = person[leiter] = anlegen(leiter, abteilung[name], "leitung")
        mitarbeit[name] = person[mitarbeiter] = anlegen(mitarbeiter, abteilung[name], "mitarbeit")
    anlegen("Gesa", abteilung["IT"], "geschaeftsfuehrung")

    for name, (art, auftraggeber, vertragsstand, projektleitung, anteile) in _PROJEKTE.items():
        leiter_id = person[projektleitung]
        projekt = s.projekt_anlegen(ORG, name, art, auftraggeber, leiter_id, leiter_id, jetzt,
                                    stand="laeuft", vertragsstand=vertragsstand,
                                    vertrag_verweis=_VERTRAG_VERWEIS.get(name, ""))
        for abteilung_name, pakete in anteile.items():
            anteil = s.anteil_anlegen(ORG, projekt.id, abteilung[abteilung_name], _START, _ENDE, leiter_id, jetzt)
            for titel, aufwand_pt, erledigt in pakete:
                paket = s.paket_anlegen(ORG, anteil.id, titel, aufwand_pt, leitung[abteilung_name], jetzt)
                if erledigt:
                    s.paket_stand_setzen(ORG, paket.id, "erledigt", mitarbeit[abteilung_name], jetzt)
    return s


_BEISPIEL_PUNKTE = {"beleg": 4, "urteil": 3, "gerechnet": 0}  # gerechnet: den Wert setzt der Dienst
_BEISPIEL_URTEIL = "Vorführung: feste Regel, kein Modell."
_BEISPIEL_BEGRUENDUNG = "Feste Regel der Vorführung."
_BEISPIEL_TODOS_MAX = 5


class BeispielPruefer:
    """Ein Pruefer mit fester Regel, ohne Modell und ohne Netz, fuer Vorfuehrung und Tests.

    Beleg-Kriterium: 4 Punkte mit dem ersten Beleg der Unterlage fuer diese Sicht; gibt es
    keinen, 4 Punkte ohne Beleg (die Beleg-Regel macht daraus 0) und ein To-do. Urteils-
    Kriterium: 3 Punkte. Gerechnetes Kriterium: 0, den Wert setzt der Dienst.
    """

    kennung = "vorfuehrung"

    def bewerten(self, unterlage: Unterlage) -> tuple[SichtUrteil, ...]:
        sichten = []
        for sicht, kriterien in RASTER.items():
            erster = next((kurz for kurz, zu, *_ in unterlage.belege if zu == sicht), None)
            belege = (erster,) if erster is not None else ()
            urteile = []
            todos = []
            for k in kriterien:
                urteile.append(KriteriumUrteil(k.schluessel, _BEISPIEL_PUNKTE[k.art], _BEISPIEL_BEGRUENDUNG,
                                               belege if k.art == "beleg" else ()))
                if k.art == "beleg" and not belege:
                    todos.append(f"Beleg nachreichen: {k.name}")
            sichten.append(SichtUrteil(sicht, tuple(urteile), _BEISPIEL_URTEIL, tuple(todos[:_BEISPIEL_TODOS_MAX])))
        return tuple(sichten)
