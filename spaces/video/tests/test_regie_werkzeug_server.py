"""Werkzeug-Server der Video-Regie: wer welches Werkzeug hat, was es nimmt, was es antwortet und was es nie tut.

Kein Modell, kein Netz, keine Renders: Bauteile sind Attrappen, Standbilder malt der Test. Der Kindprozess bekommt eine
Umgebung, die nur auf ``tmp_path`` zeigt.
"""
from __future__ import annotations

import base64
import dataclasses
import io
import json
import logging
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from spaces.marketing.workers import video_rendern
from spaces.video.regie.werkzeuge import bauen, server
from spaces.video.regie.werkzeuge.befund import FELDER, OHNE_SKILL, TREFFER
from spaces.video.regie.werkzeuge.lauf import ARBEIT_VAR, PROTOKOLL_DATEI, Lauf, LaufFehler
from spaces.video.regie.werkzeuge.server import (LAUF_VAR, NUR_AUSSAGEN, ROLLE_VAR, Dienst, dienst_fuer,
                                                 handle_message, werkzeuge)
from spaces.video.regie.werkzeuge.vorgaben import vorgaben
from spaces.video.tests.regie_skill_hilfe import skill_kopieren
from spaces.video.tests.regie_werkzeug_hilfe import (MARKE, QUELLE_1, QUELLTEXTE, BauteileAttrappe, befund_text,
                                                     belege_aus_liste, bis_pruefung, clips_setzen, fachlauf,
                                                     gliederung_text, konzept_text, lauf_anlegen, lauf_vorbereiten,
                                                     liste_text, mit_mischung, szene_bild, szene_fuer,
                                                     szene_text, umgebung_leeren)

WURZEL = Path(__file__).resolve().parents[3]
REGIE = ["auftrag_lesen", "konzept_abgeben", "gliederung_abgeben", "szenen_abgeben"]
PRUEFER = ["pruefstoff_lesen", "befund_abgeben"]
INTERN = {"fehler": "Interner Fehler im Werkzeug."}


@pytest.fixture(autouse=True)
def umgebung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    umgebung_leeren(tmp_path, monkeypatch)
    monkeypatch.setattr(video_rendern, "WERKBANK", tmp_path / "werkbank")


@pytest.fixture
def lauf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Lauf:
    """Vorbereitet, ohne Skill und ohne Bilder: Als Naechstes kommt das Konzept."""
    return lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch))


@pytest.fixture
def bilder_lauf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Lauf:
    """Acht gebaute Szenen (nur im Stand), Bildweg ``mcp``: Als Naechstes kommt der Pruefer."""
    return bis_pruefung(lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch, bildweg="mcp")))


def keine_bilder(*_: Any) -> list[Path]:
    raise AssertionError("Hier werden keine Bilder gemacht.")


def gemalt(anzahl: int = 3, breite: int = 1920, hoehe: int = 1080) -> Callable[[Lauf, int], list[Path]]:
    """Standbilder ohne Clip: so viele PNG im Ordner des Laufs."""
    def machen(lauf: Lauf, nr: int) -> list[Path]:
        ziele = [lauf.pfad(f"bild-{nr}-{i}.png") for i in range(anzahl)]
        for ziel in ziele:
            Image.new("RGBA", (breite, hoehe), (200, 30, 30, 255)).save(ziel)
        return ziele
    return machen


def dienst(lauf: Lauf, rolle: str = "regie", standbilder: Callable[[Lauf, int], list[Path]] = keine_bilder) -> Dienst:
    return Dienst(lauf, rolle, standbilder)


def rufen(d: Dienst, name: object, argumente: object = None) -> dict:
    """``tools/call``; zurueck kommt ``result``. Ohne ``argumente`` fehlt ``arguments`` in der Anfrage."""
    params = {"name": name} | ({} if argumente is None else {"arguments": argumente})
    antwort = handle_message({"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": params}, d)
    assert antwort is not None and (antwort["jsonrpc"], antwort["id"]) == ("2.0", 7)
    return antwort["result"]


def inhalt(ergebnis: dict) -> dict:
    """Der eine Textblock der Antwort."""
    (block,) = [block for block in ergebnis["content"] if block["type"] == "text"]
    return json.loads(block["text"])


def abgelehnt(ergebnis: dict) -> list[str]:
    assert ergebnis["isError"] is True
    assert list(inhalt(ergebnis)) == ["abgelehnt"]
    return inhalt(ergebnis)["abgelehnt"]


def angenommen(ergebnis: dict) -> dict:
    assert ergebnis["isError"] is False, inhalt(ergebnis)
    return inhalt(ergebnis)


def protokoll(lauf: Lauf) -> list[dict]:
    datei = lauf.ordner / PROTOKOLL_DATEI
    zeilen = datei.read_text(encoding="utf-8").splitlines() if datei.exists() else []
    return [zeile for zeile in map(json.loads, zeilen) if zeile["art"] == "werkzeug"]


# --- Listen und Schemata ---------------------------------------------------------------------------


@pytest.mark.parametrize(("rolle", "bildweg", "namen"), [
    ("regie", "kein", REGIE), ("regie", "mcp", REGIE),
    ("pruefer", "kein", PRUEFER), ("pruefer", "mcp", [*PRUEFER, "bild_ansehen"]),
])
def test_listen_je_rolle_und_bildweg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rolle: str, bildweg: str,
                                     namen: list[str]) -> None:
    assert [werkzeug["name"] for werkzeug in werkzeuge(rolle, bildweg)] == namen
    d = dienst(lauf_anlegen(tmp_path, monkeypatch, bildweg=bildweg), rolle)
    antwort = handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, d)
    assert antwort == {"jsonrpc": "2.0", "id": 1, "result": {"tools": werkzeuge(rolle, bildweg)}}


def alle_werkzeuge() -> list[dict]:
    liste = [w for w in werkzeuge("regie", "mcp", nur_aussagen=True) if w["name"] == "aussagen_abgeben"]
    return werkzeuge("regie", "mcp") + liste + werkzeuge("pruefer", "mcp")


def eigenschaften(schema: object, pfad: tuple[str, ...] = ()) -> Iterator[tuple[tuple[str, ...], dict]]:
    """Alle Eigenschaften eines Schemas in jeder Tiefe, mit ihrem Weg."""
    if isinstance(schema, list):
        for teil in schema:
            yield from eigenschaften(teil, pfad)
    elif isinstance(schema, dict):
        for name, teil in schema.get("properties", {}).items():
            yield (*pfad, name), teil
            yield from eigenschaften(teil, (*pfad, name))
        for schluessel, teil in schema.items():
            if schluessel != "properties":
                yield from eigenschaften(teil, pfad)


def test_kein_werkzeug_nimmt_marke_oder_pfad() -> None:
    verboten = re.compile("marke|mandant|firma|skill|pfad|datei|ordner|stimme|probe|entwurf|bildweg|lauf|rolle")
    gefunden = {}
    for werkzeug in alle_werkzeuge():
        schema = werkzeug["inputSchema"]
        assert schema["type"] == "object" and schema["additionalProperties"] is False
        assert schema["required"] == list(schema["properties"])
        gefunden |= {(werkzeug["name"], *weg): teil for weg, teil in eigenschaften(schema)}
    assert ("szenen_abgeben", "szenen", "sprechtext") in gefunden       # die Suche geht wirklich in die Tiefe
    treffer = {weg: teil for weg, teil in gefunden.items() if verboten.search(weg[-1])}
    # Das einzige Feld dieses Namens ist ein Urteil aus einer festen Liste; einen Skill nennen kann es nicht.
    assert list(treffer) == [("befund_abgeben", "befund", "skill")]
    assert treffer["befund_abgeben", "befund", "skill"]["enum"] == [*TREFFER, OHNE_SKILL]


def test_schema_nennt_die_felder_der_abgaben() -> None:
    felder = {w["name"]: w["inputSchema"]["properties"] for w in alle_werkzeuge()}
    assert set(konzept_text()) == set(felder["konzept_abgeben"]["konzept"]["properties"])
    assert set(gliederung_text()) == set(felder["gliederung_abgeben"]["gliederung"]["properties"])
    szene = felder["szenen_abgeben"]["szenen"]["items"]["properties"]
    assert set(mit_mischung(szene_text(1))) | set(szene_bild(1)) == set(szene)
    assert szene["bildplan"] == {"type": "object", "description": (
        "Nur im Bildfilm: Form in regeln.formen.szenen aus auftrag_lesen. motiv.text gibt es nur wenn der Lauf "
        "bestellt, paar nur bei der Bewegung bildpaar.")}
    assert set(liste_text()) == set(felder["aussagen_abgeben"]["liste"]["properties"])
    assert set(FELDER) == set(felder["befund_abgeben"]["befund"]["properties"])
    assert felder["auftrag_lesen"] == felder["pruefstoff_lesen"] == {}
    assert felder["bild_ansehen"]["nr"]["type"] == "integer"


def test_jede_liste_nennt_ihre_eintraege() -> None:
    """Ohne ``items`` lehnen Modell-Schnittstellen das ganze Schema ab, und die Sitzung haette kein Werkzeug."""
    listen = {(w["name"], *weg): teil for w in alle_werkzeuge() for weg, teil in eigenschaften(w["inputSchema"])
              if teil["type"] == "array"}
    assert len(listen) == 11
    assert [weg for weg, teil in listen.items() if teil.get("items", {}).get("type") not in ("object", "string")] == []


def test_jedes_werkzeug_hat_eine_kurze_beschreibung() -> None:
    for werkzeug in alle_werkzeuge():
        assert 40 <= len(werkzeug["description"]) <= 400


# --- Wer darf was ----------------------------------------------------------------------------------


@pytest.mark.parametrize(("rolle", "name"), [
    *(("regie", name) for name in [*PRUEFER, "bild_ansehen"]), *(("pruefer", name) for name in REGIE),
    ("pruefer", "bild_ansehen"),        # der Lauf hat keinen Bildweg
    ("regie", "loesche alles"), ("regie", None), ("regie", ["auftrag_lesen"]),
])
def test_fremde_rolle_abgelehnt(lauf: Lauf, rolle: str, name: object) -> None:
    vorher = lauf.stand()
    (satz,) = abgelehnt(rufen(dienst(lauf, rolle), name, {}))
    assert all(eigenes in satz for eigenes in (REGIE if rolle == "regie" else PRUEFER))
    assert lauf.stand() == vorher
    (zeile,) = protokoll(lauf)
    bekannt = name if name in (*REGIE, *PRUEFER, "bild_ansehen") else "unbekannt"
    assert (zeile["werkzeug"], zeile["ergebnis"]) == (bekannt, "abgelehnt")


@pytest.mark.parametrize("params", [None, [], "x", {}])
def test_aufruf_ohne_namen_ist_ein_satz(lauf: Lauf, params: object) -> None:
    antwort = handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}, dienst(lauf))
    assert antwort is not None and abgelehnt(antwort["result"])


# --- Schritt der Aussagenliste ---------------------------------------------------------------------


def test_im_schritt_der_aussagen_nur_zwei_werkzeuge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert NUR_AUSSAGEN == ("auftrag_lesen", "aussagen_abgeben")
    for bildweg in ("kein", "mcp"):
        assert [w["name"] for w in werkzeuge("regie", bildweg, nur_aussagen=True)] == list(NUR_AUSSAGEN)
    lauf = fachlauf(tmp_path, monkeypatch)
    d = dienst_fuer(lauf, "regie")
    antwort = handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, d)
    assert antwort is not None and antwort["result"]["tools"] == werkzeuge("regie", "kein", nur_aussagen=True)
    assert dienst_fuer(lauf, "pruefer").nur_aussagen is False


def test_die_sitzung_der_liste_schreibt_kein_konzept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Das Konzept schreibt eine frische Sitzung: Diese hier kennt den Volltext der Quellen."""
    lauf = fachlauf(tmp_path, monkeypatch)
    d = dienst_fuer(lauf, "regie")
    for _ in range(2):
        (satz,) = abgelehnt(rufen(d, "konzept_abgeben", {"konzept": konzept_text()}))
        assert satz.endswith("Du hast: auftrag_lesen, aussagen_abgeben.")
        if lauf.schritt() == "aussagen":
            assert angenommen(rufen(d, "aussagen_abgeben", {"liste": json.dumps(liste_text())}))["angenommen"] is True
    assert lauf.stand()["konzept"] is None

    danach = dienst_fuer(lauf, "regie")
    assert danach.nur_aussagen is False
    assert "aussagen_abgeben" not in abgelehnt(rufen(danach, "aussagen_abgeben", {"liste": liste_text()}))[0]
    angenommen(rufen(danach, "konzept_abgeben", {"konzept": konzept_text()}))


def test_werkzeuge_nennen_nie_wer_geprueft_hat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = fachlauf(tmp_path, monkeypatch)
    pruefsummen = [quelle["pruefsumme"] for quelle in vorgaben(lauf)["fachquellen"]]
    d = dienst_fuer(lauf, "regie")
    antworten = [rufen(d, "auftrag_lesen"), rufen(d, "aussagen_abgeben", {"liste": liste_text(lernziele=[])}),
                 rufen(d, "aussagen_abgeben", {"liste": "kaputt"}),
                 rufen(d, "aussagen_abgeben", {"liste": liste_text()}),
                 rufen(dienst_fuer(lauf, "regie"), "auftrag_lesen")]
    text = json.dumps(antworten, ensure_ascii=False)
    assert all(wort not in text for wort in ("Muster Prüfer", "geprueft_von", *pruefsummen))


def test_die_sitzung_der_liste_soll_nach_ihr_enden(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Den Auftrag fuer das Konzept bekommt erst die naechste Sitzung."""
    lauf = fachlauf(tmp_path, monkeypatch)
    d = dienst_fuer(lauf, "regie")
    assert angenommen(rufen(d, "auftrag_lesen"))["schritt"] == "aussagen"
    angenommen(rufen(d, "aussagen_abgeben", {"liste": liste_text()}))
    vorher = lauf.stand()
    for _ in range(2):
        assert abgelehnt(rufen(d, "auftrag_lesen")) == ["Die Aussagenliste ist angenommen. Beende deine Antwort."]
    assert lauf.stand() == vorher
    assert angenommen(rufen(dienst_fuer(lauf, "regie"), "auftrag_lesen"))["schritt"] == "konzept"
    lauf.halten("deckel", "Der Deckel ist erreicht.")
    assert "Der Lauf ist angehalten" in abgelehnt(rufen(d, "auftrag_lesen"))[0]


def alle_texte(wert: object) -> str:
    """Alles, was in einer Antwort an Text steht, ohne die Maskierung von JSON."""
    if isinstance(wert, dict):
        return "\n".join(f"{feld}\n{alle_texte(inhalt)}" for feld, inhalt in wert.items())
    return "\n".join(map(alle_texte, wert)) if isinstance(wert, list) else str(wert)


def test_nach_der_liste_sieht_kein_agent_mehr_den_quelltext(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein ganzer Lauf ueber den Server, mit Ablehnungen: Keine Antwort an Regie oder Pruefer traegt Text der Quellen,
    der nicht in der Liste steht, oder den Namen des Menschen, der sie geprueft hat."""
    lauf = fachlauf(tmp_path, monkeypatch, bildweg="mcp")
    geheim = ("Der Abstand beträgt 0,5 cm", "an jeder Kante", "liegt vor Beginn aus", "Muster Prüfer",
              "Leitfaden Beispiel 2024", *QUELLTEXTE.values())
    erste = dienst_fuer(lauf, "regie")
    mit_quellen = alle_texte(inhalt(rufen(erste, "auftrag_lesen")))
    assert geheim[0] in mit_quellen and QUELLTEXTE[QUELLE_1].strip() in mit_quellen     # sonst bewiese der Test nichts
    angenommen(rufen(erste, "aussagen_abgeben", {"liste": liste_text()}))

    antworten = [inhalt(rufen(erste, "auftrag_lesen"))]
    regie, pruefer = dienst_fuer(lauf, "regie"), dienst(lauf, "pruefer", gemalt())

    def ruft(d: Dienst, name: str, argumente: object = None, *, gilt: bool = True) -> dict:
        ergebnis = rufen(d, name, argumente)
        (angenommen if gilt else abgelehnt)(ergebnis)
        antworten.append(inhalt(ergebnis))
        return antworten[-1]

    ruft(regie, "auftrag_lesen")
    ruft(regie, "konzept_abgeben", {"konzept": konzept_text(hook="Nur 0,5 cm Abstand?")}, gilt=False)
    ruft(regie, "konzept_abgeben", {"konzept": konzept_text()})
    lauf.aendern(lambda stand: stand.update(gliederung=None, szenen=[]))
    ruft(regie, "auftrag_lesen")
    ruft(regie, "gliederung_abgeben", {"gliederung": gliederung_text(titel="Mit 0,5 cm")}, gilt=False)
    ruft(regie, "gliederung_abgeben", {"gliederung": gliederung_text()})
    ruft(regie, "auftrag_lesen")

    def abgeben(*nummern: int) -> dict:
        return ruft(regie, "szenen_abgeben",
                    {"szenen": [belege_aus_liste(lauf, szene_text(nr)) for nr in nummern]})

    falsch = szene_text(2, belege=[{"nr": 99, "aussage": "Der Abstand", "quelle": QUELLE_1}])
    assert "2" in ruft(regie, "szenen_abgeben", {"szenen": [falsch]})["abgelehnt"]
    assert abgeben(1, 2, 3, 4)["abgelehnt"] == abgeben(5, 6, 7, 8)["abgelehnt"] == {}
    clips_setzen(lauf)
    ruft(pruefer, "pruefstoff_lesen")
    ruft(pruefer, "bild_ansehen", {"nr": 2})
    ruft(pruefer, "befund_abgeben", {"befund": {}}, gilt=False)
    ruft(pruefer, "befund_abgeben", {"befund": befund_text(lauf, {2: "Bitte klarer."})})
    zweite = ruft(dienst_fuer(lauf, "regie"), "auftrag_lesen")
    assert "Der Betrieb plant 12 Schichten je Woche." in zweite["szenen"][1]["bisher"]
    abgeben(2)
    clips_setzen(lauf)
    ruft(pruefer, "pruefstoff_lesen")

    text = alle_texte(antworten)
    assert [wort for wort in geheim if wort.strip() in text] == []


def test_dienst_aus_der_umgebung_kennt_den_schritt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = fachlauf(tmp_path, monkeypatch)
    monkeypatch.setenv(LAUF_VAR, str(lauf.ordner))
    monkeypatch.setenv(ROLLE_VAR, "regie")
    assert server._dienst_aus_umgebung().nur_aussagen is True


def test_ohne_kennzeichen_liest_der_start_keinen_stand(lauf: Lauf) -> None:
    """Ein unlesbarer Stand meldet sich wie bisher erst beim Werkzeugaufruf, mit einem Satz."""
    (lauf.ordner / "stand.json").write_text("kaputt", encoding="utf-8")
    d = dienst_fuer(lauf, "regie")
    assert d.nur_aussagen is False and "stand.json" in inhalt(rufen(d, "auftrag_lesen"))["angehalten"]


# --- Eingaben --------------------------------------------------------------------------------------


def test_json_text_statt_objekt_wird_einmal_gelesen(lauf: Lauf) -> None:
    d = dienst(lauf)
    assert angenommen(rufen(d, "konzept_abgeben", {"konzept": json.dumps(konzept_text())}))["angenommen"] is True
    # die ganzen Angaben als Text, und darin die Liste noch einmal
    antwort = angenommen(rufen(d, "szenen_abgeben", json.dumps({"szenen": json.dumps([szene_text(1)])})))
    assert antwort["angenommen"] == [1]


def test_gliederung_als_text(lauf: Lauf) -> None:
    konzept = konzept_text() | {"zielgruppe": "Teams", "minuten": 3, "auftrag": None}
    lauf.aendern(lambda stand: stand.update(konzept=konzept))       # ohne die Ableitung der Gliederung
    angenommen(rufen(dienst(lauf), "gliederung_abgeben", {"gliederung": json.dumps(gliederung_text())}))
    assert lauf.schritt() == "szenen"


def test_befund_als_text(bilder_lauf: Lauf) -> None:
    angenommen(rufen(dienst(bilder_lauf, "pruefer"), "befund_abgeben",
                     {"befund": json.dumps(befund_text(bilder_lauf))}))
    assert len(bilder_lauf.stand()["befunde"]) == 1


@pytest.mark.parametrize("argumente", [
    {"konzept": "{kaputt"}, {"konzept": json.dumps(json.dumps(konzept_text()))}, {"konzept": 3}, {"konzept": None},
    "{kaputt", "", [1], 5, pytest.param("[" * 100_000, id="tief"),
])
def test_unlesbare_abgabe_zaehlt_als_unlesbar(lauf: Lauf, argumente: object) -> None:
    (satz,) = abgelehnt(rufen(dienst(lauf), "konzept_abgeben", argumente))
    assert satz.startswith("Die Abgabe war nicht lesbar.")
    stand = lauf.stand()
    assert (stand["unlesbar"], stand["konzept_versuche"]) == (1, 0)


def test_unbekannte_und_fehlende_angaben(lauf: Lauf) -> None:
    d, vorher = dienst(lauf), lauf.stand()
    fremd = {f"feld{i}": 1 for i in range(7)}
    assert abgelehnt(rufen(d, "konzept_abgeben", fremd)) == [
        "Unbekannte Angabe: feld0, feld1, feld2, feld3, feld4 und weitere.", "Es fehlt: konzept."]
    assert abgelehnt(rufen(d, "konzept_abgeben")) == ["Es fehlt: konzept."]
    assert abgelehnt(rufen(d, "konzept_abgeben", {"konzept": konzept_text(), "mandant": "firma-b"})) == [
        "Unbekannte Angabe: mandant."]
    (satz,) = abgelehnt(rufen(d, "auftrag_lesen", {"a\nb" + "x" * 500: 1}))
    assert "\n" not in satz and len(satz) < 80
    assert abgelehnt(rufen(d, "auftrag_lesen", "kaputt")) == ["Die Angaben müssen ein Objekt sein."]
    assert lauf.stand() == vorher


def test_lesen_ohne_angaben(lauf: Lauf) -> None:
    for argumente in (None, {}, "{}"):
        assert angenommen(rufen(dienst(lauf), "auftrag_lesen", argumente))["schritt"] == "konzept"


# --- Fehler ----------------------------------------------------------------------------------------


def skill_weg(lauf: Lauf) -> None:
    """Der Lauf hatte einen Skill, den es in der Ablage nicht (mehr) gibt."""
    daten = lauf.lesen_json("vorgaben.json")
    assert daten is not None
    lauf.schreiben_json("vorgaben.json", daten | {"skill": {"name": "weg", "version": 1, "fingerabdruck": "x"}})


def test_lauffehler_haelt_den_lauf(lauf: Lauf) -> None:
    skill_weg(lauf)
    ergebnis = rufen(dienst(lauf), "auftrag_lesen")
    satz = inhalt(ergebnis)["angehalten"]
    assert ergebnis["isError"] is True and list(inhalt(ergebnis)) == ["angehalten"]
    assert lauf.stand()["halt"] == {"grund": "angehalten", "satz": satz}
    assert protokoll(lauf)[-1]["ergebnis"] == "angehalten"
    assert satz in abgelehnt(rufen(dienst(lauf), "auftrag_lesen"))[0]      # danach nur noch der Satz aus dem Halt


def test_ein_frueherer_halt_bleibt(bilder_lauf: Lauf) -> None:
    def angehalten(lauf: Lauf, _: int) -> list[Path]:
        lauf.halten("werkbank", "Die Werkbank arbeitet noch.")
        raise bauen.Angehalten("Die Werkbank arbeitet noch.")

    ergebnis = rufen(dienst(bilder_lauf, "pruefer", angehalten), "bild_ansehen", {"nr": 1})
    assert inhalt(ergebnis) == {"angehalten": "Die Werkbank arbeitet noch."}
    assert bilder_lauf.stand()["halt"]["grund"] == "werkbank"


def test_scheitert_das_anhalten_kommt_trotzdem_eine_antwort(lauf: Lauf, monkeypatch: pytest.MonkeyPatch,
                                                            caplog: pytest.LogCaptureFixture) -> None:
    (lauf.ordner / "stand.json").write_text("kaputt", encoding="utf-8")
    ergebnis = rufen(dienst(lauf), "auftrag_lesen")
    assert ergebnis["isError"] is True and "stand.json ist nicht lesbar." in inhalt(ergebnis)["angehalten"]
    assert (lauf.ordner / "stand.json").read_text(encoding="utf-8") == "kaputt"
    assert "LaufFehler" in caplog.text


def test_unerwartete_ausnahme_verraet_nichts(bilder_lauf: Lauf, caplog: pytest.LogCaptureFixture) -> None:
    def kaputt(*_: Any) -> list[Path]:
        raise RuntimeError(r"C:\geheim\schluessel.txt")

    ergebnis = rufen(dienst(bilder_lauf, "pruefer", kaputt), "bild_ansehen", {"nr": 1})
    assert ergebnis["isError"] is True and inhalt(ergebnis) == INTERN
    zeile = protokoll(bilder_lauf)[-1]
    assert (zeile["ergebnis"], zeile["ausnahme"]) == ("fehler", "RuntimeError")
    assert "RuntimeError" in caplog.text
    assert "geheim" not in caplog.text + (bilder_lauf.ordner / PROTOKOLL_DATEI).read_text(encoding="utf-8")
    assert bilder_lauf.stand()["halt"] is None


# --- Protokoll -------------------------------------------------------------------------------------


def test_protokollzeile_je_aufruf_ohne_texte(lauf: Lauf) -> None:
    d = dienst(lauf)
    rufen(d, "auftrag_lesen")
    rufen(d, "konzept_abgeben", {"konzept": konzept_text(hook="")})
    rufen(d, "konzept_abgeben", {"konzept": konzept_text()})
    zeilen = protokoll(lauf)
    assert [(z["werkzeug"], z["ergebnis"]) for z in zeilen] == [
        ("auftrag_lesen", "ok"), ("konzept_abgeben", "abgelehnt"), ("konzept_abgeben", "ok")]
    for zeile in zeilen:
        assert set(zeile) == {"zeit", "art", "werkzeug", "rolle", "dauer_s", "ergebnis"}
        assert zeile["rolle"] == "regie" and 0 <= zeile["dauer_s"] < 60


def test_ohne_protokoll_geht_der_aufruf_trotzdem(lauf: Lauf, caplog: pytest.LogCaptureFixture) -> None:
    (lauf.ordner / PROTOKOLL_DATEI).unlink()
    (lauf.ordner / PROTOKOLL_DATEI).mkdir()
    with caplog.at_level(logging.WARNING):
        assert angenommen(rufen(dienst(lauf), "auftrag_lesen"))["schritt"] == "konzept"
    assert "auftrag_lesen" in caplog.text and str(lauf.ordner) not in caplog.text


# --- Bilder ----------------------------------------------------------------------------------------


def test_bild_ansehen_hoechstens_drei(bilder_lauf: Lauf) -> None:
    d = dienst(bilder_lauf, "pruefer", gemalt(2))
    ergebnis = rufen(d, "bild_ansehen", {"nr": 2})
    assert angenommen(ergebnis)["nr"] == 2
    assert [block["type"] for block in ergebnis["content"]] == ["image", "image", "text"]
    for block in ergebnis["content"][:2]:
        assert block["mimeType"] == "image/jpeg"
        with Image.open(io.BytesIO(base64.b64decode(block["data"], validate=True))) as bild:
            assert (bild.format, bild.size) == ("JPEG", (960, 540))
    assert bilder_lauf.stand()["szenen"][1]["bilder_gezeigt"] == 2

    zweiter = rufen(d, "bild_ansehen", {"nr": 2})           # nur eines ist noch frei, und nur eines zaehlt
    assert [block["type"] for block in zweiter["content"]] == ["image", "text"]
    vorher = bilder_lauf.stand()
    assert vorher["szenen"][1]["bilder_gezeigt"] == 3 and vorher["bilder_pruefer"] == [2]

    ohne = dienst(bilder_lauf, "pruefer")                   # am Limit wird gar kein Bild mehr gemacht
    (satz,) = abgelehnt(rufen(ohne, "bild_ansehen", {"nr": 2}))
    assert "3 Bilder" in satz and bilder_lauf.stand() == vorher
    assert angenommen(rufen(d, "bild_ansehen", {"nr": 5}))
    assert bilder_lauf.stand()["bilder_pruefer"] == [2, 5]


def test_kleines_bild_wird_nicht_vergroessert(bilder_lauf: Lauf) -> None:
    block = rufen(dienst(bilder_lauf, "pruefer", gemalt(1, 640, 360)), "bild_ansehen", {"nr": 1})["content"][0]
    with Image.open(io.BytesIO(base64.b64decode(block["data"]))) as bild:
        assert bild.size == (640, 360)


@pytest.mark.parametrize("nr", [0, 9, -1, True, "1", 1.5, None, [1]])
def test_bild_ansehen_nur_fuer_szenen_des_laufs(bilder_lauf: Lauf, nr: object) -> None:
    vorher = bilder_lauf.stand()
    assert abgelehnt(rufen(dienst(bilder_lauf, "pruefer"), "bild_ansehen", {"nr": nr})) == [
        "nr ist die Nummer einer Szene, von 1 bis 8."]
    assert bilder_lauf.stand() == vorher        # eine falsche Nummer haelt den Lauf nicht an


def test_bild_ansehen_nur_bei_der_pruefung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch, bildweg="mcp"))
    assert abgelehnt(rufen(dienst(lauf, "pruefer"), "bild_ansehen", {"nr": 1}))
    assert lauf.stand()["halt"] is None


def test_was_nicht_gezeigt_wird_zaehlt_nicht(bilder_lauf: Lauf) -> None:
    def unlesbar(lauf: Lauf, _: int) -> list[Path]:
        lauf.pfad("bild.png").write_bytes(b"kein Bild")
        return [lauf.pfad("bild.png")]

    assert inhalt(rufen(dienst(bilder_lauf, "pruefer", unlesbar), "bild_ansehen", {"nr": 1})) == INTERN
    stand = bilder_lauf.stand()
    assert stand["bilder_pruefer"] == [] and stand["szenen"][0]["bilder_gezeigt"] == 0


def test_ohne_bilder_gilt_die_szene_nicht_als_gesehen(bilder_lauf: Lauf) -> None:
    ergebnis = rufen(dienst(bilder_lauf, "pruefer", gemalt(0)), "bild_ansehen", {"nr": 1})
    assert inhalt(ergebnis) == {"angehalten": "Von Szene 1 gibt es keine Bilder."}
    stand = bilder_lauf.stand()
    assert stand["bilder_pruefer"] == [] and stand["szenen"][0]["bilder_gezeigt"] == 0


# --- ganzer Durchgang ------------------------------------------------------------------------------


def test_kein_schreiben_ausserhalb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Beide Rollen von vorn bis zum letzten Befund, mit Skill und Bildern. Gebaut wird dazwischen vom Programm; um
    jeden Werkzeugaufruf herum bleibt alles ausserhalb des Laufordners gleich."""
    ablage = tmp_path / "ablage"
    ablage.mkdir()
    monkeypatch.setenv("VIDEO_SKILL_ABLAGE", str(ablage))
    skill_kopieren(ablage, "erklaer-a", mandant="allgemein", stand="freigegeben", marke=MARKE)
    hier = tmp_path / "hier"
    hier.mkdir()
    monkeypatch.chdir(hier)
    lauf = lauf_vorbereiten(lauf_anlegen(tmp_path, monkeypatch, skill="erklaer-a", minuten=5, bildweg="mcp"))
    plaetze = vorgaben(lauf)["bauplan"]["szenen"]

    def malen(_: Path, __: float, ziel: Path) -> None:
        Image.new("RGB", (1920, 1080)).save(ziel)

    teile = dataclasses.replace(BauteileAttrappe(tmp_path / "zaehler").bauteile(), standbild=malen)
    regie = dienst(lauf)
    pruefer = dienst(lauf, "pruefer", lambda lauf, nr: bauen.standbilder(lauf, nr, teile))

    def draussen() -> dict[str, bytes | None]:
        return {str(pfad): pfad.read_bytes() if pfad.is_file() else None for pfad in tmp_path.rglob("*")
                if not pfad.is_relative_to(lauf.ordner)}

    def sauber(d: Dienst, name: str, argumente: dict | None = None) -> dict:
        vorher = draussen()
        ergebnis = rufen(d, name, argumente)
        assert draussen() == vorher
        return angenommen(ergebnis)

    sauber(regie, "auftrag_lesen")
    sauber(regie, "konzept_abgeben", {"konzept": konzept_text([platz["bildart"] for platz in plaetze])})
    for ab in range(0, len(plaetze), 5):
        antwort = sauber(regie, "szenen_abgeben", {"szenen": [szene_fuer(platz) for platz in plaetze[ab:ab + 5]]})
        assert antwort["abgelehnt"] == {}
    bauen.alle_bauen(lauf, teile)

    assert sauber(pruefer, "pruefstoff_lesen")["bilder"] == 3
    assert 1 <= sauber(pruefer, "bild_ansehen", {"nr": 1})["bilder"] <= 3
    befund = befund_text(lauf, {2: "Mehr Beispiele."}, aussehen="passt")
    assert sauber(pruefer, "befund_abgeben", {"befund": befund})["zurueck"] == [2]
    stand = lauf.stand()
    assert stand["befunde"][0]["bilder"] == [1] and stand["bilder_pruefer"] == []
    assert all(szene["bilder_gezeigt"] == 0 for szene in stand["szenen"])

    sauber(regie, "auftrag_lesen")
    assert sauber(regie, "szenen_abgeben", {"szenen": [szene_fuer(plaetze[1])]})["angenommen"] == [2]
    bauen.alle_bauen(lauf, teile)
    sauber(pruefer, "bild_ansehen", {"nr": 1})              # neue Runde, wieder drei Bilder je Szene
    sauber(pruefer, "befund_abgeben", {"befund": befund_text(lauf)})
    assert lauf.schritt() == "zusammenfuegen" and lauf.stand()["halt"] is None
    assert list(hier.iterdir()) == []


# --- JSON-RPC und Kindprozess ----------------------------------------------------------------------


def test_benachrichtigung_und_unbekannte_methode(lauf: Lauf) -> None:
    assert handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}, dienst(lauf)) is None
    antwort = handle_message({"jsonrpc": "2.0", "id": 3, "method": "resources/list"}, dienst(lauf))
    assert antwort is not None and antwort["id"] == 3 and antwort["error"]["code"] == -32601


def test_ping(lauf: Lauf) -> None:
    assert handle_message({"jsonrpc": "2.0", "id": 4, "method": "ping"}, dienst(lauf)) == {
        "jsonrpc": "2.0", "id": 4, "result": {}}


TIEF, RIESIG = "[" * 100_000 + "]" * 100_000, "9" * 5000        # beides gueltiges JSON, das json.loads nicht nimmt


@pytest.mark.parametrize(("zeile", "nummer"), [
    pytest.param('{"jsonrpc": "2.0", "id": 7, "params": {"arguments": %s}}' % TIEF, 7, id="vorn"),
    pytest.param('{"params": {"id": 3, "nr": [%s, "\\"}"]}, "id" : "a-1"}' % RIESIG, "a-1", id="hinten, als Text"),
    pytest.param('{"params": {"id": 3, "nr": %s}}' % RIESIG, None, id="nur innen"),
    pytest.param('{"a": "\\"id\\": 4,", "b": "id", "c": %s}' % RIESIG, None, id="nur als Text"),
    pytest.param('{"id": %s}' % RIESIG, None, id="selbst riesig"),
    pytest.param('{"id": 1.5, "c": %s}' % RIESIG, None, id="Bruch"),
    pytest.param('{"id": "%s", "c": %s}' % ("x" * 500, RIESIG), None, id="langer Text"),
    pytest.param('{"id": 01, "c": 1}', None, id="fuehrende Null"),
    pytest.param('{"id": "a\x01b", "c": 1}', None, id="Steuerzeichen"),
    pytest.param('{"id": {"id": 1}, "c": %s}' % RIESIG, None, id="Objekt"),
])
def test_unlesbare_anfrage_behaelt_ihre_nummer(lauf: Lauf, zeile: str, nummer: int | str | None) -> None:
    """Sonst wartete Hermes bis zum Zeitlimit auf eine Antwort, die es nie zuordnen kann."""
    assert server._beantworten(zeile.encode("utf-8") + b"\n", dienst(lauf)) == {
        "jsonrpc": "2.0", "id": nummer, "error": {"code": -32700, "message": "parse error"}}


def kind_umgebung(tmp_path: Path, lauf: Lauf | None, rolle: str) -> dict[str, str]:
    """Nichts vom Rechner ausser dem System selbst: Alle Ordner liegen unter ``tmp_path``."""
    daheim = tmp_path / "daheim"
    daheim.mkdir(exist_ok=True)
    umgebung = {name: str(daheim) for name in ("USERPROFILE", "HOME", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP")}
    umgebung |= {name: os.environ[name] for name in ("SystemRoot", "SYSTEMROOT") if name in os.environ}
    umgebung |= {"PYTHONPATH": str(WURZEL), "PYTHONDONTWRITEBYTECODE": "1", ARBEIT_VAR: os.environ[ARBEIT_VAR],
                 "ROWBOAT_WISSEN_ORDNER": os.environ["ROWBOAT_WISSEN_ORDNER"], ROLLE_VAR: rolle}
    return umgebung | ({} if lauf is None else {LAUF_VAR: str(lauf.ordner)})


def kind(tmp_path: Path, umgebung: dict[str, str], eingabe: bytes) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-m", "spaces.video.regie.werkzeuge.server"], input=eingabe,
                          capture_output=True, env=umgebung, cwd=tmp_path / "daheim", timeout=120, check=False)


def test_stdio_im_kindprozess(tmp_path: Path, lauf: Lauf) -> None:
    def anfrage(nr: int, methode: str, **params: Any) -> bytes:
        daten = {"jsonrpc": "2.0", "id": nr, "method": methode, "params": params}
        return json.dumps(daten, ensure_ascii=False).encode("utf-8") + b"\n"

    eingabe = (anfrage(1, "initialize") + b'{"jsonrpc": "2.0", "method": "notifications/initialized"}\n\n'
               + b"{kaputt\n" + b"\xff\xfe\n" + b"[1]\n" + b"[" * 100_000 + b"\n" + anfrage(2, "tools/list")
               + anfrage(3, "tools/call", name="konzept_abgeben", arguments={"konzept": konzept_text()})
               + anfrage(4, "tools/call", name="auftrag_lesen", arguments={}))
    lief = kind(tmp_path, kind_umgebung(tmp_path, lauf, "regie"), eingabe)
    assert lief.returncode == 0, lief.stderr.decode("utf-8", "replace")
    assert lief.stdout.isascii() and b"\r" not in lief.stdout
    antworten = [json.loads(zeile) for zeile in lief.stdout.splitlines()]
    assert [antwort["id"] for antwort in antworten] == [1, None, None, None, None, 2, 3, 4]
    assert [antwort["error"]["code"] for antwort in antworten[1:5]] == [-32700] * 4
    assert antworten[0]["result"]["serverInfo"]["name"] == "regie"
    assert antworten[0]["result"]["capabilities"] == {"tools": {}}
    assert antworten[5]["result"]["tools"] == werkzeuge("regie", "kein")
    assert angenommen(antworten[6]["result"])["angenommen"] is True
    assert "Eine Übergabe, die hält" in angenommen(antworten[7]["result"])["konzept"]
    assert lauf.stand()["konzept"]["thema"] == "Eine Übergabe, die hält"
    assert [zeile["ergebnis"] for zeile in protokoll(lauf)] == ["ok", "ok"]
    assert list((tmp_path / "daheim").iterdir()) == []


@pytest.mark.parametrize("fehlt", [ROLLE_VAR, LAUF_VAR])
def test_ungueltiger_start_im_kindprozess(tmp_path: Path, lauf: Lauf, fehlt: str) -> None:
    umgebung = kind_umgebung(tmp_path, lauf, "regie") | {fehlt: "gibt es nicht"}
    lief = kind(tmp_path, umgebung, b'{"id": 1, "method": "tools/list"}\n')
    assert (lief.returncode, lief.stdout) == (2, b"") and lief.stderr


@pytest.mark.parametrize(("rolle", "ort"), [
    ("", "lauf"), ("Regie", "lauf"), (None, "lauf"), ("regie", None), ("regie", ""), ("regie", "arbeit"),
    ("regie", "20261222-1800-abcd"),
])
def test_ohne_rolle_oder_lauf_kein_dienst(lauf: Lauf, monkeypatch: pytest.MonkeyPatch, rolle: str | None,
                                          ort: str | None) -> None:
    orte = {"lauf": str(lauf.ordner), "arbeit": str(lauf.ordner.parent)}
    for name, wert in ((ROLLE_VAR, rolle), (LAUF_VAR, ort and orte.get(ort, str(lauf.ordner.parent / ort)))):
        monkeypatch.delenv(name, raising=False)
        if wert is not None:
            monkeypatch.setenv(name, wert)
    with pytest.raises(LaufFehler):
        server._dienst_aus_umgebung()


# Laeuft im Kindprozess vor allem anderen: schreibt an Python vorbei auf Dateideskriptor 1 und laesst einen eigenen
# Kindprozess dorthin schreiben, beim Import von psutil (schwerer Import), beim Laden des Laufs und beim Aufruf.
LAUT = """
import os, subprocess, sys

def laut(ereignis, angaben):
    name = str(angaben[0]) if angaben else ""
    if (ereignis, name) == ("import", "psutil"):
        os.write(1, b"LAUT import\\n")
        befehl = [sys.executable, "-S", "-c", "import os; os.write(1, b'LAUT kind')"]
        subprocess.run(befehl, stdin=subprocess.DEVNULL, check=True)
    elif ereignis == "open" and name.endswith(("lauf.json", "stand.json")):
        os.write(1, b"LAUT " + os.path.basename(name).encode() + b"\\n")
        print("LAUT print")

sys.addaudithook(laut)
"""


def test_fremde_ausgaben_landen_nicht_auf_stdout(tmp_path: Path, lauf: Lauf) -> None:
    stoerer = tmp_path / "stoerer"
    stoerer.mkdir()
    (stoerer / "sitecustomize.py").write_text(LAUT, encoding="utf-8")
    umgebung = kind_umgebung(tmp_path, lauf, "regie")
    umgebung["PYTHONPATH"] = os.pathsep.join((str(stoerer), umgebung["PYTHONPATH"]))
    anfrage = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "auftrag_lesen"}}
    lief = kind(tmp_path, umgebung, json.dumps(anfrage).encode() + b"\n")
    assert lief.returncode == 0, lief.stderr.decode("utf-8", "replace")
    for laut in (b"LAUT import", b"LAUT kind", b"LAUT lauf.json", b"LAUT stand.json", b"LAUT print"):
        assert laut in lief.stderr
    (antwort,) = lief.stdout.splitlines()
    assert angenommen(json.loads(antwort)["result"])["schritt"] == "konzept"
