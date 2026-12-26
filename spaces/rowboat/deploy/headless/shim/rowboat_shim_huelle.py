"""Startet den Claude-Shim fuer Rowboat auf dem Mini-PC - mit Budget-Waechter.

Nach dem Muster von Vibemind_V1/scripts/brain_devops_shim.py: der Shim
(claude_code_openai_shim.py, am PC ~/.local/bin) bleibt unveraendert; diese Huelle laedt ihn
und umhuellt nur `run_claude()`: davor `claude_budget.pruefen`, danach `buchen`. Jede
Werkzeugrunde ist ein eigener CLI-Aufruf und wird einzeln gebucht.

Anhaenge: Der Shim behaelt von einer Nachricht nur die Text-Teile, ein Bild kaeme nie beim Modell
an. Die Huelle ersetzt darum Bild-Teile durch Marken im Text (mit einer Zufallszahl je Prozess,
damit kein Aufrufer eine faelschen kann) und macht kurz vor dem CLI-Aufruf aus Text und Marken
eine stream-json-Zeile mit echten Bild-Bloecken. Was sie nicht weiterreichen kann (PDF, Ton,
Netzadresse, zu gross ...), wird zum Fehler fuer den Aufrufer - vor dem Budget, also ungebucht.

Shim, Werkzeugmodul, claude_budget.py und agent_budget.yaml sind KEINE Repo-Dateien von
vibemind-os: bauen.ps1 kopiert sie beim Uebertragen neben diese Datei (Bau-Kontext shim/).

Pflicht-Umgebung (compose.yml):
    VIBEMIND_AGENT=rowboat-server   ohne Agentennamen kein Budget, kein Start
    VIBEMIND_BUDGET_DIR=/budget     Zaehldateien im Volume; sonst laege das Konto im Container
                                    und waere nach jedem Neubau leer
    VIBEMIND_BUDGET_CONFIG          Pfad zu agent_budget.yaml (Dockerfile setzt /opt/shim/...)
Wahlweise:
    SHIM_NUR_MODELL=claude-code-haiku   jeder Aufruf laeuft mit diesem Modell, egal was der Aufrufer
                                    verlangt (Zugang des Gedaechtnisses). Ein Name, den der Shim nicht
                                    kennt, beendet den Start.
    SHIM_OHNE_WERKZEUGE=1           die CLI laeuft ohne ihre eingebauten Werkzeuge (keine Shell, kein Lesen
                                    oder Schreiben von Dateien): fuer Aufrufer, die nur Text brauchen und
                                    fremden Text mitschicken. Kennt der Shim den Schalter nicht, kein Start.
Aufruf:
    python3 rowboat_shim_huelle.py --host 127.0.0.1 --port 8121
"""
from __future__ import annotations

import base64
import binascii
import functools
import importlib.util
import inspect
import json
import os
import re
import secrets
import sys
import threading
import time
from pathlib import Path
from types import ModuleType
from typing import Any, Mapping

HIER = Path(__file__).resolve().parent
STANDARD_SHIM = HIER / "claude_code_openai_shim.py"

# ------------------------------------------------------------------ Anhaenge
# Zufallszahl je Prozess: nur Marken mit ihr gelten, getippter Text des Aufrufers bleibt Text.
_NONCE = secrets.token_hex(16)
_BILD_ANFANG = f"<<shim-bild-{_NONCE}:"
_BILD_MARKE = re.compile(r"<<shim-bild-" + _NONCE + r":(image/(?:png|jpeg|gif|webp)):([A-Za-z0-9+/=]+)>>")
_FEHLER_MARKE = re.compile(r"<<shim-anhang-fehler-" + _NONCE + r":([a-z_]+)>>")

BILDTYPEN = {"image/png": "image/png", "image/jpeg": "image/jpeg", "image/jpg": "image/jpeg",
             "image/gif": "image/gif", "image/webp": "image/webp"}
GROESSTES_BILD = 5 * 1024 * 1024
HOECHSTENS_BILDER = 20
DATEI_TYPEN = {"file", "input_file", "document"}
TON_TYPEN = {"input_audio", "audio", "video"}
ANDERE_BILD_TYPEN = {"image", "input_image"}

KLARTEXT = {
    "datei": "Anhang nicht weitergereicht: Dateien wie PDF gibt dieser Zugang noch nicht an das Modell, "
             "nur Bilder (PNG, JPEG, GIF, WebP).",
    "bildart": "Anhang nicht weitergereicht: Diese Bildart nimmt das Modell nicht an (erlaubt: PNG, JPEG, GIF, WebP).",
    "bildadresse": "Anhang nicht weitergereicht: Ein Bild muss mitgeschickt werden; eine Netzadresse lädt "
                   "dieser Zugang nicht nach.",
    "zu_gross": "Anhang nicht weitergereicht: Das Bild ist größer als 5 MB.",
    "zu_viele": "Anhang nicht weitergereicht: Mehr als 20 Bilder in einer Anfrage.",
    "kaputt": "Anhang nicht weitergereicht: Das Bild ist nicht lesbar.",
    "ton": "Anhang nicht weitergereicht: Ton und Video gibt dieser Zugang nicht an das Modell.",
}
# Ein Bild in einer System-Nachricht landete in der System-Prompt-Datei, also als Text beim Modell.
SYSTEM_BILD = "Anhang nicht weitergereicht: Bilder in einer System-Nachricht gibt dieser Zugang nicht an das Modell."


def _fehler_teil(grund: str) -> dict:
    return {"type": "text", "text": f"<<shim-anhang-fehler-{_NONCE}:{grund}>>"}


def _bild_teil(adresse: Any) -> dict:
    """Ein image_url-Teil wird zur Bild-Marke oder zur Fehler-Marke; nie wird etwas nachgeladen."""
    if not isinstance(adresse, str):
        return _fehler_teil("kaputt")
    klein = adresse[:16].lower()
    if klein.startswith(("http://", "https://")):
        return _fehler_teil("bildadresse")
    if not klein.startswith("data:"):
        return _fehler_teil("kaputt")
    kopf, komma, daten = adresse[5:].partition(",")
    if not komma:
        return _fehler_teil("kaputt")
    medientyp, *parameter = [s.strip().lower() for s in kopf.split(";")]
    if medientyp not in BILDTYPEN:
        return _fehler_teil("bildart")
    if "base64" not in parameter:
        return _fehler_teil("kaputt")
    try:
        roh = base64.b64decode(daten, validate=True)
    except (binascii.Error, ValueError):
        return _fehler_teil("kaputt")
    if not roh:
        return _fehler_teil("kaputt")
    if len(roh) > GROESSTES_BILD:
        return _fehler_teil("zu_gross")
    return {"type": "text", "text": f"\n<<shim-bild-{_NONCE}:{BILDTYPEN[medientyp]}:{daten}>>\n"}


def nachrichten_vorbereiten(messages: Any) -> list:
    """Neue Nachrichtenliste: Bild-Teile als Bild-Marke, nicht weiterreichbare Anhaenge als
    Fehler-Marke, unbekannte Teile weggelassen (wie bisher). Die Eingabe bleibt unveraendert."""
    ergebnis: list = []
    bilder = 0
    unbekannt_gemeldet = False
    for message in messages or []:
        inhalt = message.get("content") if isinstance(message, dict) else None
        if not isinstance(inhalt, list):
            ergebnis.append(message)
            continue
        teile: list = []
        for teil in inhalt:
            if not isinstance(teil, dict):
                teile.append(teil)
                continue
            art = teil.get("type")
            if art == "text":
                teile.append(teil)
            elif art == "image_url":
                bilder += 1
                if bilder > HOECHSTENS_BILDER:
                    teile.append(_fehler_teil("zu_viele"))
                    continue
                adresse = teil.get("image_url")
                if isinstance(adresse, dict):
                    adresse = adresse.get("url")
                teile.append(_bild_teil(adresse))
            elif art in DATEI_TYPEN:
                teile.append(_fehler_teil("datei"))
            elif art in TON_TYPEN:
                teile.append(_fehler_teil("ton"))
            elif art in ANDERE_BILD_TYPEN:
                teile.append(_fehler_teil("bildart"))
            elif not unbekannt_gemeldet:
                unbekannt_gemeldet = True
                name = re.sub(r"[^a-z0-9_]", "", str(art).lower())[:30] or "-"
                sys.stderr.write(f"anhang: unbekannter Teil-Typ {name}\n")
        ergebnis.append({**message, "content": teile})
    return ergebnis


def _erster_fehler(text: str) -> str | None:
    """Grund der ersten Fehler-Marke; eine unvollstaendige Marke (gekuerzter Text) ist 'kaputt'."""
    treffer = _FEHLER_MARKE.search(text)
    if treffer is not None:
        return treffer.group(1) if treffer.group(1) in KLARTEXT else "kaputt"
    ganze = len(_BILD_MARKE.findall(text)) + len(_FEHLER_MARKE.findall(text))
    if text.count(_NONCE) != ganze:
        return "kaputt"
    return None


def _cli_eingabe(text: str) -> tuple[str, list[tuple[str, int]]]:
    """Text mit Bild-Marken -> eine stream-json-Zeile; dazu Medientyp und Groesse je Bild."""
    bloecke: list[dict] = []
    bilder: list[tuple[str, int]] = []
    stelle = 0
    for treffer in _BILD_MARKE.finditer(text):
        stueck = text[stelle:treffer.start()]
        if stueck.strip():
            bloecke.append({"type": "text", "text": stueck})
        medientyp, daten = treffer.group(1), treffer.group(2)
        bloecke.append({"type": "image", "source": {"type": "base64", "media_type": medientyp, "data": daten}})
        bilder.append((medientyp, len(daten) * 3 // 4 - daten[-2:].count("=")))
        stelle = treffer.end()
    rest = text[stelle:]
    if rest.strip():
        bloecke.append({"type": "text", "text": rest})
    zeile = {"type": "user", "message": {"role": "user", "content": bloecke}}
    return json.dumps(zeile, ensure_ascii=False) + "\n", bilder


def _letzte_ergebniszeile(ausgabe: Any) -> str:
    for zeile in reversed(str(ausgabe or "").splitlines()):
        try:
            objekt = json.loads(zeile)
        except ValueError:
            continue
        if isinstance(objekt, dict) and objekt.get("type") == "result":
            return zeile
    return ""


class _SubprocessStellvertreter:
    """Steht im Shim an der Stelle von `subprocess`. Ohne Bild-Marke geht jeder Aufruf
    unveraendert durch; mit Bild-Marke laeuft die CLI mit stream-json statt json."""

    def __init__(self, echt: Any, shim: ModuleType, merker: threading.local) -> None:
        self._echt = echt
        self._shim = shim
        self._merker = merker

    def __getattr__(self, name: str) -> Any:
        return getattr(self._echt, name)

    def run(self, argv: Any, **kwargs: Any) -> Any:
        eingabe = kwargs.get("input")
        if not isinstance(eingabe, str) or _BILD_MARKE.search(eingabe) is None:
            return self._echt.run(argv, **kwargs)
        neu = list(argv)
        stelle = next((i for i in range(len(neu) - 1)
                       if neu[i] == "--output-format" and neu[i + 1] == "json"), None)
        if stelle is None:
            raise self._shim.ShimError("Hülle passt nicht zum Shim: '--output-format json' fehlt im CLI-Aufruf, "
                                       "Bild nicht weitergereicht")
        neu[stelle + 1:stelle + 2] = ["stream-json", "--input-format", "stream-json", "--verbose"]
        zeile, bilder = _cli_eingabe(eingabe)
        liste = ", ".join(f"{typ} {-(-groesse // 1000)} kB" for typ, groesse in bilder)
        sys.stderr.write(f"anhang: {len(bilder)} {'Bild' if len(bilder) == 1 else 'Bilder'} ({liste}) an die CLI\n")
        self._merker.bild_aufrufe = getattr(self._merker, "bild_aufrufe", 0) + 1
        fertig = self._echt.run(neu, **{**kwargs, "input": zeile})
        fertig.stdout = _letzte_ergebniszeile(fertig.stdout)
        return fertig


def anhaenge_einrichten(shim: ModuleType, werkzeuge: ModuleType | None = None) -> None:
    """Bilder an die CLI, alle anderen Anhaenge als Fehler. Muss NACH umhuellen laufen, damit die
    Pruefung aussen liegt und ein abgelehnter Anhang keinen Budget-Aufruf kostet."""
    fehlend = [n for n in ("render_messages", "run_claude", "subprocess", "ShimError") if not hasattr(shim, n)]
    if fehlend:
        raise SystemExit(f"Shim passt nicht zur Anhang-Huelle (fehlt: {', '.join(fehlend)}) - kein Start, "
                         "sonst gingen Bilder still verloren")
    merker = threading.local()

    def vorbereitet(original: Any) -> Any:
        @functools.wraps(original)
        def darstellen(messages: Any) -> Any:
            return original(nachrichten_vorbereiten(messages))
        return darstellen

    shim.render_messages = vorbereitet(shim.render_messages)
    if werkzeuge is not None:
        werkzeuge.render_messages_with_tools = vorbereitet(werkzeuge.render_messages_with_tools)
    shim.subprocess = _SubprocessStellvertreter(shim.subprocess, shim, merker)
    innen = shim.run_claude

    @functools.wraps(innen)
    def run_claude(**kwargs: Any) -> Any:
        transcript = kwargs.get("transcript")
        transcript = transcript if isinstance(transcript, str) else ""
        system_prompt = kwargs.get("system_prompt")
        system_prompt = system_prompt if isinstance(system_prompt, str) else ""
        grund = _erster_fehler(transcript) or _erster_fehler(system_prompt)
        if grund is not None:
            raise shim.ShimError(KLARTEXT[grund])
        if _BILD_MARKE.search(system_prompt):
            raise shim.ShimError(SYSTEM_BILD)
        mit_bild = _BILD_MARKE.search(transcript) is not None
        merker.bild_aufrufe = 0
        antwort = innen(**kwargs)
        if mit_bild and not merker.bild_aufrufe:
            raise shim.ShimError("Bild wurde nicht an die CLI gegeben - die Huelle passt nicht zum Shim")
        return antwort

    shim.run_claude = run_claude


def agent_aus_umgebung(umgebung: Mapping[str, str]) -> str:
    agent = (umgebung.get("VIBEMIND_AGENT") or "").strip()
    if not agent:
        raise SystemExit("VIBEMIND_AGENT fehlt - ohne Agentennamen kein Budget, kein Start")
    return agent


def budget_ordner_pruefen(umgebung: Mapping[str, str]) -> Path:
    """claude_budget faellt ohne VIBEMIND_BUDGET_DIR auf ~ im Container zurueck - das waere ein
    fluechtiges zweites Konto. Darum hier Pflicht, und der Ordner muss schon existieren (Volume)."""
    roh = (umgebung.get("VIBEMIND_BUDGET_DIR") or "").strip()
    if not roh:
        raise SystemExit("VIBEMIND_BUDGET_DIR fehlt - Budget-Zaehler muss im Volume liegen, kein Start")
    ordner = Path(roh)
    if not ordner.is_dir():
        raise SystemExit(f"VIBEMIND_BUDGET_DIR existiert nicht: {ordner} - Volume fehlt, kein Start")
    return ordner


def umhuellen(shim: ModuleType, budget: Any, agent: str) -> None:
    """Ersetzt shim.run_claude durch eine Fassung mit Pruefen und Buchen (fail-closed)."""
    original = shim.run_claude

    @functools.wraps(original)
    def run_claude(**kwargs: Any) -> Any:
        try:
            entscheidung = budget.pruefen(agent)
            erlaubt, grund = bool(entscheidung.erlaubt), str(entscheidung.grund)
        except Exception:  # noqa: BLE001 - fail-closed wie im Abo-Wrapper
            erlaubt, grund = False, "waechter_fehler"
        if not erlaubt:
            raise shim.ShimError(f"budget: abgelehnt ({grund}) fuer {agent}")
        start = time.monotonic()
        ergebnis = "fehler"
        try:
            antwort = original(**kwargs)
            ergebnis = "ok"
            return antwort
        finally:
            try:
                budget.buchen(agent, ergebnis, time.monotonic() - start)
            except Exception as exc:  # noqa: BLE001 - Buchung darf das Ergebnis nie veraendern
                sys.stderr.write(f"budget: buchung fehlgeschlagen: {type(exc).__name__}\n")

    shim.run_claude = run_claude


def modell_aus_umgebung(umgebung: Mapping[str, str]) -> str:
    return (umgebung.get("SHIM_NUR_MODELL") or "").strip()


def modell_festlegen(shim: ModuleType, modell: str) -> None:
    """Jeder Aufruf laeuft mit ``modell`` (ein Name aus der Liste des Shims), was auch immer verlangt wird.

    Ohne das waehlte der Aufrufer das Modell selbst, und ein Aufruf ohne Angabe liefe mit dem Modell
    des Kontos. Ein unbekannter Name beendet den Start: der Shim reichte ihn sonst still nicht weiter.
    """
    if modell not in getattr(shim, "_MODEL_ALIASES", {}):
        raise SystemExit(f"SHIM_NUR_MODELL {modell!r} kennt der Shim nicht - kein Start")
    original = shim.run_claude

    @functools.wraps(original)
    def run_claude(**kwargs: Any) -> Any:
        kwargs["model"] = modell
        return original(**kwargs)

    shim.run_claude = run_claude


def ohne_werkzeuge(umgebung: Mapping[str, str]) -> bool:
    return (umgebung.get("SHIM_OHNE_WERKZEUGE") or "").strip() == "1"


def werkzeuge_abschalten(shim: ModuleType) -> None:
    """Jeder Aufruf startet die CLI ohne eingebaute Werkzeuge (``--tools ""``), was auch immer verlangt wird.

    Der Text, den das Gedaechtnis schickt, stammt aus Notizen. Stuende darin eine Anweisung, koennte die
    CLI sonst Dateien lesen oder Befehle versuchen - in einem Container, der den Abo-Token traegt.
    """
    if "disable_builtin_tools" not in inspect.signature(shim.run_claude).parameters:
        raise SystemExit("SHIM_OHNE_WERKZEUGE: dieser Shim kann die Werkzeuge der CLI nicht abschalten - kein Start")
    original = shim.run_claude

    @functools.wraps(original)
    def run_claude(**kwargs: Any) -> Any:
        kwargs["disable_builtin_tools"] = True
        return original(**kwargs)

    shim.run_claude = run_claude


def textaufrufe_abfangen(werkzeuge: ModuleType) -> None:
    """Macht einen als Text geschriebenen Aufruf ('name({...})') zum Fehler, damit der Shim in
    Runde 1 einmal nach einem gueltigen <tool_calls>-Block fragt, statt ihn als Endantwort
    durchzureichen (wie brain_devops_shim.py, 24.10.2026)."""
    original = werkzeuge.parse_reply

    @functools.wraps(original)
    def parse_reply(text: str, tools: list) -> Any:
        ergebnis = original(text, tools)
        if ergebnis.calls or ergebnis.errors or not isinstance(text, str):
            return ergebnis
        namen = [n for n in ((t.get("name") or (t.get("function") or {}).get("name")) for t in (tools or [])
                             if isinstance(t, dict)) if n]
        if not namen:
            return ergebnis
        muster = re.compile(r"(?<![\w.])(" + "|".join(map(re.escape, namen)) + r")\s*\(\s*[\[{]")
        treffer = muster.search(text)
        if treffer is None:
            return ergebnis
        return werkzeuge.ParsedReply(calls=[], text="", had_block=True, errors=[
            f"Werkzeugaufruf als Text geschrieben ({treffer.group(1)}(...)). Rufe Werkzeuge ausschliesslich "
            "ueber den <tool_calls>-Block auf, nie als Funktionsschreibweise im Antworttext."])

    werkzeuge.parse_reply = parse_reply


def _laden(pfad: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, pfad)
    if spec is None or spec.loader is None:
        raise SystemExit(f"Modul nicht ladbar: {pfad}")
    modul = importlib.util.module_from_spec(spec)
    sys.modules[name] = modul  # dataclasses brauchen den Eintrag
    spec.loader.exec_module(modul)
    return modul


def main() -> None:
    agent = agent_aus_umgebung(os.environ)
    budget_ordner_pruefen(os.environ)
    shim_pfad = Path(os.environ.get("SHIM_MODUL", "").strip() or STANDARD_SHIM)
    shim = _laden(shim_pfad, "claude_code_openai_shim")
    sys.path.insert(0, str(HIER))
    import claude_budget

    umhuellen(shim, claude_budget, agent)
    nur_modell = modell_aus_umgebung(os.environ)
    if nur_modell:
        modell_festlegen(shim, nur_modell)
    if ohne_werkzeuge(os.environ):
        werkzeuge_abschalten(shim)
    werkzeuge = None
    if shim.tool_calls_enabled():
        werkzeuge = shim.load_tools_module()
        textaufrufe_abfangen(werkzeuge)
    anhaenge_einrichten(shim, werkzeuge)  # nach umhuellen: Anhang-Pruefung liegt vor dem Budget
    sys.stderr.write(f"budget-waechter aktiv fuer {agent} (shim: {shim_pfad}, modell: {nur_modell or 'frei'}, werkzeuge der cli: {'aus' if ohne_werkzeuge(os.environ) else 'wie verlangt'})\n")
    shim.main()


if __name__ == "__main__":
    main()
