"""Anbindung an das Gedaechtnis (Hindsight): Notizen aufnehmen, loeschen, Fakten abrufen.

Hindsight zieht aus jeder Notiz kurze Fakten (dafuer ruft ES ein Sprachmodell auf, dieser Dienst
nicht) und merkt sich die Quelle. Kennung eines Dokuments ist der Pfad der Notiz relativ zu
``knowledge/``. Hindsight hat keine Anmeldung, deshalb wird nur eine Adresse auf dem eigenen Rechner
angenommen. Fehlermeldungen tragen nie Inhalte von Notizen.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Callable, Protocol

EIGENER_RECHNER = {"127.0.0.1", "localhost", "::1"}


class GedaechtnisGestoert(RuntimeError):
    """Hindsight ist nicht erreichbar oder hat die Anfrage nicht ausgefuehrt."""


@dataclass(frozen=True)
class Fakt:
    text: str
    dokument: str


class Gedaechtnis(Protocol):
    def gesund(self) -> bool: ...

    def abrufen(self, frage: str, max_tokens: int = 2048) -> list[Fakt]: ...

    def aufnehmen(self, dokument: str, text: str, titel: str, zeit: str | None = None) -> None: ...

    def loeschen(self, dokument: str) -> None: ...


class HindsightGedaechtnis:
    def __init__(self, url: str, bank: str = "vibemind", frist_abruf_s: float = 10.0,
                 frist_aufnahme_s: float = 600.0, oeffnen: Callable = urllib.request.urlopen) -> None:
        teile = urllib.parse.urlsplit(url or "")
        if teile.scheme != "http" or teile.hostname not in EIGENER_RECHNER:
            raise ValueError("HINDSIGHT_URL muss http://127.0.0.1:<port> sein (Hindsight hat keine Anmeldung)")
        self._basis = f"{url.rstrip('/')}/v1/default/banks/{urllib.parse.quote(bank, safe='')}"
        self._wurzel = url.rstrip("/")
        self.frist_abruf_s = frist_abruf_s
        self.frist_aufnahme_s = frist_aufnahme_s
        self._oeffnen = oeffnen

    def _anfrage(self, methode: str, url: str, koerper: dict | None, frist: float,
                 fehlt_ist_gut: bool = False) -> dict:
        daten = json.dumps(koerper).encode("utf-8") if koerper is not None else None
        anfrage = urllib.request.Request(url, data=daten, method=methode,
                                         headers={"Content-Type": "application/json"} if daten else {})
        try:
            with self._oeffnen(anfrage, timeout=frist) as antwort:
                roh = antwort.read()
        except urllib.error.HTTPError as exc:
            if fehlt_ist_gut and exc.code == 404:
                return {}
            raise GedaechtnisGestoert(f"Hindsight antwortet mit {exc.code} auf {methode}") from None
        except Exception as exc:  # noqa: BLE001 - Netz, Frist, alles andere: gestoert
            raise GedaechtnisGestoert(f"Hindsight nicht erreichbar ({type(exc).__name__})") from None
        try:
            ergebnis = json.loads(roh) if roh else {}
        except ValueError:
            raise GedaechtnisGestoert("Hindsight antwortet nicht mit JSON") from None
        return ergebnis if isinstance(ergebnis, dict) else {}

    def gesund(self) -> bool:
        try:
            self._anfrage("GET", f"{self._wurzel}/health", None, 5.0)
        except GedaechtnisGestoert:
            return False
        return True

    def abrufen(self, frage: str, max_tokens: int = 2048) -> list[Fakt]:
        ergebnis = self._anfrage("POST", f"{self._basis}/memories/recall",
                                 {"query": frage, "max_tokens": max_tokens}, self.frist_abruf_s)
        fakten = []
        for r in ergebnis.get("results") or []:
            if isinstance(r, dict) and r.get("text") and r.get("document_id"):
                fakten.append(Fakt(str(r["text"]), str(r["document_id"])))
        return fakten

    def aufnehmen(self, dokument: str, text: str, titel: str, zeit: str | None = None) -> None:
        eintrag = {"content": text, "context": titel, "document_id": dokument, "metadata": {"source": dokument}}
        if zeit:
            eintrag["timestamp"] = zeit
        ergebnis = self._anfrage("POST", f"{self._basis}/memories", {"items": [eintrag], "async": False},
                                 self.frist_aufnahme_s)
        if ergebnis.get("success") is not True:
            raise GedaechtnisGestoert("Hindsight hat die Notiz nicht aufgenommen")

    def loeschen(self, dokument: str) -> None:
        self._anfrage("DELETE", f"{self._basis}/documents/{urllib.parse.quote(dokument, safe='/')}", None,
                      60.0, fehlt_ist_gut=True)


class FakeGedaechtnis:
    """Gedaechtnis fuer Tests: merkt sich Dokumente und Aufrufe, liefert vorgegebene Fakten."""

    def __init__(self, gestoert: bool = False, scheitert_an: set[str] | None = None,
                 verzoegerung_s: float = 0.0) -> None:
        self.gestoert = gestoert
        self.scheitert_an = set(scheitert_an or ())
        self.verzoegerung_s = verzoegerung_s
        self.dokumente: dict[str, str] = {}
        self.fakten: list[Fakt] = []
        self.aufrufe: list[tuple] = []

    def gesund(self) -> bool:
        self.aufrufe.append(("gesund",))
        return not self.gestoert

    def abrufen(self, frage: str, max_tokens: int = 2048) -> list[Fakt]:
        self.aufrufe.append(("abrufen", frage))
        if self.verzoegerung_s:
            time.sleep(self.verzoegerung_s)
        if self.gestoert:
            raise GedaechtnisGestoert("gestoert")
        return list(self.fakten)

    def aufnehmen(self, dokument: str, text: str, titel: str, zeit: str | None = None) -> None:
        self.aufrufe.append(("aufnehmen", dokument))
        if self.gestoert or dokument in self.scheitert_an:
            raise GedaechtnisGestoert("gestoert")
        self.dokumente[dokument] = text

    def loeschen(self, dokument: str) -> None:
        self.aufrufe.append(("loeschen", dokument))
        if self.gestoert:
            raise GedaechtnisGestoert("gestoert")
        self.dokumente.pop(dokument, None)
