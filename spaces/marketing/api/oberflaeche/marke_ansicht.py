"""Markenseite (08.12.2026): oben das Markenblatt, darunter vier Gruppen statt 16 gleicher Kaesten.

Das Markenblatt zeigt auf einen Blick, wie die Marke aussieht: Logo, die vier Farben gross, die Schriften mit
ihrem lesbaren Namen, Sprechstimme und Webseite. Darunter die Gruppen Auftritt, Stimme, Inhalt und Recht und
Kontakt, je mit "x von y": gefuellte Textpunkte offen, was das Markenblatt schon zeigt nur in einer Zeile genannt,
alle leeren Punkte einer Gruppe in genau einer Zeile mit Aufforderung, die Rechtsangaben eingeklappt (ihre
Ueberschrift spricht nur vom Pflichtteil). Abschnittsnamen sind Inhalt und bleiben in ihrer Sprache. Jede Gruppe
hat leise "Von Hand ändern" (?aendern=<gruppe>); ihr kleines Formular kommt aus marke.gruppe_formular_html.

Modell (GRUPPEN, stand, vollstaendig) und Darstellung (markenblatt_html, gruppen_html). marke.py ruft beides
ueber profil_html; profil_quelle und formular_werte bleiben dort (Import im Rumpf gegen Kreisimporte)."""
from __future__ import annotations

from typing import Callable

from spaces.marketing.api.oberflaeche.huelle import PFAD, Kontext, e, farbfeld
from spaces.marketing.claw.markenprofil import ABSCHNITT_REIHENFOLGE
from spaces.marketing.claw.schriften import REGISTER as SCHRIFTEN

# (Schluessel, Wert-Felder des Formulars, Abschnitte der Marke.md): jeder Abschnitt und jedes Feld genau einmal
GRUPPEN: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("auftritt", ("akzent", "zweitfarbe", "grund", "text", "schrift_anzeige", "schrift_text", "webseite"),
     ("Bildstil",)),
    ("stimme", ("stimme",), ("Ton", "Wörter", "Do & Don'ts", "Stimme")),
    ("inhalt", (), ("Kurz gesagt", "Wer wir sind", "Menschen", "Zielgruppe", "Angebote", "Abgrenzung",
                    "Fakten und Zahlen", "Kanäle")),
    ("recht", (), ("Kontakt und Impressum",)),
)
# Punkte, deren Inhalt das Markenblatt oben zeigt: die Gruppe nennt sie nur in einer Zeile, statt sie zu wiederholen
IM_BLATT_ARTEN = frozenset({"logo", "farben", "schriften", "wert"})
FARBEN = ("akzent", "zweitfarbe", "grund", "text")
SCHRIFT_ARTEN = (("schrift_anzeige", "s_anzeige"), ("schrift_text", "s_text"))
FARBE_KANTE = 56

TEXTE = {
    "de": {
        "blatt": "Markenblatt",
        "kein_profil": "Noch kein Branding für diese Firma.",
        "logo": "Logo",
        "logo_dunkel": "Logo für dunkle Flächen",
        "f_akzent": "Akzent", "f_zweitfarbe": "Fläche", "f_grund": "Grund", "f_text": "Text",
        "s_anzeige": "Überschriften: {name}",
        "s_text": "Fließtext: {name}",
        "sprechstimme": "Sprechstimme: {name}",
        "webseite": "Webseite: {adresse}",
        "stand": "Stand: {stand}",
        "spiegel_nie": "Spiegel noch nie gesetzt: {grund}",
        "spiegel_alt": "Spiegel veraltet seit {datum}: {grund}",
        "g_auftritt": "Auftritt", "g_stimme": "Stimme", "g_inhalt": "Inhalt", "g_recht": "Recht und Kontakt",
        "x_von_y": "{fertig} von {gesamt}",
        "p_logo": "Logo", "p_farben": "Farben", "p_schriften": "Schriften", "p_webseite": "Webseite",
        "p_stimme": "Sprechstimme", "p_impressum": "Impressum", "p_abmelde_hinweis": "Abmeldehinweis",
        "p_vermittlerangaben": "Vermittlerangaben",
        "im_blatt": "Im Markenblatt: {was}",
        "offen": "Noch offen: {was} → {ruf}",
        "ruf_auftritt": "Erzähl dem Assistenten im Chat, wie deine Marke aussieht.",
        "ruf_stimme": "Erzähl dem Assistenten im Chat, wie deine Marke spricht.",
        "ruf_inhalt": "Erzähl dem Assistenten im Chat, wer ihr seid und was ihr anbietet.",
        "ruf_recht": "Gib die Angaben dem Assistenten im Chat.",
        "recht_voll": "Rechtsangaben ansehen (vollständig)",
        "recht_fehlt": "Rechtsangaben ansehen (es fehlt: {was})",
        "recht_offen": "Rechtsangaben ansehen (noch nicht fertig)",
        "von_hand": "Von Hand ändern",
    },
    "en": {
        "blatt": "Brand sheet",
        "kein_profil": "No branding for this company yet.",
        "logo": "Logo",
        "logo_dunkel": "Logo for dark backgrounds",
        "f_akzent": "Accent", "f_zweitfarbe": "Surface", "f_grund": "Background", "f_text": "Text",
        "s_anzeige": "Headings: {name}",
        "s_text": "Body text: {name}",
        "sprechstimme": "Speaking voice: {name}",
        "webseite": "Website: {adresse}",
        "stand": "As of: {stand}",
        "spiegel_nie": "Mirror never set: {grund}",
        "spiegel_alt": "Mirror out of date since {datum}: {grund}",
        "g_auftritt": "Look", "g_stimme": "Voice", "g_inhalt": "Content", "g_recht": "Legal and contact",
        "x_von_y": "{fertig} of {gesamt}",
        "p_logo": "Logo", "p_farben": "Colours", "p_schriften": "Fonts", "p_webseite": "Website",
        "p_stimme": "Speaking voice", "p_impressum": "Imprint", "p_abmelde_hinweis": "Unsubscribe notice",
        "p_vermittlerangaben": "Intermediary details",
        "im_blatt": "On the brand sheet: {was}",
        "offen": "Still missing: {was} → {ruf}",
        "ruf_auftritt": "Tell the assistant in the chat what your brand looks like.",
        "ruf_stimme": "Tell the assistant in the chat how your brand speaks.",
        "ruf_inhalt": "Tell the assistant in the chat who you are and what you offer.",
        "ruf_recht": "Give the details to the assistant in the chat.",
        "recht_voll": "Show legal details (complete)",
        "recht_fehlt": "Show legal details (missing: {was})",
        "recht_offen": "Show legal details (not done yet)",
        "von_hand": "Change by hand",
    },
}


def _dict(wert) -> dict:
    return wert if isinstance(wert, dict) else {}


def _text(quelle, name: str) -> str:
    """Getrimmter Text oder "", fremde Typen zaehlen als leer."""
    wert = quelle.get(name) if isinstance(quelle, dict) else None
    return wert.strip() if isinstance(wert, str) else ""


def _absatz(text: str) -> str:
    return e(text).replace("\n", "<br>")


# --- Modell -------------------------------------------------------------------------------------

def stand(werte: dict, abschnitte: dict, pflichtteil: dict, hat_logo: bool) -> list[dict]:
    """Je Gruppe ihre Punkte (gefuellt oder nicht, im Markenblatt gezeigt oder nicht) und "fertig von gesamt".
    Farben und Schriften zaehlen nur, wenn das Markenblatt sie auch zeigen kann. Rein, wirft nie."""
    def punkt(schluessel: str, art: str, gefuellt) -> dict:
        return {"schluessel": schluessel, "art": art, "gefuellt": bool(gefuellt), "im_blatt": art in IM_BLATT_ARTEN}

    schriften = [_schrift(_text(werte, feld)) for feld, _ in SCHRIFT_ARTEN]
    aus = []
    for schluessel, _felder, namen in GRUPPEN:
        teile = [punkt(n, "abschnitt", _text(abschnitte, n)) for n in namen]
        if schluessel == "auftritt":
            punkte = [punkt("logo", "logo", hat_logo is True),
                      punkt("farben", "farben", farbfeld(_text(werte, "akzent"))),
                      punkt("schriften", "schriften", any(schriften)),
                      *teile, punkt("webseite", "wert", _text(werte, "webseite"))]
        elif schluessel == "stimme":
            punkte = [*teile, punkt("stimme", "wert", _text(werte, "stimme"))]
        elif schluessel == "recht":
            punkte = [punkt("impressum", "pflicht", _text(pflichtteil, "impressum")),
                      punkt("abmelde_hinweis", "pflicht", _text(pflichtteil, "abmelde_hinweis")), *teile]
            if _text(pflichtteil, "vermittlerangaben"):        # nicht jede Marke braucht sie
                punkte.append(punkt("vermittlerangaben", "pflicht", True))
        else:
            punkte = teile
        aus.append({"gruppe": schluessel, "punkte": punkte, "fertig": sum(p["gefuellt"] for p in punkte),
                    "gesamt": len(punkte)})
    return aus


def vollstaendig(gruppen: list[dict]) -> tuple[int, int]:
    """(fertig, gesamt) ueber alle Gruppen."""
    def zahl(g, name: str) -> int:
        wert = g.get(name) if isinstance(g, dict) else 0
        return wert if isinstance(wert, int) else 0
    liste = gruppen if isinstance(gruppen, list) else []
    return sum(zahl(g, "fertig") for g in liste), sum(zahl(g, "gesamt") for g in liste)


def _gruppen_stand(d: dict, hat_logo: bool | None = None) -> list[dict]:
    """Stand der Gruppen einer Marke im Zustand von daten.marke (profil oder aktuell, pflichtteil, spiegel.gestalt).
    Das Logo entscheidet api.marke.spiegel_hat_logo; hat_logo gibt dieses Ergebnis vor, wo die Bilddaten fehlen
    (Liste aller Marken: die API hat dort dieselbe Regel schon angewandt)."""
    from spaces.marketing.api import marke as api_marke      # im Rumpf wie daten.py
    d = _dict(d)
    werte, abschnitte, pflicht = _werte(d)
    logo = (api_marke.spiegel_hat_logo(_dict(_dict(d.get("spiegel")).get("gestalt"))) if hat_logo is None
            else hat_logo is True)
    return stand(werte, abschnitte, pflicht, logo)


def zaehlung(d: dict, hat_logo: bool | None = None) -> tuple[int, int]:
    """(fertig, gesamt) einer Marke: dieselbe Zahl wie die Summe der Gruppen auf ihrer Seite (09.12., fuer die
    Liste aller Marken). Eingabe wie _gruppen_stand."""
    return vollstaendig(_gruppen_stand(d, hat_logo))


# --- Daten aus der Antwort von daten.marke ------------------------------------------------------

def _logos(d: dict) -> list[tuple[str, str]]:
    """(Schluessel, data-URL) der Logos, die die Pruefung der API bestehen (api.marke.logo_gueltig, seit 09.12.
    dieselbe Regel wie der Stand und die Liste aller Marken)."""
    from spaces.marketing.api import marke as api_marke      # im Rumpf wie daten.py
    g = _dict(_dict(d.get("spiegel")).get("gestalt"))
    return [(s, g[s]) for s in api_marke.SPIEGEL_LOGOS if api_marke.logo_gueltig(g.get(s))]


def _schrift(name: str) -> str:
    """Lesbarer Familienname ("Playfair Display") einer bekannten Kennung, sonst ""."""
    if not isinstance(name, str) or name not in SCHRIFTEN:
        return ""
    return str(_dict(SCHRIFTEN[name]).get("familie") or "")


def _werte(d: dict) -> tuple[dict, dict, dict]:
    """(Werte mit Ersatz aus dem Spiegel, Abschnitte wie im Profil, Pflichtteil)."""
    from spaces.marketing.api.oberflaeche import marke
    werte, _ = marke.formular_werte(d)
    _, abschnitte = marke.profil_quelle(d)
    return werte, abschnitte, _dict(d.get("pflichtteil"))


# --- Markenblatt --------------------------------------------------------------------------------

def _farbe_gross(k: Kontext, name: str, wert: str) -> str:
    if not farbfeld(wert):                                  # dieselbe Pruefung wie das kleine Farbfeld
        return ""
    n = FARBE_KANTE
    return (f'<figure class="farbe-blatt"><svg class="farbe-gross" width="{n}" height="{n}" viewBox="0 0 {n} {n}" '
            f'aria-hidden="true"><rect width="{n}" height="{n}" rx="10" fill="{wert}" stroke="#8888"/></svg>'
            f'<figcaption>{e(k.t(TEXTE, "f_" + name))} <span class="meta">{e(wert)}</span></figcaption></figure>')


def markenblatt_html(k: Kontext, d: dict) -> str:
    d = _dict(d)
    sp = _dict(d.get("spiegel"))
    g = _dict(sp.get("gestalt"))
    stand_text = str(sp.get("stand") or "")
    werte, _, _ = _werte(d)
    inhalt = []
    klasse = {"logo": "", "logo_dunkel": ' class="dunkel"'}
    logos = "".join(f'<div{klasse[s]}><img src="{e(bild)}" alt="{e(k.t(TEXTE, s))}"></div>' for s, bild in _logos(d))
    if logos:
        inhalt.append(f'<div class="logos">{logos}</div>')
    farben = "".join(_farbe_gross(k, n, werte.get(n, "")) for n in FARBEN)
    if farben:
        inhalt.append(f'<div class="farben-blatt">{farben}</div>')
    zeilen = [k.t(TEXTE, art, name=_schrift(werte.get(feld, ""))) for feld, art in SCHRIFT_ARTEN
              if _schrift(werte.get(feld, ""))]
    if werte.get("stimme"):
        zeilen.append(k.t(TEXTE, "sprechstimme", name=werte["stimme"]))
    if werte.get("webseite"):
        zeilen.append(k.t(TEXTE, "webseite", adresse=werte["webseite"]))
    if zeilen:
        inhalt.append('<ul class="blatt-angaben">' + "".join(f"<li>{e(z)}</li>" for z in zeilen) + "</ul>")
    teile = [f'<h2>{e(k.t(TEXTE, "blatt"))}</h2>']
    if not inhalt and not g and not stand_text:
        teile.append(f'<p><b>{e(k.t(TEXTE, "kein_profil"))}</b></p>')
    teile += inhalt
    if stand_text:
        teile.append(f'<p class="meta">{e(k.t(TEXTE, "stand", stand=stand_text))}</p>')
    if sp.get("fehler"):
        grund = str(sp["fehler"])
        satz = (k.t(TEXTE, "spiegel_alt", datum=k.datum(sp.get("gespiegelt_am")), grund=grund)
                if sp.get("gespiegelt_am") else k.t(TEXTE, "spiegel_nie", grund=grund))
        teile.append(f'<p class="fehler">{e(satz)}</p>')
    roh = d.get("profil_hinweise")
    hinweise = [str(h) for h in roh if str(h).strip()] if isinstance(roh, list) else []
    if hinweise:
        teile.append('<ul class="fehler">' + "".join(f"<li>{e(h)}</li>" for h in hinweise) + "</ul>")
    return '<section class="markenblatt">' + "".join(teile) + "</section>"


# --- Gruppen ------------------------------------------------------------------------------------

def _punkt_name(k: Kontext, p: dict) -> str:
    return p["schluessel"] if p["art"] == "abschnitt" else k.t(TEXTE, "p_" + p["schluessel"])


def _punkt_text(p: dict, abschnitte: dict, pflicht: dict) -> str:
    """Text eines gefuellten Punkts, der nicht im Markenblatt steht (schon maskiert)."""
    return _absatz(_text(pflicht if p["art"] == "pflicht" else abschnitte, p["schluessel"]))


def _weitere_abschnitte(d: dict, abschnitte: dict) -> list[str]:
    """Abschnitte ausserhalb der 14 bekannten (etwa von Hand in die Marke.md geschrieben): sie zaehlen nicht mit,
    bleiben aber sichtbar, wenn sie Text haben. Reihenfolge wie in der Marke.md."""
    roh = d.get("abschnitt_namen")
    namen = [n for n in roh if isinstance(n, str) and n.strip()] if isinstance(roh, list) else []
    namen += [n for n in abschnitte if isinstance(n, str) and n not in namen]
    return [n for n in namen if n not in ABSCHNITT_REIHENFOLGE and _text(abschnitte, n)]


def _recht_kopf(k: Kontext, d: dict, g: dict) -> str:
    """Ueberschrift der eingeklappten Rechtsangaben. Sie spricht nur vom Pflichtteil; der Profil-Abschnitt zaehlt im
    Stand und in "Noch offen". In einer Einrichtung (einrichtung_stand mit Schritt 2) gilt deren strengere Regel
    (claw/einrichtung: Abmeldehinweis mit {abmeldelink}, Vermittlerangaben nach der Frage), damit Schrittliste und
    Gruppe nie widersprechen; die Namen in denselben Worten wie die Schrittliste. Ausserhalb die Regel der Gruppe."""
    from spaces.marketing.api.oberflaeche import marke       # im Rumpf gegen Kreisimporte
    schritt = next((x for x in marke.einrichtung_schritte(d.get("einrichtung_stand")) if x["nr"] == 2), None)
    if schritt is None:
        fehlt = ", ".join(_punkt_name(k, p) for p in g["punkte"] if p["art"] == "pflicht" and not p["gefuellt"])
    elif schritt.get("erledigt") is True:
        fehlt = ""
    else:
        roh = schritt.get("offen")
        fehlt = ", ".join(marke.offen_wort(k, x) for x in roh if isinstance(x, str) and x) if isinstance(roh, list) \
            else ""
        if not fehlt:                                       # offen ohne Namen: nie "vollständig"
            return k.t(TEXTE, "recht_offen")
    return k.t(TEXTE, "recht_fehlt", was=fehlt) if fehlt else k.t(TEXTE, "recht_voll")


def gruppen_html(k: Kontext, d: dict, aendern: str | None = None,
                 formular: Callable[[str], str] | None = None) -> str:
    """Die vier Gruppen. Mit `formular` (nur ausserhalb einer Einrichtung) zeigt die Gruppe, die `aendern` nennt,
    ihr Formular statt der Anzeige und jede andere den leisen Verweis "Von Hand ändern"; ohne `formular` zeigt
    jede Gruppe nur an. Der Pflichtteil der Rechtsangaben hat nie ein Formular (nur ihr Profil-Abschnitt)."""
    d = _dict(d)
    werte, abschnitte, pflicht = _werte(d)
    teile = []
    for g in _gruppen_stand(d):                         # dieselbe Zaehlung wie zaehlung() fuer die Liste
        s = g["gruppe"]
        im_blatt = ", ".join(_punkt_name(k, p) for p in g["punkte"] if p["gefuellt"] and p["im_blatt"])
        vorhanden = f'<p class="vorhanden">{e(k.t(TEXTE, "im_blatt", was=im_blatt))}</p>' if im_blatt else ""
        eintraege = [f'<dt>{e(_punkt_name(k, p))}</dt><dd>{_punkt_text(p, abschnitte, pflicht)}</dd>'
                     for p in g["punkte"] if p["gefuellt"] and not p["im_blatt"]]
        if s == "inhalt":
            eintraege += [f'<dt>{e(n)}</dt><dd>{_absatz(_text(abschnitte, n))}</dd>'
                          for n in _weitere_abschnitte(d, abschnitte)]
        liste = f'<dl class="punkte">{"".join(eintraege)}</dl>' if eintraege else ""
        if s == "recht" and liste:
            liste = f'<details class="aufklapp recht"><summary>{e(_recht_kopf(k, d, g))}</summary>{liste}</details>'
        leer = ", ".join(_punkt_name(k, p) for p in g["punkte"] if not p["gefuellt"])
        offen = (f'<p class="offen">{e(k.t(TEXTE, "offen", was=leer, ruf=k.t(TEXTE, "ruf_" + s)))}</p>'
                 if leer else "")
        if formular is not None and aendern == s:
            rumpf = formular(s)
        else:
            ziel = f"{PFAD}/marke?aendern={s}#gruppe-{s}"
            verweis = (f'<p class="von-hand"><a class="knopf leise" href="{e(ziel)}">{e(k.t(TEXTE, "von_hand"))}</a></p>'
                       if formular is not None else "")
            rumpf = f"{vorhanden}{liste}{offen}{verweis}"
        zahl = k.t(TEXTE, "x_von_y", fertig=g["fertig"], gesamt=g["gesamt"])
        teile.append(f'<section class="gruppe" id="gruppe-{s}"><h2>{e(k.t(TEXTE, "g_" + s))} '
                     f'<span class="stand">{e(zahl)}</span></h2>{rumpf}</section>')
    return "".join(teile)
