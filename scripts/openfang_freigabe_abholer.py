"""OpenFang-Freigabe-Abholer: traegt wartende OpenFang-Freigaben in Sales ein und reicht
unterschriebene Entscheidungen zurueck (Plan 2026-12-04-openfang-freigabe-nur-mensch, 4.4).

Ein Takt (5 s):
1. Auftraege der Herkunft `openfang` aus Sales holen und den Rumpf jeder Entscheidung
   unveraendert an `POST /api/approvals/decide` reichen. Das Ergebnis geht an Sales zurueck.
   Der Abholer baut nie selbst eine Entscheidung und kann nicht zustimmen: OpenFang prueft
   die Unterschrift, deren privater Schluessel nur in Sales liegt.
2. Wartende Werkzeug-Freigaben (`GET /api/approvals`) und Plan-Freigaben
   (`GET /api/runtime/approvals`) als Agenten-Schritte in Sales eintragen. Neue Karten
   meldet er einmal per Telegram mit Link (Entscheidung F4). Eintraege, die OpenFang nicht
   mehr fuehrt, schliesst er. Liest er OpenFang nicht, schliesst er nichts.
3. Alle 60 s die Pruefsumme der OpenFang-Konfiguration vergleichen und eine Aenderung
   melden (Entscheidung F7, erst Ueberwachung).

Erkennbare Geheimnisse im Text werden vor dem Eintrag ausgeblendet; die Bindung
(`summary_sha256`) bleibt am Original, so wie OpenFang sie prueft.

Log: Anzahlen, Kennungen und feste Gruende; nie Text, Schluessel oder Rumpf.

Umgebung (nur Namen): OPENFANG_URL (Vorgabe http://127.0.0.1:4200), OPENFANG_API_KEY,
SALES_FREIGABE_URL, SALES_FREIGABE_SCHLUESSEL, FREIGABE_LINK_BASIS (Vorgabe = SALES_FREIGABE_URL),
TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (beide optional), OPENFANG_CONFIG_DATEI (optional),
ABHOLER_STAND_DATEI, ABHOLER_HERZSCHLAG_DATEI.

CLI: ``python scripts/openfang_freigabe_abholer.py`` (Dienst), ``--einmal`` (ein Takt),
``--gesund`` (Exit 0, wenn der Herzschlag juenger als 30 s ist).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger("openfang-freigabe-abholer")

TAKT_S = 5.0
KONFIG_TAKT_S = 60.0
HERZSCHLAG_MAX_S = 30.0
HERKUNFT = "openfang"
ART = "agent_schritt"
TEXT_MAX = 500
DETAILS_MAX_BYTES = 1900  # Sales nimmt hoechstens 2048 Byte
AUSGEBLENDET = "[ausgeblendet]"

# Werte nach key/token/secret/password (auch in JSON), Bearer-Marken und lange Zeichenketten,
# die wie Schluessel aussehen. Die Bindung bleibt am Original.
_GEHEIM_MUSTER = (
    re.compile(r'(?i)((?:api[_-]?)?key|token|secret|passwor[dt]|pass)("?\s*[:=]\s*"?)([^\s",}\']{6,})'),
    re.compile(r"(?i)(bearer\s+)([A-Za-z0-9._~+/=-]{8,})"),
    re.compile(r"(?<![A-Za-z0-9])([A-Za-z0-9_\-]{32,})(?![A-Za-z0-9])"),
)

# (methode, url, kopf, rumpf) -> (status, antwort-bytes)
Http = Callable[[str, str, dict, bytes | None], tuple[int, bytes]]


_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def ausblenden(text: str) -> str:
    text = _GEHEIM_MUSTER[0].sub(lambda m: f"{m.group(1)}{m.group(2)}{AUSGEBLENDET}", text)
    text = _GEHEIM_MUSTER[1].sub(lambda m: f"{m.group(1)}{AUSGEBLENDET}", text)
    return _GEHEIM_MUSTER[2].sub(lambda m: m.group(1) if _UUID.match(m.group(1)) else AUSGEBLENDET, text)


def summary_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _http(methode: str, url: str, kopf: dict, rumpf: bytes | None) -> tuple[int, bytes]:
    anfrage = urllib.request.Request(url, data=rumpf, method=methode, headers=kopf)
    try:
        with urllib.request.urlopen(anfrage, timeout=10) as antwort:  # noqa: S310 - feste Ziele
            return antwort.status, antwort.read()
    except urllib.error.HTTPError as fehler:
        return fehler.code, fehler.read() or b""


class Unerreichbar(Exception):
    """Ein Dienst antwortet nicht oder nicht wie erwartet. Text: fester Grund."""


@dataclass
class Einstellungen:
    openfang_url: str
    openfang_schluessel: str
    sales_url: str
    sales_schluessel: str
    link_basis: str
    telegram_token: str = ""
    telegram_chat: str = ""
    konfig_datei: str = ""
    stand_datei: str = ""
    herzschlag_datei: str = ""

    @classmethod
    def aus_umgebung(cls) -> "Einstellungen":
        sales = os.environ.get("SALES_FREIGABE_URL", "").rstrip("/")
        tmp = Path(tempfile.gettempdir())
        return cls(
            openfang_url=os.environ.get("OPENFANG_URL", "http://127.0.0.1:4200").rstrip("/"),
            openfang_schluessel=os.environ.get("OPENFANG_API_KEY", "").strip(),
            sales_url=sales,
            sales_schluessel=os.environ.get("SALES_FREIGABE_SCHLUESSEL", "").strip(),
            link_basis=os.environ.get("FREIGABE_LINK_BASIS", sales).rstrip("/"),
            telegram_token=os.environ.get("TELEGRAM_BOT_TOKEN", "").strip(),
            telegram_chat=os.environ.get("TELEGRAM_CHAT_ID", "").strip(),
            konfig_datei=os.environ.get("OPENFANG_CONFIG_DATEI", "").strip(),
            stand_datei=os.environ.get("ABHOLER_STAND_DATEI", str(tmp / "openfang-freigabe-abholer.stand")),
            herzschlag_datei=os.environ.get("ABHOLER_HERZSCHLAG_DATEI",
                                            str(tmp / "openfang-freigabe-abholer.herzschlag")),
        )

    def fehlend(self) -> list[str]:
        return [n for n, w in (("OPENFANG_API_KEY", self.openfang_schluessel),
                               ("SALES_FREIGABE_URL", self.sales_url),
                               ("SALES_FREIGABE_SCHLUESSEL", self.sales_schluessel)) if not w]


@dataclass
class Abholer:
    e: Einstellungen
    http: Http = _http
    letzte_konfig_pruefung: float = field(default=0.0)

    # --- Dienste -------------------------------------------------------------

    def _json(self, methode: str, url: str, schluessel: str, rumpf: dict | None = None,
               erlaubt: tuple[int, ...] = (200, 201)) -> tuple[int, dict]:
        kopf = {"Authorization": f"Bearer {schluessel}", "Accept": "application/json"}
        daten = None
        if rumpf is not None:
            kopf["Content-Type"] = "application/json"
            daten = json.dumps(rumpf, ensure_ascii=False).encode("utf-8")
        try:
            status, roh = self.http(methode, url, kopf, daten)
        except OSError as fehler:
            raise Unerreichbar(type(fehler).__name__) from None
        try:
            inhalt = json.loads(roh.decode("utf-8")) if roh else {}
        except (UnicodeDecodeError, ValueError):
            inhalt = {}
        if status not in erlaubt:
            raise Unerreichbar(f"status_{status}")
        return status, inhalt if isinstance(inhalt, dict) else {}

    def _openfang(self, methode: str, pfad: str, rumpf: dict | None = None,
                  erlaubt: tuple[int, ...] = (200,)) -> tuple[int, dict]:
        return self._json(methode, self.e.openfang_url + pfad, self.e.openfang_schluessel, rumpf, erlaubt)

    def _sales(self, methode: str, pfad: str, rumpf: dict | None = None) -> dict:
        return self._json(methode, self.e.sales_url + "/api/freigaben/" + pfad, self.e.sales_schluessel, rumpf)[1]

    # --- Schritte ------------------------------------------------------------

    plaene_gelesen: bool = field(default=False)

    def wartende(self) -> list[tuple[str, str, dict]]:
        """(quelle_ref, titel, details) je wartender Freigabe in OpenFang. Unerreichbar wirft.
        `plaene_gelesen` sagt, ob die Plan-Liste diesmal lesbar war."""
        _, liste = self._openfang("GET", "/api/approvals")
        aus = []
        for a in liste.get("approvals") or []:
            if not isinstance(a, dict) or a.get("status") != "pending":
                continue
            ref, agent, tool = str(a.get("id") or ""), str(a.get("agent_id") or ""), str(a.get("tool_name") or "")
            if not ref or not agent or not tool:
                continue
            original = str(a.get("action_summary") or "")
            name = str(a.get("agent_name") or agent)
            details = {"weg": "werkzeug", "ref": ref, "agent_id": agent, "agent_name": name[:80],
                       "tool_name": tool[:80], "summary_sha256": summary_sha256(original),
                       "zusammenfassung": ausblenden(original)[:TEXT_MAX],
                       "risiko": str(a.get("risk_level") or "")[:20],
                       "laeuft_ab": _ablauf(a.get("requested_at"), a.get("timeout_secs"))}
            aus.append((f"werkzeug:{ref}", f"{name[:60]} will {tool[:60]} ausführen", _kuerzen(details)))
        status, plaene = self._openfang("GET", "/api/runtime/approvals", erlaubt=(200, 403, 404, 503))
        self.plaene_gelesen = status == 200
        if status == 200:
            for p in plaene.get("approvals") or []:
                if not isinstance(p, dict) or not p.get("approval_ref"):
                    continue
                details = {"weg": "plan", "ref": str(p["approval_ref"]), "agent_id": str(p.get("agent_id") or ""),
                           "agent_name": str(p.get("agent_id") or "")[:80], "plan_id": str(p.get("plan_id") or ""),
                           "plan_revision": p.get("plan_revision"), "space_id": str(p.get("space_id") or ""),
                           "max_plan_cost_microusd": p.get("max_plan_cost_microusd"),
                           "laeuft_ab": str(p.get("expires_at") or "")}
                aus.append((f"plan:{p['approval_ref']}", f"Plan {details['plan_id'][:80]} will starten", details))
        return aus

    def auftraege_weiterreichen(self) -> int:
        n = 0
        for a in self._sales("GET", "auftraege").get("auftraege") or []:
            if not isinstance(a, dict) or a.get("art") != "openfang_entscheidung":
                continue
            nutzlast = a.get("nutzlast")
            ok, fehler = False, "nutzlast_unlesbar"
            if isinstance(nutzlast, dict):
                try:
                    status, antwort = self._openfang("POST", "/api/approvals/decide", nutzlast,
                                                     erlaubt=(200, 400, 403, 409, 422, 503))
                    ok = status == 200
                    fehler = None if ok else f"openfang {status} {str(antwort.get('error') or '')[:60]}".strip()
                except Unerreichbar as grund:
                    fehler = f"openfang nicht erreichbar ({grund})"
            self._sales("POST", f"auftraege/{a.get('id')}", {"ok": ok, "fehler": fehler})
            log.info("auftrag %s weitergereicht ok=%s", str(a.get("id"))[:8], ok)
            n += 1
        return n

    def abgleichen(self) -> tuple[int, int]:
        """(neu, geschlossen). Liest OpenFang nicht, bleibt Sales unveraendert (Unerreichbar)."""
        wartend = self.wartende()
        neu = 0
        for ref, titel, details in wartend:
            antwort = self._sales("POST", "eintrag", {"art": ART, "quelle_ref": ref, "titel": titel,
                                                     "details": details})
            if antwort.get("neu"):
                neu += 1
                self.hinweis(f"Freigabe nötig: {titel}\n"
                             f"{self.e.link_basis}/freigaben?tab=technik&art=agenten#{antwort.get('kennung')}")
        offen_refs = {ref for ref, _, _ in wartend}
        geschlossen = 0
        for e in self._sales("GET", "offen").get("eintraege") or []:
            if not isinstance(e, dict) or e.get("quelle_ref") in offen_refs:
                continue
            if str(e.get("quelle_ref")).startswith("plan:") and not self.plaene_gelesen:
                continue  # Plan-Liste diesmal nicht lesbar: nichts schliessen
            self._sales("POST", "schliessen", {"quelle_ref": e["quelle_ref"], "status": "erledigt"})
            geschlossen += 1
        return neu, geschlossen

    # --- Hinweise, Konfiguration, Herzschlag ------------------------------------

    def hinweis(self, text: str) -> None:
        if not (self.e.telegram_token and self.e.telegram_chat):
            return
        url = f"https://api.telegram.org/bot{self.e.telegram_token}/sendMessage"
        rumpf = json.dumps({"chat_id": self.e.telegram_chat, "text": text,
                            "disable_web_page_preview": True}).encode("utf-8")
        try:
            status, _ = self.http("POST", url, {"Content-Type": "application/json"}, rumpf)
        except OSError as fehler:
            log.warning("telegram nicht erreichbar (%s)", type(fehler).__name__)
            return
        if status != 200:
            log.warning("telegram antwortet %s", status)

    def _stand(self) -> dict:
        try:
            w = json.loads(Path(self.e.stand_datei).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return w if isinstance(w, dict) else {}

    def konfig_pruefen(self, jetzt: float) -> bool:
        """Meldet eine geaenderte OpenFang-Konfiguration (nur Pruefsumme, nie Inhalt)."""
        if not self.e.konfig_datei or jetzt - self.letzte_konfig_pruefung < KONFIG_TAKT_S:
            return False
        self.letzte_konfig_pruefung = jetzt
        try:
            summe = hashlib.sha256(Path(self.e.konfig_datei).read_bytes()).hexdigest()
        except OSError:
            return False
        stand = self._stand()
        alt = stand.get("konfig_sha256")
        if alt == summe:
            return False
        stand["konfig_sha256"] = summe
        Path(self.e.stand_datei).write_text(json.dumps(stand), encoding="utf-8")
        if alt is None:
            return False  # erste Messung
        self.hinweis(f"OpenFang-Konfiguration geändert (Prüfsumme {alt[:12]} → {summe[:12]}). "
                     f"Bitte prüfen, ob [human_approval] und [approval] noch stimmen.")
        return True

    def herzschlag(self, jetzt: float) -> None:
        Path(self.e.herzschlag_datei).write_text(str(jetzt), encoding="utf-8")

    def takt(self, jetzt: float | None = None) -> dict:
        jetzt = time.time() if jetzt is None else jetzt
        ergebnis = {"auftraege": 0, "neu": 0, "geschlossen": 0, "fehler": None}
        try:
            ergebnis["auftraege"] = self.auftraege_weiterreichen()
            ergebnis["neu"], ergebnis["geschlossen"] = self.abgleichen()
        except Unerreichbar as grund:
            ergebnis["fehler"] = str(grund)
            log.warning("takt ohne abgleich: %s", grund)
        self.konfig_pruefen(jetzt)
        if ergebnis["fehler"] is None:
            self.herzschlag(jetzt)
        return ergebnis


def _ablauf(angefragt, frist) -> str:
    try:
        t = datetime.fromisoformat(str(angefragt).replace("Z", "+00:00"))
        sek = int(frist)
    except (TypeError, ValueError):
        return ""
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return (t + timedelta(seconds=sek)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _kuerzen(details: dict) -> dict:
    while len(json.dumps(details, ensure_ascii=False).encode("utf-8")) > DETAILS_MAX_BYTES \
            and details.get("zusammenfassung"):
        details["zusammenfassung"] = details["zusammenfassung"][:-50]
    return details


def gesund(e: Einstellungen, jetzt: float | None = None) -> bool:
    try:
        zuletzt = float(Path(e.herzschlag_datei).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return ((time.time() if jetzt is None else jetzt) - zuletzt) <= HERZSCHLAG_MAX_S


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    e = Einstellungen.aus_umgebung()
    if "--gesund" in argv:
        return 0 if gesund(e) else 1
    fehlt = e.fehlend()
    if fehlt:
        log.error("nicht eingerichtet, es fehlt: %s", ", ".join(fehlt))
        return 2
    abholer = Abholer(e)
    while True:
        ergebnis = abholer.takt()
        if ergebnis["auftraege"] or ergebnis["neu"] or ergebnis["geschlossen"]:
            log.info("takt auftraege=%s neu=%s geschlossen=%s", ergebnis["auftraege"], ergebnis["neu"],
                     ergebnis["geschlossen"])
        if "--einmal" in argv:
            return 0 if ergebnis["fehler"] is None else 1
        time.sleep(TAKT_S)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
