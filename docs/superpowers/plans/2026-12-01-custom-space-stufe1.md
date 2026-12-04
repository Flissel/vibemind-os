# Custom Space, Stufe 1: Auftragsform „Space“ mit festem Prüfer – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ein Auftrag an die Coding-Engine kann die Form „Space“ tragen; die Engine baut dann eine App in Space-Form, und die Abnahme prüft diese Form mit einem festen Prüfer, sodass der Auftrag `fertig` statt `ungeprueft` enden kann.

**Architecture:** Ein neues, reines Modul `space_form.py` hält die Regeln der Space-Form (Kennung, Vertrag, Seite). `engine_aufgaben` ergänzt für die Form „Space“ die Aufgaben der Engine, `abnahme` ruft für diese Form den eingebauten Prüfer statt eines benannten Prüfskripts. Der Auftrag trägt die Form als eigenes Feld `form`; ohne das Feld ändert sich nichts.

**Tech Stack:** Python 3.11, nur Standardbibliothek; pytest; die gebaute App ist Node.js (CommonJS) ohne npm-Pakete, wie bisher.

**Spec:** `spaces/coding/CUSTOM_SPACE_ENTWURF.md` (Zweig `cc/space-coding`), Abschnitte „Ablauf“ 1–2, „Form eines Custom Space“ und Stufe 1 der Tabelle „Stufen“.

## Global Constraints

- Zweig `cc/space-form` ab `origin/master`, Arbeitsbaum `C:\Users\User\ClaudeWork\coding-arbeit\w1`. Kein Push, kein Neustart eines Dienstes, kein Abo-Aufruf.
- Nur Standardbibliothek in `spaces/coding/*.py` (kein YAML): der Vertrag eines gebauten Space ist deshalb eine JSON-Datei.
- Tests: je Testdatei ein eigener Lauf, `python -m pytest -q -p no:cacheprovider spaces/coding/tests/<datei>.py`; vorher mindestens 2,5 GB RAM frei. Tests starten nie Docker, die VM, das Netz oder ein Modell.
- Öffentliches Repo: keine echten Namen, Kennungen, Adressen oder Schlüssel; Beispiele erfinden.
- Kein Feld `form` am Auftrag heißt: Verhalten wie heute. Jede bestehende Testdatei bleibt unverändert grün.
- `config/space_agent_registry.yml`, `spaces/_contract/` und das Submodul `coding-engine` werden nicht angefasst.
- Conventional Commits, Ende jeder Nachricht: `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.
- Das Werkzeug `space_cli intake` aus der Spec liegt nicht in diesem Repo. Stufe 1 prüft den schlanken Vertrag deshalb selbst, nach denselben Feldern (`id`, `description`, `prefixes`, `capabilities` mit `name` und `writes`).

### Feste Werte der Space-Form

| Name | Wert |
|---|---|
| Form | `"space"` (einziger erlaubter Wert neben „kein Feld“) |
| Vertragsdatei im Zielordner | `space.vertrag.json` |
| Kennung | `^[a-z][a-z0-9_]{2,30}$` |
| Prefix | genau einer: `custom.<kennung>.` |
| Name einer Capability | `custom.<kennung>.<verb>`, Verb `^[a-z][a-z0-9_]{1,40}$` |
| Weg einer Capability | `^(GET\|POST\|PUT\|PATCH\|DELETE) /api/[A-Za-z0-9_\-/{}.]*$` |
| Zahl der Capabilities | 1 bis 30 |
| Name des eingebauten Prüfers im Urteil | `space-form` |

## Review Focus

1. Titel ohne brauchbare Buchstaben (`"!!!"`, `"Ä"`, 80 Zeichen lang): die Kennung ist trotzdem gültig, nie leer. → Task 1.
2. `space.vertrag.json` fehlt, ist kein JSON oder kein Objekt: die Abnahme ist rot mit einem Satz, sie wirft nicht. → Task 1 und Task 4.
3. Lesende Capability mit Platzhalter im Weg (`GET /api/notizen/{id}`): wird nicht aufgerufen und ist kein Fehler. → Task 4.
4. Form „Space“ zusammen mit `arbeitspaket` oder `bestehend`, oder ein unbekannter Wert für `form`: klare Ablehnung beim Anlegen, kein halb angelegter Auftrag. → Task 3.
5. Seite lädt etwas von einer fremden Adresse (Skript, Stil, `fetch`): die Abnahme ist rot und nennt die Datei. → Task 1.

---

### Task 1: Regeln der Space-Form (`space_form.py`)

**Files:**
- Create: `spaces/coding/space_form.py`
- Test: `spaces/coding/tests/test_space_form.py`

**Interfaces:**
- Consumes: nichts.
- Produces:
  - `FORM = "space"`, `VERTRAG_DATEI = "space.vertrag.json"`, `PRUEFER_NAME = "space-form"`
  - `kennung(titel: str) -> str`
  - `prefix(kennung_: str) -> str` → `f"custom.{kennung_}."`
  - `vertrag_pruefen(daten: Any, kennung_: str) -> List[str]` (leer = gültig)
  - `vertrag_lesen(ziel: Path) -> Tuple[Optional[Dict[str, Any]], List[str]]`
  - `seite_pruefen(ziel: Path) -> List[str]`
  - `lesende_wege(vertrag: Dict[str, Any]) -> List[str]` (Pfade lesender Capabilities ohne Platzhalter)

- [ ] **Step 1: Write the failing tests**

```python
from pathlib import Path
import json
import pytest
from spaces.coding import space_form

GUT = {"id": "notizen", "description": "Notizen anlegen und lesen", "prefixes": ["custom.notizen."],
       "capabilities": [{"name": "custom.notizen.liste", "writes": False, "weg": "GET /api/notizen"},
                        {"name": "custom.notizen.anlegen", "writes": True, "weg": "POST /api/notizen"},
                        {"name": "custom.notizen.zeigen", "writes": False, "weg": "GET /api/notizen/{id}"}]}


@pytest.mark.parametrize("titel,erwartet", [
    ("Notizen", "notizen"), ("Meine Übersicht 2", "meine_uebersicht_2"), ("3D Druck", "s_3d_druck"),
    ("!!!", "s_space"), ("Ä", "ae_space"), ("x" * 80, "x" * 31)])
def test_kennung_ist_immer_gueltig(titel: str, erwartet: str) -> None:
    assert space_form.kennung(titel) == erwartet
    assert space_form.KENNUNG.fullmatch(space_form.kennung(titel))


def test_guter_vertrag_ist_gueltig() -> None:
    assert space_form.vertrag_pruefen(GUT, "notizen") == []
    assert space_form.lesende_wege(GUT) == ["/api/notizen"]  # der Weg mit {id} wird nicht aufgerufen


@pytest.mark.parametrize("aenderung,teil", [
    ({"id": "andere"}, "Kennung"),
    ({"prefixes": ["custom.notizen.", "x."]}, "genau einen Prefix"),
    ({"prefixes": ["notizen."]}, "custom.notizen."),
    ({"capabilities": []}, "mindestens eine"),
    ({"capabilities": [{"name": "custom.notizen.a", "writes": False, "weg": "GET /api/a"}] * 2}, "doppelt"),
    ({"capabilities": [{"name": "andere.liste", "writes": False, "weg": "GET /api/a"}]}, "beginnt nicht"),
    ({"capabilities": [{"name": "custom.notizen.liste", "writes": "nein", "weg": "GET /api/a"}]}, "writes"),
    ({"capabilities": [{"name": "custom.notizen.liste", "writes": False, "weg": "POST /api/a"}]}, "lesend"),
    ({"capabilities": [{"name": "custom.notizen.neu", "writes": True, "weg": "GET /api/a"}]}, "schreibend"),
    ({"capabilities": [{"name": "custom.notizen.liste", "writes": False, "weg": "GET /health"}]}, "Weg"),
    ({"description": ""}, "Beschreibung")])
def test_vertrag_wird_abgelehnt(aenderung: dict, teil: str) -> None:
    gruende = space_form.vertrag_pruefen({**GUT, **aenderung}, "notizen")
    assert gruende and teil in " ".join(gruende)


@pytest.mark.parametrize("daten", [None, [], "text", 7])
def test_vertrag_der_kein_objekt_ist(daten) -> None:
    assert space_form.vertrag_pruefen(daten, "notizen") == ["Der Vertrag ist kein JSON-Objekt"]


def test_mehr_als_30_capabilities_sind_zu_viele() -> None:
    viele = [{"name": f"custom.notizen.c{i}", "writes": False, "weg": f"GET /api/c{i}"} for i in range(31)]
    assert "höchstens 30" in " ".join(space_form.vertrag_pruefen({**GUT, "capabilities": viele}, "notizen"))


def test_vertrag_lesen_fehlt_kaputt_und_gut(tmp_path: Path) -> None:
    assert space_form.vertrag_lesen(tmp_path) == (None, ["Die Datei space.vertrag.json fehlt"])
    (tmp_path / "space.vertrag.json").write_text("{kaputt", encoding="utf-8")
    assert space_form.vertrag_lesen(tmp_path) == (None, ["space.vertrag.json ist kein gültiges JSON"])
    (tmp_path / "space.vertrag.json").write_text(json.dumps(GUT), encoding="utf-8")
    assert space_form.vertrag_lesen(tmp_path) == (GUT, [])


def _seite(tmp_path: Path, html: str, server: str = "listen(port, process.env.HOST || '127.0.0.1')") -> Path:
    (tmp_path / "public").mkdir(exist_ok=True)
    (tmp_path / "src").mkdir(exist_ok=True)
    (tmp_path / "public" / "index.html").write_text(html, encoding="utf-8")
    (tmp_path / "src" / "server.js").write_text(server, encoding="utf-8")
    return tmp_path


def test_gute_seite(tmp_path: Path) -> None:
    assert space_form.seite_pruefen(_seite(tmp_path, "<html><head><title>Notizen</title></head></html>")) == []


@pytest.mark.parametrize("html,teil", [
    ("<html><head><title>  </title></head></html>", "Titel"),
    ("<html><head></head></html>", "Titel"),
    ("<title>N</title><script src=\"https://beispiel.invalid/x.js\"></script>", "fremde Adresse"),
    ("<title>N</title><link href='//beispiel.invalid/x.css'>", "fremde Adresse"),
    ("<title>N</title><script>fetch('http://beispiel.invalid/api')</script>", "fremde Adresse")])
def test_seite_wird_abgelehnt(tmp_path: Path, html: str, teil: str) -> None:
    gruende = space_form.seite_pruefen(_seite(tmp_path, html))
    assert gruende and teil in " ".join(gruende) and "public/index.html" in " ".join(gruende)


def test_seite_fehlt_und_server_ohne_host(tmp_path: Path) -> None:
    assert "public/index.html fehlt" in " ".join(space_form.seite_pruefen(tmp_path))
    gruende = space_form.seite_pruefen(_seite(tmp_path, "<title>N</title>", server="listen(port, '127.0.0.1')"))
    assert "process.env.HOST" in " ".join(gruende)
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest -q -p no:cacheprovider spaces/coding/tests/test_space_form.py`
Expected: FAIL, `ImportError: cannot import name 'space_form'`.

- [ ] **Step 3: Implement `spaces/coding/space_form.py`**

Reines Modul ohne Prozesse und ohne Netz. Festlegungen, die Tests und Signaturen nicht bestimmen:

- `kennung`: klein schreiben; `ä→ae`, `ö→oe`, `ü→ue`, `ß→ss`; jedes Zeichen außerhalb `[a-z0-9]` wird `_`; mehrere `_` zu einem; `_` am Rand weg; beginnt das Ergebnis nicht mit einem Buchstaben, kommt `s_` davor; ist es kürzer als 3 Zeichen, kommt `_space` dahinter (leer wird `s_space`); auf 31 Zeichen kürzen, danach `_` am Ende weg.
- `vertrag_pruefen` sammelt alle Gründe als deutsche Sätze und bricht nur bei „kein JSON-Objekt“ sofort ab. Verboten als Weg sind alle Pfade außerhalb `/api/`. `writes: false` verlangt die Methode `GET`, `writes: true` jede andere.
- `seite_pruefen` liest alle Dateien unter `public/` mit den Endungen `.html`, `.js`, `.css` und meldet je Fundstelle den relativen Dateinamen. Fremde Adresse heißt: `src`/`href`/`action` mit `http://`, `https://` oder `//`, sowie `fetch(` oder `url(` mit `http://` oder `https://`. Zusätzlich muss `src/server.js` die Zeichenfolge `process.env.HOST` enthalten.
- `lesende_wege` liefert nur den Pfad (ohne Methode) der Capabilities mit `writes: false`, deren Weg weder `{` noch `:` enthält.

- [ ] **Step 4: Run to verify they pass**

Run: `python -m pytest -q -p no:cacheprovider spaces/coding/tests/test_space_form.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add spaces/coding/space_form.py spaces/coding/tests/test_space_form.py
git commit -m "feat(coding): Regeln der Space-Form (Kennung, Vertrag, Seite)"
```

---

### Task 2: Aufgaben der Engine für die Form „Space“

**Files:**
- Modify: `spaces/coding/engine_aufgaben.py` (`aufgabendateien`, `schreiben`; App-Epic ab der Stelle `if mit_app:`)
- Test: `spaces/coding/tests/test_engine_aufgaben.py`

**Interfaces:**
- Consumes: `space_form.kennung`, `space_form.prefix`, `space_form.VERTRAG_DATEI` aus Task 1.
- Produces:
  - `aufgabendateien(entwurf, ohne_npm=False, mit_app=True, form: Optional[str] = None) -> Dict[str, Dict[str, Any]]`
  - `schreiben(entwurf, projektordner, ohne_npm=False, mit_app=True, zielordner=None, form: Optional[str] = None) -> List[str]`
  - `mit_oberflaeche(entwurf)` bleibt; für `form == "space"` wird die Seite immer gebaut.

- [ ] **Step 1: Write the failing tests** (an `test_engine_aufgaben.py` anhängen)

```python
def test_form_space_ergaenzt_vertrag_seite_und_host() -> None:
    entwurf = engine_aufgaben.entwurf_aus_satz("Notizen anlegen und lesen.", "x1", titel="Notizen")
    ohne = engine_aufgaben.aufgabendateien(entwurf, ohne_npm=True)
    mit = engine_aufgaben.aufgabendateien(entwurf, ohne_npm=True, form="space")
    texte = " ".join(a["description"] for d in mit.values() for a in d["tasks"])
    assert "space.vertrag.json" in texte and "custom.notizen." in texte and "process.env.HOST" in texte
    assert "public/index.html" in texte and "<title>" in texte          # Seite auch ohne Oberflaeche im Entwurf
    assert "/api/" in texte
    vertrag = [a for d in mit.values() for a in d["tasks"] if a.get("output_files") == ["space.vertrag.json"]]
    assert len(vertrag) == 1 and vertrag[0]["type"] == "api_service"
    assert "space.vertrag.json" not in " ".join(a["description"] for d in ohne.values() for a in d["tasks"])
    assert all(set(a) <= engine_aufgaben.AUFGABEN_FELDER for d in mit.values() for a in d["tasks"])


def test_form_space_zaehlt_einen_modellaufruf_mehr_als_mit_seite() -> None:
    entwurf = engine_aufgaben.entwurf_aus_satz("Notizen anlegen und lesen.", "x1", titel="Notizen")
    mit = engine_aufgaben.aufgabendateien(entwurf, ohne_npm=True, form="space")
    arten = [a["type"] for a in list(mit.values())[-1]["tasks"]]
    assert arten.count("api_service") == 3  # SERVER, UI, VERTRAG


def test_unbekannte_form_wird_abgelehnt() -> None:
    entwurf = engine_aufgaben.entwurf_aus_satz("Notizen.", "x1")
    with pytest.raises(engine_aufgaben.PipelineFehler, match="Form"):
        engine_aufgaben.aufgabendateien(entwurf, form="plugin")
    with pytest.raises(engine_aufgaben.PipelineFehler, match="ganze App"):
        engine_aufgaben.aufgabendateien(entwurf, mit_app=False, form="space")
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest -q -p no:cacheprovider spaces/coding/tests/test_engine_aufgaben.py`
Expected: FAIL, `TypeError: aufgabendateien() got an unexpected keyword argument 'form'`.

- [ ] **Step 3: Implement the form in `engine_aufgaben.py`**

`form` ist `None` oder `space_form.FORM`, sonst `PipelineFehler("Unbekannte Form des Auftrags: …")`; `form == "space"` mit `mit_app=False` wirft `PipelineFehler("Die Form Space gibt es nur für eine ganze App")`. Für die Form „Space“ im App-Epic:

- Die Seite wird immer gebaut (`seite = True`).
- Zusatz zur Aufgabe SERVER, wörtlich:
  `"- Dies wird ein VibeMind-Space. Alle Wege der Schnittstelle liegen unter /api/.\n- Gelauscht wird auf process.env.HOST (Vorgabe 127.0.0.1).\n"`
- Zusatz zur Aufgabe UI, wörtlich:
  `" Die Seite hat einen <title> mit dem Namen des Space und lädt nichts von fremden Adressen (kein http://, https:// oder // in src, href, fetch)."`
- Neue Aufgabe `VERTRAG` (Art `api_service`, Phase `api`, `output_files=[space_form.VERTRAG_DATEI]`), nach UI und vor TEST. Beschreibung, wörtlich mit eingesetzter Kennung `k = space_form.kennung(titel)`:

```text
Schreibe genau eine Datei: space.vertrag.json im Projektordner (neben package.json). Sie beschreibt den Space als JSON:
{"id": "<k>", "description": "<ein Satz, was der Space kann>", "prefixes": ["custom.<k>."],
 "capabilities": [{"name": "custom.<k>.<verb>", "writes": true|false, "weg": "<METHODE> /api/..."}]}
Regeln: Je Weg der Schnittstelle in src/server.js unter /api/ genau ein Eintrag. "writes" ist false bei GET und true bei
jeder anderen Methode. <verb> besteht aus Kleinbuchstaben, Ziffern und _. Platzhalter im Weg schreibst du als {name}.
Lies die Wege aus der vorhandenen Datei src/server.js; aendere sie nicht.
```

- `schreiben` reicht `form` an `aufgabendateien` durch.

- [ ] **Step 4: Run to verify they pass**

Run: `python -m pytest -q -p no:cacheprovider spaces/coding/tests/test_engine_aufgaben.py`
Expected: PASS, alle bisherigen Tests der Datei bleiben grün.

- [ ] **Step 5: Commit**

```bash
git add spaces/coding/engine_aufgaben.py spaces/coding/tests/test_engine_aufgaben.py
git commit -m "feat(coding): Engine-Aufgaben fuer die Form Space (Vertrag, Seite, HOST)"
```

---

### Task 3: Der Auftrag trägt die Form (Pipeline, Hülle, Dienst)

**Files:**
- Modify: `spaces/coding/pipeline.py` (`auftrag_starten`)
- Modify: `spaces/coding/engine_huelle.py` (`auftrag_anlegen`, Sicht des Auftrags neben dem Feld `pruefer`)
- Modify: `spaces/coding/dienst.py` (`schreiben`, Weg `/api/auftrag`)
- Test: `spaces/coding/tests/test_pipeline.py`, `spaces/coding/tests/test_dienst.py`

**Interfaces:**
- Consumes: `engine_aufgaben.aufgabendateien(..., form=)`, `engine_aufgaben.schreiben(..., form=)` aus Task 2; `space_form.kennung` aus Task 1.
- Produces:
  - `pipeline.auftrag_starten(..., pruefer=None, form: Optional[str] = None, *, anstoss=…)`
  - `engine_huelle.auftrag_anlegen(..., pruefer=None, form: Optional[str] = None)`
  - Felder am gespeicherten Auftrag und in der Sicht (`/api/stand`, `/api/liste`): `"form": "space" | None`, `"space_kennung": str | None`
  - `POST /api/auftrag` nimmt das Feld `"form"` an.

- [ ] **Step 1: Write the failing tests**

In `test_pipeline.py`:

```python
def test_auftrag_mit_form_space_traegt_form_und_kennung() -> None:
    sicht = pipeline.auftrag_starten(aufgabe="Notizen anlegen und lesen.", titel="Meine Notizen", form="space")
    assert sicht["form"] == "space" and sicht["space_kennung"] == "meine_notizen"
    roh = pipeline._laden(sicht["auftrag"])
    aufgaben = (Path(roh["projektordner"]) / "tasks").glob("*.json")
    assert any("space.vertrag.json" in d.read_text(encoding="utf-8") for d in aufgaben)


def test_auftrag_ohne_form_hat_keine() -> None:
    sicht = pipeline.auftrag_starten(aufgabe="Schreib eine Funktion summe(a, b).")
    assert sicht["form"] is None and sicht["space_kennung"] is None


@pytest.mark.parametrize("angaben,teil", [
    ({"form": "plugin"}, "Form"),
    ({"form": "space", "arbeitspaket": "AP-01"}, "ganze App"),
    ({"form": "space", "bestehend": "vorlage"}, "ganze App")])
def test_form_space_wird_klar_abgelehnt(angaben: dict, teil: str) -> None:
    vorher = len(pipeline._alle())
    with pytest.raises(pipeline.PipelineFehler, match=teil):
        pipeline.auftrag_starten(aufgabe="Notizen.", **angaben)
    assert len(pipeline._alle()) == vorher  # kein halb angelegter Auftrag
```

In `test_dienst.py` (mit der vorhandenen Fixture `laufend` und dem Helfer `_frage` für Schreibwege mit Schlüssel, wie die bestehenden Tests zu `/api/auftrag`):

```python
def test_api_auftrag_nimmt_form_space_an_und_lehnt_unbekannte_ab(laufend) -> None:
    status, koerper = _schreibe("/api/auftrag", {"aufgabe": "Notizen anlegen.", "titel": "Notizen", "form": "space"})
    assert status == 200 and koerper["form"] == "space" and koerper["space_kennung"] == "notizen"
    status, koerper = _schreibe("/api/auftrag", {"aufgabe": "Notizen.", "form": "plugin"})
    assert status == 400
```

`_schreibe` steht für den Helfer, den die Datei für `POST /api/auftrag` mit Schlüssel schon benutzt; den vorhandenen Namen übernehmen, keinen zweiten Helfer anlegen.

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest -q -p no:cacheprovider spaces/coding/tests/test_pipeline.py`
Expected: FAIL, `TypeError: auftrag_starten() got an unexpected keyword argument 'form'`.

- [ ] **Step 3: Implement**

- `auftrag_starten`: `form` prüfen, **bevor** etwas geschrieben wird: anderer Wert als `None`/`"space"` → `PipelineFehler("Unbekannte Form des Auftrags: …")`; `form == "space"` zusammen mit `arbeitspaket` oder `bestehend` → `PipelineFehler("Die Form Space gibt es nur für eine ganze App")`. Die Form gibt es nur auf dem Weg zur Coding-Engine (Entwurf oder getippter Satz ohne `agent`); mit `agent` und `form` → derselbe Fehler wie bei „ganze App“.
- `auftrag_anlegen`: reicht `form` an `aufgabendateien` und `schreiben` durch und speichert `"form": form` und `"space_kennung": space_form.kennung(titel oder Titel des Entwurfs) if form else None`.
- Sicht des Auftrags (dort, wo `"pruefer": auftrag.get("pruefer")` steht): `"form"` und `"space_kennung"` ergänzen, für alte Aufträge `None`.
- `dienst.schreiben`: `form=angaben.get("form")` an `auftrag_starten` geben.

- [ ] **Step 4: Run to verify they pass**

Run: `python -m pytest -q -p no:cacheprovider spaces/coding/tests/test_pipeline.py`, danach `…/test_dienst.py`
Expected: beide PASS.

- [ ] **Step 5: Commit**

```bash
git add spaces/coding/pipeline.py spaces/coding/engine_huelle.py spaces/coding/dienst.py spaces/coding/tests/test_pipeline.py spaces/coding/tests/test_dienst.py
git commit -m "feat(coding): Auftrag traegt die Form Space (Pipeline, Huelle, Dienst)"
```

---

### Task 4: Fester Prüfer der Space-Form in der Abnahme

**Files:**
- Modify: `spaces/coding/abnahme.py` (`app_antwortet` → gemeinsamer Starter, neue Funktion `space_form_pruefen`, `abnehmen`)
- Test: `spaces/coding/tests/test_abnahme.py`

**Interfaces:**
- Consumes: `space_form.vertrag_lesen`, `vertrag_pruefen`, `seite_pruefen`, `lesende_wege`, `PRUEFER_NAME` aus Task 1; Felder `form`, `space_kennung` aus Task 3.
- Produces:
  - `abnahme.app_abfragen(ziel: Path, wege: List[str], server: str = "src/server.js", zeitgrenze_s: float = 20) -> Tuple[Optional[str], Dict[str, Tuple[int, str]]]` – startet die App einmal, wartet auf `GET /health` 200, ruft danach jeden Weg mit `GET` ab und liefert `(Grund oder None, {weg: (status, content_type)})`.
  - `abnahme.app_antwortet(ziel, server, zeitgrenze_s) -> Optional[str]` bleibt mit gleichem Verhalten (ruft `app_abfragen(ziel, [])`).
  - `abnahme.space_form_pruefen(ziel: Path, kennung: str) -> Tuple[str, List[str]]` → `("gruen" | "rot", Gründe)`
  - `abnehmen`: bei `auftrag.get("form") == "space"` ersetzt `space_form_pruefen` den Prüfer der Aufgabe; im Urteil steht `"pruefer": "space-form"`.

- [ ] **Step 1: Write the failing tests** (an `test_abnahme.py` anhängen)

```python
SERVER_SPACE = """
const http = require('node:http');
const fs = require('node:fs');
function createServer() {
  return http.createServer((req, res) => {
    if (req.url === '/health') { res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('{"status":"ok"}'); }
    if (req.url === '/api/notizen') { res.writeHead(200, {'Content-Type': 'application/json'}); return res.end('[]'); }
    if (req.url === '/') { res.writeHead(200, {'Content-Type': 'text/html'}); return res.end(fs.readFileSync('public/index.html')); }
    res.writeHead(404); res.end();
  });
}
module.exports = { createServer };
if (require.main === module) createServer().listen(Number(process.env.PORT) || 3000, process.env.HOST || '127.0.0.1');
"""
VERTRAG_GUT = {"id": "notizen", "description": "Notizen", "prefixes": ["custom.notizen."],
               "capabilities": [{"name": "custom.notizen.liste", "writes": False, "weg": "GET /api/notizen"},
                                {"name": "custom.notizen.zeigen", "writes": False, "weg": "GET /api/notizen/{id}"},
                                {"name": "custom.notizen.anlegen", "writes": True, "weg": "POST /api/notizen"}]}


def _space(ziel: Path, vertrag=VERTRAG_GUT, html: str = "<title>Notizen</title>", server: str = SERVER_SPACE) -> Path:
    (ziel / "src").mkdir(parents=True, exist_ok=True)
    (ziel / "public").mkdir(exist_ok=True)
    (ziel / "src" / "server.js").write_text(server, encoding="utf-8")
    (ziel / "public" / "index.html").write_text(html, encoding="utf-8")
    if vertrag is not None:
        (ziel / "space.vertrag.json").write_text(json.dumps(vertrag), encoding="utf-8")
    return ziel


def test_space_form_gruen_und_platzhalter_wird_nicht_aufgerufen(tmp_path: Path) -> None:
    assert abnahme.space_form_pruefen(_space(tmp_path), "notizen") == ("gruen", [])


def test_space_form_rot_ohne_vertrag_und_ohne_start_der_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(abnahme, "app_abfragen", lambda *a, **k: pytest.fail("App darf nicht starten"))
    ausgang, gruende = abnahme.space_form_pruefen(_space(tmp_path, vertrag=None), "notizen")
    assert ausgang == "rot" and gruende == ["Die Datei space.vertrag.json fehlt"]


def test_space_form_rot_wenn_ein_lesender_weg_nicht_antwortet(tmp_path: Path) -> None:
    kaputt = {**VERTRAG_GUT, "capabilities": [{"name": "custom.notizen.x", "writes": False, "weg": "GET /api/gibtsnicht"}]}
    ausgang, gruende = abnahme.space_form_pruefen(_space(tmp_path, vertrag=kaputt), "notizen")
    assert ausgang == "rot" and "GET /api/gibtsnicht" in gruende[0] and "404" in gruende[0]


def test_space_form_rot_wenn_die_seite_kein_html_liefert(tmp_path: Path) -> None:
    server = SERVER_SPACE.replace("'Content-Type': 'text/html'", "'Content-Type': 'text/plain'")
    ausgang, gruende = abnahme.space_form_pruefen(_space(tmp_path, server=server), "notizen")
    assert ausgang == "rot" and "GET /" in " ".join(gruende) and "text/html" in " ".join(gruende)


def test_space_form_rot_wenn_die_app_nicht_startet(tmp_path: Path) -> None:
    ausgang, gruende = abnahme.space_form_pruefen(_space(tmp_path, server="process.exit(3)\n// process.env.HOST"), "notizen")
    assert ausgang == "rot" and "beim Start beendet" in gruende[0]


def test_abnehmen_mit_form_space_ist_fertig_und_nennt_den_pruefer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(abnahme, "allgemein", lambda *a, **k: [])
    urteil = abnahme.abnehmen({"zielordner": str(_space(tmp_path)), "startbefehl": "npm start",
                               "form": "space", "space_kennung": "notizen", "pruefer": None})
    assert urteil["zustand"] == "fertig" and urteil["pruefer"] == "space-form" and urteil["pruefer_ausgang"] == "gruen"


def test_abnehmen_mit_form_space_und_fremder_adresse_ist_fehlgeschlagen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(abnahme, "allgemein", lambda *a, **k: [])
    html = "<title>N</title><script src='https://beispiel.invalid/x.js'></script>"
    urteil = abnahme.abnehmen({"zielordner": str(_space(tmp_path, html=html)), "startbefehl": "npm start",
                               "form": "space", "space_kennung": "notizen", "pruefer": None})
    assert urteil["zustand"] == "fehlgeschlagen" and "fremde Adresse" in urteil["satz"]


def test_abnehmen_ohne_form_bleibt_ungeprueft(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(abnahme, "allgemein", lambda *a, **k: [])
    urteil = abnahme.abnehmen({"zielordner": str(tmp_path), "startbefehl": None, "pruefer": None})
    assert urteil["zustand"] == "ungeprueft"
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest -q -p no:cacheprovider spaces/coding/tests/test_abnahme.py`
Expected: FAIL, `AttributeError: module 'spaces.coding.abnahme' has no attribute 'space_form_pruefen'`.

- [ ] **Step 3: Implement in `abnahme.py`**

- `app_abfragen`: der Rumpf von `app_antwortet` (Port wählen, starten, auf `/health` warten, im `finally` den Prozessbaum beenden), zusätzlich `HOST=127.0.0.1` in der Umgebung; nach dem ersten 200 je Weg ein `GET` mit 5 s Zeitgrenze. Ein HTTP-Fehler ergibt `(status, "")`, ein Verbindungsfehler `(0, "")`. `app_antwortet` ruft `app_abfragen(ziel, [])` und gibt nur den Grund zurück.
- `space_form_pruefen` in dieser Reihenfolge, beim ersten nicht leeren Schritt endet sie mit `"rot"`:
  1. `vertrag_lesen(ziel)`;
  2. `vertrag_pruefen(vertrag, kennung)` plus `seite_pruefen(ziel)` (beide Listen zusammen);
  3. `app_abfragen(ziel, ["/"] + lesende_wege(vertrag))`: Grund des Starts; `/` muss 200 mit einem Content-Type liefern, der mit `text/html` beginnt; jeder lesende Weg 200 mit `application/json`. Satz je Verstoß: `"GET <weg> antwortet mit <status> (<content_type oder 'ohne Content-Type'>), erwartet 200 mit <erwartet>"`.
- `abnehmen`: ist `auftrag.get("form") == space_form.FORM`, dann `pruefer, pruefer_gruende = space_form_pruefen(ziel, str(auftrag.get("space_kennung") or ""))` und `name = space_form.PRUEFER_NAME`; der Prüfer läuft nur, wenn die allgemeinen Regeln grün sind (sonst `("fehlt", [])`, das Urteil ist dann ohnehin `fehlgeschlagen`). Ohne die Form bleibt der Ablauf wie bisher.

- [ ] **Step 4: Run to verify they pass**

Run: `python -m pytest -q -p no:cacheprovider spaces/coding/tests/test_abnahme.py`
Expected: PASS, alle bisherigen Tests der Datei bleiben grün.

- [ ] **Step 5: Commit**

```bash
git add spaces/coding/abnahme.py spaces/coding/tests/test_abnahme.py
git commit -m "feat(coding): fester Pruefer der Space-Form in der Abnahme"
```

---

### Task 5: Gesamtlauf und Betriebsnotiz

**Files:**
- Modify: `spaces/coding/BETRIEB.md` (neuer Abschnitt „Auftragsform Space“)

**Interfaces:**
- Consumes: alles aus Task 1–4.
- Produces: nichts Neues im Code.

- [ ] **Step 1: Alle Testdateien einzeln laufen lassen**

Run je Datei: `python -m pytest -q -p no:cacheprovider spaces/coding/tests/<datei>.py` für alle `test_*.py` unter `spaces/coding/tests/`; vor jeder Datei freien RAM prüfen (mindestens 2,5 GB).
Expected: jede Datei PASS; die Zahlen der bisherigen 18 Dateien sind gleich oder höher, dazu `test_space_form.py`.

- [ ] **Step 2: Abschnitt in `BETRIEB.md` schreiben**

Inhalt, in dieser Reihenfolge: wie man einen Auftrag in Space-Form anlegt (`POST /api/auftrag` mit `"form": "space"`, Beispiel mit erfundenem Titel); was die Engine dann zusätzlich baut (`space.vertrag.json`, Seite, Wege unter `/api/`, `process.env.HOST`); was der Prüfer `space-form` prüft (die drei Schritte aus Task 4); was Stufe 1 nicht tut (kein Befördern, kein Eintrag in Registry oder App, kein Coder-Container; Verweis auf `CUSTOM_SPACE_ENTWURF.md`).

- [ ] **Step 3: Commit**

```bash
git add spaces/coding/BETRIEB.md
git commit -m "docs(coding): Auftragsform Space im Betriebshandbuch"
```

---

## Nicht in Stufe 1

- Kein Knopf und kein Kennzeichen auf der Seite des Project Space; die Form ist über `/api/stand` und `/api/liste` sichtbar.
- Keine feste Absicht für das Gehirn („baue einen Space“); der Auftrag kommt über die Schnittstelle mit `"form": "space"`.
- Kein Truth-Validator für schreibende Capabilities: der Vertrag der Stufe 1 hält nur fest, **dass** eine Capability schreibt. Die Pflicht aus der Spec greift beim Befördern (Stufe 4).
- Kein echter Lauf mit dem Abo. Der erste echte Auftrag in Space-Form braucht das Ja des Nutzers und kommt nach Merge und Neustart des Dienstes.
