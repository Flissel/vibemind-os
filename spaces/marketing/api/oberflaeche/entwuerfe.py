"""Entwuerfe und Block-Editor (Stufe B, Tag 2, 25.11.2026): Newsletter-Entwuerfe der Firma auflisten,
die Texte der Bloecke in einem Formular ohne Skript aendern, als neue Fassung speichern und in die
Freigaben von Sales einreichen (oder zurueckziehen).

- Einreichen setzt nur den Status 'eingereicht' (freigabe.einreichen). Versendet wird hier nichts;
  freigeben und senden bleiben in Sales.
- Block-Format: Ueberschrift, Text, Knopf (Text und https-Ziel), Bild (Datei und Alternativtext). Aufbau und
  Farben bleiben, wie sie sind. Gestaltete Flaechen tauschen die Bilder ihrer Bildebenen; beim Speichern rechnet
  die Flaeche neu (gestaltung.pult_gestaltung, wie der Editor in Sales). Tag 6.
- Tag 6 dazu: Assistent zum Entwurf (assistent.py), Feld-Newsletter in Bloecke uebernehmen, neue Collage.
- Collagen (Tag 5): Texte, Knoepfe (Text und Ziel), Bildebenen und Hintergrundbild. Lage, Groesse und Farben
  bleiben; jede Fassung laeuft vor dem Speichern durch seite.pruefen (die Pult-Funktion prueft noch einmal).
- Bilder waehlt man nur aus den Bildern der Firma (daten.bilder: eigene und gemeinsame, nie fremde). Ein
  Bild, das schon im Entwurf steht, bleibt waehlbar, auch wenn es nicht in der Liste ist.
- Feld-Newsletter zeigen die Vorschau und lassen sich in Bloecke uebernehmen (pult.in_bloecke).
- Gespeichert wird immer auf der Fassung, die das Formular gezeigt hat (basis_fassung); hat inzwischen
  jemand anders gespeichert, lehnt die Datenbank ab und die Seite sagt das.
- Jeder Schritt prueft die Firma (Cookie wie ueberall) gegen den Inhalt."""
from __future__ import annotations

import copy
import re
import uuid

from fastapi import Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import assistent, daten, huelle, medien, newsletter
from spaces.marketing.api.oberflaeche.huelle import PFAD, Kontext, e
from spaces.marketing.api.oberflaeche.vorlagen import _format_wahl, _fmt, _rahmen, vorschau_adresse
from spaces.marketing.claw import bildplaetze
from spaces.marketing.claw import seite as seite_modell

SEITE = f"{PFAD}/entwuerfe"
VON = "Betreiber (Marketing-Reiter)"
FORM_GRENZE = 512 * 1024       # eine Collage darf bis 256 KB haben; als Formular (urlencodiert) mehr
GRENZEN = {"betreff": 200, "vorschautext": 300, "Heading": 300, "Text": 10000, "Button": 100,
           "url": 2000, "alt": 300, "ebene_text": seite_modell.MAX_TEXT, "ebene_knopf": 60}
ARTEN = ("Heading", "Text", "Button", "Image")
_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_EBENE_ID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
EBENEN_ARTEN = ("text", "knopf", "bild")
ROLLEN = ("ANZEIGE", "TEXT", "HAND")
ZEIGEN = ("entwurf", "zurueckgegeben", "eingereicht")

TEXTE = {
    "de": {
        "titel": "Entwürfe",
        "hinweis": "Hier bearbeitest du Newsletter-Entwürfe und reichst sie ein. Freigeben und versenden geht "
                   "weiter nur in Sales.",
        "leer": "Keine Entwürfe. Einen neuen legst du unter „Vorlagen“ an.",
        "gruppe_entwurf": "In Arbeit",
        "gruppe_zurueckgegeben": "Zurückgegeben",
        "gruppe_eingereicht": "Zur Freigabe in Sales",
        "fassung": "Fassung {n}",
        "rueckmeldungen": "Offene Rückmeldungen: {n}",
        "format_seite": "Collage",
        "format_felder": "Felder",
        "editor_titel": "Entwurf bearbeiten",
        "status_entwurf": "in Arbeit",
        "status_eingereicht": "liegt zur Freigabe in Sales",
        "status_anders": "Status: {status}",
        "betreff": "Betreff",
        "vorschautext": "Vorschautext (erste Zeile im Postfach)",
        "art_Heading": "Überschrift",
        "art_Text": "Text",
        "art_Button": "Knopf",
        "art_Image": "Bild",
        "knopf_ziel": "Ziel (https://…)",
        "bild_alt": "Alternativtext",
        "bild_datei": "Datei: {name}",
        "speichern": "Als neue Fassung speichern",
        "einreichen": "In Sales zur Freigabe einreichen",
        "einreichen_hinweis": "Eingereicht wird die zuletzt gespeicherte Fassung. Erst speichern, dann einreichen.",
        "zurueckziehen": "Einreichung zurückziehen",
        "gespeichert": "Gespeichert als Fassung {n}.",
        "unveraendert": "Nichts geändert, keine neue Fassung.",
        "eingereicht": "Eingereicht. Der Entwurf liegt jetzt in den Freigaben von Sales.",
        "zurueckgezogen": "Zurückgezogen. Der Entwurf ist wieder in Arbeit.",
        "nur_vorschau": "Diesen Entwurf (Feld-Newsletter) kannst du hier noch nicht bearbeiten, nur ansehen.",
        "bild_wahl": "Bild",
        "bild_keins": "– noch kein Bild –",
        "flaeche_hinweis": "Gestaltete Fläche. Tauschst du ein Bild darin, wird die Fläche beim Speichern neu "
                           "gerechnet.",
        "flaeche_bild": "Bild {n} der Fläche",
        "flaeche_ohne_bild": "Diese Fläche hat keine Bilder, nur Text und Formen.",
        "umwandeln": "In Blöcke übernehmen",
        "im_editor": "Im Editor öffnen",
        "im_editor_hinweis": "mit Live-Vorschau, Gestaltung, Vorlagen, Export und Assistent",
        "umwandeln_hinweis": "Ein Feld-Newsletter lässt sich hier bearbeiten, sobald er in Blöcke übernommen ist. "
                             "Das legt eine neue Fassung an.",
        "umgewandelt": "In Blöcke übernommen.",
        "neu_collage": "Neue Collage",
        "neu_titel": "Titel",
        "neu_betreff": "Betreff (kann leer bleiben)",
        "neu_anlegen": "Collage anlegen",
        "angelegt": "Collage angelegt. Du kannst sie jetzt bearbeiten.",
        "gefragt": "Bitte gesendet. Lade die Seite neu, um den Stand zu sehen.",
        "gestoppt": "Gestoppt.",
        "f_titel": "Der Titel fehlt oder ist länger als 200 Zeichen.",
        "bilder_fehlen": "Die Bilderliste ist gerade nicht lesbar. Die Bilder bleiben, wie sie sind.",
        "galerie": "Bilder dieser Firma ({n})",
        "galerie_leer": "Für diese Firma liegen noch keine Bilder bereit.",
        "collage_hinweis": "Collage: Texte, Knöpfe und Bilder änderst du hier. Lage, Größe und Farben bleiben.",
        "ebene_text": "Text: {rolle}",
        "ebene_knopf": "Knopf",
        "ebene_bild": "Bild",
        "rolle_ANZEIGE": "Überschrift",
        "rolle_TEXT": "Fließtext",
        "rolle_HAND": "Handschrift",
        "rolle_anders": "Text",
        "hintergrund_bild": "Hintergrundbild",
        "hg_keins": "– kein Hintergrundbild –",
        "f_bild": "Dieses Bild gibt es für diese Firma nicht.",
        "f_seite": "Die Collage passt so nicht: {grund}",
        "keine_bloecke": "Dieser Entwurf hat keine bearbeitbaren Blöcke.",
        "rm_titel": "Rückmeldungen aus Sales",
        "rm_von": "{von}, {datum}",
        "zur_liste": "Zur Liste",
        "f_fremd": "Dieser Entwurf gehört zu einer anderen Firma.",
        "f_kein_entwurf": "Diesen Entwurf gibt es nicht.",
        "f_status": "Das geht nur bei einem Entwurf in Arbeit.",
        "f_status_eingereicht": "Zurückziehen geht nur, solange der Entwurf zur Freigabe liegt.",
        "f_format": "Nur Entwürfe im Block-Format lassen sich hier bearbeiten.",
        "f_veraltet": "Inzwischen gibt es eine neuere Fassung. Bitte die Seite neu laden und die Änderung "
                      "noch einmal machen.",
        "f_zu_lang": "Ein Feld ist zu lang ({feld}, höchstens {max} Zeichen).",
        "f_url": "Das Ziel eines Knopfs muss mit https:// beginnen.",
        "f_basis": "Fehlende Fassung im Formular. Bitte die Seite neu laden.",
    },
    "en": {
        "titel": "Drafts",
        "hinweis": "Edit newsletter drafts and submit them here. Approving and sending still happen only in "
                   "Sales.",
        "leer": "No drafts. Create a new one under “Templates”.",
        "gruppe_entwurf": "In progress",
        "gruppe_zurueckgegeben": "Returned",
        "gruppe_eingereicht": "Awaiting approval in Sales",
        "fassung": "Version {n}",
        "rueckmeldungen": "Open feedback: {n}",
        "format_seite": "Collage",
        "format_felder": "Fields",
        "editor_titel": "Edit draft",
        "status_entwurf": "in progress",
        "status_eingereicht": "awaiting approval in Sales",
        "status_anders": "Status: {status}",
        "betreff": "Subject",
        "vorschautext": "Preview text (first line in the inbox)",
        "art_Heading": "Heading",
        "art_Text": "Text",
        "art_Button": "Button",
        "art_Image": "Image",
        "knopf_ziel": "Target (https://…)",
        "bild_alt": "Alt text",
        "bild_datei": "File: {name}",
        "speichern": "Save as new version",
        "einreichen": "Submit for approval in Sales",
        "einreichen_hinweis": "The last saved version is submitted. Save first, then submit.",
        "zurueckziehen": "Withdraw submission",
        "gespeichert": "Saved as version {n}.",
        "unveraendert": "Nothing changed, no new version.",
        "eingereicht": "Submitted. The draft is now in the Sales approvals.",
        "zurueckgezogen": "Withdrawn. The draft is in progress again.",
        "nur_vorschau": "This draft (field newsletter) cannot be edited here yet, only viewed.",
        "bild_wahl": "Image",
        "bild_keins": "– no image yet –",
        "flaeche_hinweis": "Designed area. If you swap an image in it, the area is recomputed when saving.",
        "flaeche_bild": "Image {n} of the area",
        "flaeche_ohne_bild": "This area has no images, only text and shapes.",
        "umwandeln": "Convert to blocks",
        "im_editor": "Open in editor",
        "im_editor_hinweis": "with live preview, design, templates, export and assistant",
        "umwandeln_hinweis": "A field newsletter can be edited here once it is converted to blocks. This creates a "
                             "new version.",
        "umgewandelt": "Converted to blocks.",
        "neu_collage": "New collage",
        "neu_titel": "Title",
        "neu_betreff": "Subject (may stay empty)",
        "neu_anlegen": "Create collage",
        "angelegt": "Collage created. You can edit it now.",
        "gefragt": "Request sent. Reload the page to see the progress.",
        "gestoppt": "Stopped.",
        "f_titel": "The title is missing or longer than 200 characters.",
        "bilder_fehlen": "The image list cannot be read right now. Images stay as they are.",
        "galerie": "Images of this company ({n})",
        "galerie_leer": "No images are ready for this company yet.",
        "collage_hinweis": "Collage: edit texts, buttons and images here. Position, size and colours stay.",
        "ebene_text": "Text: {rolle}",
        "ebene_knopf": "Button",
        "ebene_bild": "Image",
        "rolle_ANZEIGE": "Heading",
        "rolle_TEXT": "Body text",
        "rolle_HAND": "Handwriting",
        "rolle_anders": "Text",
        "hintergrund_bild": "Background image",
        "hg_keins": "– no background image –",
        "f_bild": "This image does not exist for this company.",
        "f_seite": "The collage does not fit like this: {grund}",
        "keine_bloecke": "This draft has no editable blocks.",
        "rm_titel": "Feedback from Sales",
        "rm_von": "{von}, {datum}",
        "zur_liste": "Back to list",
        "f_fremd": "This draft belongs to another company.",
        "f_kein_entwurf": "This draft does not exist.",
        "f_status": "This only works for a draft in progress.",
        "f_status_eingereicht": "Withdrawing only works while the draft awaits approval.",
        "f_format": "Only drafts in block format can be edited here.",
        "f_veraltet": "There is a newer version by now. Please reload the page and make the change again.",
        "f_zu_lang": "A field is too long ({feld}, at most {max} characters).",
        "f_url": "A button's target must start with https://.",
        "f_basis": "Missing version in the form. Please reload the page.",
    },
}


def tx(s: str, schluessel: str, **werte) -> str:
    return huelle._sprache.text(TEXTE, s, schluessel, **werte)


# --- Bloecke ------------------------------------------------------------------------------------

def bearbeitbare(dok: dict) -> list[tuple[str, dict]]:
    """(id, Block) der bearbeitbaren Bloecke in Lesereihenfolge; Rahmen und Spalten werden aufgeloest."""
    aus: list[tuple[str, dict]] = []
    gesehen: set[str] = set()

    def gehen(ids) -> None:
        for bid in ids if isinstance(ids, list) else []:
            if not isinstance(bid, str) or bid in gesehen or not _ID.fullmatch(bid):
                continue
            gesehen.add(bid)
            b = dok.get(bid)
            if not isinstance(b, dict):
                continue
            props = ((b.get("data") or {}).get("props") or {}) if isinstance(b.get("data"), dict) else {}
            if b.get("type") == "Container":
                gehen(props.get("childrenIds"))
            elif b.get("type") == "ColumnsContainer":
                for spalte in props.get("columns") or []:
                    if isinstance(spalte, dict):
                        gehen(spalte.get("childrenIds"))
            elif b.get("type") in ARTEN:
                aus.append((bid, b))

    wurzel = dok.get("root") if isinstance(dok.get("root"), dict) else {}
    gehen(((wurzel.get("data") or {}) if isinstance(wurzel.get("data"), dict) else {}).get("childrenIds"))
    return aus


def _props(b: dict) -> dict:
    data = b.get("data") if isinstance(b.get("data"), dict) else {}
    p = data.get("props") if isinstance(data.get("props"), dict) else {}
    return p


def _wert(p: dict, feld: str) -> str:
    w = p.get(feld)
    return w if isinstance(w, str) else ""


class Abgelehnt(ValueError):
    """Eingabe passt nicht; die Nachricht ist schon der Satz fuer die Seite."""


def _feld(form: dict, name: str, alt: str, grenze: int, s: str, beschriftung: str, einzeilig: bool) -> str:
    roh = form.get(name)
    if roh is None:
        return alt
    text = str(roh).replace("\r\n", "\n").replace("\r", "\n")
    if einzeilig:
        text = " ".join(text.split("\n")).strip()
    if len(text) > grenze:
        raise Abgelehnt(tx(s, "f_zu_lang", feld=beschriftung, max=grenze))
    return text


def _name_aus(url) -> str:
    """Dateiname aus medien:<name>; leer fuer Platzhalter, leere oder andere Werte."""
    if not isinstance(url, str) or bildplaetze.ist_leer(url) or not url.startswith("medien:"):
        return ""
    return url[len("medien:"):]


def _bildwahl(form: dict, feld: str, aktuell: str, namen: set[str] | None, s: str) -> str | None:
    """Neuer Bildname aus dem Formular, None = unveraendert. "" bleibt "" (nur das Hintergrundbild darf leer)."""
    roh = form.get(feld)
    if roh is None:
        return None
    wahl = str(roh).strip()
    if wahl == aktuell:
        return None
    if wahl == "":
        return ""
    if namen is None:
        raise Abgelehnt(tx(s, "bilder_fehlen"))
    if wahl not in namen or not medien.bild_name_ok(wahl):
        raise Abgelehnt(tx(s, "f_bild"))
    return wahl


def ist_flaeche(p: dict) -> bool:
    return isinstance(p.get("gestaltung"), dict)


def anwenden(dok: dict, form: dict, s: str, namen: set[str] | None = None) -> dict:
    """Neues Dokument mit den Formularwerten; nur bekannte Felder bekannter Bloecke werden gesetzt.
    namen: Bilder der Firma (None = Liste nicht lesbar; dann darf sich kein Bild aendern)."""
    neu = copy.deepcopy(dok)
    for bid, b in bearbeitbare(neu):
        p = _props(b)
        if not p and isinstance(b.get("data"), dict):
            b["data"]["props"] = p
        art = b.get("type")
        name = tx(s, f"art_{art}")
        if art in ("Heading", "Text", "Button"):
            wert = _feld(form, f"t:{bid}", _wert(p, "text"), GRENZEN[art], s, name, art != "Text")
            if wert != _wert(p, "text"):
                p["text"] = wert
        if art == "Button":
            ziel = _feld(form, f"u:{bid}", _wert(p, "url"), GRENZEN["url"], s, name, True)
            if ziel != _wert(p, "url"):
                if not ziel.startswith("https://") or any(c.isspace() or c in "\"<>" for c in ziel):
                    raise Abgelehnt(tx(s, "f_url"))
                p["url"] = ziel
        if art == "Image":
            alt = _feld(form, f"a:{bid}", _wert(p, "alt"), GRENZEN["alt"], s, name, True)
            if alt != _wert(p, "alt"):
                p["alt"] = alt
            if not ist_flaeche(p):
                wahl = _bildwahl(form, f"b:{bid}", _name_aus(p.get("url")), namen, s)
                if wahl:                       # "" = kein Bild gewaehlt: ein Block behaelt, was er hat
                    p["url"] = "medien:" + wahl
    return neu


# --- Collage ------------------------------------------------------------------------------------

def _zahl_oder_0(w) -> float:
    return float(w) if isinstance(w, (int, float)) and not isinstance(w, bool) else 0.0


def ebenen_folge(dok: dict) -> list[dict]:
    """Bearbeitbare Ebenen (Text, Knopf, Bild) in Lesereihenfolge: von oben nach unten, dann von links."""
    eb = [x for x in (dok.get("ebenen") if isinstance(dok.get("ebenen"), list) else [])
          if isinstance(x, dict) and x.get("art") in EBENEN_ARTEN
          and isinstance(x.get("id"), str) and _EBENE_ID.fullmatch(x["id"])]
    return sorted(eb, key=lambda x: (_zahl_oder_0(x.get("y")), _zahl_oder_0(x.get("x"))))


def ist_collage(f: dict | None) -> bool:
    return (isinstance(f, dict) and f.get("format") == "seite" and isinstance(f.get("seite"), dict)
            and isinstance(f["seite"].get("ebenen"), list))


def _ebene_name(s: str, x: dict) -> str:
    if x.get("art") == "text":
        rolle = x.get("rolle")
        return tx(s, "ebene_text", rolle=tx(s, f"rolle_{rolle}" if rolle in ROLLEN else "rolle_anders"))
    return tx(s, "ebene_knopf" if x.get("art") == "knopf" else "ebene_bild")


def seite_anwenden(dok: dict, form: dict, s: str, namen: set[str] | None = None) -> dict:
    """Neue Seite mit den Formularwerten: Text der Text- und Knopfebenen, Ziel der Knoepfe, Quelle der
    Bildebenen, Hintergrundbild. Alles andere (Lage, Groesse, Farben, Schriften) bleibt."""
    neu = copy.deepcopy(dok)
    for x in ebenen_folge(neu):
        eid, art, name = x["id"], x["art"], _ebene_name(s, x)
        if art in ("text", "knopf"):
            alt = x.get("text") if isinstance(x.get("text"), str) else ""
            grenze = GRENZEN["ebene_text" if art == "text" else "ebene_knopf"]
            wert = _feld(form, f"t:{eid}", alt, grenze, s, name, art == "knopf")
            if wert != alt:
                x["text"] = wert
        if art == "knopf":
            alt = x.get("link") if isinstance(x.get("link"), str) else ""
            ziel = _feld(form, f"u:{eid}", alt, GRENZEN["url"], s, name, True)
            if ziel != alt:
                if not ziel.startswith("https://") or any(c.isspace() or c in "\"'<>" for c in ziel):
                    raise Abgelehnt(tx(s, "f_url"))
                x["link"] = ziel
        if art == "bild":
            wahl = _bildwahl(form, f"q:{eid}", _name_aus(x.get("quelle")), namen, s)
            if wahl:
                x["quelle"] = "medien:" + wahl
    hg = neu.get("hintergrund")
    if isinstance(hg, dict):
        wahl = _bildwahl(form, "hg", _name_aus(hg.get("bild")), namen, s)
        if wahl is not None:
            hg["bild"] = ("medien:" + wahl) if wahl else None
    return neu


# --- Liste --------------------------------------------------------------------------------------

def _zahl(roh) -> int:
    return newsletter._zahl(roh)


def karte(k: Kontext, i: dict) -> str:
    n = _zahl(i.get("fassungen"))
    teile = [k.t(TEXTE, "fassung", n=n)] if n >= 1 else []
    teile.append(k.datum(i.get("erstellt_am")))
    fmt = str(i.get("format") or "")
    if fmt in ("seite", "felder"):
        teile.append(k.t(TEXTE, f"format_{fmt}"))
    offen = _zahl(i.get("offene_rueckmeldungen"))
    rueck = f'<p class="meta">{e(k.t(TEXTE, "rueckmeldungen", n=offen))}</p>' if offen else ""
    iid = str(i.get("id") or "")
    return (f'<article class="karte"><p class="titel"><a href="{e(SEITE)}/{e(iid)}">'
            f'{e(str(i.get("titel") or ""))}</a></p><p class="meta">{e(" · ".join(teile))}</p>{rueck}</article>')


def neu_formular(k: Kontext) -> str:
    return (f'<details class="aufklapp"><summary>{e(k.t(TEXTE, "neu_collage"))}</summary>'
            f'<form method="post" action="{SEITE}/neu-collage" class="editor">{_formular_csrf()}'
            f'<label>{e(k.t(TEXTE, "neu_titel"))} <input type="text" name="titel" maxlength="200" required></label>'
            f'<label>{e(k.t(TEXTE, "neu_betreff"))} <input type="text" name="betreff" '
            f'maxlength="{GRENZEN["betreff"]}"></label>'
            f'<p><button type="submit">{e(k.t(TEXTE, "neu_anlegen"))}</button></p></form></details>')


async def bauen(k: Kontext) -> tuple[str, str]:
    k.hinweis = k.t(TEXTE, "hinweis")
    alle = [i for i in await run_in_threadpool(daten.newsletter, k.firma)
            if i.get("art", "newsletter") == "newsletter" and _gueltige_id(i.get("id"))]
    gruppen = {g: [i for i in alle if newsletter.reiter_von(i) == g] for g in ZEIGEN}
    if not any(gruppen.values()):
        return k.t(TEXTE, "titel"), neu_formular(k) + f'<p class="leer">{e(k.t(TEXTE, "leer"))}</p>'
    teile = [neu_formular(k)]
    for g in ZEIGEN:
        if gruppen[g]:
            karten = "".join(karte(k, i) for i in gruppen[g])
            teile.append(f'<h2>{e(k.t(TEXTE, "gruppe_" + g))} ({len(gruppen[g])})</h2>'
                         f'<div class="karten">{karten}</div>')
    return k.t(TEXTE, "titel"), "".join(teile)


def _gueltige_id(roh) -> bool:
    try:
        uuid.UUID(str(roh))
        return True
    except ValueError:
        return False


# --- Editor -------------------------------------------------------------------------------------

def _laden_pruefen(antwort: dict, firma: str | None, s: str) -> tuple[dict, dict | None]:
    kopf = antwort.get("inhalt") if isinstance(antwort.get("inhalt"), dict) else {}
    if not kopf:
        raise daten.DatenFehler("abgelehnt", tx(s, "f_kein_entwurf"))
    if kopf.get("mandant") != firma:
        raise daten.DatenFehler("abgelehnt", tx(s, "f_fremd"))
    fassungen = [f for f in (antwort.get("fassungen") or []) if isinstance(f, dict)]
    return kopf, (fassungen[0] if fassungen else None)


def _iid(request: Request, s: str) -> str:
    try:
        return str(uuid.UUID(str(request.path_params.get("iid", ""))))
    except ValueError:
        raise daten.DatenFehler("abgelehnt", tx(s, "f_kein_entwurf"))


def _formular_csrf() -> str:
    return f'<input type="hidden" name="csrf" value="{e(huelle.csrf_marke())}">'


def _block_feld(k: Kontext, bid: str, b: dict, namen: list[str] | None = None) -> str:
    art = b.get("type")
    p = _props(b)
    name = e(k.t(TEXTE, f"art_{art}"))
    if art == "Heading":
        inhalt = (f'<input type="text" name="t:{e(bid)}" value="{e(_wert(p, "text"))}" '
                  f'maxlength="{GRENZEN["Heading"]}">')
    elif art == "Text":
        inhalt = (f'<textarea name="t:{e(bid)}" rows="6" maxlength="{GRENZEN["Text"]}">'
                  f'{e(_wert(p, "text"))}</textarea>')
    elif art == "Button":
        inhalt = (f'<input type="text" name="t:{e(bid)}" value="{e(_wert(p, "text"))}" '
                  f'maxlength="{GRENZEN["Button"]}">'
                  f'<label>{e(k.t(TEXTE, "knopf_ziel"))} <input type="url" name="u:{e(bid)}" '
                  f'value="{e(_wert(p, "url"))}" maxlength="{GRENZEN["url"]}"></label>')
    else:
        inhalt = ((_flaeche_feld(k, bid, p, namen) if ist_flaeche(p) else _bild_feld(k, f"b:{bid}", _wert(p, "url"), namen))
                  + f'<label>{e(k.t(TEXTE, "bild_alt"))} <input type="text" name="a:{e(bid)}" '
                  f'value="{e(_wert(p, "alt"))}" maxlength="{GRENZEN["alt"]}"></label>')
    return f'<fieldset class="block"><legend>{name}</legend>{inhalt}</fieldset>'


def flaechen_bilder(p: dict) -> list[dict]:
    """Bildebenen einer gestalteten Flaeche (gueltige ID), in ihrer Reihenfolge."""
    g = p.get("gestaltung") if isinstance(p.get("gestaltung"), dict) else {}
    return [x for x in (g.get("ebenen") if isinstance(g.get("ebenen"), list) else [])
            if isinstance(x, dict) and x.get("art") == "bild" and isinstance(x.get("id"), str)
            and _EBENE_ID.fullmatch(x["id"])]


def _flaeche_feld(k: Kontext, bid: str, p: dict, namen: list[str] | None) -> str:
    bilder = flaechen_bilder(p)
    if not bilder:
        return f'<p class="meta">{e(k.t(TEXTE, "flaeche_ohne_bild"))}</p>'
    teile = [f'<p class="meta">{e(k.t(TEXTE, "flaeche_hinweis"))}</p>']
    for nr, x in enumerate(bilder, 1):
        teile.append(f'<p class="meta">{e(k.t(TEXTE, "flaeche_bild", n=nr))}</p>'
                     + _bild_feld(k, f"fb:{bid}:{x['id']}", x.get("quelle"), namen))
    return "".join(teile)


def flaechen_aenderungen(dok: dict, form: dict, s: str, namen: set[str] | None) -> dict[str, dict]:
    """Block-ID -> neue Gestaltung fuer jede Flaeche, in der ein Bild getauscht wurde."""
    aus: dict[str, dict] = {}
    for bid, b in bearbeitbare(dok):
        p = _props(b)
        if b.get("type") != "Image" or not ist_flaeche(p):
            continue
        g = copy.deepcopy(p["gestaltung"])
        geaendert = False
        for x in flaechen_bilder({"gestaltung": g}):
            wahl = _bildwahl(form, f"fb:{bid}:{x['id']}", _name_aus(x.get("quelle")), namen, s)
            if wahl:
                x["quelle"] = "medien:" + wahl
                geaendert = True
        if geaendert:
            aus[bid] = g
    return aus


def _bild_feld(k: Kontext, feld: str, url, namen: list[str] | None, *,
               leer_schluessel: str = "bild_keins", leer_waehlbar: bool = False) -> str:
    """Vorschaubild und Auswahl aus den Bildern der Firma (ohne Liste: nur der Dateiname)."""
    aktuell = _name_aus(url)
    roh = url[len("medien:"):] if isinstance(url, str) and url.startswith("medien:") else ""
    bild = medien.bild_html(str(k.firma), aktuell, aktuell) if aktuell else ""
    if namen is None:
        return f'{bild}<p class="meta">{e(k.t(TEXTE, "bild_datei", name=roh or "?"))}</p>'
    optionen = []
    if not aktuell or leer_waehlbar:
        optionen.append(f'<option value=""{"" if aktuell else " selected"}>{e(k.t(TEXTE, leer_schluessel))}</option>')
    if aktuell and aktuell not in namen:
        optionen.append(f'<option value="{e(aktuell)}" selected>{e(aktuell)}</option>')
    optionen += [f'<option value="{e(n)}"{" selected" if n == aktuell else ""}>{e(n)}</option>' for n in namen]
    return (f'{bild}<label>{e(k.t(TEXTE, "bild_wahl"))} <select name="{e(feld)}">{"".join(optionen)}</select>'
            '</label>')


def _ebene_feld(k: Kontext, x: dict, namen: list[str] | None) -> str:
    eid, art = x["id"], x["art"]
    if art == "text":
        zeilen = 2 if x.get("rolle") == "ANZEIGE" else 5
        inhalt = (f'<textarea name="t:{e(eid)}" rows="{zeilen}" maxlength="{GRENZEN["ebene_text"]}">'
                  f'{e(str(x.get("text") or ""))}</textarea>')
    elif art == "knopf":
        inhalt = (f'<input type="text" name="t:{e(eid)}" value="{e(str(x.get("text") or ""))}" '
                  f'maxlength="{GRENZEN["ebene_knopf"]}">'
                  f'<label>{e(k.t(TEXTE, "knopf_ziel"))} <input type="url" name="u:{e(eid)}" '
                  f'value="{e(str(x.get("link") or ""))}" maxlength="{GRENZEN["url"]}"></label>')
    else:
        inhalt = _bild_feld(k, f"q:{eid}", x.get("quelle"), namen)
    return f'<fieldset class="block"><legend>{e(_ebene_name(k.sprache, x))}</legend>{inhalt}</fieldset>'


def collage_felder(k: Kontext, dok: dict, namen: list[str] | None) -> str:
    hg = dok.get("hintergrund") if isinstance(dok.get("hintergrund"), dict) else {}
    hintergrund = (f'<fieldset class="block"><legend>{e(k.t(TEXTE, "hintergrund_bild"))}</legend>'
                   + _bild_feld(k, "hg", hg.get("bild"), namen, leer_schluessel="hg_keins", leer_waehlbar=True)
                   + "</fieldset>")
    return (f'<p class="meta">{e(k.t(TEXTE, "collage_hinweis"))}</p>' + hintergrund
            + "".join(_ebene_feld(k, x, namen) for x in ebenen_folge(dok)))


def galerie(k: Kontext, namen: list[str] | None) -> str:
    if namen is None:
        return f'<p class="meta">{e(k.t(TEXTE, "bilder_fehlen"))}</p>'
    if not namen:
        return f'<p class="meta">{e(k.t(TEXTE, "galerie_leer"))}</p>'
    bilder = "".join(f'<figure>{medien.bild_html(str(k.firma), n, n)}<figcaption>{e(n)}</figcaption></figure>'
                     for n in namen)
    return (f'<details class="aufklapp"><summary>{e(k.t(TEXTE, "galerie", n=len(namen)))}</summary>'
            f'<div class="galerie">{bilder}</div></details>')


async def _bilder_oder_nichts(firma) -> list[str] | None:
    try:
        return await run_in_threadpool(daten.bilder, str(firma))
    except daten.DatenFehler:
        return None


def _rueckmeldungen(k: Kontext, antwort: dict) -> str:
    offen = [r for r in (antwort.get("rueckmeldungen") or []) if isinstance(r, dict) and not r.get("erledigt")]
    if not offen:
        return ""
    punkte = "".join(f'<li><p>{e(str(r.get("text") or ""))}</p><p class="meta">'
                     f'{e(k.t(TEXTE, "rm_von", von=str(r.get("von") or ""), datum=k.datum(r.get("am"))))}</p></li>'
                     for r in offen)
    return f'<section class="rueckmeldungen"><h2>{e(k.t(TEXTE, "rm_titel"))}</h2><ul>{punkte}</ul></section>'


def _meldung(k: Kontext) -> str:
    q = k.request.query_params
    if q.get("gespeichert", "").isdigit():
        return f'<p class="erfolg">{e(k.t(TEXTE, "gespeichert", n=int(q["gespeichert"])))}</p>'
    for schluessel in ("unveraendert", "eingereicht", "zurueckgezogen", "umgewandelt", "angelegt", "gefragt",
                       "gestoppt"):
        if q.get(schluessel) == "1":
            return f'<p class="erfolg">{e(k.t(TEXTE, schluessel))}</p>'
    return ""


async def editor_bauen(k: Kontext) -> tuple[str, str]:
    k.rahmen = True
    k.hinweis = k.t(TEXTE, "hinweis")
    iid = _iid(k.request, k.sprache)
    antwort = await run_in_threadpool(daten.entwurf, iid)
    kopf, neueste = _laden_pruefen(antwort, k.firma, k.sprache)
    titel = str(kopf.get("titel") or "")
    status = str(kopf.get("status") or "")
    hier = f"{SEITE}/{iid}"
    zeile = (k.t(TEXTE, "status_" + status) if status in ("entwurf", "eingereicht")
             else k.t(TEXTE, "status_anders", status=status))
    rumpf = (_meldung(k) + f'<h2>{e(titel)}</h2><p class="meta">{e(zeile)}'
             + (f' · {e(k.t(TEXTE, "fassung", n=neueste["fassung"]))}' if neueste else "") + "</p>"
             + _rueckmeldungen(k, antwort))
    n = neueste.get("fassung") if neueste else None
    hat_fassung = isinstance(n, int) and not isinstance(n, bool) and n >= 1
    fmt_inhalt = neueste.get("format") if neueste else None
    ist_bloecke = fmt_inhalt == "bloecke" and isinstance(neueste.get("bloecke"), dict)
    if status in ("entwurf", "eingereicht") and hat_fassung and (ist_bloecke or ist_collage(neueste)):
        # M1: der volle Editor (mit Vorschau, Gestaltung und Assistent) - das Formular hier bleibt der Weg ohne Skript
        rumpf += (f'<p><a class="knopf" href="{huelle.PFAD}/editor/{e(iid)}">{e(k.t(TEXTE, "im_editor"))}</a> '
                  f'<span class="meta">{e(k.t(TEXTE, "im_editor_hinweis"))}</span></p>')
    if status == "entwurf" and hat_fassung and (ist_bloecke or ist_collage(neueste)):
        felder = neueste.get("felder") if isinstance(neueste.get("felder"), dict) else {}
        namen = await _bilder_oder_nichts(k.firma)
        if ist_bloecke:
            felder_html = "".join(_block_feld(k, bid, b, namen) for bid, b in bearbeitbare(neueste["bloecke"])) or (
                f'<p class="meta">{e(k.t(TEXTE, "keine_bloecke"))}</p>')
        else:
            felder_html = collage_felder(k, neueste["seite"], namen)
        rumpf += (f'<form method="post" action="{e(hier)}/speichern" class="editor">{_formular_csrf()}'
                  f'<input type="hidden" name="basis" value="{n}">'
                  f'<label>{e(k.t(TEXTE, "betreff"))} <input type="text" name="betreff" '
                  f'value="{e(str(felder.get("betreff") or ""))}" maxlength="{GRENZEN["betreff"]}"></label>'
                  f'<label>{e(k.t(TEXTE, "vorschautext"))} <input type="text" name="vorschautext" '
                  f'value="{e(str(felder.get("vorschautext") or ""))}" maxlength="{GRENZEN["vorschautext"]}"></label>'
                  f'{felder_html}<p><button type="submit">{e(k.t(TEXTE, "speichern"))}</button></p></form>'
                  f'<form method="post" action="{e(hier)}/einreichen" class="anlegen">{_formular_csrf()}'
                  f'<button type="submit">{e(k.t(TEXTE, "einreichen"))}</button>'
                  f'<span class="meta">{e(k.t(TEXTE, "einreichen_hinweis"))}</span></form>'
                  + galerie(k, namen))
    elif status == "eingereicht":
        rumpf += (f'<form method="post" action="{e(hier)}/zurueckziehen" class="anlegen">{_formular_csrf()}'
                  f'<button type="submit">{e(k.t(TEXTE, "zurueckziehen"))}</button></form>')
    elif status == "entwurf" and hat_fassung and fmt_inhalt == "felder":
        rumpf += (f'<form method="post" action="{e(hier)}/umwandeln" class="anlegen">{_formular_csrf()}'
                  f'<button type="submit">{e(k.t(TEXTE, "umwandeln"))}</button>'
                  f'<span class="meta">{e(k.t(TEXTE, "umwandeln_hinweis"))}</span></form>')
    elif status == "entwurf" and hat_fassung:
        rumpf += f'<p class="meta">{e(k.t(TEXTE, "nur_vorschau"))}</p>'
    if status == "entwurf" and hat_fassung and (ist_bloecke or ist_collage(neueste)):
        rumpf += await assistent.abschnitt(k, iid, hier)
    if hat_fassung and fmt_inhalt != "seite":
        fmt = _fmt(k)
        rumpf += ('<section class="vorschau">'
                  + _format_wahl(k, fmt, lambda f: hier + ("?format=handy" if f == "handy" else ""))
                  + _rahmen(k, vorschau_adresse("entwurf", str(k.firma), iid, n, fmt), fmt, titel) + "</section>")
    rumpf += f'<p><a href="{SEITE}">{e(k.t(TEXTE, "zur_liste"))}</a></p>'
    return k.t(TEXTE, "editor_titel"), rumpf


# --- Formulare ----------------------------------------------------------------------------------

async def _vorbereiten(request: Request, grenze: int = huelle.FORM_MAX):
    """Schluessel, CSRF, Firma, Inhalt laden und Firma pruefen. (Fehlerseite | None, Sprache, Formular, iid,
    Antwort, Kopf, neueste Fassung)."""
    fehler, s, form = await huelle._formular(request, grenze)
    if fehler is not None:
        return fehler, s, form, "", {}, {}, None
    try:
        iid = _iid(request, s)
        firmen = await run_in_threadpool(daten.firmen)
        firma = huelle.firma_waehlen(request.cookies.get(huelle.COOKIE_FIRMA), firmen)
        antwort = await run_in_threadpool(daten.entwurf, iid)
        kopf, neueste = _laden_pruefen(antwort, firma, s)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f), s, form, "", {}, {}, None
    return None, s, form, iid, antwort, kopf, neueste


def _abgelehnt(s: str, text: str) -> Response:
    return huelle.fehlerseite(s, 422, huelle.t(s, "f_eingabe_titel"), text)


async def speichern(request: Request) -> Response:
    fehler, s, form, iid, _, kopf, neueste = await _vorbereiten(request, FORM_GRENZE)
    if fehler is not None:
        return fehler
    if kopf.get("status") != "entwurf":
        return _abgelehnt(s, tx(s, "f_status"))
    collage = ist_collage(neueste)
    if not collage and (not neueste or neueste.get("format") != "bloecke"
                        or not isinstance(neueste.get("bloecke"), dict)):
        return _abgelehnt(s, tx(s, "f_format"))
    basis = str(form.get("basis") or "")
    if not basis.isdigit():
        return _abgelehnt(s, tx(s, "f_basis"))
    if int(basis) != neueste.get("fassung"):
        return _abgelehnt(s, tx(s, "f_veraltet"))
    felder = neueste.get("felder") if isinstance(neueste.get("felder"), dict) else {}
    try:
        alt_betreff, alt_vorschau = str(felder.get("betreff") or ""), str(felder.get("vorschautext") or "")
        betreff = _feld(form, "betreff", alt_betreff, GRENZEN["betreff"], s, tx(s, "betreff"), True)
        vorschau = _feld(form, "vorschautext", alt_vorschau, GRENZEN["vorschautext"], s, tx(s, "vorschautext"), True)
        namen = None
        if any(n.startswith(("b:", "q:", "fb:")) or n == "hg" for n in form):
            namen = await _bilder_oder_nichts(kopf.get("mandant"))   # = gewaehlte Firma (_laden_pruefen)
        namen_menge = set(namen) if namen is not None else None
        alt_dok = neueste["seite"] if collage else neueste["bloecke"]
        neu_dok = (seite_anwenden if collage else anwenden)(alt_dok, form, s, namen_menge)
        if collage and neu_dok != alt_dok:
            try:
                neu_dok = seite_modell.pruefen(neu_dok)
            except seite_modell.SeiteFehler as f:
                raise Abgelehnt(tx(s, "f_seite", grund=str(f)))
        flaechen = {} if collage else flaechen_aenderungen(alt_dok, form, s, namen_menge)
        for bid, g in flaechen.items():
            erg = await run_in_threadpool(daten.gestaltung_rechnen, iid, g)
            p = neu_dok[bid].setdefault("data", {}).setdefault("props", {})
            p.update({"gestaltung": g, "url": erg["url"]})
            for mass in ("width", "height"):
                if isinstance(erg.get(mass), int) and not isinstance(erg.get(mass), bool):
                    p[mass] = erg[mass]
    except Abgelehnt as f:
        return _abgelehnt(s, str(f))
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    hier = f"{SEITE}/{iid}"
    if neu_dok == alt_dok and betreff == alt_betreff and vorschau == alt_vorschau:
        return RedirectResponse(f"{hier}?unveraendert=1", status_code=303)
    speichern_mit = daten.seite_speichern if collage else daten.bloecke_speichern
    try:
        n = await run_in_threadpool(speichern_mit, iid, int(basis), betreff, vorschau, neu_dok)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    return RedirectResponse(f"{hier}?gespeichert={n}", status_code=303)


async def einreichen(request: Request) -> Response:
    fehler, s, _, iid, _, kopf, _ = await _vorbereiten(request)
    if fehler is not None:
        return fehler
    if kopf.get("status") != "entwurf":
        return _abgelehnt(s, tx(s, "f_status"))
    try:
        await run_in_threadpool(daten.einreichen, iid, VON)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    return RedirectResponse(f"{SEITE}/{iid}?eingereicht=1", status_code=303)


async def zurueckziehen(request: Request) -> Response:
    fehler, s, _, iid, _, kopf, _ = await _vorbereiten(request)
    if fehler is not None:
        return fehler
    if kopf.get("status") != "eingereicht":
        return _abgelehnt(s, tx(s, "f_status_eingereicht"))
    try:
        await run_in_threadpool(daten.zurueckziehen, iid, VON)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    return RedirectResponse(f"{SEITE}/{iid}?zurueckgezogen=1", status_code=303)


# --- Tag 6: Feld-Newsletter umwandeln, neue Collage -------------------------------------------------

async def umwandeln(request: Request) -> Response:
    fehler, s, _, iid, _, kopf, neueste = await _vorbereiten(request)
    if fehler is not None:
        return fehler
    if kopf.get("status") != "entwurf":
        return _abgelehnt(s, tx(s, "f_status"))
    if not neueste or neueste.get("format") != "felder":
        return _abgelehnt(s, tx(s, "f_format"))
    try:
        await run_in_threadpool(daten.in_bloecke, iid, VON)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    return RedirectResponse(f"{SEITE}/{iid}?umgewandelt=1", status_code=303)


async def collage_anlegen(request: Request) -> Response:
    fehler, s, form, firma = await huelle.formular_mit_firma(request)
    if fehler is not None:
        return fehler
    titel = " ".join(str(form.get("titel") or "").split())
    if not titel or len(titel) > 200:
        return _abgelehnt(s, tx(s, "f_titel"))
    try:
        betreff = _feld(form, "betreff", "", GRENZEN["betreff"], s, tx(s, "betreff"), True).strip()
        iid = await run_in_threadpool(daten.collage_anlegen, firma, titel, betreff)
    except Abgelehnt as f:
        return _abgelehnt(s, str(f))
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    if not _gueltige_id(iid):
        return huelle.daten_fehlerseite(s, daten.DatenFehler("nicht_erreichbar"))
    return RedirectResponse(f"{SEITE}/{iid}?angelegt=1", status_code=303)
