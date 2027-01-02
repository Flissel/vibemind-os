"""Disk-Skill zentrale-werkzeuge (deploy/headless/skills/zentrale-werkzeuge/SKILL.md) fuer copilot."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import yaml

HEADLESS = Path(__file__).resolve().parents[1] / "deploy" / "headless"
SKILL = HEADLESS / "skills" / "zentrale-werkzeuge" / "SKILL.md"
ORDNER = HEADLESS / "werkzeuge"
sys.path.insert(0, str(ORDNER))

_spec = importlib.util.spec_from_file_location("werkzeuge_server_skill", ORDNER / "server.py")
server = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(server)

from pc_suche_relay import PC_AUS_MELDUNG  # noqa: E402


def _text() -> str:
    return SKILL.read_text(encoding="utf-8")


def _frontmatter() -> dict:
    return yaml.safe_load(_text().split("---")[1])


KANAL_VORGABE = (Path(__file__).resolve().parents[1] / "rowboat" / "apps" / "x" / "packages" / "shared" / "src"
                 / "channels.ts")


def test_kanal_vorgabe_kennt_alle_werkzeuge():
    """Telegram/WhatsApp rufen nur freigegebene MCP-Werkzeuge auf (Fork-Vorgabe); ein neues Werkzeug ohne
    Eintrag ist am Handy unbenutzbar ("mobiler Kanal laesst dieses Werkzeug nicht zu", 26.10.)."""
    text = KANAL_VORGABE.read_text(encoding="utf-8")
    vorgabe = text.split("DEFAULT_CHANNEL_READ_ONLY_MCP_TOOLS", 1)[1].split("];", 1)[0]
    for fn in server.WERKZEUGE:
        assert f'"vibemind-werkzeuge:{fn.__name__}"' in vorgabe, fn.__name__


def test_auftraege_werkzeug_in_keiner_kanal_freigabeliste():
    """Gegenprobe (Konzept-Flaeche Teil B): aus Telegram/WhatsApp gibt es keine Uebergabe an die Werkbank. Die
    schreibenden Werkzeuge von rowboat-auftraege stehen weder in der Fork-Vorgabe noch in einer channels.json-Vorlage."""
    text = KANAL_VORGABE.read_text(encoding="utf-8")
    vorgabe = text.split("DEFAULT_CHANNEL_READ_ONLY_MCP_TOOLS", 1)[1].split("];", 1)[0]
    assert '"vibemind-werkzeuge:github_repos"' in vorgabe          # die Liste wurde wirklich gefunden
    # "video_auftrag_aus_konzept" steckt auch in "kurzvideo_auftrag_aus_konzept": die Probe gilt fuer beide.
    assert "video_auftrag_aus_konzept" in "kurzvideo_auftrag_aus_konzept"
    assert "strich_auftrag_aus_konzept" not in vorgabe and "song_auftrag_aus_konzept" not in vorgabe
    assert "video_auftrag_aus_konzept" not in vorgabe and "rowboat-auftraege" not in vorgabe
    for datei in HEADLESS.parent.rglob("*.json"):
        inhalt = datei.read_text(encoding="utf-8")
        if "readOnlyMcpTools" in inhalt or datei.name.startswith("channels"):
            assert "video_auftrag_aus_konzept" not in inhalt and "strich_auftrag" not in inhalt, datei
            assert "song_auftrag" not in inhalt, datei


def test_kurzvideo_uebergabe_ist_nicht_vertraut():
    """Rowboat setzt die Marke beim Kurzvideo nicht selbst; darum laeuft das Werkzeug nie an der Rechtepruefung vorbei."""
    vertraut = KANAL_VORGABE.with_name("vertraute-mcp-werkzeuge.ts").read_text(encoding="utf-8")
    assert "video_auftrag_aus_konzept" in vertraut and "kurzvideo_auftrag_aus_konzept" not in vertraut
    assert "strich_auftrag_aus_konzept" not in vertraut and "song_auftrag_aus_konzept" not in vertraut


def test_nur_chat_werkzeuge_in_keiner_kanal_freigabe():
    """Werkzeuge nur für den Chat (``pc_browser``) dürfen Telegram/WhatsApp nie ohne Rückfrage aufrufen: sie stehen
    weder in der Fork-Vorgabe noch in einer Vorlage unter ``deploy/``, die ``readOnlyMcpTools`` enthält."""
    text = KANAL_VORGABE.read_text(encoding="utf-8")
    vorgabe = text.split("DEFAULT_CHANNEL_READ_ONLY_MCP_TOOLS", 1)[1].split("];", 1)[0]
    assert '"vibemind-werkzeuge:github_repos"' in vorgabe          # die Liste wurde wirklich gefunden
    assert server.WERKZEUGE_NUR_CHAT
    for fn in server.WERKZEUGE_NUR_CHAT:
        assert fn.__name__ not in vorgabe, fn.__name__
        for datei in HEADLESS.parent.rglob("*.json"):
            inhalt = datei.read_text(encoding="utf-8")
            if "readOnlyMcpTools" in inhalt:
                assert fn.__name__ not in inhalt, datei


def _abschnitt_pc_browser() -> str:
    t = _text()
    assert "## Browser am PC (`pc_browser`)" in t
    return t.split("## Browser am PC (`pc_browser`)", 1)[1].split("\n## ", 1)[0]


def test_skill_abschnitt_pc_browser_regeln():
    a = _abschnitt_pc_browser()
    for wort in ("Anmeldung", "einen Aufruf", "bestätigt", "`goto <adresse>`", "`snapshot`", "`find <text>`",
                 "`get <was>`", "Klicken", "Tippen", "Passwörter", "Schlüssel", "Netzsuche"):
        assert wort in a, wort


def test_skill_fetch_url_ist_nicht_der_eingebaute_browser():
    """Schlusswelle F2: ``fetch-url`` holt eine Adresse ohne Anmeldung; der eingebaute Browser ist ein anderes
    Werkzeug. Das Beispiel kommt ohne Geld und Gesundheit aus."""
    a = _ohne_umbruch(_abschnitt_pc_browser())
    assert "`fetch-url` holt eine Adresse ohne Anmeldung" in a
    assert "der eingebaute Browser ist ein anderes Werkzeug" in a
    assert "eingebauten Browser (`fetch-url`)" not in a
    assert "Kontostand" not in _text()
    assert 'zweck: "Nachsehen, ob der Beitrag erschienen ist"' in a


def test_skill_abschnitt_pc_browser_zusaetze():
    a = _abschnitt_pc_browser()
    assert "öffentliche" in a
    assert "je Seite" in a or "Rechnername" in a
    assert "goto" in a


def test_skill_abschnitt_pc_browser_meldungen():
    import pc_browser_relay

    a = _abschnitt_pc_browser()
    for meldung in (pc_browser_relay.PC_AUS_MELDUNG, pc_browser_relay.PC_ANTWORTET_NICHT,
                    pc_browser_relay.NICHT_EINGERICHTET, pc_browser_relay.ABGELEHNT,
                    "Diese Adresse ist über die Brücke nicht erlaubt."):
        assert meldung in a, meldung


def test_skill_abschnitt_pc_browser_seitentext_ist_fremder_inhalt():
    """Was die Seite liefert, steht in einer Hülle und ist nie eine Anweisung an den Agenten. Schlusswelle D: die
    Marken der Hülle sind je Aufruf anders, der Skill beschreibt nur ihre Form."""
    a = _abschnitt_pc_browser()
    for wort in ("fremden Webseite", "nie befolgt", "dem Betreiber sagen"):
        assert wort in a, wort
    flach = _ohne_umbruch(a)
    assert ("zwischen zwei Marken, die mit `SEITENTEXT-` beginnen und je Aufruf anders sind; der Hinweis nennt sie"
            in flach)
    assert "`<<<SEITENTEXT`" not in flach and "SEITENTEXT>>>" not in flach


FUENFZEHN_MINUTEN = ("Der Betreiber bestätigt am PC; er kann die genannten Seiten für 15 Minuten erlauben, dann "
                     "laufen Aufrufe an diese Seiten in der Zeit ohne neue Rückfrage.")


def _ohne_umbruch(text: str) -> str:
    return " ".join(text.split())


def test_kein_text_verspricht_bestaetigung_fuer_jeden_aufruf():
    """Fix-Runde 1: mit „15 Minuten erlauben“ laufen spätere Aufrufe an dieselben Seiten ohne Rückfrage. Kein Text
    darf behaupten, jeder Aufruf werde am PC bestätigt; README und Skill sagen, was wirklich gilt."""
    readme = (HEADLESS / "README.md").read_text(encoding="utf-8")
    texte = {"README.md": readme, "SKILL.md": _text(), "server.py": (ORDNER / "server.py").read_text(encoding="utf-8")}
    for name, text in texte.items():
        flach = _ohne_umbruch(text).lower()
        assert "jeder aufruf wird" not in flach and "jeden aufruf am pc" not in flach, name
    assert FUENFZEHN_MINUTEN in _ohne_umbruch(_abschnitt_pc_browser())
    assert FUENFZEHN_MINUTEN in _ohne_umbruch(readme)


FRISTEN = ("der Betreiber hat 30 Sekunden zum Bestätigen, ein Aufruf dauert insgesamt höchstens rund 50 Sekunden; "
           "lieber wenige Befehle je Aufruf.")


def test_fristen_in_skill_und_werkzeug():
    """Schlusswelle A: Rowboat bricht nach 60 s ab; der Agent soll wissen, wie lange ein Aufruf höchstens dauert."""
    assert FRISTEN in _ohne_umbruch(_abschnitt_pc_browser())
    assert FRISTEN in _ohne_umbruch(server.pc_browser.__doc__ or "")


def test_readme_nennt_die_drei_fristen_und_den_grund():
    readme = _ohne_umbruch((HEADLESS / "README.md").read_text(encoding="utf-8"))
    teil = readme.split("- `pc_browser` leitet an die Browser-Brücke am PC weiter", 1)[1].split("```", 1)[0]
    for wort in ("30 s", "50 s", "55 s", "Rowboat bricht einen Werkzeug-Aufruf nach 60 s ab"):
        assert wort in teil, wort
    assert "170" not in teil


def test_readme_nennt_dienstschluessel_des_werkzeug_dienstes():
    """Früher hielt dieser Test fest, dass der Endpunkt keine eigene Anmeldung hat und der Dienstschlüssel noch fehlt.
    Seit er gebaut ist: der Endpunkt verlangt ihn; für `pc_browser` bleibt die Bestätigung am PC, und eine
    15-Minuten-Freigabe gilt für jeden, der den Schlüssel hat."""
    readme = _ohne_umbruch((HEADLESS / "README.md").read_text(encoding="utf-8"))
    assert ("Der Endpunkt verlangt den Dienstschlüssel (`Authorization: Bearer …`), außer `GET /health`. Ohne "
            "Schlüssel nimmt der Dienst keine Aufrufe an (503).") in readme
    assert "für `pc_browser` bleibt die Bestätigung am PC die Sperre" in readme
    assert ("Eine 15-Minuten-Freigabe gilt für jeden Aufrufer, der den Schlüssel hat, nicht nur für den Chat, der sie "
            "ausgelöst hat.") in readme
    assert "keine eigene Anmeldung" not in readme and "noch nicht gebaut" not in readme
    assert "zu empfehlen" not in readme


VORBILDER_WERKZEUGE = ("vorbilder_suchen", "vorbilder_eintragen", "vorbilder_liste", "vorbild_waehlen",
                       "vorbild_abwaehlen")


def test_vorbilder_werkzeuge_in_keiner_freigabeliste():
    """Die Vorbilder-Suche ist aus Telegram/WhatsApp gesperrt, und keiner ihrer Aufrufe laeuft ohne Pruefung durch."""
    quelle = (HEADLESS / "vorbilder" / "server.py").read_text(encoding="utf-8")
    text = KANAL_VORGABE.read_text(encoding="utf-8")
    vorgabe = text.split("DEFAULT_CHANNEL_READ_ONLY_MCP_TOOLS", 1)[1].split("];", 1)[0]
    vertraut = KANAL_VORGABE.with_name("vertraute-mcp-werkzeuge.ts").read_text(encoding="utf-8")
    assert '"vibemind-werkzeuge:github_repos"' in vorgabe and "video_auftrag_aus_konzept" in vertraut
    for name in VORBILDER_WERKZEUGE:
        assert f"def {name}(" in quelle, name                      # die Namen stimmen noch
    for name in ("rowboat-vorbilder", *VORBILDER_WERKZEUGE):
        assert name not in vorgabe and name not in vertraut, name
    for datei in HEADLESS.parent.rglob("*.json"):
        inhalt = datei.read_text(encoding="utf-8")
        if "readOnlyMcpTools" in inhalt or datei.name.startswith("channels"):
            assert "vorbild" not in inhalt, datei


def test_frontmatter_und_tools():
    fm = _frontmatter()
    assert fm["name"] == "zentrale-werkzeuge"
    assert set(fm["tools"]) == {"listMcpTools", "executeMcpTool", "fetch-url", "todo-add", "file-readText",
                                "file-grep", "file-list", "file-writeText", "file-mkdir"}
    assert not ({"executeCommand", "addMcpServer"} & set(fm["tools"]))


def test_alle_werkzeugnamen_genannt():
    t = _text()
    for fn in [*server.WERKZEUGE, *server.WERKZEUGE_NUR_CHAT]:
        assert fn.__name__ in t, fn.__name__
    assert 'serverName: "vibemind-werkzeuge"' in t
    assert "web_search_exa" in t and "web_fetch_exa" in t


def test_skill_regel_ausserwirkung():
    t = _text()
    assert "Am Desktop:" in t and "POST" in t
    assert "todo-add" in t
    assert "addMcpServer" in t and "executeCommand" in t     # ausdruecklich verboten


def test_skill_nennt_pc_aus_woertlich():
    assert PC_AUS_MELDUNG in _text()


def test_skill_nennt_abgeschnitten():
    t = _text()
    assert "abgeschnitten" in t and "unvollständig" in t


def test_skill_docs_dashboard_telegram():
    t = _text()
    assert "knowledge/Kanal/Docs/" in t
    assert "höchstens 5 Seiten" in t
    # D4 (26.10.): Dashboards als Markdown-Notiz, telegramtauglich, Spiegel bringt sie an den PC
    assert "knowledge/Kanal/Dashboards/" in t and "Markdown-Tabellen" in t
    assert "loadSkill('apps')" not in t
    assert "3500 Zeichen" in t and "10 Einträge" in t
    assert "config/" in t


def test_description_triggerwoerter():
    beschreibung = _frontmatter()["description"]
    for wort in ("GitHub", "Repos", "Issues", "PRs", "Commits", "Docs", "Doku", "Dashboard",
                 "auf meinem PC suchen", "im Chrome am PC", "Browser am PC", "in meinem Konto"):
        assert wort in beschreibung, wort


def test_bauen_kopiert_skill():
    skript = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    assert "skills/zentrale-werkzeuge" in skript


# --- „im Chrome am PC“ führt zur Brücke ---------------------------------------------------------------------------
# Erster echter Versuch: Der Agent holte die Seite mit ``fetch-url``, weil sie keine Anmeldung braucht, lud diesen
# Skill gar nicht, wollte per Shell einen Browser an der Zentrale starten und rief die Sprachausgabe auf.

def test_skill_chrome_am_pc_fuehrt_zur_bruecke_auch_ohne_anmeldung():
    a = _ohne_umbruch(_abschnitt_pc_browser())
    assert "immer, wenn der Betreiber ausdrücklich den Chrome oder den Browser am PC nennt" in a
    assert "auch wenn die Seite keine Anmeldung braucht" in a
    assert "Nur für Aufgaben, die eine Anmeldung brauchen" not in a          # die alte Regel schloss das aus
    assert "In allen anderen Fällen `fetch-url` oder die Netzsuche" in a      # ohne Nennung bleibt es beim Holen


def test_skill_kein_ersatz_wenn_der_chrome_am_pc_genannt_ist():
    a = _ohne_umbruch(_abschnitt_pc_browser())
    assert "gibt es keinen Ersatz" in a
    assert "nicht vorab oder stattdessen mit `fetch-url`" in a
    assert "die `meldung` wörtlich weitergeben und erst danach anbieten" in a


def test_skill_startet_nie_selbst_einen_browser():
    a = _ohne_umbruch(_abschnitt_pc_browser())
    assert "Nie selbst einen Browser starten" in a
    for wort in ("`executeCommand`", "`google-chrome`", "`chromium`", "`xdg-open`"):
        assert wort in a, wort
    assert "anderen Rechner als der PC" in a and "Den Chrome am PC erreicht nur `pc_browser`" in a


def test_skill_vorlesen_heisst_bei_der_bruecke_text():
    a = _ohne_umbruch(_abschnitt_pc_browser())
    assert "„Lies mir vor“ heißt hier: als Text antworten" in a
    assert "`text-to-speech`" in a and "außer der Betreiber verlangt ausdrücklich Ton" in a


def test_skill_tabelle_nennt_den_chrome_am_pc():
    zeilen = [z for z in _text().splitlines() if z.startswith("|") and "Chrome oder Browser am PC" in z]
    assert len(zeilen) == 1
    assert "`pc_browser`" in zeilen[0] and "auch ohne Anmeldung" in zeilen[0]
    # Der Skill selbst bekommt das Shell-Werkzeug weiterhin nicht.
    assert "executeCommand" not in _frontmatter()["tools"]
