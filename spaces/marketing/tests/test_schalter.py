"""Gegen-Schalter Marketing -> Sales (sales-claw Spec 2026-09-25-marketing-
schalter-design.md §3.3). Die Pruefung laeuft in node gegen die echte
Datei, die der Browser laedt — kein Nachbau in Python."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parent.parent / "mockup" / "schalter.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node fehlt")


DOMAIN = "example-tailnet.ts.net"   # Test-Fixture, kein echtes Tailnet


def _node(ausdruck: str, domain: str | None = DOMAIN):
    setze = f"globalThis.VIBEMIND_TAILNET_DOMAIN = {json.dumps(domain)};" if domain else ""
    skript = (f"{setze}const s = require({json.dumps(str(JS))});"
              f"process.stdout.write(JSON.stringify({ausdruck}));")
    r = subprocess.run([NODE, "-e", skript], capture_output=True,
                       text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.mark.parametrize("gut", [
    "https://vm-host-1.example-tailnet.ts.net",
    "https://vm-host-1.example-tailnet.ts.net:8445/kontakte",
])
def test_tailnet_https_wird_angenommen(gut):
    assert _node(f"s.rueckwegPruefen({json.dumps(gut)})") == gut


@pytest.mark.parametrize("schlecht", [
    "", "http://x.example-tailnet.ts.net", "javascript:alert(1)",
    "https://x.ts.net.boese.de", "https://boese.de/?x.ts.net",
    "https://boese.de#.ts.net", "https://ts.net", "https://boese.de",
    "//x.ts.net", "nicht mal eine adresse",
    # fremdes Tailnet (z. B. oeffentlicher Tailscale-Funnel) — nur das eigene gilt
    "https://x.other-tailnet.ts.net", "https://other-tailnet.ts.net",
    # die eigene nackte Tailnet-Domain ist kein Rechner im Tailnet
    "https://example-tailnet.ts.net",
    "https://x.example-tailnet.ts.net.boese.ts.net",
])
def test_alles_andere_wird_abgewiesen(schlecht):
    assert _node(f"s.rueckwegPruefen({json.dumps(schlecht)})") == ""


def test_ohne_konfigurierte_domain_wird_alles_abgewiesen():
    assert _node(f"s.rueckwegPruefen({json.dumps('https://vm.' + DOMAIN)})", domain=None) == ""


def test_parameter_schlaegt_gemerkten_wert_und_wird_gemerkt():
    ausdruck = """(() => { const m = {};
      const sp = {getItem: k => m[k] ?? null, setItem: (k, v) => { m[k] = v; }};
      sp.setItem('sales_rueckweg', 'https://alt.example-tailnet.ts.net');
      const r = s.rueckwegBestimmen('?zurueck=' +
        encodeURIComponent('https://neu.example-tailnet.ts.net'), sp);
      return [r, m.sales_rueckweg]; })()"""
    assert _node(ausdruck) == ["https://neu.example-tailnet.ts.net"] * 2


def test_ohne_parameter_gilt_der_gemerkte():
    ausdruck = """s.rueckwegBestimmen('', {getItem: () =>
      'https://alt.example-tailnet.ts.net', setItem: () => {}})"""
    assert _node(ausdruck) == "https://alt.example-tailnet.ts.net"


def test_gemerkter_boeser_wert_zaehlt_nicht():
    ausdruck = """s.rueckwegBestimmen('', {getItem: () =>
      'https://boese.de', setItem: () => {}})"""
    assert _node(ausdruck) == ""


def test_werfender_speicher_bricht_nichts():
    ausdruck = """s.rueckwegBestimmen('?zurueck=' +
      encodeURIComponent('https://neu.example-tailnet.ts.net'),
      {getItem: () => { throw new Error('privat'); },
       setItem: () => { throw new Error('privat'); }})"""
    assert _node(ausdruck) == "https://neu.example-tailnet.ts.net"


def test_seite_bindet_schalter_ein():
    html = (JS.parent / "index.html").read_text(encoding="utf-8")
    assert '<script src="schalter.js"></script>' in html
    assert 'id="schalter-sales"' in html
