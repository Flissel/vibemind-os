"""Tests fuer die lokalen Modelle der Wissenssuche (Einbetter und Nachsortierer, ONNX auf dem Prozessor).

Die Rechen-Tests laufen mit Attrappen fuer Sitzung und Tokenizer. Der Test mit den echten Modellen
laeuft nur, wenn ``WISSEN_TEST_E5`` und ``WISSEN_TEST_SORTIERER`` auf die Modell-Ordner zeigen.
"""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wissen_suche.einbetten import EingabeAbgelehnt, PcNichtErreichbar  # noqa: E402
from wissen_suche.lokal import (  # noqa: E402
    FakeNachsortierer,
    ModellFehlt,
    OnnxEinbetter,
    OnnxNachsortierer,
    nachsortieren,
)

DIM = 16
PAD = 1


class _Kodiert:
    def __init__(self, ids: list[int]) -> None:
        self.ids = ids


class _Eingabe:
    def __init__(self, name: str) -> None:
        self.name = name


class AttrappeTokenizer:
    """Ein Wort = eine Zahl ab 5; Paare werden mit der Trennzahl 2 verbunden."""

    def __init__(self) -> None:
        self.gesehen: list = []

    @staticmethod
    def _ids(text: str) -> list[int]:
        return [5 + sum(wort.encode("utf-8")) % 90 for wort in text.lower().split()]

    def encode_batch(self, eingaben):
        self.gesehen += list(eingaben)
        aus = []
        for e in eingaben:
            if isinstance(e, tuple):
                aus.append(_Kodiert(self._ids(e[0]) + [2] + self._ids(e[1])))
            else:
                aus.append(_Kodiert(self._ids(e)))
        return aus

    def token_to_id(self, token: str):
        return PAD if token == "<pad>" else None


class AttrappeEinbettSitzung:
    """Jede Zahl wird zu einem Einheitsvektor; Auffuell-Stellen bekommen absichtlich grosse Werte."""

    def __init__(self, dim: int = DIM, typen: bool = True) -> None:
        self.dim = dim
        self.typen = typen
        self.aufrufe: list[dict] = []

    def get_inputs(self):
        namen = ["input_ids", "attention_mask"] + (["token_type_ids"] if self.typen else [])
        return [_Eingabe(n) for n in namen]

    def run(self, _, feed):
        self.aufrufe.append(feed)
        ids = feed["input_ids"]
        h = np.zeros(ids.shape + (self.dim,), dtype=np.float32)
        for b in range(ids.shape[0]):
            for t in range(ids.shape[1]):
                h[b, t, int(ids[b, t]) % self.dim] = 100.0 if int(ids[b, t]) == PAD else 1.0
        return [h]


class AttrappeSortierSitzung:
    """Wert = Zahl der Woerter, die vor und hinter der Trennzahl stehen."""

    def get_inputs(self):
        return [_Eingabe("input_ids"), _Eingabe("attention_mask")]

    def run(self, _, feed):
        aus = []
        for ids, maske in zip(feed["input_ids"], feed["attention_mask"]):
            echte = [int(i) for i, m in zip(ids, maske) if m]
            trenn = echte.index(2)
            aus.append([float(len(set(echte[:trenn]) & set(echte[trenn + 1:])))])
        return [np.asarray(aus, dtype=np.float32)]


def einbetter(**kw) -> OnnxEinbetter:
    return OnnxEinbetter("", "", "attrappe", DIM, sitzung=kw.pop("sitzung", AttrappeEinbettSitzung()),
                         tokenizer=kw.pop("tokenizer", AttrappeTokenizer()), **kw)


def test_vektoren_sind_normiert_und_haben_die_dimension():
    v = einbetter().dokumente(["rente planen", "hund"])
    assert [len(x) for x in v] == [DIM, DIM]
    assert all(math.isclose(sum(a * a for a in x), 1.0, rel_tol=1e-5) for x in v)


def test_auffuellen_im_stapel_aendert_den_vektor_nicht():
    e = einbetter()
    allein = e.dokumente(["hund"])[0]
    im_stapel = e.dokumente(["rente planen mit anna und viel mehr text", "hund"])[1]
    assert np.allclose(allein, im_stapel, atol=1e-6)


def test_vorsaetze_fuer_frage_und_dokument():
    tok = AttrappeTokenizer()
    e = einbetter(tokenizer=tok)
    e.dokumente(["hund"])
    e.frage("hund")
    assert tok.gesehen == ["passage: hund", "query: hund"]


def test_leere_liste_ruft_das_modell_nicht():
    sitzung = AttrappeEinbettSitzung()
    assert einbetter(sitzung=sitzung).dokumente([]) == []
    assert sitzung.aufrufe == []


def test_stapelgroesse_wird_eingehalten():
    sitzung = AttrappeEinbettSitzung()
    einbetter(sitzung=sitzung, stapel=2).dokumente(["a", "b", "c", "d", "e"])
    assert [f["input_ids"].shape[0] for f in sitzung.aufrufe] == [2, 2, 1]


def test_token_typen_nur_wenn_das_modell_sie_verlangt():
    mit, ohne = AttrappeEinbettSitzung(typen=True), AttrappeEinbettSitzung(typen=False)
    einbetter(sitzung=mit).frage("hund")
    einbetter(sitzung=ohne).frage("hund")
    assert "token_type_ids" in mit.aufrufe[0] and "token_type_ids" not in ohne.aufrufe[0]


def test_lange_texte_werden_auf_max_tokens_gekuerzt():
    sitzung = AttrappeEinbettSitzung()
    einbetter(sitzung=sitzung, max_tokens=4).dokumente(["eins zwei drei vier fuenf sechs"])
    assert sitzung.aufrufe[0]["input_ids"].shape == (1, 4)


def test_falsche_dimension_wird_zur_stoerung():
    e = OnnxEinbetter("", "", "attrappe", DIM + 1, sitzung=AttrappeEinbettSitzung(), tokenizer=AttrappeTokenizer())
    with pytest.raises(PcNichtErreichbar):
        e.frage("hund")


class GiftSitzung(AttrappeEinbettSitzung):
    """Scheitert an jedem Stapel, der das Wort ``gift`` enthaelt."""

    GIFT = AttrappeTokenizer._ids("gift")[0]

    def run(self, _, feed):
        if (feed["input_ids"] == self.GIFT).any():
            raise RuntimeError("kaputt")
        return super().run(_, feed)


def test_text_an_dem_das_modell_scheitert_wird_abgelehnt():
    # EingabeAbgelehnt statt PcNichtErreichbar: sonst bliebe der Indexer fuer immer an dieser Notiz haengen.
    with pytest.raises(EingabeAbgelehnt):
        einbetter(sitzung=GiftSitzung()).dokumente(["hund", "gift", "katze"])
    with pytest.raises(EingabeAbgelehnt):
        einbetter(sitzung=GiftSitzung()).frage("gift")


def test_gute_texte_gelingen_neben_dem_gescheiterten_stapel():
    sitzung = GiftSitzung()
    e = einbetter(sitzung=sitzung, stapel=2)
    assert len(e.dokumente(["hund", "katze", "maus"])) == 3
    with pytest.raises(EingabeAbgelehnt):
        e.dokumente(["hund", "katze", "gift"])


def test_token_typen_des_tokenizers_werden_durchgereicht():
    class PaarKodiert:
        def __init__(self, ids, typen):
            self.ids, self.type_ids = ids, typen

    class PaarTokenizer(AttrappeTokenizer):
        def encode_batch(self, eingaben):
            aus = []
            for frage, text in eingaben:
                a, b = self._ids(frage), self._ids(text)
                aus.append(PaarKodiert(a + [2] + b, [0] * (len(a) + 1) + [1] * len(b)))
            return aus

    class MitTypen(AttrappeSortierSitzung):
        def __init__(self):
            self.feeds = []

        def get_inputs(self):
            return [_Eingabe("input_ids"), _Eingabe("attention_mask"), _Eingabe("token_type_ids")]

        def run(self, _, feed):
            self.feeds.append(feed)
            return super().run(_, feed)

    sitzung = MitTypen()
    OnnxNachsortierer("", "", sitzung=sitzung, tokenizer=PaarTokenizer()).werte("rente planen", ["hund", "rente heute"])
    assert sitzung.feeds[0]["token_type_ids"].tolist() == [[0, 0, 0, 1, 0], [0, 0, 0, 1, 1]]


def test_unbrauchbarer_wert_wird_null():
    class Nan(AttrappeSortierSitzung):
        def run(self, _, feed):
            return [np.asarray([[float("nan")]] * len(feed["input_ids"]), dtype=np.float32)]

    assert OnnxNachsortierer("", "", sitzung=Nan(), tokenizer=AttrappeTokenizer()).werte("a", ["b", "c"]) == [0.0, 0.0]


def test_fehlende_modelldatei_meldet_modell_fehlt(tmp_path):
    with pytest.raises(ModellFehlt):
        OnnxEinbetter(str(tmp_path / "fehlt.onnx"), str(tmp_path / "tokenizer.json"), "x", 8)
    with pytest.raises(ModellFehlt):
        OnnxNachsortierer(str(tmp_path / "fehlt.onnx"), str(tmp_path / "tokenizer.json"))


def sortierer(**kw) -> OnnxNachsortierer:
    return OnnxNachsortierer("", "", sitzung=AttrappeSortierSitzung(), tokenizer=AttrappeTokenizer(), **kw)


def test_nachsortierer_bewertet_paare():
    werte = sortierer().werte("rente planen", ["hund futter", "rente planen heute", "rente"])
    assert werte[1] > werte[2] > werte[0]
    assert all(0.0 <= w <= 1.0 for w in werte)


def test_nachsortierer_leere_liste():
    assert sortierer().werte("rente", []) == []


def test_nachsortieren_ordnet_nach_wert():
    texte = ["hund futter", "rente planen heute", "rente"]
    folge, vollstaendig = nachsortieren(sortierer(), "rente planen", texte, frist=None)
    assert folge[:2] == [1, 2] and sorted(folge) == [0, 1, 2] and vollstaendig


def test_nachsortieren_haelt_die_frist_und_behaelt_den_rest_in_alter_folge():
    uhr = iter([0.0, 5.0, 5.0, 5.0])
    texte = ["hund", "rente planen", "katze", "rente", "maus"]
    folge, vollstaendig = nachsortieren(sortierer(), "rente planen", texte, frist=1.0, stapel=2,
                                        uhr=lambda: next(uhr))
    # Nur der erste Stapel (hund, rente planen) wurde bewertet; der Rest bleibt in seiner Reihenfolge.
    assert folge == [1, 0, 2, 3, 4] and not vollstaendig


def test_nachsortieren_beginnt_keinen_stapel_der_nicht_mehr_in_die_frist_passt():
    # Der erste Stapel dauerte 0,6 s; ein zweiter wuerde bei 1,2 s enden und die Frist 1,0 reissen.
    uhr = iter([0.0, 0.6, 0.6, 9.0])
    folge, vollstaendig = nachsortieren(sortierer(), "rente planen", ["hund", "rente planen", "katze", "rente"],
                                        frist=1.0, stapel=2, uhr=lambda: next(uhr))
    assert folge == [1, 0, 2, 3] and not vollstaendig


def test_nachsortieren_bei_fehler_bleibt_die_alte_folge():
    class Kaputt:
        def werte(self, frage, texte):
            raise RuntimeError("kaputt")

    folge, vollstaendig = nachsortieren(Kaputt(), "rente", ["a", "b"], frist=None)
    assert folge == [0, 1] and not vollstaendig


def test_fake_nachsortierer_zaehlt_gemeinsame_woerter():
    assert FakeNachsortierer().werte("rente planen", ["hund", "rente planen"]) == [0.0, 2.0]


E5 = os.environ.get("WISSEN_TEST_E5", "")
SORT = os.environ.get("WISSEN_TEST_SORTIERER", "")


@pytest.mark.skipif(not (E5 and SORT), reason="echte Modelle nur mit WISSEN_TEST_E5 und WISSEN_TEST_SORTIERER")
def test_echte_modelle_finden_die_passende_notiz():
    e = OnnxEinbetter(str(Path(E5) / "onnx" / "model_qint8_avx512_vnni.onnx"), str(Path(E5) / "tokenizer.json"),
                      "e5-small", 384)
    texte = ["Der Dienst Qdrant speichert Vektoren und lauscht auf Port 6333.",
             "Die Rentenplanung wurde mit der Kundin im Mai besprochen."]
    doku = np.asarray(e.dokumente(texte))
    frage = np.asarray(e.frage("Wo werden die Vektoren gespeichert?"))
    assert doku.shape == (2, 384) and int(np.argmax(doku @ frage)) == 0
    s = OnnxNachsortierer(str(Path(SORT) / "onnx" / "model.onnx"), str(Path(SORT) / "tokenizer.json"))
    werte = s.werte("Wer hat über Altersvorsorge gesprochen?", texte)
    assert werte[1] > werte[0]
