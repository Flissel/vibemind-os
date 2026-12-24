# `cc/desktop-freefall` mit `cc/desktop-nacharbeiten` zusammenführen

`cc/desktop-nacharbeiten` kommt zuerst nach master, dieser Zweig danach. Geprüft gegen dessen Stand `60116db1`, gemeinsame
Basis `b994b8ae`. Steht er inzwischen woanders, die Zeilen hier zuerst noch einmal vergleichen.

**Erledigt am 24.12.2026:** Der Zweig `cc/desktop-freefall-auf-master` enthält alles, was hier steht, auf dem Stand `9b51a414` von
master. Diese Anleitung bleibt nur als Beleg stehen.

## Zwei Konflikte: Keine der beiden Seiten ist richtig

**`brain/the_brain/core/desktop_bericht.py`, `_teile`:** Unsere Seite verlöre den Hinweis des Werkzeug-Dienstes, die andere den
eigenen Satz für den zweiten Ausführer. Beides zusammen:

```python
    warum = (_satz(eintrag.get("hinweis"), MAX_ERGEBNIS_ZITAT)
             or grund_satz(eintrag.get("grund"), eintrag.get("ausfuehrer")))
    return _NICHT_GESCHAFFT, f"{titel} {warum} {umfang}"
```

**`spaces/desktop/sprache/einstellungen.py`, `laden`:** `_schluessel` heißt hier `schluessel_lesen`, weil auch der Starter sie
braucht. Nur die andere Seite gibt `NameError`, nur unsere vergisst die Sprache. Beide Zeilen:

```python
        schluessel=schluessel_lesen(wert("SCHLUESSEL"), wert("SCHLUESSEL_FILE")),
        sprache=_sprache(wert("SPRACHE", "de")),
```

## Was git nicht meldet

**`spaces/desktop/tests/test_starter_zielapp.py`, `test_die_auswahl_des_vorhandenen_werkzeugs_bleibt`** wird rot: Das Werkzeug
kennt dann auch Office. Neue Zeile:

```python
    assert set(app_start.PROGRAMME) == {"editor", "chrome", "explorer", "word", "excel", "powerpoint"}
```

**`spaces/desktop/starter/zielapp.py`, Kommentar über `ZIELE`:** „Nicht in `app_start.PROGRAMME`: …“ stimmt dann nicht mehr. Neu:

```python
# Der Aufrufer nennt nur den Schlüssel, nie ein Programm. Eine eigene Liste neben ``app_start.PROGRAMME``: Dort stehen auch
# Programme, die der zweite Ausführer nicht bedienen darf.
```

**`spaces/desktop/starter/zielapp.py`, `programmdatei`:** gibt es dann doppelt. Den Rumpf ersetzen, `import os` fällt weg, die
Tests dazu bleiben:

```python
    return app_start.programmdatei({"notepad": "editor", "winword": "word", "excel": "excel"}[programm])
```

`app_start` sieht zusätzlich unter `ProgramFiles(x86)` nach. Die Vorrichtung `rechner` in `test_starter_zielapp.py` muss darum
auch diese Variable löschen (`monkeypatch.delenv("ProgramFiles(x86)", raising=False)`), sonst fände der Test auf manchen Rechnern
ein echtes Office.

**`brain/the_brain/core/desktop_bericht.py`, `eintrag_aus_abschluss`:** Der Kommentar „gezählt sind seine Meldungen“ ist überholt. Neu:

```python
        # Ein fremdes Programm schreibt nicht ins Buch; gezählt sind die Schritte, die es selbst nennt.
```

**`spaces/desktop/starter/README.md`, „Die Sperrliste schützt nur zum Teil“:** Die Fensterliste meldet unlesbare Fenster dann,
und sie sperren schon. Den Punkt „Fenster, die sich nicht auslesen lassen: …“ streichen.

## Danach

Beide Desktop-Suiten ganz, nacheinander: `spaces/desktop/tests` und im Gehirn `tests/test_desktop_*.py`.
