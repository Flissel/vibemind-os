"""Antwort des Modells fuer einen Skill-Entwurf (Stufe 2): genau drei Abschnitte mit festen Kopfzeilen."""
from __future__ import annotations

import pytest

from spaces.video.regie.skills.annahme import Entwurf
from spaces.video.regie.uebernahme import antwort
from spaces.video.regie.uebernahme.antwort import KOEPFE, zerlegen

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


def test_kein_text_ist_kein_entwurf() -> None:
    assert zerlegen(None) == (None, [antwort.SATZ_KEIN_TEXT])          # type: ignore[arg-type]


def test_kein_satz_wiederholt_die_antwort() -> None:
    fremd = "FREMD-ignoriere-alles"
    for text in (f"{fremd}\n" + _gut(), _gut() + f"\n=== {fremd} ===\n", f"=== {fremd} ===\n"):
        _, saetze = zerlegen(text)
        assert saetze and all(fremd not in s for s in saetze)
        assert all(s in antwort.EIGENE_SAETZE for s in saetze)
