"""Geschaeftsfakten fuer den Marketing-Agenten (Paket D2, 19.10.2026).

Der Agent schrieb ohne jedes Wissen ueber den Sales-Bestand - "ueber 470 Firmen" musste er raten. Jetzt bekommt er
zusammengefasste Kennzahlen aus dem Laden-Schema der Firma: Kontakte (Firmen/Personen), Pipeline-Stufen, Herkunft,
Bereiche, Einwilligungen, wie viele ein Newsletter hoechstens erreicht, Termine, Vertraege, Empfehlungslisten und
das Gespraechsvolumen der letzten sechs Monate.

User-Entscheid D1: NUR ZAHLEN - keine Namen, keine Adressen, keine Nachrichtentexte, keine KI-Auswertung privater
Gespraeche; Zahlen immer exakt. Als privat markierte Kontakte (`enrichment ? '_privat'`) zaehlen nirgends mit.

`newsletter_hoechstens` folgt der Versandregel (sales-mcp server._newsletter_empfaenger: opt_in, E-Mail, nicht
archiviert); Sperrliste und Adresspruefung leben im Sales-Code - darum "hoechstens", nicht "genau".

Welche Firma welches Schema hat, steht in MARKETING_FAKTEN_SCHEMAS ("firma:schema,..."); Vorgabe nur
vibemind:sales. fin2gether/Ivan erst mit dem Paket "Marketing fuer Ivan".
"""
from __future__ import annotations

import datetime as _dt
import os
import re

from fastapi import APIRouter, Header, HTTPException, Query

from spaces.marketing.api.bilder import _agent_schluessel
from spaces.marketing.api.plan import _mandant
from spaces.marketing.api.pult import _lesen_einer

router = APIRouter(prefix="/api/fakten")

VORGABE = "vibemind:sales"
# Gruppen nur aus festen Listen (Sicherheitspruefung 19.10.): Herkunft, Stufe, Einwilligung und Bereiche sind
# Freitext - ein Name dort waere sonst als Gruppenschluessel beim Agenten gelandet. Unbekanntes = 'sonstige'.
# Quellen: Prueflisten in sales-claw db/provision.sql (status, consent_status) und server.BEREICHE; Herkunft
# hat keine Prueflist, darum die gemessenen Werte vom 19.10.
STUFEN = ("new", "researched", "qualified", "contacted", "replied", "meeting", "won", "lost")
EINWILLIGUNGEN = ("opt_in", "existing_customer", "inbound", "unknown", "betreiber_auftrag")
BEREICHE = ("bav", "mitarbeiter", "vorsorge", "immobilien", "it", "homelab")
HERKUENFTE = ("recherche", "whatsapp", "visitenkarte", "linkedin", "email", "telegram", "postfach", "manual",
              "system", "selbsttest")
_PAAR = re.compile(r"^([a-z][a-z0-9_-]{0,40}):([a-z][a-z0-9_]{0,40})$")
HINWEIS = ("Nur Zahlen aus dem Sales-Bestand dieser Firma - keine Namen, keine Texte. "
           "newsletter_hoechstens: so viele Kontakte haben ausdruecklich eingewilligt und eine E-Mail; "
           "tatsaechlich erreicht ein Newsletter hoechstens so viele.")


def zuordnung(roh: str) -> dict[str, str]:
    """"firma:schema,..." -> {firma: schema}; ein ungueltiges Paar macht die ganze Zuordnung leer (fail-closed)."""
    aus: dict[str, str] = {}
    for teil in (roh or "").split(","):
        teil = teil.strip()
        if not teil:
            continue
        m = _PAAR.fullmatch(teil)
        if not m:
            return {}
        aus[m.group(1)] = m.group(2)
    return aus


def _liste(werte: tuple[str, ...]) -> str:
    return ", ".join(f"'{w}'" for w in werte)


def _gruppe(ausdruck: str, werte: tuple[str, ...]) -> str:
    return f"CASE WHEN {ausdruck} IN ({_liste(werte)}) THEN {ausdruck} ELSE 'sonstige' END"


def _sql(s: str) -> str:
    ohne_privat = "NOT (coalesce(l.enrichment, '{}'::jsonb) ? '_privat')"
    return f"""
WITH l AS (SELECT * FROM {s}.leads l WHERE {ohne_privat}),
z AS (SELECT
  count(*) AS kontakte,
  count(*) FILTER (WHERE l.enrichment->>'art' = 'firma') AS firmen,
  count(*) FILTER (WHERE l.enrichment->>'art' = 'person') AS personen,
  count(*) FILTER (WHERE l.status = 'meeting') AS termine,
  count(*) FILTER (WHERE l.consent_status = 'opt_in' AND coalesce(btrim(l.email), '') <> ''
                   AND NOT (coalesce(l.enrichment, '{{}}'::jsonb) ? 'archiviert')) AS newsletter_hoechstens,
  coalesce(sum(CASE WHEN jsonb_typeof(l.enrichment->'vertraege') = 'array'
                    THEN jsonb_array_length(l.enrichment->'vertraege') ELSE 0 END), 0) AS vertraege
  FROM l)
SELECT jsonb_build_object(
  'kontakte', z.kontakte, 'firmen', z.firmen, 'personen', z.personen, 'termine', z.termine,
  'newsletter_hoechstens', z.newsletter_hoechstens, 'vertraege', z.vertraege,
  'stufen', (SELECT coalesce(jsonb_object_agg(k, n), '{{}}') FROM
             (SELECT {_gruppe("l.status", STUFEN)} k, count(*) n FROM l GROUP BY 1) x),
  'herkunft', (SELECT coalesce(jsonb_object_agg(k, n), '{{}}') FROM
               (SELECT {_gruppe("l.source", HERKUENFTE)} k, count(*) n FROM l GROUP BY 1) x),
  'einwilligung', (SELECT coalesce(jsonb_object_agg(k, n), '{{}}') FROM
                   (SELECT {_gruppe("l.consent_status", EINWILLIGUNGEN)} k, count(*) n FROM l GROUP BY 1) x),
  'bereiche', (SELECT coalesce(jsonb_object_agg(k, n), '{{}}') FROM
               (SELECT {_gruppe("b", BEREICHE)} k, count(*) n FROM l, jsonb_array_elements_text(
                  CASE WHEN jsonb_typeof(l.enrichment->'bereiche') = 'array' THEN l.enrichment->'bereiche'
                       ELSE '[]'::jsonb END) b GROUP BY 1) x),
  'empfehlungslisten', (SELECT count(*) FROM {s}.empfehlungslisten),
  'gespraeche_je_monat', (SELECT coalesce(jsonb_agg(jsonb_build_object('monat', m, 'ausgehend', a, 'antworten', k)
                                                    ORDER BY m), '[]') FROM
      (SELECT to_char(date_trunc('month', a.created_at), 'YYYY-MM') m,
              count(*) FILTER (WHERE a.type = 'nachricht_ausgehend') a,
              count(*) FILTER (WHERE a.type = 'kundenantwort') k
         FROM {s}.activities a JOIN l ON l.id = a.lead_id
        WHERE a.created_at >= date_trunc('month', now()) - interval '5 months'
          AND a.type IN ('nachricht_ausgehend', 'kundenantwort')
        GROUP BY 1) g)
) AS f FROM z"""


@router.get("")
def geschaeftsfakten(firma: str = Query(...), x_agent_key: str | None = Header(None)):
    _agent_schluessel(x_agent_key)
    m = _mandant(firma, "firma")
    schema = zuordnung(os.environ.get("MARKETING_FAKTEN_SCHEMAS", VORGABE)).get(m)
    if not schema:
        raise HTTPException(404, f"Fuer {m} gibt es keinen Laden mit Sales-Daten (MARKETING_FAKTEN_SCHEMAS)")
    zeile = _lesen_einer(lambda: _sql(schema)) or {}
    werte = zeile.get("f") if isinstance(zeile.get("f"), dict) else {}
    return {"firma": m, "stand": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
            "hinweis": HINWEIS, **werte}


# --- Zahlen zur Zielgruppe einer Kampagne (Kampagnenplan Stufe 1, 08.12.2026) ---------------------------------
# Bei Zielgruppe 'sales' merkt sich eine Kampagne Stufen (leads.status) und Art (firma/person/alle). Seite und
# Agent sehen dazu NUR Zahlen. Anders als geschaeftsfakten zaehlt 'kontakte' hier Archivierte NICHT mit: eine
# Kampagne spricht niemanden im Archiv an. Zwei verschiedene Summen sind darum kein Fehler.

ARTEN_KONTAKT = ("alle", "firma", "person")
_SCHEMA = re.compile(r"^[a-z][a-z0-9_]{0,40}$")


def stufen_lesen(roh: str | list | None) -> tuple[str, ...]:
    """Komma-Text oder Liste -> Stufen in der Reihenfolge von STUFEN, ohne doppelte. Leer heisst alle Stufen.
    Ein unbekannter Wert -> 422 (er wird nicht zurueckgegeben)."""
    if roh is None:
        return ()
    if isinstance(roh, str):
        teile: list = roh.split(",")
    elif isinstance(roh, (list, tuple)):
        teile = list(roh)
    else:
        raise HTTPException(422, f"stufen: Komma-Liste aus {', '.join(STUFEN)}")
    gewaehlt = set()
    for teil in teile:
        if not isinstance(teil, str) or teil.strip() not in STUFEN + ("",):
            raise HTTPException(422, f"stufen: nur {', '.join(STUFEN)}")
        if teil.strip():
            gewaehlt.add(teil.strip())
    return tuple(s for s in STUFEN if s in gewaehlt)


def zielgruppe_sql(schema: str, stufen: tuple[str, ...], art: str) -> str:
    """Zaehlt Kontakte einer Auswahl; gleiche Bauart wie _sql. Schema nur aus zuordnung, Werte nur aus STUFEN
    und ARTEN_KONTAKT (alles andere ValueError). Gelesen werden nur Zaehler - E-Mail nur als Bedingung."""
    if not isinstance(schema, str) or not _SCHEMA.fullmatch(schema):
        raise ValueError("schema ungueltig")
    if any(s not in STUFEN for s in stufen) or art not in ARTEN_KONTAKT:
        raise ValueError("Auswahl ungueltig")
    bedingungen = ["NOT (coalesce(l.enrichment, '{}'::jsonb) ? '_privat')",
                   "NOT (coalesce(l.enrichment, '{}'::jsonb) ? 'archiviert')"]
    if stufen:
        bedingungen.append(f"l.status IN ({_liste(stufen)})")
    if art != "alle":
        bedingungen.append(f"l.enrichment->>'art' = {_liste((art,))}")
    return f"""
SELECT jsonb_build_object(
  'kontakte', count(*),
  'newsletter_hoechstens', count(*) FILTER (WHERE l.consent_status = 'opt_in' AND coalesce(btrim(l.email), '') <> '')
) AS f FROM {schema}.leads l
WHERE {' AND '.join(bedingungen)}"""


def _zahl(wert) -> int:
    return wert if isinstance(wert, int) and not isinstance(wert, bool) and wert >= 0 else 0


def zielgruppe_zahlen(mandant: str, stufen: tuple[str, ...], art: str) -> dict:
    """{"kontakte", "newsletter_hoechstens", "ohne_einwilligung"} - nur Zahlen, nie Namen, Adressen oder Texte.
    404, wenn die Firma keinen Laden mit Sales-Daten hat; 422 bei einer Auswahl ausserhalb der festen Listen."""
    m = _mandant(mandant)
    schema = zuordnung(os.environ.get("MARKETING_FAKTEN_SCHEMAS", VORGABE)).get(m)
    if not schema:
        raise HTTPException(404, f"Fuer {m} gibt es keinen Laden mit Sales-Daten (MARKETING_FAKTEN_SCHEMAS)")
    if not isinstance(stufen, tuple) or any(s not in STUFEN for s in stufen):
        raise HTTPException(422, f"stufen: nur {', '.join(STUFEN)}")
    if art not in ARTEN_KONTAKT:
        raise HTTPException(422, f"art muss eine von {', '.join(ARTEN_KONTAKT)} sein")
    zeile = _lesen_einer(lambda: zielgruppe_sql(schema, stufen, art)) or {}
    werte = zeile.get("f") if isinstance(zeile.get("f"), dict) else {}
    kontakte, newsletter = _zahl(werte.get("kontakte")), _zahl(werte.get("newsletter_hoechstens"))
    return {"kontakte": kontakte, "newsletter_hoechstens": newsletter,
            "ohne_einwilligung": max(kontakte - newsletter, 0)}
