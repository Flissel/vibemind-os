"""Tests fuer das Gedaechtnis: Datenschutz-Pruefung, Hindsight-Anbindung, stuendliche Aufnahme, Fakten in ``erinnern``."""
from __future__ import annotations

import asyncio
import io
import json
import sys
import time
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wissen_suche.aufnahme import AufnahmeBuch, aufnahme_runde  # noqa: E402
from wissen_suche.einbetten import FakeEinbetter  # noqa: E402
from wissen_suche.erinnern import HINWEIS_OHNE_FAKTEN, erinnern  # noqa: E402
from wissen_suche.fakten import Fakt, FakeGedaechtnis, GedaechtnisGestoert, HindsightGedaechtnis  # noqa: E402
from wissen_suche.index import WissensIndex  # noqa: E402
from wissen_suche.indexer import abgleichen, einbetten_runde  # noqa: E402
from wissen_suche.pruefung import SperrlisteFehlt, gruende, sperrliste_laden  # noqa: E402
from wissen_suche.server import baue_aufnahme, baue_gedaechtnis, baue_server, einstellungen_laden  # noqa: E402

FUELL = " Dazu gehoert eine laengere Erlaeuterung, damit der Abschnitt gross genug ist und allein stehen bleibt." * 3
QDRANT = "Doku/Dienste/Qdrant.md"
REDIS = "Doku/Dienste/Redis.md"
SPACE = "Doku/Spaces/Video.md"
KUNDE = "companys/Kunde/Geheim.md"
DOKU = ("Doku/",)
KEINE = frozenset()


def schreiben(wurzel: Path, rel: str, text: str) -> None:
    p = wurzel / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


@pytest.fixture
def wurzel(tmp_path):
    w = tmp_path / "knowledge"
    schreiben(w, QDRANT, "# Qdrant\n\nQdrant speichert Vektoren im Dienst." + FUELL + "\n")
    schreiben(w, REDIS, "# Redis\n\nRedis haelt Warteschlangen bereit." + FUELL + "\n")
    schreiben(w, SPACE, "# Video\n\nDer Space Video schneidet Kurzvideos." + FUELL + "\n")
    schreiben(w, KUNDE, "# Geheim\n\nKundenvertrag: Qdrant speichert Vektoren der Kundin." + FUELL + "\n")
    return w


@pytest.fixture
def buch(tmp_path):
    b = AufnahmeBuch(tmp_path / "buch" / "aufnahme.sqlite")
    yield b
    b.close()


# --- Datenschutz-Pruefung -------------------------------------------------------------------------

@pytest.mark.parametrize("text, grund", [
    ("Der Dienst lauscht auf 10.0.0.7 im Netz.", "ip"),
    ("Der Dienst lauscht auf 10.0.0.7.", "ip"),                 # am Satzende
    ("Schreib an jemand@beispiel.de bitte.", "email"),
    ("Erreichbar unter rechner.tail1a2b3c.ts.net", "hostname"),
    ("token = abcdEFGH1234abcdEFGH", "schluessel"),
    ("Wohnt in 80331 Muenchen.", "anschrift"),
    ("Kontakt: +49 89 1234567", "telefon"),
    ("Das Jobcenter hat geschrieben.", "persoenlich"),
    ("Wert a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6 im Protokoll", "zufallswert"),
])
def test_pruefung_erkennt(text, grund):
    assert grund in gruende(text, KEINE)


def test_pruefung_laesst_sauberen_text_durch():
    assert gruende("Der Space Video schneidet Kurzvideos und legt sie im Ordner ab. Port 6333.", KEINE) == []


def test_pruefung_kopf_des_doku_generators_ist_kein_geheimnis():
    hexwert = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0"
    kopf = f'---\ntitel: "Qdrant"\ncommit: "{hexwert}"\ngrundlage: "{hexwert[:16]}"\n---\n\nQdrant speichert Vektoren.\n'
    assert gruende(kopf, KEINE) == []
    assert gruende(kopf + f"Der Wert {hexwert} steht im Text.\n", KEINE) == ["zufallswert"]
    assert gruende(f'schluessel: "{hexwert}"\n', KEINE) == ["zufallswert"]


def test_pruefung_allgemeiner_docker_name_ist_kein_rechnername():
    assert gruende("Der Container erreicht den Wirt ueber host.docker.internal und Port 6333.", KEINE) == []
    assert "hostname" in gruende("Der Dienst laeuft auf buero.internal und Port 6333.", KEINE)


def test_pruefung_namen_aus_der_sperrliste():
    liste = frozenset({"mustermann", "erika muster"})
    assert gruende("Frau Mustermann hat bestellt.", liste) == ["name"]
    assert gruende("Mustermanns Auftrag liegt vor.", liste) == ["name"]            # Genitiv
    assert gruende("Variable kundeMustermannId gesetzt.", liste) == ["name"]       # Wortteil
    assert gruende("Termin mit Erika  Muster am Montag.", liste) == ["name"]       # mehrere Woerter
    assert gruende("Der Musterbau ist fertig.", liste) == []


def test_sperrliste_laden(tmp_path):
    datei = tmp_path / "sperr.txt"
    datei.write_text("# Namen\nMustermann\n\n  Erika Muster  \n", encoding="utf-8")
    assert sperrliste_laden(datei) == frozenset({"mustermann", "erika muster"})
    with pytest.raises(SperrlisteFehlt):
        sperrliste_laden(tmp_path / "fehlt.txt")


# --- Hindsight-Anbindung --------------------------------------------------------------------------

class _Antwort:
    def __init__(self, daten, status=200):
        self._roh, self.status = json.dumps(daten).encode("utf-8"), status

    def read(self):
        return self._roh

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class Oeffner:
    def __init__(self, antworten):
        self.antworten, self.anfragen = list(antworten), []

    def __call__(self, anfrage, timeout=None):
        self.anfragen.append((anfrage.get_method(), anfrage.full_url,
                              json.loads(anfrage.data) if anfrage.data else None, timeout))
        a = self.antworten.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


def test_hindsight_abrufen():
    o = Oeffner([_Antwort({"results": [{"id": "1", "text": "Qdrant speichert Vektoren.", "document_id": QDRANT},
                                       {"id": "2", "text": "ohne Quelle"}]})])
    g = HindsightGedaechtnis("http://127.0.0.1:28421", bank="vm", oeffnen=o)
    assert g.abrufen("Wo liegen Vektoren?") == [Fakt("Qdrant speichert Vektoren.", QDRANT)]
    methode, url, koerper, frist = o.anfragen[0]
    assert (methode, url) == ("POST", "http://127.0.0.1:28421/v1/default/banks/vm/memories/recall")
    assert koerper["query"] == "Wo liegen Vektoren?" and frist and frist <= 15


def test_hindsight_aufnehmen_und_loeschen():
    o = Oeffner([_Antwort({"success": True, "items_count": 1}), _Antwort({"success": True}),
                 urllib.error.HTTPError("u", 404, "fehlt", {}, io.BytesIO(b'{"detail":"Document not found"}'))])
    g = HindsightGedaechtnis("http://localhost:28421/", oeffnen=o)
    g.aufnehmen("Doku/Über uns/A b.md", "Text der Notiz", "A b")
    g.loeschen("Doku/Über uns/A b.md")
    g.loeschen("Doku/weg.md")                                  # schon weg: kein Fehler
    methode, url, koerper, _ = o.anfragen[0]
    assert (methode, url) == ("POST", "http://localhost:28421/v1/default/banks/vibemind/memories")
    assert koerper["async"] is False
    assert koerper["items"][0]["document_id"] == "Doku/Über uns/A b.md"
    assert koerper["items"][0]["content"] == "Text der Notiz" and koerper["items"][0]["context"] == "A b"
    methode, url, _, _ = o.anfragen[1]
    assert methode == "DELETE"
    assert url == "http://localhost:28421/v1/default/banks/vibemind/documents/Doku/%C3%9Cber%20uns/A%20b.md"


def test_hindsight_stoerung_wird_gemeldet():
    for fehler in (urllib.error.URLError("zu"), TimeoutError(), _Antwort({"success": False}),
                   urllib.error.HTTPError("u", 500, "kaputt", {}, io.BytesIO(b"geheimer Text"))):
        g = HindsightGedaechtnis("http://127.0.0.1:1", oeffnen=Oeffner([fehler]))
        with pytest.raises(GedaechtnisGestoert) as info:
            g.aufnehmen("Doku/a.md", "Text", "a")
        assert "geheimer Text" not in str(info.value)
    g = HindsightGedaechtnis("http://127.0.0.1:1", oeffnen=Oeffner([urllib.error.URLError("zu")]))
    with pytest.raises(GedaechtnisGestoert):
        g.abrufen("frage")
    assert HindsightGedaechtnis("http://127.0.0.1:1", oeffnen=Oeffner([urllib.error.URLError("zu")])).gesund() is False
    assert HindsightGedaechtnis("http://127.0.0.1:1", oeffnen=Oeffner([_Antwort({"status": "healthy"})])).gesund()


@pytest.mark.parametrize("url", ["http://203.0.113.7:8888", "https://gedaechtnis.example.org", "ftp://127.0.0.1", ""])
def test_hindsight_nur_auf_dem_eigenen_rechner(url):
    with pytest.raises(ValueError):
        HindsightGedaechtnis(url)


# --- Aufnahme -------------------------------------------------------------------------------------

def test_aufnahme_nur_freigegebene_notizen(wurzel, buch):
    g = FakeGedaechtnis()
    erg = aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert (erg["aufgenommen"], erg["gesperrt"], erg["fehler"], erg["gestoert"]) == (3, 0, 0, False)
    assert set(g.dokumente) == {QDRANT, REDIS, SPACE}
    assert not any("Kundenvertrag" in t for t in g.dokumente.values())
    assert buch.zahlen()["aufgenommen"] == 3


def test_aufnahme_unveraendert_kostet_nichts(wurzel, buch):
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    g.aufrufe.clear()
    erg = aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert erg["aufgenommen"] == 0 and [a for a in g.aufrufe if a[0] != "gesund"] == []


def test_aufnahme_geaenderte_notiz_wird_ersetzt(wurzel, buch):
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    g.aufrufe.clear()
    schreiben(wurzel, REDIS, "# Redis\n\nRedis haelt jetzt auch Sitzungen." + FUELL + "\n")
    erg = aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert erg["aufgenommen"] == 1
    assert [a for a in g.aufrufe if a[0] != "gesund"] == [("loeschen", REDIS), ("aufnehmen", REDIS)]
    assert "Sitzungen" in g.dokumente[REDIS]


def test_aufnahme_geloeschte_notiz_verschwindet(wurzel, buch):
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    (wurzel / REDIS).unlink()
    erg = aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert erg["geloescht"] == 1 and REDIS not in g.dokumente and REDIS not in buch.eintraege()


def test_aufnahme_freigabe_entzogen_loescht_alles(wurzel, buch):
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    erg = aufnahme_runde(wurzel, ("Doku/Spaces/",), buch, g, KEINE)
    assert erg["geloescht"] == 2 and set(g.dokumente) == {SPACE}


def test_aufnahme_loescht_nicht_wenn_der_wissensordner_fehlt(wurzel, buch, tmp_path):
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    erg = aufnahme_runde(tmp_path / "nicht-eingehaengt", DOKU, buch, g, KEINE)
    assert erg["geloescht"] == 0 and erg["loeschen_ausgesetzt"] and len(g.dokumente) == 3


def test_aufnahme_sperrt_bei_datenschutz_fund(wurzel, buch):
    schreiben(wurzel, "Doku/Kontakt.md", "# Kontakt\n\nSchreib an jemand@beispiel.de." + FUELL + "\n")
    schreiben(wurzel, "Doku/Person.md", "# Person\n\nFrau Mustermann hat bestellt." + FUELL + "\n")
    g = FakeGedaechtnis()
    erg = aufnahme_runde(wurzel, DOKU, buch, g, frozenset({"mustermann"}))
    assert erg["aufgenommen"] == 3 and erg["gesperrt"] == 2
    assert "Doku/Kontakt.md" not in g.dokumente and "Doku/Person.md" not in g.dokumente
    assert dict(buch.gesperrte()) == {"Doku/Kontakt.md": "email", "Doku/Person.md": "name"}


def test_aufnahme_nachtraeglich_gesperrte_notiz_wird_geloescht(wurzel, buch):
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    schreiben(wurzel, REDIS, "# Redis\n\nRedis laeuft auf 10.0.0.7." + FUELL + "\n")
    erg = aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert erg["gesperrt"] == 1 and REDIS not in g.dokumente
    assert buch.eintraege()[REDIS].status == "gesperrt" and not buch.eintraege()[REDIS].im_gedaechtnis


def test_aufnahme_neuer_name_auf_der_sperrliste_entfernt_die_notiz(wurzel, buch):
    schreiben(wurzel, "Doku/Person.md", "# Person\n\nFrau Mustermann hat bestellt." + FUELL + "\n")
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert "Doku/Person.md" in g.dokumente
    g.aufrufe.clear()
    erg = aufnahme_runde(wurzel, DOKU, buch, g, frozenset({"mustermann"}))
    assert "Doku/Person.md" not in g.dokumente and erg["gesperrt"] == 1
    assert not any(a[0] == "aufnehmen" for a in g.aufrufe)            # die anderen kosten keinen neuen Aufruf


def test_aufnahme_name_von_der_sperrliste_genommen_holt_die_notiz_nach(wurzel, buch):
    schreiben(wurzel, "Doku/Projekt.md", "# Projekt\n\nDas Projekt Paula schneidet Videos." + FUELL + "\n")
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, DOKU, buch, g, frozenset({"paula"}))
    assert "Doku/Projekt.md" not in g.dokumente
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert "Doku/Projekt.md" in g.dokumente


def test_aufnahme_zu_lange_notiz_bleibt_draussen(wurzel, buch):
    schreiben(wurzel, "Doku/Lang.md", "# Lang\n\n" + "Wort " * 400)
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE, max_zeichen=1000)
    assert "Doku/Lang.md" not in g.dokumente and buch.eintraege()["Doku/Lang.md"].status == "zu_lang"


def test_aufnahme_bei_stoerung_aendert_sich_nichts(wurzel, buch):
    g = FakeGedaechtnis(gestoert=True)
    erg = aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert erg["gestoert"] and erg["aufgenommen"] == 0 and buch.eintraege() == {}


def test_aufnahme_gibt_nach_drei_fehlversuchen_auf(wurzel, buch):
    g = FakeGedaechtnis(scheitert_an={REDIS})
    for _ in range(3):
        erg = aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert erg["fehler"] == 1 and buch.eintraege()[REDIS].status == "fehler"
    g.aufrufe.clear()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert ("aufnehmen", REDIS) not in g.aufrufe                      # nicht jede Stunde wieder
    g.scheitert_an.clear()
    schreiben(wurzel, REDIS, "# Redis\n\nRedis neu beschrieben." + FUELL + "\n")
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert buch.eintraege()[REDIS].status == "aufgenommen"            # geaenderter Inhalt: neuer Versuch


def test_aufnahme_obergrenze_je_runde(wurzel, buch):
    g = FakeGedaechtnis()
    erg = aufnahme_runde(wurzel, DOKU, buch, g, KEINE, hoechstens=2)
    assert erg["aufgenommen"] == 2 and erg["wartet"] == 1
    erg = aufnahme_runde(wurzel, DOKU, buch, g, KEINE, hoechstens=2)
    assert erg["aufgenommen"] == 1 and erg["wartet"] == 0 and len(g.dokumente) == 3


def test_aufnahme_folgt_keinem_verweis_auf_eine_kundennotiz(wurzel, buch):
    try:
        (wurzel / "Doku" / "Verweis.md").symlink_to(wurzel / KUNDE)
    except OSError:
        pytest.skip("hier lassen sich keine Verweise anlegen")
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert "Doku/Verweis.md" not in g.dokumente and not any("Kundenvertrag" in t for t in g.dokumente.values())


def test_aufnahme_nur_markdown(wurzel, buch):
    schreiben(wurzel, "Doku/Brief.html", "<html><body><p>Qdrant im Rundbrief</p></body></html>")
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert "Doku/Brief.html" not in g.dokumente


# --- Fakten in erinnern ---------------------------------------------------------------------------

@pytest.fixture
def idx(tmp_path, wurzel):
    i = WissensIndex(tmp_path / "index" / "w.sqlite", FakeEinbetter.modell, FakeEinbetter.dim)
    abgleichen(i, wurzel)
    einbetten_runde(i, wurzel, FakeEinbetter())
    yield i
    i.close()


def gedaechtnis_mit(*fakten: Fakt, **mehr) -> FakeGedaechtnis:
    g = FakeGedaechtnis(**mehr)
    g.fakten = list(fakten)
    return g


def test_erinnern_liefert_fakten_nur_aus_freigegebenen_notizen(idx, wurzel):
    g = gedaechtnis_mit(Fakt("Qdrant speichert Vektoren.", QDRANT), Fakt("Die Kundin zahlt 5 Euro.", KUNDE),
                        Fakt("Redis haelt Warteschlangen.", REDIS), Fakt("Notiz gibt es nicht mehr.", "Doku/weg.md"))
    erg = erinnern("Qdrant Vektoren", 3, idx, wurzel, FakeEinbetter(), None, DOKU, gedaechtnis=g)
    assert erg["fakten"] == [
        {"text": "Qdrant speichert Vektoren.", "pfad": "knowledge/" + QDRANT, "titel": "Qdrant"},
        {"text": "Redis haelt Warteschlangen.", "pfad": "knowledge/" + REDIS, "titel": "Redis"}]
    assert erg["abschnitte"] and erg["hinweis"] is None


def test_erinnern_ohne_gedaechtnis_hat_keine_fakten(idx, wurzel):
    assert "fakten" not in erinnern("Qdrant Vektoren", 3, idx, wurzel, FakeEinbetter(), None, DOKU)


def test_erinnern_fakten_zahl_und_bereich(idx, wurzel):
    g = gedaechtnis_mit(*[Fakt(f"Fakt {n}", QDRANT) for n in range(12)], Fakt("Video schneidet.", SPACE))
    erg = erinnern("Qdrant Vektoren", 3, idx, wurzel, FakeEinbetter(), None, DOKU, gedaechtnis=g, fakten_anzahl=8)
    assert [f["text"] for f in erg["fakten"]] == [f"Fakt {n}" for n in range(8)]
    erg = erinnern("Qdrant Vektoren", 3, idx, wurzel, FakeEinbetter(), None, DOKU, bereich="Doku/Spaces", gedaechtnis=g)
    assert [f["pfad"] for f in erg["fakten"]] == ["knowledge/" + SPACE]


def test_erinnern_faellt_das_gedaechtnis_aus_bleiben_die_abschnitte(idx, wurzel):
    erg = erinnern("Qdrant Vektoren", 3, idx, wurzel, FakeEinbetter(), None, DOKU,
                   gedaechtnis=FakeGedaechtnis(gestoert=True))
    assert erg["fakten"] == [] and erg["abschnitte"] and erg["hinweis"] == HINWEIS_OHNE_FAKTEN


def test_erinnern_wartet_nicht_auf_ein_langsames_gedaechtnis(idx, wurzel):
    g = gedaechtnis_mit(Fakt("Qdrant speichert Vektoren.", QDRANT), verzoegerung_s=2.0)
    start = time.monotonic()
    erg = erinnern("Qdrant Vektoren", 3, idx, wurzel, FakeEinbetter(), None, DOKU, gedaechtnis=g, fakten_frist_s=0.1)
    assert time.monotonic() - start < 1.5
    assert erg["fakten"] == [] and HINWEIS_OHNE_FAKTEN in erg["hinweis"] and erg["abschnitte"]


def test_erinnern_fakten_auch_bei_stichwortsuche(idx, wurzel):
    g = gedaechtnis_mit(Fakt("Qdrant speichert Vektoren.", QDRANT))
    erg = erinnern("Qdrant Vektoren", 3, idx, wurzel, FakeEinbetter(erreichbar=False), None, DOKU, gedaechtnis=g)
    assert erg["modus"] == "stichwort" and [f["pfad"] for f in erg["fakten"]] == ["knowledge/" + QDRANT]


def test_erinnern_ohne_freigabe_fragt_das_gedaechtnis_nicht(idx, wurzel):
    g = gedaechtnis_mit(Fakt("Qdrant speichert Vektoren.", QDRANT))
    assert "fehler" in erinnern("Qdrant", 3, idx, wurzel, FakeEinbetter(), None, (), gedaechtnis=g)
    assert g.aufrufe == []


# --- Dienst ---------------------------------------------------------------------------------------

def _env(tmp_path, wurzel, **mehr) -> dict:
    return {"WISSEN_ORDNER": str(wurzel), "WISSEN_INDEX": str(tmp_path / "i2" / "w.sqlite"),
            "EMBED_MODELL": FakeEinbetter.modell, "EMBED_DIM": str(FakeEinbetter.dim), **mehr}


def test_einstellungen_gedaechtnis(tmp_path, wurzel):
    e = einstellungen_laden(_env(tmp_path, wurzel))
    assert e.hindsight_url == "" and baue_gedaechtnis(e) is None
    e = einstellungen_laden(_env(tmp_path, wurzel, HINDSIGHT_URL="http://127.0.0.1:8888", HINDSIGHT_BANK="vm",
                                 AUFNAHME_ABSTAND_S="1800", AUFNAHME_HOECHSTENS="5", SPERRLISTE_DATEI="/x/sperr.txt"))
    assert (e.hindsight_bank, e.aufnahme_abstand_s, e.aufnahme_hoechstens, e.sperrliste_datei) == (
        "vm", 1800, 5, "/x/sperr.txt")
    assert isinstance(baue_gedaechtnis(e), HindsightGedaechtnis)
    with pytest.raises(ValueError):
        baue_gedaechtnis(einstellungen_laden(_env(tmp_path, wurzel, HINDSIGHT_URL="http://10.1.2.3:8888")))


def test_server_erinnern_mit_fakten(tmp_path, wurzel, idx):
    e = einstellungen_laden(_env(tmp_path, wurzel, ERINNERN_ORDNER="Doku/"))
    g = gedaechtnis_mit(Fakt("Qdrant speichert Vektoren.", QDRANT), Fakt("Die Kundin zahlt.", KUNDE))
    server = baue_server(e, FakeEinbetter(), index=idx, gedaechtnis=g)
    roh = asyncio.run(server.call_tool("erinnern", {"frage": "Qdrant speichert Vektoren"}))
    inhalte = roh[0] if isinstance(roh, tuple) else roh
    erg = json.loads(inhalte[0].text)
    assert [f["pfad"] for f in erg["fakten"]] == ["knowledge/" + QDRANT]


def test_aufnahme_startet_nur_mit_sperrliste(tmp_path, wurzel):
    g = FakeGedaechtnis()
    ohne = einstellungen_laden(_env(tmp_path, wurzel, ERINNERN_ORDNER="Doku/"))
    assert baue_aufnahme(ohne, None) is None                                   # kein Gedaechtnis
    assert baue_aufnahme(einstellungen_laden(_env(tmp_path, wurzel)), g) is None   # nichts freigegeben
    assert baue_aufnahme(einstellungen_laden(_env(tmp_path, wurzel, ERINNERN_ORDNER="Doku/",
                                                  AUFNAHME_ABSTAND_S="0")), g) is None
    datei = tmp_path / "sperr.txt"
    datei.write_text("mustermann\n", encoding="utf-8")
    faden = baue_aufnahme(einstellungen_laden(_env(tmp_path, wurzel, ERINNERN_ORDNER="Doku/",
                                                   SPERRLISTE_DATEI=str(datei))), g)
    try:
        assert faden.runde()["aufgenommen"] == 3 and set(g.dokumente) == {QDRANT, REDIS, SPACE}
        datei.unlink()
        assert faden.runde() is None and len(g.dokumente) == 3                 # ohne Sperrliste laeuft nichts
    finally:
        faden.buch.close()


# --- Funde der unabhaengigen Pruefung (26.12.2026) --------------------------------------------------

import http.server  # noqa: E402
import threading  # noqa: E402
import unicodedata  # noqa: E402

from wissen_suche.erinnern import freigegebene, ordner_liste  # noqa: E402
from wissen_suche.indexer import bestand_scannen  # noqa: E402


@pytest.mark.parametrize("eintrag, text", [
    ("müller-lüdenscheidt", "Herr Müller-Lüdenscheidt ruft an."),
    ("kunde42", "Der Auftrag von Kunde42 liegt vor."),
    ("beispiel.de", "Die Seite beispiel.de ist neu."),
    ("o'brien", "Frau O'Brien hat unterschrieben."),
    ("rené", "René hat geliefert."),
    ("müller", "Herr Mueller ruft an."),                       # Umschrift
    ("mustermann", "Die MustermannGmbH zahlt."),                # zusammengeschrieben
    ("mustermann", "Firma mustermanngmbh zahlt."),
    ("erika muster", "Muster, Erika hat bestellt."),            # umgekehrte Folge
    ("erika muster", "Erika Musters Auftrag."),                 # Genitiv
    ("mustermann", "Frau MUSTERMANN hat bestellt."),
    ("müller", unicodedata.normalize("NFD", "Herr Müller ruft an.")),
])
def test_sperrliste_trifft_auch_schwierige_schreibweisen(eintrag, text):
    assert gruende(text, frozenset({eintrag})) == ["name"]


def test_sperrliste_kurze_eintraege_nur_als_ganzes_wort():
    assert gruende("Der Abt kam vorbei.", frozenset({"abt"})) == ["name"]
    assert gruende("Die Abteilung tagt.", frozenset({"abt"})) == []


def test_sperrliste_mit_bom_und_nfd(tmp_path):
    datei = tmp_path / "sperr.txt"
    datei.write_bytes(b"\xef\xbb\xbf" + unicodedata.normalize("NFD", "Müller\nMustermann\n").encode("utf-8"))
    liste = sperrliste_laden(datei)
    assert gruende("Frau Mustermann hat bestellt.", liste) == ["name"]
    assert gruende("Herr Müller ruft an.", liste) == ["name"]


@pytest.mark.parametrize("text, grund", [
    ("Erreichbar unter fe80::1c2d:3e4f im Netz.", "ipv6"),
    ("Tailnet fd7a:115c:a1e0::1 antwortet.", "ipv6"),
    ("Der Speicher heisst nas.intern im Haus.", "hostname"),
    ("Der Wirt pve.home.arpa ist an.", "hostname"),
    ("Freigabe unter \\\\NAS01\\kunden liegt bereit.", "hostname"),
    ("Schreib an info@müller-büro.de bitte.", "email"),
    ("Schreib an erika (at) beispiel.de bitte.", "email"),
    ("Ruf an unter 089 12 34 56 78 bitte.", "telefon"),
    ("Ruf an unter +49 (0) 89 1234567 bitte.", "telefon"),
    ("Mobil 0171-12 34 567 abends.", "telefon"),
    ("Karte 4111 1111 1111 1111 hinterlegt.", "nummer"),
    ("Steuer-ID: 12 345 678 901 liegt vor.", "nummer"),
    ("Sie ist geb. 01.02.1980 und wohnt hier.", "persoenlich"),
    ("Passwort: hunter2", "schluessel"),
    ("Passwort: S!cher#99", "schluessel"),
    ("PW: abc12345xyz", "schluessel"),
    ("Kopf Authorization: Bearer abcdefgh12345", "schluessel"),
    ("Sie wohnt im Musterweg 3 oben.", "anschrift"),
    ("Termin beim Zahnarzt am Montag.", "persoenlich"),
    ("Die Schufa hat geantwortet.", "persoenlich"),
])
def test_pruefung_erkennt_weitere_formen(text, grund):
    assert grund in gruende(text, KEINE)


@pytest.mark.parametrize("text", [
    "Die Notiz darf hoechstens 12000 Zeichen haben.",
    "Ollama lauscht auf Port 11434 Ollama-seitig, Puffer 65536 Bytes.",
    "Der Dienst lauscht auf 127.0.0.1:3240 und localhost:3240, gebunden an 0.0.0.0.",
    "Einstellungen stehen in .claude/settings.local.json und in .env.local.",
    "Der Lauf begann bei 1766620800 und endete spaeter.",
    "Die Kundennummer wird automatisch vergeben.",
])
def test_pruefung_laesst_technische_doku_durch(text):
    assert gruende(text, KEINE) == []


def test_pruefung_kopf_nur_am_anfang_und_mit_crlf():
    hexwert = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0"
    assert gruende(f'---\r\ncommit: "{hexwert}"\r\n---\r\n\r\nQdrant speichert Vektoren.\r\n', KEINE) == []
    assert gruende(f'---\ntitel: "x"\n---\n\nText davor.\n\ncommit: "{hexwert}"\n', KEINE) == ["zufallswert"]


def test_pruefung_bleibt_schnell_bei_langen_zeichenketten():
    start = time.monotonic()
    gruende("a" * 12000 + " " + "-" * 12000, KEINE)
    assert time.monotonic() - start < 1.0


def test_aufnahme_prueft_auch_pfad_und_titel(wurzel, buch):
    schreiben(wurzel, "Doku/Kunden/Mustermann Angebot.md", "# Angebot\n\nDas Angebot ist fertig." + FUELL + "\n")
    schreiben(wurzel, "Doku/Zugang 10.0.0.7.md", "# Zugang\n\nDer Zugang steht." + FUELL + "\n")
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, DOKU, buch, g, frozenset({"mustermann"}))
    assert set(g.dokumente) == {QDRANT, REDIS, SPACE}
    assert dict(buch.gesperrte()) == {"Doku/Kunden/Mustermann Angebot.md": "name", "Doku/Zugang 10.0.0.7.md": "ip"}


class Halbtot(FakeGedaechtnis):
    """Nimmt auf, aber die Antwort kommt nicht an (Frist abgelaufen)."""

    def aufnehmen(self, dokument, text, titel, zeit=None):
        super().aufnehmen(dokument, text, titel, zeit)
        if dokument in self.antwort_fehlt:
            raise GedaechtnisGestoert("Frist")


def test_aufnahme_unklarer_ausgang_wird_spaeter_geloescht(wurzel, buch):
    g = Halbtot()
    g.antwort_fehlt = {REDIS}
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert REDIS in g.dokumente and buch.eintraege()[REDIS].im_gedaechtnis      # vielleicht drin = drin
    (wurzel / REDIS).unlink()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert REDIS not in g.dokumente


def test_aufnahme_ueberlebt_eine_ausnahme_in_einem_auftrag(wurzel, buch):
    class Kaputt(FakeGedaechtnis):
        def aufnehmen(self, dokument, text, titel, zeit=None):
            if dokument == REDIS:
                raise ValueError("unerwartet")
            super().aufnehmen(dokument, text, titel, zeit)

    g = Kaputt()
    erg = aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert erg["aufgenommen"] == 2 and erg["fehler"] == 1
    assert buch.eintraege()[QDRANT].status == "aufgenommen" and buch.eintraege()[REDIS].status == "offen"


def test_aufnahme_versucht_gescheiterte_notizen_nach_einem_tag_wieder(wurzel, buch):
    g = FakeGedaechtnis(scheitert_an={REDIS})
    for _ in range(3):
        aufnahme_runde(wurzel, DOKU, buch, g, KEINE, jetzt=1000.0)
    g.scheitert_an.clear()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE, jetzt=1000.0 + 3600)
    assert buch.eintraege()[REDIS].status == "fehler"
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE, jetzt=1000.0 + 90000)
    assert buch.eintraege()[REDIS].status == "aufgenommen"


def test_aufnahme_nur_geaenderte_kopfzeile_kostet_nichts(wurzel, buch):
    kopf = '---\ncommit: "{}"\n---\n\n# Dienst\n\nDer Dienst laeuft.' + FUELL + "\n"
    schreiben(wurzel, "Doku/Dienst.md", kopf.format("a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0"))
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert "Doku/Dienst.md" in g.dokumente             # der Kopf des Doku-Generators sperrt die Notiz nicht
    g.aufrufe.clear()
    schreiben(wurzel, "Doku/Dienst.md", kopf.format("b1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0"))
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert [a for a in g.aufrufe if a[0] != "gesund"] == []


def test_aufnahme_loescht_nicht_massenhaft(wurzel, buch):
    for n in range(20):
        schreiben(wurzel, f"Doku/Viele/N{n}.md", f"# N{n}\n\nNotiz Nummer {n} beschreibt einen Dienst." + FUELL + "\n")
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    erg = aufnahme_runde(wurzel, ("Doku/Spaces/",), buch, g, KEINE)
    assert erg["loeschen_ausgesetzt"] and erg["geloescht"] == 0 and len(g.dokumente) == 23
    erg = aufnahme_runde(wurzel, ("Doku/Spaces/",), buch, g, KEINE, loesch_schutz=False)
    assert erg["geloescht"] == 22 and set(g.dokumente) == {SPACE}


def test_aufnahme_ersetzt_immer_durch_loeschen_und_aufnehmen(wurzel, buch):
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, ("Doku/Spaces/",), buch, g, KEINE)
    assert [a for a in g.aufrufe if a[0] != "gesund"] == [("loeschen", SPACE), ("aufnehmen", SPACE)]


def test_aufnahme_notiz_mit_nfd_namen(wurzel, buch):
    nfd = unicodedata.normalize("NFD", "Über.md")
    schreiben(wurzel, "Doku/" + nfd, "# Ueber\n\nUeber den Dienst." + FUELL + "\n")
    if not (wurzel / "Doku" / nfd).exists() or (wurzel / "Doku" / unicodedata.normalize("NFC", nfd)).exists():
        pytest.skip("Dateisystem gleicht Schreibweisen an")
    g = FakeGedaechtnis()
    aufnahme_runde(wurzel, DOKU, buch, g, KEINE)
    assert unicodedata.normalize("NFC", "Doku/Über.md") in g.dokumente


def test_freigabe_verweis_mit_nfd_namen_und_auf_versteckten_ordner(wurzel):
    schreiben(wurzel, "Doku/.versteckt/Intern.md", "# Intern\n\nNur intern." + FUELL + "\n")
    try:
        (wurzel / "Doku" / unicodedata.normalize("NFD", "Über.md")).symlink_to(wurzel / KUNDE)
        (wurzel / "Doku" / "Versteckt.md").symlink_to(wurzel / "Doku" / ".versteckt" / "Intern.md")
    except OSError:
        pytest.skip("hier lassen sich keine Verweise anlegen")
    frei = freigegebene(wurzel, bestand_scannen(wurzel), DOKU)
    assert frei == {QDRANT, REDIS, SPACE}


def test_freigabe_ordner_in_nfd():
    assert ordner_liste(unicodedata.normalize("NFD", "Über uns/")) == (unicodedata.normalize("NFC", "Über uns/"),)


class _Wirt(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"status": "healthy"}')

    def log_message(self, *_):
        pass


def test_hindsight_umgeht_einen_proxy_aus_der_umgebung(monkeypatch):
    wirt = http.server.HTTPServer(("127.0.0.1", 0), _Wirt)
    threading.Thread(target=wirt.serve_forever, daemon=True).start()
    try:
        for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
            monkeypatch.setenv(name, "http://127.0.0.1:9")
        for name in ("no_proxy", "NO_PROXY"):
            monkeypatch.delenv(name, raising=False)
        assert HindsightGedaechtnis(f"http://127.0.0.1:{wirt.server_address[1]}").gesund() is True
    finally:
        wirt.shutdown()
        wirt.server_close()


def test_hindsight_gesund_und_adresse_genau():
    assert HindsightGedaechtnis("http://127.0.0.1:1", oeffnen=Oeffner([_Antwort({"status": "unhealthy"})])).gesund() is False
    for url in ("http://127.0.0.1:8888/pfad", "http://127.0.0.1:8888?x=1", "http://nutzer@127.0.0.1:8888"):
        with pytest.raises(ValueError):
            HindsightGedaechtnis(url)


def test_hindsight_pausiert_den_abruf_nach_einer_stoerung():
    o = Oeffner([urllib.error.URLError("zu"), _Antwort({"results": []})])
    uhr = [100.0]
    g = HindsightGedaechtnis("http://127.0.0.1:1", oeffnen=o, uhr=lambda: uhr[0])
    with pytest.raises(GedaechtnisGestoert):
        g.abrufen("frage")
    with pytest.raises(GedaechtnisGestoert):
        g.abrufen("frage")                                     # in der Pause: gar keine Anfrage
    assert len(o.anfragen) == 1
    uhr[0] += 61
    assert g.abrufen("frage") == [] and len(o.anfragen) == 2


def test_dienst_startet_auch_ohne_sperrliste_aber_ohne_aufnahme(tmp_path, wurzel, caplog):
    g = FakeGedaechtnis()
    e = einstellungen_laden(_env(tmp_path, wurzel, ERINNERN_ORDNER="Doku/"))
    faden = baue_aufnahme(e, g)
    try:
        assert faden is not None and faden.runde() is None and g.dokumente == {}
        assert any("SPERRLISTE_DATEI" in r.getMessage() for r in caplog.records)
    finally:
        faden.buch.close()


def test_hindsight_loeschen_unterscheidet_fehlendes_dokument_von_fehlender_route():
    def fehlt(koerper):
        return urllib.error.HTTPError("u", 404, "fehlt", {}, io.BytesIO(koerper))

    g = HindsightGedaechtnis("http://127.0.0.1:1", oeffnen=Oeffner([fehlt(b'{"detail":"Document not found"}')]))
    g.loeschen(QDRANT)                                         # so antwortet Hindsight 1.4.1: schon weg = gut
    for koerper in (b'{"detail":"Not Found"}', b"", b"<html>404</html>"):
        g = HindsightGedaechtnis("http://127.0.0.1:1", oeffnen=Oeffner([fehlt(koerper)]))
        with pytest.raises(GedaechtnisGestoert):               # die Adresse gibt es nicht: NICHT geloescht
            g.loeschen(QDRANT)


@pytest.mark.parametrize("text", [
    "Diagnose im Container: zuerst die Logs lesen.",
    "Der Filter schwärzt Namen im Log und schwärzte frueher auch Pfade.",
    "Technische Schulden bauen wir im naechsten Schritt ab.",
])
def test_pruefung_schlagworte_treffen_keine_technik(text):
    assert gruende(text, KEINE) == []


@pytest.mark.parametrize("text", [
    "Termin beim Hausarzt am Montag.",
    "Die Ärztin hat angerufen.",
    "Die Schulden bei der Bank sind getilgt.",
])
def test_pruefung_schlagworte_treffen_persoenliches(text):
    assert gruende(text, KEINE) == ["persoenlich"]


def test_hindsight_abruf_in_noch_leerer_sammlung_ist_leer_und_keine_stoerung():
    def fehlt(koerper):
        return urllib.error.HTTPError("u", 404, "fehlt", {}, io.BytesIO(koerper))

    o = Oeffner([fehlt(b'{"detail":"Bank \'vibemind\' not found"}'), _Antwort({"results": []})])
    g = HindsightGedaechtnis("http://127.0.0.1:1", oeffnen=o)
    assert g.abrufen("frage") == []                            # vor der ersten Aufnahme gibt es die Sammlung nicht
    assert g.abrufen("frage") == [] and len(o.anfragen) == 2   # und das loest keine Pause aus
    g = HindsightGedaechtnis("http://127.0.0.1:1", oeffnen=Oeffner([fehlt(b'{"detail":"Not Found"}')]))
    with pytest.raises(GedaechtnisGestoert):                   # die Adresse gibt es nicht: gestoert
        g.abrufen("frage")


# --- Trockenlauf: was sperrte die Pruefung, ohne Gedaechtnis und ohne Buch ------------------------

from wissen_suche import aufnahme as aufnahme_modul  # noqa: E402
from wissen_suche.aufnahme import trockenlauf  # noqa: E402


def test_trockenlauf_zaehlt_nach_grund_und_nennt_keine_pfade(wurzel):
    schreiben(wurzel, "Doku/Kontakt.md", "# Kontakt\n\nSchreib an jemand@beispiel.de, Tel. +49 89 1234567." + FUELL + "\n")
    schreiben(wurzel, "Doku/Person.md", "# Person\n\nFrau Mustermann hat bestellt." + FUELL + "\n")
    schreiben(wurzel, "Doku/Lang.md", "# Lang\n\n" + "wort " * 4000)
    erg = trockenlauf(wurzel, DOKU, frozenset({"mustermann"}))
    assert erg == {"notizen": 6, "sauber": 3, "gesperrt": 2, "zu_lang": 1,
                   "gruende": {"email": 1, "name": 1, "telefon": 1}}
    assert "Doku" not in json.dumps(erg)                    # nur Zahlen, nie Pfade oder Werte


def test_trockenlauf_sieht_nur_freigegebene_notizen(wurzel):
    assert trockenlauf(wurzel, DOKU, KEINE)["notizen"] == 3     # die Kundennotiz zaehlt nicht mit
    assert trockenlauf(wurzel, (), KEINE)["notizen"] == 0


def test_trockenlauf_von_hand_braucht_kein_gedaechtnis_und_legt_kein_buch_an(wurzel, tmp_path, monkeypatch, capsys):
    liste = tmp_path / "sperrliste.txt"
    liste.write_text("Mustermann\n", encoding="utf-8")
    schreiben(wurzel, "Doku/Person.md", "# Person\n\nFrau Mustermann hat bestellt." + FUELL + "\n")
    for name in ("HINDSIGHT_URL", "EINBETTER_ART"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("WISSEN_ORDNER", str(wurzel))
    monkeypatch.setenv("WISSEN_INDEX", str(tmp_path / "index" / "w.sqlite"))
    monkeypatch.setenv("ERINNERN_ORDNER", "Doku/")
    monkeypatch.setenv("SPERRLISTE_DATEI", str(liste))
    assert aufnahme_modul.main(["--trocken"]) == 0
    aus = json.loads(capsys.readouterr().out)
    assert aus["notizen"] == 4 and aus["gesperrt"] == 1 and aus["gruende"] == {"name": 1}
    assert not (tmp_path / "index").exists()                # kein Buch, kein Index angelegt


def test_trockenlauf_von_hand_ohne_sperrliste_scheitert(wurzel, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("WISSEN_ORDNER", str(wurzel))
    monkeypatch.setenv("WISSEN_INDEX", str(tmp_path / "index" / "w.sqlite"))
    monkeypatch.setenv("ERINNERN_ORDNER", "Doku/")
    monkeypatch.delenv("SPERRLISTE_DATEI", raising=False)
    assert aufnahme_modul.main(["--trocken"]) == 2          # ohne Namensliste waere die Zahl geschoent
    assert "SPERRLISTE_DATEI" in capsys.readouterr().err
