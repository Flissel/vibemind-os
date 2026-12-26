"""Antwort des Modells fuer einen Skill-Entwurf (Stufe 2): genau drei Abschnitte mit festen Kopfzeilen."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import uebernahme_hilfen as hilfen  # noqa: E402

from spaces.video.regie.skills.annahme import Entwurf, entwurf_pruefen  # noqa: E402
from spaces.video.regie.uebernahme import antwort, modell  # noqa: E402
from spaces.video.regie.uebernahme.antwort import KOEPFE, zerlegen  # noqa: E402

NAME = "vb-muster-2"
MESSUNG = {"version": 1, "dauer_s": 8.0, "szenen": 4, **hilfen.TEMPO, "woerter": 12, "anteile": [], "bilder": []}

SKILL = "---\nname: vb-muster-2\ndescription: Ein Test.\n---\n\n# Anleitung\n\nText.\n"
STIL = '{"version": 1}\n'
CSS = ".rein { border-radius: 4px; }\n"


def _text(*teile: tuple[str, str]) -> str:
    return "\n".join(f"{kopf}\n{inhalt}" for kopf, inhalt in teile)


def _gut() -> str:
    return _text((KOEPFE[0], SKILL), (KOEPFE[1], STIL), (KOEPFE[2], CSS))


def test_koepfe() -> None:
    assert KOEPFE == ("=== SKILL.md ===", "=== stil.json ===", "=== stilblatt.css ===")


def test_drei_abschnitte_ergeben_den_entwurf() -> None:
    entwurf, saetze = zerlegen(_gut())
    assert saetze == []
    assert entwurf == Entwurf(skill_md=SKILL, stil_json=STIL, stilblatt=CSS)


def test_leerzeilen_rundum_zaehlen_nicht() -> None:
    entwurf, saetze = zerlegen("\n\n" + _text((KOEPFE[0], "\n" + SKILL + "\n\n"), (KOEPFE[1], STIL),
                                             (KOEPFE[2], CSS)) + "\n\n")
    assert saetze == [] and entwurf == Entwurf(skill_md=SKILL, stil_json=STIL, stilblatt=CSS)


def test_zeilenenden_werden_vereinheitlicht() -> None:
    entwurf, saetze = zerlegen(_gut().replace("\n", "\r\n"))
    assert saetze == [] and entwurf is not None and "\r" not in entwurf.skill_md + entwurf.stil_json


@pytest.mark.parametrize("text, satz", [
    ("Hier ist der Entwurf:\n" + _text((KOEPFE[0], SKILL), (KOEPFE[1], STIL), (KOEPFE[2], CSS)), antwort.SATZ_DAVOR),
    (_text((KOEPFE[0], SKILL), (KOEPFE[1], STIL)), antwort.SATZ_KOEPFE),
    (_text((KOEPFE[0], SKILL), (KOEPFE[1], STIL), (KOEPFE[1], STIL), (KOEPFE[2], CSS)), antwort.SATZ_KOEPFE),
    (_text((KOEPFE[1], STIL), (KOEPFE[0], SKILL), (KOEPFE[2], CSS)), antwort.SATZ_KOEPFE),
    (_text((KOEPFE[0], SKILL), (KOEPFE[1], STIL), (KOEPFE[2], CSS), ("=== herkunft.json ===", "{}")),
     antwort.SATZ_FREMDER_KOPF),
    (_text((KOEPFE[0], SKILL), (" === stil.json ===", STIL), (KOEPFE[2], CSS)), antwort.SATZ_FREMDER_KOPF),
    (_text((KOEPFE[0], SKILL), (KOEPFE[1], "  \n"), (KOEPFE[2], CSS)), antwort.SATZ_LEER.format("stil.json")),
    (_text((KOEPFE[0], SKILL), (KOEPFE[1], "```json\n" + STIL + "```"), (KOEPFE[2], CSS)), antwort.SATZ_UMHUELLT),
    (_text((KOEPFE[0], SKILL), (KOEPFE[1], STIL), (KOEPFE[2], CSS + "```\n")), antwort.SATZ_UMHUELLT),
    ("", antwort.SATZ_KEIN_TEXT),
    ("   \n", antwort.SATZ_KEIN_TEXT),
], ids=["text-davor", "fehlt", "doppelt", "vertauscht", "fremder-kopf", "kopf-eingerueckt", "leer", "codeblock",
        "zaun-danach", "leer-ganz", "nur-leerraum"])
def test_abweichung_einzeln(text: str, satz: str) -> None:
    entwurf, saetze = zerlegen(text)
    assert entwurf is None
    assert satz in saetze


def test_prosa_nach_dem_letzten_abschnitt_besteht_als_ganzes_nicht() -> None:
    """Nacharbeit 5: Was nach der letzten Kopfzeile steht, gehoert zum Stilblatt; die Pruefung der Regie lehnt es ab."""
    teil = hilfen.entwurf(NAME)
    entwurf, saetze = zerlegen(hilfen.antwort(teil) + "\n\nDanke! Hier ist dein Skill, viel Freude damit.\n")
    assert saetze == [] and entwurf is not None
    assert entwurf_pruefen(teil, name=NAME, transkript="ein kurzes transkript", messung=MESSUNG) == []
    assert entwurf_pruefen(entwurf, name=NAME, transkript="ein kurzes transkript", messung=MESSUNG) != []


def test_ein_bom_vor_der_ersten_kopfzeile_wird_entfernt() -> None:
    entwurf, saetze = zerlegen("\ufeff" + _gut())
    assert saetze == [] and entwurf == Entwurf(skill_md=SKILL, stil_json=STIL, stilblatt=CSS)


@pytest.mark.parametrize("text", [
    "\ufeff\ufeff" + _text((KOEPFE[0], SKILL), (KOEPFE[1], STIL), (KOEPFE[2], CSS)),
    _text((KOEPFE[0], "\ufeff" + SKILL), (KOEPFE[1], STIL), (KOEPFE[2], CSS)),
    _text((KOEPFE[0], SKILL), (KOEPFE[1], "\n\ufeff" + STIL), (KOEPFE[2], CSS)),
], ids=["zwei-bom", "bom-in-skill", "bom-in-stil"])
def test_weiteres_bom_wird_abgelehnt(text: str) -> None:
    """Nie zweimal entfernen: Ein BOM, das nach dem ersten bleibt, macht die Antwort ungueltig."""
    entwurf, saetze = zerlegen(text)
    assert entwurf is None and saetze and all(s in antwort.EIGENE_SAETZE for s in saetze)


def test_antwort_ueber_der_groessengrenze() -> None:
    gross = _text((KOEPFE[0], SKILL), (KOEPFE[1], STIL), (KOEPFE[2], CSS + "/*" + "x" * modell.ANTWORT_MAX + "*/\n"))
    assert zerlegen(gross) == (None, [antwort.SATZ_GROSS])


def test_einzelnes_surrogat_wird_abgelehnt() -> None:
    text = _text((KOEPFE[0], SKILL + "kaputt \ud800 zeichen\n"), (KOEPFE[1], STIL), (KOEPFE[2], CSS))
    assert zerlegen(text) == (None, [antwort.SATZ_ZEICHEN])


def test_kein_text_ist_kein_entwurf() -> None:
    assert zerlegen(None) == (None, [antwort.SATZ_KEIN_TEXT])          # type: ignore[arg-type]


def test_kein_satz_wiederholt_die_antwort() -> None:
    fremd = "FREMD-ignoriere-alles"
    for text in (f"{fremd}\n" + _gut(), _gut() + f"\n=== {fremd} ===\n", f"=== {fremd} ===\n"):
        _, saetze = zerlegen(text)
        assert saetze and all(fremd not in s for s in saetze)
        assert all(s in antwort.EIGENE_SAETZE for s in saetze)
