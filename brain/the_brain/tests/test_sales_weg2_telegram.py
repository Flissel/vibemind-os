"""Weg 2 fuer Sales: der Telegram-Chat des Betreibers, mit Schluessel, nur fuer die vier Lesearten.

Nur erfundene Werte: kein echter Schluessel, kein echter Chat. Nichts hier ruft OpenFang oder
schickt eine Nachricht; der Ausfuehrer ist ein Stellvertreter, der nur zaehlt.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "brain" / "the_brain"))

from core import capability_targets as ct  # noqa: E402
from core.desktop_freigabe import desktop_herkunft  # noqa: E402
from core.herkunft import (ABLEHNUNG, CHAT_VARIABLE, EINGABE_TELEGRAM, NUR_LESEND,  # noqa: E402
                           telegram_eingang, tor_mcp)
from core.ideen_abkuerzung import arg_vorlage  # noqa: E402
from core.openfang_runtime_authority import RuntimeInvocationContext  # noqa: E402
from core.plan_executor import PlanExecutor  # noqa: E402
from core.plan_schema import HopSpec  # noqa: E402

SCHLUESSEL = "erfundener-schluessel-nur-fuer-tests-0123456789"
CHAT = "100200300"
UMGEBUNG = {
    "BRAIN_EINGANG_TELEGRAM_BETREIBER_SHA256": hashlib.sha256(SCHLUESSEL.encode()).hexdigest(),
    CHAT_VARIABLE: CHAT,
}
SALES_ARTEN = ("kontakt_finden", "termine_heute", "freigaben_zaehlen", "post_offen")
TELEGRAM = ("telegram-betreiber",)


# --- Eingang ---------------------------------------------------------------------------------

def test_eingang_mit_schluessel_und_chat_des_betreibers():
    assert telegram_eingang("telegram-betreiber", SCHLUESSEL, CHAT, UMGEBUNG) == EINGABE_TELEGRAM


@pytest.mark.parametrize("eingang,schluessel,chat", [
    ("telegram-betreiber", SCHLUESSEL, "999888777"),        # fremder Chat
    ("telegram-betreiber", SCHLUESSEL, None),               # Chat fehlt
    ("telegram-betreiber", SCHLUESSEL, ""),
    ("telegram-betreiber", "falscher-schluessel", CHAT),    # falscher Schluessel
    ("telegram-betreiber", None, CHAT),                     # Schluessel fehlt
    ("telegram-betreiber", "", CHAT),
    ("app", SCHLUESSEL, CHAT),                              # anderer Eingang
    (None, SCHLUESSEL, CHAT),
    ("TELEGRAM-BETREIBER", SCHLUESSEL, CHAT),
])
def test_eingang_abgelehnt(eingang, schluessel, chat):
    assert telegram_eingang(eingang, schluessel, chat, UMGEBUNG) is None


@pytest.mark.parametrize("fehlt", ("BRAIN_EINGANG_TELEGRAM_BETREIBER_SHA256", CHAT_VARIABLE))
def test_eingang_ohne_umgebung_abgelehnt(fehlt):
    umgebung = {k: v for k, v in UMGEBUNG.items() if k != fehlt}
    assert telegram_eingang("telegram-betreiber", SCHLUESSEL, CHAT, umgebung) is None


def test_eingang_wirft_nie():
    assert telegram_eingang("telegram-betreiber", SCHLUESSEL, CHAT, None) is None  # type: ignore[arg-type]


# --- Tor -------------------------------------------------------------------------------------

@pytest.mark.parametrize("art", SALES_ARTEN)
def test_tor_offen_fuer_leseart_mit_eingang_im_verzeichnis(art):
    assert tor_mcp(EINGABE_TELEGRAM, "auftragsbuch", f"sales_{art}", "betreiber", TELEGRAM) is True


def test_tor_zu_ohne_eingang_im_verzeichnis():
    assert tor_mcp(EINGABE_TELEGRAM, "auftragsbuch", "sales_kontakt_finden", "betreiber") is False
    assert tor_mcp(EINGABE_TELEGRAM, "auftragsbuch", "sales_kontakt_finden", "betreiber", ("app",)) is False


@pytest.mark.parametrize("werkzeug", ("sales_entwurf_senden", "sales_freigabe_erteilen", "auftrag_anlegen"))
def test_tor_zu_fuer_schreibende_art_auch_mit_eingang(werkzeug):
    assert werkzeug not in NUR_LESEND
    assert tor_mcp(EINGABE_TELEGRAM, "auftragsbuch", werkzeug, "betreiber", TELEGRAM) is False


@pytest.mark.parametrize("eingabe", ("telegram-betreiber", "eingang:app", "eingang:telegram-betreiber ",
                                     {"art": EINGABE_TELEGRAM}))
def test_tor_nur_genau_der_eingangswert(eingabe):
    assert tor_mcp(eingabe, "auftragsbuch", "sales_kontakt_finden", "betreiber", TELEGRAM) is False


def test_desktop_bleibt_zu_fuer_telegram():
    # Desktop-Starts verlangen "getippt"; der Telegram-Eingang ist das nie.
    assert desktop_herkunft(EINGABE_TELEGRAM, {"VIBEMIND_DESKTOP_RUECKFRAGE": "1"}) is None
    assert desktop_herkunft(EINGABE_TELEGRAM, {}) != "getippt"


# --- Verzeichnis -----------------------------------------------------------------------------

@pytest.mark.parametrize("art", SALES_ARTEN)
def test_verzeichnis_gibt_telegram_fuer_lesearten_frei(art):
    a = ct.find_registered_mcp_authority("brain-sales", "auftragsbuch", f"sales_{art}")
    assert a is not None and a.allowed_entries == TELEGRAM


@pytest.mark.parametrize("werkzeug", ("auftrag_lesen", "auftrag_probe"))
def test_verzeichnis_ohne_eingang_fuer_probe_und_lesen(werkzeug):
    a = ct.find_registered_mcp_authority("brain-sales", "auftragsbuch", werkzeug)
    assert a is not None and a.allowed_entries == ()


def _laden(werkzeug: str, **spec_extra):
    space = {"agent": "brain-sales", "mcp_servers": ["auftragsbuch"],
             "mcp_tools": {"auftragsbuch": [werkzeug]}}
    spec = {"tool": werkzeug, "required_provenance": ["approval_ref", "cost_ref"],
            "execution": {"kind": "mcp", "server": "auftragsbuch"}, **spec_extra}
    return ct._mcp_authority("sales.probe", "sales", space, spec)


@pytest.mark.parametrize("werkzeug,extra", [
    ("sales_entwurf_senden", {"required_origin": "betreiber", "allowed_entries": ["telegram-betreiber"]}),
    ("sales_kontakt_finden", {"required_origin": "betreiber", "allowed_entries": ["app"]}),
    ("sales_kontakt_finden", {"required_origin": "betreiber", "allowed_entries": ["jeder"]}),
    ("sales_kontakt_finden", {"required_origin": "betreiber", "allowed_entries": "telegram-betreiber"}),
    ("sales_kontakt_finden", {"required_origin": "betreiber", "allowed_entries": []}),
    ("sales_kontakt_finden", {"allowed_entries": ["telegram-betreiber"]}),
])
def test_verzeichnis_falscher_eingang_scheitert_geschlossen(werkzeug, extra):
    with pytest.raises(RuntimeError, match="invalid allowed_entries"):
        _laden(werkzeug, **extra)


# --- Hop im Planausfuehrer und zweite Pruefung -----------------------------------------------

class _Ausfuehrer:
    def __init__(self) -> None:
        self.aufrufe = 0
        self.extra = None

    def call_with_arg(self, arg, arg_kwarg=None, extra_params=None):
        self.aufrufe += 1
        self.extra = extra_params
        return {"ok": True, "result": {"auftrag_id": "x", "an": "sales", "stand": "offen"}}


@pytest.fixture
def ausfuehrer(monkeypatch):
    monkeypatch.setattr("core.plan_executor.PlanExecutor._capture_kg_hits", lambda *a: [])
    a = _Ausfuehrer()
    monkeypatch.setattr("core.capability_targets.build_executor", lambda _ziel: a)
    return a


def _hop(capability: str) -> HopSpec:
    return HopSpec(step_id="s1", description=capability, capability=capability,
                   arg_template=arg_vorlage({"eingabe": {"suche": "Muster"}}))


def _ctx(**extra):
    return {"plan_id": "sales_w2", "plan_revision": 1, "trace_id": "t2", **extra}


@pytest.mark.parametrize("art", SALES_ARTEN)
def test_hop_aus_telegram_laeuft_und_traegt_herkunft_weiter(ausfuehrer, art):
    r = PlanExecutor()._exec_hop(_hop(f"sales.{art}"), {}, plan_ctx=_ctx(eingabe_herkunft=EINGABE_TELEGRAM))
    assert r.error != ABLEHNUNG and ausfuehrer.aufrufe == 1
    assert ausfuehrer.extra["_runtime_authority"].eingabe_herkunft == EINGABE_TELEGRAM


def test_hop_mit_rohem_eingangsnamen_scheitert(ausfuehrer):
    r = PlanExecutor()._exec_hop(_hop("sales.kontakt_finden"), {},
                                 plan_ctx=_ctx(eingabe_herkunft="telegram-betreiber"))
    assert r.ok is False and r.error == ABLEHNUNG and ausfuehrer.aufrufe == 0


def _kontext(eingabe_herkunft=None) -> RuntimeInvocationContext:
    return RuntimeInvocationContext(correlation_id="t", plan_id="p", plan_revision=1, step_id="s1",
                                    space_id="sales", agent_name="brain-sales", invocation_id="i",
                                    eingabe_herkunft=eingabe_herkunft)


def test_mcp_ausfuehrer_laesst_telegram_bis_zur_freigabe(monkeypatch):
    class _Halt(Exception):
        pass

    def _freigabe(*a, **k):
        raise _Halt()

    monkeypatch.setattr(ct.RuntimeAuthorityClient, "from_environment", classmethod(_freigabe))
    exe = ct.McpExecutor("mcp:brain-sales:auftragsbuch:sales_post_offen")
    with pytest.raises(_Halt):
        exe._call({"eingabe": {}, "_runtime_authority": _kontext(EINGABE_TELEGRAM)})


def test_mcp_ausfuehrer_lehnt_rohen_namen_ab_vor_openfang(monkeypatch):
    def _nie(*a, **k):
        raise AssertionError("OpenFang darf nicht gefragt werden")

    monkeypatch.setattr(ct.RuntimeAuthorityClient, "from_environment", classmethod(_nie))
    exe = ct.McpExecutor("mcp:brain-sales:auftragsbuch:sales_post_offen")
    with pytest.raises(PermissionError, match=ABLEHNUNG):
        exe._call({"eingabe": {}, "_runtime_authority": _kontext("telegram-betreiber")})
