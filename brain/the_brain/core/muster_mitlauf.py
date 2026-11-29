"""Mitlauf der Muster (Gehirn-Plan, Schritt 4a): ALLE festen Wege, die auf einen Satz passen.

Im Satz-Weg (web/routers/introspection._multihop_execute) gewinnt der erste Treffer; die Kette
bricht dort ab. Hier werden die festen Stufen nur BEFRAGT, in derselben Reihenfolge:

    sales          feste Lesesaetze des Sales-Bereichs (core/sales_saetze)
    coding         Bauauftrag an den Project Space (core/coding_auftrag)
    lesen          feste Lesefrage eines Bereichs (core/verstehen.feste_lesefrage)
    ideen          fester Ideen-Satz im Ideen-Reiter (core/ideen_abkuerzung)
    bereichsfrage  Lesefrage nach einem Bereich ohne Weg (core/verstehen.bereichsfrage)
    router         Muster des Faehigkeits-Routers, alle Treffer (core/capability_router)
    ideen-aussen   fester Ideen-Satz aus einem anderen Reiter

Nur nachsehen: nichts wird ausgefuehrt, nichts gemerkt, keine Rueckfrage verfaellt, kein Zaehler
laeuft, kein Modell rechnet. Der Kontext der App wird nicht veraendert.

Das Ergebnis geht als Kandidaten (Quelle "muster") ins Ereignis des Satzes
(core/satz_ergaenzen.py). Am Ausgang des Satzes aendert es nichts.

Grenzen: Die Etage "gespraech" davor (Hoeflichkeit, Bestaetigungen, offene Rueckfragen) ist
nicht dabei. Und die Kette kennt Sonderfaelle zwischen den Stufen (gewaehlte Bubble, Riegel,
Vorpruefungen), die hier nicht nachgebaut sind: Der Mitlauf sagt, welche Muster PASSEN, nicht,
was die Kette nach dem ersten Treffer getan haette. Wirft nie.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

ROUTER_MAX = 4
TREFFER_MAX = 8


def treffer(satz: Any, kontext: Any = None, router: Any = None) -> List[Dict[str, Optional[str]]]:
    """Alle passenden Muster in der Reihenfolge der Kette: ``{"stufe", "bereich", "faehigkeit"}``.
    Der erste Eintrag ist der, den die Kette heute nimmt (von den Sonderfaellen abgesehen)."""
    out: List[Dict[str, Optional[str]]] = []
    if not isinstance(satz, str) or not satz.strip():
        return out

    def dazu(stufe: str, bereich: Any, faehigkeit: Any) -> None:
        eintrag = {"stufe": stufe, "bereich": bereich if isinstance(bereich, str) and bereich else None,
                   "faehigkeit": faehigkeit if isinstance(faehigkeit, str) and faehigkeit else None}
        if eintrag not in out and len(out) < TREFFER_MAX:
            out.append(eintrag)

    def versuch(funktion) -> None:
        try:
            funktion()
        except Exception:  # noqa: BLE001 - eine Stufe darf den Mitlauf nicht kosten
            pass

    kontext = kontext if isinstance(kontext, dict) else None
    try:
        from core import verstehen

        space = verstehen.space_aus_kontext(kontext)
        regel = verstehen.regel_an()
    except Exception:  # noqa: BLE001
        return out

    def sales() -> None:
        from core.sales_saetze import loese

        if space == "sales":
            t = loese(satz, kontext)
            if t:
                dazu("sales", "sales", "rueckfrage" if "rueckfrage" in t else t.get("capability"))

    def coding() -> None:
        from core import coding_auftrag as ca

        if ca.ist_bauauftrag(satz, space):
            dazu("coding", ca.SPACE, "bauauftrag")

    def lesen() -> None:
        t = verstehen.feste_lesefrage(satz, space)
        if t and t.get("capability"):
            dazu("lesen", verstehen.faehigkeit_space(t["capability"]) or space, t["capability"])
        elif t and t.get("antwort"):
            dazu("lesen", space, "noch-nicht")

    def ideen() -> None:
        from core.ideen_abkuerzung import wuerde_greifen

        if regel and verstehen.bubble_aus_dem_satz(satz):
            return                                   # die Bubble kommt aus dem Satz: Stufe ideen-aussen
        t = wuerde_greifen(satz, kontext)
        if t:
            dazu("ideen", "ideas", "rueckfrage" if t.get("rueckfrage") else t.get("capability"))

    def bereichsfrage() -> None:
        t = verstehen.bereichsfrage(satz) if regel else None
        if t:
            dazu("bereichsfrage", t.get("space") or space, "bereichsfrage")

    def vom_router() -> None:
        if router is None or not hasattr(router, "regex_treffer"):
            return
        for faehigkeit in router.regex_treffer(satz, limit=ROUTER_MAX):
            dazu("router", verstehen.faehigkeit_space(faehigkeit), faehigkeit)

    def ideen_aussen() -> None:
        if not regel:
            return
        if verstehen.bubble_aus_dem_satz(satz) or (space != "ideas" and verstehen.ideen_satz_von_aussen(satz)):
            dazu("ideen-aussen", "ideas", "ideen-von-aussen")

    for stufe in (sales, coding, lesen, ideen, bereichsfrage, vom_router, ideen_aussen):
        versuch(stufe)
    return out
