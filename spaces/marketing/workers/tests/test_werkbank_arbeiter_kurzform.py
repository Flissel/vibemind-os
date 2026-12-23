"""Kurzform (Stufe B): ein Reel aus dem Konzept in einem Aufruf an die Werkbank-API, ohne Modell."""
from spaces.marketing.workers.werkbank_api import WerkbankApi

AID = "0123abcd-1111-4222-8333-444455556666"


def test_client_kurzform_schickt_gliederung_und_szenen_in_einem_aufruf():
    api = WerkbankApi("https://vm", "k")
    gerufen = []

    def anfrage(methode, pfad, daten=None):
        gerufen.append((methode, pfad, daten))
        return {"szenen": 2}

    api._anfrage = anfrage
    g = {"titel": "T", "stufen": [{"name": "Kurzvideo", "szenen": [{"kurz": "a"}, {"kurz": "b"}]}]}
    s = [{"kurz": "a", "sprechtext": "Eins.", "bild": {"schritte": []}, "vorgabe": []}] * 2
    assert api.kurzform(AID, g, s) == 2
    assert gerufen == [("POST", f"/{AID}/kurzform", {"gliederung": g, "szenen": s})]
