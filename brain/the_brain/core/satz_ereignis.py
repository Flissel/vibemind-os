"""Ein Ereignis je Satz (Gehirn-Plan 29.11.2026, Schritt 2a): der Vertrag.

Bisher laeuft ein Satz als Text plus lose Felder durch das Gehirn. Hier steht der feste,
gepruefte Datensatz dafuer - und der zweite fuer das, was das Gehirn daraus entschieden hat:

    SatzEreignis   was ankam und was das Gehirn dazu wusste
    Entscheidung   wohin es ging und warum

Schritt 2a legt nur den Vertrag fest. Er aendert nicht, wohin ein Satz geht; die App fuellt die
neuen Felder ab 2b, das Gehirn ergaenzt ab 2c.

Der Eingang ist nachsichtig (``SatzEreignis.aus_body``):
  * Alte Aufrufe ohne die neuen Felder ergeben ein gueltiges Ereignis.
  * Ein kaputtes Feld wird weggelassen und in ``hinweise`` vermerkt. Der Satz wird nie
    abgewiesen, und ``aus_body`` wirft nie.
  * Zu lange Texte werden gekuerzt, zu lange Listen gekappt.

Satztext, Titel und Abschrift stehen im Ereignis, weil das Gehirn sie zum Zuordnen braucht. Sie
gehoeren nicht in den Graphen und nicht in Repos; ``ohne_text`` liefert die Fassung nur aus
Kennungen und Zahlen.

Das Schema liegt als Datei unter ``vertrag/satz_ereignis.v1.json`` (fuer die App) und kommt ueber
``GET /api/satz/schema``. Ein Test haelt Datei und Modelle gleich.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Annotated, Any, Dict, List, Literal, Mapping, Optional

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

SCHEMA = "vibemind.satz.v1"
SCHEMA_DATEI = Path(__file__).resolve().parent.parent / "vertrag" / "satz_ereignis.v1.json"

MAX_SATZ = 2000
MAX_TITEL = 500
MAX_KARTEN = 100
MAX_BUBBLES = 200
MAX_AUSWAHL = 50

_KENNUNG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:\-]{0,79}$")


# ── Bausteine fuer nachsichtige Felder ────────────────────────────────────

def _text(grenze: int):
    """Text gekuerzt auf ``grenze`` Zeichen; leer oder kein Text -> None."""
    def wandeln(wert: Any) -> Optional[str]:
        if not isinstance(wert, str):
            return None
        wert = wert.strip()
        return wert[:grenze] if wert else None
    return wandeln


def _kennung(wert: Any) -> Optional[str]:
    """Kennung (Buchstaben, Ziffern, ``_ . : -``) oder None. Zahlen werden zu Text."""
    if isinstance(wert, bool):
        return None
    if isinstance(wert, int):
        wert = str(wert)
    if not isinstance(wert, str):
        return None
    wert = wert.strip()
    return wert if _KENNUNG.match(wert) else None


def _liste(grenze: int):
    def wandeln(wert: Any) -> List[Any]:
        return list(wert)[:grenze] if isinstance(wert, (list, tuple)) else []
    return wandeln


Titel = Annotated[Optional[str], BeforeValidator(_text(MAX_TITEL))]
Kennung = Annotated[Optional[str], BeforeValidator(_kennung)]


class _Basis(BaseModel):
    model_config = ConfigDict(extra="ignore")


# ── Was die App schickt ───────────────────────────────────────────────────

class Bubble(_Basis):
    id: Kennung = None
    titel: Titel = None


class Karte(_Basis):
    id: Kennung = None
    titel: Titel = None
    format: Kennung = None
    punkte: Optional[float] = None


EINGABE_ARTEN = ("getippt", "gesprochen", "knopf", "agent", "unbekannt")


class Eingabe(_Basis):
    """Wie der Satz hereinkam. ``beleg_geprueft``: das Gehirn hat das Zeichen der App geprueft
    (nur dann gilt "getippt" als belegt). ``abschrift``: bei Sprache die woertliche Abschrift,
    wenn der Satz selbst eine Umformulierung des Sprachmodells ist."""
    art: Literal["getippt", "gesprochen", "knopf", "agent", "unbekannt"] = "unbekannt"
    beleg_geprueft: bool = False
    abschrift: Annotated[Optional[str], BeforeValidator(_text(MAX_SATZ))] = None


class Ort(_Basis):
    """Wo der Betreiber gerade ist."""
    reiter: Kennung = None
    ansicht: Kennung = None              # Ansicht innerhalb des Bereichs
    vorheriger_reiter: Kennung = None
    bubble: Optional[Bubble] = None
    auswahl: Annotated[List[Kennung], BeforeValidator(_liste(MAX_AUSWAHL))] = Field(default_factory=list)


class ImBlick(_Basis):
    """Was auf dem Schirm liegt: Karten der offenen Bubble (Titel, kein Kartentext), alle Bubbles."""
    karten: Annotated[List[Karte], BeforeValidator(_liste(MAX_KARTEN))] = Field(default_factory=list)
    karten_gesamt: Optional[int] = None
    bubbles: Annotated[List[Bubble], BeforeValidator(_liste(MAX_BUBBLES))] = Field(default_factory=list)
    zuletzt_id: Kennung = None           # zuletzt angelegte oder geaenderte Karte
    neu_id: Kennung = None
    frage_id: Kennung = None             # offene Rueckfrage, auf die der Satz antwortet


MAX_BLICK_ALTER_MS = 5000


def _zahl_ab_null(wert: Any) -> Optional[int]:
    """Ganze Zahl ab 0, sonst None (auch fuer True/False und Kommazahlen ohne Sinn)."""
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        return None
    return int(wert) if 0 <= wert < 10 ** 9 else None


def _ja_nein(wert: Any) -> Optional[bool]:
    return wert if isinstance(wert, bool) else None


def _lage(wert: Any) -> Optional[int]:
    """Bildschirm-Koordinate: ganze Zahl, auch negativ (Monitor links oder ueber dem ersten)."""
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        return None
    return int(wert) if -10 ** 6 < wert < 10 ** 6 else None


class BlickElement(_Basis):
    """Das Bedienelement unter dem Blick (EyeTerm, Stufe E3b): seine Art als Kennung (z. B.
    ``button``) und sein Rechteck auf dem Bildschirm. Nie sein Name: der ist Inhalt.
    ``abstand``: Pixel vom Blickpunkt zum Rechteck, 0 wenn der Punkt darin liegt."""
    art: Kennung = None
    x: Annotated[Optional[int], BeforeValidator(_lage)] = None
    y: Annotated[Optional[int], BeforeValidator(_lage)] = None
    breite: Annotated[Optional[int], BeforeValidator(_zahl_ab_null)] = None
    hoehe: Annotated[Optional[int], BeforeValidator(_zahl_ab_null)] = None
    abstand: Annotated[Optional[int], BeforeValidator(_zahl_ab_null)] = None

    def da(self) -> bool:
        return (bool(self.art) and self.x is not None and self.y is not None
                and bool(self.breite) and bool(self.hoehe))


class Blick(_Basis):
    """Wohin der Betreiber beim Satz schaute (EyeTerm, Stufe E3a). Nur das Programm unter dem
    Blick als Kennung - nie ein Fenstertitel, kein Punkt, kein Verlauf. ``alter_ms``: wie alt
    der Wert beim Absenden war; ein aelterer als ``MAX_BLICK_ALTER_MS`` zaehlt nicht.
    ``element`` (Stufe E3b): Art und Rechteck des Bedienelements unter dem Blick, ohne Namen."""
    programm: Kennung = None
    monitor: Annotated[Optional[int], BeforeValidator(_zahl_ab_null)] = None
    in_vibemind: Annotated[Optional[bool], BeforeValidator(_ja_nein)] = None
    alter_ms: Annotated[Optional[int], BeforeValidator(_zahl_ab_null)] = None
    element: Optional[BlickElement] = None

    def da(self) -> bool:
        return bool(self.programm) or self.in_vibemind is not None or self.monitor is not None


# ── Was das Gehirn ergaenzt (ab Schritt 2c) ───────────────────────────────

class VerlaufEintrag(_Basis):
    """Ein frueherer Satz dieser Sitzung, ohne Text."""
    spur: Kennung = None
    vor_s: Optional[float] = None
    weg: Kennung = None
    bereich: Kennung = None
    ausgang: Kennung = None


class Offen(_Basis):
    """Was gerade offen ist: eine Rueckfrage, laufende Auftraege je Bereich."""
    rueckfrage: Kennung = None           # Art der offenen Rueckfrage, z. B. "loeschen"
    auftraege: Dict[str, int] = Field(default_factory=dict)


class Aenderung(_Basis):
    """Eine der letzten Aenderungen in der offenen Bubble, ohne Inhalt."""
    karte_id: Kennung = None
    art: Kennung = None
    vor_s: Optional[float] = None


class Kandidat(_Basis):
    """Ein moegliches Ziel. ``quelle``: woher der Vorschlag kommt."""
    quelle: Literal["muster", "weiche", "name", "erinnerung"] = "muster"
    bereich: Kennung = None
    faehigkeit: Kennung = None
    punkte: Optional[float] = None
    rang: Optional[int] = None


class Erinnerung(_Basis):
    """Eine aehnliche fruehere Entscheidung mit Ausgang, ohne Text."""
    bereich: Kennung = None
    faehigkeit: Kennung = None
    ausgang: Kennung = None
    naehe: Optional[float] = None


class SatzEreignis(_Basis):
    schema_: Literal["vibemind.satz.v1"] = Field(default=SCHEMA, alias="schema")
    spur: Kennung = None                 # trace_id
    sitzung: Kennung = None              # neu mit jedem Start der App
    ts: float = Field(default_factory=time.time)
    satz: Annotated[Optional[str], BeforeValidator(_text(MAX_SATZ))] = None
    eingabe: Eingabe = Field(default_factory=Eingabe)
    ort: Ort = Field(default_factory=Ort)
    im_blick: ImBlick = Field(default_factory=ImBlick)
    blick: Blick = Field(default_factory=Blick)
    # vom Gehirn ergaenzt
    verlauf: List[VerlaufEintrag] = Field(default_factory=list)
    offen: Offen = Field(default_factory=Offen)
    zuletzt_geaendert: List[Aenderung] = Field(default_factory=list)
    kandidaten: List[Kandidat] = Field(default_factory=list)
    erinnerung: List[Erinnerung] = Field(default_factory=list)
    # was beim Lesen weggelassen wurde, als Feldnamen
    hinweise: List[str] = Field(default_factory=list)

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    @classmethod
    def aus_body(cls, body: Any, *, beleg_geprueft: bool = False) -> "SatzEreignis":
        """Das Ereignis aus dem Body von ``POST /api/multihop/execute``. Wirft nie.

        Liest die heutige Form (``intent``, ``trace_id``, ``context`` mit space, bubble, cards,
        cards_total, selection, last_id, new_id, bubbles, frage_id, eingabe) und die neuen
        Felder im Kontext (sitzung, ansicht, vorheriger_reiter, eingabe_art, abschrift, blick).
        """
        hinweise: List[str] = []
        try:
            body = body if isinstance(body, Mapping) else {}
            if not isinstance(body, Mapping) or not body:
                hinweise.append("body")
            kontext = body.get("context")
            if kontext is not None and not isinstance(kontext, Mapping):
                hinweise.append("context")
            kontext = kontext if isinstance(kontext, Mapping) else {}

            def teil(name: str, modell, daten: Any):
                """Ein Teil des Ereignisses; geht er nicht, bleibt er leer und wird vermerkt."""
                try:
                    return modell.model_validate(daten)
                except (ValidationError, TypeError, ValueError):
                    hinweise.append(name)
                    return modell()

            def bubble_aus(roh: Any) -> Optional[Dict[str, Any]]:
                if not isinstance(roh, Mapping):
                    return None
                return {"id": roh.get("id"), "titel": roh.get("titel", roh.get("title"))}

            def karten_aus(roh: Any, name: str) -> List[Dict[str, Any]]:
                if roh is None:
                    return []
                if not isinstance(roh, (list, tuple)):
                    hinweise.append(name)
                    return []
                out = []
                for k in roh[:MAX_KARTEN]:
                    if isinstance(k, Mapping):
                        punkte = k.get("punkte", k.get("score"))
                        out.append({"id": k.get("id"), "titel": k.get("titel", k.get("title")),
                                    "format": k.get("format"),
                                    "punkte": punkte if isinstance(punkte, (int, float))
                                    and not isinstance(punkte, bool) else None})
                return out

            # Die Art der Eingabe kommt aus ``eingabe_art`` (nur Auskunft, von der App fuer jede
            # Eingabe gesetzt). ``eingabe`` ist das geschuetzte Feld der App: es traegt nur
            # "getippt" und gilt erst mit Beleg. Fehlt ``eingabe_art``, zaehlt ``eingabe``.
            art = kontext.get("eingabe_art", kontext.get("eingabe"))
            if art is not None and art not in EINGABE_ARTEN:
                hinweise.append("eingabe.art")
            eingabe = teil("eingabe", Eingabe, {
                "art": art if art in EINGABE_ARTEN else "unbekannt",
                "beleg_geprueft": bool(beleg_geprueft),
                "abschrift": kontext.get("abschrift"),
            })
            if kontext.get("bubble") is not None and not isinstance(kontext.get("bubble"), Mapping):
                hinweise.append("ort.bubble")
            ort = teil("ort", Ort, {
                "reiter": kontext.get("space"),
                "ansicht": kontext.get("ansicht"),
                "vorheriger_reiter": kontext.get("vorheriger_reiter"),
                "bubble": bubble_aus(kontext.get("bubble")),
                "auswahl": [k for k in (_kennung(x) for x in (kontext.get("selection") or [])[:MAX_AUSWAHL]) if k]
                if isinstance(kontext.get("selection"), (list, tuple)) else [],
            })
            if kontext.get("selection") is not None and not isinstance(kontext.get("selection"), (list, tuple)):
                hinweise.append("ort.auswahl")
            gesamt = kontext.get("cards_total")
            bubbles_roh = kontext.get("bubbles")
            if bubbles_roh is not None and not isinstance(bubbles_roh, (list, tuple)):
                hinweise.append("im_blick.bubbles")
                bubbles_roh = []
            im_blick = teil("im_blick", ImBlick, {
                "karten": karten_aus(kontext.get("cards"), "im_blick.karten"),
                "karten_gesamt": gesamt if isinstance(gesamt, int) and not isinstance(gesamt, bool) else None,
                "bubbles": [b for b in (bubble_aus(x) for x in (bubbles_roh or [])[:MAX_BUBBLES]) if b],
                "zuletzt_id": kontext.get("last_id"),
                "neu_id": kontext.get("new_id"),
                "frage_id": kontext.get("frage_id"),
            })
            # Der Blick: nur mit frischem Wert. Fehlt das Alter, gilt er als nicht belegt.
            blick_roh = kontext.get("blick")
            blick = Blick()
            if blick_roh is not None:
                if not isinstance(blick_roh, Mapping):
                    hinweise.append("blick")
                else:
                    alter = _zahl_ab_null(blick_roh.get("alter_ms"))
                    if alter is None or alter > MAX_BLICK_ALTER_MS:
                        hinweise.append("blick.alt")
                    else:
                        if blick_roh.get("programm") is not None and _kennung(blick_roh.get("programm")) is None:
                            hinweise.append("blick.programm")
                        # Das Element: nur Art und Rechteck. Unvollstaendig zaehlt es nicht.
                        element = None
                        element_roh = blick_roh.get("element")
                        if element_roh is not None:
                            if isinstance(element_roh, Mapping):
                                try:
                                    element = BlickElement.model_validate(
                                        {k: element_roh.get(k) for k in BlickElement.model_fields})
                                except Exception:  # noqa: BLE001
                                    element = None
                            if element is None or not element.da():
                                element = None
                                hinweise.append("blick.element")
                        blick = teil("blick", Blick, {
                            "programm": blick_roh.get("programm"), "monitor": blick_roh.get("monitor"),
                            "in_vibemind": blick_roh.get("in_vibemind"), "alter_ms": alter,
                            "element": element})
            # Kennungen, die mitkamen, aber keine sind, werden zu None - und vermerkt.
            for feld, roh in (("spur", body.get("trace_id", kontext.get("trace_id"))),
                              ("sitzung", kontext.get("sitzung")),
                              ("ort.reiter", kontext.get("space")),
                              ("ort.ansicht", kontext.get("ansicht")),
                              ("ort.vorheriger_reiter", kontext.get("vorheriger_reiter"))):
                if roh is not None and _kennung(roh) is None:
                    hinweise.append(feld)
            satz = body.get("intent") or body.get("message")
            if satz is not None and not isinstance(satz, str):
                hinweise.append("satz")
            return cls(
                spur=body.get("trace_id", kontext.get("trace_id")), sitzung=kontext.get("sitzung"),
                satz=satz, eingabe=eingabe, ort=ort, im_blick=im_blick, blick=blick,
                hinweise=sorted(set(hinweise)),
            )
        except Exception:  # noqa: BLE001 - der Satz laeuft immer weiter
            return cls(hinweise=sorted(set(hinweise + ["ereignis"])))

    def gefuellt(self) -> List[str]:
        """Welche Teile etwas enthalten (fuer die Ansicht: was wusste das Gehirn)."""
        teile = []
        if self.satz:
            teile.append("satz")
        if self.sitzung:
            teile.append("sitzung")
        if self.eingabe.art != "unbekannt":
            teile.append("eingabe")
        if self.eingabe.abschrift:
            teile.append("abschrift")
        if self.ort.reiter:
            teile.append("reiter")
        if self.ort.ansicht:
            teile.append("ansicht")
        if self.ort.vorheriger_reiter:
            teile.append("vorheriger_reiter")
        if self.ort.bubble and (self.ort.bubble.id or self.ort.bubble.titel):
            teile.append("bubble")
        if self.ort.auswahl:
            teile.append("auswahl")
        if self.im_blick.karten:
            teile.append("karten")
        if self.blick.da():
            teile.append("blick")
        if self.blick.element is not None:
            teile.append("blick_element")
        for name in ("verlauf", "zuletzt_geaendert", "kandidaten", "erinnerung"):
            if getattr(self, name):
                teile.append(name)
        if self.offen.rueckfrage or self.offen.auftraege:
            teile.append("offen")
        return teile

    def ohne_text(self) -> Dict[str, Any]:
        """Das Ereignis nur aus Kennungen und Zahlen: fuer Graph, Zaehlungen und alles, was den
        Rechner verlassen koennte. Kein Satz, keine Abschrift, kein Titel."""
        return {
            "schema": SCHEMA, "spur": self.spur, "sitzung": self.sitzung, "ts": self.ts,
            "satz_laenge": len(self.satz) if self.satz else 0,
            "eingabe": {"art": self.eingabe.art, "beleg_geprueft": self.eingabe.beleg_geprueft,
                        "abschrift": bool(self.eingabe.abschrift)},
            "ort": {"reiter": self.ort.reiter, "ansicht": self.ort.ansicht,
                    "vorheriger_reiter": self.ort.vorheriger_reiter,
                    "bubble": bool(self.ort.bubble and (self.ort.bubble.id or self.ort.bubble.titel)),
                    "auswahl": len(self.ort.auswahl)},
            "im_blick": {"karten": len(self.im_blick.karten), "karten_gesamt": self.im_blick.karten_gesamt,
                         "bubbles": len(self.im_blick.bubbles)},
            # Das Programm bleibt hier ein Ja/Nein: sein Name je Satz waere eine Spur der Arbeit.
            "blick": {"programm": bool(self.blick.programm), "monitor": self.blick.monitor,
                      "in_vibemind": self.blick.in_vibemind, "alter_ms": self.blick.alter_ms,
                      "element": self.blick.element is not None},
            "verlauf": [v.model_dump() for v in self.verlauf],
            "offen": self.offen.model_dump(),
            "zuletzt_geaendert": len(self.zuletzt_geaendert),
            "kandidaten": [k.model_dump() for k in self.kandidaten],
            "erinnerung": [e.model_dump() for e in self.erinnerung],
            "gefuellt": self.gefuellt(), "hinweise": list(self.hinweise),
        }


# ── Was das Gehirn entschieden hat ────────────────────────────────────────

class Entscheidung(_Basis):
    """Wohin der Satz ging. ``sicherheit``, ``begruendung``, ``agent`` und ``risiko`` bleiben
    leer, bis Schnellspur und Denkspur sie liefern (Schritte 3 bis 5)."""
    spur: Kennung = None
    bereich: Kennung = None
    agent: Kennung = None
    faehigkeit: Kennung = None
    bahn: Literal["schnell", "gruendlich"] = "schnell"     # ohne Modell oder mit
    etage: Kennung = None                # Etage, die entschieden hat
    stufe: Kennung = None
    weg: Kennung = None
    ausgang: Kennung = None
    ok: Optional[bool] = None
    dauer_ms: Optional[int] = None
    sicherheit: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    begruendung: Annotated[Optional[str], BeforeValidator(_text(300))] = None
    risiko: Optional[Literal["lesen", "umkehrbar", "heikel"]] = None

    @classmethod
    def aus_eintrag(cls, eintrag: Any) -> "Entscheidung":
        """Aus dem Eintrag von ``entscheidung_graph.eintrag_bauen`` (heutiger Weg). Wirft nie."""
        try:
            from core.entscheidung_graph import ausgang_aus, etage_aus

            e = eintrag if isinstance(eintrag, Mapping) else {}
            etage = etage_aus(e.get("stufe"), e.get("weg"))
            ok = e.get("ok") if isinstance(e.get("ok"), bool) else None
            dauer = e.get("dauer_ms")
            return cls(
                spur=e.get("trace_id"), bereich=e.get("bereich"), faehigkeit=e.get("faehigkeit"),
                bahn="gruendlich" if etage == "planung" else "schnell",
                etage=etage, stufe=e.get("stufe"), weg=e.get("weg"), ausgang=ausgang_aus(e.get("weg"), ok),
                ok=ok, dauer_ms=int(dauer) if isinstance(dauer, (int, float)) and not isinstance(dauer, bool)
                and dauer >= 0 else None,
            )
        except Exception:  # noqa: BLE001
            return cls()


# ── Schema fuer die App ───────────────────────────────────────────────────

def schema() -> Dict[str, Any]:
    """Der Vertrag als JSON-Schema: Ereignis und Entscheidung."""
    return {"schema": SCHEMA,
            "ereignis": SatzEreignis.model_json_schema(by_alias=True),
            "entscheidung": Entscheidung.model_json_schema(by_alias=True)}


def schema_text() -> str:
    """So steht das Schema in ``vertrag/satz_ereignis.v1.json`` (feste Reihenfolge, UTF-8)."""
    return json.dumps(schema(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":      # python -m core.satz_ereignis  -> schreibt die Schema-Datei neu
    SCHEMA_DATEI.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_DATEI.write_text(schema_text(), encoding="utf-8", newline="\n")
    print(f"geschrieben: {SCHEMA_DATEI}")
