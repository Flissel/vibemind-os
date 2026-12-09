"""Kampagnenkalender fuer den Agenten (17.10.2026): lesen und VORSCHLAGEN - bestaetigt wird im Pult."""
import json
import unittest
from unittest import mock

from spaces.marketing.claw import werkzeuge
from spaces.marketing.claw.tests.test_versand_beauftragen import Rekorder


class Plan(unittest.TestCase):

    def _lauf(self, rekorder, fn, umgebung=None, **kw):
        env = {"MARKETING_API_URL": "http://x:5510", **(umgebung or {})}
        with mock.patch.object(werkzeuge, "_roh_anfrage", rekorder), mock.patch.dict("os.environ", env):
            return fn(**kw)

    def test_vorschlag_geht_an_die_agent_route_mit_agent_key(self):
        rekorder = Rekorder([(200, json.dumps({"id": "p-1", "status": "vorschlag"}))])
        r = self._lauf(rekorder, werkzeuge.plan_vorschlagen, {"MARKETING_AGENT_KEY": "agent-k"},
                       datum="2026-10-22", art="newsletter", titel="Herbst \u2014 Newsletter", firma="vibemind")
        self.assertEqual(r["daten"]["status"], "vorschlag")
        aufruf = rekorder.aufrufe[0]
        self.assertTrue(aufruf["url"].endswith("/api/plan/vorschlag"))
        self.assertEqual(aufruf["kopf"].get("X-Agent-Key"), "agent-k")
        self.assertNotIn("\u2014", json.loads(aufruf["daten"])["titel"])

    def test_lesen(self):
        rekorder = Rekorder([(200, json.dumps({"eintraege": [{"titel": "Herbst", "status": "geplant"}]}))])
        r = self._lauf(rekorder, werkzeuge.plan_lesen, firma="vibemind", tage=14)
        self.assertEqual(r["daten"][0]["titel"], "Herbst")
        self.assertIn("/api/plan?firma=vibemind&tage=14", rekorder.aufrufe[0]["url"])

    def test_leerer_titel_fragt_gar_nicht_erst(self):
        rekorder = Rekorder([])
        r = self._lauf(rekorder, werkzeuge.plan_vorschlagen, datum="2026-10-22", art="post", titel="  ")
        self.assertFalse(r["ok"])
        self.assertEqual(rekorder.aufrufe, [])

    def test_am_sidecar_angemeldet(self):
        from spaces.marketing.claw import server
        self.assertTrue({"plan_lesen", "plan_vorschlagen"} <= {fn.__name__ for fn in server.WERKZEUGE})


NEU = ["kampagne_vorschlagen", "kampagne_ausschreiben", "kampagne_lesen", "zielgruppe_zaehlen"]
ZU_SPAET = (409, json.dumps({"detail": "Kampagne ist nicht in Planung"}))


class Kampagnen(unittest.TestCase):
    """Kampagnenplan Stufe 1 (08.12.2026): anlegen, ausschreiben, lesen, Zielgruppe zaehlen; `firma` freiwillig."""

    def _lauf(self, antworten, fn, **kw):
        rekorder = Rekorder(antworten)
        env = {"MARKETING_API_URL": "http://x:5510", "MARKETING_AGENT_KEY": "agent-k"}
        with mock.patch.object(werkzeuge, "_roh_anfrage", rekorder), mock.patch.dict("os.environ", env):
            return fn(**kw), rekorder.aufrufe

    def _nutzlast(self, aufruf):
        return json.loads(aufruf["daten"])

    # --- kampagne_vorschlagen ---------------------------------------------------------------------------------

    def test_vorschlagen_legt_ueber_die_agent_route_an(self):
        r, aufrufe = self._lauf([(200, json.dumps({"id": "k-1", "status": "in_planung"}))],
                                werkzeuge.kampagne_vorschlagen, name="Winteraktion – Auftakt",
                                wunsch="Bitte ruhig – nicht laut", von="2027-01-05", bis="2027-01-30",
                                ziel="Neue Kontakte — im Winter", kernbotschaft="Kurz – klar",
                                anlass="Jahresanfang – neu", firma="beispiel")
        self.assertTrue(r["ok"])
        self.assertEqual(r["daten"], {"id": "k-1", "status": "in_planung"})
        self.assertEqual(len(aufrufe), 1)
        self.assertEqual(aufrufe[0]["url"], "http://x:5510/api/plan/kampagnen")
        self.assertEqual(aufrufe[0]["kopf"].get("X-Agent-Key"), "agent-k")
        n = self._nutzlast(aufrufe[0])
        for feld in ("name", "ziel", "kernbotschaft", "anlass"):
            self.assertNotIn("–", n[feld], feld)
            self.assertNotIn("—", n[feld], feld)
        self.assertEqual(n["name"], "Winteraktion - Auftakt")
        self.assertEqual(n["wunsch"], "Bitte ruhig – nicht laut")   # Worte des Menschen, unveraendert
        self.assertEqual((n["firma"], n["von"], n["bis"]), ("beispiel", "2027-01-05", "2027-01-30"))
        self.assertEqual((n["zielgruppe"], n["art"]), ("oeffentlich", "alle"))

    def test_vorschlagen_ohne_namen_fragt_gar_nicht_erst(self):
        r, aufrufe = self._lauf([], werkzeuge.kampagne_vorschlagen, name="  ", wunsch="etwas",
                                von="2027-01-05", bis="2027-01-30")
        self.assertFalse(r["ok"])
        self.assertTrue(r["fehler"])
        self.assertEqual(aufrufe, [])

    def test_vorschlagen_listen_als_text_oder_liste_gleich(self):
        """Review Focus 3: der Agent gibt Listen oft als Text."""
        antwort = (200, json.dumps({"id": "k-1", "status": "in_planung"}))
        grund = dict(name="Winteraktion", wunsch="", von="2027-01-05", bis="2027-01-30", zielgruppe="sales")
        _, als_text = self._lauf([antwort], werkzeuge.kampagne_vorschlagen, **grund,
                                 kanaele="newsletter, video", stufen="contacted,replied")
        _, als_liste = self._lauf([antwort], werkzeuge.kampagne_vorschlagen, **grund,
                                  kanaele=["newsletter", "video"], stufen=["contacted", "replied"])
        text, liste = self._nutzlast(als_text[0]), self._nutzlast(als_liste[0])
        self.assertEqual(text, liste)
        self.assertEqual(text["kanaele"], ["newsletter", "video"])
        self.assertEqual(text["stufen"], ["contacted", "replied"])

    # --- kampagne_ausschreiben --------------------------------------------------------------------------------

    def test_ausschreiben_schickt_nur_was_angegeben_ist(self):
        r, aufrufe = self._lauf([(200, json.dumps({"status": "in_planung"}))], werkzeuge.kampagne_ausschreiben,
                                kampagne="k-1", kernbotschaft="X")
        self.assertTrue(r["ok"])
        self.assertEqual(aufrufe[0]["url"], "http://x:5510/api/plan/kampagnen/k-1/ausschreiben")
        self.assertEqual(aufrufe[0]["kopf"].get("X-Agent-Key"), "agent-k")
        self.assertEqual(self._nutzlast(aufrufe[0]), {"kernbotschaft": "X"})

    def test_ausschreiben_alles_mit_firma_und_hausstil(self):
        _, aufrufe = self._lauf([(200, json.dumps({"status": "in_planung"}))], werkzeuge.kampagne_ausschreiben,
                                kampagne="k-1", kernbotschaft="Kurz – klar", anlass="Neujahr — frisch",
                                kanaele="newsletter, video", ziel="Mehr – Gespraeche",
                                stufen="contacted,replied", art="person", firma="beispiel")
        n = self._nutzlast(aufrufe[0])
        self.assertEqual(n, {"kernbotschaft": "Kurz - klar", "anlass": "Neujahr - frisch",
                             "kanaele": ["newsletter", "video"], "ziel": "Mehr - Gespraeche",
                             "stufen": ["contacted", "replied"], "art": "person", "firma": "beispiel"})

    def test_ausschreiben_listen_als_text_oder_liste_gleich(self):
        antwort = (200, json.dumps({"status": "in_planung"}))
        _, als_text = self._lauf([antwort], werkzeuge.kampagne_ausschreiben, kampagne="k-1",
                                 kanaele="newsletter, video", stufen="contacted,replied")
        _, als_liste = self._lauf([antwort], werkzeuge.kampagne_ausschreiben, kampagne="k-1",
                                  kanaele=["newsletter", "video"], stufen=["contacted", "replied"])
        self.assertEqual(self._nutzlast(als_text[0]), self._nutzlast(als_liste[0]))
        self.assertEqual(self._nutzlast(als_text[0]),
                         {"kanaele": ["newsletter", "video"], "stufen": ["contacted", "replied"]})

    def test_ausschreiben_ohne_angaben_fragt_gar_nicht_erst(self):
        r, aufrufe = self._lauf([], werkzeuge.kampagne_ausschreiben, kampagne="k-1", firma="beispiel")
        self.assertFalse(r["ok"])
        self.assertEqual(aufrufe, [])

    def test_ausschreiben_zu_spaet_liefert_den_satz(self):
        """Review Focus 4: ein Mensch hat schon entschieden."""
        r, _ = self._lauf([ZU_SPAET], werkzeuge.kampagne_ausschreiben, kampagne="k-1", kernbotschaft="X")
        self.assertFalse(r["ok"])
        self.assertIn("Kampagne ist nicht in Planung", r["fehler"])

    def test_geplant_zu_spaet_liefert_den_satz(self):
        r, _ = self._lauf([ZU_SPAET], werkzeuge.kampagne_geplant, kampagne="k-1")
        self.assertFalse(r["ok"])
        self.assertIn("Kampagne ist nicht in Planung", r["fehler"])

    def test_beitrag_zu_spaet_liefert_den_satz(self):
        """B7: die API gibt beim Beitrag jetzt 409; das Werkzeug liefert ok False mit dem Satz."""
        vorbei = (409, json.dumps({"detail": "Kampagne ist abgeschlossen oder abgesagt"}))
        r, _ = self._lauf([vorbei], werkzeuge.kampagne_beitrag_vorschlagen, kampagne="k-1", datum="2027-01-10",
                          art="post", titel="Auftakt")
        self.assertFalse(r["ok"])
        self.assertIn("Kampagne ist abgeschlossen oder abgesagt", r["fehler"])

    # --- kampagne_lesen und zielgruppe_zaehlen ----------------------------------------------------------------

    def test_lesen(self):
        kampagne = {"id": "k-1", "name": "Winteraktion", "beitraege": [{"titel": "Auftakt"}]}
        r, aufrufe = self._lauf([(200, json.dumps({"kampagne": kampagne}))], werkzeuge.kampagne_lesen,
                                kampagne="k-1")
        self.assertTrue(r["ok"])
        self.assertEqual(r["daten"], kampagne)
        self.assertEqual(aufrufe[0]["url"], "http://x:5510/api/plan/kampagnen/k-1")
        self.assertIsNone(aufrufe[0]["daten"])
        self.assertEqual(aufrufe[0]["kopf"].get("X-Agent-Key"), "agent-k")

    def test_lesen_mit_firma(self):
        _, aufrufe = self._lauf([(200, json.dumps({"kampagne": {}}))], werkzeuge.kampagne_lesen,
                                kampagne="k-1", firma="beispiel")
        self.assertEqual(aufrufe[0]["url"], "http://x:5510/api/plan/kampagnen/k-1?firma=beispiel")

    def test_zielgruppe_zaehlen(self):
        zahlen = {"kontakte": 12, "newsletter_hoechstens": 7, "ohne_einwilligung": 5}
        r, aufrufe = self._lauf([(200, json.dumps(zahlen))], werkzeuge.zielgruppe_zaehlen,
                                firma="beispiel", stufen="contacted, replied", art="person")
        self.assertTrue(r["ok"])
        self.assertEqual(r["daten"], zahlen)
        self.assertIsNone(aufrufe[0]["daten"])
        self.assertEqual(aufrufe[0]["kopf"].get("X-Agent-Key"), "agent-k")
        self.assertEqual(aufrufe[0]["url"],
                         "http://x:5510/api/plan/kampagnen/zielgruppe?firma=beispiel&stufen=contacted,replied&art=person")

    def test_zielgruppe_zaehlen_liste_wie_text_und_vorgaben(self):
        antwort = (200, json.dumps({"kontakte": 0}))
        _, als_liste = self._lauf([antwort], werkzeuge.zielgruppe_zaehlen, firma="beispiel",
                                  stufen=["contacted", "replied"], art="person")
        _, als_text = self._lauf([antwort], werkzeuge.zielgruppe_zaehlen, firma="beispiel",
                                 stufen="contacted,replied", art="person")
        self.assertEqual(als_liste[0]["url"], als_text[0]["url"])
        _, vorgabe = self._lauf([antwort], werkzeuge.zielgruppe_zaehlen)
        self.assertEqual(vorgabe[0]["url"],
                         "http://x:5510/api/plan/kampagnen/zielgruppe?firma=vibemind&stufen=&art=alle")

    # --- firma an den vorhandenen Werkzeugen --------------------------------------------------------------------

    def test_ohne_firma_genau_wie_bisher(self):
        _, offen = self._lauf([(200, json.dumps({"kampagnen": []}))], werkzeuge.kampagnen_offen)
        self.assertEqual(offen[0]["url"], "http://x:5510/api/plan/kampagnen?status=in_planung")
        self.assertIsNone(offen[0]["daten"])
        _, beitrag = self._lauf([(200, json.dumps({"id": "b-1", "status": "vorschlag"}))],
                                werkzeuge.kampagne_beitrag_vorschlagen, kampagne="k-1", datum="2027-01-10",
                                art="post", titel="Auftakt")
        self.assertEqual(beitrag[0]["url"], "http://x:5510/api/plan/kampagnen/k-1/beitrag")
        self.assertEqual(beitrag[0]["daten"], json.dumps(
            {"datum": "2027-01-10", "art": "post", "titel": "Auftakt", "notiz": ""}).encode("utf-8"))
        _, geplant = self._lauf([(200, json.dumps({"status": "vorschlag"}))], werkzeuge.kampagne_geplant,
                                kampagne="k-1")
        self.assertEqual(geplant[0]["url"], "http://x:5510/api/plan/kampagnen/k-1/geplant")
        self.assertEqual(geplant[0]["daten"], b"{}")

    def test_mit_firma(self):
        _, offen = self._lauf([(200, json.dumps({"kampagnen": []}))], werkzeuge.kampagnen_offen, firma="beispiel")
        self.assertEqual(offen[0]["url"], "http://x:5510/api/plan/kampagnen?status=in_planung&firma=beispiel")
        _, beitrag = self._lauf([(200, json.dumps({"id": "b-1", "status": "vorschlag"}))],
                                werkzeuge.kampagne_beitrag_vorschlagen, kampagne="k-1", datum="2027-01-10",
                                art="sales", titel="Nachfassen", firma="beispiel")
        self.assertEqual(self._nutzlast(beitrag[0])["firma"], "beispiel")
        _, geplant = self._lauf([(200, json.dumps({"status": "vorschlag"}))], werkzeuge.kampagne_geplant,
                                kampagne="k-1", firma="beispiel")
        self.assertEqual(self._nutzlast(geplant[0]), {"firma": "beispiel"})
        _, aus = self._lauf([(200, json.dumps({"status": "in_planung"}))], werkzeuge.kampagne_ausschreiben,
                            kampagne="k-1", anlass="Neujahr", firma="beispiel")
        self.assertEqual(self._nutzlast(aus[0]), {"anlass": "Neujahr", "firma": "beispiel"})

    # --- Anmeldung, Freigabeliste, Docstrings -------------------------------------------------------------------

    def test_direkt_hinter_kampagne_geplant_angemeldet(self):
        import pathlib
        from spaces.marketing.claw import server
        namen = [fn.__name__ for fn in server.WERKZEUGE]
        i = namen.index("kampagne_geplant")
        self.assertEqual(namen[i + 1:i + 5], NEU)
        mcp = json.loads((pathlib.Path(werkzeuge.__file__).parent / "shim" / "marketing-mcp.json")
                         .read_text(encoding="utf-8"))["allowedTools"]
        j = mcp.index("mcp__marketing__kampagne_geplant")
        self.assertEqual(mcp[j + 1:j + 5], [f"mcp__marketing__{n}" for n in NEU])

    def test_kein_werkzeug_fuer_das_ja_eines_menschen(self):
        from spaces.marketing.claw import server
        for fn in server.WERKZEUGE:
            for wort in ("bestaetig", "entscheid", "ablehn", "absag", "loesch"):
                self.assertNotIn(wort, fn.__name__)

    def test_docstrings(self):
        self.assertIn("Kampagnen-Arbeiter", werkzeuge.kampagne_vorschlagen.__doc__)
        self.assertIn("versendet nichts", werkzeuge.kampagne_vorschlagen.__doc__)
        self.assertIn("sales", werkzeuge.kampagne_beitrag_vorschlagen.__doc__)
        self.assertIn("Ja eines Menschen", werkzeuge.kampagne_geplant.__doc__)
        self.assertIn("Archivierte", werkzeuge.zielgruppe_zaehlen.__doc__)
        self.assertIn("geschaeftsfakten", werkzeuge.zielgruppe_zaehlen.__doc__)
        self.assertIn("wunsch", werkzeuge.kampagnen_offen.__doc__)
        self.assertIn("kampagne_lesen", werkzeuge.kampagne_ausschreiben.__doc__)
        self.assertIn("firma: freiwillig", werkzeuge.kampagne_ausschreiben.__doc__)
