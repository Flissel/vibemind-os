"""Budget-Huelle des Rowboat-Shims (deploy/headless/shim/rowboat_shim_huelle.py) mit Attrappen."""
from __future__ import annotations

import base64
import copy
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy" / "headless" / "shim"))

import rowboat_shim_huelle as huelle  # noqa: E402


class ShimError(RuntimeError):
    pass


class FalscherShim:
    ShimError = ShimError

    def __init__(self, fehler: Exception | None = None) -> None:
        self.aufrufe: list[dict] = []
        self.fehler = fehler
        self.run_claude = self._run

    def _run(self, **kwargs):
        self.aufrufe.append(kwargs)
        if self.fehler is not None:
            raise self.fehler
        return "antwort"


class FalschesBudget:
    def __init__(self, erlaubt: bool = True, wirft: bool = False) -> None:
        self.erlaubt, self.wirft = erlaubt, wirft
        self.log: list[tuple] = []

    def pruefen(self, agent):
        self.log.append(("pruefen", agent))
        if self.wirft:
            raise OSError("zaehldatei weg")
        return SimpleNamespace(erlaubt=self.erlaubt, grund="ok" if self.erlaubt else "tagesgrenze")

    def buchen(self, agent, ergebnis, dauer_s):
        self.log.append(("buchen", agent, ergebnis))


def test_abgelehnt_ruft_claude_nicht_auf():
    shim, budget = FalscherShim(), FalschesBudget(erlaubt=False)
    huelle.umhuellen(shim, budget, "rowboat-server")
    with pytest.raises(ShimError, match="tagesgrenze"):
        shim.run_claude(prompt="x")
    assert shim.aufrufe == []
    assert budget.log == [("pruefen", "rowboat-server")]


def test_waechterfehler_lehnt_ab():
    shim, budget = FalscherShim(), FalschesBudget(wirft=True)
    huelle.umhuellen(shim, budget, "rowboat-server")
    with pytest.raises(ShimError, match="waechter_fehler"):
        shim.run_claude(prompt="x")
    assert shim.aufrufe == []


def test_erfolg_bucht_danach_ok():
    shim, budget = FalscherShim(), FalschesBudget()
    huelle.umhuellen(shim, budget, "rowboat-server")
    assert shim.run_claude(prompt="x") == "antwort"
    assert shim.aufrufe == [{"prompt": "x"}]
    assert budget.log == [("pruefen", "rowboat-server"), ("buchen", "rowboat-server", "ok")]


def test_cli_fehler_bucht_fehler():
    shim, budget = FalscherShim(fehler=ShimError("cli tot")), FalschesBudget()
    huelle.umhuellen(shim, budget, "rowboat-server")
    with pytest.raises(ShimError, match="cli tot"):
        shim.run_claude(prompt="x")
    assert budget.log[-1] == ("buchen", "rowboat-server", "fehler")


def test_agent_und_budgetordner_pflicht(tmp_path):
    with pytest.raises(SystemExit):
        huelle.agent_aus_umgebung({})
    assert huelle.agent_aus_umgebung({"VIBEMIND_AGENT": " rowboat-server "}) == "rowboat-server"
    with pytest.raises(SystemExit):
        huelle.budget_ordner_pruefen({})
    with pytest.raises(SystemExit):
        huelle.budget_ordner_pruefen({"VIBEMIND_BUDGET_DIR": str(tmp_path / "fehlt")})
    assert huelle.budget_ordner_pruefen({"VIBEMIND_BUDGET_DIR": str(tmp_path)}) == tmp_path


def test_textaufruf_wird_fehler():
    def parse_reply(text, tools):
        return SimpleNamespace(calls=[], errors=[], text=text)

    werkzeuge = SimpleNamespace(parse_reply=parse_reply,
                                ParsedReply=lambda **kw: SimpleNamespace(**kw))
    huelle.textaufrufe_abfangen(werkzeuge)
    tools = [{"function": {"name": "workspace-readFile"}}]
    ergebnis = werkzeuge.parse_reply('Ich rufe workspace-readFile({"path": "a.md"}) auf', tools)
    assert ergebnis.errors and ergebnis.had_block
    normal = werkzeuge.parse_reply("Hier ist die Antwort.", tools)
    assert normal.errors == [] and normal.text == "Hier ist die Antwort."


# ------------------------------------------------------------------ Anhaenge
# 1x1-PNG, dieselben Bytes wie in der Messung mit der echten CLI.
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
JPG = base64.b64encode(b"\xff\xd8\xff\xe0 jpeg-attrappe").decode("ascii")
ERGEBNIS = {"type": "result", "subtype": "success", "is_error": False, "result": "Bild gesehen"}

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


def bild(url) -> dict:
    return {"type": "image_url", "image_url": {"url": url}}


def data_url(medientyp: str, daten: str) -> str:
    return f"data:{medientyp};base64,{daten}"


def frage(*teile) -> list[dict]:
    return [{"role": "system", "content": "Du hilfst."}, {"role": "user", "content": list(teile)}]


class EchtesSubprocess:
    """Steht fuer das echte subprocess-Modul hinter dem Stellvertreter."""

    TimeoutExpired = subprocess.TimeoutExpired

    def __init__(self, stdout: str | None = None, returncode: int = 0) -> None:
        self.aufrufe: list[tuple] = []
        self.stdout = json.dumps(ERGEBNIS) if stdout is None else stdout
        self.returncode = returncode

    def run(self, argv, **kwargs):
        self.aufrufe.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, self.returncode, self.stdout, "fehlertext")


class AnhangShim:
    """Attrappe mit derselben Form wie der Shim: render_messages behaelt nur Text-Teile,
    run_claude ruft subprocess.run mit '--output-format json' und liest EIN JSON-Objekt."""

    ShimError = ShimError

    def __init__(self, echt: EchtesSubprocess, ruft_cli: bool = True,
                 argv: list[str] | None = None) -> None:
        self.subprocess = echt
        self.ruft_cli = ruft_cli
        self.argv = argv or ["claude", "-p", "--output-format", "json", "--setting-sources", ""]
        self.innen: list[str] = []
        self.render_messages = self._render
        self.run_claude = self._run

    def _render(self, messages):
        systemteile, zuege = [], []
        for m in messages or []:
            inhalt = m.get("content", "")
            if isinstance(inhalt, list):
                inhalt = "".join(t.get("text", "") for t in inhalt
                                 if isinstance(t, dict) and t.get("type") == "text")
            if m.get("role") == "system":
                systemteile.append(str(inhalt))
            else:
                zuege.append(f"{str(m.get('role', 'user')).capitalize()}: {inhalt}")
        return "\n\n".join(systemteile), "\n\n".join(zuege)

    def _run(self, *, system_prompt, transcript, model=None, timeout=5, **_):
        self.innen.append(transcript)
        if not self.ruft_cli:
            return {"result": "ohne cli"}
        fertig = self.subprocess.run(list(self.argv), input=transcript, capture_output=True, text=True,
                                     encoding="utf-8", errors="replace", timeout=timeout, check=False)
        return json.loads(fertig.stdout)


def eingerichtet(**kwargs) -> tuple[AnhangShim, EchtesSubprocess]:
    echt = EchtesSubprocess(**{k: kwargs.pop(k) for k in ("stdout", "returncode") if k in kwargs})
    shim = AnhangShim(echt, **kwargs)
    huelle.anhaenge_einrichten(shim)
    return shim, echt


def laufen(shim: AnhangShim, nachrichten: list[dict]):
    system_prompt, transcript = shim.render_messages(nachrichten)
    return shim.run_claude(system_prompt=system_prompt, transcript=transcript, model=None, timeout=5)


def paar_folgt(argv: list[str], schalter: str, wert: str) -> bool:
    return any(argv[i] == schalter and argv[i + 1] == wert for i in range(len(argv) - 1))


def test_reiner_text_bleibt_unveraendert():
    nachrichten = [{"role": "system", "content": "Du hilfst."},
                   {"role": "user", "content": [{"type": "text", "text": "Hallo"}, {"type": "text", "text": " Welt"}]},
                   {"role": "assistant", "content": "Hi"}]
    vorher = copy.deepcopy(nachrichten)
    ergebnis = huelle.nachrichten_vorbereiten(nachrichten)
    assert ergebnis == vorher and nachrichten == vorher
    assert ergebnis is not nachrichten
    assert ergebnis[0] is nachrichten[0] and ergebnis[2] is nachrichten[2]

    shim, echt = eingerichtet()
    argv, eingabe = ["claude", "-p", "--output-format", "json"], "User: Hallo"
    fertig = shim.subprocess.run(argv, input=eingabe, capture_output=True)
    assert echt.aufrufe[0][0] is argv and echt.aufrufe[0][1]["input"] is eingabe
    assert fertig.stdout == json.dumps(ERGEBNIS)
    assert shim.subprocess.TimeoutExpired is subprocess.TimeoutExpired

    assert laufen(shim, nachrichten) == ERGEBNIS
    argv2, kwargs2 = echt.aufrufe[1]
    assert paar_folgt(argv2, "--output-format", "json") and "--input-format" not in argv2
    assert kwargs2["input"] is shim.innen[0]


def test_png_geht_als_stream_json_an_die_cli():
    ausgabe = "\n".join([json.dumps({"type": "system", "subtype": "init"}),
                         json.dumps({"type": "assistant", "message": {}}),
                         json.dumps(ERGEBNIS), ""])
    shim, echt = eingerichtet(stdout=ausgabe)
    nachrichten = frage({"type": "text", "text": "Was steht im Bild?"}, bild(data_url("image/png", PNG)))
    _, transcript = shim.render_messages(nachrichten)
    assert f"<<shim-bild-{huelle._NONCE}:image/png:" in transcript

    assert laufen(shim, nachrichten) == ERGEBNIS
    argv, kwargs = echt.aufrufe[0]
    assert paar_folgt(argv, "--input-format", "stream-json")
    assert paar_folgt(argv, "--output-format", "stream-json")
    assert "--verbose" in argv and not paar_folgt(argv, "--output-format", "json")
    eingabe = kwargs["input"]
    assert eingabe.endswith("\n") and eingabe.count("\n") == 1
    zeile = json.loads(eingabe)
    assert zeile["type"] == "user" and zeile["message"]["role"] == "user"
    inhalt = zeile["message"]["content"]
    assert [t["type"] for t in inhalt] == ["text", "image"]
    assert "Was steht im Bild?" in inhalt[0]["text"]
    assert inhalt[1] == {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PNG}}
    assert huelle._NONCE not in eingabe


def test_zwei_bilder_mit_text_dazwischen():
    shim, echt = eingerichtet()
    laufen(shim, frage({"type": "text", "text": "Erstes:"}, bild(data_url("image/JPG", JPG)),
                       {"type": "text", "text": "Zweites:"}, bild(data_url("image/png", PNG))))
    inhalt = json.loads(echt.aufrufe[0][1]["input"])["message"]["content"]
    assert [t["type"] for t in inhalt] == ["text", "image", "text", "image"]
    assert inhalt[1]["source"]["media_type"] == "image/jpeg" and inhalt[1]["source"]["data"] == JPG
    assert "Zweites:" in inhalt[2]["text"] and inhalt[3]["source"]["data"] == PNG


def test_bildadresse_als_reiner_string():
    teil = {"type": "image_url", "image_url": data_url("image/webp", PNG)}
    ergebnis = huelle.nachrichten_vorbereiten(frage(teil))
    assert f"<<shim-bild-{huelle._NONCE}:image/webp:{PNG}>>" in ergebnis[1]["content"][0]["text"]


PDF_TEIL = {"type": "file", "file": {"filename": "document.pdf",
                                     "file_data": "data:application/pdf;base64,JVBERi0xLjQK"}}


@pytest.mark.parametrize(("teile", "grund"), [
    ([PDF_TEIL], "datei"),
    ([bild(data_url("image/svg+xml", "PHN2Zz48L3N2Zz4="))], "bildart"),
    ([{"type": "input_image", "image_url": data_url("image/png", PNG)}], "bildart"),
    ([bild("https://example.org/bild.png")], "bildadresse"),
    ([bild(data_url("image/png", base64.b64encode(b"\0" * (5 * 1024 * 1024 + 1)).decode("ascii")))], "zu_gross"),
    ([bild(data_url("image/png", PNG)) for _ in range(21)], "zu_viele"),
    ([bild(data_url("image/png", "@@kein base64@@"))], "kaputt"),
    ([bild("data:image/png,ohne-base64")], "kaputt"),
    ([{"type": "input_audio", "input_audio": {"data": "UklGRg==", "format": "wav"}}], "ton"),
])
def test_abgelehnter_anhang_ruft_weder_cli_noch_budget(teile, grund):
    echt, budget = EchtesSubprocess(), FalschesBudget()
    shim = AnhangShim(echt)
    huelle.umhuellen(shim, budget, "rowboat-server")  # Reihenfolge wie in main()
    huelle.anhaenge_einrichten(shim)
    with pytest.raises(ShimError) as fehler:
        laufen(shim, frage({"type": "text", "text": "Schau mal"}, *teile))
    assert str(fehler.value) == KLARTEXT[grund]
    assert shim.innen == [] and echt.aufrufe == [] and budget.log == []


def test_erster_grund_gewinnt():
    shim, _ = eingerichtet()
    with pytest.raises(ShimError) as fehler:
        laufen(shim, frage(PDF_TEIL, bild("http://example.org/a.png")))
    assert str(fehler.value) == KLARTEXT["datei"]


def test_vom_aufrufer_getippte_marke_bleibt_text():
    shim, echt = eingerichtet()
    getippt = (f"<<shim-bild-abc:image/png:{PNG}>> <<shim-bild-{'0' * 32}:image/png:{PNG}>> "
               f"<<shim-anhang-fehler-{'0' * 32}:datei>> <<shim-anhang-fehler-:kaputt>>")
    assert laufen(shim, frage({"type": "text", "text": getippt})) == ERGEBNIS
    argv, kwargs = echt.aufrufe[0]
    assert paar_folgt(argv, "--output-format", "json") and kwargs["input"] is shim.innen[0]
    assert getippt in kwargs["input"]


def test_unbekannter_teiltyp_wird_weggelassen(capsys):
    nachrichten = frage({"type": "text", "text": "Hallo"}, {"type": "Refusal-Ding!!", "refusal": "x"},
                        {"type": "irgendwas_" + "x" * 40})
    ergebnis = huelle.nachrichten_vorbereiten(nachrichten)
    assert ergebnis[1]["content"] == [{"type": "text", "text": "Hallo"}]
    zeilen = [z for z in capsys.readouterr().err.splitlines() if z.startswith("anhang:")]
    assert zeilen == ["anhang: unbekannter Teil-Typ refusalding"]
    shim, echt = eingerichtet()
    assert laufen(shim, nachrichten) == ERGEBNIS


def test_bild_ohne_cli_aufruf_ist_fehler():
    shim, echt = eingerichtet(ruft_cli=False)
    with pytest.raises(ShimError, match="Bild wurde nicht an die CLI gegeben"):
        laufen(shim, frage(bild(data_url("image/png", PNG))))
    assert len(shim.innen) == 1 and echt.aufrufe == []


def test_argv_ohne_json_ausgabe_ist_fehler():
    shim, echt = eingerichtet(argv=["claude", "-p", "--output-format", "text"])
    with pytest.raises(ShimError, match="passt nicht zum Shim"):
        laufen(shim, frage(bild(data_url("image/png", PNG))))
    assert echt.aufrufe == []


def test_gekuerzte_marke_ist_fehler():
    shim, echt = eingerichtet()
    _, transcript = shim.render_messages(frage({"type": "text", "text": "Schau"}, bild(data_url("image/png", PNG))))
    gekuerzt = transcript[: transcript.index(huelle._NONCE) + 60] + " (gekuerzt)"
    with pytest.raises(ShimError) as fehler:
        shim.run_claude(system_prompt="", transcript=gekuerzt, model=None, timeout=5)
    assert str(fehler.value) == KLARTEXT["kaputt"]
    assert shim.innen == [] and echt.aufrufe == []


def test_bild_im_system_prompt_ist_fehler():
    shim, echt = eingerichtet()
    nachrichten = [{"role": "system", "content": [bild(data_url("image/png", PNG))]},
                   {"role": "user", "content": "Hallo"}]
    with pytest.raises(ShimError, match="System-Nachricht"):
        laufen(shim, nachrichten)
    assert shim.innen == [] and echt.aufrufe == []


def test_fehlende_teile_am_shim_verhindern_start():
    ohne_subprocess = SimpleNamespace(render_messages=lambda m: ("", ""), run_claude=lambda **k: {},
                                      ShimError=ShimError)
    with pytest.raises(SystemExit, match="subprocess"):
        huelle.anhaenge_einrichten(ohne_subprocess)


def test_werkzeugmodul_wird_mit_umhuellt():
    gesehen = []
    werkzeuge = SimpleNamespace(render_messages_with_tools=lambda m: gesehen.append(m) or ("", "x"))
    huelle.anhaenge_einrichten(AnhangShim(EchtesSubprocess()), werkzeuge)
    werkzeuge.render_messages_with_tools(frage(PDF_TEIL))
    assert f"<<shim-anhang-fehler-{huelle._NONCE}:datei>>" in gesehen[0][1]["content"][0]["text"]


def test_stderr_zeile_ohne_bilddaten(capsys):
    shim, _ = eingerichtet()
    gross = base64.b64encode(bytes(range(256)) * 800).decode("ascii")
    laufen(shim, frage(bild(data_url("image/png", PNG)), bild(data_url("image/jpeg", gross))))
    fehler = capsys.readouterr().err
    zeilen = [z for z in fehler.splitlines() if z.startswith("anhang:")]
    assert zeilen == ["anhang: 2 Bilder (image/png 1 kB, image/jpeg 205 kB) an die CLI"]
    assert PNG not in fehler and gross[:40] not in fehler and huelle._NONCE not in fehler


# ------------------------------------------------- mit der echten Shim-Datei
ECHTER_SHIM = Path.home() / ".local" / "bin" / "claude_code_openai_shim.py"
ECHTE_WERKZEUGE = ECHTER_SHIM.with_name("claude_code_openai_tools.py")


@pytest.fixture
def echter_shim(monkeypatch):
    if not ECHTER_SHIM.is_file():
        pytest.skip("echte Shim-Datei liegt hier nicht")
    for name in ("CAPTAIN_ARTIFACT_ROOT", "SHIM_EXTRA_MCP_CONFIG", "SHIM_NEUTRALIZE_DOUBLE_BRACKETS"):
        monkeypatch.delenv(name, raising=False)
    name = "claude_code_openai_shim_anhangprobe"
    shim = huelle._laden(ECHTER_SHIM, name)
    monkeypatch.setattr(shim, "resolve_cli", lambda: "claude-attrappe")
    aufrufe: list[tuple] = []

    def run(argv, **kwargs):
        aufrufe.append((argv, kwargs))
        if "--input-format" in argv:
            stdout = json.dumps({"type": "system", "subtype": "init"}) + "\n" + json.dumps(ERGEBNIS) + "\n"
        else:
            stdout = json.dumps(ERGEBNIS)
        return subprocess.CompletedProcess(argv, 0, stdout, "")

    monkeypatch.setattr(subprocess, "run", run)  # nur das echte run HINTER dem Stellvertreter
    try:
        yield shim, aufrufe
    finally:
        sys.modules.pop(name, None)


def _gegen_echten_shim(shim, aufrufe, darstellen):
    _, mit_bild = darstellen(frage({"type": "text", "text": "Was steht im Bild?"}, bild(data_url("image/png", PNG))))
    assert shim.run_claude(system_prompt="S", transcript=mit_bild, model=None, timeout=5) == ERGEBNIS
    argv, kwargs = aufrufe[-1]
    assert argv[0] == "claude-attrappe"
    assert paar_folgt(argv, "--input-format", "stream-json") and paar_folgt(argv, "--output-format", "stream-json")
    assert "--verbose" in argv and "--system-prompt-file" in argv
    inhalt = json.loads(kwargs["input"])["message"]["content"]
    assert [t["type"] for t in inhalt] == ["text", "image"] and inhalt[1]["source"]["data"] == PNG

    _, nur_text = darstellen(frage({"type": "text", "text": "Nur Text"}))
    assert shim.run_claude(system_prompt="S", transcript=nur_text, model=None, timeout=5) == ERGEBNIS
    argv, kwargs = aufrufe[-1]
    assert paar_folgt(argv, "--output-format", "json") and "--input-format" not in argv and "--verbose" not in argv
    assert kwargs["input"] is nur_text


def test_echter_shim_reicht_bild_weiter(echter_shim):
    shim, aufrufe = echter_shim
    huelle.anhaenge_einrichten(shim)
    _gegen_echten_shim(shim, aufrufe, shim.render_messages)


def test_echtes_werkzeugmodul_reicht_bild_weiter(echter_shim):
    if not ECHTE_WERKZEUGE.is_file():
        pytest.skip("echtes Werkzeugmodul liegt hier nicht")
    shim, aufrufe = echter_shim
    name = "claude_code_openai_tools_anhangprobe"
    werkzeuge = huelle._laden(ECHTE_WERKZEUGE, name)
    try:
        huelle.anhaenge_einrichten(shim, werkzeuge)
        _gegen_echten_shim(shim, aufrufe, werkzeuge.render_messages_with_tools)
    finally:
        sys.modules.pop(name, None)


# -- Festes Modell (Zugang des Gedaechtnisses: nur Haiku) --------------------------------------

def test_festes_modell_ersetzt_die_wahl_des_aufrufers():
    shim = FalscherShim()
    shim._MODEL_ALIASES = {"claude-code-haiku": "haiku", "claude-code-opus": "opus"}
    huelle.modell_festlegen(shim, "claude-code-haiku")
    shim.run_claude(model="claude-code-opus", transcript="x")
    shim.run_claude(transcript="y")                       # ohne Angabe waehlte die CLI das Modell des Kontos
    assert [a["model"] for a in shim.aufrufe] == ["claude-code-haiku", "claude-code-haiku"]


def test_festes_modell_muss_der_shim_kennen():
    shim = FalscherShim()
    shim._MODEL_ALIASES = {"claude-code-haiku": "haiku"}
    with pytest.raises(SystemExit, match="SHIM_NUR_MODELL"):
        huelle.modell_festlegen(shim, "haiku")           # kein Name des Shims: sonst liefe das Modell des Kontos


def test_festes_modell_liegt_unter_dem_budget():
    shim, budget = FalscherShim(), FalschesBudget(erlaubt=False)
    shim._MODEL_ALIASES = {"claude-code-haiku": "haiku"}
    huelle.umhuellen(shim, budget, "rowboat-gedaechtnis")
    huelle.modell_festlegen(shim, "claude-code-haiku")
    with pytest.raises(ShimError, match="tagesgrenze"):
        shim.run_claude(model="claude-code-opus")
    assert shim.aufrufe == []


def test_festes_modell_aus_umgebung():
    assert huelle.modell_aus_umgebung({}) == ""
    assert huelle.modell_aus_umgebung({"SHIM_NUR_MODELL": " claude-code-haiku\r"}) == "claude-code-haiku"


# -- Ohne eingebaute Werkzeuge (Zugang des Gedaechtnisses: reine Textantwort) -------------------

class ShimMitSchalter:
    ShimError = ShimError
    _MODEL_ALIASES = {"claude-code-haiku": "haiku"}

    def __init__(self) -> None:
        self.aufrufe: list[dict] = []

        def run_claude(*, transcript: str = "", model=None, disable_builtin_tools: bool = False):
            self.aufrufe.append({"model": model, "disable_builtin_tools": disable_builtin_tools})
            return "antwort"

        self.run_claude = run_claude


def test_ohne_werkzeuge_gilt_fuer_jeden_aufruf():
    shim = ShimMitSchalter()
    huelle.umhuellen(shim, FalschesBudget(), "rowboat-gedaechtnis")
    huelle.werkzeuge_abschalten(shim)
    shim.run_claude(transcript="x")
    shim.run_claude(transcript="y", disable_builtin_tools=False)      # der Aufrufer kann es nicht zuruecknehmen
    assert [a["disable_builtin_tools"] for a in shim.aufrufe] == [True, True]


def test_ohne_werkzeuge_braucht_einen_shim_der_den_schalter_kennt():
    with pytest.raises(SystemExit, match="SHIM_OHNE_WERKZEUGE"):
        huelle.werkzeuge_abschalten(FalscherShim())     # sonst liefe die CLI still MIT ihren Werkzeugen


def test_ohne_werkzeuge_aus_umgebung():
    assert huelle.ohne_werkzeuge({}) is False
    assert huelle.ohne_werkzeuge({"SHIM_OHNE_WERKZEUGE": " 1\r"}) is True
    assert huelle.ohne_werkzeuge({"SHIM_OHNE_WERKZEUGE": "0"}) is False


def test_zugang_des_gedaechtnisses_ruft_die_cli_mit_haiku_und_ohne_werkzeuge(echter_shim):
    shim, aufrufe = echter_shim
    huelle.umhuellen(shim, FalschesBudget(), "rowboat-gedaechtnis")
    huelle.modell_festlegen(shim, "claude-code-haiku")
    huelle.werkzeuge_abschalten(shim)
    assert shim.run_claude(system_prompt="S", transcript="Notiztext", model="claude-code-opus", timeout=5) == ERGEBNIS
    argv, _ = aufrufe[-1]
    assert paar_folgt(argv, "--model", "haiku")
    assert paar_folgt(argv, "--tools", "")               # keine Shell, kein Lesen, kein Schreiben in der CLI
