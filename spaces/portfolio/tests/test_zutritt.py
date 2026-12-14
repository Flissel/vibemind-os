"""Tests fuer zutritt.py: wer anfragt, entscheidet der Einlass des Zugangsdienstes.

Der Einlass fragt hier nie das Netz, sondern eine eigene `holen`-Funktion (hilfen.Holen). Die Kennungen der
Mitglieder kommen aus `firma` (`member:<vorname klein>`)."""
from __future__ import annotations

import pytest
from starlette.requests import Request

from spaces.portfolio import zutritt
from spaces.portfolio.dienst import KEIN_ZUGANG, NICHT_PRUEFBAR, Abgelehnt, Angemeldet, NichtAngemeldet
from spaces.portfolio.modell import ZUGANG_KENNUNG_MAX
from spaces.portfolio.tests.hilfen import ORG, T, Holen, auskunft, einlass_fuer, firma, kennung
from spaces.zugang.einlass import KOPF_ORGANISATION, Auskunft, Entscheidung

MITGLIED = "mitglied-wert"
NEU = "neu-wert"
PROGRAMM = "vmk_programm-wert"


def anfrage(kopf: str | None) -> Request:
    """Eine Anfrage an /v1/ich; `kopf` steht, wenn gesetzt, wortgleich in `Authorization`."""
    koepfe = [] if kopf is None else [(b"authorization", kopf.encode("latin-1"))]
    return Request({"type": "http", "method": "GET", "path": "/v1/ich", "headers": koepfe, "query_string": b""})


def bearer(wert: str) -> Request:
    return anfrage(f"Bearer {wert}")


def holen_mit(**antworten: tuple[int, bytes]) -> Holen:
    return Holen({MITGLIED: auskunft(kennung="ida"), NEU: auskunft(kennung="neu"),
                  PROGRAMM: auskunft(art="key", kennung="9f8e7d6c"), **antworten})


def abgelehnt(wer, request: Request) -> Abgelehnt:
    with pytest.raises(Abgelehnt) as info:
        wer(request)
    return info.value


@pytest.fixture
def s():
    return firma()


def test_namen():
    assert (zutritt.BEREICH, zutritt.DIENST) == ("portfolio", "portfolio")


# --- angemeldet ------------------------------------------------------------------------------
def test_mitglied_mit_bereich(s):
    wer = zutritt.wer_bauen(einlass_fuer(holen_mit()), ORG, s)
    ida = s.mitglied(ORG, kennung(s, "Ida"))
    assert wer(bearer(MITGLIED)) == Angemeldet(ORG, ida, "member:ida")


def test_unbekannte_kennung_ist_angemeldet_ohne_mitglied(s):
    """Wer zum ersten Mal kommt, ist angemeldet, aber (noch) kein Mitglied; der Dienst antwortet dann 403."""
    wer = zutritt.wer_bauen(einlass_fuer(holen_mit()), ORG, s)
    assert wer(bearer(NEU)) == Angemeldet(ORG, None, "member:neu")


def test_stufe_kommt_bei_jeder_anfrage_frisch_aus_dem_speicher(s):
    """Der Einlass merkt sich die Anmeldung 60 Sekunden, aber keine Stufe: die liest der Zutritt jedes Mal."""
    holen = holen_mit()
    wer = zutritt.wer_bauen(einlass_fuer(holen), ORG, s)
    ilja = kennung(s, "Ilja")
    holen.antworten["ilja-wert"] = auskunft(kennung="ilja")
    assert wer(bearer("ilja-wert")).mitglied.stufe == "mitarbeit"
    s.einordnung_aendern(ORG, ilja, kennung(s, "Marketing"), "leitung", kennung(s, "Gesa"), T)
    danach = wer(bearer("ilja-wert")).mitglied
    assert (danach.stufe, danach.abteilung_id) == ("leitung", kennung(s, "Marketing"))
    assert holen.werte == ["ilja-wert"], "die zweite Anfrage kam aus dem Gedaechtnis des Einlass"


def test_angemeldet_in_der_organisation_des_dienstes(s):
    wer = zutritt.wer_bauen(einlass_fuer(holen_mit()), ORG, s)
    assert wer(bearer(MITGLIED)).org == ORG


class _Spion:
    """Ein Einlass, der festhaelt, wie er gefragt wird, und immer dasselbe entscheidet."""

    def __init__(self, entscheidung: Entscheidung) -> None:
        self.entscheidung = entscheidung
        self.aufrufe: list[tuple] = []

    def entscheiden(self, wert, bereich, *, alt_erlaubt, wert_ist_alt=False, organisation=None) -> Entscheidung:
        self.aufrufe.append((wert, bereich, alt_erlaubt, wert_ist_alt, organisation))
        return self.entscheidung


def test_fragt_immer_mit_bereich_portfolio_und_ohne_alten_weg(s):
    spion = _Spion(Entscheidung(True, 200, "zugang", Auskunft("erlaubt", "member:ida")))
    wer = zutritt.wer_bauen(spion, ORG, s)
    for kopf in (f"Bearer {MITGLIED}", None, "Basic abc", f"  bearer   {MITGLIED} "):
        wer(anfrage(kopf))
    assert spion.aufrufe == [(MITGLIED, "portfolio", False, False, None), (None, "portfolio", False, False, None),
                             (None, "portfolio", False, False, None), (MITGLIED, "portfolio", False, False, None)]


# --- Marke aus dem Kopf X-VibeMind-Organisation ----------------------------------------------
MARKE = "markeb"
UEBER = "plattform"


def mit_marke(wert: str, marke: str) -> Request:
    """Eine Anfrage mit `Bearer <wert>` und der Marke im Kopf X-VibeMind-Organisation."""
    koepfe = [(b"authorization", f"Bearer {wert}".encode("latin-1")),
              (KOPF_ORGANISATION.lower().encode("latin-1"), marke.encode("latin-1"))]
    return Request({"type": "http", "method": "GET", "path": "/v1/ich", "headers": koepfe, "query_string": b""})


@pytest.mark.parametrize("marke, gefragt", [(MARKE, MARKE), (ORG, ORG), ("Markeb!", "")])
def test_der_kopf_geht_als_marke_an_den_einlass(s, marke, gefragt):
    spion = _Spion(Entscheidung(False, 401, "", None))
    wer = zutritt.wer_bauen(spion, ORG, s)
    abgelehnt(wer, mit_marke(MITGLIED, marke))
    abgelehnt(wer, bearer(MITGLIED))
    assert [a[-1] for a in spion.aufrufe] == [gefragt, None]


@pytest.mark.parametrize("stufe", ["melden", "scharf"])
def test_erlaubte_marke_ist_die_organisation_der_anfrage(s, stufe):
    """Das Mitglied wird in der Marke der Anfrage gesucht, nie in der eingestellten Organisation."""
    firma(s, MARKE)
    holen = Holen({(MARKE, MITGLIED): auskunft(MARKE, kennung="ida", ueber=UEBER),
                   (MARKE, NEU): auskunft(MARKE, kennung="neu", ueber=UEBER)})
    wer = zutritt.wer_bauen(einlass_fuer(holen, stufe, ORG, UEBER), ORG, s)
    ida = s.mitglied(MARKE, kennung(s, "Ida", MARKE))
    assert wer(mit_marke(MITGLIED, MARKE)) == Angemeldet(MARKE, ida, "member:ida")
    assert ida != s.mitglied(ORG, kennung(s, "Ida"))
    assert wer(mit_marke(NEU, MARKE)) == Angemeldet(MARKE, None, "member:neu")
    assert holen.rufe == [(MARKE, MITGLIED), (MARKE, NEU)]


def test_kopf_der_eingestellten_organisation_ist_wie_keiner(s):
    wer = zutritt.wer_bauen(einlass_fuer(holen_mit(), "scharf", ORG, UEBER), ORG, s)
    assert wer(mit_marke(MITGLIED, ORG)) == wer(bearer(MITGLIED))


@pytest.mark.parametrize("antwort", [
    (403, b""),                                                     # die Auskunft sagt fremd
    auskunft(ORG, kennung="ida", ueber=UEBER),                      # sie nennt die eingestellte
    auskunft(MARKE, kennung="ida"),                                 # ohne uebergeordnete Organisation
    auskunft(MARKE, kennung="ida", ueber="andere"),                 # mit einer anderen uebergeordneten
], ids=["403", "eingestellte", "ohne-ueber", "anderes-ueber"])
def test_marke_ohne_erlaubnis_ist_403(s, antwort):
    firma(s, MARKE)
    wer = zutritt.wer_bauen(einlass_fuer(Holen({(MARKE, MITGLIED): antwort}), "scharf", ORG, UEBER), ORG, s)
    nein = abgelehnt(wer, mit_marke(MITGLIED, MARKE))
    assert (nein.status, nein.text) == (403, KEIN_ZUGANG)


@pytest.mark.parametrize("marke", ["", "MarkeB", "m", "x" * 40, "markeb,firma", "1markeb"])
def test_ungueltiger_kopf_ist_403_ohne_frage(s, marke):
    holen = holen_mit()
    nein = abgelehnt(zutritt.wer_bauen(einlass_fuer(holen, "scharf", ORG, UEBER), ORG, s), mit_marke(MITGLIED, marke))
    assert (nein.status, nein.text) == (403, KEIN_ZUGANG)
    assert holen.werte == []


def test_durchgelassen_aber_marke_passt_nicht_ist_403(s):
    """Laesst der Einlass durch, nennt seine Auskunft aber eine andere Marke als der Kopf: 403, nie die
    eingestellte Organisation, und das Mitglied wird gar nicht erst gesucht."""
    spion = _Spion(Entscheidung(True, 200, "zugang", Auskunft("erlaubt", "member:ida", organisation="andere")))
    nein = abgelehnt(zutritt.wer_bauen(spion, ORG, s), mit_marke(MITGLIED, MARKE))
    assert (nein.status, nein.text) == (403, KEIN_ZUGANG)


# --- abgelehnt -------------------------------------------------------------------------------
def test_programm_schluessel_ist_403_mit_eigenem_satz(s):
    nein = abgelehnt(zutritt.wer_bauen(einlass_fuer(holen_mit()), ORG, s), bearer(PROGRAMM))
    assert (nein.status, nein.text) == (403, "Programm-Schlüssel haben im Portfolio noch keinen Zugang.")
    assert zutritt.SCHLUESSEL_OHNE_ZUGANG == nein.text


@pytest.mark.parametrize("kopf", [None, "", "Bearer", "Bearer ", "Basic abc", "Bearer a b", "Token " + MITGLIED])
def test_ohne_wert_401(s, kopf):
    holen = holen_mit()
    nein = abgelehnt(zutritt.wer_bauen(einlass_fuer(holen), ORG, s), anfrage(kopf))
    assert nein.status == 401 and isinstance(nein, Abgelehnt)
    assert holen.werte == []


def test_nicht_angemeldet_ist_die_401_form_von_abgelehnt():
    assert issubclass(NichtAngemeldet, Abgelehnt)
    assert NichtAngemeldet().status == 401
    assert [Abgelehnt(st).status for st in (401, 403, 503)] == [401, 403, 503]
    assert [Abgelehnt(st).status for st in (200, 500, 0)] == [503, 503, 503]       # Unbekanntes bleibt zu
    assert (Abgelehnt(403).text, Abgelehnt(503).text) == (KEIN_ZUGANG, NICHT_PRUEFBAR)
    assert (KEIN_ZUGANG, NICHT_PRUEFBAR) == ("Kein Zugang zum Portfolio.", "Anmeldung gerade nicht prüfbar.")


@pytest.mark.parametrize("antwort", [
    auskunft(kennung="ida", bereiche=("marketing",)),     # Bereich fehlt
    auskunft(kennung="ida", bereiche=()),                 # gar kein Bereich
    (403, b""),                                           # fremde Organisation
    auskunft(kennung="ida", gesperrt=True),               # gesperrt
])
def test_kein_zugang_ist_403(s, antwort):
    nein = abgelehnt(zutritt.wer_bauen(einlass_fuer(Holen({MITGLIED: antwort})), ORG, s), bearer(MITGLIED))
    assert (nein.status, nein.text) == (403, KEIN_ZUGANG)


def test_unbekannter_wert_ist_401(s):
    nein = abgelehnt(zutritt.wer_bauen(einlass_fuer(Holen({MITGLIED: (401, b"")})), ORG, s), bearer(MITGLIED))
    assert nein.status == 401


def test_zugangsdienst_antwortet_nicht_ist_503(s):
    nein = abgelehnt(zutritt.wer_bauen(einlass_fuer(Holen()), ORG, s), bearer(MITGLIED))
    assert (nein.status, nein.text) == (503, NICHT_PRUEFBAR)


@pytest.mark.parametrize("stufe", ["aus", "melden"])
def test_auf_anderer_stufe_kommt_niemand_ohne_auskunft_hinein(s, stufe):
    """Der Dienst startet nur auf `scharf`; liefe er doch anders, gibt es keinen alten Weg hinein."""
    wer = zutritt.wer_bauen(einlass_fuer(Holen({MITGLIED: auskunft(kennung="ida", bereiche=())}), stufe), ORG, s)
    assert abgelehnt(wer, bearer(MITGLIED)).status == 401


@pytest.mark.parametrize("subjekt", ["", "robot:1", "member", "Member:ida", "key", " key:abc", "member:", "key:",
                                     "member:\x00ida", "member:ida\ud800", "key:ab\ud800", "mitglied:ida",
                                     "member:i da", "member:ida\n", "member:" + "a" * ZUGANG_KENNUNG_MAX])
def test_unbekanntes_subjekt_ist_503(s, subjekt):
    """Zu, nie offen: was der Einlass erlaubt, aber nicht zu einer Kennung passt, kommt nicht hinein."""
    erlaubt = Entscheidung(True, 200, "zugang", Auskunft("erlaubt", subjekt))
    assert abgelehnt(zutritt.wer_bauen(_Spion(erlaubt), ORG, s), bearer(MITGLIED)).status == 503


def test_laengste_kennung_geht_noch(s):
    subjekt = "member:" + "a" * (ZUGANG_KENNUNG_MAX - len("member:"))
    erlaubt = Entscheidung(True, 200, "zugang", Auskunft("erlaubt", subjekt))
    assert zutritt.wer_bauen(_Spion(erlaubt), ORG, s)(bearer(MITGLIED)) == Angemeldet(ORG, None, subjekt)


def test_kennung_mit_nul_aus_der_auskunft_ist_503(s):
    holen = Holen({MITGLIED: auskunft(kennung="\x00ida")})
    assert abgelehnt(zutritt.wer_bauen(einlass_fuer(holen), ORG, s), bearer(MITGLIED)).status == 503


@pytest.mark.parametrize("entscheidung", [
    Entscheidung(True, 200, "zugang", None),
    Entscheidung(True, 200, "alt", Auskunft("erlaubt", "member:ida")),     # einen alten Weg gibt es nicht
    Entscheidung(True, 200, "", Auskunft("erlaubt", "member:ida")),
])
def test_unerwartete_entscheidung_ist_503(s, entscheidung):
    assert abgelehnt(zutritt.wer_bauen(_Spion(entscheidung), ORG, s), bearer(MITGLIED)).status == 503


@pytest.mark.parametrize("status", [401, 403, 503, 500])
def test_abgelehnt_traegt_den_status_des_einlass(s, status):
    nein = Entscheidung(False, status, "", Auskunft("kein_wert"))
    assert abgelehnt(zutritt.wer_bauen(_Spion(nein), ORG, s), bearer(MITGLIED)).status == (503 if status == 500
                                                                                           else status)
