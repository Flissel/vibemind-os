# Custom Space, Stufe 3 und 4 im Coding-Space: Befördern, Laufzeit, Entfernen – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ein geprüfter Auftrag in Space-Form lässt sich mit einem Knopf befördern: Sein Code landet in Gitea, er läuft als eigener Container auf der VM, steht in der Zusatzdatei für die App und lässt sich wieder entfernen.

**Architecture:** Vier kleine Module im Coding-Space: `custom_ablage` (Zusatzdatei und Plätze), `custom_gitea` (Repository und Marke), `custom_laufzeit` (Abbild und Container auf der VM, nur als Befehlslisten über ssh) und `custom_space` (Ablauf mit Vorbedingungen, im Hintergrund-Faden). Der Dienst bekommt drei Wege, die Seite einen Knopf. Alles Äußere (git, ssh, HTTP) ist als Argument austauschbar; Tests benutzen nie Netz, VM oder Docker.

**Tech Stack:** Python 3.11, nur Standardbibliothek (`tarfile`, `urllib`, `subprocess`, `threading`); die Seite ist reines JavaScript ohne Bibliothek; auf der VM Docker, Postgres 16 und ein Hilfsskript (Abschnitt „VM-Einrichtung“).

**Spec:** `spaces/coding/CUSTOM_SPACE_ENTWURF.md` (Zweig `cc/space-coding`): Abschnitte „Ziel“, „Ablauf“ 4–6, „Code: ein Repository je Projekt in Gitea“, „Daten“, „Sicherheitsgrenzen“, „Anzeige in der App“, „Festlegungen für Stufe 3 und 4“.

## Global Constraints

- Zweig `cc/custom-space` ab `origin/master`, Arbeitsbaum `C:\Users\User\ClaudeWork\coding-arbeit\w1`. Kein Push, kein Neustart eines Dienstes, kein Abo-Aufruf.
- Nur Standardbibliothek in `spaces/coding/*.py`.
- Tests: je Testdatei ein eigener Lauf, `python -m pytest -q -p no:cacheprovider spaces/coding/tests/<datei>.py`; vorher mindestens 2,5 GB RAM frei. Tests starten nie Docker, ssh, git gegen ein Netz, die VM oder ein Modell.
- Öffentliches Repo: keine echten Namen, Kennungen, Adressen oder Schlüssel; Beispiele erfinden (`beispiel.invalid`, `100.64.0.1`).
- Kein Geheimnis in einer Befehlszeile, in einer Ausgabe, in einem Log oder in der Zusatzdatei. Das Gitea-Token reist nur in der Umgebung des git-Prozesses und in einer HTTP-Kopfzeile. Das Datenbank-Passwort verlässt die VM nie.
- Ohne den Schalter `CODING_CUSTOM_AN` ändert sich nichts: kein Knopf, die neuen Wege antworten 409 mit einem Satz.
- `config/space_agent_registry.yml`, `spaces/_contract/`, das Submodul `coding-engine` und das äußere Repo werden nicht angefasst.
- Conventional Commits, Ende jeder Nachricht: `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.

### Feste Werte

| Name | Wert |
|---|---|
| Schalter | `CODING_CUSTOM_AN` (`1`, `true`, `ja`, `an`) |
| Zusatzdatei | `CODING_CUSTOM_DATEI`, Vorgabe `%LOCALAPPDATA%\VibeMind\custom-spaces.json` |
| Adresse der VM für Bindung und URL | `CODING_CUSTOM_ADRESSE` (IPv4, Pflicht) |
| Gitea | `CODING_GITEA_URL`, `CODING_GITEA_ORG`, `CODING_GITEA_TOKEN` |
| ssh-Ziel der VM | `CODING_VORSCHAU_VM` (über `vorschau.vm_ziel()`) |
| Plätze | genau 3; Ports `6201`, `6202`, `6203` |
| Kennung in der App | `custom-<kennung>` (Kennung mit `-` statt `_`) |
| Container | `custom-<kennung>` |
| Abbild | `custom-space/<kennung>:<marke>` |
| Volume | `custom-<kennung>-daten`, eingehängt unter `/data` |
| Netz zur Datenbank | `custom-spaces` (intern, vorhanden) |
| Umgebungsdatei auf der VM | `/home/debian/custom-spaces/<kennung>.env` (legt das Hilfsskript an) |
| Hilfsskript auf der VM | `/home/debian/custom-spaces/bin/space-db` mit `anlegen <kennung>` und `sperren <kennung>` |
| Marke | `v1`, `v2`, … (Zahl der vorhandenen Marken plus 1) |
| Speichergrenze je Space | `256m`, ohne Swap; `--cpus 0.5` |
| Zustände eines Eintrags | `wird_befoerdert`, `laeuft`, `gescheitert`, `wird_entfernt` |

Das feste Dockerfile eines Custom Space (wörtlich):

```dockerfile
FROM node:20-slim
WORKDIR /app
COPY . /app
RUN mkdir -p /data && chown -R node:node /app /data
USER node
ENV PORT=3100 HOST=0.0.0.0 DATA_DIR=/data NODE_ENV=production
EXPOSE 3100
CMD ["node", "src/server.js"]
```

## Review Focus

1. Zwei Klicks kurz hintereinander auf denselben Auftrag: es läuft genau eine Beförderung, der zweite Klick bekommt den Stand der laufenden. → Task 4.
2. Ein Schritt scheitert mitten im Ablauf (Push, Bau, Start): der Eintrag steht auf `gescheitert` mit einem Satz, der Platz ist wieder frei, ein halb gestarteter Container ist entfernt. → Task 4.
3. Die Zusatzdatei fehlt, ist leer oder kaputt: lesen ergibt eine leere Liste, schreiben legt sie neu an; eine kaputte Datei wird nicht still überschrieben, sondern vorher als `.kaputt` gesichert. → Task 1.
4. Ein vierter Space: Ablehnung mit einem klaren Satz, bevor irgendetwas außerhalb angefasst wird. → Task 4.
5. Ein Auftrag, dessen Code nach dem letzten App-Test repariert wurde und ungeprüft ist, oder der keine Space-Form hat: kein Knopf und Ablehnung auf dem Weg. → Task 4 und 5.

---

### Task 1: Zusatzdatei und Plätze (`custom_ablage.py`)

**Files:**
- Create: `spaces/coding/custom_ablage.py`
- Test: `spaces/coding/tests/test_custom_ablage.py`

**Interfaces:**
- Consumes: nichts.
- Produces:
  - `PORTS = (6201, 6202, 6203)`; `ZUSTAENDE = ("wird_befoerdert", "laeuft", "gescheitert", "wird_entfernt")`
  - `an() -> bool`; `datei() -> Path`
  - `lesen() -> List[Dict[str, Any]]`
  - `eintrag(kennung: str) -> Optional[Dict[str, Any]]`
  - `freier_port(eintraege: List[Dict[str, Any]]) -> Optional[int]` (ein `gescheitert`er Eintrag belegt keinen Platz)
  - `setzen(kennung: str, **felder: Any) -> Dict[str, Any]` (legt an oder ergänzt, schreibt atomar über eine `.tmp`-Datei und `os.replace`)
  - `loeschen(kennung: str) -> bool`
  - `app_id(kennung: str) -> str` → `"custom-" + kennung.replace("_", "-")`
  - `fuer_app(eintraege) -> List[Dict[str, str]]`: nur Einträge mit Zustand `laeuft`, je `{"id", "label", "icon", "color", "url"}`; `icon` und `color` kommen fest aus dem Platz (Port 6201: `"◆"`, `"#7c3aed"`; 6202: `"●"`, `"#0891b2"`; 6203: `"▲"`, `"#c2410c"`).

Die Zusatzdatei ist ein JSON-Objekt `{"version": 1, "spaces": [...], "app": [...]}`: `spaces` hält die vollen Einträge des Dienstes, `app` die Liste aus `fuer_app` für die Hülle. Ein Eintrag hat `kennung`, `titel`, `auftrag`, `port`, `url`, `marke`, `zustand`, `satz`, `zeit`. Ein Feld mit einem Geheimnis gibt es nicht; `setzen` lehnt die Feldnamen `token`, `passwort`, `password`, `secret`, `schluessel` mit `ValueError` ab.

- [ ] **Step 1: Write the failing tests**

```python
import json
from pathlib import Path
import pytest
from spaces.coding import custom_ablage as ablage


@pytest.fixture(autouse=True)
def _datei(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CODING_CUSTOM_DATEI", str(tmp_path / "custom-spaces.json"))
    return tmp_path / "custom-spaces.json"


def test_fehlende_leere_und_kaputte_datei(_datei: Path) -> None:
    assert ablage.lesen() == []
    _datei.write_text("", encoding="utf-8")
    assert ablage.lesen() == []
    _datei.write_text("{kaputt", encoding="utf-8")
    assert ablage.lesen() == []
    ablage.setzen("notizen", titel="Notizen", port=6201, zustand="wird_befoerdert")
    assert (_datei.parent / "custom-spaces.json.kaputt").read_text(encoding="utf-8") == "{kaputt"
    assert [e["kennung"] for e in ablage.lesen()] == ["notizen"]


def test_setzen_ergaenzt_und_schreibt_die_liste_fuer_die_app(_datei: Path) -> None:
    ablage.setzen("meine_notizen", titel="Meine Notizen", port=6201, zustand="wird_befoerdert")
    assert json.loads(_datei.read_text(encoding="utf-8"))["app"] == []          # noch nicht sichtbar
    ablage.setzen("meine_notizen", zustand="laeuft", url="http://100.64.0.1:6201/", marke="v1")
    roh = json.loads(_datei.read_text(encoding="utf-8"))
    assert roh["version"] == 1 and roh["spaces"][0]["titel"] == "Meine Notizen"
    assert roh["app"] == [{"id": "custom-meine-notizen", "label": "Meine Notizen", "icon": "◆",
                           "color": "#7c3aed", "url": "http://100.64.0.1:6201/"}]


def test_plaetze(_datei: Path) -> None:
    assert ablage.freier_port([]) == 6201
    for n, k in enumerate(("a_space", "b_space", "c_space")):
        ablage.setzen(k, titel=k, port=ablage.PORTS[n], zustand="laeuft")
    assert ablage.freier_port(ablage.lesen()) is None
    ablage.setzen("b_space", zustand="gescheitert")
    assert ablage.freier_port(ablage.lesen()) == 6202
    assert ablage.loeschen("a_space") is True and ablage.loeschen("a_space") is False


@pytest.mark.parametrize("feld", ["token", "passwort", "password", "secret", "schluessel"])
def test_kein_geheimnis_in_der_datei(feld: str) -> None:
    with pytest.raises(ValueError, match="Geheimnis"):
        ablage.setzen("notizen", **{feld: "x"})


def test_unbekannter_zustand_und_schalter(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="Zustand"):
        ablage.setzen("notizen", zustand="fertig")
    monkeypatch.delenv("CODING_CUSTOM_AN", raising=False)
    assert ablage.an() is False
    monkeypatch.setenv("CODING_CUSTOM_AN", "ja")
    assert ablage.an() is True
```

- [ ] **Step 2: Run to verify they fail** — `python -m pytest -q -p no:cacheprovider spaces/coding/tests/test_custom_ablage.py`, expected: ImportError.
- [ ] **Step 3: Implement `custom_ablage.py`.** Eine Modul-Sperre (`threading.Lock`) um jedes Lesen-Ändern-Schreiben. Die Datei wird mit `ensure_ascii=False, indent=2` geschrieben. Eine vorhandene Datei, die kein gültiges Objekt ist, wird vor dem ersten Schreiben nach `<datei>.kaputt` kopiert.
- [ ] **Step 4: Run to verify they pass.**
- [ ] **Step 5: Commit** — `feat(coding): Zusatzdatei und Plaetze der Custom Spaces`.

---

### Task 2: Repository und Marke in Gitea (`custom_gitea.py`)

**Files:**
- Create: `spaces/coding/custom_gitea.py`
- Test: `spaces/coding/tests/test_custom_gitea.py`

**Interfaces:**
- Consumes: nichts aus Task 1.
- Produces:
  - `class GiteaFehler(Exception)`
  - `einstellung() -> Tuple[str, str, str]` → `(url, org, token)`; fehlt etwas: `GiteaFehler("Gitea ist nicht eingerichtet: … fehlt")` mit dem Namen der Variable, nie mit einem Wert.
  - `dateien(ziel: Path) -> List[Path]`: alle Dateien unter `ziel`, ohne die Ordner `node_modules`, `.git`, `coverage`, `__pycache__`, `.venv`, `data`; höchstens 5000 Dateien und 100 MB, sonst `GiteaFehler`.
  - `repo_sichern(kennung: str, titel: str, abrufen=_api) -> None`: legt `<org>/<kennung>` privat an, wenn es fehlt (`GET /api/v1/repos/<org>/<kennung>` 404 → `POST /api/v1/orgs/<org>/repos` mit `{"name", "description", "private": true, "auto_init": false}`).
  - `naechste_marke(kennung: str, abrufen=_api) -> str`: `GET /api/v1/repos/<org>/<kennung>/tags` → `v<Anzahl + 1>`.
  - `hochladen(ziel: Path, kennung: str, marke: str, auftrag_id: str, ausfuehren=subprocess.run) -> str`: Arbeitskopie in einem Temp-Ordner (klonen, wenn das Repository schon Commits hat, sonst `git init -b main`), alten Inhalt außer `.git` löschen, `dateien(ziel)` hineinkopieren, committen mit der Nachricht `Stand <marke> aus Auftrag <auftrag_id>`, Marke setzen, `git push origin main --tags`. Liefert die Commit-Kennung. Der Temp-Ordner verschwindet immer.
  - `umgebung_fuer_git(token: str) -> Dict[str, str]`: `os.environ` plus `GIT_CONFIG_COUNT=1`, `GIT_CONFIG_KEY_0=http.extraHeader`, `GIT_CONFIG_VALUE_0=Authorization: token <token>`, `GIT_TERMINAL_PROMPT=0`.

- [ ] **Step 1: Write the failing tests.** Mit nachgemachtem `abrufen(methode, pfad, daten) -> (status, objekt)` und nachgemachtem `ausfuehren`, das die Befehlslisten und die übergebene Umgebung aufzeichnet:

```python
def test_token_steht_nie_in_einer_befehlszeile(tmp_path, monkeypatch) -> None:
    _einstellen(monkeypatch)                       # URL http://beispiel.invalid:3002, Org custom-spaces, Token "geheim-123"
    aufrufe = []
    def ausfuehren(argv, **k):
        aufrufe.append((argv, k.get("env") or {}))
        return _ok(stdout="abc1234\n")
    custom_gitea.hochladen(_projekt(tmp_path), "notizen", "v1", "c-beispiel-0001", ausfuehren=ausfuehren)
    assert aufrufe and all("geheim-123" not in " ".join(argv) for argv, _ in aufrufe)
    push = [u for argv, u in aufrufe if "push" in argv][0]
    assert push["GIT_CONFIG_VALUE_0"] == "Authorization: token geheim-123" and push["GIT_TERMINAL_PROMPT"] == "0"
    assert any(argv[-2:] == ["main", "--tags"] for argv, _ in aufrufe)


def test_repo_wird_privat_angelegt_wenn_es_fehlt(monkeypatch) -> None:
    _einstellen(monkeypatch)
    gesehen = []
    def abrufen(methode, pfad, daten=None):
        gesehen.append((methode, pfad, daten))
        return (404, {}) if methode == "GET" else (201, {})
    custom_gitea.repo_sichern("notizen", "Notizen", abrufen=abrufen)
    assert gesehen[1][0] == "POST" and gesehen[1][1] == "/api/v1/orgs/custom-spaces/repos"
    assert gesehen[1][2]["private"] is True and gesehen[1][2]["name"] == "notizen"


def test_naechste_marke_zaehlt_die_vorhandenen(monkeypatch) -> None:
    _einstellen(monkeypatch)
    assert custom_gitea.naechste_marke("notizen", abrufen=lambda *a, **k: (200, [])) == "v1"
    assert custom_gitea.naechste_marke("notizen", abrufen=lambda *a, **k: (200, [{"name": "v1"}, {"name": "v2"}])) == "v3"


def test_dateien_laesst_abhaengigkeiten_und_daten_aus(tmp_path) -> None:
    ziel = _projekt(tmp_path)                     # src/server.js, public/index.html, package.json, space.vertrag.json
    for ordner in ("node_modules/x", ".git", "data"):
        (ziel / ordner).mkdir(parents=True); (ziel / ordner / "datei").write_text("x", encoding="utf-8")
    namen = sorted(p.relative_to(ziel).as_posix() for p in custom_gitea.dateien(ziel))
    assert namen == ["package.json", "public/index.html", "space.vertrag.json", "src/server.js"]


def test_fehler_nennt_den_namen_nie_den_wert(monkeypatch) -> None:
    monkeypatch.setenv("CODING_GITEA_URL", "http://beispiel.invalid:3002"); monkeypatch.setenv("CODING_GITEA_ORG", "custom-spaces")
    monkeypatch.delenv("CODING_GITEA_TOKEN", raising=False)
    with pytest.raises(custom_gitea.GiteaFehler, match="CODING_GITEA_TOKEN"):
        custom_gitea.einstellung()


def test_git_fehler_wird_ein_satz_ohne_token(tmp_path, monkeypatch) -> None:
    _einstellen(monkeypatch)
    def ausfuehren(argv, **k):
        return _ok(code=128 if "push" in argv else 0, stderr="fatal: Authentication failed for geheim-123")
    with pytest.raises(custom_gitea.GiteaFehler) as fehler:
        custom_gitea.hochladen(_projekt(tmp_path), "notizen", "v1", "c-beispiel-0001", ausfuehren=ausfuehren)
    assert "geheim-123" not in str(fehler.value) and "push" in str(fehler.value)
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement `custom_gitea.py`.** `_api` nutzt einen Öffner ohne System-Proxy und ohne Weiterleitungen, Zeitgrenze 20 s, Kopfzeile `Authorization: token …`. Jede Fehlermeldung läuft durch eine Funktion, die das Token durch `<verdeckt>` ersetzt. git läuft mit `-c user.name="VibeMind Project Space" -c user.email="project-space@beispiel.invalid"` und der Umgebung aus `umgebung_fuer_git`; Zeitgrenze 120 s je Befehl.
- [ ] **Step 4: Run to verify they pass.**
- [ ] **Step 5: Commit** — `feat(coding): Custom Space - Repository und Marke in Gitea`.

---

### Task 3: Abbild und Container auf der VM (`custom_laufzeit.py`)

**Files:**
- Create: `spaces/coding/custom_laufzeit.py`
- Test: `spaces/coding/tests/test_custom_laufzeit.py`

**Interfaces:**
- Consumes: `custom_gitea.dateien(ziel)` aus Task 2; `vorschau.vm_ziel()`.
- Produces:
  - `class LaufzeitFehler(Exception)`
  - `DOCKERFILE: str` (der Text aus „Feste Werte“)
  - `paket(ziel: Path) -> bytes`: ein tar mit `Dockerfile` und allen `custom_gitea.dateien(ziel)`; jede Datei mit Modus `0644`, Besitzer 0, ohne Zeitstempel der Quelle (`mtime=0`), damit gleiche Inhalte gleiche Pakete ergeben.
  - `abbild(kennung: str, marke: str) -> str`; `container(kennung: str) -> str`; `volume(kennung: str) -> str`
  - `befehl_bauen(kennung, marke) -> List[str]`, `befehl_anlegen(kennung, marke, adresse, port) -> List[str]`, `befehl_netz(kennung) -> List[str]`, `befehl_starten(kennung) -> List[str]`, `befehl_weg(kennung) -> List[str]`, `befehl_db(aktion: str, kennung: str) -> List[str]`: jeweils die vollständige `ssh`-Befehlsliste.
  - `bauen(ziel, kennung, marke, ausfuehren=subprocess.run) -> None`
  - `starten(kennung, marke, adresse, port, ausfuehren=subprocess.run) -> None` (Datenbank anlegen, alten Container entfernen, anlegen, ans Netz hängen, starten)
  - `antwortet(adresse, port, zeitgrenze_s=40, abrufen=…, schlafen=time.sleep) -> Optional[str]` (None, wenn `GET /health` 200 liefert)
  - `entfernen(kennung, ausfuehren=subprocess.run) -> None` (Container weg, Rolle sperren; Volume und Abbild bleiben)

Die Befehlslisten, wörtlich (`Z` = `vorschau.vm_ziel()`, `K` = Kennung, jeder Befehl beginnt mit `["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "--", Z, …]`; der Rest ist **ein** Argument, zusammengesetzt nur aus den geprüften Werten):

- bauen: `docker build --memory 2g --memory-swap 2g -t custom-space/K:MARKE -` (das Paket kommt über die Standardeingabe; `DOCKER_BUILDKIT=0` davor)
- anlegen: `docker create --name custom-K --restart unless-stopped --memory 256m --memory-swap 256m --cpus 0.5 --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp --network bridge -p ADRESSE:PORT:3100 -v custom-K-daten:/data --env-file /home/debian/custom-spaces/K.env --label vibemind.custom=K --label vibemind.marke=MARKE custom-space/K:MARKE`
- netz: `docker network connect custom-spaces custom-K`
- starten: `docker start custom-K`
- weg: `docker rm -f custom-K`
- db: `/home/debian/custom-spaces/bin/space-db AKTION K` mit AKTION `anlegen` oder `sperren`

Vor jedem Zusammensetzen werden die Werte geprüft, sonst `LaufzeitFehler`: Kennung gegen `^[a-z][a-z0-9_]{2,30}$`, Marke gegen `^v[0-9]{1,4}$`, Adresse mit `ipaddress.IPv4Address`, Port in `(6201, 6202, 6203)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_befehl_anlegen_ist_gehaertet_und_bindet_nur_an_die_genannte_adresse(vm) -> None:   # vm: setzt CODING_VORSCHAU_VM=offload
    argv = custom_laufzeit.befehl_anlegen("notizen", "v1", "100.64.0.1", 6201)
    assert argv[:7] == ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "--", "offload"]
    text = argv[-1]
    for teil in ("--memory 256m", "--memory-swap 256m", "--cap-drop ALL", "--security-opt no-new-privileges",
                 "--read-only", "--tmpfs /tmp", "--network bridge", "-p 100.64.0.1:6201:3100",
                 "-v custom-notizen-daten:/data", "--env-file /home/debian/custom-spaces/notizen.env",
                 "--restart unless-stopped", "custom-space/notizen:v1"):
        assert teil in text
    assert "0.0.0.0" not in text and "--privileged" not in text and " -e " not in text


@pytest.mark.parametrize("kennung,marke,adresse,port", [
    ("notizen; rm -rf /", "v1", "100.64.0.1", 6201), ("notizen", "v1; id", "100.64.0.1", 6201),
    ("notizen", "v1", "100.64.0.1 -p 0.0.0.0:22:22", 6201), ("notizen", "v1", "100.64.0.1", 22),
    ("Notizen", "v1", "100.64.0.1", 6201), ("notizen", "latest", "100.64.0.1", 6201)])
def test_keine_einschleusung_ueber_die_werte(vm, kennung, marke, adresse, port) -> None:
    with pytest.raises(custom_laufzeit.LaufzeitFehler):
        custom_laufzeit.befehl_anlegen(kennung, marke, adresse, port)


def test_paket_enthaelt_dockerfile_und_nur_die_projektdateien(tmp_path) -> None:
    ziel = _projekt(tmp_path); (ziel / "node_modules").mkdir(); (ziel / "node_modules" / "x.js").write_text("x", encoding="utf-8")
    namen = sorted(tarfile.open(fileobj=io.BytesIO(custom_laufzeit.paket(ziel))).getnames())
    assert namen == ["Dockerfile", "package.json", "public/index.html", "space.vertrag.json", "src/server.js"]
    assert custom_laufzeit.paket(ziel) == custom_laufzeit.paket(ziel)               # gleiche Inhalte, gleiches Paket


def test_starten_in_fester_reihenfolge_und_bricht_beim_ersten_fehler_ab(vm) -> None:
    gesehen = []
    def ausfuehren(argv, **k):
        gesehen.append(argv[-1].split()[0:3]); return _ok(code=1 if "create" in argv[-1] else 0, stderr="kein Platz")
    with pytest.raises(custom_laufzeit.LaufzeitFehler, match="kein Platz"):
        custom_laufzeit.starten("notizen", "v1", "100.64.0.1", 6201, ausfuehren=ausfuehren)
    assert [g[0:2] for g in gesehen][-1] == ["docker", "create"] and not any(g[1] == "start" for g in gesehen)
    assert gesehen[0][0].endswith("space-db") and gesehen[1][0:2] == ["docker", "rm"]


def test_bauen_schickt_das_paket_ueber_die_standardeingabe(vm, tmp_path) -> None:
    gesehen = {}
    def ausfuehren(argv, **k):
        gesehen.update(argv=argv, eingabe=k.get("input")); return _ok()
    custom_laufzeit.bauen(_projekt(tmp_path), "notizen", "v1", ausfuehren=ausfuehren)
    assert gesehen["argv"][-1].endswith("-t custom-space/notizen:v1 -") and gesehen["eingabe"][:5] != b""
    assert "DOCKER_BUILDKIT=0" in gesehen["argv"][-1] and "--memory 2g" in gesehen["argv"][-1]


def test_entfernen_laesst_volume_und_abbild(vm) -> None:
    gesehen = []
    custom_laufzeit.entfernen("notizen", ausfuehren=lambda argv, **k: gesehen.append(argv[-1]) or _ok())
    assert gesehen == ["docker rm -f custom-notizen", "/home/debian/custom-spaces/bin/space-db sperren notizen"]


def test_antwortet_wartet_und_gibt_einen_grund(monkeypatch) -> None:
    antworten = iter([0, 0, 200])
    assert custom_laufzeit.antwortet("100.64.0.1", 6201, abrufen=lambda url: next(antworten), schlafen=lambda s: None) is None
    grund = custom_laufzeit.antwortet("100.64.0.1", 6201, zeitgrenze_s=0, abrufen=lambda url: 503, schlafen=lambda s: None)
    assert grund and "/health" in grund and "503" in grund
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement `custom_laufzeit.py`.** Zeitgrenzen: bauen 600 s, jeder andere Befehl 90 s. Fehlermeldungen tragen die letzte Zeile der Fehlerausgabe, gekürzt auf 300 Zeichen. Fehlt `vorschau.vm_ziel()`, wirft jede Funktion `LaufzeitFehler("Die VM ist nicht eingestellt (CODING_VORSCHAU_VM).")`. Der Abruf von `/health` nutzt einen Öffner ohne Proxy und ohne Weiterleitungen.
- [ ] **Step 4: Run to verify they pass.**
- [ ] **Step 5: Commit** — `feat(coding): Custom Space - Abbild und Container auf der VM`.

---

### Task 4: Der Ablauf: befördern und entfernen (`custom_space.py`)

**Files:**
- Create: `spaces/coding/custom_space.py`
- Test: `spaces/coding/tests/test_custom_space.py`

**Interfaces:**
- Consumes: Task 1 (`custom_ablage`), Task 2 (`custom_gitea`), Task 3 (`custom_laufzeit`); `pipeline._laden`, `pipeline.stand`; `space_form.FORM`.
- Produces:
  - `class CustomFehler(Exception)`
  - `befoerderbar(sicht: Dict[str, Any]) -> Optional[str]`: None, wenn der Auftrag befördert werden darf, sonst der Grund als Satz. Erlaubt nur: `form == "space"`, Zustand des Auftrags `fertig`, Abnahme `fertig`, und entweder kein Feld `pruefung` oder `pruefung.zustand == "fertig_zum_testen"`.
  - `befoerdern(auftrag_id: str, *, im_hintergrund: bool = True, schritte: Optional[Schritte] = None) -> Dict[str, Any]`: prüft alles, belegt den Platz (Zustand `wird_befoerdert`), startet den Ablauf und liefert den Eintrag.
  - `entfernen(kennung: str, *, im_hintergrund: bool = True, schritte: Optional[Schritte] = None) -> Dict[str, Any]`
  - `liste() -> List[Dict[str, Any]]`
  - `Schritte`: ein kleines Objekt mit den austauschbaren Funktionen `repo_sichern`, `naechste_marke`, `hochladen`, `bauen`, `starten`, `antwortet`, `entfernen`; die Vorgabe zeigt auf die echten aus Task 2 und 3.

Ablauf von `befoerdern` nach den Prüfungen, jeder Schritt setzt vorher den `satz` des Eintrags (für die Seite): „Code wird in Gitea abgelegt.“, „Das Abbild wird gebaut.“, „Der Space wird gestartet.“, „Der Space antwortet.“ Am Ende: Zustand `laeuft`, `url = http://<CODING_CUSTOM_ADRESSE>:<port>/`, `marke`, `zeit`. Scheitert ein Schritt: `custom_laufzeit.entfernen` wird versucht (Fehler dabei nur ins Log), der Eintrag bekommt Zustand `gescheitert` und als `satz` den Grund; ein Geheimnis kann darin nicht stehen, weil Task 2 es verdeckt.

Reihenfolge der Prüfungen (die erste, die greift, wirft `CustomFehler` mit genau diesem Satz, **bevor** Gitea oder die VM angefasst werden):
1. Schalter aus → „Eigene Spaces sind noch nicht eingeschaltet.“
2. `befoerderbar` → dessen Satz.
3. `CODING_CUSTOM_ADRESSE` fehlt oder ist keine IPv4-Adresse → „Die Adresse der VM für eigene Spaces ist nicht eingestellt.“
4. Für dieselbe Kennung läuft schon eine Beförderung oder ein Entfernen → **kein Fehler**: der vorhandene Eintrag wird zurückgegeben, nichts startet.
5. Kein Eintrag für diese Kennung und kein freier Platz → „Es laufen schon 3 eigene Spaces. Entferne zuerst einen.“

Eine Beförderung für eine Kennung, die schon `laeuft`, ist eine neue Fassung: gleicher Port, nächste Marke.

- [ ] **Step 1: Write the failing tests.** Mit einer Fixture, die einen Auftrag in Space-Form mit grüner Abnahme und `pruefung.zustand = "fertig_zum_testen"` in die Ablage der Pipeline schreibt (wie `_ablage` in `test_pruefschleife.py`), und nachgemachten `Schritten`, die ihre Aufrufe aufzeichnen:

```python
def test_gruener_weg_endet_laufend_mit_url_und_marke(auftrag, schritte) -> None:
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "laeuft" and eintrag["url"] == "http://100.64.0.1:6201/" and eintrag["marke"] == "v1"
    assert schritte.gesehen == ["repo_sichern", "naechste_marke", "hochladen", "bauen", "starten", "antwortet"]
    assert custom_ablage.fuer_app(custom_ablage.lesen())[0]["id"] == "custom-notizen"


@pytest.mark.parametrize("schritt", ["hochladen", "bauen", "starten", "antwortet"])
def test_scheitert_ein_schritt_ist_der_platz_wieder_frei_und_der_container_weg(auftrag, schritte, schritt) -> None:
    schritte.scheitert = schritt
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "gescheitert" and eintrag["satz"]
    assert schritte.gesehen[-1] == "entfernen" and custom_ablage.freier_port(custom_ablage.lesen()) == 6201
    assert custom_ablage.fuer_app(custom_ablage.lesen()) == []


def test_zwei_klicks_starten_nur_eine_befoerderung(auftrag, schritte) -> None:
    custom_ablage.setzen("notizen", titel="Notizen", port=6201, zustand="wird_befoerdert", auftrag=auftrag)
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["zustand"] == "wird_befoerdert" and schritte.gesehen == []


def test_vierter_space_wird_abgelehnt_bevor_etwas_passiert(auftrag, schritte) -> None:
    for n, k in enumerate(("a_space", "b_space", "c_space")):
        custom_ablage.setzen(k, titel=k, port=custom_ablage.PORTS[n], zustand="laeuft")
    with pytest.raises(custom_space.CustomFehler, match="schon 3 eigene Spaces"):
        custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == []


@pytest.mark.parametrize("aenderung,teil", [
    ({"form": None}, "Space-Form"), ({"abnahme": {"zustand": "ungeprueft"}}, "Abnahme"),
    ({"pruefung": {"zustand": "nicht_geprueft", "code_geaendert": True}}, "App-Test"),
    ({"pruefung": {"zustand": "gescheitert"}}, "App-Test"), ({"pruefung": {"zustand": "in_pruefung"}}, "läuft")])
def test_nicht_befoerderbar(auftrag_mit, schritte, aenderung, teil) -> None:
    with pytest.raises(custom_space.CustomFehler, match=teil):
        custom_space.befoerdern(auftrag_mit(**aenderung), im_hintergrund=False, schritte=schritte)
    assert schritte.gesehen == []


def test_neue_fassung_behaelt_den_port(auftrag, schritte) -> None:
    custom_ablage.setzen("notizen", titel="Notizen", port=6202, zustand="laeuft", marke="v1", auftrag="c-alt")
    schritte.marke = "v2"
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    assert eintrag["port"] == 6202 and eintrag["marke"] == "v2" and eintrag["zustand"] == "laeuft"


def test_entfernen_nimmt_den_space_aus_der_app_und_laesst_die_daten(auftrag, schritte) -> None:
    custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
    custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)
    assert custom_ablage.eintrag("notizen") is None and schritte.gesehen[-1] == "entfernen"
    with pytest.raises(custom_space.CustomFehler, match="gibt es nicht"):
        custom_space.entfernen("notizen", im_hintergrund=False, schritte=schritte)


def test_schalter_aus(auftrag, schritte, monkeypatch) -> None:
    monkeypatch.delenv("CODING_CUSTOM_AN")
    with pytest.raises(custom_space.CustomFehler, match="noch nicht eingeschaltet"):
        custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte)
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement `custom_space.py`.** Eine Modul-Sperre um „prüfen und Platz belegen“, damit zwei gleichzeitige Aufrufe nicht denselben Platz nehmen. Im Hintergrund läuft der Ablauf in einem Daemon-Faden `custom-<kennung>`; eine unerwartete Ausnahme im Faden endet wie ein gescheiterter Schritt mit dem Satz „Die Beförderung brach ab (<Art der Ausnahme>).“
- [ ] **Step 4: Run to verify they pass.**
- [ ] **Step 5: Commit** — `feat(coding): Custom Space befoerdern und entfernen`.

---

### Task 5: Wege im Dienst und Knopf auf der Seite

**Files:**
- Modify: `spaces/coding/dienst.py` (`lesen`: neuer Weg `/api/custom`; `seite_schreiben`: zwei Wege; `Handler`: nichts)
- Modify: `spaces/coding/engine_huelle.py` (Sicht des Auftrags: Feld `befoerderbar`)
- Modify: `spaces/coding/seite/seite.js`, `spaces/coding/seite/seite.html`, `spaces/coding/seite/seite.css`
- Test: `spaces/coding/tests/test_dienst.py`

**Interfaces:**
- Consumes: `custom_space.befoerdern`, `entfernen`, `liste`, `befoerderbar`, `CustomFehler`; `custom_ablage.an`.
- Produces:
  - `GET /api/custom` → `{"an": bool, "spaces": [Einträge], "plaetze": 3}`
  - `POST /seite/custom/befoerdern` mit `{"auftrag": "<id>"}` → 202 mit dem Eintrag; `CustomFehler` → 409 `{"error": "custom", "satz": …}`
  - `POST /seite/custom/entfernen` mit `{"kennung": "<kennung>"}` → 202; `CustomFehler` → 409
  - Sicht des Auftrags: `"befoerderbar": {"ja": bool, "satz": str | None}`; nur für Aufträge mit `form == "space"`, sonst `None`. Ist der Schalter aus, ist das Feld `None`.
  - Seite: im Kopf des gewählten Auftrags ein Knopf „Als eigenen Space übernehmen“, nur sichtbar, wenn `befoerderbar.ja`; darunter eine Zeile mit dem `satz` des Eintrags, solange `wird_befoerdert`, und danach „Dein Space läuft. Nach einem Neustart der App erscheint er dort.“ mit der Adresse als Text. Für einen laufenden Space ein Knopf „Space entfernen“, der vor dem Senden mit `confirm("Space „<Titel>“ entfernen? Seine Daten bleiben erhalten.")` nachfragt.

Die Seitenwege sind wie die vorhandenen nur von der eigenen Seite erreichbar (der vorhandene Zufallswert im Kopf `X-Vibemind-Seite`); daran ändert diese Aufgabe nichts.

- [ ] **Step 1: Write the failing tests** (in `test_dienst.py`, mit den vorhandenen Helfern `laufend`, `_frage`, `_seite`, `_engine_auftrag`):

```python
def test_custom_wege_sind_ohne_schalter_zu(laufend, monkeypatch) -> None:
    url, _ = laufend
    monkeypatch.delenv("CODING_CUSTOM_AN", raising=False)
    assert json.loads(_frage(url + "/api/custom")[2]) == {"an": False, "spaces": [], "plaetze": 3}
    status, _, koerper = _frage(url + "/seite/custom/befoerdern", {"auftrag": "c-dienst-0009"}, _seite(url))
    assert status == 409 and "noch nicht eingeschaltet" in json.loads(koerper)["satz"]


def test_befoerdern_ueber_die_seite_gibt_202_und_ruft_den_ablauf(laufend, monkeypatch) -> None:
    url, _ = laufend
    monkeypatch.setenv("CODING_CUSTOM_AN", "1")
    gerufen = []
    monkeypatch.setattr(dienst.custom_space, "befoerdern",
                        lambda auftrag: gerufen.append(auftrag) or {"kennung": "notizen", "zustand": "wird_befoerdert"})
    status, _, koerper = _frage(url + "/seite/custom/befoerdern", {"auftrag": "c-dienst-0009"}, _seite(url))
    assert status == 202 and gerufen == ["c-dienst-0009"] and json.loads(koerper)["zustand"] == "wird_befoerdert"


def test_befoerdern_ohne_seitenkopf_wird_abgelehnt(laufend, monkeypatch) -> None:
    url, _ = laufend
    monkeypatch.setattr(dienst.custom_space, "befoerdern", lambda auftrag: pytest.fail("darf nicht laufen"))
    assert _frage(url + "/seite/custom/befoerdern", {"auftrag": "c-dienst-0009"})[0] == 403


def test_sicht_zeigt_befoerderbar_nur_fuer_space_auftraege(monkeypatch) -> None:
    monkeypatch.setenv("CODING_CUSTOM_AN", "1")
    ohne = _engine_auftrag(abnahme=GRUEN_URTEIL)
    mit = _engine_auftrag(auftrag_id="c-dienst-0010", abnahme=GRUEN_URTEIL, form="space", space_kennung="notizen",
                          pruefung={"zustand": "fertig_zum_testen", "runde": 1, "runden": [], "satz": ""})
    assert pipeline.stand(ohne)["befoerderbar"] is None
    assert pipeline.stand(mit)["befoerderbar"] == {"ja": True, "satz": None}


def test_seite_hat_den_knopf_und_setzt_keine_fremde_adresse() -> None:
    skript = (Path(dienst.__file__).parent / "seite" / "seite.js").read_text(encoding="utf-8")
    assert "Als eigenen Space übernehmen" in skript and "/seite/custom/befoerdern" in skript
    assert "/seite/custom/entfernen" in skript and "confirm(" in skript
    assert ".href" not in skript            # die Adresse des Space erscheint als Text, nie als Link aus Daten
```

Der vorhandene Test der Seite, der die Zuweisungen an `.src` zählt, bleibt unverändert grün: der neue Code weist nichts an `.src` oder `.href` zu.

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement.** In `seite.js` die vorhandenen Helfer `el`, `sendeSeite`, `holen` benutzen; alle Texte aus Daten kommen über `textContent` in die Seite. Die Seite fragt `/api/custom` im vorhandenen Takt mit ab, solange ein Eintrag `wird_befoerdert` oder `wird_entfernt` ist.
- [ ] **Step 4: Run to verify they pass** — `test_dienst.py`, danach `test_oberflaechen.py` und `test_pipeline.py` je einzeln.
- [ ] **Step 5: Commit** — `feat(coding): Knopf "Als eigenen Space uebernehmen" und Wege im Dienst`.

---

### Task 6: Daten überstehen einen Neustart, und das Handbuch

**Files:**
- Modify: `spaces/coding/engine_aufgaben.py` (SERVER-Zusatz für die Form „Space“)
- Modify: `spaces/coding/abnahme.py` (`app_abfragen`: `DATA_DIR` in der Umgebung der gestarteten App)
- Modify: `spaces/coding/BETRIEB.md` (Abschnitt „Eigene Spaces befördern“)
- Test: `spaces/coding/tests/test_engine_aufgaben.py`, `spaces/coding/tests/test_abnahme.py`

**Interfaces:**
- Consumes: nichts Neues.
- Produces: der Auftragstext nennt `DATA_DIR`; bei der Abnahme läuft die App mit `DATA_DIR=<temporärer Ordner>`, der danach verschwindet.

- [ ] **Step 1: Write the failing tests**

```python
def test_form_space_nennt_den_datenordner() -> None:
    entwurf = engine_aufgaben.entwurf_aus_satz("Notizen anlegen und lesen.", "x1", titel="Notizen")
    mit = " ".join(a["description"] for d in engine_aufgaben.aufgabendateien(entwurf, ohne_npm=True, form="space").values() for a in d["tasks"])
    ohne = " ".join(a["description"] for d in engine_aufgaben.aufgabendateien(entwurf, ohne_npm=True).values() for a in d["tasks"])
    assert "process.env.DATA_DIR" in mit and "process.env.DATA_DIR" not in ohne
```

und in `test_abnahme.py`: ein Testserver, der unter `/api/ort` den Wert von `process.env.DATA_DIR` als JSON liefert; `app_abfragen` liefert für `/api/ort` 200, und der genannte Ordner existiert nach dem Aufruf nicht mehr und lag nicht im Zielordner.

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement.** Zusatz zur Aufgabe SERVER für die Form „Space“, wörtlich: `"- Daten, die einen Neustart ueberstehen sollen, liegen als JSON-Dateien im Ordner process.env.DATA_DIR (Vorgabe ./data); lege den Ordner beim Start an. Schreibe nie ausserhalb dieses Ordners.\n"`. In `app_abfragen` ein `tempfile.TemporaryDirectory` um den Start. Der Handbuch-Abschnitt beschreibt: den Schalter und die Variablen (nur Namen), den Ablauf des Beförderns mit seinen vier Schritten, was auf der VM entsteht (Container, Volume, Schema), dass die App den Space erst nach einem Neustart zeigt, was „Space entfernen“ tut und was bleibt, und die Grenzen (3 Plätze, 256 MB, erreichbar nur über das Tailnet, keine Anmeldung an der Seite).
- [ ] **Step 4: Run to verify they pass**, danach alle Testdateien unter `spaces/coding/tests/` einzeln.
- [ ] **Step 5: Commit** — `feat(coding): Custom Space - Datenordner und Handbuch`.

---

## VM-Einrichtung (nicht für Subagenten; macht die Sitzung selbst, mit Claim und Bescheid)

1. Ordner `/home/debian/custom-spaces/{bin,sicherung}` (0700).
2. Netz `custom-spaces`: intern, eigenes kleines Subnetz neben den vorhandenen des Coding-Space.
3. Container `custom-spaces-db`: `postgres:16-alpine`, nur im Netz `custom-spaces`, kein veröffentlichter Port, Volume `custom-spaces-db-daten`, Speichergrenze 512 MB, `restart unless-stopped`; das Passwort des Verwalters wird auf der VM erzeugt und liegt nur in `/home/debian/custom-spaces/db.env` (0600).
4. Skript `bin/space-db`: `anlegen <kennung>` legt Schema und Rolle `custom_<kennung>` mit Zufallspasswort an (Rechte nur im eigenen Schema, Verbindungsgrenze 5, `statement_timeout` 10 s) und schreibt `<kennung>.env` mit `DATABASE_URL`; ein zweiter Aufruf ändert nichts. `sperren <kennung>` setzt die Rolle auf `NOLOGIN`. Die Kennung wird gegen `^[a-z][a-z0-9_]{2,30}$` geprüft.
5. Abbild `node:20-slim` vorab holen.
6. Tägliche Sicherung der Datenbank nach `sicherung/` (7 Stände).
7. `sperren-pruefen` laufen lassen.
8. Wellen-Weg (`~/wellen-hochfahren.sh`): Sobald der erste Custom Space läuft, bekommt die Datenbank eine eigene, frühere Welle (`^custom-spaces-db$`) und die Space-Container eine spätere (`^custom-`), damit kein Space vor seiner Datenbank startet. Solange nur die Datenbank läuft, nimmt die letzte Welle sie mit. Die Änderung am Skript ist ein eigener Eingriff mit dem Ja des Nutzers und Claim.
9. Jeder Eingriff an der VM braucht das ausdrückliche Ja des Nutzers zu genau diesem Eingriff, einen Claim im Vault und im WORKBOARD und vorher Bescheid an die Koordination.

## Vorschlag für das äußere Repo (nur Vorschlag, baut die Koordination)

`scripts/project_space_dienst.ps1`: Schalterdatei `custom.an` im Log-Ordner; ist sie da, setzt das Skript `CODING_CUSTOM_AN=1` und reicht `CODING_GITEA_URL`, `CODING_GITEA_ORG`, `CODING_GITEA_TOKEN` und `CODING_CUSTOM_ADRESSE` aus der `.env` in die Umgebung des Dienstes, sonst nicht. Nach dem Start werden die Werte in der Shell wieder geleert, wie beim Gateway-Token.

## Nicht in diesem Plan

- Die Aufnahme der Zusatzdatei in die App (Hülle, anderes Repo); die Datei und ihr Feld `app` sind die Schnittstelle.
- Events über das Gehirn (Stufe 5) und der Coder-Container (Stufe 2).
- Ein Datenbank-Treiber in der gebauten App: `DATABASE_URL` liegt bereit, benutzt wird im ersten Schritt `DATA_DIR`.
- Anmeldung an der Seite eines Custom Space.
