"""Tests fuer zutritt.py: wer anfragt, entscheidet der Einlass des Zugangsdienstes.

Der Einlass fragt hier nie das Netz, sondern eine eigene `holen`-Funktion (hilfen.Holen)."""
from __future__ import annotations

import threading
import time

import pytest
from starlette.requests import Request

from spaces.abrechnung import zutritt
from spaces.abrechnung.dienst import Abgelehnt, Angemeldet, NichtAngemeldet
from spaces.abrechnung.modell import Urheber
from spaces.abrechnung.tests.hilfen import ZUGANG_ADRESSE, Holen, auskunft, einlass_fuer
from spaces.zugang.einlass import KOPF_ORGANISATION, Auskunft, Einlass, Einstellungen, Entscheidung

ORG = "beispiel"
SCHLUESSEL = "dienst-schluessel-0123456789abcdefghij"      # erfunden, 38 Zeichen
MITGLIED = "mitglied-wert"
PROGRAMM = "vmk_programm-wert"
KONTO = "5a7c0e11b2d34f6a8b9c0d1e2f3a4b5c"
KEY = "9f8e7d6c5b4a39281706f5e4d3c2b1a0"


def anfrage(kopf: str | None) -> Request:
    """Eine Anfrage an /v1/ich; `kopf` steht, wenn gesetzt, wortgleich in `Authorization`."""
    koepfe = [] if kopf is None else [(b"authorization", kopf.encode("latin-1"))]
    return Request({"type": "http", "method": "GET", "path": "/v1/ich", "headers": koepfe, "query_string": b""})


def bearer(wert: str) -> Request:
    return anfrage(f"Bearer {wert}")


def holen_mit(**antworten: tuple[int, bytes]) -> Holen:
    return Holen({MITGLIED: auskunft(ORG, "member", KONTO), PROGRAMM: auskunft(ORG, "key", KEY), **antworten})


def abgelehnt(wer, request: Request) -> int:
    with pytest.raises(Abgelehnt) as info:
        wer(request)
    return info.value.status


def test_namen():
    assert (zutritt.BEREICH, zutritt.DIENST) == ("abrechnung", "abrechnung")


# --- angemeldet ------------------------------------------------------------------------------

@pytest.mark.parametrize("stufe", ["melden", "scharf"])
def test_mitglied_mit_bereich(stufe):
    wer = zutritt.wer_bauen(einlass_fuer(stufe, ORG, holen_mit()), ORG, SCHLUESSEL)
    assert wer(bearer(MITGLIED)) == Angemeldet(ORG, Urheber("Konto 5a7c0e11", "mensch", f"member:{KONTO}"))


@pytest.mark.parametrize("stufe", ["melden", "scharf"])
def test_programm_schluessel_mit_bereich_ist_ein_agent(stufe):
    wer = zutritt.wer_bauen(einlass_fuer(stufe, ORG, holen_mit()), ORG, None)
    assert wer(bearer(PROGRAMM)) == Angemeldet(ORG, Urheber("Schlüssel 9f8e7d6c", "agent", f"key:{KEY}"))


@pytest.mark.parametrize("stufe", ["aus", "melden"])
def test_dienst_schluessel_ist_der_betreiber_und_geht_nie_an_holen(stufe):
    holen = holen_mit()
    wer = zutritt.wer_bauen(einlass_fuer(stufe, ORG, holen), ORG, SCHLUESSEL)
    for kopf in (f"Bearer {SCHLUESSEL}", f"bearer {SCHLUESSEL}", f"  Bearer   {SCHLUESSEL} "):
        assert wer(anfrage(kopf)) == Angemeldet(ORG, Urheber("Betreiber", "mensch", "schluessel"))
    assert holen.werte == []


def test_dienst_schluessel_auf_scharf_ist_401_und_geht_nie_an_holen():
    holen = holen_mit()
    wer = zutritt.wer_bauen(einlass_fuer("scharf", ORG, holen), ORG, SCHLUESSEL)
    assert abgelehnt(wer, bearer(SCHLUESSEL)) == 401
    assert holen.werte == []


def test_ein_fast_richtiger_schluessel_geht_an_die_auskunft():
    holen = holen_mit()
    wer = zutritt.wer_bauen(einlass_fuer("scharf", ORG, holen), ORG, SCHLUESSEL)
    assert abgelehnt(wer, bearer(SCHLUESSEL + "x")) == 503
    assert holen.werte == [SCHLUESSEL + "x"]


def test_auf_aus_gilt_nur_der_dienst_schluessel():
    holen = holen_mit()
    wer = zutritt.wer_bauen(einlass_fuer("aus", ORG, holen), ORG, SCHLUESSEL)
    assert abgelehnt(wer, bearer(MITGLIED)) == 401
    assert holen.werte == []


def test_schluessel_vergleich_ueber_compare_digest(monkeypatch):
    gesehen = []
    echt = zutritt.hmac.compare_digest

    def spion(a, b):
        gesehen.append((a, b))
        return echt(a, b)

    monkeypatch.setattr(zutritt.hmac, "compare_digest", spion)
    wer = zutritt.wer_bauen(einlass_fuer("melden", ORG, holen_mit()), ORG, SCHLUESSEL)
    assert wer(bearer(SCHLUESSEL)).urheber.kennung == "schluessel"
    assert wer(bearer(MITGLIED)).urheber.kennung == f"member:{KONTO}"
    assert len(gesehen) == 2 and all(SCHLUESSEL.encode() in paar for paar in gesehen)


@pytest.mark.parametrize("stufe", ["melden", "scharf"])
def test_anmeldung_nur_wenn_die_auskunft_entschieden_hat(stufe):
    """Den Wert der Anfrage traegt, wen die Auskunft eingelassen hat (Mitglied oder Schluessel), damit der Dienst
    damit nach den Firmendaten fragen kann. Der eigene Schluessel des Dienstes und Sales tragen keinen."""
    wer = zutritt.wer_bauen(einlass_fuer(stufe, ORG, holen_mit()), ORG, SCHLUESSEL)
    assert wer(bearer(MITGLIED)).anmeldung == MITGLIED
    assert wer(bearer(PROGRAMM)).anmeldung == PROGRAMM
    assert MITGLIED not in repr(wer(bearer(MITGLIED))) and PROGRAMM not in repr(wer(bearer(PROGRAMM)))
    sales = zutritt.wer_bauen(einlass_fuer(stufe, ORG, holen_mit()), ORG, SCHLUESSEL, KEY)(bearer(PROGRAMM))
    assert (sales.sales, sales.anmeldung) == (True, None)


@pytest.mark.parametrize("stufe", ["aus", "melden"])
def test_eigener_schluessel_traegt_keine_anmeldung(stufe):
    wer = zutritt.wer_bauen(einlass_fuer(stufe, ORG, holen_mit()), ORG, SCHLUESSEL)
    assert wer(bearer(SCHLUESSEL)).anmeldung is None


# --- abgelehnt -------------------------------------------------------------------------------

@pytest.mark.parametrize("stufe", ["aus", "melden", "scharf"])
@pytest.mark.parametrize("kopf", [None, "", "Bearer", "Bearer ", "Basic abc", "Bearer a b", "Token " + MITGLIED])
def test_ohne_wert_401(stufe, kopf):
    holen = holen_mit()
    wer = zutritt.wer_bauen(einlass_fuer(stufe, ORG, holen), ORG, SCHLUESSEL)
    assert abgelehnt(wer, anfrage(kopf)) == 401
    assert holen.werte == []


def test_nicht_angemeldet_ist_die_401_form_von_abgelehnt():
    assert issubclass(NichtAngemeldet, Abgelehnt)
    assert NichtAngemeldet().status == 401
    assert [Abgelehnt(s).status for s in (401, 403, 503)] == [401, 403, 503]
    assert [Abgelehnt(s).status for s in (200, 500, 0)] == [503, 503, 503]       # Unbekanntes bleibt zu


@pytest.mark.parametrize("antwort", [
    auskunft(ORG, "member", KONTO, bereiche=("marketing",)),     # Bereich fehlt
    (403, b""),                                                  # fremde Organisation
    auskunft(ORG, "member", KONTO, gesperrt=True),               # gesperrt
])
def test_kein_zugang_ist_403_auf_scharf(antwort):
    wer = zutritt.wer_bauen(einlass_fuer("scharf", ORG, Holen({MITGLIED: antwort})), ORG, SCHLUESSEL)
    assert abgelehnt(wer, bearer(MITGLIED)) == 403


@pytest.mark.parametrize("antwort", [
    auskunft(ORG, "member", KONTO, bereiche=("marketing",)), (403, b""), auskunft(ORG, "member", KONTO, gesperrt=True),
])
def test_kein_zugang_ist_401_auf_melden_ohne_schluessel(antwort):
    wer = zutritt.wer_bauen(einlass_fuer("melden", ORG, Holen({MITGLIED: antwort})), ORG, SCHLUESSEL)
    assert abgelehnt(wer, bearer(MITGLIED)) == 401


def test_unbekannter_wert_ist_401():
    wer = zutritt.wer_bauen(einlass_fuer("scharf", ORG, Holen({MITGLIED: (401, b"")})), ORG, SCHLUESSEL)
    assert abgelehnt(wer, bearer(MITGLIED)) == 401


def test_zugangsdienst_antwortet_nicht():
    scharf = zutritt.wer_bauen(einlass_fuer("scharf", ORG, Holen()), ORG, SCHLUESSEL)
    melden = zutritt.wer_bauen(einlass_fuer("melden", ORG, Holen()), ORG, SCHLUESSEL)
    assert abgelehnt(scharf, bearer(MITGLIED)) == 503
    assert abgelehnt(melden, bearer(MITGLIED)) == 401


def test_auf_melden_gilt_der_dienst_schluessel_auch_wenn_der_zugangsdienst_schweigt():
    holen = Holen()
    wer = zutritt.wer_bauen(einlass_fuer("melden", ORG, holen), ORG, SCHLUESSEL)
    assert wer(bearer(SCHLUESSEL)).urheber == Urheber("Betreiber", "mensch", "schluessel")
    assert holen.werte == []


def test_angemeldet_in_der_organisation_des_dienstes():
    """Die Auskunft prueft die Organisation; der Dienst arbeitet nur in seiner eigenen."""
    wer = zutritt.wer_bauen(einlass_fuer("scharf", ORG, holen_mit()), ORG, None)
    assert wer(bearer(MITGLIED)).org == ORG
    assert wer(bearer(PROGRAMM)).org == ORG


class _Fest:
    """Ein Einlass, der immer dasselbe entscheidet und sich merkt, welche Marke er gefragt wurde."""

    def __init__(self, entscheidung: Entscheidung) -> None:
        self.entscheidung = entscheidung
        self.organisationen: list[str | None] = []

    def entscheiden(self, wert, bereich, *, alt_erlaubt, wert_ist_alt=False, organisation=None) -> Entscheidung:
        self.organisationen.append(organisation)
        return self.entscheidung


def mit_marke(wert: str, marke: str) -> Request:
    """Eine Anfrage mit `Bearer <wert>` und der Marke im Kopf X-VibeMind-Organisation."""
    koepfe = [(b"authorization", f"Bearer {wert}".encode("latin-1")),
              (KOPF_ORGANISATION.lower().encode("latin-1"), marke.encode("latin-1"))]
    return Request({"type": "http", "method": "GET", "path": "/v1/ich", "headers": koepfe, "query_string": b""})


@pytest.mark.parametrize("marke, gefragt", [("markeb", "markeb"), ("beispiel", "beispiel"), ("Markeb!", "")])
def test_der_kopf_geht_als_marke_an_den_einlass(marke, gefragt):
    einlass = _Fest(Entscheidung(False, 401, "", None))
    wer = zutritt.wer_bauen(einlass, ORG, SCHLUESSEL)
    abgelehnt(wer, mit_marke(MITGLIED, marke))
    abgelehnt(wer, mit_marke(SCHLUESSEL, marke))
    abgelehnt(wer, bearer(MITGLIED))
    assert einlass.organisationen == [gefragt, gefragt, None]


@pytest.mark.parametrize("stufe", ["melden", "scharf"])
def test_erlaubte_marke_ist_die_organisation_der_anfrage(stufe):
    holen = Holen({("markeb", MITGLIED): auskunft("markeb", "member", KONTO, ueber="plattform"),
                   ("markeb", PROGRAMM): auskunft("markeb", "key", KEY, ueber="plattform")})
    wer = zutritt.wer_bauen(einlass_fuer(stufe, ORG, holen, "plattform"), ORG, SCHLUESSEL, KEY)
    assert wer(mit_marke(MITGLIED, "markeb")) == Angemeldet("markeb", Urheber("Konto 5a7c0e11", "mensch",
                                                                              f"member:{KONTO}"))
    assert wer(mit_marke(PROGRAMM, "markeb")) == Angemeldet("markeb", SALES, sales=True)


@pytest.mark.parametrize("stufe", ["aus", "melden"])
def test_eigener_schluessel_mit_anderer_marke_ist_403(stufe):
    holen = holen_mit()
    wer = zutritt.wer_bauen(einlass_fuer(stufe, ORG, holen, "plattform"), ORG, SCHLUESSEL)
    assert abgelehnt(wer, mit_marke(SCHLUESSEL, "markeb")) == 403
    assert abgelehnt(wer, mit_marke(SCHLUESSEL, "")) == 403
    assert wer(mit_marke(SCHLUESSEL, ORG)) == Angemeldet(ORG, zutritt.BETREIBER)
    assert holen.werte == []


@pytest.mark.parametrize("subjekt", ["", "robot:1", "member", "Member:abc", "key", " key:abc", "member:", "key:",
                                     "member:\x00abc", "key:ab\ud800", "mitglied:abc"])
def test_unbekanntes_subjekt_ist_503(subjekt):
    """Zu, nie offen: was der Einlass erlaubt, aber nicht zu einem Urheber passt, kommt nicht hinein."""
    erlaubt = Entscheidung(True, 200, "zugang", Auskunft("erlaubt", subjekt))
    assert abgelehnt(zutritt.wer_bauen(_Fest(erlaubt), ORG, None), bearer(MITGLIED)) == 503


def test_kennung_mit_nul_aus_der_auskunft_ist_503():
    holen = Holen({MITGLIED: auskunft(ORG, "member", "\x00" + KONTO)})
    assert abgelehnt(zutritt.wer_bauen(einlass_fuer("scharf", ORG, holen), ORG, None), bearer(MITGLIED)) == 503


@pytest.mark.parametrize("entscheidung", [
    Entscheidung(True, 200, "zugang", None),
    Entscheidung(True, 200, "alt", None),       # "alt" gibt es nur fuer den eigenen Schluessel
    Entscheidung(True, 200, "", Auskunft("erlaubt", f"member:{KONTO}")),
])
def test_unerwartete_entscheidung_ist_503(entscheidung):
    assert abgelehnt(zutritt.wer_bauen(_Fest(entscheidung), ORG, SCHLUESSEL), bearer(MITGLIED)) == 503


@pytest.mark.parametrize("status", [401, 403, 503])
def test_abgelehnt_traegt_den_status_des_einlass(status):
    nein = Entscheidung(False, status, "", Auskunft("kein_wert"))
    assert abgelehnt(zutritt.wer_bauen(_Fest(nein), ORG, None), bearer(MITGLIED)) == status


def test_kurze_kennung_steht_ganz_im_namen():
    wer = zutritt.wer_bauen(einlass_fuer("scharf", ORG, Holen({MITGLIED: auskunft(ORG, "member", "ab12")})), ORG, None)
    assert wer(bearer(MITGLIED)).urheber == Urheber("Konto ab12", "mensch", "member:ab12")


@pytest.mark.parametrize("stufe, status", [("scharf", 503), ("melden", 401)])
def test_haengende_auskunft_haelt_nicht_laenger_als_die_zeitgrenze(stufe, status):
    """Antwortet der Zugangsdienst nicht, wartet der Zutritt hoechstens die Zeitgrenze des Einlass
    (`zeitgrenze_s`) und endet geschlossen: auf `scharf` 503, auf `melden` ohne Dienst-Schluessel 401."""
    frei = threading.Event()

    def haengt(adresse: str, organisation: str, wert: str) -> tuple[int, bytes]:
        frei.wait(10)
        return auskunft(ORG)

    einlass = Einlass(Einstellungen("abrechnung", stufe, ZUGANG_ADRESSE, ORG), holen=haengt, zeitgrenze_s=0.2)
    wer = zutritt.wer_bauen(einlass, ORG, SCHLUESSEL)
    try:
        start = time.monotonic()
        assert abgelehnt(wer, bearer(MITGLIED)) == status
        dauer = time.monotonic() - start
    finally:
        frei.set()                      # der Arbeiter-Thread des Einlass endet
    assert 0.15 <= dauer < 2.0, dauer


# --- Sales: ein eigener Programm-Schluessel (Teil D, Entscheidung 1) --------------------------

SALES = Urheber("Sales", "agent", f"key:{KEY}")


@pytest.mark.parametrize("stufe", ["melden", "scharf"])
def test_sales_schluessel_ist_sales(stufe):
    wer = zutritt.wer_bauen(einlass_fuer(stufe, ORG, holen_mit()), ORG, None, KEY)
    assert wer(bearer(PROGRAMM)) == Angemeldet(ORG, SALES, sales=True)
    assert zutritt.SALES_NAME == "Sales"


def test_anderer_schluessel_bleibt_agent():
    wer = zutritt.wer_bauen(einlass_fuer("scharf", ORG, holen_mit()), ORG, None, "anderer")
    ich = wer(bearer(PROGRAMM))
    assert ich == Angemeldet(ORG, Urheber("Schlüssel 9f8e7d6c", "agent", f"key:{KEY}"))
    assert ich.sales is False


def test_mitglied_ist_nie_sales():
    """Dieselbe Kennung als Mitglied (`member:`) ist ein Mensch, nie Sales."""
    wer = zutritt.wer_bauen(einlass_fuer("scharf", ORG, Holen({MITGLIED: auskunft(ORG, "member", KEY)})), ORG,
                            None, KEY)
    ich = wer(bearer(MITGLIED))
    assert ich == Angemeldet(ORG, Urheber("Konto 9f8e7d6c", "mensch", f"member:{KEY}"))
    assert ich.sales is False


@pytest.mark.parametrize("stufe", ["aus", "melden"])
def test_dienst_schluessel_ist_nie_sales(stufe):
    holen = holen_mit()
    wer = zutritt.wer_bauen(einlass_fuer(stufe, ORG, holen), ORG, SCHLUESSEL, KEY)
    ich = wer(bearer(SCHLUESSEL))
    assert ich == Angemeldet(ORG, zutritt.BETREIBER)
    assert ich.sales is False
    assert holen.werte == []


@pytest.mark.parametrize("kennung", [None, ""])
def test_ohne_sales_kennung_kein_sales(kennung):
    wer = zutritt.wer_bauen(einlass_fuer("scharf", ORG, holen_mit()), ORG, None, kennung)
    ich = wer(bearer(PROGRAMM))
    assert ich == Angemeldet(ORG, Urheber("Schlüssel 9f8e7d6c", "agent", f"key:{KEY}"))
    assert ich.sales is False
    assert zutritt.wer_bauen(einlass_fuer("scharf", ORG, holen_mit()), ORG, None)(bearer(PROGRAMM)).sales is False


def test_sales_braucht_die_ganze_kennung():
    """Nur genau `key:<kennung>` ist Sales: kein Anfang, kein Ende, keine andere Schreibung."""
    for kennung in (KEY[:8], KEY + "0", KEY.upper(), f"key:{KEY}"):
        wer = zutritt.wer_bauen(einlass_fuer("scharf", ORG, holen_mit()), ORG, None, kennung)
        assert wer(bearer(PROGRAMM)).sales is False, kennung


def test_sales_schluessel_auf_aus_ist_401():
    """Auf `aus` gilt nur der Dienst-Schluessel; Sales kommt nicht hinein und geht nicht an die Auskunft."""
    holen = holen_mit()
    wer = zutritt.wer_bauen(einlass_fuer("aus", ORG, holen), ORG, SCHLUESSEL, KEY)
    assert abgelehnt(wer, bearer(PROGRAMM)) == 401
    assert holen.werte == []
