"""Tests fuer die Regeln, die aus Sales-Mails Hinweise machen (Pipeline Teil C, Aufgabe 2).

Reine Funktionen, keine Datenbank, kein Netz. Alle Werte sind erfunden: Kontakte heissen `lead-1`,
Angebote `AN-2026-000x`, Betreffe sind Beispielsaetze ohne Namen oder Adressen.
"""
from __future__ import annotations

from datetime import datetime, timezone

from spaces.abrechnung.agent.mails import REGELN, hinweise, mails_aus, normalisieren, offene_angebote

DATUM = "2026-12-01T09:30:00+00:00"
ANGEBOTE = [{"id": "a" * 32, "nummer": "AN-2026-0001", "stand": "gesendet"}]


def _mail(betreff: str, anfang: str | None = None, datum: str = DATUM) -> dict[str, object]:
    return {"betreff": betreff, "datum": datum, "anfang": anfang}


def _arten(betreff: str, anfang: str | None = None) -> list[str]:
    return [h["art"] for h in hinweise("lead-1", ANGEBOTE, [_mail(betreff, anfang)])]


def _angebot(nr: int, stand: str, anzeige: str | None = None, vertrag: object = None,
             kontakt_ref: object = "lead-1") -> dict[str, object]:
    return {"id": f"{nr:032x}", "nummer": f"AN-2026-{nr:04d}", "stand": stand,
            "anzeige_stand": anzeige or stand, "kontakt_ref": kontakt_ref, "vertrag": vertrag,
            "kunde": None}


def test_regeln_tabelle_hat_zwei_arten() -> None:
    assert [art for art, _ in REGELN] == ["zurueckziehen", "berichtigen"]


def test_normalisieren() -> None:
    assert normalisieren("  Zurück­ziehen\n\tÖL  Straße ÄNDERN ") == "zurueckziehen oel strasse aendern"


def test_offene_angebote() -> None:
    angebote = [
        _angebot(1, "entwurf"),
        _angebot(2, "gesendet"),
        _angebot(3, "gesendet", anzeige="abgelaufen"),
        _angebot(4, "angenommen"),
        _angebot(5, "angenommen", vertrag={"id": "b" * 32, "kunde_id": "c" * 32,
                                           "unterschrieben_am": DATUM}),
        _angebot(6, "gesendet", kontakt_ref=None),
    ]
    assert offene_angebote(angebote) == {"lead-1": [
        {"id": f"{2:032x}", "nummer": "AN-2026-0002", "stand": "gesendet"},
        {"id": f"{3:032x}", "nummer": "AN-2026-0003", "stand": "gesendet"},
        {"id": f"{4:032x}", "nummer": "AN-2026-0004", "stand": "angenommen"},
    ]}


def test_offene_angebote_ohne_leeren_kontakt_und_ungueltiges() -> None:
    angebote: list[object] = [_angebot(1, "gesendet", kontakt_ref=""), _angebot(2, "gesendet", kontakt_ref=7),
                              "kein Objekt", None, _angebot(3, "zurueckgezogen"), _angebot(4, "abgelehnt")]
    assert offene_angebote(angebote) == {}  # type: ignore[arg-type]


def test_zurueckziehen_erkannt() -> None:
    for betreff in ("Wir ziehen unsere Anfrage zurück", "ABSAGE", "Das machen wir doch nicht", "Bitte stornieren"):
        assert _arten(betreff) == ["zurueckziehen"], betreff
    assert _arten("Rückfrage", "Wir möchten das Angebot Zurück­ziehen.") == ["zurueckziehen"]


def test_berichtigen_erkannt() -> None:
    for betreff in ("Bitte ÄNDERN", "Änderung am Angebot", "Korrektur", "ein anderer Betrag", "falsch berechnet"):
        assert _arten(betreff) == ["berichtigen"], betreff


def test_keine_falschen_treffer() -> None:
    for betreff in ("Veränderung im Team", "Absagefrist beachten", "Wir sind dabei"):
        assert _arten(betreff, betreff) == [], betreff


def test_beide_arten_zwei_hinweise() -> None:
    hs = hinweise("lead-1", ANGEBOTE, [_mail("Absage, oder ändern Sie den Betrag")])
    assert [h["art"] for h in hs] == ["zurueckziehen", "berichtigen"]
    assert [h["grund"] for h in hs] == ["„Absage“ im Betreff", "„ändern“ im Betreff"]


def test_je_mail_und_art_hoechstens_ein_hinweis() -> None:
    hs = hinweise("lead-1", ANGEBOTE, [_mail("Absage", "Wir sagen ab, bitte stornieren")])
    assert [(h["art"], h["grund"]) for h in hs] == [("zurueckziehen", "„Absage“ im Betreff")]


def test_grund_nennt_fundstelle() -> None:
    (h,) = hinweise("lead-1", ANGEBOTE, [_mail("Doch nicht")])
    assert h["grund"] == "„Doch nicht“ im Betreff"
    (h,) = hinweise("lead-1", ANGEBOTE, [_mail("Rückfrage", "Hallo, wir ziehen   das Ganze Zurück. Gruß")])
    assert h["grund"] == "„ziehen das Ganze Zurück“ im Text"
    (h,) = hinweise("lead-1", ANGEBOTE, [_mail("Rückfrage", "Die Summe ist FALSCH Berechnet worden")])
    assert (h["art"], h["grund"]) == ("berichtigen", "„FALSCH Berechnet“ im Text")


def test_ziehen_zurueck_hoechstens_drei_woerter_dazwischen() -> None:
    assert _arten("Wir ziehen das ganze Angebot zurück") == ["zurueckziehen"]
    assert _arten("Wir ziehen das ganze alte Angebot zurück") == []


def test_ziehen_zurueck_mit_komma() -> None:
    assert _arten("ziehen, wir zurück") == ["zurueckziehen"]
    assert _arten("Wir ziehen, wie besprochen, zurück") == ["zurueckziehen"]
    assert _arten("Wir ziehen, das, ganze, alte, Angebot zurück") == []


def _grund(betreff: str, anfang: str | None = None) -> str:
    (h,) = hinweise("lead-1", ANGEBOTE, [_mail(betreff, anfang)])
    return h["grund"]


def test_grund_ist_begrenzt() -> None:
    grund = _grund("Rückfrage", "ziehen" + " " * 5000 + "zurück")
    assert grund == "„ziehen zurück“ im Text"
    assert len(grund) <= 100
    lang = "ziehen " + " ".join(c * 40 for c in "abc") + " zurück"
    grund = _grund(lang)
    assert len(grund) <= 100 and grund.endswith("…“ im Betreff")
    assert len(grund.removeprefix("„").removesuffix("“ im Betreff")) == 80


def test_grund_ohne_trennzeichen_und_steuerzeichen() -> None:
    assert _grund("Rückfrage", "Wir möchten das Angebot Zurück\xadziehen.") == "„Zurückziehen“ im Text"
    assert _grund("Wir ziehen da​s zurück") == "„ziehen das zurück“ im Betreff"   # U+200B ist Cf


def test_grund_zeilenumbruch_und_tab_werden_ein_leerzeichen() -> None:
    assert _grund("Rückfrage", "wir ziehen\r\n\tdas  zurück") == "„ziehen das zurück“ im Text"
    assert _grund("doch\tnicht") == "„doch nicht“ im Betreff"


def test_hinweis_ohne_mailtext() -> None:
    betreff = "Absage " + "x" * 300
    (h,) = hinweise("lead-1", ANGEBOTE, [_mail(betreff, "Geheimer Mailtext")])
    assert "anfang" not in h
    assert set(h) == {"kontakt_ref", "angebote", "betreff", "datum", "art", "grund"}
    assert h["betreff"] == betreff[:200] and len(h["betreff"]) == 200
    assert (h["kontakt_ref"], h["datum"], h["angebote"]) == ("lead-1", DATUM, ANGEBOTE)
    assert "Geheimer" not in repr(hinweise("lead-1", ANGEBOTE, [_mail(betreff, "Geheimer Mailtext")]))


def test_hinweis_kopiert_die_angebote() -> None:
    angebote = [dict(a) for a in ANGEBOTE]
    (h,) = hinweise("lead-1", angebote, [_mail("Absage")])
    h["angebote"][0]["stand"] = "geaendert"
    assert angebote[0]["stand"] == "gesendet"


def test_mails_aus_ist_streng() -> None:
    gut = _mail("Absage", "Text")
    ohne_anfang = _mail("Frage", None)
    antwort = {"kontakt_ref": "lead-1", "tage": 90, "mails": [
        gut,
        {"betreff": None, "datum": DATUM, "anfang": None},
        {"datum": DATUM, "anfang": None},
        {"betreff": 5, "datum": DATUM, "anfang": None},
        {"betreff": "Zahl", "datum": DATUM, "anfang": 7},
        {"betreff": "Datum", "datum": "gestern", "anfang": None},
        {"betreff": "Datum", "datum": 20261201, "anfang": None},
        "keine Mail",
        None,
        ohne_anfang,
    ]}
    assert mails_aus(antwort) == [gut, ohne_anfang]
    assert mails_aus(None) == []
    assert mails_aus([gut]) == []
    assert mails_aus({"kontakt_ref": "lead-1", "tage": 90}) == []
    assert mails_aus({"mails": "keine Liste"}) == []


def test_mails_aus_nimmt_nur_die_drei_felder() -> None:
    (m,) = mails_aus({"mails": [{**_mail("Absage"), "von": "jemand@example.invalid"}]})
    assert set(m) == {"betreff", "datum", "anfang"}


def test_mails_aus_mit_seit() -> None:
    alt = _mail("Alt", datum="2026-11-01T08:00:00+00:00")
    grenze = _mail("Grenze", datum="2026-11-20T00:00:00+00:00")
    neu = _mail("Neu", datum="2026-12-01T08:00:00+01:00")
    ohne_zone = _mail("Ohne Zone", datum="2026-12-02T08:00:00")
    antwort = {"mails": [alt, grenze, neu, ohne_zone]}
    seit = datetime(2026, 11, 20, tzinfo=timezone.utc)
    assert mails_aus(antwort, seit) == [grenze, neu, ohne_zone]
    assert mails_aus(antwort, datetime(2026, 11, 20)) == [grenze, neu, ohne_zone]
    assert mails_aus(antwort) == [alt, grenze, neu, ohne_zone]


def test_mails_aus_ohne_datum_bleiben_hinten() -> None:
    """Teil B liefert `datum: null`, wenn Sales keins kennt. Alter unbekannt: Die Mail bleibt, wird nicht
    nach Alter gefiltert und steht nach den datierten."""
    alt = _mail("Alt", datum="2026-11-01T08:00:00+00:00")
    ohne = {"betreff": "Ohne Datum", "datum": None, "anfang": None}
    fehlt = {"betreff": "Datum fehlt", "anfang": "Text"}
    neu = _mail("Neu", datum="2026-12-01T08:00:00+00:00")
    antwort = {"mails": [ohne, alt, fehlt, neu]}
    seit = datetime(2026, 11, 20, tzinfo=timezone.utc)
    assert mails_aus(antwort, seit) == [neu, ohne, {"betreff": "Datum fehlt", "datum": None, "anfang": "Text"}]
    assert [m["betreff"] for m in mails_aus(antwort)] == ["Alt", "Neu", "Ohne Datum", "Datum fehlt"]


def test_ruecknahme_ohne_datum_ergibt_hinweis() -> None:
    mails = mails_aus({"mails": [{"betreff": "Wir sagen ab", "datum": None, "anfang": None}]},
                      seit=datetime(2026, 11, 20, tzinfo=timezone.utc))
    (h,) = hinweise("lead-1", ANGEBOTE, mails)
    assert (h["art"], h["datum"], h["grund"]) == ("zurueckziehen", None, "„sagen ab“ im Betreff")


def test_ohne_anfang_nur_betreff() -> None:
    (h,) = hinweise("lead-1", ANGEBOTE, [_mail("Absage", None)])
    assert (h["art"], h["grund"]) == ("zurueckziehen", "„Absage“ im Betreff")
    assert hinweise("lead-1", ANGEBOTE, [_mail("Rückfrage", None)]) == []


def test_mehrere_mails_reihenfolge_wie_geliefert() -> None:
    hs = hinweise("lead-1", ANGEBOTE, [_mail("Korrektur"), _mail("Termin"), _mail("Bitte stornieren")])
    assert [(h["betreff"], h["art"]) for h in hs] == [("Korrektur", "berichtigen"),
                                                       ("Bitte stornieren", "zurueckziehen")]
