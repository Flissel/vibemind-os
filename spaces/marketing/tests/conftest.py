"""Gemeinsame pytest-Einstellungen der Marketing-Tests."""


def pytest_configure(config):
    # Tests mit echtem headless Chromium (z. B. Pruefbild-Rauchtest); ohne Chromium ueberspringen sie sich selbst.
    config.addinivalue_line("markers", "browser: braucht ein echtes headless Chromium (Playwright)")


import sys  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _collage_fehler_vergessen():
    """seite_mail_dienst merkt Inhaltsfehler und Pruefungen je (Inhalt, Fassung) im Prozess - jeder Test beginnt
    ohne."""
    def leeren():
        dienst = sys.modules.get("spaces.marketing.api.seite_mail_dienst")
        if dienst is not None:
            dienst._fehler.clear()
            dienst._pruefungen.clear()
    leeren()
    yield
    leeren()


@pytest.fixture(autouse=True)
def _keine_uebergaben_aus_sales(monkeypatch):
    """Jede Oberflaechen-Seite liest einmal die offenen Uebergaben aus Sales (Menuezahl, Plan 04.12.). Ohne diese
    Attrappe verbraucht der Lesezugriff vorbereitete Antworten gefaelschter Datenbanken anderer Tests. Tests der
    Uebergaben setzen daten.uebergaben selbst."""
    from spaces.marketing.api.oberflaeche import daten
    monkeypatch.setattr(daten, "uebergaben", lambda mandant: {"uebergaben": [], "ohne_firma": 0,
                                                             "nicht_eingerichtet": 0})


@pytest.fixture(autouse=True)
def _keine_markenliste_aus_der_db(monkeypatch):
    """Der Reiter "Diese Marke" liest bei jedem Aufruf die Liste aller Marken (Zahl am Reiter "Alle Marken",
    09.12.). Ohne diese Attrappe laeuft jeder Seitentest der Marke nur den Fehlerweg und mit einem Schluessel in der
    Umgebung gegen eine echte Datenbank. Tests der Liste setzen daten.marken_alle selbst."""
    from spaces.marketing.api.oberflaeche import daten
    monkeypatch.setattr(daten, "marken_alle", lambda: [])


@pytest.fixture(autouse=True)
def _keine_unterlagen_aus_der_db(monkeypatch):
    """Der Reiter "Diese Marke" liest bei jedem Aufruf die Unterlagen der Marke (Abschnitt "Unterlagen", 09.12.).
    Ohne diese Attrappe liefe jeder Seitentest der Marke gegen die Pult-Funktion. Tests der Unterlagen setzen
    daten.marke_unterlagen selbst."""
    from spaces.marketing.api.oberflaeche import daten
    monkeypatch.setattr(daten, "marke_unterlagen", lambda mandant: {
        "eingerichtet": True, "unterlagen": [],
        "grenzen": {"groesse": 10485760, "text": 200000, "je_marke": 50, "je_lauf": 5}})


@pytest.fixture(autouse=True)
def _kein_stilprofil_aus_der_db(monkeypatch):
    """Der Abschnitt "Unterlagen" liest seit 10.12. dazu das Stilprofil der Marke (stil_daten.stil, ein zweiter
    Aufruf der Unterlagen-Route). Ohne diese Attrappe liefe jeder Seitentest der Marke gegen die Pult-Funktion.
    Tests des Stilprofils setzen stil_daten.stil selbst."""
    from spaces.marketing.api.oberflaeche import stil_daten
    monkeypatch.setattr(stil_daten, "stil", lambda mandant: {"kurz": None, "aktiv": True, "veraltet": []})


@pytest.fixture(autouse=True)
def _kein_video_setup_aus_der_db(monkeypatch):
    """Der Reiter "Diese Marke" liest seit 16.12. das Video-Setup der Marke (Abschnitt "Video", video_setup.lesen
    direkt, ohne Pult-Schluessel). Ohne diese Attrappe liefe jeder Seitentest der Marke gegen die Datenbank. Ersetzt
    wird nur die Lesestelle der Seite (marke_video.setup_lesen), nicht video_setup.lesen selbst (das prueft
    test_video_setup_api); die Tests des Abschnitts setzen sie selbst zurueck."""
    from spaces.marketing.api import video_setup
    from spaces.marketing.api.oberflaeche import marke_video
    monkeypatch.setattr(marke_video, "setup_lesen", lambda mandant: video_setup._leer())
