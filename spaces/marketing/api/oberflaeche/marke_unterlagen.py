"""Abschnitt "Unterlagen" der Markenseite (Markenseite Stufe 2, 09.12.2026): was es zur Marke schon gibt (Leitfaden,
Profil, Folien, Notizen, Bilder) ablegen und dem Marken-Assistenten zu lesen geben.

Nur im Reiter "Diese Marke" einer aktiven Marke (marke.bauen), nie auf der Einrichtungsseite oder in "Alle Marken".
Daten: daten.marke_unterlagen (Liste und Grenzen der API), daten.unterlage_ablegen, daten.unterlage_entfernen und
daten.unterlagen_lesen (EIN Auftrag fuer alle Unterlagen eines Laufs). Gespeichert und geprueft wird in der API
(api/marke.py, api/unterlagen_ablage.py); hier wird nur gelesen, zerlegt und weitergereicht.

- Hochladen: mehrteiliges Formular (mehrere Dateien), selbst zerlegt (`teile`, kein python-multipart, kein
  email/cgi). Die Laenge wird vorab am Kopf geprueft und beim Lesen hart begrenzt (koerper_max); was darueber geht,
  wird gar nicht erst gelesen. Hoechstens DATEIEN_MAX Dateien; eine abgelehnte Datei haelt die anderen nicht auf.
- Text einfuegen: als .txt (UTF-8) abgelegt, Anzeigename = Titel oder "Eingefuegter Text vom <Datum>".
- Danach EIN Aufruf daten.unterlagen_lesen mit allen in diesem Lauf abgelegten Kennungen. Lehnt die API ab (etwa:
  der Assistent arbeitet gerade), zeigt die Seite ihren Satz; bei jeder anderen Stoerung sagt sie, dass die
  Uebergabe gerade nicht ging. In beiden Faellen bleibt alles abgelegt, das Lesen laesst sich spaeter anstossen.
- Ablehnungssaetze der API (api/marke.py) zeigt die deutsche Seite woertlich, die englische ueber `grund`.
- Entfernen und Lesen nehmen nur Kennungen aus der frisch gelesenen Liste der gewaehlten Marke.
- Jedes Formular traegt die Marke, fuer die die Seite gebaut wurde (verstecktes Feld "firma"); weicht die Marke des
  Cookies beim POST ab, wird nichts geschrieben (wie loeschen.py). Die Marke selbst kommt nur aus dem Cookie.

In die Adresse geht nach einem POST nur ein festes Kennwort (MELDUNGEN), nie ein Dateiname, eine Zahl oder ein Satz
der API. Hier wird nichts protokolliert: kein Dateiname, kein Anzeigename, keine Marke, kein Inhalt."""
from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from datetime import date

from fastapi import Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api import marke as api_marke
from spaces.marketing.api import unterlagen_ablage
from spaces.marketing.api.oberflaeche import daten, huelle, marke, sprache
from spaces.marketing.api.oberflaeche.huelle import Kontext, e
from spaces.marketing.claw.unterlagen import MAX_ZEICHEN as LESEN_ZEICHEN   # so viel liest der Assistent je Lauf

ANKER = "unterlagen"
WEG = f"{marke.SEITE}/unterlagen"
DATEIEN_MAX = 5                     # je Lauf, wie chat.ANHAENGE_MAX (Test haelt beide gleich)
TEILE_MAX = 40                      # Teile eines mehrteiligen Koerpers
KOPF_MAX = 8 * 1024                 # Bytes der Kopfzeilen je Teil
GRENZE_MAX = 70                     # Zeichen der Grenze (RFC 2046)
TITEL_MAX = 190                     # Titel eines eingefuegten Textes, ".txt" passt noch unter 200
UNGELESEN = "ungelesen"             # Wert des Knopfs "Alle ungelesenen lesen lassen"
# die einzigen Kennworte in der Adresse; "spaeter" setzt seit der Fix-Welle (M2) niemand mehr, es bleibt fuer alte
# Adressen lesbar
MELDUNGEN = ("abgelegt", "spaeter", "gelesen", "entfernt")
ARTEN = ("pdf", "word", "folien", "text", "bild")
ANNEHMEN = ".pdf,.docx,.pptx,.txt,.md,.png,.jpg,.jpeg"

TEXTE = {
    "de": {
        "titel": "Unterlagen",
        "wozu": "Leg hier ab, was es zur Marke schon gibt: Leitfaden, Profil, Präsentation, Notizen oder Bilder. Der "
                "Assistent liest es und schlägt vor, was ins Markenprofil gehört.",
        "grenzen": "Der Assistent liest je Lauf höchstens {je_lauf} Unterlagen und davon etwa die ersten {zeichen} "
                   "Zeichen. Eine Datei darf bis {groesse} groß sein, je Marke gehen bis zu {je_marke} Unterlagen. "
                   "Möglich sind PDF, Word (.docx), Folien (.pptx), Text und Bilder (PNG, JPG).",
        "nicht_eingerichtet": "Die Ablage für Unterlagen ist auf dem Server noch nicht eingerichtet. Hochladen geht "
                              "erst danach.",
        "nicht_lesbar": "Die Unterlagen sind gerade nicht lesbar. Bitte später neu laden.",
        "leer": "Noch keine Unterlagen. Lade eine Datei hoch oder füge einen Text ein.",
        "art_pdf": "PDF", "art_word": "Word", "art_folien": "Folien", "art_text": "Text", "art_bild": "Bild",
        "art_datei": "Datei",
        "kb": "{zahl} KB", "mb": "{zahl} MB",
        "abgelegt_am": "abgelegt am {datum}",
        "gegeben_am": "dem Assistenten gegeben am {datum}",
        "ungelesen": "noch nicht gelesen",
        "nochmal": "Noch einmal lesen",
        "entfernen": "Entfernen",
        "alle_lesen": "Alle ungelesenen lesen lassen",
        "mehr_ungelesen": "{n} Unterlagen sind noch ungelesen. Der Assistent liest je Lauf {je_lauf}; die übrigen "
                          "folgen mit dem nächsten Klick.",
        "hochladen_titel": "Unterlage hochladen",
        "dateien": "Dateien",
        "ziehen": "Dateien lassen sich auch auf das Feld ziehen.",
        "hochladen": "Hochladen",
        "text_titel": "Text einfügen",
        "t_titel": "Titel (freiwillig)",
        "t_text": "Text",
        "text_ablegen": "Text ablegen",
        "standard_titel": "Eingefügter Text vom {datum}",
        "m_abgelegt": "Abgelegt. Der Assistent liest die Unterlagen jetzt und schlägt vor, was er übernimmt.",
        "m_spaeter": "Abgelegt. Der Assistent ist gerade beschäftigt: lass die Unterlagen später mit „Alle "
                     "ungelesenen lesen lassen“ lesen.",
        "m_gelesen": "Der Assistent liest die Unterlagen jetzt.",
        "m_entfernt": "Die Unterlage ist entfernt.",
        "zurueck": "Zurück zu den Unterlagen",
        "f_zu_gross": "Das ist zu viel auf einmal. Erlaubt sind höchstens {anzahl} Dateien mit je bis zu {groesse}. "
                      "Abgelegt wurde nichts.",
        "f_kaputt": "Das Hochladen kam nicht vollständig an. Abgelegt wurde nichts. Bitte versuche es noch einmal.",
        "f_keine_datei": "Bitte wähle mindestens eine Datei aus.",
        "f_zu_viele": "Höchstens {anzahl} Dateien auf einmal. Abgelegt wurde nichts.",
        "f_teils_1": "{n} von {gesamt} Dateien wurde nicht abgelegt. Grund: {gruende}",
        "f_teils_n": "{n} von {gesamt} Dateien wurden nicht abgelegt. Grund: {gruende}",
        "f_nichts": "Abgelegt wurde nichts. Grund: {gruende}",
        "f_datei": "Diese Datei wurde nicht angenommen.",
        "f_firma": "Die Marke wurde inzwischen gewechselt. Bitte die Seite neu laden und noch einmal versuchen. "
                   "Geändert wurde nichts.",
        "f_rest_gelesen": "Die übrigen sind abgelegt, der Assistent liest sie jetzt.",
        "f_rest_abgelehnt": "Die übrigen sind abgelegt, der Assistent hat sie aber noch nicht gelesen. Grund: {grund} "
                            "Lass sie später mit „Alle ungelesenen lesen lassen“ lesen.",
        "f_rest_gestoert": "Die übrigen sind abgelegt, ließen sich dem Assistenten gerade nicht übergeben. Lass sie "
                           "später mit „Alle ungelesenen lesen lassen“ lesen.",
        "f_lesen_abgelehnt": "Die Unterlagen sind abgelegt, der Assistent hat sie aber noch nicht gelesen. Grund: "
                             "{grund} Lass sie später mit „Alle ungelesenen lesen lassen“ lesen.",
        "f_lesen_gestoert": "Die Unterlagen sind abgelegt, ließen sich dem Assistenten gerade nicht übergeben. Lass "
                            "sie später mit „Alle ungelesenen lesen lassen“ lesen.",
        "f_text_leer": "Der Text ist leer. Abgelegt wurde nichts.",
        "f_text_lang": "Der Text ist zu lang. Erlaubt sind höchstens {max} Zeichen.",
        "f_unbekannt": "Diese Unterlage gibt es bei dieser Marke nicht (mehr). Bitte die Seite neu laden.",
        "f_keine_ungelesenen": "Es gibt keine ungelesenen Unterlagen.",
        # Ablehnungen der API: deutsch genau ihr Satz (aus api/marke.py, nicht abgeschrieben), englisch eigener Text
        "g_leer": api_marke.UNTERLAGE_ABGELEHNT["leer"],
        "g_zu_gross": api_marke.UNTERLAGE_ABGELEHNT["zu_gross"],
        "g_art": api_marke.UNTERLAGE_ABGELEHNT["art"],
        "g_inhalt": api_marke.UNTERLAGE_ABGELEHNT["inhalt"],
        "g_ablage_fehlt": api_marke.UNTERLAGEN_ABLAGE_FEHLT,
        "g_grenze": api_marke.UNTERLAGEN_GRENZE,
        "g_unbekannt": api_marke.UNTERLAGE_UNBEKANNT,
        "g_zahl": api_marke.UNTERLAGEN_ZAHL,
    },
    "en": {
        "titel": "Documents",
        "wozu": "Add what already exists about the brand: guidelines, profile, presentations, notes or images. The "
                "assistant reads it and suggests what belongs in the brand profile.",
        "grenzen": "Per run the assistant reads at most {je_lauf} documents and roughly the first {zeichen} characters "
                   "of them. A file may be up to {groesse}; each brand can have up to {je_marke} documents. PDF, Word "
                   "(.docx), slides (.pptx), text and images (PNG, JPG) are possible.",
        "nicht_eingerichtet": "The document store is not set up on the server yet. Uploading works once it is.",
        "nicht_lesbar": "The documents cannot be read right now. Please reload later.",
        "leer": "No documents yet. Upload a file or paste a text.",
        "art_pdf": "PDF", "art_word": "Word", "art_folien": "Slides", "art_text": "Text", "art_bild": "Image",
        "art_datei": "File",
        "kb": "{zahl} KB", "mb": "{zahl} MB",
        "abgelegt_am": "added on {datum}",
        "gegeben_am": "given to the assistant on {datum}",
        "ungelesen": "not read yet",
        "nochmal": "Read again",
        "entfernen": "Remove",
        "alle_lesen": "Read all unread documents",
        "mehr_ungelesen": "{n} documents are still unread. The assistant reads {je_lauf} per run; the rest follow "
                          "with the next click.",
        "hochladen_titel": "Upload a document",
        "dateien": "Files",
        "ziehen": "Files can also be dragged onto the field.",
        "hochladen": "Upload",
        "text_titel": "Paste a text",
        "t_titel": "Title (optional)",
        "t_text": "Text",
        "text_ablegen": "Save text",
        "standard_titel": "Pasted text, {datum}",
        "m_abgelegt": "Saved. The assistant is reading the documents now and will suggest what to take over.",
        "m_spaeter": "Saved. The assistant is busy right now: start reading later with “Read all unread "
                     "documents”.",
        "m_gelesen": "The assistant is reading the documents now.",
        "m_entfernt": "The document has been removed.",
        "zurueck": "Back to the documents",
        "f_zu_gross": "That is too much at once. At most {anzahl} files of up to {groesse} each are allowed. Nothing "
                      "was saved.",
        "f_kaputt": "The upload did not arrive completely. Nothing was saved. Please try again.",
        "f_keine_datei": "Please choose at least one file.",
        "f_zu_viele": "At most {anzahl} files at once. Nothing was saved.",
        "f_teils_1": "{n} of {gesamt} files was not saved. Reason: {gruende}",
        "f_teils_n": "{n} of {gesamt} files were not saved. Reason: {gruende}",
        "f_nichts": "Nothing was saved. Reason: {gruende}",
        "f_datei": "This file was not accepted.",
        "f_firma": "The brand was switched in the meantime. Please reload the page and try again. Nothing was "
                   "changed.",
        "f_rest_gelesen": "The others are saved, and the assistant is reading them now.",
        "f_rest_abgelehnt": "The others are saved, but the assistant has not read them yet. Reason: {grund} Have "
                            "them read later with “Read all unread documents”.",
        "f_rest_gestoert": "The others are saved, but they could not be handed to the assistant right now. Have them "
                           "read later with “Read all unread documents”.",
        "f_lesen_abgelehnt": "The documents are saved, but the assistant has not read them yet. Reason: {grund} Have "
                             "them read later with “Read all unread documents”.",
        "f_lesen_gestoert": "The documents are saved, but they could not be handed to the assistant right now. Have "
                            "them read later with “Read all unread documents”.",
        "f_text_leer": "The text is empty. Nothing was saved.",
        "f_text_lang": "The text is too long. At most {max} characters are allowed.",
        "f_unbekannt": "This document does not exist for this brand (any more). Please reload the page.",
        "f_keine_ungelesenen": "There are no unread documents.",
        "g_leer": "The file is empty.",
        "g_zu_gross": (f"The file is too large. At most {unterlagen_ablage.GROESSE_MAX // (1024 * 1024)} MB per file "
                       "are allowed."),
        "g_art": "This kind of file is not supported. PDF, Word, PowerPoint, text and images (PNG or JPG) are "
                 "possible.",
        "g_inhalt": "The content does not match the kind of file, or the file is damaged.",
        "g_ablage_fehlt": "The document store is not set up.",
        "g_grenze": (f"This brand already has {unterlagen_ablage.JE_MARKE_MAX} documents. Please first remove one "
                     "you no longer need."),
        "g_unbekannt": "This document does not exist for this brand (any more).",
        "g_zahl": f"Choose one to {api_marke.ANHAENGE_MAX} documents.",
    },
}


def tx(s: str, schluessel: str, **werte) -> str:
    """Text dieses Moduls ohne Kontext (POST-Wege), wie marken_liste.tx."""
    return sprache.text(TEXTE, s, schluessel, **werte)


def _api_saetze() -> dict[str, str]:
    """Satz der API -> Schluessel in TEXTE. Gebaut aus den Konstanten von api/marke.py: ein neuer Grund in
    UNTERLAGE_ABGELEHNT ohne Text faellt im Test auf."""
    return {**{satz: "g_" + grund for grund, satz in api_marke.UNTERLAGE_ABGELEHNT.items()},
            api_marke.UNTERLAGEN_ABLAGE_FEHLT: "g_ablage_fehlt", api_marke.UNTERLAGEN_GRENZE: "g_grenze",
            api_marke.UNTERLAGE_UNBEKANNT: "g_unbekannt", api_marke.UNTERLAGEN_ZAHL: "g_zahl"}


def grund(s: str, satz: str) -> str:
    """Ablehnungssatz der API in der Sprache der Seite (deutsch bleibt er, wie er ist); ein unbekannter Satz (etwa
    durchgereicht von der Datenbank) bleibt ebenso, wie er ist."""
    schluessel = _api_saetze().get(satz)
    return tx(s, schluessel) if schluessel else satz


def koerper_max() -> int:
    """Hoechste Laenge eines Hochladens in Bytes: DATEIEN_MAX volle Dateien und Platz fuer Kopfzeilen und Felder."""
    return DATEIEN_MAX * unterlagen_ablage.GROESSE_MAX + 64 * 1024


def heute() -> date:
    return date.today()


def _adresse(meldung: str) -> str:
    """Zurueck in den Abschnitt; die Meldung ist eines der festen Kennworte, nie etwas aus der Anfrage."""
    return f"{marke.SEITE}?{urllib.parse.urlencode([(ANKER, meldung)])}#{ANKER}"


def _zurueck(s: str) -> tuple[str, str]:
    return f"{marke.SEITE}#{ANKER}", tx(s, "zurueck")


def _abgelehnt(s: str, text: str, status: int = 422) -> Response:
    if status == 422:
        return huelle.abgelehnt(s, text, ziel=_zurueck(s))
    return huelle.fehlerseite(s, status, huelle.t(s, "f_eingabe_titel"), text, ziel=_zurueck(s))


# --- Anzeige ----------------------------------------------------------------------------------------------------

def _zahl(s: str, wert: float, stellen: int = 0) -> str:
    """Zahl in der Schreibweise der Sprache: de 20.000 und 1,5; en 20,000 und 1.5."""
    text = f"{wert:,.{stellen}f}"
    return text.translate(str.maketrans(",.", ".,")) if s == "de" else text


def _groesse(s: str, n: object, knapp: bool = False) -> str:
    """Bytes in KB oder MB mit einer Nachkommastelle; knapp (Grenzen): ganze Zahlen ohne ",0"."""
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        return ""
    schluessel, wert = ("mb", n / (1024 * 1024)) if n >= 1024 * 1024 else ("kb", n / 1024)
    stellen = 0 if knapp and wert == int(wert) else 1
    return tx(s, schluessel, zahl=_zahl(s, wert, stellen))


def _ganz(wert: object) -> int | None:
    return wert if isinstance(wert, int) and not isinstance(wert, bool) and wert > 0 else None


def _kopf(k: Kontext) -> str:
    """CSRF und die Marke, fuer die diese Seite gebaut wurde: der POST vergleicht sie mit der Marke des Cookies
    (Quelle bleibt das Cookie), damit nichts in einer inzwischen anderswo gewechselten Marke landet."""
    return f'{marke.csrf_feld()}<input type="hidden" name="firma" value="{e(str(k.firma or ""))}">'


def _knopf(k: Kontext, ziel: str, uid: str, text: str, leise: bool = True) -> str:
    klasse = ' class="leise"' if leise else ""
    return (f'<form method="post" action="{ziel}" class="anlegen">{_kopf(k)}'
            f'<input type="hidden" name="id" value="{e(uid)}">'
            f'<button type="submit"{klasse}>{e(k.t(TEXTE, text))}</button></form>')


def _zeile(k: Kontext, u: dict) -> str:
    art = u.get("art") if u.get("art") in ARTEN else "datei"
    teile = [k.t(TEXTE, "art_" + art)]
    groesse = _groesse(k.sprache, u.get("groesse"))
    if groesse:
        teile.append(groesse)
    if u.get("angelegt_am"):
        teile.append(k.t(TEXTE, "abgelegt_am", datum=k.datum(u["angelegt_am"])))
    teile.append(k.t(TEXTE, "gegeben_am", datum=k.datum(u["gegeben_am"])) if u.get("gegeben_am")
                 else k.t(TEXTE, "ungelesen"))
    uid = str(u["id"])
    return (f'<li class="unterlage"><p class="titel">{e(str(u.get("anzeigename") or ""))}</p>'
            f'<p class="meta">{e(" · ".join(teile))}</p>'
            f'<div class="marke-aktionen">{_knopf(k, f"{WEG}/lesen", uid, "nochmal")}'
            f'{_knopf(k, f"{WEG}/entfernen", uid, "entfernen")}</div></li>')


def _meldung(k: Kontext) -> str:
    code = k.request.query_params.get(ANKER)
    return f'<p class="erfolg">{e(k.t(TEXTE, "m_" + code))}</p>' if code in MELDUNGEN else ""


def _formulare(k: Kontext, grenzen: dict) -> str:
    text_max = _ganz(grenzen.get("text"))
    laenge = f' maxlength="{text_max}"' if text_max else ""
    hochladen = (f'<h3>{e(k.t(TEXTE, "hochladen_titel"))}</h3>'
                 f'<form method="post" action="{WEG}/hochladen" enctype="multipart/form-data" class="editor">'
                 f'{_kopf(k)}'
                 f'<label><span>{e(k.t(TEXTE, "dateien"))}</span> '
                 f'<input type="file" name="datei" multiple accept="{ANNEHMEN}" required></label>'
                 f'<p class="meta">{e(k.t(TEXTE, "ziehen"))}</p>'
                 f'<p class="knoepfe"><button type="submit">{e(k.t(TEXTE, "hochladen"))}</button></p></form>')
    text = (f'<h3>{e(k.t(TEXTE, "text_titel"))}</h3>'
            f'<form method="post" action="{WEG}/text" class="editor">{_kopf(k)}'
            f'<label><span>{e(k.t(TEXTE, "t_titel"))}</span> '
            f'<input type="text" name="titel" maxlength="{TITEL_MAX}"></label>'
            f'<label><span>{e(k.t(TEXTE, "t_text"))}</span> '
            f'<textarea name="text" rows="8"{laenge} required></textarea></label>'
            f'<p class="knoepfe"><button type="submit">{e(k.t(TEXTE, "text_ablegen"))}</button></p></form>')
    return hochladen + text


async def abschnitt_html(k: Kontext) -> str:
    """Der Abschnitt fuer die gewaehlte Marke (k.firma). Nicht lesbar: ein Satz, die Seite bleibt (200)."""
    teile = [f'<h2>{e(k.t(TEXTE, "titel"))}</h2>', _meldung(k), f'<p class="meta">{e(k.t(TEXTE, "wozu"))}</p>']
    try:
        stand = await run_in_threadpool(daten.marke_unterlagen, str(k.firma))
    except daten.DatenFehler:
        teile.append(f'<p class="fehler">{e(k.t(TEXTE, "nicht_lesbar"))}</p>')
        return _abschnitt(teile)
    if not stand["eingerichtet"]:
        teile.append(f'<p class="leer">{e(k.t(TEXTE, "nicht_eingerichtet"))}</p>')
        return _abschnitt(teile)
    grenzen = stand["grenzen"]
    je_lauf = _ganz(grenzen.get("je_lauf")) or DATEIEN_MAX
    satz = k.t(TEXTE, "grenzen", je_lauf=je_lauf, zeichen=_zahl(k.sprache, LESEN_ZEICHEN),
               groesse=_groesse(k.sprache, grenzen.get("groesse"), knapp=True), je_marke=grenzen.get("je_marke"))
    teile.append(f'<p class="meta">{e(satz)}</p>')
    liste = stand["unterlagen"]
    ungelesen = [u for u in liste if not u.get("gegeben_am")]
    if ungelesen:
        teile.append(_knopf(k, f"{WEG}/lesen", UNGELESEN, "alle_lesen", leise=False))
        if len(ungelesen) > je_lauf:
            teile.append(f'<p class="meta">{e(k.t(TEXTE, "mehr_ungelesen", n=len(ungelesen), je_lauf=je_lauf))}</p>')
    if liste:
        teile.append(f'<ul class="unterlagen-liste">{"".join(_zeile(k, u) for u in liste)}</ul>')
    else:
        teile.append(f'<p class="leer">{e(k.t(TEXTE, "leer"))}</p>')
    teile.append(_formulare(k, grenzen))
    return _abschnitt(teile)


def _abschnitt(teile: list[str]) -> str:
    return f'<section class="gruppe unterlagen" id="{ANKER}">{"".join(teile)}</section>'


# --- Zerlegen eines mehrteiligen Koerpers -----------------------------------------------------------------------

class Kaputt(ValueError):
    """Der Koerper ist kein vollstaendiges, wohlgeformtes multipart/form-data: das ganze Hochladen gilt nicht."""


@dataclass
class Teil:
    name: str
    dateiname: str | None
    inhalt: bytes


_GRENZE = re.compile(r"[0-9A-Za-z'()+_,\-./:=? ]{0,69}[0-9A-Za-z'()+_,\-./:=?]")
_GRENZE_PARAM = re.compile(r';\s*boundary\s*=\s*(?:"([^"]*)"|([^;\s]*))', re.IGNORECASE)
_PARAM = re.compile(r'\s*;\s*([!#$%&\'*+.^_`|~0-9A-Za-z-]+)\s*=\s*(?:"([^"]*)"|([^\s;"]*))')


def _grenze(inhaltstyp: str) -> bytes:
    art, _, rest = (inhaltstyp or "").partition(";")
    if art.strip().lower() != "multipart/form-data":
        raise Kaputt("art")
    m = _GRENZE_PARAM.search(";" + rest)
    wert = (m.group(1) if m.group(1) is not None else m.group(2)) if m else ""
    if len(wert) > GRENZE_MAX or not _GRENZE.fullmatch(wert):
        raise Kaputt("grenze")
    return wert.encode("ascii")


def _parameter(wert: str) -> tuple[str, dict[str, str]]:
    """Content-Disposition in Art und Parameter. Werte in Anfuehrung ohne Rueckstrich-Flucht (alte Browser senden
    Windows-Pfade roh); doppelte Parameter oder Reste: Kaputt."""
    art, trenner, rest = wert.partition(";")
    werte: dict[str, str] = {}
    rest = trenner + rest
    pos = 0
    while rest[pos:].strip(" \t;"):
        m = _PARAM.match(rest, pos)
        if m is None:
            raise Kaputt("parameter")
        name = m.group(1).lower()
        if name in werte:
            raise Kaputt("parameter")
        werte[name] = m.group(2) if m.group(2) is not None else m.group(3)
        pos = m.end()
    return art.strip().lower(), werte


def _dateiname(werte: dict[str, str]) -> str | None:
    """filename* (RFC 5987, nur UTF-8) vor filename; im einfachen Wert ist " als %22 kodiert (Browser)."""
    if "filename*" in werte:
        zeichensatz, _, rest = werte["filename*"].partition("'")
        _sprache, _, kodiert = rest.partition("'")
        if zeichensatz.lower() != "utf-8":
            raise Kaputt("zeichensatz")
        try:
            return urllib.parse.unquote(kodiert, encoding="utf-8", errors="strict")
        except UnicodeDecodeError:
            raise Kaputt("zeichensatz") from None
    if "filename" in werte:
        return werte["filename"].replace("%22", '"')
    return None


def _teil(roh: bytes | bytearray, sicht: memoryview, anfang: int, ende: int) -> Teil:
    """Ein Teil zwischen zwei Trennern (roh[anfang:ende]): CRLF, Kopfzeilen bis zur ersten Leerzeile (hoechstens
    KOPF_MAX), dann der Inhalt. Gesucht wird in roh mit Grenzen; kopiert werden nur Kopf und Inhalt, je einmal."""
    if ende - anfang < 2 or roh[anfang:anfang + 2] != b"\r\n":
        raise Kaputt("zeile")
    anfang += 2
    if roh[anfang:anfang + 2] == b"\r\n" and anfang + 2 <= ende:     # keine Kopfzeilen
        kopf, start = b"", anfang + 2
    else:
        leer = roh.find(b"\r\n\r\n", anfang, min(ende, anfang + KOPF_MAX + 4))
        if leer < 0 or leer - anfang > KOPF_MAX:
            raise Kaputt("kopf")
        kopf, start = bytes(sicht[anfang:leer]), leer + 4
    disposition = None
    for zeile in kopf.decode("utf-8", errors="replace").split("\r\n") if kopf else []:
        name, doppelpunkt, wert = zeile.partition(":")
        if not doppelpunkt:
            raise Kaputt("kopf")
        if name.strip().lower() == "content-disposition":
            if disposition is not None:
                raise Kaputt("kopf")
            disposition = wert.strip()
    if disposition is None:
        raise Kaputt("kopf")
    art, werte = _parameter(disposition)
    if art != "form-data" or "name" not in werte:
        raise Kaputt("kopf")
    return Teil(name=werte["name"].replace("%22", '"'), dateiname=_dateiname(werte),
                inhalt=bytes(sicht[start:ende]))


def teile(inhaltstyp: str, roh: bytes | bytearray) -> list[Teil]:
    """multipart/form-data zerlegen. Trenner ist CRLF--<grenze> (die Zeile vor der Grenze gehoert zum Trenner), nur
    der erste darf ohne CRLF ganz am Anfang stehen; davor ist Vorspann, nach --<grenze>-- folgt nur noch Nachspann.
    Inhalte bleiben Byte fuer Byte gleich. Ohne schliessende Grenze, mit mehr als TEILE_MAX Teilen oder sonst
    unvollstaendig: Kaputt.

    Sparsam (Fix-Runde 1): kein split und keine Kopie des Koerpers; der Trenner wird mit find von Stelle zu Stelle
    gesucht und das Zerlegen endet beim TEILE_MAX + 1. Teil. Jeder Inhalt wird genau einmal kopiert."""
    grenze = _grenze(inhaltstyp)
    trenner = b"\r\n--" + grenze
    if roh[:len(grenze) + 2] == b"--" + grenze:
        pos = len(grenze) + 2
    else:
        erster = roh.find(trenner)
        if erster < 0:
            raise Kaputt("grenze")
        pos = erster + len(trenner)
    aus: list[Teil] = []
    with memoryview(roh) as sicht:
        while True:                                   # pos steht direkt hinter einem Trenner
            if roh[pos:pos + 2] == b"--":
                return aus
            if len(aus) >= TEILE_MAX:
                raise Kaputt("zahl")
            ende = roh.find(trenner, pos)
            if ende < 0:
                raise Kaputt("schluss")
            aus.append(_teil(roh, sicht, pos, ende))
            pos = ende + len(trenner)


# --- Formulare --------------------------------------------------------------------------------------------------

async def _koerper(request: Request, grenze: int) -> bytearray | None:
    """Koerper stueckweise in EINEN Puffer lesen; None, sobald er die Grenze ueberschreiten wuerde (gezaehlt wird,
    was ankommt, nicht was angesagt war; der Rest wird nie gelesen)."""
    puffer = bytearray()
    async for stueck in request.stream():
        if len(puffer) + len(stueck) > grenze:
            return None
        puffer += stueck
    return puffer


async def _firma(request: Request, s: str) -> tuple[Response | None, str | None]:
    """Gewaehlte Firma wie huelle.formular_mit_firma."""
    try:
        firmen = await run_in_threadpool(daten.firmen)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f), None
    firma = huelle.firma_waehlen(request.cookies.get(huelle.COOKIE_FIRMA), firmen)
    if firma is None:
        return huelle.fehlerseite(s, 422, huelle.t(s, "f_eingabe_titel"), huelle.t(s, "keine_firma")), None
    return None, firma


@dataclass
class NichtGelesen:
    """Der Lauf kam nicht zustande. grund: der Satz der Ablehnung (etwa: der Assistent arbeitet gerade), schon in
    der Sprache der Seite; None: eine andere Stoerung (Datenbank, Verbindung) - dann sagt die Seite nur, dass die
    Uebergabe gerade nicht ging. Abgelegt bleibt in beiden Faellen alles."""
    grund: str | None


async def _lesen_lassen(s: str, firma: str, ids: list[str]) -> NichtGelesen | None:
    """EIN Lauf des Assistenten fuer alle ids; None, wenn er ihn annahm (oder es nichts zu lesen gibt). Nur eine
    Ablehnung (abgelehnt) heisst "spaeter lesen" mit ihrem Satz; jede andere Art ist eine Stoerung."""
    if not ids:
        return None
    try:
        await run_in_threadpool(daten.unterlagen_lesen, firma, list(dict.fromkeys(ids)), marke.VON)
    except daten.DatenFehler as f:
        return NichtGelesen(grund(s, f.grund) if f.art == "abgelehnt" and f.grund else None)
    return None


def _nicht_gelesen(s: str, n: NichtGelesen, rest: bool) -> str:
    """Satz zu einem Lauf, der nicht zustande kam: fuer alle Unterlagen oder (rest) die uebrigen eines Hochladens."""
    vorsilbe = "f_rest_" if rest else "f_lesen_"
    return tx(s, vorsilbe + "abgelehnt", grund=n.grund) if n.grund else tx(s, vorsilbe + "gestoert")


def _marke_der_seite(s: str, form: dict, firma: str | None) -> Response | None:
    """Absage, wenn das Formular fuer eine andere Marke gezeigt wurde als die, die das Cookie jetzt waehlt (wie
    loeschen.py, g_firma). Fehlt das Feld, gilt das ebenso: geschrieben wird nur in die Marke, die zu sehen war."""
    gezeigt = form.get("firma")
    if not isinstance(gezeigt, str) or not gezeigt or gezeigt != firma:
        return _abgelehnt(s, tx(s, "f_firma"))
    return None


def _nach_ablage(s: str, ids: list[str], nicht: NichtGelesen | None, gruende: list[str], gesamt: int) -> Response:
    """303 zurueck mit Kennwort, wenn alles abgelegt ist und der Assistent liest; sonst die Seite mit Zahl, Gruenden
    und dem Stand des Lesens (422), denn in die Adresse darf nichts als ein Kennwort."""
    if not gruende:
        if nicht is None:
            return RedirectResponse(_adresse("abgelegt"), status_code=303)
        return _abgelehnt(s, _nicht_gelesen(s, nicht, rest=False))
    satz = " ".join(dict.fromkeys(gruende))
    if not ids:
        return _abgelehnt(s, tx(s, "f_nichts", gruende=satz))
    rest = tx(s, "f_rest_gelesen") if nicht is None else _nicht_gelesen(s, nicht, rest=True)
    schluessel = "f_teils_1" if len(gruende) == 1 else "f_teils_n"
    return _abgelehnt(s, tx(s, schluessel, n=len(gruende), gesamt=gesamt, gruende=satz) + " " + rest)


async def hochladen(request: Request) -> Response:
    """Eine bis DATEIEN_MAX Dateien ablegen und EINEN Lauf des Assistenten anstossen. Ablauf wie
    huelle.formular_mit_firma (Zugang, Sprache, CSRF, Firma), nur dass der Koerper mehrteilig ist und mit harter
    Grenze gelesen wird."""
    fehler = huelle.zugang_fehler(request)
    s = huelle.sprache_von(request)
    if fehler is not None:
        return fehler
    if (request.headers.get("sec-fetch-site") or "").lower() == "cross-site":   # wie csrf_ok, aber vor dem Lesen
        return huelle.fehlerseite(s, 403, huelle.t(s, "f_csrf_titel"), huelle.t(s, "f_csrf_text"))
    grenze = koerper_max()
    zu_gross = tx(s, "f_zu_gross", anzahl=DATEIEN_MAX, groesse=_groesse(s, unterlagen_ablage.GROESSE_MAX, knapp=True))
    laenge = request.headers.get("content-length") or ""
    if not (laenge.isascii() and laenge.isdigit()):
        return _abgelehnt(s, tx(s, "f_kaputt"))
    if int(laenge) > grenze:
        return _abgelehnt(s, zu_gross, status=413)
    roh = await _koerper(request, grenze)
    if roh is None:
        return _abgelehnt(s, zu_gross, status=413)
    try:                                              # im Threadpool: ein grosser Koerper haelt die Schleife nicht
        stuecke = await run_in_threadpool(teile, request.headers.get("content-type") or "", roh)
    except Kaputt:
        return _abgelehnt(s, tx(s, "f_kaputt"))
    del roh                                           # die Inhalte sind kopiert; der Puffer kann weg
    felder: dict[str, str] = {}
    for t in stuecke:
        if t.dateiname is None:
            felder.setdefault(t.name, t.inhalt.decode("utf-8", errors="replace"))
    if not huelle.csrf_ok(request, felder):
        return huelle.fehlerseite(s, 403, huelle.t(s, "f_csrf_titel"), huelle.t(s, "f_csrf_text"))
    fehler, firma = await _firma(request, s)
    if fehler is not None:
        return fehler
    fehler = _marke_der_seite(s, felder, firma)
    if fehler is not None:
        return fehler
    # Nur das Dateifeld zaehlt; ein leeres (keine Datei gewaehlt) schickt der Browser trotzdem mit
    dateien = [t for t in stuecke if t.name == "datei" and t.dateiname is not None
               and not (t.dateiname == "" and t.inhalt == b"")]
    if not dateien:
        return _abgelehnt(s, tx(s, "f_keine_datei"))
    if len(dateien) > DATEIEN_MAX:
        return _abgelehnt(s, tx(s, "f_zu_viele", anzahl=DATEIEN_MAX))
    ids: list[str] = []
    gruende: list[str] = []
    for t in dateien:
        try:
            antwort = await run_in_threadpool(daten.unterlage_ablegen, firma, t.dateiname, t.inhalt, marke.VON)
        except daten.DatenFehler as f:
            if f.art != "abgelehnt":
                return huelle.daten_fehlerseite(s, f)
            gruende.append(grund(s, f.grund) if f.grund else tx(s, "f_datei"))
            continue
        ids.append(antwort["id"])
    nicht = await _lesen_lassen(s, str(firma), ids)
    return _nach_ablage(s, ids, nicht, gruende, len(dateien))


def _titel(s: str, roh: object) -> str:
    """Anzeigename eines eingefuegten Textes: Titel (Schraegstriche ersetzt, die API naehme sonst nur den letzten
    Pfadteil) oder der Standardtitel mit Datum; endet auf .txt, ausser er endet schon auf .txt oder .md."""
    titel = " ".join(str(roh or "").split()).replace("/", "-").replace("\\", "-")[:TITEL_MAX].strip()
    if not titel:
        titel = tx(s, "standard_titel", datum=huelle.tag(s, heute()))
    return titel if titel.lower().endswith((".txt", ".md")) else titel + ".txt"


def text_grenze() -> int:
    """Hoechste Laenge des Text-Formulars in Bytes: urlencodiert braucht ein Zeichen bis zu 12 Bytes (4 UTF-8-Bytes
    als %XX), dazu Titel und Felder. So entscheidet immer die Zeichenpruefung, nie ein geleertes Formular (403)."""
    return 12 * unterlagen_ablage.TEXT_MAX + 4096


async def text(request: Request) -> Response:
    """Eingefuegten Text als .txt (UTF-8) ablegen und lesen lassen wie beim Hochladen. Die angesagte Laenge wird vor
    dem Lesen geprueft (nach dem Zugang): darueber, fehlend oder unlesbar ist der Text zu lang (422)."""
    text_max = unterlagen_ablage.TEXT_MAX
    fehler = huelle.zugang_fehler(request)
    if fehler is not None:
        return fehler
    laenge = request.headers.get("content-length") or ""
    if not (laenge.isascii() and laenge.isdigit()) or int(laenge) > text_grenze():
        s = huelle.sprache_von(request)
        return _abgelehnt(s, tx(s, "f_text_lang", max=_zahl(s, text_max)))
    fehler, s, form, firma = await huelle.formular_mit_firma(request, text_grenze())
    if fehler is not None:
        return fehler
    fehler = _marke_der_seite(s, form, firma)
    if fehler is not None:
        return fehler
    inhalt = str(form.get("text") or "").replace("\r\n", "\n").replace("\r", "\n")
    if not inhalt.strip():
        return _abgelehnt(s, tx(s, "f_text_leer"))
    if len(inhalt) > text_max:
        return _abgelehnt(s, tx(s, "f_text_lang", max=_zahl(s, text_max)))
    try:
        antwort = await run_in_threadpool(daten.unterlage_ablegen, firma, _titel(s, form.get("titel")),
                                          inhalt.encode("utf-8"), marke.VON)
    except daten.DatenFehler as f:
        if f.art == "abgelehnt":
            return _abgelehnt(s, huelle.t(s, "f_abgelehnt_text", grund=grund(s, f.grund)))
        return huelle.daten_fehlerseite(s, f)
    nicht = await _lesen_lassen(s, str(firma), [antwort["id"]])
    if nicht is not None:
        return _abgelehnt(s, _nicht_gelesen(s, nicht, rest=False))
    return RedirectResponse(_adresse("abgelegt"), status_code=303)


async def _liste(s: str, firma: str) -> tuple[Response | None, list[dict], int]:
    """Frisch gelesene Liste der gewaehlten Marke und je_lauf der API (sonst DATEIEN_MAX); nicht eingerichtet:
    Absage mit Satz."""
    stand = await run_in_threadpool(daten.marke_unterlagen, firma)
    je_lauf = _ganz(stand["grenzen"].get("je_lauf")) or DATEIEN_MAX
    if not stand["eingerichtet"]:
        return _abgelehnt(s, tx(s, "nicht_eingerichtet")), [], je_lauf
    return None, stand["unterlagen"], je_lauf


async def entfernen(request: Request) -> Response:
    fehler, s, form, firma = await huelle.formular_mit_firma(request)
    if fehler is not None:
        return fehler
    fehler = _marke_der_seite(s, form, firma)
    if fehler is not None:
        return fehler
    uid = str(form.get("id") or "")
    try:
        fehler, liste, _ = await _liste(s, str(firma))
        if fehler is not None:
            return fehler
        if not uid or uid not in {u["id"] for u in liste}:
            return _abgelehnt(s, tx(s, "f_unbekannt"))
        await run_in_threadpool(daten.unterlage_entfernen, firma, uid, marke.VON)
    except daten.DatenFehler as f:
        if f.art == "abgelehnt":
            return _abgelehnt(s, huelle.t(s, "f_abgelehnt_text", grund=grund(s, f.grund)))
        return huelle.daten_fehlerseite(s, f)
    return RedirectResponse(_adresse("entfernt"), status_code=303)


async def lesen(request: Request) -> Response:
    """Eine Unterlage noch einmal lesen lassen, oder (id = UNGELESEN) die ersten je_lauf ungelesenen."""
    fehler, s, form, firma = await huelle.formular_mit_firma(request)
    if fehler is not None:
        return fehler
    fehler = _marke_der_seite(s, form, firma)
    if fehler is not None:
        return fehler
    uid = str(form.get("id") or "")
    try:
        fehler, liste, je_lauf = await _liste(s, str(firma))
        if fehler is not None:
            return fehler
        if uid == UNGELESEN:
            ids = [u["id"] for u in liste if not u.get("gegeben_am")][:je_lauf]
            if not ids:
                return _abgelehnt(s, tx(s, "f_keine_ungelesenen"))
        elif uid and uid in {u["id"] for u in liste}:
            ids = [uid]
        else:
            return _abgelehnt(s, tx(s, "f_unbekannt"))
        await run_in_threadpool(daten.unterlagen_lesen, firma, ids, marke.VON)
    except daten.DatenFehler as f:
        if f.art == "abgelehnt":
            return _abgelehnt(s, huelle.t(s, "f_abgelehnt_text", grund=grund(s, f.grund)))
        return huelle.daten_fehlerseite(s, f)
    return RedirectResponse(_adresse("gelesen"), status_code=303)
