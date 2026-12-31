"""Stimmen des ElevenLabs-Kontos: seitenweise lesen, feste Form, Fehler ohne Schluessel. Nie ein echter Aufruf: jeder
Test uebergibt `oeffnen`; wer es vergisst, trifft die Sperre unten und wird rot."""
import http.client
import io
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request

import pytest

from spaces.marketing.workers import konto_stimmen as ks


class NetzGesperrt(Exception):
    """Kein OSError: die Sperre darf nicht zu einem KontoFehler werden und still einen Test gruen machen."""


@pytest.fixture(autouse=True)
def kein_netz_kein_schluessel(monkeypatch):
    """Sicherung: der wirkliche Netzzugriff (Vorgabe fuer `oeffnen`) scheitert sofort, der Weg ueber die .env liest
    keine Datei, und ein Schluessel aus der Umgebung des Rechners ist im Test nicht da."""
    def gesperrt(*a, **k):
        raise NetzGesperrt("Test ohne oeffnen: kein Netz")
    monkeypatch.setattr(ks.urllib.request, "urlopen", gesperrt)
    monkeypatch.setattr(ks.video_stimme, "_schluessel_laden",
                        lambda: bool(os.environ.get("ELEVENLABS_API_KEY", "").strip()))
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)


class Antwort(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def seiten(*antworten):
    """Nachgebautes oeffnen: liefert die Antworten der Reihe nach (die letzte immer wieder) und zeichnet Adresse,
    Methode, Kopf und Zeitlimit auf. Eine Antwort ist ein dict (wird JSON), bytes oder eine Ausnahme."""
    gesehen = []

    def oeffnen(anfrage, timeout):
        gesehen.append({"url": anfrage.full_url, "methode": anfrage.get_method(),
                        "kopf": dict(anfrage.header_items()), "timeout": timeout})
        a = antworten[min(len(gesehen), len(antworten)) - 1]
        if isinstance(a, Exception):
            raise a
        return Antwort(a if isinstance(a, bytes) else json.dumps(a).encode("utf-8"))
    return oeffnen, gesehen


def stimme(kennung, name="Stimme", **mehr):
    return {"voice_id": kennung, "name": name, "category": "premade", **mehr}


def abfrage(url: str) -> dict:
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))


def test_zwei_seiten():
    lang = "N" * 80
    oeffnen, gesehen = seiten(
        {"voices": [stimme("StimmeEins001", "Erzaehlerin", labels={"language": "de", "accent": "x"},
                           preview_url="https://probe.example/eins.mp3"),
                    stimme("StimmeZwei002", lang, category="cloned",
                           verified_languages=[{"language": "en", "model_id": "m"}, {"language": "de"}])],
         "has_more": True, "next_page_token": "tok-2"},
        {"voices": [stimme("StimmeDrei003", "Drei", category="generated")], "has_more": False})
    ergebnis = ks.liste(oeffnen, schluessel="geheim-123")
    assert ergebnis == [
        {"kennung": "StimmeEins001", "name": "Erzaehlerin", "art": "premade", "sprache": "de",
         "probe": "https://probe.example/eins.mp3"},
        {"kennung": "StimmeZwei002", "name": "N" * 60, "art": "cloned", "sprache": "en", "probe": ""},
        {"kennung": "StimmeDrei003", "name": "Drei", "art": "generated", "sprache": "", "probe": ""},
    ]
    assert len(gesehen) == 2
    for g in gesehen:
        assert g["url"].startswith(ks.ADRESSE + "?") and g["methode"] == "GET" and g["timeout"] == ks.ZEIT_S
        assert g["kopf"]["Xi-api-key"] == "geheim-123"
    assert abfrage(gesehen[0]["url"]) == {"page_size": str(ks.SEITE)}
    assert abfrage(gesehen[1]["url"]) == {"page_size": str(ks.SEITE), "next_page_token": "tok-2"}
    assert "geheim-123" not in gesehen[0]["url"] and "geheim-123" not in gesehen[1]["url"]


def test_schluessel_aus_der_umgebung(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "geheim-123")
    oeffnen, gesehen = seiten({"voices": [stimme("StimmeEins001")], "has_more": False})
    assert ks.kennungen(ks.liste(oeffnen)) == {"StimmeEins001"}
    assert gesehen[0]["kopf"]["Xi-api-key"] == "geheim-123"


def test_probe_fehlt_leer():
    oeffnen, _ = seiten({"voices": [stimme("StimmeEins001"), stimme("StimmeZwei002", preview_url=None),
                                    stimme("StimmeDrei003", preview_url="http://probe.example/x.mp3"),
                                    stimme("StimmeVier004", preview_url=42),
                                    stimme("StimmeFuenf05", preview_url="https://probe.example/mit leer.mp3"),
                                    stimme("StimmeSechs06", preview_url="https://" + "p" * 500)],
                         "has_more": False})
    assert [s["probe"] for s in ks.liste(oeffnen, schluessel="geheim-123")] == [""] * 6


def test_kaputte_angaben_werden_leer():
    """Falsch getypte Felder je Stimme: leere Angaben, die Liste scheitert nicht. Ueberlange Art und Sprache werden
    auf die Grenze der Datenbank gekuerzt (40), damit eine Stimme nie die ganze Meldung kippt."""
    oeffnen, _ = seiten({"voices": [{"voice_id": "StimmeEins001", "name": 7, "category": ["x"], "labels": "de",
                                     "verified_languages": "en"},
                                    {"voice_id": "StimmeZwei002", "name": "  Zwei  ", "category": "a" * 50,
                                     "labels": {"language": 3},
                                     "verified_languages": ["x", {"language": ""}, {"language": "fr" * 30}]}],
                         "has_more": False})
    assert ks.liste(oeffnen, schluessel="geheim-123") == [
        {"kennung": "StimmeEins001", "name": "", "art": "", "sprache": "", "probe": ""},
        {"kennung": "StimmeZwei002", "name": "Zwei", "art": "a" * 40, "sprache": ("fr" * 30)[:40], "probe": ""},
    ]


def test_ohne_kennung_faellt_weg():
    oeffnen, _ = seiten({"voices": ["kaputt", None, {"name": "ohne"}, stimme(""), stimme("kurz7"),
                                    stimme(12345678), stimme("mit-strich-123"), stimme("x" * 65),
                                    stimme("StimmeGut0001")],
                         "has_more": False})
    assert ks.kennungen(ks.liste(oeffnen, schluessel="geheim-123")) == {"StimmeGut0001"}


def test_doppelte_einmal():
    oeffnen, _ = seiten({"voices": [stimme("StimmeEins001", "Erste"), stimme("StimmeEins001", "Zweite")],
                         "has_more": True, "next_page_token": "t2"},
                        {"voices": [stimme("StimmeEins001", "Dritte"), stimme("StimmeZwei002")], "has_more": False})
    ergebnis = ks.liste(oeffnen, schluessel="geheim-123")
    assert [(s["kennung"], s["name"]) for s in ergebnis] == [("StimmeEins001", "Erste"), ("StimmeZwei002", "Stimme")]


def test_hoechstens_500():
    zaehler = iter(range(10_000))

    def seite():
        return {"voices": [stimme(f"Stimme{next(zaehler):06d}") for _ in range(ks.SEITE)],
                "has_more": True, "next_page_token": "weiter"}
    oeffnen, gesehen = seiten(*[seite() for _ in range(8)])
    ergebnis = ks.liste(oeffnen, schluessel="geheim-123")
    assert len(ergebnis) == ks.HOECHSTENS == 500
    assert len(gesehen) == 5                        # danach wird keine Seite mehr geholt
    assert len(ks.kennungen(ergebnis)) == 500


def test_hoechstens_10_seiten():
    oeffnen, gesehen = seiten(*[{"voices": [stimme(f"StimmeSeite{i:03d}")], "has_more": True,
                                 "next_page_token": f"t{i + 1}"} for i in range(15)])
    assert len(ks.liste(oeffnen, schluessel="geheim-123")) == 10
    assert len(gesehen) == 10


def test_mehr_ohne_token_endet():
    oeffnen, gesehen = seiten({"voices": [stimme("StimmeEins001")], "has_more": True},
                              {"voices": [stimme("StimmeZwei002")], "has_more": False})
    assert ks.kennungen(ks.liste(oeffnen, schluessel="geheim-123")) == {"StimmeEins001"}
    assert len(gesehen) == 1


def test_kein_schluessel_fehler():
    oeffnen, gesehen = seiten({"voices": [], "has_more": False})
    with pytest.raises(ks.KontoFehler, match="Schluessel"):
        ks.liste(oeffnen)
    with pytest.raises(ks.KontoFehler, match="Schluessel"):
        ks.liste(oeffnen, schluessel="   ")
    assert gesehen == []


def test_http_401_fehler_ohne_schluessel_im_text(caplog):
    caplog.set_level(logging.DEBUG)
    fehler = urllib.error.HTTPError(ks.ADRESSE, 401, "Unauthorized", {}, None)
    oeffnen, _ = seiten(fehler)
    with pytest.raises(ks.KontoFehler) as e:
        ks.liste(oeffnen, schluessel="geheim-123")
    assert "401" in str(e.value)
    assert "geheim-123" not in str(e.value) and "geheim-123" not in caplog.text
    assert e.value.__cause__ is None and e.value.__suppress_context__


def test_http_fehler_auf_der_zweiten_seite_kippt_die_liste():
    oeffnen, _ = seiten({"voices": [stimme("StimmeEins001")], "has_more": True, "next_page_token": "t2"},
                        urllib.error.HTTPError(ks.ADRESSE, 500, "Server", {}, None))
    with pytest.raises(ks.KontoFehler, match="500"):
        ks.liste(oeffnen, schluessel="geheim-123")


def test_nicht_erreichbar_fehler():
    oeffnen, _ = seiten(TimeoutError("zu lange"))
    with pytest.raises(ks.KontoFehler, match="TimeoutError"):
        ks.liste(oeffnen, schluessel="geheim-123")


def test_kein_json_fehler():
    oeffnen, _ = seiten(b"<html>kein json</html>")
    with pytest.raises(ks.KontoFehler, match="JSON"):
        ks.liste(oeffnen, schluessel="geheim-123")


@pytest.mark.parametrize("antwort", [{"voices": "keine"}, {"has_more": False}, [1, 2], "text"])
def test_voices_keine_liste_fehler(antwort):
    oeffnen, _ = seiten(antwort)
    with pytest.raises(ks.KontoFehler, match="Stimmenliste"):
        ks.liste(oeffnen, schluessel="geheim-123")


def test_kennungen():
    assert ks.kennungen([]) == frozenset()
    menge = ks.kennungen([{"kennung": "StimmeEins001", "name": "a"}, {"kennung": "StimmeEins001"},
                          {"kennung": "StimmeZwei002"}, {"name": "ohne"}, {"kennung": 5}, {"kennung": "kurz"},
                          "kaputt"])
    assert menge == frozenset({"StimmeEins001", "StimmeZwei002"}) and isinstance(menge, frozenset)


@pytest.mark.parametrize("schluessel", ["geheim\n123", "geheim-123€", "geh eim", "geheim\x00", "äbc-123"])
def test_schluessel_mit_falschen_zeichen_fehler(schluessel, caplog):
    """Fix-Welle (c): der Schluessel wird vor der Anfrage gegen ^[\\x21-\\x7e]+$ geprueft; der Fehler nennt den Wert
    nicht, auch nicht in __cause__ oder __context__, und es geht keine Anfrage hinaus."""
    caplog.set_level(logging.DEBUG)
    oeffnen, gesehen = seiten({"voices": [], "has_more": False})
    with pytest.raises(ks.KontoFehler, match="Schluessel") as e:
        ks.liste(oeffnen, schluessel=schluessel)
    assert gesehen == []
    teil = schluessel.strip()[:6]
    assert teil not in str(e.value) and schluessel not in str(e.value) and teil not in caplog.text
    assert e.value.__cause__ is None and e.value.__context__ is None


def test_schluessel_aus_der_umgebung_mit_falschen_zeichen(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "geheim€123")
    oeffnen, gesehen = seiten({"voices": [], "has_more": False})
    with pytest.raises(ks.KontoFehler) as e:
        ks.liste(oeffnen)
    assert gesehen == [] and "geheim" not in str(e.value)


def test_weiterleitung_traegt_den_schluessel_nicht():
    """Der Schluessel steht nur im Kopf, der bei einer Weiterleitung nicht mitgeht (add_unredirected_header)."""
    anfragen = []

    def oeffnen(anfrage, timeout):
        anfragen.append(anfrage)
        return Antwort(json.dumps({"voices": [], "has_more": False}).encode())
    ks.liste(oeffnen, schluessel="geheim-123")
    anfrage = anfragen[0]
    assert anfrage.unredirected_hdrs.get("Xi-api-key") == "geheim-123"
    assert all(k.lower() != "xi-api-key" for k in anfrage.headers)
    weiter = urllib.request.HTTPRedirectHandler().redirect_request(
        anfrage, io.BytesIO(), 302, "Found", {}, "https://anders.example/v2/voices")
    assert weiter is not None
    assert all(k.lower() != "xi-api-key" for k, _ in weiter.header_items())
    assert "geheim-123" not in repr(weiter.header_items())


@pytest.mark.parametrize("fehler", [http.client.IncompleteRead(b"geheim-123"), http.client.BadStatusLine("geheim-123"),
                                    ValueError("geheim-123"), UnicodeEncodeError("latin-1", "geheim-123", 0, 1, "x")])
def test_fehler_beim_senden_wird_kontofehler(fehler, caplog):
    """Fix-Welle (c): http.client.HTTPException und ValueError beim Senden werden KontoFehler, ohne den Text der
    Ursache und ohne Kette."""
    caplog.set_level(logging.DEBUG)
    oeffnen, _ = seiten(fehler)
    with pytest.raises(ks.KontoFehler) as e:
        ks.liste(oeffnen, schluessel="geheim-123")
    assert type(fehler).__name__ in str(e.value)
    assert "geheim-123" not in str(e.value) and "geheim-123" not in caplog.text
    assert e.value.__cause__ is None and e.value.__suppress_context__


def test_fremde_texte_ohne_steuerzeichen():
    """Fix-Welle (d): Steuerzeichen (Cc) und einzelne Ersatzzeichen (Cs) fallen aus Name, Art und Sprache; eine Stimme
    mit NUL im Namen kippt die Meldung nicht mehr (die Liste laesst sich als UTF-8 senden)."""
    oeffnen, _ = seiten({"voices": [
        stimme("StimmeEins001", "An\x00na\u0007 \ud800Ost", category="pre\x1bmade\udfff",
               labels={"language": "d\x7fe\ud83d"}),
        stimme("StimmeZwei002", "Zwölf été", category="cloned", labels={"language": "fr"})],
        "has_more": False})
    ergebnis = ks.liste(oeffnen, schluessel="geheim-123")
    assert ergebnis == [
        {"kennung": "StimmeEins001", "name": "Anna Ost", "art": "premade", "sprache": "de", "probe": ""},
        {"kennung": "StimmeZwei002", "name": "Zwölf été", "art": "cloned", "sprache": "fr", "probe": ""},
    ]
    json.dumps({"stimmen": ergebnis}, ensure_ascii=False).encode("utf-8")


def test_probe_nur_druckbares_ascii():
    oeffnen, _ = seiten({"voices": [stimme("StimmeEins001", preview_url="https://probe.example/ä.mp3"),
                                    stimme("StimmeZwei002", preview_url="https://probe.example/a\x00b.mp3"),
                                    stimme("StimmeDrei003", preview_url="https://probe.example/a\ud800.mp3"),
                                    stimme("StimmeVier004", preview_url="https://probe.example/gut.mp3?x=1&y=%20")],
                         "has_more": False})
    assert [s["probe"] for s in ks.liste(oeffnen, schluessel="geheim-123")] == [
        "", "", "", "https://probe.example/gut.mp3?x=1&y=%20"]


def test_sperre_greift():
    """Die Sicherung selbst: ohne `oeffnen` geht nichts nach aussen, der Test scheitert laut."""
    with pytest.raises(NetzGesperrt):
        ks.liste(schluessel="geheim-123")


def test_deutsche_fertige_nur_premade_mit_deutsch():
    """`liste` nennt je Stimme nur eine Sprache; hier zaehlt jede, fuer die der Anbieter die Stimme ausweist."""
    oeffnen, gesehen = seiten(
        {"voices": [stimme("StimmeEins001", labels={"language": "en"},
                           verified_languages=[{"language": "en"}, {"language": "de", "locale": "de-DE"}]),
                    stimme("StimmeZwei002", labels={"language": "en"}),
                    stimme("StimmeDrei003", labels={"language": "de"}, category="cloned"),
                    stimme("StimmeVier004", verified_languages=[{"language": "de"}], category="professional"),
                    {**stimme("StimmeFuenf05", labels={"language": "de"}), "category": None}, "kaputt",
                    stimme("StimmeSechs06", labels="de", verified_languages=["de", None])],
         "has_more": True, "next_page_token": "weiter"},
        {"voices": [stimme("StimmeSieben7", labels={"language": "de"})], "has_more": False})
    assert ks.deutsche_fertige(oeffnen, "k") == {"StimmeEins001", "StimmeSieben7"}
    assert len(gesehen) == 2


def test_deutsche_fertige_scheitert_wie_die_liste():
    oeffnen, _ = seiten(OSError("weg"))
    with pytest.raises(ks.KontoFehler):
        ks.deutsche_fertige(oeffnen, "k")
    with pytest.raises(ks.KontoFehler):
        ks.deutsche_fertige()
