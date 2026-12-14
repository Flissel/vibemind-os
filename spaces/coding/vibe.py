"""Vibe-Coder: ein Satz wird ein Zug der Claude-Code-CLI im Ordner der App (Stufen V2/V3).

Entscheid des Betreibers (28.11.): Der Vibe-Coder ist die Claude-Code-CLI ueber das Abo.
Dieser Teil des Dienstes sorgt fuer alles um den Aufruf herum; den Aufruf selbst macht der
``aufrufer`` (Abo-Weg, siehe ``abo_aufrufer``). Ohne Aufrufer und ohne Schalter passiert nichts.

Ein Zug:
1. Schalter ``CODING_VIBE_AN`` muss an sein; es laeuft hoechstens ein Zug zugleich; eine eigene
   Tagesgrenze (``CODING_VIBE_TAGESGRENZE``, Vorgabe 100) zaehlt jeden Aufruf mit.
2. Der Ordner ist ``out`` des gewaehlten Auftrags unter der Arbeitswurzel. Er wird hier
   festgelegt, nie aus dem Satz (P10 a).
3. Vor dem Zug wird ein unsauberer Stand festgehalten, damit "Rueckgaengig" genau den Zug trifft.
4. Die CLI darf Befehle vorschlagen (Zeilen ``BEFEHL: …``). Der Dienst fuehrt sie nur in der
   Sandbox aus (``sandbox.befehl``) und gibt das Ergebnis in einem weiteren Aufruf zurueck,
   hoechstens ``RUNDEN`` Aufrufe je Zug.
5. Danach: ein git-Commit ``vibe: <Satz>`` im Ordner der App; der Verlauf liegt in
   ``<projekt>/vibe.jsonl``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from spaces.coding import pipeline, sandbox, vorschau
from spaces.coding import prozess as prozesse

logger = logging.getLogger(__name__)

Aufrufer = Callable[[str, Path, str], str]  # (prompt, ordner, systemtext) -> antworttext

RUNDEN = 3
BEFEHLE_JE_RUNDE = 3
SATZ_MAX = 4000
HAND_SATZ = "Der Code wurde von Hand nachgebessert und ist seitdem nicht getestet; eine neue Abnahme ist nötig."
# Zustaende der Pruefschleife, in denen sie selbst arbeitet (Woerter aus pruefschleife.py; kein Import: Zirkel).
_SCHLEIFE_LAEUFT = ("wartet_auf_sandbox", "in_pruefung", "in_reparatur")
VERLAUF = "vibe.jsonl"
# Aus der Pruefschleife (aus_schleife=True) fuehrt der Dienst nur diese Befehle aus, genau so geschrieben.
BEFEHLE_SCHLEIFE = ("npm test", "npm run build", "npm run lint")
# Der git-Speicher des Vibe-Coders liegt NICHT im Ordner der App: ``out`` ist in die Sandbox eingehaengt
# und dort beschreibbar. Ein ``out/.git/config`` mit z. B. core.fsmonitor wuerde sonst am Rechner laufen.
# Darum: eigener Speicher ``<projekt>/.vibe-git`` (nicht eingehaengt), ``out/.git`` wird nie gelesen,
# keine System- und Benutzer-Config, gefaehrliche Schalter aus. Ein verschachteltes ``.git`` unter ``out``
# (Unterordner) wuerde git als eingebettetes Repo/Submodul lesen - samt dessen Config (fsmonitor) in einem
# Kindprozess, an dem unsere ``-c``-Schalter nicht sicher ankommen. Darum: vor jedem git-Schritt ablehnen,
# Submodule ganz aus.
GIT_SPEICHER = ".vibe-git"
_GIT = ["git", "-c", "user.name=VibeMind Vibe-Coder", "-c", "user.email=vibe-coder@localhost",
        "-c", "commit.gpgsign=false", "-c", "core.fsmonitor=false",
        "-c", "submodule.recurse=false", "-c", "diff.ignoreSubmodules=all", "-c", "status.submoduleSummary=false",
        "-c", "core.pager=cat", "-c", "diff.external=", "-c", "core.sshCommand=", "-c", "protocol.allow=never",
        "-c", "core.untrackedCache=false"]
_GIT_UMGEBUNG = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0",
                 "GIT_OPTIONAL_LOCKS": "0"}
_BEFEHL = re.compile(r"^\s*BEFEHL:\s*(.+?)\s*$", re.MULTILINE)
_SHA = re.compile(r"^[0-9a-f]{7,40}$")
_sperre = threading.Lock()
_zaehler: Dict[str, int] = {}

SYSTEM = """Du bist der Vibe-Coder von VibeMind. Du bessert eine fertig erzeugte App nach: Fehler und Oberfläche.
Du arbeitest nur im aktuellen Ordner; er ist die App. Ändere Dateien mit deinen Werkzeugen (Read, Glob, Grep, Edit, Write).
Du hast keine Shell. Wenn du einen Befehl brauchst (Tests, npm), schreib ihn als eigene Zeile:
BEFEHL: npm test
Der Dienst führt ihn in der Sandbox der App aus und schickt dir die Ausgabe. Höchstens drei Befehle je Antwort.
Antworte auf Deutsch, kurz: was du geändert hast und warum. Erfinde keine Ergebnisse von Befehlen."""


class VibeFehler(Exception):
    """Der Zug kann nicht stattfinden; der Text ist fuer Menschen."""


def an() -> bool:
    return os.environ.get("CODING_VIBE_AN", "").strip().lower() in {"1", "true", "ja", "an"}


def tagesgrenze() -> int:
    try:
        return max(0, int(os.environ.get("CODING_VIBE_TAGESGRENZE", "100")))
    except ValueError:
        return 100


def _heute() -> str:
    return time.strftime("%Y-%m-%d")


def _aufruf_buchen() -> None:
    tag = _heute()
    for alt in [k for k in _zaehler if k != tag]:
        del _zaehler[alt]
    if _zaehler.get(tag, 0) >= tagesgrenze():
        raise VibeFehler(f"Die Tagesgrenze von {tagesgrenze()} Aufrufen des Vibe-Coders ist erreicht.")
    _zaehler[tag] = _zaehler.get(tag, 0) + 1


def ordner(auftrag: Dict[str, Any]) -> Path:
    """``out`` des Auftrags, aufgeloest und unter der Arbeitswurzel; sonst Fehler."""
    roh = auftrag.get("zielordner")
    if auftrag.get("art") != "engine" or not roh:
        raise VibeFehler("Dieser Lauf hat keine App, die man nachbessern kann.")
    pfad = Path(str(roh))
    wurzel = pipeline.arbeitswurzel()
    if not pfad.is_dir() or not pipeline._unter_wurzel(pfad, wurzel) or pfad.resolve() in (wurzel, wurzel.parent) \
            or pfad.resolve().parent == wurzel:
        raise VibeFehler("Der Ordner der App liegt nicht unter der Arbeitswurzel.")
    return pfad.resolve()


def speicher(o: Path) -> Path:
    """Der git-Speicher des Vibe-Coders: neben ``out``, im Projektordner, nie in der Sandbox."""
    return o.parent / GIT_SPEICHER


def verschachtelt(o: Path) -> List[str]:
    """Jedes ``.git`` (Ordner oder Datei) unter ``o`` ausser dem eigenen der Engine direkt in ``o``."""
    funde: List[str] = []
    for wurzel, ordner_liste, dateien in os.walk(o):
        hier = Path(wurzel)
        if ".git" in ordner_liste:
            ordner_liste.remove(".git")  # nie hineinsteigen
            if hier != o:
                funde.append((hier / ".git").relative_to(o).as_posix())
        if ".git" in dateien and hier != o:
            funde.append((hier / ".git").relative_to(o).as_posix())
    return sorted(funde)


def _git(ordner_: Path, *args: str, ausfuehren: Callable[..., Any] = prozesse.run) -> subprocess.CompletedProcess:
    if args[:1] != ("init",):
        funde = verschachtelt(ordner_)
        if funde:
            raise VibeFehler("In der App liegt ein eingebettetes git-Repository (" + ", ".join(funde[:3])
                             + "). Aus Sicherheitsgruenden halte ich keinen Stand fest; bitte entfernen.")
    umgebung = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    umgebung.update(_GIT_UMGEBUNG)
    # Hooks aus einem Ordner, den es nie gibt, im eigenen Speicher (ausserhalb von ``out``, absolut; ``/dev/null``
    # hiesse unter Windows ``C:\dev\null``, ``nul`` waere relativ zum Arbeitsbaum).
    keine_hooks = f"core.hooksPath={speicher(ordner_) / 'keine-hooks'}"
    return ausfuehren([*_GIT, "-c", keine_hooks, f"--git-dir={speicher(ordner_)}", f"--work-tree={ordner_}", *args],
                      cwd=str(ordner_.parent), env=umgebung, capture_output=True, text=True, timeout=60,
                      encoding="utf-8", errors="replace")


def _git_pflicht(o: Path, *args: str) -> subprocess.CompletedProcess:
    """Wie ``_git``, aber ein Rueckgabecode ungleich 0 ist ein ``VibeFehler`` mit einem Satz (ohne git-Ausgabe)."""
    ergebnis = _git(o, *args)
    if ergebnis.returncode != 0:
        raise VibeFehler(f"git {args[0]} ist im Ordner der App fehlgeschlagen. Bitte noch einmal versuchen.")
    return ergebnis


def _sicherstellen(o: Path) -> None:
    """Ein git-Stand fuer den Ordner der App; ein unsauberer Stand wird vorher festgehalten."""
    if not speicher(o).exists():
        _git_pflicht(o, "init", "-q")
        # Der eigene git-Ordner der Engine in ``out`` gehoert nicht in den Stand.
        ausschluss = speicher(o) / "info" / "exclude"
        ausschluss.parent.mkdir(parents=True, exist_ok=True)
        ausschluss.write_text(".git\n", encoding="utf-8")
    if _git_pflicht(o, "status", "--porcelain", "--ignore-submodules=all").stdout.strip():
        _git_pflicht(o, "add", "-A")
        _git_pflicht(o, "commit", "-q", "-m", "vibe: Stand vor dem Nachbessern")


def _geaendert(o: Path) -> List[str]:
    jetzt = _git_pflicht(o, "status", "--porcelain", "--ignore-submodules=all").stdout.splitlines()
    return sorted({z[3:].strip().strip('"') for z in jetzt if len(z) > 3})


def _kopf(o: Path) -> str:
    return _git_pflicht(o, "rev-parse", "HEAD").stdout.strip()


def _dateiliste(o: Path, grenze: int = 60) -> str:
    dateien = [z for z in _git(o, "ls-files").stdout.splitlines() if z]
    rest = f" … und {len(dateien) - grenze} weitere" if len(dateien) > grenze else ""
    return ", ".join(dateien[:grenze]) + rest


def verlauf(auftrag_id: Optional[str], org: Optional[str] = None) -> Dict[str, Any]:
    """Die letzten Paare des Vibe-Coders; ``org``: nur ein Auftrag dieser Marke."""
    auftrag = pipeline._waehle(auftrag_id, org=org)
    datei = Path(str(auftrag.get("projektordner") or "")) / VERLAUF
    paare: List[Dict[str, Any]] = []
    if auftrag.get("art") == "engine" and pipeline._unter_wurzel(datei, pipeline.arbeitswurzel()) and datei.is_file():
        for zeile in datei.read_text(encoding="utf-8").splitlines()[-50:]:
            try:
                paare.append(json.loads(zeile))
            except ValueError:
                continue
    return {"auftrag": auftrag["id"], "paare": paare, "an": an()}


def _merken(auftrag: Dict[str, Any], paar: Dict[str, Any]) -> None:
    datei = Path(str(auftrag["projektordner"])) / VERLAUF
    with open(datei, "a", encoding="utf-8") as f:
        f.write(json.dumps(paar, ensure_ascii=False) + "\n")


def _prompt(satz: str, o: Path, frueher: List[Dict[str, Any]], befehle: List[Dict[str, Any]]) -> str:
    teile = [f"Dateien der App: {_dateiliste(o) or 'keine'}"]
    if frueher:
        teile.append("Bisher in diesem Gespräch:\n" + "\n".join(
            f"- Satz: {p.get('satz', '')}\n  Antwort: {str(p.get('text', ''))[:400]}" for p in frueher[-5:]))
    teile.append(f"Neuer Satz: {satz}")
    for b in befehle:
        teile.append(f"Ergebnis von `{b['befehl']}` (Code {b.get('code', '–')}):\n"
                     f"{b.get('ausgabe') or b.get('grund') or ''}"[:6000])
    return "\n\n".join(teile)


def zug(auftrag_id: str, satz: str, aufrufer: Optional[Aufrufer],
        befehl: Callable[[str, str], Dict[str, Any]] = sandbox.befehl, aus_schleife: bool = False,
        org: Optional[str] = None) -> Dict[str, Any]:
    """Ein Satz, ein Zug. Liefert Antwort, geaenderte Dateien, Commit, Befehle, Aufrufe.

    ``org``: die Marke der Anfrage; einen Auftrag einer anderen Marke gibt es fuer sie nicht.

    ``aus_schleife``: der Zug kommt aus der Pruef- und Reparaturschleife des Dienstes (``pruefschleife.py``).
    Dann gilt der Schalter ``an()`` als erfuellt (den Autotest schaltet ``CODING_AUTOTEST_AN``), und der Auftrag
    darf auf ``laeuft`` stehen, weil die Schleife ihn so zeigt - aber nur, wenn sein Feld ``pruefung`` wirklich
    auf ``in_reparatur`` steht; ein Auftrag, den die Engine baut, bleibt gesperrt. Tagesgrenze,
    ``_aufruf_buchen`` und ein fehlender Aufrufer gelten weiter. Befehle (``BEFEHL:``) aus der Schleife sind auf
    ``BEFEHLE_SCHLEIFE`` beschraenkt: der Satz traegt Text aus einer womoeglich feindlichen App; alles andere wird
    nicht ausgefuehrt und als abgelehnt vermerkt."""
    satz = (satz or "").strip()
    if not satz:
        raise VibeFehler("Der Satz ist leer.")
    if len(satz) > SATZ_MAX:
        raise VibeFehler("Der Satz ist zu lang.")
    if (not an() and not aus_schleife) or aufrufer is None:
        raise VibeFehler("Nachbessern ist noch nicht angeschlossen. Geändert habe ich nichts.")
    if not _sperre.acquire(blocking=False):
        raise VibeFehler("Gerade läuft schon ein Zug des Vibe-Coders. Bitte kurz warten.")
    bereit: Optional[Path] = None   # der Ordner, sobald sein Stand vor dem Zug festgehalten ist
    commit: Optional[str] = None
    veraendert = False              # der Zug hat Dateien geaendert (auch wenn der Commit danach scheitert)
    try:
        auftrag = pipeline._laden(auftrag_id, org)
        repariert = aus_schleife and (auftrag.get("pruefung") or {}).get("zustand") == "in_reparatur"
        if aus_schleife and not repariert:
            raise VibeFehler("Die Pruefschleife repariert diesen Auftrag gerade nicht. Geändert habe ich nichts.")
        if not repariert and auftrag.get("zustand") in (pipeline.LAEUFT, pipeline.WARTET):
            raise VibeFehler("Der Lauf baut noch. Nachbessern geht, wenn er fertig ist.")
        o = ordner(auftrag)
        _sicherstellen(o)
        bereit = o

        frueher = verlauf(auftrag_id)["paare"]
        beginn = time.monotonic()
        befehle: List[Dict[str, Any]] = []
        text, aufrufe = "", 0
        for _ in range(RUNDEN):
            _aufruf_buchen()
            aufrufe += 1
            text = aufrufer(_prompt(satz, o, frueher, befehle), o, SYSTEM)
            neue = _BEFEHL.findall(text or "")[:BEFEHLE_JE_RUNDE]
            if not neue:
                break
            for b in neue:
                if aus_schleife and " ".join(b.split()) not in BEFEHLE_SCHLEIFE:
                    # Der Satz der Schleife enthaelt Text aus der getesteten App: nur feste Befehle, nie freie.
                    befehle.append({"befehl": b[:500], "ausgefuehrt": False, "abgelehnt": True,
                                    "grund": "In der Prüfschleife erlaubt sind nur: " + ", ".join(BEFEHLE_SCHLEIFE) + "."})
                else:
                    befehle.append(befehl(auftrag_id, " ".join(b.split()) if aus_schleife else b))
        dateien = _geaendert(o)
        veraendert = bool(dateien)
        if dateien:
            _git_pflicht(o, "add", "-A")
            _git_pflicht(o, "commit", "-q", "-m", f"vibe: {satz[:72]}")
            commit = _kopf(o)
        ok = all(b.get("code") == 0 for b in befehle if b.get("ausgefuehrt"))
        paar = {
            "satz": satz, "text": _BEFEHL.sub("", text or "").strip(), "dateien": dateien, "commit": commit,
            "befehle": [{k: b.get(k) for k in ("befehl", "ausgefuehrt", "code", "grund")}
                        | ({"abgelehnt": True} if b.get("abgelehnt") else {}) for b in befehle],
            "aufrufe": aufrufe, "dauer_s": round(time.monotonic() - beginn, 1),
            "marke": "fertig" if ok else "fehler", "zeit": time.time(),
        }
        hinweis = _spiegeln(auftrag_id, dateien)
        if hinweis:
            paar["vorschau"] = hinweis
        _merken(auftrag, paar)
        return {"auftrag": auftrag_id, **paar}
    finally:
        # Auch ein Zug, der nach einer Aenderung scheitert, macht den letzten App-Test ungueltig.
        if not aus_schleife and bereit is not None and (commit is not None or veraendert or _noch_geaendert(bereit)):
            _als_ungeprueft_merken(auftrag_id)
        _sperre.release()


def _noch_geaendert(o: Path) -> bool:
    """Ist der Arbeitsbaum nach dem Zug unsauber? Laesst es sich nicht feststellen, gilt er als geaendert."""
    try:
        return bool(_geaendert(o))
    except Exception:  # noqa: BLE001 - im Zweifel lieber ungeprueft als faelschlich geprueft
        logger.warning("Stand der App von %s nach dem Zug nicht lesbar", o.name)
        return True


def _als_ungeprueft_merken(auftrag_id: str) -> None:
    """Nach einer Aenderung von Hand gilt der letzte App-Test nicht mehr. Wirft nie."""
    try:
        with pipeline._SPERRE:   # Lesen und Schreiben des Vermerks in einem Stueck (die Sperre ist wiedereintrittsfaehig)
            auftrag = pipeline._laden(auftrag_id)
            alt = auftrag.get("pruefung")
            if isinstance(alt, dict):
                if alt.get("zustand") in _SCHLEIFE_LAEUFT:
                    return  # die Schleife arbeitet gerade und setzt ihren Stand selbst
                stand = {**alt, "zustand": "nicht_geprueft", "code_geaendert": True, "satz": HAND_SATZ}
            else:
                stand = {"zustand": "nicht_geprueft", "runde": 0, "runden": [], "code_geaendert": True,
                         "satz": HAND_SATZ}
            pipeline.pruefung_eintragen(auftrag_id, stand)
    except Exception:  # noqa: BLE001 - der Zug selbst ist gelungen
        logger.exception("Pruefung von Auftrag %s nicht als ungeprueft vermerkt", auftrag_id)


def _spiegeln(auftrag_id: str, dateien: List[str]) -> Optional[str]:
    """Sandbox auf der VM nachziehen; ein Satz nur, wenn es dort fuer diesen Lauf scheiterte."""
    if not dateien or not vorschau.auf_vm():
        return None
    try:
        ergebnis = vorschau.spiegeln(auftrag_id, dateien)
    except Exception:  # noqa: BLE001 - die Vorschau darf einen Zug nie scheitern lassen
        return "Die Vorschau auf der VM ist nicht nachgezogen."
    if ergebnis["gespiegelt"] or "nicht eingehängt" in str(ergebnis.get("grund")):
        return None  # laeuft dort gerade ein anderer Lauf (oder keiner), gibt es nichts nachzuziehen
    return f"Die Vorschau auf der VM ist nicht nachgezogen: {ergebnis['grund']}"


def rueckgaengig(auftrag_id: str, commit: str, org: Optional[str] = None) -> Dict[str, Any]:
    """Nimmt genau einen Zug des Vibe-Coders zurueck (git revert), nichts anderes. Haelt dabei die Sperre des
    Vibe-Coders: waehrend eines Zugs (oder einer Beförderung, die den Stand liest) geht es nicht. ``org``: nur ein
    Auftrag dieser Marke."""
    if not _SHA.match(commit or ""):
        raise VibeFehler("Unbekannter Zug.")
    if not _sperre.acquire(blocking=False):
        raise VibeFehler("Gerade läuft schon ein Zug des Vibe-Coders. Bitte kurz warten.")
    try:
        return _rueckgaengig(auftrag_id, commit, org)
    finally:
        _sperre.release()


def _rueckgaengig(auftrag_id: str, commit: str, org: Optional[str] = None) -> Dict[str, Any]:
    auftrag = pipeline._laden(auftrag_id, org)
    # Wie beim Zug: waehrend Lauf oder Pruefschleife darf sich der Code nicht aendern, sonst wird
    # ungetesteter Code spaeter befoerdert (der Vermerk "ungeprueft" schweigt, solange die Schleife laeuft).
    # Die Schleife zuerst: bei Engine-Auftraegen steht der Auftrag waehrenddessen ohnehin auf "laeuft".
    if (auftrag.get("pruefung") or {}).get("zustand") in _SCHLEIFE_LAEUFT:
        raise VibeFehler("Die Prüfschleife läuft noch. Rückgängig geht, wenn sie fertig ist.")
    if auftrag.get("zustand") in (pipeline.LAEUFT, pipeline.WARTET):
        raise VibeFehler("Der Lauf baut noch. Rückgängig geht, wenn er fertig ist.")
    o = ordner(auftrag)
    log = _git(o, "log", "-1", "--format=%s", commit)
    nachricht = log.stdout.strip() if log.returncode == 0 else ""
    if _git(o, "cat-file", "-e", f"{commit}^{{commit}}").returncode != 0 or not nachricht.startswith("vibe: ")             or nachricht == "vibe: Stand vor dem Nachbessern":
        raise VibeFehler("Das ist kein Zug des Vibe-Coders in dieser App.")
    r = _git(o, "revert", "--no-edit", commit)
    if r.returncode != 0:
        _git(o, "revert", "--abort")
        raise VibeFehler("Der Zug lässt sich nicht sauber zurücknehmen; spätere Züge hängen von ihm ab.")
    # Der Code hat sich geaendert: zuerst den App-Test ungueltig machen, damit ein Fehler danach (Spiegeln,
    # Verlauf) den Auftrag nicht auf "fertig" stehen laesst.
    _als_ungeprueft_merken(auftrag_id)
    paar = {"satz": "Rückgängig", "text": f"Zurückgenommen: {nachricht[6:]}", "commit": _kopf(o),
            "marke": "fertig", "zeit": time.time(), "dateien": [], "befehle": [], "aufrufe": 0}
    geaendert = _git_pflicht(o, "diff", "--name-only", f"{commit}^", commit).stdout.splitlines()
    hinweis = _spiegeln(auftrag_id, [z for z in geaendert if z.strip()])
    if hinweis:
        paar["vorschau"] = hinweis
    _merken(auftrag, paar)
    return {"auftrag": auftrag_id, **paar}


# Was der Abo-Weg nie erben darf: eigene Schluessel des Dienstes und alles, was der Waechter des
# Wrappers als fremden Anbieter, eigenen Endpunkt oder Proxy ablehnt (sonst scheitert jeder Zug).
_NICHT_ERBEN = ("CODING_", "OPENFANG_", "ANTHROPIC_", "CLAUDE_", "OPENAI_", "OPENROUTER_", "AWS_", "AZURE_",
                "BEDROCK_", "CLOUDSDK_", "GCP_", "GOOGLE_", "VERTEX_")


def abo_umgebung(ordner_: Path, umgebung: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    quelle = os.environ if umgebung is None else umgebung
    sauber = {k: v for k, v in quelle.items()
              if not k.upper().startswith(_NICHT_ERBEN) and not k.upper().endswith("_PROXY")}
    sauber.update({"VIBEMIND_PROJECT_CWD": str(ordner_), "VIBEMIND_PROJECT_CWD_FEST": "1"})
    return sauber


def abo_aufrufer() -> Optional[Aufrufer]:
    """Der Abo-Weg (Weg B): die Startdatei des Agenten ``coding-vibe`` direkt, wie OpenFang sie ruft.

    Nur, wenn ``CODING_VIBE_AUFRUF`` auf eine vorhandene ``.cmd`` zeigt. Der Ordner geht als
    ``VIBEMIND_PROJECT_CWD`` mit, zusammen mit ``VIBEMIND_PROJECT_CWD_FEST=1`` (der Wrapper soll
    ihn dann nie aus dem Satz waehlen; der Wrapper verlangt das fuer coding-vibe). Budget, Pruefung der claude.exe
    und Werkzeugliste bleiben beim Wrapper.
    """
    pfad = os.environ.get("CODING_VIBE_AUFRUF", "").strip()
    # Nur die Startdatei des Agenten coding-vibe (Wrapper: --safe-mode, --setting-sources "", --strict-mcp-config),
    # nie claude.exe oder eine andere Datei direkt.
    if not pfad or not Path(pfad).is_file() or Path(pfad).name.lower() != "coding-vibe.cmd":
        return None
    modell = os.environ.get("CODING_VIBE_MODELL", "sonnet")
    zeit_s = int(os.environ.get("CODING_VIBE_ZEIT_S", "600"))

    def aufrufen(prompt: str, o: Path, systemtext: str) -> str:
        with tempfile.TemporaryDirectory(prefix="vibe-") as tmp:
            sysdatei = Path(tmp) / "system.txt"
            sysdatei.write_text(systemtext, encoding="utf-8")
            umgebung = abo_umgebung(o)
            r = prozesse.run(  # noqa: S603 - feste Startdatei aus der Umgebung des Dienstes
                [pfad, "-p", "--input-format", "text", "--output-format", "stream-json", "--verbose",
                 "--system-prompt-file", str(sysdatei), "--model", modell],
                input=prompt, capture_output=True, text=True, timeout=zeit_s, env=umgebung,
                encoding="utf-8", errors="replace",
            )
        if r.returncode != 0:
            raise VibeFehler(f"Der Abo-Aufruf ist gescheitert (Code {r.returncode}): {(r.stderr or '').strip()[:200]}")
        return r.stdout.strip()

    return aufrufen


__all__ = ["verschachtelt", "zug", "rueckgaengig", "verlauf", "an", "abo_aufrufer", "abo_umgebung", "VibeFehler", "SYSTEM"]
