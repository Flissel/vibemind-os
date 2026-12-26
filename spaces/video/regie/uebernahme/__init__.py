"""Vorbild-Uebernahme: ein vom Betreiber ausgewaehltes Vorbild laden, vermessen und ansehen. Ein Reel ergibt eine
Bauanleitung fuer Kurzvideos (Stufe 1), ein Erklaervideo einen Skill-Entwurf der Regie unter
``<Ablage>/skills/vb-<kurzname>-<nummer>/`` (Stufe 2).

Entwurf: ``docs/superpowers/specs/2026-12-25-vorbild-uebernahme-design.md``; Stufe 2:
``docs/superpowers/specs/2026-12-26-vorbild-uebernahme-stufe-2-nachtrag.md``, Teil B.

Einstieg ist ``ablauf.durchgang``; der Arbeiter ``spaces.marketing.workers.vorbild_arbeiter`` ruft ihn alle fuenf
Minuten. Schalter ``VORBILD_UEBERNAHME``, Vorgabe aus.
"""
