"""Die drei Zaehlarten von Sales (nur lesen, nur Zahlen) gegen den echten Vertrag."""
from pathlib import Path

import pytest

from spaces.auftragsbuch.vertrag import FormFehler, art_hash, lade_auftragsarten, pruefe_eingabe, pruefe_ergebnis

ORDNER = Path(__file__).resolve().parents[2] / "_contract"
ARTEN = lade_auftragsarten(ORDNER)

PRUEFSUMMEN = {
    "termine_heute": "35aa4fb717ca0af4a1acffd9e134ce0cb96d4f25b26cfee5688599efda89d751",
    "freigaben_zaehlen": "74c669057e253527c633f03a2ed4c7d03010c7819a9e1f39fab9687a7998b98e",
    "post_offen": "9fbf2a71ec72649208efed8e842c893e7055f0bb74c63f97e2b634186c591a3f",
}
GUELTIG = {
    "termine_heute": {"anzahl": 3, "anzahl_kunden": 1, "quellen_stumm": 0},
    "freigaben_zaehlen": {"wartend": 2, "fehlgeschlagen": 0},
    "post_offen": {"chats_unbeantwortet": 4, "mails_offen": 9},
}


@pytest.mark.parametrize("name", sorted(PRUEFSUMMEN))
def test_art_hash_festgehalten(name):
    a = ARTEN[("sales", name)]
    assert a.version == 1
    assert art_hash(a) == PRUEFSUMMEN[name]


@pytest.mark.parametrize("name", sorted(PRUEFSUMMEN))
def test_nur_lesen_und_nur_zahlen(name):
    a = ARTEN[("sales", name)]
    assert a.veraendert is False and a.nachpruefung == "form"
    assert a.eingabe == {"type": "object", "additionalProperties": False, "properties": {}}
    assert a.ergebnis["additionalProperties"] is False
    felder = a.ergebnis["properties"]
    assert felder and set(a.ergebnis["required"]) == set(felder)
    for feld in felder.values():
        assert feld["type"] == "integer"
        assert feld["minimum"] == 0
        assert isinstance(feld["maximum"], int) and feld["maximum"] > 0


@pytest.mark.parametrize("name", sorted(PRUEFSUMMEN))
def test_eingabe_leer_ja_zusatzfeld_nein(name):
    a = ARTEN[("sales", name)]
    pruefe_eingabe(a, {})
    with pytest.raises(FormFehler):
        pruefe_eingabe(a, {"x": 1})


@pytest.mark.parametrize("name", sorted(PRUEFSUMMEN))
def test_ergebnis_form(name):
    a = ARTEN[("sales", name)]
    pruefe_ergebnis(a, GUELTIG[name])
    feld = next(iter(GUELTIG[name]))
    with pytest.raises(FormFehler):      # Text statt Zahl
        pruefe_ergebnis(a, {**GUELTIG[name], feld: "drei"})
    with pytest.raises(FormFehler):      # negativ
        pruefe_ergebnis(a, {**GUELTIG[name], feld: -1})
    with pytest.raises(FormFehler):      # ueber der Obergrenze
        pruefe_ergebnis(a, {**GUELTIG[name], feld: a.ergebnis["properties"][feld]["maximum"] + 1})
    with pytest.raises(FormFehler):      # Zusatzfeld
        pruefe_ergebnis(a, {**GUELTIG[name], "titel": "x"})
