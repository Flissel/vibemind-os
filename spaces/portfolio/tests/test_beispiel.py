"""Tests fuer beispiel.py. Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q."""
from __future__ import annotations

from datetime import datetime, timezone

from spaces.portfolio.beispiel import ORG, beispielfirma
from spaces.portfolio.fortschritt import projekt_fortschritt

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
