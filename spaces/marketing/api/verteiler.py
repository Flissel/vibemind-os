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

from spaces.marketing.api import chat as _chat
from spaces.marketing.api import kostenschalter, medien_mandant, seite_mail_dienst
from spaces.marketing.api import pult as _pult
from spaces.marketing.api.bilder import _bild_schluessel, _bilddatei_name_ok, _im_ordner
from spaces.marketing.api.pult import _lesen, _lesen_einer, _schreiben, lit, mit_formatsperre
from spaces.marketing.claw import auftrag_texte, bildplaetze, bloecke_mjml, kanaele, schoenheit, seite, seite_mail

router = APIRouter(prefix="/api/verteiler/arbeiter")

QUELLE = "verteiler"
ZONE = "Europe/Berlin"
HEUTE = f"(now() AT TIME ZONE '{ZONE}')::date"
_KENNUNG = re.compile(r"^[0-9a-f-]{1,64}$")
NOTIZ_MAX = 1000                     # wie kampagnen_plan.notiz (db/071)
TEXT_KURZ_MAX = 280                  # wie api/auftrag.TEXT_KURZ_MAX
TEXT_LANG_MAX = 1300                 # wie api/auftrag.TEXT_LANG_MAX
SEITEN_MAX = 20                      # so viele Seiten zu KANDIDATEN_MAX blaettert /stuecke je Art hoechstens
KANDIDATEN_MAX = 10                  # so viele Stuecke je Art liest /stuecke hoechstens, um eins mit offenem Kanal
                                     # zu finden
VERMERK_AUSGEFUEHRT = "Automatisch ausgefuehrt am {datum}"
VERMERK_EINGEREICHT = "Automatisch eingereicht am {datum}"
# Feste Saetze der Kalender-Ausfuehrung (7.5); nur diese landen in der Notiz eines Eintrags.
VERMERKE: dict[str, str] = {
    "kostenschalter": "Wartet auf den Kosten-Schalter (MARKETING_BESTELLEN).",
    "nicht_automatisch": "Wird nicht automatisch ausgefuehrt.",
    "keine_vorlage": "Keine Newsletter-Vorlage fuer die Marke eingerichtet.",
    "bild_nicht_eingerichtet": "Bildbeitrag noch nicht eingerichtet (Migration 122).",
    "schoenheit": "Schoenheitspruefung nicht bestanden, bitte von Hand einreichen.",
}
# Die Saetze, die der Arbeiter ueber POST /kalender/{pid}/vermerk setzen darf.
VERMERKE_VOM_ARBEITER = ("kostenschalter", "nicht_automatisch", "keine_vorlage", "bild_nicht_eingerichtet")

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


def _inhalt_absage(st: dict, nachricht: str, betreff: str) -> str | None:
    """Inhaltsregeln am Server (Haertung 1): die API ist die Vertrauensgrenze, der Schluessel der Arbeiter ist
    geteilt. Fuer jede Art, Nachricht und Betreff, gleich ob Modell oder Ersatz: kein fremder Link, keine Mail,
    keine @-Erwaehnung (verglichen mit dem Link der Marke aus der Einstellung am Server, nie aus dem Rumpf); zeigt
    das Stueck eine Person, muss die KI-Zeile als eigene Zeile in der Nachricht stehen."""
    m = marken().get(str(st.get("marke") or ""))
    link = m.link if m is not None else ""
    if auftrag_texte.fremd(nachricht, link) or auftrag_texte.fremd(betreff, link):
        return "fremder_link"
    if st.get("zeigt_person") is True and kanaele.KI_ZEILE not in (z.strip() for z in nachricht.splitlines()):
        return "ki_zeile_fehlt"
    return None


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
    vorsaetze = tuple(v.split("{", 1)[0] for v in (VERMERK_AUSGEFUEHRT, VERMERK_EINGEREICHT))
    zeilen = [z for z in (notiz or "").splitlines() if z.strip() not in feste and not z.strip().startswith(vorsaetze)]
    return "\n".join(zeilen).strip()


def _marken_liste(namen) -> str:
    namen = sorted(namen)
    return "(" + ", ".join(lit(n) for n in namen) + ")" if namen else ""


def _verteilt(art: str, kopf: str, datei: str | None = None, dauer: str | None = None,
              namen=None) -> tuple[str, str]:
    """(Bedingung, Sortierschluessel) fuer die Kandidaten-Abfragen von /stuecke (Behebungsrunde 1).
    Bedingung: es gibt noch einen passenden Kanal der Marke (Tabelle Art -> Kanaele und Einstellung der Marke), auf
    dem weder ein Versandauftrag mit der quelle des Stuecks liegt noch - bei Bild und Video - einer mit derselben
    Datei, und auf den das Medium nicht nachweislich unpassend ist (in SQL sicher pruefbar ist nur die Dauer; die
    Groesse liegt auf der Platte). So belegen schon verteilte Stuecke nie die KANDIDATEN_MAX Plaetze.
    Sortierschluessel: Stuecke ohne jeden eigenen Versandauftrag zuerst - Stuecke, die die Bedingung nur wegen einer
    Groessengrenze nicht verlassen, verdraengen kein unberuehrtes.
    Tagesgrenze (Behebungsrunde 2): hat die Marke heute schon tag_je_marke() verschiedene quellen abgegeben, kommt
    nur ein angefangenes Stueck (eigener Auftrag vorhanden) - dieselbe Zaehlung wie in _abgeben_sql, damit der
    Arbeiter nie fuer ein Stueck das Modell fragt, das abgeben danach mit tagesgrenze absagt."""
    q = f"'{QUELLE}:' || {kopf}.mandant || ':{art}:' || {kopf}.id::text"
    faelle = " ".join(
        f"WHEN {lit(n)} THEN ARRAY[" + ", ".join(lit(k) for k in kanaele.ARTEN.get(art, ()) if k in m.kanaele)
        + "]::text[]" for n, m in sorted(marken().items()) if namen is None or n in namen)
    feld = f"CASE {kopf}.mandant {faelle} ELSE ARRAY[]::text[] END"
    unpassend = "false"
    if dauer is not None:
        grenzen = [(k, kanaele.KANAELE[k].video_dauer_max_s) for k in kanaele.ARTEN.get(art, ())
                   if kanaele.KANAELE[k].video_dauer_max_s]
        if grenzen:
            unpassend = "CASE w.kanal " + " ".join(
                f"WHEN {lit(k)} THEN ({dauer} IS NULL OR NOT ({dauer} > 0 AND {dauer} <= {int(g)}))"
                for k, g in grenzen) + " ELSE false END"
    mit_datei = f" OR x.medien_datei = {datei}" if datei is not None else ""
    bedingung = (f"EXISTS (SELECT 1 FROM unnest({feld}) AS w(kanal) WHERE NOT ({unpassend}) "
                 "AND NOT EXISTS (SELECT 1 FROM marketing.versandauftraege x WHERE x.kanal = w.kanal "
                 f"AND (x.quelle = {q}{mit_datei})))")
    schluessel = f"EXISTS (SELECT 1 FROM marketing.versandauftraege x WHERE x.quelle = {q})"
    vorsatz = f"'{QUELLE}:' || {kopf}.mandant || ':'"
    grenze = (f"({schluessel} OR (SELECT count(DISTINCT x.quelle) FROM marketing.versandauftraege x WHERE "
              f"left(x.quelle, length({vorsatz})) = {vorsatz} AND {_heute_sql('x.created_at')}) "
              f"< {int(tag_je_marke())})")
    return f"{bedingung} AND {grenze}", schluessel


def _plan_sql(arten, limit: int, marken_namen, pid: str | None = None, mit_grenze: bool = True,
              ausser_post_von=(), ohne_inhalt: bool = False, verteilt: str | None = None, offset: int = 0) -> str:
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
    zuerst = ""
    if verteilt is not None:
        bedingung, schluessel = _verteilt(verteilt, "p", namen=set(marken_namen))
        bedingungen.append(bedingung)
        zuerst = f"{schluessel}, "
    return ("SELECT p.id::text AS id, p.mandant, p.datum::text AS datum, p.art, p.titel, p.notiz, "
            "p.inhalt::text AS inhalt, k.name AS kampagne, k.kernbotschaft "
            "FROM marketing.kampagnen_plan p JOIN marketing.kampagnen k ON k.id = p.kampagne "
            "WHERE " + " AND ".join(bedingungen) + f" ORDER BY {zuerst}p.datum, p.erstellt_am, p.id LIMIT {int(limit)}{_ab(offset)}")


def _ab(offset: int) -> str:
    return f" OFFSET {int(offset)}" if offset else ""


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


def _textbeitraege(limit: int, pid: str | None = None, offset: int = 0) -> list[dict | None]:
    namen = _marken_ohne_bild()
    if not namen:
        return []
    zeilen = _lesen(lambda: _plan_sql(["post"], limit, namen, pid=pid, mit_grenze=pid is None,
                                      verteilt="textbeitrag" if pid is None else None, offset=offset))
    return [_textbeitrag(z) if isinstance(z, dict) and z.get("id") else None for z in zeilen]


def _textbeitrag_lesen(kennung: str) -> dict | None:
    return next((st for st in _textbeitraege(1, pid=kennung) if st), None)


LESER["textbeitrag"] = _textbeitrag_lesen
LISTEN["textbeitrag"] = _textbeitraege


# ---------------------------------------------------------------- Bildbeitrag (Task 4, Migration 122)

def _ordner() -> list[str]:
    """Wo Medien liegen: erzeugte und hochgeladene (MARKETING_MEDIEN_ORDNER) und die des Bild-Arbeiters
    (MARKETING_BILD_ORDNER) - wie pult._datei_existiert und video._medien_pfad."""
    return [o.strip() for o in (os.environ.get("MARKETING_MEDIEN_ORDNER", ""),
                                os.environ.get("MARKETING_BILD_ORDNER", "")) if o.strip()]


def _sichtbar(name: str, marke: str) -> bool:
    """Die Datei gehoert der Marke oder ist gemeinsam (medien_mandant) und ist fuer keine andere eingetragen. Eine
    niemandem zugeordnete Datei geht nicht mit (Spec 7.4: nur zugeordnet oder gemeinsam)."""
    try:
        sicht = medien_mandant.sicht(marke)
    except HTTPException:
        return False
    if medien_mandant.ist_fremd(name, marke, sicht):
        return False
    n = name.casefold()
    return any(n == e.casefold() for e in (*sicht["eigene"], *sicht["gemeinsam"]))


def _datei_groesse(name: str, marke: str, endungen: tuple[str, ...]) -> int | None:
    """Groesse der Datei, wenn der Name schlicht ist (kein Pfad), die Endung passt, GENAU diese Datei in einem
    Medienordner liegt und sie fuer die Marke sichtbar ist. Sonst None."""
    if not isinstance(name, str) or not name or len(name) > 255 or name.startswith(".") or ".." in name \
            or any(z in name for z in "/\\:\x00") or any(ord(z) < 32 for z in name) \
            or not name.lower().endswith(endungen):
        return None
    pfad = next((p for p in (_im_ordner(o, name) for o in _ordner()) if p), None)
    if pfad is None:
        return None
    try:
        groesse = os.path.getsize(pfad)
    except OSError:
        return None
    return groesse if groesse > 0 and _sichtbar(name, marke) else None


def _bildmedium(name: str, marke: str) -> dict | None:
    """Ein Bild als Medium {name, art, bytes} - nur mit gueltigem Bildnamen (bilder._bilddatei_name_ok), wenn die
    Datei liegt und fuer die Marke sichtbar ist. Sonst None."""
    if not _bilddatei_name_ok(name):
        return None
    groesse = _datei_groesse(name, marke, kanaele.BILD_ENDUNGEN)
    return {"name": name, "art": "bild", "bytes": groesse} if groesse else None


def _bildbeitrag_sql(limit: int, kennung: str | None = None, offset: int = 0) -> str | None:
    """Bildbeitraege, deren LETZTER Bildauftrag fertig ist (Bild eingesetzt, Bildpruefung durch) und das nach dem
    Stichtag wurde; Marke eingerichtet, Eintrag nicht abgesagt, Kampagne bestaetigt. None ohne Stichtag."""
    ab, namen = stichtag(), _marken_liste(marken())
    if ab is None or not namen:
        return None
    nur = f" AND i.id = {lit(kennung)}::uuid" if kennung is not None else ""
    nur, zuerst = _ausschluss("bildbeitrag", "i", kennung, nur)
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
            f"ORDER BY {zuerst}b.geaendert_am, i.id LIMIT {int(limit)}{_ab(offset)}")


def _ausschluss(art: str, kopf: str, kennung: str | None, nur: str, datei: str | None = None,
                dauer: str | None = None) -> tuple[str, str]:
    """Nur beim Auflisten (ohne kennung): schon verteilte Stuecke weglassen, unberuehrte zuerst (_verteilt).
    Einzeln gelesen (abgeben, abgeschlossen) bleibt das Stueck sichtbar."""
    if kennung is not None:
        return nur, ""
    bedingung, schluessel = _verteilt(art, kopf, datei, dauer)
    return f"{nur} AND {bedingung}", f"{schluessel}, "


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


def _bildbeitraege(limit: int, kennung: str | None = None, offset: int = 0) -> list[dict | None]:
    """Je Zeile der Abfrage das Stueck oder None (verworfen) - so sieht /stuecke, ob die Seite voll war."""
    sql = _bildbeitrag_sql(limit, kennung, offset)
    if sql is None:
        return []
    return [_bildbeitrag(z) if isinstance(z, dict) and z.get("id") else None for z in _lesen(lambda: sql)]


def _bildbeitrag_lesen(kennung: str) -> dict | None:
    return next((st for st in _bildbeitraege(1, kennung) if st), None)


LESER["bildbeitrag"] = _bildbeitrag_lesen
LISTEN["bildbeitrag"] = _bildbeitraege


# ---------------------------------------------------------------- Newsletter-Anriss (Task 5)

_PLATZHALTER = ("{vorname}", "{abmeldelink}")      # setzt Sales je Empfaenger ein; auf einem Kanal gibt es keinen


def _wann(spalte: str) -> str | None:
    ab = stichtag()
    return f"{spalte} > {lit(ab)}::timestamptz" if ab is not None else None


def _nur(spalte: str, kennung: str | None) -> str:
    return f" AND {spalte} = {lit(kennung)}::uuid" if kennung is not None else ""


def _ohne_fuss(text: str) -> str:
    """Textfassung ohne den Pflicht-Fuss ('--' und alles danach) und ohne Absaetze mit Platzhaltern."""
    absaetze: list[str] = []
    for teil in (text or "").split("\n\n"):
        if teil.strip() == "--":
            break
        if teil.strip() and not any(p in teil for p in _PLATZHALTER):
            absaetze.append(teil.strip())
    return "\n\n".join(absaetze)


def _teaser_sql(limit: int, kennung: str | None = None, offset: int = 0) -> str | None:
    """Freigegebene Newsletter (die Schoenheitspruefung lief beim Einreichen), entschieden nach dem Stichtag, Marke
    eingerichtet; dazu die freigegebene Fassung - nie ein Entwurf. None ohne Stichtag oder Marke."""
    wann, namen = _wann("i.entschieden_am"), _marken_liste(marken())
    if wann is None or not namen:
        return None
    nur, zuerst = _ausschluss("teaser", "i", kennung, _nur("i.id", kennung))
    return ("SELECT i.id::text AS id, i.mandant, i.titel, f.format, f.felder, f.bloecke, f.seite "
            "FROM marketing.inhalte i "
            "JOIN marketing.inhalt_fassungen f ON f.inhalt = i.id AND f.fassung = i.freigegebene_fassung "
            f"WHERE i.art = 'newsletter' AND i.status = 'freigegeben' AND {wann} AND i.mandant IN {namen}"
            f"{nur} ORDER BY {zuerst}i.entschieden_am, i.id LIMIT {int(limit)}{_ab(offset)}")


def _json(wert):
    if isinstance(wert, str):
        try:
            return json.loads(wert)
        except ValueError:
            return None
    return wert


def _teaser(z: dict) -> dict | None:
    """Festlegung der Koordination (25.12.): der Anriss geht OHNE Bild hinaus, nur Text mit Link. Sales haengt nur
    Dateien an, deren Name dem Muster erzeugter Stuecke folgt; das Bild eines Newsletters kann jeder Name sein (auch
    ein hochgeladenes, oft das Logo)."""
    marke = str(z.get("mandant") or "")
    felder = _json(z.get("felder"))
    felder = felder if isinstance(felder, dict) else {}
    betreff = str(felder.get("betreff") or "").strip()
    vorschau = str(felder.get("vorschautext") or "").strip()
    try:
        if z.get("format") == "bloecke" and isinstance(dok := _json(z.get("bloecke")), dict):
            text = bloecke_mjml.text_fassung(dok, {})
        elif z.get("format") == "seite" and isinstance(s := _json(z.get("seite")), dict):
            text = seite_mail.text_fassung(s, {})
        else:
            return None
    except (seite.SeiteFehler, bloecke_mjml.RenderFehler, KeyError, TypeError, ValueError):
        return None
    titel = betreff or str(z.get("titel") or "").strip()
    kurz = vorschau or titel
    lang = _ohne_fuss(text) or kurz
    if not titel:
        return None
    return {"art": "teaser", "kennung": str(z.get("id")), "marke": marke, "titel": titel, "kampagne": "",
            "texte": {"titel": titel, "text_kurz": kanaele.kuerzen(kurz, TEXT_KURZ_MAX),
                      "text_lang": kanaele.kuerzen(lang, TEXT_LANG_MAX)},
            "medium": None, "zeigt_person": False}


def _teaser_liste(limit: int, kennung: str | None = None, offset: int = 0) -> list[dict | None]:
    """Je Zeile der Abfrage das Stueck oder None (verworfen) - so sieht /stuecke, ob die Seite voll war."""
    sql = _teaser_sql(limit, kennung, offset)
    if sql is None:
        return []
    return [_teaser(z) if isinstance(z, dict) and z.get("id") else None for z in _lesen(lambda: sql)]


def _erstes(liste: Callable[..., list[dict]]) -> Callable[[str], dict | None]:
    def lesen(kennung: str) -> dict | None:
        return next((st for st in liste(1, kennung) if st), None)
    return lesen


LESER["teaser"] = _erstes(_teaser_liste)
LISTEN["teaser"] = _teaser_liste


# ---------------------------------------------------------------- Reels (Task 5)

_VIDEO_NAME = re.compile(r"^vid-([0-9a-f]{8})-[a-z0-9-]{1,40}\.mp4$")      # wie db/072


def _videomedium(name, kennung: str, marke: str, dauer) -> dict | None:
    """Das fertige Video als Medium. Der Name muss zum Video-Auftrag passen (vid-<erste 8 Zeichen der Kennung>-),
    die Datei liegen und fuer die Marke sichtbar sein. Reels sind 9:16, also hochkant."""
    treffer = _VIDEO_NAME.fullmatch(name) if isinstance(name, str) else None
    if treffer is None or treffer.group(1) != kennung.replace("-", "")[:8]:
        return None
    groesse = _datei_groesse(name, marke, kanaele.VIDEO_ENDUNGEN)
    if not groesse:
        return None
    try:
        sekunden = float(dauer) if dauer is not None and not isinstance(dauer, bool) else None
    except (TypeError, ValueError):
        sekunden = None
    return {"name": name, "art": "video", "bytes": groesse, "dauer_s": sekunden, "hochkant": True}


def _reel_sql(limit: int, kennung: str | None = None, offset: int = 0) -> str | None:
    """Fertige Reels ohne Auftrag (Pult, Agent): nicht archiviert, ohne Schluessel auftrag im Briefing (die laufen
    ueber das Auftragsbuch), fertig geworden nach dem Stichtag, Marke eingerichtet."""
    wann, namen = _wann("v.geaendert_am"), _marken_liste(marken())
    if wann is None or not namen:
        return None
    nur, zuerst = _ausschluss("reel", "v", kennung, _nur("v.id", kennung), datei="v.datei", dauer="v.dauer_s")
    return ("SELECT v.id::text AS id, v.mandant, v.titel, v.datei, v.dauer_s, v.briefing "
            "FROM marketing.video_auftraege v "
            "WHERE v.status = 'fertig' AND NOT v.archiviert AND v.datei IS NOT NULL "
            f"AND NOT (v.briefing ? 'auftrag') AND {wann} AND v.mandant IN {namen}{nur} "
            f"ORDER BY {zuerst}v.geaendert_am, v.id LIMIT {int(limit)}{_ab(offset)}")


def _reel(z: dict) -> dict | None:
    briefing = _json(z.get("briefing"))
    if not isinstance(briefing, dict) or "auftrag" in briefing:
        return None
    marke, kennung = str(z.get("mandant") or ""), str(z.get("id") or "")
    medium = _videomedium(z.get("datei"), kennung, marke, z.get("dauer_s"))
    titel = str(z.get("titel") or "").strip()
    if medium is None or not titel:
        return None
    hook, thema = (str(briefing.get(k) or "").strip() for k in ("hook", "thema"))
    kurz = " ".join(t for t in (hook, thema) if t) or titel
    lang = str(briefing.get("sprechertext") or "").strip() or kurz
    return {"art": "reel", "kennung": kennung, "marke": marke, "titel": titel, "kampagne": "",
            "texte": {"titel": titel, "text_kurz": kanaele.kuerzen(kurz, TEXT_KURZ_MAX),
                      "text_lang": kanaele.kuerzen(lang, TEXT_LANG_MAX)},
            "medium": medium, "zeigt_person": False}


def _reel_liste(limit: int, kennung: str | None = None, offset: int = 0) -> list[dict | None]:
    """Je Zeile der Abfrage das Stueck oder None (verworfen) - so sieht /stuecke, ob die Seite voll war."""
    sql = _reel_sql(limit, kennung, offset)
    if sql is None:
        return []
    return [_reel(z) if isinstance(z, dict) and z.get("id") else None for z in _lesen(lambda: sql)]


LESER["reel"] = _erstes(_reel_liste)
LISTEN["reel"] = _reel_liste


# ---------------------------------------------------------------- Eigene Reel-Auftraege (Task 5)

_EIGENE = "a.von = 'marketing' AND a.an = 'marketing' AND a.art = 'reel'"     # nie ein Auftrag von Sales


def _auftrag_sql(limit: int, kennung: str | None = None, offset: int = 0) -> str | None:
    """Eigene Reel-Auftraege (Marketing an Marketing, etwa aus dem Kalender) im Stand erzeugt: Video fertig,
    Beitragstexte im Ergebnis. Geaendert nach dem Stichtag, Marke eingerichtet."""
    wann, namen = _wann("a.geaendert"), _marken_liste(marken())
    if wann is None or not namen:
        return None
    nur, zuerst = _ausschluss("auftrag", "a", kennung, _nur("a.id", kennung), datei="v.datei", dauer="v.dauer_s")
    return ("SELECT a.id::text AS id, a.mandant, a.von, a.an, a.ergebnis, v.id::text AS video, v.datei, v.dauer_s "
            "FROM auftrag.auftraege a "
            "JOIN marketing.video_auftraege v ON v.id::text = a.ergebnis->>'video' "
            f"WHERE {_EIGENE} AND a.stand = 'erzeugt' AND v.status = 'fertig' AND v.mandant = a.mandant "
            f"AND {wann} AND a.mandant IN {namen}{nur} "
            f"ORDER BY {zuerst}a.geaendert, a.id LIMIT {int(limit)}{_ab(offset)}")


def _auftrag(z: dict) -> dict | None:
    if z.get("von") != "marketing" or z.get("an") != "marketing":
        return None
    ergebnis = _json(z.get("ergebnis"))
    if not isinstance(ergebnis, dict) or ergebnis.get("datei") != z.get("datei"):
        return None
    texte = {k: str(ergebnis.get(k) or "").strip() for k in ("titel", "text_lang", "text_kurz")}
    if not all(texte.values()):
        return None
    marke = str(z.get("mandant") or "")
    medium = _videomedium(z.get("datei"), str(z.get("video") or ergebnis.get("video") or ""), marke,
                          z.get("dauer_s"))
    if medium is None:
        return None
    return {"art": "auftrag", "kennung": str(z.get("id")), "marke": marke, "titel": texte["titel"], "kampagne": "",
            "texte": {"titel": texte["titel"], "text_kurz": kanaele.kuerzen(texte["text_kurz"], TEXT_KURZ_MAX),
                      "text_lang": kanaele.kuerzen(texte["text_lang"], TEXT_LANG_MAX)},
            "medium": medium, "zeigt_person": False}


def _auftrag_liste(limit: int, kennung: str | None = None, offset: int = 0) -> list[dict | None]:
    """Je Zeile der Abfrage das Stueck oder None (verworfen) - so sieht /stuecke, ob die Seite voll war."""
    sql = _auftrag_sql(limit, kennung, offset)
    if sql is None:
        return []
    return [_auftrag(z) if isinstance(z, dict) and z.get("id") else None for z in _lesen(lambda: sql)]


LESER["auftrag"] = _erstes(_auftrag_liste)
LISTEN["auftrag"] = _auftrag_liste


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


@router.get("/stand")
def stand(x_bild_key: str | None = Header(None)):
    """Was diese API gerade aus ihrer Umgebung liest - nur Namen und Zaehlungen, nie ein Wert aus
    MARKETING_VERTEILER_MARKEN (kein Link, keine Schlagworte, keine Vorlage, keine Kanalnamen). Fuer die Ausroll-Liste:
    belegt, dass der Arbeiter diese API meint und welche Marken sie lesbar findet. Liest keine Datenbank."""
    _bild_schluessel(x_bild_key)
    return {"verteiler": "an" if verteiler_an() else "aus", "kalender": "an" if kalender_an() else "aus",
            "bestellen": "an" if kostenschalter.an() else "aus", "stichtag": stichtag() is not None,
            "tag_je_marke": tag_je_marke(),
            "marken_gesetzt": bool(os.environ.get("MARKETING_VERTEILER_MARKEN", "").strip()),
            "marken": {n: {"kanaele": len(m.kanaele), "link": bool(m.link), "schlagworte": len(m.schlagworte),
                           "bild": bool(m.bild), "newsletter_vorlage": bool(m.newsletter_vorlage)}
                       for n, m in sorted(marken().items())}}


@router.get("/stuecke")
def stuecke(limit: int = Query(1, ge=1, le=10), x_bild_key: str | None = Header(None)):
    """Hoechstens `limit` fertige Stuecke mit allem, was der Arbeiter braucht, und der Liste der NOCH OFFENEN
    Kanaele. Leer, wenn der Schalter aus ist, der Stichtag fehlt oder keine Marke eingerichtet ist;
    Textbeitraege nur, wenn auch die Kalender-Ausfuehrung an ist."""
    _bild_schluessel(x_bild_key)
    if not verteiler_an() or stichtag() is None or not marken() or tag_je_marke() <= 0:
        return {"stuecke": []}
    gefunden: list[dict] = []
    for art in REIHENFOLGE:
        if art == "textbeitrag" and not kalender_an():
            continue
        liste = LISTEN.get(art)
        if liste is None:
            continue
        # Weiterblaettern (Behebungsrunde 2): Stuecke, die der Leser verwirft (Datei fehlt, nicht zugeordnet,
        # unlesbar) oder ohne offenen Kanal, sind "unberuehrt" und stehen vorn - nach der ersten Seite aufzuhoeren
        # hiesse, zehn solche halten jedes brauchbare auf. Hoechstens SEITEN_MAX Seiten, Ende bei einer kurzen Seite.
        for seite in range(SEITEN_MAX):
            zeilen = liste(KANDIDATEN_MAX, offset=seite * KANDIDATEN_MAX)
            for roh in zeilen:
                if not isinstance(roh, dict):
                    continue
                st = {**roh, "art": art}
                if not st.get("marke") or st["marke"] not in marken():
                    continue
                offen = _offen(st)
                if offen:
                    gefunden.append(_antwort(st, offen))
                    if len(gefunden) >= limit:
                        return {"stuecke": gefunden}
            if len(zeilen) < KANDIDATEN_MAX:
                break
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


def _abschluss_auftrag(st: dict, kanal_namen: list[str]) -> dict:
    """Eigener Reel-Auftrag erzeugt -> wartet_freigabe in EINER Anweisung, nur wenn fuer jeden passenden Kanal ein
    Versandauftrag mit der quelle existiert. Fertig wird er erst in /aufraeumen."""
    q = quelle(st["marke"], st["art"], st["kennung"])
    liste = "ARRAY[" + ", ".join(lit(k) for k in kanal_namen) + "]::text[]"
    zeile = _schreiben(lambda:
        f"SELECT CASE WHEN {_EIGENE} AND a.stand = 'erzeugt' "
        f"AND NOT EXISTS (SELECT 1 FROM unnest({liste}) AS w(kanal) WHERE NOT EXISTS ("
        f"SELECT 1 FROM marketing.versandauftraege v WHERE v.quelle = {lit(q)} AND v.kanal = w.kanal)) "
        "THEN auftrag.stand_setzen(a.id, 'erzeugt', 'wartet_freigabe') END AS ok "
        f"FROM auftrag.auftraege a WHERE a.id = {lit(st['kennung'])}::uuid")
    if zeile.get("ok") is True:
        return {"ok": True, "stand": "wartet_freigabe"}
    return _nein("offen")


ABSCHLUSS: dict[str, Callable[[dict, list[str]], dict]] = {"textbeitrag": _abschluss_textbeitrag,
                                                           "auftrag": _abschluss_auftrag}


@router.post("/aufraeumen")
def aufraeumen(x_bild_key: str | None = Header(None)):
    """Eigene Reel-Auftraege wartet_freigabe -> fertig, sobald es Versandauftraege mit ihrer quelle gibt und keiner
    mehr offen ist (Sales hat jeden angenommen oder abgelehnt). Eine Anweisung; {ok, fertig: Anzahl}."""
    _bild_schluessel(x_bild_key)
    if not verteiler_an():
        return _nein("aus")
    q = f"'{QUELLE}:' || a.mandant || ':auftrag:' || a.id::text"
    zeile = _schreiben(lambda:
        "SELECT count(*) FILTER (WHERE auftrag.stand_setzen(a.id, 'wartet_freigabe', 'fertig')) AS n "
        f"FROM auftrag.auftraege a WHERE {_EIGENE} AND a.stand = 'wartet_freigabe' "
        f"AND EXISTS (SELECT 1 FROM marketing.versandauftraege v WHERE v.quelle = {q}) "
        f"AND NOT EXISTS (SELECT 1 FROM marketing.versandauftraege v WHERE v.quelle = {q} AND v.status = 'offen')")
    try:
        return {"ok": True, "fertig": int(zeile.get("n") or 0)}
    except (TypeError, ValueError):
        return {"ok": True, "fertig": 0}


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
    tagesgrenze, fremder_link, ki_zeile_fehlt) oder dem Grund der DB-Funktion; zu lange Texte 422, unbekanntes Stueck 404."""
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
    absage = _inhalt_absage(st, nachricht, betreff)
    if absage:
        return _nein(absage)
    grenze = tag_je_marke()
    if grenze <= 0:
        return _nein("tagesgrenze")
    medium = _medium(st)
    st["_datei"] = medium.name if (mit_medium and medium is not None) else ""
    try:
        zeile = _schreiben(lambda: _abgeben_sql(st, kanal, nachricht, betreff, grenze))
    except HTTPException as e:
        # Migration 123: eine zweite gleichzeitige Abgabe scheitert am Index - das ist "schon da". Erkannt am Namen
        # des Index, denn der Text der Meldung haengt an der Sprache des Servers. Ohne den Index aendert sich nichts.
        if e.status_code == 422 and EINMAL_INDEX in str(e.detail):
            return _nein("schon_da")
        raise
    return _ergebnis(zeile.get("r"))


EINMAL_INDEX = "versandauftraege_verteiler_einmal"   # db/123_verteiler_einmal.sql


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
    Textbeitrag), nur ohne verknuepften Inhalt und ohne den Vermerk "nicht automatisch" (die bleiben beim Menschen
    und sollen die anderen nicht verdraengen)."""
    sql = _plan_sql(KALENDER_ARTEN, limit, list(marken()), ausser_post_von=_marken_ohne_bild(), ohne_inhalt=True)
    return sql.replace(" ORDER BY ", f" AND strpos(p.notiz, {lit(VERMERKE['nicht_automatisch'])}) = 0 ORDER BY ", 1)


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


# ---------------------------------------------------------------- Kalender: Video (Task 6)

def _video_sql(pid: str, marke: str, eingabe: dict, alt: str, neu: str | None) -> str:
    """EINE Anweisung: noch faellig (wie gelesen, ohne Inhalt, Notiz unveraendert) und noch kein Auftrag mit
    eingabe.plan = pid, dann auftrag.anlegen und plan_aendern(... 'erledigt' ...). `da` sieht den Stand VOR der
    Anweisung (ein Auftrag aus einem frueheren Lauf), die CTE wird genau einmal ausgewertet."""
    faellig = _plan_sql(("video",), 1, [marke], pid=pid, ohne_inhalt=True)
    feld = lit(neu) if neu is not None else "NULL"
    schon = f"EXISTS (SELECT 1 FROM auftrag.auftraege a WHERE a.eingabe->>'plan' = {lit(pid)})"
    return (f"WITH n AS (SELECT (SELECT CASE WHEN {schon} THEN NULL ELSE "
            f"auftrag.anlegen('marketing', 'marketing', {lit(marke)}, {lit(marke)}, 'reel', "
            f"{lit(json.dumps(eingabe, ensure_ascii=False))}::jsonb) END "
            f"FROM ({faellig}) f WHERE f.notiz = {lit(alt)}) AS a, {schon} AS da) "
            "SELECT n.a::text AS auftrag, n.da, CASE WHEN n.a IS NOT NULL THEN "
            f"marketing.plan_aendern({lit(pid)}::uuid, 'erledigt', NULL, NULL, {feld}, NULL) END AS s FROM n")


@router.post("/kalender/{pid}/video")
def kalender_video(pid: str, x_bild_key: str | None = Header(None)):
    """Eintrag video -> eigener Reel-Auftrag im Auftragsbuch (Marketing an Marketing), Eintrag erledigt. NUR mit
    Kosten-Schalter MARKETING_BESTELLEN=an - sonst kein SQL. Marke, Laden und Thema kommen aus dem Eintrag; die
    Tagesgrenze des Auftragsbuchs kommt als Grund zurueck. Den Rest machen Auftrags-Arbeiter und Verteiler."""
    _bild_schluessel(x_bild_key)
    if not kalender_an():
        return _nein("aus")
    pid = _plan_id(pid)
    if not kostenschalter.an():
        return _nein("kostenschalter")
    z = _lesen_einer(lambda: _plan_sql(("video",), 1, list(marken()), pid=pid, ohne_inhalt=True))
    if not isinstance(z, dict) or z.get("mandant") not in marken():
        return _nein("nicht_faellig")
    marke, alt = str(z["mandant"]), str(z.get("notiz") or "")
    titel, notiz = str(z.get("titel") or "").strip(), _ohne_vermerke(alt)
    thema = kanaele.kuerzen("\n".join(t for t in (titel, notiz) if t), 300)    # auftrag_texte.THEMA_MAX
    eingabe = {"thema": thema, "notiz": notiz, "plan": pid}
    neu = notiz_mit(alt, VERMERK_AUSGEFUEHRT.format(datum=_datum_heute()))
    try:
        zeile = _schreiben(lambda: _video_sql(pid, marke, eingabe, alt, neu))
    except HTTPException as e:
        if e.status_code != 422:
            raise
        return _nein(str(e.detail)[:300])                    # etwa die Tagesgrenze des Auftragsbuchs
    if zeile.get("auftrag"):
        return {"ok": True, "auftrag": str(zeile["auftrag"])}
    return _nein("schon_da" if zeile.get("da") is True else "nicht_faellig")


# ---------------------------------------------------------------- Kalender: Newsletter (Task 6)

def _newsletter_auftrag(z: dict) -> str:
    """Fester Satz fuer die eine Chat-Runde; Titel, Kampagne, Kernbotschaft und Notiz kommen aus dem Eintrag."""
    teile = [f'Schreibe diesen Newsletter fuer den Kampagnen-Eintrag "{str(z.get("titel") or "").strip()}".']
    for name, wert in (("Kampagne", z.get("kampagne")), ("Kernbotschaft", z.get("kernbotschaft")),
                       ("Notiz", _ohne_vermerke(str(z.get("notiz") or "")))):
        if str(wert or "").strip():
            teile.append(f"{name}: {str(wert).strip()}")
    teile.append("Behalte Aufbau und Gestaltung der Vorlage bei und fuelle alle Texte passend aus.")
    return kanaele.kuerzen("\n".join(teile), _chat.NACHRICHT_MAX)


@router.post("/kalender/{pid}/newsletter")
def kalender_newsletter(pid: str, x_bild_key: str | None = Header(None)):
    """Eintrag newsletter -> neuer Entwurf aus der Vorlage der Marke, Eintrag erledigt und verknuepft, dann eine
    Chat-Runde. Anlegen und Verknuepfen sind EINE Anweisung (Sicherung: kampagnen_plan.inhalt IS NULL, unter
    FOR UPDATE): scheitert das Verknuepfen, gibt es auch keinen Entwurf, und ein Neustart legt nie einen zweiten an.
    Einreichen macht /kalender/einreichen, freigeben nur ein Mensch."""
    _bild_schluessel(x_bild_key)
    if not kalender_an():
        return _nein("aus")
    pid = _plan_id(pid)
    z = _lesen_einer(lambda: _plan_sql(("newsletter",), 1, list(marken()), pid=pid))
    m = marken().get(str((z or {}).get("mandant") or "")) if isinstance(z, dict) else None
    if m is None:
        return _nein("nicht_faellig")
    if z.get("inhalt"):
        return _nein("schon_da")
    if not m.newsletter_vorlage:
        return _nein("keine_vorlage")
    marke, alt = str(z["mandant"]), str(z.get("notiz") or "")
    neu = notiz_mit(alt, VERMERK_AUSGEFUEHRT.format(datum=_datum_heute()))
    feld = lit(neu) if neu is not None else "NULL"

    def verknuepfen(ausdruck: str) -> str:
        """Den Eintrag sperren, den Entwurf NUR fuer einen noch unverknuepften Eintrag anlegen und im selben Zug
        verknuepfen. Kein passender Eintrag -> nichts angelegt (id NULL)."""
        return ("WITH p AS (SELECT p.id FROM marketing.kampagnen_plan p WHERE "
                f"p.id = {lit(pid)}::uuid AND p.inhalt IS NULL AND p.status IN ('geplant', 'verschoben') "
                f"AND p.notiz = {lit(alt)} FOR UPDATE), "
                f"n AS (SELECT {ausdruck} AS id FROM p), "
                f"s AS (SELECT marketing.plan_aendern(p.id, 'erledigt', NULL, NULL, {feld}, n.id) AS s FROM p, n) "
                "SELECT (SELECT n.id::text FROM n) AS id, (SELECT s.s FROM s) AS s")
    try:
        i = _pult.newsletter_anlegen(m.newsletter_vorlage, str(z.get("titel") or "").strip(), marke,
                                     verknuepfen=verknuepfen)
    except HTTPException as e:
        if e.status_code not in (409, 422):
            raise
        return _nein("keine_vorlage")                        # Vorlage fehlt, ist nicht freigegeben oder passt nicht
    if i is None:
        return _nein("schon_da")                             # inzwischen verknuepft oder geaendert: nichts angelegt
    _chat._chat_senden(i, _newsletter_auftrag(z), {"von": "kalender", "plan": pid})
    return {"ok": True, "inhalt": i}


# ---------------------------------------------------------------- Kalender: Vermerk (Task 6)

@router.post("/kalender/{pid}/vermerk")
def kalender_vermerk(pid: str, payload: dict = Body(...), x_bild_key: str | None = Header(None)):
    """Rumpf {satz}: einer der festen Saetze (VERMERKE_VOM_ARBEITER) einmal an die Notiz eines faelligen Eintrags.
    Freier Text 422. Der Stand bleibt; der Mensch sieht, warum nichts geschah."""
    _bild_schluessel(x_bild_key)
    satz = payload.get("satz") if isinstance(payload, dict) else None
    if not isinstance(satz, str) or satz not in VERMERKE_VOM_ARBEITER:
        raise HTTPException(422, "Unbekannter Vermerk")
    if not kalender_an():
        return _nein("aus")
    pid = _plan_id(pid)
    z = _lesen_einer(lambda: _plan_sql(KALENDER_ARTEN, 1, list(marken()), pid=pid, mit_grenze=False,
                                       ohne_inhalt=True))
    if not isinstance(z, dict):
        return _nein("nicht_faellig")
    alt = str(z.get("notiz") or "")
    neu = notiz_mit(alt, VERMERKE[satz])
    if neu is None:
        return _nein("schon_da")
    zeile = _schreiben(lambda: _vermerk_sql(pid, alt, neu))
    return {"ok": True} if zeile.get("s") else _nein("nicht_faellig")


def _vermerk_sql(pid: str, alt: str, neu: str) -> str:
    return ("SELECT CASE WHEN p.status IN ('geplant', 'verschoben') "
            f"AND p.notiz = {lit(alt)} THEN marketing.plan_aendern(p.id, NULL, NULL, NULL, {lit(neu)}, NULL) END AS s "
            f"FROM marketing.kampagnen_plan p WHERE p.id = {lit(pid)}::uuid")


# ---------------------------------------------------------------- Kalender: Newsletter einreichen (Task 6)

KALENDER_VON = "kalender"         # so steht es als Einreicher in marketing.inhalte - kein Mensch, kein Name


def _einreichen_sql(offset: int = 0) -> str | None:
    """Bis zu EINREICHEN_KANDIDATEN Newsletter, die die Kalender-Ausfuehrung angelegt hat und deren Chat-Runde
    fertig ist: noch Entwurf, nie eingereicht, keine Rueckmeldung, keine laufende Runde, kein offener oder laufender
    Bildauftrag (pult_einreichen wuerde offene verwerfen), und die NEUESTE Fassung ist die der Kalender-Runde (hat
    ein Mensch weitergeschrieben, reicht der Mensch ein). Der Eintrag traegt noch keinen der Vermerke "eingereicht"
    oder "Schoenheitspruefung nicht bestanden" (ein Mensch hat vielleicht zurueckgezogen). Leere Bildplaetze prueft
    kalender_einreichen am Dokument."""
    namen = _marken_liste(marken())
    if not namen:
        return None
    vorsatz = VERMERK_EINGEREICHT.split("{", 1)[0].strip()
    return ("SELECT i.id::text AS id, i.mandant, p.id::text AS plan, p.notiz, f.fassung, f.format, f.bloecke, "
            "f.seite FROM marketing.inhalte i JOIN marketing.kampagnen_plan p ON p.inhalt = i.id "
            "JOIN LATERAL (SELECT x.fassung, x.format, x.bloecke, x.seite FROM marketing.inhalt_fassungen x "
            "WHERE x.inhalt = i.id ORDER BY x.fassung DESC LIMIT 1) f ON true "
            "WHERE i.art = 'newsletter' AND i.status = 'entwurf' AND i.eingereicht_am IS NULL "
            f"AND p.art = 'newsletter' AND p.status = 'erledigt' AND i.mandant IN {namen} "
            f"AND strpos(p.notiz, {lit(vorsatz)}) = 0 AND strpos(p.notiz, {lit(VERMERKE['schoenheit'])}) = 0 "
            f"AND length(p.notiz) <= {NOTIZ_MAX - 80} "
            "AND EXISTS (SELECT 1 FROM marketing.chat_auftraege a WHERE a.inhalt = i.id "
            f"AND a.kontext->>'von' = {lit(KALENDER_VON)} AND a.kontext->>'plan' = p.id::text "
            "AND a.status = 'fertig' AND a.fassung_nachher = f.fassung) "
            "AND NOT EXISTS (SELECT 1 FROM marketing.chat_auftraege a WHERE a.inhalt = i.id "
            "AND a.status IN ('offen', 'in_arbeit', 'wartet')) "
            "AND NOT EXISTS (SELECT 1 FROM marketing.rueckmeldungen r WHERE r.inhalt = i.id) "
            "AND NOT EXISTS (SELECT 1 FROM marketing.bild_auftraege b WHERE b.inhalt = i.id "
            "AND b.status IN ('offen', 'in_arbeit')) "
            f"ORDER BY i.erstellt_am, i.id LIMIT {EINREICHEN_KANDIDATEN}{_ab(offset)}")


EINREICHEN_KANDIDATEN = 5


def _plaetze_gefuellt(z: dict) -> bool:
    """Kein leerer Bildplatz in der neuesten Fassung (Bloecke oder Collage) - sonst wartet das Einreichen."""
    if z.get("format") == "seite":
        doc = _json(z.get("seite"))
        plaetze = bildplaetze.finde_seite(doc) if isinstance(doc, dict) else []
    else:
        doc = _json(z.get("bloecke"))
        plaetze = bildplaetze.finde(doc) if isinstance(doc, dict) else []
    return not any(p.leer for p in plaetze)


def _einreichen_mit_vermerk_sql(i: str, n: int, plan: str, alt: str, neu: str, seite_: bool) -> str:
    """Einreichen und Vermerk in EINER Anweisung: der Eintrag wird gesperrt (Notiz unveraendert), dann reicht
    pult_einreichen bzw. pult_seite_einreichen ein; nur mit einer Fassung als Ergebnis kommt der Vermerk an den
    Eintrag. Lehnt die Datenbank ab, faellt die ganze Anweisung - kein Vermerk, der naechste Takt versucht es neu."""
    p = (f"WITH p AS (SELECT p.id FROM marketing.kampagnen_plan p WHERE p.id = {lit(plan)}::uuid "
         f"AND p.notiz = {lit(alt)} FOR UPDATE), ")
    if seite_:
        e = (f"e AS (SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM p) THEN NULL "
             f"ELSE marketing.pult_seite_einreichen({lit(i)}::uuid, {n}, {lit(KALENDER_VON)}) END AS fassung, "
             "false AS gesperrt) ")
    else:
        # Haertung 3: pult_einreichen reicht die NEUESTE Fassung ein, nicht eine bestimmte. Darum vorher (Stand der
        # Anweisung) die hoechste Fassung = n, und danach muss pult_einreichen genau n eingereicht haben - schrieb
        # jemand waehrend der Anweisung (pult_einreichen wartet auf die Sperre des Inhalts und sieht danach die neue
        # Fassung), bricht der Cast die ganze Anweisung ab: nichts eingereicht, kein Vermerk.
        fmt = _pult.neuestes_format_sql(i)
        hoechste = f"(SELECT max(x.fassung) FROM marketing.inhalt_fassungen x WHERE x.inhalt = {lit(i)}::uuid)"
        e = (f"e AS (SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM p) THEN NULL WHEN {fmt} = 'seite' THEN NULL "
             f"WHEN {hoechste} IS DISTINCT FROM {int(n)} THEN NULL "
             f"ELSE marketing.pult_einreichen({lit(i)}::uuid, {lit(KALENDER_VON)}) END AS roh, "
             f"coalesce({fmt} = 'seite', false) AS gesperrt), "
             f"g AS (SELECT CASE WHEN e.roh IS NULL OR e.roh = {int(n)} THEN e.roh "
             f"ELSE ({lit(FASSUNG_GEWECHSELT)} || e.roh)::int END AS fassung, e.gesperrt FROM e) ")
        return (p + e + "SELECT g.fassung, g.gesperrt, CASE WHEN g.fassung IS NOT NULL THEN (SELECT marketing."
                f"plan_aendern(p.id, NULL, NULL, NULL, {lit(neu)}, NULL) FROM p) END AS s FROM g")
    return (p + e + "SELECT e.fassung, e.gesperrt, CASE WHEN e.fassung IS NOT NULL THEN (SELECT marketing."
            f"plan_aendern(p.id, NULL, NULL, NULL, {lit(neu)}, NULL) FROM p) END AS s FROM e")


# Text des absichtlichen Cast-Fehlers (pult._db_grund gibt ihn als Grund weiter): keine eigene DB-Funktion noetig
FASSUNG_GEWECHSELT = "Inzwischen gibt es eine neuere Fassung, nicht eingereicht: "


def _notiz_setzen(plan: str, alt: str, satz: str) -> bool:
    """Vermerk an den (erledigten) Eintrag, nur wenn die Notiz seit dem Lesen gleich blieb."""
    neu = notiz_mit(alt, satz)
    if neu is None:
        return False
    zeile = _schreiben(lambda:
        f"SELECT CASE WHEN p.notiz = {lit(alt)} THEN marketing.plan_aendern(p.id, NULL, NULL, NULL, {lit(neu)}, "
        f"NULL) END AS s FROM marketing.kampagnen_plan p WHERE p.id = {lit(plan)}::uuid")
    return bool(zeile.get("s"))


@router.post("/kalender/einreichen")
def kalender_einreichen(x_bild_key: str | None = Header(None)):
    """Entscheidung 5 der Koordination: ein Newsletter aus dem Kalender wird nach bestandener Schoenheitspruefung
    selbst eingereicht (Einreicher "kalender"). Bloecke: claw/schoenheit.bloecke_pruefen ohne harten Befund;
    Collagen: seite_mail_dienst.einreichen_vorbereiten (dieselbe Pruefung wie beim Einreichen von Hand). Vorher
    wartet es, solange ein Bildauftrag offen ist oder ein Bildplatz leer. Einreichen und Vermerk sind EINE Anweisung:
    scheitert das Einreichen, steht kein Vermerk, und der naechste Takt versucht es wieder; der Vermerk schliesst
    den Newsletter danach aus, so reicht der Kalender nie zweimal ein. Freigeben bleibt beim Menschen, ebenso das
    Senden der Mail."""
    _bild_schluessel(x_bild_key)
    if not kalender_an():
        return _nein("aus")
    abgelehnt = None
    for seite in range(SEITEN_MAX):                          # weiterblaettern wie /stuecke (Behebungsrunde 2)
        sql = _einreichen_sql(seite * EINREICHEN_KANDIDATEN)
        kandidaten = _lesen(lambda: sql) if sql is not None else []
        for z in kandidaten:
            if not isinstance(z, dict) or not z.get("id") or not _plaetze_gefuellt(z):
                continue                                     # leerer Bildplatz: warten
            ergebnis = _kalender_einreichen_einer(z)
            if ergebnis.get("ok") or ergebnis.get("grund") in ("schoenheit", "nicht_faellig"):
                return ergebnis
            abgelehnt = ergebnis                             # die DB lehnt ab: der naechste bereite Kandidat
        if len(kandidaten) < EINREICHEN_KANDIDATEN:
            break
    return abgelehnt or _nein("nicht_faellig")


def _kalender_einreichen_einer(z: dict) -> dict:
    i, plan, alt = str(z["id"]), str(z.get("plan") or ""), str(z.get("notiz") or "")
    try:
        n = int(z.get("fassung"))
    except (TypeError, ValueError):
        return _nein("nicht_faellig")
    bestanden = True
    if z.get("format") == "seite":
        try:
            seite_mail_dienst.einreichen_vorbereiten(i, n)
        except HTTPException as e:
            if e.status_code != 422:
                raise
            bestanden = False
    else:
        dok = _json(z.get("bloecke"))
        befunde = schoenheit.bloecke_pruefen(dok) if isinstance(dok, dict) else [{"schwere": "hart"}]
        bestanden = not any(b.get("schwere") == "hart" for b in befunde)
    if not bestanden:
        return _nein("schoenheit") if _notiz_setzen(plan, alt, VERMERKE["schoenheit"]) else _nein("nicht_faellig")
    neu = notiz_mit(alt, VERMERK_EINGEREICHT.format(datum=_datum_heute()))
    if neu is None:
        return _nein("nicht_faellig")
    try:
        zeile = _schreiben(lambda: _einreichen_mit_vermerk_sql(i, n, plan, alt, neu, z.get("format") == "seite"))
    except HTTPException as e:
        if e.status_code not in (409, 422):
            raise
        return _nein(str(e.detail)[:300])                    # kein Vermerk: der naechste Takt versucht es wieder
    if zeile.get("fassung") is None:
        return _nein("nicht_faellig")                        # Eintrag inzwischen geaendert oder Format gewechselt
    return {"ok": True, "inhalt": i, "fassung": int(zeile["fassung"])}
