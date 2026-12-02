"""Nachfasser (Ausfuehrungskette K1).

Prueft fertige Agenten-Auftraege mit dem Validator der Capability, protokolliert
die Pruefung, setzt den gespeicherten Rest des Plans fort, gibt fehlgeschlagene,
abgelehnte und abgelaufene Auftraege zur Meldung frei und markiert ueberfaellige
Auftraege als abgelaufen. Laeuft als Thread in brain-loops.

Zustell-Vertrag (Schlussreview I7): ``pruefung.fortsetzung`` ist
``"laeuft"`` solange der Plan-Rest fortgesetzt wird, sonst ``"keine"``; nach
der Fortsetzung ``"fertig"`` oder ``"fehler"`` (+ ``fortsetzung_fehler``).
Der Ausfuehrer stellt Zeilen mit ``pruefung->>fortsetzung = 'laeuft'`` NICHT
zu. Schluessel und Wert ``"laeuft"`` sind Vertrag - nicht umbenennen.

Ergebnis im State (M2): die Fortsetzung legt ``{"response": ergebnis}`` unter
``state[output_var]`` ab - dieselbe Form wie der synchrone OpenFang-Pfad
(dort zusaetzlich tool_calls/usage), damit ``{{state.x.response}}``-Templates
in beiden Pfaden gleich wirken.
"""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Optional

from core.agent_auftraege import AGENT_AUFTRAEGE_ENABLED

logger = logging.getLogger("brain.nachfasser")

NACHFASSER_ENABLED = AGENT_AUFTRAEGE_ENABLED
NACHFASSER_TAKT_S = float(os.environ.get("NACHFASSER_TAKT_S", "5"))
# M1: plan_rest NULL = noch nicht geschrieben; so lange nach beendet warten.
PLAN_REST_WARTEN_S = 60.0
BUSY_MELDUNG = "Brain ausgelastet – bitte erneut anfragen"


def _roh_ergebnis(ergebnis: Any) -> Any:
    """I3: das Ergebnis als String an den Validator; leer/nur Leerraum -> None."""
    if ergebnis is None:
        return None
    if isinstance(ergebnis, str):
        return ergebnis if ergebnis.strip() else None
    return ergebnis


def _hat_rest(rest: Any) -> bool:
    return isinstance(rest, dict) and isinstance(rest.get("plan"), dict) and bool(rest["plan"].get("hops"))


def _zeitstempel(wert: Any) -> Optional[float]:
    if not isinstance(wert, str) or not wert:
        return None
    try:
        return datetime.fromisoformat(wert.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


class Nachfasser:
    def __init__(self, tabelle: Any, *, validator: Any, router: Any, plan_executor: Any,
                 exec_log: Any = None, jetzt: Callable[[], float] = time.time,
                 rueckweg_anschluss: Optional[Callable[[dict], dict]] = None,
                 dokument_anschluss: Optional[Callable[..., dict]] = None,
                 recherche_anschluss: Optional[Callable[[], dict]] = None,
                 coding_anschluss: Optional[Callable[[], dict]] = None,
                 mirofish_anschluss: Optional[Callable[[], dict]] = None) -> None:
        self.tabelle = tabelle
        self._jetzt = jetzt
        self.validator = validator
        self.router = router
        self.plan_executor = plan_executor
        self.exec_log = exec_log
        # Rueckweg der Ideen-Modellauftraege (core/ideen_rueckweg); in Tests eine Attrappe.
        self._rueckweg_anschluss = rueckweg_anschluss
        # Dokument-Auftraege (core/ideen_dokument); in Tests eine Attrappe.
        self._dokument_anschluss = dokument_anschluss
        # Recherchen zu einer Bubble (core/recherche_bubble); in Tests eine Attrappe.
        self._recherche_anschluss = recherche_anschluss
        # Bauauftraege an den Project Space (core/coding_auftrag); in Tests eine Attrappe.
        self._coding_anschluss = coding_anschluss
        # Bewertungen durch MiroFish (core/ideen_bewertung_mirofish); in Tests eine Attrappe.
        self._mirofish_anschluss = mirofish_anschluss
        # Baustufe B: Bereichs-Spuren beendeter Auftraege (core/bereichs_spur). Zeit der letzten
        # gelungenen Abfrage und was schon geschrieben ist (Kennung, Status) -> Zeit.
        self._spur_lief = False
        self._spur_offen_seit: Optional[float] = None
        self._spur_geschrieben: Dict[tuple, float] = {}

    def runde(self) -> Dict[str, int]:
        z = {"geprueft": 0, "bestaetigt": 0, "abgelehnt_pruefung": 0, "fortgesetzt": 0,
             "abgelaufen": 0, "gemeldet": 0, "fehler": 0, "wartet": 0, "spuren": 0, "spuren_offen": 0}
        try:
            fertige = self.tabelle.zu_pruefen()
        except Exception:  # noqa: BLE001
            logger.exception("zu_pruefen fehlgeschlagen")
            fertige = []
            z["fehler"] += 1
        for a in fertige:
            if self._plan_rest_ausstehend(a):
                z["wartet"] += 1
                continue
            try:
                self._pruefen(a, z)
            except Exception:  # noqa: BLE001 - ein Auftrag darf die Runde nicht stoppen
                logger.exception("Pruefung von Auftrag %s fehlgeschlagen", a.get("id"))
                z["fehler"] += 1
        try:
            beendete = self.tabelle.beendete_ohne_meldung()
        except Exception:  # noqa: BLE001
            logger.exception("beendete_ohne_meldung fehlgeschlagen")
            beendete = []
            z["fehler"] += 1
        for b in beendete:
            try:
                # Pruefung leer setzen, damit der Ausfuehrer die Meldung zustellen kann.
                if self.tabelle.pruefung_setzen(b["id"], {"verified": None, "reason": b.get("status")}):
                    z["gemeldet"] += 1
            except Exception:  # noqa: BLE001
                logger.exception("Meldung fuer Auftrag %s fehlgeschlagen", b.get("id"))
                z["fehler"] += 1
        self._recherchen(z)
        self._coding(z)
        self._mirofish(z)
        try:
            z["abgelaufen"] = int(self.tabelle.abgelaufene_markieren() or 0)
        except Exception:  # noqa: BLE001
            logger.exception("abgelaufene_markieren fehlgeschlagen")
            z["fehler"] += 1
        self._spuren(z)
        return z

    SPUR_START_ZURUECK_S = 3600      # beim Start des Prozesses: eine Stunde nachholen
    SPUR_ZURUECK_S = 900             # jede Runde: die letzten 15 Minuten
    SPUR_MAX_ZURUECK_S = 6 * 3600    # so weit reicht das Fenster nach einem langen Ausfall hoechstens
    SPUR_LIMIT = 100

    @staticmethod
    def _spur_marke(a: dict, schritte_zahl: Optional[int] = None) -> tuple:
        """Woran der Nachfasser erkennt, dass eine Zeile schon als Spur geschrieben ist: Kennung,
        Status, das Urteil der Pruefung und die Zahl der Schritte. Kommt die Pruefung spaeter oder
        waechst die Zahl der Schritte (eine laufende MiroFish-Bewertung ist bei der naechsten
        Rolle), aendert sich die Marke."""
        p = a.get("pruefung") if isinstance(a.get("pruefung"), dict) else None
        urteil = None if p is None else repr((p.get("verified"), p.get("rueckweg"), p.get("fortsetzung")))
        return (a.get("id"), a.get("status"), urteil, schritte_zahl)

    def _spuren(self, z: Dict[str, int]) -> None:
        """Baustufe B: fuer jeden Auftrag mit Satz-Kennung, der sich zuletzt geaendert hat, die
        Bereichs-Spur unter die Entscheidung seines Satzes schreiben (core/bereichs_spur.py).

        EIN Durchgang am Ende der Runde statt je einer Stelle pro Weg: Auftraege entstehen und
        enden hier, beim Ausfuehrer am PC, durch Ablauf der Frist oder in den Modulen fuer
        Recherche, Coding und White Paper. Die Tabelle kennt sie alle. Nach
        ``abgelaufene_markieren``, damit eben Abgelaufene dabei sind.

        Das Fenster: jede Runde die letzten ``SPUR_ZURUECK_S``. Was schon geschrieben ist, erkennt
        ``_spur_marke`` und wird uebersprungen. Scheitert das Lesen oder ein Schreiben, bleibt der
        Anfang des Fensters stehen, bis eine Runde ganz gelingt (hoechstens ``SPUR_MAX_ZURUECK_S``).
        Nach dem ersten Fehler hoert die Runde auf zu schreiben: haengt Neo4j, soll nicht jede
        Zeile ihre eigene Zeitgrenze abwarten. Wirft nie.
        """
        if not hasattr(self.tabelle, "geaenderte_seit"):
            return
        graph = getattr(self.plan_executor, "_decision_graph", None)
        if graph is None or not hasattr(graph, "upsert_bereichs_spur"):
            return
        from core import bereichs_spur

        jetzt = float(self._jetzt())
        seit = jetzt - (self.SPUR_ZURUECK_S if self._spur_lief else self.SPUR_START_ZURUECK_S)
        if self._spur_offen_seit is not None:
            seit = min(seit, self._spur_offen_seit)
        seit = max(seit, jetzt - self.SPUR_MAX_ZURUECK_S)
        self._spur_lief = True
        try:
            zeilen = self.tabelle.geaenderte_seit(
                datetime.fromtimestamp(seit, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), limit=self.SPUR_LIMIT)
        except Exception:  # noqa: BLE001
            logger.exception("geaenderte_seit fehlgeschlagen")
            z["fehler"] += 1
            self._spur_offen_seit = seit
            return
        zeilen = [a for a in zeilen or [] if isinstance(a, dict)]
        if len(zeilen) >= self.SPUR_LIMIT:
            logger.warning("Bereichs-Spur: %d geaenderte Auftraege im Fenster, aeltere fehlen", len(zeilen))
        try:
            verbinden = getattr(graph, "wieder_verbinden", None)
            if callable(verbinden):
                verbinden()
        except Exception:  # noqa: BLE001
            pass
        try:
            from core import ideen_bewertung_mirofish
            mirofish_ereignis: Any = ideen_bewertung_mirofish.EREIGNIS
        except Exception:  # noqa: BLE001 - ohne das Modul gibt es keine MiroFish-Schritte
            mirofish_ereignis = None

        offen = False
        for a in zeilen:
            trace_id = a.get("trace_id")
            if not a.get("id") or not isinstance(trace_id, str) or not trace_id:
                continue
            spur = None
            if (mirofish_ereignis is not None and a.get("capability") == mirofish_ereignis
                    and a.get("status") == "laeuft"):
                # Eine laufende Bewertung aendert ihren Status nicht, wohl aber ihre Rollen: die Spur
                # wird VOR der Markenpruefung gebaut (ein Abruf je Runde) und ihre Schritte gehen in
                # die Marke. Die fertige Spur wird ohne zweiten Abruf geschrieben.
                try:
                    spur = self._spur_aus(a, bereichs_spur)
                    schritte = spur.get("schritte")
                    marke = self._spur_marke(a, len(schritte) if isinstance(schritte, list) else None)
                except Exception:  # noqa: BLE001 - nur diese Zeile bleibt offen, die Runde geht weiter
                    logger.exception("Bereichs-Spur von Auftrag %s nicht gebaut", a.get("id"))
                    z["fehler"] += 1
                    offen = True
                    continue
            else:
                marke = self._spur_marke(a)
            if marke in self._spur_geschrieben:
                continue
            try:
                bestaetigt = graph.upsert_bereichs_spur(
                    trace_id, spur if spur is not None else self._spur_aus(a, bereichs_spur))
                wartet = getattr(graph, "wartet_auf_neo4j", None)
                if bestaetigt is False and callable(wartet) and wartet():
                    # Nur im Spiegel dieses Prozesses, den niemand liest: gilt nicht als geschrieben.
                    z["spuren_offen"] += 1
                    offen = True
                    break
                self._spur_geschrieben[marke] = jetzt
                z["spuren"] += 1
            except Exception:  # noqa: BLE001 - bleibt offen und wird wieder versucht
                logger.exception("Bereichs-Spur von Auftrag %s nicht geschrieben", a.get("id"))
                z["fehler"] += 1
                offen = True
                break
        self._spur_offen_seit = seit if offen else None
        for marke, wann in list(self._spur_geschrieben.items()):
            if jetzt - wann > self.SPUR_MAX_ZURUECK_S + self.SPUR_START_ZURUECK_S:
                del self._spur_geschrieben[marke]

    def _spur_aus(self, a: dict, bereichs_spur: Any) -> dict:
        """Die Spur eines Auftrags. Schritte nur, wo der Bereich sie hat: ein Bauauftrag bekommt
        die Stufen und die Zahlen der Aufgaben vom Coding-Dienst. Ist der Dienst nicht erreichbar,
        bleibt es bei Stand und Ergebnis ("Schritte nicht gemeldet"). Der Bereich eines
        Bauauftrags steht fest: seine Faehigkeit steht nicht im Verzeichnis der Bereiche.

        Eine MiroFish-Bewertung (``idea.bewerten``) bekommt je Rolle einen Schritt, gelesen mit
        ``sicht_lesen`` beim Status-Endpunkt von MiroFish (Quelle ``mirofish_dienst``). Ist MiroFish
        nicht erreichbar, bleibt es bei Stand und Ergebnis. Bekannte Grenze: das Fenster
        ``SPUR_ZURUECK_S`` gilt weiter; laeuft eine Bewertung laenger, kommt der Zwischenstand erst
        mit ihrem Ende wieder."""
        bereich = None
        try:
            from core import ideen_bewertung_mirofish

            if a.get("capability") == ideen_bewertung_mirofish.EREIGNIS:
                sicht = ideen_bewertung_mirofish.sicht_lesen(a)
                schritte = bereichs_spur.mirofish_schritte(sicht) if sicht is not None else None
                if schritte is not None:
                    return bereichs_spur.aus_auftrag(a, schritte=schritte, quelle="mirofish_dienst")
        except Exception as e:  # noqa: BLE001
            logger.warning("Rollen der MiroFish-Bewertung %s nicht gelesen: %s", a.get("id"), type(e).__name__)
        try:
            from core import coding_auftrag

            if a.get("capability") == coding_auftrag.EREIGNIS_START:
                bereich = "coding"
            uebergabe = a.get("uebergabe") if isinstance(a.get("uebergabe"), dict) else {}
            daten = uebergabe.get("coding") if isinstance(uebergabe.get("coding"), dict) else {}
            kennung = daten.get("auftrag")
            if bereich == "coding" and isinstance(kennung, str) and coding_auftrag._KENNUNG.match(kennung):
                status, stand = coding_auftrag.stand_abfragen(kennung)
                if status == 200 and isinstance(stand, dict):
                    try:
                        status_a, aufgaben = coding_auftrag.aufgaben_abfragen(kennung)
                    except Exception:  # noqa: BLE001 - die Stufen reichen auch ohne die Zahlen
                        status_a, aufgaben = 0, None
                    schritte = bereichs_spur.coding_schritte(stand, aufgaben if status_a == 200 else None)
                    return bereichs_spur.aus_auftrag(a, bereich=bereich, schritte=schritte, quelle="coding_dienst")
        except Exception as e:  # noqa: BLE001
            logger.warning("Stufen des Coding-Auftrags %s nicht gelesen: %s", a.get("id"), type(e).__name__)
        return bereichs_spur.aus_auftrag(a, bereich=bereich)

    def _recherchen(self, z: Dict[str, int]) -> None:
        """Laufende Recherchen: research_status fragen, Karte am Zustand pruefen, abschliessen.

        Vor ``abgelaufene_markieren``: eine Recherche, die gerade fertig wurde, wird noch
        abgeschlossen, bevor ihre Frist sie ablaufen laesst. Wirft nie.
        """
        if not hasattr(self.tabelle, "recherchen_laufend"):
            return
        from core import recherche_bubble
        try:
            anschluss = (self._recherche_anschluss or recherche_bubble.anschluss)()
        except Exception:  # noqa: BLE001
            logger.exception("Recherche-Anschluss nicht baubar")
            z["fehler"] += 1
            return
        for name, wert in recherche_bubble.runde(self.tabelle, **anschluss).items():
            z[name] = z.get(name, 0) + wert

    def _coding(self, z: Dict[str, int]) -> None:
        """Laufende Bauauftraege: Stand beim Project Space fragen, abschliessen. Wirft nie.

        Wie ``_recherchen`` vor ``abgelaufene_markieren``.
        """
        if not hasattr(self.tabelle, "coding_laufend"):
            return
        from core import coding_auftrag
        try:
            anschluss = self._coding_anschluss() if self._coding_anschluss else {}
        except Exception:  # noqa: BLE001
            logger.exception("Coding-Anschluss nicht baubar")
            z["fehler"] += 1
            return
        for name, wert in coding_auftrag.runde(self.tabelle, **anschluss).items():
            z[name] = z.get(name, 0) + wert

    def _mirofish(self, z: Dict[str, int]) -> None:
        """Laufende Bewertungen: Stand bei MiroFish fragen, Ergebnis speichern, abschliessen. Wirft nie.

        Wie ``_coding`` vor ``abgelaufene_markieren``.
        """
        if not hasattr(self.tabelle, "mirofish_laufend"):
            return
        from core import ideen_bewertung_mirofish
        try:
            anschluss = self._mirofish_anschluss() if self._mirofish_anschluss else {}
        except Exception:  # noqa: BLE001
            logger.exception("MiroFish-Anschluss nicht baubar")
            z["fehler"] += 1
            return
        for name, wert in ideen_bewertung_mirofish.runde(self.tabelle, **anschluss).items():
            z[name] = z.get(name, 0) + wert

    def _plan_rest_ausstehend(self, a: dict) -> bool:
        """M1: plan_rest NULL heisst 'noch nicht geschrieben' - bis 60 s nach
        beendet warten, danach als 'kein Rest' weitermachen."""
        if a.get("plan_rest") is not None:
            return False
        beendet = _zeitstempel(a.get("beendet"))
        if beendet is None:
            return False
        return self._jetzt() - beendet < PLAN_REST_WARTEN_S

    def _rueckweg(self, a: dict, z: Dict[str, int]) -> None:
        """Ideen-Modellauftrag: das Gehirn schreibt das Ergebnis ueber feste Aufrufe.

        Erst die Pruefung beanspruchen (``fortsetzung: laeuft`` haelt die Zustellung an),
        dann schreiben, dann abschliessen. Wer die Pruefung nicht setzen konnte, schreibt
        nicht: so wird ein Ergebnis nie zweimal geschrieben.
        """
        from core import ideen_dokument, ideen_rueckweg

        # Zusammenfassung und White Paper (core/ideen_dokument) gehen denselben Weg,
        # nur mit eigener Verarbeitung: Teil pruefen, naechsten Teil anlegen oder schreiben.
        dokument = ideen_dokument.rueckweg_aus(a) is not None
        if not self.tabelle.pruefung_setzen(a["id"], {"verified": None, "reason": "rueckweg laeuft",
                                                       "kind": "ideen_dokument" if dokument else "ideen_rueckweg",
                                                       "fortsetzung": "laeuft"}):
            return
        z["geprueft"] += 1
        try:
            if dokument:
                anschluss = (self._dokument_anschluss or ideen_dokument.anschluss)(a, anlegen=self.tabelle.anlegen)
                pruefung = ideen_dokument.verarbeiten(a, **anschluss)
            else:
                anschluss = (self._rueckweg_anschluss or ideen_rueckweg.anschluss)(a)
                pruefung = ideen_rueckweg.zurueckschreiben(a, **anschluss)
        except Exception as e:  # noqa: BLE001 - Anschluss nicht baubar: sichtbar, nichts geschrieben
            pruefung = {"verified": None, "reason": f"anschluss: {type(e).__name__}", "kind": "ideen_rueckweg",
                        "rueckweg": "fehler", "meldung": "Der Rückweg ist gerade nicht verfügbar; es wurde nichts geändert."}
        verified = pruefung.get("verified")
        if verified is True:
            z["bestaetigt"] += 1
        elif verified is False:
            z["abgelehnt_pruefung"] += 1
        self._protokollieren(a, a.get("capability") or "", verified, pruefung.get("reason"))
        # Ein Vorschlag (Karte inzwischen geaendert) ist kein Fehlschlag: die Meldung nennt
        # "Vorschlag zeigen/übernehmen" (core/ideen_vorschlag), die App liest sie ueber den Stand.
        abschluss = {**pruefung, "fortsetzung": "fertig"
                     if pruefung.get("rueckweg") in ("geschrieben", "weiter", "vorschlag") else "fehler"}
        if abschluss["fortsetzung"] == "fehler":
            # Der Ausfuehrer haengt das an seine Meldung an; ein deutscher Satz, kein Rohtext.
            abschluss["fortsetzung_fehler"] = pruefung.get("meldung") or "Rückweg gescheitert"
        try:
            self.tabelle.pruefung_ergaenzen(a["id"], abschluss)
        except Exception:  # noqa: BLE001
            logger.exception("pruefung_ergaenzen fuer Auftrag %s fehlgeschlagen", a.get("id"))

    def _pruefen(self, a: dict, z: Dict[str, int]) -> None:
        uebergabe = a.get("uebergabe")
        if isinstance(uebergabe, dict) and "rueckweg" in uebergabe:
            self._rueckweg(a, z)
            return
        cap = a.get("capability") or ""
        ergebnis = a.get("ergebnis")
        cfg = (self.router.get_capability(cap) or {}).get("validator")
        kind = cfg.get("kind") if isinstance(cfg, dict) else None
        if not cfg:
            pruefung = {"verified": None, "reason": "kein Pruefer", "kind": None}
            verified: Optional[bool] = None
        elif isinstance(kind, str) and kind.startswith("agent:"):
            # agent-Pruefer sind zu teuer/langsam fuer den Takt: nicht aufrufen.
            pruefung = {"verified": None, "reason": "agent-Pruefer nicht im Takt", "kind": kind}
            verified = None
        else:
            verdict = self.validator.validate(
                cfg, intent=a.get("auftrag"), arg=a.get("auftrag"), raw_result=_roh_ergebnis(ergebnis)) or {}
            verified = verdict.get("verified")
            on_fail = verdict.get("on_fail") or (cfg.get("on_fail") if isinstance(cfg, dict) else None)
            if verdict.get("valid") is False and on_fail == "block":
                verified = False
            pruefung = {"verified": verified, "reason": verdict.get("reason"), "kind": verdict.get("kind")}
        z["geprueft"] += 1
        rest = a.get("plan_rest")
        fortsetzen = verified is not False and _hat_rest(rest)
        # I7: "laeuft" haelt die Zustellung zurueck, bis die Fortsetzung durch ist.
        pruefung["fortsetzung"] = "laeuft" if fortsetzen else "keine"
        # Nur wer die Pruefung wirklich gesetzt hat, darf fortsetzen (kein Doppellauf bei Ueberlappung).
        if not self.tabelle.pruefung_setzen(a["id"], pruefung):
            return
        if verified is True:
            z["bestaetigt"] += 1
        elif verified is False:
            z["abgelehnt_pruefung"] += 1
        self._protokollieren(a, cap, verified, pruefung.get("reason"))
        if not fortsetzen:
            return
        meldung: Optional[str] = None
        try:
            from core.plan_schema import Plan
            state = dict(rest.get("state") or {})
            if rest.get("output_var"):
                # M2: gleiche Form wie der synchrone OpenFang-Pfad.
                state[rest["output_var"]] = {"response": ergebnis}
            res = self.plan_executor.execute(Plan.from_dict(rest["plan"]), start_state=state,
                                             antwortkanal=rest.get("antwortkanal"))
            if isinstance(res, dict) and res.get("busy"):
                # Keine stille Wiederholung (Ruling I7): der User fragt neu.
                meldung = BUSY_MELDUNG
            elif isinstance(res, dict) and res.get("ok") is False and not res.get("pending"):
                raise RuntimeError(f"Fortsetzung nicht ok: {str(res.get('error') or res)[:200]}")
        except Exception as e:  # noqa: BLE001 - Fehlschlag sichtbar machen, nicht verschlucken
            meldung = f"{type(e).__name__}: {e}"[:300]
        if meldung is None:
            abschluss = {**pruefung, "fortsetzung": "fertig"}
            z["fortgesetzt"] += 1
        else:
            logger.warning("Fortsetzung von Auftrag %s fehlgeschlagen: %s", a.get("id"), meldung)
            abschluss = {**pruefung, "fortsetzung": "fehler", "fortsetzung_fehler": meldung}
            z["fehler"] += 1
        try:
            self.tabelle.pruefung_ergaenzen(a["id"], abschluss)
        except Exception:  # noqa: BLE001
            logger.exception("pruefung_ergaenzen fuer Auftrag %s fehlgeschlagen", a.get("id"))

    def _protokollieren(self, a: dict, cap: str, verified: Optional[bool], reason: Any) -> None:
        if self.exec_log is None:
            return
        try:
            self.exec_log.record_step(
                plan_id=a.get("plan_id") or "", hop_k=None, intent=a.get("auftrag") or "",
                stage="verify", capability=cap, source="nachfasser", claimed_ok=True,
                verified=verified, reason=str(reason or ""))
        except Exception:  # noqa: BLE001 - Protokoll-Fehler nur loggen
            logger.warning("Ausfuehrungsprotokoll fehlgeschlagen", exc_info=True)


def takt_schleife(n: Nachfasser, *, takt_s: float, schlafen: Callable[[float], Any] = time.sleep,
                  runden: Optional[int] = None) -> None:
    i = 0
    while runden is None or i < runden:
        try:
            n.runde()
        except Exception:  # noqa: BLE001
            logger.exception("Nachfasser-Runde fehlgeschlagen")
        i += 1
        schlafen(takt_s)
