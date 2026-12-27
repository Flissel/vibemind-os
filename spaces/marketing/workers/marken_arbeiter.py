"""Marken-Arbeiter am PC (sales-claw Spec 2026-10-07-marke-per-chat-design.md §3, §4.3, §4.5).
Laeuft im Prozess des Chat-Arbeiters (Ruling R1) und holt Auftraege von /api/marke/arbeiter:
- chat: Uploads, Webseite (erste http(s)-Adresse der Nachricht) und aktuelles Profil -> Claude ueber
  den Shim :8117 (ohne Werkzeuge) -> geprueften Vorschlag ablegen. Schreibt nie in Rowboat.
- uebernehmen: Logo holen -> companys/<Firma>/Marke.md (+ Logo) schreiben -> Spiegel -> fertig
  (die DB markiert dabei die offenen Entwuerfe). Scheitert etwas vor dem Schreiben, wird nichts
  geschrieben und der Auftrag mit Grund zurueckgegeben.
- wissen: Rowboat-Lauf nach der Übernahme (workers/wissen_arbeiter). Laeuft in einem EIGENEN Faden
  (Ruling R7: naechster mit arten=wissen); der Marken-Faden holt ohne arten und bekommt nie wissen.
- Abgleich (Start + alle 10 min): Kopfteil jeder Marke.md gegen den Spiegel; gueltige Werte, die
  abweichen, werden gespiegelt, ungueltige nie (Rowboat bleibt Wahrheit). Die Lese-Hinweise
  ("Marke.md: akzent ungültig") gehen an die VM, damit die Profilseite sie zeigt, und das echte Profil
  (Werte ohne Logos + Abschnitte) fuer die Vorbefuellung von "Profil bearbeiten" (Ruling R8).
- Ein Chat-Auftrag bringt den offenen Vorschlag der Firma mit: Claude verfeinert ihn, sein Logo bleibt
  gueltig (C1/R14). Laeuft in einem eigenen Faden des Chat-Arbeiters (R15)."""
from __future__ import annotations

import datetime
import json
import re
import time
import urllib.parse

from spaces.marketing.claw import (bild_comfy, denkspur, einrichtung, logo_bearbeiten, markenprofil, marken_prompt,
                                   markenwissen, pdf_bilder, skills, stimmen, unterlagen, video_steuerung, webseite,
                                   webseite_speicher)
from spaces.marketing.workers import chat_worker as cw
from spaces.marketing.workers import stil_arbeiter
from spaces.marketing.workers.bild_worker import ApiFehler

ABGLEICH_S = 600
PROFIL_WERTE = ("akzent", "zweitfarbe", "grund", "text", "schrift_anzeige", "schrift_text", "stimme", "webseite",
                *marken_prompt.VIDEO_SCHLUESSEL)
PROFIL_MAX = 60 * 1024     # wie api/marke.PROFIL_MAX (die DB nimmt hoechstens 64 KB)
PROFIL_ZU_GROSS = "Profil zu groß für die Vorbefüllung des Formulars – nicht gemeldet"
FEHLER_TAKT_S = 60         # nach einem gescheiterten Abgleich (VM weg) nicht 10 Minuten warten
MAX_HINWEISE = 50          # Grenze der VM (api/marke._hinweise)
STIL_HINWEISE_MAX = 10     # Hinweise des Stil-Schritts hinter denen des Marken-Laufs (_mit_stil)
MAX_HINWEIS = 300
UNBEKANNT = "Unbekannte Auftragsart"
VON_VORGABE = "Marken-Chat"
UEBERNOMMEN = "Die Marke ist übernommen."
PFLICHT_UEBERNOMMEN = "Die Pflichtangaben sind übernommen."
VIDEO_VORGEMERKT = "Video-Vorgaben vorgemerkt. Mit „Übernehmen“ gelten sie."
VIDEO_NICHT = "Video-Vorgaben nicht vorgemerkt: "
SPIEGEL_FEHLER = "Spiegel nicht aktualisiert: "
DIREKT_MAX = 60_000        # E5: groesser gespeichert gilt nicht direkt (Review Focus 3)
QUELLEN_MAX = 12           # wie api/marke.QUELLEN_MAX (078)
QUELLEN_NICHT = "Quellen nicht gespeichert"
EINRICHTUNG_SKILL = "marke-neu"   # /marke_neu: fuehrt durch die Einrichtung einer neuen Marke (086)
SKILL_FEHLT = f"Skill {EINRICHTUNG_SKILL} fehlt – Einrichtung nicht möglich"
PFLICHT_NICHT = "Pflichtangaben nicht gespeichert: "
NICHT_TEXT = (*marken_prompt.FARBEN, *marken_prompt.SCHRIFTEN, "stimme", "logo", "logo_dunkel", "logo_bearbeiten", "webseite")
_ADRESSE = re.compile(r"\bhttps?://[^\s<>\"'`]+", re.IGNORECASE)
_SATZZEICHEN = ".,;:!?)]}–—»“”'\""
_PNG = b"\x89PNG\r\n\x1a\n"
# Name einer Unterlage der Marke, wie api/unterlagen_ablage.NAME (der Arbeiter importiert die API nicht; ein Test haelt
# beide gleich). Eine Unterlage liefert die VM nur im Auftrag, der sie als Anhang traegt - das Uebernehmen ist ein
# eigener Auftrag ohne Anhaenge. Als Logo wird sie deshalb noch in der Runde in die Medien der Firma gelegt.
_UNTERLAGE = re.compile(r"unt-[0-9a-f]{32}\.(?:pdf|docx|pptx|txt|md|png|jpg)")
UNTERLAGE_LOGO_NICHT = "Logo aus den Unterlagen nicht übernommen: "


class MarkenApi(cw.ChatApi):
    PFAD = "/api/marke/arbeiter"

    def naechster(self, arten: tuple[str, ...] | None = None) -> dict | None:
        pfad = "/naechster" + (f"?arten={urllib.parse.quote(','.join(arten))}" if arten else "")
        return self._post(pfad).get("auftrag")

    def profil(self, mandant: str, profil: dict) -> dict:
        return self._post("/profil", {"mandant": mandant, "profil": profil})

    def vorschlag(self, aid, daten: dict) -> dict:
        return self._post(f"/{aid}/vorschlag", daten)

    def logo(self, aid, roh: bytes, typ: str) -> str:
        return self._post(f"/{aid}/logo", roh=roh, typ=typ)["name"]

    def spiegeln(self, mandant: str, gestalt: dict, stand: str) -> dict:
        return self._post("/spiegeln", {"mandant": mandant, "gestalt": gestalt, "stand": stand})

    def firmen(self) -> list[dict]:
        return json.loads(self._anfrage("GET", "/firmen") or b"{}").get("firmen") or []

    def hinweise(self, mandant: str, hinweise: list[str]) -> dict:
        return self._post("/hinweise", {"mandant": mandant, "hinweise": hinweise})

    def quellen(self, aid, quellen: list[dict]) -> bool:
        return bool(self._post(f"/{aid}/quellen", {"quellen": quellen}).get("ok"))

    def pflichtteil(self, aid, daten: dict) -> dict:
        """Einrichtung: {"pflichtteil"?: {...}, "stand"?: {"uebersprungen", "vermittler"}} an die Marke."""
        return self._post(f"/{aid}/pflichtteil", daten)

    def stil(self, mandant: str, stil: dict, zwecke: list[dict]) -> dict:
        """Kurzfassung des Stilprofils und Kaestchen-Vorschlaege [{"dateiname", "zwecke", "frage"}] an die Marke."""
        return self._post("/stil", {"mandant": mandant, "stil": stil, "zwecke": zwecke})

    def unterlagen_namen(self, mandant: str) -> list[str]:
        """Dateinamen der Unterlagen, die es bei der Marke gibt."""
        pfad = f"/unterlagen_namen?mandant={urllib.parse.quote(mandant)}"
        return json.loads(self._anfrage("GET", pfad) or b"{}").get("namen") or []


def _spur_ende(spur) -> None:
    """Letzter Stand vor Abschlussmeldung/Freigabe; darf nie selbst werfen."""
    try:
        spur.ende()
    except Exception:  # noqa: BLE001 - Sichtbarkeit darf den Auftrag nie kippen
        pass


class _Aufgeben(Exception):
    """Auftrag mit dieser Meldung zurueckgeben."""


def adresse(nachricht) -> str | None:
    """Erste http(s)-Adresse der Nachricht (ohne Satzzeichen am Ende) oder None."""
    m = _ADRESSE.search(str(nachricht or ""))
    if not m:
        return None
    url = m.group(0).rstrip(_SATZZEICHEN)
    try:
        t = urllib.parse.urlsplit(url)
        if "@" in t.netloc:           # nie Zugangsdaten weitertragen (Cache, Hinweise, Schritte)
            url = urllib.parse.urlunsplit((t.scheme, t.netloc.rsplit("@", 1)[1], t.path, t.query, t.fragment))
    except ValueError:
        return None
    return url


def _hinweise(hinweise: list[str]) -> list[str]:
    return [str(h)[:MAX_HINWEIS] for h in dict.fromkeys(hinweise)][:MAX_HINWEISE]


def _mit_stil(hinweise: list[str], stil_hinweise: list[str]) -> list[str]:
    """Hinweise des Marken-Laufs zuerst, dahinter hoechstens STIL_HINWEISE_MAX des Stil-Schritts: MAX_HINWEISE
    schneidet hinten ab, die Marken-Hinweise passen also immer."""
    return _hinweise(list(hinweise) + list(stil_hinweise)[:STIL_HINWEISE_MAX])


def _firma(auftrag: dict) -> tuple[str, str]:
    mandant = str(auftrag.get("mandant") or "")
    return mandant, str(auftrag.get("firma") or auftrag.get("mandant_name") or mandant)


# --- Claude --------------------------------------------------------------------------

def _text_holen(api, aid, fragen_strom, nachrichten: list, zustand: dict, uhr, schlafen, halten_takt_s,
                spur, *, system=marken_prompt.SYSTEM, websuche=False) -> str:
    """Ganzer Antworttext eines Stroms. Shim weg: Wiederholung bis SHIM_BIS_S, dann _Aufgeben; lehnt der
    Shim die Bilder ab, einmal sofort ohne sie. Verlorene Vergabe => cw._Verloren."""
    extra: dict = {}
    if websuche:
        gemeldet: set[str] = set()

        def werkzeug(w: str) -> None:
            satz = "Websuche nicht verfügbar" if w == cw.WEBSUCHE_AUS else "Websuche genutzt"
            if satz not in gemeldet:
                gemeldet.add(satz)
                spur.schritt(satz)
        extra = {"websuche": True, "werkzeug": werkzeug}
    beginn = None
    with cw.halten(api, aid, halten_takt_s) as halter:
        while True:
            try:
                spur.schritt("Frage an Claude")
                strom = iter(fragen_strom(system, nachrichten, denken=spur.denken, **extra))
                try:
                    teile = []
                    for stueck in strom:
                        if halter.verloren.is_set():
                            raise cw._Verloren
                        teile.append(stueck)
                finally:
                    schliessen = getattr(strom, "close", None)
                    if schliessen:
                        schliessen()
                text = "".join(teile)
                if not text.strip():
                    raise cw.LlmFehler("Leere Antwort")
                break
            except cw.LlmFehler as e:
                if halter.verloren.is_set():
                    raise cw._Verloren from None
                if isinstance(e, cw.ShimAbgelehnt) and zustand["mit_bildern"]:
                    zustand["mit_bildern"] = False
                    nachrichten[0] = {"role": "user", "content": zustand["text_nutzer"]}
                    zustand["hinweise"].insert(0, cw.BILDER_ABGELEHNT)
                    continue
                if beginn is None:
                    beginn = uhr()
                if uhr() - beginn >= cw.SHIM_BIS_S:
                    raise _Aufgeben(cw.NICHT_ERREICHBAR) from None
                if not api.weiter(aid):
                    raise cw._Verloren from None
                schlafen(cw.SHIM_PAUSE_S)
    if halter.verloren.is_set():
        raise cw._Verloren
    return text


def _web_logo(api, aid, url: str, logo_laden, hinweise: list[str]) -> str | None:
    """Logo-Kandidat der Webseite laden (gleiche Sperren wie der Leser) und in den Medien der Firma
    ablegen -> der Name, den die VM vergibt (Ruling R8). Scheitert es, Hinweis und kein Logo."""
    geladen = logo_laden(url)
    if not geladen:
        hinweise.append(f"Logo von der Webseite nicht ladbar ({url[:120]}) – ohne Logo vorgeschlagen.")
        return None
    roh, typ = geladen
    try:
        return api.logo(aid, roh, typ)
    except ApiFehler as e:
        if e.code in cw.FREMD and "in Arbeit" in e.grund:
            raise
        hinweise.append(f"Logo von der Webseite abgelehnt: {e.grund[:150]}")
        return None


def _unterlage_logo(api, aid, name: str, hinweise: list[str]) -> str | None:
    """Bild aus den Unterlagen als Logo: jetzt (im Auftrag, der es als Anhang traegt) holen und wie _web_logo in den
    Medien der Firma ablegen -> der Name, den die VM vergibt. Scheitert es, Hinweis und kein Logo."""
    try:
        roh = api.medium(aid, name)
    except (ApiFehler, OSError, ValueError):
        roh = None
    if not roh:
        hinweise.append(UNTERLAGE_LOGO_NICHT + "Bild nicht ladbar – ohne Logo vorgeschlagen.")
        return None
    try:
        return api.logo(aid, roh, "image/png" if roh.startswith(_PNG) else "image/jpeg")
    except ApiFehler as e:
        if e.code in cw.FREMD and "in Arbeit" in e.grund:
            raise
        hinweise.append(UNTERLAGE_LOGO_NICHT + e.grund[:150])
        return None


LOGO_NICHT = "Logo nicht bearbeitet: "
LOGO_BLEIBT = "Logo bleibt bei der Formular-Bearbeitung unverändert"
LOGO_WEB_ANSICHTEN = 3
LOGO_KI_ZEIT_S = 120       # kuerzer als die Vergabe (5 min): ein traeges ComfyUI heisst "Logo unbearbeitet"


def _einmal(logo_laden):
    """Jeder Logo-Kandidat wird je Runde hoechstens einmal geladen (Ansicht, Bearbeitung, Ablage)."""
    geladen: dict = {}

    def laden(url):
        if url not in geladen:
            geladen[url] = logo_laden(url)
        return geladen[url]
    return laden


def _bisheriges_logo(api, aid, bisher: str | None, profil) -> tuple[bytes | None, str | None]:
    """(Bytes, Medienname) des bisherigen Logos: das Logo des offenen Vorschlags, sonst die Rowboat-Datei."""
    if bisher:
        name = bisher[len("anhang:"):] if bisher.startswith("anhang:") else bisher
        try:
            roh = api.medium(aid, name)
        except (ApiFehler, OSError, ValueError):
            roh = None
        if roh:
            return roh, name
    return _datei_bytes(profil.logo_pfad), None


LOGO_WEGGELASSEN = "Logo-Ansichten weggelassen: "


def _logo_kandidaten(api, aid, bisher, profil, logos: list[str], laden) -> list[tuple[str, str, dict]]:
    """(name, Herkunft, Bildteil) fuer das bisherige Logo und die Logo-Kandidaten der Webseite, damit Claude Rand
    und Flaeche sieht (Spec §1). Was nicht ladbar oder kein Bild ist, faellt still weg."""
    kandidaten = []
    roh, _ = _bisheriges_logo(api, aid, bisher, profil)
    if roh:
        kandidaten.append(("bisher", marken_prompt.HERKUNFT_BISHER, roh))
    for i, url in enumerate(logos[:LOGO_WEB_ANSICHTEN], 1):
        geladen = laden(url)
        if geladen:
            kandidaten.append((f"web:{i}", marken_prompt.HERKUNFT_WEB, geladen[0]))
    teile = [(name, herkunft, cw._bild_als_teil(roh)) for name, herkunft, roh in kandidaten]
    return [(name, herkunft, teil) for name, herkunft, teil in teile if teil is not None]


def _logo_plaetze(ansichten: list[tuple[str, str, dict]]) -> int:
    """Plaetze unter cw.MAX_BILDER, die fuer Logo-Ansichten frei bleiben: das bisherige Logo und EIN Web-Logo."""
    return int(any(n == "bisher" for n, _, _ in ansichten)) + int(any(n.startswith("web:") for n, _, _ in ansichten))


def _logo_ansichten(ansichten: list[tuple[str, str, dict]], bildteile: list, bilder: list, hinweise: list[str]) -> None:
    """Logo-Ansichten hinter die Anhaenge, solange Platz unter cw.MAX_BILDER ist; was nicht passt, nennt ein
    Hinweis (sonst waehlte der Agent `bisher`/`web:n` blind)."""
    weg = []
    for name, herkunft, teil in ansichten:
        if len(bildteile) >= cw.MAX_BILDER:
            weg.append(name)
            continue
        bildteile.append(teil)
        bilder.append((name, herkunft))
    if weg:
        hinweise.append(LOGO_WEGGELASSEN + ", ".join(weg))


def _logo_quelle(api, aid, quelle: str, bilder, logos, laden, bisher, profil) -> tuple[bytes, str | None]:
    """(Bytes, Medienname des Originals oder None) der Logo-Quelle. Wirft LogoFehler mit lesbarem Grund."""
    if quelle == "bisher":
        roh, name = _bisheriges_logo(api, aid, bisher, profil)
        if not roh:
            raise logo_bearbeiten.LogoFehler("kein bisheriges Logo")
        return roh, name
    if quelle.startswith("web:"):
        geladen = laden(logos[int(quelle[4:]) - 1])
        if not geladen:
            raise logo_bearbeiten.LogoFehler("Logo der Webseite nicht ladbar")
        return geladen[0], None
    name = quelle[len("anhang:"):]
    if any(n == name and pdf_bilder.ist_seite(h) for n, h in bilder):
        datei, nr = name.rsplit("#", 1)
        roh = api.medium(aid, datei)
        if not roh:
            raise logo_bearbeiten.LogoFehler(f"{datei} fehlt in den Medien")
        try:
            pngs = pdf_bilder.seiten(roh, max_seiten=int(nr))
        except pdf_bilder.PdfBildFehler as e:
            raise logo_bearbeiten.LogoFehler(str(e)) from None
        if len(pngs) < int(nr):
            raise logo_bearbeiten.LogoFehler(f"{datei} hat keine Seite {nr}")
        return pngs[int(nr) - 1], None
    roh = api.medium(aid, name)
    if not roh:
        raise logo_bearbeiten.LogoFehler(f"{name} fehlt in den Medien")
    # eine Unterlage ist kein Medium der Firma: das Original legt _logo_bearbeiten erst ab (None)
    return roh, None if _UNTERLAGE.fullmatch(name) else name


def _ki(comfy):
    """BiRefNet ueber ComfyUI am PC (derselbe Weg wie bild_worker._freistellen); gibt danach den
    Grafikspeicher frei. Laeuft ComfyUI nicht, LogoFehler."""
    def freistellen(png: bytes) -> bytes:
        if not comfy.laeuft():
            raise logo_bearbeiten.LogoFehler("ComfyUI läuft nicht")
        try:
            return comfy.freistellen(png, zeitlimit_s=LOGO_KI_ZEIT_S)
        finally:
            try:
                comfy.freigeben()
            except Exception:  # noqa: BLE001 - Freigeben ist nur Hoeflichkeit gegenueber Ollama
                pass
    return freistellen


def _logo_bearbeiten(api, aid, lb: dict, textfarbe: str, bilder, logos, laden, bisher, profil, comfy,
                     hinweise: list[str], spur, halten_takt_s: float = cw.HALTEN_TAKT_S) -> dict | None:
    """Logo in derselben Runde bearbeiten (Spec §1) -> {logo, logo_dunkel, logo_original} oder None: dann
    bleibt das Logo unbearbeitet und ein Hinweis nennt den Grund. Wirft nur, wenn der Auftrag nicht mehr
    uns gehoert."""
    grund = f = None
    with cw.halten(api, aid, halten_takt_s) as halter:     # Freistellen und Ablage dauern: Vergabe verlaengern
        try:
            roh, original = _logo_quelle(api, aid, lb["quelle"], bilder, logos, laden, bisher, profil)
            f = logo_bearbeiten.fassungen(roh, freistellen=lb["freistellen"], zuschneiden=lb["zuschneiden"],
                                          textfarbe=textfarbe, ki=_ki(comfy))
            if original is None:
                original = api.logo(aid, logo_bearbeiten.als_png(roh), "image/png")
            hell = api.logo(aid, f.hell, "image/png")
            dunkel = api.logo(aid, f.dunkel, "image/png")
        except logo_bearbeiten.LogoFehler as e:
            grund = str(e)
        except bild_comfy.ComfyFehler as e:
            grund = cw._kurz(e)
        except ApiFehler as e:
            if e.code in cw.FREMD and "in Arbeit" in e.grund:
                raise
            grund = e.grund[:150]
        except (OSError, ValueError) as e:
            grund = cw._kurz(e)
    if halter.verloren.is_set():
        raise cw._Verloren
    if grund is None:
        hinweise.extend(f.hinweise)
        spur.schritt(f"Logo bearbeitet ({'einfarbig' if f.einfarbig else 'mehrfarbig'})")
        return {"logo": hell, "logo_dunkel": dunkel, "logo_original": original}
    hinweise.append(LOGO_NICHT + grund)
    spur.schritt((LOGO_NICHT + grund)[:200])
    return None


def _webseite_holen(url_neu: str | None, gemerkt: str | None, mandant: str, webseite_lesen, ordner: str,
                    jetzt_s: float, spur):
    """Webseite der Runde: eine Adresse aus der Nachricht, sonst die gemerkte. Frisch (< 24 h, gleiche Adresse)
    aus dem Zwischenspeicher am PC, sonst mit dem gesicherten Leser gelesen und gemerkt."""
    url = url_neu or gemerkt
    if not url:
        return None
    fund = webseite_speicher.laden(ordner, mandant, url, jetzt_s)
    if fund is not None:
        spur.schritt("Webseite aus Zwischenspeicher")
    else:
        fund = webseite_lesen(url)
        if fund is not None and fund.seiten:
            webseite_speicher.ablegen(ordner, mandant, url, fund, jetzt_s)
        spur.schritt(f"Webseite gelesen ({len(fund.seiten)} Seiten)" if fund is not None and fund.seiten
                     else "Webseite nicht lesbar")
    if fund is not None and fund.logos:
        spur.schritt(f"Logo-Kandidaten: {len(fund.logos)}")
    return fund


def _gelesen(seite) -> dict | None:
    """Quelle `gelesen` fuer eine echt geholte Seite: Titel = erste Ueberschrift, sonst der Host."""
    host = urllib.parse.urlsplit(seite.url).hostname or seite.url
    titel = next((u for u in seite.ueberschriften if isinstance(u, str) and u.strip()), host)
    return marken_prompt.quelle_eintrag(titel, seite.url, "gelesen") or marken_prompt.quelle_eintrag(
        host, seite.url, "gelesen")


def _quellen_liste(gelesen: list[dict], websuche: list[dict]) -> list[dict]:
    """Gelesen zuerst, dann Websuche; jede Adresse einmal (gelesen gewinnt), hoechstens QUELLEN_MAX (E8)."""
    aus: dict[str, dict] = {}
    for q in [*gelesen, *websuche]:
        aus.setdefault(q["url"], q)
    return list(aus.values())[:QUELLEN_MAX]


def _quellen_melden(api, aid, gelesen: list[dict], websuche: list[dict], spur) -> None:
    """Quellen der Runde an die VM, vor Vorschlag oder fertig. Scheitert es, nur ein Schritt (nie Abbruch)."""
    quellen = _quellen_liste(gelesen, websuche)
    if not quellen:
        return
    try:
        ok = api.quellen(aid, quellen)
    except Exception:  # noqa: BLE001 - Quellen sind Beiwerk, der Auftrag laeuft weiter
        ok = False
    if not ok:
        spur.schritt(QUELLEN_NICHT)


def _gespeichert(vorschlag: dict, profil, immer_direkt: bool = False) -> tuple[dict, bool]:
    """E4/E5: der Vorschlag mit "aenderungen" (gegen das aktuelle Profil) und "direkt". Gilt nur, wenn er nur
    Text aendert, jeder alte Abschnittstext zurueckgenommen werden koennte (<= MAX_ABSCHNITT) und alles
    gespeichert hoechstens DIREKT_MAX Byte hat; sonst direkt false und ohne Aenderungsliste, wenn zu gross.
    immer_direkt (Einrichtung): jede Aenderung gilt direkt, nur die DIREKT_MAX-Grenze bleibt."""
    liste = marken_prompt.aenderungen(profil, vorschlag)
    direkt = immer_direkt or (marken_prompt.ist_direkt(marken_prompt.wirksam(vorschlag, liste))
                              and all(len(a["vorher"]) <= marken_prompt.MAX_ABSCHNITT for a in liste))
    gespeichert = {**vorschlag, "direkt": direkt, "aenderungen": liste}
    if len(json.dumps(gespeichert, ensure_ascii=False).encode()) > DIREKT_MAX:
        return {**vorschlag, "direkt": False}, False
    return gespeichert, direkt


def _seiten_lesen(urls: list[str], seite_lesen, hinweise: list[str], spur, gelesen: list[dict] | None = None,
                  belege: list[str] | None = None) -> str:
    """Die `lesen`-Adressen des Agenten mit dem gesicherten Leser (Adresssperre inklusive) -> Material. Jede
    gelesene Seite kommt als Quelle `gelesen` in `gelesen`, ihr Text als Beleg in `belege` (Einrichtung)."""
    teile: list[str] = []
    for url in urls:
        z = urllib.parse.urlsplit(url)
        host = z.hostname or url
        url = urllib.parse.urlunsplit((z.scheme, z.netloc, z.path, "", ""))   # ohne Query/Fragment
        if z.username is not None or z.password is not None or len(z.path) > marken_prompt.MAX_LESEN_PFAD:
            spur.schritt(f"Nicht lesbar: {host}")
            hinweise.append(f"Adresse {host} nicht gelesen: Pfad länger als {marken_prompt.MAX_LESEN_PFAD} Zeichen "
                            "oder mit Zugangsdaten")
            continue
        fund = seite_lesen(url)
        if fund is not None and fund.seiten:
            spur.schritt(f"Gelesen: {host}")
            teile += marken_prompt._fund_text(fund)
            if belege is not None:
                belege += [s.text for s in fund.seiten if s.text]
            q = _gelesen(fund.seiten[0])
            if q is not None and gelesen is not None:
                gelesen.append(q)
        else:
            spur.schritt(f"Nicht lesbar: {host}")
            hinweise += list(fund.hinweise) if fund is not None else [f"Webseite {url} nicht lesbar"]
    return "\n".join(teile)


_UNTERLAGE_KOPF = "Unterlage: "     # Kopf je Unterlage in claw/unterlagen.unterlagen_text


def _unterlagen_belege(unterlagen_text: str) -> list[str]:
    """Einrichtung: je Unterlage der Text, den das Modell in dieser Runde gelesen hat, als Beleg fuer Rechtsangaben.
    Quelle ist der Unterlagen-Text von cw.anhaenge_vorbereiten (claw/unterlagen.unterlagen_text): Abschnitte
    "Unterlage: <Titel>\\n<Text>", durch Leerzeilen getrennt; der Text ist leerraum-normalisiert (keine Zeilenumbrueche)
    und schon auf das Budget der Runde gekuerzt. Der Kopf (Titel oder Name) und der Kuerzungsvermerk sind kein Beleg,
    der abgeschnittene Rest einer Unterlage kommt hier nie an. Bilder und PDF-Seiten als Bild stehen nicht darin."""
    belege = []
    for abschnitt in unterlagen_text.split("\n\n"):
        kopf, umbruch, text = abschnitt.partition("\n")
        if not umbruch or not kopf.startswith(_UNTERLAGE_KOPF):
            continue
        text = text.removesuffix(unterlagen._VERMERK)
        if text.strip():
            belege.append(text)
    return belege


def _einrichtung_skill():
    """Der Skill marke-neu, je Runde frisch gelesen. Fehlt er oder ist eine Skill-Datei kaputt, _Aufgeben."""
    try:
        gefunden = [s for s in skills.laden() if s.name == EINRICHTUNG_SKILL]
    except (skills.SkillFehler, OSError):
        gefunden = []
    if not gefunden:
        raise _Aufgeben(SKILL_FEHLT)
    return gefunden[0]


def _einrichtung_stand(auftrag: dict) -> dict:
    stand = auftrag.get("einrichtung_stand")
    return stand if isinstance(stand, dict) else {}


def _vom_betreiber(nachricht: str) -> bool:
    """Hat der Betreiber diese Nachricht selbst geschrieben? Nein bei der Startnachricht der API (/marke_neu) und beim
    festen Auftragstext der Unterlagen."""
    return not (nachricht.startswith(einrichtung.START_NACHRICHT)
                or nachricht.strip() == einrichtung.UNTERLAGEN_AUFTRAG)


def _nachricht_beleg(nachricht: str) -> list[str]:
    """Der Teil der Nachricht, der Rechtsangaben belegen darf: nur was der Betreiber getippt hat. Der feste
    Auftragstext belegt nichts. Von der Startnachricht nur Name und Webseite, je ein eigener Eintrag, ohne den Anfang
    und ohne das Wort einrichtung.START_WEBSEITE der API: endet der Rest auf "<Wort><ein Stueck ohne Leerraum>",
    wird am LETZTEN Vorkommen getrennt (ein Name mit dem Wort darin bleibt ganz); sonst ist der Rest der Name."""
    if _vom_betreiber(nachricht):
        teile = [nachricht]
    elif nachricht.startswith(einrichtung.START_NACHRICHT):
        rest = nachricht[len(einrichtung.START_NACHRICHT):]
        name, wort, webseite = rest.rpartition(einrichtung.START_WEBSEITE)
        if wort and webseite and not any(c.isspace() for c in webseite):
            teile = [name.strip(), webseite]
        else:
            teile = [rest.strip()]
    else:
        teile = []
    return [t for t in teile if t.strip()]


def _pflichtteil_melden(api, aid, auftrag: dict, erg: dict, belege: list[str], hinweise: list[str],
                        mit_unterlagen: bool = False) -> None:
    """Einrichtung: Pflichtangaben gegen die Belege pruefen und mit dem Stand (uebersprungen, vermittler) an die
    VM. Lehnt sie mit 422 ab, nur ein Hinweis - der Auftrag laeuft weiter. mit_unterlagen: unter den Belegen ist
    gelesener Unterlagen-Text (der Hinweis zu Verworfenem nennt dann die Unterlagen)."""
    pflicht, pflicht_hinweise = ({}, []) if erg["pflichtteil"] is None else einrichtung.pflichtteil_pruefen(
        erg["pflichtteil"], belege, mit_unterlagen=mit_unterlagen)
    hinweise += pflicht_hinweise
    daten: dict = {}
    if pflicht:
        daten["pflichtteil"] = pflicht
    stand: dict = {}
    if erg["uebersprungen"]:         # die DB fuegt den Stand per || an: die bisherige Liste nicht verlieren
        bisher = _einrichtung_stand(auftrag).get("uebersprungen")
        bisher = [n for n in bisher if n in marken_prompt.UEBERSPRINGBAR] if isinstance(bisher, list) else []
        stand["uebersprungen"] = sorted({*bisher, *erg["uebersprungen"]})
    # Die Vermittlerfrage beantwortet nur der Betreiber: in der Runde der Startnachricht der API und in der Runde
    # mit dem festen Auftragstext der Unterlagen hat er nichts gesagt, eine Antwort des Modells dort waere still
    # entschieden.
    if erg["vermittler"] is not None and _vom_betreiber(str(auftrag.get("nachricht") or "")):
        stand["vermittler"] = erg["vermittler"]
    if stand:
        daten["stand"] = stand
    if not daten:
        return
    try:
        api.pflichtteil(aid, daten)
    except ApiFehler as e:
        if e.code != 422:
            raise
        hinweise.append(PFLICHT_NICHT + e.grund[:200])


PFLICHT_GRENZEN = {"impressum": 2000, "abmelde_hinweis": 500, "vermittlerangaben": 2000}   # wie 086/091
_PFLICHT_ANZEIGE = {"impressum": "Impressum", "abmelde_hinweis": "Abmeldehinweis",
                    "vermittlerangaben": "Vermittlerangaben"}


def _pflicht_grenzen(pflicht: dict, hinweise: list[str]) -> dict:
    """Zu lange Pflichtangaben verwerfen (die DB lehnte sonst das ganze Übernehmen ab), je mit Hinweis."""
    aus = {}
    for k, w in pflicht.items():
        if len(w) > PFLICHT_GRENZEN[k]:
            hinweise.append(f"{_PFLICHT_ANZEIGE[k]} nicht übernommen: zu lang (höchstens {PFLICHT_GRENZEN[k]} Zeichen)")
        else:
            aus[k] = w
    return aus


def _offene_pflicht(offen: dict, hinweise: list[str]) -> dict:
    """Pflichtangaben eines offenen Vorschlags (beim Ablegen schon gegen die Belege geprueft), nur Text in den
    Grenzen der DB."""
    roh = offen.get("pflichtteil") if isinstance(offen, dict) else None
    if not isinstance(roh, dict):
        return {}
    return _pflicht_grenzen({k: w for k, w in roh.items()
                             if k in PFLICHT_GRENZEN and isinstance(w, str) and w.strip()}, hinweise)


def _offene_video(offen: dict) -> dict:
    """Video-Vorgaben eines offenen Vorschlags ("" = entfernen): ein neuer Vorschlag ersetzt ihn in der DB und
    verloere sie sonst still. Ungueltiges faellt weg."""
    return {k: offen[k] for k in marken_prompt.VIDEO_SCHLUESSEL
            if k in offen and (offen[k] == "" or video_steuerung.marke_wert_gueltig(k, offen[k]))}


def _video_vormerken(api, aid: str, formular: dict, offen: dict, profil, spur) -> str:
    """Formular "Video-Vorgaben" {"video": {"video_ton": ...}}: Auswahlwerte brauchen kein Modell, sie werden gleich
    zum Vorschlag. Ein offener Vorschlag bleibt darin erhalten. Es gilt nie direkt, erst mit "Übernehmen"."""
    video = formular["video"]
    if (set(formular) != {"video"} or not isinstance(video, dict) or not video
            or set(video) - set(marken_prompt.VIDEO_SCHLUESSEL)):
        raise _Aufgeben(VIDEO_NICHT + "Das Formular ist leer oder enthält unbekannte Felder")
    try:
        video = marken_prompt.video_werte_pruefen(video)
    except marken_prompt.AntwortFehler as e:
        raise _Aufgeben(VIDEO_NICHT + str(e)) from None
    bleibt = {k: w for k, w in offen.items()
              if k not in (*marken_prompt.VIDEO_SCHLUESSEL, "direkt", "aenderungen")}
    gespeichert, _ = _gespeichert({**bleibt, **_offene_video(offen), **video}, profil)
    spur.schritt("Vorschlag abgelegt (Video-Vorgaben)")
    spur.ende()
    api.vorschlag(aid, {"vorschlag": {**gespeichert, "direkt": False}, "antwort": VIDEO_VORGEMERKT,
                        "hinweise": _hinweise(profil.hinweise), "direkt": False})
    return "fertig"


def chat_bearbeiten(api, auftrag: dict, fragen_strom, webseite_lesen, logo_laden, wurzel: str,
                    uhr, schlafen, halten_takt_s, *, comfy=bild_comfy, jetzt=datetime.datetime.now,
                    seite_lesen=webseite.einzelseite, arbeit_ordner: str | None = None) -> str:
    aid = str(auftrag["id"])
    spur = denkspur.Spur(cw.spur_senden(api, aid), uhr=uhr)
    try:
        return _chat_mit_spur(api, auftrag, aid, spur, fragen_strom, webseite_lesen, logo_laden, wurzel,
                              uhr, schlafen, halten_takt_s, comfy=comfy, jetzt=jetzt, seite_lesen=seite_lesen,
                              arbeit_ordner=arbeit_ordner or webseite_speicher.ordner())
    except (_Aufgeben, cw._Verloren, ApiFehler, OSError, ValueError):
        _spur_ende(spur)
        raise


def _chat_mit_spur(api, auftrag: dict, aid: str, spur, fragen_strom, webseite_lesen, logo_laden, wurzel: str,
                   uhr, schlafen, halten_takt_s, *, comfy, jetzt, seite_lesen, arbeit_ordner: str) -> str:
    mandant, name = _firma(auftrag)
    # Feste Auftragstexte der Unterlagen (Plan 2026-12-10): erst das Stilprofil. STILPROFIL_AUFTRAG endet damit,
    # UNTERLAGEN_AUFTRAG macht danach den Marken-Vorschlag wie bisher, mit den Hinweisen des Stil-Schritts hinten
    # (_mit_stil; sie gehen nur an die VM, nicht an Claude). Ein Fehler im Stil-Schritt ist dort ein Hinweis.
    nachricht = str(auftrag.get("nachricht") or "").strip()
    stil_hinweise: list[str] = []
    if auftrag.get("art") == "chat" and nachricht in (stil_arbeiter.STILPROFIL_AUFTRAG,
                                                      stil_arbeiter.UNTERLAGEN_AUFTRAG):
        stil = stil_arbeiter.stil_erstellen(api, aid, auftrag, mandant, fragen_strom, halten_takt_s, spur, jetzt=jetzt)
        if nachricht == stil_arbeiter.STILPROFIL_AUFTRAG:
            spur.ende()
            api.fertig(aid, {"antwort": stil.antwort or stil_arbeiter.STIL_NICHT, "hinweise": _hinweise(stil.hinweise)})
            return "fertig"
        stil_hinweise = list(stil.hinweise)
    kontext = auftrag.get("kontext") if isinstance(auftrag.get("kontext"), dict) else {}
    formular = (kontext.get("formular") if auftrag.get("art") == "bearbeitung"
                and isinstance(kontext.get("formular"), dict) else None)
    if auftrag.get("art") == "bearbeitung" and formular is None:     # nie als freier Chat mit Websuche (R4b)
        raise _Aufgeben("Bearbeitung ohne Formular – nichts geändert")
    offen = marken_prompt.offener_vorschlag(auftrag) or {}
    if formular is not None and "video" in formular:
        return _video_vormerken(api, aid, formular, offen, markenprofil.lesen(wurzel, mandant, name), spur)
    # Einrichtung (/marke_neu): nur der freie Chat folgt dem Skill, die Formular-Bearbeitung bleibt wie sie ist
    in_einrichtung = auftrag.get("einrichtung") == "laeuft" and auftrag.get("art") == "chat"
    skill = _einrichtung_skill() if in_einrichtung else None
    laden = _einmal(logo_laden)
    bilder: list[tuple[str, str]] = []
    with cw.halten(api, aid, halten_takt_s) as halter:          # Anhaenge, Webseite und Wissen dauern
        profil = markenprofil.lesen(wurzel, mandant, name)
        hinweise = list(profil.hinweise)
        webseite_im_formular = bool(str((formular or {}).get("webseite") or "").strip())
        if formular is not None:       # leere Webseite im Formular = die des aktuellen Profils bleibt (R3)
            formular = {**formular, "webseite": str(formular.get("webseite") or "").strip()
                        or str(profil.werte.get("webseite") or "")}
        gemerkt = offen.get("webseite")
        if not markenprofil.webseite_gueltig(gemerkt):
            gemerkt = None
        gemerkt = gemerkt or profil.werte.get("webseite")
        fund = (None if formular is not None      # Bearbeitung liest keine Webseite
                else _webseite_holen(adresse(auftrag.get("nachricht")), gemerkt, mandant, webseite_lesen,
                                     arbeit_ordner, jetzt().timestamp(), spur))
        if fund is not None:
            hinweise += fund.hinweise
        gelesen = [q for q in [_gelesen(fund.seiten[0])] if q] if fund is not None and fund.seiten else []
        logos = list(fund.logos) if fund is not None else []
        bisher = marken_prompt.bisheriges_logo(auftrag)      # Logo des offenen Vorschlags (C1/R14)
        # Logo-Ansichten zuerst bestimmen: ihre Plaetze (bisheriges + ein Web-Logo) bleiben frei, auch wenn
        # Anhaenge und PDF-Seiten mehr fuellen koennten (sonst sieht der Agent das Logo nicht)
        ansichten = _logo_kandidaten(api, aid, bisher, profil, logos, laden)
        bildteile, unterlagen_text, _, anhang_hinweise = cw.anhaenge_vorbereiten(
            api, aid, auftrag, bilder, max_bilder=cw.MAX_BILDER - _logo_plaetze(ansichten))
        hinweise[:0] = anhang_hinweise
        _logo_ansichten(ansichten, bildteile, bilder, hinweise)
        wissen = markenwissen.laden(wurzel, mandant, name, str(auftrag.get("nachricht") or ""), ohne_marke=True)
        hinweise += [h for h in wissen.hinweise if not h.startswith("Kein Markenwissen")]
    if halter.verloren.is_set():
        return "fehler"
    stand_text, belege = "", []
    if in_einrichtung:
        pflichtteil = auftrag.get("pflichtteil") if isinstance(auftrag.get("pflichtteil"), dict) else {}
        stand_text = einrichtung.stand_text(einrichtung.stand(
            name, {"werte": profil.werte, "abschnitte": profil.abschnitte}, bool(profil.logo_pfad),
            pflichtteil, _einrichtung_stand(auftrag)), pflichtteil, _einrichtung_stand(auftrag))
    if formular is None:            # Belege fuer Rechtsangaben: Nachricht + gelesene Seiten (Einrichtung und 091)
        # von der Nachricht nur, was der Betreiber selbst getippt hat (feste Auftragstexte belegen nichts)
        belege = (_nachricht_beleg(str(auftrag.get("nachricht") or ""))
                  + ([s.text for s in fund.seiten if s.text] if fund else []))
    # dazu in der Einrichtung der gelesene Text der Unterlagen (nie Bilder)
    unterlagen_belege = _unterlagen_belege(unterlagen_text) if in_einrichtung else []
    belege += unterlagen_belege
    text_nutzer = marken_prompt.nutzer_text(auftrag, profil, fund, unterlagen_text, bilder, hinweise,
                                            firmenwissen=wissen.text, notizen=wissen.notizen, formular=formular,
                                            einrichtung_stand=stand_text)
    nachrichten = [{"role": "user", "content": [{"type": "text", "text": text_nutzer}, *bildteile]
                    if bildteile else text_nutzer}]
    zustand = {"mit_bildern": bool(bildteile), "text_nutzer": text_nutzer, "hinweise": hinweise}
    anhaenge = [n for n, h in bilder if h not in marken_prompt.LOGO_ANSICHTEN]
    bisher_vorhanden = bool(bisher or profil.logo_pfad)
    lesen_frei, versuch, korrigiert, logo_hinweis = formular is None, 1, [], False
    websuche: list[dict] = []
    while True:
        text = _text_holen(api, aid, fragen_strom, nachrichten, zustand, uhr, schlafen, halten_takt_s, spur,
                           websuche=formular is None,
                           system=marken_prompt.system_einrichtung(skill) if skill else marken_prompt.SYSTEM)
        try:
            if formular is not None:       # Logo bleibt bei der Formular-Bearbeitung unveraendert (R4)
                text, logo_verworfen = marken_prompt.logo_verwerfen(text)
                logo_hinweis = logo_hinweis or logo_verworfen
            erg = marken_prompt.antwort_lesen(text, anhaenge, len(logos), bisher,
                                              bisher_vorhanden=bisher_vorhanden, lesen_erlaubt=lesen_frei,
                                              korrekturen_heben=formular is not None, einrichtung=in_einrichtung)
            if formular is not None:
                if not webseite_im_formular:     # leeres Webseitenfeld = unveraendert: keine Korrektur dafuer
                    erg["korrekturen"] = [k for k in erg["korrekturen"] if k["feld"] != "webseite"]
                if erg["vorschlag"] is None:
                    raise marken_prompt.AntwortFehler("Zur Bearbeitung gehört ein vollständiger Vorschlag")
                stimme = str(formular.get("stimme") or "").strip() if "stimme" in formular else None
                if stimme is not None and (not stimme or stimme in stimmen.stimmen_liste()):
                    erg["vorschlag"]["stimme"] = stimme      # gueltig: kommt wie das Logo nie vom Agenten (null schluckt nichts)
                korrigiert = marken_prompt.formular_abgleich(formular, erg["vorschlag"], erg["korrekturen"])
        except marken_prompt.AntwortFehler as e:
            if versuch == 2:
                raise _Aufgeben(cw.NICHT_UMGESETZT + str(e)) from None
            versuch = 2
            spur.schritt(f"Antwort geprüft: {e}")
            spur.korrektur()
            nachrichten += [{"role": "assistant", "content": text},
                            {"role": "user", "content": marken_prompt.korrektur_text(str(e))}]
            continue
        websuche += erg["quellen"]
        if erg["lesen"]:                     # hoechstens eine Folgerunde je Auftrag
            lesen_frei = False
            with cw.halten(api, aid, halten_takt_s) as halter:     # bis 3 Abrufe: Vergabe verlaengern
                material = _seiten_lesen(erg["lesen"], seite_lesen, hinweise, spur, gelesen, belege)
            if halter.verloren.is_set():
                return "fehler"
            nachrichten += [{"role": "assistant", "content": text},
                            {"role": "user", "content": marken_prompt.folge_text(material)}]
            continue
        break
    hinweise += korrigiert
    if logo_hinweis:
        hinweise.append(LOGO_BLEIBT)
    if not api.weiter(aid):
        return "fehler"
    _quellen_melden(api, aid, gelesen, marken_prompt.quellen_pruefen(websuche), spur)
    pflicht: dict = {}
    if in_einrichtung:
        _pflichtteil_melden(api, aid, auftrag, erg, belege, hinweise, mit_unterlagen=bool(unterlagen_belege))
    elif formular is None and erg["pflichtteil"] is not None:
        # Normaler Chat (091): belegte Pflichtangaben nur als Vorschlag, gespeichert erst mit "Übernehmen"
        pflicht, pflicht_hinweise = einrichtung.pflichtteil_pruefen(erg["pflichtteil"], belege)
        hinweise += pflicht_hinweise
        pflicht = _pflicht_grenzen(pflicht, hinweise)
    vorschlag = erg["vorschlag"]
    if vorschlag is None and pflicht:
        # Ein offener Profil-Vorschlag wuerde sonst ersetzt: er bleibt und bekommt die Pflichtangaben dazu
        basis = {**offen, "direkt": False} if offen else {"direkt": False, "aenderungen": []}
        spur.schritt("Vorschlag abgelegt (Pflichtangaben)")
        spur.ende()
        api.vorschlag(aid, {"vorschlag": {**basis, "pflichtteil": {**_offene_pflicht(offen, hinweise), **pflicht}},
                            "antwort": erg["antwort"], "hinweise": _mit_stil(hinweise, stil_hinweise),
                            "direkt": False})
        return "fertig"
    if vorschlag is None:
        spur.schritt("Antwort ohne Vorschlag")
        spur.ende()
        api.fertig(aid, {"antwort": erg["antwort"], "hinweise": _mit_stil(hinweise, stil_hinweise)})
        return "fertig"
    if formular is not None:           # leerer Formularabschnitt = Abschnitt geleert (Uebernehmen entfernt ihn)
        vorschlag["abschnitte"] = {n: vorschlag["abschnitte"].get(n, "") for n in markenprofil.ABSCHNITT_REIHENFOLGE}
    if formular is not None:           # Logo und Webseite kommen nie vom Agenten (R3/R4)
        vorschlag.pop("logo_bearbeiten", None)
        vorschlag["logo"] = bisher
        if "stimme" not in formular:        # Formular ohne Stimmenfeld: der Agent aendert die Stimme nicht
            vorschlag.pop("stimme", None)
        if bisher:
            vorschlag.update({k: offen[k] for k in marken_prompt.WERKZEUG_FELDER if isinstance(offen.get(k), str)})
        vorschlag.update(_offene_video(offen))
        gespeichert, direkt = _gespeichert(vorschlag, profil)
        offene = _offene_pflicht(offen, hinweise)      # ein offener Pflichtteil geht nicht still verloren (091)
        if offene:
            gespeichert, direkt = {**gespeichert, "pflichtteil": offene, "direkt": False}, False
        spur.schritt("Vorschlag abgelegt")
        spur.ende()
        api.vorschlag(aid, {"vorschlag": gespeichert, "antwort": erg["antwort"],
                            "hinweise": _mit_stil(hinweise, stil_hinweise), "direkt": direkt})
        return "fertig"
    if vorschlag.get("webseite") is None and markenprofil.webseite_gueltig(offen.get("webseite")):
        vorschlag["webseite"] = offen["webseite"]       # null = bleibt: die Webseite des offenen Vorschlags
    lb = vorschlag.pop("logo_bearbeiten", None)
    bearbeitet = (_logo_bearbeiten(api, aid, lb, vorschlag["text"], bilder, logos, laden, bisher, profil, comfy,
                                   hinweise, spur, halten_takt_s) if lb else None)
    if bearbeitet:
        vorschlag.update(bearbeitet)
    else:
        logo = vorschlag.get("logo")
        if isinstance(logo, str) and logo.startswith("web:"):
            vorschlag["logo"] = _web_logo(api, aid, logos[int(logo[4:]) - 1], laden, hinweise)
        elif isinstance(logo, str) and logo != bisher and _UNTERLAGE.fullmatch(logo.removeprefix("anhang:")):
            vorschlag["logo"] = _unterlage_logo(api, aid, logo.removeprefix("anhang:"), hinweise)
        elif logo is None and bisher:
            vorschlag["logo"] = bisher        # null = "Logo bleibt" - beim offenen Vorschlag also dessen Logo
        if bisher and vorschlag.get("logo") == bisher:     # dunkle Fassung und Original gehoeren zum Logo
            vorschlag.update({k: offen[k] for k in marken_prompt.WERKZEUG_FELDER if isinstance(offen.get(k), str)})
    if not in_einrichtung:
        vorschlag.update(_offene_video(offen))
    gespeichert, direkt = _gespeichert(vorschlag, profil, immer_direkt=in_einrichtung)
    if not in_einrichtung:
        # Pflichtangaben des offenen Vorschlags (schon belegt) bleiben, neue gewinnen; nie direkt (091)
        pflicht = {**_offene_pflicht(offen, hinweise), **pflicht}
    if pflicht:
        gespeichert, direkt = {**gespeichert, "pflichtteil": pflicht, "direkt": False}, False
    spur.schritt("Vorschlag abgelegt")
    spur.ende()
    api.vorschlag(aid, {"vorschlag": gespeichert, "antwort": erg["antwort"],
                        "hinweise": _mit_stil(hinweise, stil_hinweise), "direkt": direkt})
    return "fertig"

# --- Spiegel -------------------------------------------------------------------------

def _datei_bytes(pfad: str | None) -> bytes | None:
    if not pfad:
        return None
    try:
        with open(pfad, "rb") as f:
            roh = f.read(markenprofil.LOGO_MAX_BYTES + 1)
    except OSError:
        return None
    return roh if len(roh) <= markenprofil.LOGO_MAX_BYTES else None


def spiegel_gestalt(profil) -> dict:
    """Spiegel-Gestalt aus den gueltigen Werten des Profils (ungueltige fehlen schon in profil.werte)."""
    return markenprofil.gestalt(profil.werte, _datei_bytes(profil.logo_pfad), None,
                                _datei_bytes(profil.logo_dunkel_pfad))


def _spiegeln(api, mandant: str, gestalt: dict, stand: str) -> str | None:
    """None bei Erfolg, sonst der Grund (R5: ok:false mit HTTP 200 ist ein Fehlschlag)."""
    r = api.spiegeln(mandant, gestalt, stand)
    if isinstance(r, dict) and r.get("ok"):
        return None
    grund = r.get("fehler") if isinstance(r, dict) else None
    return f"{SPIEGEL_FEHLER}{grund or 'Gestalt ungültig'}"


def _hinweise_melden(api, mandant: str, name: str, profil, firma: dict) -> str | None:
    """Lese-Hinweise der Marke.md an die VM, wenn sie sich geaendert haben (I3) -> Meldung bei Fehlschlag."""
    neu = _hinweise(profil.hinweise)
    bisher = firma.get("hinweise") if isinstance(firma.get("hinweise"), list) else []
    if neu == bisher:
        return None
    try:
        api.hinweise(mandant, neu)
    except (ApiFehler, OSError, ValueError) as e:
        return f"{name}: Hinweise nicht gemeldet: {cw._kurz(e)}"
    return None


def profil_daten(profil) -> dict | None:
    """Das echte Profil fuer die Formular-Vorbefuellung (Ruling R8): gueltige Werte ohne Logos/data-URLs und die
    sieben Abschnitte der Marke.md. None ohne Marke.md-Inhalt; zu gross -> ValueError (nichts wird gekuerzt)."""
    werte = {k: v for k, v in profil.werte.items()
             if k in PROFIL_WERTE and isinstance(v, str) and not v.lstrip().lower().startswith("data:")}
    abschnitte = {n: profil.abschnitte[n] for n in markenprofil.ABSCHNITT_REIHENFOLGE
                  if isinstance(profil.abschnitte.get(n), str)}
    if not werte and not abschnitte:
        return None
    daten = {"werte": werte, "abschnitte": abschnitte}
    if len(json.dumps(daten, ensure_ascii=False).encode("utf-8")) > PROFIL_MAX:
        raise ValueError(PROFIL_ZU_GROSS)
    return daten


def _profil_melden(api, mandant: str, name: str, profil, bisher=None) -> str | None:
    """Echtes Profil an die VM, wenn es sich gegenueber `bisher` (Stand der VM) geaendert hat -> Meldung bei
    Fehlschlag oder Uebergroesse."""
    try:
        daten = profil_daten(profil)
    except ValueError as e:
        return f"{name}: {e}"
    if daten is None or daten == bisher:
        return None
    try:
        api.profil(mandant, daten)
    except (ApiFehler, OSError, ValueError) as e:
        return f"{name}: Profil nicht gemeldet: {cw._kurz(e)}"
    return None


def abgleichen(api, wurzel: str, mandanten: list[dict], abgelehnt: dict | None = None) -> list[str]:
    """Je Firma: Lese-Hinweise der Marke.md melden, gueltige Kopfteil-Werte mit dem Spiegel vergleichen und
    bei Abweichung spiegeln. Ohne Ordner, ohne Kopfteil oder ganz ohne gueltige Werte wird nicht gespiegelt.
    abgelehnt (mandant -> Gestalt) merkt sich, was die VM abgelehnt hat: dieselbe Gestalt wird nicht alle
    10 Minuten erneut geschickt, solange der Spiegel den Fehler noch traegt (T5-b). -> Meldungen."""
    meldungen = []
    abgelehnt = abgelehnt if abgelehnt is not None else {}
    for firma in mandanten:
        if not isinstance(firma, dict) or not firma.get("id"):
            continue
        mandant, name = str(firma["id"]), str(firma.get("name") or firma["id"])
        profil = markenprofil.lesen(wurzel, mandant, name)
        meldung = _hinweise_melden(api, mandant, name, profil, firma)
        if meldung:
            meldungen.append(meldung)
        meldung = _profil_melden(api, mandant, name, profil, firma.get("profil"))
        if meldung:
            meldungen.append(meldung)
        gestalt = spiegel_gestalt(profil)
        if not gestalt:
            continue
        spiegel = firma.get("gestalt") if isinstance(firma.get("gestalt"), dict) else {}
        if all(spiegel.get(k) == v for k, v in gestalt.items()):
            abgelehnt.pop(mandant, None)
            continue
        if firma.get("fehler") and abgelehnt.get(mandant) == gestalt:
            continue
        abgelehnt.pop(mandant, None)
        try:
            fehler = _spiegeln(api, mandant, gestalt, profil.werte.get("stand", ""))
            if fehler:
                abgelehnt[mandant] = gestalt
        except (ApiFehler, OSError, ValueError) as e:
            fehler = f"Spiegel nicht erreichbar: {cw._kurz(e)}"
        meldungen.append(f"{name}: {fehler or 'gespiegelt'}")
    return meldungen


class Abgleich:
    """Ruft abgleichen beim ersten Schritt und danach hoechstens alle ABGLEICH_S Sekunden; scheitert ein
    Lauf (VM nicht erreichbar), schon nach FEHLER_TAKT_S erneut (T5-a)."""

    def __init__(self, uhr=time.monotonic, abgleichen=abgleichen, wurzel: str | None = None,
                 takt_s: float = ABGLEICH_S):
        self.uhr, self._abgleichen, self.wurzel, self.takt_s = uhr, abgleichen, wurzel, takt_s
        self.naechster: float | None = None
        self.abgelehnt: dict = {}

    def schritt(self, api) -> list[str]:
        jetzt = self.uhr()
        if self.naechster is not None and jetzt < self.naechster:
            return []
        try:
            meldungen = self._abgleichen(api, self.wurzel or markenwissen.wurzel(), api.firmen(),
                                         abgelehnt=self.abgelehnt)
        except Exception as e:  # noqa: BLE001 - der Abgleich darf die Schleife nie stoeren
            self.naechster = jetzt + min(FEHLER_TAKT_S, self.takt_s)
            return [f"Abgleich gescheitert: {cw._kurz(e)}"]
        self.naechster = jetzt + self.takt_s
        return meldungen


# --- Uebernehmen ---------------------------------------------------------------------

def _logo_holen(api, aid, verweis) -> tuple[bytes, str] | None:
    if not verweis:
        return None
    if not isinstance(verweis, str):
        raise _Aufgeben("Übernehmen nicht möglich: Logo-Verweis ungültig")
    name = verweis[len("anhang:"):] if verweis.startswith("anhang:") else verweis
    roh = api.medium(aid, name)
    if not roh:
        raise _Aufgeben(f"Übernehmen nicht möglich: Logo {name} nicht gefunden")
    return roh, "image/png" if roh.startswith(_PNG) else "image/jpeg"


def uebernehmen(api, auftrag: dict, wurzel: str, jetzt, halten_takt_s) -> str:
    aid = str(auftrag["id"])
    spur = denkspur.Spur(cw.spur_senden(api, aid))
    try:
        return _uebernehmen_mit_spur(api, auftrag, aid, spur, wurzel, jetzt, halten_takt_s)
    except (_Aufgeben, cw._Verloren, ApiFehler, OSError, ValueError):
        _spur_ende(spur)
        raise


def _uebernehmen_mit_spur(api, auftrag: dict, aid: str, spur, wurzel: str, jetzt, halten_takt_s) -> str:
    mandant, name = _firma(auftrag)
    v = (auftrag.get("vorschlag") or {}).get("vorschlag") if isinstance(auftrag.get("vorschlag"), dict) else None
    if not isinstance(v, dict):
        raise _Aufgeben("Übernehmen nicht möglich: Vorschlag fehlt")
    if isinstance(v.get("pflichtteil"), dict) and not any(
            k in v for k in (*NICHT_TEXT, "abschnitte", "mustertext", *marken_prompt.VIDEO_SCHLUESSEL)):
        # Nur Pflichtangaben (091): die DB hat sie beim Übernehmen schon gemischt, Rowboat bleibt unberuehrt
        spur.schritt("Pflichtangaben übernommen")
        spur.ende()
        api.fertig(aid, {"antwort": PFLICHT_UEBERNOMMEN, "hinweise": []})
        return "fertig"
    with cw.halten(api, aid, halten_takt_s) as halter:
        try:
            # Ein reiner Text-Vorschlag (Rueckgaengig, 078) nennt keine Farben, Schriften, Logos und keine
            # Webseite: dann bleiben die bisherigen Werte. Nennt er eines davon, gilt die volle Pruefung.
            # Video-Vorgaben stehen fuer sich und verlangen keine Farben.
            nur_text = not any(k in v for k in NICHT_TEXT)
            neue_werte = {} if nur_text else marken_prompt.werte_pruefen(v)
            neue_werte.update(marken_prompt.video_werte_pruefen(v))
            abschnitte = marken_prompt.abschnitte_pruefen(v.get("abschnitte"))
        except marken_prompt.AntwortFehler as e:
            raise _Aufgeben(f"Übernehmen nicht möglich: {e}") from None
        logo = _logo_holen(api, aid, v.get("logo"))       # vor dem ersten Schreiben (nichts halb)
        logo_dunkel = _logo_holen(api, aid, v.get("logo_dunkel")) if logo is not None else None
        if halter.verloren.is_set():
            raise cw._Verloren
        alt = markenprofil.lesen(wurzel, mandant, name)
        # Bisheriges bleibt, was der Vorschlag nicht nennt - auch das Logo, wenn kein neues kommt.
        werte = {k: w for k, w in alt.werte.items() if k != "stand"}
        werte.update(neue_werte)
        if markenprofil.webseite_gueltig(v.get("webseite")):
            werte["webseite"] = v["webseite"]
        try:
            markenprofil.schreiben(wurzel, mandant, name, werte, {**alt.abschnitte, **abschnitte}, logo,
                                   str(auftrag.get("von") or VON_VORGABE), jetzt(),
                                   logo_dunkel=logo_dunkel)
            spur.schritt("Rowboat geschrieben")
        except markenprofil.MarkenFehler as e:
            raise _Aufgeben(f"Übernehmen nicht möglich: {e}") from None
    # Ab hier ist Rowboat geschrieben: ein Spiegel-Fehler wird Hinweis, der Abgleich holt nach.
    neu = markenprofil.lesen(wurzel, mandant, name)
    hinweise = list(neu.hinweise)
    try:
        gestalt = spiegel_gestalt(neu)
        if gestalt.get("logo"):
            spur.schritt("Logo verkleinert")
        fehler = _spiegeln(api, mandant, gestalt, neu.werte.get("stand", ""))
    except ApiFehler as e:
        if e.code in cw.FREMD and "in Arbeit" in e.grund:
            raise
        fehler = f"Spiegel nicht aktualisiert: {e.grund[:150]}"
    except (OSError, ValueError) as e:
        fehler = f"Spiegel nicht erreichbar: {cw._kurz(e)}"
    spur.schritt(f"Spiegel abgelehnt: {fehler.removeprefix(SPIEGEL_FEHLER)}" if fehler else "Spiegel aktualisiert")
    if fehler:
        hinweise.append(fehler + " – der Abgleich holt es nach.")
    try:                    # Profilseite: Lese-Hinweise der neuen Marke.md (sonst erst beim naechsten Abgleich)
        api.hinweise(mandant, _hinweise(neu.hinweise))
    except (ApiFehler, OSError, ValueError):
        pass                # nicht auftragsgebunden; der Abgleich meldet sie spaetestens in 10 Minuten
    meldung = _profil_melden(api, mandant, name, neu)   # Formular-Vorbefuellung sofort aus der neuen Marke.md (R8)
    if meldung:
        hinweise.append(meldung)
    spur.ende()
    api.fertig(aid, {"antwort": UEBERNOMMEN, "hinweise": _hinweise(hinweise)})
    return "fertig"


# --- Durchlauf -----------------------------------------------------------------------

def ein_durchlauf(api, fragen_strom=cw.frage_strom, webseite_lesen=webseite.lesen,
                  logo_laden=webseite.logo_laden, wurzel: str | None = None, jetzt=datetime.datetime.now,
                  uhr=time.monotonic, schlafen=time.sleep, halten_takt_s: float = cw.HALTEN_TAKT_S,
                  comfy=bild_comfy, seite_lesen=webseite.einzelseite, arbeit_ordner: str | None = None,
                  arten: tuple[str, ...] | None = None) -> str:
    """Ein Auftrag. Ohne arten = Marken-Faden (die VM gibt alles ausser wissen), arten=("wissen",) =
    Wissens-Faden (wissen_arbeiter.ein_durchlauf). Jede Art wird hier bearbeitet - auch wenn eine alte VM den
    Filter nicht kennt, geht so kein Auftrag verloren."""
    auftrag = api.naechster(arten) if arten else api.naechster()
    if not auftrag:
        return "leer"
    aid = str(auftrag["id"])
    wurzel = wurzel or markenwissen.wurzel()
    try:
        if auftrag.get("art") in ("chat", "bearbeitung"):
            return chat_bearbeiten(api, auftrag, fragen_strom, webseite_lesen, logo_laden, wurzel,
                                   uhr, schlafen, halten_takt_s, comfy=comfy, jetzt=jetzt, seite_lesen=seite_lesen,
                                   arbeit_ordner=arbeit_ordner)
        if auftrag.get("art") == "uebernehmen":
            return uebernehmen(api, auftrag, wurzel, jetzt, halten_takt_s)
        if auftrag.get("art") == "wissen":
            from spaces.marketing.workers import wissen_arbeiter   # importiert dieses Modul selbst
            return wissen_arbeiter.wissen_bearbeiten(api, auftrag, fragen_strom, jetzt, uhr, schlafen, halten_takt_s)
        raise _Aufgeben(UNBEKANNT)
    except _Aufgeben as e:
        try:
            api.zurueck(aid, str(e))
        except (ApiFehler, OSError, ValueError):
            pass             # die VM gibt den Auftrag nach Ablauf der Vergabe selbst frei
        return "fehler"
    except cw._Verloren:
        return "fehler"
    except (ApiFehler, OSError, ValueError) as e:
        cw._freigeben(api, aid, cw.NICHT_ERREICHBAR, e)
        return "fehler"
