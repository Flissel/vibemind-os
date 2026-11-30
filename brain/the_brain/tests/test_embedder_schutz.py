"""Schutzschalter im Einbettungs-Zugang (qdrant_kg.Embedder).

Befund 30.11.2026: Haengt der Einbettungsdienst, wartete JEDER Aufrufer seine vollen 30 s ab,
nacheinander. Ein Satz mit drei solchen Aufrufen brauchte so 27 bis 38 s. Nach dem ersten
Ausfall soll der Zugang fuer eine kurze Pause sofort absagen und danach mit EINEM Aufruf
pruefen, ob der Dienst wieder da ist.

Kein Netz: ``requests`` wird am Sitzungsobjekt ersetzt.
"""
from __future__ import annotations

import importlib.util
import sys
import threading
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

_BRAIN = Path(__file__).resolve().parents[1]
if str(_BRAIN) not in sys.path:
    sys.path.insert(0, str(_BRAIN))

_spec = importlib.util.spec_from_file_location("qdrant_kg_schutz", _BRAIN / "core" / "qdrant_kg.py")
_kg = importlib.util.module_from_spec(_spec)
sys.modules["qdrant_kg_schutz"] = _kg
_spec.loader.exec_module(_kg)


class _Uhr:
    def __init__(self) -> None:
        self.jetzt = 1000.0

    def __call__(self) -> float:
        return self.jetzt


def _antwort(vektor=None, vektoren=None):
    antwort = MagicMock()
    antwort.raise_for_status.return_value = None
    antwort.json.return_value = {"vector": vektor} if vektoren is None else {"vectors": vektoren}
    return antwort


def _gut():
    return _antwort(vektor=[0.1] * _kg.SEMANTIC_DIM)


@pytest.fixture
def zugang(monkeypatch):
    monkeypatch.delenv("EMBEDDING_EINZEL_ZEIT_S", raising=False)
    monkeypatch.delenv("EMBEDDING_PAUSE_S", raising=False)
    monkeypatch.delenv("EMBEDDING_HTTP_TIMEOUT", raising=False)
    _kg.Embedder._instance = None
    uhr = _Uhr()
    embedder = _kg.Embedder()
    embedder._uhr = uhr
    return embedder, uhr


def test_einzelner_aufruf_wartet_kuerzer_als_ein_stapel(zugang):
    embedder, _ = zugang
    embedder._session.post = MagicMock(return_value=_gut())
    embedder.encode("a")
    einzeln = embedder._session.post.call_args.kwargs["timeout"]
    embedder._session.post = MagicMock(return_value=_antwort(vektoren=[[0.1] * _kg.SEMANTIC_DIM]))
    embedder.encode_batch(["a"])
    stapel = embedder._session.post.call_args.kwargs["timeout"]
    # (Aufbau, Lesen): der Aufbau ist kurz, das Lesen beim Einzelaufruf kuerzer als beim Stapel.
    assert einzeln[0] <= 3.0 and stapel[0] <= 3.0
    assert einzeln[1] == 8.0
    assert stapel[1] == 30.0


def test_zeiten_kommen_aus_der_umgebung(monkeypatch):
    monkeypatch.setenv("EMBEDDING_EINZEL_ZEIT_S", "2.5")
    monkeypatch.setenv("EMBEDDING_PAUSE_S", "7")
    monkeypatch.setenv("EMBEDDING_HTTP_TIMEOUT", "12")
    _kg.Embedder._instance = None
    embedder = _kg.Embedder()
    assert embedder._zeit_einzeln == 2.5
    assert embedder._pause_s == 7.0
    assert embedder._timeout == 12.0


def test_unlesbare_umgebung_faellt_auf_die_vorgabe(monkeypatch):
    monkeypatch.setenv("EMBEDDING_EINZEL_ZEIT_S", "viel")
    monkeypatch.setenv("EMBEDDING_PAUSE_S", "")
    _kg.Embedder._instance = None
    embedder = _kg.Embedder()
    assert embedder._zeit_einzeln == 8.0
    assert embedder._pause_s == 20.0


def test_erster_ausfall_wirft_den_urspruenglichen_fehler(zugang):
    embedder, _ = zugang
    embedder._session.post = MagicMock(side_effect=requests.exceptions.ReadTimeout("zu spaet"))
    with pytest.raises(requests.exceptions.ReadTimeout):
        embedder.encode("a")


def test_nach_einem_ausfall_wird_in_der_pause_nicht_mehr_gefragt(zugang):
    embedder, uhr = zugang
    embedder._session.post = MagicMock(side_effect=requests.exceptions.ReadTimeout("zu spaet"))
    with pytest.raises(requests.exceptions.ReadTimeout):
        embedder.encode("a")
    uhr.jetzt += 5.0
    with pytest.raises(_kg.EinbettenGestoert):
        embedder.encode("b")
    with pytest.raises(_kg.EinbettenGestoert):
        embedder.encode_batch(["c", "d"])
    assert embedder._session.post.call_count == 1
    assert embedder.stand()["uebersprungen"] == 2


def test_die_absage_ist_ein_runtime_error(zugang):
    # Die Aufrufer fangen breit ab; die Absage darf dort nicht durchrutschen.
    assert issubclass(_kg.EinbettenGestoert, RuntimeError)


@pytest.mark.parametrize("fehler", [
    requests.exceptions.ConnectTimeout("kein Aufbau"),
    requests.exceptions.ConnectionError("weg"),
])
def test_auch_verbindungsfehler_oeffnen_die_pause(zugang, fehler):
    embedder, _ = zugang
    embedder._session.post = MagicMock(side_effect=fehler)
    with pytest.raises(type(fehler)):
        embedder.encode("a")
    with pytest.raises(_kg.EinbettenGestoert):
        embedder.encode("b")


def test_antwort_5xx_oeffnet_die_pause(zugang):
    embedder, _ = zugang
    schlecht = MagicMock()
    schlecht.status_code = 502
    schlecht.raise_for_status.side_effect = requests.exceptions.HTTPError("502", response=schlecht)
    embedder._session.post = MagicMock(return_value=schlecht)
    with pytest.raises(requests.exceptions.HTTPError):
        embedder.encode("a")
    with pytest.raises(_kg.EinbettenGestoert):
        embedder.encode("b")


def test_antwort_4xx_oeffnet_die_pause_nicht(zugang):
    # Ein abgelehnter Text sagt nichts ueber den Zustand des Dienstes.
    embedder, _ = zugang
    schlecht = MagicMock()
    schlecht.status_code = 422
    schlecht.raise_for_status.side_effect = requests.exceptions.HTTPError("422", response=schlecht)
    embedder._session.post = MagicMock(return_value=schlecht)
    with pytest.raises(requests.exceptions.HTTPError):
        embedder.encode("a")
    embedder._session.post = MagicMock(return_value=_gut())
    assert len(embedder.encode("b")) == _kg.SEMANTIC_DIM


def test_falsche_breite_oeffnet_die_pause_nicht(zugang):
    embedder, _ = zugang
    embedder._session.post = MagicMock(return_value=_antwort(vektor=[0.1, 0.2]))
    with pytest.raises(RuntimeError):
        embedder.encode("a")
    embedder._session.post = MagicMock(return_value=_gut())
    assert len(embedder.encode("b")) == _kg.SEMANTIC_DIM


def test_nach_der_pause_prueft_ein_aufruf_und_oeffnet_wieder(zugang):
    embedder, uhr = zugang
    embedder._session.post = MagicMock(side_effect=requests.exceptions.ReadTimeout("zu spaet"))
    with pytest.raises(requests.exceptions.ReadTimeout):
        embedder.encode("a")
    uhr.jetzt += 20.5
    embedder._session.post = MagicMock(return_value=_gut())
    assert len(embedder.encode("b")) == _kg.SEMANTIC_DIM
    assert len(embedder.encode("c")) == _kg.SEMANTIC_DIM
    assert embedder._session.post.call_count == 2
    assert embedder.stand()["gestoert"] is False


def test_scheitert_die_pruefung_beginnt_die_pause_neu(zugang):
    embedder, uhr = zugang
    embedder._session.post = MagicMock(side_effect=requests.exceptions.ReadTimeout("zu spaet"))
    with pytest.raises(requests.exceptions.ReadTimeout):
        embedder.encode("a")
    uhr.jetzt += 20.5
    with pytest.raises(requests.exceptions.ReadTimeout):
        embedder.encode("b")
    uhr.jetzt += 1.0
    with pytest.raises(_kg.EinbettenGestoert):
        embedder.encode("c")
    assert embedder._session.post.call_count == 2


def test_waehrend_der_pruefung_fragt_kein_zweiter(zugang):
    embedder, uhr = zugang
    embedder._session.post = MagicMock(side_effect=requests.exceptions.ReadTimeout("zu spaet"))
    with pytest.raises(requests.exceptions.ReadTimeout):
        embedder.encode("a")
    uhr.jetzt += 20.5

    drin = threading.Event()
    weiter = threading.Event()

    def langsam(*_a, **_k):
        drin.set()
        weiter.wait(2.0)
        return _gut()

    embedder._session.post = MagicMock(side_effect=langsam)
    ergebnis: dict = {}
    faden = threading.Thread(target=lambda: ergebnis.setdefault("v", embedder.encode("pruefung")))
    faden.start()
    assert drin.wait(2.0)
    with pytest.raises(_kg.EinbettenGestoert):
        embedder.encode("zweiter")
    weiter.set()
    faden.join(2.0)
    assert len(ergebnis["v"]) == _kg.SEMANTIC_DIM
    assert embedder._session.post.call_count == 1


def _stapel_antwort(*_a, **k):
    return _antwort(vektoren=[[0.1] * _kg.SEMANTIC_DIM for _ in k["json"]["texts"]])


def test_ein_grosser_stapel_geht_in_teilen_hinaus(zugang):
    embedder, _ = zugang
    embedder._session.post = MagicMock(side_effect=_stapel_antwort)
    vektoren = embedder.encode_batch([f"text {i}" for i in range(40)])
    assert len(vektoren) == 40
    groessen = [len(aufruf.kwargs["json"]["texts"]) for aufruf in embedder._session.post.call_args_list]
    assert groessen == [16, 16, 8]


def test_ein_leerer_stapel_fragt_nicht(zugang):
    embedder, _ = zugang
    embedder._session.post = MagicMock(side_effect=_stapel_antwort)
    assert embedder.encode_batch([]) == []
    assert embedder._session.post.call_count == 0


def test_faellt_ein_teil_aus_wird_der_rest_nicht_mehr_geschickt(zugang):
    embedder, _ = zugang
    antworten = iter([_stapel_antwort(json={"texts": ["x"] * 16}), requests.exceptions.ReadTimeout("zu spaet")])

    def senden(*_a, **_k):
        naechste = next(antworten)
        if isinstance(naechste, Exception):
            raise naechste
        return naechste

    embedder._session.post = MagicMock(side_effect=senden)
    with pytest.raises(requests.exceptions.ReadTimeout):
        embedder.encode_batch([f"text {i}" for i in range(48)])
    assert embedder._session.post.call_count == 2


def test_liefert_der_dienst_zu_wenige_vektoren_ist_das_ein_fehler(zugang):
    embedder, _ = zugang
    embedder._session.post = MagicMock(return_value=_antwort(vektoren=[[0.1] * _kg.SEMANTIC_DIM]))
    with pytest.raises(RuntimeError):
        embedder.encode_batch(["a", "b"])


def test_stand_nennt_zaehler_und_restzeit(zugang):
    embedder, uhr = zugang
    embedder._session.post = MagicMock(return_value=_gut())
    embedder.encode("a")
    embedder._session.post = MagicMock(side_effect=requests.exceptions.ReadTimeout("zu spaet"))
    with pytest.raises(requests.exceptions.ReadTimeout):
        embedder.encode("b")
    uhr.jetzt += 4.0
    stand = embedder.stand()
    assert stand["ok"] == 1 and stand["fehler"] == 1
    assert stand["gestoert"] is True
    assert stand["pause_rest_s"] == 16.0
    assert stand["letzter_fehler"] == "ReadTimeout"
