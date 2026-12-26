# Vorbild-Übernahme, Stufe 2, Teil B: Skill-Entwurf am PC – Bauplan

**Ziel:** Eine Auswahl mit `format: "erklaervideo"` endet am PC in `<Ablage>/skills/vb-<kurzname>-<nummer>/` mit Stand
`entwurf` oder als „gescheitert“ mit einem eigenen Satz. `reel` läuft unverändert.

**Entwurf (bindend):** `docs/superpowers/specs/2026-12-26-vorbild-uebernahme-stufe-2-nachtrag.md`, Abschnitt „Teil B“,
dazu „Fehlerfälle“, „Tests“, „Festlegungen“. Wo er schweigt, gilt `2026-12-25-vorbild-uebernahme-design.md`.

**Nicht geändert:** `katalog/messen.py`, alles unter `skills/`, die Tür, das Startskript, Teil A (Vorbilder-Dienst).

**Tests** (nur die betroffenen Dateien, am Ende alle Suiten der Übernahme, des Katalogs, der Skills, der README und
des Arbeiters):
`PYTHONDONTWRITEBYTECODE=1 /c/Users/User/Desktop/Vibemind_V1/.venv/Scripts/python.exe -m pytest <dateien> -q -p no:cacheprovider --basetemp /c/Users/User/ClaudeWork/pt-vbu/stufe2-b`

## Entscheidungen zu „Dem Bau überlassen“

1. **Vorspann.** Eigener Vorspann `skill_anfrage.SYSTEM`, kein gemeinsamer Teil mit `modell.SYSTEM`; gemeinsam sind nur
   die Bausteine aus `modell` (Messwerte, Szenen, Material-Block, Bildteile, Modell, Marken des Materials).
2. **Regelblatt.** Eigenes Modul `regelblatt.py`, gebaut bei jedem Aufruf aus `skills.grenzen` und `stil.REGISTER`
   (der Import aus dem Marketing-Bereich bleibt dort, die Übernahme importiert nur die Regie).
3. **Muster und Schema** stehen in der Anfrage außerhalb des Material-Blocks (eigene Dateien der Regie, kein fremder
   Text); Transkript und Wunsch bleiben im Material-Block.
4. **Zustand.** Je Auswahl ein Feld `skill` mit `name`, `pruefsumme`, `herkunft` (erwarteter Inhalt der
   `herkunft.json`) und `angenommen`; die bestandene Antwort wie in Stufe 1 über `bestanden` (Fassung und Runde).
5. **Eigentum.** „Eigen“ heißt: Ordner ist ein echter Ordner mit genau den vier Dateien, Prüfsumme und `herkunft.json`
   (gelesen als JSON) gleichen einem Eintrag `skill` im Zustand mit demselben Namen. Gleicht er dem eigenen Eintrag
   dieser Auswahl, gilt der Entwurf als angenommen (Absturz nach dem Schreiben, Frühausstieg).
6. **Vor dem Laden** werden schon Name, Register und Ordner geprüft (dieselbe Prüfung wie vor der ersten Anfrage, ohne
   Katalog-Eintrag): ein fremder Ordner oder ein freigegebener Name lässt kein Video laden.
7. **Katalog-Eintrag nicht lesbar** heißt für `erklaervideo` „wartet“ (Nachtrag), für `reel` wie bisher „gescheitert“.
8. **Sätze der Annahme** nach dem Schreiben stehen nur in `ergebnis.json` der Fassung, nicht im Protokoll.

## Aufgaben

### 1. Kontaktbögen quer

- Datei: `spaces/video/regie/uebernahme/kontaktbogen.py`
- `KACHEL_HOCH = (240, 320)`, `KACHEL_QUER = (320, 180)`, `KACHEL = KACHEL_HOCH`;
  `boegen_bauen(eintrag, bilder, ziel, *, kachel: tuple[int, int] = KACHEL_HOCH) -> list[Bogen]`
- Tests (`test_regie_uebernahme_kontaktbogen.py`): `test_kacheln_quer_fuer_erklaervideo`,
  `test_kacheln_hochkant_wie_bisher`, `test_quer_bleibt_unter_der_groesse_der_tuer`

### 2. Antwort in drei Abschnitte zerlegen

- Datei neu: `spaces/video/regie/uebernahme/antwort.py`
- `KOEPFE = ("=== SKILL.md ===", "=== stil.json ===", "=== stilblatt.css ===")`,
  `zerlegen(text: str) -> tuple[Entwurf | None, list[str]]` (leer heißt: genau die drei Abschnitte), feste Sätze
  `SATZ_DAVOR`, `SATZ_KOEPFE`, `SATZ_FREMDER_KOPF`, `SATZ_LEER`, `SATZ_UMHUELLT`, `SATZ_KEIN_TEXT`
- Tests (`test_regie_uebernahme_antwort.py`): `test_drei_abschnitte_ergeben_den_entwurf`,
  `test_abweichung_einzeln` (parametrisiert: Text davor, fehlender, doppelter, vertauschter, fremder Kopf, leerer
  Abschnitt, Codeblock-Hülle, kein Text), `test_kein_satz_wiederholt_die_antwort`, `test_zeilenenden_werden_vereinheitlicht`

### 3. Regelblatt aus den Größen der Regie

- Datei neu: `spaces/video/regie/uebernahme/regelblatt.py`
- `regelblatt() -> str`
- Tests (`test_regie_uebernahme_skill_anfrage.py`): `test_regelblatt_nennt_alle_schriften_des_registers`,
  `test_regelblatt_woerter_je_dauer_aus_woerter_fuer`, `test_regelblatt_folgt_den_groessen_zur_laufzeit`,
  `test_regelblatt_nennt_vielfalt_und_ziel`

### 4. Anfrage für den Skill-Entwurf

- Datei neu: `spaces/video/regie/uebernahme/skill_anfrage.py`
- `SYSTEM`, `SATZ_NACHBESSERN`, `tempo_zeilen(messung: dict) -> list[str]`, `bilder_bis_s(messung: dict) -> float | None`,
  `anfrage_bauen(*, name: str, messung: dict, transkript: str, wunsch: str, boegen: list[Path],
  saetze: list[str] | None = None) -> dict`
- Tests (`test_regie_uebernahme_skill_anfrage.py`): `test_vorspann_traegt_die_regeln_des_skill_machers`,
  `test_anfrage_traegt_schema_muster_name_und_regelblatt`, `test_genau_fuenf_tempo_stellen_mit_gemessenen_werten`,
  `test_bis_zu_welcher_sekunde_bilder_vorliegen`, `test_fremder_text_nur_im_material`,
  `test_nachbesserung_mit_eigenem_satz`, `test_dieselbe_tuer_und_dasselbe_modell`

### 5. Name und Eigentum

- Datei neu: `spaces/video/regie/uebernahme/eigentum.py`
- `skill_name(marke: str, nummer: int) -> str | None`, `herkunft_erwartet(vorbild: str, heute: date) -> dict`,
  `eintrag_bauen(name: str, entwurf: Entwurf, vorbild: str, heute: date) -> dict`,
  `eintrag_gueltig(wert: object) -> bool`,
  `ordner_stand(ordner: Path, eigene: Mapping[str, Mapping]) -> tuple[str, str | None]` mit `FEHLT`, `EIGEN`,
  `FREMD`, `UNLESBAR`
- Tests (`test_regie_uebernahme_eigentum.py`): `test_name_nach_der_regel`, `test_zu_langer_name`,
  `test_herkunft_wie_die_annahme_sie_schreibt`, `test_eigener_unveraenderter_entwurf`,
  `test_fremd` (parametrisiert: geänderte Datei, geänderte `herkunft.json`, Zusatzdatei, fehlende Datei, ohne Eintrag,
  anderer Name, Verknüpfung), `test_ordner_fehlt`, `test_fremde_eintraege_leer_fuer_fertigen_entwurf`

### 6. Stand-Notiz, zweite Form der Zeile „fertig“

- Datei: `spaces/video/regie/uebernahme/notiz.py`; `Zeile.skill: str = ""`
- Tests (`test_regie_uebernahme_notiz.py`): `test_fertig_mit_skill_entwurf`, `test_skill_name_in_fremder_form_abgelehnt`

### 7. Ablauf: beide Formate, Schritt 6b statt 6a

- Dateien: `grenzen.py` (`FORMATE`, `FORMAT` entfällt), `auswahl.py` (`SATZ_STUFE_2` entfällt), `ablauf.py`
  (`aus_adresse(..., format=<Format der Auswahl>)`, Frühausstieg, Prüfung vor Laden und Anfrage, Schritte 2 bis 4,
  feste Sätze, Notiz-Zeile)
- Angepasst: `test_regie_uebernahme_auswahl.py` (Erklärvideo wird angenommen, `podcast` weiter abgelehnt)
- Tests neu (`test_regie_uebernahme_skill_entwurf.py`, mit der `Welt` der Stufe 1):
  `test_erklaervideo_ergibt_skill_entwurf_ohne_bauanleitung`, `test_katalog_kuerzel_erklaer`,
  `test_kontaktboegen_quer`, `test_zweite_antwort_besteht`, `test_zweimal_abgelehnt_kein_ordner`,
  `test_abweichender_tempowert`, `test_acht_woerter_aus_dem_transkript`, `test_abschnitte_mit_gemessen`,
  `test_muster_unveraendert_scheitert_am_tempo`, `test_antwort_ohne_drei_abschnitte`,
  `test_kein_satz_der_pruefung_in_zustand_notiz_meldung`, `test_unlesbar_wartet_ohne_anfrage` (Ablage, Katalog,
  Register), `test_schreibfehler_verbraucht_keinen_versuch`, `test_absturz_vor_dem_schreiben`,
  `test_absturz_nach_dem_schreiben`, `test_eigentum_ohne_anfrage_und_ohne_aenderung` (fremd, geänderte
  `herkunft.json`, Zusatzdatei, freigegeben, Zustand verloren), `test_eigener_entwurf_wird_bei_neuer_auswahl_ersetzt`,
  `test_zu_langer_name_scheitert_vor_dem_laden`, `test_fremde_eingabe_aendert_name_mandant_ort`,
  `test_schon_erledigt`, `test_reel_unveraendert`

### 8. Doku

- README der Regie (Zeilengrenze 397 halten), Docstrings von `uebernahme/__init__.py` und des Arbeiters
- Neu: `docs/operations/2026-12-26-vorbild-uebernahme-stufe-2-pc.md` („Stufe 2, Teil B ausrollen“)
