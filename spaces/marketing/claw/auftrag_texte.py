"""Prompts und Parser des Auftrags-Arbeiters (M8 Stufe A): Drehbuch fuer das Reel und die Beitragstexte danach.
Ohne I/O - der Arbeiter fragt Claude, dieses Modul baut die Fragen und liest die Antworten.
Die Grenzen entsprechen api/auftrag.py (Beitrag) und api/video.py (Drehbuch)."""
from __future__ import annotations

import json
import math
import re
from urllib.parse import urlsplit

TITEL_MAX, THEMA_MAX, SPRECHERTEXT_MAX, HOOK_MAX = 120, 300, 900, 120
BEITRAG_TITEL_MAX, TEXT_LANG_MAX, TEXT_KURZ_MAX = 90, 1300, 280
DAUER_MIN, DAUER_MAX, DAUER_VORGABE = 15, 60, 30
WOERTER_JE_SEKUNDE = 2.5
_ERWAEHNUNG = re.compile(r"\B@[A-Za-z0-9_]")     # @name, nicht die Mitte einer Mail-Adresse
_MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Adresse ohne Schema mit Pfad (bit.ly/abc, t.me/kanal): letzte Stufe aus Buchstaben, dann ein Pfad. "z.B.",
# "Node.js" oder "9.5/10" treffen das nicht.
_NACKT = re.compile(r"\b[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}/\S+")
# Haertung 2: jedes Schema mit //, mailto:/tel:, protokoll-relativ //host, www. ohne Schema, Markdown-Linkziele und
# nackte Hosts ohne Pfad mit einer festen Liste gaengiger Endungen. Verglichen wird nur der Host (ohne www., ohne
# Gross/Klein) mit dem Host des Marken-Links.
_ZEICHEN = r"[^\s<>\"'()\[\]]"
_SCHEMA = re.compile(rf"\b[a-z][a-z0-9+.-]*://{_ZEICHEN}*", re.IGNORECASE)
_SCHEMA_OHNE = re.compile(r"\b(?:mailto|tel):", re.IGNORECASE)
_RELATIV = re.compile(rf"(?<![\w:/])//{_ZEICHEN}+")
_WWW = re.compile(rf"\bwww\.{_ZEICHEN}+", re.IGNORECASE)
_MD_ZIEL = re.compile(r"\]\(\s*<?([^)\s>]*)")
ENDUNGEN = ("de", "com", "net", "org", "io", "me", "ly", "co", "app", "dev", "ai", "eu", "at", "ch", "info", "link",
            "gg", "tv")
_HOST = re.compile(r"(?<![\w.@/-])((?:[\w-]+\.)+(?:" + "|".join(ENDUNGEN) + r"))(?![\w-]|\.\w)", re.IGNORECASE)
# Namen und Abkuerzungen mit Punkt, die wie ein Host aussehen; dazu jeder "Host" auf .js (Node.js, Vue.js)
AUSNAHMEN = frozenset({"asp.net", "vb.net", "ado.net", "z.b.", "u.a.", "d.h."})
_RAND = ".,;:!?)]}"
_BLOCK = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def _json(text: str) -> dict | None:
    """Das erste JSON-Objekt der Antwort (auch in einem ```-Block oder mit Text drumherum), sonst None."""
    if not isinstance(text, str):
        return None
    kandidaten = [text.strip(), *(m.strip() for m in _BLOCK.findall(text))]
    anfang, ende = text.find("{"), text.rfind("}")
    if 0 <= anfang < ende:
        kandidaten.append(text[anfang:ende + 1])
    for k in kandidaten:
        try:
            wert = json.loads(k)
        except ValueError:
            continue
        if isinstance(wert, dict):
            return wert
    return None


def _feld(daten: dict, name: str, maximal: int, kuerzen: bool = False) -> str | None:
    wert = daten.get(name)
    if not isinstance(wert, str) or not wert.strip():
        return None
    wert = wert.strip()
    if len(wert) > maximal:
        if not kuerzen:
            return None
        wert = wert[:maximal].rstrip()
    return wert


def _marke_abschnitt(marke: str) -> str:
    return f"\n\nWissen über die Marke:\n{marke.strip()}" if marke and marke.strip() else ""


def drehbuch_prompt(thema: str, marke: str) -> tuple[str, str]:
    """(system, nachricht) fuer das Drehbuch eines Kurzvideos (Reel) zum Thema."""
    woerter = int(DAUER_VORGABE * WOERTER_JE_SEKUNDE)
    system = (
        "Du schreibst Drehbücher für kurze Hochkant-Videos (Reels) auf Deutsch, für die Marke des Auftraggebers. "
        "Der Sprechertext wird von einer Stimme gesprochen und von KI-Bildern begleitet. "
        "Antworte ausschließlich mit einem JSON-Objekt, ohne Text davor oder danach, mit den Feldern: "
        f'"titel" (höchstens {TITEL_MAX} Zeichen), "sprechertext" (reiner Sprechtext ohne Regieanweisungen, '
        f"höchstens {SPRECHERTEXT_MAX} Zeichen), "
        f'"hook" (der erste Satz, der zum Weiterschauen zwingt, höchstens {HOOK_MAX} Zeichen) und '
        f'"dauer_s" (ganze Sekunden zwischen {DAUER_MIN} und {DAUER_MAX}). '
        f"Rechne mit etwa {WOERTER_JE_SEKUNDE} gesprochenen Wörtern je Sekunde: {DAUER_VORGABE} Sekunden "
        f"sind rund {woerter} Wörter, der Sprechertext muss zur gewählten Dauer passen. "
        f"Hart gilt aber die Obergrenze von {SPRECHERTEXT_MAX} Zeichen (rund {SPRECHERTEXT_MAX // 7} Wörter, "
        f"etwa {int(SPRECHERTEXT_MAX / 7 / WOERTER_JE_SEKUNDE)} Sekunden): wähle dauer_s nie länger, "
        "als der Text trägt. "
        "Beginne den Sprechertext mit dem Hook, nenne nur Belegbares aus dem Markenwissen und erfinde keine Zahlen."
        + _marke_abschnitt(marke))
    return system, f"Thema des Reels: {thema.strip()}"


def drehbuch_lesen(text: str) -> dict | None:
    """{titel, thema, sprechertext, hook, dauer_s} aus der Antwort; None, wenn kein brauchbares JSON oder ein Feld
    ueber den Grenzen von api/video.py liegt (titel/hook 120, sprechertext 900).
    dauer_s wird auf 15..60 begrenzt (Vorgabe 30). Das Thema setzt der Aufrufer ein (hier leer)."""
    daten = _json(text)
    if daten is None:
        return None
    titel = _feld(daten, "titel", TITEL_MAX)
    sprechertext = _feld(daten, "sprechertext", SPRECHERTEXT_MAX)
    hook = _feld(daten, "hook", HOOK_MAX)
    if not titel or not sprechertext or not hook:
        return None
    dauer = daten.get("dauer_s", DAUER_VORGABE)
    if isinstance(dauer, bool) or not isinstance(dauer, (int, float)) or not math.isfinite(dauer):
        dauer = DAUER_VORGABE
    dauer = max(DAUER_MIN, min(DAUER_MAX, int(dauer)))
    return {"titel": titel, "thema": "", "sprechertext": sprechertext, "hook": hook, "dauer_s": dauer}


def beitrag_prompt(thema: str, sprechertext: str, marke: str) -> tuple[str, str]:
    """(system, nachricht) fuer die Beitragstexte zum fertigen Reel."""
    system = (
        "Du schreibst Beitragstexte für Social-Media-Kanäle auf Deutsch, passend zu einem fertigen Reel der Marke. "
        "Antworte ausschließlich mit einem JSON-Objekt, ohne Text davor oder danach, mit den Feldern: "
        f'"titel" (höchstens {BEITRAG_TITEL_MAX} Zeichen), '
        f'"text_lang" (Beitrag für Kanäle mit viel Platz, höchstens {TEXT_LANG_MAX} Zeichen) und '
        f'"text_kurz" (kurze Fassung für Kanäle mit wenig Platz, höchstens {TEXT_KURZ_MAX} Zeichen). '
        "Die Texte machen neugierig auf das Video, sagen nichts, was nicht im Sprechertext oder im "
        "Markenwissen steht, und enthalten keine Links." + _marke_abschnitt(marke))
    nachricht = f"Thema: {thema.strip()}"
    if sprechertext and sprechertext.strip():     # nach einem Neustart des Arbeiters fehlt er: dann nur das Thema
        nachricht += f"\n\nSprechertext des Reels:\n{sprechertext.strip()}"
    return system, nachricht


def beitrag_lesen(text: str) -> dict | None:
    """{titel, text_lang, text_kurz}; ein fehlendes oder zu langes Feld -> None."""
    daten = _json(text)
    if daten is None:
        return None
    titel = _feld(daten, "titel", BEITRAG_TITEL_MAX)
    lang = _feld(daten, "text_lang", TEXT_LANG_MAX)
    kurz = _feld(daten, "text_kurz", TEXT_KURZ_MAX)
    if not titel or not lang or not kurz:
        return None
    return {"titel": titel, "text_lang": lang, "text_kurz": kurz}


# ---------------------------------------------------------------- Kanaltexte des Verteilers (Kanaele beliefern 7.4)

KI_ZEILE = "KI-generiert"           # wie claw/kanaele.KI_ZEILE (hier ohne Import: dieses Modul bleibt ohne Abhaengigkeit)


def _reserve(stueck: dict) -> int:
    """Platz, den der Arbeiter danach fuer Link und KI-Zeile anhaengt (je eine eigene Zeile)."""
    link = str(stueck.get("link") or "").strip()
    return (len(link) + 1 if link else 0) + (len(KI_ZEILE) + 1 if stueck.get("zeigt_person") is True else 0)


def kanaltexte_prompt(stueck: dict, marke: str) -> tuple[str, str]:
    """(system, nachricht): EIN Aufruf fuer die Texte aller offenen Kanaele des Stuecks. Je Kanal Grenze (abzueglich
    Link und KI-Zeile, die der Arbeiter selbst anhaengt), Titel ja/nein, Markdown ja/nein. Antwort als JSON
    {kanal: {nachricht, betreff}}."""
    reserve = _reserve(stueck)
    zeilen = []
    for k in stueck.get("kanaele") or []:
        if not isinstance(k, dict) or not isinstance(k.get("kanal"), str):
            continue
        teile = [f"- {k['kanal']}: Text höchstens {max(1, int(k.get('grenze') or 0) - reserve)} Zeichen"]
        if int(k.get("titel_max") or 0):
            teile.append(f"Titel höchstens {int(k['titel_max'])} Zeichen (Pflicht, ins Feld betreff)")
        else:
            teile.append("kein Titel (betreff leer lassen)")
        teile.append("Markdown erlaubt" if k.get("markdown") else "reiner Text ohne Markdown")
        if k.get("mit_medium"):
            teile.append("der Beitrag zeigt das Bild bzw. Video des Stücks")
        zeilen.append(", ".join(teile))
    system = (
        "Du schreibst Beiträge für die eigenen Social-Media-Kanäle einer Marke auf Deutsch. Ein Stück (Beitrag, Bild, "
        "Video oder Newsletter-Anriss) soll auf jedem genannten Kanal mit einem eigenen, passenden Text erscheinen. "
        "Antworte ausschließlich mit einem JSON-Objekt, ohne Text davor oder danach: je Kanal ein Schlüssel mit "
        '{"nachricht": "...", "betreff": "..."}. Kanäle und Grenzen:\n' + "\n".join(zeilen) + "\n"
        "Halte jede Grenze ein. Schreibe keine Links, keine Hashtags und keine Zeile „KI-generiert“ - das hängt "
        "das System selbst an. Keine langen Gedankenstriche. Nenne nur, was in den Ausgangstexten oder im "
        "Markenwissen steht, und erfinde keine Zahlen." + _marke_abschnitt(marke))
    texte = stueck.get("texte") if isinstance(stueck.get("texte"), dict) else {}
    teile = [f"Art des Stücks: {stueck.get('art') or ''}", f"Titel: {str(stueck.get('titel') or '').strip()}"]
    if str(stueck.get("kampagne") or "").strip():
        teile.append(f"Kampagne: {str(stueck['kampagne']).strip()}")
    for schluessel, name in (("text_kurz", "Kurzfassung"), ("text_lang", "Langfassung")):
        wert = texte.get(schluessel)
        if isinstance(wert, str) and wert.strip():
            teile.append(f"{name}:\n{wert.strip()}")
    return system, "\n\n".join(teile)


def _host(adresse: str) -> str:
    """Host einer Adresse mit oder ohne Schema, klein und ohne www.; "" wenn keiner da ist (relativ, Anker)."""
    adresse = adresse.strip().rstrip(_RAND)
    if not re.match(r"[a-z][a-z0-9+.-]*://|//", adresse, re.IGNORECASE):
        adresse = "//" + adresse
    try:
        host = urlsplit(adresse).hostname or ""
    except ValueError:
        return ""
    host = host.rstrip(".").lower()
    return host[4:] if host.startswith("www.") else host


def _ausnahme(host: str) -> bool:
    return host in AUSNAHMEN or host.endswith(".js")


def fremd(text: str, link: str = "") -> bool:
    """Eine Adresse, deren Host nicht der des Marken-Links ist (jedes Schema mit //, protokoll-relativ, www., ohne
    Schema mit Pfad, nackter Host mit gaengiger Endung, Markdown-Linkziel), mailto:/tel:, eine E-Mail-Adresse oder
    eine @-Erwaehnung: so etwas schleust das Modell nie ein. Ohne Link der Marke ist jede Adresse fremd."""
    if not text:
        return False
    if _ERWAEHNUNG.search(text) or _MAIL.search(text) or _SCHEMA_OHNE.search(text):
        return True
    eigen = _host(link) if link else ""

    def anders(adresse: str) -> bool:
        host = _host(adresse)
        return not host or host != eigen

    if any(anders(ziel) for ziel in _MD_ZIEL.findall(text)):
        return True
    rest = text
    for muster in (_SCHEMA, _RELATIV, _WWW):
        if any(anders(u) for u in muster.findall(rest)):
            return True
        rest = muster.sub(" ", rest)
    if any(not _ausnahme(_host(n)) and anders(n) for n in _NACKT.findall(rest)):
        return True
    return any(not _satzanfang(h) and h.lower() not in AUSNAHMEN and not _ausnahme(_host(h)) and anders(h)
               for h in _HOST.findall(rest))


def _satzanfang(host: str) -> bool:
    """"es.Info", "App.Link": Satzende ohne Leerzeichen vor einem gross geschriebenen Wort, keine Endung. Eine Endung
    steht klein oder ganz gross (example.com, EXAMPLE.COM)."""
    endung = host.rsplit(".", 1)[-1]
    return endung[:1].isupper() and endung[1:].islower()


_fremd = fremd


def kanaltexte_lesen(antwort: str, kanaele: list[dict], link: str = "") -> dict[str, dict]:
    """{kanal: {nachricht, betreff}} nur fuer bekannte Kanaele der Liste, nur mit nicht leerer Nachricht in der
    Grenze und - wo der Kanal einen Titel hat - einem Titel in seiner Grenze. Ein Kanal, dessen Nachricht oder
    Titel eine fremde URL (nicht `link`) oder eine @-Erwaehnung enthaelt, faellt weg (der Arbeiter nimmt dann den
    festen Ersatz). Wirft nie."""
    daten = _json(antwort) if isinstance(antwort, str) else None
    if daten is None or not isinstance(kanaele, list):
        return {}
    ergebnis: dict[str, dict] = {}
    for k in kanaele:
        if not isinstance(k, dict) or not isinstance(k.get("kanal"), str):
            continue
        eintrag = daten.get(k["kanal"])
        if not isinstance(eintrag, dict):
            continue
        try:
            grenze, titel_max = int(k.get("grenze") or 0), int(k.get("titel_max") or 0)
        except (TypeError, ValueError):
            continue
        nachricht = _feld(eintrag, "nachricht", grenze)
        if not nachricht:
            continue
        betreff = ""
        if titel_max:
            betreff = _feld(eintrag, "betreff", titel_max) or ""
            if not betreff:
                continue
        if _fremd(nachricht, link) or _fremd(betreff, link):
            continue
        ergebnis[k["kanal"]] = {"nachricht": nachricht, "betreff": betreff}
    return ergebnis
