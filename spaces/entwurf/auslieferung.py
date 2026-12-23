"""Auslieferung des Entwurfsdienstes: zeigt fertige Prototypen im Browser des Betreibers, nur lesend.

Die Seiten hat ein Modell gebaut, sie gelten als fremd. Zwei Dinge halten sie im Zaum: die
Inhaltsrichtlinie auf jeder Antwort und die Pfadpruefung vor jeder Datei. Einen Schluessel gibt es
nicht; Anfragen mit Origin sind erlaubt, weil eine Seite in der Sandbox "Origin: null" schickt.
"""
from __future__ import annotations

import html
import re
from urllib.parse import unquote

from spaces.entwurf import pfade
from spaces.entwurf.ablage import Ablage, Auftrag
from spaces.entwurf.netz import HOST, Anfrage, Server

# Ohne `sandbox` koennte ein Prototyp Cookies anderer Dienste lesen: Sie gelten je Rechnername, nicht je Port.
RICHTLINIE = (
    "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'none'; form-action 'none'; "
    "frame-ancestors 'none'; base-uri 'none'; sandbox allow-scripts allow-forms allow-modals"
)

_NUMMER = re.compile(r"[1-9][0-9]{0,3}")
_STARTSEITE = "index.html"

# Schriften und Module holt der Browser mit CORS, und in der Sandbox ist die eigene Herkunft "null".
_MIT_CORS = frozenset({".js", ".woff2"})

_NEU_LADEN = '<meta http-equiv="refresh" content="5">'


class _NichtGefunden(Exception):
    pass


def bauen(ablage: Ablage, port: int) -> Server:
    """Gebundener, noch nicht gestarteter Server. OSError, wenn der Port belegt ist."""
    return Server((HOST, port), type("Griff", (_Griff,), {"ablage": ablage}))


class _Griff(Anfrage):
    ablage: Ablage
    koepfe = {
        "Content-Security-Policy": RICHTLINIE,
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-store",
    }

    def bearbeiten(self) -> None:
        if not self.host_ok():
            self.fehler(403, "Der Host ist nicht erlaubt")
        elif self.command not in ("GET", "HEAD"):
            self.fehler(405, "Diese Methode gibt es hier nicht", {"Allow": "GET, HEAD"})
        else:
            try:
                self._ausliefern()
            except _NichtGefunden:  # ein Satz fuer alles, damit niemand Kennungen erraten kann
                self.fehler(404, "Diese Seite gibt es nicht")

    def _ausliefern(self) -> None:
        auftrag, rest = self._auftrag_und_rest()
        if rest is None:
            self._umleiten(f"/{auftrag.kennung}/")
        elif rest == "fassung" or rest.startswith("fassung/"):
            angabe, schraegstrich, pfad = rest.removeprefix("fassung").removeprefix("/").partition("/")
            if not _NUMMER.fullmatch(angabe) or (nummer := int(angabe)) > auftrag.fassung:
                raise _NichtGefunden
            if schraegstrich:
                self._datei(auftrag, nummer, pfad)
            else:
                self._umleiten(f"/{auftrag.kennung}/fassung/{nummer}/")
        elif auftrag.fassung:
            self._datei(auftrag, auftrag.fassung, rest)
        elif not rest:
            self.antworten(200, _standseite(auftrag), pfade.INHALTSTYPEN[".html"])
        else:
            raise _NichtGefunden

    def _auftrag_und_rest(self) -> tuple[Auftrag, str | None]:
        """Der Auftrag und der dekodierte Weg dahinter; None, wenn nach der Kennung kein Schraegstrich steht."""
        try:
            weg = unquote(self.path.partition("?")[0], errors="strict")  # das einzige Dekodieren
        except UnicodeDecodeError:
            raise _NichtGefunden from None
        if not weg.startswith("/"):
            raise _NichtGefunden
        kennung, schraegstrich, rest = weg[1:].partition("/")
        try:
            return self.ablage.hole(kennung), rest if schraegstrich else None
        except KeyError:
            raise _NichtGefunden from None

    def _umleiten(self, ziel: str) -> None:
        # `ziel` besteht nur aus geprueften Werten und beginnt mit "/<Kennung>", fuehrt also nie zu einem anderen Host.
        self.antworten(302, b"", "text/plain; charset=utf-8", {"Location": ziel})

    def _datei(self, auftrag: Auftrag, nummer: int, pfad: str) -> None:
        teile: tuple[str, ...] | None = ()
        if pfad:
            teile = pfade.teile(pfad.removesuffix("/"))  # immer zuerst: Nur `teile` haelt Nebenstroeme ab
            if teile is None:
                raise _NichtGefunden
        ordner = self.ablage.fassung_ordner(auftrag.kennung, nummer)
        datei = None
        if not pfad.endswith("/") and pfade.endung(teile) in pfade.INHALTSTYPEN:
            datei = pfade.datei_im_ordner(ordner, teile)
        if datei is None:  # vielleicht ein Ordner
            teile = (*teile, _STARTSEITE)
            datei = pfade.datei_im_ordner(ordner, teile)
        if datei is None:
            raise _NichtGefunden
        try:
            inhalt = datei.read_bytes()
        except OSError:  # seit der Pruefung verschwunden
            raise _NichtGefunden from None
        endung = pfade.endung(teile)
        self.antworten(200, inhalt, pfade.INHALTSTYPEN[endung],
                       {"Access-Control-Allow-Origin": "null"} if endung in _MIT_CORS else None)


def _standseite(auftrag: Auftrag) -> bytes:
    """Was unter dem Link steht, solange es keine Fassung gibt."""
    match auftrag.stand:
        case "wartet" | "baut":
            satz, kopf = "Der Prototyp wird gebaut", _NEU_LADEN
        case "fehler":
            satz, kopf = auftrag.fehler, ""
        case "abgebrochen":
            satz, kopf = "Der Auftrag wurde abgebrochen", ""
        case _:  # fertig ohne Fassung kommt nicht vor
            raise _NichtGefunden
    titel = html.escape(auftrag.titel)
    return f"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{kopf}
<title>{titel}</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ font: 1.1rem/1.5 system-ui, sans-serif; max-width: 40rem; margin: 20vh auto 0; padding: 0 1.5rem; }}
h1 {{ font-size: 1.5rem; overflow-wrap: anywhere; }}
</style>
</head>
<body>
<h1>{titel}</h1>
<p>{html.escape(satz)}</p>
</body>
</html>
""".encode()
