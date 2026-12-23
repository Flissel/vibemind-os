"""Assistent zum Entwurf im Marketing-Reiter (Stufe B, Tag 6, 25.11.2026): Bitten an den Gestaltungs-Assistenten
stellen, den Verlauf lesen, eine laufende Runde stoppen und eine fertige Runde rueckgaengig machen.

- Derselbe Weg wie der Editor in Sales: eine Chat-Runde ueber chat.chat_anlegen (marketing.pult_chat_senden).
  Ausgefuehrt wird sie vom Chat-Arbeiter am PC ueber das Abo und die bestehende Modell-Tuer; hier entsteht
  kein eigener Modellaufruf und keine Budgetzeile. Laeuft der Arbeiter nicht, schliesst die Datenbank die
  Runde mit einem Hinweis ab.
- Jede Aenderung des Assistenten ist eine neue Fassung; Sperren (eine laufende Runde, Basis = neueste) setzt
  die Datenbank durch. Versendet wird hier nichts.
- Ohne Skript: der Verlauf aktualisiert sich beim Neuladen der Seite.

Gemeinsame Chat-Leiste (08.12.2026, Stufe 1; vorher M2 nur auf der Markenseite): das gemeinsame Chatfenster
<vm-chat> (spaces/coding/seite/vm-chat.js, dieselbe Datei, keine Kopie) als Leiste rechts auf jeder Seite mit
Firma (huelle.seite ruft leiste_fuer), ein Verlauf je Firma (daten.chat_verlauf). Die Seite gibt ihren Bezug mit
(Kontext.chat, sonst der Bereich des Menuepunkts); eine Bitte geht ueber den Verteiler (daten.chat_bitte) an den
passenden Bereich. Beim Bauen der Seite wird nichts gelesen: den Verlauf holt der Browser von /oberflaeche/chat.json.
Die Firma kommt immer aus dem Cookie, nie aus dem Koerper. Befehle nimmt die Leiste nicht an. Der Newsletter-Editor
bleibt bis Stufe 3 ohne Leiste (OHNE_LEISTE). Skript laeuft nur auf Seiten mit Leiste (Kontext.skript).
Stufe 2 (09.12.2026): eine wartende oder laufende Bitte laesst sich aus der Leiste stoppen (stoppen_leiste)."""
from __future__ import annotations

import hmac
import json
import logging
import urllib.parse
import uuid
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import daten, huelle
from spaces.marketing.api.oberflaeche.huelle import Kontext, e
from spaces.marketing.chat import bereiche, verteiler

log = logging.getLogger(__name__)

NACHRICHT_MAX = 2000           # wie chat.NACHRICHT_MAX
VERLAUF_MAX = 10
LAUFEND = ("offen", "in_arbeit")
STOPP_ARTEN = ("behalten", "verwerfen")

TEXTE = {
    "de": {
        "titel": "Assistent",
        "hinweis": "Bitte den Assistenten, den Entwurf zu ändern. Jede Änderung wird eine neue Fassung, die du "
                   "rückgängig machen kannst. Er arbeitet am PC über das Abo; versendet wird nichts.",
        "bitte": "Deine Bitte",
        "senden": "Bitte senden",
        "laeuft": "Der Assistent arbeitet gerade. Lade die Seite neu, um den Stand zu sehen.",
        "neu_laden": "Neu laden",
        "stopp_behalten": "Stoppen und Zwischenstand behalten",
        "stopp_verwerfen": "Stoppen und verwerfen",
        "rueckgaengig": "Diese Änderung rückgängig machen",
        "leer": "Noch keine Bitten an den Assistenten.",
        "nicht_lesbar": "Der Verlauf des Assistenten ist gerade nicht lesbar.",
        "status_offen": "wartet auf den Assistenten",
        "status_wartet": "in der Warteschlange",
        "status_in_arbeit": "in Arbeit",
        "status_fertig": "fertig",
        "status_fehler": "nicht geklappt",
        "status_anders": "Status: {status}",
        "fassung": "Fassung {vorher} → {nachher}",
        "f_leer": "Ohne Bitte kein Auftrag.",
        "f_zu_lang": "Die Bitte ist zu lang (höchstens {max} Zeichen).",
        "f_auftrag": "Unbekannte Runde. Bitte die Seite neu laden.",
        "f_art": "Unbekannte Wahl beim Stoppen.",
        "f_entwurf": "Den Assistenten kannst du nur bei einem Entwurf in Arbeit fragen.",
        "leiste_marke": "Marken-Assistent",
        "leiste_marke_leer": "Frag den Marken-Assistenten: Farben, Schriften, Stimme, Abschnitte. Was er ändern "
                             "will, kommt als Vorschlag oben auf diese Seite.",
        "leiste_platzhalter": "Deine Bitte …",
        "f_befehl": "Befehle gehen in der Leiste nicht. Eine neue Marke legst du vorerst in Sales an.",
        "f_faden": "Unbekannter Faden.",
        "f_firma": "Keine Firma gewählt.",
        "f_einrichtung": "Diese Einrichtung läuft nicht mehr. Bitte die Seite neu laden.",
        "leiste_einrichtung": "Einrichtungs-Assistent",
        "leiste_einrichtung_leer": "Der Assistent führt Schritt für Schritt durch die neue Marke: Name, "
                                   "Rechtsangaben, Farben, Logo, Stimme. Antworte ihm hier.",
        "f_nicht_lesbar": "Der Verlauf ist gerade nicht lesbar.",
        "hier": "Hier: {ort}",
        "leiste_titel": "Marketing-Chat",
        "leiste_leer": "Sag, was du brauchst. Ich arbeite mit dem, was auf dieser Seite offen ist, und gebe an den "
                       "passenden Bereich weiter.",
        "ansehen": "In {bereich} ansehen",
        "wartet": "In der Warteschlange.",
        "einklappen": "Chat einklappen",
        "ausklappen": "Chat ausklappen",
        "f_bezug": "Der Bezug dieser Seite passt nicht. Bitte die Seite neu laden.",
        "js_nicht_lesbar": "Der Verlauf lässt sich gerade nicht laden.",
        "js_nicht_angekommen": "Die Bitte ist nicht angekommen. Bitte noch einmal senden.",
        "stoppen": "Stoppen",
        "f_stoppen": "Stoppen hat gerade nicht geklappt. Bitte noch einmal versuchen.",
        "merkzettel": "Merkzettel",
    },
    "en": {
        "titel": "Assistant",
        "hinweis": "Ask the assistant to change the draft. Every change becomes a new version you can undo. It "
                   "works on the PC through the subscription; nothing is sent.",
        "bitte": "Your request",
        "senden": "Send request",
        "laeuft": "The assistant is working. Reload the page to see the progress.",
        "neu_laden": "Reload",
        "stopp_behalten": "Stop and keep the interim state",
        "stopp_verwerfen": "Stop and discard",
        "rueckgaengig": "Undo this change",
        "leer": "No requests to the assistant yet.",
        "nicht_lesbar": "The assistant's history cannot be read right now.",
        "status_offen": "waiting for the assistant",
        "status_wartet": "queued",
        "status_in_arbeit": "in progress",
        "status_fertig": "done",
        "status_fehler": "did not work",
        "status_anders": "Status: {status}",
        "fassung": "Version {vorher} → {nachher}",
        "f_leer": "No request, no job.",
        "f_zu_lang": "The request is too long (at most {max} characters).",
        "f_auftrag": "Unknown round. Please reload the page.",
        "f_art": "Unknown choice when stopping.",
        "f_entwurf": "You can only ask the assistant about a draft in progress.",
        "leiste_marke": "Brand assistant",
        "leiste_marke_leer": "Ask the brand assistant: colours, fonts, voice, sections. What it wants to change "
                             "comes as a proposal at the top of this page.",
        "leiste_platzhalter": "Your request …",
        "f_befehl": "Commands do not work in the sidebar. Create a new brand in Sales for now.",
        "f_faden": "Unknown thread.",
        "f_firma": "No company selected.",
        "f_einrichtung": "This setup is no longer running. Please reload the page.",
        "leiste_einrichtung": "Setup assistant",
        "leiste_einrichtung_leer": "The assistant walks you through the new brand step by step: name, legal "
                                   "details, colours, logo, voice. Answer it here.",
        "f_nicht_lesbar": "The history cannot be read right now.",
        "hier": "Here: {ort}",
        "leiste_titel": "Marketing chat",
        "leiste_leer": "Say what you need. I work with what is open on this page and pass it on to the right "
                       "section.",
        "ansehen": "View in {bereich}",
        "wartet": "Queued.",
        "einklappen": "Collapse chat",
        "ausklappen": "Expand chat",
        "f_bezug": "The context of this page does not fit. Please reload the page.",
        "js_nicht_lesbar": "The history cannot be loaded right now.",
        "js_nicht_angekommen": "The request did not arrive. Please send it again.",
        "stoppen": "Stop",
        "f_stoppen": "Stopping did not work just now. Please try again.",
        "merkzettel": "Notes",
    },
}


def tx(s: str, schluessel: str, **werte) -> str:
    return huelle._sprache.text(TEXTE, s, schluessel, **werte)


def _zahl(w) -> int | None:
    return w if isinstance(w, int) and not isinstance(w, bool) else None


def _status(k: Kontext, z: dict) -> str:
    st = str(z.get("status") or "")
    return k.t(TEXTE, f"status_{st}") if st in ("offen", "wartet", "in_arbeit", "fertig", "fehler") else (
        k.t(TEXTE, "status_anders", status=st))


def _csrf() -> str:
    return f'<input type="hidden" name="csrf" value="{e(huelle.csrf_marke())}">'


def eintrag(k: Kontext, z: dict, hier: str, neueste: int | None) -> str:
    teile = [_status(k, z), k.datum(z.get("erstellt_am"))]
    vorher, nachher = _zahl(z.get("fassung_vorher")), _zahl(z.get("fassung_nachher"))
    if vorher is not None and nachher is not None:
        teile.append(k.t(TEXTE, "fassung", vorher=vorher, nachher=nachher))
    antwort = str(z.get("antwort") or "")
    hinweise = [h for h in (z.get("hinweise") or []) if isinstance(h, str)] if isinstance(z.get("hinweise"), list) else []
    rumpf = (f'<p class="frage">{e(str(z.get("nachricht") or ""))}</p>'
             f'<p class="meta">{e(" · ".join(t for t in teile if t))}</p>'
             + (f'<pre>{e(antwort)}</pre>' if antwort else "")
             + ("<ul>" + "".join(f"<li>{e(h)}</li>" for h in hinweise) + "</ul>" if hinweise else ""))
    if z.get("status") == "fertig" and nachher is not None and nachher == neueste and z.get("id"):
        rumpf += (f'<form method="post" action="{e(hier)}/assistent/rueckgaengig" class="anlegen">{_csrf()}'
                  f'<input type="hidden" name="auftrag" value="{e(str(z["id"]))}">'
                  f'<button type="submit" class="leise">{e(k.t(TEXTE, "rueckgaengig"))}</button></form>')
    return f"<li>{rumpf}</li>"


async def abschnitt(k: Kontext, iid: str, hier: str) -> str:
    """Abschnitt im Editor: Verlauf, Stopp, Bitte. Fehler beim Lesen kosten nie die Seite."""
    kopf = f'<section class="assistent"><h2>{e(k.t(TEXTE, "titel"))}</h2><p class="meta">{e(k.t(TEXTE, "hinweis"))}</p>'
    try:
        stand = await run_in_threadpool(daten.chat_stand, iid)
    except daten.DatenFehler:
        return kopf + f'<p class="meta">{e(k.t(TEXTE, "nicht_lesbar"))}</p></section>'
    verlauf = [z for z in stand.get("verlauf") or [] if isinstance(z, dict) and z.get("art", "chat") == "chat"]
    neueste = _zahl(stand.get("neueste_fassung"))
    laufend = [z for z in verlauf if z.get("status") in LAUFEND]
    teile = [kopf]
    if stand.get("laeuft"):
        teile.append(f'<p class="hinweis">{e(k.t(TEXTE, "laeuft"))} <a href="{e(hier)}">'
                     f'{e(k.t(TEXTE, "neu_laden"))}</a></p>')
        if laufend and laufend[-1].get("id"):
            teile.append(f'<form method="post" action="{e(hier)}/assistent/stopp" class="anlegen">{_csrf()}'
                         f'<input type="hidden" name="auftrag" value="{e(str(laufend[-1]["id"]))}">'
                         f'<button type="submit" name="art" value="behalten" class="leise">'
                         f'{e(k.t(TEXTE, "stopp_behalten"))}</button>'
                         f'<button type="submit" name="art" value="verwerfen" class="leise">'
                         f'{e(k.t(TEXTE, "stopp_verwerfen"))}</button></form>')
    letzte = verlauf[-VERLAUF_MAX:]
    teile.append('<ol class="verlauf">' + "".join(eintrag(k, z, hier, neueste) for z in letzte) + "</ol>" if letzte
                 else f'<p class="meta">{e(k.t(TEXTE, "leer"))}</p>')
    teile.append(f'<form method="post" action="{e(hier)}/assistent" class="editor">{_csrf()}'
                 f'<label>{e(k.t(TEXTE, "bitte"))} <textarea name="nachricht" rows="3" maxlength="{NACHRICHT_MAX}">'
                 f'</textarea></label><p><button type="submit">{e(k.t(TEXTE, "senden"))}</button></p></form>')
    return "".join(teile) + "</section>"


# --- Formulare ----------------------------------------------------------------------------------

async def _vorbereiten(request: Request):
    from spaces.marketing.api.oberflaeche import entwuerfe   # im Rumpf: entwuerfe bindet diesen Abschnitt ein
    fehler, s, form, iid, _, kopf, _ = await entwuerfe._vorbereiten(request)
    if fehler is None and kopf.get("status") != "entwurf":
        fehler = huelle.abgelehnt(s, tx(s, "f_entwurf"))
    return fehler, s, form, iid, f"{entwuerfe.SEITE}/{iid}"


def _auftrag(form: dict) -> str | None:
    import uuid
    try:
        return str(uuid.UUID(str(form.get("auftrag") or "")))
    except ValueError:
        return None


async def senden(request: Request) -> Response:
    fehler, s, form, iid, hier = await _vorbereiten(request)
    if fehler is not None:
        return fehler
    nachricht = str(form.get("nachricht") or "").replace("\r\n", "\n").strip()
    if not nachricht:
        return huelle.abgelehnt(s, tx(s, "f_leer"))
    if len(nachricht) > NACHRICHT_MAX:
        return huelle.abgelehnt(s, tx(s, "f_zu_lang", max=NACHRICHT_MAX))
    try:
        await run_in_threadpool(daten.chat_senden, iid, nachricht)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    return RedirectResponse(f"{hier}?gefragt=1", status_code=303)


async def stoppen(request: Request) -> Response:
    fehler, s, form, iid, hier = await _vorbereiten(request)
    if fehler is not None:
        return fehler
    art, auftrag = str(form.get("art") or ""), _auftrag(form)
    if art not in STOPP_ARTEN:
        return huelle.abgelehnt(s, tx(s, "f_art"))
    if auftrag is None:
        return huelle.abgelehnt(s, tx(s, "f_auftrag"))
    try:
        await run_in_threadpool(daten.chat_stoppen, iid, art, auftrag)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    return RedirectResponse(f"{hier}?gestoppt=1", status_code=303)


async def rueckgaengig(request: Request) -> Response:
    fehler, s, form, iid, hier = await _vorbereiten(request)
    if fehler is not None:
        return fehler
    auftrag = _auftrag(form)
    if auftrag is None:
        return huelle.abgelehnt(s, tx(s, "f_auftrag"))
    try:
        n = await run_in_threadpool(daten.chat_rueckgaengig, iid, auftrag)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    return RedirectResponse(f"{hier}?gespeichert={n}", status_code=303)

# --- Chat-Leiste (gemeinsam, 08.12.2026) --------------------------------------------------------

VM_CHAT = Path(__file__).resolve().parents[3] / "coding" / "seite" / "vm-chat.js"
LEISTE_JS = Path(__file__).resolve().parent / "chat_leiste.js"
SKRIPTE = {"vm-chat.js": VM_CHAT, "leiste.js": LEISTE_JS}
LEISTE_PFAD = f"{huelle.PFAD}/chat"
STAND_PFAD = f"{huelle.PFAD}/chat.json"
STOPP_PFAD = f"{LEISTE_PFAD}/stoppen"     # Stufe 2: eine Bitte stoppen (in __init__ vor /chat/{faden})
STOPP_KOERPER_MAX = 1024
BITTE_ANFANG = "bitte:"                  # nur Bitten haben einen Stopp in der Leiste
# Alte Wege /chat/{faden}...: duenne Weiterleitung auf stand und senden_leiste, bis die Markenseite umgestellt ist
FAEDEN = ("marke",)
STAND_MAX = 40
LEISTE_KOERPER_MAX = 8 * 1024
COOKIE_LEISTE = "mk_chat"              # "zu" = eingeklappt (setzt das Skript der Leiste)
# Menuepunkt -> Bereich, wenn die Seite keinen eigenen Bezug setzt (Schluessel: aktiv aus SEITEN und seiten_route)
MENUE_BEREICH = {"/newsletter": "newsletter", "/entwuerfe": "newsletter", "/editor": "newsletter",
                 "/vorlagen": "newsletter", "/plan": "plan", "/marke": "marke", "/reels": "reels",
                 "/podcast": "podcast", "/werkbank": "werkbank", "/merkzettel": "merkzettel"}
# Stufe 3: der Newsletter-Editor baut sein HTML selbst und hat sein eigenes Feld; unter diesem Pfad keine Leiste
OHNE_LEISTE = ("/editor",)
LAEUFT_STATUS = ("wartet", "offen", "in_arbeit")
ABLEHNUNGEN = ("f_leer", "f_zu_lang", "f_befehl", "f_bezug")     # Gruende aus verteiler.Abgelehnt
MERKZETTEL_AKTIV = "/merkzettel"                                  # wie merkzettel.AKTIV (Seite unter huelle.PFAD)
MERKZETTEL_PFAD = huelle.PFAD + MERKZETTEL_AKTIV


def _ohne_leiste(k: Kontext, aktiv: str) -> bool:
    if aktiv in OHNE_LEISTE:
        return True
    pfad = k.request.url.path if k.request is not None else ""
    return any(pfad == huelle.PFAD + p or pfad.startswith(huelle.PFAD + p + "/") for p in OHNE_LEISTE)


def eingeklappt(k: Kontext) -> bool:
    return k.request is not None and k.request.cookies.get(COOKIE_LEISTE) == "zu"


def bezug_der_seite(k: Kontext, aktiv: str) -> dict:
    """k.chat geprueft (bereiche.bezug_pruefen), sonst der Bereich des Menuepunkts. Ein kaputter Bezug kostet nie
    die Seite: dann gilt der Menuepunkt."""
    vorgabe = {"bereich": MENUE_BEREICH.get(aktiv, "allgemein")}
    if k.chat is None:
        return vorgabe
    try:
        return bereiche.bezug_pruefen(k.chat)
    except bereiche.BezugFehler as f:
        log.warning("Seitenbezug von %s verworfen (%s)", aktiv, f)
        return vorgabe


def leiste_fuer(k: Kontext, aktiv: str) -> str:
    """HTML der Leiste fuer eine Seite mit Firma (huelle.seite) oder ""; setzt k.skript (die Seite erlaubt dann
    Skript von hier). Fehlt vm-chat.js (schlanker Checkout ohne spaces/coding), bleibt die Seite ohne Leiste und
    ohne Skript. Liest nichts: den Verlauf holt der Browser von STAND_PFAD."""
    if not VM_CHAT.is_file() or _ohne_leiste(k, aktiv):
        return ""
    k.skript = True
    merkzettel = ""
    if k.chat_einrichtung:
        # M3: in einer Einrichtung spricht die Leiste nur mit dem Assistenten der neuen Marke (Faden marke)
        frage = "?einrichtung=" + urllib.parse.quote(k.chat_einrichtung, safe="")
        bezug = {"bereich": "marke"}
        titel, leer = k.t(TEXTE, "leiste_einrichtung"), k.t(TEXTE, "leiste_einrichtung_leer")
        stand_ziel, senden_ziel = f"{LEISTE_PFAD}/marke.json{frage}", f"{LEISTE_PFAD}/marke{frage}"
    else:
        bezug = bezug_der_seite(k, aktiv)
        titel, leer = k.t(TEXTE, "hier", ort=bereiche.ort(bezug, k.sprache)), k.t(TEXTE, "leiste_leer")
        stand_ziel, senden_ziel = STAND_PFAD, LEISTE_PFAD
        # Stufe 2: unter der Leiste der Weg zum Merkzettel der Firma (nicht in einer Einrichtung: dort spricht die
        # Leiste mit der neuen Marke, der Merkzettel gehoert der gewaehlten Firma)
        hier = ' aria-current="page"' if aktiv == MERKZETTEL_AKTIV else ""
        merkzettel = (f'<a class="chat-merkzettel" href="{MERKZETTEL_PFAD}"{hier}>'
                      f'{e(k.t(TEXTE, "merkzettel"))}</a>')
    zu = eingeklappt(k)
    knopf = k.t(TEXTE, "ausklappen" if zu else "einklappen")
    return (f'<aside class="chat-leiste" aria-label="{e(k.t(TEXTE, "leiste_titel"))}">'
            f'<button type="button" class="chat-klappe" aria-expanded="{"false" if zu else "true"}" '
            f'aria-controls="mk-chat" aria-label="{e(knopf)}" title="{e(knopf)}">'
            '<span class="chat-punkt" hidden></span></button>'
            f'{k.chat_karte}<vm-chat id="mk-chat" titel="{e(titel)}" leer="{e(leer)}" '
            f'platzhalter="{e(k.t(TEXTE, "leiste_platzhalter"))}" data-stand="{e(stand_ziel)}" '
            f'data-senden="{e(senden_ziel)}" data-csrf="{e(huelle.csrf_marke())}" '
            f'data-stoppen="{e(STOPP_PFAD)}" data-t-stoppen="{e(k.t(TEXTE, "stoppen"))}" '
            f"data-bezug='{e(json.dumps(bezug, ensure_ascii=False))}' "
            f'data-t-nicht-lesbar="{e(k.t(TEXTE, "js_nicht_lesbar"))}" '
            f'data-t-nicht-angekommen="{e(k.t(TEXTE, "js_nicht_angekommen"))}" '
            f'data-t-einklappen="{e(k.t(TEXTE, "einklappen"))}" data-t-ausklappen="{e(k.t(TEXTE, "ausklappen"))}">'
            f'</vm-chat>{merkzettel}</aside>'
            f'<script src="{LEISTE_PFAD}/vm-chat.js" defer></script>'
            f'<script src="{LEISTE_PFAD}/leiste.js" defer></script>')


def leiste(k: Kontext, faden: str, einrichtung: str | None = None) -> str:
    """Alter Aufruf der Markenseite (marke.py): setzt nur den Bezug (wenn die Seite keinen gesetzt hat) und die
    laufende Einrichtung; die gemeinsame Leiste haengt huelle.seite an. Gibt immer "" zurueck."""
    if k.chat is None:
        k.chat = {"bereich": faden}
    k.chat_einrichtung = einrichtung or None
    return ""


def _json(werte: dict, status: int = 200) -> JSONResponse:
    return JSONResponse(werte, status_code=status, headers={"Cache-Control": "no-store",
                                                           "X-Content-Type-Options": "nosniff"})


async def skript(request: Request) -> Response:
    """vm-chat.js und leiste.js, hinter dem Schluessel; sonst nichts."""
    status = huelle.zugang_pruefen(request)
    if status is not None:
        status = status if status in (403, 503) else 401
        return Response(huelle.zugang_kurztext(status), status_code=status, media_type="text/plain")
    pfad = SKRIPTE.get(str(request.path_params.get("datei", "")))
    if pfad is None or not pfad.is_file():
        return Response("Nicht gefunden", status_code=404, media_type="text/plain")
    return FileResponse(pfad, media_type="text/javascript; charset=utf-8",
                        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})


async def _firma(request: Request, s: str, fehlertext: str = "f_nicht_lesbar"
                 ) -> tuple[str | None, JSONResponse | None]:
    """Firma der Anfrage (huelle.firma_der_anfrage: fest aus dem Einlass, sonst das Cookie) bzw. die laufende
    Einrichtung. fehlertext: Schluessel fuer 503 (Lesen oder Senden). Bei fester Marke nennt ?einrichtung= nur sie
    (sonst 404), und ohne aktive Zeile geht nur die laufende Einrichtung der Marke (sonst 409, wie die Formulare)."""
    wahl = await huelle.firma_der_anfrage(request)
    if isinstance(wahl, Response):
        return None, _json({"grund": tx(s, fehlertext)}, 503)
    einrichtung = str(request.query_params.get("einrichtung") or "")
    # der Chat einer laufenden Einrichtung ist ein Weg der Einrichtung (nur mit ?einrichtung=<Marke>)
    absage = huelle.fest_pruefen(s, wahl, {"einrichtung": einrichtung}, einrichtungsweg=True)
    if absage is not None:
        grund = huelle.t(s, "f_unbekannt_text" if absage.status_code == 404 else
                         "abgeschaltet" if huelle.zustand(wahl) == huelle.AUS else "einrichtung_fehlt")
        return None, _json({"grund": grund}, absage.status_code)
    if einrichtung:
        # Nur eine laufende Einrichtung; das Cookie bleibt bei den aktiven Firmen
        try:
            offen = await run_in_threadpool(daten.einrichtungen)
        except daten.DatenFehler:
            return None, _json({"grund": tx(s, fehlertext)}, 503)
        if any(x["id"] == einrichtung for x in offen):
            return einrichtung, None
        return None, _json({"grund": tx(s, "f_einrichtung")}, 422)
    firma = wahl.firma
    return (firma, None) if firma else (None, _json({"grund": tx(s, "f_firma")}, 422))


def _knopf(angelegt: object, s: str) -> dict | None:
    """Knopf "In {Bereich} ansehen" aus dem ersten Eintrag von `angelegt`; das Ziel kommt nur aus bereiche.adresse
    und bleibt unter dieser Oberflaeche. Ohne Seite zum Bereich: kein Knopf."""
    erster = angelegt[0] if isinstance(angelegt, list) and angelegt else None
    if not isinstance(erster, dict) or erster.get("bereich") not in bereiche.BEREICHE:
        return None
    bezug = erster.get("bezug") if isinstance(erster.get("bezug"), dict) else {}
    ziel = bereiche.adresse({**bezug, "bereich": erster["bereich"]})
    if ziel is None or not huelle.ziel_ok(ziel):
        return None
    return {"text": tx(s, "ansehen", bereich=bereiche.titel(erster["bereich"], s)), "ziel": ziel}


def _zeile(z: dict, s: str) -> dict:
    """Eine Zeile aus marketing.chat_verlauf in der Form der Leiste. `kann` geht als Liste von Texten durch; welcher
    Knopf daraus wird (Stopp nur bei Bitten, vor dem Knopf aus `angelegt`), entscheidet chat_leiste.js."""
    status = str(z.get("status") or "")
    antwort = str(z.get("antwort") or "").strip()
    if not antwort and status == "wartet":
        antwort = tx(s, "wartet")
    roh = z.get("hinweise")
    hinweise = [h for h in roh if isinstance(h, str)] if isinstance(roh, list) else []
    bezug = z.get("bezug") if isinstance(z.get("bezug"), dict) else {}
    kann = z.get("kann")
    return {"kennung": str(z.get("kennung") or ""), "satz": str(z.get("nachricht") or ""),
            "text": "\n".join([antwort, *hinweise]).strip(), "status": status,
            "etikett": bereiche.ort({**bezug, "bereich": z.get("bereich")}, s), "kind": bool(z.get("eltern")),
            "knopf": _knopf(z.get("angelegt"), s),
            "kann": [x for x in kann if isinstance(x, str)] if isinstance(kann, list) else []}


async def stand(request: Request) -> Response:
    """GET /oberflaeche/chat.json: der Verlauf der Firma aus dem Cookie (nur lesen), hoechstens STAND_MAX Zeilen.
    Mit ?einrichtung=<id>: nur die Chat-Runden dieser laufenden Einrichtung (daten.marke), in derselben Form."""
    s = huelle.sprache_von(request)
    status = huelle.zugang_pruefen(request)
    if status is not None:
        return _json({"grund": ""}, status)
    firma, fehler = await _firma(request, s)
    if fehler is not None:
        return fehler
    try:
        if request.query_params.get("einrichtung"):
            d = await run_in_threadpool(daten.marke, firma)
            runden = [z for z in d.get("auftraege") or [] if isinstance(z, dict) and z.get("art") == "chat"]
            zeilen = [{**z, "kennung": f"marke:{z.get('id') or ''}", "bereich": "marke", "bezug": {}}
                      for z in runden[-STAND_MAX:]]
            laeuft = bool(d.get("laeuft"))
        else:
            zeilen = (await run_in_threadpool(daten.chat_verlauf, firma, STAND_MAX))[-STAND_MAX:]
            laeuft = any(z.get("status") in LAEUFT_STATUS for z in zeilen)
    except daten.DatenFehler:
        return _json({"grund": tx(s, "f_nicht_lesbar")}, 503)
    return _json({"verlauf": [_zeile(z, s) for z in zeilen], "laeuft": laeuft})


def _csrf_kopf_ok(request: Request) -> bool:
    marke, erwartet = request.headers.get("x-csrf", ""), huelle.csrf_marke()
    return not ((request.headers.get("sec-fetch-site") or "").lower() == "cross-site" or not erwartet or not marke
                or not hmac.compare_digest(marke.encode("utf-8", errors="replace"), erwartet.encode()))


async def _roh(request: Request, grenze: int) -> bytes | None:
    """Koerper bis `grenze` Bytes, sonst None. Die Grenze wirkt schon beim Lesen: ein Content-Length darueber liest
    nichts, und der Strom wird abgebrochen, sobald er die Grenze ueberschreitet (auch ohne oder mit falschem
    Content-Length). Muster wie editor._koerper."""
    try:
        laenge = int(request.headers.get("content-length") or 0)
    except ValueError:
        laenge = 0
    if laenge > grenze:
        return None
    roh = bytearray()
    async for stueck in request.stream():
        roh += stueck
        if len(roh) > grenze:
            return None
    return bytes(roh)


async def _koerper(request: Request, grenze: int = LEISTE_KOERPER_MAX) -> dict:
    """JSON-Objekt des Koerpers oder {} (zu gross, kein JSON, kein Objekt; der Aufrufer lehnt dann als leer ab)."""
    roh = await _roh(request, grenze)
    if roh is None:
        return {}
    try:
        body = json.loads(roh)
    except (ValueError, UnicodeDecodeError):
        return {}
    return body if isinstance(body, dict) else {}


def _nachricht_grund(nachricht: str) -> str | None:
    """Vorpruefung wie im Verteiler (dort gilt sie verbindlich), damit Unsinn keine Datenbankfrage kostet."""
    if not nachricht:
        return "f_leer"
    if len(nachricht) > NACHRICHT_MAX:
        return "f_zu_lang"
    return "f_befehl" if nachricht.startswith("/") else None


def _ablehnung(s: str, grund: str) -> JSONResponse:
    text = tx(s, grund, max=NACHRICHT_MAX) if grund in ABLEHNUNGEN else huelle.t(s, "f_eingabe_titel")
    return _json({"grund": text}, 422)


def _daten_fehler(s: str, f: daten.DatenFehler) -> JSONResponse:
    """Fehler beim Senden: Grund der Datenbank (422) oder der Satz, dass die Bitte nicht angekommen ist (503)."""
    abgelehnt = f.art == "abgelehnt"
    return _json({"grund": f.grund if abgelehnt else tx(s, "js_nicht_angekommen")}, 422 if abgelehnt else 503)


async def _senden(request: Request, bezug_fest: dict | None) -> Response:
    s = huelle.sprache_von(request)
    status = huelle.zugang_pruefen(request)
    if status is not None:
        return _json({"grund": ""}, status)
    if not _csrf_kopf_ok(request):
        return _json({"grund": huelle.t(s, "f_csrf_text")}, 403)
    body = await _koerper(request)
    roh = body.get("nachricht")
    nachricht = roh.replace("\r\n", "\n").strip() if isinstance(roh, str) else ""
    grund = _nachricht_grund(nachricht)
    if grund is not None:
        return _ablehnung(s, grund)
    firma, fehler = await _firma(request, s, "js_nicht_angekommen")   # nur Cookie bzw. laufende Einrichtung
    if fehler is not None:
        return fehler
    try:
        if request.query_params.get("einrichtung"):
            # M3: in einer Einrichtung direkt an den Assistenten der neuen Marke, wie bisher
            auftrag = await run_in_threadpool(daten.marke_chat, firma, nachricht)
            return _json({"kennung": f"marke:{auftrag}"})
        bezug = bezug_fest if bezug_fest is not None else body.get("bezug")
        kennung = await run_in_threadpool(daten.chat_bitte, firma, bezug, nachricht, "leiste")
    except verteiler.Abgelehnt as a:
        return _ablehnung(s, a.grund)
    except daten.DatenFehler as f:
        return _daten_fehler(s, f)
    return _json({"kennung": kennung})


async def senden_leiste(request: Request) -> Response:
    """POST /oberflaeche/chat: Bitte aus der Leiste (X-CSRF, JSON {nachricht, bezug}, hoechstens 8 KB). Der Bezug
    wird im Verteiler geprueft; ein Feld fuer die Firma im Koerper wird nicht gelesen. Versendet nichts."""
    return await _senden(request, None)


async def _bitte_aus_formular(request: Request) -> str | None:
    """uuid aus dem Formularfeld kennung ("bitte:<uuid>", urlencodiert, genau einmal, hoechstens STOPP_KOERPER_MAX
    Bytes); sonst None. Andere Kennungen (newsletter:, marke:) haben keinen Stopp in der Leiste."""
    roh = await _roh(request, STOPP_KOERPER_MAX)
    if roh is None:
        return None
    werte = urllib.parse.parse_qs(roh.decode("utf-8", errors="replace")).get("kennung") or []
    kennung = werte[0] if len(werte) == 1 else ""
    if not kennung.startswith(BITTE_ANFANG):
        return None
    try:
        return str(uuid.UUID(kennung[len(BITTE_ANFANG):]))
    except ValueError:
        return None


async def stoppen_leiste(request: Request) -> Response:
    """POST /oberflaeche/chat/stoppen: eine wartende oder laufende Bitte der Firma aus dem Cookie stoppen (X-CSRF wie
    senden_leiste, Formularfeld kennung). Ein Feld fuer die Firma im Koerper wird nicht gelesen. Fremde oder
    unbekannte Bitte: 404. Die laufende Modellrunde endet von selbst und legt nichts mehr an. Versendet nichts."""
    s = huelle.sprache_von(request)
    status = huelle.zugang_pruefen(request)
    if status is not None:
        return _json({"grund": ""}, status)
    if not _csrf_kopf_ok(request):
        return _json({"grund": huelle.t(s, "f_csrf_text")}, 403)
    bid = await _bitte_aus_formular(request)
    if bid is None:
        return _json({"grund": tx(s, "f_auftrag")}, 422)
    firma, fehler = await _firma(request, s, "f_stoppen")
    if fehler is not None:
        return fehler
    try:
        stand_danach = await run_in_threadpool(daten.chat_bitte_stoppen, firma, bid)
    except daten.DatenFehler as f:
        if f.art == "abgelehnt":
            return _json({"grund": tx(s, "f_auftrag")}, 404)
        return _json({"grund": tx(s, "f_stoppen")}, 503)
    return _json({"status": stand_danach})


async def _alter_faden(request: Request) -> Response | None:
    """Unbekannter Faden auf einem alten Weg: 404 (nach der Zugangspruefung); sonst None."""
    if request.path_params.get("faden") in FAEDEN:
        return None
    status = huelle.zugang_pruefen(request)
    if status is not None:
        return _json({"grund": ""}, status)
    return _json({"grund": tx(huelle.sprache_von(request), "f_faden")}, 404)


async def leiste_stand(request: Request) -> Response:
    """GET /oberflaeche/chat/{faden}.json: alter Weg, duenne Weiterleitung auf stand."""
    fehler = await _alter_faden(request)
    return fehler if fehler is not None else await stand(request)


async def leiste_senden(request: Request) -> Response:
    """POST /oberflaeche/chat/{faden}: alter Weg, duenne Weiterleitung auf senden_leiste mit festem Bezug."""
    fehler = await _alter_faden(request)
    return fehler if fehler is not None else await _senden(request, {"bereich": request.path_params["faden"]})
