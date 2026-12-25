"""Verteiler und Kalender-Ausfuehrung (Spec 2026-12-25-kanaele-beliefern-design.md, 7.4 und 7.5).

Der Auftrags-Arbeiter am PC holt hier fertige Stuecke ab und gibt je passendem Kanal genau einen Versandauftrag
ab. Marketing gibt nie frei und versendet nie: der einzige Ausgang ist marketing.versandauftrag_anlegen (db/093),
eine BITTE an Sales; Entwurf, Freigabe und Senden liegen dort.

Regeln dieser Schicht:
- Alle Routen verlangen X-Bild-Key (wie die Nachbarn; der Praefix ist vom globalen X-API-Key ausgenommen).
- Schalter fail-closed: MARKETING_VERTEILER und MARKETING_KALENDER sind nur bei genau "an" an.
- Marke, Datei und Kampagne kommen immer aus der Datenbank-Zeile des Stuecks, nie aus dem Rumpf.
- Doppelung und Tagesgrenze werden in DERSELBEN Anweisung geprueft, die den Versandauftrag anlegt.
- Fehlermeldungen und Protokoll nennen nie Texte, nur Art, Kennung, Kanal, Marke und feste Woerter."""
from __future__ import annotations

import json
import os
import re
import uuid as _uuid
from datetime import datetime
from typing import Callable

from fastapi import APIRouter, Body, Header, HTTPException, Query

from spaces.marketing.api import medien_mandant
from spaces.marketing.api.bilder import _bild_schluessel, _bilddatei_name_ok, _im_ordner
from spaces.marketing.api.pult import _lesen, _lesen_einer, _schreiben, lit
from spaces.marketing.claw import bildplaetze, kanaele

router = APIRouter(prefix="/api/verteiler/arbeiter")

QUELLE = "verteiler"
ZONE = "Europe/Berlin"
HEUTE = f"(now() AT TIME ZONE '{ZONE}')::date"
_KENNUNG = re.compile(r"^[0-9a-f-]{1,64}$")
NOTIZ_MAX = 1000                     # wie kampagnen_plan.notiz (db/071)
TEXT_KURZ_MAX = 280                  # wie api/auftrag.TEXT_KURZ_MAX
TEXT_LANG_MAX = 1300                 # wie api/auftrag.TEXT_LANG_MAX
KANDIDATEN_MAX = 10                  # so viele Stuecke je Art liest /stuecke hoechstens, um eins mit offenem Kanal
                                     # zu finden
VERMERK_AUSGEFUEHRT = "Automatisch ausgefuehrt am {datum}"
# Feste Saetze der Kalender-Ausfuehrung (7.5); nur diese landen in der Notiz eines Eintrags.
VERMERKE: dict[str, str] = {
    "kostenschalter": "Wartet auf den Kosten-Schalter (MARKETING_BESTELLEN).",
    "nicht_automatisch": "Wird nicht automatisch ausgefuehrt.",
    "keine_vorlage": "Keine Newsletter-Vorlage fuer die Marke eingerichtet.",
    "bild_nicht_eingerichtet": "Bildbeitrag noch nicht eingerichtet (Migration 122).",
}

# Art -> Leser: Kennung -> Stueck aus der Datenbank oder None. Ein Stueck ist ein dict mit
# art, kennung, marke, titel, texte {titel, text_lang, text_kurz}, medium ({name, art, bytes, dauer_s, hochkant}
# oder None), zeigt_person, kampagne (Name oder ""). Die Leser fuellen die Tasks 3 bis 5.
LESER: dict[str, Callable[[str], dict | None]] = {}
# Art -> Liste: hoechstens n Kandidaten (Stuecke wie oben), aelteste zuerst.
LISTEN: dict[str, Callable[[int], list[dict]]] = {}
# Arten in der Folge, in der /stuecke sie anbietet (7.4, Task 5).
REIHENFOLGE: tuple[str, ...] = ("auftrag", "reel", "teaser", "bildbeitrag", "textbeitrag")


def _schalter(name: str) -> bool:
    return os.environ.get(name, "").strip() == "an"


def verteiler_an() -> bool:
    return _schalter("MARKETING_VERTEILER")


def kalender_an() -> bool:
    return _schalter("MARKETING_KALENDER")


def marken() -> dict[str, kanaele.Marke]:
    return kanaele.marken_lesen(os.environ.get("MARKETING_VERTEILER_MARKEN"))


def stichtag() -> str | None:
    """MARKETING_VERTEILER_AB als ISO 8601 mit Zone; ohne Zone, leer oder unlesbar: None (dann nichts)."""
    roh = os.environ.get("MARKETING_VERTEILER_AB", "").strip()
    if not roh:
        return None
    try:
        wann = datetime.fromisoformat(roh.replace("Z", "+00:00") if roh.endswith("Z") else roh)
    except ValueError:
        return None
    if wann.tzinfo is None or wann.utcoffset() is None:
        return None
    return wann.isoformat()


def tag_je_marke() -> int:
    roh = os.environ.get("MARKETING_VERTEILER_TAG_JE_MARKE", "").strip()
    try:
        wert = int(roh)
    except ValueError:
        return kanaele.TAG_VORGABE
    return wert if 0 <= wert <= kanaele.TAG_MAX else kanaele.TAG_VORGABE


def quelle(marke: str, art: str, kennung: str) -> str:
    return f"{QUELLE}:{marke}:{art}:{kennung}"


def _medium(st: dict) -> kanaele.Medium | None:
    m = st.get("medium")
    if not isinstance(m, dict) or not isinstance(m.get("name"), str) or m.get("art") not in ("bild", "video"):
        return None
    try:
        groesse = int(m.get("bytes") or 0)
    except (TypeError, ValueError):
        return None
    dauer = m.get("dauer_s")
    dauer = float(dauer) if isinstance(dauer, (int, float)) and not isinstance(dauer, bool) else None
    hochkant = m.get("hochkant") if isinstance(m.get("hochkant"), bool) else None
    return kanaele.Medium(name=m["name"], art=m["art"], bytes=groesse, dauer_s=dauer, hochkant=hochkant)


def offene_kanaele(st: dict) -> list[tuple[str, bool]]:
    """Kanaele des Stuecks nach Tabelle, Einstellung seiner Marke und Medium (ohne Blick auf schon Abgegebenes)."""
    m = marken().get(str(st.get("marke") or ""))
    if m is None:
        return []
    return kanaele.passende_kanaele(str(st.get("art") or ""), m.kanaele, _medium(st))


def _stueck(art: str, kennung: str) -> dict | None:
    leser = LESER.get(art)
    if leser is None:
        return None
    st = leser(kennung)
    if not isinstance(st, dict) or not st.get("marke"):
        return None
    return {**st, "art": art, "kennung": kennung}


def _heute_sql(spalte: str) -> str:
    return f"({spalte} AT TIME ZONE '{ZONE}')::date = (now() AT TIME ZONE '{ZONE}')::date"


def _abgeben_sql(st: dict, kanal: str, nachricht: str, betreff: str, grenze: int) -> str:
    """EINE Anweisung: schon da (gleiche quelle und Kanal, oder gleiche Datei und Kanal, auch vom Teilen von Hand)
    -> schon_da; neue quelle und die Marke hat heute schon `grenze` verschiedene quellen -> tagesgrenze; sonst die
    DB-Funktion. CASE wertet den ELSE-Zweig mit der volatilen Funktion nur aus, wenn beides nicht greift."""
    q = quelle(str(st["marke"]), str(st["art"]), str(st["kennung"]))
    datei = str(st.get("_datei") or "")
    vorsatz = f"{QUELLE}:{st['marke']}:"
    doppel = f"quelle = {lit(q)}" + (f" OR medien_datei = {lit(datei)}" if datei else "")
    return (
        "SELECT CASE "
        f"WHEN EXISTS (SELECT 1 FROM marketing.versandauftraege WHERE kanal = {lit(kanal)} AND ({doppel})) "
        """THEN '{"ok": false, "grund": "schon_da"}'::jsonb """
        f"WHEN NOT EXISTS (SELECT 1 FROM marketing.versandauftraege WHERE quelle = {lit(q)}) "
        f"AND (SELECT count(DISTINCT quelle) FROM marketing.versandauftraege "
        f"WHERE left(quelle, {len(vorsatz)}) = {lit(vorsatz)} AND {_heute_sql('created_at')}) >= {int(grenze)} "
        """THEN '{"ok": false, "grund": "tagesgrenze"}'::jsonb """
        f"ELSE marketing.versandauftrag_anlegen({lit(kanal)}, '', {lit(nachricht)}, {lit(betreff)}, "
        f"{lit(datei)}, {lit(str(st.get('kampagne') or ''))}, {lit(q)}) END AS r")


def _ergebnis(roh) -> dict:
    if isinstance(roh, str):
        try:
            roh = json.loads(roh)
        except ValueError:
            roh = None
    if not isinstance(roh, dict):
        raise HTTPException(503, "Marketing-Datenbank nicht erreichbar")
    if roh.get("ok") is True:
        return {"ok": True, "id": str(roh.get("id") or ""), "wiederholung": roh.get("wiederholung") is True}
    return {"ok": False, "grund": str(roh.get("grund") or "abgelehnt")[:300]}


def _nein(grund: str) -> dict:
    return {"ok": False, "grund": grund}


def _text(payload: dict, feld: str, maximal: int) -> str:
    wert = payload.get(feld)
    if not isinstance(wert, str) or not 1 <= len(wert.strip()) <= maximal:
        raise HTTPException(422, f"{feld}: 1 bis {maximal} Zeichen")
    return wert.strip()


def _kennung(wert) -> str:
    if not isinstance(wert, str) or not _KENNUNG.fullmatch(wert):
        raise HTTPException(404, "Unbekanntes Stueck")
    return wert


def notiz_mit(notiz: str, satz: str) -> str | None:
    """Notiz mit angehaengtem Satz; None, wenn der Satz schon drinsteht oder die Notiz zu lang wuerde."""
    notiz = notiz or ""
    if satz in notiz:
        return None
    neu = f"{notiz}\n{satz}" if notiz else satz
    return neu if len(neu) <= NOTIZ_MAX else None


def _ohne_vermerke(notiz: str) -> str:
    """Notiz ohne die eigenen Vermerke - die gehen nie als Beitragstext hinaus."""
    feste = set(VERMERKE.values())
    vorsatz = VERMERK_AUSGEFUEHRT.split("{", 1)[0]
    zeilen = [z for z in (notiz or "").splitlines() if z.strip() not in feste and not z.strip().startswith(vorsatz)]
    return "\n".join(zeilen).strip()


def _marken_liste(namen) -> str:
    namen = sorted(namen)
    return "(" + ", ".join(lit(n) for n in namen) + ")" if namen else ""


def _plan_sql(arten, limit: int, marken_namen, pid: str | None = None, mit_grenze: bool = True,
              ausser_post_von=(), ohne_inhalt: bool = False) -> str:
    """Faellige Eintraege: Stand geplant/verschoben, Datum heute bis zwei Tage zurueck (Europe/Berlin), Kampagne
    bestaetigt (geplant/laeuft), Marke eingerichtet; mit Tagesgrenze: die Marke hat heute weniger als
    tag_je_marke() Eintraege erledigt; ohne_inhalt: noch kein Inhalt verknuepft (sonst war schon jemand dran).
    Aelteste zuerst. Eintraege ohne Kampagne fallen durch den JOIN weg."""
    bedingungen = [
        "p.status IN ('geplant', 'verschoben')",
        f"p.datum BETWEEN {HEUTE} - 2 AND {HEUTE}",
        "k.status IN ('geplant', 'laeuft')",
        "p.art IN (" + ", ".join(lit(a) for a in arten) + ")" if arten else "FALSE",
    ]
    liste = _marken_liste(marken_namen)
    bedingungen.append(f"p.mandant IN {liste}" if liste else "FALSE")
    ausser = _marken_liste(ausser_post_von)
    if ausser:
        bedingungen.append(f"NOT (p.art = 'post' AND p.mandant IN {ausser})")
    if pid is not None:
        bedingungen.append(f"p.id = {lit(pid)}::uuid")
    if ohne_inhalt:
        bedingungen.append("p.inhalt IS NULL")
    if mit_grenze:
        bedingungen.append(
            "(SELECT count(*) FROM marketing.kampagnen_plan e WHERE e.mandant = p.mandant AND e.status = 'erledigt' "
            f"AND (e.geaendert_am AT TIME ZONE '{ZONE}')::date = {HEUTE}) < {int(tag_je_marke())}")
    return ("SELECT p.id::text AS id, p.mandant, p.datum::text AS datum, p.art, p.titel, p.notiz, "
            "p.inhalt::text AS inhalt, k.name AS kampagne, k.kernbotschaft "
            "FROM marketing.kampagnen_plan p JOIN marketing.kampagnen k ON k.id = p.kampagne "
            "WHERE " + " AND ".join(bedingungen) + f" ORDER BY p.datum, p.erstellt_am LIMIT {int(limit)}")


def _faellig_sql(arten, limit: int) -> str:
    return _plan_sql(arten, limit, list(marken()))


def _textbeitrag(z: dict) -> dict:
    titel = str(z.get("titel") or "").strip()
    notiz = _ohne_vermerke(str(z.get("notiz") or ""))
    kern = str(z.get("kernbotschaft") or "").strip()
    lang = "\n\n".join(t for t in (notiz, kern) if t) or titel
    kurz = f"{titel}: {kern}" if kern else titel
    return {"art": "textbeitrag", "kennung": str(z.get("id")), "marke": str(z.get("mandant") or ""),
            "titel": titel, "kampagne": str(z.get("kampagne") or ""), "notiz": str(z.get("notiz") or ""),
            "texte": {"titel": titel, "text_lang": kanaele.kuerzen(lang, TEXT_LANG_MAX),
                      "text_kurz": kanaele.kuerzen(kurz, TEXT_KURZ_MAX)},
            "medium": None, "zeigt_person": False}


def _marken_ohne_bild() -> list[str]:
    return [n for n, m in marken().items() if not m.bild]


def _textbeitraege(limit: int, pid: str | None = None) -> list[dict]:
    namen = _marken_ohne_bild()
    if not namen:
        return []
    zeilen = _lesen(lambda: _plan_sql(["post"], limit, namen, pid=pid, mit_grenze=pid is None))
    return [_textbeitrag(z) for z in zeilen if isinstance(z, dict) and z.get("id")]


def _textbeitrag_lesen(kennung: str) -> dict | None:
    gefunden = _textbeitraege(1, pid=kennung)
    return gefunden[0] if gefunden else None


LESER["textbeitrag"] = _textbeitrag_lesen
LISTEN["textbeitrag"] = _textbeitraege


# ---------------------------------------------------------------- Bildbeitrag (Task 4, Migration 122)

def _bild_ordner() -> list[str]:
    """Wo der Bild-Arbeiter ablegt (MARKETING_BILD_ORDNER) und die Medien liegen - wie pult._datei_existiert."""
    return [o.strip() for o in (os.environ.get("MARKETING_BILD_ORDNER", ""),
                                os.environ.get("MARKETING_MEDIEN_ORDNER", "")) if o.strip()]


def _bildmedium(name: str, marke: str) -> dict | None:
    """Das eingesetzte Bild als Medium {name, art, bytes} - nur mit gueltigem Namen und Bild-Endung, wenn GENAU
    diese Datei in einem Ordner liegt und sie fuer die Marke nicht fremd ist (medien_mandant). Sonst None."""
    if not _bilddatei_name_ok(name) or not name.lower().endswith(kanaele.BILD_ENDUNGEN):
        return None
    pfad = next((p for p in (_im_ordner(o, name) for o in _bild_ordner()) if p), None)
    if pfad is None:
        return None
    try:
        groesse = os.path.getsize(pfad)
        sicht = medien_mandant.sicht(marke)
    except (OSError, HTTPException):
        return None
    if groesse <= 0 or medien_mandant.ist_fremd(name, marke, sicht):
        return None
    return {"name": name, "art": "bild", "bytes": groesse}


def _bildbeitrag_sql(limit: int, kennung: str | None = None) -> str | None:
    """Bildbeitraege, deren LETZTER Bildauftrag fertig ist (Bild eingesetzt, Bildpruefung durch) und das nach dem
    Stichtag wurde; Marke eingerichtet, Eintrag nicht abgesagt, Kampagne bestaetigt. None ohne Stichtag."""
    ab, namen = stichtag(), _marken_liste(marken())
    if ab is None or not namen:
        return None
    nur = f" AND i.id = {lit(kennung)}::uuid" if kennung is not None else ""
    return ("SELECT i.id::text AS id, i.mandant, p.titel, p.notiz, k.name AS kampagne, k.kernbotschaft, "
            "(SELECT f.bloecke FROM marketing.inhalt_fassungen f WHERE f.inhalt = i.id "
            "ORDER BY f.fassung DESC LIMIT 1) AS bloecke "
            "FROM marketing.inhalte i JOIN marketing.kampagnen_plan p ON p.inhalt = i.id "
            "JOIN marketing.kampagnen k ON k.id = p.kampagne "
            "JOIN LATERAL (SELECT b.status, b.geaendert_am FROM marketing.bild_auftraege b WHERE b.inhalt = i.id "
            "ORDER BY b.erstellt_am DESC LIMIT 1) b ON true "
            "WHERE i.art = 'post' AND i.status <> 'abgelehnt' AND p.status <> 'abgesagt' "
            "AND k.status IN ('geplant', 'laeuft') AND b.status = 'fertig' "
            f"AND b.geaendert_am > {lit(ab)}::timestamptz AND i.mandant IN {namen}{nur} "
            f"ORDER BY b.geaendert_am, i.id LIMIT {int(limit)}")


def _bildbeitrag(z: dict) -> dict | None:
    bloecke = z.get("bloecke")
    if isinstance(bloecke, str):
        try:
            bloecke = json.loads(bloecke)
        except ValueError:
            return None
    plaetze = bildplaetze.finde(bloecke) if isinstance(bloecke, dict) else []
    if len(plaetze) != 1 or plaetze[0].leer or not plaetze[0].url.startswith("medien:"):
        return None
    marke = str(z.get("mandant") or "")
    medium = _bildmedium(plaetze[0].url[len("medien:"):], marke)
    if medium is None:
        return None
    st = _textbeitrag(z)
    return {**st, "art": "bildbeitrag", "kennung": str(z.get("id")), "medium": medium}


def _bildbeitraege(limit: int, kennung: str | None = None) -> list[dict]:
    sql = _bildbeitrag_sql(limit, kennung)
    if sql is None:
        return []
    return [st for z in _lesen(lambda: sql) if isinstance(z, dict) and z.get("id") and (st := _bildbeitrag(z))]


def _bildbeitrag_lesen(kennung: str) -> dict | None:
    gefunden = _bildbeitraege(1, kennung)
    return gefunden[0] if gefunden else None


LESER["bildbeitrag"] = _bildbeitrag_lesen
LISTEN["bildbeitrag"] = _bildbeitraege


def _belegte_kanaele(st: dict, kanaele_mit: dict[str, bool]) -> set[str]:
    """Kanaele, auf denen das Stueck schon liegt: ein Versandauftrag mit seiner quelle (gleich welcher Stand), oder
    - wenn der Kanal das Medium mitnimmt - irgendein Auftrag mit derselben Datei (auch vom Teilen von Hand)."""
    q = quelle(str(st["marke"]), str(st["art"]), str(st["kennung"]))
    medium = _medium(st)
    datei = medium.name if medium is not None else ""
    bedingung = f"quelle = {lit(q)}" + (f" OR medien_datei = {lit(datei)}" if datei else "")
    datei_sql = f"bool_or(medien_datei = {lit(datei)})" if datei else "false"
    zeilen = _lesen(lambda:
        f"SELECT kanal, bool_or(quelle = {lit(q)}) AS eigen, {datei_sql} AS datei "
        f"FROM marketing.versandauftraege WHERE {bedingung} GROUP BY kanal")
    belegt = set()
    for z in zeilen:
        if not isinstance(z, dict):
            continue
        k = z.get("kanal")
        if z.get("eigen") or (z.get("datei") and kanaele_mit.get(k)):
            belegt.add(k)
    return belegt


def _antwort(st: dict, offen: list[tuple[str, bool]]) -> dict:
    m = marken()[st["marke"]]
    return {"art": st["art"], "kennung": st["kennung"], "marke": st["marke"], "titel": st.get("titel") or "",
            "texte": st.get("texte") or {}, "medium": st.get("medium"), "zeigt_person": st.get("zeigt_person") is True,
            "link": m.link, "schlagworte": list(m.schlagworte), "kampagne": st.get("kampagne") or "",
            "kanaele": [{"kanal": k, "mit_medium": mit, "grenze": kanaele.grenze(k, mit),
                         "titel_max": kanaele.KANAELE[k].titel_max, "markdown": kanaele.KANAELE[k].markdown}
                        for k, mit in offen]}


def _offen(st: dict) -> list[tuple[str, bool]]:
    passend = offene_kanaele(st)
    if not passend:
        return []
    belegt = _belegte_kanaele(st, dict(passend))
    return [(k, mit) for k, mit in passend if k not in belegt]


@router.get("/stuecke")
def stuecke(limit: int = Query(1, ge=1, le=10), x_bild_key: str | None = Header(None)):
    """Hoechstens `limit` fertige Stuecke mit allem, was der Arbeiter braucht, und der Liste der NOCH OFFENEN
    Kanaele. Leer, wenn der Schalter aus ist, der Stichtag fehlt oder keine Marke eingerichtet ist;
    Textbeitraege nur, wenn auch die Kalender-Ausfuehrung an ist."""
    _bild_schluessel(x_bild_key)
    if not verteiler_an() or stichtag() is None or not marken():
        return {"stuecke": []}
    gefunden: list[dict] = []
    for art in REIHENFOLGE:
        if art == "textbeitrag" and not kalender_an():
            continue
        liste = LISTEN.get(art)
        if liste is None:
            continue
        for roh in liste(KANDIDATEN_MAX):
            st = {**roh, "art": art}
            if not st.get("marke") or st["marke"] not in marken():
                continue
            offen = _offen(st)
            if offen:
                gefunden.append(_antwort(st, offen))
                if len(gefunden) >= limit:
                    return {"stuecke": gefunden}
    return {"stuecke": gefunden}


def _abschluss_textbeitrag(st: dict, kanal_namen: list[str]) -> dict:
    """plan_aendern(... 'erledigt' ...) in EINER Anweisung, nur wenn fuer jeden passenden Kanal ein Versandauftrag mit
    der quelle existiert, der Eintrag noch geplant/verschoben ist und seine Notiz seit dem Lesen gleich blieb."""
    q = quelle(st["marke"], st["art"], st["kennung"])
    alt = str(st.get("notiz") or "")
    neu = notiz_mit(alt, VERMERK_AUSGEFUEHRT.format(datum=_datum_heute()))
    feld = lit(neu) if neu is not None else "NULL"
    liste = "ARRAY[" + ", ".join(lit(k) for k in kanal_namen) + "]::text[]"
    zeile = _schreiben(lambda:
        "SELECT CASE WHEN p.status IN ('geplant', 'verschoben') "
        f"AND p.notiz = {lit(alt)} "
        f"AND NOT EXISTS (SELECT 1 FROM unnest({liste}) AS w(kanal) WHERE NOT EXISTS ("
        f"SELECT 1 FROM marketing.versandauftraege v WHERE v.quelle = {lit(q)} AND v.kanal = w.kanal)) "
        f"THEN marketing.plan_aendern(p.id, 'erledigt', NULL, NULL, {feld}, NULL) END AS s "
        f"FROM marketing.kampagnen_plan p WHERE p.id = {lit(st['kennung'])}::uuid")
    if zeile.get("s"):
        return {"ok": True, "stand": str(zeile["s"])}
    return _nein("offen")


def _datum_heute() -> str:
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo(ZONE)).date().isoformat()


ABSCHLUSS: dict[str, Callable[[dict, list[str]], dict]] = {"textbeitrag": _abschluss_textbeitrag}


@router.post("/abgeschlossen")
def abgeschlossen(payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Rumpf {art, kennung}: der Arbeiter hat alle offenen Kanaele abgegeben. Textbeitrag -> Eintrag erledigt,
    eigener Reel-Auftrag -> wartet_freigabe (Task 5). Andere Arten brauchen keinen Abschluss (ok, Stand leer)."""
    _bild_schluessel(x_bild_key)
    if not verteiler_an():
        return _nein("aus")
    art = payload.get("art")
    if not isinstance(art, str) or art not in kanaele.ARTEN or art not in LESER:
        return _nein("unbekannt")
    st = _stueck(art, _kennung(payload.get("kennung")))
    if st is None:
        raise HTTPException(404, "Unbekanntes Stueck")
    schritt = ABSCHLUSS.get(art)
    if schritt is None:
        return {"ok": True, "stand": ""}
    kanal_namen = [k for k, _ in offene_kanaele(st)]
    if not kanal_namen:
        return _nein("kanal_nicht_erlaubt")
    return schritt(st, kanal_namen)


@router.post("/abgeben")
def abgeben(payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Rumpf {art, kennung, kanal, nachricht, betreff}. Ein Versandauftrag fuer genau diesen Kanal, wenn alles
    passt. Absagen sind 200 mit ok=false und festem Grund (aus, unbekannt, kanal_nicht_erlaubt, schon_da,
    tagesgrenze) oder dem Grund der DB-Funktion; zu lange Texte 422, unbekanntes Stueck 404."""
    _bild_schluessel(x_bild_key)
    if not verteiler_an():
        return _nein("aus")
    art, kanal = payload.get("art"), payload.get("kanal")
    if not isinstance(art, str) or art not in kanaele.ARTEN or not isinstance(kanal, str) \
            or kanal not in kanaele.KANAELE:
        return _nein("unbekannt")
    st = _stueck(art, _kennung(payload.get("kennung")))
    if st is None:
        raise HTTPException(404, "Unbekanntes Stueck")
    passend = dict(offene_kanaele(st))
    if kanal not in passend:
        return _nein("kanal_nicht_erlaubt")
    mit_medium = passend[kanal]
    nachricht = _text(payload, "nachricht", kanaele.grenze(kanal, mit_medium))
    betreff = _text(payload, "betreff", kanaele.KANAELE[kanal].titel_max or kanaele.BETREFF_MAX)
    grenze = tag_je_marke()
    if grenze <= 0:
        return _nein("tagesgrenze")
    medium = _medium(st)
    st["_datei"] = medium.name if (mit_medium and medium is not None) else ""
    zeile = _schreiben(lambda: _abgeben_sql(st, kanal, nachricht, betreff, grenze))
    return _ergebnis(zeile.get("r"))


# ---------------------------------------------------------------- Kalender-Ausfuehrung (7.5)

KALENDER_ARTEN = ("newsletter", "post", "podcast", "video", "aktion", "sales", "sonstiges")   # wie db/103
BILD_FUNKTION = "marketing.verteiler_bildbeitrag_anlegen(text, text, jsonb, uuid)"           # Migration 122


def _plan_id(pid: str) -> str:
    try:
        return str(_uuid.UUID(pid))
    except ValueError:
        raise HTTPException(404, "Unbekannter Eintrag")


def _kalender_sql(limit: int) -> str:
    """Faellige Eintraege fuer die Kalender-Ausfuehrung: alle Arten ausser post von Marken ohne Bild (das ist der
    Textbeitrag), nur ohne verknuepften Inhalt."""
    return _plan_sql(KALENDER_ARTEN, limit, list(marken()), ausser_post_von=_marken_ohne_bild(), ohne_inhalt=True)


@router.get("/kalender/faellig")
def kalender_faellig(limit: int = Query(1, ge=1, le=10), x_bild_key: str | None = Header(None)):
    """Hoechstens `limit` faellige Eintraege, aelteste zuerst. Leer, wenn die Kalender-Ausfuehrung aus ist oder
    keine Marke eingerichtet ist."""
    _bild_schluessel(x_bild_key)
    alle = marken()
    if not kalender_an() or not alle:
        return {"eintraege": []}
    eintraege = []
    for z in _lesen(lambda: _kalender_sql(limit)):
        if not isinstance(z, dict) or z.get("mandant") not in alle:
            continue
        eintraege.append({"id": str(z.get("id")), "marke": z["mandant"], "datum": str(z.get("datum") or ""),
                          "art": str(z.get("art") or ""), "titel": str(z.get("titel") or ""),
                          "notiz": str(z.get("notiz") or ""), "kampagne": str(z.get("kampagne") or ""),
                          "bild": alle[z["mandant"]].bild})
    return {"eintraege": eintraege}


def _bild_sql(pid: str, marke: str, titel: str, dok: dict, alt: str, neu: str | None) -> str:
    """EINE Anweisung: noch faellig (wie gelesen, mit Tagesgrenze, ohne Inhalt, Notiz unveraendert), dann
    verteiler_bildbeitrag_anlegen und plan_aendern(... 'erledigt' ...). Die CTE mit der volatilen Funktion wird
    genau einmal ausgewertet; sie liefert immer eine Zeile (inhalt NULL = nicht mehr faellig)."""
    faellig = _plan_sql(("post",), 1, [marke], pid=pid, ohne_inhalt=True)
    feld = lit(neu) if neu is not None else "NULL"
    return (f"WITH n AS (SELECT (SELECT marketing.verteiler_bildbeitrag_anlegen({lit(marke)}, {lit(titel)}, "
            f"{lit(json.dumps(dok, ensure_ascii=False))}::jsonb, {lit(pid)}::uuid) "
            f"FROM ({faellig}) f WHERE f.notiz = {lit(alt)}) AS i) "
            "SELECT n.i::text AS inhalt, CASE WHEN n.i IS NOT NULL THEN "
            f"marketing.plan_aendern({lit(pid)}::uuid, 'erledigt', NULL, NULL, {feld}, n.i) END AS s FROM n")


@router.post("/kalender/{pid}/bild")
def kalender_bild(pid: str, x_bild_key: str | None = Header(None)):
    """Eintrag post einer Marke mit Bild -> Bildbeitrag (Inhalt art = 'post' mit einem leeren Bildplatz und einem
    Bildauftrag), Eintrag erledigt. Den Rest macht der Bild-Arbeiter; danach verteilt der Verteiler. Marke, Titel und
    Text kommen aus dem Eintrag. Ohne Migration 122: nicht_eingerichtet (eigene Lesung davor - in derselben
    Anweisung loeste Postgres den Funktionsnamen schon beim Planen auf und schluege fehl)."""
    _bild_schluessel(x_bild_key)
    if not kalender_an():
        return _nein("aus")
    pid = _plan_id(pid)
    da = _lesen_einer(lambda: f"SELECT to_regprocedure({lit(BILD_FUNKTION)}) IS NOT NULL AS da")
    if not (isinstance(da, dict) and da.get("da") is True):
        return _nein("nicht_eingerichtet")
    mit_bild = {n: m for n, m in marken().items() if m.bild}
    if not mit_bild:
        return _nein("nicht_faellig")
    z = _lesen_einer(lambda: _plan_sql(("post",), 1, list(mit_bild), pid=pid, ohne_inhalt=True))
    if not isinstance(z, dict) or z.get("mandant") not in mit_bild:
        return _nein("nicht_faellig")
    marke, st = str(z["mandant"]), _textbeitrag(z)
    dok = kanaele.bildbeitrag_dokument(st["titel"], st["texte"]["text_lang"], mit_bild[marke].bild)
    alt = str(z.get("notiz") or "")
    neu = notiz_mit(alt, VERMERK_AUSGEFUEHRT.format(datum=_datum_heute()))
    zeile = _schreiben(lambda: _bild_sql(pid, marke, st["titel"], dok, alt, neu))
    if zeile.get("inhalt"):
        return {"ok": True, "inhalt": str(zeile["inhalt"])}
    return _nein("nicht_faellig")
