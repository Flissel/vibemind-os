"""Kleiner HTTP-Kunde fuer die Arbeiter-Wege der Chat-Bitten (`api/chat_bitten.py`, Praefix
/api/chat/arbeiter/bitten, X-Bild-Key). Muster: `workers/chat_worker.ChatApi`.

Der Schluessel steht nur im Kopf (nicht weitergereicht bei einer Umleitung), nie in Adresse oder Koerper. Eine
Ablehnung der API wird `ApiFehler(code, grund)` mit dem deutschen Grund aus `detail`.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from spaces.marketing.workers.bild_worker import ApiFehler, _grund, tls_kontext

__all__ = ["ApiFehler", "BittenApi"]


class BittenApi:
    PFAD = "/api/chat/arbeiter/bitten"

    def __init__(self, basis: str, schluessel: str):
        self.basis, self.schluessel = basis.rstrip("/"), schluessel
        self.tls = tls_kontext()

    def _post(self, pfad: str, daten: dict | None = None) -> dict:
        koerper = json.dumps(daten).encode("utf-8") if daten is not None else b""
        req = urllib.request.Request(self.basis + self.PFAD + pfad, data=koerper, method="POST",
                                     headers={"Content-Type": "application/json"})
        return self._senden(req)

    def _get(self, pfad: str) -> dict:
        return self._senden(urllib.request.Request(self.basis + self.PFAD + pfad, method="GET"))

    def _senden(self, req: urllib.request.Request) -> dict:
        req.add_unredirected_header("X-Bild-Key", self.schluessel)
        try:
            with urllib.request.urlopen(req, timeout=60, context=self.tls) as r:
                antwort = json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise ApiFehler(e.code, _grund(e)) from None
        return antwort if isinstance(antwort, dict) else {}

    @staticmethod
    def _bid(bid) -> str:
        return urllib.parse.quote(str(bid), safe="")

    def naechster(self) -> dict | None:
        bitte = self._post("/naechster").get("bitte")
        return bitte if isinstance(bitte, dict) else None

    def weiter(self, bid) -> bool:
        """Vergabe verlaengern; False, wenn die Bitte nicht mehr unser ist oder der Betreiber gestoppt hat."""
        w = self._post(f"/{self._bid(bid)}/weiter")
        return w.get("ok") is True and w.get("stopp") is not True

    def angelegt(self, bid, eintrag: dict) -> int:
        return int(self._post(f"/{self._bid(bid)}/angelegt", {"eintrag": eintrag}).get("n") or 0)

    def uebergeben(self, bid, bereich: str, bitte: str) -> str:
        """Kennung der Zielrunde; eine Ablehnung ist ApiFehler 422 mit dem Grund."""
        return str(self._post(f"/{self._bid(bid)}/uebergeben", {"bereich": bereich, "bitte": bitte})["kennung"])

    def schreibt(self, bid) -> None:
        """Meldet vor einem Schreiben die Bitte als schreibend; gestoppt oder abgelaufen ist ApiFehler 409."""
        self._post(f"/{self._bid(bid)}/schreibt")

    def merkzettel(self, bid, text: str) -> str:
        """Merkzettel-Vorschlag fuer die Firma der Bitte; id des Eintrags. Gestoppt oder abgelaufen ist ApiFehler 409,
        zu lang oder voll ApiFehler 422 mit dem Grund."""
        return str(self._post(f"/{self._bid(bid)}/merkzettel", {"text": text})["id"])

    def merkzettel_lesen(self, bid) -> list[str]:
        """Die geltenden Texte des Merkzettels der Firma der Bitte (ohne Vorschlaege)."""
        gilt = self._get(f"/{self._bid(bid)}/merkzettel").get("gilt")
        return [t for t in gilt if isinstance(t, str)] if isinstance(gilt, list) else []

    def fertig(self, bid, daten: dict) -> str:
        """daten: {"antwort", "hinweise", "fremdtext"}."""
        return str(self._post(f"/{self._bid(bid)}/fertig", daten).get("status") or "")

    def zurueck(self, bid, antwort: str) -> str:
        return str(self._post(f"/{self._bid(bid)}/zurueck", {"antwort": antwort}).get("status") or "")
