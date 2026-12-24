"""Werkbank-Arbeiter: Fake-API zeichnet die Aufrufe auf; Modell, Stimme, Render und Kontext sind Fakes."""
import http.client
import io
import json
import re
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

from spaces.marketing.claw.video_kontext import Dokument, Kontext
from spaces.marketing.claw.video_slides import layout_variante
from spaces.marketing.workers import werkbank_arbeiter as wa
from spaces.marketing.workers.bild_worker import ApiFehler
from spaces.marketing.workers.werkbank_arbeiter import BudgetErschoepft, ein_durchlauf

AID_A = "0123abcd-1111-4222-8333-444455556666"
AID_B = "feedbeef-1111-4222-8333-444455556666"
SATZ = ("Das ist der erste Satz über das Thema der Szene und er ist lang genug. "
        "Hier folgt der zweite Satz mit einer kurzen Erklärung für die Zuschauer. "
        "Zum Schluss kommt ein dritter Satz, der alles zusammenfasst und überleitet. "
        "Danach geht es im nächsten Abschnitt ganz in Ruhe weiter.")
BILD = {"schritte": [{"vorlage": "titel", "ab_satz": 0, "zeile": "Titel", "unterzeile": "Unter"},
                     {"vorlage": "stichpunkte", "ab_satz": 1, "ueberschrift": "Punkte", "punkte": ["eins", "zwei"]}]}
KONTEXT = Kontext([Dokument("Marke.md", "Wir sind VibeMind. Bei uns kostet es 30 % weniger.", "marke")], [])
# Abwechselnde Bilder: Nachbarszenen haben nie dieselbe Vorlagen-Folge, je zwei zusammen mindestens vier Vorlagen
# (sonst schickt die Pruefung ueber den Block jede Szene einmal zurueck). Szene 1, 4, 7, ... bekommt BILD.
BILDER = (BILD,
          {"schritte": [{"vorlage": "zitat", "ab_satz": 0, "zitat": "Gut erklärt ist halb gewonnen", "von": "Team"},
                        {"vorlage": "agenda", "ab_satz": 1, "punkte": ["Start", "Mitte", "Ende"], "aktiv": 2}]},
          {"schritte": [{"vorlage": "vergleich", "ab_satz": 0, "links": {"titel": "Vorher", "punkte": ["langsam"]},
                         "rechts": {"titel": "Nachher", "punkte": ["schnell"]}},
                        {"vorlage": "stichpunkte", "ab_satz": 1, "ueberschrift": "Punkte", "punkte": ["eins", "zwei"]},
                        {"vorlage": "zitat", "ab_satz": 2, "zitat": "Weniger ist mehr", "von": "Team"}]})


def szene_dict(nr, **kw):
    s = {"nr": nr, "sprechtext": SATZ, "bildart": "slide", "bild": BILDER[(nr - 1) % len(BILDER)], "uebergang": "schnitt",
         "belege": [], "ohne_sachaussage": True, "aendert_text": True}
    s.update(kw)
    return s


def gliederung_json(anzahl=8):
    szenen = [{"kurz": f"Szene {i}", "bildart": "slide", "quellen": ["Marke.md"] if i == 1 else []}
              for i in range(1, anzahl + 1)]
    return json.dumps({"titel": "Titel", "hook": "Hook", "stufen": [
        {"name": "Einstieg", "szenen": szenen[:3]}, {"name": "Schluss", "szenen": szenen[3:]}], "fehlt": []})


def zeile(nr, aid=AID_A, stand="geplant", **kw):
    z = {"id": f"sid-{aid[:4]}-{nr}", "auftrag": aid, "nr": nr, "stufe": "Einstieg", "kurz": f"Szene {nr}",
         "bildart": "slide", "quellen": [], "stand": stand, "variante": 0, "fassung": 0, "wunsch": None,
         "rueckgabe_von": None, "sprechtext": None, "bild": {}}
    z.update(kw)
    return z


def werk(aid=AID_A, stand="geplant", szenen=(), **kw):
    # ohne `minuten`: kein Laengenziel je Szene (sonst gingen die kurzen Testszenen alle einmal zurueck)
    w = {"auftrag": aid, "mandant": "VibeMind", "eingabe": {"thema": "Thema", "beschreibung": "Text"},
         "gliederung_stand": stand, "gliederung_fassung": 0, "gliederung": None, "gliederung_wunsch": None,
         "quellen": [], "stimme": "anna", "szenen": list(szenen), "alle_fertig": False, "video_fassung": 0,
         "video_veraltet": False, "aufrufe": 0}
    w.update(kw)
    return w


GLIEDERUNG = json.loads(gliederung_json(8))


class FakeApi:
    def __init__(self, werke=(), naechster=None, nehmen=None):
        self.werke, self.neu, self.nehmen = list(werke), naechster, dict(nehmen or {})
        self.log, self.weiter_ok = [], True
        self.selbst_n, self.selbst_fehler = {}, None       # aid -> entschieden; Ausnahme fuer jeden selbst-Ruf

    def rufe(self, name):
        return [a for n, a in self.log if n == name]

    def zaehlt(self, name):
        return len(self.rufe(name))

    def _(self, art, /, **a):
        self.log.append((art, a))

    def naechster(self):
        self._("naechster")
        return self.neu

    def arbeit(self):
        self._("arbeit")
        return self.werke

    def selbst(self, aid):
        self._("selbst", aid=aid)
        if self.selbst_fehler is not None:
            raise self.selbst_fehler
        return self.selbst_n.pop(aid, 0)

    def weiter(self, aid):
        self._("weiter", aid=aid)
        return self.weiter_ok

    def frist(self, aid):
        self._("frist", aid=aid)
        return True

    def gliederung(self, aid, gliederung, quellen):
        self._("gliederung", aid=aid, gliederung=gliederung, quellen=quellen)
        return "wb-aaaaaaaaaa"

    def szene_text(self, sid, koerper):
        self._("szene_text", sid=sid, nr=int(sid.rsplit("-", 1)[1]), **koerper)
        return "wb-bbbbbbbbbb"

    def szene_bild(self, sid, bildart, bild, quellen=None, belege=None):
        self._("szene_bild", sid=sid, bildart=bildart, bild=bild, quellen=quellen, belege=belege)
        return True

    def _szene_zeile(self, sid):
        for w in self.werke:
            for s in w.get("szenen") or []:
                if str(s.get("id")) == sid:
                    return s
        return None

    def szene_aufgegeben(self, sid, grund, wunsch):
        """Wie der Server: Grund an der Szene, wenn der Wunsch noch derselbe ist."""
        self._("szene_aufgegeben", sid=sid, grund=grund, wunsch=wunsch)
        s = self._szene_zeile(sid)
        if s is None or str(s.get("wunsch") or "") != str(wunsch or ""):
            return False
        s["aufgegeben"] = grund
        return True

    def gliederung_aufgegeben(self, aid, grund, wunsch):
        self._("gliederung_aufgegeben", aid=aid, grund=grund, wunsch=wunsch)
        for w in self.werke:
            if w["auftrag"] == aid:
                w["gliederung_aufgegeben"] = grund
                return True
        return False

    def video_gescheitert(self, aid, versuch, grund):
        self._("video_gescheitert", aid=aid, versuch=versuch, grund=grund)
        for w in self.werke:
            if w["auftrag"] == aid:
                w["video_fehler"] = grund
        return True

    def szene_nehmen(self, aid):
        self._("szene_nehmen", aid=aid)
        return self.nehmen.get(aid)

    def szene_clip(self, sid, variante, datei, dauer_s, stimme, engine):
        self._("szene_clip", sid=sid, variante=variante, datei=datei, dauer_s=dauer_s, stimme=stimme, engine=engine)
        return "wb-cccccccccc"

    def szene_fehler(self, sid, grund):
        self._("szene_fehler", sid=sid, grund=grund)
        return True

    def hinweis(self, aid, key, satz):
        self._("hinweis", aid=aid, key=key, satz=satz)
        return True

    def aufruf(self, aid):
        self._("aufruf", aid=aid)
        return 1

    def hochladen(self, aid, name, pfad):
        self._("hochladen", aid=aid, name=name, existiert=Path(pfad).is_file())


class Fragen:
    """Fake fuer shim_fragen: Gliederungsfragen bekommen `gliederung`, Szenenfragen eine Antwort je gefragter Szene."""

    def __init__(self, gliederung=None, szene=None):
        self.gliederung = gliederung if gliederung is not None else gliederung_json()
        self.szene = szene or (lambda nr, nachricht: szene_dict(nr))
        self.nachrichten = []

    def __call__(self, system, nachricht):
        self.nachrichten.append(nachricht)
        if "Schreibe die Gliederung" in nachricht:
            return self.gliederung
        nrn = sorted({int(n) for n in re.findall(r"^Szene (\d+):", nachricht, re.M)})
        return json.dumps({"szenen": [self.szene(n, nachricht) for n in nrn]})


def wirft(fehler):
    def f(system, nachricht):
        raise fehler
    return f


def sprechen_fake(text, stimme, ordner, **_):
    ordner.mkdir(parents=True, exist_ok=True)
    wav = ordner / "stimme.wav"
    wav.write_bytes(b"RIFF")
    sprechen_fake.gerufen.append((text, stimme))
    return SimpleNamespace(saetze=[1, 2, 3, 4], engine="elevenlabs", rueckfall=True, wav=wav, dauer_s=12.0)


sprechen_fake.gerufen = []


def rendern_fake(szene, gesprochen, marke, ordner, ziel):
    Path(ziel).write_bytes(b"mp4")
    return 12.04


@pytest.fixture
def F(tmp_path):
    sprechen_fake.gerufen.clear()
    return dict(kontext=lambda mandant, frage, konzept_pfad=None, stil_mandant=None: KONTEXT, sprechen=sprechen_fake, rendern=rendern_fake,
                warte=lambda s: None, marke=lambda m: {}, ordner=lambda aid8, nr: tmp_path / aid8 / f"s{nr}",
                brief=lambda: "Brief")


# --- Gliederung -------------------------------------------------------------------------------

def test_neuer_auftrag_bekommt_gliederung(F):
    api = FakeApi([werk()], naechster={"id": AID_A})
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "gliederung"
    assert api.rufe("gliederung")[0]["quellen"] == ["Marke.md"] and api.zaehlt("aufruf") == 1
    assert api.zaehlt("naechster") == 1


def test_gliederung_wunsch_steht_im_prompt(F):
    api = FakeApi([werk(gliederung_wunsch="Bitte kürzer", gliederung=GLIEDERUNG, gliederung_fassung=1)])
    f = Fragen()
    ein_durchlauf(api, fragen=f, **F)
    assert "Bitte kürzer" in f.nachrichten[0] and "Bisherige Gliederung" in f.nachrichten[0]


def test_unbrauchbare_gliederung_wird_einmal_nachgefragt_dann_gemeldet(F):
    api = FakeApi([werk()])
    f = Fragen(gliederung="kein json")
    assert ein_durchlauf(api, fragen=f, **F) == "fehler"
    assert len(f.nachrichten) == 2 and api.zaehlt("aufruf") == 2 and "Fehler" in f.nachrichten[1]
    h = api.rufe("hinweis")
    assert [x["key"] for x in h] == ["gliederung_f0"] and h[0]["satz"] == "Die Gliederung ließ sich nicht schreiben."
    ein_durchlauf(api, fragen=f, **F)                    # derselbe Stand wird nicht sofort erneut erfragt
    assert len(f.nachrichten) == 2


# --- Szenentexte ------------------------------------------------------------------------------

def test_zwoelf_szenen_brauchen_zwei_aufrufe(F):
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(n) for n in range(1, 13)])])
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "texte"
    assert api.zaehlt("aufruf") == 2 and len(api.rufe("szene_text")) == 12
    t = api.rufe("szene_text")[0]
    assert t["sprechtext"] and t["bild"] == BILD and t["uebergang"] == "schnitt" and t["quellen"] == []


def test_durchgefallene_szene_kommt_nicht_ans_tor(F):
    def szene(nr, nachricht):
        if nr == 3:
            return szene_dict(3, sprechtext=SATZ + " Es spart 40 % Kosten.")
        return szene_dict(nr)
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(n) for n in range(1, 6)])])
    f = Fragen(szene=szene)
    ein_durchlauf(api, fragen=f, **F)
    assert 3 not in [r["nr"] for r in api.rufe("szene_text")] and len(api.rufe("szene_text")) == 4
    assert api.rufe("hinweis")[0]["key"].startswith("quelle_s3") and "Szene 3" in api.rufe("hinweis")[0]["satz"]
    assert api.zaehlt("aufruf") == 2          # ein Block plus EINE gesammelte Nachfrage
    assert "40" in f.nachrichten[1] and "Szene 1" not in f.nachrichten[1].split("# Zu schreibende Szenen")[1].split("#")[0]
    ein_durchlauf(api, fragen=f, **F)         # bleibt geplant, wird ohne neuen Wunsch nicht noch einmal erfragt
    assert len(api.rufe("hinweis")) == 1
    assert "Szene 3:" not in "".join(n.split("# Zu schreibende Szenen")[1] for n in f.nachrichten[2:])


def test_nachfrage_kann_durchgefallene_szene_retten(F):
    def szene(nr, nachricht):
        if nr == 2 and "Deine letzte Antwort" not in nachricht:
            return szene_dict(2, sprechtext=SATZ + " Es spart 40 % Kosten.")
        return szene_dict(nr)
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(n) for n in range(1, 4)])])
    ein_durchlauf(api, fragen=Fragen(szene=szene), **F)
    assert sorted(r["nr"] for r in api.rufe("szene_text")) == [1, 2, 3] and not api.rufe("hinweis")


def test_rueckgabe_nur_bild_geht_ohne_text_tor(F):
    z = zeile(2, wunsch="anderes Bild", rueckgabe_von="clip", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[z])])
    f = Fragen(szene=lambda nr, n: szene_dict(nr, sprechtext="ganz anders", aendert_text=False))
    ein_durchlauf(api, fragen=f, **F)
    assert api.rufe("szene_bild") and not api.rufe("szene_text")
    assert "anderes Bild" in f.nachrichten[0]


def test_rueckgabe_mit_textaenderung_geht_ans_text_tor(F):
    z = zeile(2, wunsch="neuer Text", rueckgabe_von="clip", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[z])])
    ein_durchlauf(api, fragen=Fragen(), **F)
    assert api.rufe("szene_text") and not api.rufe("szene_bild")


def test_rueckgaben_gehen_je_szene_einzeln_ans_modell(F):
    zs = [zeile(n, wunsch="neu", rueckgabe_von="text", sprechtext=SATZ, bild=BILD) for n in (1, 2)] + [zeile(3)]
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=zs)])
    ein_durchlauf(api, fragen=Fragen(), **F)
    assert api.zaehlt("aufruf") == 3


GLEICHE_FOLGE = "Das Bild hat dieselbe Folge von Vorlagen wie Szene 1 (titel, stichpunkte); wähle eine andere."


def test_gleiche_vorlagenfolge_geht_einmal_zurueck(F):
    def szene(nr, nachricht):
        if "Deine letzte Antwort" not in nachricht:
            return szene_dict(nr, bild=BILD)            # Szene 1 und 2 mit derselben Folge
        return szene_dict(nr)                           # Szene 2 jetzt mit einer anderen
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(1), zeile(2)])])
    f = Fragen(szene=szene)
    assert ein_durchlauf(api, fragen=f, **F) == "texte"
    assert [r["nr"] for r in api.rufe("szene_text")] == [1, 2] and api.zaehlt("aufruf") == 2
    assert api.rufe("szene_text")[1]["bild"] == BILDER[1] and not api.rufe("szene_aufgegeben")
    nachfrage = f.nachrichten[1].split("# Deine letzte Antwort")[1]
    assert f"Szene 2: {GLEICHE_FOLGE}" in nachfrage and "Szene 1:" not in nachfrage


def test_muster_in_runde_zwei_gibt_nicht_auf(F):
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(1), zeile(2)])])
    f = Fragen(szene=lambda nr, n: szene_dict(nr, bild=BILD))
    ein_durchlauf(api, fragen=f, **F)
    assert sorted(r["nr"] for r in api.rufe("szene_text")) == [1, 2] and api.zaehlt("aufruf") == 2
    assert not api.rufe("szene_aufgegeben") and not api.rufe("hinweis")


@pytest.mark.parametrize("nachfrage", ["fehlt", "faellt_durch", "422"])
def test_muster_nachfrage_ohne_abgebbare_antwort_gibt_die_erste_ab(F, nachfrage):
    def szene(nr, nachricht):
        if "Deine letzte Antwort" not in nachricht:
            return szene_dict(nr, bild=BILD)            # gueltig, aber Szene 2 hat dieselbe Folge wie Szene 1
        if nachfrage == "fehlt":
            return szene_dict(99)                       # Szene 2 fehlt in der Nachfrage
        if nachfrage == "faellt_durch":
            return szene_dict(nr, sprechtext=SATZ + " Es spart 40 % Kosten.")
        return szene_dict(nr)                           # gueltig, aber die API nimmt dieses Bild nicht (422)
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(1), zeile(2)])])
    echt = api.szene_text

    def szene_text(sid, koerper):
        if koerper["bild"] == BILDER[1]:
            api._("szene_text_422", sid=sid)
            raise ApiFehler(422, "bild: abgelehnt")
        return echt(sid, koerper)
    api.szene_text = szene_text
    f = Fragen(szene=szene)
    assert ein_durchlauf(api, fragen=f, **F) == "texte"
    assert len(f.nachrichten) == 2 and f"Szene 2: {GLEICHE_FOLGE}" in f.nachrichten[1]
    assert [(r["nr"], r["bild"]) for r in api.rufe("szene_text")] == [(1, BILD), (2, BILD)]   # die erste Antwort
    assert not api.rufe("szene_aufgegeben") and not api.rufe("hinweis")
    assert api.zaehlt("szene_text_422") == (1 if nachfrage == "422" else 0)


def test_vorlagenfolge_der_fertigen_szene_davor_zaehlt(F):
    fertig = zeile(1, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[fertig, zeile(2)])])
    f = Fragen(szene=lambda nr, n: szene_dict(nr, bild=BILD))
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 2 and f"Szene 2: {GLEICHE_FOLGE}" in f.nachrichten[1]
    assert [r["nr"] for r in api.rufe("szene_text")] == [2]


def test_vorlagenfolge_eines_frueheren_blocks_im_selben_lauf_zaehlt(F):
    def szene(nr, nachricht):                           # Szene 10 und 11 mit derselben Folge, ueber die Blockgrenze
        return szene_dict(nr, bild=BILDER[0]) if nr in (10, 11) else szene_dict(nr)
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(n) for n in range(1, 13)])])
    f = Fragen(szene=szene)
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 3 and "Szene 11: Das Bild hat dieselbe Folge von Vorlagen wie Szene 10" in f.nachrichten[2]
    assert len(api.rufe("szene_text")) == 12 and not api.rufe("szene_aufgegeben")


# Laengenziel aus `minuten` (08.12.2026): 4 Minuten auf 9 Szenen sind etwa 67 Woerter je Szene (150 je Minute); unter
# 0,75 davon (50,25) geht eine Szene in der ersten Runde einmal zurueck.
LANG = SATZ + (" Damit ist dieser Teil gut verständlich erklärt und alle wissen, worauf es ankommt."
               " Im nächsten Teil schauen wir uns gemeinsam an, wie es danach weitergeht.")      # 74 Woerter
KURZ = "Hier steht ein kurzer Satz. " * 8                                                         # 40 Woerter
LAENGE_ZEILE = ("Länge: Jede Szene hat etwa 67 Wörter (das ganze Video etwa 4 Minuten). Fülle die Länge mit "
                "Inhalt aus dem Material, nicht mit Wiederholungen.")


def test_zu_kurze_szene_geht_einmal_zurueck_und_wird_dann_abgegeben(F):
    def szene(nr, nachricht):
        return szene_dict(nr, sprechtext=KURZ.strip() if nr == 3 else LANG)
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(n) for n in range(1, 10)],
                        eingabe={"thema": "Thema", "beschreibung": "Text", "minuten": 4})])
    f = Fragen(szene=szene)
    assert ein_durchlauf(api, fragen=f, **F) == "texte"
    assert len(f.nachrichten) == 2 and all(LAENGE_ZEILE in n for n in f.nachrichten)
    nachfrage = f.nachrichten[1].split("# Deine letzte Antwort")[1]
    assert ("Szene 3: Der Sprechtext hat 40 Wörter; Ziel sind etwa 67. Nimm mehr aus dem Material dazu."
            in nachfrage) and "Szene 1:" not in nachfrage
    assert sorted(r["nr"] for r in api.rufe("szene_text")) == list(range(1, 10))
    assert [r["sprechtext"] for r in api.rufe("szene_text") if r["nr"] == 3] == [KURZ.strip()]   # abgegeben
    assert not api.rufe("szene_aufgegeben") and not api.rufe("hinweis")


def test_zurueckgegebene_szene_bekommt_kein_laengenziel(F):
    """Der Wunsch des Auftraggebers ("kürzer", nur ein neues Bild) geht vor: keine Laengenzeile, keine Nachfrage."""
    zs = [zeile(n, stand="wird_erzeugt", sprechtext=LANG, bild=BILD) for n in range(1, 10) if n != 3]
    zs.append(zeile(3, wunsch="bitte kürzer", rueckgabe_von="text", sprechtext=LANG, bild=BILD))
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=zs,
                        eingabe={"thema": "Thema", "beschreibung": "Text", "minuten": 4})])
    f = Fragen(szene=lambda nr, n: szene_dict(nr, sprechtext=KURZ.strip()))
    assert ein_durchlauf(api, fragen=f, **F) == "texte"
    assert len(f.nachrichten) == 1 and "Länge: Jede Szene" not in f.nachrichten[0]
    assert [r["nr"] for r in api.rufe("szene_text")] == [3]


def test_auftrag_ohne_minuten_hat_kein_laengenziel(F):
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(n) for n in range(1, 10)],
                        eingabe={"thema": "Thema", "beschreibung": "Text"})])
    f = Fragen(szene=lambda nr, n: szene_dict(nr, sprechtext=KURZ.strip()))
    assert ein_durchlauf(api, fragen=f, **F) == "texte"
    assert len(f.nachrichten) == 1 and "Länge: Jede Szene" not in f.nachrichten[0]
    assert len(api.rufe("szene_text")) == 9 and not api.rufe("szene_aufgegeben")


# --- Erzeugen ---------------------------------------------------------------------------------

def test_clip_wird_gesprochen_gerendert_hochgeladen(F, tmp_path):
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(szenen=[z], stand="text_ok")], nehmen={AID_A: z})
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "clip"
    assert api.rufe("hochladen")[0]["name"] == "wb-0123abcd-s03-f0.mp4" and api.rufe("hochladen")[0]["existiert"]
    c = api.rufe("szene_clip")[0]
    assert c["engine"] == "chatterbox" and c["variante"] == 0 and c["datei"] == "wb-0123abcd-s03-f0.mp4"
    assert c["stimme"] == "anna" and c["dauer_s"] == 12.04 and sprechen_fake.gerufen == [(SATZ, "anna")]
    assert not (tmp_path / "0123abcd" / "s3").exists()      # nach dem Upload aufgeraeumt


def test_clipname_traegt_die_variante(F):
    z = zeile(12, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD, variante=2)
    api = FakeApi([werk(szenen=[z], stand="text_ok")], nehmen={AID_A: z})
    ein_durchlauf(api, **F)
    assert api.rufe("hochladen")[0]["name"] == "wb-0123abcd-s12-f2.mp4" and api.rufe("szene_clip")[0]["variante"] == 2


# --- Nur Ton neu behaelt das Layout (Migration 115) -------------------------------------------------------------

def test_befund_neue_variante_schiebt_das_layout():
    """Befund (15.12.): variante + 1 allein schiebt jede Szene ins naechste Layout (nur gelesen, video_slides)."""
    for nr in range(1, 8):
        for n in range(0, 5):
            assert layout_variante({"nr": nr, "variante": n}) != layout_variante({"nr": nr, "variante": n + 1}), (nr, n)


def _gerendert(F, z) -> tuple[dict, "FakeApi"]:
    """Eine Szene einmal erzeugen; gibt das szene-dict zurueck, das an rendern ging, und die Fake-API."""
    gesehen = []
    F["rendern"] = lambda szene, *rest: gesehen.append(szene) or rendern_fake(szene, *rest)
    api = FakeApi([werk(szenen=[z], stand="text_ok")], nehmen={AID_A: z})
    assert ein_durchlauf(api, **F) == "clip"
    assert len(gesehen) == 1
    return gesehen[0], api


@pytest.mark.parametrize("nr", [1, 2, 3, 5])
def test_nur_ton_neu_behaelt_das_layout(F, nr):
    """Nur Ton neu: variante + 1 und layout_versatz - 1 -> gleiches Layout, auch nach zwei Klicks in Folge.
    Dateiname und Clip-Meldung tragen weiter die echte variante aus der Zeile."""
    vorher, _ = _gerendert(F, zeile(nr, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD, variante=2,
                                    layout_versatz=0))
    for klicks in (1, 2):
        z = zeile(nr, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD, variante=2 + klicks, layout_versatz=-klicks)
        szene, api = _gerendert(F, z)
        assert layout_variante(szene) == layout_variante(vorher), klicks
        assert api.rufe("hochladen")[0]["name"] == f"wb-0123abcd-s{nr:02d}-f{2 + klicks}.mp4"
        assert api.rufe("szene_clip")[0]["variante"] == 2 + klicks
        assert z["variante"] == 2 + klicks              # die Zeile selbst bleibt unveraendert


def test_clip_ablehnen_ohne_wunsch_wechselt_das_layout_wie_heute(F):
    """Clip abgelehnt ohne Wunsch (112 video_entscheiden): variante + 1, layout_versatz bleibt -> neues Layout."""
    vorher, _ = _gerendert(F, zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD, variante=4,
                                    layout_versatz=-1))
    szene, api = _gerendert(F, zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD, variante=5,
                                     layout_versatz=-1))
    assert layout_variante(szene) != layout_variante(vorher)
    assert layout_variante(szene) == layout_variante({"nr": 3, "variante": 5 - 1})
    assert api.rufe("szene_clip")[0]["variante"] == 5


@pytest.mark.parametrize("ohne", [{}, {"layout_versatz": None}])
def test_zeile_ohne_layout_versatz_wie_bisher(F, ohne):
    """Alter Server ohne das Feld (oder ohne Wert): es gilt 0, das Layout folgt der variante wie bisher."""
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD, variante=2, **ohne)
    szene, api = _gerendert(F, z)
    assert layout_variante(szene) == layout_variante({"nr": 3, "variante": 2})
    assert szene["variante"] == 2 and api.rufe("szene_clip")[0]["variante"] == 2
    assert api.rufe("hochladen")[0]["name"] == "wb-0123abcd-s03-f2.mp4"


def test_renderfehler_meldet_szene_und_haelt_andere_nicht_auf(F, tmp_path):
    za, zb = zeile(3, AID_A, "wird_erzeugt", sprechtext=SATZ, bild=BILD), zeile(1, AID_B, "wird_erzeugt", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(AID_A, "text_ok", [za]), werk(AID_B, "text_ok", [zb])], nehmen={AID_A: za, AID_B: zb})

    def rendern(szene, gesprochen, marke, ordner, ziel):
        if szene["id"] == za["id"]:
            raise RuntimeError(f"Kaputt in {ordner} bei {szene['sprechtext']}")
        return rendern_fake(szene, gesprochen, marke, ordner, ziel)
    F["rendern"] = rendern
    ein_durchlauf(api, **F)
    assert api.rufe("szene_fehler")[0]["sid"] == za["id"] and api.rufe("szene_clip")[0]["sid"] == zb["id"]
    assert (tmp_path / "0123abcd" / "s3").exists() and not (tmp_path / "feedbeef" / "s1").exists()   # Fehler bleibt zur Diagnose


@pytest.mark.parametrize("wo, fehler", [
    ("sprechen", http.client.RemoteDisconnected("Sprechtext Anna C:\\geheim")),
    ("sprechen", OSError("C:\\Users\\geheim\\stimme.wav")),
    ("rendern", ValueError(SATZ)),
    ("hochladen", ApiFehler(500, "C:\\Users\\x " + SATZ)),
])
def test_fehlertext_ohne_prompt_und_pfad(F, wo, fehler):
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(szenen=[z], stand="text_ok")], nehmen={AID_A: z})
    if wo == "sprechen":
        F["sprechen"] = lambda *a, **k: (_ for _ in ()).throw(fehler)
    elif wo == "rendern":
        F["rendern"] = lambda *a, **k: (_ for _ in ()).throw(fehler)
    else:
        api.hochladen = lambda *a, **k: (_ for _ in ()).throw(fehler)
    assert ein_durchlauf(api, **F) == "fehler"
    grund = api.rufe("szene_fehler")[0]["grund"]
    assert "C:\\" not in grund and "Sprechtext" not in grund and SATZ[:20] not in grund and "geheim" not in grund
    assert len(grund) < 120 and type(fehler).__name__ in grund


def test_hoechstens_eine_szene_je_werk_und_durchlauf(F):
    zs = [zeile(n, stand="text_ok", sprechtext=SATZ, bild=BILD) for n in (1, 2)]
    api = FakeApi([werk(szenen=zs, stand="text_ok")], nehmen={AID_A: zs[0]})
    ein_durchlauf(api, **F)
    assert api.zaehlt("szene_nehmen") == 1 and len(api.rufe("szene_clip")) == 1


def test_stale_variante_409_beim_clip_ist_kein_fehler(F):
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(szenen=[z], stand="text_ok")], nehmen={AID_A: z})

    def clip(*a, **k):
        raise ApiFehler(409, "Die Szene nimmt gerade keinen Clip an")
    api.szene_clip = clip
    assert ein_durchlauf(api, **F) != "fehler" and not api.rufe("szene_fehler")


# --- Budget -----------------------------------------------------------------------------------

def test_budget_erschoepft_meldet_einmal_und_rendert_weiter(F):
    z = zeile(1, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(AID_A), werk(AID_B, "text_ok", [z])], nehmen={AID_B: z})
    assert ein_durchlauf(api, fragen=wirft(BudgetErschoepft()), **F) == "budget"
    ein_durchlauf(api, fragen=wirft(BudgetErschoepft()), **F)
    h = api.rufe("hinweis")
    assert len({r["key"] for r in h}) == 1 and len(h) == 1 and api.rufe("szene_clip")
    assert re.fullmatch(r"[a-z0-9_]{1,60}", h[0]["key"]) and h[0]["key"].startswith("budget_")
    assert h[0]["satz"] == "Das Tagesbudget für Modell-Aufrufe ist aufgebraucht – morgen geht es weiter."


def test_budget_vor_erster_gliederung_verlaengert_frist(F):
    api = FakeApi([werk()])
    ein_durchlauf(api, fragen=wirft(BudgetErschoepft()), **F)
    assert api.zaehlt("frist") >= 1 and api.zaehlt("aufruf") == 0


def test_budget_ist_kein_aufruf_und_aus_dem_laufenden_werk_keine_frist(F):
    api = FakeApi([werk()])
    api.weiter_ok = False                                  # Auftrag steht schon auf werkbank
    ein_durchlauf(api, fragen=wirft(BudgetErschoepft()), **F)
    assert api.zaehlt("frist") == 0 and api.zaehlt("hinweis") == 1


def test_shim_429_budget_wird_budget_erschoepft(monkeypatch):
    def urlopen(req, timeout=None):
        raise urllib.error.HTTPError("u", 429, "x", {}, io.BytesIO(b'{"error": {"message": "budget: x", "type": "budget"}}'))
    monkeypatch.setattr(wa.urllib.request, "urlopen", urlopen)
    with pytest.raises(BudgetErschoepft):
        wa.shim_fragen("s", "n")


def test_shim_anderer_fehler_ist_llmfehler_ohne_inhalt(monkeypatch):
    def urlopen(req, timeout=None):
        raise urllib.error.HTTPError("u", 500, "x", {}, io.BytesIO(b'{"error": {"message": "geheim"}}'))
    monkeypatch.setattr(wa.urllib.request, "urlopen", urlopen)
    with pytest.raises(wa.LlmFehler) as e:
        wa.shim_fragen("s", "n")
    assert "geheim" not in str(e.value)


# --- Fertigstellen ----------------------------------------------------------------------------

def test_fertigstellen_nur_wenn_alle_fertig_und_video_fehlt_oder_veraltet(F):
    gerufen = []
    hook = lambda api, w: gerufen.append(w["auftrag"])    # noqa: E731
    api = FakeApi([werk(AID_A, "text_ok", alle_fertig=True), werk(AID_B, "text_ok", alle_fertig=True, video_fassung=1),
                   werk("11112222-0000-4000-8000-000000000000", "text_ok", alle_fertig=True, video_fassung=1, video_veraltet=True),
                   werk("33334444-0000-4000-8000-000000000000", "text_ok")])
    assert ein_durchlauf(api, fertigstellen=hook, **F) == "video"
    assert gerufen == [AID_A, "11112222-0000-4000-8000-000000000000"]
    gerufen.clear()
    ein_durchlauf(api, fertigstellen=None, **F)
    assert gerufen == []


def _fertige_szene(nr, **kw):
    return zeile(nr, **{"stand": "fertig", "variante": 0, "clip_datei": f"wb-0123abcd-s{nr:02d}-f0.mp4", **kw})


def test_fehlgeschlagenes_video_wird_nicht_alle_30_s_neu_versucht(F):
    gerufen = []

    def hook(api, w):
        gerufen.append(1)
        return "fehler"
    api = FakeApi([werk(AID_A, "text_ok", alle_fertig=True, szenen=[_fertige_szene(1), _fertige_szene(2)])])
    assert ein_durchlauf(api, fertigstellen=hook, **F) == "fehler"
    assert ein_durchlauf(api, fertigstellen=hook, **F) == "wartet"
    assert gerufen == [1]


def test_fehlgeschlagenes_video_geht_wieder_nach_neu_freigegebener_szene(F):
    gerufen = []

    def hook(api, w):
        gerufen.append(1)
        return "fehler"
    api = FakeApi([werk(AID_A, "text_ok", alle_fertig=True, szenen=[_fertige_szene(1), _fertige_szene(2)])])
    ein_durchlauf(api, fertigstellen=hook, **F)
    api.werke = [werk(AID_A, "text_ok", alle_fertig=True,
                      szenen=[_fertige_szene(1), _fertige_szene(2, variante=1, clip_datei="wb-0123abcd-s02-f1.mp4")])]
    assert ein_durchlauf(api, fertigstellen=hook, **F) == "fehler"
    assert gerufen == [1, 1]


def test_ausnahme_beim_fertigstellen_wird_ebenfalls_geparkt(F):
    gerufen = []

    def hook(api, w):
        gerufen.append(1)
        raise RuntimeError("weg")
    api = FakeApi([werk(AID_A, "text_ok", alle_fertig=True, szenen=[_fertige_szene(1)])])
    assert ein_durchlauf(api, fertigstellen=hook, **F) == "fehler"
    ein_durchlauf(api, fertigstellen=hook, **F)
    assert gerufen == [1]


def test_vorgabe_ist_video_zusammen_fertigstellen():
    import inspect

    from spaces.marketing.workers import video_zusammen
    assert inspect.signature(ein_durchlauf).parameters["fertigstellen"].default is video_zusammen.fertigstellen


class Uhr:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _gedaechtnis(api):
    return api.__dict__["_werkbank_gedaechtnis"]


def test_budget_pause_endet_und_wird_im_lauf_nicht_verschoben(F):
    uhr, api, f = Uhr(), FakeApi([werk()]), Fragen()
    ein_durchlauf(api, fragen=wirft(BudgetErschoepft()), jetzt=uhr, **F)
    ende = _gedaechtnis(api)["budget_bis"]
    assert ende == uhr.t + wa.BUDGET_PAUSE_S
    for _ in range(10):                                    # mitten in der Pause: nichts gefragt, Ende bleibt
        uhr.t += 30
        assert ein_durchlauf(api, fragen=f, jetzt=uhr, **F) == "budget"
    assert not f.nachrichten and _gedaechtnis(api)["budget_bis"] == ende
    uhr.t = ende + 1                                       # Pause vorbei: es wird wieder gefragt
    assert ein_durchlauf(api, fragen=f, jetzt=uhr, **F) == "gliederung" and f.nachrichten


def test_budget_pause_wird_bei_neuer_absage_neu_gesetzt(F):
    uhr, api = Uhr(), FakeApi([werk()])
    ein_durchlauf(api, fragen=wirft(BudgetErschoepft()), jetzt=uhr, **F)
    uhr.t += wa.BUDGET_PAUSE_S + 1
    ein_durchlauf(api, fragen=wirft(BudgetErschoepft()), jetzt=uhr, **F)
    assert _gedaechtnis(api)["budget_bis"] == uhr.t + wa.BUDGET_PAUSE_S
    assert api.zaehlt("hinweis") == 1 and api.zaehlt("frist") == 1      # Hinweis und Frist nur einmal je Tag


def test_unbrauchbare_gliederung_bleibt_geparkt_bis_fassung_oder_wunsch_sich_aendern(F):
    uhr, api, f = Uhr(), FakeApi([werk()]), Fragen(gliederung="kein json")
    ein_durchlauf(api, fragen=f, jetzt=uhr, **F)
    assert len(f.nachrichten) == 2
    uhr.t += 3 * 86400                                     # kein zeitgesteuertes Neufragen
    ein_durchlauf(api, fragen=f, jetzt=uhr, **F)
    assert len(f.nachrichten) == 2 and api.zaehlt("hinweis") == 1 and api.zaehlt("aufruf") == 2
    api.werke = [werk(gliederung_wunsch="Anders bitte", gliederung=GLIEDERUNG, gliederung_fassung=1)]
    ein_durchlauf(api, fragen=f, jetzt=uhr, **F)           # neuer Wunsch: ein neuer Versuch
    assert len(f.nachrichten) == 4
    assert [h["key"] for h in api.rufe("hinweis")] == ["gliederung_f0", "gliederung_f1"]


def test_geparkte_gliederung_haelt_den_auftrag_nicht_am_leben(F):
    api, f = FakeApi([werk()]), Fragen(gliederung="kein json")
    ein_durchlauf(api, fragen=f, **F)
    n = api.zaehlt("weiter")
    ein_durchlauf(api, fragen=f, **F)
    assert api.zaehlt("weiter") == n                       # Lease und Frist regeln den Rest


@pytest.mark.parametrize("text, erwartet", [
    (SATZ + " Es spart 40 % Kosten.", "Szene 3: Quelle fehlt – bitte Material ergänzen."),
    ("Zu kurz.", "Szene 3: Der Text passt nicht in die Länge – bitte Wunsch ergänzen."),
])
def test_endgueltige_hinweise_nennen_die_art_des_problems(F, text, erwartet):
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(3)])])
    ein_durchlauf(api, fragen=Fragen(szene=lambda nr, n: szene_dict(nr, sprechtext=text)), **F)
    h = api.rufe("hinweis")
    assert len(h) == 1 and h[0]["satz"] == erwartet and re.fullmatch(r"[a-z0-9_]{1,60}", h[0]["key"])


def test_endgueltiger_hinweis_bild_und_neutral(F):
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(3)])])
    ein_durchlauf(api, fragen=Fragen(szene=lambda nr, n: szene_dict(nr, bild={"schritte": [{"vorlage": "titel"}]})), **F)
    assert api.rufe("hinweis")[0]["satz"] == "Szene 3: Die Bildschritte ließen sich nicht bauen – bitte Wunsch ergänzen."
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(3)])])
    ein_durchlauf(api, fragen=Fragen(szene=lambda nr, n: szene_dict(nr + 1)), **F)    # Szene fehlt in der Antwort
    assert api.rufe("hinweis")[0]["satz"] == "Szene 3 ließ sich nicht schreiben – bitte Wunsch ergänzen."


QUELLE_FEHLT = "Szene 3: Quelle fehlt – bitte Material ergänzen."


def _durchfall(nr, nachricht):
    return szene_dict(nr, sprechtext=SATZ + " Es spart 40 % Kosten.")


def test_aufgegebene_szene_wird_gemeldet_und_nach_neuem_wunsch_genau_einmal_neu_versucht(F):
    """C1: zweimal durchgefallen -> Grund am Server -> kein Neufragen (auch nicht nach einem Neustart) -> neuer
    Wunsch loescht den Grund -> genau ein neuer Versuch (Frage + Nachfrage) -> wieder aufgegeben, neu gemeldet."""
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(3)])])
    f = Fragen(szene=_durchfall)
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 2
    a = api.rufe("szene_aufgegeben")
    assert a == [{"sid": "sid-0123-3", "grund": QUELLE_FEHLT, "wunsch": ""}]
    assert api.werke[0]["szenen"][0]["aufgegeben"] == QUELLE_FEHLT
    ein_durchlauf(api, fragen=f, **F)
    neustart = FakeApi(api.werke)                          # neues Gedaechtnis: der Grund am Server reicht
    ein_durchlauf(neustart, fragen=f, **F)
    assert len(f.nachrichten) == 2 and neustart.zaehlt("aufruf") == 0
    # Betreiber: neuer Wunsch (der Server loescht den Grund und haengt den Wunsch an die Historie)
    api.werke[0]["szenen"][0].update(aufgegeben=None, wunsch="Nimm die 30 %", wuensche=[{"text": "Nimm die 30 %"}])
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 4 and "Nimm die 30 %" in f.nachrichten[2]
    assert api.rufe("szene_aufgegeben")[-1]["wunsch"] == "Nimm die 30 %"
    keys = [h["key"] for h in api.rufe("hinweis")]
    assert len(keys) == 2 and len(set(keys)) == 2 and all(re.fullmatch(r"[a-z0-9_]{1,60}", k) for k in keys)
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 4


def test_aufgabe_ohne_server_haelt_das_gedaechtnis(F):
    """Scheitert die Meldung, merkt sich der Arbeiter die Aufgabe selbst (wie bisher), bis der Wunsch sich aendert."""
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(3)])])
    api.szene_aufgegeben = lambda *a: (_ for _ in ()).throw(OSError("Netz"))
    f = Fragen(szene=_durchfall)
    ein_durchlauf(api, fragen=f, **F)
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 2


def test_aufgegebene_gliederung_wird_gemeldet_und_nach_neuem_wunsch_einmal_neu_versucht(F):
    api, f = FakeApi([werk(gliederung=GLIEDERUNG, gliederung_fassung=1)]), Fragen(gliederung="kein json")
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 2
    g = api.rufe("gliederung_aufgegeben")
    assert len(g) == 1 and g[0]["aid"] == AID_A and g[0]["wunsch"] == "" and "Gliederung" in g[0]["grund"]
    ein_durchlauf(FakeApi(api.werke), fragen=f, **F)       # Neustart: der Grund am Server reicht
    assert len(f.nachrichten) == 2
    api.werke[0].update(gliederung_aufgegeben=None, gliederung_wunsch="Kürzer", gliederung_wuensche=[{"text": "Kürzer"}])
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 4 and "Kürzer" in f.nachrichten[2]
    assert [h["key"] for h in api.rufe("hinweis")] == ["gliederung_f1", "gliederung_f1_w1"]
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 4


def test_aufgegebene_gliederung_vor_erster_fassung_haelt_den_lease_nicht(F):
    api = FakeApi([werk(gliederung_aufgegeben="Die Gliederung ließ sich nicht schreiben.")])
    ein_durchlauf(api, fragen=Fragen(), **F)
    assert api.zaehlt("weiter") == 0 and api.zaehlt("aufruf") == 0


def test_szenentext_traegt_die_geprueften_belege(F):
    belege = [{"aussage": "Bei uns kostet es 30 % weniger.", "quelle": "Marke.md"}]

    def szene(nr, nachricht):
        return szene_dict(nr, sprechtext=SATZ + " Es kostet 30 % weniger.", belege=belege, ohne_sachaussage=False)
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(1)])])
    ein_durchlauf(api, fragen=Fragen(szene=szene), **F)
    t = api.rufe("szene_text")[0]
    assert t["belege"] == belege and t["quellen"] == ["Marke.md"]


def test_nur_bild_traegt_quellen_und_belege(F):
    belege = [{"aussage": "Bei uns kostet es 30 % weniger.", "quelle": "Marke.md"}]
    z = zeile(2, wunsch="anderes Bild", rueckgabe_von="clip", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[z])])
    f = Fragen(szene=lambda nr, n: szene_dict(nr, aendert_text=False, belege=belege, ohne_sachaussage=False))
    ein_durchlauf(api, fragen=f, **F)
    b = api.rufe("szene_bild")[0]
    assert b["quellen"] == ["Marke.md"] and b["belege"] == belege


def test_gescheitertes_video_wird_gemeldet_und_nach_neu_zusammenfuegen_einmal_neu_versucht(F):
    """I1: der Arbeiter parkt (Fassung, Versuch); der Grund liegt am Server (video_fehler); "Video neu
    zusammenfügen" erhoeht den Versuch und loescht den Grund -> genau ein neuer Versuch."""
    gerufen = []

    def hook(api, w):
        gerufen.append(w.get("video_versuch"))
        api.video_gescheitert(w["auftrag"], int(w.get("video_versuch") or 0), "Das Video ließ sich nicht zusammenfügen.")
        return "fehler"
    api = FakeApi([werk(AID_A, "text_ok", alle_fertig=True, szenen=[_fertige_szene(1)], video_versuch=0)])
    assert ein_durchlauf(api, fertigstellen=hook, **F) == "fehler"
    ein_durchlauf(FakeApi(api.werke), fertigstellen=hook, **F)          # Neustart: video_fehler haelt
    assert gerufen == [0]
    api.werke[0].update(video_versuch=1, video_fehler=None)
    ein_durchlauf(api, fertigstellen=hook, **F)
    ein_durchlauf(api, fertigstellen=hook, **F)
    assert gerufen == [0, 1]


def test_problemarten_nach_den_echten_pruefsaetzen():
    assert wa._problem(['Die Zahl "40" im Sprechtext hat keinen Beleg.'])[0] == "quelle"
    assert wa._problem(["Der Sprechtext hat 12 Wörter, erlaubt sind 35 bis 110.", "Unbekannte Bildart"])[0] == "laenge"
    assert wa._problem(["Schritt 2: ab_satz steigt nicht"])[0] == "bild"
    assert wa._problem(["Ein Bild braucht 2 bis 5 Schritte."])[0] == "bild"
    assert wa._problem(["Die Szene ist kein Objekt."])[0] == "text"


def test_anderer_409_beim_clip_ist_der_fehler_der_szene(F):
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(szenen=[z], stand="text_ok")], nehmen={AID_A: z})

    def clip(*a, **k):
        raise ApiFehler(409, "Die Datei liegt nicht im Ordner")
    api.szene_clip = clip
    assert ein_durchlauf(api, **F) == "fehler" and api.rufe("szene_fehler")[0]["sid"] == z["id"]


def test_gescheiterte_fehlermeldung_wird_nachgeholt_und_die_szene_nicht_neu_gerendert(F):
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(szenen=[z], stand="text_ok")], nehmen={AID_A: z})
    gerendert, gemeldet = [], []

    def rendern(*a, **k):
        gerendert.append(1)
        raise RuntimeError("x")
    F["rendern"] = rendern

    def fehler(sid, grund):
        gemeldet.append(sid)
        if len(gemeldet) < 3:
            raise OSError("Netz")
        api.nehmen.clear()                                 # der Server kennt den Fehler: die Szene wird nicht mehr vergeben
        return True
    api.szene_fehler = fehler
    ein_durchlauf(api, **F)                                # Rendern scheitert, Melden scheitert
    ein_durchlauf(api, **F)                                # Nachmelden scheitert noch, Szene wird nicht gerendert
    ein_durchlauf(api, **F)                                # Nachmelden klappt
    ein_durchlauf(api, **F)
    assert len(gerendert) == 1 and len(gemeldet) == 3


def test_lease_wird_vor_gliederung_und_nachfrage_erneuert(F):
    api, f = FakeApi([werk()]), Fragen(gliederung="kein json")
    ein_durchlauf(api, fragen=f, **F)
    namen = [n for n, _ in api.log]
    assert namen.count("weiter") >= 3 and namen.index("weiter") < namen.index("aufruf")   # am Anfang, vor der Nachfrage
    assert namen.index("weiter") < namen.index("naechster")


def test_lease_aller_auftraege_wird_vor_naechster_erneuert_auch_hinter_langen_renders(F):
    alt = werk(AID_A)                                      # alter Auftrag, noch vor der ersten Gliederung
    z = zeile(1, AID_B, "wird_erzeugt", sprechtext=SATZ, bild=BILD)
    neu = werk(AID_B, "text_ok", [z], gliederung=GLIEDERUNG, gliederung_fassung=1)
    api = FakeApi([neu, alt], nehmen={AID_B: z})
    ein_durchlauf(api, fragen=Fragen(), **F)
    namen = [(n, a.get("aid")) for n, a in api.log]
    vor = namen[:namen.index(("naechster", None))]
    assert ("weiter", AID_A) in vor and ("weiter", AID_B) not in vor     # nur Werke vor der ersten Gliederung


def test_nachfrage_wartet_kurz(F):
    pausen = []
    F["warte"] = pausen.append
    ein_durchlauf(FakeApi([werk()]), fragen=Fragen(gliederung="kein json"), **F)
    assert pausen == [wa.NOCH_EINMAL_PAUSE_S]


# 12.11.2026: 8150/8151 gehoeren der Lern-Huelle (spaces.learning.huelle); Werkbank = 8154/8155.
def test_ports_und_url():
    assert wa.PORT == 8155 and wa.TAKT_S == 30 and wa.LLM_URL.endswith(":8154/v1")
    assert wa.arbeitsordner("0123abcd", 3).parts[-4:] == ("VibeMind", "werkbank", "0123abcd", "s3")


# --- N1: gescheiterte Meldungen werden nachgeholt -------------------------------------------------

def _wackelt(echt, fehler):
    """Eine Meldung, die nacheinander die Ausnahmen aus `fehler` wirft und danach `echt` ruft."""
    fehler = list(fehler)

    def melden(*a):
        melden.gerufen.append(a)
        if fehler:
            raise fehler.pop(0)
        return echt(*a)
    melden.gerufen = []
    return melden


def test_gescheiterte_szenen_aufgabe_wird_nachgemeldet_ohne_neue_frage(F):
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(3)])])
    api.szene_aufgegeben = melden = _wackelt(api.szene_aufgegeben, [OSError("Netz"), ApiFehler(503, "weg")])
    f = Fragen(szene=_durchfall)
    ein_durchlauf(api, fragen=f, **F)                      # zweimal gefragt, Meldung scheitert
    assert len(f.nachrichten) == 2 and not api.werke[0]["szenen"][0].get("aufgegeben")
    ein_durchlauf(api, fragen=f, **F)                      # Nachmelden scheitert noch (503): nichts gefragt
    assert len(melden.gerufen) == 2 and len(f.nachrichten) == 2
    ein_durchlauf(api, fragen=f, **F)                      # Nachmelden klappt: Grund (und Wunschfeld) am Server
    assert melden.gerufen[-1] == ("sid-0123-3", QUELLE_FEHLT, "")
    assert api.werke[0]["szenen"][0]["aufgegeben"] == QUELLE_FEHLT
    ein_durchlauf(api, fragen=f, **F)                      # gemeldet ist gemeldet
    assert len(melden.gerufen) == 3 and len(f.nachrichten) == 2 and api.zaehlt("aufruf") == 2


def test_gescheiterte_gliederungs_aufgabe_wird_nachgemeldet_ohne_neue_frage(F):
    api, f = FakeApi([werk(gliederung=GLIEDERUNG, gliederung_fassung=1)]), Fragen(gliederung="kein json")
    api.gliederung_aufgegeben = melden = _wackelt(api.gliederung_aufgegeben, [OSError("Netz")])
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 2 and not api.werke[0].get("gliederung_aufgegeben")
    ein_durchlauf(api, fragen=f, **F)
    assert len(melden.gerufen) == 2 and api.werke[0]["gliederung_aufgegeben"] == wa.GRUND_GLIEDERUNG
    ein_durchlauf(api, fragen=f, **F)
    assert len(melden.gerufen) == 2 and len(f.nachrichten) == 2


def test_gescheitertes_video_wird_nachgemeldet_und_nicht_neu_zusammengefuegt(F):
    """Der echte Meldeweg von video_zusammen (_scheitern faengt die Ausnahme selbst ab)."""
    from spaces.marketing.workers import video_zusammen
    gerufen = []

    def hook(api, w):
        gerufen.append(1)
        video_zusammen._scheitern(api, w["auftrag"], "video_f1_v0", 0, "Das Video ließ sich nicht zusammenfügen.")
        return "fehler"
    api = FakeApi([werk(AID_A, "text_ok", alle_fertig=True, szenen=[_fertige_szene(1)], video_versuch=0)])
    api.video_gescheitert = melden = _wackelt(api.video_gescheitert, [OSError("Netz"), TimeoutError()])
    assert ein_durchlauf(api, fertigstellen=hook, **F) == "fehler"
    assert not api.werke[0].get("video_fehler")
    ein_durchlauf(api, fertigstellen=hook, **F)            # Nachmelden scheitert noch: nicht neu zusammengefuegt
    assert gerufen == [1] and len(melden.gerufen) == 2
    ein_durchlauf(api, fertigstellen=hook, **F)            # Nachmelden klappt: Knopf "Video neu zusammenfügen"
    assert melden.gerufen[-1] == (AID_A, 0, "Das Video ließ sich nicht zusammenfügen.")
    assert api.werke[0]["video_fehler"]
    ein_durchlauf(api, fertigstellen=hook, **F)
    assert gerufen == [1] and len(melden.gerufen) == 3


def test_nachmelden_endet_mit_einer_antwort_des_servers(F):
    """4xx (oder False) ist eine Antwort: nicht endlos wiederholen; die Szene bleibt geparkt."""
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(3)])])
    api.szene_aufgegeben = melden = _wackelt(api.szene_aufgegeben,
                                             [OSError("Netz"), ApiFehler(404, "Unbekannte Szene")])
    f = Fragen(szene=_durchfall)
    for _ in range(4):
        ein_durchlauf(api, fragen=f, **F)
    assert len(melden.gerufen) == 2 and len(f.nachrichten) == 2
    assert _gedaechtnis(api)["meldungen_offen"] == {}


def test_nach_neustart_ohne_meldung_wird_neu_versucht_und_dann_gemeldet(F):
    """Ein Neustart verliert die offene Meldung. Der Zustand folgt aus dem Server: ohne Grund dort wird die Szene
    neu versucht (zwei Aufrufe) und, scheitert sie wieder, dann gemeldet."""
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(3)])])
    api.szene_aufgegeben = lambda *a: (_ for _ in ()).throw(OSError("Netz"))
    f = Fragen(szene=_durchfall)
    ein_durchlauf(api, fragen=f, **F)
    neu = FakeApi(api.werke)                               # neues Gedaechtnis
    ein_durchlauf(neu, fragen=f, **F)
    assert len(f.nachrichten) == 4 and neu.rufe("szene_aufgegeben")[0]["grund"] == QUELLE_FEHLT
    assert api.werke[0]["szenen"][0]["aufgegeben"] == QUELLE_FEHLT
    ein_durchlauf(neu, fragen=f, **F)
    assert len(f.nachrichten) == 4


# --- N4: Grenzen der API und 422 -------------------------------------------------------------------

BELEG_OK = {"aussage": "Bei uns kostet es 30 % weniger.", "quelle": "Marke.md"}


@pytest.mark.parametrize("belege, satz, grenze", [
    ([{**BELEG_OK, "aussage": BELEG_OK["aussage"] + " " + "x" * 500}],
     "Szene 3: Eine Aussage ist zu lang – bitte Wunsch ergänzen.", "höchstens 500"),
    ([BELEG_OK] * 41, "Szene 3: Zu viele Aussagen – bitte Wunsch ergänzen.", "höchstens 40"),
])
def test_belege_ueber_den_api_grenzen_gehen_den_normalen_aufgabeweg(F, belege, satz, grenze):
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(3)])])
    f = Fragen(szene=lambda nr, n: szene_dict(nr, sprechtext=SATZ + " Es kostet 30 % weniger.", belege=belege,
                                              ohne_sachaussage=False))
    assert ein_durchlauf(api, fragen=f, **F) == "fehler"
    assert api.zaehlt("szene_text") == 0 and len(f.nachrichten) == 2 and grenze in f.nachrichten[1]
    assert api.rufe("hinweis")[0]["satz"] == satz and api.rufe("szene_aufgegeben")[0]["grund"] == satz
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 2


NEUTRAL = "Szene {nr} ließ sich nicht schreiben – bitte Wunsch ergänzen."


def test_422_beim_szenentext_wird_nachgefragt_und_dann_aufgegeben(F):
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(3)])])

    def text(sid, koerper):
        api._("szene_text", sid=sid)
        raise ApiFehler(422, "belege: ungültiger Eintrag")
    api.szene_text = text
    f = Fragen()
    assert ein_durchlauf(api, fragen=f, **F) == "fehler"
    assert api.zaehlt("szene_text") == 2 and len(f.nachrichten) == 2
    assert "Die Werkbank nahm die Szene nicht an: belege: ungültiger Eintrag" in f.nachrichten[1]
    satz = NEUTRAL.format(nr=3)
    assert api.rufe("hinweis")[0]["satz"] == satz and api.rufe("szene_aufgegeben")[0]["grund"] == satz
    assert api.rufe("hinweis")[0]["key"].startswith("text_s3")
    ein_durchlauf(api, fragen=f, **F)                      # kein Neufragen in jedem Lauf
    assert len(f.nachrichten) == 2 and api.zaehlt("szene_text") == 2


def test_422_einmal_dann_nimmt_die_nachfrage_die_szene(F):
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(3)])])
    echt, abgelehnt = api.szene_text, []

    def text(sid, koerper):
        if not abgelehnt:
            abgelehnt.append(sid)
            raise ApiFehler(422, "sprechtext: 1 bis 4000 Zeichen")
        return echt(sid, koerper)
    api.szene_text = text
    f = Fragen()
    assert ein_durchlauf(api, fragen=f, **F) == "texte"
    assert len(f.nachrichten) == 2 and api.zaehlt("szene_text") == 1 and api.zaehlt("szene_aufgegeben") == 0


def test_422_beim_nur_bild_geht_denselben_weg(F):
    z = zeile(2, wunsch="anderes Bild", rueckgabe_von="clip", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[z])])

    def bild(*a, **k):
        api._("szene_bild")
        raise ApiFehler(422, "bild.schritte: 2 bis 5 Schritte")
    api.szene_bild = bild
    f = Fragen(szene=lambda nr, n: szene_dict(nr, aendert_text=False))
    ein_durchlauf(api, fragen=f, **F)
    assert api.zaehlt("szene_bild") == 2 and len(f.nachrichten) == 2
    assert api.rufe("szene_aufgegeben")[0] == {"sid": z["id"], "grund": NEUTRAL.format(nr=2), "wunsch": "anderes Bild"}
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 2


def test_422_bei_der_gliederung_wird_aufgegeben_statt_jeden_lauf_neu_gefragt(F):
    api = FakeApi([werk()])

    def gliederung(aid, g, q):
        api._("gliederung", aid=aid)
        raise ApiFehler(422, "Jede Szene braucht einen Kurztitel")
    api.gliederung = gliederung
    f = Fragen()
    assert ein_durchlauf(api, fragen=f, **F) == "fehler"
    assert api.rufe("gliederung_aufgegeben")[0]["grund"] == wa.GRUND_GLIEDERUNG
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 1 and api.zaehlt("gliederung") == 1


def test_problemarten_der_grenzen_und_des_422():
    from spaces.marketing.claw import video_texte
    assert wa._problem([video_texte.GRENZE_VIELE + " 41 Belege"])[0] == "viele"
    assert wa._problem(['Die Quelle "x" wurde nicht geholt.', video_texte.GRENZE_AUSSAGE + " 612"])[0] == "aussage"
    assert wa._problem([video_texte.GRENZE_QUELLE + " 201"])[0] == "quellname"
    assert wa._problem([wa.ABGELEHNT + " belege: ungültiger Eintrag"]) == ("text", wa.SAETZE_PROBLEM["text"])
    assert all(re.fullmatch(r"[a-z0-9_]+", art) for art in wa.SAETZE_PROBLEM)


# --- Stimme nicht bereit: keine Szene nehmen (12.11.2026) ---------------------------------------

def test_keine_szene_solange_die_stimme_nicht_bereit_ist(F, caplog):
    import logging
    z = zeile(5, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(szenen=[z], stand="text_ok")], nehmen={AID_A: z})
    bereit = [False]
    with caplog.at_level(logging.INFO, logger="werkbank_arbeiter"):
        for _ in range(3):
            ein_durchlauf(api, stimme_bereit=lambda: bereit[0], **F)
        assert api.rufe("szene_nehmen") == [] and api.rufe("szene_fehler") == [] and api.rufe("hinweis") == []
        assert sprechen_fake.gerufen == []
        assert sum("nicht bereit" in r.getMessage() for r in caplog.records) == 1      # eine Zeile je Zustandswechsel
        bereit[0] = True
        assert ein_durchlauf(api, stimme_bereit=lambda: bereit[0], **F) == "clip"
    assert len(api.rufe("szene_nehmen")) == 1 and api.rufe("szene_clip")
    assert sum(r.getMessage() == "Stimme bereit" for r in caplog.records) == 1


# --- Erste Gliederung aus dem Konzept (kein Modellaufruf) --------------------------------------

def _konzept(stufen=3, je=3):
    return {"thema": "Konzeptthema", "zielgruppe": "Teams", "minuten": 4, "hook": "Der Hook.", "kernaussage": "Kern.",
            "abschluss": "Ende.", "auftrag": "", "pfad": "x", "name": "x",
            "stufen": [{"name": f"Stufe {s}", "szenen": [{"kurz": f"K{s}.{i}", "bildart": "slide", "notiz": "n"}
                                                       for i in range(je)]} for s in range(1, stufen + 1)]}


def _konzept_werk(konzept, **kw):
    eingabe = {"thema": "Thema", "beschreibung": "Text", "minuten": 4, "von": "rowboat", "konzept": konzept}
    return werk(eingabe=eingabe, **kw)


def test_konzept_auftrag_bekommt_gliederung_ohne_kontext_und_modell(F):
    api = FakeApi([_konzept_werk(_konzept())], naechster={"id": AID_A})
    f, ktx = Fragen(), []
    F["kontext"] = lambda mandant, frage, konzept_pfad=None, stil_mandant=None: ktx.append(1) or KONTEXT
    assert ein_durchlauf(api, fragen=f, **F) == "gliederung"
    assert f.nachrichten == [] and ktx == [] and api.zaehlt("aufruf") == 0
    g = api.rufe("gliederung")[0]
    assert g["quellen"] == []                                           # "konzept" ist kein Dokument (wie "auftrag")
    assert g["gliederung"]["titel"] == "Konzeptthema" and len(wa.video_texte.szenen_liste(g["gliederung"])) == 9
    assert all(s["quellen"] == ["konzept"] for s in wa.video_texte.szenen_liste(g["gliederung"]))


def test_kontext_bekommt_konzept_pfad(F):
    """Gliederung (Modellweg) und Szenentexte geben eingabe.konzept.pfad an den Kontext; ohne Konzept kommt None."""
    pfad = "knowledge/Konzepte/Technologie 1 Chunking erklärt.html"
    gesehen = []

    def kontext(mandant, frage, konzept_pfad=None, stil_mandant=None):
        gesehen.append(konzept_pfad)
        return KONTEXT
    F["kontext"] = kontext
    # Gliederung: Konzept nicht eins zu eins verwertbar (zu wenige Szenen) -> Modellweg mit Kontext
    api = FakeApi([_konzept_werk(dict(_konzept(stufen=1, je=2), pfad=pfad))])
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "gliederung"
    assert gesehen == [pfad]
    # Szenentexte
    gesehen.clear()
    api = FakeApi([_konzept_werk(dict(_konzept(), pfad=pfad), stand="text_ok", gliederung=GLIEDERUNG,
                                 szenen=[zeile(1), zeile(2)])])
    ein_durchlauf(api, fragen=Fragen(), **F)
    assert gesehen == [pfad] and api.zaehlt("szene_text") == 2
    # ohne Konzept, mit Konzept ohne Pfad, mit kaputtem Konzept: None
    for eingabe in ({"thema": "Thema", "beschreibung": "Text", "minuten": 4},
                    {"thema": "Thema", "beschreibung": "Text", "minuten": 4, "konzept": {"name": "x"}},
                    {"thema": "Thema", "beschreibung": "Text", "minuten": 4, "konzept": "kaputt"}):
        gesehen.clear()
        ein_durchlauf(FakeApi([werk(eingabe=eingabe)]), fragen=Fragen(), **F)
        assert gesehen == [None], eingabe


def test_konzept_auftrag_mit_wunsch_nimmt_den_heutigen_weg(F):
    api = FakeApi([_konzept_werk(_konzept(), gliederung_wunsch="Kürzer", gliederung=GLIEDERUNG, gliederung_fassung=1)])
    f = Fragen()
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 1 and api.zaehlt("aufruf") == 1


def test_unbrauchbares_konzept_nimmt_den_heutigen_weg(F):
    api = FakeApi([_konzept_werk(_konzept(stufen=1, je=2))])
    f = Fragen()
    assert ein_durchlauf(api, fragen=f, **F) == "gliederung"
    assert len(f.nachrichten) == 1 and api.zaehlt("aufruf") == 1


def test_konzept_gliederung_kommt_auch_in_der_budgetpause(F):
    uhr, api = Uhr(), FakeApi([werk(), _konzept_werk(_konzept(), auftrag=AID_B)])
    ein_durchlauf(api, fragen=wirft(BudgetErschoepft()), jetzt=uhr, **F)      # Pause beginnt
    assert _gedaechtnis(api)["budget_bis"] > uhr.t
    api.werke = [_konzept_werk(_konzept(), auftrag=AID_B)]
    f = Fragen()
    ein_durchlauf(api, fragen=f, jetzt=uhr, **F)                 # Rueckgabe "budget": die Pause laeuft noch
    assert api.rufe("gliederung")[0]["aid"] == AID_B and f.nachrichten == []


def test_konzept_gliederung_422_wird_aufgegeben_statt_neu_versucht(F):
    api = FakeApi([_konzept_werk(_konzept())])
    def abgelehnt(aid, gliederung, quellen):
        raise ApiFehler(422, "x")
    api.gliederung = abgelehnt
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "fehler"
    assert api.zaehlt("gliederung_aufgegeben") == 1


# --- Fix Runde 1: nur die erste Fassung, Rueckfaelle ---------------------------------------------

def test_rueckgabe_ohne_wunsch_geht_ueber_das_modell_nicht_ueber_das_konzept(F):
    api = FakeApi([_konzept_werk(_konzept(), gliederung=GLIEDERUNG, gliederung_fassung=1, gliederung_wunsch=None)])
    f = Fragen()
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 1 and api.zaehlt("aufruf") == 1
    assert api.rufe("gliederung")[0]["gliederung"]["titel"] == "Titel"          # vom Modell, nicht "Konzeptthema"


def test_konzept_gliederung_bei_text_wartet_baut_nichts(F):
    api = FakeApi([_konzept_werk(_konzept(), stand="text_wartet")])
    f = Fragen()
    ein_durchlauf(api, fragen=f, **F)
    assert api.zaehlt("gliederung") == 0 and f.nachrichten == [] and api.zaehlt("aufruf") == 0


def test_konzept_gliederung_409_ist_still_und_baut_nicht_neu_auf_dem_modell(F):
    api = FakeApi([_konzept_werk(_konzept())])
    def besetzt(aid, gliederung, quellen):
        raise ApiFehler(409, "x")
    api.gliederung = besetzt
    f = Fragen()
    ein_durchlauf(api, fragen=f, **F)
    assert f.nachrichten == [] and api.zaehlt("gliederung_aufgegeben") == 0 and api.zaehlt("hinweis") == 0


def test_konzept_gliederung_anderer_4xx_faellt_aufs_modell_und_versucht_das_konzept_nicht_wieder(F):
    api = FakeApi([_konzept_werk(_konzept())])
    gesehen = []
    echt = api.gliederung
    def abgelehnt(aid, gliederung, quellen):
        gesehen.append(gliederung["titel"])
        if gliederung["titel"] == "Konzeptthema":
            raise ApiFehler(400, "x")
        return echt(aid, gliederung, quellen)
    api.gliederung = abgelehnt
    f = Fragen()
    ein_durchlauf(api, fragen=f, **F)
    assert gesehen == ["Konzeptthema", "Titel"] and len(f.nachrichten) == 1
    ein_durchlauf(api, fragen=f, **F)                      # naechster Tick: kein erneuter Konzeptversuch
    assert "Konzeptthema" not in gesehen[2:]


def test_konzept_gliederung_5xx_wird_weitergereicht_wie_beim_modellweg(F):
    api = FakeApi([_konzept_werk(_konzept())])
    def kaputt(aid, gliederung, quellen):
        raise ApiFehler(500, "x")
    api.gliederung = kaputt
    f = Fragen()
    ein_durchlauf(api, fragen=f, **F)                       # der Schritt meldet "fehler", spaeter neuer Versuch
    assert f.nachrichten == [] and api.zaehlt("gliederung_aufgegeben") == 0


def test_unbrauchbares_konzept_wird_im_log_vermerkt_ohne_inhalt(F, caplog):
    k = _konzept(stufen=1, je=2)
    k["kernaussage"] = "GEHEIMER-INHALT"
    api = FakeApi([_konzept_werk(k)])
    with caplog.at_level("WARNING", logger="werkbank_arbeiter"):
        ein_durchlauf(api, fragen=Fragen(), **F)
    assert "nicht verwertbar" in caplog.text and "GEHEIMER-INHALT" not in caplog.text


def test_auftrag_ohne_konzept_und_eingabe_none_laufen_wie_heute(F):
    api = FakeApi([werk(eingabe=None)])
    f = Fragen()
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 1


# --- Task 4: Konzept als Quelle bei den Szenentexten ----------------------------------------------

def _konzept_text_werk(notiz):
    k = _konzept()
    k["stufen"][0]["szenen"][0]["notiz"] = notiz
    g = wa.video_texte.gliederung_aus_konzept({"konzept": k})
    return _konzept_werk(k, stand="text_ok", gliederung=g, szenen=[zeile(1, kurz="K1.0")])


def test_szenentext_mit_zahl_nur_aus_der_konzeptnotiz_geht_durch_und_traegt_quelle_konzept(F):
    belege = [{"aussage": "Es kamen 777 Teilnehmer.", "quelle": "konzept"}]

    def szene(nr, nachricht):
        assert "Nur hier: 777 Teilnehmer" in nachricht and "Kernaussage: \"Kern.\"" in nachricht
        return szene_dict(nr, sprechtext=SATZ + " Es kamen 777 Teilnehmer.", belege=belege, ohne_sachaussage=False)
    api = FakeApi([_konzept_text_werk("Nur hier: 777 Teilnehmer")])
    ein_durchlauf(api, fragen=Fragen(szene=szene), **F)
    t = api.rufe("szene_text")[0]
    assert t["belege"] == belege and t["quellen"] == ["konzept"]


def test_szenentext_mit_zahl_die_nirgends_steht_faellt_durch(F):
    belege = [{"aussage": "Es kamen 888 Teilnehmer.", "quelle": "konzept"}]

    def szene(nr, nachricht):
        return szene_dict(nr, sprechtext=SATZ + " Es kamen 888 Teilnehmer.", belege=belege, ohne_sachaussage=False)
    api = FakeApi([_konzept_text_werk("Nur hier: 777 Teilnehmer")])
    ein_durchlauf(api, fragen=Fragen(szene=szene), **F)
    assert api.zaehlt("szene_text") == 0


# --- Task 4 Fix-Runde 1: Rueckgabe mit Konzept, Rangfolge, Log, 5xx -------------------------------

def _gliederung_mit_stufe(name, quelle="konzept"):
    szenen = [{"kurz": f"K1.{i}", "bildart": "slide", "quellen": [quelle]} for i in range(9)]
    return json.dumps({"titel": "Titel mit 7 Teilnehmern", "hook": "Hook", "fehlt": [], "stufen": [
        {"name": name, "szenen": szenen[:3]}, {"name": "Schluss", "szenen": szenen[3:]}]})


def _rueckgabe_werk(stufenname, wuensche=()):
    k = _konzept()
    k["stufen"][0]["name"] = stufenname
    k["abschluss"] = "7 Teilnehmer kamen."
    aus_konzept = wa.video_texte.gliederung_aus_konzept({"konzept": k})
    return _konzept_werk(k, gliederung=aus_konzept, gliederung_fassung=1 + len(wuensche),
                         gliederung_wunsch="Titel kürzer", gliederung_wuensche=[{"wunsch": w} for w in wuensche])


def test_rueckgabe_mit_wunsch_stufenname_mit_zahl_und_quelle_konzept_wird_gespeichert(F):
    api = FakeApi([_rueckgabe_werk("In 7 Schritten zum Ziel")])
    f = Fragen(gliederung=_gliederung_mit_stufe("In 7 Schritten zum Ziel"))
    assert ein_durchlauf(api, fragen=f, **F) == "gliederung"
    assert len(f.nachrichten) == 1 and api.zaehlt("aufruf") == 1 and api.zaehlt("hinweis") == 0
    g = api.rufe("gliederung")[0]
    assert g["gliederung"]["stufen"][0]["name"] == "In 7 Schritten zum Ziel" and g["quellen"] == []
    assert "# Rangfolge bei Konflikten" in f.nachrichten[0] and "Titel kürzer" in f.nachrichten[0]


def test_rueckgabe_ohne_konzept_lehnt_die_quelle_konzept_ab(F):
    api = FakeApi([werk(gliederung_wunsch="Kürzer", gliederung=GLIEDERUNG, gliederung_fassung=1)])
    f = Fragen(gliederung=_gliederung_mit_stufe("Einstieg"))
    assert ein_durchlauf(api, fragen=f, **F) == "fehler"
    assert len(f.nachrichten) == 2 and "wurde nicht geholt" in f.nachrichten[1]


def test_spaetere_rueckgabe_gibt_die_zahl_der_frueheren_wuensche_an_den_prompt(F):
    api = FakeApi([_rueckgabe_werk("Einstieg", wuensche=("Lass Szene 3 weg",))])
    f = Fragen(gliederung=_gliederung_mit_stufe("Einstieg"))
    ein_durchlauf(api, fragen=f, **F)
    assert wa.video_texte.RANGFOLGE_SPAETER in f.nachrichten[0]
    api = FakeApi([_rueckgabe_werk("Einstieg")])
    f = Fragen(gliederung=_gliederung_mit_stufe("Einstieg"))
    ein_durchlauf(api, fragen=f, **F)
    assert wa.video_texte.RANGFOLGE_RUECKGABE in f.nachrichten[0] and wa.video_texte.RANGFOLGE_SPAETER not in f.nachrichten[0]


def test_unbrauchbares_konzept_log_nur_einmal_je_auftrag(F, caplog):
    k = _konzept(stufen=1, je=2)
    api = FakeApi([_konzept_werk(k)])
    f = Fragen()
    with caplog.at_level("WARNING", logger="werkbank_arbeiter"):
        for _ in range(3):
            ein_durchlauf(api, fragen=f, **F)
    assert caplog.text.count("nicht verwertbar") == 1


def test_konzept_gliederung_5xx_meldet_fehler_und_versucht_das_konzept_im_naechsten_takt_wieder(F):
    api = FakeApi([_konzept_werk(_konzept())])
    versuche = []

    def kaputt(aid, gliederung, quellen):
        versuche.append(gliederung["titel"])
        raise ApiFehler(500, "x")
    api.gliederung = kaputt
    f = Fragen()
    assert ein_durchlauf(api, fragen=f, **F) == "fehler"
    ein_durchlauf(api, fragen=f, **F)
    assert versuche == ["Konzeptthema", "Konzeptthema"] and f.nachrichten == []


def test_konzept_gliederung_422_zweiter_takt_speichert_nicht_erneut(F):
    api = FakeApi([_konzept_werk(_konzept())])
    n = []

    def abgelehnt(aid, gliederung, quellen):
        n.append(1)
        raise ApiFehler(422, "x")
    api.gliederung = abgelehnt
    ein_durchlauf(api, fragen=Fragen(), **F)
    ein_durchlauf(api, fragen=Fragen(), **F)
    assert len(n) == 1


def test_budgetpause_auftrag_ohne_konzept_bleibt_budget_neben_einem_konzept_auftrag(F):
    uhr = Uhr()
    api = FakeApi([werk(), _konzept_werk(_konzept(), auftrag=AID_B)])
    ein_durchlauf(api, fragen=wirft(BudgetErschoepft()), jetzt=uhr, **F)
    f = Fragen()
    assert ein_durchlauf(api, fragen=f, jetzt=uhr, **F) == "budget"
    assert f.nachrichten == []


# --- Task 4 Fix-Runde 2: eingebaute Wuensche ------------------------------------------------------

@pytest.mark.parametrize("fassung,wuensche,erwartet", [
    (0, 0, 0), (1, 0, 0),
    (1, 1, 0),          # "nochmal" mit W1 ist angehaengt, aber noch nicht gebaut (Fassung 1 aus dem Konzept)
    (2, 1, 1),          # W1 ist in Fassung 2 gebaut
    (2, 2, 1),          # W2 steht schon in der Liste, ist aber noch nicht gebaut
    (3, 2, 2), (3, 0, 0), (2, None, 0),
])
def test_eingebaute_wuensche_nach_gespeicherter_fassung(fassung, wuensche, erwartet):
    liste = None if wuensche is None else [{"wunsch": f"W{i}"} for i in range(wuensche)]
    assert wa._eingebaute_wuensche({"gliederung_fassung": fassung, "gliederung_wuensche": liste}) == erwartet


def test_wunsch_ohne_bisherige_gliederung_bekommt_nicht_das_konzept_als_unveraenderliche_vorlage(F):
    k = _konzept(stufen=1, je=2)                               # unbrauchbar: erste Gliederung ging ueber das Modell
    api = FakeApi([_konzept_werk(k, gliederung_wunsch="Nur 10 Szenen")])
    f = Fragen()
    ein_durchlauf(api, fragen=f, **F)
    assert "bleiben wie dort" not in f.nachrichten[0] and wa.video_texte.RANGFOLGE_WUNSCH_OHNE_BISHER in f.nachrichten[0]


# --- Erklaervideo (Rahmen und Figur je Szene) -------------------------------------------------

def _werk_erklaer(**eingabe):
    return werk(AID_A, "text_ok", gliederung={"titel": "Chunking erklärt", "stufen": [{"name": "Das Problem"}, {"name": "Die Lösung"}]},
                szenen=[zeile(1, stufe="Das Problem"), zeile(2, stufe="Die Lösung"), zeile(3, stufe="Die Lösung")],
                eingabe={"thema": "Chunking", **eingabe})


# Hochkant neben der grossen Figur (Nachbesserung 22.12.2026): die Pruefung im Arbeiter kennt Format und Figur wie
# das Rendern (Format der Zeile, Figur aus erklaer_rahmen mit der Bildart der Antwort) und verlangt dort hoechstens
# 3 Stichpunkte zu je 30 Zeichen. Szene 1 ist die erste: die Figur ist gross.
LANGE_PUNKTE = {"schritte": [{"vorlage": "titel", "ab_satz": 0, "zeile": "Titel", "unterzeile": "Unter"},
                             {"vorlage": "stichpunkte", "ab_satz": 1, "ueberschrift": "Punkte",
                              "punkte": ["Ein Punkt mit deutlich mehr als dreissig Zeichen Text"] * 5}]}


def _hochkant_lauf(F, monkeypatch, nr=1, stil="erklaer", bildart="slide", **zeile_kw):
    monkeypatch.delenv("WERKBANK_ERKLAER", raising=False)
    monkeypatch.delenv("WERKBANK_FIGUR", raising=False)
    w = _werk_erklaer(**({"stil": stil} if stil else {}))
    w["szenen"] = [zeile(n, stufe="Die Lösung", **(zeile_kw if n == nr else {})) for n in (1, 2, 3)]
    api = FakeApi([w])
    # `bildart` ist die Bildart der Antwort (die Zeile bleibt "slide"): sie gilt, wie spaeter beim Rendern
    f = Fragen(szene=lambda n, nachricht: szene_dict(n, bild=LANGE_PUNKTE, bildart=bildart) if n == nr
               else szene_dict(n))
    ein_durchlauf(api, fragen=f, **F)
    return api, f


def test_hochkant_grosse_figur_lange_stichpunkte_im_arbeiter_abgelehnt(F, monkeypatch):
    api, f = _hochkant_lauf(F, monkeypatch, format="hoch")
    assert 1 not in [r["nr"] for r in api.rufe("szene_text")]          # nie am Tor
    nachfrage = f.nachrichten[1].split("# Deine letzte Antwort")[1]
    assert "Szene 1:" in nachfrage and "hoechstens 3 Punkte" in nachfrage and "statt hoechstens 30 Zeichen" in nachfrage


def test_hochkant_bildart_avatar_gross_macht_die_figur_auch_in_der_mitte_gross(F, monkeypatch):
    api, _ = _hochkant_lauf(F, monkeypatch, nr=2, bildart="avatar_gross", format="hoch")     # nur die Antwort
    assert 2 not in [r["nr"] for r in api.rufe("szene_text")]


@pytest.mark.parametrize("fall", ["quer", "hoch_kleine_figur", "hoch_ohne_rahmen"])
def test_lange_stichpunkte_sonst_wie_bisher(F, monkeypatch, fall):
    """Quer, hochkant mit kleiner Figur (mittlere Szene) und hochkant ohne Erklaer-Rahmen gehen die langen
    Stichpunkte durch wie bisher."""
    nr = 2 if fall == "hoch_kleine_figur" else 1
    kw = {} if fall == "quer" else {"format": "hoch"}
    api, _ = _hochkant_lauf(F, monkeypatch, nr=nr, stil=None if fall == "hoch_ohne_rahmen" else "erklaer", **kw)
    assert nr in [r["nr"] for r in api.rufe("szene_text")]


def test_erklaer_rahmen_nur_wenn_eingeschaltet(monkeypatch):
    from spaces.marketing.workers.werkbank_arbeiter import erklaer_rahmen
    monkeypatch.delenv("WERKBANK_ERKLAER", raising=False)
    monkeypatch.delenv("WERKBANK_FIGUR", raising=False)
    assert erklaer_rahmen(_werk_erklaer(), zeile(2, stufe="Die Lösung")) is None
    r = erklaer_rahmen(_werk_erklaer(stil="erklaer", firma="Pexon Consulting GmbH"), zeile(2, stufe="Die Lösung"))
    assert r == {"firma": "Pexon Consulting GmbH", "titel": "Chunking erklärt", "stufe": "Die Lösung", "stufe_nr": 2,
                 "stufen": 2, "figur": "tux", "figur_name": "Tux", "figur_gross": False}
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    monkeypatch.setenv("WERKBANK_FIGUR", "Druide")
    r = erklaer_rahmen(_werk_erklaer(), zeile(1, stufe="Das Problem"))
    assert r["firma"] == "VibeMind" and r["figur"] == "druide" and r["figur_gross"] is True and r["stufe_nr"] == 1
    assert erklaer_rahmen(_werk_erklaer(), zeile(3, stufe="Unbekannt"))["stufe_nr"] is None


def test_rahmen_firma_ist_name_der_marke(monkeypatch):
    """Welle 1c: die Kopfzeile nennt den Namen der Marke (mandant_name aus /arbeit), nicht den Kurznamen."""
    from spaces.marketing.workers.werkbank_arbeiter import erklaer_rahmen
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    monkeypatch.delenv("WERKBANK_ERKLAER_MARKEN", raising=False)
    w = {**_werk_erklaer(), "mandant": "markeb", "mandant_name": "Marke B GmbH"}
    assert erklaer_rahmen(w, zeile(1, stufe="Das Problem"))["firma"] == "Marke B GmbH"
    lang = "Marke B Beratung und Entwicklung fuer kleine und mittlere Unternehmen im Sueden"
    w = {**_werk_erklaer(), "mandant": "markeb", "mandant_name": lang}
    assert erklaer_rahmen(w, zeile(1, stufe="Das Problem"))["firma"] == "Marke B Beratung und Entwicklung fuer kleine und mittlere"


def test_rahmen_firma_ohne_name(monkeypatch):
    """Ohne mandant_name (alter Server), leer oder nur Leerraum: der Kurzname wie bisher."""
    from spaces.marketing.workers.werkbank_arbeiter import erklaer_rahmen
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    monkeypatch.delenv("WERKBANK_ERKLAER_MARKEN", raising=False)
    for extra in ({}, {"mandant_name": ""}, {"mandant_name": "   "}, {"mandant_name": None}):
        w = {**_werk_erklaer(), "mandant": "markeb", **extra}
        assert erklaer_rahmen(w, zeile(1, stufe="Das Problem"))["firma"] == "markeb", extra


def test_rahmen_eingabe_firma_geht_vor(monkeypatch):
    """eingabe.firma gewinnt weiter vor dem Namen der Marke; der Behelf WERKBANK_ERKLAER_MARKEN vor beiden."""
    from spaces.marketing.workers.werkbank_arbeiter import erklaer_rahmen
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    monkeypatch.delenv("WERKBANK_ERKLAER_MARKEN", raising=False)
    w = {**_werk_erklaer(firma="Acme Probe AG"), "mandant": "markeb", "mandant_name": "Marke B GmbH"}
    assert erklaer_rahmen(w, zeile(1, stufe="Das Problem"))["firma"] == "Acme Probe AG"
    monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN", "Reihe *=probe|Probe Beratung GmbH||markeb")
    w = {**_werk_reihe("Reihe 1"), "mandant": "markeb", "mandant_name": "Marke B GmbH"}
    assert erklaer_rahmen(w, zeile(1, stufe="Das Problem"))["firma"] == "Probe Beratung GmbH"


def test_figur_gross_bei_avatar_gross(monkeypatch):
    from spaces.marketing.workers.werkbank_arbeiter import erklaer_rahmen
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    w = _werk_erklaer()
    assert erklaer_rahmen(w, zeile(2, stufe="Die Lösung", bildart="avatar_gross"))["figur_gross"] is True
    assert erklaer_rahmen(w, zeile(2, stufe="Die Lösung", bildart="slide"))["figur_gross"] is False
    assert erklaer_rahmen(w, zeile(1, stufe="Das Problem", bildart="slide"))["figur_gross"] is True
    assert erklaer_rahmen(w, zeile(3, stufe="Die Lösung", bildart="slide"))["figur_gross"] is True


def test_an_wortgrenze_kuerzt_nie_mitten_im_wort():
    from spaces.marketing.workers.werkbank_arbeiter import an_wortgrenze
    kurz = "Was ist Chunking"
    assert an_wortgrenze(kurz) == kurz                                     # kuerzer: unveraendert
    genau = "A" * 20 + " " + "B" * 20 + " " + "C" * 18                      # genau 60
    assert len(genau) == 60 and an_wortgrenze(genau) == genau
    # die Grenze faellt mitten in "Abschnitte" (Zeichen 56-65): es endet am Wort davor
    mitte = "Warum gute Texte fuer die Suche in kleine und sinnvolle Abschnitte zerlegt werden"
    assert len(mitte) > 60 and mitte[59] not in " "
    assert an_wortgrenze(mitte) == "Warum gute Texte fuer die Suche in kleine und sinnvolle"
    # ohne Satzzeichen oder Bindestrich am Ende
    assert an_wortgrenze("Erst ein kurzer Teil, dann der lange Rest - Zusammenfassungen folgen") \
        == "Erst ein kurzer Teil, dann der lange Rest"
    assert an_wortgrenze("Ein Teil mit Komma am Ende vor der Grenze genau hier, Fortsetzung") \
        == "Ein Teil mit Komma am Ende vor der Grenze genau hier"
    # Wortende genau an der Grenze: das ganze Wort bleibt
    an_der_grenze = "D" * 30 + " " + "E" * 29 + " weiter"
    assert an_wortgrenze(an_der_grenze) == "D" * 30 + " " + "E" * 29
    lang = "Donaudampfschifffahrtsgesellschaftskapitaensmuetzenabzeichenhalter"
    assert len(lang) > 60 and an_wortgrenze(lang) == lang[:60]              # ein einzelnes langes Wort: hart
    assert an_wortgrenze(lang + " und mehr") == lang[:60]
    assert an_wortgrenze("") == "" and an_wortgrenze("x" * 61, 10) == "x" * 10


def test_erklaer_rahmen_kuerzt_titel_und_firma_an_der_wortgrenze(monkeypatch):
    from spaces.marketing.workers.werkbank_arbeiter import erklaer_rahmen
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    monkeypatch.delenv("WERKBANK_ERKLAER_MARKEN", raising=False)
    titel = "Warum gute Texte fuer die Suche in kleine und sinnvolle Abschnitte zerlegt werden"
    firma = "Beispiel Beratung und Entwicklung fuer kleine und mittlere Unternehmen im Sueden"
    w = _werk_erklaer(firma=firma)
    w["gliederung"]["titel"] = titel
    r = erklaer_rahmen(w, zeile(1, stufe="Das Problem"))
    assert r["titel"] == "Warum gute Texte fuer die Suche in kleine und sinnvolle"
    assert r["firma"] == "Beispiel Beratung und Entwicklung fuer kleine und mittlere"
    monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN", f"Reihe *=probe|{firma}||vibemind")
    w = _werk_reihe("Reihe 1")
    assert erklaer_rahmen(w, zeile(1, stufe="Das Problem"))["firma"] == r["firma"]


def test_erklaer_rahmen_kuerzt_die_stufe_an_der_wortgrenze(monkeypatch):
    """Brief 5b: auch "stufe" endet nie mitten im Wort; die Nummer der Stufe zaehlt weiter mit dem ganzen Namen."""
    from spaces.marketing.workers.werkbank_arbeiter import erklaer_rahmen
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    monkeypatch.delenv("WERKBANK_ERKLAER_MARKEN", raising=False)
    lang = "Warum gute Texte fuer die Suche in kleine und sinnvolle Abschnitte zerlegt werden"
    w = _werk_erklaer()
    w["gliederung"]["stufen"] = [{"name": "Das Problem"}, {"name": lang}]
    r = erklaer_rahmen(w, zeile(2, stufe=lang))
    assert r["stufe"] == "Warum gute Texte fuer die Suche in kleine und sinnvolle" and r["stufe_nr"] == 2
    assert erklaer_rahmen(w, zeile(1, stufe="Das Problem"))["stufe"] == "Das Problem"


def test_erklaer_rahmen_geht_an_den_render(F, monkeypatch):
    monkeypatch.delenv("WERKBANK_ERKLAER", raising=False)
    gesehen = []

    def rendern(szene, gesprochen, marke, ordner, ziel):
        gesehen.append(szene.get("erklaer"))
        return rendern_fake(szene, gesprochen, marke, ordner, ziel)
    w = _werk_erklaer(stil="erklaer")
    z = zeile(1, stand="wird_erzeugt", stufe="Das Problem", sprechtext=SATZ, bild=BILD)
    w["szenen"] = [z]
    api = FakeApi([w], nehmen={AID_A: z})
    assert ein_durchlauf(api, fragen=Fragen(), **{**F, "rendern": rendern}) == "clip"
    assert gesehen and gesehen[0]["titel"] == "Chunking erklärt" and gesehen[0]["figur"] == "tux"


def _werk_reihe(name):
    w = _werk_erklaer()
    w["eingabe"]["konzept"] = {"name": name}
    return w


def test_erklaer_marke_nach_dem_namen_des_konzepts(monkeypatch):
    from spaces.marketing.workers.werkbank_arbeiter import erklaer_marke, erklaer_rahmen
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    monkeypatch.delenv("WERKBANK_ERKLAER_MARKEN", raising=False)
    assert erklaer_marke(_werk_reihe("Technologie 1 Chunking erklärt")) is None
    monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN",
                       " technologie *=Probe|Probe Beratung GmbH||vibemind ; Roast *=Probe|||vibemind ;=Leer;kaputt")
    assert erklaer_marke(_werk_reihe("Technologie 1 Chunking erklärt")) == ("Probe", "Probe Beratung GmbH", "")
    assert erklaer_marke(_werk_reihe("ROAST 1 la_fungus_search")) == ("Probe", "Probe", "")
    monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN",
                       r"Technologie *=Probe|Probe GmbH| C:\logos\probe weiss.png |vibemind;Roast *=Probe||D:\r.png|vibemind")
    assert erklaer_marke(_werk_reihe("Technologie 9 x")) == ("Probe", "Probe GmbH", r"C:\logos\probe weiss.png")
    assert erklaer_marke(_werk_reihe("Roast 1")) == ("Probe", "Probe", r"D:\r.png")
    monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN",
                       " technologie *=Probe|Probe Beratung GmbH||vibemind ; Roast *=Probe|||vibemind ;=Leer;kaputt")
    assert erklaer_marke(_werk_reihe("Newsletter-Agent")) is None
    assert erklaer_marke(_werk_erklaer()) is None and erklaer_marke({}) is None       # Auftrag ohne Konzept
    assert erklaer_rahmen(_werk_reihe("Technologie 2 Was sind Embeddings"), zeile(1, stufe="Das Problem"))["firma"] == "Probe Beratung GmbH"
    assert erklaer_rahmen(_werk_reihe("Newsletter-Agent"), zeile(1, stufe="Das Problem"))["firma"] == "VibeMind"


def test_erklaer_marke_bestimmt_die_marke_im_render(F, monkeypatch):
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN", "Technologie *=Probe|Probe Beratung GmbH||vibemind")
    gefragt = []

    def marke(m):
        gefragt.append(m)
        return {}
    for name in ("Technologie 1 Chunking erklärt", "Newsletter-Agent"):
        w = _werk_reihe(name)
        z = zeile(1, stand="wird_erzeugt", stufe="Das Problem", sprechtext=SATZ, bild=BILD)
        w["szenen"] = [z]
        assert ein_durchlauf(FakeApi([w], nehmen={AID_A: z}), fragen=Fragen(), **{**F, "marke": marke}) == "clip"
    assert gefragt == ["Probe", w["mandant"]]


def test_ohne_rahmen_bleibt_die_marke_des_mandanten(F, monkeypatch):
    monkeypatch.delenv("WERKBANK_ERKLAER", raising=False)
    monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN", "Technologie *=Probe|||vibemind")
    gefragt = []
    w = _werk_reihe("Technologie 1 Chunking erklärt")
    z = zeile(1, stand="wird_erzeugt", stufe="Das Problem", sprechtext=SATZ, bild=BILD)
    w["szenen"] = [z]
    assert ein_durchlauf(FakeApi([w], nehmen={AID_A: z}), fragen=Fragen(),
                         **{**F, "marke": lambda m: gefragt.append(m) or {}}) == "clip"
    assert gefragt == [w["mandant"]]


def test_eigenes_logo_geht_vor_dem_logo_des_markenordners(F, monkeypatch, tmp_path):
    logo = tmp_path / "probe weiss.png"
    logo.write_bytes(b"x")
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    gesehen = []

    def rendern(szene, gesprochen, marke, ordner, ziel):
        gesehen.append(marke)
        return rendern_fake(szene, gesprochen, marke, ordner, ziel)
    for wert in (f"Technologie *=Probe|Probe Beratung GmbH|{logo}|vibemind",
                 f"Technologie *=Probe|Probe Beratung GmbH|{tmp_path / 'fehlt.png'}|vibemind"):
        monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN", wert)
        w = _werk_reihe("Technologie 1 Chunking erklärt")
        z = zeile(1, stand="wird_erzeugt", stufe="Das Problem", sprechtext=SATZ, bild=BILD)
        w["szenen"] = [z]
        assert ein_durchlauf(FakeApi([w], nehmen={AID_A: z}), fragen=Fragen(),
                             **{**F, "rendern": rendern, "marke": lambda m: {"akzent": "#3ddbca", "logo": "ordner-logo.png"}}) == "clip"
    assert gesehen[0] == {"akzent": "#3ddbca", "logo": str(logo)}
    assert gesehen[1] == {"akzent": "#3ddbca", "logo": "ordner-logo.png"}        # Datei fehlt: Logo des Ordners bleibt
# --- Higgsfield-Uebergaenge (Migration 102) ---------------------------------------------------

def test_offener_higgsfield_uebergang_haelt_das_video_auf(F):
    gerufen = []
    hook = lambda api, w: gerufen.append(w["auftrag"]) or "video"    # noqa: E731
    api = FakeApi([werk(AID_A, "text_ok", alle_fertig=True, hf_blockiert=True)])
    assert ein_durchlauf(api, fertigstellen=hook, **F) == "wartet" and gerufen == []
    api.werke = [werk(AID_A, "text_ok", alle_fertig=True, hf_blockiert=False)]
    assert ein_durchlauf(api, fertigstellen=hook, **F) == "video" and gerufen == [AID_A]


def test_neuer_uebergang_hebt_das_parken_eines_gescheiterten_videos_auf(F):
    gerufen = []

    def hook(api, w):
        gerufen.append(1)
        return "fehler"
    szenen = [_fertige_szene(1), _fertige_szene(2)]
    api = FakeApi([werk(AID_A, "text_ok", alle_fertig=True, szenen=szenen)])
    ein_durchlauf(api, fertigstellen=hook, **F)
    ein_durchlauf(api, fertigstellen=hook, **F)
    assert len(gerufen) == 1
    api.werke = [werk(AID_A, "text_ok", alle_fertig=True, szenen=szenen,
                      hf_uebergaenge=[{"nach_nr": 2, "datei": "wb-0123abcd-h02-f1.mp4", "dauer_s": 2.0}])]
    ein_durchlauf(api, fertigstellen=hook, **F)
    assert len(gerufen) == 2


def _zwei_stufen():
    return [zeile(n, stufe="Einstieg" if n <= 3 else "Schluss") for n in range(1, 7)]


def test_ohne_einstellung_bleibt_der_uebergang_wie_geschrieben(F, monkeypatch):
    monkeypatch.delenv("WERKBANK_HF_UEBERGAENGE", raising=False)
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=_zwei_stufen())])
    ein_durchlauf(api, fragen=Fragen(), **F)
    texte = api.rufe("szene_text")
    assert len(texte) == 6 and {t["uebergang"] for t in texte} == {"schnitt"}


def test_higgsfield_wird_blende_auch_mit_alter_einstellung(F, monkeypatch):
    monkeypatch.setenv("WERKBANK_HF_UEBERGAENGE", "stufen")         # alte Einstellung: wird nicht mehr beachtet
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=_zwei_stufen())])
    ein_durchlauf(api, fragen=Fragen(), **F)
    texte = api.rufe("szene_text")
    assert len(texte) == 6 and {t["uebergang"] for t in texte} == {"schnitt"}
    assert not hasattr(wa, "hf_stellen")
    # eine Szene, die mit higgsfield ans Tor kaeme, geht als blende hinaus
    c = wa._Lauf(api, fragen=None, kontext=None, sprechen=None, rendern=None, fertigstellen=None, warte=None,
                 marke=None, ordner=None, brief=None, jetzt=lambda: 0.0, heute=None)
    assert wa._abgeben(c, AID_A, zeile(4, stufe="Schluss"), szene_dict(4, uebergang="higgsfield")) is True
    assert api.rufe("szene_text")[-1]["uebergang"] == "blende"


# --- Selbstlauf und Deckel je Fassung (Migration 112) ------------------------------------------

def _namen(api):
    return [n for n, _ in api.log]


def test_nach_gliederung_entscheidet_er_selbst(F):
    api = FakeApi([werk()])
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "gliederung"
    namen = _namen(api)
    assert namen[namen.index("gliederung") + 1] == "selbst" and api.rufe("selbst")[-1]["aid"] == AID_A


def test_nach_gliederung_aus_dem_konzept_entscheidet_er_selbst(F):
    api = FakeApi([_konzept_werk(_konzept())])
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "gliederung"
    namen = _namen(api)
    assert namen[namen.index("gliederung") + 1] == "selbst"


def test_nach_szenentext_und_clip_entscheidet_er_selbst(F):
    z = zeile(9, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(1), zeile(2), z])], nehmen={AID_A: z})
    ein_durchlauf(api, fragen=Fragen(), **F)
    namen = _namen(api)
    for art in ("szene_text", "szene_clip"):
        stellen = [i for i, n in enumerate(namen) if n == art]
        assert stellen and all(namen[i + 1] == "selbst" for i in stellen), art
    assert len([n for n in namen if n == "szene_text"]) == 2


def test_nach_nur_bild_entscheidet_er_selbst(F):
    z = zeile(2, rueckgabe_von="clip", wunsch="Anderes Bild", sprechtext=SATZ)
    api = FakeApi([werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[z])])
    ein_durchlauf(api, fragen=Fragen(szene=lambda nr, n: szene_dict(nr, aendert_text=False)), **F)
    namen = _namen(api)
    assert namen[namen.index("szene_bild") + 1] == "selbst"


def test_takt_beginnt_mit_nachholen(F):
    api = FakeApi([werk(AID_A), werk(AID_B, "text_ok", gliederung=GLIEDERUNG, szenen=[zeile(1, AID_B)])])
    api.selbst_n = {AID_B: 2}
    f = Fragen()

    def fragen(system, nachricht):
        api._("fragen")
        return f(system, nachricht)
    ein_durchlauf(api, fragen=fragen, **F)
    vorne = [(n, a.get("aid")) for n, a in api.log[:_namen(api).index("fragen")]]
    assert ("selbst", AID_A) in vorne and ("selbst", AID_B) in vorne
    nach_nachholen = vorne[max(vorne.index(("selbst", AID_A)), vorne.index(("selbst", AID_B))) + 1:]
    assert ("arbeit", None) in nach_nachholen                       # > 0 entschieden: arbeit() neu gelesen
    api2 = FakeApi([werk(AID_A)])
    ein_durchlauf(api2, fragen=Fragen(), **F)
    assert api2.zaehlt("arbeit") == 1 and api2.rufe("selbst")[0] == {"aid": AID_A}   # nichts entschieden: einmal


@pytest.mark.parametrize("fehler, geloggt", [(ApiFehler(404, "weg"), False), (ApiFehler(409, "stand"), False),
                                             (ApiFehler(500, "kaputt"), True), (OSError("netz"), True)])
def test_selbst_fehler_bricht_den_takt_nicht_ab(F, caplog, fehler, geloggt):
    z = zeile(9, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(AID_A), werk(AID_B, "text_ok", gliederung=GLIEDERUNG, szenen=[zeile(1, AID_B), z])],
                  nehmen={AID_B: z})
    api.selbst_fehler = fehler
    caplog.set_level("WARNING", logger="werkbank_arbeiter")
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "clip"
    assert api.zaehlt("gliederung") == 1 and api.zaehlt("szene_text") == 1 and api.zaehlt("szene_clip") == 1
    assert api.zaehlt("arbeit") == 1 and api.zaehlt("selbst") >= 5
    assert any("selbst" in r.getMessage().lower() for r in caplog.records) is geloggt


def test_aufruf_grenze():
    assert wa.aufruf_grenze(15) == 23 and wa.aufruf_grenze(8) == 13 and wa.aufruf_grenze(10) == 15
    assert wa.SATZ_DECKEL == ("Für diese Fassung sind alle Modell-Aufrufe verbraucht. Weiter geht es mit „Verbessern“ "
                              "oder „Ganz neu ab Gliederung“.")
    assert issubclass(wa.GrenzeErreicht, Exception)


def test_deckel_haelt_texte_an_rendert_weiter(F):
    z = zeile(9, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    szenen = [zeile(n) for n in range(1, 9)] + [z]                  # 9 Szenen: Grenze 3 + 2 + 9 = 14
    w = werk(stand="text_ok", gliederung=GLIEDERUNG, gliederung_fassung=1, szenen=szenen, aufrufe=21, aufrufe_basis=7,
             alle_fertig=True)
    api = FakeApi([w], nehmen={AID_A: z})
    f, gerufen, ktx = Fragen(), [], []
    F["kontext"] = lambda mandant, frage, konzept_pfad=None, stil_mandant=None: ktx.append(1) or KONTEXT
    hook = lambda api, w: gerufen.append(w["auftrag"]) or "video"    # noqa: E731
    assert ein_durchlauf(api, fragen=f, fertigstellen=hook, **F) == "video"
    ein_durchlauf(api, fragen=f, fertigstellen=hook, **F)
    assert f.nachrichten == [] and api.zaehlt("aufruf") == 0 and api.zaehlt("szene_text") == 0
    assert ktx == []                                                  # am Deckel wird nicht einmal Kontext geholt
    h = api.rufe("hinweis")
    assert [x["key"] for x in h] == ["deckel_f1_b7"] and h[0]["satz"] == wa.SATZ_DECKEL
    assert re.fullmatch(r"[a-z0-9_]{1,60}", h[0]["key"])
    assert api.zaehlt("szene_clip") == 2 and gerufen == [AID_A, AID_A]   # Rendern und Zusammenfuegen laufen weiter


def test_deckel_zaehlt_auch_den_laufenden_takt(F):
    w = werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(n) for n in range(1, 16)], aufrufe=22)
    api, f = FakeApi([w]), Fragen()                                  # 15 Szenen: Grenze 23, zwei Bloecke noetig
    assert ein_durchlauf(api, fragen=f, **F) == "deckel"
    assert len(f.nachrichten) == 1 and api.zaehlt("aufruf") == 1 and api.zaehlt("szene_text") == 10
    assert [x["key"] for x in api.rufe("hinweis")] == ["deckel_f0_b0"]


def _gleiche_folge_bei_szene_2(nr, nachricht):
    """Erste Runde: Szene 2 hat dieselbe Folge wie Szene 1 (bestanden, aber Muster) - sie wird Ersatz."""
    return szene_dict(nr, bild=BILD) if nr == 2 and "Deine letzte Antwort" not in nachricht else szene_dict(nr)


def test_deckel_in_der_nachfrage_gibt_die_ersatz_antworten_ab(F):
    w = werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(1), zeile(2)], aufrufe=6)   # Grenze 7
    api, f = FakeApi([w]), Fragen(szene=_gleiche_folge_bei_szene_2)
    assert ein_durchlauf(api, fragen=f, **F) == "deckel"
    assert len(f.nachrichten) == 1 and api.zaehlt("aufruf") == 1                    # keine Nachfrage mehr
    assert [(r["nr"], r["bild"]) for r in api.rufe("szene_text")] == [(1, BILD), (2, BILD)]   # Ersatz von Szene 2
    namen = _namen(api)
    assert all(namen[i + 1] == "selbst" for i, n in enumerate(namen) if n == "szene_text")
    assert [x["key"] for x in api.rufe("hinweis")] == ["deckel_f0_b0"] and not api.rufe("szene_aufgegeben")


def test_deckel_im_zweiten_block_gibt_die_ersatz_antworten_des_ersten_ab(F):
    w = werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(n) for n in range(1, 13)], aufrufe=19)   # Grenze 20
    api, f = FakeApi([w]), Fragen(szene=_gleiche_folge_bei_szene_2)
    assert ein_durchlauf(api, fragen=f, **F) == "deckel"
    assert len(f.nachrichten) == 1 and api.zaehlt("aufruf") == 1
    assert sorted(r["nr"] for r in api.rufe("szene_text")) == list(range(1, 11))     # Block 1 samt Ersatz von Szene 2
    assert [r["bild"] for r in api.rufe("szene_text") if r["nr"] == 2] == [BILD]


def test_deckel_vor_der_gliederung_rechnet_mit_szenen_max(F):
    api, f = FakeApi([werk(aufrufe=22)]), Fragen(gliederung="kein json")   # Grenze 23: nur ein Versuch frei
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 1 and api.zaehlt("gliederung_aufgegeben") == 0
    assert [x["key"] for x in api.rufe("hinweis")] == ["deckel_f0_b0"]


def test_nach_verbessern_wieder_frei(F):
    w = werk(stand="text_ok", gliederung=GLIEDERUNG, gliederung_fassung=1, szenen=[zeile(n) for n in range(1, 9)],
             aufrufe=30, aufrufe_basis=30)
    api, f = FakeApi([w]), Fragen()
    assert ein_durchlauf(api, fragen=f, **F) == "texte"
    assert len(f.nachrichten) == 1 and api.zaehlt("szene_text") == 8 and api.zaehlt("hinweis") == 0


def test_erste_gliederung_eins_zu_eins_nur_fassung_null(F):
    api, f = FakeApi([_konzept_werk(_konzept())]), Fragen()
    ein_durchlauf(api, fragen=f, **F)
    assert f.nachrichten == [] and api.zaehlt("gliederung") == 1
    api, f = FakeApi([_konzept_werk(_konzept(), gliederung_fassung=1)]), Fragen()
    ein_durchlauf(api, fragen=f, **F)
    assert len(f.nachrichten) == 1 and api.zaehlt("gliederung") == 1


def test_ganz_neu_schreibt_gliederung_mit_modell(F, monkeypatch):
    aus_konzept, echt = [], wa.video_texte.gliederung_aus_konzept
    monkeypatch.setattr(wa.video_texte, "gliederung_aus_konzept", lambda e: aus_konzept.append(1) or echt(e))
    w = _konzept_werk(_konzept(), gliederung_fassung=1, gliederung_wunsch="Ganz anders, mit einem Beispiel",
                      gliederung=GLIEDERUNG)
    api, f = FakeApi([w]), Fragen()
    assert ein_durchlauf(api, fragen=f, **F) == "gliederung"
    assert aus_konzept == [] and len(f.nachrichten) == 1
    assert "Ganz anders, mit einem Beispiel" in f.nachrichten[0] and "Bisherige Gliederung" in f.nachrichten[0]


def test_zweiter_takt_nach_dem_fertigstellen_baut_nicht_neu(F):
    gerufen = []

    def hook(api, w):
        gerufen.append(w["auftrag"])
        w["video_fassung"] = 1           # wie der Server (112): der Auftrag bleibt auf werkbank, alle Szenen fertig
        return "video"
    api = FakeApi([werk(AID_A, "text_ok", alle_fertig=True, szenen=[_fertige_szene(1), _fertige_szene(2)])])
    assert ein_durchlauf(api, fertigstellen=hook, **F) == "video"
    assert ein_durchlauf(api, fertigstellen=hook, **F) == "wartet"
    assert gerufen == [AID_A] and api.zaehlt("szene_clip") == 0 and api.zaehlt("szene_text") == 0


# --- Vorlage bildschirm (08.12.2026): die genannte Bilddatei muss es in einem freigegebenen Ordner geben ----------

def test_bewerten_meldet_bild_das_es_nicht_gibt(tmp_path, monkeypatch):
    (tmp_path / "bilder").mkdir()
    (tmp_path / "bilder" / "start.png").write_bytes(b"\x89PNG")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"app={tmp_path / 'bilder'}")
    def mit(datei):
        bild = {"schritte": [BILD["schritte"][0], {"vorlage": "bildschirm", "ab_satz": 1, "datei": datei,
                                                    "unterschrift": "Die Startseite"}]}
        return wa._bewerten({}, szene_dict(1, bild=bild), "Auftrag", KONTEXT)
    assert mit("app/start.png") == []
    assert "Das Bild nennt eine Bilddatei, die es nicht gibt: app/erfunden.png" in mit("app/erfunden.png")

# --- Stilprofil: Ton und Hooks in der Schreibvorgabe (15.12.) ------------------------------------------------------

def test_brief_mit_stil_haengt_abschnitt_an(monkeypatch):
    gesehen = []
    monkeypatch.setattr(wa.stil_werkbank, "schreibvorgabe", lambda m: gesehen.append(m) or "## Ton der Firma\nx")
    c = SimpleNamespace(brief=lambda: "BRIEF")
    assert wa._brief_mit_stil(c, {"mandant": "probe-marke"}) == "BRIEF\n\n## Ton der Firma\nx"
    assert gesehen == ["probe-marke"]


def test_brief_mit_stil_ohne_profil_unveraendert(monkeypatch):
    monkeypatch.setattr(wa.stil_werkbank, "schreibvorgabe", lambda m: "")
    assert wa._brief_mit_stil(SimpleNamespace(brief=lambda: "BRIEF"), {}) == "BRIEF"

def test_erklaer_marke_bekommt_grund_aus_dem_stilprofil_des_werks(F, monkeypatch):
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN", "Technologie *=Probe-Ordner|Probe GmbH||vibemind")
    gefragt, gesehen = [], []
    monkeypatch.setattr(wa.stil_werkbank, "grund_art", lambda m: gefragt.append(m) or "hell")

    def rendern(szene, gesprochen, marke, ordner, ziel):
        gesehen.append(marke)
        return rendern_fake(szene, gesprochen, marke, ordner, ziel)
    w = _werk_reihe("Technologie 1 Chunking erklärt")
    z = zeile(1, stand="wird_erzeugt", stufe="Das Problem", sprechtext=SATZ, bild=BILD)
    w["szenen"] = [z]
    assert ein_durchlauf(FakeApi([w], nehmen={AID_A: z}), fragen=Fragen(),
                         **{**F, "rendern": rendern, "marke": lambda m: {"akzent": "#3ddbca"}}) == "clip"
    assert gesehen[0] == {"akzent": "#3ddbca", "grund_art": "hell"}
    assert gefragt == [w["mandant"]]

# --- Stilprofil der Erklaer-Marke statt des Werk-Mandanten (15.12. Nachtrag) --------------------------------------

from spaces.marketing.claw import stil_werkbank as _stil_werkbank, stilprofil as _stilprofil, video_kontext as _vk  # noqa: E402

_PROBE_TON = "Ruhig und genau, kurze Sätze."
_PROBE_TEIL = {"folien": {"grund_art": "hell"}, "ton": {"beschreibung": _PROBE_TON, "saetze": []}, "hooks": [],
               "fakten": [{"aussage": "Die Firma hat 40 Leute.", "zitat": "40 Mitarbeitende"}]}


def _profil_schreiben(wurzel, mandant: str, teil: dict):
    (wurzel / mandant).mkdir(parents=True)
    (wurzel / mandant / _stilprofil.DATEI).write_text(json.dumps({"fassung": 1, "teile": {"unt-a.pdf": teil}}),
                                                      encoding="utf-8")


def _stil_ablage(tmp_path, monkeypatch, mit_probe: bool, mandanten: str = "vibemind+fakten"):
    wurzel = tmp_path / "stil-ablage"
    if mit_probe:
        _profil_schreiben(wurzel, "probe", _PROBE_TEIL)
    else:
        wurzel.mkdir(parents=True)
    monkeypatch.setenv(_stilprofil.ENV, str(wurzel))
    monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN", f"Technologie *=Probe|Probe GmbH||{mandanten}")
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")       # Erklaer-Rahmen an: nur dann gilt die Erklaer-Marke als Stil
    return wurzel


def _probe_werk(**kw):
    eingabe = {"thema": "Thema", "beschreibung": "Text", "minuten": 4, "konzept": {"name": "Technologie 1 Chunking"}}
    return werk(**{"mandant": "vibemind", "eingabe": eingabe, **kw})


def test_stil_mandant_nimmt_die_erklaer_marke_nur_mit_profil(tmp_path, monkeypatch):
    _stil_ablage(tmp_path, monkeypatch, mit_probe=False)
    w = _probe_werk()
    assert wa.stil_mandant(w) == "vibemind"                         # kein Profil unter "probe": Mandant des Werks
    _stil_ablage(tmp_path / "zwei", monkeypatch, mit_probe=True)
    assert wa.stil_mandant(w) == "probe"
    assert wa.stil_mandant({**w, "eingabe": {"konzept": {"name": "Anderes"}}}) == "vibemind"   # keine Erklaer-Marke
    monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN", "Technologie *=Pro be|Probe GmbH||vibemind")   # kein gueltiger Mandant
    assert wa.stil_mandant(w) == "vibemind"
    assert wa.stil_mandant({}) == "" and wa.stil_mandant({"eingabe": "kaputt", "mandant": "m"}) == "m"


class _FragenMitSystem(Fragen):
    def __init__(self):
        super().__init__()
        self.systeme = []

    def __call__(self, system, nachricht):
        self.systeme.append(system)
        return super().__call__(system, nachricht)


def _kontext_echt(gesehen):
    def kontext(mandant, frage, konzept_pfad=None, stil_mandant=None):
        gesehen.append((mandant, stil_mandant))
        return _vk.holen(mandant, frage, quellen=lambda: {"ok": False}, dokumente=lambda *a: {},
                         konzept_pfad=konzept_pfad, stil_mandant=stil_mandant)
    return kontext


@pytest.mark.parametrize("mit_probe", [True, False])
def test_gliederung_schreibt_im_ton_und_mit_fakten_der_erklaer_marke(F, tmp_path, monkeypatch, mit_probe):
    _stil_ablage(tmp_path, monkeypatch, mit_probe)
    gesehen = []
    f = _FragenMitSystem()
    api = FakeApi([_probe_werk()])
    assert ein_durchlauf(api, fragen=f, **{**F, "kontext": _kontext_echt(gesehen)}) == "gliederung"
    assert gesehen == [("vibemind", "probe" if mit_probe else "vibemind")]
    im_prompt = "\n".join(f.systeme + f.nachrichten)
    assert (_PROBE_TON in im_prompt) is mit_probe
    assert (_stil_werkbank.FAKTEN_NAME in im_prompt) is mit_probe


def test_szenentexte_geben_den_stil_mandanten_an_den_kontext(F, tmp_path, monkeypatch):
    _stil_ablage(tmp_path, monkeypatch, mit_probe=True)
    gesehen = []
    f = _FragenMitSystem()
    api = FakeApi([_probe_werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(1), zeile(2)])])
    ein_durchlauf(api, fragen=f, **{**F, "kontext": _kontext_echt(gesehen)})
    assert gesehen == [("vibemind", "probe")] and api.zaehlt("szene_text") == 2
    assert any(_PROBE_TON in s for s in f.systeme)


@pytest.mark.parametrize("mit_probe,erklaer,grund", [(True, "1", True), (True, "", False), (False, "1", False)])
def test_folien_grund_aus_dem_profil_der_erklaer_marke(F, tmp_path, monkeypatch, mit_probe, erklaer, grund):
    """Ohne Erklaer-Rahmen gilt die Erklaer-Marke weder fuer das Aussehen noch fuer den Grund (Brief 3)."""
    _stil_ablage(tmp_path, monkeypatch, mit_probe)
    monkeypatch.setenv("WERKBANK_ERKLAER", erklaer)
    gesehen = []

    def rendern(szene, gesprochen, marke, ordner, ziel):
        gesehen.append(marke)
        return rendern_fake(szene, gesprochen, marke, ordner, ziel)
    z = zeile(1, stand="wird_erzeugt", stufe="Das Problem", sprechtext=SATZ, bild=BILD)
    w = _werk_reihe("Technologie 1 Chunking erklärt")
    w.update(mandant="vibemind", szenen=[z])
    assert ein_durchlauf(FakeApi([w], nehmen={AID_A: z}), fragen=Fragen(),
                         **{**F, "rendern": rendern, "marke": lambda m: {"akzent": "#3ddbca"}}) == "clip"
    assert gesehen[0] == ({"akzent": "#3ddbca", "grund_art": "hell"} if grund else {"akzent": "#3ddbca"})


def test_folien_grund_aus_dem_profil_des_mandanten_ohne_erklaer_marke(F, tmp_path, monkeypatch):
    """Ohne Erklaer-Marke (kein Muster passt) gilt der Grund aus dem Profil des Werk-Mandanten, wenn die Marke
    selbst keinen mitbringt."""
    _stil_ablage(tmp_path, monkeypatch, mit_probe=True)
    monkeypatch.delenv("WERKBANK_ERKLAER_MARKEN", raising=False)
    monkeypatch.delenv("WERKBANK_ERKLAER", raising=False)
    gesehen = []

    def rendern(szene, gesprochen, marke, ordner, ziel):
        gesehen.append(marke)
        return rendern_fake(szene, gesprochen, marke, ordner, ziel)
    z = zeile(1, stand="wird_erzeugt", stufe="Das Problem", sprechtext=SATZ, bild=BILD)
    w = werk(AID_A, "text_ok", mandant="probe", szenen=[z])
    assert wa.erklaer_marke(w) is None
    assert ein_durchlauf(FakeApi([w], nehmen={AID_A: z}), fragen=Fragen(),
                         **{**F, "rendern": rendern, "marke": lambda m: {"akzent": "#3ddbca"}}) == "clip"
    assert gesehen[0] == {"akzent": "#3ddbca", "grund_art": "hell"}
    # eine Marke mit eigenem Grund behaelt ihn
    gesehen.clear()
    z2 = zeile(1, stand="wird_erzeugt", stufe="Das Problem", sprechtext=SATZ, bild=BILD)
    w2 = werk(AID_A, "text_ok", mandant="probe", szenen=[z2])
    ein_durchlauf(FakeApi([w2], nehmen={AID_A: z2}), fragen=Fragen(),
                  **{**F, "rendern": rendern, "marke": lambda m: {"akzent": "#3ddbca", "grund_art": "dunkel"}})
    assert gesehen[0] == {"akzent": "#3ddbca", "grund_art": "dunkel"}

# --- Mandantengrenze der Erklaer-Marke (Brief 3, 15.12.) ------------------------------------------------------------

@pytest.mark.parametrize("wert", ["Technologie *=Probe|Probe GmbH", "Technologie *=Probe|Probe GmbH|",
                                  "Technologie *=Probe|Probe GmbH|| , ;"])
def test_eintrag_ohne_mandantenliste_gilt_fuer_niemanden(tmp_path, monkeypatch, caplog, wert):
    import logging
    _stil_ablage(tmp_path, monkeypatch, mit_probe=True)
    monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN", wert)
    monkeypatch.setattr(wa, "_OHNE_LISTE_GEMELDET", set())
    w = _probe_werk()
    with caplog.at_level(logging.WARNING, logger="werkbank_arbeiter"):
        assert wa.erklaer_marke(w) is None                       # auch das Aussehen nicht
        assert wa.erklaer_marke(w) is None
        assert wa.stil_mandant(w) == "vibemind"
        assert wa.fakten_mandant(w) == "vibemind"
    assert wa.erklaer_rahmen(w, zeile(1, stufe="Das Problem"))["firma"] == "vibemind"
    zeilen = [r.getMessage() for r in caplog.records if r.name == "werkbank_arbeiter"]
    assert len(zeilen) == 1 and "1" in zeilen[0]                  # eine Zeile, nur der Index des Eintrags
    assert not any(n in zeilen[0].casefold() for n in ("probe", "vibemind", "technologie", "chunking"))


def test_eintrag_mit_liste_ohne_den_mandanten_gilt_nicht(tmp_path, monkeypatch):
    _stil_ablage(tmp_path, monkeypatch, mit_probe=True, mandanten="firma-a, firma-b+fakten")
    w = _probe_werk()
    assert wa.erklaer_marke(w) is None
    assert wa.stil_mandant(w) == "vibemind" and wa.fakten_mandant(w) == "vibemind"
    assert wa.erklaer_marke(_probe_werk(mandant="firma-a")) == ("Probe", "Probe GmbH", "")


@pytest.mark.parametrize("mandanten", ["vibemind", " firma-a , VibeMind ", "VIBEMIND+fakten", " vibemind +fakten,firma-a"])
def test_eintrag_mit_dem_mandanten_in_der_liste_gilt(tmp_path, monkeypatch, mandanten):
    _stil_ablage(tmp_path, monkeypatch, mit_probe=True, mandanten=mandanten)
    w = _probe_werk(mandant=" VibeMind ")
    assert wa.erklaer_marke(w) == ("Probe", "Probe GmbH", "")
    assert wa.stil_mandant(w) == "probe"


def test_leere_felder_vor_der_liste_und_spaeterer_eintrag(monkeypatch):
    monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN", "Technologie *=Probe|||firma-a;Technologie *=Zweite|||vibemind")
    assert wa.erklaer_marke(_probe_werk()) == ("Zweite", "Zweite", "")       # erster Eintrag fuer diesen Mandanten
    assert wa.erklaer_marke(_probe_werk(mandant="firma-a")) == ("Probe", "Probe", "")
    assert wa.erklaer_marke(_probe_werk(mandant="")) is None


@pytest.mark.parametrize("fakten", [True, False])
def test_fakten_der_erklaer_firma_nur_mit_plus_fakten(F, tmp_path, monkeypatch, fakten):
    wurzel = _stil_ablage(tmp_path, monkeypatch, mit_probe=True, mandanten="vibemind+fakten" if fakten else "vibemind")
    eigener_fakt = "Das Werk hat eigene Zahlen."
    _profil_schreiben(wurzel, "vibemind", {"fakten": [{"aussage": eigener_fakt, "zitat": "eigene Zahlen"}]})
    w = _probe_werk()
    assert wa.fakten_mandant(w) == ("probe" if fakten else "vibemind")
    gesehen = []
    f = _FragenMitSystem()
    assert ein_durchlauf(FakeApi([w]), fragen=f, **{**F, "kontext": _kontext_echt(gesehen)}) == "gliederung"
    assert gesehen == [("vibemind", "probe" if fakten else "vibemind")]
    im_prompt = "\n".join(f.systeme + f.nachrichten)
    assert _PROBE_TON in im_prompt                                     # Ton weiter aus der Erklaer-Marke
    assert ("Die Firma hat 40 Leute." in im_prompt) is fakten
    assert (eigener_fakt in im_prompt) is not fakten


def test_szenentexte_ohne_plus_fakten_nehmen_die_fakten_des_werks(F, tmp_path, monkeypatch):
    _stil_ablage(tmp_path, monkeypatch, mit_probe=True, mandanten="vibemind")
    gesehen = []
    f = _FragenMitSystem()
    api = FakeApi([_probe_werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(1), zeile(2)])])
    ein_durchlauf(api, fragen=f, **{**F, "kontext": _kontext_echt(gesehen)})
    assert gesehen == [("vibemind", "vibemind")] and api.zaehlt("szene_text") == 2
    assert any(_PROBE_TON in s for s in f.systeme)


def test_ohne_erklaer_rahmen_gilt_der_stil_des_werks(tmp_path, monkeypatch):
    _stil_ablage(tmp_path, monkeypatch, mit_probe=True)
    monkeypatch.setenv("WERKBANK_ERKLAER", "")
    w = _probe_werk()
    assert wa.erklaer_an(w) is False
    assert wa.stil_mandant(w) == "vibemind" and wa.fakten_mandant(w) == "vibemind"
    monkeypatch.delenv("WERKBANK_ERKLAER")
    assert wa.stil_mandant(w) == "vibemind"
    w["eingabe"]["stil"] = "erklaer"                                   # je Auftrag eingeschaltet
    assert wa.erklaer_an(w) is True
    assert wa.stil_mandant(w) == "probe" and wa.fakten_mandant(w) == "probe"
    assert wa.erklaer_an({}) is False and wa.erklaer_an({"eingabe": "kaputt"}) is False


def test_fremder_mandant_bekommt_weder_aussehen_noch_fakten_der_erklaer_firma(F, tmp_path, monkeypatch):
    """Liste nennt nur vibemind (mit +fakten): ein Werk von firma-a mit passendem Konzeptnamen bekommt weder das
    Aussehen noch Ton oder Fakten der Erklaer-Firma; c.kontext sieht nur firma-a."""
    wurzel = _stil_ablage(tmp_path, monkeypatch, mit_probe=True, mandanten="vibemind+fakten")
    _profil_schreiben(wurzel, "firma-a", {"fakten": [{"aussage": "Fakt von firma-a.", "zitat": "firma-a"}]})
    w = _probe_werk(mandant="firma-a")
    assert wa.erklaer_marke(w) is None
    assert wa.stil_mandant(w) == "firma-a" and wa.fakten_mandant(w) == "firma-a"
    gesehen = []
    f = _FragenMitSystem()
    # Ausgang egal (firma-a hat kein Marke.md, die Testantwort verweist darauf): es zaehlt, was c.kontext bekommt
    ein_durchlauf(FakeApi([w]), fragen=f, **{**F, "kontext": _kontext_echt(gesehen)})
    assert gesehen == [("firma-a", "firma-a")] and f.systeme
    assert wa.erklaer_marke(w) is None
    im_prompt = "\n".join(f.systeme + f.nachrichten)
    assert "Die Firma hat 40 Leute." not in im_prompt and _PROBE_TON not in im_prompt
    assert "Fakt von firma-a." in im_prompt
    # Aussehen im Render: die Marke von firma-a, nicht der Ordner der Erklaer-Firma
    gefragt = []
    z = zeile(1, stand="wird_erzeugt", stufe="Das Problem", sprechtext=SATZ, bild=BILD)
    w2 = _probe_werk(mandant="firma-a", stand="text_ok", szenen=[z])
    assert ein_durchlauf(FakeApi([w2], nehmen={AID_A: z}), fragen=Fragen(),
                         **{**F, "marke": lambda m: gefragt.append(m) or {}}) == "clip"
    assert gefragt == ["firma-a"]


# --- Tagesgrenze fuer ElevenLabs (Brief 5, 15.12.) ----------------------------------------------------

SATZ_TAG = "Tagesgrenze für ElevenLabs erreicht (40 Szenen heute). Die Szene wartet bis morgen."


def _tag_zeilen(ordner: Path) -> list[dict]:
    return [json.loads(r) for d in sorted(ordner.glob("*.jsonl"))
            for r in d.read_text(encoding="utf-8").splitlines() if r.strip()]


def _zaehler(ordner: Path, tag=None):
    from datetime import date
    from spaces.marketing.workers.video_stimme import Tageszaehler
    return Tageszaehler(ordner=ordner, heute=(lambda: tag) if tag else date.today)


def _voll(z, n=40, weg="direkt"):
    for nr in range(n):
        z.buchen("sprechen", "feedbeef", nr, weg, "begonnen")


@pytest.fixture
def direkt(monkeypatch):
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    monkeypatch.delenv("WERKBANK_ELEVENLABS_TAG", raising=False)
    monkeypatch.delenv("WERKBANK_KONTO_STIMMEN_ARTEN", raising=False)     # Vorgabe: nur fertige Stimmen des Kontos


def _szene_werk():
    # wie am Server: arbeit() zeigt die Szene vor dem Nehmen in text_ok, szene_nehmen gibt sie in wird_erzeugt
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    vorher = {**z, "stand": "text_ok"}
    return z, FakeApi([werk(szenen=[vorher], stand="text_ok")], nehmen={AID_A: z})


SATZ_ZAEHLER = "Der Zähler für ElevenLabs ist gerade nicht nutzbar. Die Szene wartet."


def _werk_ohne_wartende_szene(aid=AID_A):
    """Keine Szene, die szene_nehmen jetzt vergeben wuerde (wie video_szene_nehmen): Clip wartet, fertig, Fehler,
    in Arbeit mit laufender Leihe, noch ohne Text."""
    szenen = [zeile(1, aid, stand="clip_wartet"), zeile(2, aid, stand="fertig"),
              zeile(3, aid, stand="text_ok", fehler="Die Szene ließ sich nicht sprechen (StimmeFehler)."),
              zeile(4, aid, stand="wird_erzeugt", vergeben_bis="2999-01-01T00:00:00+00:00"),
              zeile(5, aid, stand="text_wartet")]
    return werk(aid, "text_ok", szenen=szenen, gliederung=GLIEDERUNG)


def test_an_der_grenze_ohne_wartende_szene_kein_hinweis(F, tmp_path, direkt):
    """Brief 5b: Hinweis und Ergebnis "tagesgrenze" nur, wenn das Werk eine Szene hat, die jetzt gesprochen wuerde."""
    api = FakeApi([_werk_ohne_wartende_szene()])
    zaehler = _zaehler(tmp_path / "el")
    _voll(zaehler)
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **F) == "wartet"
    assert not api.rufe("hinweis") and not api.rufe("szene_nehmen") and not sprechen_fake.gerufen


def test_an_der_grenze_hinweis_nur_am_werk_mit_wartender_szene(F, tmp_path, direkt):
    _, api = _szene_werk()
    api.werke.append(_werk_ohne_wartende_szene(AID_B))       # zuletzt: sein Ergebnis waere das des Durchlaufs
    zaehler = _zaehler(tmp_path / "el")
    _voll(zaehler)
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **F) == "tagesgrenze"
    assert [h["aid"] for h in api.rufe("hinweis")] == [AID_A]


def test_an_der_grenze_zaehlt_eine_abgelaufene_leihe_als_wartend(F, tmp_path, direkt):
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD, vergeben_bis="2000-01-01T00:00:00.123456+01:00")
    api = FakeApi([werk(szenen=[z], stand="text_ok")], nehmen={AID_A: z})
    zaehler = _zaehler(tmp_path / "el")
    _voll(zaehler)
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **F) == "tagesgrenze"
    assert [h["satz"] for h in api.rufe("hinweis")] == [SATZ_TAG] and not api.rufe("szene_nehmen")


def _kaputter_zaehler(tmp_path, kaputt):
    from datetime import date
    ordner = tmp_path / "el"
    if kaputt == "nicht_lesbar":
        (ordner / f"{date.today():%Y-%m-%d}.jsonl").mkdir(parents=True)
    else:
        ordner.write_text("kein Ordner", encoding="utf-8")
    return _zaehler(ordner)


@pytest.mark.parametrize("kaputt", ["nicht_lesbar", "nicht_schreibbar"])
def test_zaehler_kaputt_hinweis_bei_wartender_szene(F, tmp_path, direkt, kaputt):
    """Brief 5b: kaputter Zaehler und eine wartende Szene: ein eigener Hinweis am Werk, einmal je Werk und Tag,
    ohne Pfad und ohne Fehlertext."""
    from datetime import date
    _, api = _szene_werk()
    zaehler = _kaputter_zaehler(tmp_path, kaputt)
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **F) == "wartet"
    assert not api.rufe("szene_nehmen") and not sprechen_fake.gerufen and not api.rufe("szene_fehler")
    h = api.rufe("hinweis")
    assert len(h) == 1 and h[0]["aid"] == AID_A and h[0]["satz"] == SATZ_ZAEHLER
    assert h[0]["key"] == f"elevenlabs_zaehler_{date.today():%Y_%m_%d}"
    assert re.fullmatch(r"[a-z0-9_]{1,60}", h[0]["key"])
    for teil in (str(tmp_path), "el", "jsonl", "Error", "Fehler", "\\", "/"):
        assert teil not in h[0]["satz"], teil
    ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **F)               # derselbe Tag: nur einmal melden
    assert len(api.rufe("hinweis")) == 1


@pytest.mark.parametrize("kaputt", ["nicht_lesbar", "nicht_schreibbar"])
def test_zaehler_kaputt_ohne_wartende_szene_kein_hinweis(F, tmp_path, direkt, kaputt):
    api = FakeApi([_werk_ohne_wartende_szene()])
    ein_durchlauf(api, fragen=Fragen(), tageszaehler=_kaputter_zaehler(tmp_path, kaputt), **F)
    assert not api.rufe("hinweis") and not api.rufe("szene_nehmen") and not sprechen_fake.gerufen


def test_zaehler_kaputt_hinweis_gilt_je_tag(F, tmp_path, direkt):
    """Der Hinweis zum Zaehler kommt einmal je Werk und Tag: am naechsten Tag mit neuem Schluessel wieder."""
    from datetime import date
    _, api = _szene_werk()
    ordner = tmp_path / "el"
    ordner.write_text("kein Ordner", encoding="utf-8")
    tage = iter([date(2026, 12, 15), date(2026, 12, 15), date(2026, 12, 16)])
    for _ in range(3):
        tag = next(tage)
        ein_durchlauf(api, fragen=Fragen(), tageszaehler=_zaehler(ordner, tag), heute=lambda t=tag: t, **F)
    assert [h["key"] for h in api.rufe("hinweis")] == ["elevenlabs_zaehler_2026_12_15", "elevenlabs_zaehler_2026_12_16"]


def test_unter_der_grenze_wird_gesprochen_und_gezaehlt(F, tmp_path, direkt):
    z, api = _szene_werk()
    zaehler = _zaehler(tmp_path / "el")
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **F) == "clip"
    assert sprechen_fake.gerufen == [(SATZ, "anna")]
    zeilen = _tag_zeilen(tmp_path / "el")
    assert [(r["art"], r["auftrag"], r["szene"], r["weg"], r["ergebnis"]) for r in zeilen] == [
        ("sprechen", "0123abcd", 3, "direkt", "begonnen"), ("ergebnis", "0123abcd", 3, "direkt", "ok")]
    roh = "".join(d.read_text(encoding="utf-8") for d in (tmp_path / "el").glob("*.jsonl"))
    assert "Satz" not in roh and "anna" not in roh and AID_A not in roh          # kein Text, keine Stimme
    assert zaehler.stand()[0] == 1


def test_an_der_grenze_wartet_die_szene_mit_hinweis(F, tmp_path, direkt):
    z, api = _szene_werk()
    zaehler = _zaehler(tmp_path / "el")
    _voll(zaehler)
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **F) == "tagesgrenze"
    assert not api.rufe("szene_nehmen") and not sprechen_fake.gerufen
    assert not api.rufe("szene_fehler") and not api.rufe("szene_clip")
    h = api.rufe("hinweis")
    assert len(h) == 1 and h[0]["satz"] == SATZ_TAG and re.fullmatch(r"[a-z0-9_]{1,60}", h[0]["key"])
    assert h[0]["key"].startswith("elevenlabs_tag_") and h[0]["key"].endswith("_g40")
    ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **F)              # derselbe Tag: nur einmal melden
    assert len(api.rufe("hinweis")) == 1 and not api.rufe("szene_nehmen")
    assert zaehler.stand()[0] == 40


def test_grenze_aus_der_einstellung_und_ungueltig_vierzig(F, tmp_path, direkt, monkeypatch):
    z, api = _szene_werk()
    zaehler = _zaehler(tmp_path / "el")
    _voll(zaehler, 2)
    monkeypatch.setenv("WERKBANK_ELEVENLABS_TAG", "2")
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **F) == "tagesgrenze"
    assert "(2 Szenen heute)" in api.rufe("hinweis")[0]["satz"]
    monkeypatch.setenv("WERKBANK_ELEVENLABS_TAG", "viele")
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **F) == "clip"   # ungueltig: 40 gilt


def test_neuer_tag_gibt_die_szene_frei(F, tmp_path, direkt):
    from datetime import date
    gestern = _zaehler(tmp_path / "el", date(2026, 12, 14))
    _voll(gestern)
    z, api = _szene_werk()
    heute = _zaehler(tmp_path / "el", date(2026, 12, 15))
    assert heute.stand() == (0, False)
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=heute, **F) == "clip"
    assert heute.stand()[0] == 1 and gestern.stand()[0] == 40


@pytest.mark.parametrize("kaputt", ["nicht_lesbar", "nicht_schreibbar"])
def test_zaehler_kaputt_kein_sprechen(F, tmp_path, direkt, kaputt, caplog):
    from datetime import date
    ordner = tmp_path / "el"
    if kaputt == "nicht_lesbar":
        (ordner / f"{date.today():%Y-%m-%d}.jsonl").mkdir(parents=True)
    else:
        ordner.write_text("kein Ordner", encoding="utf-8")
    z, api = _szene_werk()
    caplog.set_level("WARNING")
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=_zaehler(ordner), **F) == "wartet"
    assert not api.rufe("szene_nehmen") and not sprechen_fake.gerufen and not api.rufe("szene_fehler")
    warnungen = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert any("Zaehler" in w for w in warnungen) and not any(str(tmp_path) in w for w in warnungen)


def test_buchen_scheitert_nach_dem_nehmen_kein_sprechen(F, tmp_path, direkt):
    z, api = _szene_werk()
    zaehler = _zaehler(tmp_path / "el")

    def kaputt(*a, **k):
        from spaces.marketing.workers.video_stimme import ZaehlerFehler
        raise ZaehlerFehler("x")
    zaehler.buchen = kaputt
    ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **F)
    assert api.rufe("szene_nehmen") and not sprechen_fake.gerufen and not api.rufe("szene_fehler")
    assert [h["satz"] for h in api.rufe("hinweis")] == [SATZ_ZAEHLER]      # die genommene Szene wartet (5b)


def test_direkt_sprechen_scheitert_wird_als_fehler_gebucht(F, tmp_path, direkt):
    from spaces.marketing.workers.video_stimme import StimmeFehler
    z, api = _szene_werk()
    zaehler = _zaehler(tmp_path / "el")

    def scheitert(text, stimme, ordner, **_):
        raise StimmeFehler("ElevenLabs hat die Szene nicht gesprochen.", elevenlabs=True)
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **{**F, "sprechen": scheitert}) == "fehler"
    assert [(r["art"], r["ergebnis"]) for r in _tag_zeilen(tmp_path / "el")] == [("sprechen", "begonnen"),
                                                                                ("ergebnis", "fehler")]
    assert zaehler.stand()[0] == 1


def _lokal_sprechen(text, stimme, ordner, **_):
    ordner.mkdir(parents=True, exist_ok=True)
    wav = ordner / "stimme.wav"
    wav.write_bytes(b"RIFF")
    sprechen_fake.gerufen.append((text, stimme))
    return SimpleNamespace(saetze=[1], engine="chatterbox", rueckfall=False, wav=wav, dauer_s=3.0)


def test_lokale_stimme_zaehlt_nicht_und_wird_nicht_begrenzt(F, tmp_path, monkeypatch):
    monkeypatch.delenv("WERKBANK_STIMME", raising=False)         # ueber den Sprech-Dienst
    zaehler = _zaehler(tmp_path / "el")
    _voll(zaehler, 45)                                            # heute schon voll (ueber den Direktweg)
    for _ in range(2):
        sprechen_fake.gerufen.clear()
        z, api = _szene_werk()
        assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **{**F, "sprechen": _lokal_sprechen}) == "clip"
        assert sprechen_fake.gerufen and not api.rufe("hinweis")
    assert zaehler.stand() == (45, False)                         # nichts dazugezaehlt


def test_dienst_mit_elevenlabs_wird_gezaehlt_und_begrenzt(F, tmp_path, monkeypatch):
    monkeypatch.delenv("WERKBANK_STIMME", raising=False)
    monkeypatch.setenv("WERKBANK_ELEVENLABS_TAG", "1")
    zaehler = _zaehler(tmp_path / "el")
    z, api = _szene_werk()
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **F) == "clip"    # sprechen_fake: elevenlabs
    assert [(r["art"], r["weg"], r["ergebnis"]) for r in _tag_zeilen(tmp_path / "el")] == [("sprechen", "dienst", "ok")]
    sprechen_fake.gerufen.clear()
    z, api = _szene_werk()
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **F) == "tagesgrenze"
    assert not api.rufe("szene_nehmen") and not sprechen_fake.gerufen
    assert api.rufe("hinweis")[0]["satz"] == SATZ_TAG.replace("40", "1")


def test_dienst_ausfall_von_elevenlabs_wird_gezaehlt(F, tmp_path, monkeypatch):
    from spaces.marketing.workers.video_stimme import StimmeFehler
    monkeypatch.delenv("WERKBANK_STIMME", raising=False)
    zaehler = _zaehler(tmp_path / "el")

    def scheitert(text, stimme, ordner, **_):
        raise StimmeFehler("ElevenLabs hat die Szene nicht gesprochen.", elevenlabs=True)
    z, api = _szene_werk()
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, **{**F, "sprechen": scheitert}) == "fehler"
    zeilen = [(r["art"], r["weg"], r["ergebnis"]) for r in _tag_zeilen(tmp_path / "el")]
    assert zeilen == [("sprechen", "dienst", "fehler")]
    assert len(api.rufe("szene_fehler")) == 1                  # Fehler der Szene, "Nochmal versuchen" holt sie neu


def test_ohne_zaehler_und_mit_eingespritztem_sprechen_kein_zaehlen(F, tmp_path, direkt, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "lad"))
    z, api = _szene_werk()
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "clip"
    assert not (tmp_path / "lad").exists()


# --- Aussprache je Firma (Brief 6): die Liste kommt ueber /arbeit je Werk und gilt nur fuer dessen Mandanten ---------

def _sprechen_mit_aussprache(gerufen: list):
    def sprechen(text, stimme, ordner, aussprache=None, **_):
        gerufen.append((text, aussprache))
        return sprechen_fake(text, stimme, ordner)
    return sprechen


def test_aussprache_der_firma_wirkt_nur_bei_ihren_videos(F, monkeypatch):
    """Pflichttest der Koordination: Firma A traegt ein, das wirkt bei A und nie bei Firma B."""
    text_a, text_b = SATZ + " Abc fuer A.", SATZ + " Abc fuer B."
    za = zeile(1, AID_A, stand="wird_erzeugt", sprechtext=text_a, bild=BILD)
    zb = zeile(1, AID_B, stand="wird_erzeugt", sprechtext=text_b, bild=BILD)
    api = FakeApi([werk(AID_A, stand="text_ok", szenen=[za], mandant="firma-a", aussprache={"Abc": "a-be-ze"}),
                   werk(AID_B, stand="text_ok", szenen=[zb], mandant="firma-b", aussprache={})],
                  nehmen={AID_A: za, AID_B: zb})
    monkeypatch.delenv("WERKBANK_STIMME", raising=False)
    gerufen = []
    for _ in range(2):
        ein_durchlauf(api, fragen=Fragen(), **{**F, "sprechen": _sprechen_mit_aussprache(gerufen)})
    assert dict(gerufen) == {text_a: {"Abc": "a-be-ze"}, text_b: {}}


def test_aussprache_nur_fuer_den_mandanten_des_werks(F, monkeypatch):
    """Es gilt der Mandant des Werks, nicht die Erklaer-Marke; ein ungueltiger Mandant bekommt keine Liste, ungueltige
    Eintraege fallen weg."""
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN", "*=andere-marke|Andere||firma-a")
    assert wa.firmen_aussprache(werk(mandant="firma-a", aussprache={"Abc": "x", "": "y", "Zu": "z\n"})) == {"Abc": "x"}
    for mandant in ("../x", "a/b", "Firma-A", "", None):
        assert wa.firmen_aussprache(werk(mandant=mandant, aussprache={"Abc": "x"})) == {}, mandant
    for unsinn in (None, [], "Abc=x", 5):
        assert wa.firmen_aussprache(werk(mandant="firma-a", aussprache=unsinn)) == {}


def test_aussprache_zaehlung_bleibt_unberuehrt(F, tmp_path, monkeypatch):
    """Die Aussprache haengt sich an c.sprechen an: die Tagesgrenze zaehlt wie bisher (direkt: begonnen + ok)."""
    from spaces.marketing.workers.video_stimme import Tageszaehler
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    monkeypatch.delenv("WERKBANK_ELEVENLABS_TAG", raising=False)
    zaehler = Tageszaehler(ordner=tmp_path / "el")
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    api = FakeApi([werk(szenen=[{**z, "stand": "text_ok"}], stand="text_ok", mandant="firma-a",
                        aussprache={"Abc": "x"})], nehmen={AID_A: z})
    gerufen = []
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler,
                         **{**F, "sprechen": _sprechen_mit_aussprache(gerufen)}) == "clip"
    assert gerufen == [(SATZ, {"Abc": "x"})]
    assert [(r["art"], r["ergebnis"]) for r in _tag_zeilen(tmp_path / "el")] == [("sprechen", "begonnen"),
                                                                                  ("ergebnis", "ok")]


# --- Stimmwahl je Auftrag und je Szene (Brief 9, Migration 116) ------------------------------------------------------
# Die Stimme: Szene stimme_wahl, sonst Werk stimme_wahl, sonst Markenstimme (werk["stimme"]), sonst "standard". Ist ein
# GEWAEHLTER Name am Sprech-Rechner nicht eingetragen, wartet die Szene vor dem Nehmen: nichts gesprochen, nichts
# gezaehlt, ein Hinweis je Werk und Tag. Gemeldet wird die Stimme, die wirklich sprach.

from spaces.marketing.workers.video_stimme import Stimmen  # noqa: E402

SATZ_STIMME = "Die Stimme \u201a{name}\u2018 ist am Sprech-Rechner nicht eingetragen. Die Szene wartet."


class StimmenApi(FakeApi):
    """Wie FakeApi, dazu die Meldung der bekannten Stimmnamen (neue API)."""

    def stimmen(self, namen):
        self._("stimmen", namen=list(namen))
        return {"ok": True, "namen": len(namen)}


def _wahl_api(szene_wahl=None, werk_wahl="fehlt", nehmen_wahl="wie_vorher", api_klasse=StimmenApi, stimme="anna"):
    """Ein Werk mit Szene 3 in text_ok (arbeit) bzw. wird_erzeugt (szene_nehmen). werk_wahl "fehlt": kein Feld (alte
    API); szene_wahl None: kein Feld an der Szene (alte Datenbank)."""
    extra = {} if szene_wahl is None else {"stimme_wahl": szene_wahl}
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD, **extra)
    vorher = {**z, "stand": "text_ok"}
    if nehmen_wahl != "wie_vorher":
        z["stimme_wahl"] = nehmen_wahl
    w = werk(szenen=[vorher], stand="text_ok", stimme=stimme,
             **({} if werk_wahl == "fehlt" else {"stimme_wahl": werk_wahl}))
    return z, api_klasse([w], nehmen={AID_A: z})


def _st(*namen, ersatz=True):
    return lambda: Stimmen(frozenset(namen), ersatz)


@pytest.mark.parametrize("szene_wahl, werk_wahl, erwartet", [
    ("eigene-c", "eigene-b", "eigene-c"),        # Szene vor Werk
    (None, "eigene-b", "eigene-b"),              # Werk vor Marke
    (None, None, "anna"),                        # Marke (Werkwahl NULL)
    (None, "fehlt", "anna"),                     # Marke (altes Feld fehlt)
])
def test_reihenfolge_szene_werk_marke(F, szene_wahl, werk_wahl, erwartet):
    _, api = _wahl_api(szene_wahl, werk_wahl)
    assert ein_durchlauf(api, fragen=Fragen(), stimmen=_st("anna", "eigene-b", "eigene-c", "standard"), **F) == "clip"
    assert sprechen_fake.gerufen == [(SATZ, erwartet)]
    assert [x["stimme"] for x in api.rufe("szene_clip")] == [erwartet]      # gemeldet = gesprochen
    assert not api.rufe("hinweis")


def test_ohne_marke_standard(F):
    _, api = _wahl_api(stimme=None)
    assert ein_durchlauf(api, fragen=Fragen(), stimmen=_st("standard"), **F) == "clip"
    assert sprechen_fake.gerufen == [(SATZ, "standard")] and api.rufe("szene_clip")[0]["stimme"] == "standard"


def test_stimme_bestimmen_regel():
    from spaces.marketing.workers.werkbank_arbeiter import stimme_bestimmen
    bekannt = Stimmen(frozenset({"anna", "eigene-b", "standard"}), True)
    assert stimme_bestimmen({"stimme": "anna"}, {}, bekannt) == ("anna", False)
    assert stimme_bestimmen({"stimme": "anna", "stimme_wahl": "eigene-b"}, {"stimme_wahl": None}, bekannt) == (
        "eigene-b", False)
    assert stimme_bestimmen({"stimme": "anna"}, {"stimme_wahl": "eigene-x"}, bekannt) == ("eigene-x", True)
    assert stimme_bestimmen({"stimme": "anna", "stimme_wahl": "eigene-x"}, {}, bekannt) == ("eigene-x", True)
    assert stimme_bestimmen({"stimme": "anna"}, {"stimme_wahl": "Gross"}, bekannt)[1] is True        # nie sprechen
    assert stimme_bestimmen({"stimme": "anna"}, {"stimme_wahl": ""}, bekannt) == ("anna", False)     # leer = keine
    # Ausnahme (direkt): nichts gewaehlt, Markenstimme nicht eingetragen -> ehrlich "standard"
    assert stimme_bestimmen({"stimme": "alt"}, {}, bekannt) == ("standard", False)
    # Dienst-Weg: Markenstimme wie bisher (der Dienst lehnt eine fehlende Stimmprobe laut ab)
    dienst = Stimmen(frozenset({"standard"}), False)
    assert stimme_bestimmen({"stimme": "alt"}, {}, dienst) == ("alt", False)
    # nicht feststellbar: Gewaehltes wartet, Markenstimme wie bisher
    weiss_nicht = Stimmen(None, False)
    assert stimme_bestimmen({"stimme": "anna"}, {"stimme_wahl": "eigene-b"}, weiss_nicht) == ("eigene-b", True)
    assert stimme_bestimmen({"stimme": "anna"}, {}, weiss_nicht) == ("anna", False)
    assert stimme_bestimmen({}, {}, weiss_nicht) == ("standard", False)


@pytest.mark.parametrize("szene_wahl, werk_wahl", [("eigene-x", "eigene-b"), (None, "eigene-x")])
def test_unbekannte_gewaehlte_stimme_wartet_ohne_sprechen_und_zaehlen(F, tmp_path, direkt, szene_wahl, werk_wahl):
    from datetime import date
    _, api = _wahl_api(szene_wahl, werk_wahl)
    zaehler = _zaehler(tmp_path / "el")
    st = _st("anna", "eigene-b", "standard")
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, stimmen=st, **F) == "stimme_fehlt"
    assert not sprechen_fake.gerufen and not api.rufe("szene_nehmen") and not api.rufe("szene_clip")
    assert not api.rufe("szene_fehler") and zaehler.stand()[0] == 0 and not (tmp_path / "el").exists()
    h = api.rufe("hinweis")
    assert len(h) == 1 and h[0]["aid"] == AID_A and h[0]["satz"] == SATZ_STIMME.format(name="eigene-x")
    assert h[0]["key"] == f"stimme_{date.today():%Y_%m_%d}_eigene_x"
    assert re.fullmatch(r"[a-z0-9_]{1,60}", h[0]["key"])
    ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, stimmen=st, **F)       # derselbe Tag: einmal
    assert len(api.rufe("hinweis")) == 1 and not sprechen_fake.gerufen


def test_unbekannte_stimme_hinweis_je_tag(F):
    from datetime import date
    _, api = _wahl_api("eigene-x")
    tage = iter([date(2026, 12, 15), date(2026, 12, 16)])
    for _ in range(2):
        tag = next(tage)
        ein_durchlauf(api, fragen=Fragen(), stimmen=_st("anna"), heute=lambda t=tag: t, **F)
    assert [h["key"] for h in api.rufe("hinweis")] == ["stimme_2026_12_15_eigene_x", "stimme_2026_12_16_eigene_x"]


def test_wahl_nach_dem_nehmen_unbekannt_spricht_nicht(F, tmp_path, direkt):
    """Zwischen arbeit() und szene_nehmen wurde die Stimme umgestellt: die genommene Zeile zaehlt. Nicht sprechen,
    nicht buchen, Hinweis; die Leihe laeuft ab und die Szene wird neu vergeben."""
    _, api = _wahl_api(None, nehmen_wahl="eigene-x")
    zaehler = _zaehler(tmp_path / "el")
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, stimmen=_st("anna", "standard"),
                         **F) == "stimme_fehlt"
    assert api.rufe("szene_nehmen") and not sprechen_fake.gerufen and not api.rufe("szene_clip")
    assert not api.rufe("szene_fehler") and zaehler.stand()[0] == 0
    assert [h["satz"] for h in api.rufe("hinweis")] == [SATZ_STIMME.format(name="eigene-x")]


def test_nach_dem_nehmen_gilt_die_frische_wahl(F):
    _, api = _wahl_api("eigene-b", nehmen_wahl="eigene-c")
    assert ein_durchlauf(api, fragen=Fragen(), stimmen=_st("anna", "eigene-b", "eigene-c"), **F) == "clip"
    assert sprechen_fake.gerufen == [(SATZ, "eigene-c")] and api.rufe("szene_clip")[0]["stimme"] == "eigene-c"


def test_markenstimme_nicht_eingetragen_spricht_ehrlich_standard(F):
    """Begruendete Ausnahme (direkter Weg): nichts gewaehlt und die Markenstimme ist nicht eingetragen -> wie bisher
    die Standardstimme, aber auch als "standard" gemeldet (frueher stand dort still der Markenname)."""
    _, api = _wahl_api()
    assert ein_durchlauf(api, fragen=Fragen(), stimmen=_st("standard", "eigene-b"), **F) == "clip"
    assert sprechen_fake.gerufen == [(SATZ, "standard")] and api.rufe("szene_clip")[0]["stimme"] == "standard"
    assert not api.rufe("hinweis")


def test_ohne_feld_wie_heute(F):
    """Alte API und alte Datenbank: kein stimme_wahl, keine Stimmenliste eingespritzt -> die Markenstimme spricht und
    wird gemeldet, wie vor Brief 9; eine alte FakeApi ohne stimmen() stoert nicht."""
    _, api = _wahl_api(api_klasse=FakeApi)
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "clip"
    assert sprechen_fake.gerufen == [(SATZ, "anna")] and api.rufe("szene_clip")[0]["stimme"] == "anna"
    assert not api.rufe("hinweis")


def test_ohne_feststellbare_liste_wartet_eine_gewaehlte_stimme(F):
    _, api = _wahl_api("eigene-b")
    assert ein_durchlauf(api, fragen=Fragen(), stimmen=lambda: Stimmen(None, False), **F) == "stimme_fehlt"
    assert not sprechen_fake.gerufen and api.rufe("stimmen") == [{"namen": []}]


def test_arbeiter_meldet_nur_namen_hoechstens_zwanzig(F):
    namen = [f"s{i:02d}" for i in range(25)]
    api = StimmenApi([])
    ein_durchlauf(api, fragen=Fragen(), stimmen=lambda: Stimmen(frozenset(namen), True), **F)
    assert api.rufe("stimmen") == [{"namen": sorted(namen)[:20]}]


def test_melden_scheitert_still(F):
    class Kaputt(StimmenApi):
        def stimmen(self, namen):
            raise ApiFehler(404, "Not Found")
    _, api = _wahl_api("eigene-b", api_klasse=Kaputt)
    assert ein_durchlauf(api, fragen=Fragen(), stimmen=_st("anna", "eigene-b"), **F) == "clip"
    assert sprechen_fake.gerufen == [(SATZ, "eigene-b")]


def test_liste_wirft_szene_mit_wahl_wartet(F):
    def kaputt():
        raise OSError("weg")
    _, api = _wahl_api("eigene-b")
    assert ein_durchlauf(api, fragen=Fragen(), stimmen=kaputt, **F) == "stimme_fehlt"
    assert not sprechen_fake.gerufen
    _, api = _wahl_api()                                         # ohne Wahl: Markenstimme wie bisher
    assert ein_durchlauf(api, fragen=Fragen(), stimmen=kaputt, **F) == "clip"


# --- Stimme aus dem Setup der Marke (Stimme je Marke, Aufgabe 2) -----------------------------------------------------
# Reihenfolge: Szene stimme_wahl, Werk stimme_wahl, Stimme im Setup (werk["setup"]["stimme"]), Markenprofil, "standard"
# (video_setup.stimme_fuer). konto:<kennung> ist bekannt, wenn die Kennung in _Lauf.konto steht. Ein Setup, das sich
# nicht lesen liess, laesst das Werk warten.

SATZ_KONTO_STIMME = ("Die für die Marke gewählte Stimme kennt der Sprech-Rechner gerade nicht. Das Video wartet, bis "
                     "sie wieder gemeldet ist oder an der Marke eine andere gewählt wird.")
SATZ_SETUP_NICHT_LESBAR = "Die Video-Einstellungen der Marke lassen sich gerade nicht lesen. Das Video wartet."
KONTO_WAHL = "konto:AbCdEfGh12"
KONTO_STIMMEN = [{"kennung": "AbCdEfGh12", "name": "Eins", "art": "premade", "sprache": "de", "probe": ""},
                 {"kennung": "ZyXwVuTs98", "name": "Zwei", "art": "premade", "sprache": "en", "probe": ""}]


class KontoApi(StimmenApi):
    """Wie StimmenApi, dazu die Meldung der Stimmen des Kontos; `konto_antwort`: True, False oder eine Ausnahme."""
    konto_antwort = True

    def konto_stimmen(self, stimmen):
        self._("konto_stimmen", stimmen=list(stimmen))
        if isinstance(self.konto_antwort, Exception):
            raise self.konto_antwort
        return self.konto_antwort


class Quelle:
    """Eingespritzte Stimmenliste des Kontos: gibt der Reihe nach `antworten` (die letzte bleibt stehen; eine
    Ausnahme wird geworfen) und zaehlt die Rufe."""

    def __init__(self, *antworten):
        self.antworten, self.rufe = list(antworten), 0

    def __call__(self):
        self.rufe += 1
        a = self.antworten.pop(0) if len(self.antworten) > 1 else self.antworten[0]
        if isinstance(a, Exception):
            raise a
        return a


def _setup_api(setup, **kw):
    z, api = _wahl_api(**kw)
    api.werke[0]["setup"] = setup
    return z, api


def test_stimme_bestimmen_nimmt_die_stimme_der_marke():
    from spaces.marketing.workers.werkbank_arbeiter import stimme_bestimmen
    werk_ = {"stimme": "anna", "setup": {"stimme": KONTO_WAHL}}
    st = Stimmen(frozenset({"anna", "standard"}), True)
    assert stimme_bestimmen(werk_, {}, st, frozenset({"AbCdEfGh12"})) == (KONTO_WAHL, False)


def test_stimme_bestimmen_wahl_am_werk_geht_vor_marke():
    from spaces.marketing.workers.werkbank_arbeiter import stimme_bestimmen
    werk_ = {"stimme": "anna", "setup": {"stimme": KONTO_WAHL}, "stimme_wahl": "berta"}
    st, konto = Stimmen(frozenset({"anna", "berta", "eigene-c"}), True), frozenset({"AbCdEfGh12"})
    assert stimme_bestimmen(werk_, {}, st, konto) == ("berta", False)
    assert stimme_bestimmen(werk_, {"stimme_wahl": "eigene-c"}, st, konto) == ("eigene-c", False)   # Szene vor beiden


def test_stimme_bestimmen_unbekannte_konto_stimme_wartet():
    from spaces.marketing.workers.werkbank_arbeiter import stimme_bestimmen
    werk_ = {"stimme": "anna", "setup": {"stimme": KONTO_WAHL}}
    st = Stimmen(frozenset({"anna", "standard"}), True)
    assert stimme_bestimmen(werk_, {}, st, frozenset({"ZyXwVuTs98"})) == (KONTO_WAHL, True)
    assert stimme_bestimmen(werk_, {}, st, None) == (KONTO_WAHL, True)          # nicht feststellbar
    assert stimme_bestimmen(werk_, {}, st) == (KONTO_WAHL, True)                # Vorgabe frozenset(): keine bekannt


@pytest.mark.parametrize("konto", [frozenset(), frozenset({"AbCdEfGh12"}), None])
@pytest.mark.parametrize("setup", ["fehlt", {"stimme": None}, {"nicht_lesbar": True}])
def test_stimme_bestimmen_ohne_setup_wie_bisher(konto, setup):
    """Ohne Stimme im Setup gelten die Faelle von test_stimme_bestimmen_regel unveraendert, gleich welches `konto`."""
    from spaces.marketing.workers.werkbank_arbeiter import stimme_bestimmen

    def sb(werk_, szene, st):
        return stimme_bestimmen(werk_ if setup == "fehlt" else {**werk_, "setup": setup}, szene, st, konto)
    bekannt = Stimmen(frozenset({"anna", "eigene-b", "standard"}), True)
    assert sb({"stimme": "anna"}, {}, bekannt) == ("anna", False)
    assert sb({"stimme": "anna", "stimme_wahl": "eigene-b"}, {"stimme_wahl": None}, bekannt) == ("eigene-b", False)
    assert sb({"stimme": "anna"}, {"stimme_wahl": "eigene-x"}, bekannt) == ("eigene-x", True)
    assert sb({"stimme": "anna"}, {"stimme_wahl": "Gross"}, bekannt)[1] is True
    assert sb({"stimme": "anna"}, {"stimme_wahl": ""}, bekannt) == ("anna", False)
    assert sb({"stimme": "alt"}, {}, bekannt) == ("standard", False)                       # standard_ersatz
    assert sb({"stimme": "alt"}, {}, Stimmen(frozenset({"standard"}), False)) == ("alt", False)
    weiss_nicht = Stimmen(None, False)
    assert sb({"stimme": "anna"}, {"stimme_wahl": "eigene-b"}, weiss_nicht) == ("eigene-b", True)
    assert sb({"stimme": "anna"}, {}, weiss_nicht) == ("anna", False)
    assert sb({}, {}, weiss_nicht) == ("standard", False)


def test_konto_stimme_fehlt_gibt_hinweis_und_spricht_nicht(F, tmp_path, direkt):
    from datetime import date
    _, api = _setup_api({"stimme": KONTO_WAHL})                  # keine Quelle eingespritzt: c.konto bleibt leer
    zaehler = _zaehler(tmp_path / "el")
    st = _st("anna", "standard")
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, stimmen=st, **F) == "stimme_fehlt"
    assert not sprechen_fake.gerufen and not api.rufe("szene_nehmen") and not api.rufe("szene_clip")
    assert not api.rufe("szene_fehler") and zaehler.stand()[0] == 0 and not (tmp_path / "el").exists()
    h = api.rufe("hinweis")
    assert len(h) == 1 and h[0]["aid"] == AID_A and h[0]["satz"] == SATZ_KONTO_STIMME
    assert h[0]["key"] == f"stimme_konto_{date.today():%Y_%m_%d}_abcdefgh12"
    assert re.fullmatch(r"[a-z0-9_]{1,60}", h[0]["key"])
    ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, stimmen=st, **F)       # derselbe Tag: einmal
    assert len(api.rufe("hinweis")) == 1 and not sprechen_fake.gerufen and not api.rufe("szene_nehmen")


def test_konto_stimme_lange_kennung_schluessel_passt(F):
    """Die API nimmt Hinweis-Schluessel bis 60 Zeichen; auch eine Kennung mit 64 Zeichen gibt einen gueltigen."""
    from datetime import date
    kennung = "AbCdEfGh12" * 6 + "XyZ9"                          # 64 Zeichen, die Obergrenze von KONTO_MUSTER
    _, api = _setup_api({"stimme": "konto:" + kennung})
    assert ein_durchlauf(api, fragen=Fragen(), stimmen=_st("anna", "standard"), **F) == "stimme_fehlt"
    h = api.rufe("hinweis")
    assert len(h) == 1 and h[0]["satz"] == SATZ_KONTO_STIMME and not sprechen_fake.gerufen
    key = h[0]["key"]
    assert len(key) <= 60 and re.fullmatch(r"[a-z0-9_]{1,60}", key) and key.startswith("stimme_konto_")
    assert key == f"stimme_konto_{date.today():%Y_%m_%d}_{kennung.lower()[:24]}"


def test_setup_nicht_lesbar_wartet_und_spricht_nicht(F, tmp_path, direkt):
    from datetime import date
    _, api = _setup_api({"nicht_lesbar": True})                  # Markenprofil-Stimme "anna" ist eingetragen
    zaehler = _zaehler(tmp_path / "el")
    st = _st("anna", "standard")
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, stimmen=st, **F) == "wartet"
    assert not sprechen_fake.gerufen and not api.rufe("szene_nehmen") and not api.rufe("szene_clip")
    assert not api.rufe("szene_fehler") and zaehler.stand()[0] == 0 and not (tmp_path / "el").exists()
    h = api.rufe("hinweis")
    assert len(h) == 1 and h[0]["aid"] == AID_A and h[0]["satz"] == SATZ_SETUP_NICHT_LESBAR
    assert h[0]["key"] == f"setup_nicht_lesbar_{date.today():%Y_%m_%d}"
    ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, stimmen=st, **F)       # derselbe Tag: einmal
    assert len(api.rufe("hinweis")) == 1 and not sprechen_fake.gerufen and not api.rufe("szene_nehmen")


def test_konto_stimme_wird_gesprochen(F, direkt):
    _, api = _setup_api({"stimme": KONTO_WAHL}, api_klasse=KontoApi)
    assert ein_durchlauf(api, fragen=Fragen(), stimmen=_st("anna", "standard"), konto_stimmen=Quelle(KONTO_STIMMEN),
                         **F) == "clip"
    assert sprechen_fake.gerufen == [(SATZ, KONTO_WAHL)]
    assert [x["stimme"] for x in api.rufe("szene_clip")] == [KONTO_WAHL]       # gemeldet = gesprochen
    assert not api.rufe("hinweis")


# --- Stimmenliste des Kontos lesen und melden (Stimme je Marke, Aufgabe 3) ------------------------------------------
# Nur auf dem direkten Weg, ohne den Schalter nur lokal und mit Quelle (im Betrieb konto_stimmen.liste): gelesen beim
# ersten Durchlauf, danach hoechstens einmal je Stunde, nach einem Fehler nach 10 Minuten. Die Kennungen stehen in
# c.konto (None = nie gelesen), die Liste geht an api.konto_stimmen.

def _konto_lauf(api, quelle, uhr, F):
    """Ein Durchlauf bis zur Stimmenliste: _Lauf wie in ein_durchlauf, dann _konto_feststellen."""
    from datetime import date
    c = wa._Lauf(api, Fragen(), F["kontext"], F["sprechen"], F["rendern"], None, F["warte"], F["marke"], F["ordner"],
                 F["brief"], uhr, date.today, konto_stimmen=quelle)
    wa._konto_feststellen(c)
    return c


def test_konto_liste_beim_ersten_durchlauf_gelesen_und_gemeldet(F, direkt):
    api, quelle = KontoApi([]), Quelle(KONTO_STIMMEN)
    c = _konto_lauf(api, quelle, Uhr(), F)
    assert c.konto == frozenset({"AbCdEfGh12", "ZyXwVuTs98"}) and quelle.rufe == 1
    assert api.rufe("konto_stimmen") == [{"stimmen": KONTO_STIMMEN}]


def test_konto_liste_hoechstens_einmal_je_stunde(F, direkt):
    api, uhr = KontoApi([]), Uhr()
    quelle = Quelle(KONTO_STIMMEN, KONTO_STIMMEN[:1])
    assert _konto_lauf(api, quelle, uhr, F).konto == frozenset({"AbCdEfGh12", "ZyXwVuTs98"})
    uhr.t += 3599
    assert _konto_lauf(api, quelle, uhr, F).konto == frozenset({"AbCdEfGh12", "ZyXwVuTs98"})
    assert quelle.rufe == 1 and len(api.rufe("konto_stimmen")) == 1
    uhr.t += 1                                                   # 3600 s nach dem Lesen: neu gelesen
    assert _konto_lauf(api, quelle, uhr, F).konto == frozenset({"AbCdEfGh12"})
    assert quelle.rufe == 2 and api.rufe("konto_stimmen")[-1] == {"stimmen": KONTO_STIMMEN[:1]}


def test_konto_liste_fehler_laesst_die_alte_stehen(F, direkt):
    from spaces.marketing.workers.konto_stimmen import KontoFehler
    api, uhr = KontoApi([]), Uhr()
    quelle = Quelle(KONTO_STIMMEN, KontoFehler("HTTP 503"), KONTO_STIMMEN[1:])
    _konto_lauf(api, quelle, uhr, F)
    uhr.t += 3600
    c = _konto_lauf(api, quelle, uhr, F)                         # die Quelle wirft
    assert c.konto == frozenset({"AbCdEfGh12", "ZyXwVuTs98"}) and quelle.rufe == 2
    assert len(api.rufe("konto_stimmen")) == 1                   # nach dem Fehler nichts gemeldet
    uhr.t += 599
    assert _konto_lauf(api, quelle, uhr, F).konto == frozenset({"AbCdEfGh12", "ZyXwVuTs98"}) and quelle.rufe == 2
    uhr.t += 1                                                   # 600 s nach dem Fehler: der naechste Versuch
    assert _konto_lauf(api, quelle, uhr, F).konto == frozenset({"ZyXwVuTs98"}) and quelle.rufe == 3
    assert api.rufe("konto_stimmen")[-1] == {"stimmen": KONTO_STIMMEN[1:]}


def test_konto_liste_nie_gelesen_ist_nicht_feststellbar(F, tmp_path, direkt):
    from spaces.marketing.workers.konto_stimmen import KontoFehler
    assert _konto_lauf(KontoApi([]), Quelle(KontoFehler("x")), Uhr(), F).konto is None
    _, api = _setup_api({"stimme": KONTO_WAHL}, api_klasse=KontoApi)
    zaehler = _zaehler(tmp_path / "el")
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, stimmen=_st("anna", "standard"),
                         konto_stimmen=Quelle(KontoFehler("x")), **F) == "stimme_fehlt"
    assert not sprechen_fake.gerufen and not api.rufe("szene_nehmen") and not api.rufe("szene_clip")
    assert zaehler.stand()[0] == 0 and not (tmp_path / "el").exists() and not api.rufe("konto_stimmen")
    assert [h["satz"] for h in api.rufe("hinweis")] == [SATZ_KONTO_STIMME]


def test_konto_liste_nicht_auf_dem_weg_ueber_den_sprech_dienst(F, monkeypatch):
    monkeypatch.delenv("WERKBANK_STIMME", raising=False)
    api, quelle = KontoApi([]), Quelle(KONTO_STIMMEN)
    assert _konto_lauf(api, quelle, Uhr(), F).konto == frozenset()
    assert quelle.rufe == 0 and not api.rufe("konto_stimmen")


def test_konto_liste_nicht_bei_nur_lokal(F, direkt, monkeypatch):
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    api, quelle = KontoApi([]), Quelle(KONTO_STIMMEN)
    assert _konto_lauf(api, quelle, Uhr(), F).konto == frozenset()
    assert quelle.rufe == 0 and not api.rufe("konto_stimmen")


@pytest.mark.parametrize("antwort, grund", [(ApiFehler(404, "Not Found"), "ApiFehler"), (False, "abgelehnt")])
def test_konto_melden_scheitert_kostet_den_durchlauf_nicht(F, direkt, caplog, antwort, grund):
    _, api = _setup_api({"stimme": KONTO_WAHL}, api_klasse=KontoApi)
    api.konto_antwort = antwort
    uhr, quelle = Uhr(), Quelle(KONTO_STIMMEN)

    def zeilen():
        return [r.getMessage() for r in caplog.records if "Stimmen des Kontos melden" in r.getMessage()]
    with caplog.at_level("WARNING", logger="werkbank_arbeiter"):
        for _ in range(2):                                       # derselbe Fehler zweimal: eine Zeile
            assert ein_durchlauf(api, fragen=Fragen(), stimmen=_st("anna", "standard"), konto_stimmen=quelle,
                                 jetzt=uhr, **F) == "clip"       # c.konto gesetzt, die Szene spricht
            uhr.t += 3600
        assert quelle.rufe == 2 and len(api.rufe("konto_stimmen")) == 2 and zeilen() == [
            f"Stimmen des Kontos melden scheiterte: {grund}"]
        api.konto_antwort = True
        ein_durchlauf(api, fragen=Fragen(), stimmen=_st("anna", "standard"), konto_stimmen=quelle, jetzt=uhr, **F)
        uhr.t += 3600
        api.konto_antwort = antwort                              # wieder ein Wechsel: wieder eine Zeile
        ein_durchlauf(api, fragen=Fragen(), stimmen=_st("anna", "standard"), konto_stimmen=quelle, jetzt=uhr, **F)
    assert len(zeilen()) == 2 and sprechen_fake.gerufen == [(SATZ, KONTO_WAHL)] * 4


def test_konto_melden_wird_ohne_neues_lesen_wiederholt(F, direkt, caplog):
    """Scheitert die Meldung, wird nach KONTO_FEHLER_ABSTAND_S nur die gemerkte Liste erneut gemeldet; das Konto
    wird vor Ablauf seiner Stunde nicht wieder gelesen. Nach dem Erfolg ruht die Meldung bis zum naechsten Lesen."""
    api, uhr, quelle = KontoApi([]), Uhr(), Quelle(KONTO_STIMMEN)
    api.konto_antwort = False
    with caplog.at_level("WARNING", logger="werkbank_arbeiter"):
        assert _konto_lauf(api, quelle, uhr, F).konto == frozenset({"AbCdEfGh12", "ZyXwVuTs98"})
        uhr.t += 599
        _konto_lauf(api, quelle, uhr, F)
        assert quelle.rufe == 1 and len(api.rufe("konto_stimmen")) == 1          # 599 s: noch keine zweite Meldung
        api.konto_antwort = True
        uhr.t += 1                                                               # 600 s nach dem Fehlschlag
        assert _konto_lauf(api, quelle, uhr, F).konto == frozenset({"AbCdEfGh12", "ZyXwVuTs98"})
        assert quelle.rufe == 1 and api.rufe("konto_stimmen") == [{"stimmen": KONTO_STIMMEN}] * 2
        uhr.t += 600                                                             # gemeldet: nichts mehr offen
        _konto_lauf(api, quelle, uhr, F)
        assert quelle.rufe == 1 and len(api.rufe("konto_stimmen")) == 2
    assert [r.getMessage() for r in caplog.records] == ["Stimmen des Kontos melden scheiterte: abgelehnt"]


def test_konto_liste_leer_laesst_die_alte_stehen(F, direkt, caplog):
    """Eine Liste ohne brauchbare Stimme gilt als nicht lesbar: die alten Kennungen bleiben, nichts wird gemeldet,
    neuer Versuch nach KONTO_FEHLER_ABSTAND_S, eine Logzeile je Wechsel."""
    api, uhr = KontoApi([]), Uhr()
    quelle = Quelle(KONTO_STIMMEN, [], [], KONTO_STIMMEN[1:])
    _konto_lauf(api, quelle, uhr, F)
    uhr.t += 3600
    with caplog.at_level("WARNING", logger="werkbank_arbeiter"):
        assert _konto_lauf(api, quelle, uhr, F).konto == frozenset({"AbCdEfGh12", "ZyXwVuTs98"}) and quelle.rufe == 2
        assert len(api.rufe("konto_stimmen")) == 1                               # die leere Liste nicht gemeldet
        uhr.t += 599
        _konto_lauf(api, quelle, uhr, F)
        assert quelle.rufe == 2
        uhr.t += 1                                                               # 600 s: neu gelesen, wieder leer
        assert _konto_lauf(api, quelle, uhr, F).konto == frozenset({"AbCdEfGh12", "ZyXwVuTs98"}) and quelle.rufe == 3
        uhr.t += 600
        assert _konto_lauf(api, quelle, uhr, F).konto == frozenset({"ZyXwVuTs98"}) and quelle.rufe == 4
    assert api.rufe("konto_stimmen") == [{"stimmen": KONTO_STIMMEN}, {"stimmen": KONTO_STIMMEN[1:]}]
    assert [r.getMessage() for r in caplog.records] == ["Stimmenliste des Kontos nicht lesbar: leer"]
    leer = KontoApi([])
    assert _konto_lauf(leer, Quelle([]), Uhr(), F).konto is None and not leer.rufe("konto_stimmen")


@pytest.mark.parametrize("klasse", ["KontoFehler", "RuntimeError"])
def test_konto_log_ohne_schluessel(F, direkt, caplog, klasse):
    from spaces.marketing.workers.konto_stimmen import KontoFehler
    falsch = "sk_" + "9f3a" * 12                                 # sieht aus wie ein Schluessel
    fehler = (KontoFehler if klasse == "KontoFehler" else RuntimeError)(f"Schluessel {falsch} abgelehnt")
    with caplog.at_level("DEBUG", logger="werkbank_arbeiter"):
        assert _konto_lauf(KontoApi([]), Quelle(fehler), Uhr(), F).konto is None
    assert caplog.records and falsch not in caplog.text and "abgelehnt" not in caplog.text
    assert [r.getMessage() for r in caplog.records] == [f"Stimmenliste des Kontos nicht lesbar: {klasse}"]


# --- Nur fertige Stimmen des Kontos (Stimme je Marke, Aufgabe 6) ----------------------------------------------------
# Die gemeldete Liste gilt fuer alle Marken: der Arbeiter laesst als Vorgabe nur die Art premade durch, andere Arten
# per WERKBANK_KONTO_STIMMEN_ARTEN (durch Komma getrennt, * fuer alle).

KONTO_GEKLONT = {"kennung": "KlOnStImMe7", "name": "Drei", "art": "cloned", "sprache": "de", "probe": ""}
KONTO_OHNE_ART = {"kennung": "OhNeArT0001", "name": "Vier", "sprache": "de", "probe": ""}
KONTO_ART_NONE = {"kennung": "ArTnOnE0002", "name": "Fuenf", "art": None, "sprache": "de", "probe": ""}
KONTO_VIER = [KONTO_STIMMEN[0], KONTO_GEKLONT, KONTO_OHNE_ART, KONTO_ART_NONE]


def test_konto_arten_vorgabe_nur_fertige(monkeypatch):
    monkeypatch.delenv("WERKBANK_KONTO_STIMMEN_ARTEN", raising=False)
    assert wa.konto_arten() == frozenset({"premade"})
    monkeypatch.setenv("WERKBANK_KONTO_STIMMEN_ARTEN", " , ")
    assert wa.konto_arten() == frozenset({"premade"})
    monkeypatch.setenv("WERKBANK_KONTO_STIMMEN_ARTEN", "Premade, Cloned ,")
    assert wa.konto_arten() == frozenset({"premade", "cloned"})
    monkeypatch.setenv("WERKBANK_KONTO_STIMMEN_ARTEN", "premade,*")
    assert wa.konto_arten() is None


def test_konto_meldet_nur_fertige_stimmen(F, direkt):
    api, quelle = KontoApi([]), Quelle(KONTO_VIER)
    assert _konto_lauf(api, quelle, Uhr(), F).konto == frozenset({"AbCdEfGh12"})
    assert api.rufe("konto_stimmen") == [{"stimmen": [KONTO_STIMMEN[0]]}]


@pytest.mark.parametrize("arten, durch", [("premade,cloned", KONTO_VIER[:2]), ("*", KONTO_VIER)])
def test_konto_andere_arten_per_schalter(F, direkt, monkeypatch, arten, durch):
    monkeypatch.setenv("WERKBANK_KONTO_STIMMEN_ARTEN", arten)
    api = KontoApi([])
    assert _konto_lauf(api, Quelle(KONTO_VIER), Uhr(), F).konto == frozenset(s["kennung"] for s in durch)
    assert api.rufe("konto_stimmen") == [{"stimmen": durch}]


def test_konto_alle_ausgefiltert_ist_kein_fehler(F, direkt, caplog):
    """Keine Stimme passt durch: gilt als gelesen (kein "leer"), die leere Liste wird gemeldet, die Markenseiten
    bieten keine Stimme des Kontos an; neu gelesen erst nach KONTO_ABSTAND_S."""
    api, uhr, quelle = KontoApi([]), Uhr(), Quelle([KONTO_GEKLONT])
    with caplog.at_level("WARNING", logger="werkbank_arbeiter"):
        assert _konto_lauf(api, quelle, uhr, F).konto == frozenset()
        assert api.rufe("konto_stimmen") == [{"stimmen": []}] and quelle.rufe == 1
        uhr.t += 600
        assert _konto_lauf(api, quelle, uhr, F).konto == frozenset()
        assert quelle.rufe == 1 and len(api.rufe("konto_stimmen")) == 1
        uhr.t += 3000                                                            # 3600 s nach dem Lesen
        _konto_lauf(api, quelle, uhr, F)
        assert quelle.rufe == 2
    assert not caplog.records


def test_konto_ausgefilterte_stimme_laesst_das_video_warten(F, tmp_path, direkt):
    """Eine Marke mit einer Stimme anderer Art (konto:<kennung>): die Stimme ist nicht bekannt, das Video wartet mit
    dem Hinweis und spricht nie mit einer anderen Stimme."""
    from datetime import date
    _, api = _setup_api({"stimme": "konto:" + KONTO_GEKLONT["kennung"]}, api_klasse=KontoApi)
    zaehler = _zaehler(tmp_path / "el")
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, stimmen=_st("anna", "standard"),
                         konto_stimmen=Quelle(KONTO_VIER), **F) == "stimme_fehlt"
    assert not sprechen_fake.gerufen and not api.rufe("szene_nehmen") and not api.rufe("szene_clip")
    assert zaehler.stand()[0] == 0 and not (tmp_path / "el").exists()
    assert api.rufe("konto_stimmen") == [{"stimmen": [KONTO_STIMMEN[0]]}]
    h = api.rufe("hinweis")
    assert len(h) == 1 and h[0]["aid"] == AID_A and h[0]["satz"] == SATZ_KONTO_STIMME
    assert h[0]["key"] == f"stimme_konto_{date.today():%Y_%m_%d}_klonstimme7"


def test_konto_log_nennt_nur_zahlen(F, direkt, caplog):
    api, uhr, quelle = KontoApi([]), Uhr(), Quelle(KONTO_VIER)
    with caplog.at_level("DEBUG", logger="werkbank_arbeiter"):
        _konto_lauf(api, quelle, uhr, F)
        uhr.t += 3600
        _konto_lauf(api, quelle, uhr, F)                                         # dieselben Zahlen: keine neue Zeile
    assert quelle.rufe == 2
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("INFO", "Stimmen des Kontos: 1 durchgelassen, 3 wegen ihrer Art nicht")]
    for s in KONTO_VIER:
        for wert in (s["kennung"], s["name"], s.get("art")):
            assert not wert or wert not in caplog.text


def test_ohne_eingespritzte_quelle_und_eingespritztem_sprechen_kein_abruf(F, direkt):
    from spaces.marketing.workers import konto_stimmen
    c = _konto_lauf(KontoApi([]), None, Uhr(), F)
    assert c.konto_quelle is None and c.konto == frozenset()
    # im Betrieb (echtes szene_sprechen, nichts eingespritzt) ist die Quelle die Liste des Kontos; hier nicht gerufen
    betrieb = wa._Lauf(KontoApi([]), None, None, wa.szene_sprechen, None, None, None, None, None, None, Uhr(), None)
    assert betrieb.konto_quelle is konto_stimmen.liste


def test_setup_nicht_lesbar_nach_dem_nehmen_spricht_nicht(F, tmp_path, direkt):
    """Das Werk zeigt keine Szene, die szene_nehmen vergeben wuerde, szene_nehmen gibt aber doch eine: auch dann
    spricht ein Setup, das sich nicht lesen liess, nie still mit der Stimme des Markenprofils."""
    from datetime import date
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    vorher = {**z, "vergeben_bis": "2999-01-01T00:00:00+00:00"}          # Leihe laeuft noch: kein Kandidat
    api = StimmenApi([werk(szenen=[vorher], stand="text_ok", setup={"nicht_lesbar": True})], nehmen={AID_A: z})
    zaehler = _zaehler(tmp_path / "el")
    assert ein_durchlauf(api, fragen=Fragen(), tageszaehler=zaehler, stimmen=_st("anna", "standard"), **F) == "wartet"
    assert api.rufe("szene_nehmen") and not sprechen_fake.gerufen and not api.rufe("szene_clip")
    assert not api.rufe("szene_fehler") and zaehler.stand()[0] == 0
    h = api.rufe("hinweis")
    assert len(h) == 1 and h[0]["satz"] == SATZ_SETUP_NICHT_LESBAR
    assert h[0]["key"] == f"setup_nicht_lesbar_{date.today():%Y_%m_%d}"
