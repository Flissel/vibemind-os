"""Auslieferung des Entwurfsdienstes: zeigt fertige Prototypen im Browser des Betreibers, nur lesend.

Die Seiten hat ein Modell gebaut, sie gelten als fremd. Drei Dinge halten sie im Zaum: die
Inhaltsrichtlinie auf jeder Antwort, die Pfadpruefung vor jeder Datei und der Rahmen um jede Seite.
Einen Schluessel gibt es nicht; Anfragen mit Origin sind erlaubt, weil eine Seite in der Sandbox
"Origin: null" schickt.

Der Rahmen: Keine Richtlinie hindert eine Seite daran, sich selbst zu einer anderen Adresse zu
schicken, etwa zu einem anderen Dienst auf diesem Rechner. Das kann nur eine Seite darum herum, mit
`frame-src 'self'`. Darum gibt es HTML und SVG, das als Seite geoeffnet ebenso Skripte ausfuehrt, nur
fuer einen Rahmen oder als Bild; sonst kommt unsere eigene Rahmenseite. Wofuer der Browser eine Datei
holt, sagt `Sec-Fetch-Dest`: Den Kopf setzt er selbst, eine Seite kann ihn nicht faelschen.

Was bleibt, gemessen in Chrome und Edge, laesst sich mit keiner Richtlinie sperren:
- WebRTC: Mit einer Gegenstelle, die mitspielt, kann der Prototyp Daten senden und empfangen. Gewoehnliche
  HTTP-Dienste erreicht er so nicht.
- `<link rel="prerender">`: Der Browser schickt von selbst ein GET an die fremde Adresse. Die Antwort
  bekommt der Prototyp nicht zu sehen.
- Ein bewusster Klick des Betreibers mit Strg oder der mittleren Maustaste oeffnet einen fremden Link in
  einem neuen Tab. Auch davon sieht der Prototyp keine Antwort.
"""
from __future__ import annotations

import html
import re
from urllib.parse import quote, unquote

from spaces.entwurf import pfade
from spaces.entwurf.ablage import Ablage, Auftrag
from spaces.entwurf.netz import HOST, Anfrage, Server

# Ohne `sandbox` koennte ein Prototyp Cookies anderer Dienste lesen: Sie gelten je Rechnername, nicht je Port.
RICHTLINIE = (
    "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'none'; form-action 'none'; "
    "frame-ancestors 'self'; base-uri 'none'; sandbox allow-scripts allow-forms allow-modals"
)

# Ohne `sandbox`: Sonst haette der Rahmen keine Herkunft, und `frame-ancestors 'self'` des Inhalts passte nie.
RICHTLINIE_RAHMEN = (
    "default-src 'none'; style-src 'unsafe-inline'; frame-src 'self'; form-action 'none'; "
    "frame-ancestors 'none'; base-uri 'none'"
)

_NUMMER = re.compile(r"[1-9][0-9]{0,3}")
_STARTSEITE = "index.html"

# Schriften und Module holt der Browser mit CORS, und in der Sandbox ist die eigene Herkunft "null".
_MIT_CORS = frozenset({".js", ".woff2"})

# Als eigene Seite geoeffnet fuehren diese Skripte aus. Direkt gibt es sie nur fuer die Ziele darunter.
_MIT_RAHMEN = frozenset({".html", ".svg"})
_DIREKT = ("iframe", "image")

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
                self._datei(auftrag, nummer, f"/{auftrag.kennung}/fassung/{nummer}/", pfad)
            else:
                self._umleiten(f"/{auftrag.kennung}/fassung/{nummer}/")
        elif auftrag.fassung:
            self._datei(auftrag, auftrag.fassung, f"/{auftrag.kennung}/", rest)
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

    def _abfrage_innen(self) -> str:
        """Die Abfrage fuer den Rahmen: Die Seite liest sie dort, etwa `beet.html?nr=3`.

        "innen" liest niemand. Ohne den Zusatz haette der Rahmen dieselbe Adresse wie die Seite darum
        herum, und das lehnen Browser ab.
        """
        roh = self.path.partition("?")[2].encode("latin-1")  # so hat http.server die Zeile gelesen
        # "%" bleibt, sonst waere schon Kodiertes doppelt kodiert.
        return "?" + "&".join(filter(None, (quote(roh, safe="%&=+?/:;,@!$()*"), "innen")))

    def _umleiten(self, ziel: str) -> None:
        # `ziel` ist aus geprueften Teilen neu gebaut und beginnt mit "/<Kennung>/", bleibt also auf diesem Host.
        self.antworten(302, b"", "text/plain; charset=utf-8", {"Location": ziel})

    def _datei(self, auftrag: Auftrag, nummer: int, vorn: str, pfad: str) -> None:
        """Beantwortet `pfad` aus einer Fassung. `vorn` ist der gepruefte Weg bis dorthin, mit Schraegstrich am Ende."""
        # Immer zuerst: Nur `teile` haelt Nebenstroeme ab.
        teile = pfade.teile(pfad.removesuffix("/")) if pfad else ()
        if teile is None:
            raise _NichtGefunden
        weg = vorn + "/".join(quote(teil, safe="") for teil in teile)
        ordner = self.ablage.fassung_ordner(auftrag.kennung, nummer)
        als_ordner = not pfad or pfad.endswith("/")
        datei = None
        if not als_ordner and pfade.endung(teile) in pfade.INHALTSTYPEN:
            datei = pfade.datei_im_ordner(ordner, teile)
        if datei is None:
            datei = pfade.datei_im_ordner(ordner, (*teile, _STARTSEITE))
            if datei is None:
                raise _NichtGefunden
            if not als_ordner:  # sonst zeigten relative Verweise der Seite eine Ebene zu hoch
                self._umleiten(weg + "/")
                return
            if teile:
                weg += "/"
        try:
            inhalt = datei.read_bytes()
        except OSError:  # seit der Pruefung verschwunden
            raise _NichtGefunden from None
        endung = pfade.endung(datei.parts)
        if endung in _MIT_RAHMEN and self.kopf("Sec-Fetch-Dest") not in _DIREKT:
            self.koepfe = {**self.koepfe, "Content-Security-Policy": RICHTLINIE_RAHMEN}
            self.antworten(200, _rahmenseite(auftrag, weg + self._abfrage_innen()), pfade.INHALTSTYPEN[".html"])
            return
        self.antworten(200, inhalt, pfade.INHALTSTYPEN[endung],
                       {"Access-Control-Allow-Origin": "null"} if endung in _MIT_CORS else None)


def _rahmenseite(auftrag: Auftrag, adresse: str) -> bytes:
    return f"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(auftrag.titel)}</title>
<style>
html, body, iframe {{ display: block; width: 100%; height: 100%; margin: 0; border: 0; }}
</style>
</head>
<body>
<iframe title="Prototyp" sandbox="allow-scripts allow-forms allow-modals" src="{html.escape(adresse)}"></iframe>
</body>
</html>
""".encode()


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
