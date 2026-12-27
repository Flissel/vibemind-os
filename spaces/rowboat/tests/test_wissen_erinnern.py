"""Tests fuer das Werkzeug ``erinnern``: Abschnitte nur aus freigegebenen Ordnern, nachsortiert, mit Quelle."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wissen_suche.einbetten import FakeEinbetter  # noqa: E402
from wissen_suche.erinnern import (  # noqa: E402
    BEREICH_UNGUELTIG,
    HINWEIS_NUR_STICHWORT,
    HINWEIS_UNSORTIERT,
    KEIN_ORDNER,
    erinnern,
    ordner_liste,
)
from wissen_suche.index import WissensIndex  # noqa: E402
from wissen_suche.indexer import abgleichen, einbetten_runde  # noqa: E402
from wissen_suche.lokal import FakeNachsortierer, ModellFehlt  # noqa: E402
from wissen_suche.server import (  # noqa: E402
    baue_erinnern_server, baue_nachsortierer, baue_server, einstellungen_laden, _bauteile)
from wissen_suche.suche import HINWEIS_OFFEN, wissen_stand, wissen_suchen  # noqa: E402

FUELL = " Dazu gehoert eine laengere Erlaeuterung, damit der Abschnitt gross genug ist und allein stehen bleibt." * 3
QDRANT = "Doku/Dienste/Qdrant.md"
REDIS = "Doku/Dienste/Redis.md"
SPACE = "Doku/Spaces/Video.md"
KUNDE = "companys/Kunde/Geheim.md"
DOKU = ("Doku/",)


def schreiben(wurzel: Path, rel: str, text: str) -> None:
    p = wurzel / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


@pytest.fixture
def wurzel(tmp_path):
    w = tmp_path / "knowledge"
    schreiben(w, QDRANT, "# Qdrant\n\nQdrant speichert Vektoren auf Port 6333." + FUELL
              + "\n\n## Betrieb\n\nQdrant Vektoren sichern: Schnappschuss ziehen." + FUELL + "\n")
    schreiben(w, REDIS, "# Redis\n\nRedis haelt Warteschlangen auf Port 6379." + FUELL + "\n")
    schreiben(w, SPACE, "# Video\n\nDer Space Video schneidet Kurzvideos." + FUELL + "\n")
    schreiben(w, KUNDE, "# Geheim\n\nKundenvertrag: Qdrant speichert Vektoren der Kundin." + FUELL + "\n")
    schreiben(w, "Notes/Hund.md", "# Hund\n\nHund gekauft, Futter bestellt.\n")
    return w


@pytest.fixture
def idx(tmp_path, wurzel):
    i = WissensIndex(tmp_path / "index" / "w.sqlite", FakeEinbetter.modell, FakeEinbetter.dim)
    abgleichen(i, wurzel)
    einbetten_runde(i, wurzel, FakeEinbetter())
    yield i
    i.close()


def pfade(erg: dict) -> list[str]:
    return [a["pfad"] for a in erg["abschnitte"]]


def test_nur_freigegebene_ordner(idx, wurzel):
    erg = erinnern("Qdrant speichert Vektoren", 5, idx, wurzel, FakeEinbetter(), FakeNachsortierer(), DOKU)
    assert erg["modus"] == "bedeutung" and erg["hinweis"] is None
    assert pfade(erg) and all(p.startswith("knowledge/Doku/") for p in pfade(erg))
    assert "knowledge/" + KUNDE not in pfade(erg)


def test_ohne_freigegebenen_ordner_kein_abruf(idx, wurzel):
    einbetter = FakeEinbetter()
    assert erinnern("Qdrant", 3, idx, wurzel, einbetter, FakeNachsortierer(), ()) == {"fehler": KEIN_ORDNER}
    assert einbetter.aufrufe == 0


def test_leere_frage(idx, wurzel):
    assert erinnern("  ", 3, idx, wurzel, FakeEinbetter(), None, DOKU) == {"fehler": "frage fehlt"}


def test_abschnitt_mit_text_und_quelle(idx, wurzel):
    erg = erinnern("Qdrant Vektoren Port", 1, idx, wurzel, FakeEinbetter(), FakeNachsortierer(), DOKU,
                   max_zeichen=120)
    (a,) = erg["abschnitte"]
    assert set(a) == {"pfad", "titel", "abschnitt", "text", "punkte", "quelle"}
    assert a["pfad"] == "knowledge/" + QDRANT and a["titel"] == "Qdrant" and a["quelle"] == "bedeutung"
    assert "Port 6333" in a["text"] and len(a["text"]) <= 120
    assert not a["text"].startswith("Qdrant / Doku")          # die Kopfzeile des Index steht nicht im Text
    assert erg["stand"] == {"fertig": 3, "offen": 0, "fehler": 0}      # nur die freigegebenen Notizen zaehlen


def test_mehrere_abschnitte_derselben_notiz(idx, wurzel):
    erg = erinnern("Qdrant Vektoren", 5, idx, wurzel, FakeEinbetter(), FakeNachsortierer(), DOKU)
    assert pfade(erg).count("knowledge/" + QDRANT) == 2
    assert {a["abschnitt"] for a in erg["abschnitte"] if a["pfad"].endswith("Qdrant.md")} == {"Qdrant", "Qdrant > Betrieb"}


def test_nachsortierer_bestimmt_die_reihenfolge(idx, wurzel):
    class RedisZuerst:
        def werte(self, frage, texte):
            return [1.0 if "Redis" in t else 0.0 for t in texte]

    ohne = erinnern("Qdrant speichert Vektoren", 3, idx, wurzel, FakeEinbetter(), None, DOKU)
    mit = erinnern("Qdrant speichert Vektoren", 3, idx, wurzel, FakeEinbetter(), RedisZuerst(), DOKU)
    assert pfade(ohne)[0] == "knowledge/" + QDRANT and ohne["hinweis"] is None
    assert pfade(mit)[0] == "knowledge/" + REDIS


def test_kaputter_nachsortierer_liefert_trotzdem_mit_hinweis(idx, wurzel):
    class Kaputt:
        def werte(self, frage, texte):
            raise RuntimeError("kaputt")

    erg = erinnern("Qdrant speichert Vektoren", 3, idx, wurzel, FakeEinbetter(), Kaputt(), DOKU)
    assert pfade(erg)[0] == "knowledge/" + QDRANT
    assert erg["hinweis"] == HINWEIS_UNSORTIERT


def test_einbetter_aus_stichwort_nur_freigegeben(idx, wurzel):
    erg = erinnern("Kundenvertrag Qdrant", 5, idx, wurzel, FakeEinbetter(erreichbar=False), FakeNachsortierer(), DOKU)
    assert erg["modus"] == "stichwort" and erg["hinweis"] == HINWEIS_NUR_STICHWORT
    assert "PC" not in HINWEIS_NUR_STICHWORT and "Ollama" not in HINWEIS_NUR_STICHWORT
    assert pfade(erg) == ["knowledge/" + QDRANT]
    assert erg["abschnitte"][0]["quelle"] == "stichwort"


def test_bereich_grenzt_ein(idx, wurzel):
    erg = erinnern("Qdrant Video Vektoren", 5, idx, wurzel, FakeEinbetter(), FakeNachsortierer(), DOKU,
                   bereich="knowledge/Doku/Spaces")
    assert pfade(erg) == ["knowledge/" + SPACE]
    ausserhalb = erinnern("Kundenvertrag", 5, idx, wurzel, FakeEinbetter(), None, DOKU, bereich="companys")
    assert ausserhalb["abschnitte"] == []


@pytest.mark.parametrize("bereich", ["..", "Doku/../companys", "/", ".", "knowledge/"])
def test_unbrauchbarer_bereich_ist_ein_fehler(idx, wurzel, bereich):
    assert erinnern("Kundenvertrag Qdrant", 5, idx, wurzel, FakeEinbetter(), None, DOKU, bereich=bereich) == {
        "fehler": BEREICH_UNGUELTIG}


def test_ordner_mit_gleichem_anfang_ist_nicht_freigegeben(tmp_path, wurzel):
    schreiben(wurzel, "Dokumente/Vertrag.md", "# Vertrag\n\nQdrant speichert Vektoren im Vertrag." + FUELL + "\n")
    i = WissensIndex(tmp_path / "index3" / "w.sqlite", FakeEinbetter.modell, FakeEinbetter.dim)
    abgleichen(i, wurzel)
    einbetten_runde(i, wurzel, FakeEinbetter())
    try:
        for einbetter in (FakeEinbetter(), FakeEinbetter(erreichbar=False)):
            erg = erinnern("Qdrant Vektoren Vertrag", 10, i, wurzel, einbetter, None, DOKU)
            assert pfade(erg) and not any("Dokumente" in p for p in pfade(erg))
    finally:
        i.close()


def test_verweis_auf_eine_kundennotiz_wird_nicht_geliefert(tmp_path, wurzel):
    verweis = wurzel / "Doku" / "Verweis.md"
    try:
        verweis.symlink_to(wurzel / KUNDE)
    except OSError:
        pytest.skip("hier lassen sich keine Verweise anlegen")
    i = WissensIndex(tmp_path / "index4" / "w.sqlite", FakeEinbetter.modell, FakeEinbetter.dim)
    abgleichen(i, wurzel)
    try:
        offen = erinnern("Kundenvertrag Kundin", 10, i, wurzel, FakeEinbetter(), None, DOKU)        # noch nicht eingebettet
        einbetten_runde(i, wurzel, FakeEinbetter())
        fertig = erinnern("Kundenvertrag Kundin", 10, i, wurzel, FakeEinbetter(), None, DOKU)
        aus = erinnern("Kundenvertrag Kundin", 10, i, wurzel, FakeEinbetter(erreichbar=False), None, DOKU)
    finally:
        i.close()
    for erg in (offen, fertig, aus):
        assert not any("Verweis" in a["pfad"] or "Kundenvertrag" in a["text"] for a in erg["abschnitte"])


def test_nachsortierer_sieht_titel_und_ordner(idx, wurzel):
    class Merker:
        texte: list[str] = []

        def werte(self, frage, texte):
            self.texte += texte
            return [0.0] * len(texte)

    merker = Merker()
    erinnern("Qdrant speichert Vektoren", 3, idx, wurzel, FakeEinbetter(), merker, DOKU)
    assert merker.texte and all(" / Doku/" in t.split("\n", 1)[0] for t in merker.texte)


def test_neue_notiz_kommt_per_stichwort_nur_wenn_freigegeben(idx, wurzel):
    schreiben(wurzel, "Doku/Dienste/Neo4j.md", "# Neo4j\n\nNeo4j haelt den Graphen.\n")
    schreiben(wurzel, "companys/Kunde/Neu.md", "# Neu\n\nNeo4j beim Kunden.\n")
    erg = erinnern("Neo4j Graphen", 5, idx, wurzel, FakeEinbetter(), FakeNachsortierer(), DOKU)
    assert "knowledge/Doku/Dienste/Neo4j.md" in pfade(erg)
    assert not any("companys" in p for p in pfade(erg))
    assert erg["hinweis"] == HINWEIS_OFFEN.format(n=1)


def test_geaenderte_notiz_ohne_veralteten_abschnitt(idx, wurzel):
    schreiben(wurzel, REDIS, "# Redis\n\nJetzt steht hier etwas ganz anderes ueber Warteschlangen.\n")
    erg = erinnern("Redis Warteschlangen Port 6379", 5, idx, wurzel, FakeEinbetter(), None, DOKU)
    redis = [a for a in erg["abschnitte"] if a["pfad"] == "knowledge/" + REDIS]
    assert redis and all(a["quelle"] == "stichwort" and "6379" not in a["text"] for a in redis)


def test_anzahl_wird_begrenzt(idx, wurzel):
    assert len(erinnern("Qdrant Redis Video", 99, idx, wurzel, FakeEinbetter(), None, DOKU)["abschnitte"]) <= 10
    assert len(erinnern("Qdrant Redis Video", "x", idx, wurzel, FakeEinbetter(), None, DOKU)["abschnitte"]) <= 3


def test_ordner_liste():
    assert ordner_liste(" Doku/ , knowledge/Erkenntnisse ,, ../x , /abs/ , a\\b ") == ("Doku/", "Erkenntnisse/", "abs/", "a/b/")
    assert ordner_liste("") == () and ordner_liste("  /  , knowledge/ ") == ()


# -- Index ------------------------------------------------------------------------------------

def test_index_abschnitte_ohne_dateigrenze_und_mit_filter(idx):
    v = FakeEinbetter().frage("Qdrant Vektoren")
    alle = idx.suchen_abschnitte(v, 10)
    assert [t.pfad for t in alle].count(QDRANT) == 2 and KUNDE in {t.pfad for t in alle}
    nur = idx.suchen_abschnitte(v, 10, erlaubt=lambda p: p.startswith("Doku/"))
    assert nur and all(t.pfad.startswith("Doku/") for t in nur)
    assert idx.suchen_abschnitte(v, 1)[0].punkte >= alle[1].punkte
    assert idx.suchen_abschnitte(v, 0) == []


# -- wissen_suchen mit Nachsortierer ----------------------------------------------------------

def test_wissen_suchen_sortiert_nach_wenn_gewuenscht(idx, wurzel):
    class RedisZuerst:
        def werte(self, frage, texte):
            return [1.0 if "Redis" in t else 0.0 for t in texte]

    ohne = wissen_suchen("Qdrant speichert Vektoren", 3, idx, wurzel, FakeEinbetter())
    mit = wissen_suchen("Qdrant speichert Vektoren", 3, idx, wurzel, FakeEinbetter(), nachsortierer=RedisZuerst())
    assert ohne["treffer"][0]["pfad"] != "knowledge/" + REDIS
    assert mit["treffer"][0]["pfad"] == "knowledge/" + REDIS
    assert len({t["pfad"] for t in mit["treffer"]}) == len(mit["treffer"]) == 3


def test_wissen_stand_ohne_pc(idx):
    stand = wissen_stand(idx, None)
    assert stand["pc_erreichbar"] is None and stand["fertig"] == 5


# -- Server -----------------------------------------------------------------------------------

def _env(tmp_path, wurzel, **mehr) -> dict:
    return {"WISSEN_ORDNER": str(wurzel), "WISSEN_INDEX": str(tmp_path / "i2" / "w.sqlite"),
            "EMBED_MODELL": FakeEinbetter.modell, "EMBED_DIM": str(FakeEinbetter.dim), **mehr}


def _namen(server) -> set[str]:
    return {t.name for t in asyncio.run(server.list_tools())}


def test_server_ohne_freigabe_hat_kein_erinnern(tmp_path, wurzel):
    assert _namen(baue_server(einstellungen_laden(_env(tmp_path, wurzel)), FakeEinbetter())) == {"wissen_suchen", "wissen_stand"}


def test_server_mit_freigabe_hat_erinnern(tmp_path, wurzel, idx):
    e = einstellungen_laden(_env(tmp_path, wurzel, ERINNERN_ORDNER="Doku/"))
    server = baue_server(e, FakeEinbetter(), index=idx, nachsortierer=FakeNachsortierer())
    assert _namen(server) == {"wissen_suchen", "wissen_stand", "erinnern"}
    roh = asyncio.run(server.call_tool("erinnern", {"frage": "Qdrant speichert Vektoren"}))
    inhalte = roh[0] if isinstance(roh, tuple) else roh
    erg = json.loads(inhalte[0].text)
    assert erg["modus"] == "bedeutung" and all(p.startswith("knowledge/Doku/") for p in pfade(erg))


def test_einstellungen_fuer_lokale_modelle(tmp_path, wurzel):
    e = einstellungen_laden(_env(tmp_path, wurzel, EINBETTER_ART=" onnx\r", ONNX_EMBED_MODELL="/m/e5.onnx",
                                 ONNX_EMBED_TOKENIZER="/m/tok.json", SORTIER_MODELL="/m/s.onnx",
                                 SORTIER_TOKENIZER="/m/stok.json", SORTIER_KANDIDATEN="12", MODELL_FAEDEN="2"))
    assert (e.einbetter_art, e.onnx_modell, e.sortier_kandidaten, e.faeden) == ("onnx", "/m/e5.onnx", 12, 2)
    vorgabe = einstellungen_laden({})
    assert (vorgabe.einbetter_art, vorgabe.erinnern_ordner, vorgabe.sortier_modell) == ("ollama", "", "")


def test_fehlende_modelldatei_beendet_den_start(tmp_path, wurzel):
    e = einstellungen_laden(_env(tmp_path, wurzel, EINBETTER_ART="onnx", ONNX_EMBED_MODELL=str(tmp_path / "x.onnx"),
                                 ONNX_EMBED_TOKENIZER=str(tmp_path / "t.json")))
    with pytest.raises(ModellFehlt):
        _bauteile(e, None)


def test_einbetter_art_ohne_gross_klein(tmp_path, wurzel):
    e = einstellungen_laden(_env(tmp_path, wurzel, EINBETTER_ART="ONNX", ONNX_EMBED_MODELL=str(tmp_path / "x.onnx"),
                                 ONNX_EMBED_TOKENIZER=str(tmp_path / "t.json")))
    with pytest.raises(ModellFehlt):                 # also als onnx erkannt, nicht als unbekannte Art
        _bauteile(e, None)


def test_halbe_angabe_zum_nachsortierer_beendet_den_start(tmp_path, wurzel):
    assert baue_nachsortierer(einstellungen_laden(_env(tmp_path, wurzel))) is None
    with pytest.raises(ValueError):
        baue_nachsortierer(einstellungen_laden(_env(tmp_path, wurzel, SORTIER_MODELL="/m/s.onnx")))
    with pytest.raises(ModellFehlt):
        baue_nachsortierer(einstellungen_laden(_env(tmp_path, wurzel, SORTIER_MODELL=str(tmp_path / "s.onnx"),
                                                    SORTIER_TOKENIZER=str(tmp_path / "t.json"))))


def test_unbekannte_einbetter_art(tmp_path, wurzel):
    with pytest.raises(ValueError):
        _bauteile(einstellungen_laden(_env(tmp_path, wurzel, EINBETTER_ART="cloud")), None)


# -- Zweiter Anschluss: nur ``erinnern`` (fuer fremde Agenten) ---------------------------------

def test_zweiter_anschluss_ist_ohne_port_aus(tmp_path, wurzel, idx):
    e = einstellungen_laden(_env(tmp_path, wurzel, ERINNERN_ORDNER="Doku/"))
    assert baue_erinnern_server(e, FakeEinbetter(), idx, FakeNachsortierer()) is None


def test_zweiter_anschluss_traegt_nur_erinnern(tmp_path, wurzel, idx):
    e = einstellungen_laden(_env(tmp_path, wurzel, ERINNERN_ORDNER="Doku/", ERINNERN_PORT="8193"))
    zweiter = baue_erinnern_server(e, FakeEinbetter(), idx, FakeNachsortierer())
    assert _namen(zweiter) == {"erinnern"}               # nie wissen_suchen: das sucht ohne Freigabe-Filter
    assert (zweiter.settings.host, zweiter.settings.port) == ("127.0.0.1", 8193)
    assert zweiter.settings.streamable_http_path == "/mcp"
    roh = asyncio.run(zweiter.call_tool("erinnern", {"frage": "Qdrant speichert Vektoren"}))
    inhalte = roh[0] if isinstance(roh, tuple) else roh
    erg = json.loads(inhalte[0].text)
    assert pfade(erg) and all(p.startswith("knowledge/Doku/") for p in pfade(erg))
    assert "/gesund" in {r.path for r in zweiter.streamable_http_app().routes}


def test_zweiter_anschluss_ohne_freigabe_beendet_den_start(tmp_path, wurzel, idx):
    e = einstellungen_laden(_env(tmp_path, wurzel, ERINNERN_PORT="8193"))
    with pytest.raises(ValueError, match="ERINNERN_ORDNER"):
        baue_erinnern_server(e, FakeEinbetter(), idx, FakeNachsortierer())


def test_zweiter_anschluss_braucht_einen_eigenen_port(tmp_path, wurzel, idx):
    e = einstellungen_laden(_env(tmp_path, wurzel, ERINNERN_ORDNER="Doku/", ERINNERN_PORT="3240"))
    with pytest.raises(ValueError, match="ERINNERN_PORT"):
        baue_erinnern_server(e, FakeEinbetter(), idx, FakeNachsortierer())
