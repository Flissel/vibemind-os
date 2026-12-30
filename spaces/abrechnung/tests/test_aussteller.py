"""Tests fuer aussteller.py: wer auf einem Entwurf als Aussteller steht und wie die Firmendaten vom
Zugangsdienst gelesen werden.

Gefragt wird nie das Netz, sondern eine eigene `holen`-Funktion. Alle Werte sind erfunden."""
from __future__ import annotations

import json
import logging

import pytest

from spaces.abrechnung.aussteller import (FIRMENDATEN_WEG, AusstellerFehlt, AusstellerNichtDa, ZugangFirmendaten,
                                          aussteller_fuer)
from spaces.abrechnung.dienst import Abgelehnt, Angemeldet
from spaces.abrechnung.modell import Aussteller, Urheber
from spaces.abrechnung.tests.hilfen import ZUGANG_ADRESSE, Quelle

ORG = "beispiel"
ANMELDUNG = "geheime-anmeldung-0123"
NEU = Aussteller("Probe GmbH", "Probeweg 1\n00000 Probestadt", "probe@example.org", "Probesatz")
ALT = Aussteller("Alt-Betrieb", "Altweg 9", "", "Altsatz")
DATEN = {"firma": NEU.name, "anschrift": NEU.anschrift, "mail": NEU.mail, "hinweis": NEU.hinweis}
GEHEIM = (ANMELDUNG, "Probe GmbH", "Probeweg", "probe@example.org", "Probesatz")


# --- Die Regel -------------------------------------------------------------------------------

def test_regel():
    daten, leer = Quelle(NEU), Quelle(None)
    assert aussteller_fuer(ORG, True, "a", daten, ALT) == NEU
    assert aussteller_fuer("markeb", False, "a", daten, ALT) == NEU
    assert aussteller_fuer(ORG, True, "a", leer, ALT) == ALT
    assert aussteller_fuer(ORG, True, None, daten, ALT) == ALT      # eigener Schluessel des Dienstes
    assert daten.rufe == [(ORG, "a"), ("markeb", "a")]              # ohne Anmeldung wird nicht gefragt
    for fall in (("a", leer), (None, daten)):
        with pytest.raises(AusstellerFehlt):
            aussteller_fuer("markeb", False, *fall, ALT)
    with pytest.raises(AusstellerNichtDa):                          # Anmeldung da, Quelle fehlt
        aussteller_fuer(ORG, True, "a", None, ALT)


@pytest.mark.parametrize("fehler", [AusstellerNichtDa(), Abgelehnt(401), Abgelehnt(403)])
@pytest.mark.parametrize("org, ist_heim", [(ORG, True), ("markeb", False)])
def test_regel_reicht_jede_stoerung_durch(org, ist_heim, fehler):
    """Nur ein klares „keine Daten“ fuehrt zur Einstellung, nie eine Stoerung oder eine Ablehnung."""
    with pytest.raises(type(fehler)) as info:
        aussteller_fuer(org, ist_heim, "a", Quelle(fehler), ALT)
    assert info.value is fehler


def test_texte():
    assert str(AusstellerFehlt()) == ("Für diese Organisation fehlen die Firmendaten. Ein Admin trägt sie in der "
                                      "Verwaltung ein.")
    assert str(AusstellerNichtDa()) == ("Die Firmendaten sind gerade nicht erreichbar. Bitte später noch einmal "
                                        "versuchen.")


# --- Der Leser -------------------------------------------------------------------------------

class HolenFirma:
    """Statt `einlass.http_holen`: eine feste Antwort (oder eine Ausnahme) und jeder Aufruf mitgeschrieben."""

    def __init__(self, antwort: tuple[int, bytes] | Exception) -> None:
        self.antwort = antwort
        self.rufe: list[tuple[str, str, str, str]] = []

    def __call__(self, adresse: str, organisation: str, wert: str, weg: str) -> tuple[int, bytes]:
        self.rufe.append((adresse, organisation, wert, weg))
        if isinstance(self.antwort, Exception):
            raise self.antwort
        return self.antwort


def antwort(firmendaten: object, organisation: object = ORG) -> tuple[int, bytes]:
    return 200, json.dumps({"organization": organisation, "firmendaten": firmendaten}).encode()


def lesen(holen: HolenFirma, organisation: str = ORG) -> Aussteller | None:
    return ZugangFirmendaten(ZUGANG_ADRESSE, holen=holen).firmendaten(organisation, ANMELDUNG)


def test_leser_liest_die_antwort():
    holen = HolenFirma(antwort(None))
    assert lesen(holen) is None
    voll = HolenFirma(antwort(DATEN, "markeb"))
    assert lesen(voll, "markeb") == NEU
    assert FIRMENDATEN_WEG == "/v1/firmendaten"
    assert holen.rufe == [(ZUGANG_ADRESSE, ORG, ANMELDUNG, "/v1/firmendaten")]
    assert voll.rufe == [(ZUGANG_ADRESSE, "markeb", ANMELDUNG, "/v1/firmendaten")]


def test_leser_nimmt_leere_felder_ausser_der_firma_und_uebergeht_neue():
    kurz = {**DATEN, "anschrift": "", "mail": "", "hinweis": ""}
    assert lesen(HolenFirma(antwort({**kurz, "telefon": "0"}))) == Aussteller(NEU.name, "", "", "")


def _ohne(feld: str) -> dict[str, str]:
    return {k: v for k, v in DATEN.items() if k != feld}


KAPUTT: dict[str, tuple[int, bytes] | Exception] = {
    "netz": OSError(f"{ANMELDUNG} {NEU.name}"),
    "zeitgrenze": TimeoutError("zu spaet"),
    "unerwartete ausnahme": RuntimeError(f"{ANMELDUNG} {NEU.name}"),
    "404": (404, b'{"detail":"Not Found"}'),
    "500": (500, b""),
    "302": (302, b""),
    "204": (204, b""),
    "kein json": (200, f'{{"firma": "{NEU.name}", {ANMELDUNG}'.encode()),
    "kein utf-8": (200, b"\xff\xfe\x00"),
    "zu tief": (200, b"[" * 60000),
    "leer": (200, b""),
    "liste": (200, b"[]"),
    "null": (200, b"null"),
    "ohne firmendaten": (200, json.dumps({"organization": ORG}).encode()),
    "ohne organisation": (200, json.dumps({"firmendaten": DATEN}).encode()),
    "andere organisation": antwort(DATEN, "markeb"),
    "andere organisation ohne daten": antwort(None, "markeb"),
    "organisation als objekt": antwort(None, {"slug": ORG}),
    "daten als liste": antwort([DATEN]),
    "daten false": antwort(False),
    "daten leer": antwort({}),
    "leere firma": antwort({**DATEN, "firma": ""}),
    "firma nur leerraum": antwort({**DATEN, "firma": " \n"}),
    **{f"ohne {feld}": antwort(_ohne(feld)) for feld in DATEN},
    **{f"{feld} null": antwort({**DATEN, feld: None}) for feld in DATEN},
    **{f"{feld} zahl": antwort({**DATEN, feld: 1}) for feld in DATEN},
}


@pytest.mark.parametrize("fall", list(KAPUTT))
def test_leser_faellt_nie_still_zurueck(fall):
    with pytest.raises(AusstellerNichtDa):
        lesen(HolenFirma(KAPUTT[fall]))


@pytest.mark.parametrize("status", [401, 403])
def test_leser_reicht_eine_ablehnung_durch(status):
    with pytest.raises(Abgelehnt) as info:
        lesen(HolenFirma((status, b"")))
    assert info.value.status == status


def test_leser_merkt_sich_nichts():
    holen = HolenFirma(antwort(DATEN))
    leser = ZugangFirmendaten(ZUGANG_ADRESSE, holen=holen)
    assert leser.firmendaten(ORG, ANMELDUNG) == NEU
    holen.antwort = antwort(None)
    assert leser.firmendaten(ORG, ANMELDUNG) is None
    assert len(holen.rufe) == 2


@pytest.mark.parametrize("fall", [*KAPUTT, "401", "403"])
def test_nichts_im_fehlertext(fall, caplog):
    """Weder Anmeldung noch Firmendaten noch die Adresse stehen in Fehler oder Log; der Fehler haengt auch an
    keiner anderen Ausnahme, die sie traegt."""
    caplog.set_level(logging.DEBUG)
    with pytest.raises((AusstellerNichtDa, Abgelehnt)) as info:
        lesen(HolenFirma(KAPUTT[fall] if fall in KAPUTT else (int(fall), NEU.name.encode())))
    fehler = info.value
    assert fehler.__cause__ is None and fehler.__context__ is None
    for text in (str(fehler), repr(fehler), repr(vars(fehler)), caplog.text):
        assert not any(wert in text for wert in (*GEHEIM, ZUGANG_ADRESSE)), text


def test_nichts_im_log_und_repr_bei_erfolg(caplog):
    caplog.set_level(logging.DEBUG)
    leser = ZugangFirmendaten(ZUGANG_ADRESSE, holen=HolenFirma(antwort(DATEN)))
    ich = Angemeldet(ORG, Urheber("Fenja", "mensch"), anmeldung=ANMELDUNG)
    for text in (repr(leser.firmendaten(ORG, ANMELDUNG)), repr(leser), repr(ich), str(ich), caplog.text):
        assert not any(wert in text for wert in GEHEIM), text
    assert ich == Angemeldet(ORG, Urheber("Fenja", "mensch"))       # die Anmeldung zaehlt beim Vergleich nicht


def test_leser_versteht_den_zugangsdienst():
    """Vertrag mit spaces/zugang: Dessen echte App antwortet auf `GET /v1/firmendaten` so, wie der Leser es liest."""
    from spaces.zugang.tests.hilfen import Welt

    w = Welt()
    w.speicher.regel_setzen(w.acme.id, "organization", w.acme.id, None, ["abrechnung"], "")

    def holen(adresse: str, organisation: str, wert: str, weg: str) -> tuple[int, bytes]:
        r = w.client.get(weg, params={"organization": organisation}, headers=w.mit(wert))
        return r.status_code, r.content

    leser = ZugangFirmendaten(ZUGANG_ADRESSE, holen=holen)
    ben = w.als(w.ben)["Authorization"].removeprefix("Bearer ")
    assert leser.firmendaten("acme", ben) is None
    w.speicher.firmendaten_setzen(w.acme.id, NEU.name, NEU.anschrift, NEU.mail, NEU.hinweis, "00/000", w.opa, w.zeit[0])
    assert leser.firmendaten("acme", ben) == NEU
    for organisation, wert, status in (("andere", ben, 403), ("acme", "kaputt", 401)):
        with pytest.raises(Abgelehnt) as info:
            leser.firmendaten(organisation, wert)
        assert info.value.status == status
