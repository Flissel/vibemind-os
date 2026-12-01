"""Newsletter-Uebersicht je Firma (lesend). Vorbild: sales-claw ui_marketing.uebersicht.

Reiter je Status mit Zahl, darunter Karten (Titel, Fassung, Datum, Status). "zurueckgegeben" ist
kein DB-Status, sondern ein Entwurf mit offener Rueckmeldung. Vorschauen und Bearbeiten folgen in
Stufe B; die Daten kommen aus /api/pult/inhalte.

Navigation (30.11.): die Seite ist die eine Anlaufstelle fuer Newsletter. Eine Karte fuehrt direkt in
den Editor (Bloecke oder Collage), sonst in die Formular-Ansicht; "Neu aus Vorlage" ist der Hauptknopf,
"Neue Collage" oeffnet das Formular hier (?neu=collage). Entwuerfe- und Editor-Liste leiten hierher.

Karten (01.12.): die ganze Karte oeffnet den Editor (Titel-Verweis deckt die Karte ab, ohne Skript); "Einreichen"
ist ein eigener kleiner Knopf. Oben ein Vorschaubild der neuesten Fassung (abgeschotteter Rahmen, verkleinert).
Statt "erstellt am" steht "geaendert vor ..." (neueste Fassung); zuletzt Geaendertes steht vorn."""
from __future__ import annotations

import math
import re
import urllib.parse
import uuid
from datetime import datetime, timezone

from starlette.concurrency import run_in_threadpool

from spaces.marketing.api.oberflaeche import daten
from spaces.marketing.api.oberflaeche.huelle import PFAD, Kontext, e, reiter

SEITE = f"{PFAD}/newsletter"
STATUS = ("entwurf", "zurueckgegeben", "eingereicht", "freigegeben", "abgelehnt")
CHIP = {"entwurf": "", "zurueckgegeben": "warn", "eingereicht": "akzent", "freigegeben": "gut", "abgelehnt": "schlecht"}
JE_SEITE = 24
EDITOR = f"{PFAD}/editor"
FORMULAR = f"{PFAD}/entwuerfe"
VORLAGEN = f"{PFAD}/vorlagen"
# Im Editor bearbeitbar: Entwurf (auch zurueckgegeben) und eingereicht (dort nur lesen), Format Bloecke/Collage
IM_EDITOR = ("entwurf", "eingereicht")
EDITOR_FORMATE = ("bloecke", "seite")

TEXTE = {
    "de": {
        "titel": "Newsletter",
        "status": "Status",
        "status_entwurf": "in Arbeit",
        "status_zurueckgegeben": "zurückgegeben",
        "status_eingereicht": "zur Freigabe",
        "status_freigegeben": "freigegeben",
        "status_abgelehnt": "verworfen",
        "leer": "Keine Newsletter mit diesem Status.",
        "fassung": "Fassung {n}",
        "keine_fassung": "Noch keine Fassung",
        "erstellt": "erstellt {datum}",
        "format_seite": "Collage",
        "format_bloecke": "Blöcke",
        "format_felder": "Felder",
        "rueckmeldungen": "Offene Rückmeldungen: {n}",
        "zurueck_seite": "‹ Zurück",
        "weiter_seite": "Weiter ›",
        "seite_von": "Seite {seite} von {letzte}",
        "hinweis": "Alle Newsletter der Firma. Eine Karte öffnet den Entwurf im Editor; freigeben und versenden "
                   "geht weiter nur in Sales.",
        "neu_vorlage": "Neu aus Vorlage",
        "neu_collage": "Neue Collage",
        "einreichen": "Einreichen",
        "einreichen_hilfe": "Rückmeldungen ansehen und zur Freigabe einreichen",
        "geaendert_eben": "gerade geändert",
        "geaendert_min": "geändert vor {n} Min.",
        "geaendert_std": "geändert vor {n} Std.",
        "geaendert_tag": "geändert vor 1 Tag",
        "geaendert_tage": "geändert vor {n} Tagen",
        "geaendert_datum": "geändert {datum}",
        "vorschaubild": "Vorschau von {titel}",
    },
    "en": {
        "titel": "Newsletters",
        "status": "Status",
        "status_entwurf": "in progress",
        "status_zurueckgegeben": "returned",
        "status_eingereicht": "awaiting approval",
        "status_freigegeben": "approved",
        "status_abgelehnt": "discarded",
        "leer": "No newsletters with this status.",
        "fassung": "Version {n}",
        "keine_fassung": "No version yet",
        "erstellt": "created {datum}",
        "format_seite": "Collage",
        "format_bloecke": "Blocks",
        "format_felder": "Fields",
        "rueckmeldungen": "Open feedback: {n}",
        "zurueck_seite": "‹ Previous",
        "weiter_seite": "Next ›",
        "seite_von": "Page {seite} of {letzte}",
        "hinweis": "All of the company's newsletters. A card opens the draft in the editor; approving and sending "
                   "still happen only in Sales.",
        "neu_vorlage": "New from template",
        "neu_collage": "New collage",
        "einreichen": "Submit",
        "einreichen_hilfe": "See feedback and submit for approval",
        "geaendert_eben": "changed just now",
        "geaendert_min": "changed {n} min ago",
        "geaendert_std": "changed {n} h ago",
        "geaendert_tag": "changed 1 day ago",
        "geaendert_tage": "changed {n} days ago",
        "geaendert_datum": "changed {datum}",
        "vorschaubild": "Preview of {titel}",
    },
}


def _zahl(roh) -> int:
    if isinstance(roh, bool):
        return 0
    try:
        return int(str(roh))
    except (TypeError, ValueError):
        return 0


def reiter_von(i: dict) -> str:
    st = str(i.get("status") or "")
    return "zurueckgegeben" if st == "entwurf" and _zahl(i.get("offene_rueckmeldungen")) > 0 else st


def verweis(status: str, seite: int = 1) -> str:
    q = [("status", status)] if status != "entwurf" else []
    if seite > 1:
        q.append(("seite", str(seite)))
    return SEITE + ("?" + urllib.parse.urlencode(q) if q else "")


def _iid(roh) -> str | None:
    try:
        return str(uuid.UUID(str(roh)))
    except ValueError:
        return None


def ziel(i: dict) -> str | None:
    """Wohin die Karte fuehrt: Editor (Bloecke/Collage), sonst Formular-Ansicht; Freigegebenes und Verworfenes nirgends."""
    iid = _iid(i.get("id"))
    if not iid or i.get("status") not in IM_EDITOR:
        return None
    return f"{EDITOR}/{iid}" if i.get("format") in EDITOR_FORMATE else f"{FORMULAR}/{iid}"


_ZONE_KURZ = re.compile(r"([+-]\d{2})$")


def _zeitpunkt(roh) -> datetime | None:
    """Zeitstempel aus Postgres-Text ('2026-11-28 10:00:00.123+00') oder ISO; ohne Zone gilt UTC."""
    text = str(roh or "").strip().replace(" ", "T", 1)
    if not text:
        return None
    text = _ZONE_KURZ.sub(r"\1:00", text)
    try:
        d = datetime.fromisoformat(text)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def stand_von(i: dict) -> str:
    """Letzte Aenderung (neueste Fassung), sonst Anlage - fuer Sortierung und Anzeige."""
    return str(i.get("geaendert_am") or i.get("erstellt_am") or "")


def geaendert(k: Kontext, roh, jetzt: datetime | None = None) -> str:
    d = _zeitpunkt(roh)
    if d is None:
        return ""
    jetzt = jetzt or datetime.now(timezone.utc)
    s = max(0, int((jetzt - d).total_seconds()))
    if s < 60:
        return k.t(TEXTE, "geaendert_eben")
    if s < 3600:
        return k.t(TEXTE, "geaendert_min", n=s // 60)
    if s < 86400:
        return k.t(TEXTE, "geaendert_std", n=s // 3600)
    tage = s // 86400
    if tage == 1:
        return k.t(TEXTE, "geaendert_tag")
    if tage < 30:
        return k.t(TEXTE, "geaendert_tage", n=tage)
    return k.t(TEXTE, "geaendert_datum", datum=k.datum(roh))


def vorschaubild(k: Kontext, i: dict) -> str:
    """Neueste Fassung verkleinert im abgeschotteten Rahmen (Editor-Vorschau, ohne Skript, ohne Klick)."""
    iid, n = _iid(i.get("id")), _zahl(i.get("fassungen"))
    if not iid or n < 1:
        return '<div class="karte-bild leer" aria-hidden="true"></div>'
    fmt = "seite" if i.get("format") == "seite" else "mail"
    q = urllib.parse.urlencode({"fassung": n, "format": fmt})
    name = k.t(TEXTE, "vorschaubild", titel=str(i.get("titel") or ""))
    return (f'<div class="karte-bild" aria-hidden="true"><iframe src="{e(EDITOR)}/{iid}/vorschau?{e(q)}" '
            f'sandbox="" loading="lazy" tabindex="-1" referrerpolicy="no-referrer" title="{e(name)}"></iframe></div>')


def karte(k: Kontext, i: dict) -> str:
    n = _zahl(i.get("fassungen"))
    st = reiter_von(i)
    fmt = str(i.get("format") or "")
    teile = [geaendert(k, i.get("geaendert_am")) or k.t(TEXTE, "erstellt", datum=k.datum(i.get("erstellt_am"))),
             k.t(TEXTE, "fassung", n=n) if n >= 1 else k.t(TEXTE, "keine_fassung")]
    if fmt in ("seite", "bloecke", "felder"):
        teile.append(k.t(TEXTE, f"format_{fmt}"))
    offen = _zahl(i.get("offene_rueckmeldungen"))
    rueck = f'<p class="meta">{e(k.t(TEXTE, "rueckmeldungen", n=offen))}</p>' if offen else ""
    chip = (f'<span class="chip {CHIP.get(st, "")}">{e(k.t(TEXTE, "status_" + st))}</span>'
            if st in STATUS else "")
    titel = e(str(i.get("titel") or ""))
    wohin = ziel(i)
    # Der Titel-Verweis deckt die ganze Karte ab (stil: a.karte-ganz::after); nur "Einreichen" liegt darueber
    kopf = f'<a class="karte-ganz" href="{e(wohin)}">{titel}</a>' if wohin else titel
    # Einreichen und Rueckmeldungen liegen in der Formular-Ansicht: eigener kleiner Knopf neben dem Status
    einreichen = (f'<a class="knopf klein" href="{e(FORMULAR)}/{e(_iid(i.get("id")) or "")}" '
                  f'title="{e(k.t(TEXTE, "einreichen_hilfe"))}">{e(k.t(TEXTE, "einreichen"))}</a>'
                  if wohin and wohin.startswith(EDITOR) and i.get("status") == "entwurf" else "")
    klasse = "karte mit-bild" + (" klickbar" if wohin else "")
    return (f'<article class="{klasse}">{vorschaubild(k, i)}<div class="karte-rumpf">'
            f'<p class="titel karte-titel">{kopf}</p>'
            f'<p class="meta">{e(" · ".join(teile))}</p>{rueck}'
            f'<p class="karte-fuss">{chip}{einreichen}</p></div></article>')


async def bauen(k: Kontext) -> tuple[str, str]:
    from spaces.marketing.api.oberflaeche import entwuerfe  # entwuerfe importiert dieses Modul
    k.hinweis = k.t(TEXTE, "hinweis")
    k.rahmen = True  # Vorschaubilder auf den Karten (frame-src 'self')
    k.aktionen = [(k.t(TEXTE, "neu_collage"), k.neu_ziel("collage"), False),
                  (k.t(TEXTE, "neu_vorlage"), VORLAGEN, True)]
    status = k.request.query_params.get("status", "entwurf")
    if status not in STATUS:
        status = "entwurf"
    alle = [i for i in await run_in_threadpool(daten.newsletter, k.firma) if i.get("art", "newsletter") == "newsletter"]
    zahlen = {s: sum(1 for i in alle if reiter_von(i) == s) for s in STATUS}
    gewaehlt = sorted((i for i in alle if reiter_von(i) == status), key=stand_von, reverse=True)
    letzte = max(1, math.ceil(len(gewaehlt) / JE_SEITE))
    try:
        seite = int(k.request.query_params.get("seite", "1"))
    except ValueError:
        seite = 1
    seite = min(max(seite, 1), letzte)
    nav = reiter([(s, k.t(TEXTE, "status_" + s), zahlen[s]) for s in STATUS], status,
                 lambda s: verweis(s), k.t(TEXTE, "status"))
    karten = "".join(karte(k, i) for i in gewaehlt[(seite - 1) * JE_SEITE:seite * JE_SEITE])
    inhalt = f'<div class="karten">{karten}</div>' if karten else f'<p class="leer">{e(k.t(TEXTE, "leer"))}</p>'
    blaettern = ""
    if letzte > 1:
        teile = []
        if seite > 1:
            teile.append(f'<a href="{e(verweis(status, seite - 1))}">{e(k.t(TEXTE, "zurueck_seite"))}</a>')
        teile.append(f'<span class="meta">{e(k.t(TEXTE, "seite_von", seite=seite, letzte=letzte))}</span>')
        if seite < letzte:
            teile.append(f'<a href="{e(verweis(status, seite + 1))}">{e(k.t(TEXTE, "weiter_seite"))}</a>')
        blaettern = f'<nav class="blaettern">{"".join(teile)}</nav>'
    return k.t(TEXTE, "titel"), entwuerfe.neu_formular(k) + nav + inhalt + blaettern
