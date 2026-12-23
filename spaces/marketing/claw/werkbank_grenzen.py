"""Grenzen der Video-Werkbank, die API und Arbeiter teilen (eine Quelle, N4 11.11.2026). Die API (api/werkbank.py)
lehnt groessere Belege mit 422 ab; die mechanische Pruefung (claw/video_texte.szene_pruefen) faengt sie vorher als
Pruefsatz ab, damit eine zu lange Aussage den normalen Weg nimmt: Nachfrage, dann Aufgabe mit sichtbarem Grund.
Ohne Abhaengigkeiten, damit beide Seiten sie billig importieren."""
BELEGE_MAX = 40              # Belege je Szene
BELEG_AUSSAGE_MAX = 500      # Zeichen einer Aussage (nach dem Trimmen)
BELEG_QUELLE_MAX = 200       # Zeichen eines Quellennamens (nach dem Trimmen)

# Kurzform (Reel aus einem geprueften Kurzvideo-Konzept, ohne Modell; 23.12.2026, workers/werkbank_kurzform.py)
KURZ_SZENEN_MIN, KURZ_SZENEN_MAX = 2, 6           # Szenen je Reel
KURZ_ABSCHNITTE_JE_SZENE = 4                      # k = ceil(Abschnitte / 4) Szenen
KURZ_ABSCHNITTE_MIN, KURZ_ABSCHNITTE_MAX = 2, 4   # Abschnitte je Szene
KURZ_SCHRITTE_MIN, KURZ_SCHRITTE_MAX = 2, 16      # Schritte je Szene (Vorlagen des Hochformats)
NAH_WORTE = 3                                     # ein Bild, das kuerzer steht (in Woertern), faehrt "nah"
# Einzige Quelle fuer API, Arbeiter und Seite: so wird ein Reel geaendert (nicht in der Werkbank)
REEL_SATZ = "Ein Reel änderst du im Konzept und gibst es neu an die Werkbank."

# "Bild neu" (Migration 120): solange ein Bild eines Reels aussteht, geht das Video nicht an Sales. Einzige Quelle fuer
# die API (pult_an_sales) und die Seite (werkbank_pruefen.fertig_erlaubt).
SATZ_BILD_KOMMT = "Ein Bild wird noch neu erzeugt. Sobald es eingesetzt ist, kannst du das Video weitergeben."
MOTIV_WARTET = ("offen", "in_arbeit")          # das Bild entsteht noch (Staende aus video_motive, 120)


def bild_kommt(motive) -> bool:
    """Steht ein Bild aus? Ein Bildauftrag (Zeile aus video_motive, 120) ist offen oder in Arbeit, oder fertig und
    noch nicht eingesetzt (erledigt nicht true). Gescheiterte zaehlen nicht; was kein Objekt ist, auch nicht."""
    return any(isinstance(m, dict) and (m.get("stand") in MOTIV_WARTET
                                        or (m.get("stand") == "fertig" and m.get("erledigt") is not True))
               for m in motive)
