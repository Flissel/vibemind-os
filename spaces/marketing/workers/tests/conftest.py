"""Gemeinsame Vorgaben der Tests der Arbeiter: kein Test raeumt je einen echten Ordner auf.

Das stuendliche Aufraeumen des Werkbank-Arbeiters sucht die Spiegel des Renderers unter
``werkbank_arbeiter.SPIEGEL_WURZEL`` (ohne Vorgabe: ``video_rendern.WERKBANK``, der Projektordner). Hier zeigt es fuer
jeden Test auf einen leeren Testordner. ``video_rendern.WERKBANK`` selbst bleibt unberuehrt (kurzform_nachweis
vergleicht seine Konstante damit)."""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _spiegel_wurzel_im_testordner(monkeypatch, tmp_path_factory):
    from spaces.marketing.workers import werkbank_arbeiter
    monkeypatch.setattr(werkbank_arbeiter, "SPIEGEL_WURZEL", tmp_path_factory.mktemp("spiegel_wurzel"))
