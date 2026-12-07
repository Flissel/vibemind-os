"""Der Eingang im Portfolio-Dienst: Vorhaben einreichen und aendern, Belege, Bestaetigen, Bewertung, Entscheidung.

`eingang_wege` haengt die Wege an die App aus dienst.py (`app_bauen`). Es gelten dieselben Regeln
wie dort: erst das Ziel laden (404), dann das Recht (403), dann der Aufruf am Speicher. Ein
Vorhaben, das jemand nicht sehen darf (`rechte.darf_vorhaben_sehen`), ist fuer ihn unbekannt (404).

Wer einreicht, kommt aus der Anmeldung, nie aus dem Rumpf. Kein Rumpf nimmt Prozent, Empfehlung
oder Rang an: Prozent und Empfehlung rechnet der Speicher aus dem Urteil des Pruefers, Rang und
Verdraengung rechnet rang.py bei jedem Lesen neu.

Eine Bewertung legt der Dienst als Pruefauftrag an und gibt den Lauf an `starten` (im Betrieb etwa
ein eigener Thread). Was im Lauf scheitert, wird protokolliert und nie an eine Anfrage
weitergereicht; den Stand zeigt der Pruefauftrag. Nach einer Annahme stoesst der Dienst einen
Plan-Vorschlag an (dienst_plan.py); scheitert das, gilt die Annahme trotzdem.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from fastapi import Depends, FastAPI, Request
from pydantic import Field, field_validator

from spaces.portfolio import felder, pruefung, rechte
from spaces.portfolio.bewertung import Bewertung, SichtUrteil
from spaces.portfolio.dienst import (
    NICHT_GEFUNDEN,
    UNBEKANNT,
    Angemeldet,
    _abteilung,
    _Fehler,
    _Rumpf,
    _zeit,
    abteilungen_von,
    erlaubt,
    klassen_fuer,
    mitglieder_von,
    sichtbares_projekt,
    tag_lesen,
    verlauf_von,
)
from spaces.portfolio.eingang import (
    FEHLT_SATZ,
    Angaben,
    AufwandsAngabe,
    Beleg,
    Einreichung,
    angaben_stand,
    fehlende_angaben,
)
from spaces.portfolio.kapazitaet import Last, monat_von, projekt_last
from spaces.portfolio.modell import (
    Abteilung,
    Art,
    EntscheidungsArt,
    Mitglied,
    Projekt,
    Pruefauftrag,
    Sicht,
    Vorziehen,
    Ziel,
)
from spaces.portfolio.pruefung import Pruefer, PruefungGescheitert
from spaces.portfolio.rang import Kandidat, annahme_vorschau
from spaces.portfolio.raster import RASTER, SICHT_NAME
from spaces.portfolio.speicher import PRUEF_FRIST, Gesperrt, NichtGefunden, Speicher, Veraltet

log = logging.getLogger("portfolio")

KEIN_PRUEFER = "Hier ist kein Prüfer angeschlossen."
ABGELAUFEN = "abgelaufen"

_EINGANG_REIHENFOLGE = {"in_pruefung": 0, "vorhaben": 1, "zurueckgestellt": 2, "abgelehnt": 3}
_AENDERBAR = ("vorhaben", "in_pruefung", "zurueckgestellt")
_ENTSCHEIDBAR = ("in_pruefung", "zurueckgestellt")
IN_DER_RANGFOLGE = ("angenommen", "laeuft")
_KRITERIUM = {k.schluessel: k for kriterien in RASTER.values() for k in kriterien}


# --- Ruempfe ----------------------------------------------------------------------------------
class AufwandRumpf(_Rumpf):
    abteilung_id: str
    aufwand_pt: int
    start_monat: str
    end_monat: str


class AngabenRumpf(_Rumpf):
    """Die Felder der `Angaben`; alle Texte duerfen leer sein ausser dem Namen. Die Werte prueft der Speicher."""

    name: str
    art: Art
    auftraggeber: str = ""
    ziel: str = ""
    nutzen: str = ""
    profiteure: str = ""
    abbruchkriterien: str = ""
    wunschtermin: date | None = None
    aufwaende: list[AufwandRumpf] = Field(default_factory=list)
    folge_bei_verzug: str = ""
    risiken: str = ""
    ziel_id: str | None = None

    @field_validator("wunschtermin", mode="before")
    @classmethod
    def _tag(cls, wert: object) -> object:
        # Der strenge Rumpf nimmt sonst gar keinen Text als Tag an. Hier genau `JJJJ-MM-TT` oder null.
        return None if wert is None else tag_lesen(wert)

    def angaben(self) -> Angaben:
        return Angaben(
            name=self.name, art=self.art, auftraggeber=self.auftraggeber, ziel=self.ziel,
            nutzen=self.nutzen, profiteure=self.profiteure, abbruchkriterien=self.abbruchkriterien,
            wunschtermin=self.wunschtermin,
            aufwaende=tuple(AufwandsAngabe(a.abteilung_id, a.aufwand_pt, a.start_monat, a.end_monat)
                            for a in self.aufwaende),
            folge_bei_verzug=self.folge_bei_verzug, risiken=self.risiken, ziel_id=self.ziel_id,
        )


class BelegRumpf(_Rumpf):
    zu: Sicht
    beschreibung: str
    verweis: str


class LeerRumpf(_Rumpf):
    """`{}`: der Weg braucht keine Angaben und nimmt auch keine an."""


class EntscheidungRumpf(_Rumpf):
    art: EntscheidungsArt
    begruendung: str = ""
    projektleitung_id: str | None = None
    ueberstimmen: bool = False


# --- Rangdaten (auch fuer die Rangfolge) ------------------------------------------------------
@dataclass(frozen=True)
class RangDaten:
    """Die Projekte in `angenommen` oder `laeuft`, je als Kandidat, und ihre ganze Last ab einem Monat.

    `marken` sind die aktiven Vorziehen der Organisation je Projekt-Kennung, einmal gelesen.
    """

    projekte: dict[str, Projekt]
    kandidaten: tuple[Kandidat, ...]
    lasten: tuple[Last, ...]
    marken: dict[str, Vorziehen]


def juengster_prozent(speicher: Speicher, org: str, projekt_id: str) -> int | None:
    bewertungen = speicher.bewertungen(org, projekt_id)
    return bewertungen[0].prozent if bewertungen else None


def rang_daten(speicher: Speicher, org: str, ab_monat: str) -> RangDaten:
    """Kandidaten (Prozent der juengsten Bewertung, vorgezogen) und Lasten aller Projekte in der Rangfolge."""
    projekte = {p.id: p for p in speicher.projekte(org) if p.stand in IN_DER_RANGFOLGE}
    marken = {v.projekt_id: v for v in speicher.vorgezogen(org)}
    kandidaten = tuple(Kandidat(p.id, juengster_prozent(speicher, org, p.id), p.eingereicht_am, p.id in marken)
                       for p in projekte.values())
    lasten = tuple(last for p in projekte.values() for last in pruefung.last_von(speicher, org, p.id, ab_monat))
    return RangDaten(projekte, kandidaten, lasten, marken)


# --- Antworten bauen --------------------------------------------------------------------------
@dataclass(frozen=True)
class _Vorhaben:
    """Ein Vorhaben mit allem, was `Kurz` braucht, einmal aus dem Speicher gelesen."""

    projekt: Projekt
    einreichung: Einreichung
    belege: list[Beleg]
    bewertungen: list[Bewertung]  # neueste zuerst
    stand_jetzt: str  # Fingerabdruck der jetzigen Angaben und Belege

    @property
    def letzte(self) -> Bewertung | None:
        return self.bewertungen[0] if self.bewertungen else None


def _vorhaben_lesen(speicher: Speicher, org: str, projekt: Projekt) -> _Vorhaben | None:
    """None fuer ein Projekt ohne Einreichung (angelegt vor dem Eingang)."""
    einreichung = speicher.einreichung(org, projekt.id)
    if einreichung is None:
        return None
    belege = speicher.belege(org, projekt.id)
    return _Vorhaben(projekt, einreichung, belege, speicher.bewertungen(org, projekt.id),
                     angaben_stand(einreichung.angaben, belege))


def eingereicht_von(projekt: Projekt, mitglieder: dict[str, Mitglied], abteilungen: dict[str, Abteilung]) -> dict:
    """`{name, abteilung}` der Person, die eingereicht hat; die Abteilung beim Namen."""
    einreicher = mitglieder.get(projekt.eingereicht_von_id)
    if einreicher is None:
        return {"name": UNBEKANNT, "abteilung": UNBEKANNT}
    return {"name": einreicher.name, "abteilung": _abteilung(abteilungen, einreicher.abteilung_id)["name"]}


def _kurz(v: _Vorhaben, ich: Angemeldet, mitglieder: dict[str, Mitglied],
          abteilungen: dict[str, Abteilung]) -> dict:
    """Die Kurzform eines Vorhabens (Liste des Eingangs, Anfang von `voll`); heraus nur ueber `felder.zeigen`."""
    letzte = v.letzte
    return {
        "id": v.projekt.id,
        "name": v.projekt.name,
        "stand": v.projekt.stand,
        "eingereicht_von": eingereicht_von(v.projekt, mitglieder, abteilungen),
        "eingereicht_am": _zeit(v.projekt.eingereicht_am),
        "prozent": letzte.prozent if letzte else None,
        "empfehlung": letzte.empfehlung if letzte else None,
        "bewertung_aktuell": letzte.angaben_stand == v.stand_jetzt if letzte else None,
        "fehlt": [FEHLT_SATZ[schluessel] for schluessel in fehlende_angaben(v.einreichung.angaben, v.belege)],
        "eigen": v.projekt.eingereicht_von_id == ich.mitglied.id,
    }


def _angaben(angaben: Angaben, abteilungen: dict[str, Abteilung], ziele: dict[str, Ziel]) -> dict:
    """Die Angaben fuer die Seite; das Unternehmensziel mit `beendet`, denn ein Vorhaben behaelt sein Ziel."""
    ziel = ziele.get(angaben.ziel_id) if angaben.ziel_id is not None else None
    return {
        "name": angaben.name,
        "art": angaben.art,
        "auftraggeber": angaben.auftraggeber,
        "ziel": angaben.ziel,
        "nutzen": angaben.nutzen,
        "profiteure": angaben.profiteure,
        "abbruchkriterien": angaben.abbruchkriterien,
        "wunschtermin": angaben.wunschtermin.isoformat() if angaben.wunschtermin is not None else None,
        "aufwaende": [{"abteilung": _abteilung(abteilungen, a.abteilung_id), "aufwand_pt": a.aufwand_pt,
                       "start_monat": a.start_monat, "end_monat": a.end_monat} for a in angaben.aufwaende],
        "folge_bei_verzug": angaben.folge_bei_verzug,
        "risiken": angaben.risiken,
        "unternehmensziel": (None if angaben.ziel_id is None else
                             {"id": angaben.ziel_id, "text": ziel.text if ziel is not None else UNBEKANNT,
                              "beendet": ziel is not None and ziel.beendet_am is not None}),
    }


def _beleg(beleg: Beleg, namen: dict[str, str]) -> dict:
    return {
        "id": beleg.id,
        "kurz": beleg.kurz,
        "zu": beleg.zu,
        "beschreibung": beleg.beschreibung,
        "verweis": beleg.verweis,
        "gesehen_von": namen.get(beleg.gesehen_von_id, UNBEKANNT) if beleg.gesehen_von_id else None,
        "gesehen_am": _zeit(beleg.gesehen_am),
        "zurueckgezogen": beleg.zurueckgezogen_am is not None,
    }


def _sicht(urteil: SichtUrteil) -> dict:
    kriterien = []
    for k in urteil.kriterien:
        im_raster = _KRITERIUM.get(k.schluessel)
        kriterien.append({"schluessel": k.schluessel, "name": im_raster.name if im_raster else UNBEKANNT,
                          "art": im_raster.art if im_raster else UNBEKANNT, "punkte": k.punkte,
                          "begruendung": k.begruendung, "belege": list(k.belege)})
    return {"sicht": urteil.sicht, "name": SICHT_NAME.get(urteil.sicht, UNBEKANNT),
            "punkte": sum(k.punkte for k in urteil.kriterien), "urteil": urteil.urteil,
            "todos": list(urteil.todos), "kriterien": kriterien}


def _bewertung(bewertung: Bewertung, stand_jetzt: str, mit_sichten: bool) -> dict:
    antwort: dict = {"zeit": _zeit(bewertung.zeit), "prozent": bewertung.prozent,
                     "empfehlung": bewertung.empfehlung, "aktuell": bewertung.angaben_stand == stand_jetzt,
                     "raster_version": bewertung.raster_version}
    if mit_sichten:
        antwort["sichten"] = [_sicht(s) for s in bewertung.sichten]
    return antwort


def _pruefung(auftrag: Pruefauftrag | None, jetzt: datetime) -> dict | None:
    """Der juengste Pruefauftrag, wenn er offen oder gescheitert ist; ein haengender gilt als abgelaufen."""
    if auftrag is None or auftrag.stand not in ("offen", "gescheitert"):
        return None
    if auftrag.stand == "offen" and jetzt - auftrag.angelegt_am >= PRUEF_FRIST:
        return {"stand": "gescheitert", "grund": ABGELAUFEN}
    return {"stand": auftrag.stand, "grund": auftrag.grund}


def _darf(wer: Mitglied, projekt: Projekt, pruefer_da: bool) -> dict[str, bool]:
    aendern = rechte.darf_vorhaben_aendern(wer, projekt) and projekt.stand in _AENDERBAR
    entscheidbar = projekt.stand in _ENTSCHEIDBAR
    return {
        "aendern": aendern,
        "bestaetigen": aendern and projekt.stand == "vorhaben",
        "bewertung_verlangen": pruefer_da and rechte.darf_bewertung_verlangen(wer, projekt),
        "entscheiden": entscheidbar and rechte.darf_entscheiden(wer, projekt),
        "ueberstimmen": entscheidbar and rechte.darf_ueberstimmen(wer, projekt),
    }


def _verdraengung(speicher: Speicher, org: str, v: _Vorhaben, abteilungen: dict[str, Abteilung],
                  heute: date) -> dict:
    """Was eine Annahme jetzt verdraengen wuerde, gerechnet ab dem laufenden Monat."""
    ab_monat = monat_von(heute)
    daten = rang_daten(speicher, org, ab_monat)
    letzte = v.letzte
    neu = Kandidat(v.projekt.id, letzte.prozent if letzte else None, v.projekt.eingereicht_am)
    vorschau = annahme_vorschau(neu, projekt_last(v.projekt.id, v.einreichung.angaben.aufwaende, (), (), ab_monat),
                                daten.kandidaten, daten.lasten, speicher.kapazitaeten(org))
    prozent = {k.projekt_id: k.prozent for k in daten.kandidaten}

    def name(abteilung_id: str) -> str:
        return _abteilung(abteilungen, abteilung_id)["name"]
    return {
        "rang": vorschau.rang,
        "ueberbucht": [{"abteilung": name(z.abteilung_id), "monat": z.monat, "kapazitaet": z.kapazitaet,
                        "last": z.last} for z in vorschau.ueberbucht],
        "ungepflegt": [{"abteilung": name(z.abteilung_id), "monat": z.monat} for z in vorschau.ungepflegt],
        "wartende": [{"id": projekt_id, "name": daten.projekte[projekt_id].name, "prozent": prozent[projekt_id]}
                     for projekt_id in vorschau.wartende],
    }


# --- Der Lauf im Hintergrund ------------------------------------------------------------------
def _lauf(speicher: Speicher, pruefer: Pruefer, org: str, auftrag: Pruefauftrag,
          uhr: Callable[[], datetime]) -> Callable[[], None]:
    """Der Prueflauf fuer `starten`. Er wirft nie; im Protokoll steht kein Text aus dem Vorhaben."""
    def lauf() -> None:
        try:
            pruefung.ausfuehren(speicher, pruefer, org, auftrag, uhr)
        except PruefungGescheitert as fehler:
            log.warning("Prüfauftrag %s gescheitert: %s", auftrag.id, fehler.grund)  # Grund aus PRUEFER_GRUENDE
        except Veraltet:
            log.warning("Prüfauftrag %s verworfen: Während der Bewertung wurden die Angaben geändert "
                        "oder das Vorhaben entschieden.", auftrag.id)
        except NichtGefunden:
            log.warning("Prüfauftrag %s war beim Speichern nicht mehr offen.", auftrag.id)
        except Exception as fehler:
            # Nur die Art des Fehlers, keine Kette: scheitert das Scheitern-Setzen nach einem Fehler des
            # Modells, haengt dessen Text (etwa ein erfundenes Beleg-Kurzzeichen) an der Ausnahme.
            log.error("Prüfauftrag %s: unerwarteter Fehler im Lauf (%s).", auftrag.id, type(fehler).__name__)
    return lauf


# --- Die Wege ---------------------------------------------------------------------------------
def eingang_wege(app: FastAPI, speicher: Speicher, angemeldet: Callable[[Request], Angemeldet],
                 uhr: Callable[[], datetime], pruefer: Pruefer | None,
                 starten: Callable[[Callable[[], None]], None],
                 nach_annahme: Callable[[str, str], None] | None = None) -> None:
    """Haengt die Wege des Eingangs an `app`. Die Fehlerbehandlung kommt von dienst.app_bauen.

    `nach_annahme(org, projekt_id)` laeuft, nachdem der Speicher eine Annahme festgehalten hat (dort
    stoesst dienst.app_bauen den Plan-Vorschlag an). Was darin scheitert, aendert die Antwort nicht.
    """

    def projekt_laden(ich: Angemeldet, projekt_id: str) -> Projekt:
        """Das Projekt eines Vorhabens, das `ich` sehen darf; sonst, oder ohne Einreichung, 404."""
        projekt = speicher.projekt(ich.org, projekt_id)
        if (projekt is None or not rechte.darf_vorhaben_sehen(ich.mitglied, projekt)
                or speicher.einreichung(ich.org, projekt_id) is None):
            raise _Fehler(404, NICHT_GEFUNDEN)
        return projekt

    def beleg_laden(ich: Angemeldet, beleg_id: str) -> tuple[Beleg, Projekt]:
        beleg = speicher.beleg(ich.org, beleg_id)
        if beleg is None:
            raise _Fehler(404, NICHT_GEFUNDEN)
        return beleg, projekt_laden(ich, beleg.projekt_id)

    def voll(ich: Angemeldet, projekt_id: str) -> dict:
        v = _vorhaben_lesen(speicher, ich.org, projekt_laden(ich, projekt_id))
        if v is None:  # die Einreichung gibt es; Einreichungen werden nie geloescht
            raise _Fehler(404, NICHT_GEFUNDEN)
        mitglieder, abteilungen = mitglieder_von(speicher, ich), abteilungen_von(speicher, ich)
        namen = {m.id: m.name for m in mitglieder.values()}
        ziele = speicher.ziele(ich.org)
        jetzt = uhr()
        darf = _darf(ich.mitglied, v.projekt, pruefer is not None)
        klassen = klassen_fuer(speicher, ich, v.projekt)
        antwort = _kurz(v, ich, mitglieder, abteilungen)
        antwort.update({
            "angaben": _angaben(v.einreichung.angaben, abteilungen, {z.id: z for z in ziele}),
            # Die Auswahl beim Einreichen: nur Ziele, die nicht beendet sind.
            "ziele": [{"id": z.id, "text": z.text} for z in ziele if z.beendet_am is None],
            "belege": [felder.zeigen("beleg", _beleg(b, namen), klassen) for b in v.belege],
            "bewertungen": [felder.zeigen("bewertung", _bewertung(b, v.stand_jetzt, mit_sichten=i == 0), klassen)
                            for i, b in enumerate(v.bewertungen)],
            "pruefung": _pruefung(speicher.pruefauftrag(ich.org, projekt_id), jetzt),
            "entscheidungen": [{"zeit": _zeit(e.zeit), "art": e.art, "von": namen.get(e.von_id, UNBEKANNT),
                                "begruendung": e.begruendung, "ueberstimmt": e.ueberstimmt, "prozent": e.prozent,
                                "schwelle": e.schwelle}
                               for e in speicher.entscheidungen(ich.org, projekt_id)],
            "darf": darf,
        })
        if darf["entscheiden"]:
            antwort["verdraengung"] = _verdraengung(speicher, ich.org, v, abteilungen, jetzt.date())
        antwort["verlauf"] = verlauf_von(speicher, ich, projekt_id, namen, klassen)
        return felder.zeigen("vorhaben", antwort, klassen)

    def bewertung_ausloesen(ich: Angemeldet, projekt: Projekt, verlangt_von_id: str | None,
                            pruefer: Pruefer) -> None:
        """Legt den Pruefauftrag an (ein `Gesperrt` geht hoch) und gibt den Lauf an `starten`."""
        anlass = "eingang" if projekt.stand == "in_pruefung" else "leitung"
        auftrag = speicher.pruefauftrag_anlegen(ich.org, projekt.id, anlass, verlangt_von_id, uhr())
        starten(_lauf(speicher, pruefer, ich.org, auftrag, uhr))

    # --- Lesen ------------------------------------------------------------------------------
    @app.get("/v1/mitglieder")
    def mitglieder_lesen(ich: Angemeldet = Depends(angemeldet)):
        abteilungen = abteilungen_von(speicher, ich)
        return [{"id": m.id, "name": m.name, "stufe": m.stufe, "abteilung": _abteilung(abteilungen, m.abteilung_id)}
                for m in speicher.mitglieder(ich.org)]

    @app.get("/v1/eingang")
    def eingang_lesen(ich: Angemeldet = Depends(angemeldet)):
        sichtbar = [p for p in speicher.projekte(ich.org)
                    if p.stand in _EINGANG_REIHENFOLGE and rechte.darf_vorhaben_sehen(ich.mitglied, p)]
        vorhaben = [v for v in (_vorhaben_lesen(speicher, ich.org, p) for p in sichtbar) if v is not None]
        vorhaben.sort(key=lambda v: (_EINGANG_REIHENFOLGE[v.projekt.stand], v.projekt.eingereicht_am, v.projekt.id))
        mitglieder, abteilungen = mitglieder_von(speicher, ich), abteilungen_von(speicher, ich)
        return {"pruefer": pruefer.kennung if pruefer is not None else None,
                "schwelle": speicher.schwelle(ich.org),
                "vorhaben": [felder.zeigen("vorhaben", _kurz(v, ich, mitglieder, abteilungen),
                                           klassen_fuer(speicher, ich, v.projekt)) for v in vorhaben]}

    @app.get("/v1/vorhaben/{projekt_id}")
    def vorhaben_lesen(projekt_id: str, ich: Angemeldet = Depends(angemeldet)):
        return voll(ich, projekt_id)

    # --- Schreiben: Ziel laden (404), Recht pruefen (403), dann der Speicher ------------------
    @app.post("/v1/vorhaben", status_code=201)
    def vorhaben_anlegen(rumpf: AngabenRumpf, ich: Angemeldet = Depends(angemeldet)):
        neu = speicher.vorhaben_anlegen(ich.org, rumpf.angaben(), ich.mitglied.id, uhr())
        return voll(ich, neu.id)

    @app.put("/v1/vorhaben/{projekt_id}")
    def vorhaben_aendern(projekt_id: str, rumpf: AngabenRumpf, ich: Angemeldet = Depends(angemeldet)):
        projekt = projekt_laden(ich, projekt_id)
        erlaubt(rechte.darf_vorhaben_aendern(ich.mitglied, projekt))
        speicher.einreichung_setzen(ich.org, projekt.id, rumpf.angaben(), ich.mitglied.id, uhr())
        return voll(ich, projekt.id)

    @app.post("/v1/vorhaben/{projekt_id}/belege", status_code=201)
    def beleg_anlegen(projekt_id: str, rumpf: BelegRumpf, ich: Angemeldet = Depends(angemeldet)):
        projekt = projekt_laden(ich, projekt_id)
        erlaubt(rechte.darf_vorhaben_aendern(ich.mitglied, projekt))
        speicher.beleg_anlegen(ich.org, projekt.id, rumpf.zu, rumpf.beschreibung,
                               rumpf.verweis, ich.mitglied.id, uhr())
        return voll(ich, projekt.id)

    @app.post("/v1/belege/{beleg_id}/zurueckziehen")
    def beleg_zurueckziehen(beleg_id: str, rumpf: LeerRumpf, ich: Angemeldet = Depends(angemeldet)):
        beleg, projekt = beleg_laden(ich, beleg_id)
        erlaubt(rechte.darf_vorhaben_aendern(ich.mitglied, projekt))
        speicher.beleg_zurueckziehen(ich.org, beleg.id, ich.mitglied.id, uhr())
        return voll(ich, projekt.id)

    @app.post("/v1/belege/{beleg_id}/gesehen")
    def beleg_gesehen(beleg_id: str, rumpf: LeerRumpf, ich: Angemeldet = Depends(angemeldet)):
        beleg, projekt = beleg_laden(ich, beleg_id)
        erlaubt(rechte.darf_entscheiden(ich.mitglied, projekt))
        speicher.beleg_gesehen(ich.org, beleg.id, ich.mitglied.id, uhr())
        return voll(ich, projekt.id)

    @app.post("/v1/vorhaben/{projekt_id}/bestaetigen")
    def bestaetigen(projekt_id: str, rumpf: LeerRumpf, ich: Angemeldet = Depends(angemeldet)):
        projekt = projekt_laden(ich, projekt_id)
        erlaubt(rechte.darf_vorhaben_aendern(ich.mitglied, projekt))
        bestaetigt = speicher.einreichung_bestaetigen(ich.org, projekt.id, ich.mitglied.id, uhr())
        if pruefer is not None:
            try:
                bewertung_ausloesen(ich, bestaetigt, None, pruefer)
            except Gesperrt:
                pass  # laeuft schon, unveraendert oder heute schon bewertet: es gilt die letzte Bewertung
        return voll(ich, projekt.id)

    @app.post("/v1/projekte/{projekt_id}/bewertung", status_code=202)
    def bewertung_verlangen(projekt_id: str, rumpf: LeerRumpf, ich: Angemeldet = Depends(angemeldet)):
        projekt = sichtbares_projekt(speicher, ich, projekt_id)
        erlaubt(rechte.darf_bewertung_verlangen(ich.mitglied, projekt))
        if pruefer is None:
            raise _Fehler(409, KEIN_PRUEFER)
        bewertung_ausloesen(ich, projekt, ich.mitglied.id, pruefer)
        auftrag = speicher.pruefauftrag(ich.org, projekt.id)
        return felder.zeigen("vorhaben", {"pruefung": None if auftrag is None else {"stand": auftrag.stand,
                                                                                    "grund": auftrag.grund}},
                             klassen_fuer(speicher, ich, projekt))

    @app.post("/v1/vorhaben/{projekt_id}/entscheidung")
    def entscheiden(projekt_id: str, rumpf: EntscheidungRumpf, ich: Angemeldet = Depends(angemeldet)):
        projekt = projekt_laden(ich, projekt_id)
        erlaubt(rechte.darf_entscheiden(ich.mitglied, projekt))
        if rumpf.ueberstimmen:
            erlaubt(rechte.darf_ueberstimmen(ich.mitglied, projekt))
        entscheidung = speicher.entscheiden(ich.org, projekt.id, rumpf.art, rumpf.begruendung,
                                            rumpf.projektleitung_id, rumpf.ueberstimmen, ich.mitglied.id, uhr())
        if entscheidung.art == "angenommen" and nach_annahme is not None:
            try:
                nach_annahme(ich.org, projekt.id)
            except Exception as fehler:
                # Die Annahme gilt; nur die Art des Fehlers, kein Text.
                log.error("Projekt %s: nach der Annahme unerwarteter Fehler (%s).", projekt.id,
                          type(fehler).__name__)
        return voll(ich, projekt.id)
