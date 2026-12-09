"""Merkzettel je Firma (Projektleiter Stufe 2, Task 8, 09.12.2026): kurze Saetze, die der Chat ueber die Firma wissen
soll (Vorlieben, feste Absprachen). Der Assistent schlaegt sie nur vor (merkzettel_vorschlagen); sie gelten erst, wenn
der Betreiber sie hier annimmt.

Zwei Abschnitte: "Vorschlaege des Assistenten" (je Annehmen und Verwerfen) und "Gilt" (je Aendern und Loeschen, dazu
ein Feld zum Anlegen). Formulare wie auf den anderen Seiten: POST mit CSRF, danach Weiterleitung zurueck (PRG); eine
Absage erscheint als Fehlerseite mit ihrem Grund und dem Rueckweg hierher, nie als 500.

Die Firma kommt nur aus dem Cookie (huelle.firma_waehlen ueber seiten_route bzw. formular_mit_firma): kein Feld und
kein Parameter (auch nicht ?einrichtung=, das bei der Leiste eine Einrichtung waehlt) nennt sie. Daten: GET
/api/pult/chat/merkzettel und POST /api/pult/chat/merkzettel/{aktion} (daten.merkzettel, daten.merkzettel_aendern);
die Regeln (1 bis 300 Zeichen, hoechstens 50 je Firma, nur ein Vorschlag laesst sich annehmen oder verwerfen, nur
Eintraege der Firma) setzt die DB durch (110). Kein eigenes Skript: nur das der Leiste."""
from __future__ import annotations

import uuid

from fastapi import Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import daten, huelle, sprache
from spaces.marketing.api.oberflaeche.huelle import PFAD, Kontext, e

SEITE = f"{PFAD}/merkzettel"
AKTIV = "/merkzettel"                 # kein Menuepunkt: erreichbar ueber den Verweis unter der Leiste
TEXT_MAX = 300                        # wie der CHECK in 110
EINTRAEGE_MAX = 50                    # Vorschlaege und geltende zusammen, wie in 110
AKTIONEN = ("anlegen", "annehmen", "verwerfen", "aendern", "loeschen")
MELDUNG = {"anlegen": "angelegt", "annehmen": "angenommen", "verwerfen": "verworfen", "aendern": "geaendert",
           "loeschen": "geloescht"}
# Saetze der DB (110) -> eigener Text je Sprache; ein anderer Satz erscheint als Grund der API
DB_LAENGE, DB_VOLL = "Merkzettel: Ein Eintrag hat", "Merkzettel: Höchstens"
DB_EINTRAG, DB_FIRMA = "Unbekannter Merkzettel-Eintrag", "Unbekannte oder inaktive Firma"
DB_KEIN_VORSCHLAG = "Nur ein Vorschlag lässt sich annehmen oder verwerfen"

TEXTE = {
    "de": {
        "titel": "Merkzettel",
        "hinweis": "Was der Chat über diese Firma wissen soll: Vorlieben und feste Absprachen. Vorschläge des "
                   "Assistenten gelten erst, wenn du sie annimmst.",
        "vorschlaege": "Vorschläge des Assistenten",
        "gilt": "Gilt",
        "keine_vorschlaege": "Keine offenen Vorschläge.",
        "noch_nichts": "Noch nichts auf dem Merkzettel.",
        "vorgeschlagen": "vorgeschlagen am {datum}",
        "seit": "seit {datum}",
        "zaehler": "{n} von {max} Einträgen",
        "annehmen": "Annehmen",
        "verwerfen": "Verwerfen",
        "aendern": "Ändern",
        "eintrag": "Eintrag",
        "speichern": "Speichern",
        "loeschen": "Löschen",
        "neu": "Neuer Eintrag",
        "anlegen": "Hinzufügen",
        "voll": "Der Merkzettel ist voll ({max} Einträge). Lösche zuerst einen Eintrag.",
        "nicht_lesbar": "Der Merkzettel ist gerade nicht lesbar. Bitte später neu laden.",
        "m_angelegt": "Hinzugefügt. Der Eintrag gilt ab sofort.",
        "m_angenommen": "Angenommen. Der Eintrag gilt jetzt.",
        "m_verworfen": "Verworfen.",
        "m_geaendert": "Gespeichert.",
        "m_geloescht": "Gelöscht.",
        "f_laenge": "Ein Eintrag hat 1 bis {max} Zeichen.",
        "f_voll": "Der Merkzettel ist voll: höchstens {max} Einträge je Firma. Lösche zuerst einen Eintrag.",
        "f_kein_vorschlag": "Nur ein Vorschlag lässt sich annehmen oder verwerfen. Einen geltenden Eintrag kannst du "
                            "ändern oder löschen.",
        "f_unbekannt": "Diesen Eintrag gibt es nicht (mehr). Bitte die Seite neu laden.",
        "f_aktion": "Diesen Weg gibt es auf dem Merkzettel nicht.",
        "zurueck": "Zurück zum Merkzettel",
    },
    "en": {
        "titel": "Notes",
        "hinweis": "What the chat should know about this company: preferences and fixed agreements. Suggestions from "
                   "the assistant only apply once you accept them.",
        "vorschlaege": "Suggestions from the assistant",
        "gilt": "In effect",
        "keine_vorschlaege": "No open suggestions.",
        "noch_nichts": "Nothing in the notes yet.",
        "vorgeschlagen": "suggested on {datum}",
        "seit": "since {datum}",
        "zaehler": "{n} of {max} entries",
        "annehmen": "Accept",
        "verwerfen": "Reject",
        "aendern": "Edit",
        "eintrag": "Entry",
        "speichern": "Save",
        "loeschen": "Delete",
        "neu": "New entry",
        "anlegen": "Add",
        "voll": "The notes are full ({max} entries). Delete an entry first.",
        "nicht_lesbar": "The notes cannot be read right now. Please reload later.",
        "m_angelegt": "Added. The entry applies from now on.",
        "m_angenommen": "Accepted. The entry applies now.",
        "m_verworfen": "Rejected.",
        "m_geaendert": "Saved.",
        "m_geloescht": "Deleted.",
        "f_laenge": "An entry has 1 to {max} characters.",
        "f_voll": "The notes are full: at most {max} entries per company. Delete an entry first.",
        "f_kein_vorschlag": "Only a suggestion can be accepted or rejected. You can edit or delete an entry that is "
                            "in effect.",
        "f_unbekannt": "This entry does not exist (any more). Please reload the page.",
        "f_aktion": "This action does not exist in the notes.",
        "zurueck": "Back to the notes",
    },
}


def tx(s: str, schluessel: str, **werte) -> str:
    return sprache.text(TEXTE, s, schluessel, **werte)


def _csrf() -> str:
    return f'<input type="hidden" name="csrf" value="{e(huelle.csrf_marke())}">'


def _knopf(k: Kontext, aktion: str, mid: str, klasse: str = "") -> str:
    an = f' class="{klasse}"' if klasse else ""
    return (f'<form method="post" action="{SEITE}/{aktion}" class="anlegen">{_csrf()}'
            f'<input type="hidden" name="id" value="{e(mid)}">'
            f'<button type="submit"{an}>{e(k.t(TEXTE, aktion))}</button></form>')


def _text_feld(k: Kontext, beschriftung: str, wert: str = "") -> str:
    return (f'<label><span>{e(k.t(TEXTE, beschriftung))}</span>'
            f'<textarea name="text" rows="3" maxlength="{TEXT_MAX}" required>{e(wert)}</textarea></label>')


def _vorschlag(k: Kontext, z: dict) -> str:
    mid = str(z.get("id") or "")
    return (f'<li class="karte merkzettel-zeile" id="mz-{e(mid)}"><p class="titel">{e(str(z.get("text") or ""))}</p>'
            f'<p class="meta">{e(k.t(TEXTE, "vorgeschlagen", datum=k.datum(z.get("erstellt_am"))))}</p>'
            f'<div class="merkzettel-aktionen">{_knopf(k, "annehmen", mid)}{_knopf(k, "verwerfen", mid, "leise")}'
            "</div></li>")


def _gilt(k: Kontext, z: dict) -> str:
    mid, text = str(z.get("id") or ""), str(z.get("text") or "")
    aendern = (f'<details class="aufklapp"><summary>{e(k.t(TEXTE, "aendern"))}</summary>'
               f'<form method="post" action="{SEITE}/aendern" class="editor">{_csrf()}'
               f'<input type="hidden" name="id" value="{e(mid)}">{_text_feld(k, "eintrag", text)}'
               f'<p><button type="submit">{e(k.t(TEXTE, "speichern"))}</button></p></form></details>')
    return (f'<li class="karte merkzettel-zeile" id="mz-{e(mid)}"><p class="titel">{e(text)}</p>'
            f'<p class="meta">{e(k.t(TEXTE, "seit", datum=k.datum(z.get("erstellt_am"))))}</p>{aendern}'
            f'<div class="merkzettel-aktionen">{_knopf(k, "loeschen", mid, "gefahr")}</div></li>')


def _meldung(k: Kontext) -> str:
    for schluessel in MELDUNG.values():
        if k.request.query_params.get(schluessel) == "1":
            return f'<p class="erfolg">{e(k.t(TEXTE, "m_" + schluessel))}</p>'
    return ""


def _liste(eintraege: list[str], leer: str) -> str:
    return (f'<ul class="merkzettel-liste">{"".join(eintraege)}</ul>' if eintraege
            else f'<p class="leer">{e(leer)}</p>')


async def bauen(k: Kontext) -> tuple[str, str]:
    """Die Seite der Firma aus dem Cookie (seiten_route hat sie gegen die aktiven Firmen gewaehlt). Ein Lesefehler
    zeigt einen Satz und kein Formular, nie leere Listen."""
    k.chat = {"bereich": "merkzettel"}
    k.hinweis = k.t(TEXTE, "hinweis")
    titel = k.t(TEXTE, "titel")
    try:
        stand = await run_in_threadpool(daten.merkzettel, str(k.firma))
    except daten.DatenFehler:
        return titel, f'<p class="fehler">{e(k.t(TEXTE, "nicht_lesbar"))}</p>'
    vorschlaege, gilt = stand["vorschlaege"], stand["gilt"]
    n = len(vorschlaege) + len(gilt)
    if n >= EINTRAEGE_MAX:
        neu = f'<p class="meta">{e(k.t(TEXTE, "voll", max=EINTRAEGE_MAX))}</p>'
    else:
        neu = (f'<form method="post" action="{SEITE}/anlegen" class="editor merkzettel-neu">{_csrf()}'
               f'{_text_feld(k, "neu")}<p><button type="submit">{e(k.t(TEXTE, "anlegen"))}</button></p></form>')
    rumpf = (_meldung(k)
             + f'<section class="merkzettel" id="merkzettel-vorschlaege"><h2>{e(k.t(TEXTE, "vorschlaege"))}</h2>'
             + _liste([_vorschlag(k, z) for z in vorschlaege], k.t(TEXTE, "keine_vorschlaege")) + "</section>"
             + f'<section class="merkzettel" id="merkzettel-gilt"><h2>{e(k.t(TEXTE, "gilt"))}</h2>'
             + f'<p class="meta">{e(k.t(TEXTE, "zaehler", n=n, max=EINTRAEGE_MAX))}</p>'
             + _liste([_gilt(k, z) for z in gilt], k.t(TEXTE, "noch_nichts")) + neu + "</section>")
    return titel, rumpf


# --- Formulare --------------------------------------------------------------------------------------------------

def _zurueck(s: str) -> tuple[str, str]:
    return SEITE, tx(s, "zurueck")


def _nicht_da(s: str, text: str) -> Response:
    return huelle.fehlerseite(s, 404, huelle.t(s, "f_unbekannt_titel"), text, ziel=_zurueck(s))


def _abgelehnt(s: str, text: str) -> Response:
    return huelle.abgelehnt(s, text, ziel=_zurueck(s))


def _kennung(wert: object) -> str | None:
    try:
        return str(uuid.UUID(str(wert or "")))
    except ValueError:
        return None


def _absage(s: str, grund: str) -> Response:
    """Satz der DB (110) als eigene Absage je Sprache; ein fremder Eintrag oder eine inaktive Firma ist 404."""
    if grund == DB_EINTRAG:
        return _nicht_da(s, tx(s, "f_unbekannt"))
    if grund == DB_FIRMA:
        return _nicht_da(s, huelle.t(s, "f_firma_text"))
    if grund.startswith(DB_LAENGE):
        return _abgelehnt(s, tx(s, "f_laenge", max=TEXT_MAX))
    if grund.startswith(DB_VOLL):
        return _abgelehnt(s, tx(s, "f_voll", max=EINTRAEGE_MAX))
    if grund == DB_KEIN_VORSCHLAG:
        return _abgelehnt(s, tx(s, "f_kein_vorschlag"))
    return _abgelehnt(s, huelle.t(s, "f_abgelehnt_text", grund=grund))


async def aktion(request: Request) -> Response:
    """POST /oberflaeche/merkzettel/{aktion}: anlegen (text), annehmen, verwerfen, loeschen (id), aendern (id, text).
    Schluessel und CSRF zuerst; die Firma nur aus dem Cookie, ein Feld firma/mandant und ?einrichtung= werden nicht
    gelesen. Danach zurueck auf die Seite mit einer Meldung."""
    fehler, s, form, firma = await huelle.formular_mit_firma(request)
    if fehler is not None:
        return fehler
    was = str(request.path_params.get("aktion") or "")
    if was not in AKTIONEN:
        return _nicht_da(s, tx(s, "f_aktion"))
    mid = None
    if was != "anlegen":
        mid = _kennung(form.get("id"))
        if mid is None:
            return _nicht_da(s, tx(s, "f_unbekannt"))
    text = None
    if was in ("anlegen", "aendern"):
        text = str(form.get("text") or "").replace("\r\n", "\n").strip()
        if not 1 <= len(text) <= TEXT_MAX:                 # vor der DB: dieselbe Regel, eigener Satz
            return _abgelehnt(s, tx(s, "f_laenge", max=TEXT_MAX))
    try:
        await run_in_threadpool(daten.merkzettel_aendern, str(firma), was, mid, text)
    except daten.DatenFehler as f:
        if f.art != "abgelehnt":
            return huelle.daten_fehlerseite(s, f)
        return _absage(s, f.grund)
    return RedirectResponse(f"{SEITE}?{MELDUNG[was]}=1", status_code=303)
