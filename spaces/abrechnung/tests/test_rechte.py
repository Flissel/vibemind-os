"""Tests fuer rechte.py. Von der Repo-Wurzel: python -m pytest spaces/abrechnung/tests -q."""
from __future__ import annotations

from typing import get_args

import pytest

from spaces.abrechnung.rechte import HANDLUNGEN, Handlung, darf


def test_mensch_darf_alles():
    assert all(darf("mensch", h) for h in HANDLUNGEN)


def test_agent_darf_genau_zwei():
    assert [h for h in HANDLUNGEN if darf("agent", h)] == ["lesen", "angebot_entwerfen"]


def test_unbekanntes_ist_verboten():
    assert not darf("mensch", "rechnung_stornieren")
    assert not darf("roboter", "lesen")


@pytest.mark.parametrize("art,handlung", [
    ("agent", "Lesen"), ("Mensch", "lesen"), ("", "lesen"), ("agent", ""),
    (None, "lesen"), ("mensch", None), (["mensch"], "lesen"), ("mensch", ["lesen"]),
])
def test_fremde_werte_sind_verboten(art, handlung):
    assert darf(art, handlung) is False


def test_handlungen_folgen_dem_literal():
    assert HANDLUNGEN == get_args(Handlung)
    assert HANDLUNGEN == (
        "lesen", "angebot_entwerfen", "preis_abweichen", "preisliste_aendern", "kunde_pflegen",
        "angebot_senden", "angebot_entscheiden", "angebot_verwerfen",
    )
