"""Figur-Schritt (avatar) im Takt: im Schritt nur die Figur, Schlagwort und Untertitel in der Ebene; Name und Schild
der Figur stehen hochkant nirgends, auch nicht im Erklaer-Rahmen (Wunsch des Betreibers: keine Beschriftung der
Figur im Bild)."""
import re

import pytest

from spaces.marketing.claw import video_slides as vsl
from spaces.marketing.claw import video_untertitel as vu
from spaces.marketing.workers.video_stimme import Satz
from spaces.marketing.workers.video_worte import Wort


def _satz(start, *worte):     # worte: (text, anfang, ende) in Szenenzeit
    return Satz(" ".join(w[0] for w in worte), start, worte[-1][2] + 0.06 - start,
                worte=[Wort(*w) for w in worte])


S = [_satz(0.30, ("Null", 0.34, 0.80), ("Server", 0.80, 1.30), ("stehen.", 1.30, 1.84)),
     _satz(2.20, ("Alles", 2.24, 2.70), ("laeuft.", 2.70, 3.30))]
B = lambda *schritte: {"schritte": list(schritte)}
bs = lambda datei, **k: {"vorlage": "bildszene", "datei": datei, **k}

MARKE = {"akzent": "#22AA66"}

ERKLAER = {"firma": "Beispiel", "titel": "Thema", "stufe": "", "stufe_nr": None, "stufen": 0, "figur": "tux",
           "figur_name": "Pinguin-Name", "figur_gross": True, "schild": "Schild-Hinweis"}


def _html(bild, saetze=S, dauer=4.0, erklaer=None, **szene):
    plan = vsl.zeitplan(bild, saetze, dauer, takt=True)
    for i, p in enumerate(plan, 1):
        if p.vorlage == "bildszene": p.felder = {**p.felder, "bild_name": f"bild{i}.png"}
    return vsl.komposition({"format": "hoch", **szene}, plan, MARKE, "ton.wav", dauer, erklaer=erklaer,
                           saetze=saetze)


@pytest.fixture
def figur_ordner(tmp_path, monkeypatch):
    """Drei Mundbilder der Figur aus ERKLAER in einem eigenen Ordner (nur Kopfbytes, keine echten Bilder), damit
    figur_dateien sie findet, unabhaengig von den Bildern im Repository."""
    ordner = tmp_path / "figuren"
    (ordner / ERKLAER["figur"]).mkdir(parents=True)
    for name in vsl.MUNDBILDER:
        (ordner / ERKLAER["figur"] / f"{name}.png").write_bytes(b"\x89PNG")
    monkeypatch.setattr(vsl, "FIGUREN_ORDNER", ordner)
    assert len(vsl.figur_dateien(ERKLAER["figur"])) == 3
    return ordner


def test_figur_block_und_einblendung_ueberdecken_sich_nicht():
    unten = vsl.AVATAR_TAKT_OBEN + vsl.AVATAR_TAKT_FIGUR
    block_oben = vu.MITTE_Y_FIGUR - vu.GROESSE_FIGUR_MAX_PX * 1.1          # zwei Zeilen, Zeilenhoehe 1,1
    assert unten + 24 <= block_oben and vu.MITTE_Y_FIGUR + vu.GROESSE_FIGUR_MAX_PX * 1.1 <= 1516
    assert 232 + 2 * 132 * 1.04 + 24 <= vsl.AVATAR_TAKT_OBEN               # zwei Zeilen Schlagwort darueber


def test_figur_schritt_im_takt_hat_keinen_text_im_schritt(figur_ordner):
    h = _html(B({"vorlage": "avatar", "ab_satz": 0, "schlagwort": "HALLO", "unterzeile": "Zeile darunter"},
                bs("a/2.png", ab_satz=1)), erklaer=ERKLAER)
    koerper = h.split("<body>")[1]
    assert "avatartext" not in koerper and "Zeile darunter" not in koerper
    assert koerper.count("HALLO") == 1 and "ut-einblendung auf-grund" in koerper
    assert f"--figur:{vsl.AVATAR_TAKT_FIGUR}px" in koerper


def test_name_und_schild_der_figur_stehen_in_keinem_vollbild_schritt_und_keiner_neuen_ebene(figur_ordner):
    h = _html(B({"vorlage": "avatar", "ab_satz": 0, "schlagwort": "HALLO"},
                bs("a/2.png", ab_satz=1, schlagwort="NULL")), erklaer=ERKLAER)
    koerper = h.split("<body>")[1]
    # hochkant zeigt auch der Rahmen keine Beschriftung der Figur mehr: Name und Schild stehen nirgends im HTML
    assert 'class="figur gross"' in koerper                              # sonst prueft der Test nichts
    assert "pinguin-name" not in h.casefold() and "schild-hinweis" not in h.casefold()
    # Schritte und Ebene liegen im Koerper: die Pruefung oben deckt beide ab
    assert 'id="schritt1"' in koerper and 'class="untertitel"' in koerper


# --- ueber den Brief hinaus ------------------------------------------------------------------------------------------

def test_ohne_schlagwort_keine_einblendung_mit_dem_namen_der_figur(figur_ordner):
    h = _html(B({"vorlage": "avatar", "ab_satz": 0}, bs("a/2.png", ab_satz=1)), erklaer=ERKLAER)
    koerper = h.split("<body>")[1]
    assert "ut-einblendung" not in koerper and "avatartext" not in koerper
    assert "pinguin-name" not in h.casefold() and "schild-hinweis" not in h.casefold()
    assert f"--figur:{vsl.AVATAR_TAKT_FIGUR}px" in koerper


def test_block_auf_dem_figur_schritt_steht_unter_der_figur(figur_ordner):
    koerper = _html(B({"vorlage": "avatar", "ab_satz": 0, "schlagwort": "HALLO"}, bs("a/2.png", ab_satz=1)),
                    erklaer=ERKLAER).split("<body>")[1]
    assert 'class="ut-block lage-figur"' in koerper


@pytest.mark.parametrize("erklaer", [None, ERKLAER], ids=["ohne_rahmen", "rahmen_ohne_mundbilder"])
def test_block_auf_dem_figur_schritt_ohne_figur_steht_in_der_mitte(tmp_path, monkeypatch, erklaer):
    """Schlusswelle D2: ohne Figur ist der Figur-Schritt leer bis auf den Grund; sein Block steht dann in der Mitte
    (mit deren Groesse), nicht an der Stelle unter einer Figur, die es nicht gibt."""
    monkeypatch.setattr(vsl, "FIGUREN_ORDNER", tmp_path / "keine_figuren")
    assert not vsl.figur_dateien(ERKLAER["figur"])
    koerper = _html(B({"vorlage": "avatar", "ab_satz": 0, "schlagwort": "HALLO"}, bs("a/2.png", ab_satz=1)),
                    erklaer=erklaer).split("<body>")[1]
    assert "lage-figur" not in koerper
    plan = vsl.zeitplan(B({"vorlage": "avatar", "ab_satz": 0}, bs("a/2.png", ab_satz=1)), S, 4.0, takt=True)
    erster = vu.bloecke(S, plan, mit_figur=False)[0]
    assert erster.lage == "mitte" and erster.groesse_px == vu._groesse(erster.zeilen, False)
    assert f'class="ut-block" style="font-size:{erster.groesse_px}px' in koerper        # Mitte: ohne Lage-Klasse
    assert vu.bloecke(S, plan)[0].lage == "figur"                          # Vorgabe: mit Figur wie bisher


def test_takt_css_setzt_die_figur_an_die_konstanten():
    css = (vsl._ORDNER / "takt.css").read_text(encoding="utf-8")
    m = re.search(r"(?m)^\.hoch \.t-avatar \.avatar \{([^}]*)\}", css)
    assert m
    regel = m.group(1)
    oben, rechts, unten, links = (int(x.removesuffix("px")) for x in
                                  re.search(r"padding:\s*([^;]+);", regel).group(1).split())
    assert oben == vsl.AVATAR_TAKT_OBEN and "justify-content: flex-start" in regel
    assert links + (1080 - links - rechts) / 2 == vu.MITTE_X == (70 + 940) / 2      # Mitte der sicheren Zone


def test_ohne_takt_bleibt_der_figur_schritt_wie_bisher(figur_ordner):
    bild = B({"vorlage": "avatar", "ab_satz": 0, "schlagwort": "HALLO", "unterzeile": "Zeile darunter"},
             bs("a/2.png", ab_satz=1))
    plan = vsl.zeitplan(bild, S, 4.0)
    h = vsl.komposition({"format": "hoch"}, plan, MARKE, "ton.wav", 4.0, erklaer=ERKLAER)
    groesse, _ = vsl._avatar_hoch("HALLO", "Zeile darunter")
    assert "avatartext" in h and "Zeile darunter" in h and f"--figur:{groesse}px" in h and "ut-block" not in h
    assert h == vsl.komposition({"format": "hoch"}, plan, MARKE, "ton.wav", 4.0, erklaer=ERKLAER, saetze=None)
