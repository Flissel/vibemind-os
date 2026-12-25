"""Zahlen und feste Saetze der Vorbild-Uebernahme (Entwurf vom 25.12., Abschnitte 2, 6a und „Schalter und Grenzen“).

Die Grenzen des Ladens selbst (Dauer, Bildhoehe, Groesse, Zeitlimit) stehen beim Holer
(``spaces.video.regie.katalog.holer``), weil er sie durchsetzt.
"""
from __future__ import annotations

import re

RECHTE = ("Fremdes Video, vom Betreiber als Vorbild ausgewählt; nur zum Vermessen der Machart geladen; die Kopie wird "
          "nach der Auswertung gelöscht; nichts daraus wird weitergegeben.")
HERKUNFT_SATZ = "Übernommen ist die Machart, nicht der Inhalt."
NEU_VERSUCHEN = "Neu versuchen: im Chat zurücknehmen und neu auswählen."

FORMAT = "reel"                       # Stufe 1 uebernimmt nur Reels; erklaervideo kommt mit Stufe 2
AUSWAHL_MAX_BYTES = 64 * 1024
WUNSCH_MAX = 500                      # wie WUNSCH_MAX im Vorbilder-Dienst
TAG_MAX = 3                           # begonnene Ladevorgaenge je Kalendertag und Rechner
VERSUCHE_MAX = 2                      # je Auswahl (Marke, Nummer, gewaehlt_am)
SPEICHER_MIN_GB = 6.0
AUFBEWAHRUNG_TAGE = 28

KURZNAME = re.compile(r"[a-z][a-z0-9]{1,30}")
AUSWAHLDATEI = re.compile(r"([a-z][a-z0-9]{1,30})-([1-9][0-9]{0,8})\.json")
ZEITPUNKT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
