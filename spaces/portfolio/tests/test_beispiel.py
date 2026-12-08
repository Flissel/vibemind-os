"""Tests fuer beispiel.py. Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q."""
from __future__ import annotations

from datetime import datetime, timezone

from spaces.portfolio.beispiel import ORG, beispielfirma
from spaces.portfolio.bewertung import DECKEL_TEXT, OHNE_BELEG, urteil_bereinigen
from spaces.portfolio.eingang import fehlende_angaben
from spaces.portfolio.fortschritt import projekt_fortschritt
from spaces.portfolio.gespraech import FRAGE, Entwurf, entwurf_als_teile, entwurf_ergaenzen, entwurf_fehlt
from spaces.portfolio.kapazitaet import monat_plus
from spaces.portfolio.pruefung import unterlage_bauen

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


def _projekt(s, name):
    return next(p for a in s.abteilungen(ORG) for p in s.projekte_der_abteilung(ORG, a.id) if p.name == name)


def test_kundenportal_steht_bei_46_und_in_drei_portfolios():
    s = beispielfirma(T); abt = {a.name: a for a in s.abteilungen(ORG)}
    for name in ("IT", "Kundenservice", "Marketing"):
        assert "Neues Kundenportal" in [p.name for p in s.projekte_der_abteilung(ORG, abt[name].id)]
    p = next(p for p in s.projekte_der_abteilung(ORG, abt["IT"].id) if p.name == "Neues Kundenportal")
    assert projekt_fortschritt(s.anteile(ORG, p.id), s.pakete(ORG, p.id)).gesamt.prozent == 46


def test_newsletter_umzug_steht_nicht_beim_kundenservice():
    s = beispielfirma(T); ks = next(a for a in s.abteilungen(ORG) if a.name == "Kundenservice")
    assert [p.name for p in s.projekte_der_abteilung(ORG, ks.id)] == ["Handbuch für Partner", "Neues Kundenportal"]


def test_handbuch_hat_einen_ungeplanten_anteil_und_bleibt_bei_99():
    s = beispielfirma(T); abt = {a.id: a.name for a in s.abteilungen(ORG)}
    p = _projekt(s, "Handbuch für Partner")
    anteile = s.anteile(ORG, p.id)
    ergebnis = projekt_fortschritt(anteile, s.pakete(ORG, p.id))
    assert ergebnis.gesamt.prozent == 99
    assert len(ergebnis.ungeplant) == 1
    ungeplant = next(a for a in anteile if a.id == ergebnis.ungeplant[0])
    assert abt[ungeplant.abteilung_id] == "Marketing"


def test_sieben_personen_und_jede_abteilung_hat_eine_leitung():
    s = beispielfirma(T); mitglieder = s.mitglieder(ORG)
    assert len(mitglieder) == 7
    for a in s.abteilungen(ORG):
        assert len([m for m in mitglieder if m.abteilung_id == a.id and m.stufe == "leitung"]) == 1


def test_personen_projekte_und_anteile_wie_vorgegeben():
    s = beispielfirma(T)
    abt = {a.id: a.name for a in s.abteilungen(ORG)}
    person = {m.id: m for m in s.mitglieder(ORG)}
    assert {(m.name, abt[m.abteilung_id], m.stufe) for m in person.values()} == {
        ("Ida", "IT", "leitung"), ("Ilja", "IT", "mitarbeit"), ("Gesa", "IT", "geschaeftsfuehrung"),
        ("Kira", "Kundenservice", "leitung"), ("Kemal", "Kundenservice", "mitarbeit"),
        ("Mara", "Marketing", "leitung"), ("Milo", "Marketing", "mitarbeit"),
    }
    erwartet = {
        "Neues Kundenportal": ("intern", "Geschäftsführung", "kein", "Kira", ["IT", "Marketing", "Kundenservice"]),
        "Newsletter-Umzug": ("intern", "Marketing", "kein", "Mara", ["Marketing", "IT"]),
        "Handbuch für Partner": ("extern", "Beispielkunde", "unterschrieben", "Kira", ["Kundenservice", "Marketing"]),
    }
    for name, (art, auftraggeber, vertrag, leitung, abteilungen) in erwartet.items():
        p = _projekt(s, name)
        assert (p.art, p.auftraggeber, p.vertragsstand, p.stand) == (art, auftraggeber, vertrag, "laeuft")
        assert person[p.projektleitung_id].name == leitung
        anteile = s.anteile(ORG, p.id)
        assert [abt[a.abteilung_id] for a in anteile] == abteilungen
        assert {(a.start_monat, a.end_monat) for a in anteile} == {("2026-11", "2027-03")}


def test_pakete_wie_vorgegeben_und_von_der_mitarbeit_erledigt():
    s = beispielfirma(T)
    abt = {a.id: a.name for a in s.abteilungen(ORG)}
    person = {m.id: m for m in s.mitglieder(ORG)}
    erwartet = {
        "Neues Kundenportal": {"IT": [(10, True)] * 4 + [(10, False)],
                               "Marketing": [(6, True), (12, False), (12, False)],
                               "Kundenservice": [(10, False), (10, False)]},
        "Newsletter-Umzug": {"Marketing": [(5, True), (5, False)], "IT": [(3, False)]},
        "Handbuch für Partner": {"Kundenservice": [(8, True), (8, True)], "Marketing": []},
    }
    for name, je_abteilung in erwartet.items():
        p = _projekt(s, name)
        anteil_abteilung = {a.id: abt[a.abteilung_id] for a in s.anteile(ORG, p.id)}
        gefunden: dict[str, list[tuple[int, bool]]] = {n: [] for n in anteil_abteilung.values()}
        for paket in s.pakete(ORG, p.id):
            abteilung = anteil_abteilung[paket.anteil_id]
            gefunden[abteilung].append((paket.aufwand_pt, paket.stand == "erledigt"))
            assert paket.titel.strip()
            if paket.stand == "erledigt":
                erlediger = person[paket.erledigt_von_id]
                assert (abt[erlediger.abteilung_id], erlediger.stufe) == (abteilung, "mitarbeit")
            else:
                assert paket.stand == "offen"
        assert gefunden == je_abteilung


# --- Stufe 2a: Ziele, Kapazitaet, Vorhaben und Bewertungen ------------------------------------

def _nach_name(s):
    return {p.name: p for p in s.projekte(ORG)}


def _person(s, kennung):
    return s.mitglied(ORG, kennung).name


def test_fortschritt_aus_stufe_1_bleibt():
    s = beispielfirma(T)
    werte = {name: projekt_fortschritt(s.anteile(ORG, p.id), s.pakete(ORG, p.id)).gesamt.prozent
             for name, p in _nach_name(s).items() if p.stand == "laeuft"}
    assert werte == {"Neues Kundenportal": 46, "Newsletter-Umzug": 38, "Handbuch für Partner": 99}


def test_ziele_und_schwelle():
    s = beispielfirma(T)
    # Stufe 3: dazu ein viertes Ziel, das beendet ist.
    assert [(z.text, z.beendet_am is None) for z in s.ziele(ORG)] == [
        ("Kunden erledigen Standardfälle selbst.", True), ("Partner arbeiten ohne Rückfragen.", True),
        ("Jede Kampagne ist messbar.", True), ("Der Katalog erscheint gedruckt.", False)]
    assert s.schwelle(ORG) == 70


def test_kapazitaet_zwoelf_monate_marketing_ohne_die_letzten_zwei():
    s = beispielfirma(T)
    abt = {a.id: a.name for a in s.abteilungen(ORG)}
    leitung = {abt[m.abteilung_id]: m.id for m in s.mitglieder(ORG) if m.stufe == "leitung"}
    monate = [monat_plus("2026-12", i) for i in range(12)]
    gefunden: dict[str, dict[str, int]] = {}
    for k in s.kapazitaeten(ORG):
        gefunden.setdefault(abt[k.abteilung_id], {})[k.monat] = k.tage
        assert k.gesetzt_von_id == leitung[abt[k.abteilung_id]]
    assert gefunden == {"IT": dict.fromkeys(monate, 20), "Kundenservice": dict.fromkeys(monate, 20),
                        "Marketing": dict.fromkeys(monate[:10], 25)}


def test_kapazitaet_folgt_dem_monat_von_jetzt():
    s = beispielfirma(datetime(2027, 2, 10, 9, 0, tzinfo=timezone.utc))
    assert {k.monat for k in s.kapazitaeten(ORG)} == {monat_plus("2027-02", i) for i in range(12)}


def test_vier_prozentwerte_und_der_fuenfte():
    s = beispielfirma(T)
    p = _nach_name(s)
    erwartet = {"Neues Kundenportal": 78, "Handbuch für Partner": 74, "Newsletter-Umzug": 71,
                "Rücksendung im Kundenportal": 81, "Kundenumfrage per App": 62}
    for name, prozent in erwartet.items():
        bewertungen = s.bewertungen(ORG, p[name].id)
        assert [b.prozent for b in bewertungen] == [prozent], name
        assert bewertungen[0].empfehlung == ("annehmen" if prozent >= 70 else "nicht_annehmen")
    for name in ("Messeauftritt im Frühjahr", "Neues Logo"):
        assert s.bewertungen(ORG, p[name].id) == []


def test_laufende_projekte_mit_bestaetigter_einreichung_und_bewertung_der_leitung():
    s = beispielfirma(T)
    abt = {a.id: a.name for a in s.abteilungen(ORG)}
    for name in ("Neues Kundenportal", "Handbuch für Partner", "Newsletter-Umzug"):
        p = _nach_name(s)[name]
        assert p.stand == "laeuft"
        einreichung = s.einreichung(ORG, p.id)
        assert einreichung.bestaetigt is True
        # Aufwandsangaben wie die Anteile: je Anteil seine Abteilung und sein Zeitraum.
        anteile = s.anteile(ORG, p.id)
        assert [(abt[a.abteilung_id], a.start_monat, a.end_monat) for a in einreichung.angaben.aufwaende] == [
            (abt[a.abteilung_id], a.start_monat, a.end_monat) for a in anteile]
        for aufwand, anteil in zip(einreichung.angaben.aufwaende, anteile):
            geplant = sum(x.aufwand_pt for x in s.pakete(ORG, p.id) if x.anteil_id == anteil.id)
            assert aufwand.aufwand_pt == geplant or (geplant == 0 and aufwand.aufwand_pt > 0)
        assert s.bewertungen(ORG, p.id)[0].anlass == "leitung"
        assert all(b.gesehen_von_id is not None for b in s.belege(ORG, p.id))


def test_staende_der_vier_neuen_vorhaben():
    s = beispielfirma(T)
    p = _nach_name(s)
    erwartet = {"Rücksendung im Kundenportal": ("in_pruefung", "Kemal"),
                "Kundenumfrage per App": ("in_pruefung", "Mara"),
                "Messeauftritt im Frühjahr": ("vorhaben", "Milo"),
                "Neues Logo": ("abgelehnt", "Milo")}
    for name, (stand, von) in erwartet.items():
        assert (p[name].stand, _person(s, p[name].eingereicht_von_id)) == (stand, von), name
        assert s.anteile(ORG, p[name].id) == []
    logo = s.entscheidungen(ORG, p["Neues Logo"].id)
    assert [(e.art, _person(s, e.von_id)) for e in logo] == [("abgelehnt", "Ida")] and logo[0].begruendung.strip()


def test_ruecksendung_wie_vorgegeben():
    s = beispielfirma(T)
    abt = {a.id: a.name for a in s.abteilungen(ORG)}
    p = _nach_name(s)["Rücksendung im Kundenportal"]
    angaben = s.einreichung(ORG, p.id).angaben
    assert fehlende_angaben(angaben, s.belege(ORG, p.id)) == ()
    assert [(abt[a.abteilung_id], a.aufwand_pt, a.start_monat, a.end_monat) for a in angaben.aufwaende] == [
        ("IT", 100, "2026-12", "2027-03"), ("Kundenservice", 10, "2026-12", "2027-03")]
    assert [b.zu for b in s.belege(ORG, p.id)] == ["nutzen", "dringlichkeit", "passung", "risiko"]


def test_kundenumfrage_nutzen_ohne_beleg_zaehlt_null():
    s = beispielfirma(T)
    p = _nach_name(s)["Kundenumfrage per App"]
    assert fehlende_angaben(s.einreichung(ORG, p.id).angaben, s.belege(ORG, p.id)) == ()
    assert [b.zu for b in s.belege(ORG, p.id)] == ["nutzen"]
    nutzen = next(x for x in s.bewertungen(ORG, p.id)[0].sichten if x.sicht == "nutzen")
    verhaeltnis = next(k for k in nutzen.kriterien if k.schluessel == "nutzen_verhaeltnis")
    assert (verhaeltnis.punkte, verhaeltnis.begruendung, verhaeltnis.belege) == (0, OHNE_BELEG, ())


def test_kundenumfrage_zeigt_den_deckel():
    # Ohne Beleg zum Risiko und zur Passung zaehlen deren Urteile hoechstens 3.
    s = beispielfirma(T)
    p = _nach_name(s)["Kundenumfrage per App"]
    sichten = {x.sicht: x for x in s.bewertungen(ORG, p.id)[0].sichten}
    risiko = [k for k in sichten["risiko"].kriterien if k.schluessel != "erfahrung"]
    assert [k.punkte for k in risiko] == [3] * 4 and all(k.begruendung.startswith(DECKEL_TEXT) for k in risiko)
    passung = {k.schluessel: k for k in sichten["passung"].kriterien}
    assert (passung["keine_dopplung"].punkte, passung["passt_zum_haus"].punkte) == (3, 3)
    empfaenger = next(k for k in sichten["nutzen"].kriterien if k.schluessel == "nutzen_empfaenger")
    assert empfaenger.punkte == 5 and not empfaenger.begruendung.startswith(DECKEL_TEXT)


def test_messeauftritt_fehlen_nutzen_beleg_und_abbruchkriterien():
    s = beispielfirma(T)
    p = _nach_name(s)["Messeauftritt im Frühjahr"]
    assert fehlende_angaben(s.einreichung(ORG, p.id).angaben, s.belege(ORG, p.id)) == (
        "nutzen_beleg", "abbruchkriterien")


def test_bewertungen_halten_die_festen_regeln():
    """Jede Bewertung ist so, wie der Prueflauf sie speichern wuerde: Beleg-Regel und gerechnete Kriterien."""
    s = beispielfirma(T)
    for p in s.projekte(ORG):
        for bewertung in s.bewertungen(ORG, p.id):
            unterlage = unterlage_bauen(s, ORG, p.id, T.date())
            aktiv = {b[0]: b[1] for b in unterlage.belege}
            assert urteil_bereinigen(bewertung.sichten, aktiv, dict(unterlage.gerechnet)) == bewertung.sichten
            for sicht in bewertung.sichten:
                zu_sicht = {b[0] for b in unterlage.belege if b[1] == sicht.sicht}
                for k in sicht.kriterien:
                    assert set(k.belege) <= zu_sicht, (p.name, k.schluessel)


# --- Stufe 2b: Kemals offenes Gespraech ---------------------------------------------------------

def _kennung_von(s, name):
    return next(m.id for m in s.mitglieder(ORG) if m.name == name)


def test_kemal_hat_ein_offenes_gespraech_mit_halbem_entwurf():
    s = beispielfirma(T)
    gespraeche = s.gespraeche_von(ORG, _kennung_von(s, "Kemal"))
    assert len(gespraeche) == 1
    g = gespraeche[0]
    assert (g.stand, g.wartet_seit, g.vorhaben_id) == ("offen", None, None)
    # Drei Nachrichten von Kemal, auf jede eine Antwort des Agenten.
    assert [n.rolle for n in g.nachrichten] == ["person", "agent"] * 3
    zeiten = [n.zeit for n in g.nachrichten]
    assert zeiten == sorted(zeiten) and g.begonnen_am <= zeiten[0] and zeiten[-1] < T
    e = g.entwurf
    assert (e.name, e.art, e.auftraggeber) == ("Lieferstatus per SMS", "intern", "Kundenservice")
    assert e.ziel.strip() and e.nutzen.strip()
    assert (e.aufwaende, e.belege, e.wunschtermin, e.profiteure, e.abbruchkriterien) == ((), (), None, "", "")
    assert entwurf_fehlt(e) == ("nutzen_beleg", "aufwand", "wunschtermin", "abbruchkriterien", "profiteure")


def test_kemals_agent_fragt_jeweils_nach_der_naechsten_fehlenden_angabe():
    s = beispielfirma(T)
    g = s.gespraeche_von(ORG, _kennung_von(s, "Kemal"))[0]
    assert [n.text for n in g.nachrichten if n.rolle == "agent"] == [
        FRAGE["auftraggeber"], FRAGE["nutzen"], FRAGE["nutzen_beleg"]]


def test_kemals_entwurf_haelt_die_regeln_und_kostet_keinen_lauf():
    s = beispielfirma(T)
    g = s.gespraeche_von(ORG, _kennung_von(s, "Kemal"))[0]
    abteilungen = {a.id: a.name for a in s.abteilungen(ORG)}
    ziele = {z.id: z.text for z in s.ziele(ORG)}
    # Jedes Feld besteht die Regeln fuer den Entwurf: noch einmal ergaenzt, kommt derselbe Entwurf heraus.
    teile = entwurf_als_teile(g.entwurf, abteilungen, ziele)
    assert entwurf_ergaenzen(Entwurf(), teile, {n: k for k, n in abteilungen.items()},
                             {t: k for k, t in ziele.items()}) == g.entwurf
    assert s.lauf_stand(ORG, "fuehren", T) == 0


def test_nur_kemal_hat_ein_gespraech():
    s = beispielfirma(T)
    assert {m.name: len(s.gespraeche_von(ORG, m.id)) for m in s.mitglieder(ORG)} == {
        "Ida": 0, "Ilja": 0, "Gesa": 0, "Kira": 0, "Kemal": 1, "Mara": 0, "Milo": 0}
    assert _nach_name(s)["Rücksendung im Kundenportal"].stand == "in_pruefung"
    assert "Lieferstatus per SMS" not in _nach_name(s), "aus dem Gespraech entsteht kein Vorhaben"


# --- Stufe 3: Vertrag mit Verweis, ein Anwaerter, ein beendetes Ziel ----------------------------

def test_handbuch_ist_extern_unterschrieben_mit_verweis():
    s = beispielfirma(T)
    p = _nach_name(s)["Handbuch für Partner"]
    assert (p.art, p.vertragsstand, p.vertrag_verweis) == ("extern", "unterschrieben",
                                                            "Vertrag V-2026-014, Ablage Verträge")
    # Nur das Handbuch hat einen Vertrag; eingespielt, nicht gesetzt: kein Eintrag im Verlauf, kein Zugriff.
    assert [x.name for x in s.projekte(ORG) if x.vertrag_verweis] == ["Handbuch für Partner"]
    assert [e for e in s.verlauf(ORG, p.id) if e.art == "vertrag"] == []
    assert s.zugriffe(ORG) == []


def test_ole_wartet_auf_einordnung():
    s = beispielfirma(T)
    [ole] = s.anwaerter(ORG)
    assert (ole.name, ole.kennung) == ("Ole", "member:vorschau-8")
    assert ole.gemeldet_am < T
    assert s.mitglied_zu_kennung(ORG, ole.kennung) is None
    assert "Ole" not in [m.name for m in s.mitglieder(ORG)]


def test_beendetes_ziel_steht_an_keinem_vorhaben():
    s = beispielfirma(T)
    [beendet] = [z for z in s.ziele(ORG) if z.beendet_am is not None]
    assert beendet.beendet_am < T
    assert all(e.angaben.ziel_id != beendet.id for p in s.projekte(ORG) if (e := s.einreichung(ORG, p.id)))


def test_eingespielt_ohne_verlauf_der_organisation():
    assert beispielfirma(T).org_verlauf(ORG) == []


def test_eingespielter_verweis_haelt_die_regeln_des_vertrags():
    from spaces.portfolio.modell import vertrag_fehler

    s = beispielfirma(T)
    p = _nach_name(s)["Handbuch für Partner"]
    assert vertrag_fehler(p.vertragsstand, p.vertrag_verweis) is None


def test_einspielen_prueft_verweis_und_anwaerter():
    import pytest

    from spaces.portfolio.speicher import Doppelt, NichtGefunden, Ungueltig

    s = beispielfirma(T)
    kira = _kennung_von(s, "Kira")
    with pytest.raises(Ungueltig):  # sieht aus wie eine Kontonummer (das bekannte oeffentliche Beispiel)
        s.projekt_anlegen(ORG, "X", "extern", "Kunde", kira, kira, T, vertragsstand="beauftragt",
                          vertrag_verweis="DE89 3704 0044 0532 0130 00")
    with pytest.raises(Ungueltig):  # `kein` hat keinen Verweis
        s.projekt_anlegen(ORG, "X", "extern", "Kunde", kira, kira, T, vertrag_verweis="Ordner 7")
    assert s.projekt_anlegen(ORG, "Y", "extern", "Kunde", kira, kira, T, vertragsstand="beauftragt",
                             vertrag_verweis="  Ordner 7 ").vertrag_verweis == "Ordner 7"
    with pytest.raises(Doppelt):  # schon Anwaerter
        s.anwaerter_einspielen(ORG, "member:vorschau-8", "Ole", T)
    with pytest.raises(Doppelt):  # schon Mitglied
        s.anwaerter_einspielen(ORG, "member:vorschau-1", "Ida", T)
    with pytest.raises(Ungueltig):
        s.anwaerter_einspielen(ORG, "member:vorschau-9", " ", T)
    with pytest.raises(NichtGefunden):
        s.anwaerter_einspielen("gibtsnicht", "member:vorschau-9", "Pia", T)
    assert [a.name for a in s.anwaerter(ORG)] == ["Ole"] and s.org_verlauf(ORG) == []
