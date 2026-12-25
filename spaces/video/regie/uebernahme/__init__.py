"""Vorbild-Uebernahme, Stufe 1: ein vom Betreiber ausgewaehltes Vorbild laden, vermessen, ansehen und daraus eine
Bauanleitung fuer Kurzvideos schreiben. Entwurf: ``docs/superpowers/specs/2026-12-25-vorbild-uebernahme-design.md``.

Einstieg ist ``ablauf.durchgang``; der Arbeiter ``spaces.marketing.workers.vorbild_arbeiter`` ruft ihn alle fuenf
Minuten. Schalter ``VORBILD_UEBERNAHME``, Vorgabe aus.
"""
