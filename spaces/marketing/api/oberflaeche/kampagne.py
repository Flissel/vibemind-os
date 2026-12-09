"""Seite je Kampagne (Kampagnenplan Stufe 1, 08.12.2026).

Der Agent legt eine Kampagne an, schreibt sie aus und schlaegt Beitraege vor. Hier schaut ein Mensch drauf und sagt
einmal Ja, lehnt ab oder laesst neu planen. Ein Ja versendet nichts und bestellt nichts: was hinausgeht, gibt Sales
frei, und Geld kostet nur eine eigene Bestellung.

- GET  /oberflaeche/plan/kampagne/{kid}: Steckbrief, Entscheidung, Beitraege, Beitrag hinzufuegen, bearbeiten.
- POST .../entscheiden (Feld wahl), .../aendern, .../beitrag. Streichen und Bearbeiten eines Beitrags laufen ueber
  den vorhandenen Weg /oberflaeche/plan/aendern mit dem versteckten Feld zurueck_kampagne.
Jeder Schritt prueft Zugang, CSRF und dass die Kampagne der gewaehlten Firma gehoert; eine unbekannte, fremde oder
kaputte Kennung gibt 404. Aus Sales kommen nur Zahlen, nie Namen. Kein Skript; Aufklappbares mit <details>.

Meldungen nach einem Schritt stehen in der Adresse: feste Schluessel (?ok=..., ?fehler=... fuer die Saetze der
Datenbank aus DB_SAETZE, die hier in eigenen Worten stehen) oder ein anderer Satz (Ablehnung der Datenbank oder
eigene Pruefung) mit einer Marke. Die Marke ist ein HMAC ueber Kennung und Satz mit einem Schluessel,
der nur auf dem Server aus MARKETING_UI_KEY abgeleitet wird (eigener Zweck, nicht die CSRF-Marke, die in jedem
Formular steht). Sie verhindert, dass jemand ohne diesen Schluessel einen eigenen Satz auf die Seite legt, und dass
ein echter Satz auf der Seite einer anderen Kampagne erscheint. Sie verhindert nicht, dass ein echter Satz derselben
Kampagne spaeter erneut gezeigt wird (keine Zeitgrenze); ohne MARKETING_UI_KEY erscheint kein Satz."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import urllib.parse
import uuid
from datetime import date

from fastapi import Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import daten, huelle
from spaces.marketing.api.oberflaeche import plan as _plan
from spaces.marketing.api.oberflaeche.huelle import Kontext, e, tag

SEITE = "/plan"         # Menuepunkt Kampagnenplan bleibt aktiv
# wie api/kampagnen.py und api/fakten.py (ein Test haelt beides gleich)
WAHLEN = ("bestaetigen", "ablehnen", "neu_planen")
KERN_MAX, ANLASS_MAX, WUNSCH_MAX = 500, 300, 1000
STUFEN = ("new", "researched", "qualified", "contacted", "replied", "meeting", "won", "lost")
ARTEN_KONTAKT = ("alle", "firma", "person")
STUFEN_NAMEN = {s: f"stufe_{s}" for s in STUFEN}
VORBEI = ("abgeschlossen", "abgesagt")
MELDUNGEN = ("bestaetigt", "abgelehnt", "neu_planen", "gespeichert", "unveraendert", "beitrag", "geaendert",
             "k_geaendert")
# Saetze der Datenbank, die eine Person hier erreichen: Satzanfang -> Schluessel (?fehler=..., Text f_db_...)
DB_SAETZE = {"Zeitraum schliesst Beitraege aus": "zeitraum", "Kampagne ist abgeschlossen oder abgesagt": "vorbei",
             "Kampagne ist nicht in Planung": "nicht_in_planung", "Datum liegt in der Vergangenheit": "vergangen"}
NOCH_IM_KALENDER = ("geplant", "verschoben")       # bestaetigte Beitraege (Ablehnen sagt sie seit 109 mit ab)
SATZ_MAX = 300
FORM_GRENZE = 32 * 1024    # "Kampagne bearbeiten" schickt alle Felder mit; ein Umlaut kostet kodiert 6 Bytes

TEXTE = {
    "de": {
        "titel": "Kampagne",
        "zurueck": "‹ Zurück zum Plan",
        "wartet_ja": "wartet auf dein Ja",
        "agent_plant": "Der Agent plant gerade.",
        "bestaetigen": "Kampagne bestätigen",
        "ablehnen": "Ablehnen",
        "neu_planen": "Neu planen lassen",
        "absagen": "Absagen",
        "nichts_raus": "Bestätigen versendet nichts und bestellt nichts.",
        "was_anders": "Was soll anders werden?",
        "nicht_ausgeschrieben": "steht noch nicht fest",
        "zahlen": "Kontakte: {k} · mit Newsletter-Einwilligung: {n} · ohne: {o}",
        "keine_zahlen": "Für diese Firma liegen keine Zahlen aus Sales vor.",
        "sagt": "sagt:",
        "streichen": "Streichen",
        "offene_bestaetigen": "Offene Vorschläge bestätigen ({n})",
        "dein_wunsch": "Dein Wunsch",
        "nicht_warten": "Nicht warten: so bestätigen",
        "laeuft": "Läuft jetzt",
        "abschliessen": "Abschließen",
        "kernbotschaft": "Kernbotschaft", "anlass": "Anlass", "ziel": "Ziel", "zielgruppe": "Zielgruppe",
        "kanaele": "Kanäle",
        "aus_sales": "Kontakte aus Sales: {stufen} ({art})",
        "alle_stufen": "alle Stufen",
        "kontakt_alle": "alle Arten", "kontakt_firma": "nur Firmen", "kontakt_person": "nur Personen",
        "stufe_new": "neu", "stufe_researched": "recherchiert", "stufe_qualified": "qualifiziert",
        "stufe_contacted": "kontaktiert", "stufe_replied": "geantwortet", "stufe_meeting": "Termin",
        "stufe_won": "gewonnen", "stufe_lost": "verloren",
        "beitraege": "Beiträge ({n})",
        "bearbeiten": "Bearbeiten",
        "beitrag_neu": "Beitrag hinzufügen",
        "hinzufuegen": "Hinzufügen",
        "kampagne_bearbeiten": "Kampagne bearbeiten",
        "f_sagt": "Was der Beitrag sagt",
        "f_stufen": "Stufen",
        "f_art_kontakt": "Art der Kontakte",
        "nur_sales": "Stufen und Art gelten nur für die Zielgruppe „Sales-Kontakte“.",
        "m_bestaetigt": "Kampagne bestätigt. Neu fest geplante Beiträge: {n}.",
        "m_abgelehnt": "Kampagne abgesagt. Abgesagte Beiträge: {n}. Erledigte Beiträge bleiben stehen.",
        "rueckfrage_absagen": "Das sagt auch die schon bestätigten Beiträge ab: {m}. Erledigte Beiträge bleiben "
                              "stehen.",
        "ja_absagen": "Ja, Kampagne absagen",
        "m_neu_planen": "Der Agent plant die Kampagne neu. Offene Vorschläge sind gestrichen.",
        "m_gespeichert": "Kampagne gespeichert.",
        "m_unveraendert": "Nichts geändert.",
        "m_beitrag": "Beitrag hinzugefügt.",
        "m_geaendert": "Beitrag geändert.",
        "m_k_geaendert": "Stand der Kampagne gesetzt.",
        "f_weg": "Diese Kampagne gibt es bei dieser Firma nicht.",
        "f_wahl": "Diese Wahl gibt es nicht.",
        "f_wunsch_laenge": "Dein Wunsch darf höchstens {max} Zeichen haben.",
        "f_kern_laenge": "Die Kernbotschaft darf höchstens {max} Zeichen haben.",
        "f_anlass_laenge": "Der Anlass darf höchstens {max} Zeichen haben.",
        "f_art_kontakt_ungueltig": "Bitte eine Art der Kontakte wählen.",
        "f_im_zeitraum": "Das Datum liegt nicht im Zeitraum der Kampagne.",
        "f_db_zeitraum": "Im neuen Zeitraum haben nicht alle Beiträge Platz. Verschieb oder streich sie zuerst.",
        "f_db_vorbei": "Diese Kampagne ist schon abgeschlossen oder abgesagt.",
        "f_db_nicht_in_planung": "Diese Kampagne wird gerade nicht geplant.",
        "f_db_vergangen": "Das Datum liegt in der Vergangenheit.",
        "noch_im_kalender": "Bestätigte Beiträge stehen noch im Kalender: {n}. Dort kannst du sie einzeln absagen.",
        "zum_kalender": "Zum Kalender",
    },
    "en": {
        "titel": "Campaign",
        "zurueck": "‹ Back to the plan",
        "wartet_ja": "waiting for your yes",
        "agent_plant": "The agent is planning right now.",
        "bestaetigen": "Confirm campaign",
        "ablehnen": "Decline",
        "neu_planen": "Have it planned again",
        "absagen": "Cancel campaign",
        "nichts_raus": "Confirming sends nothing and orders nothing.",
        "was_anders": "What should change?",
        "nicht_ausgeschrieben": "not filled in yet",
        "zahlen": "Contacts: {k} · with newsletter consent: {n} · without: {o}",
        "keine_zahlen": "There are no numbers from Sales for this company.",
        "sagt": "says:",
        "streichen": "Remove",
        "offene_bestaetigen": "Confirm open suggestions ({n})",
        "dein_wunsch": "Your wish",
        "nicht_warten": "Don't wait: confirm as is",
        "laeuft": "Mark as running",
        "abschliessen": "Finish",
        "kernbotschaft": "Core message", "anlass": "Occasion", "ziel": "Goal", "zielgruppe": "Audience",
        "kanaele": "Channels",
        "aus_sales": "Contacts from Sales: {stufen} ({art})",
        "alle_stufen": "all stages",
        "kontakt_alle": "all kinds", "kontakt_firma": "companies only", "kontakt_person": "people only",
        "stufe_new": "new", "stufe_researched": "researched", "stufe_qualified": "qualified",
        "stufe_contacted": "contacted", "stufe_replied": "replied", "stufe_meeting": "meeting",
        "stufe_won": "won", "stufe_lost": "lost",
        "beitraege": "Items ({n})",
        "bearbeiten": "Edit",
        "beitrag_neu": "Add item",
        "hinzufuegen": "Add",
        "kampagne_bearbeiten": "Edit campaign",
        "f_sagt": "What the item says",
        "f_stufen": "Stages",
        "f_art_kontakt": "Kind of contacts",
        "nur_sales": "Stages and kind only apply to the audience “Sales contacts”.",
        "m_bestaetigt": "Campaign confirmed. Newly planned items: {n}.",
        "m_abgelehnt": "Campaign cancelled. Cancelled items: {n}. Completed items stay.",
        "rueckfrage_absagen": "This also cancels the items you already confirmed: {m}. Completed items stay.",
        "ja_absagen": "Yes, cancel campaign",
        "m_neu_planen": "The agent is planning the campaign again. Open suggestions were removed.",
        "m_gespeichert": "Campaign saved.",
        "m_unveraendert": "Nothing changed.",
        "m_beitrag": "Item added.",
        "m_geaendert": "Item changed.",
        "m_k_geaendert": "Campaign status set.",
        "f_weg": "This campaign does not exist for this company.",
        "f_wahl": "This choice does not exist.",
        "f_wunsch_laenge": "Your wish may have at most {max} characters.",
        "f_kern_laenge": "The core message may have at most {max} characters.",
        "f_anlass_laenge": "The occasion may have at most {max} characters.",
        "f_art_kontakt_ungueltig": "Please choose a kind of contacts.",
        "f_im_zeitraum": "The date is not within the campaign period.",
        "f_db_zeitraum": "Not all items fit into the new period. Move or remove them first.",
        "f_db_vorbei": "This campaign is already finished or cancelled.",
        "f_db_nicht_in_planung": "This campaign is not being planned right now.",
        "f_db_vergangen": "The date is in the past.",
        "noch_im_kalender": "Confirmed items still in the calendar: {n}. You can cancel them there one by one.",
        "zum_kalender": "Go to the calendar",
    },
}


def tx(s: str, schluessel: str, **werte) -> str:
    return huelle._sprache.text(TEXTE, s, schluessel, **werte)


def pfad(kid: str) -> str:
    return f"{_plan.SEITE}/kampagne/{kid}"


def _p(k: Kontext, schluessel: str, **werte) -> str:
    """Texte des Plans (Arten, Staende, Wochentage, Formularfelder) statt doppelter Eintraege."""
    return k.t(_plan.TEXTE, schluessel, **werte)


def _feld(k: Kontext, schluessel: str, inhalt: str) -> str:
    return f'<label>{e(k.t(TEXTE, schluessel))} {inhalt}</label>'


# --- Lesen der Kampagne --------------------------------------------------------------------------

def auswahl(kp: dict) -> tuple[list[str], str]:
    """Stufen (in fester Reihenfolge) und Art aus dem Filter; Altbestand ({} oder fremde Schluessel) heisst alle
    Stufen, alle Arten. Fremde Schluessel werden nur nicht gelesen, nie entfernt."""
    roh = kp.get("filter")
    if isinstance(roh, str):
        try:
            roh = json.loads(roh)
        except ValueError:
            roh = None
    filt = roh if isinstance(roh, dict) else {}
    stufen = filt.get("stufen")
    gewaehlt = [s for s in STUFEN if isinstance(stufen, list) and s in stufen]
    art = filt.get("art")
    return gewaehlt, art if isinstance(art, str) and art in ARTEN_KONTAKT else "alle"


def _kanaele(kp: dict) -> list[str]:
    roh = kp.get("kanaele")
    aus: list[str] = []
    for a in roh if isinstance(roh, list) else []:
        if a in _plan.ARTEN and a not in aus:
            aus.append(a)
    return aus


def _text_von(kp: dict, feld: str) -> str:
    return str(kp.get(feld) or "").strip()


def _gehoert(kp, firma) -> bool:
    """Fail closed: ohne mandant gehoert die Kampagne niemandem."""
    return isinstance(kp, dict) and kp.get("mandant") == firma


# --- Seite ---------------------------------------------------------------------------------------

_MELDUNG_ZWECK = b"marketing-oberflaeche/kampagne-meldung/v1"     # anders als der CSRF-Zweck in huelle


def _marke(kid: str, satz: str) -> str:
    """Marke fuer einen Satz auf genau dieser Kampagnenseite: HMAC mit einem eigenen Schluessel, der wie die
    CSRF-Marke aus MARKETING_UI_KEY abgeleitet wird, aber mit eigenem Zweck. Dieser Schluessel steht nirgends auf
    einer Seite (anders als die CSRF-Marke). Ohne MARKETING_UI_KEY leer: dann gilt kein Satz."""
    geheim = os.environ.get(huelle.SCHLUESSEL_ENV, "").strip()
    if not geheim:
        return ""
    schluessel = hmac.new(geheim.encode("utf-8", errors="replace"), _MELDUNG_ZWECK, hashlib.sha256).digest()
    inhalt = f"{len(kid)}:{kid}{satz}".encode("utf-8")       # Laenge vorweg: Kennung und Satz eindeutig getrennt
    return hmac.new(schluessel, inhalt, hashlib.sha256).hexdigest()


def _meldung(k: Kontext, kid: str) -> str:
    q = k.request.query_params
    satz, marke = q.get("satz") or "", q.get("marke") or ""
    erwartet = _marke(kid, satz) if satz and len(satz) <= SATZ_MAX else ""
    if erwartet and hmac.compare_digest(marke.encode("utf-8", errors="replace"), erwartet.encode("utf-8")):
        return f'<p class="fehler">{e(satz)}</p>'
    fehler = q.get("fehler")
    if fehler in DB_SAETZE.values():
        return f'<p class="fehler">{e(k.t(TEXTE, "f_db_" + fehler))}</p>'
    ok = q.get("ok")
    if ok not in MELDUNGEN:
        return ""
    n = q.get("n") or ""
    zahl = int(n) if n.isascii() and n.isdigit() and len(n) <= 5 else 0
    mit_zahl = ok in ("bestaetigt", "abgelehnt")
    return f'<p class="erfolg">{e(k.t(TEXTE, "m_" + ok, n=zahl) if mit_zahl else k.t(TEXTE, "m_" + ok))}</p>'


def _chip(k: Kontext, st: str) -> str:
    if st == "vorschlag":
        return f'<span class="chip akzent">{e(k.t(TEXTE, "wartet_ja"))}</span>'
    return f'<span class="chip">{e(_p(k, "k_" + st))}</span>' if st in _plan.K_STATUS else ""


def _zeile(k: Kontext, schluessel: str, wert: str, mehr: str = "") -> str:
    if not wert:
        return (f'<dt>{e(k.t(TEXTE, schluessel))}</dt>'
                f'<dd class="kp-offen">{e(k.t(TEXTE, "nicht_ausgeschrieben"))}</dd>')
    return f'<dt>{e(k.t(TEXTE, schluessel))}</dt><dd>{e(wert)}{mehr}</dd>'


def steckbrief_html(k: Kontext, kp: dict, zahlen: dict | None) -> str:
    gruppe = str(kp.get("zielgruppe") or "")
    mehr = ""
    if gruppe == "sales":
        stufen, art = auswahl(kp)
        worte = ", ".join(k.t(TEXTE, STUFEN_NAMEN[s]) for s in stufen) or k.t(TEXTE, "alle_stufen")
        text = k.t(TEXTE, "aus_sales", stufen=worte, art=k.t(TEXTE, "kontakt_" + art))
        werte = [zahlen.get(x) for x in ("kontakte", "newsletter_hoechstens", "ohne_einwilligung")] if isinstance(
            zahlen, dict) else []
        nur_zahlen = len(werte) == 3 and all(isinstance(z, int) and not isinstance(z, bool) for z in werte)
        satz = (k.t(TEXTE, "zahlen", k=werte[0], n=werte[1], o=werte[2]) if nur_zahlen
                else k.t(TEXTE, "keine_zahlen"))
        mehr = f'<br><span class="meta">{e(satz)}</span>'
    else:
        text = _p(k, "z_" + gruppe) if gruppe in _plan.ZIELGRUPPEN else gruppe
    kanaele = " · ".join(_p(k, "art_" + a) for a in _kanaele(kp))
    wunsch = _text_von(kp, "wunsch")
    return ('<dl class="kp-steckbrief">'
            + _zeile(k, "kernbotschaft", _text_von(kp, "kernbotschaft"))
            + _zeile(k, "anlass", _text_von(kp, "anlass"))
            + _zeile(k, "ziel", _text_von(kp, "ziel"))
            + _zeile(k, "zielgruppe", text, mehr)
            + _zeile(k, "kanaele", kanaele)
            + (_zeile(k, "dein_wunsch", wunsch) if wunsch else "") + '</dl>')


def _knopf(k: Kontext, wahl: str, schluessel: str, leise: bool = False, **werte) -> str:
    klasse = ' class="leise"' if leise else ""
    return (f'<button type="submit" name="wahl" value="{wahl}"{klasse}>'
            f'{e(k.t(TEXTE, schluessel, **werte))}</button>')


def entscheidung_html(k: Kontext, kp: dict, kid: str) -> str:
    st = str(kp.get("status") or "")
    ziel = f"{pfad(kid)}/entscheiden"

    def form(*knoepfe: str) -> str:
        return f'<form method="post" action="{ziel}" class="anlegen">{_plan._csrf()}{"".join(knoepfe)}</form>'
    neu = (f'<details class="aufklapp"><summary>{e(k.t(TEXTE, "neu_planen"))}</summary>'
           f'<form method="post" action="{ziel}" class="editor">{_plan._csrf()}'
           '<input type="hidden" name="wahl" value="neu_planen">'
           + _feld(k, "was_anders", f'<textarea name="wunsch" rows="3" maxlength="{WUNSCH_MAX}"></textarea>')
           + f'<p><button type="submit">{e(k.t(TEXTE, "neu_planen"))}</button></p></form></details>')
    m = sum(1 for b in kp.get("beitraege") or [] if isinstance(b, dict) and b.get("status") in NOCH_IM_KALENDER)

    def mit_absage(schluessel: str, *knoepfe: str) -> str:
        """Ablehnen/Absagen sagt auch bestaetigte Beitraege ab (109): gibt es welche, fragt ein Aufklapper nach."""
        if not m:
            return form(*knoepfe, _knopf(k, "ablehnen", schluessel, True))
        return ((form(*knoepfe) if knoepfe else "")
                + f'<details class="aufklapp"><summary>{e(k.t(TEXTE, schluessel))}</summary>'
                  f'<form method="post" action="{ziel}" class="editor">{_plan._csrf()}'
                  f'<p>{e(k.t(TEXTE, "rueckfrage_absagen", m=m))}</p>'
                  f'<p>{_knopf(k, "ablehnen", "ja_absagen")}</p></form></details>')
    if st == "vorschlag":
        teile = [mit_absage("ablehnen", _knopf(k, "bestaetigen", "bestaetigen")), neu]
    elif st == "in_planung":
        teile = [f'<p>{e(k.t(TEXTE, "agent_plant"))}</p>',
                 mit_absage("ablehnen", _knopf(k, "bestaetigen", "nicht_warten", True))]
    elif st in ("geplant", "laeuft"):
        weiter, text = ("laeuft", "laeuft") if st == "geplant" else ("abgeschlossen", "abschliessen")
        offen = sum(1 for b in kp.get("beitraege") or [] if isinstance(b, dict) and b.get("status") == "vorschlag")
        status = (f'<form method="post" action="{_plan.SEITE}/kampagne/status" class="anlegen">{_plan._csrf()}'
                  f'<input type="hidden" name="id" value="{e(kid)}">'
                  f'<input type="hidden" name="status" value="{weiter}">'
                  f'<input type="hidden" name="zurueck_kampagne" value="{e(kid)}">'
                  f'<button type="submit">{e(k.t(TEXTE, text))}</button></form>')
        knoepfe = [_knopf(k, "bestaetigen", "offene_bestaetigen", n=offen)] if offen else []
        teile = [status + mit_absage("absagen", *knoepfe), neu]
    else:
        return ""
    teile[0] = f'<div class="kp-knoepfe">{teile[0]}</div>'
    return ("".join(teile) + f'<p class="meta">{e(k.t(TEXTE, "nichts_raus"))}</p>')


def noch_im_kalender_html(k: Kontext, kp: dict) -> str:
    """Auf einer abgesagten Kampagne: bestaetigte Beitraege, die noch im Kalender stehen (seit 109 sagt Absagen sie
    mit ab; das trifft Kampagnen, die vorher abgesagt wurden). Ein Verweis fuehrt in den Monat des ersten davon;
    abgesagt wird dort, einzeln."""
    bleiben = [b for b in kp.get("beitraege") or [] if isinstance(b, dict) and b.get("status") in NOCH_IM_KALENDER]
    if not bleiben:
        return ""
    tage = sorted(d for d in (_plan._tag(b.get("datum")) for b in bleiben) if d is not None)
    ziel = _plan.pfad(tage[0].replace(day=1), None, False) if tage else _plan.SEITE
    return (f'<p>{e(k.t(TEXTE, "noch_im_kalender", n=len(bleiben)))} '
            f'<a href="{e(ziel)}">{e(k.t(TEXTE, "zum_kalender"))}</a></p>')


def _beitrag_formulare(k: Kontext, b: dict, kid: str, d: date) -> str:
    pid = str(b.get("id") or "")
    if not _plan._uuid_ok(pid):
        return ""
    kopf = (f'{_plan._csrf()}<input type="hidden" name="id" value="{e(pid)}">'
            f'<input type="hidden" name="alt" value="{d.isoformat()}">'
            f'<input type="hidden" name="zurueck_kampagne" value="{e(kid)}">')
    return (f'<form method="post" action="{_plan.SEITE}/aendern" class="anlegen">{kopf}'
            f'<input type="hidden" name="status" value="abgesagt">'
            f'<button type="submit" class="leise">{e(k.t(TEXTE, "streichen"))}</button></form>'
            f'<details class="aufklapp"><summary>{e(k.t(TEXTE, "bearbeiten"))}</summary>'
            f'<form method="post" action="{_plan.SEITE}/aendern" class="editor">{kopf}'
            + _plan._feld(k, "f_datum", f'<input type="date" name="datum" value="{d.isoformat()}" required>')
            + _plan._feld(k, "f_titel", f'<input type="text" name="titel" value="{e(str(b.get("titel") or ""))}" '
                                        f'maxlength="{_plan.TITEL_MAX}" required>')
            + _feld(k, "f_sagt", f'<textarea name="notiz" rows="2" maxlength="{_plan.NOTIZ_MAX}">'
                                 f'{e(str(b.get("notiz") or ""))}</textarea>')
            + f'<p><button type="submit">{e(_p(k, "speichern"))}</button></p></form></details>')


def beitrag_html(k: Kontext, b: dict, kid: str, kp: dict, offen: bool) -> str:
    d = _plan._tag(b.get("datum"))
    wann = f'{_p(k, f"w_{d.weekday()}")} {tag(k.sprache, d)}' if d else _p(k, "ohne_datum")
    abgesagt = b.get("status") == "abgesagt"
    notiz = _text_von(b, "notiz")
    sagt = e(notiz) if notiz else f'<span class="kp-offen">{e(k.t(TEXTE, "nicht_ausgeschrieben"))}</span>'
    formen = _beitrag_formulare(k, b, kid, d) if offen and not abgesagt and d is not None else ""
    return (f'<article class="kp-beitrag{" kp-abgesagt" if abgesagt else ""}">'
            f'<p><span class="kp-wann">{e(wann)}</span> <span class="meta">{e(_p(k, "art_" + _plan._art(b)))}</span> '
            f'<strong class="kp-titel">{e(str(b.get("titel") or ""))}</strong> '
            f'{_plan._chip(k, str(b.get("status") or ""))}</p>'
            f'<p class="kp-sagt">{e(k.t(TEXTE, "sagt"))} {sagt}</p>{formen}</article>')


def beitraege_html(k: Kontext, kp: dict, kid: str, offen: bool) -> str:
    alle = [b for b in kp.get("beitraege") or [] if isinstance(b, dict)]
    aktiv = [b for b in alle if b.get("status") != "abgesagt"]
    weg = [b for b in alle if b.get("status") == "abgesagt"]      # ausgegraut am Ende
    kopf = f'<h2>{e(k.t(TEXTE, "beitraege", n=len(aktiv)))}</h2>'
    if not alle:
        return kopf + f'<p class="leer">{e(_p(k, "keine_beitraege"))}</p>'
    return (kopf + '<div class="kp-beitraege">'
            + "".join(beitrag_html(k, b, kid, kp, offen) for b in aktiv + weg) + '</div>')


def _grenzen(kp: dict) -> str:
    von, bis = _plan._tag(kp.get("von")), _plan._tag(kp.get("bis"))
    return f' min="{von.isoformat()}" max="{bis.isoformat()}"' if von and bis else ""


def neuer_beitrag_html(k: Kontext, kp: dict, kid: str) -> str:
    von, bis, heute = _plan._tag(kp.get("von")), _plan._tag(kp.get("bis")), date.today()
    vorgabe = heute if von and bis and von <= heute <= bis else (von or heute)
    arten = [(a, _p(k, "art_" + a)) for a in _plan.ARTEN]
    return (f'<details class="aufklapp"><summary>{e(k.t(TEXTE, "beitrag_neu"))}</summary>'
            f'<form method="post" action="{pfad(kid)}/beitrag" class="editor">{_plan._csrf()}<div class="zeile">'
            + _plan._feld(k, "f_datum", f'<input type="date" name="datum" value="{vorgabe.isoformat()}"'
                                        f'{_grenzen(kp)} required>')
            + _plan._feld(k, "f_art", _plan._auswahl("art", arten, "newsletter")) + '</div>'
            + _plan._feld(k, "f_titel", f'<input type="text" name="titel" value="" maxlength="{_plan.TITEL_MAX}" '
                                        'required>')
            + _feld(k, "f_sagt", f'<textarea name="notiz" rows="2" maxlength="{_plan.NOTIZ_MAX}"></textarea>')
            + f'<p><button type="submit">{e(k.t(TEXTE, "hinzufuegen"))}</button></p></form></details>')


def _ankreuzen(name: str, an: bool, text: str) -> str:
    return f'<label><input type="checkbox" name="{name}" value="1"{" checked" if an else ""}> {e(text)}</label>'


def bearbeiten_html(k: Kontext, kp: dict, kid: str) -> str:
    gruppe = str(kp.get("zielgruppe") or "")
    stufen, art = auswahl(kp)
    kanaele = _kanaele(kp)
    gruppen = [(g, _p(k, "z_" + g)) for g in _plan.ZIELGRUPPEN]
    datum = {f: (_plan._tag(kp.get(f)) or "") for f in ("von", "bis")}
    return (f'<details class="aufklapp"><summary>{e(k.t(TEXTE, "kampagne_bearbeiten"))}</summary>'
            f'<form method="post" action="{pfad(kid)}/aendern" class="editor">{_plan._csrf()}'
            + _plan._feld(k, "f_name", f'<input type="text" name="name" value="{e(str(kp.get("name") or ""))}" '
                                       f'maxlength="{_plan.NAME_MAX}" required>')
            + _plan._feld(k, "f_ziel", f'<textarea name="ziel" rows="3" maxlength="{_plan.ZIEL_MAX}">'
                                       f'{e(str(kp.get("ziel") or ""))}</textarea>')
            + _feld(k, "kernbotschaft", f'<textarea name="kernbotschaft" rows="2" maxlength="{KERN_MAX}">'
                                        f'{e(str(kp.get("kernbotschaft") or ""))}</textarea>')
            + _feld(k, "anlass", f'<input type="text" name="anlass" value="{e(str(kp.get("anlass") or ""))}" '
                                 f'maxlength="{ANLASS_MAX}">')
            + f'<fieldset class="kp-wahl"><legend>{e(k.t(TEXTE, "kanaele"))}</legend>'
            '<input type="hidden" name="kanaele_feld" value="1">'
            + "".join(_ankreuzen(f"kanal_{a}", a in kanaele, _p(k, "art_" + a)) for a in _plan.ARTEN) + '</fieldset>'
            + '<div class="zeile">' + _plan._feld(k, "f_zielgruppe", _plan._auswahl("zielgruppe", gruppen, gruppe))
            + _feld(k, "f_art_kontakt", _plan._auswahl("art", [(a, k.t(TEXTE, "kontakt_" + a)) for a in ARTEN_KONTAKT],
                                                       art)) + '</div>'
            + f'<fieldset class="kp-wahl"><legend>{e(k.t(TEXTE, "f_stufen"))}</legend>'
            f'<p class="meta">{e(k.t(TEXTE, "nur_sales"))}</p><input type="hidden" name="stufen_feld" value="1">'
            + "".join(_ankreuzen(f"stufe_{s}", s in stufen, k.t(TEXTE, STUFEN_NAMEN[s])) for s in STUFEN)
            + '</fieldset><div class="zeile">'
            + _plan._feld(k, "f_von", f'<input type="date" name="von" value="{datum["von"]}" required>')
            + _plan._feld(k, "f_bis", f'<input type="date" name="bis" value="{datum["bis"]}" required>')
            + f'</div><p><button type="submit">{e(_p(k, "speichern"))}</button></p></form></details>')


async def bauen(k: Kontext, kid: str | None = None) -> tuple[str, str]:
    """Fuer huelle.seiten_route: die Kennung kommt aus der Adresse, wenn sie nicht mitgegeben wird."""
    kid = str(k.request.path_params.get("kid", "") if kid is None else kid)
    kp = None
    if _plan._uuid_ok(kid):
        kid = str(uuid.UUID(kid))
        kp = await run_in_threadpool(daten.kampagne, str(k.firma), kid)
    if not _gehoert(kp, k.firma):
        k.request.state.kampagne_weg = True        # seite_route macht daraus 404
        raise daten.DatenFehler("abgelehnt", k.t(TEXTE, "f_weg"))
    # Seitenbezug fuer den gemeinsamen Chat, nur fuer eine gefundene Kampagne dieser Firma (kid ist kanonisch)
    k.chat = {"bereich": "plan", "kampagne": kid,
              "titel": _plan.chat_titel(kp.get("name")) or k.t(TEXTE, "titel")}
    st = str(kp.get("status") or "")
    offen = st not in VORBEI
    zahlen = None
    if kp.get("zielgruppe") == "sales":
        stufen, art = auswahl(kp)
        zahlen = await run_in_threadpool(daten.zielgruppe_zahlen, str(k.firma), stufen, art)
    k.hinweis = _p(k, "zeitraum", von=k.datum(kp.get("von")), bis=k.datum(kp.get("bis")))
    rumpf = (_meldung(k, kid) + f'<p><a href="{_plan.SEITE}">{e(k.t(TEXTE, "zurueck"))}</a></p>'
             f'<p>{_chip(k, st)}</p>' + steckbrief_html(k, kp, zahlen)
             + (entscheidung_html(k, kp, kid) if offen else "")
             + (noch_im_kalender_html(k, kp) if st == "abgesagt" else "")
             + beitraege_html(k, kp, kid, offen)
             + (neuer_beitrag_html(k, kp, kid) + bearbeiten_html(k, kp, kid) if offen else ""))
    return str(kp.get("name") or "") or k.t(TEXTE, "titel"), rumpf


_innen = huelle.seiten_route(SEITE, bauen)


async def seite_route(request: Request) -> Response:
    """GET-Seite wie jede andere (huelle.seiten_route); nur eine unbekannte, fremde oder kaputte Kennung gibt 404
    statt der allgemeinen Ablehnung."""
    antwort = await _innen(request)
    if getattr(request.state, "kampagne_weg", False):
        return _weg(huelle.sprache_von(request))
    return antwort


# --- Schreibende Wege ----------------------------------------------------------------------------

def _weg(s: str) -> Response:
    return huelle.fehlerseite(s, 404, huelle.t(s, "f_unbekannt_titel"), tx(s, "f_weg"))


def _zurueck(kid: str, ok: str = "", satz: str = "", n: int | None = None, fehler: str = "") -> RedirectResponse:
    """Zurueck auf die Seite der Kampagne, mit fester Meldung (ok, fehler) oder einem Satz (mit Marke)."""
    q: list[tuple[str, str]] = [("ok", ok)] if ok else []
    if fehler:
        q.append(("fehler", fehler))
    if n is not None:
        q.append(("n", str(n)))
    marke = _marke(kid, satz[:SATZ_MAX]) if satz else ""
    if marke:
        q += [("satz", satz[:SATZ_MAX]), ("marke", marke)]
    return RedirectResponse(pfad(kid) + ("?" + urllib.parse.urlencode(q) if q else ""), status_code=303)


def _daten_fehler(s: str, kid: str, f: daten.DatenFehler) -> Response:
    """Eine Ablehnung der API (409 oder 422, ein Satz) wird Meldung auf der Seite; sonst die Fehlerseite. Die Saetze
    aus DB_SAETZE gehen als fester Schluessel, alle anderen wie bisher mit Marke."""
    if f.art == "abgelehnt" and f.grund:
        for anfang, schluessel in DB_SAETZE.items():
            if f.grund.startswith(anfang):
                return _zurueck(kid, fehler=schluessel)
        return _zurueck(kid, satz=f.grund)
    return huelle.daten_fehlerseite(s, f)


async def _anfang(request: Request) -> tuple[Response | None, str, dict, str, str, dict]:
    """Zugang, CSRF, Firma und dass die Kampagne der Firma gehoert (sonst 404), vor jedem Schreiben."""
    fehler, s, form, firma = await huelle.formular_mit_firma(request, FORM_GRENZE)
    if fehler is not None:
        return fehler, s, form, "", "", {}
    kid = str(request.path_params.get("kid") or "")
    kp = None
    if _plan._uuid_ok(kid):
        kid = str(uuid.UUID(kid))
        try:
            kp = await run_in_threadpool(daten.kampagne, str(firma), kid)
        except daten.DatenFehler as f:
            return huelle.daten_fehlerseite(s, f), s, form, "", "", {}
    if not _gehoert(kp, firma):
        return _weg(s), s, form, "", "", {}
    return None, s, form, str(firma), kid, kp


def _text(roh, s: str, hoechstens: int, fehler: str, einzeilig: bool) -> str:
    """Wie plan._text (freiwillig), mit dem Satz dieses Moduls."""
    try:
        return _plan._text(roh, s, hoechstens, "f_notiz_laenge", False, einzeilig)
    except _plan.Abgelehnt:
        raise _plan.Abgelehnt(tx(s, fehler, max=hoechstens))


async def entscheiden(request: Request) -> Response:
    fehler, s, form, firma, kid, kp = await _anfang(request)
    if fehler is not None:
        return fehler
    wahl = str(form.get("wahl") or "")
    if wahl not in WAHLEN:
        return _zurueck(kid, satz=tx(s, "f_wahl"))
    if wahl == "ablehnen" and kp.get("status") == "abgesagt":
        return _zurueck(kid, "abgelehnt", n=0)    # zweiter Klick: schon getan, was gewollt war
    try:
        wunsch = _text(form.get("wunsch"), s, WUNSCH_MAX, "f_wunsch_laenge", False) if wahl == "neu_planen" else ""
    except _plan.Abgelehnt as f:
        return _zurueck(kid, satz=str(f))
    try:
        antwort = await run_in_threadpool(daten.kampagne_entscheiden, firma, kid, wahl, wunsch)
    except daten.DatenFehler as f:
        return _daten_fehler(s, kid, f)
    if wahl == "neu_planen":
        return _zurueck(kid, "neu_planen")
    ok, feld = ("bestaetigt", "bestaetigt") if wahl == "bestaetigen" else ("abgelehnt", "abgesagt")
    n = antwort.get(feld) if isinstance(antwort, dict) else None
    return _zurueck(kid, ok, n=n if isinstance(n, int) and not isinstance(n, bool) and n >= 0 else 0)


def aenderung_lesen(form: dict, alt: dict, s: str) -> dict:
    """Nur Felder, die das Formular enthielt und die sich aendern. Ein geleertes Textfeld leert, keine angekreuzten
    Kanaele leeren; Stufen und Art nur bei der Zielgruppe sales."""
    aus: dict = {}
    lesen = {"name": lambda r: _plan._text(r, s, _plan.NAME_MAX, "f_name_laenge", True, True),
             "ziel": lambda r: _plan._text(r, s, _plan.ZIEL_MAX, "f_ziel_laenge", False, False),
             "kernbotschaft": lambda r: _text(r, s, KERN_MAX, "f_kern_laenge", False),
             "anlass": lambda r: _text(r, s, ANLASS_MAX, "f_anlass_laenge", True)}
    for feld, lies in lesen.items():
        if form.get(feld) is not None:
            neu = lies(form[feld])
            if neu != _text_von(alt, feld):
                aus[feld] = neu
    if form.get("kanaele_feld") is not None:
        kanaele = [a for a in _plan.ARTEN if form.get(f"kanal_{a}")]
        if set(kanaele) != set(_kanaele(alt)):
            aus["kanaele"] = kanaele
    gruppe = form.get("zielgruppe")
    if gruppe is not None:
        if gruppe not in _plan.ZIELGRUPPEN:
            raise _plan.Abgelehnt(_plan.tx(s, "f_zielgruppe_ungueltig"))
        if gruppe != alt.get("zielgruppe"):
            aus["zielgruppe"] = gruppe
        if gruppe == "sales":
            alt_stufen, alt_art = auswahl(alt)
            if form.get("stufen_feld") is not None:
                stufen = [x for x in STUFEN if form.get(f"stufe_{x}")]
                if stufen != alt_stufen:
                    aus["stufen"] = stufen
            art = form.get("art")
            if art is not None:
                if art not in ARTEN_KONTAKT:
                    raise _plan.Abgelehnt(tx(s, "f_art_kontakt_ungueltig"))
                if art != alt_art:
                    aus["art"] = art
    zeit = {f: str(alt.get(f) or "")[:10] for f in ("von", "bis")}
    for f in ("von", "bis"):
        if form.get(f) is not None:
            neu = _plan._datum_form(form[f], s)
            if neu != zeit[f]:
                aus[f] = zeit[f] = neu
    if ("von" in aus or "bis" in aus) and zeit["bis"] < zeit["von"]:
        raise _plan.Abgelehnt(_plan.tx(s, "f_zeitraum"))
    return aus


async def aendern(request: Request) -> Response:
    fehler, s, form, firma, kid, kp = await _anfang(request)
    if fehler is not None:
        return fehler
    try:
        felder = aenderung_lesen(form, kp, s)
    except _plan.Abgelehnt as f:
        return _zurueck(kid, satz=str(f))
    if not felder:
        return _zurueck(kid, "unveraendert")
    try:
        await run_in_threadpool(daten.kampagne_aendern, firma, kid, felder)
    except daten.DatenFehler as f:
        return _daten_fehler(s, kid, f)
    return _zurueck(kid, "gespeichert")


async def beitrag(request: Request) -> Response:
    fehler, s, form, firma, kid, kp = await _anfang(request)
    if fehler is not None:
        return fehler
    try:
        neu = _plan.eintrag_lesen(form, s)
        von, bis = str(kp.get("von") or "")[:10], str(kp.get("bis") or "")[:10]
        if von and bis and not von <= neu["datum"] <= bis:
            raise _plan.Abgelehnt(tx(s, "f_im_zeitraum"))
    except _plan.Abgelehnt as f:
        return _zurueck(kid, satz=str(f))
    try:
        await run_in_threadpool(daten.kampagne_beitrag, firma, kid, neu["datum"], neu["art"], neu["titel"],
                                neu["notiz"])
    except daten.DatenFehler as f:
        return _daten_fehler(s, kid, f)
    return _zurueck(kid, "beitrag")
