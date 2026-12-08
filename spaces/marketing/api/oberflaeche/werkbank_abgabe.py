"""Lange Videos (08.12.): die Abgabe der Pruefseite (werkbank_pruefen.py). Ein Formular fuer alle Szenen; erst hier
wird etwas ausgeloest, je Szene hoechstens ein Aufruf der vorhandenen Datenwege. Entwurf, Abschnitt "Abgabe":
docs/superpowers/specs/2026-12-08-lange-videos-pruefseite-design.md.

- POST /oberflaeche/werkbank/{aid}/abgabe: nur mit dem Kosten-Schalter ("Passt" loest bezahlte Clips aus,
  "Nochmal" einen Agentenlauf, ein eigener Text beides).
- POST /oberflaeche/werkbank/{aid}/wuensche: speichert nur Wuensche an wartenden Vorschlaegen; loest nichts aus und
  geht darum immer.

Ablauf: Zugang, Groesse (VOR der CSRF-Pruefung: huelle._formular leert zu grosse Formulare still), CSRF, Firma,
Schalter, dann die Daten frisch lesen (Kennungen nie aus dem Formular), alles pruefen und planen (planen: rein, ohne
HTTP), erst danach rufen. Was nicht durchgeht (inzwischen anders entschieden, Verbindung weg, hier nicht moeglich),
steht auf der Antwortseite zum Kopieren: nichts, was der Inhaber geschrieben hat, geht verloren."""
from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass, field

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import bestellen, daten, huelle, werkbank
from spaces.marketing.api.oberflaeche import werkbank_pruefen as pruefen
from spaces.marketing.api.oberflaeche.huelle import e

FORM_GRENZE = 512 * 1024          # 15 Szenen mit eigenem Text (4000) und Wunsch (2000), urlencodiert
WAHL = ("passt", "nochmal", "offen")
# Welche Wahl eine Bedienung anbietet (wie die Seite sie zeigt); alles andere kommt von einer veralteten Seite
ANGEBOT = {"urteil": WAHL, "oeffnen": ("nochmal", "offen"), "neu": ("nochmal", "offen"), "": ("offen",)}
_FELD = re.compile(r"^([uwtf])-(g|[1-9][0-9]{0,2})$")
_FASSUNG = re.compile(r"^[0-9]{0,6}$")
GLIEDERUNG = 0                    # "wo" der Gliederung; Szenen haben ihre Nummer (1..999)


class Ungueltig(ValueError):
    """Eine Angabe im Formular passt nicht: 422, und nichts wird gerufen."""


@dataclass
class Posten:
    """Was nicht durchging, zum Kopieren. grund: abgelehnt | nicht_gesendet | nicht_uebernommen."""
    wo: int
    grund: str
    wahl: str = ""
    wunsch: str = ""
    text: str = ""


@dataclass
class Handlung:
    """Ein Aufruf daten.<weg>(firma, *werte); posten zeigt ihn, falls er nicht durchgeht."""
    weg: str
    werte: tuple
    posten: Posten


@dataclass
class Plan:
    handlungen: list[Handlung] = field(default_factory=list)
    posten: list[Posten] = field(default_factory=list)       # schon ohne Aufruf nicht durchgegangen


def _tx(s: str, schluessel: str, **werte) -> str:
    return huelle._sprache.text(pruefen.TEXTE, s, schluessel, **werte)


def _ort(s: str, wo: int) -> str:
    return _tx(s, "k_gliederung") if wo == GLIEDERUNG else werkbank.tx(s, "szene", nr=wo)


def _rein(wert) -> str:
    """Zeilenenden wie im Textfeld (der Browser schickt CRLF), Rand weg."""
    return str(wert).replace("\r\n", "\n").replace("\r", "\n").strip()


def gleich(a: str, b: str) -> bool:
    """Derselbe Text bis auf Zeilenenden (CRLF/LF), Leerraum am Zeilenende und am Rand."""
    def norm(x: str) -> str:
        return "\n".join(z.rstrip() for z in _rein(x).split("\n")).strip()
    return norm(a) == norm(b)


# --- Planen (rein) -------------------------------------------------------------------------------------

def _felder(form: dict, s: str) -> dict[int, dict[str, str]]:
    """Formular -> {wo: {u, w, t?, f?}}, geprueft (Regel 3). Fremde Felder (csrf, weg) zaehlen nicht; die Gliederung
    hat nur u und w."""
    felder: dict[int, dict[str, str]] = {}
    for name, roh in form.items():
        treffer = _FELD.fullmatch(str(name))
        if not treffer:
            continue
        art, wo = treffer.group(1), GLIEDERUNG if treffer.group(2) == "g" else int(treffer.group(2))
        if wo != GLIEDERUNG or art in ("u", "w"):
            felder.setdefault(wo, {})[art] = str(roh)
    for wo in sorted(felder):
        f, ort = felder[wo], _ort(s, wo)
        if f.setdefault("u", "offen") not in WAHL or not _FASSUNG.fullmatch(f.get("f", "")):
            raise Ungueltig(_tx(s, "f_feld", wo=ort))
        f["w"] = _rein(f.get("w", ""))
        if len(f["w"]) > werkbank.WUNSCH_MAX:
            raise Ungueltig(_tx(s, "f_wunsch_lang", wo=ort, n=werkbank.WUNSCH_MAX))
        if "t" in f:
            f["t"] = _rein(f["t"])
            if len(f["t"]) > pruefen.TEXT_MAX:
                raise Ungueltig(_tx(s, "f_text_lang", wo=ort, n=pruefen.TEXT_MAX))
    return felder


def _fassung_passt(roh: str | None, frisch) -> bool:
    """Regel 5: die Fassung, die die Seite zeigte (f-{nr}), ist noch die aktuelle. Ohne Angabe: nein."""
    jetzt = werkbank._ganz(frisch)
    if roh is None:
        return False
    return jetzt is None if roh == "" else jetzt == int(roh)


def _eine(plan: Plan, s: str, aid: str, nur_wuensche: bool, wo: int, f: dict[str, str], *, art: str,
          kennung, gespeichert, frisch: bool, sprechtext: str, selbst: bool, fassung) -> None:
    """Eine Szene oder die Gliederung (Regel 4): hoechstens eine Handlung, sonst ein Posten zum Kopieren."""
    wahl, wunsch, text = f["u"], f["w"], f.get("t") or ""
    eigen = bool(text) and not gleich(text, sprechtext)          # eigener Text, anders als der gespeicherte
    neuer_wunsch = bool(wunsch) and wunsch != _rein(gespeichert or "")
    if not (eigen or neuer_wunsch or (wahl != "offen" and not nur_wuensche)):
        return                                                    # nichts zu tun: nichts pruefen
    posten = Posten(wo, "abgelehnt", "" if nur_wuensche else wahl, wunsch, text if eigen else "")
    if not frisch or not art and not (eigen and selbst):          # Seite veraltet (Fassung, Szene weg, Bedienung)
        plan.posten.append(posten)
        return
    if nur_wuensche:                                              # nur Regel 4d; Markierungen loesen nichts aus
        uebrig = ""
        if neuer_wunsch and art == "urteil":
            plan.handlungen.append(Handlung("werk_wunsch", (kennung, wunsch), dataclasses.replace(posten, text="")))
        elif neuer_wunsch:
            uebrig = wunsch
        if eigen or uebrig:
            plan.posten.append(dataclasses.replace(posten, grund="nicht_uebernommen", wunsch=uebrig))
        return
    if eigen:                                                     # (a) eigener Text hat Vorrang, der Wunsch ruht
        if selbst and fassung is not None:
            plan.handlungen.append(Handlung("werk_text_selbst", (aid, wo, text, fassung), posten))
        else:
            plan.posten.append(posten)
        return
    if wahl not in ANGEBOT[art]:
        plan.posten.append(posten)
        return
    if wahl == "nochmal" and art == "neu" and not wunsch:        # oeffnen ohne Wunsch: neuer Clip, gleicher Text
        raise Ungueltig(_tx(s, "f_wunsch_leer", wo=_ort(s, wo)))
    nr = None if wo == GLIEDERUNG else wo
    if art == "urteil" and wahl != "offen":                       # (b), (c) wartend
        plan.handlungen.append(Handlung("werk_urteil", (kennung, wahl, wunsch), posten))
    elif art == "urteil":                                         # (d) noch offen, neuer Wunsch
        plan.handlungen.append(Handlung("werk_wunsch", (kennung, wunsch), posten))
    elif wahl == "nochmal" and art == "oeffnen":                  # (c) fertig
        plan.handlungen.append(Handlung("werk_szene_oeffnen", (aid, wo, wunsch), posten))
    elif wahl == "nochmal":                                       # (c) aufgegeben
        plan.handlungen.append(Handlung("werk_neu_schreiben", (aid, nr, wunsch), posten))
    else:                                                         # offen mit Wunsch, aber ohne Ort dafuer
        plan.posten.append(dataclasses.replace(posten, grund="nicht_uebernommen"))


def planen(form: dict, d: dict, aid: str, nur_wuensche: bool, s: str) -> Plan:
    """Rein: Formularwerte und frisch gelesene Daten (daten.werk) -> geplante Aufrufe (Gliederung zuerst, dann
    Szenen aufsteigend) und was ohne Aufruf nicht durchgeht. Wirft Ungueltig, bevor irgendetwas gerufen wird."""
    felder = _felder(form, s)
    werk = d.get("werk") if isinstance(d.get("werk"), dict) else {}
    kennungen = d.get("kennungen") if isinstance(d.get("kennungen"), dict) else {}
    szenen = {sz["nr"]: sz for sz in pruefen._szenen(werk)}
    plan = Plan()
    for wo in sorted(felder):
        if wo == GLIEDERUNG:
            kennung = d.get("gliederung_kennung")
            _eine(plan, s, aid, nur_wuensche, wo, felder[wo], art=pruefen.gliederung_bedienung(werk, kennung),
                  kennung=kennung, gespeichert=werk.get("gliederung_wunsch"), frisch=True, sprechtext="",
                  selbst=False, fassung=None)
            continue
        sz = szenen.get(wo)
        kennung = kennungen.get(str(wo))
        frisch = sz is not None and _fassung_passt(felder[wo].get("f"), sz.get("fassung"))
        sz = sz or {}
        _eine(plan, s, aid, nur_wuensche, wo, felder[wo], art=pruefen.bedienung(sz, kennung) if sz else "",
              kennung=kennung, gespeichert=sz.get("wunsch"), frisch=frisch, sprechtext=str(sz.get("sprechtext") or ""),
              selbst=bool(sz) and pruefen.selbst_erlaubt(sz), fassung=werkbank._ganz(sz.get("fassung")))
    return plan


# --- Ausfuehren und Antwort ----------------------------------------------------------------------------

async def _ausfuehren(firma: str, plan: Plan) -> tuple[int, list[Posten], bool]:
    """-> (angenommen, Posten, abgebrochen). Abgelehnt (False oder DatenFehler abgelehnt) zaehlt als Posten, die
    uebrigen laufen weiter; jeder andere DatenFehler bricht ab, der Rest gilt als nicht gesendet (Regel 5)."""
    n, posten = 0, list(plan.posten)
    for i, h in enumerate(plan.handlungen):
        try:
            ok = await run_in_threadpool(getattr(daten, h.weg), firma, *h.werte)
        except daten.DatenFehler as f:
            if f.art != "abgelehnt":
                posten += [dataclasses.replace(x.posten, grund="nicht_gesendet") for x in plan.handlungen[i:]]
                return n, posten, True
            ok = False
        if ok is False:
            posten.append(h.posten)
        else:
            n += 1
    return n, posten, False


def _wahl_text(s: str, wahl: str) -> str:
    return werkbank.tx(s, wahl) if wahl in ("passt", "nochmal") else ""


def _posten_html(s: str, p: Posten) -> str:
    teile = [f'<section class="posten"><h2>{e(_ort(s, p.wo))}</h2><p class="fehler">{e(_tx(s, "e_" + p.grund))}</p>']
    if _wahl_text(s, p.wahl):
        teile.append(f'<p class="meta">{e(_tx(s, "e_wahl", wahl=_wahl_text(s, p.wahl)))}</p>')
    for schluessel, inhalt, zeilen in (("e_wunsch", p.wunsch, 4), ("e_text", p.text, 8)):
        if inhalt:
            teile.append(f'<label class="kopierfeld">{e(_tx(s, schluessel))} '
                         f'<textarea readonly rows="{zeilen}">{e(inhalt)}</textarea></label>')
    return "".join(teile) + "</section>"


def _ergebnis(s: str, aid: str, meldung: str, n: int, posten: list[Posten], abbruch: bool) -> Response:
    """Regel 6: nicht alles durchgegangen -> eine Seite (409, bei Abbruch 503) mit allem zum Kopieren."""
    titel = _tx(s, "e_titel_abbruch" if abbruch else "e_titel")
    kopf = f'<nav class="seite" aria-label="{e(huelle.t(s, "menue"))}">{huelle._marke(s)}</nav>'
    rumpf = (f'<h1>{e(titel)}</h1><p class="erfolg">{e(_tx(s, "m_" + meldung, n=n))}</p>'
             f'<p>{e(_tx(s, "e_satz"))}</p>' + "".join(_posten_html(s, p) for p in sorted(posten, key=lambda p: p.wo))
             + f'<p><a href="{werkbank.SEITE}/{aid}">{e(werkbank.tx(s, "zurueck_seite"))}</a></p>')
    antwort = HTMLResponse(huelle._dokument(s, titel, kopf, rumpf), status_code=503 if abbruch else 409)
    return huelle._koepfe(antwort, s)


async def _anfang(request: Request, kostet: bool):
    """-> (fehler, s, form, firma, aid). Wie werkbank._anfang, aber mit FORM_GRENZE und einer klaren Ablehnung zu
    grosser Formulare, festgestellt vor der CSRF-Pruefung (Starlette haelt den gelesenen Koerper fuer
    huelle._formular bereit; dessen Verhalten fuer andere Wege bleibt, wie es ist)."""
    fehler = huelle.zugang_fehler(request)
    s = huelle.sprache_von(request)
    if fehler is not None:
        return fehler, s, {}, None, ""
    angabe = request.headers.get("content-length", "")
    if (angabe.isdigit() and int(angabe) > FORM_GRENZE) or len(await request.body()) > FORM_GRENZE:
        return huelle.abgelehnt(s, _tx(s, "f_gross")), s, {}, None, ""
    fehler, s, form, firma = await huelle.formular_mit_firma(request, FORM_GRENZE)
    if fehler is not None:
        return fehler, s, form, None, ""
    if kostet and not bestellen.an():
        return huelle.abgelehnt(s, werkbank.tx(s, "aus")), s, form, None, ""
    aid = str(request.path_params.get("aid", ""))
    if not werkbank._AID.fullmatch(aid):
        return huelle.abgelehnt(s, werkbank.tx(s, "f_unbekannt")), s, form, None, ""
    return None, s, form, str(firma), aid


async def _weg(request: Request, nur_wuensche: bool) -> Response:
    fehler, s, form, firma, aid = await _anfang(request, kostet=not nur_wuensche)
    if fehler is not None:
        return fehler
    try:
        d = await run_in_threadpool(daten.werk, firma, aid)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    try:
        plan = planen(form, d if isinstance(d, dict) else {}, aid, nur_wuensche, s)
    except Ungueltig as f:
        return huelle.abgelehnt(s, str(f))
    n, posten, abbruch = await _ausfuehren(firma, plan)
    meldung = "wuensche" if nur_wuensche else "abgabe"
    if not posten:
        return RedirectResponse(f"{werkbank.SEITE}/{aid}?m={meldung}&n={min(n, 999)}", status_code=303)
    return _ergebnis(s, aid, meldung, n, posten, abbruch)


async def abgabe(request: Request) -> Response:
    """Alles auf einmal abgeben: nur mit dem Kosten-Schalter (sonst 422, nichts wird gerufen)."""
    return await _weg(request, nur_wuensche=False)


async def wuensche(request: Request) -> Response:
    """Nur Wuensche an wartenden Vorschlaegen speichern: loest nichts aus, geht darum immer."""
    return await _weg(request, nur_wuensche=True)
