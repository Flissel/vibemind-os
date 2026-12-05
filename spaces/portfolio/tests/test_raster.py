"""Tests fuer raster.py. Von der Repo-Wurzel: python -m pytest spaces/portfolio/tests -q."""
from __future__ import annotations

from collections import Counter

from spaces.portfolio.modell import SICHTEN
from spaces.portfolio.raster import GERECHNET, RASTER, RASTER_VERSION, SICHT_FRAGE, SICHT_NAME, Kriterium


def test_fuenf_sichten_mit_je_fuenf_kriterien_und_25_verschiedenen_schluesseln():
    assert tuple(RASTER) == SICHTEN and all(len(k) == 5 for k in RASTER.values())
    assert len({k.schluessel for ks in RASTER.values() for k in ks}) == 25


def test_arten():
    arten = Counter(k.art for ks in RASTER.values() for k in ks)
    assert arten == {"beleg": 8, "urteil": 14, "gerechnet": 3}
    assert GERECHNET == {"kapazitaet_frei", "zeitraum_passt", "ziel_genannt"}


def test_reihenfolge_der_schluessel_je_sicht():
    assert {s: tuple(k.schluessel for k in ks) for s, ks in RASTER.items()} == {
        "nutzen": ("nutzen_messbar", "nutzen_empfaenger", "nutzen_verhaeltnis", "nutzen_fuer_andere",
                   "nutzen_belegguete"),
        "dringlichkeit": ("verzug_folge", "verzug_frist", "verzug_schaden", "verzug_abhaengige",
                          "termin_begruendet"),
        "machbarkeit": ("aufwand_hergeleitet", "kapazitaet_frei", "zeitraum_passt", "abteilungen_vollstaendig",
                        "abhaengigkeiten_benannt"),
        "risiko": ("risiken_benannt", "abbruch_pruefbar", "schaden_begrenzt", "umkehrbar", "erfahrung"),
        "passung": ("ziel_genannt", "ziel_beitrag", "keine_dopplung", "auftraggeber_traegt", "passt_zum_haus"),
    }


def test_namen_und_fragen_der_sichten():
    assert SICHT_NAME == {"nutzen": "Nutzen", "dringlichkeit": "Dringlichkeit", "machbarkeit": "Machbarkeit",
                          "risiko": "Risiko", "passung": "Passung"}
    assert SICHT_FRAGE["dringlichkeit"] == "Was passiert, wenn es drei Monate später kommt?"
    assert tuple(SICHT_FRAGE) == SICHTEN and all(f.endswith("?") for f in SICHT_FRAGE.values())


def test_kriterium_unveraenderlich_und_version_fest():
    assert Kriterium.__dataclass_params__.frozen
    assert RASTER_VERSION == 2
    assert RASTER["passung"][3] == Kriterium(
        "auftraggeber_traegt", "Der Auftraggeber trägt das Vorhaben (Auftrag oder Beschluss)", "beleg")
