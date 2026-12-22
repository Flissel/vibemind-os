"""Messlauf eines Katalog-Eintrags: Laura misst, Messwerte, Bilder und Transkript liegen danach neben dem Video.

Kein Test spricht mit Laura, startet einen Prozess oder schlaeft wirklich: der Client ist eine Attrappe, die Uhr zaehlt
je Aufruf um ``takt_s`` weiter, ``schlafen`` merkt sich nur den Aufruf.
"""
from __future__ import annotations

import ast
import json
from datetime import date
from pathlib import Path

import pytest

from spaces.video.regie.katalog import messen as messen_modul
from spaces.video.regie.katalog.eintrag import KatalogFehler, aus_datei, eintrag_lesen
from spaces.video.regie.katalog.laura_client import STUFEN, LauraFehler
from spaces.video.regie.katalog.messen import (
    BILDER_JE_SZENE,
    BILDER_MAX,
    PROJEKT_NAME,
    MessFehler,
    bild_frames,
    messen,
)
from spaces.video.regie.katalog.messwerte import messwerte
from spaces.video.regie.skills import ablage

HEUTE = date(2026, 12, 16)
DATEINAME = "Beispiel Titel.mp4"
INHALT = b"\x00\x00\x00\x18ftypmp42 winziges Testvideo"
TAKT = 5.0

SCHNITTE = [{"id": "s1", "src_in_frame": 0, "src_out_frame_exclusive": 90}, {"id": "s2", "src_in_frame": 90,
            "src_out_frame_exclusive": 240}, {"id": "s3", "src_in_frame": 240, "src_out_frame_exclusive": 300},
            {"id": "s4", "src_in_frame": 300, "src_out_frame_exclusive": 600}]
SEGMENTE = [
    {"start_frame": 0, "end_frame": 280, "text": " ".join(["wort"] * 20)},
    {"start_frame": 280, "end_frame": 600, "text": "  ".join(["satz"] * 30) + "\n"},
]
LAUF = "lauf-1"                                   # die Kennung, die FakeClient.auswertung_starten liefert
DIAGNOSE_OK = {"scene": {"status": "ok"}, "asr": {"status": "ok"}}
OK = {"id": LAUF, "status": "succeeded", "diagnostics": DIAGNOSE_OK}
LAURA_GEMESSEN = {"projekt_id": "p1", "auswertung_id": LAUF, "stufen": dict(STUFEN)}
LAEUFT = {"id": LAUF, "status": "running", "diagnostics": {}}
ASSET = {"rate_num": 30, "rate_den": 1, "duration_frames": 600}


class FakeClient:
    """Dieselben Methoden wie ``LauraClient``. Listen werden der Reihe nach abgegeben, der letzte Wert bleibt stehen.
    Ein Wert, der eine Ausnahme ist, wird geworfen."""

    def __init__(self, *, phasen: list | None = None, laeufe: list | None = None, schnitte: object = None,
                 transkript: object = None, asset: object = None, bilder: dict[int, object] | None = None,
                 fehler: dict[str, Exception] | None = None) -> None:
        self.phasen = list(phasen if phasen is not None else ["queued", "ready"])
        self.laeufe = list(laeufe if laeufe is not None else [None, LAEUFT, OK])
        self.schnitte_wert = SCHNITTE if schnitte is None else schnitte
        self.transkript_wert = SEGMENTE if transkript is None else transkript
        self.asset_wert = dict(ASSET) if asset is None else asset
        self.bilder = bilder or {}
        self.fehler = fehler or {}
        self.aufrufe: list[tuple[str, tuple, dict]] = []

    def _ruf(self, name: str, *argumente: object, **benannt: object) -> None:
        self.aufrufe.append((name, argumente, benannt))
        if name in self.fehler:
            raise self.fehler[name]

    @staticmethod
    def _naechster(liste: list) -> object:
        wert = liste.pop(0) if len(liste) > 1 else liste[0]
        if isinstance(wert, BaseException):
            raise wert
        return wert

    def namen(self) -> list[str]:
        return [name for name, _, _ in self.aufrufe]

    def erreichbar(self) -> None:
        self._ruf("erreichbar")

    def projekt_sichern(self, name: str) -> str:
        self._ruf("projekt_sichern", name)
        return "p1"

    def importieren(self, projekt_id: str, datei: Path, anzeige: str) -> str:
        self._ruf("importieren", projekt_id, datei, anzeige=anzeige)
        return "a1"

    def import_stand(self, asset_id: str) -> object:
        self._ruf("import_stand", asset_id)
        phase = self._naechster(self.phasen)
        return {"phase": phase, "error": None} if isinstance(phase, str) else phase

    def asset(self, asset_id: str) -> object:
        self._ruf("asset", asset_id)
        return self.asset_wert

    def auswertung_starten(self, asset_id: str) -> str:
        self._ruf("auswertung_starten", asset_id)
        return LAUF

    def auswertung(self, asset_id: str) -> object:
        self._ruf("auswertung", asset_id)
        return self._naechster(self.laeufe)

    def schnitte(self, asset_id: str) -> object:
        self._ruf("schnitte", asset_id)
        return self.schnitte_wert

    def transkript(self, asset_id: str) -> object:
        self._ruf("transkript", asset_id)
        return self.transkript_wert

    def bild(self, asset_id: str, frame: int) -> object:
        self._ruf("bild", asset_id, frame)
        if frame in self.bilder:
            return self.bilder[frame]
        return b"\xff\xd8\xff\xe0" + f"bild {frame}".encode()


class Uhr:
    """Zaehlt je Aufruf um ``takt`` weiter; der erste Aufruf gibt 0."""

    def __init__(self, takt: float = TAKT) -> None:
        self.takt = takt
        self.jetzt = -takt

    def __call__(self) -> float:
        self.jetzt += self.takt
        return self.jetzt


class Schlafen:
    def __init__(self) -> None:
        self.aufrufe: list[float] = []

    def __call__(self, sekunden: float) -> None:
        self.aufrufe.append(sekunden)


def _eintrag(wurzel: Path) -> Path:
    eingang = ablage.eingang_ordner(wurzel)
    eingang.mkdir(parents=True, exist_ok=True)
    datei = eingang / DATEINAME
    datei.write_bytes(INHALT)
    return aus_datei(datei, rechte="eigenes Video", wurzel=wurzel, heute=HEUTE)


def _quelle(ordner: Path) -> dict:
    return json.loads((ordner / "quelle.json").read_text(encoding="utf-8"))


def _quelle_setzen(ordner: Path, **felder: object) -> None:
    quelle = _quelle(ordner)
    quelle.update(felder)
    (ordner / "quelle.json").write_text(json.dumps(quelle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _messen(ordner: Path, client: FakeClient, **benannt: object) -> dict:
    benannt.setdefault("takt_s", TAKT)
    benannt.setdefault("schlafen", Schlafen())
    benannt.setdefault("uhr", Uhr(float(benannt["takt_s"])))  # type: ignore[arg-type]
    return messen(ordner, client, **benannt)  # type: ignore[arg-type]


def _scheitert(ordner: Path, client: FakeClient, **benannt: object) -> str:
    with pytest.raises(MessFehler) as fehler:
        _messen(ordner, client, **benannt)
    assert type(fehler.value) is MessFehler
    satz = str(fehler.value)
    assert satz and "\n" not in satz and DATEINAME not in satz and str(ordner.parent) not in satz
    return satz


def _bilddateien(ordner: Path) -> list[str]:
    return sorted(p.name for p in (ordner / "bilder").iterdir())


def _ohne_wegwerf(ordner: Path) -> None:
    reste = [p for p in ordner.rglob("*") if p.name.startswith(".") or p.suffix == ".tmp"]
    assert reste == []


# --- Erfolg --------------------------------------------------------------------------------------------------------


def test_messen_schreibt_messung_bilder_und_quelle(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    client = FakeClient()
    schlafen = Schlafen()
    ergebnis = _messen(ordner, client, schlafen=schlafen)

    erwartet = messwerte(SCHNITTE, SEGMENTE, rate_num=30, rate_den=1, dauer_frames=600)
    assert {k: v for k, v in ergebnis.items() if k != "bilder"} == erwartet
    assert list(ergebnis) == [*erwartet, "bilder"]
    assert len(ergebnis["bilder"]) == 12
    szene_1 = [b for b in ergebnis["bilder"] if b["szene"] == 1]
    assert [b["frame"] for b in szene_1] == [22, 45, 67]
    assert ergebnis["bilder"][0] == {"datei": "bilder/szene-001-1.jpg", "szene": 1, "frame": 22, "sekunde": 0.73}
    assert (ordner / "bilder" / "szene-001-1.jpg").read_bytes() == b"\xff\xd8\xff\xe0bild 22"
    assert _bilddateien(ordner) == [f"szene-00{s}-{k}.jpg" for s in range(1, 5) for k in range(1, 4)]

    messung_text = (ordner / "messung.json").read_bytes().decode("utf-8")
    assert json.loads(messung_text) == ergebnis
    transkript_text = (ordner / "transkript.json").read_bytes().decode("utf-8")
    assert json.loads(transkript_text) == [
        {"ab_s": 0.0, "bis_s": 9.33, "text": " ".join(["wort"] * 20)},
        {"ab_s": 9.33, "bis_s": 20.0, "text": " ".join(["satz"] * 30)},
    ]
    for text in (messung_text, transkript_text):
        assert text.endswith("}\n") or text.endswith("]\n")
        assert "\r" not in text and str(tmp_path) not in text and DATEINAME not in text

    quelle = _quelle(ordner)
    assert quelle["auswertung"] == "gemessen"
    assert quelle["laura"]["asset_id"] == "a1"
    assert "fehler" not in quelle
    assert client.namen()[:5] == ["erreichbar", "projekt_sichern", "importieren", "import_stand", "import_stand"]
    assert "auswertung_starten" in client.namen()
    assert schlafen.aufrufe and set(schlafen.aufrufe) == {TAKT}
    _ohne_wegwerf(ordner)


def test_anzeige_ist_kuerzel(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    client = FakeClient()
    _messen(ordner, client)
    projekt = [a for n, a, _ in client.aufrufe if n == "projekt_sichern"]
    assert projekt == [(PROJEKT_NAME,)]
    assert PROJEKT_NAME == "Video-Skills Messung (Test)"
    (projekt_id, datei), benannt = next((a, b) for n, a, b in client.aufrufe if n == "importieren")
    assert benannt == {"anzeige": "erklaer-001 (Messung)"}
    assert isinstance(projekt_id, str) and isinstance(benannt["anzeige"], str)
    assert isinstance(datei, Path) and datei.name == "video.mp4"


def test_bilder_obergrenze() -> None:
    vier = [{"src_in_frame": i * 100, "src_out_frame_exclusive": (i + 1) * 100} for i in range(4)]
    zehn = [{"src_in_frame": i * 100, "src_out_frame_exclusive": (i + 1) * 100} for i in range(10)]
    assert bild_frames(vier, 3, 6) == [(1, 1, 50), (2, 1, 150), (3, 1, 250), (4, 1, 350)]
    assert len(bild_frames(zehn, 3, 6)) == 6
    assert [s for s, _, _ in bild_frames(zehn, 3, 6)] == [1, 2, 3, 4, 5, 6]
    assert bild_frames(SCHNITTE, BILDER_JE_SZENE, BILDER_MAX)[:3] == [(1, 1, 22), (1, 2, 45), (1, 3, 67)]
    assert (BILDER_JE_SZENE, BILDER_MAX) == (3, 60)


@pytest.mark.parametrize("schnitte, je_szene, hoechstens", [
    ([], 3, 60),
    (SCHNITTE, 0, 60),
    (SCHNITTE, -1, 60),
    (SCHNITTE, 3, 0),
    (SCHNITTE, 3, -5),
    (SCHNITTE, True, 60),
    (SCHNITTE, 3, 6.0),
    ("keine liste", 3, 60),
])
def test_bild_frames_ohne_bilder(schnitte: object, je_szene: object, hoechstens: object) -> None:
    assert bild_frames(schnitte, je_szene, hoechstens) == []  # type: ignore[arg-type]


def test_bild_frames_kurze_schnitte_ohne_doppelte() -> None:
    kurz = [{"src_in_frame": 10, "src_out_frame_exclusive": 11}, {"src_in_frame": 20, "src_out_frame_exclusive": 22},
            {"src_in_frame": 30, "src_out_frame_exclusive": 60}]
    assert bild_frames(kurz, 3, 60) == [(1, 1, 10), (2, 1, 20), (2, 2, 21), (3, 1, 37), (3, 2, 45), (3, 3, 52)]
    ueberlappend = [{"src_in_frame": 0, "src_out_frame_exclusive": 8}] * 2
    ergebnis = bild_frames(ueberlappend, 3, 60)
    assert len({f for _, _, f in ergebnis}) == len(ergebnis)
    for schnitte in (kurz, SCHNITTE, ueberlappend):
        for szene, _, frame in bild_frames(schnitte, 5, 60):
            geordnet = sorted(schnitte, key=lambda s: (s["src_in_frame"], s["src_out_frame_exclusive"]))
            schnitt = geordnet[szene - 1]
            assert schnitt["src_in_frame"] <= frame < schnitt["src_out_frame_exclusive"]


def test_bild_frames_ordnet_nach_anfang_und_uebergeht_kaputte() -> None:
    durcheinander = [SCHNITTE[2], "kein schnitt", SCHNITTE[0], {"src_in_frame": 5}, SCHNITTE[1], SCHNITTE[3]]
    assert bild_frames(durcheinander, 3, 60) == bild_frames(SCHNITTE, 3, 60)


def test_bekannte_phasen_und_zustaende_warten(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    client = FakeClient(phasen=["queued", "verifying", "probing", "ready"],
                        laeufe=[None, None, {"id": LAUF, "status": "queued"}, {"id": LAUF, "status": "irgendwas"},
                                OK])
    _messen(ordner, client)
    assert client.namen().count("import_stand") == 4
    assert _quelle(ordner)["auswertung"] == "gemessen"


def test_fehler_wird_bei_erfolg_entfernt(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    _quelle_setzen(ordner, auswertung="fehler", fehler="ein alter Satz")
    _messen(ordner, FakeClient())
    quelle = _quelle(ordner)
    assert quelle["auswertung"] == "gemessen" and "fehler" not in quelle


def test_transkript_wird_gesaeubert(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    segmente = [{"start_frame": 0, "end_frame": 30, "text": "eins\x1b[31m zwei\nDrei vier‮Fünf\ud800"}]
    _messen(ordner, FakeClient(transkript=segmente))
    transkript = json.loads((ordner / "transkript.json").read_text(encoding="utf-8"))
    assert transkript == [{"ab_s": 0.0, "bis_s": 1.0, "text": "eins [31m zwei Drei vier Fünf"}]
    assert "Fünf" in (ordner / "transkript.json").read_text(encoding="utf-8")


# --- Abbruch vor jedem Modell -------------------------------------------------------------------------------------


def test_laura_nicht_erreichbar_bricht_vor_allem_ab(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    client = FakeClient(fehler={"erreichbar": LauraFehler("Laura ist nicht erreichbar (ConnectionRefusedError).")})
    satz = _scheitert(ordner, client)
    assert satz == "Laura ist nicht erreichbar (ConnectionRefusedError)."
    assert client.namen() == ["erreichbar"]
    quelle = _quelle(ordner)
    assert quelle["auswertung"] == "fehler" and quelle["fehler"] == satz
    assert "laura" not in quelle
    assert not (ordner / "messung.json").exists()


@pytest.mark.parametrize("laeufe, transkript", [
    pytest.param([{"id": LAUF, "status": "succeeded", "diagnostics": {"scene": {"status": "ok"}, "asr": {"status": "skipped"}}}],
                 SEGMENTE, id="asr-skipped"),
    pytest.param([{"id": LAUF, "status": "succeeded", "diagnostics": {"scene": {"status": "ok"}}}], SEGMENTE, id="asr-fehlt"),
    pytest.param([{"id": LAUF, "status": "succeeded", "diagnostics": {"scene": {"status": "ok"}, "asr": "ok"}}], SEGMENTE,
                 id="asr-kein-objekt"),
    pytest.param([OK], [], id="leer"),
    pytest.param([OK], [{"start_frame": 0, "end_frame": 30, "text": "  \n "}], id="nur-leerzeichen"),
])
def test_ohne_transkript_bricht_ab(tmp_path: Path, laeufe: list, transkript: list) -> None:
    ordner = _eintrag(tmp_path)
    client = FakeClient(laeufe=laeufe, transkript=transkript)
    satz = _scheitert(ordner, client)
    assert "kein Transkript" in satz
    assert _quelle(ordner)["auswertung"] == "fehler"
    assert not (ordner / "messung.json").exists() and not (ordner / "transkript.json").exists()
    assert "bild" not in client.namen()


@pytest.mark.parametrize("laeufe, schnitte", [
    pytest.param([OK], [{"src_in_frame": 0, "src_out_frame_exclusive": 600, "method": "whole"}], id="ganzer"),
    pytest.param([OK], [], id="leer"),
    pytest.param([{"id": LAUF, "status": "succeeded", "diagnostics": {"scene": {"status": "failed"}, "asr": {"status": "ok"}}}],
                 SCHNITTE, id="scene-failed"),
])
def test_nur_ganzer_schnitt_ist_kein_schnitt(tmp_path: Path, laeufe: list, schnitte: list) -> None:
    ordner = _eintrag(tmp_path)
    satz = _scheitert(ordner, FakeClient(laeufe=laeufe, schnitte=schnitte))
    assert "keine Schnitte gefunden" in satz
    assert _quelle(ordner)["auswertung"] == "fehler"
    assert not (ordner / "messung.json").exists()


def test_ein_echter_schnitt_reicht(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    ergebnis = _messen(ordner, FakeClient(schnitte=[{"src_in_frame": 0, "src_out_frame_exclusive": 600,
                                                      "method": "content"}]))
    assert ergebnis["szenen"] == 1 and len(ergebnis["bilder"]) == 3


@pytest.mark.parametrize("phase", ["error", "cancelled"])
def test_import_fehler(tmp_path: Path, phase: str) -> None:
    ordner = _eintrag(tmp_path)
    client = FakeClient(phasen=["queued", {"phase": phase, "error": "boom"}])
    satz = _scheitert(ordner, client)
    assert satz == "Laura konnte das Video nicht einlesen (boom)."
    quelle = _quelle(ordner)
    assert quelle["auswertung"] == "fehler" and quelle["fehler"] == satz
    assert quelle["laura"]["asset_id"] == "a1"
    assert "auswertung_starten" not in client.namen()


def test_fremder_fehlertext_wird_gekuerzt_und_gesaeubert(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    fremd = "Zeile eins\nZeile\x00zwei\x1b " + "x" * 500
    satz = _scheitert(ordner, FakeClient(phasen=[{"phase": "error", "error": fremd}]))
    innen = satz[len("Laura konnte das Video nicht einlesen ("):-len(").")]
    assert len(innen) == 200
    assert innen.startswith("Zeile eins Zeile zwei x")
    assert all(z.isprintable() for z in satz)
    assert _quelle(ordner)["fehler"] == satz


def test_laura_satz_wird_gesaeubert(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    fehler = LauraFehler("Laura antwortet 500 auf GET /assets/{id}/shots: kaputt\r\nweiter\x07")
    satz = _scheitert(ordner, FakeClient(fehler={"schnitte": fehler}))
    assert satz == "Laura antwortet 500 auf GET /assets/{id}/shots: kaputt weiter"


def test_auswertung_failed(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    gescheitert = {"id": LAUF, "status": "failed",
                   "diagnostics": {"asr": {"status": "failed"}, "scene": {"status": "ok"}}}
    satz = _scheitert(ordner, FakeClient(laeufe=[None, LAEUFT, gescheitert]))
    assert satz.startswith("Laura konnte das Video nicht auswerten (") and satz.endswith(").")
    assert "asr: failed" in satz
    assert _quelle(ordner)["auswertung"] == "fehler"


def test_zeitlimit(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    schlafen = Schlafen()
    client = FakeClient(phasen=["queued"])
    satz = _scheitert(ordner, client, zeitlimit_s=10, schlafen=schlafen)
    assert "nicht in 10 Sekunden" in satz
    assert schlafen.aufrufe == [TAKT]
    assert client.namen().count("import_stand") == 2
    assert _quelle(ordner)["auswertung"] == "fehler"


def test_zeitlimit_der_auswertung(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    satz = _scheitert(ordner, FakeClient(laeufe=[None, LAEUFT]), zeitlimit_s=12.5)
    assert satz.startswith("Laura hat ") and "nicht in 12.5 Sekunden" in satz


# --- Welcher Lauf zaehlt -------------------------------------------------------------------------------------------
# "Letzter Lauf" kann bei Laura eine Weile ein aelterer sein: ein neuer Lauf hat bis zum Start keine Startzeit. Nach
# einem Start zaehlt deshalb nur ein Lauf mit der gelieferten Kennung; ein laufender Lauf wird abgewartet, nie ein
# zweiter gestartet.


def _lauf(kennung: object, status: str, diagnose: dict | None = None) -> dict:
    return {"id": kennung, "status": status, "diagnostics": DIAGNOSE_OK if diagnose is None else diagnose}


def test_alter_gescheiterter_lauf_nach_dem_start_zaehlt_nicht(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    alt = _lauf("lauf-alt", "failed", {"asr": {"status": "failed"}})
    client = FakeClient(laeufe=[alt, alt, alt, LAEUFT, OK])
    _messen(ordner, client)
    assert client.namen().count("auswertung_starten") == 1
    assert client.namen().count("auswertung") == 5
    assert _quelle(ordner)["auswertung"] == "gemessen"


def test_laufender_lauf_wird_abgewartet_nicht_neu_gestartet(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    laeuft = _lauf("lauf-da", "running", {})
    client = FakeClient(laeufe=[laeuft, laeuft, _lauf("lauf-da", "succeeded")])
    _messen(ordner, client)
    assert "auswertung_starten" not in client.namen()
    assert _quelle(ordner)["auswertung"] == "gemessen"


@pytest.mark.parametrize("status", ["queued", "irgendwas"])
def test_wartender_lauf_wird_ebenso_abgewartet(tmp_path: Path, status: str) -> None:
    ordner = _eintrag(tmp_path)
    client = FakeClient(laeufe=[_lauf("lauf-da", status, {}), _lauf("lauf-da", "succeeded")])
    _messen(ordner, client)
    assert "auswertung_starten" not in client.namen()


def test_gescheiterter_letzter_lauf_startet_genau_einmal(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    client = FakeClient(laeufe=[_lauf("lauf-alt", "failed", {}), LAEUFT, OK])
    _messen(ordner, client)
    assert client.namen().count("auswertung_starten") == 1
    assert _quelle(ordner)["auswertung"] == "gemessen"


@pytest.mark.parametrize("kennung", [None, 7, "lauf-fremd"])
def test_nach_dem_start_zaehlt_nur_die_eigene_kennung(tmp_path: Path, kennung: object) -> None:
    ordner = _eintrag(tmp_path)
    client = FakeClient(laeufe=[None, _lauf(kennung, "succeeded")])
    satz = _scheitert(ordner, client, zeitlimit_s=20)
    assert satz == "Laura hat die Auswertung nicht in 20 Sekunden abgeschlossen."
    assert client.namen().count("auswertung_starten") == 1
    assert "transkript" not in client.namen()
    assert _quelle(ordner)["auswertung"] == "fehler"
    assert not (ordner / "messung.json").exists()


def test_fremder_gescheiterter_lauf_nach_dem_start_ist_kein_fehlschlag(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    satz = _scheitert(ordner, FakeClient(laeufe=[None, _lauf("lauf-fremd", "failed", {})]), zeitlimit_s=20)
    assert "nicht in 20 Sekunden" in satz and "nicht auswerten" not in satz


def test_laufender_lauf_ohne_kennung_wird_nicht_geraten(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    client = FakeClient(laeufe=[_lauf(None, "running", {}), _lauf(None, "succeeded")])
    satz = _scheitert(ordner, client)
    assert "Kennung" in satz
    assert "auswertung_starten" not in client.namen()
    assert client.namen().count("auswertung") == 1
    assert _quelle(ordner)["auswertung"] == "fehler"


def test_laufender_lauf_wird_von_einem_anderen_verdeckt(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    da = _lauf("lauf-da", "running", {})
    anderer = _lauf("lauf-anderer", "succeeded")
    client = FakeClient(laeufe=[da, anderer, anderer, _lauf("lauf-da", "succeeded")])
    _messen(ordner, client)
    assert "auswertung_starten" not in client.namen()
    assert client.namen().count("auswertung") == 4
    assert _quelle(ordner)["auswertung"] == "gemessen"
    _scheitert(ordner, FakeClient(phasen=["ready"], laeufe=[da, anderer]), zeitlimit_s=20)


# --- Zweiter Lauf -------------------------------------------------------------------------------------------------


def test_zweiter_lauf_importiert_nicht_neu(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    _quelle_setzen(ordner, laura={**LAURA_GEMESSEN, "asset_id": "a1"})
    client = FakeClient(phasen=["ready"], laeufe=[OK])
    _messen(ordner, client)
    assert "importieren" not in client.namen()
    assert "auswertung_starten" not in client.namen()
    assert {a for n, a, _ in client.aufrufe if n == "import_stand"} == {("a1",)}
    assert _quelle(ordner)["auswertung"] == "gemessen"


@pytest.mark.parametrize("laura", [
    {"asset_id": "a1", "projekt_id": "p1"},
    {**LAURA_GEMESSEN, "asset_id": "a1", "stufen": {**STUFEN, "model": "base"}},
    {**LAURA_GEMESSEN, "asset_id": "a1", "auswertung_id": "lauf-alt"},
], ids=["ohne_vermerk", "andere_einstellungen", "fremder_lauf"])
def test_fertiger_lauf_mit_anderen_einstellungen_wird_neu_ausgewertet(tmp_path: Path, laura: dict) -> None:
    ordner = _eintrag(tmp_path)
    _quelle_setzen(ordner, laura=laura)
    alt = _lauf(LAUF if laura.get("auswertung_id") != "lauf-alt" else "lauf-anderer", "succeeded")
    client = FakeClient(phasen=["ready"], laeufe=[alt, LAEUFT, OK])
    _messen(ordner, client)
    assert client.namen().count("auswertung_starten") == 1
    assert "importieren" not in client.namen()
    assert _quelle(ordner)["laura"] == {**LAURA_GEMESSEN, "asset_id": "a1"}


def test_gescheiterter_start_vermerkt_keine_einstellungen(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    laura = {"asset_id": "a1", "projekt_id": "p1"}
    _quelle_setzen(ordner, laura=laura)
    _scheitert(ordner, FakeClient(phasen=["ready"], laeufe=[OK],
                                  fehler={"auswertung_starten": LauraFehler("Laura antwortet 500")}))
    assert _quelle(ordner)["laura"] == laura


@pytest.mark.parametrize("methode", ["import_stand", "asset"])
def test_zweiter_lauf_laura_kennt_das_video_nicht_mehr(tmp_path: Path, methode: str) -> None:
    ordner = _eintrag(tmp_path)
    _quelle_setzen(ordner, laura={**LAURA_GEMESSEN, "asset_id": "a-alt"})
    muster = "/assets/{id}/import-status" if methode == "import_stand" else "/assets/{id}"
    fehler = LauraFehler(f"Laura antwortet 404 auf GET {muster}: nicht gefunden")
    client = FakeClient(phasen=["ready"], laeufe=[OK], fehler={methode: fehler})
    satz = _scheitert(ordner, client)
    assert "kennt das Video nicht mehr" in satz and "den Eintrag laura in quelle.json entfernen" in satz
    assert "importieren" not in client.namen()
    quelle = _quelle(ordner)
    assert quelle["laura"] == {**LAURA_GEMESSEN, "asset_id": "a-alt"}
    assert quelle["auswertung"] == "fehler"


def test_404_im_rumpf_eines_anderen_fehlers_ist_kein_unbekanntes_video(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    fehler = LauraFehler("Laura antwortet 500 auf GET /assets/{id}/import-status: Fehler 404 im Speicher")
    satz = _scheitert(ordner, FakeClient(fehler={"import_stand": fehler}))
    assert "kennt das Video nicht mehr" not in satz


@pytest.mark.parametrize("laura", [{"projekt_id": "p1"}, {"asset_id": ""}, {"asset_id": 7}, "a1", ["a1"]])
def test_unbrauchbare_laura_angabe_wird_nicht_still_ersetzt(tmp_path: Path, laura: object) -> None:
    ordner = _eintrag(tmp_path)
    _quelle_setzen(ordner, laura=laura)
    client = FakeClient()
    satz = _scheitert(ordner, client)
    assert "laura" in satz
    assert "importieren" not in client.namen()
    assert _quelle(ordner)["laura"] == laura


def test_alte_bilder_werden_ersetzt_andere_dateien_bleiben(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    _messen(ordner, FakeClient())
    assert len(_bilddateien(ordner)) == 12
    (ordner / "bilder" / "notiz.txt").write_text("bleibt", encoding="utf-8")
    (ordner / "bilder" / "szene-001-1.png").write_bytes(b"bleibt")
    (ordner / "bilder" / "szene-01-1.jpg").write_bytes(b"bleibt")
    _messen(ordner, FakeClient(phasen=["ready"], laeufe=[OK]), bilder_max=4)
    assert _bilddateien(ordner) == ["notiz.txt", "szene-001-1.jpg", "szene-001-1.png", "szene-002-1.jpg",
                                    "szene-003-1.jpg", "szene-004-1.jpg", "szene-01-1.jpg"]
    assert len(json.loads((ordner / "messung.json").read_text(encoding="utf-8"))["bilder"]) == 4


def test_fehllauf_nach_erfolg_entfernt_alte_messung(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    _messen(ordner, FakeClient())
    assert (ordner / "messung.json").exists()
    assert (ordner / "transkript.json").exists()
    _scheitert(ordner, FakeClient(phasen=["ready"], laeufe=[OK], transkript=[]))
    assert not (ordner / "messung.json").exists()
    assert not (ordner / "transkript.json").exists()
    quelle = _quelle(ordner)
    assert quelle["auswertung"] == "fehler" and quelle["laura"]["asset_id"] == "a1"


def test_fehllauf_vor_jeder_anfrage_entfernt_alte_ergebnisse(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    _messen(ordner, FakeClient())
    _quelle_setzen(ordner, laura={"projekt_id": "p1"})          # unbrauchbar: Abbruch vor jeder Anfrage
    client = FakeClient()
    _scheitert(ordner, client)
    assert client.namen() == []
    assert not (ordner / "messung.json").exists() and not (ordner / "transkript.json").exists()


def test_transkript_als_ordner_bricht_vor_laura_ab(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    (ordner / "transkript.json").mkdir()
    client = FakeClient()
    assert "transkript.json" in _scheitert(ordner, client)
    assert client.namen() == []


# --- Falsche Formen sind MessFehler ------------------------------------------------------------------------------


@pytest.mark.parametrize("aenderung", [
    pytest.param({"laeufe": [{"status": "succeeded", "diagnostics": "ok"}]}, id="diagnose-kein-objekt"),
    pytest.param({"laeufe": ["fertig"]}, id="lauf-kein-objekt"),
    pytest.param({"laeufe": [{"status": 3}]}, id="status-keine-zahl"),
    pytest.param({"phasen": ["queued", 42]}, id="stand-kein-objekt"),
    pytest.param({"phasen": [{"phase": None}]}, id="phase-fehlt"),
    pytest.param({"schnitte": [{"src_in_frame": 0}]}, id="schnitt-ohne-ende"),
    pytest.param({"schnitte": [{"src_in_frame": 90, "src_out_frame_exclusive": 30}]}, id="schnitt-rueckwaerts"),
    pytest.param({"schnitte": ["s1"]}, id="schnitt-kein-objekt"),
    pytest.param({"schnitte": {"s1": 1}}, id="schnitte-keine-liste"),
    pytest.param({"transkript": [{"start_frame": 0, "end_frame": 30}]}, id="segment-ohne-text"),
    pytest.param({"transkript": [{"start_frame": 0, "end_frame": 30, "text": 5}]}, id="segment-text-zahl"),
    pytest.param({"transkript": [{"text": "hallo"}]}, id="segment-ohne-frames"),
    pytest.param({"transkript": [{"start_frame": 30, "end_frame": 0, "text": "hallo"}]}, id="segment-rueckwaerts"),
    pytest.param({"transkript": "hallo"}, id="transkript-kein-objekt"),
    pytest.param({"bilder": {22: b"\x89PNG"}}, id="bild-kein-jpeg"),
    pytest.param({"bilder": {22: "\xff\xd8"}}, id="bild-text"),
    pytest.param({"bilder": {22: b"\xff\xd8" + b"0" * (4 * 1024 * 1024)}}, id="bild-zu-gross"),
    pytest.param({"asset": {"rate_num": None, "rate_den": None, "duration_frames": None}}, id="rate-fehlt"),
    pytest.param({"asset": {"rate_num": 0, "rate_den": 1, "duration_frames": 600}}, id="messwerte-value-error"),
    pytest.param({"asset": "kein objekt"}, id="asset-kein-objekt"),
])
def test_falsche_formen_sind_messfehler(tmp_path: Path, aenderung: dict) -> None:
    ordner = _eintrag(tmp_path)
    satz = _scheitert(ordner, FakeClient(**aenderung))
    assert len(satz) < 400
    assert _quelle(ordner)["auswertung"] == "fehler"
    assert not (ordner / "messung.json").exists()
    assert [p for p in (ordner / "bilder").iterdir()] == []
    _ohne_wegwerf(ordner)


def test_transkript_grenzen(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    viele = [{"start_frame": i % 600, "end_frame": i % 600, "text": "wort"} for i in range(5001)]
    assert "Transkript" in _scheitert(ordner, FakeClient(transkript=viele))
    gross = [{"start_frame": 0, "end_frame": 600, "text": "wort " * (450 * 1024)}]
    assert "Transkript" in _scheitert(ordner, FakeClient(phasen=["ready"], laeufe=[OK], transkript=gross))
    grenze = [{"start_frame": i % 600, "end_frame": i % 600, "text": "wort"} for i in range(5000)]
    _messen(ordner, FakeClient(phasen=["ready"], laeufe=[OK], transkript=grenze))
    assert _quelle(ordner)["auswertung"] == "gemessen"


# --- Eintrag, Parameter, Schreiben --------------------------------------------------------------------------------


def test_eintrag_ohne_quelle(tmp_path: Path) -> None:
    ordner = ablage.katalog_ordner(tmp_path) / "erklaer-002"
    (ordner / "bilder").mkdir(parents=True)
    (ordner / "hingelegt.mp4").write_bytes(INHALT)
    client = FakeClient()
    satz = _scheitert(ordner, client)
    assert "quelle.json fehlt" in satz
    assert client.namen() == []
    assert not (ordner / "quelle.json").exists()


def test_eintrag_ohne_video(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    (ordner / "video.mp4").unlink()
    client = FakeClient()
    satz = _scheitert(ordner, client)
    assert "kein Video" in satz
    assert client.namen() == []
    quelle = _quelle(ordner)
    assert quelle["auswertung"] == "fehler" and quelle["fehler"] == satz


@pytest.mark.parametrize("benannt", [
    {"zeitlimit_s": 0}, {"zeitlimit_s": -1.0}, {"zeitlimit_s": float("nan")}, {"zeitlimit_s": float("inf")},
    {"zeitlimit_s": True}, {"zeitlimit_s": "10"}, {"zeitlimit_s": 10 ** 400},
    {"takt_s": 0}, {"takt_s": -5.0}, {"takt_s": float("nan")}, {"takt_s": None},
    {"bilder_je_szene": 0}, {"bilder_max": 0}, {"bilder_max": 6.0}, {"bilder_je_szene": False},
])
def test_unbrauchbare_parameter_vor_jeder_anfrage(tmp_path: Path, benannt: dict) -> None:
    ordner = _eintrag(tmp_path)
    client = FakeClient()
    schlafen = Schlafen()
    with pytest.raises(MessFehler):
        messen(ordner, client, schlafen=schlafen, uhr=Uhr(), **benannt)
    assert client.namen() == [] and schlafen.aufrufe == []
    assert _quelle(ordner)["auswertung"] == "offen"


def test_scheitert_das_vermerken_kommt_der_erste_satz(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ordner = _eintrag(tmp_path)

    def kaputt(ordner: Path, quelle: dict) -> None:
        raise KatalogFehler("erklaer-001: quelle.json nicht schreibbar (PermissionError).")

    monkeypatch.setattr(messen_modul, "quelle_schreiben", kaputt)
    client = FakeClient(fehler={"erreichbar": LauraFehler("Laura ist nicht erreichbar (TimeoutError).")})
    assert _scheitert(ordner, client) == "Laura ist nicht erreichbar (TimeoutError)."


def test_scheitert_die_letzte_quelle_ist_nichts_gemessen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ordner = _eintrag(tmp_path)
    echt = messen_modul.quelle_schreiben

    def nur_fehler(ziel: Path, quelle: dict) -> None:
        if quelle.get("auswertung") == "gemessen":
            raise KatalogFehler("erklaer-001: quelle.json nicht schreibbar (PermissionError).")
        echt(ziel, quelle)

    monkeypatch.setattr(messen_modul, "quelle_schreiben", nur_fehler)
    satz = _scheitert(ordner, FakeClient())
    assert "quelle.json nicht schreibbar" in satz
    assert not (ordner / "messung.json").exists() and not (ordner / "transkript.json").exists()
    quelle = eintrag_lesen(ordner)
    assert quelle["auswertung"] == "fehler" and quelle["laura"]["asset_id"] == "a1"


def test_messung_als_ordner_bricht_vor_laura_ab(tmp_path: Path) -> None:
    ordner = _eintrag(tmp_path)
    (ordner / "messung.json").mkdir()
    client = FakeClient()
    _scheitert(ordner, client)
    assert client.namen() == []
    assert _quelle(ordner)["auswertung"] == "fehler"


# --- Kein Netz, kein Prozess -----------------------------------------------------------------------------------------


def test_modul_spricht_nur_ueber_den_uebergebenen_client() -> None:
    quelltext = Path(messen_modul.__file__).read_text(encoding="utf-8")
    baum = ast.parse(quelltext)
    module: set[str] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            module |= {alias.name for alias in knoten.names}
        elif isinstance(knoten, ast.ImportFrom) and knoten.level == 0 and knoten.module:
            module.add(knoten.module)
    assert module <= {"__future__", "json", "math", "os", "re", "tempfile", "time", "unicodedata", "fractions",
                      "collections.abc", "pathlib", "typing", "spaces.video.regie.katalog.eintrag",
                      "spaces.video.regie.katalog.laura_client", "spaces.video.regie.katalog.messwerte"}, module
    klein = quelltext.lower()
    for verboten in ("urllib", "requests", "httpx", "http", "subprocess", "socket", "popen", "spawn", "system(",
                     "startfile", "exec", "eval(", "__import__", "importlib", "webbrowser", "asyncio", "ctypes",
                     "senden", "client_aus_umgebung", "environ", "getenv", ".env"):
        assert verboten not in klein, verboten
    schlaf_aufrufe = [k for k in ast.walk(baum) if isinstance(k, ast.Call) and isinstance(k.func, ast.Attribute)
                      and k.func.attr == "sleep"]
    assert schlaf_aufrufe == []
