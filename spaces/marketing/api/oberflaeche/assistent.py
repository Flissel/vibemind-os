"""Assistent zum Entwurf im Marketing-Reiter (Stufe B, Tag 6, 25.11.2026): Bitten an den Gestaltungs-Assistenten
stellen, den Verlauf lesen, eine laufende Runde stoppen und eine fertige Runde rueckgaengig machen.

- Derselbe Weg wie der Editor in Sales: eine Chat-Runde ueber chat.chat_anlegen (marketing.pult_chat_senden).
  Ausgefuehrt wird sie vom Chat-Arbeiter am PC ueber das Abo und die bestehende Modell-Tuer; hier entsteht
  kein eigener Modellaufruf und keine Budgetzeile. Laeuft der Arbeiter nicht, schliesst die Datenbank die
  Runde mit einem Hinweis ab.
- Jede Aenderung des Assistenten ist eine neue Fassung; Sperren (eine laufende Runde, Basis = neueste) setzt
  die Datenbank durch. Versendet wird hier nichts.
- Ohne Skript: der Verlauf aktualisiert sich beim Neuladen der Seite.

Chat-Leiste (M2, 29.11.2026): das gemeinsame Chatfenster <vm-chat> (spaces/coding/seite/vm-chat.js, dieselbe
Datei, keine Kopie) als Leiste rechts, live, ueber denselben Chat-Arbeiter. Faeden je Platz (FAEDEN): der
Editor hat seinen Assistenten im Editor selbst (editor.py), die Leiste spricht mit dem Marken-Assistenten.
Lesen und vorschlagen: die Bitte wird eine Runde des Assistenten, Aenderungen am Profil kommen als Vorschlag
(uebernehmen oder verwerfen auf der Seite). Befehle (wie das Anlegen einer Marke) nimmt die Leiste nicht an.
Skript laeuft nur auf Seiten mit Leiste (Kontext.skript).

Faden Allgemein (CM1, 01.12.2026): auf jeder Seite ohne eigene Leiste (huelle.mit_leiste) spricht die Leiste mit
dem Marketing-Assistenten ohne Entwurf und ohne Markenprofil. Er liest Kampagnenplan, Reels, Podcast-Folgen und
Werkbank der gewaehlten Firma, antwortet und schlaegt vor; er aendert nichts. Derselbe Chat-Arbeiter (eigener Faden,
Abo), dieselbe Datenbank (Art 'allgemein' der Marken-Auftraege, Migration 103)."""
from __future__ import annotations

import hmac
import json
import urllib.parse
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import daten, huelle
from spaces.marketing.api.oberflaeche.huelle import Kontext, e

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
        "leiste_allgemein": "Marketing-Assistent",
        "leiste_allgemein_leer": "Frag den Assistenten nach Plan, Reels, Podcast und langen Videos: was ansteht, "
                                 "was fehlt, was als Nächstes passt. Er liest und schlägt vor, ändern tut er nichts.",
        "f_befehl_allgemein": "Befehle gehen hier nicht. Der Assistent liest und schlägt vor, er ändert nichts.",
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
        "leiste_allgemein": "Marketing assistant",
        "leiste_allgemein_leer": "Ask the assistant about the plan, reels, podcast and long videos: what is due, "
                                 "what is missing, what fits next. It reads and suggests; it changes nothing.",
        "f_befehl_allgemein": "Commands do not work here. The assistant reads and suggests; it changes nothing.",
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

# --- Chat-Leiste (M2) ---------------------------------------------------------------------------

VM_CHAT = Path(__file__).resolve().parents[3] / "coding" / "seite" / "vm-chat.js"
LEISTE_JS = Path(__file__).resolve().parent / "chat_leiste.js"
SKRIPTE = {"vm-chat.js": VM_CHAT, "leiste.js": LEISTE_JS}
LEISTE_PFAD = f"{huelle.PFAD}/chat"
FAEDEN = ("marke", "allgemein")   # Editor: Assistent im Editor selbst; allgemein: CM1 (eigener Platz im Arbeiter)
SEITEN = ("newsletter", "entwuerfe", "vorlagen", "plan", "reels", "podcast", "werkbank")   # Hinweis fuer allgemein
LEISTE_VERLAUF_MAX = 20
LEISTE_KOERPER_MAX = 8 * 1024


def leiste(k: Kontext, faden: str, einrichtung: str | None = None, seite: str | None = None) -> str:
    """Leiste mit <vm-chat> fuer einen Faden; setzt k.skript (die Seite erlaubt dann Skript von hier).
    Fehlt vm-chat.js (schlanker Checkout ohne spaces/coding), bleibt die Seite ohne Leiste und ohne Skript.
    seite (nur allgemein): Menuepunkt, auf dem die Leiste steht - geht als Hinweis mit jeder Bitte."""
    if not VM_CHAT.is_file():
        return ""
    k.skript = True
    titel = k.t(TEXTE, "leiste_" + faden)
    # M3: in einer Einrichtung spricht die Leiste mit dem Assistenten der neuen Marke
    frage = "?einrichtung=" + urllib.parse.quote(einrichtung, safe="") if einrichtung else ""
    senden = frage or ("?seite=" + seite if faden == "allgemein" and seite in SEITEN else "")
    return (f'<aside class="chat-leiste" aria-label="{e(titel)}">'
            f'<vm-chat titel="{e(titel)}" leer="{e(k.t(TEXTE, "leiste_" + faden + "_leer"))}" '
            f'platzhalter="{e(k.t(TEXTE, "leiste_platzhalter"))}" data-stand="{e(LEISTE_PFAD + "/" + faden + ".json" + frage)}" '
            f'data-senden="{e(LEISTE_PFAD + "/" + faden + senden)}" data-csrf="{e(huelle.csrf_marke())}"></vm-chat></aside>'
            f'<script src="{LEISTE_PFAD}/vm-chat.js" defer></script>'
            f'<script src="{LEISTE_PFAD}/leiste.js" defer></script>')


def _json(werte: dict, status: int = 200) -> JSONResponse:
    return JSONResponse(werte, status_code=status, headers={"Cache-Control": "no-store",
                                                           "X-Content-Type-Options": "nosniff"})


async def skript(request: Request) -> Response:
    """vm-chat.js und leiste.js, hinter dem Schluessel; sonst nichts."""
    if huelle.schluessel_pruefen(request) is not None:
        return Response("Nicht angemeldet", status_code=401, media_type="text/plain")
    pfad = SKRIPTE.get(str(request.path_params.get("datei", "")))
    if pfad is None or not pfad.is_file():
        return Response("Nicht gefunden", status_code=404, media_type="text/plain")
    return FileResponse(pfad, media_type="text/javascript; charset=utf-8",
                        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"})


async def _firma(request: Request, s: str, einrichtung_erlaubt: bool = True
                 ) -> tuple[str | None, JSONResponse | None]:
    try:
        firmen = await run_in_threadpool(daten.firmen)
    except daten.DatenFehler:
        return None, _json({"grund": tx(s, "f_nicht_lesbar")}, 503)
    # allgemein: nur aktive Firmen, nie eine laufende Einrichtung
    einrichtung = str(request.query_params.get("einrichtung") or "") if einrichtung_erlaubt else ""
    if einrichtung:
        # Nur eine laufende Einrichtung; das Cookie bleibt bei den aktiven Firmen
        try:
            offen = await run_in_threadpool(daten.einrichtungen)
        except daten.DatenFehler:
            return None, _json({"grund": tx(s, "f_nicht_lesbar")}, 503)
        if any(x["id"] == einrichtung for x in offen):
            return einrichtung, None
        return None, _json({"grund": tx(s, "f_einrichtung")}, 422)
    firma = huelle.firma_waehlen(request.cookies.get(huelle.COOKIE_FIRMA), firmen)
    return (firma, None) if firma else (None, _json({"grund": tx(s, "f_firma")}, 422))


def _paar(z: dict) -> dict:
    roh = z.get("hinweise")
    hinweise = [h for h in roh if isinstance(h, str)] if isinstance(roh, list) else []
    text = "\n".join([str(z.get("antwort") or "").strip(), *hinweise]).strip()
    return {"id": str(z.get("id") or ""), "satz": str(z.get("nachricht") or ""), "text": text,
            "status": str(z.get("status") or "")}


async def leiste_stand(request: Request) -> Response:
    """GET /oberflaeche/chat/{faden}.json: Verlauf des Fadens fuer die gewaehlte Firma (nur lesen)."""
    s = huelle.sprache_von(request)
    status = huelle.schluessel_pruefen(request)
    if status is not None:
        return _json({"grund": ""}, status)
    faden = request.path_params.get("faden")
    if faden not in FAEDEN:
        return _json({"grund": tx(s, "f_faden")}, 404)
    firma, fehler = await _firma(request, s, einrichtung_erlaubt=faden == "marke")
    if fehler is not None:
        return fehler
    try:
        d = await run_in_threadpool(daten.allgemein if faden == "allgemein" else daten.marke, firma)
    except daten.DatenFehler:
        return _json({"grund": tx(s, "f_nicht_lesbar")}, 503)
    if faden == "allgemein":
        runden = [z for z in d.get("verlauf") or [] if isinstance(z, dict)]
    else:
        runden = [z for z in d.get("auftraege") or [] if isinstance(z, dict) and z.get("art") == "chat"]
    return _json({"verlauf": [_paar(z) for z in runden[-LEISTE_VERLAUF_MAX:]], "laeuft": bool(d.get("laeuft"))})


async def leiste_senden(request: Request) -> Response:
    """POST /oberflaeche/chat/{faden}: Bitte an den Assistenten (X-CSRF, JSON {nachricht}). Versendet nichts."""
    s = huelle.sprache_von(request)
    status = huelle.schluessel_pruefen(request)
    if status is not None:
        return _json({"grund": ""}, status)
    marke, erwartet = request.headers.get("x-csrf", ""), huelle.csrf_marke()
    if ((request.headers.get("sec-fetch-site") or "").lower() == "cross-site" or not erwartet or not marke
            or not hmac.compare_digest(marke.encode("utf-8", errors="replace"), erwartet.encode())):
        return _json({"grund": huelle.t(s, "f_csrf_text")}, 403)
    faden = request.path_params.get("faden")
    if faden not in FAEDEN:
        return _json({"grund": tx(s, "f_faden")}, 404)
    roh = await request.body()
    try:
        body = json.loads(roh) if len(roh) <= LEISTE_KOERPER_MAX else None
    except (ValueError, UnicodeDecodeError):
        body = None
    nachricht = str(body.get("nachricht") or "").replace("\r\n", "\n").strip() if isinstance(body, dict) else ""
    if not nachricht:
        return _json({"grund": tx(s, "f_leer")}, 422)
    if len(nachricht) > NACHRICHT_MAX:
        return _json({"grund": tx(s, "f_zu_lang", max=NACHRICHT_MAX)}, 422)
    if nachricht.startswith("/"):
        return _json({"grund": tx(s, "f_befehl_allgemein" if faden == "allgemein" else "f_befehl")}, 422)
    firma, fehler = await _firma(request, s, einrichtung_erlaubt=faden == "marke")
    if fehler is not None:
        return fehler
    seite = str(request.query_params.get("seite") or "")
    try:
        if faden == "allgemein":
            auftrag = await run_in_threadpool(daten.allgemein_chat, firma, nachricht,
                                              seite if seite in SEITEN else "")
        else:
            auftrag = await run_in_threadpool(daten.marke_chat, firma, nachricht)
    except daten.DatenFehler as f:
        abgelehnt = f.art == "abgelehnt"
        return _json({"grund": f.grund if abgelehnt else tx(s, "f_nicht_lesbar")}, 422 if abgelehnt else 503)
    return _json({"auftrag": auftrag})
