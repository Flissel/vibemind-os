"""Einlass: jede Marke unter derselben uebergeordneten Organisation, gewaehlt ueber einen Kopf der Anfrage."""
from __future__ import annotations

import base64
import json

import pytest

from spaces.zugang import einlass
from spaces.zugang.einlass import Auskunft, Entscheidung, organisation_der_anfrage

ADRESSE = "https://zugang.example.invalid"
ORG = "vibemind"          # die eingestellte Organisation des Dienstes
UEBER = "plattform"       # die uebergeordnete Organisation


class Uhr:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def anmeldung(exp: object = 3600, zusatz: str = "a") -> str:
    rumpf = base64.urlsafe_b64encode(json.dumps({"exp": exp, "x": zusatz}).encode()).rstrip(b"=").decode()
    return f"kopf.{rumpf}.unterschrift"


def antwort(slug: str, ueber: "str | None" = None, art: str = "marke", spaces=("marketing",),
            blocked=None) -> tuple[int, bytes]:
    org: dict = {"id": "o-" + slug, "slug": slug, "art": art}
    if ueber is not None:
        org["ueber"] = ueber
    return 200, json.dumps({"organization": org, "subject": {"kind": "member", "id": "m-1", "via": "ueber"},
                            "access": {"blocked": blocked, "spaces": list(spaces)}}).encode()


class Holen:
    """Nachgestellte Auskunft, die mitschreibt, fuer welche Organisation gefragt wurde.

    `ergebnisse`: Organisation -> (status, koerper) oder Ausnahme; fehlt sie, gilt `sonst`."""

    def __init__(self, ergebnisse: "dict | None" = None, sonst=(403, b"{}")) -> None:
        self.ergebnisse = dict(ergebnisse or {})
        self.sonst = sonst
        self.rufe: list[tuple[str, str, str]] = []

    def __call__(self, adresse: str, organisation: str, wert: str):
        self.rufe.append((adresse, organisation, wert))
        e = self.ergebnisse.get(organisation, self.sonst)
        if isinstance(e, BaseException):
            raise e
        return e

    @property
    def organisationen(self) -> list[str]:
        return [o for _, o, _ in self.rufe]


def bauen(holen, ueber: str = UEBER, uhr=None, stufe: str = "scharf", **mehr) -> einlass.Einlass:
    return einlass.Einlass(einlass.Einstellungen("marketing", stufe, ADRESSE, ORG, ueber), holen=holen,
                           uhr=uhr or Uhr(), **mehr)


# --- Aus dem Brief ------------------------------------------------------------------------------

def test_ohne_organisation_wie_bisher():
    holen = Holen({ORG: antwort(ORG, art="ueber")})
    e, w = bauen(holen), anmeldung()
    a = e.fragen(w, "marketing")
    assert (a.art, a.subjekt, a.alt) == ("erlaubt", "member:m-1", False)
    assert a.organisation == ORG
    assert holen.rufe == [(ADRESSE, ORG, w)]
    entscheidung = e.entscheiden(w, "marketing", alt_erlaubt=False)
    assert (entscheidung.durch, entscheidung.status, entscheidung.ueber) == (True, 200, "zugang")
    assert len(holen.rufe) == 1, "aus dem Gedaechtnis"


def test_marke_unter_derselben_ueber():
    holen = Holen({"markeb": antwort("markeb", ueber=UEBER)})
    e, w = bauen(holen), anmeldung()
    entscheidung = e.entscheiden(w, "marketing", alt_erlaubt=False, organisation="markeb")
    assert (entscheidung.durch, entscheidung.status, entscheidung.ueber) == (True, 200, "zugang")
    assert entscheidung.auskunft is not None and entscheidung.auskunft.art == "erlaubt"
    assert entscheidung.auskunft.organisation == "markeb"
    assert holen.rufe == [(ADRESSE, "markeb", w)]


def test_marke_unter_anderer_ueber():
    holen = Holen({"markeb": antwort("markeb", ueber="fremd")})
    a = bauen(holen).fragen(anmeldung(), "marketing", organisation="markeb")
    assert (a.art, a.organisation) == ("fremd", "")
    assert holen.organisationen == ["markeb"]


def test_ohne_ueber_einstellung_keine_fremde_marke():
    holen = Holen({"markeb": antwort("markeb", ueber=UEBER)})
    e, w = bauen(holen, ueber=""), anmeldung()
    a = e.fragen(w, "marketing", organisation="markeb")
    assert (a.art, a.organisation) == ("fremd", "")
    entscheidung = e.entscheiden(w, "marketing", alt_erlaubt=False, organisation="markeb")
    assert (entscheidung.durch, entscheidung.status) == (False, 403)
    assert holen.rufe == []


@pytest.mark.parametrize("kopf", ["../x", "MarkeB", "marke-b", "a" * 32, ""])
def test_ungueltiger_kopf(kopf):
    assert einlass.organisation_aus(kopf) == ""
    holen = Holen({"markeb": antwort("markeb", ueber=UEBER)})
    e = bauen(holen)
    assert e.fragen(anmeldung(), "marketing", organisation="").art == "fremd"
    entscheidung = e.entscheiden(anmeldung(), "marketing", alt_erlaubt=False, organisation="")
    assert (entscheidung.durch, entscheidung.status) == (False, 403)
    assert holen.rufe == []


def test_gedaechtnis_je_marke():
    holen = Holen({"markeb": antwort("markeb", ueber=UEBER), "markec": (403, b"{}")})
    e, w = bauen(holen), anmeldung()
    erste = e.fragen(w, "marketing", organisation="markeb")
    zweite = e.fragen(w, "marketing", organisation="markec")
    assert (erste.art, erste.organisation) == ("erlaubt", "markeb")
    assert (zweite.art, zweite.organisation) == ("fremd", "")
    assert holen.organisationen == ["markeb", "markec"]
    wieder = e.fragen(w, "marketing", organisation="markeb")
    assert (wieder.art, wieder.organisation) == ("erlaubt", "markeb")
    assert e.fragen(w, "marketing", organisation="markec").art == "fremd"
    assert holen.organisationen == ["markeb", "markec"], "beide aus dem Gedaechtnis, getrennt"


# --- Der Kopf -----------------------------------------------------------------------------------

def test_kopf_name():
    assert einlass.KOPF_ORGANISATION == "X-VibeMind-Organisation"


@pytest.mark.parametrize("kopf, erwartet", [
    (None, None),
    ("markeb", "markeb"), ("ab", "ab"), ("a1", "a1"), ("a" * 31, "a" * 31),
    ("a", ""), ("1marke", ""), ("marke_b", ""), (" markeb", ""), ("markeb ", ""), ("markeb\n", ""),
    ("märke", ""), (7, ""), (b"markeb", ""), (["markeb"], ""),
])
def test_organisation_aus(kopf, erwartet):
    assert einlass.organisation_aus(kopf) == erwartet


@pytest.mark.parametrize("wert", ["markeb", "ab", "acme2", "a" * 31])
def test_marke_kurzname_ok(wert):
    assert einlass.marke_kurzname_ok(wert) is True


@pytest.mark.parametrize("wert", [None, "", "a", "a" * 32, "marke_b", "marke-b", "Mb", "1marke", "markeb\n",
                                  " markeb", "märke", 7, b"markeb", ["markeb"]])
def test_marke_kurzname_nicht_ok(wert):
    assert einlass.marke_kurzname_ok(wert) is False


@pytest.mark.parametrize("roh", ["../x", "MarkeB", "marke-b", "a" * 32, "a", " markeb"])
def test_ungueltige_organisation_direkt_wird_nie_gefragt(roh):
    # Ein Dienst, der den Kopf ohne organisation_aus weiterreicht, bekommt trotzdem keine Frage hinaus.
    holen = Holen(sonst=antwort("markeb", ueber=UEBER))
    assert bauen(holen).fragen(anmeldung(), "marketing", organisation=roh).art == "fremd"
    assert holen.rufe == []


# --- Die Einstellung ----------------------------------------------------------------------------

@pytest.mark.parametrize("roh, erwartet", [
    ("plattform", "plattform"), (" plattform ", "plattform"), ("acme-gruppe", "acme-gruppe"),
    ("", ""), ("  ", ""), ("Plattform", ""), ("p", ""), ("1plattform", ""), ("a" * 64, ""), ("../x", ""),
])
def test_einstellung_ueber(roh, erwartet):
    env = {"VIBEMIND_ZUGANG_UEBER": roh}
    assert einlass.einstellungen_lesen(env, "marketing").ueber == erwartet


def test_einstellung_ueber_fehlt():
    assert einlass.einstellungen_lesen({}, "marketing").ueber == ""


def test_einstellungen_mit_positionen_bleiben():
    e = einlass.Einstellungen("marketing", "scharf", ADRESSE, ORG)
    assert e.ueber == ""


# --- Welche Antwort fuer eine Marke gilt ---------------------------------------------------------

def test_uebergeordnete_selbst_nur_wenn_eingestellt():
    # Die uebergeordnete Organisation antwortet mit art "ueber" und ohne Feld "ueber": als Marke gilt sie nie.
    holen = Holen({UEBER: antwort(UEBER, art="ueber")})
    a = bauen(holen).fragen(anmeldung(), "marketing", organisation=UEBER)
    assert (a.art, a.organisation) == ("fremd", "")
    assert holen.organisationen == [UEBER]
    # Ist sie selbst die eingestellte Organisation, gilt sie wie bisher.
    holen = Holen({UEBER: antwort(UEBER, art="ueber")})
    e = einlass.Einlass(einlass.Einstellungen("marketing", "scharf", ADRESSE, UEBER, UEBER), holen=holen,
                        uhr=Uhr())
    a = e.fragen(anmeldung(), "marketing", organisation=UEBER)
    assert (a.art, a.organisation) == ("erlaubt", UEBER)


def test_eingestellte_organisation_ausdruecklich_wie_ohne():
    holen = Holen({ORG: antwort(ORG, art="ueber")})
    e, w = bauen(holen), anmeldung()
    assert e.fragen(w, "marketing", organisation=ORG).organisation == ORG
    assert e.fragen(w, "marketing").art == "erlaubt"
    assert holen.organisationen == [ORG], "derselbe Eintrag im Gedaechtnis"


@pytest.mark.parametrize("ergebnis", [
    antwort("markec", ueber=UEBER),             # Antwort fuer eine andere Marke
    antwort("markeb"),                          # ohne Feld "ueber"
    antwort("markeb", ueber=""),                # leeres "ueber"
    antwort("markeb", ueber=UEBER.upper()),
])
def test_marke_falsche_antwort_ist_fremd(ergebnis):
    holen = Holen({"markeb": ergebnis})
    a = bauen(holen).fragen(anmeldung(), "marketing", organisation="markeb")
    assert (a.art, a.organisation) == ("fremd", "")


def test_marke_unerwartete_form_bleibt_nicht_erreichbar():
    holen = Holen({"markeb": (200, b"<html>Fehler</html>")})
    a = bauen(holen, ausfall_s=0).fragen(anmeldung(), "marketing", organisation="markeb")
    assert a.art == "nicht_erreichbar"


def test_marke_bereich_und_sperre():
    holen = Holen({"markeb": antwort("markeb", ueber=UEBER, spaces=("ideas",))})
    e, w = bauen(holen), anmeldung()
    a = e.fragen(w, "marketing", organisation="markeb")
    assert (a.art, a.organisation) == ("bereich_fehlt", "")
    holen = Holen({"markeb": antwort("markeb", ueber=UEBER, blocked={"reason": "blocked"})})
    assert bauen(holen).fragen(w, "marketing", organisation="markeb").art == "gesperrt"


def test_ablehnung_hat_keine_organisation():
    holen = Holen({ORG: (401, b"{}")})
    a = bauen(holen).fragen(anmeldung(), "marketing")
    assert (a.art, a.organisation) == ("unbekannt", "")


# --- Ausfall je Marke ---------------------------------------------------------------------------

def test_ausfall_je_marke_getrennt():
    holen, uhr = Holen({"markeb": antwort("markeb", ueber=UEBER), "markec": antwort("markec", ueber=UEBER)}), Uhr()
    e, w = bauen(holen, uhr=uhr), anmeldung(exp=3600)
    assert e.fragen(w, "marketing", organisation="markeb").art == "erlaubt"
    holen.ergebnisse = {"markeb": OSError("weg"), "markec": OSError("weg")}
    uhr.t = 200
    a = e.fragen(w, "marketing", organisation="markeb")
    assert (a.art, a.alt, a.organisation) == ("erlaubt", True, "markeb")
    # Fuer markec gab es nie eine Antwort: die Antwort von markeb gilt dort nicht.
    a = e.fragen(w, "marketing", organisation="markec")
    assert (a.art, a.organisation) == ("nicht_erreichbar", "")
    uhr.t = 210
    a = e.fragen(w, "marketing", organisation="markec")
    assert (a.art, a.organisation) == ("nicht_erreichbar", "")


def test_ausfall_ohne_organisation_unberuehrt_von_marke():
    holen, uhr = Holen({ORG: antwort(ORG, art="ueber"), "markeb": antwort("markeb", ueber=UEBER)}), Uhr()
    e, w = bauen(holen, uhr=uhr), anmeldung(exp=3600)
    assert e.fragen(w, "marketing").art == "erlaubt"
    holen.ergebnisse["markeb"] = (403, b"{}")
    uhr.t = 61
    assert e.fragen(w, "marketing", organisation="markeb").art == "fremd"
    holen.ergebnisse[ORG] = OSError("weg")
    uhr.t = 200
    a = e.fragen(w, "marketing")
    assert (a.art, a.alt, a.organisation) == ("erlaubt", True, ORG)


def test_auskunft_vergleich_ohne_organisation():
    # Bestehende Dienste vergleichen die Auskunft mit Positionen; die Organisation zaehlt dabei nicht.
    assert einlass.Auskunft("erlaubt", "member:m-1") == einlass.Auskunft("erlaubt", "member:m-1", organisation="x")
    assert einlass.Auskunft("fremd").organisation == ""


# --- Fuer welche Organisation die Anfrage gilt ---------------------------------------------------

def durch_alt(auskunft: "Auskunft | None" = None) -> Entscheidung:
    return Entscheidung(True, 200, "alt", auskunft)


def durch_zugang(org: str) -> Entscheidung:
    return Entscheidung(True, 200, "zugang", Auskunft(art="erlaubt", subjekt="member:1", organisation=org))


def fremd() -> Auskunft:
    return Auskunft("fremd")


def test_ohne_kopf_gilt_die_eingestellte():
    assert organisation_der_anfrage(durch_alt(), None, "vibemind") == "vibemind"


def test_kopf_nennt_die_eingestellte():
    assert organisation_der_anfrage(durch_alt(), "vibemind", "vibemind") == "vibemind"


def test_auskunft_erlaubt_genau_diese_marke():
    assert organisation_der_anfrage(durch_zugang("markeb"), "markeb", "vibemind") == "markeb"


def test_alter_weg_reicht_fuer_fremde_marke_nicht():
    assert organisation_der_anfrage(durch_alt(auskunft=fremd()), "markeb", "vibemind") is None


def test_stufe_aus_ohne_auskunft_fremde_marke():
    assert organisation_der_anfrage(Entscheidung(True, 200, "alt", None), "markeb", "vibemind") is None


def test_auskunft_fuer_andere_marke():
    assert organisation_der_anfrage(durch_zugang("acme"), "markeb", "vibemind") is None


def test_hilfe_ungueltiger_kopf():
    assert organisation_der_anfrage(durch_alt(), "Marke B", "vibemind") is None


def test_abgelehnt_bleibt_abgelehnt():
    assert organisation_der_anfrage(Entscheidung(False, 403, "", fremd()), None, "vibemind") is None


def test_ungueltiger_kopf_ohne_eingestellte():
    # Ein ungueltiger Kopf wird nie zur Organisation, auch wenn die eingestellte leer ist.
    assert organisation_der_anfrage(durch_alt(), "", "") is None
    assert organisation_der_anfrage(durch_alt(), "Marke B", "") is None