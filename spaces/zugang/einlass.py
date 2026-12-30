"""Einlass: so prueft ein Dienst von VibeMind, wer anfragt.

Ein Dienst reicht den Wert weiter, den eine Anfrage mitbringt (die Anmeldung eines Menschen oder
den Schluessel eines Programms), und fragt damit die Auskunft des Zugangsdienstes. Die Antwort
merkt sich der Einlass kurz. Ob eine Ablehnung wirkt, sagt die Stufe des Dienstes:

    aus      alles bleibt, wie der Dienst es bisher prueft; die Auskunft wird nicht gefragt
    melden   der bisherige Weg gilt weiter, zusaetzlich gilt eine gueltige Anmeldung;
             was `scharf` ablehnen wuerde, steht gebuendelt im Log
    scharf   nur was die Auskunft erlaubt, kommt hinein

Was der Einlass aus der Antwort der Auskunft (GET /v1/zugang) uebernimmt:

    organization.slug   muss die gefragte Organisation sein (ohne Kopf: die eingestellte)
    organization.ueber  nur bei einer anderen Marke als der eingestellten: muss VIBEMIND_ZUGANG_UEBER sein
    subject.kind        member | key
    subject.id          Kennung des Mitglieds oder des Schluessels
    subject.mail        nur bei member: die hinterlegte Adresse, unveraendert; fehlt sie oder passt sie nicht
                        (kein Text mit @, 3 bis 320 Zeichen), gilt "" und die Antwort bleibt gueltig
    access.spaces       die Bereiche, die der Zugang hat
    access.blocked      null, oder die Sperre

Nur Standardbibliothek und das Nachbarmodul `vertrauen.py` (auch nur Standardbibliothek), damit jeder
Dienst das Modul laden kann; wer den Einlass einzeln einpackt, nimmt beide Dateien. Kein Wert, keine
Adresse und kein Weg einer Anfrage steht in einer Meldung.

Einstellungen (Umgebung des Dienstes):
    VIBEMIND_ZUGANG_URL             Adresse des Zugangsdienstes (https, oder http nur zum eigenen Rechner)
    VIBEMIND_ZUGANG_ORGANISATION    Kurzname der Organisation, fuer die der Dienst laeuft
    VIBEMIND_ZUGANG_STUFE_<DIENST>  aus | melden | scharf; fehlt sie, gilt aus; Unbekanntes gilt als scharf
    VIBEMIND_ZUGANG_UEBER           Kurzname der uebergeordneten Organisation; leer: nur die eingestellte gilt

Marken: Eine Anfrage kann mit dem Kopf `X-VibeMind-Organisation` (KOPF_ORGANISATION) eine Marke waehlen. Der
Dienst reicht `organisation_aus(<Kopf>)` als `organisation` an `entscheiden` oder `fragen` weiter. Ohne Kopf gilt
die eingestellte Organisation wie bisher. Eine andere Marke gilt nur, wenn die Auskunft sie mit derselben
uebergeordneten Organisation nennt, die der Dienst eingestellt hat; sonst ist die Antwort `fremd`. Das Gedaechtnis
gilt je Organisation und Wert, auch im Ausfall.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from typing import Callable, Mapping

from spaces.zugang import vertrauen

STUFEN = ("aus", "melden", "scharf")
MERKEN_S = 60                       # so lange gilt eine Antwort der Auskunft ohne neue Frage
SCHLUESSEL_AUSFALL_S = 12 * 3600    # so lange gilt sie hoechstens weiter, wenn die Auskunft nicht antwortet
ZEITGRENZE_S = 3.0                  # so lange wartet eine Anfrage hoechstens auf die Auskunft, alles zusammen
AUSFALL_S = 5                       # so lange geht nach einer gescheiterten Frage keine neue hinaus
GLEICHZEITIG_MAX = 8                # so viele Fragen sind hoechstens zugleich unterwegs
GEDAECHTNIS_MAX = 2000              # je Gedaechtnis (Antworten, Ablehnungen)
WERT_MAX = 8192
KOERPER_MAX = 65536
MAIL_MIN, MAIL_MAX = 3, 320         # Laenge einer Adresse, die der Einlass uebernimmt
_STUECK = 4096
SCHLUESSEL_VORSATZ = "vmk_"

KOPF_ORGANISATION = "X-VibeMind-Organisation"   # waehlt in einer Anfrage die Marke

_KURZNAME = re.compile(r"[a-z][a-z0-9-]{1,62}")   # eingestellte und uebergeordnete Organisation
_MARKE = re.compile(r"[a-z][a-z0-9]{1,30}")        # eine Marke, wie sie im Kopf steht
_EIGENER_RECHNER = {"127.0.0.1", "localhost", "::1"}


@dataclass(frozen=True)
class Einstellungen:
    dienst: str         # steht im Log, z. B. "marketing"
    stufe: str          # eine aus STUFEN
    adresse: str        # ohne Schraegstrich am Ende; "" wenn leer oder ungueltig
    organisation: str   # Kurzname; "" wenn leer oder ungueltig
    ueber: str = ""     # Kurzname der uebergeordneten Organisation; "" wenn leer oder ungueltig (dann keine
                        # andere Marke)

    @property
    def vollstaendig(self) -> bool:
        return bool(self.adresse and self.organisation)


def _stufe(roh: str) -> str:
    wert = roh.strip().lower()
    if not wert:
        return "aus"
    return wert if wert in STUFEN else "scharf"


def _adresse(roh: str) -> str:
    text = roh.strip()
    if not text:
        return ""
    try:
        teile = urllib.parse.urlsplit(text)
        host = teile.hostname or ""
        teile.port  # wirft bei einem Port, der keine Zahl ist
    except ValueError:
        return ""
    if not host or teile.username is not None or teile.password is not None or teile.query or teile.fragment:
        return ""
    if "?" in text or "#" in text:
        return ""
    if teile.scheme != "https" and not (teile.scheme == "http" and host in _EIGENER_RECHNER):
        return ""
    return urllib.parse.urlunsplit((teile.scheme, teile.netloc, teile.path.rstrip("/"), "", ""))


def einstellungen_lesen(env: Mapping[str, str], dienst: str) -> Einstellungen:
    """Liest die Einstellungen eines Dienstes. Falsches wird leer, nie geraten."""
    name = dienst.strip().lower()
    organisation = (env.get("VIBEMIND_ZUGANG_ORGANISATION") or "").strip()
    ueber = (env.get("VIBEMIND_ZUGANG_UEBER") or "").strip()
    return Einstellungen(
        dienst=name,
        stufe=_stufe(env.get("VIBEMIND_ZUGANG_STUFE_" + name.upper()) or ""),
        adresse=_adresse(env.get("VIBEMIND_ZUGANG_URL") or ""),
        organisation=organisation if _KURZNAME.fullmatch(organisation) else "",
        ueber=ueber if _KURZNAME.fullmatch(ueber) else "",
    )


def marke_kurzname_ok(wert: object) -> bool:
    """True, wenn `wert` ein gueltiger Kurzname einer Marke ist (`_MARKE`): zugleich die Kennung der Marke in
    Marketing, darum weder - noch _."""
    return isinstance(wert, str) and _MARKE.fullmatch(wert) is not None


def organisation_aus(kopf: object) -> "str | None":
    """Die Marke aus dem Kopf KOPF_ORGANISATION: der Wert, wenn er ein gueltiger Kurzname einer Marke ist;
    "" wenn er ungueltig ist (dann lehnt der Einlass ohne Frage ab); None, wenn der Kopf fehlt."""
    if kopf is None:
        return None
    return kopf if isinstance(kopf, str) and _MARKE.fullmatch(kopf) else ""


def organisation_der_anfrage(urteil: "Entscheidung", kopf: "str | None", eingestellt: str) -> "str | None":
    """Der Kurzname der Organisation, fuer die eine eingelassene Anfrage gilt; None: der Dienst lehnt mit 403 ab.

    `urteil`: was `entscheiden` gesagt hat. `kopf`: der rohe Wert von KOPF_ORGANISATION (None, wenn er fehlt).
    `eingestellt`: die Organisation des Dienstes. Ohne Kopf gilt die eingestellte, ebenso, wenn der Kopf sie
    nennt. Eine andere Marke gilt nur, wenn die Auskunft genau diese Marke erlaubt hat; der bisherige Weg
    (`ueber == "alt"`, auch auf Stufe aus) reicht dafuer nie."""
    if not urteil.durch:
        return None
    wert = organisation_aus(kopf)
    if wert is None:
        return eingestellt
    if not wert:
        return None   # ungueltiger Kopf: nie die eingestellte, auch wenn sie leer ist
    if wert == eingestellt:
        return eingestellt
    if urteil.ueber == "zugang" and urteil.auskunft is not None and urteil.auskunft.organisation == wert:
        return wert
    return None


# --- Die Auskunft fragen und merken ------------------------------------------------------------

_WERT = re.compile(r"[\x21-\x7e]+")


@dataclass(frozen=True)
class Auskunft:
    art: str            # erlaubt | kein_wert | unbekannt | fremd | gesperrt | bereich_fehlt
                        # | nicht_erreichbar | nicht_eingerichtet
                        # | alter_schluessel (der eigene alte Schluessel des Dienstes; nie gefragt)
    subjekt: str = ""   # "member:<id>" oder "key:<id>", sonst ""
    alt: bool = False   # True: aus dem Gedaechtnis jenseits der Merkzeit, weil die Auskunft nicht antwortete
    mail: str = field(default="", repr=False)   # die hinterlegte Adresse des Mitglieds, unveraendert;
                                                # bei einem Schluessel immer ""; steht in keiner Darstellung
    organisation: str = field(default="", compare=False)   # Kurzname, fuer den die Antwort gilt; nur bei
                                                           # erlaubt, sonst "". Zaehlt beim Vergleich nicht,
                                                           # damit Vergleiche mit Positionen gleich bleiben


Holen = Callable[[str, str, str], "tuple[int, bytes]"]


class _KeineWeiterleitung(urllib.request.HTTPRedirectHandler):
    """Der Wert darf nur an die eingestellte Adresse gehen."""

    def redirect_request(self, *_args, **_kwargs):
        return None


_oeffner_stueck: "urllib.request.OpenerDirector | None" = None


def _oeffner() -> urllib.request.OpenerDirector:
    """Der Oeffner fuer die Frage an die Auskunft, je Prozess einmal gebaut.

    Ohne Zwischenrechner aus der Umgebung: der Wert geht direkt an den Zugangsdienst. Unter Windows prueft er
    TLS nur gegen die Wurzeln des Rechners (spaces/zugang/vertrauen.py), sonst gilt der Standard von Python.
    Bauen zwei Faeden zugleich, gewinnt einer; beide Oeffner sind gleich.
    """
    global _oeffner_stueck
    if _oeffner_stueck is None:
        teile: list = [_KeineWeiterleitung, urllib.request.ProxyHandler({})]
        kontext = vertrauen.system_kontext()
        if kontext is not None:
            teile.append(urllib.request.HTTPSHandler(context=kontext))
        _oeffner_stueck = urllib.request.build_opener(*teile)
    return _oeffner_stueck


def _koerper_lesen(datei, frist: float) -> bytes:
    """Liest den Koerper in Stuecken: hoechstens KOERPER_MAX Bytes und nur bis zur Frist (time.monotonic)."""
    lesen = getattr(datei, "read1", None) or datei.read
    teile: "list[bytes]" = []
    zahl = 0
    while zahl < KOERPER_MAX:
        if time.monotonic() >= frist:
            raise OSError("Auskunft: Zeitgrenze ueberschritten")
        stueck = lesen(min(_STUECK, KOERPER_MAX - zahl))
        if not stueck:
            break
        teile.append(stueck)
        zahl += len(stueck)
    return b"".join(teile)


def http_holen(adresse: str, organisation: str, wert: str, weg: str = "/v1/zugang") -> "tuple[int, bytes]":
    """Fragt die Auskunft oder mit `weg` einen anderen lesenden Weg des Zugangsdienstes, der die Organisation
    genauso nimmt; `weg` steht fest im Code des Aufrufers, nie aus einer Anfrage. Liefert (Status, Koerper); ein
    Netzfehler ist ein OSError, ebenso ein Koerper, der nach ZEITGRENZE_S (ab Beginn der Frage) noch nicht da
    ist."""
    frist = time.monotonic() + ZEITGRENZE_S
    url = adresse + weg + "?" + urllib.parse.urlencode({"organization": organisation})
    anfrage = urllib.request.Request(url, method="GET", headers={
        "Authorization": "Bearer " + wert, "Accept": "application/json"})
    try:
        with _oeffner().open(anfrage, timeout=ZEITGRENZE_S) as antwort:
            return antwort.status, _koerper_lesen(antwort, frist)
    except urllib.error.HTTPError as fehler:
        with fehler:
            return fehler.code, _koerper_lesen(fehler, frist)


def bearer_aus(kopf: object) -> "str | None":
    """Der Wert aus ``Authorization: Bearer <wert>``; sonst None."""
    teile = kopf.split() if isinstance(kopf, str) else []
    return teile[1] if len(teile) == 2 and teile[0].lower() == "bearer" else None


@dataclass(frozen=True)
class _Eintrag:
    art: str                 # antwort | unbekannt | fremd
    zeit: float              # wann gemerkt
    grenze: float            # bis wann eine "antwort" im Ausfall weiter gilt
    bereiche: frozenset = frozenset()
    gesperrt: bool = False
    subjekt: str = ""
    gnade_seit: "float | None" = None   # wann die EIGENE Frage zu diesem Wert zuletzt scheiterte
    mail: str = field(default="", repr=False)   # nur bei einem Mitglied, sonst ""


class _Laufend:
    """Eine laufende Frage an die Auskunft; weitere Aufrufer zum selben Wert warten darauf.

    Gefragt wird in einem eigenen Arbeiter-Thread, damit der Fragende nach der Zeitgrenze gehen kann. Was der
    Arbeiter danach noch bringt, verfaellt (`verlassen`)."""

    def __init__(self) -> None:
        self.fertig = threading.Event()                 # das Ergebnis fuer die Wartenden steht
        self.ergebnis: "tuple[_Eintrag | None, bool]" = (None, False)
        self.geholt = threading.Event()                 # der Arbeiter ist zurueck
        self.roh: "tuple[int, bytes] | None" = None     # was er gebracht hat; None bei Fehler
        self.verlassen = False                          # der Fragende wartet nicht mehr


def _ablauf(wert: str) -> "float | None":
    """`exp` einer Anmeldung, nur gelesen (geprueft hat sie der Zugangsdienst); None, wenn nicht lesbar."""
    teile = wert.split(".")
    if len(teile) != 3:
        return None
    try:
        rumpf = json.loads(base64.urlsafe_b64decode(teile[1] + "=" * (-len(teile[1]) % 4)))
    except (ValueError, UnicodeDecodeError):
        return None
    exp = rumpf.get("exp") if isinstance(rumpf, dict) else None
    return float(exp) if isinstance(exp, (int, float)) and not isinstance(exp, bool) else None


def _lesen(status: int, koerper: bytes, organisation: str, wert: str, jetzt: float,
           ueber: "str | None" = None) -> "_Eintrag | None":
    """Macht aus der Antwort der Auskunft einen Eintrag; None bei allem Unerwarteten.

    `ueber=None`: gefragt ist die eingestellte Organisation; die Antwort muss sie nennen. Sonst ist eine andere
    Marke gefragt: eine Antwort gilt nur, wenn sie diese Marke mit genau dieser (nicht leeren) uebergeordneten
    Organisation nennt; jede andere gueltige Antwort ist `fremd`."""
    if status == 401:
        return _Eintrag("unbekannt", jetzt, 0.0)
    if status == 403:
        return _Eintrag("fremd", jetzt, 0.0)
    if status != 200:
        return None
    try:
        daten = json.loads(koerper)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(daten, dict):
        return None
    org, wer, zugang = daten.get("organization"), daten.get("subject"), daten.get("access")
    if not (isinstance(org, dict) and isinstance(wer, dict) and isinstance(zugang, dict)):
        return None
    art, kennung = wer.get("kind"), wer.get("id")
    bereiche, sperre = zugang.get("spaces"), zugang.get("blocked", False)
    if (art not in ("member", "key")
            or not isinstance(kennung, str) or not kennung
            or not isinstance(bereiche, list) or not all(isinstance(b, str) for b in bereiche)
            or not (sperre is None or isinstance(sperre, dict))):
        return None
    if ueber is None:
        if org.get("slug") != organisation:
            return None
    elif not ueber or org.get("slug") != organisation or org.get("ueber") != ueber:
        return _Eintrag("fremd", jetzt, 0.0)
    hoechstens = jetzt + SCHLUESSEL_AUSFALL_S
    if wert.startswith(SCHLUESSEL_VORSATZ):
        grenze = hoechstens
    else:
        ablauf = _ablauf(wert)
        grenze = min(ablauf, hoechstens) if ablauf is not None else 0.0
    return _Eintrag("antwort", jetzt, grenze, frozenset(bereiche), sperre is not None, f"{art}:{kennung}",
                    mail=_mail(wer.get("mail")) if art == "member" else "")


def _mail(roh: object) -> str:
    """Die Adresse eines Mitglieds, unveraendert; "" wenn sie fehlt oder nicht passt. Daran scheitert die Antwort
    nie: ein aelterer Zugangsdienst nennt keine Adresse."""
    if isinstance(roh, str) and "@" in roh and MAIL_MIN <= len(roh) <= MAIL_MAX:
        return roh
    return ""


def _auswerten(eintrag: _Eintrag, bereich: "str | None", alt: bool) -> Auskunft:
    if eintrag.art != "antwort":
        return Auskunft(eintrag.art)
    if eintrag.gesperrt:
        return Auskunft("gesperrt", eintrag.subjekt, alt, eintrag.mail)
    if bereich is None or bereich in eintrag.bereiche:
        return Auskunft("erlaubt", eintrag.subjekt, alt, eintrag.mail)
    return Auskunft("bereich_fehlt", eintrag.subjekt, alt, eintrag.mail)


@dataclass(frozen=True)
class Entscheidung:
    durch: bool
    status: int                   # 200 bei durch; sonst 401, 403 oder 503
    ueber: str                    # "alt" (bisheriger Weg) | "zugang" (die Auskunft erlaubt) | "" (abgelehnt)
    auskunft: "Auskunft | None"   # None auf Stufe aus


MELDEN_S = 60   # je Art hoechstens eine Zeile in dieser Zeit
_STATUS = {"kein_wert": 401, "unbekannt": 401, "alter_schluessel": 401, "fremd": 403, "gesperrt": 403,
           "bereich_fehlt": 403, "nicht_erreichbar": 503, "nicht_eingerichtet": 503}
_log = logging.getLogger("zugang.einlass")


class Einlass:
    """Die Pruefung eines Dienstes. Ein Stueck je Prozess; darf aus mehreren Threads gerufen werden."""

    def __init__(self, einstellungen: Einstellungen, *, holen: Holen = http_holen,
                 uhr: Callable[[], float] = time.time, merken_s: float = MERKEN_S,
                 melder: "Callable[[str], None] | None" = None, zeitgrenze_s: float = ZEITGRENZE_S,
                 ausfall_s: float = AUSFALL_S) -> None:
        self.einstellungen = einstellungen
        self._holen = holen
        self._uhr = uhr
        self._merken_s = merken_s
        self._melder = melder
        self._zeitgrenze_s = zeitgrenze_s
        self._ausfall_s = ausfall_s
        self._sperre = threading.Lock()
        # SHA-256 aus Organisation und Wert -> Eintrag; Antworten und Ablehnungen getrennt, damit Ablehnungen
        # keine Antwort verdraengen
        self._antworten: "OrderedDict[str, _Eintrag]" = OrderedDict()
        self._ablehnungen: "OrderedDict[str, _Eintrag]" = OrderedDict()
        self._laufend: "dict[str, _Laufend]" = {}
        self._arbeiter_zahl = 0                      # Arbeiter-Threads, die gerade fragen
        self._ausfall_seit: "float | None" = None    # Zeit des letzten Transportfehlers einer Frage
        self._gemeldet: "dict[tuple[str, str], list[float]]" = {}   # (art, ueber) -> [letzte Zeile, Anzahl seitdem]

    def entscheiden(self, wert: object, bereich: "str | None", *, alt_erlaubt: bool,
                    wert_ist_alt: bool = False, organisation: "str | None" = None) -> Entscheidung:
        """Ob die Anfrage hinein darf. `alt_erlaubt`: was die bisherige Pruefung des Dienstes dazu sagt
        (bei einem Dienst ohne eigene Pruefung immer True). `wert_ist_alt`: der Wert ist der eigene alte
        Schluessel des Dienstes; er geht nie an die Auskunft und wird weder gehasht noch gemerkt.
        `organisation`: die Marke aus dem Kopf (`organisation_aus`); None: die eingestellte, wie bisher."""
        stufe = self.einstellungen.stufe
        if stufe == "aus":
            return Entscheidung(alt_erlaubt, 200 if alt_erlaubt else 401, "alt" if alt_erlaubt else "", None)
        if wert_ist_alt:
            auskunft = Auskunft("alter_schluessel" if self.einstellungen.vollstaendig else "nicht_eingerichtet")
        else:
            auskunft = self.fragen(wert, bereich, organisation)
        if auskunft.art == "erlaubt":
            return Entscheidung(True, 200, "zugang", auskunft)
        durch = stufe == "melden" and alt_erlaubt
        self._melden(auskunft.art, "alt" if durch else "-")
        if durch:
            return Entscheidung(True, 200, "alt", auskunft)
        return Entscheidung(False, _STATUS.get(auskunft.art, 503) if stufe == "scharf" else 401, "", auskunft)

    def _melden(self, art: str, ueber: str) -> None:
        """Zaehlt, was `scharf` ablehnt oder ablehnen wuerde; je Art hoechstens eine Zeile je MELDEN_S."""
        jetzt = self._uhr()
        with self._sperre:
            stand = self._gemeldet.setdefault((art, ueber), [float("-inf"), 0])
            stand[1] += 1
            if jetzt - stand[0] < MELDEN_S:
                return
            anzahl, stand[0], stand[1] = int(stand[1]), jetzt, 0
        e = self.einstellungen
        zeile = f"zugang-einlass dienst={e.dienst} stufe={e.stufe} art={art} ueber={ueber} anzahl={anzahl}"
        try:
            (self._melder or _log.warning)(zeile)
        except Exception:  # noqa: BLE001 - ein volles Log darf die Pruefung nicht stoeren
            pass

    def fragen(self, wert: object, bereich: "str | None", organisation: "str | None" = None) -> Auskunft:
        """Was die Auskunft zu diesem Wert sagt. `bereich=None`: irgendein gueltiger Zugang der Organisation.
        `organisation`: die Marke aus dem Kopf; None: die eingestellte Organisation, wie bisher. "" oder ein
        ungueltiger Kurzname ist `fremd`, ebenso eine andere Marke, solange VIBEMIND_ZUGANG_UEBER leer ist;
        beides ohne Frage an die Auskunft."""
        e = self.einstellungen
        if not e.vollstaendig:
            return Auskunft("nicht_eingerichtet")
        if not isinstance(wert, str) or len(wert) > WERT_MAX or not _WERT.fullmatch(wert):
            return Auskunft("kein_wert")
        ziel = e.organisation if organisation is None else organisation
        if ziel == e.organisation:
            ueber = None
        elif isinstance(ziel, str) and _MARKE.fullmatch(ziel) and e.ueber:
            ueber = e.ueber
        else:
            return Auskunft("fremd")
        # je Organisation und Wert ein Eintrag: die Antwort einer Marke gilt nie fuer eine andere
        kennung = hashlib.sha256((ziel + "\n" + wert).encode("utf-8")).hexdigest()
        eintrag, alt = self._eintrag(kennung, wert, ziel, ueber)
        if eintrag is None:
            return Auskunft("nicht_erreichbar")
        auskunft = _auswerten(eintrag, bereich, alt)
        return replace(auskunft, organisation=ziel) if auskunft.art == "erlaubt" else auskunft

    def _eintrag(self, kennung: str, wert: str, organisation: str,
                 ueber: "str | None") -> "tuple[_Eintrag | None, bool]":
        jetzt = self._uhr()
        with self._sperre:
            gemerkt = self._antworten.get(kennung)
            if gemerkt is None:
                gemerkt = self._ablehnungen.get(kennung)
            # frisch nur mit 0 <= Alter: springt die Uhr zurueck, wird neu gefragt
            if gemerkt is not None and 0 <= jetzt - gemerkt.zeit < self._merken_s:
                return gemerkt, False
            # Eine alte Antwort gilt nur nach dem Scheitern der EIGENEN Frage (Gnade), nie wegen einer Pause
            # oder voller Plaetze, die ein anderer Wert ausgeloest hat: sonst hielte er einen Entzug auf.
            alt = self._alt_gueltig(kennung, jetzt)
            if alt is not None and alt.gnade_seit is not None and 0 <= jetzt - alt.gnade_seit < self._ausfall_s:
                return alt, True
            laufend = self._laufend.get(kennung)
            ich_frage = laufend is None
            if ich_frage:
                # In der Pause wird ein Wert ohne alte Antwort sofort abgewiesen; ohne freien Platz jeder.
                if (alt is None and self._in_pause(jetzt)) or self._arbeiter_zahl >= GLEICHZEITIG_MAX:
                    return None, False
                self._arbeiter_zahl += 1      # den Platz gibt der Arbeiter frei, wenn er wirklich endet
                laufend = self._laufend[kennung] = _Laufend()
        if not ich_frage:
            laufend.fertig.wait(self._zeitgrenze_s + 1)
            return laufend.ergebnis
        try:
            laufend.ergebnis = self._neu(kennung, wert, organisation, ueber, laufend)
        finally:
            with self._sperre:
                self._laufend.pop(kennung, None)
            laufend.fertig.set()
        return laufend.ergebnis

    def _in_pause(self, jetzt: float) -> bool:
        seit = self._ausfall_seit
        return seit is not None and 0 <= jetzt - seit < self._ausfall_s

    def _alt_gueltig(self, kennung: str, jetzt: float) -> "_Eintrag | None":
        """Unter der Sperre: die alte Antwort zu diesem Wert, solange sie im Ausfall gelten darf; sonst None."""
        alt = self._antworten.get(kennung)
        return alt if alt is not None and jetzt < alt.grenze else None

    def _arbeiten(self, adresse: str, organisation: str, wert: str, laufend: _Laufend) -> None:
        """Im Arbeiter-Thread: fragt die Auskunft ohne Sperre; gibt am Ende immer seinen Platz frei."""
        roh = None
        try:
            roh = self._holen(adresse, organisation, wert)
        except Exception:  # noqa: BLE001 - zaehlt als nicht erreichbar
            roh = None
        finally:
            with self._sperre:
                self._arbeiter_zahl -= 1
                if not laufend.verlassen:
                    laufend.roh = roh
            laufend.geholt.set()

    def _neu(self, kennung: str, wert: str, organisation: str, ueber: "str | None",
             laufend: _Laufend) -> "tuple[_Eintrag | None, bool]":
        e = self.einstellungen
        gestartet = False
        try:
            threading.Thread(target=self._arbeiten, args=(e.adresse, organisation, wert, laufend),
                             name="zugang-einlass", daemon=True).start()
            gestartet = True
        except Exception:  # noqa: BLE001 - kein Thread zu haben: wie kein freier Platz
            pass
        finally:
            if not gestartet:
                with self._sperre:
                    self._arbeiter_zahl -= 1
        if not gestartet:
            return None, False
        laufend.geholt.wait(self._zeitgrenze_s)
        with self._sperre:
            roh = laufend.roh
            if roh is None:
                laufend.verlassen = True      # was der Arbeiter spaeter bringt, verfaellt
        # Transportfehler (Ausnahme, Zeitgrenze, Status ab 500) starten die Pause; jede andere unerwartete
        # Antwort macht nur diese Anfrage "nicht erreichbar" - die kann ein Anfragender selbst ausloesen.
        transportfehler = roh is None
        neu = None
        if roh is not None:
            try:
                status, koerper = roh
                transportfehler = isinstance(status, int) and status >= 500
                neu = _lesen(status, koerper, organisation, wert, self._uhr(), ueber)
            except Exception:  # noqa: BLE001 - eine Pruefung darf den Dienst nie abstuerzen lassen
                neu = None
        jetzt = self._uhr()
        with self._sperre:
            if neu is not None:
                self._merken(kennung, neu)
                return neu, False
            if transportfehler:
                self._ausfall_seit = jetzt
            alt = self._alt_gueltig(kennung, jetzt)
            if alt is not None:
                # die eigene Frage ist gescheitert: die alte Antwort gilt, fuer ausfall_s ohne neue Frage
                alt = self._antworten[kennung] = replace(alt, gnade_seit=jetzt)
                return alt, True
            self._antworten.pop(kennung, None)
            self._ablehnungen.pop(kennung, None)
            return None, False

    def _merken(self, kennung: str, neu: _Eintrag) -> None:
        """Unter der Sperre: ein neues Ergebnis ersetzt das alte, auch im anderen Gedaechtnis."""
        if neu.art == "antwort":
            ziel, anderes = self._antworten, self._ablehnungen
        else:
            ziel, anderes = self._ablehnungen, self._antworten
        anderes.pop(kennung, None)
        ziel[kennung] = neu
        ziel.move_to_end(kennung)
        while len(ziel) > GEDAECHTNIS_MAX:
            ziel.popitem(last=False)
