"""Der Plan-Vorschlag im Portfolio-Dienst: lesen, verlangen, bestaetigen, verwerfen; dazu die Hinweise.

`plan_wege` haengt die Wege an die App aus dienst.py (`app_bauen`). Es gelten dieselben Regeln wie
dort: erst das Ziel laden (404), dann das Recht (403), dann der Aufruf am Speicher. Einen Vorschlag
gibt es fuer jeden, der sein Projekt sieht (`dienst.sichtbares_projekt`); fuer alle anderen ist er
unbekannt. Sein Inhalt ist `intern` (felder.py): ihn sieht, wer beteiligt ist oder einen Anteil
darin bestaetigen darf (`plan_antwort`).
Wer bestaetigt, kommt aus der Anmeldung, nie aus dem Rumpf. Kein Rumpf nimmt Stand, Prozent,
Empfehlung, Rang oder Fortschritt an; Anteile und Pakete schlaegt nur der Planer vor.

Den Vorschlag fuellt ein Lauf, den der Dienst an `starten` gibt (im Betrieb etwa ein eigener
Thread): Lauf `fuehren` buchen (ausser in der Vorfuehrung), die Unterlage bauen (nur dieses
Projekt, Namen der Abteilungen, keine Namen von Mitgliedern), den Planer fragen, die Antwort mit
`plan_pruefen` pruefen und mit `plan_fuellen` speichern. Scheitert etwas, steht im Vorschlag ein
Grundwort (`nicht_erreichbar`, `budget`, `antwort_unbrauchbar`), nie Text des Modells. Ist der
Vorschlag inzwischen abgeloest (der Speicher wirft `Veraltet`), wird das Ergebnis still verworfen.
Im Protokoll steht kein Text aus dem Projekt und keiner aus einer Antwort.

`GET /v1/hinweise` sagt einer Person, was auf sie wartet (Vorschlaege, bei denen sie jetzt
bestaetigen kann) und was gescheitert ist (Bewertung oder Plan, hoechstens 30 Tage zurueck, nur
solange es der juengste Lauf seiner Art ist), nur fuer Projekte, die sie sieht und bei denen sie
entscheiden oder fuehren darf.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta

from fastapi import Depends, FastAPI, Request

from spaces.portfolio import felder, rechte
from spaces.portfolio.abo import AboFehler
from spaces.portfolio.dienst import (
    NICHT_GEFUNDEN,
    UNBEKANNT,
    Eingeordnet,
    _abteilung,
    _Fehler,
    _Rumpf,
    _zeit,
    abteilungen_von,
    erlaubt,
    klassen_fuer,
    mitglieder_von,
    sichtbares_projekt,
    verborgen,
)
from spaces.portfolio.dienst_eingang import ABGELAUFEN, LeerRumpf
from spaces.portfolio.dienst_gespraech import namen_der_organisation
from spaces.portfolio.felder import Klasse
from spaces.portfolio.lauf import LaufErschoepft
from spaces.portfolio.modell import Abteilung, Mitglied, PlanAnteil, PlanVorschlag, Projekt
from spaces.portfolio.plan import Planer, plan_pruefen, unterlage_bauen
from spaces.portfolio.pruefung import PRUEFER_GRUENDE, PrueferFehler
from spaces.portfolio.speicher import (
    PLAN_FRIST,
    PRUEF_FRIST,
    Doppelt,
    Gesperrt,
    NichtGefunden,
    Speicher,
    Ungueltig,
    Veraltet,
)

log = logging.getLogger("portfolio")

KEIN_PLANER = "Der Agent ist hier nicht angeschlossen."
SCHON_BESTAETIGT = "Diese Stelle des Vorschlags ist schon bestätigt."
HINWEIS_TAGE = 30  # so weit zurueck zeigen die Hinweise, was gescheitert ist
BEWERTUNG = "Bewertung"
PLAN = "Plan"
# Fester Satz je Grund eines gescheiterten Pruefauftrags (dieselben Saetze wie auf der Seite Eingang).
PRUEF_GRUND_SATZ: dict[str, str] = {
    "nicht_erreichbar": "Der Prüfer war nicht erreichbar.",
    "budget": "Das Budget für Bewertungen ist aufgebraucht.",
    "antwort_unbrauchbar": "Die Antwort des Prüfers war nicht zu gebrauchen.",
    ABGELAUFEN: "Sie hat zu lange gedauert und ist abgelaufen.",
}
# Fester Satz je Grund eines gescheiterten Plan-Vorschlags.
PLAN_FEHL_SATZ: dict[str, str] = {
    "nicht_erreichbar": "Der Agent war nicht erreichbar.",
    "budget": "Für heute ist der Agent ausgeschöpft.",
    "antwort_unbrauchbar": "Der Vorschlag des Agenten war nicht zu gebrauchen.",
}
_PRUEF_SONST = "Die Bewertung ist gescheitert."
_PLAN_SONST = "Der Vorschlag ist gescheitert."

_VORFUEHRUNG = "vorfuehrung"  # Kennung des BeispielPlaners: feste Regel, kein Modell, bucht keinen Lauf
_UNBRAUCHBAR = "antwort_unbrauchbar"


# --- Ruempfe ----------------------------------------------------------------------------------
class AnteilRumpf(_Rumpf):
    abteilung_id: str


class VerwerfenRumpf(_Rumpf):
    grund: str


# --- Antworten bauen --------------------------------------------------------------------------
def leitungen_der_abteilung(mitglieder: dict[str, Mitglied], abteilung_id: str) -> list[Mitglied]:
    """Die Mitglieder dieser Abteilung mit Stufe `leitung`."""
    return [m for m in mitglieder.values() if m.abteilung_id == abteilung_id and m.stufe == "leitung"]


def _bestaetigt(von_id: str | None, am: datetime | None, namen: dict[str, str]) -> dict | None:
    if von_id is None:
        return None
    return {"von": namen.get(von_id, UNBEKANNT), "am": _zeit(am)}


def liegen_geblieben(plan: PlanVorschlag, jetzt: datetime) -> bool:
    """Ein Vorschlag, der seit PLAN_FRIST oder laenger `entsteht`: er gilt als gescheitert (`nicht_erreichbar`),
    wie in den Hinweisen und wie `plan_anlegen` im Speicher ihn beim naechsten Verlangen setzt."""
    return plan.stand == "entsteht" and jetzt - plan.angelegt_am >= PLAN_FRIST


def plan_fehl_satz(grund: str) -> str:
    """Der feste Satz zum Grundwort eines gescheiterten Vorschlags, fuer Hinweise und Vorschlag gleich."""
    return PLAN_FEHL_SATZ.get(grund, _PLAN_SONST)


def plan_antwort(plan: PlanVorschlag, projekt: Projekt, wer: Mitglied, abteilungen: dict[str, Abteilung],
                 mitglieder: dict[str, Mitglied], jetzt: datetime, klassen: frozenset[Klasse],
                 juengster: bool = False) -> dict:
    """Ein Vorschlag mit dem, was `wer` daran jetzt tun darf (nur, solange er `offen` ist), ueber `felder.zeigen`.

    `klassen` sind die Klassen, die `wer` beim Projekt sieht (`dienst.klassen_fuer`). Ein Plan-Vorschlag
    ist `intern`. Wer einen Anteil des Vorschlags bestaetigen darf (oder schon bestaetigt hat), sieht ihn
    trotzdem ganz: Die Leitung einer vorgeschlagenen Abteilung ist vor der Bestaetigung noch nicht
    beteiligt (der Anteil entsteht erst, wenn der Plan gilt), muss aber sehen, was sie bestaetigt.

    Die `darf_...`-Felder rechnen mit denselben Regeln aus rechte.py wie die Wege. Ein liegen
    gebliebener Vorschlag steht als `gescheitert` mit Grund `nicht_erreichbar` da; verwerfen laesst er
    sich wie ein offener (`darf_verwerfen`, der Speicher setzt ihn dabei erst gescheitert). `darf_verlangen`
    (einen neuen Vorschlag) gilt nur am juengsten Vorschlag eines Projekts, wenn er gescheitert
    (auch liegen geblieben) oder verworfen ist: dann nimmt `plan_anlegen` einen neuen an.
    `grund_satz` ist bei einem gescheiterten Vorschlag der feste Satz zu seinem Grund (`plan_fehl_satz`),
    sonst leer.
    """
    offen = plan.stand == "offen"
    liegt = liegen_geblieben(plan, jetzt)
    stand = "gescheitert" if liegt else plan.stand
    grund = "nicht_erreichbar" if liegt else plan.verworfen_grund
    namen = {m.id: m.name for m in mitglieder.values()}
    zustaendig = {a.abteilung_id: rechte.darf_plan_bestaetigen_anteil(
        wer, a.abteilung_id, leitungen_der_abteilung(mitglieder, a.abteilung_id)) for a in plan.anteile}
    antwort = {
        "id": plan.id,
        "stand": stand,
        "begruendung": plan.begruendung,
        "anteile": [{
            "abteilung": _abteilung(abteilungen, a.abteilung_id),
            "start_monat": a.start_monat,
            "end_monat": a.end_monat,
            "pakete": [{"titel": p.titel, "aufwand_pt": p.aufwand_pt, "fuer_space": p.fuer_space} for p in a.pakete],
            "bestaetigt": _bestaetigt(a.bestaetigt_von_id, a.bestaetigt_am, namen),
            "darf_bestaetigen": offen and a.bestaetigt_von_id is None and zustaendig[a.abteilung_id],
        } for a in plan.anteile],
        "ganz": _bestaetigt(plan.ganz_bestaetigt_von_id, plan.ganz_bestaetigt_am, namen),
        "darf_ganz": (offen and plan.ganz_bestaetigt_von_id is None
                      and rechte.darf_plan_bestaetigen_ganz(wer, projekt)),
        "darf_verwerfen": (offen or liegt) and rechte.darf_plan_verwerfen(wer, projekt),
        "darf_verlangen": (juengster and stand in ("gescheitert", "verworfen")
                           and rechte.darf_plan_verlangen(wer, projekt)),
        "verworfen_grund": grund,
        "grund_satz": plan_fehl_satz(grund) if stand == "gescheitert" else "",
    }
    if any(zustaendig.values()):
        klassen = klassen | {"intern"}
    return felder.zeigen("plan", antwort, klassen)


def _kann_bestaetigen(eintrag: dict) -> bool:
    """Ob `wer` am Vorschlag jetzt etwas bestaetigen darf. Ohne `intern` fehlen die Anteile: dann nichts."""
    return eintrag["darf_ganz"] or any(a["darf_bestaetigen"] for a in eintrag.get("anteile", ()))


# --- Was gescheitert ist (Hinweise) -----------------------------------------------------------
def _bewertung_gescheitert(speicher: Speicher, org: str, projekt_id: str,
                           jetzt: datetime) -> tuple[str, datetime] | None:
    """Grund und Zeit, wenn der juengste Pruefauftrag gescheitert ist; ein haengender gilt als abgelaufen."""
    auftrag = speicher.pruefauftrag(org, projekt_id)
    if auftrag is None:
        return None
    if auftrag.stand == "gescheitert":
        return auftrag.grund, auftrag.beendet_am or auftrag.angelegt_am
    if auftrag.stand == "offen" and jetzt - auftrag.angelegt_am >= PRUEF_FRIST:
        return ABGELAUFEN, auftrag.angelegt_am + PRUEF_FRIST
    return None


def _plan_gescheitert(speicher: Speicher, org: str, projekt_id: str, plaene: list[PlanVorschlag],
                      jetzt: datetime) -> tuple[str, datetime] | None:
    """Grund und Zeit, wenn der juengste Vorschlag gescheitert ist; ein haengender gilt als nicht erreichbar.

    Die Zeit ist die des Verlaufseintrags `plan_gescheitert` (auch ein Vorschlag, der liegen blieb und
    beim Anlegen eines neuen gescheitert gesetzt wurde, hat einen, zur Zeit dieses Anlegens); ohne
    Eintrag (Daten von vorher) das Ende der Frist.
    """
    if not plaene:
        return None
    juengster = plaene[0]  # der Speicher liefert den neuesten zuerst
    if liegen_geblieben(juengster, jetzt):
        return "nicht_erreichbar", juengster.angelegt_am + PLAN_FRIST
    if juengster.stand != "gescheitert":
        return None
    eintrag = next((e for e in speicher.verlauf(org, projekt_id)
                    if e.art == "plan_gescheitert" and e.zeit >= juengster.angelegt_am), None)
    return juengster.verworfen_grund, eintrag.zeit if eintrag is not None else juengster.angelegt_am + PLAN_FRIST


# --- Der Lauf im Hintergrund ------------------------------------------------------------------
def _fragen(speicher: Speicher, planer: Planer, org: str, projekt_id: str,
            heute: date) -> tuple[tuple[PlanAnteil, ...], str] | str:
    """Anteile und Begruendung, oder das Grundwort, woran es scheiterte.

    Jede Ausnahme des Planers oder aus dem Pruefen seiner Antwort (auch `PlanUngueltig`,
    RecursionError oder eine falsche Form) ist `antwort_unbrauchbar`, ausser ein `PrueferFehler`
    oder `AboFehler` nennt einen bekannten Grund. Ihr Text wird nirgends weitergegeben.
    """
    try:
        einreichung = speicher.einreichung(org, projekt_id)
        if einreichung is None:  # ein angenommenes Projekt kommt immer aus dem Eingang
            return _UNBRAUCHBAR
        namen = namen_der_organisation(speicher, org)
        roh = planer.vorschlagen(unterlage_bauen(einreichung.angaben, namen.abteilung_name, heute))
        return plan_pruefen(roh, namen.abteilung_kennung)
    except (PrueferFehler, AboFehler) as fehler:
        return fehler.grund if fehler.grund in PRUEFER_GRUENDE else _UNBRAUCHBAR
    except LaufErschoepft:
        return "budget"
    except Exception:
        return _UNBRAUCHBAR


def _planen(speicher: Speicher, planer: Planer, org: str, plan_id: str, uhr: Callable[[], datetime]) -> None:
    """Fuellt den Vorschlag oder setzt ihn gescheitert. `Veraltet`, wenn er nicht mehr entsteht."""
    plan = speicher.plan(org, plan_id)
    if plan is None or plan.stand != "entsteht":
        raise Veraltet(plan_id)  # schon gefuellt, gescheitert oder abgeloest: nicht (noch einmal) fragen
    grund: str | None = None
    if planer.kennung != _VORFUEHRUNG:
        # Gebucht wird vor dem Fragen: auch ein Lauf, der danach scheitert, hat das Modell gefragt.
        try:
            speicher.lauf_buchen(org, "fuehren", uhr())
        except LaufErschoepft:
            grund = "budget"
    if grund is None:
        ergebnis = _fragen(speicher, planer, org, plan.projekt_id, uhr().date())
        if isinstance(ergebnis, str):
            grund = ergebnis
        else:
            anteile, begruendung = ergebnis
            try:
                speicher.plan_fuellen(org, plan_id, anteile, begruendung, uhr())
                return
            except Ungueltig:
                grund = _UNBRAUCHBAR
    speicher.plan_scheitern(org, plan_id, grund, uhr())
    log.warning("Plan %s: Vorschlag gescheitert (%s).", plan_id, grund)  # nur das Grundwort


def _lauf(speicher: Speicher, planer: Planer, org: str, plan_id: str,
          uhr: Callable[[], datetime]) -> Callable[[], None]:
    """Der Lauf fuer `starten`. Er wirft nie und fragt nie ein zweites Mal."""
    def lauf() -> None:
        try:
            _planen(speicher, planer, org, plan_id, uhr)
        except (Veraltet, NichtGefunden):
            log.info("Plan %s: Lauf abgelöst, sein Ergebnis ist verworfen.", plan_id)
        except Exception as fehler:
            # Nur die Art des Fehlers, kein Text: der koennte aus dem Projekt oder der Antwort stammen.
            log.error("Plan %s: unerwarteter Fehler im Lauf (%s).", plan_id, type(fehler).__name__)
    return lauf


def lauf_starten(speicher: Speicher, planer: Planer, org: str, plan_id: str, uhr: Callable[[], datetime],
                 starten: Callable[[Callable[[], None]], None]) -> bool:
    """Gibt den Lauf fuer einen eben angelegten Vorschlag an `starten`; False, wenn das nicht ging.

    Wirft `starten`, gibt es keinen Lauf, also haengt der Vorschlag nicht bis PLAN_FRIST: Er ist gleich
    gescheitert (`nicht_erreichbar`). Im Protokoll steht nur die Art des Fehlers, kein Text. Beide Wege,
    die einen Vorschlag anstossen (Verlangen und Annahme), gehen hier durch.
    """
    try:
        starten(_lauf(speicher, planer, org, plan_id, uhr))
        return True
    except Exception as fehler:
        log.error("Plan %s: Lauf nicht gestartet (%s).", plan_id, type(fehler).__name__)
    try:
        speicher.plan_scheitern(org, plan_id, "nicht_erreichbar", uhr())
    except (Veraltet, NichtGefunden):
        pass  # der Lauf lief doch schon und hat den Vorschlag gesetzt
    return False


def vorschlag_anstossen(speicher: Speicher, planer: Planer, org: str, projekt_id: str,
                        uhr: Callable[[], datetime], starten: Callable[[Callable[[], None]], None]) -> None:
    """Nach einer Annahme: einen Vorschlag anlegen und den Lauf ueber `lauf_starten` geben.

    Entsteht schon einer oder wartet einer auf Bestaetigung (`Gesperrt`), geschieht still nichts.
    Wirft `starten`, ist der Vorschlag gescheitert (`lauf_starten`). Andere Fehler gehen hoch; der
    Aufrufer (die Entscheidung) faengt sie, die Annahme gilt trotzdem.
    """
    try:
        plan = speicher.plan_anlegen(org, projekt_id, uhr())
    except Gesperrt:
        return
    lauf_starten(speicher, planer, org, plan.id, uhr, starten)


# --- Die Wege ---------------------------------------------------------------------------------
def plan_wege(app: FastAPI, speicher: Speicher, angemeldet: Callable[[Request], Eingeordnet],
              uhr: Callable[[], datetime], planer: Planer | None,
              starten: Callable[[Callable[[], None]], None]) -> None:
    """Haengt die Wege des Plan-Vorschlags und der Hinweise an `app`. Fehler behandelt dienst.app_bauen."""

    def plan_laden(ich: Eingeordnet, plan_id: str) -> tuple[PlanVorschlag, Projekt]:
        """Der Vorschlag und sein Projekt; unbekannt, fremd oder Projekt nicht sichtbar: 404."""
        plan = speicher.plan(ich.org, plan_id)
        if plan is None:
            raise _Fehler(404, NICHT_GEFUNDEN)
        return plan, sichtbares_projekt(speicher, ich, plan.projekt_id)

    def antwort(ich: Eingeordnet, plan: PlanVorschlag, projekt: Projekt) -> dict:
        return plan_antwort(plan, projekt, ich.mitglied, abteilungen_von(speicher, ich), mitglieder_von(speicher, ich),
                            uhr(), klassen_fuer(speicher, ich, projekt))

    # --- Lesen ------------------------------------------------------------------------------
    @app.get("/v1/projekte/{projekt_id}/plaene")
    def plaene_lesen(projekt_id: str, ich: Eingeordnet = Depends(angemeldet)):
        projekt = sichtbares_projekt(speicher, ich, projekt_id)
        klassen = klassen_fuer(speicher, ich, projekt)
        abteilungen, mitglieder = abteilungen_von(speicher, ich), mitglieder_von(speicher, ich)
        jetzt = uhr()
        return [plan_antwort(p, projekt, ich.mitglied, abteilungen, mitglieder, jetzt, klassen, juengster=i == 0)
                for i, p in enumerate(speicher.plaene(ich.org, projekt.id))]  # der neueste zuerst

    @app.get("/v1/hinweise")
    def hinweise_lesen(ich: Eingeordnet = Depends(angemeldet)):
        jetzt = uhr()
        seit = jetzt - timedelta(days=HINWEIS_TAGE)
        abteilungen, mitglieder = abteilungen_von(speicher, ich), mitglieder_von(speicher, ich)
        wartend: list[tuple[datetime, dict]] = []
        gescheitert: list[tuple[datetime, dict]] = []
        for projekt in speicher.projekte(ich.org):
            if verborgen(ich.mitglied, projekt):  # fehlt ganz
                continue
            klassen = klassen_fuer(speicher, ich, projekt)
            kurz = {"id": projekt.id, "name": projekt.name}
            plaene = speicher.plaene(ich.org, projekt.id)
            for p in plaene:
                if p.stand != "offen":
                    continue
                eintrag = plan_antwort(p, projekt, ich.mitglied, abteilungen, mitglieder, jetzt, klassen)
                if _kann_bestaetigen(eintrag):
                    wartend.append((p.angelegt_am, {**felder.zeigen("hinweis", {"projekt": kurz}, klassen), **eintrag}))
            if not (rechte.darf_entscheiden(ich.mitglied, projekt) or rechte.darf_fuehren(ich.mitglied, projekt)):
                continue
            for was, satz_zu, fehlschlag in (
                    (BEWERTUNG, lambda g: PRUEF_GRUND_SATZ.get(g, _PRUEF_SONST),
                     _bewertung_gescheitert(speicher, ich.org, projekt.id, jetzt)),
                    (PLAN, plan_fehl_satz, _plan_gescheitert(speicher, ich.org, projekt.id, plaene, jetzt))):
                if fehlschlag is None or fehlschlag[1] < seit:
                    continue
                grund, am = fehlschlag
                gescheitert.append((am, felder.zeigen("hinweis", {"projekt": kurz, "was": was,
                                                                  "grund_satz": satz_zu(grund), "am": _zeit(am)},
                                                      klassen)))
        wartend.sort(key=lambda x: x[0], reverse=True)
        gescheitert.sort(key=lambda x: x[0], reverse=True)
        return {"plaene": [e for _, e in wartend], "gescheitert": [e for _, e in gescheitert]}

    # --- Schreiben: Ziel laden (404), Recht pruefen (403), dann der Speicher ------------------
    @app.post("/v1/projekte/{projekt_id}/plaene", status_code=202)
    def plan_verlangen(projekt_id: str, rumpf: LeerRumpf, ich: Eingeordnet = Depends(angemeldet)):
        projekt = sichtbares_projekt(speicher, ich, projekt_id)
        erlaubt(rechte.darf_plan_verlangen(ich.mitglied, projekt))
        if planer is None:
            raise _Fehler(409, KEIN_PLANER)
        plan = speicher.plan_anlegen(ich.org, projekt.id, uhr())
        ergebnis = antwort(ich, plan, projekt)  # so, wie er angelegt ist, auch wenn `starten` sofort laeuft
        if not lauf_starten(speicher, planer, ich.org, plan.id, uhr, starten):
            raise _Fehler(503, plan_fehl_satz("nicht_erreichbar"))  # gescheitert gesetzt, keine 500
        return ergebnis

    @app.post("/v1/plaene/{plan_id}/anteil")
    def anteil_bestaetigen(plan_id: str, rumpf: AnteilRumpf, ich: Eingeordnet = Depends(angemeldet)):
        plan, projekt = plan_laden(ich, plan_id)
        if plan.stand == "offen" and all(a.abteilung_id != rumpf.abteilung_id for a in plan.anteile):
            raise _Fehler(404, NICHT_GEFUNDEN)  # diese Abteilung hat im Vorschlag keinen Anteil
        leitungen = leitungen_der_abteilung(mitglieder_von(speicher, ich), rumpf.abteilung_id)
        erlaubt(rechte.darf_plan_bestaetigen_anteil(ich.mitglied, rumpf.abteilung_id, leitungen))
        try:
            neu = speicher.plan_anteil_bestaetigen(ich.org, plan.id, rumpf.abteilung_id, ich.mitglied.id, uhr())
        except Doppelt:
            raise _Fehler(409, SCHON_BESTAETIGT) from None
        return antwort(ich, neu, projekt)

    @app.post("/v1/plaene/{plan_id}/ganz")
    def ganz_bestaetigen(plan_id: str, rumpf: LeerRumpf, ich: Eingeordnet = Depends(angemeldet)):
        plan, projekt = plan_laden(ich, plan_id)
        erlaubt(rechte.darf_plan_bestaetigen_ganz(ich.mitglied, projekt))
        try:
            neu = speicher.plan_ganz_bestaetigen(ich.org, plan.id, ich.mitglied.id, uhr())
        except Doppelt:
            raise _Fehler(409, SCHON_BESTAETIGT) from None
        return antwort(ich, neu, projekt)

    @app.post("/v1/plaene/{plan_id}/verwerfen")
    def verwerfen(plan_id: str, rumpf: VerwerfenRumpf, ich: Eingeordnet = Depends(angemeldet)):
        plan, projekt = plan_laden(ich, plan_id)
        erlaubt(rechte.darf_plan_verwerfen(ich.mitglied, projekt))
        neu = speicher.plan_verwerfen(ich.org, plan.id, rumpf.grund, ich.mitglied.id, uhr())
        return antwort(ich, neu, projekt)
