"""Werkbank-Bote ohne Netz und ohne Datenbank: planen() rein, durchgang() mit Fake-DB und Fake-RPC."""
import io
import logging
import os

import pytest

from spaces.marketing.workers import werkbank_bote as wb
from spaces.marketing.workers.werkbank_bote import Plan, RowboatStand, planen

BASIS = "https://sales.example.ts.net"
ALPHABET = "abcdefghijklmnopqrstuvwxyz234567"


def kennung(i):
    return "wb-" + "a" * 8 + ALPHABET[i // 32] + ALPHABET[i % 32]


def V(i, stand, tor="text", ersatz=False, **kw):
    v = {"kennung": kennung(i), "auftrag": "a1", "szene": f"s{i}", "tor": tor, "nr": i + 1, "fassung": 1,
         "stand": stand, "text": None, "titel": "Mein Video", "kurz": f"Szene Nr {i}", "ersatz": ersatz}
    v.update(kw)
    return v


def T(i, **kw):
    return wb.vorschlagstext(V(i, "offen", **kw), BASIS)


def KEPT(text):
    return {"kind": "kept", "key": " ".join(text.split()).lower(), "at": "2026-11-11T10:00:00Z"}


def DISMISSED(text):
    return {"kind": "dismissed", "key": " ".join(text.split()).lower(), "at": "2026-11-11T10:00:00Z"}


# ---------- vorschlagstext / kennung_in ----------

def test_texte_der_drei_tore():
    g = wb.vorschlagstext(V(0, "wartend", tor="gliederung", szene=None, fassung=2), BASIS)
    assert g == f"[Video] Gliederung „Mein Video“ (Fassung 2) · [Ansehen]({BASIS}/marketing/werkbank/v/{kennung(0)})"
    assert wb.vorschlagstext(V(2, "wartend"), BASIS).startswith("[Video] Szene 3 Text: Szene Nr 2 · [Ansehen](")
    assert wb.vorschlagstext(V(3, "wartend", tor="clip"), BASIS).startswith("[Video] Szene 4 Clip ansehen · [Ansehen](")


def test_titel_ohne_markdown_zeichen_einzeilig_und_gekappt():
    v = V(0, "wartend", tor="gliederung", szene=None, titel="Hi @all [x](http://böse)\n\nzweite  Zeile" + "x" * 300)
    t = wb.vorschlagstext(v, BASIS)
    assert "\n" not in t and "@" not in t.split(" · ")[0]
    kopf = t.split(" · ")[0]
    assert "[x]" not in kopf and "(http" not in kopf
    assert len(kopf) < 220
    k = wb.vorschlagstext(V(1, "wartend", kurz="k" * 500 + " (a)"), BASIS).split(" · ")[0]
    assert len(k) <= len("[Video] Szene 2 Text: ") + wb.KURZ_MAX


def test_kennung_in_nur_aus_werkbank_link_und_gross_klein_egal():
    assert wb.kennung_in(T(5)) == kennung(5)
    assert wb.kennung_in(T(5).lower()) == kennung(5)
    assert wb.kennung_in(T(5).upper()) == kennung(5)
    assert wb.kennung_in("[x](https://a/marketing/werkbank/v/wb-zzzzzzzzzzzz)") is None
    assert wb.kennung_in("irgendwas wb-aaaaaaaaaa") is None
    assert wb.kennung_in("") is None


# ---------- planen ----------

def test_erster_block_hoechstens_zehn():
    p = planen([V(i, "wartend") for i in range(14)], RowboatStand(), BASIS)
    assert [k for k, _ in p.hinzufuegen] == [kennung(i) for i in range(10)]
    assert p.hinzufuegen[0][1] == T(0)


def test_naechster_block_erst_wenn_keiner_offen():
    lebend = [V(0, "offen")] + [V(i, "wartend") for i in range(1, 5)]
    assert planen(lebend, RowboatStand(vorschlaege=[T(0)]), BASIS).hinzufuegen == []


def test_ersatz_einer_zurueckgegebenen_szene_kommt_sofort():
    lebend = [V(i, "offen") for i in range(3)] + [V(3, "wartend", ersatz=True), V(4, "wartend")]
    p = planen(lebend, RowboatStand(vorschlaege=[T(i) for i in range(3)]), BASIS)
    assert [k for k, _ in p.hinzufuegen] == [kennung(3)]


def test_ersatz_wartet_bei_zehn_offenen():
    lebend = [V(i, "offen") for i in range(10)] + [V(10, "wartend", ersatz=True)]
    assert planen(lebend, RowboatStand(vorschlaege=[T(i) for i in range(10)]), BASIS).hinzufuegen == []


def test_block_fuellt_nur_bis_zehn_in_gelieferter_reihenfolge_mit_ersatz_dazwischen():
    lebend = [V(0, "wartend"), V(1, "wartend", ersatz=True)] + [V(i, "wartend") for i in range(2, 14)]
    p = planen(lebend, RowboatStand(), BASIS)
    assert [k for k, _ in p.hinzufuegen] == [kennung(i) for i in range(10)]


def test_angenommen_wird_passt_und_abgehakt():
    p = planen([V(0, "offen")], RowboatStand(items=[("key0", T(0), False)], signale=[KEPT(T(0))]), BASIS)
    assert p.entscheiden == [(kennung(0), "passt")] and p.abhaken == [(kennung(0), "key0")]


def test_behalten_signal_ohne_item_ist_passt():
    p = planen([V(0, "offen")], RowboatStand(signale=[KEPT(T(0))]), BASIS)
    assert p.entscheiden == [(kennung(0), "passt")] and p.abhaken == []


def test_verworfen_wird_nochmal():
    p = planen([V(0, "offen")], RowboatStand(signale=[DISMISSED(T(0))]), BASIS)
    assert p.entscheiden == [(kennung(0), "nochmal")] and p.hinzufuegen == []


def test_signal_anderer_kennung_zaehlt_nicht():
    p = planen([V(0, "offen")], RowboatStand(signale=[DISMISSED(T(1))]), BASIS)
    assert p.entscheiden == [] and [k for k, _ in p.hinzufuegen] == [kennung(0)]


def test_eigener_rueckzug_ist_kein_verwerfen():
    p = planen([V(0, "zurueckziehen")], RowboatStand(vorschlaege=[T(0)], signale=[DISMISSED(T(0))]), BASIS)
    assert p.entscheiden == [] and p.zurueckziehen == [(kennung(0), T(0))] and p.erledigt == []


def test_veraltete_fassung_angenommen_wird_nur_abgehakt():
    p = planen([V(0, "zurueckziehen")], RowboatStand(items=[("key0", T(0), False)], signale=[KEPT(T(0))]), BASIS)
    assert p.entscheiden == [] and p.abhaken == [(kennung(0), "key0")] and p.erledigt == [kennung(0)]


def test_zurueckziehen_ohne_spur_ist_gleich_erledigt():
    p = planen([V(0, "zurueckziehen")], RowboatStand(signale=[DISMISSED(T(0))]), BASIS)
    assert p.erledigt == [kennung(0)] and p.entscheiden == [] and p.zurueckziehen == []


def test_verlorener_vorschlag_wird_neu_eingestellt():
    p = planen([V(0, "offen")], RowboatStand(), BASIS)
    assert p.hinzufuegen == [(kennung(0), T(0))] and p.entscheiden == []


def test_verlorener_vorschlag_zaehlt_als_offen():
    p = planen([V(0, "offen"), V(1, "wartend")], RowboatStand(), BASIS)
    assert [k for k, _ in p.hinzufuegen] == [kennung(0)]


def test_angenommen_ohne_haken_wird_abgehakt_auch_ohne_item():
    p = planen([V(0, "angenommen"), V(1, "angenommen")],
               RowboatStand(items=[("key0", T(0), False)]), BASIS)
    assert p.abhaken == [(kennung(0), "key0"), (kennung(1), "")]


def test_schluessel_in_rowboat_sind_kleingeschrieben_und_passen_trotzdem():
    kleinschrift = T(0).lower()
    p = planen([V(0, "offen")], RowboatStand(vorschlaege=[kleinschrift]), BASIS)
    assert p.hinzufuegen == [] and p.entscheiden == []


# ---------- durchgang ----------

class FakeDb:
    def __init__(self, lebend, ok=True, falsch=()):
        self.lebend, self.ok, self.falsch, self.aufrufe = lebend, ok, set(falsch), []

    def query_via_docker(self, sql, params=None, container=None, streng=False):
        assert streng
        self.aufrufe.append(("lebend", None))
        return [{"v": v} for v in self.lebend]

    def query_one(self, sql, params=None, container=None, streng=False):
        assert streng
        name = sql.split("marketing.")[1].split("(")[0]
        self.aufrufe.append((name, params))
        if name == "video_entscheiden":
            return {"r": {"ok": self.ok}}
        return {"ok": name not in self.falsch}


class FakeRpc:
    def __init__(self, vorschlaege=(), items=(), signale=(), entfernt=True, bestaetigt=None):
        self.vorschlaege, self.items, self.signale = list(vorschlaege), list(items), list(signale)
        self.entfernt, self.bestaetigt = entfernt, bestaetigt
        self.aufrufe = []

    def __call__(self, kanal, body):
        self.aufrufe.append((kanal, body))
        if kanal == "todo:get":
            assert body is None
            return {"list": {"blocks": [{"kind": "item", "item": {"key": k, "text": t, "checked": c}}
                                        for k, t, c in self.items]}, "suggestions": self.vorschlaege}
        if kanal == "todo:plannerSignals":
            assert body is None
            return {"signals": self.signale}
        if kanal == "todo:withdrawSuggestion":
            return {"removed": self.entfernt}
        if kanal == "todo:addSuggestions":
            texte = body["texts"] if self.bestaetigt is None else self.bestaetigt
            return {"added": [" ".join(t.split()) for t in texte]}
        if kanal == "todo:setChecked":
            return {"success": True}
        raise AssertionError(kanal)

    def kanaele(self):
        return [k for k, _ in self.aufrufe]


@pytest.fixture(autouse=True)
def basis_gesetzt(monkeypatch):
    monkeypatch.setenv("WERKBANK_UI_BASIS_URL", BASIS)
    monkeypatch.setattr(wb, "_BASIS_GEMELDET", False)


def namen(db):
    return [n for n, _ in db.aufrufe]


def test_durchgang_stellt_ein_und_meldet_gepostet():
    db, rpc = FakeDb([V(0, "wartend"), V(1, "wartend")]), FakeRpc()
    z = wb.durchgang(db, rpc)
    assert z == {"eingestellt": 2, "zurueckgezogen": 0, "abgehakt": 0, "entschieden": 0}
    assert ("todo:addSuggestions", {"texts": [T(0), T(1)]}) in rpc.aufrufe
    gepostet = [p for n, p in db.aufrufe if n == "video_vorschlag_gepostet"]
    assert gepostet == [{"k": kennung(0), "t": T(0)}, {"k": kennung(1), "t": T(1)}]


def test_ersetzen_erst_zurueckziehen_dann_neu():
    lebend = [V(0, "zurueckziehen"), V(0, "wartend", ersatz=True, kennung=kennung(7), fassung=2)]
    db, rpc = FakeDb(lebend), FakeRpc(vorschlaege=[T(0)])
    z = wb.durchgang(db, rpc)
    assert rpc.kanaele() == ["todo:get", "todo:plannerSignals", "todo:withdrawSuggestion", "todo:addSuggestions"]
    assert namen(db) == ["lebend", "video_vorschlag_erledigt", "video_vorschlag_gepostet"]
    assert z["zurueckgezogen"] == 1 and z["eingestellt"] == 1


def test_zurueckgezogen_nur_bei_removed_true_sonst_nicht_erledigt():
    db, rpc = FakeDb([V(0, "zurueckziehen")]), FakeRpc(vorschlaege=[T(0)], entfernt=False)
    z = wb.durchgang(db, rpc)
    assert "video_vorschlag_erledigt" not in namen(db) and z["zurueckgezogen"] == 0


def test_nicht_bestaetigter_vorschlag_bleibt_wartend():
    db, rpc = FakeDb([V(0, "wartend")]), FakeRpc(bestaetigt=[])
    z = wb.durchgang(db, rpc)
    assert "video_vorschlag_gepostet" not in namen(db) and z["eingestellt"] == 0


def test_bestaetigt_wird_mit_dem_von_rowboat_gelieferten_text_gemeldet():
    db, rpc = FakeDb([V(0, "wartend", kurz="a   b")]), FakeRpc()
    wb.durchgang(db, rpc)
    text = [p["t"] for n, p in db.aufrufe if n == "video_vorschlag_gepostet"][0]
    assert text == " ".join(T(0, kurz="a   b").split())


def test_text_schon_in_rowboat_wird_nicht_doppelt_eingestellt_aber_gemeldet():
    db, rpc = FakeDb([V(0, "wartend")]), FakeRpc(vorschlaege=[T(0)])
    z = wb.durchgang(db, rpc)
    assert "todo:addSuggestions" not in rpc.kanaele()
    assert "video_vorschlag_gepostet" in namen(db) and z["eingestellt"] == 1


def test_angenommen_entscheiden_dann_abhaken():
    db = FakeDb([V(0, "offen")])
    rpc = FakeRpc(items=[("key0", T(0), False)], signale=[KEPT(T(0))])
    z = wb.durchgang(db, rpc)
    assert namen(db) == ["lebend", "video_entscheiden", "video_vorschlag_abgehakt"]
    assert ("todo:setChecked", {"key": "key0", "checked": True}) in rpc.aufrufe
    assert db.aufrufe[1][1] == {"k": kennung(0), "u": "passt"}
    assert z["entschieden"] == 1 and z["abgehakt"] == 1


def test_veraltet_angenommen_wird_nicht_entschieden():
    db = FakeDb([V(0, "zurueckziehen")])
    rpc = FakeRpc(items=[("key0", T(0), False)], signale=[KEPT(T(0))])
    wb.durchgang(db, rpc)
    assert "video_entscheiden" not in namen(db)
    assert namen(db) == ["lebend", "video_vorschlag_erledigt"]   # kein pointless abgehakt fuer zurueckziehen


def test_entscheiden_ohne_ok_wird_nicht_gezaehlt():
    db, rpc = FakeDb([V(0, "offen")], ok=False), FakeRpc(signale=[DISMISSED(T(0))])
    assert wb.durchgang(db, rpc)["entschieden"] == 0


def test_ohne_basis_adresse_wird_rowboat_nicht_angefasst(monkeypatch, caplog):
    monkeypatch.delenv("WERKBANK_UI_BASIS_URL")
    db, rpc = FakeDb([V(0, "wartend")]), FakeRpc()
    with caplog.at_level(logging.ERROR, logger="werkbank-bote"):
        wb.durchgang(db, rpc)
        wb.durchgang(db, rpc)
    assert rpc.aufrufe == [] and db.aufrufe == []
    assert len([r for r in caplog.records if "WERKBANK_UI_BASIS_URL" in r.getMessage()]) == 1


def test_fehler_loggt_nur_den_typ(caplog):
    class Boese(Exception):
        pass

    def rpc(kanal, body):
        raise Boese("Bearer geheim-123")

    db = FakeDb([V(0, "wartend")])
    with caplog.at_level(logging.INFO, logger="werkbank-bote"):
        z = wb.durchgang(db, rpc)
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "Boese" in text and "geheim" not in text
    assert z["eingestellt"] == 0 and "video_vorschlag_gepostet" not in namen(db)


@pytest.mark.parametrize("antworten", [
    {"todo:get": {"error": "x"}},
    {"todo:plannerSignals": {"error": "x"}},
])
def test_fehlerantwort_ohne_erwarteten_schluessel_ist_ein_gescheiterter_durchgang(antworten, caplog):
    echt = FakeRpc()

    def rpc(kanal, body):
        return antworten.get(kanal, echt(kanal, body))

    db = FakeDb([V(0, "offen")])
    with caplog.at_level(logging.ERROR, logger="werkbank-bote"):
        z = wb.durchgang(db, rpc)
    assert z == {"eingestellt": 0, "zurueckgezogen": 0, "abgehakt": 0, "entschieden": 0}
    assert "ValueError" in caplog.text and namen(db) == ["lebend"]
    assert "todo:addSuggestions" not in echt.kanaele()


def test_rpc_traegt_schluessel_aus_datei_und_host(monkeypatch, tmp_path):
    datei = tmp_path / "key"
    datei.write_text("geheim-schluessel\n", encoding="utf-8")
    monkeypatch.setenv("WERKBANK_ROWBOAT_SCHLUESSEL_DATEI", str(datei))
    monkeypatch.setenv("WERKBANK_ROWBOAT_RPC_URL", "http://127.0.0.1:3220/")
    gesehen = {}

    class Antwort:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"removed": true}'

    def urlopen(anfrage, timeout):
        gesehen.update(url=anfrage.full_url, auth=anfrage.get_header("Authorization"),
                       host=anfrage.get_header("Host"), timeout=timeout, body=anfrage.data)
        return Antwort()

    monkeypatch.setattr(wb.urllib.request, "urlopen", urlopen)
    assert wb._rpc("todo:get", None) == {"removed": True}
    assert gesehen == {"url": "http://127.0.0.1:3220/rpc/todo:get", "auth": "Bearer geheim-schluessel",
                       "host": "127.0.0.1:3220", "timeout": 10, "body": b"null"}


# Rowboat-Antwort auf workspace:readFile einer fehlenden Datei (Fork d4d2eeb37): HTTP 500, absoluter Pfad im Text.
ENOENT_RUMPF = (b'{"error":{"code":"internal","message":"ENOENT: no such file or directory, lstat '
                b"'/home/geheimnutzer/.rowboat/knowledge/Konzepte/Geheimes Konzept.html'\"}}")


class KaputterRumpf(io.RawIOBase):
    def readable(self):
        return True

    def readinto(self, b):
        raise OSError("lesen kaputt: /home/geheimnutzer")


@pytest.mark.parametrize("code, rumpf, erwartet", [
    (500, ENOENT_RUMPF, True),
    (500, b'{"error":{"code":"internal","message":"etag mismatch /home/geheimnutzer"}}', False),
    (500, b"", False),
    (500, b"x" * (64 * 1024) + b"ENOENT /home/geheimnutzer", False),     # Rumpf hoechstens 64 KiB gelesen
    (500, None, False),                                                  # Rumpf nicht lesbar
    (403, ENOENT_RUMPF, False),
    (404, ENOENT_RUMPF, False),
], ids=["500-enoent", "500-anders", "500-leer", "500-enoent-hinter-64k", "500-unlesbar", "403", "404"])
def test_rpc_http_fehler_merkt_datei_fehlt_ohne_rumpf_im_log(monkeypatch, tmp_path, caplog, code, rumpf, erwartet):
    datei = tmp_path / "key"
    datei.write_text("geheim-schluessel\n", encoding="utf-8")
    monkeypatch.setenv("WERKBANK_ROWBOAT_SCHLUESSEL_DATEI", str(datei))
    monkeypatch.setenv("WERKBANK_ROWBOAT_RPC_URL", "http://127.0.0.1:3220/")
    fp = KaputterRumpf() if rumpf is None else io.BytesIO(rumpf)

    def urlopen(anfrage, timeout):
        raise wb.urllib.error.HTTPError(anfrage.full_url, code, "Internal Server Error", {}, fp)

    monkeypatch.setattr(wb.urllib.request, "urlopen", urlopen)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(wb.urllib.error.HTTPError) as info:
            wb._rpc("workspace:readFile", {"path": "knowledge/Konzepte/Geheimes Konzept.html"})
    assert info.value.datei_fehlt is erwartet
    assert info.value.code == code
    assert [r.getMessage() for r in caplog.records] == [f"RPC workspace:readFile: HTTPError {code}"]
    alles = caplog.text + repr(vars(info.value))
    for verboten in ("ENOENT", "geheimnutzer", "Geheimes", "etag mismatch", "lesen kaputt"):
        assert verboten not in alles, verboten


# ---------- wartend mit Spur in Rowboat ----------

def test_wartend_im_fach_wird_als_gepostet_gemeldet_und_zaehlt_als_offen():
    lebend = [V(0, "offen"), V(1, "wartend"), V(2, "wartend", ersatz=True)] + [V(i, "wartend") for i in range(3, 14)]
    p = planen(lebend, RowboatStand(vorschlaege=[T(0), T(1)]), BASIS)
    assert p.gepostet == [(kennung(1), T(1))]
    # 2 offen gezaehlt -> Ersatz kommt, Rest des Blocks nicht (offen_zahl != 0)
    assert [k for k, _ in p.hinzufuegen] == [kennung(2)]


def test_wartend_im_fach_zaehlt_gegen_das_limit():
    lebend = [V(i, "wartend") for i in range(10)] + [V(10, "wartend", ersatz=True)]
    p = planen(lebend, RowboatStand(vorschlaege=[T(i) for i in range(10)]), BASIS)
    assert len(p.gepostet) == 10 and p.hinzufuegen == []


def test_wartend_als_item_oder_kept_wird_direkt_entschieden_und_abgehakt():
    lebend = [V(0, "wartend"), V(1, "wartend")]
    p = planen(lebend, RowboatStand(items=[("key0", T(0), False)], signale=[KEPT(T(1))]), BASIS)
    assert p.entscheiden == [(kennung(0), "passt"), (kennung(1), "passt")]
    assert p.abhaken == [(kennung(0), "key0")] and p.gepostet == [] and p.hinzufuegen == []


def test_wartend_mit_dismissed_signal_wird_nochmal():
    p = planen([V(0, "wartend"), V(1, "wartend")], RowboatStand(signale=[DISMISSED(T(0))]), BASIS)
    assert p.entscheiden == [(kennung(0), "nochmal")]
    assert [k for k, _ in p.hinzufuegen] == [kennung(1)]


def test_durchgang_meldet_wartend_aus_dem_fach_ohne_neu_einzustellen():
    db, rpc = FakeDb([V(0, "offen"), V(1, "wartend")]), FakeRpc(vorschlaege=[T(0), T(1)])
    z = wb.durchgang(db, rpc)
    assert ("video_vorschlag_gepostet", {"k": kennung(1), "t": T(1)}) in db.aufrufe
    assert "todo:addSuggestions" not in rpc.kanaele() and z["eingestellt"] == 1


# ---------- gepostet false ----------

def test_gepostet_false_zieht_den_text_sofort_zurueck():
    db, rpc = FakeDb([V(0, "wartend")], falsch={"video_vorschlag_gepostet"}), FakeRpc()
    z = wb.durchgang(db, rpc)
    assert ("todo:withdrawSuggestion", {"text": T(0)}) in rpc.aufrufe
    assert z["eingestellt"] == 0 and z["zurueckgezogen"] == 1


def test_gepostet_false_und_rueckzug_scheitert_naechster_durchgang_raeumt_auf(caplog):
    db, rpc = FakeDb([V(0, "wartend")], falsch={"video_vorschlag_gepostet"}), FakeRpc(entfernt=False)
    with caplog.at_level(logging.WARNING, logger="werkbank-bote"):
        z = wb.durchgang(db, rpc)
    assert z["zurueckgezogen"] == 0 and "naechste Durchgang" in caplog.text
    # naechster Durchgang: Zeile ist nicht mehr lebend, der Text steht noch im Fach -> verwaist
    db2, rpc2 = FakeDb([]), FakeRpc(vorschlaege=[T(0)])
    z2 = wb.durchgang(db2, rpc2)
    assert ("todo:withdrawSuggestion", {"text": T(0)}) in rpc2.aufrufe and z2["zurueckgezogen"] == 1


def test_beendeter_auftrag_gibt_seine_plaetze_frei():
    """I5: video_vorschlaege_lebend schliesst zu Beginn die Vorschlaege beendeter Auftraege (offen ->
    zurueckziehen, wartend -> erledigt) und liefert sie so. Der Bote zieht die zehn offenen zurueck, hakt sie in der
    DB als erledigt ab und stellt im selben Durchgang den ersten Vorschlag eines anderen Auftrags ein."""
    alt = [V(i, "zurueckziehen", auftrag="a-abgebrochen") for i in range(10)]
    neu = V(20, "wartend", auftrag="b-neu")
    db, rpc = FakeDb(alt + [neu]), FakeRpc(vorschlaege=[T(i) for i in range(10)])
    z = wb.durchgang(db, rpc)
    zurueck = [b["text"] for k, b in rpc.aufrufe if k == "todo:withdrawSuggestion"]
    assert zurueck == [T(i) for i in range(10)] and z["zurueckgezogen"] == 10
    assert [p["k"] for n, p in db.aufrufe if n == "video_vorschlag_erledigt"] == [kennung(i) for i in range(10)]
    assert ("todo:addSuggestions", {"texts": [T(20)]}) in rpc.aufrufe and z["eingestellt"] == 1
    assert "video_entscheiden" not in namen(db)            # ein Rueckzug ist nie eine Entscheidung


def test_fremde_freigabe_zeile_wird_nie_zurueckgezogen():
    """Zeilen des Freigabe-Boten (Sales-Link /freigaben#fg-…) gehoeren nicht der Werkbank: weder als Waise noch
    als Item noch per Signal anfassen - auch wenn ihr Text "Video" oder eine wb-artige Kennung enthaelt."""
    fremd = ("[Marketing-Video] Mein Video · [Ansehen](https://x/marketing/werkbank/v/wb-aaaaaaaaaa?x=1) · "
             f"[Sales]({BASIS}/freigaben#fg-abcdefghij)")
    fremd2 = f"[Reel] Ostern · [Sales]({BASIS}/freigaben#fg-bbbbbbbbbb)"
    for lebend in ([], [V(0, "zurueckziehen"), V(1, "offen")]):
        rpc = FakeRpc(vorschlaege=[fremd, fremd2, T(1)], items=[("kf", fremd2, False)],
                      signale=[DISMISSED(fremd), KEPT(fremd2)])
        db = FakeDb(lebend)
        wb.durchgang(db, rpc)
        zurueck = [b["text"] for k, b in rpc.aufrufe if k == "todo:withdrawSuggestion"]
        assert fremd not in zurueck and fremd2 not in zurueck
        assert ("todo:setChecked", {"key": "kf", "checked": True}) not in rpc.aufrufe
        assert "video_entscheiden" not in namen(db)


def test_verwaister_vorschlag_wird_zurueckgezogen_lebende_nicht():
    p = planen([V(0, "offen")], RowboatStand(vorschlaege=[T(0), T(5)]), BASIS)
    assert p.verwaist == [(kennung(5), T(5))] and p.zurueckziehen == []


def test_verlorener_offener_vorschlag_wird_nicht_als_waise_zurueckgezogen():
    db, rpc = FakeDb([V(0, "offen")], falsch={"video_vorschlag_gepostet"}), FakeRpc()
    z = wb.durchgang(db, rpc)
    assert "todo:withdrawSuggestion" not in rpc.kanaele() and "video_vorschlag_gepostet" not in namen(db)
    assert z["eingestellt"] == 1


# ---------- Zaehler ----------

def test_zaehler_zaehlen_nur_echte_aenderungen():
    db = FakeDb([V(0, "zurueckziehen"), V(1, "angenommen")], falsch={"video_vorschlag_abgehakt"})
    rpc = FakeRpc(vorschlaege=[T(0)])
    z = wb.durchgang(db, rpc)
    assert z == {"eingestellt": 0, "zurueckgezogen": 1, "abgehakt": 0, "entschieden": 0}


# ---------- Rueckweg des fertigen Videos (eigener Notiz-Schluessel) ----------

NOTIZ_GEHEIM = "NOTIZ-schluessel-q7Zx9"
ALT_GEHEIM = "ALT-schluessel-k3Pw2"


class Antwort:
    def __init__(self, rumpf=b'{"ok": true}'):
        self.rumpf = rumpf

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.rumpf


@pytest.fixture
def rueckweg_env(monkeypatch, tmp_path):
    """Notiz-Schluessel, alter Schluessel, Mandant, Anzeige-URL und Merker; Meldungen je Prozess zurueckgesetzt."""
    notiz = tmp_path / "notiz-key"
    notiz.write_text(NOTIZ_GEHEIM + "\n", encoding="utf-8")
    alt = tmp_path / "alt-key"
    alt.write_text(ALT_GEHEIM + "\n", encoding="utf-8")
    stand = tmp_path / "stand" / "rueckweg.json"
    monkeypatch.setenv("WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI", f"  {notiz}  ")
    monkeypatch.setenv("WERKBANK_ROWBOAT_SCHLUESSEL_DATEI", str(alt))
    monkeypatch.setenv("WERKBANK_ROWBOAT_RPC_URL", "http://127.0.0.1:3220/")
    monkeypatch.setenv("WERKBANK_RUECKWEG_MANDANT", "  m-1  ")
    monkeypatch.setenv("MARKETING_ANZEIGE_URL", "  https://anzeige.example.ts.net/  ")
    monkeypatch.setenv("WERKBANK_RUECKWEG_STAND", str(stand))
    monkeypatch.setattr(wb, "_RUECKWEG_GEMELDET", set())
    return {"notiz": notiz, "alt": alt, "stand": stand}


class RueckwegSpion:
    def __init__(self, zaehler=None, kanal=None):
        self.aufrufe, self.zaehler, self.kanal = [], zaehler, kanal

    def __call__(self, db, rpc, merker_pfad, anzeige_url, mandant):
        self.aufrufe.append({"db": db, "merker_pfad": merker_pfad, "anzeige_url": anzeige_url, "mandant": mandant})
        if self.kanal:
            rpc(self.kanal, {"path": "knowledge/Konzepte/X.html"})
        return self.zaehler or {"notizen": 0, "konzepte": 0, "konflikte": 0, "fehler": 0}


@pytest.mark.parametrize("fehlt", ["WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI", "WERKBANK_RUECKWEG_MANDANT"])
@pytest.mark.parametrize("wert", [None, "   "])
def test_rueckweg_aus_ohne_einstellung_ein_log_je_prozess(fehlt, wert, rueckweg_env, monkeypatch, caplog):
    if wert is None:
        monkeypatch.delenv(fehlt)
    else:
        monkeypatch.setenv(fehlt, wert)
    spion = RueckwegSpion()
    monkeypatch.setattr(wb.video_rueckweg, "rueckweg_durchgang", spion)
    urlopen_aufrufe = []
    monkeypatch.setattr(wb.urllib.request, "urlopen", lambda *a, **k: urlopen_aufrufe.append(a) or Antwort())
    with caplog.at_level(logging.INFO, logger="werkbank-bote"):
        assert wb.rueckweg(object()) is None
        assert wb.rueckweg(object()) is None
    assert spion.aufrufe == [] and urlopen_aufrufe == []
    meldungen = [r.getMessage() for r in caplog.records if fehlt in r.getMessage()]
    assert len(meldungen) == 1
    andere = ({"WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI", "WERKBANK_RUECKWEG_MANDANT"} - {fehlt}).pop()
    assert andere not in caplog.text
    assert "m-1" not in caplog.text and NOTIZ_GEHEIM not in caplog.text and str(rueckweg_env["notiz"]) not in caplog.text


def test_rueckweg_bekommt_einstellungen_und_rpc_mit_notiz_schluessel(rueckweg_env, monkeypatch):
    gesehen = []

    def urlopen(anfrage, timeout):
        gesehen.append(dict(url=anfrage.full_url, auth=anfrage.get_header("Authorization"),
                            host=anfrage.get_header("Host"), timeout=timeout, body=anfrage.data))
        return Antwort()

    monkeypatch.setattr(wb.urllib.request, "urlopen", urlopen)
    spion = RueckwegSpion(zaehler={"notizen": 1, "konzepte": 1, "konflikte": 0, "fehler": 0},
                          kanal="workspace:readFile")
    monkeypatch.setattr(wb.video_rueckweg, "rueckweg_durchgang", spion)
    db = object()
    z = wb.rueckweg(db)
    assert z == {"notizen": 1, "konzepte": 1, "konflikte": 0, "fehler": 0}
    assert spion.aufrufe == [{"db": db, "merker_pfad": str(rueckweg_env["stand"]),
                              "anzeige_url": "https://anzeige.example.ts.net", "mandant": "m-1"}]
    assert gesehen == [{"url": "http://127.0.0.1:3220/rpc/workspace:readFile", "auth": f"Bearer {NOTIZ_GEHEIM}",
                        "host": "127.0.0.1:3220", "timeout": 10,
                        "body": b'{"path": "knowledge/Konzepte/X.html"}'}]
    # der bisherige Weg bleibt beim alten Schluessel
    gesehen.clear()
    wb._rpc("todo:get", None)
    assert gesehen[0]["auth"] == f"Bearer {ALT_GEHEIM}"


def test_rueckweg_liest_den_schluessel_jeden_durchgang_neu(rueckweg_env, monkeypatch):
    auth = []
    monkeypatch.setattr(wb.urllib.request, "urlopen",
                        lambda anfrage, timeout: auth.append(anfrage.get_header("Authorization")) or Antwort())
    monkeypatch.setattr(wb.video_rueckweg, "rueckweg_durchgang", RueckwegSpion(kanal="workspace:readFile"))
    wb.rueckweg(object())
    rueckweg_env["notiz"].write_text("NEU-schluessel-2", encoding="utf-8")
    wb.rueckweg(object())
    assert auth == [f"Bearer {NOTIZ_GEHEIM}", "Bearer NEU-schluessel-2"]


def test_rueckweg_merker_vorgabe_im_home(rueckweg_env, monkeypatch):
    monkeypatch.delenv("WERKBANK_RUECKWEG_STAND")
    monkeypatch.delenv("MARKETING_ANZEIGE_URL")
    spion = RueckwegSpion()
    monkeypatch.setattr(wb.video_rueckweg, "rueckweg_durchgang", spion)
    wb.rueckweg(object())
    assert spion.aufrufe[0]["merker_pfad"] == os.path.expanduser("~/.local/state/werkbank-rueckweg.json")
    assert spion.aufrufe[0]["anzeige_url"] == ""


@pytest.mark.parametrize("art", ["fehlt", "leer"])
def test_rueckweg_ohne_lesbaren_schluessel_setzt_aus_ein_log_nur_typname(art, rueckweg_env, monkeypatch, caplog):
    if art == "fehlt":
        rueckweg_env["notiz"].unlink()
    else:
        rueckweg_env["notiz"].write_text("  \n", encoding="utf-8")
    spion = RueckwegSpion()
    monkeypatch.setattr(wb.video_rueckweg, "rueckweg_durchgang", spion)
    with caplog.at_level(logging.INFO, logger="werkbank-bote"):
        assert wb.rueckweg(object()) is None
        assert wb.rueckweg(object()) is None
    assert spion.aufrufe == []
    fehler = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(fehler) == 1
    assert str(rueckweg_env["notiz"]) not in caplog.text and "notiz-key" not in caplog.text
    erwartet = "FileNotFoundError" if art == "fehlt" else "ValueError"
    assert erwartet in fehler[0].getMessage()


def test_takt_rueckweg_wirft_durchgang_bleibt_gleich(rueckweg_env, monkeypatch, caplog):
    class Boese(Exception):
        pass

    def wirft(db=None):
        raise Boese(f"Bearer {NOTIZ_GEHEIM}")

    lebend = [V(0, "wartend"), V(1, "wartend")]
    erwartet = wb.durchgang(FakeDb(lebend), FakeRpc())
    monkeypatch.setattr(wb, "rueckweg", wirft)
    db, rpc = FakeDb(lebend), FakeRpc()
    with caplog.at_level(logging.INFO, logger="werkbank-bote"):
        z = wb.takt(db, rpc)
    assert z == erwartet == {"eingestellt": 2, "zurueckgezogen": 0, "abgehakt": 0, "entschieden": 0}
    assert "Boese" in caplog.text and NOTIZ_GEHEIM not in caplog.text and "Bearer" not in caplog.text


def test_takt_ruft_rueckweg_nach_durchgang_auch_ohne_basis_url(rueckweg_env, monkeypatch):
    monkeypatch.delenv("WERKBANK_UI_BASIS_URL")
    reihenfolge = []
    monkeypatch.setattr(wb, "durchgang", lambda db, rpc: reihenfolge.append("durchgang") or {"x": 1})
    monkeypatch.setattr(wb, "rueckweg", lambda db: reihenfolge.append(("rueckweg", db)) or {})
    db = object()
    assert wb.takt(db, FakeRpc()) == {"x": 1}
    assert reihenfolge == ["durchgang", ("rueckweg", db)]


def test_hauptschleife_nutzt_takt(monkeypatch):
    aufrufe = []
    monkeypatch.setattr(wb, "_logging_einrichten", lambda: None)
    monkeypatch.setattr(wb.signal, "signal", lambda *a: None)
    monkeypatch.setattr(wb, "takt", lambda: aufrufe.append(1) or wb._STOPP.set())
    try:
        assert wb.main() == 0
    finally:
        wb._STOPP.clear()
    assert aufrufe == [1]


class FertigeDb:
    def query_via_docker(self, sql, params=None, container=None, streng=False):
        assert streng and params == {"mandant": "m-1"}
        return [{"id": "abcdef12-0000-0000-0000-000000000000", "mandant": "m-1",
                 "konzept_pfad": "knowledge/Konzepte/Mein Konzept.html", "datei": "clip.mp4", "fassung": 1,
                 "dauer_s": 75, "angelegt_ts": 1765800000.0, "fertig_um": "15.12.2026 10:00"}]


@pytest.mark.parametrize("fehler", ["http", "netz"])
def test_notiz_schluessel_erscheint_nie_im_log(fehler, rueckweg_env, monkeypatch, caplog):
    """Echter rueckweg_durchgang, gescheiterte HTTP-Aufrufe, deren Fehlertext den Schluessel enthaelt."""
    gesendet = []

    def urlopen(anfrage, timeout):
        gesendet.append(anfrage.get_header("Authorization"))
        if fehler == "http":
            raise wb.urllib.error.HTTPError(anfrage.full_url, 401, f"Bearer {NOTIZ_GEHEIM}", {},
                                            io.BytesIO(f"Bearer {NOTIZ_GEHEIM}".encode()))
        raise wb.urllib.error.URLError(f"Bearer {NOTIZ_GEHEIM}")

    monkeypatch.setattr(wb.urllib.request, "urlopen", urlopen)
    with caplog.at_level(logging.DEBUG):
        z = wb.rueckweg(FertigeDb())
    assert gesendet and set(gesendet) == {f"Bearer {NOTIZ_GEHEIM}"}
    assert z is not None and z["fehler"] >= 1 and NOTIZ_GEHEIM not in repr(z)
    erwartet = "HTTPError" if fehler == "http" else "URLError"
    assert erwartet in caplog.text                       # der Fehlerweg wurde wirklich durchlaufen
    alles = caplog.text + " ".join(r.getMessage() for r in caplog.records)
    assert NOTIZ_GEHEIM not in alles and ALT_GEHEIM not in alles


def test_rueckweg_ende_zu_ende_konzept_fehlt_ueber_echtes_rpc(rueckweg_env, monkeypatch, caplog):
    """Echter _rpc und echter rueckweg_durchgang: readFile antwortet wie Rowboat mit HTTP 500 und ENOENT."""
    kanaele = []

    def urlopen(anfrage, timeout):
        kanaele.append(anfrage.full_url.rsplit("/", 1)[-1])
        raise wb.urllib.error.HTTPError(anfrage.full_url, 500, "Internal Server Error", {}, io.BytesIO(ENOENT_RUMPF))

    monkeypatch.setattr(wb.urllib.request, "urlopen", urlopen)
    with caplog.at_level(logging.DEBUG):
        z = wb.rueckweg(FertigeDb())
    assert z == {"notizen": 0, "konzepte": 0, "konflikte": 0, "fehler": 0, "ausgelassen": 1}
    assert kanaele == ["workspace:readFile"]
    assert "Rueckweg abcdef12: Konzept fehlt, ausgelassen" in [r.getMessage() for r in caplog.records]
    assert "ENOENT" not in caplog.text and "geheimnutzer" not in caplog.text
    kanaele.clear()
    assert wb.rueckweg(FertigeDb())["ausgelassen"] == 0 and kanaele == []
