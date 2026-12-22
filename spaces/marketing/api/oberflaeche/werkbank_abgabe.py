"""Lange Videos: die Wege der Pruefseite (werkbank_pruefen.py). Seit dem Selbstlauf (10.12.) entscheidet der
Arbeiter selbst; der Inhaber schreibt je Szene einen Wunsch (Entwurf) oder einen eigenen Text und sagt dann, wie es
weitergeht. Kein Kosten-Schalter: die Obergrenze je Fassung liegt beim Arbeiter.

- POST /oberflaeche/werkbank/{aid}/wuensche: speichert die Wunsch-Entwuerfe (loest nichts aus).
- POST /oberflaeche/werkbank/{aid}/verbessern: erst die Entwuerfe, dann die eigenen Texte, dann Verbessern (alle
  Szenen mit Entwurf werden neu gebaut). Eigener Text und Wunsch in derselben Szene: 422, nichts wird gerufen.
- POST /oberflaeche/werkbank/{aid}/ganz-neu: zweistufig ohne Skript; erst eine Rueckfrage, mit bestaetigt=1 dann
  werk_ganz_neu.
- POST /oberflaeche/werkbank/{aid}/an-sales: Fertig, an Sales (Feld fassung: das Rohvideo, das die Seite zeigte).

Ablauf: Zugang, Groesse (VOR der CSRF-Pruefung: huelle._formular leert zu grosse Formulare still), CSRF, Firma, dann
die Daten frisch lesen, alles pruefen und planen (planen: rein, ohne HTTP), erst danach rufen. Was nicht durchgeht
(inzwischen anders, Verbindung weg, schon gesendet), steht auf der Antwortseite zum Kopieren: nichts, was der Inhaber
geschrieben hat, geht verloren.

Veraltete Seite: jedes Textfeld traegt die Marke seines gezeigten Textes (h-{nr}), jedes Wunschfeld die des gezeigten
Entwurfs (ws-{nr}). Nur was davon abweicht, ist eine Eingabe; ein geleertes Wunschfeld loescht nur den Entwurf, den
die Seite zeigte. Ein eigener Text zu einer inzwischen anderen Fassung (f-{nr}) wird nicht geschickt.

Verbessern wendet nur Gesehenes an (22.12.): Steht in irgendeiner Szene ein Wunsch, den die Seite nicht zeigte und den
das Formular nicht durch einen eigenen ersetzt (etwa aus dem Chat), wird nichts gerufen; die Antwortseite zeigt ihn.
Dazu gehen die Wuensche mit, die nach dem Speichern dastehen muessen (Plan.erwartet): die Datenbank vergleicht sie beim
Anwenden unter ihrer Sperre noch einmal."""
from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass, field

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import daten, huelle, werkbank
from spaces.marketing.api.oberflaeche import werkbank_pruefen as pruefen
from spaces.marketing.api.oberflaeche.huelle import e

FORM_GRENZE = 512 * 1024          # 15 Szenen mit eigenem Text (4000) und Wunsch (2000), urlencodiert
_FELD = re.compile(r"^(ws|[wtfvh])-([1-9][0-9]{0,2})$")
WEICH = ("nicht_uebernommen",)     # Posten, die nur sagen, was "Wuensche speichern" nicht tut: ruhiger Titel
_FASSUNG = re.compile(r"^[0-9]{0,6}$")
VIDEO = 0                         # "wo" des ganzen Videos (Verbessern, Ganz neu); Szenen haben ihre Nummer (1..999)


class Ungueltig(ValueError):
    """Eine Angabe im Formular passt nicht: 422, und nichts wird gerufen."""


@dataclass
class Posten:
    """Was nicht durchging, zum Kopieren. grund: abgelehnt | nicht_gesendet | nicht_uebernommen | geaendert (die
    Seite war veraltet, nichts geschickt) | ungesehen (neu: der gespeicherte Wunsch, den die Seite nicht zeigte) |
    zurueckgehalten, nicht_geleert (wegen einer ungesehenen Szene nichts geschickt; nicht_geleert: das Feld war
    geleert) | belegt (Verbessern kam nicht an die Sperre). satz: der Grund der API bei einer Ablehnung."""
    wo: int
    grund: str
    wunsch: str = ""
    text: str = ""
    satz: str = ""
    neu: str = ""


@dataclass
class Handlung:
    """Ein Aufruf daten.<weg>(firma, *werte); posten zeigt ihn, falls er nicht durchgeht. zaehlt: in der Zahl der
    Meldung mitzaehlen (eigener Text; Wuensche nur beim Speichern). Verbessern zaehlt seine Szenen selbst.
    ersetzt: dieser Entwurf tritt an die Stelle eines gespeicherten."""
    weg: str
    werte: tuple
    posten: Posten
    zaehlt: bool = True
    ersetzt: bool = False


@dataclass
class Plan:
    handlungen: list[Handlung] = field(default_factory=list)
    posten: list[Posten] = field(default_factory=list)       # schon ohne Aufruf nicht durchgegangen
    erwartet: dict[int, str] = field(default_factory=dict)    # Wunsch je Szene, der beim Verbessern gespeichert ist
    verbessert: bool = False                                  # Verbessern selbst ging durch


def _tx(s: str, schluessel: str, **werte) -> str:
    return huelle._sprache.text(pruefen.TEXTE, s, schluessel, **werte)


def _ort(s: str, wo: int) -> str:
    return _tx(s, "wo_video") if wo == VIDEO else werkbank.tx(s, "szene", nr=wo)


def _rein(wert) -> str:
    """Zeilenenden wie im Textfeld (der Browser schickt CRLF), Rand weg."""
    return str(wert).replace("\r\n", "\n").replace("\r", "\n").strip()


def gleich(a: str, b: str) -> bool:
    """Derselbe Text bis auf Zeilenenden (CRLF/LF), Leerraum am Zeilenende und am Rand."""
    return pruefen.text_norm(a) == pruefen.text_norm(b)


# --- Planen (rein) -------------------------------------------------------------------------------------

def _felder(form: dict, s: str) -> dict[int, dict[str, str]]:
    """Formular -> {nr: {w, w_da, t?, f?, v?, h?, ws?}}, geprueft. Fremde Felder (csrf, weg, alte Urteile u-*,
    Gliederung) zaehlen nicht. w_da: das Wunschfeld kam mit. Die Textgrenze gilt nur fuer einen eigenen Text: ein
    langer Agententext, der unveraendert zurueckkommt (Marke h), ist kein Fehler."""
    felder: dict[int, dict[str, str]] = {}
    for name, roh in form.items():
        treffer = _FELD.fullmatch(str(name))
        if treffer:
            felder.setdefault(int(treffer.group(2)), {})[treffer.group(1)] = str(roh)
    for wo in sorted(felder):
        f, ort = felder[wo], _ort(s, wo)
        if not _FASSUNG.fullmatch(f.get("f", "")):
            raise Ungueltig(_tx(s, "f_feld", wo=ort))
        f["w_da"] = "1" if "w" in f else ""
        f["w"] = _rein(f.get("w", ""))
        if len(f["w"]) > werkbank.WUNSCH_MAX:
            raise Ungueltig(_tx(s, "f_wunsch_lang", wo=ort, n=werkbank.WUNSCH_MAX))
        if "t" in f:
            f["t"] = _rein(f["t"])
            if len(f["t"]) > pruefen.TEXT_MAX and pruefen.text_marke(f["t"]) != f.get("h"):
                raise Ungueltig(_tx(s, "f_text_lang", wo=ort, n=pruefen.TEXT_MAX))
    return felder


def _fassung_passt(roh: str | None, frisch) -> bool:
    """Die Fassung, die die Seite zeigte (f-{nr}), ist noch die aktuelle. Ohne Angabe: nein."""
    jetzt = werkbank._ganz(frisch)
    if roh is None:
        return False
    return jetzt is None if roh == "" else jetzt == int(roh)


def _eine(plan: Plan, entwuerfe: list, texte: list, s: str, aid: str, verbessern: bool, wo: int,
          f: dict[str, str], sz: dict | None) -> None:
    """Eine Szene: hoechstens ihr Entwurf (setzen oder loeschen) und ihr eigener Text; sonst ein Posten zum Kopieren.
    Beim Verbessern schliessen eigener Text und Wunsch einander aus (Ungueltig)."""
    wunsch, text = f["w"], f.get("t") or ""
    gespeichert = _rein((sz or {}).get("wunsch_entwurf") or "")
    if "h" in f:                                                  # eigener Text: anders als der GEZEIGTE
        eigen = bool(text) and pruefen.text_marke(text) != f["h"]
    else:
        eigen = bool(text) and not gleich(text, str((sz or {}).get("sprechtext") or ""))
    # Eine Eingabe ist nur, was vom GEZEIGTEN Entwurf abweicht; ohne Marke zaehlt der gespeicherte
    if not f["w_da"]:
        anders = False
    elif "ws" in f:
        anders = pruefen.text_marke(wunsch) != f["ws"]
    else:
        anders = wunsch != gespeichert
    wie_gezeigt = "ws" in f and f["ws"] == pruefen.text_marke(gespeichert)
    # Leeren nur, was die Seite zeigte; einen inzwischen anderen Entwurf laesst ein leeres Feld stehen
    setzen = anders and wunsch != gespeichert and (bool(wunsch) or wie_gezeigt)
    if sz is None:                                                # Szene gibt es nicht (mehr): nichts schicken
        if (anders and wunsch) or eigen:
            plan.posten.append(Posten(wo, "geaendert", wunsch if anders else "", text if eigen else ""))
        return
    if verbessern and gespeichert and not wie_gezeigt and not (anders and wunsch):
        plan.posten.append(Posten(wo, "ungesehen", text=text if eigen else "", neu=gespeichert))
        return
    if verbessern and eigen and (wunsch if setzen else gespeichert):
        raise Ungueltig(_tx(s, "f_text_und_wunsch", nr=wo))
    plan.erwartet[wo] = wunsch if setzen else str(sz.get("wunsch_entwurf") or "")
    if setzen:
        entwuerfe.append(Handlung("werk_wunsch_entwurf", (aid, wo, wunsch), Posten(wo, "abgelehnt", wunsch),
                                  zaehlt=not verbessern, ersetzt=bool(gespeichert)))
    if not eigen:
        return
    fassung = werkbank._ganz(sz.get("fassung"))
    if not verbessern:                                            # Wuensche speichern: ein Text zaehlt erst mit
        plan.posten.append(Posten(wo, "nicht_uebernommen", text=text))   # Verbessern
    elif (not pruefen.selbst_erlaubt(sz) or fassung is None
          or not _fassung_passt(f.get("f"), sz.get("fassung"))):
        plan.posten.append(Posten(wo, "geaendert", text=text))
    else:
        texte.append(Handlung("werk_text_selbst", (aid, wo, text, fassung), Posten(wo, "abgelehnt", text=text)))


def planen(form: dict, d: dict, aid: str, verbessern: bool, s: str) -> Plan:
    """Rein: Formularwerte und frisch gelesene Daten (daten.werk) -> geplante Aufrufe (erst alle Entwuerfe, dann die
    eigenen Texte, je Szene aufsteigend) und was ohne Aufruf nicht durchgeht. Wirft Ungueltig, bevor irgendetwas
    gerufen wird. Beim Verbessern zaehlen auch Szenen, die das Formular nicht kennt. Verbessern selbst haengt der Weg
    an (_weg)."""
    felder = _felder(form, s)
    werk = d.get("werk") if isinstance(d.get("werk"), dict) else {}
    szenen = {sz["nr"]: sz for sz in pruefen._szenen(werk)}
    plan, entwuerfe, texte = Plan(), [], []
    for wo in sorted({*felder, *szenen} if verbessern else felder):
        _eine(plan, entwuerfe, texte, s, aid, verbessern, wo, felder.get(wo, {"w": "", "w_da": ""}), szenen.get(wo))
    plan.handlungen = entwuerfe + texte
    return plan


# --- Ausfuehren und Antwort ----------------------------------------------------------------------------

def _nicht_verbessert(plan: Plan, antwort: dict) -> list[Posten]:
    """Was die Datenbank unter ihrer Sperre fand, als Posten in der Sprache der Seite: je Szene der jetzt gespeicherte
    Wunsch (ist der erwartete weg: geaendert) und der eben getippte; [] bei jeder anderen Ablehnung."""
    if antwort.get("grund") == "belegt":
        return [Posten(VIDEO, "belegt")]
    if antwort.get("grund") != "geaendert":
        return []
    getippt = {h.posten.wo: h.posten.wunsch for h in plan.handlungen if h.weg == "werk_wunsch_entwurf"}
    return [Posten(x["nr"], "ungesehen" if x.get("wunsch") else "geaendert", getippt.get(x["nr"], ""),
                   neu=str(x.get("wunsch") or "")) for x in daten._liste(antwort, "szenen")]


async def _ausfuehren(firma: str, plan: Plan) -> tuple[int, list[Posten], bool]:
    """-> (Zahl, Posten, abgebrochen). Abgelehnt (False oder DatenFehler abgelehnt) zaehlt als Posten, die uebrigen
    laufen weiter; jeder andere DatenFehler bricht ab, der Rest gilt als nicht gesendet. Eine Antwort mit "szenen"
    (Verbessern) zaehlt so viele Szenen. Wird ein Entwurf abgelehnt, wo vorher keiner stand, erwartet Verbessern dort
    keinen und nimmt die uebrigen mit. Sollte er einen anderen ersetzen, bleibt die Erwartung: der ersetzte Wunsch
    steht dann noch da und wird nicht an seiner Stelle angewendet."""
    n, posten = 0, list(plan.posten)
    for i, h in enumerate(plan.handlungen):
        satz = ""
        try:
            ok = await run_in_threadpool(getattr(daten, h.weg), firma, *h.werte)
        except daten.DatenFehler as f:
            if f.art != "abgelehnt":
                posten += [dataclasses.replace(x.posten, grund="nicht_gesendet") for x in plan.handlungen[i:]]
                return n, posten, True
            gefunden = _nicht_verbessert(plan, f.antwort)
            if gefunden:
                posten += gefunden
                continue
            ok, satz = False, str(f.grund or "")
        if ok is False:
            posten.append(dataclasses.replace(h.posten, satz=satz))
            if h.weg == "werk_wunsch_entwurf" and not h.ersetzt:
                plan.erwartet[h.posten.wo] = ""
        elif isinstance(ok, dict) and werkbank._ganz(ok.get("szenen")) is not None:
            n += max(0, ok["szenen"])
            plan.verbessert = True
        elif h.zaehlt:
            n += 1
    return n, posten, False


def _posten_html(s: str, gruppe: list[Posten]) -> str:
    """Alle Posten EINER Stelle in einem Abschnitt: jeder Grund einmal, neuer Wunsch, Wunsch und Text je einmal."""
    gruende = list(dict.fromkeys(p.grund for p in gruppe))
    teile = [f'<section class="posten"><h2>{e(_ort(s, gruppe[0].wo))}</h2>']
    teile += [f'<p class="fehler">{e(_tx(s, "e_" + g, nr=gruppe[0].wo))}</p>' for g in gruende]
    teile += [f'<p class="meta">{e(x)}</p>' for x in dict.fromkeys(p.satz for p in gruppe if p.satz)]
    for schluessel, feld, zeilen in (("e_neu", "neu", 4), ("e_wunsch", "wunsch", 4), ("e_text", "text", 8)):
        inhalt = next((getattr(p, feld) for p in gruppe if getattr(p, feld)), "")
        if inhalt:
            teile.append(f'<label class="kopierfeld">{e(_tx(s, schluessel))} '
                         f'<textarea readonly rows="{zeilen}">{e(inhalt)}</textarea></label>')
    return "".join(teile) + "</section>"


def _antwort(s: str, titel: str, rumpf: str, status: int) -> Response:
    """Eigene Seite ohne Seitenleiste und Sprachwahl (wie huelle.fehlerseite): huelle.seite nimmt das Rueckziel der
    Sprachwahl aus der Adresse der Anfrage, hier dem POST-Weg (GET darauf: 405), und jeder Weg weg von hier verwirft,
    was nur auf dieser Antwort steht."""
    kopf = f'<nav class="seite" aria-label="{e(huelle.t(s, "menue"))}">{huelle._marke(s)}</nav>'
    return huelle._koepfe(HTMLResponse(huelle._dokument(s, titel, kopf, rumpf), status_code=status), s)


def _ergebnis(s: str, aid: str, zeile: str | None, posten: list[Posten], abbruch: bool) -> Response:
    """Nicht alles durchgegangen -> eine Seite (409, bei Abbruch 503) mit allem zum Kopieren, je Stelle ein
    Abschnitt. Sagt sie nur, was "Wuensche speichern" nicht tut, steht ein ruhiger Titel darueber, und die Zeile (was
    durchging) steht in der Erfolgsfarbe; sonst neutral. Ohne Zeile keine."""
    weich = not abbruch and all(p.grund in WEICH for p in posten)
    titel = _tx(s, "e_titel_abbruch" if abbruch else "e_titel_hinweis" if weich else "e_titel")
    gruppen: dict[int, list[Posten]] = {}
    for p in posten:
        gruppen.setdefault(p.wo, []).append(p)
    oben = "" if zeile is None else f'<p class="erfolg">{e(zeile)}</p>' if weich else f'<p>{e(zeile)}</p>'
    rumpf = (f'<div class="werkbank ergebnis"><h1>{e(titel)}</h1>{oben}'
             f'<p>{e(_tx(s, "e_satz"))}</p>' + "".join(_posten_html(s, gruppen[wo]) for wo in sorted(gruppen))
             + f'<p><a href="{werkbank.SEITE}/{aid}">{e(werkbank.tx(s, "zurueck_seite"))}</a></p></div>')
    return _antwort(s, titel, rumpf, 503 if abbruch else 409)


async def _anfang(request: Request):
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
    aid = str(request.path_params.get("aid", ""))
    if not werkbank._AID.fullmatch(aid):
        return huelle.abgelehnt(s, werkbank.tx(s, "f_unbekannt")), s, form, None, ""
    return None, s, form, str(firma), aid


async def _weg(request: Request, verbessern: bool) -> Response:
    fehler, s, form, firma, aid = await _anfang(request)
    if fehler is not None:
        return fehler
    try:
        d = await run_in_threadpool(daten.werk, firma, aid)
    except daten.DatenFehler as f:
        return huelle.daten_fehlerseite(s, f)
    try:
        plan = planen(form, d if isinstance(d, dict) else {}, aid, verbessern, s)
    except Ungueltig as f:
        return huelle.abgelehnt(s, str(f))
    if verbessern:
        if any(p.grund == "ungesehen" for p in plan.posten):
            getippt = [dataclasses.replace(h.posten, grund="zurueckgehalten" if h.posten.wunsch or h.posten.text
                                           else "nicht_geleert") for h in plan.handlungen]
            return _ergebnis(s, aid, None, plan.posten + getippt, False)
        plan.handlungen.append(Handlung("werk_verbessern", (aid, plan.erwartet), Posten(VIDEO, "abgelehnt"),
                                        zaehlt=False))
    n, posten, abbruch = await _ausfuehren(firma, plan)
    n = min(n, 999)
    if not posten:
        ziel = f"?m=verbessern&n={n}" if verbessern else "?m=wuensche"
        return RedirectResponse(f"{werkbank.SEITE}/{aid}{ziel}", status_code=303)
    if verbessern:      # die Zahl nur, wenn Verbessern selbst durchging
        zeile = _tx(s, pruefen.meldung_schluessel("verbessern", n), n=n) if plan.verbessert else None
    else:
        zeile = _tx(s, "m_wuensche") if n > 0 else None
    return _ergebnis(s, aid, zeile, posten, abbruch)


async def wuensche(request: Request) -> Response:
    """Nur die Wunsch-Entwuerfe speichern: loest nichts aus."""
    return await _weg(request, verbessern=False)


async def verbessern(request: Request) -> Response:
    """Entwuerfe und eigene Texte schicken, dann alle Szenen mit Entwurf neu bauen lassen."""
    return await _weg(request, verbessern=True)


def _ganz_neu_frage(s: str, aid: str, wunsch: str) -> Response:
    """Erste Stufe von Ganz neu: eine Rueckfrage ohne Skript; der Wunsch geht versteckt mit, erst bestaetigt=1
    loest aus."""
    titel = _tx(s, "ganz_neu_frage")
    rumpf = (f'<div class="werkbank ergebnis"><h1>{e(titel)}</h1><p>{e(_tx(s, "ganz_neu_satz"))}</p>'
             f'<label class="kopierfeld">{e(_tx(s, "e_wunsch"))} <textarea readonly rows="4">{e(wunsch)}</textarea>'
             f'</label><form method="post" action="{werkbank.SEITE}/{aid}/ganz-neu">{werkbank._csrf()}'
             f'<input type="hidden" name="w-neu" value="{e(wunsch)}">'
             f'<input type="hidden" name="bestaetigt" value="1">'
             f'<p><button type="submit">{e(_tx(s, "ganz_neu_ja"))}</button></p></form>'
             f'<p><a href="{werkbank.SEITE}/{aid}">{e(_tx(s, "abbrechen"))}</a></p></div>')
    return _antwort(s, titel, rumpf, 200)


async def ganz_neu(request: Request) -> Response:
    """Ganz neu ab Gliederung: ohne Wunsch 422; ohne bestaetigt=1 erst die Rueckfrage, dann werk_ganz_neu."""
    fehler, s, form, firma, aid = await _anfang(request)
    if fehler is not None:
        return fehler
    wunsch = _rein(form.get("w-neu") or "")
    if not wunsch:
        return huelle.abgelehnt(s, _tx(s, "f_wunsch_leer", wo=_ort(s, VIDEO)))
    if len(wunsch) > werkbank.WUNSCH_MAX:
        return huelle.abgelehnt(s, _tx(s, "f_wunsch_lang", wo=_ort(s, VIDEO), n=werkbank.WUNSCH_MAX))
    if form.get("bestaetigt") != "1":
        return _ganz_neu_frage(s, aid, wunsch)
    plan = Plan(handlungen=[Handlung("werk_ganz_neu", (aid, wunsch), Posten(VIDEO, "abgelehnt", wunsch))])
    _, posten, abbruch = await _ausfuehren(firma, plan)
    if posten:
        return _ergebnis(s, aid, None, posten, abbruch)
    return RedirectResponse(f"{werkbank.SEITE}/{aid}?m=ganz_neu", status_code=303)


async def an_sales(request: Request) -> Response:
    """Fertig, an Sales: fassung ist das Rohvideo, das die Seite zeigte (die API prueft es gegen den Stand)."""
    fehler, s, form, firma, aid = await _anfang(request)
    if fehler is not None:
        return fehler
    roh = str(form.get("fassung") or "")
    if not roh or not _FASSUNG.fullmatch(roh) or int(roh) <= 0:
        return huelle.abgelehnt(s, _tx(s, "f_feld", wo=_ort(s, VIDEO)))
    try:
        await run_in_threadpool(daten.werk_an_sales, firma, aid, int(roh))
    except daten.DatenFehler as f:
        if f.art != "abgelehnt":
            return huelle.daten_fehlerseite(s, f)
        return huelle.abgelehnt(s, str(f.grund or "").strip() or _tx(s, "e_abgelehnt"))
    return RedirectResponse(f"{werkbank.SEITE}/{aid}?m=an_sales", status_code=303)
