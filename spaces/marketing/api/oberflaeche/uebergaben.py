"""Uebergaben aus Rowboat im Marketing-Reiter (Betreiber-Entscheid K13, 26.11.2026).

Rowboat bereitet Videokonzepte zur Uebergabe vor; der Auftrag entsteht erst mit dem verbindlichen Ja des
Betreibers. Hier stehen die Liste und Ja/Nein am PC. Die Regeln bleiben in sales-claw (ui_uebergaben_api,
video_uebergabe.bestaetigen: Anspruch, gemeinsamer Pruefer, Firma, Auftragsbuch mit Tagesgrenze in EINER
Transaktion); diese Seite fragt dort nur an. Der Werkbank-Abschnitt in Sales bleibt der Handy-Weg.

- Verbindung: SALES_UEBERGABE_URL (Adresse der Sales-Oberflaeche) und SALES_UEBERGABE_KEY (Bearer-Schluessel der
  Herkunft marketing-uebergabe). Fehlt eins, sagt die Seite "nicht eingerichtet" und tut nichts. Der Schluessel
  verlaesst die API nie.
- Ja legt einen Videoauftrag an und kostet: es steht hinter demselben Kosten-Schalter wie Bestellen
  (MARKETING_BESTELLEN, Vorgabe aus). Nein loest nichts aus und geht immer.
- Entschieden wird nur, was die Seite selbst gezeigt hat: vor Ja/Nein wird die Liste neu gelesen; die
  Uebergabe muss offen sein und der Laden zur gewaehlten Firma gehoeren.
Gesendet wird nichts."""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from fastapi import Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import bestellen, huelle
from spaces.marketing.api.oberflaeche.huelle import PFAD, Kontext, e

SEITE = f"{PFAD}/uebergaben"
URL_ENV, KEY_ENV = "SALES_UEBERGABE_URL", "SALES_UEBERGABE_KEY"
API = "/api/uebergaben"
ZEIT_S = 30                  # das Ja wartet in Sales ggf. auf die Zeilensperre eines zweiten Klicks
ANTWORT_MAX = 2 * 1024 * 1024
_UID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_ACHT = re.compile(r"^[0-9a-f]{8}$")

TEXTE = {
    "de": {
        "titel": "Übergaben aus Rowboat",
        "erklaerung": "Rowboat hat diese Videokonzepte vorbereitet. Ein Auftrag entsteht erst mit deinem Ja; "
                      "am Handy geht das weiter in Sales.",
        "nicht_eingerichtet": "Die Verbindung zu Sales ist hier noch nicht eingerichtet.",
        "nicht_lesbar": "Die Übergaben lassen sich gerade nicht abrufen.",
        "andere_firma": "Die Übergaben dieses Ladens gehören zur Firma „{firma}“. Wähle oben diese Firma.",
        "leer": "Keine offene Übergabe.",
        "vorgang": "Vorgang {v}",
        "eingegangen": "eingegangen {d}",
        "umfang": "{m} Minuten · {st} Stufen · {sz} Szenen",
        "firma": "Firma",
        "konzept": "Konzept",
        "datei": "Datei",
        "konzept_auftrag": "Im Konzept eingetragener Auftrag: {a}",
        "frueher": "Dieses Konzept wurde schon einmal übergeben (Auftrag {a}).",
        "doppelt": "Es gibt eine weitere offene Übergabe für diese Datei – bitte vergleichen.",
        "modell": "Was im Konzept steht, geht an das Videomodell und kann im Video landen.",
        "zielgruppe": "Zielgruppe", "hook": "Hook", "kernaussage": "Kernaussage", "abschluss": "Abschluss",
        "stufen": "Stufen und Szenen",
        "notiz": "Notiz",
        "ja": "Ja, übergeben",
        "nein": "Nein",
        "ok": "Übergeben: Auftrag {a} ist angelegt. Er steht unter „Lange Videos“.",
        "verworfen": "Die Übergabe ist verworfen. Es wurde kein Auftrag angelegt.",
        "f_fehlt": "Diese Übergabe ist hier nicht (mehr) offen.",
        "f_aus": "Bestellen ist ausgeschaltet (Kosten-Schalter); das Ja ist gesperrt.",
        "f_unklar": "Ob der Auftrag angelegt wurde, ist unklar. Bitte unter „Lange Videos“ nachsehen.",
        "f_titel": "Nicht möglich",
    },
    "en": {
        "titel": "Handovers from Rowboat",
        "erklaerung": "Rowboat prepared these video concepts. A job is only created when you say yes; "
                      "on the phone this still works in Sales.",
        "nicht_eingerichtet": "The connection to Sales isn't set up here yet.",
        "nicht_lesbar": "The handovers aren't available right now.",
        "andere_firma": "This shop's handovers belong to the company “{firma}”. Choose that company above.",
        "leer": "No open handover.",
        "vorgang": "Handover {v}",
        "eingegangen": "received {d}",
        "umfang": "{m} minutes · {st} stages · {sz} scenes",
        "firma": "Company",
        "konzept": "Concept",
        "datei": "File",
        "konzept_auftrag": "Job named in the concept: {a}",
        "frueher": "This concept was handed over before (job {a}).",
        "doppelt": "There is another open handover for this file – please compare.",
        "modell": "Everything in the concept goes to the video model and may end up in the video.",
        "zielgruppe": "Audience", "hook": "Hook", "kernaussage": "Key message", "abschluss": "Closing",
        "stufen": "Stages and scenes",
        "notiz": "Note",
        "ja": "Yes, hand over",
        "nein": "No",
        "ok": "Handed over: job {a} has been created. It is listed under “Long videos”.",
        "verworfen": "The handover was discarded. No job was created.",
        "f_fehlt": "This handover is no longer open here.",
        "f_aus": "Ordering is switched off (cost switch); yes is locked.",
        "f_unklar": "It's unclear whether the job was created. Please check under “Long videos”.",
        "f_titel": "Not possible",
    },
}


class SalesFehler(Exception):
    """art: nicht_eingerichtet | nicht_erreichbar | antwort (status, satz, ergebnis aus der Sales-Antwort)."""

    def __init__(self, art: str, status: int = 0, satz: str = "", ergebnis: str = ""):
        super().__init__(art)
        self.art, self.status, self.satz, self.ergebnis = art, status, satz, ergebnis


def eingerichtet() -> bool:
    url = os.environ.get(URL_ENV, "").strip()
    return url.startswith(("https://", "http://")) and bool(os.environ.get(KEY_ENV, "").strip())


def _sales(methode: str, pfad: str, rumpf: dict | None = None) -> tuple[int, dict]:
    """Der einzige Netzgriff dieser Seite (Tests ersetzen ihn): -> (Status, JSON). Keine Umleitungen folgen;
    der Schluessel steht nur im Kopf dieser Anfrage."""
    if not eingerichtet():
        raise SalesFehler("nicht_eingerichtet")

    class _KeineUmleitung(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):  # noqa: D102
            return None

    daten = None if rumpf is None else json.dumps(rumpf).encode("utf-8")
    anfrage = urllib.request.Request(os.environ[URL_ENV].strip().rstrip("/") + pfad, data=daten, method=methode,
                                     headers={"Authorization": "Bearer " + os.environ[KEY_ENV].strip(),
                                              "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.build_opener(_KeineUmleitung).open(anfrage, timeout=ZEIT_S) as r:
            status, roh = r.status, r.read(ANTWORT_MAX + 1)
    except urllib.error.HTTPError as f:
        status, roh = f.code, f.read(ANTWORT_MAX + 1)
    except (urllib.error.URLError, OSError, ValueError):
        raise SalesFehler("nicht_erreichbar") from None
    try:
        antwort = json.loads(roh.decode("utf-8")) if len(roh) <= ANTWORT_MAX else None
    except (ValueError, UnicodeDecodeError):
        antwort = None
    if not isinstance(antwort, dict):
        raise SalesFehler("nicht_erreichbar", status)
    return status, antwort


def offene() -> tuple[str, list[dict]]:
    """-> (Mandant des Ladens, offene Uebergaben). SalesFehler bei jedem anderen Ausgang als 200."""
    status, d = _sales("GET", API)
    if status != 200 or not isinstance(d.get("uebergaben"), list):
        raise SalesFehler("antwort", status, str(d.get("fehler") or ""))
    return str(d.get("mandant") or ""), [u for u in d["uebergaben"] if isinstance(u, dict)]


def _text(wert) -> str:
    return wert if isinstance(wert, str) else ""


def karte(k: Kontext, u: dict, ja_an: bool) -> str:
    uid = _text(u.get("id"))
    if not _UID.fullmatch(uid):
        return ""
    stufen = [s for s in (u.get("stufen") if isinstance(u.get("stufen"), list) else []) if isinstance(s, dict)]
    szenen = sum(len([x for x in (s.get("szenen") if isinstance(s.get("szenen"), list) else [])
                      if isinstance(x, dict)]) for s in stufen)
    minuten = u.get("minuten") if isinstance(u.get("minuten"), (int, float)) and not isinstance(u.get("minuten"), bool) else ""
    datei = " · ".join(f"{e(k.t(TEXTE, titel))}: {e(_text(u.get(feld)))}"
                       for titel, feld in (("konzept", "name"), ("datei", "pfad")) if _text(u.get(feld)))
    teile = [f'<article class="karte" id="u-{e(uid[:8])}">',
             f'<h3>{e(_text(u.get("thema")))}</h3>',
             f'<p class="meta">{e(k.t(TEXTE, "vorgang", v=uid[:8]))} · '
             f'{e(k.t(TEXTE, "eingegangen", d=k.datum(u.get("erstellt_am"))))} · '
             f'{e(k.t(TEXTE, "umfang", m=minuten, st=len(stufen), sz=szenen))}</p>']
    if _text(u.get("firma")):
        teile.append(f'<p class="meta">{e(k.t(TEXTE, "firma"))}: {e(_text(u.get("firma")))}</p>')
    if datei:
        teile.append(f'<p class="meta">{datei}</p>')
    if _ACHT.fullmatch(_text(u.get("konzept_auftrag"))):
        teile.append(f'<p class="meta">{e(k.t(TEXTE, "konzept_auftrag", a=u["konzept_auftrag"]))}</p>')
    if u.get("doppelt") is True:
        teile.append(f'<p class="fehler">{e(k.t(TEXTE, "doppelt"))}</p>')
    if _ACHT.fullmatch(_text(u.get("frueher_auftrag"))):
        teile.append(f'<p class="hinweis">{e(k.t(TEXTE, "frueher", a=u["frueher_auftrag"]))}</p>')
    teile.append(f'<p class="hinweis">{e(k.t(TEXTE, "modell"))}</p>')
    for feld in ("zielgruppe", "hook", "kernaussage", "abschluss"):
        teile.append(f'<p class="text"><b>{e(k.t(TEXTE, feld))}:</b> {e(_text(u.get(feld)))}</p>')
    voll = []
    for s in stufen:
        punkte = "".join(
            f'<li>{e(_text(x.get("kurz")))} <span class="meta">({e(_text(x.get("bildart")))})</span>'
            + (f' <span class="meta">{e(k.t(TEXTE, "notiz"))}: {e(_text(x.get("notiz")))}</span>'
               if _text(x.get("notiz")) else "") + "</li>"
            for x in (s.get("szenen") if isinstance(s.get("szenen"), list) else []) if isinstance(x, dict))
        voll.append(f'<h4>{e(_text(s.get("name")))}</h4><ul>{punkte}</ul>')
    teile.append(f'<details class="aufklapp"><summary>{e(k.t(TEXTE, "stufen"))}</summary>{"".join(voll)}</details>')
    if _text(u.get("fehler")):
        teile.append(f'<p class="fehler">{e(_text(u.get("fehler")))}</p>')

    def knopf(aktion: str, gesperrt: bool) -> str:
        return (f'<form method="post" action="{SEITE}/{aktion}" class="aktion">{bestellen._csrf()}'
                f'<input type="hidden" name="id" value="{e(uid)}">'
                f'<button type="submit"{" disabled" if gesperrt else ""}>{e(k.t(TEXTE, aktion))}</button></form>')
    sperre = "" if ja_an else f'<p class="meta">{e(k.t(TEXTE, "f_aus"))}</p>'
    teile.append(f'{sperre}<div class="aktionen">{knopf("ja", not ja_an)}{knopf("nein", False)}</div></article>')
    return "".join(teile)


def meldung(k: Kontext) -> str:
    q = k.request.query_params
    if q.get("u") == "ok" and _ACHT.fullmatch(q.get("a", "")):
        return f'<p class="erfolg">{e(k.t(TEXTE, "ok", a=q["a"]))}</p>'
    if q.get("u") == "verworfen":
        return f'<p class="erfolg">{e(k.t(TEXTE, "verworfen"))}</p>'
    return ""


async def bauen(k: Kontext) -> tuple[str, str]:
    kopf = meldung(k) + f'<p class="meta">{e(k.t(TEXTE, "erklaerung"))}</p>'
    if not eingerichtet():
        return k.t(TEXTE, "titel"), kopf + f'<p class="leer">{e(k.t(TEXTE, "nicht_eingerichtet"))}</p>'
    try:
        mandant, liste = await run_in_threadpool(offene)
    except SalesFehler:
        return k.t(TEXTE, "titel"), kopf + f'<p class="fehler">{e(k.t(TEXTE, "nicht_lesbar"))}</p>'
    if mandant != k.firma:
        if not liste:
            return k.t(TEXTE, "titel"), kopf + f'<p class="leer">{e(k.t(TEXTE, "leer"))}</p>'
        return k.t(TEXTE, "titel"), kopf + f'<p class="hinweis">{e(k.t(TEXTE, "andere_firma", firma=mandant))}</p>'
    karten = "".join(karte(k, u, bestellen.an()) for u in liste)
    return k.t(TEXTE, "titel"), kopf + (karten or f'<p class="leer">{e(k.t(TEXTE, "leer"))}</p>')


async def _entscheiden(request: Request, aktion: str) -> Response:
    fehler, s, form, firma = await huelle.formular_mit_firma(request)
    if fehler is not None:
        return fehler
    uid = str(form.get("id") or "")
    if not _UID.fullmatch(uid):
        return huelle.abgelehnt(s, huelle._sprache.text(TEXTE, s, "f_fehlt"))
    if aktion == "ja" and not bestellen.an():
        return huelle.abgelehnt(s, huelle._sprache.text(TEXTE, s, "f_aus"))
    if not eingerichtet():
        return huelle.abgelehnt(s, huelle._sprache.text(TEXTE, s, "nicht_eingerichtet"))
    unklar = huelle._sprache.text(TEXTE, s, "f_unklar" if aktion == "ja" else "nicht_lesbar")
    try:
        mandant, liste = await run_in_threadpool(offene)
    except SalesFehler:
        return huelle.fehlerseite(s, 503, huelle._sprache.text(TEXTE, s, "f_titel"),
                                  huelle._sprache.text(TEXTE, s, "nicht_lesbar"))
    if mandant != firma or uid not in {_text(u.get("id")) for u in liste}:
        return huelle.abgelehnt(s, huelle._sprache.text(TEXTE, s, "f_fehlt"))
    try:
        status, d = await run_in_threadpool(_sales, "POST", f"{API}/{aktion}", {"id": uid})
    except SalesFehler:
        return huelle.fehlerseite(s, 503, huelle._sprache.text(TEXTE, s, "f_titel"), unklar)
    if status == 200 and aktion == "ja" and _ACHT.fullmatch(_text(d.get("auftrag"))):
        return RedirectResponse(f"{SEITE}?{urllib.parse.urlencode({'u': 'ok', 'a': d['auftrag']})}", status_code=303)
    if status == 200 and aktion == "nein" and d.get("ergebnis") == "verworfen":
        return RedirectResponse(f"{SEITE}?u=verworfen", status_code=303)
    if status in (404, 409) and _text(d.get("fehler")):
        return huelle.abgelehnt(s, _text(d["fehler"]))
    return huelle.fehlerseite(s, 503, huelle._sprache.text(TEXTE, s, "f_titel"), unklar)


async def ja(request: Request) -> Response:
    return await _entscheiden(request, "ja")


async def nein(request: Request) -> Response:
    return await _entscheiden(request, "nein")
