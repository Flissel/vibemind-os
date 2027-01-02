"""Disk-Skill strich-reel: Kopf, Regeln der Reihe, Zahlen aus dem Pruefprogramm, gueltige Vorlage, richtiges Werkzeug."""
from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import yaml

HEADLESS = Path(__file__).resolve().parents[1] / "deploy" / "headless"
AUFTRAEGE = HEADLESS / "auftraege"
SKILL = HEADLESS / "skills" / "strich-reel" / "SKILL.md"
TEXT = SKILL.read_text(encoding="utf-8")
VORLAGE = re.search(r"```html\n(.*?)```", TEXT, re.S).group(1)
FLACH = " ".join(TEXT.replace(VORLAGE, "").split())


def _laden(name: str):
    spec = importlib.util.spec_from_file_location(f"{name}_strich_skill", AUFTRAEGE / f"{name}.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


kl, sl = _laden("konzept_lesen"), _laden("strich_lesen")


def _beispiel() -> dict:
    strich, satz = sl.lesen(VORLAGE, kl)
    assert satz is None and strich is not None, satz
    return strich


def test_kopf():
    kopf = yaml.safe_load(TEXT.split("---")[1])
    assert kopf["name"] == "strich-reel" and "Mach ein Strich-Reel über X" in kopf["description"]
    assert "executeMcpTool" in kopf["tools"] and "file-writeText" in kopf["tools"]


def test_beispiel_ist_gueltig_und_haelt_die_regeln_der_reihe():
    a = _beispiel()
    assert sl.pruefen(a, sl.ZEICHEN_VORGABE) == []
    assert 5 <= len(a["sketche"]) <= 7
    for s in a["sketche"]:
        assert 3 <= sum("wer" in e for e in s["ablauf"]) <= 5
    erster = [i for i, s in enumerate(a["sketche"]) if any(e.get("wer") == "ERSTER" for e in s["ablauf"])]
    assert 2 <= len(erster) <= 4 and erster[-1] == len(a["sketche"]) - 1
    assert "marke" not in a["schluss"]                   # die Werkbank setzt die Marke des Auftrags ein


def test_titel_zweimal_gleich_und_block_direkt_dahinter():
    titel = re.search(r"<title>(.*?)</title>\n<script type=\"application/json\" id=\"rowboat-konzept\">", VORLAGE).group(1)
    assert f"<h1>{titel}</h1>" in VORLAGE


def test_seite_holt_nichts_aus_dem_netz():
    assert not re.search(r"https?://|src=|href=|innerHTML", VORLAGE)


def test_regeln_der_reihe_stehen_da():
    for satz in ("Fünf bis sieben Sketche", "drei bis fünf gesprochenen Zeilen", "höchstens sechs Wörter",
                 "wie sinnlos soziale Medien sind", "Ein Gag kehrt wieder", "Eigene Figuren und eigene Witze",
                 "Nichts aus Reihen, Filmen oder Videos anderer", "Keine echten Menschen, Marken oder Parteien",
                 "Keine sexuelle Gewalt", "Kinder sind nie Opfer", "ohne Rückfrage nach dem Preis",
                 "ein erfundenes Spiel", "kein Name, keine Figuren und keine Bilder eines echten Spiels",
                 "Veröffentlicht wird damit nichts"):
        assert satz in FLACH, satz


def test_zahlen_und_werte_wie_im_pruefprogramm():
    for name in (*sl.ARTEN, *sl.POSEN, *sl.SZENEN, *sl.KLAENGE, *sl.HUETE, *sl.WAFFEN):
        assert f"`{name}`" in FLACH, name
    grenzen = {k: (h, b) for k, h, b in sl.SCHLUSS_FELDER}
    for satz in (f"höchstens {sl.ZEICHEN_VORGABE} Zeichen", f"höchstens {sl.TEXT_MAX} Zeichen",
                 f"höchstens {sl.EINTRAEGE_MAX} Einträge", f"1 bis {sl.ROLLEN_MAX} Figuren", f"1 bis {sl.FIGUREN_MAX} Figuren",
                 f"{sl.TITEL_MIN} bis {sl.TITEL_MAX} Zeichen", f"{sl.THEMA_MIN} bis {sl.THEMA_MAX} Zeichen",
                 f"{sl.X_MIN} links bis {sl.X_MAX} rechts", f"bis {sl.TAFEL[0]} Zeilen zu {sl.TAFEL[1]} Zeichen",
                 f"ein Wort bis {sl.KNALL_MAX} Zeichen",
                 "`gross` ({} Zeilen zu {} Zeichen".format(*grenzen["gross"]), "`danach` ({} zu {})".format(*grenzen["danach"]),
                 "`frage` ({} zu {})".format(*grenzen["frage"]), "`klein` ({} zu {})".format(*grenzen["klein"]),
                 f"höchstens {sl.CHAT_START_MAX} Zeilen", f"je höchstens {sl.CHAT_MAX} Zeichen",
                 f"ein Wort bis {sl.SCHWEB_MAX} Zeichen", f"bis {sl.SCHILD_MAX} Zeichen",
                 "höchstens 20.000 Zeichen"):
        assert satz in FLACH, satz
    assert kl.BLOCK_MAX == 20000 and sl.WORTE_MAX == 6


def test_uebergabe_ruft_das_strich_werkzeug():
    aufruf = re.search(r'executeMcpTool\(\{serverName: "([^"]+)", toolName: "([^"]+)", arguments: \{pfad: "([^"]+)"', TEXT)
    assert aufruf.groups() == ("rowboat-auftraege", "strich_auftrag_aus_konzept", "knowledge/Konzepte/Strich/<Name>.html")
    dienst = (AUFTRAEGE / "server.py").read_text(encoding="utf-8")
    assert f'WERKZEUG_STRICH = "{aufruf[2]}"' in dienst and f'FastMCP("{aufruf[1]}"' in dienst


def test_bauen_kopiert_nur_die_skill_datei():
    code = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8").splitlines()
    assert "$strichSkillOrdner = Join-Path $PSScriptRoot 'skills/strich-reel'" in code
    assert "$strichSkillZiel = '~/rowboat-data/skills/strich-reel'" in code
    assert any("'ssh'" in z and "mkdir -p" in z and "$strichSkillZiel" in z for z in code)
    (kopieren,) = [z for z in code if z.lstrip().startswith("Invoke-Schritt $strichSkillOrdner ")]
    assert "'scp'" in kopieren and "'SKILL.md'" in kopieren and "'-r'" not in kopieren


def test_unter_der_grenze_eines_werkzeugergebnisses():
    assert len(TEXT) < 20000                            # Vorgabe SHIM_RESULT_LIMIT: dahinter saehe das Modell nichts


def test_datenblock_ist_reines_json():
    json.loads(VORLAGE.split('id="rowboat-konzept">', 1)[1].split("</script>", 1)[0])


def test_ausroll_liste():
    datei = HEADLESS.parents[3] / "docs" / "operations" / "2026-12-31-strich-reel-anschluss-ausrollen.md"
    text = datei.read_text(encoding="utf-8")
    schritte = [text.index(f"## Schritt {n}: {name}") for n, name in
                ((1, "Werkbank"), (2, "Sales"), (3, "Dienst"), (4, "Skill"), (5, "Werkbank-Bote"), (6, "Einschalten"),
                 (7, "Probe"))]
    assert schritte == sorted(schritte)
    for anfang, ende in zip(schritte, schritte[1:]):
        assert "**Rückweg" in text[anfang:ende] and "**Startet neu:**" in text[anfang:ende], text[anfang:anfang + 40]
    befehle = "\n".join(re.findall(r"```\n(.*?)```", text, re.S))
    assert "bauen.ps1" not in befehle and "shim" not in befehle.lower()
    kopiert = next(z for z in befehle.splitlines() if "scp " in z)
    # Die Liste gilt fuer den Stand mit dem Strich-Reel; song_lesen.py kam danach (eigene Ausroll-Liste).
    assert all(d.name in kopiert for d in AUFTRAEGE.glob("*.py") if d.name != "song_lesen.py") and "Dockerfile" in kopiert
    assert "vorher oder zusammen" in text and not re.search(r"\b(?!127\.0\.0\.1)\d{1,3}(\.\d{1,3}){3}\b", text)
