"""Gemeinsame Vorgaben der Tests der Arbeiter: kein Test raeumt je einen echten Ordner auf.

Das stuendliche Aufraeumen des Werkbank-Arbeiters (_personen_aufraeumen) sieht vier Orte:

- die Spiegel des Renderers unter ``werkbank_arbeiter.SPIEGEL_WURZEL`` (ohne Vorgabe: ``video_rendern.WERKBANK``, der
  Projektordner). Hier zeigt es fuer jeden Test auf einen leeren Testordner. ``video_rendern.WERKBANK`` selbst bleibt
  unberuehrt (kurzform_nachweis vergleicht seine Konstante damit);
- die Ordner der Szenen und die Ordner zum Zusammenfuegen unter der Wurzel der Arbeitsordner
  (``werkbank_arbeiter.arbeitsordner``, ohne eingespritztes ``ordner``), die bei jedem Aufruf aus ``LOCALAPPDATA``
  gelesen wird, ebenso ``werkbank_ablage.wurzel`` (behaltener Ton, Ordner des Auftrags, Vermerk der Personen);
- den Zwischenspeicher der Figuren (``video_figuren.ablage``), bei jedem Aufruf aus ``WERKBANK_FIGUREN_ABLAGE``.

Beide Umgebungsvariablen zeigen hier fuer jeden Test auf eigene leere Testordner. Ein Test, der sie selbst setzt,
ueberschreibt das wie bisher."""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _spiegel_wurzel_im_testordner(monkeypatch, tmp_path_factory):
    from spaces.marketing.workers import werkbank_arbeiter
    monkeypatch.setattr(werkbank_arbeiter, "SPIEGEL_WURZEL", tmp_path_factory.mktemp("spiegel_wurzel"))


@pytest.fixture(autouse=True)
def _arbeitswurzel_im_testordner(monkeypatch, tmp_path_factory):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path_factory.mktemp("lokal")))
    monkeypatch.setenv("WERKBANK_FIGUREN_ABLAGE", str(tmp_path_factory.mktemp("figuren_ablage")))
