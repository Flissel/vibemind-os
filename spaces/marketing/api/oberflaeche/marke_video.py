"""Abschnitt "Video" der Markenseite (Plan 2026-12-16-video-setup-je-marke, Aufgabe 4): Foliensatz, Figur und Stimme
fuer die Videos der Marke einstellen, Stimmen probehoeren, die zugeteilten Ordner sehen, eigene Figuren pflegen.

Im Reiter "Diese Marke" einer aktiven Marke unter "Unterlagen" (marke.bauen); nie auf der Seite einer Einrichtung und
nie in "Alle Marken". Ohne Skript; ein <audio> zeigt nur auf die eigene Route der Hoerprobe.
Daten: die Funktionen von api/video_setup.py, direkt im Prozess (keine HTTP-Route, kein Pult-Schluessel). Gelesen wird
ueber setup_lesen (EIN Aufruf video_setup.lesen je Seite, mit 117 dazu die Probe video_setup.personen_eingerichtet;
die Tests der Markenseite ersetzen nur diese Stelle).
Geschrieben wird nur ueber video_setup (speichern, figur_anlegen, person_anlegen, figur_freigabe, figur_loeschen,
figur_loeschen_mit_ordner, vorschlag_stand); geprueft wird dort und in der Datenbank (117, fuer Personen 121).
Deren Ablehnungen (HTTPException
422 mit ganzem Satz) zeigt die deutsche Seite woertlich, die englische ueber grund; jede andere Stoerung ist eine Seite
ohne Text der API.

- Fehlt 117 (eingerichtet False): nur ein Satz, kein Formular. Nicht lesbar: ein Satz, die Markenseite bleibt (200).
  Fehlt 121 (personen nicht True): kein Formular fuer Personen.
- Widerruf einer Person: lag ihr Clip nicht in der Ablage dieses Zugangs, sagt die Seite das (widerrufen_anderswo)
  statt "geloescht", dazu eine Warnung im Log; lag er hier und liess sich nicht entfernen, sagt sie das
  (widerrufen_blieb), den Fehler loggt video_setup. Logzeilen ohne Kennung, Marke und Namen.
- Marken sehen einander nicht: an einer waehlbaren fremden Figur steht nur "freigegeben", nie ein Besitzer; an einer
  eigenen, freigegebenen die Zahl der anderen Marken, die sie gewaehlt haben (wie viele, nicht welche).
- Ordner teilt der Betreiber zu: die Seite zeigt sie nur an, das Formular schickt keine.
- Hoerprobe: die Adresse traegt wie medien.py eine kurzlebige HMAC-Signatur (eigener Zweck, ueber Marke, Kennung und
  Ablauf), denn die Huelle haengt den Bearer nicht an die Abrufe von <audio>. Die Route reicht durch, was
  video_setup.stimmprobe_holen liefert, mit dessen eigenem Schutz (kein eigenes oeffnen).
- Jedes Formular traegt CSRF und die Marke, fuer die die Seite gebaut wurde (Feld "firma", wie marke_unterlagen);
  geschrieben wird nur in die Marke der Anfrage (Einlass, sonst Cookie), und nur wenn beide gleich sind.

In die Adresse geht nach einem POST nur ein festes Kennwort (MELDUNGEN), nie ein Name, eine Zahl oder ein Satz der
API. Protokolliert wird nur die Warnung zum Widerruf (feste Worte)."""
from __future__ import annotations

import logging
import time
import urllib.parse

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from spaces.marketing.api import medienablage, pult, video_setup
from spaces.marketing.api.oberflaeche import huelle, marke, marke_unterlagen, medien, sprache
from spaces.marketing.api.oberflaeche.huelle import Kontext, e

log = logging.getLogger(__name__)

ANKER = "video"
WEG = f"{marke.SEITE}/video"
OHNE = "-"                          # Wert "keine Figur" in der Auswahl; keine Kennung einer Figur sieht so aus
MELDUNGEN = ("gespeichert", "figur_neu", "freigegeben", "zurueckgenommen", "geloescht", "verworfen", "person_neu",
             "widerrufen_anderswo", "widerrufen_blieb")
# Meldungen, die als Warnung (class fehler) erscheinen, nicht als Erfolg
WARNUNGEN = ("widerrufen_anderswo", "widerrufen_blieb")
HINWEISE = ("figur_nicht_mehr_erlaubt", "foliensatz_nicht_gemeldet", "skill_nicht_gemeldet", "stimme_nicht_gemeldet")
FIGUR_ANNEHMEN = "image/png,image/jpeg"
# Drei Bilder zu FIGUR_BYTES_MAX und Platz fuer Kopfzeilen und Felder; was darueber geht, wird nicht gelesen
FIGUR_KOERPER_MAX = len(video_setup.FIGUR_BILDER) * video_setup.FIGUR_BYTES_MAX + 64 * 1024
# Person als Figur (Plan 2026-12-24-avatar-lippen, Aufgabe 3): ein Clip und Platz fuer Kopfzeilen und Felder
PERSON_ANNEHMEN = "video/mp4,video/quicktime"
PERSON_KOERPER_MAX = video_setup.PERSON_BYTES_MAX + 64 * 1024
PERSON_AUSSCHNITT_VORGABE = "mitte"
PERSON_MB = video_setup.PERSON_BYTES_MAX // (1024 * 1024)      # die Zahl in den Saetzen, nie eine zweite Grenze
PROBE_CACHE = "private, max-age=86400"
# bis der Hoerprobe abgerundet auf dieses Fenster: dieselbe Adresse ueber Seitenaufrufe (Cache des Browsers), gueltig
# noch mindestens GUELTIG_S minus das Fenster, nie laenger als GUELTIG_S
PROBE_FENSTER_S = 15 * 60
_PROBE_ZWECK = b"marketing-oberflaeche/stimmprobe/v1"

TEXTE = {
    "de": {
        "titel": "Video",
        "wozu": "Hier stellst du ein, mit welchem Foliensatz, welcher Figur und welcher Stimme die Videos dieser Marke "
                "entstehen.",
        "nicht_eingerichtet": "Das Video-Setup ist auf diesem Stand noch nicht eingerichtet.",
        "nicht_lesbar": "Das Video-Setup ist gerade nicht lesbar. Bitte später neu laden.",
        "foliensatz": "Foliensatz",
        "f_vorgabe": "wie der Rechner es vorgibt",
        "f_standard": "Schlicht",
        "f_erklaer": "Erklär-Rahmen mit Figur",
        "skill_werkbank": "Die Werkbank baut nur mit den beiden Foliensätzen des Hauses. Ist ein Skill gewählt, nimmt "
                          "die Werkbank die Vorgabe des Rechners.",
        "format_erklaervideo": "Erklärvideo", "format_reel": "Reel", "format_podcast": "Podcast",
        "figur": "Figur",
        "figur_vorgabe": "Vorgabe des Rechners",
        "figur_keine": "keine Figur",
        "figur_eigene": "{name} (eigene)",
        "figur_freigegeben": "{name} – freigegeben",
        "stimme": "Stimme",
        "stimme_profil": "wie im Markenprofil",
        "stimme_nicht_gemeldet": "{name} (nicht gemeldet)",
        "hoerproben": "Hörproben",
        "probe": "Hörprobe: {name}",
        "keine_stimmen": "Der Rechner hat noch keine Stimmen gemeldet.",
        "speichern": "Speichern",
        "ordner_titel": "Ordner",
        "ordner_wer": "Ordner teilt der Betreiber zu.",
        "ordner_keiner": "Dieser Marke ist noch kein Ordner zugeteilt.",
        "bild_ordner": "Bilder aus: {namen}",
        "code_ordner": "Code aus: {namen}",
        "ordner_leer": "keiner",
        "h_figur_nicht_mehr_erlaubt": "Die gewählte Figur ist nicht mehr freigegeben. Videos laufen ohne Figur, bis "
                                      "eine andere gewählt ist.",
        "h_foliensatz_nicht_gemeldet": "Der gewählte Foliensatz wird vom Rechner nicht mehr gemeldet. Videos nehmen "
                                       "die Vorgabe des Rechners, bis er wieder gemeldet oder ein anderer gewählt ist.",
        "h_skill_nicht_gemeldet": "Ein Standard-Skill dieser Marke wird vom Rechner nicht mehr gemeldet. Videos dieses "
                                  "Formats nehmen die Vorgabe, bis er wieder gemeldet ist.",
        "h_stimme_nicht_gemeldet": "Die gewählte Stimme gibt es im Konto nicht mehr. Videos warten, bis eine andere "
                                   "gewählt ist.",
        "figuren_titel": "Figuren dieser Marke",
        "figuren_leer": "Diese Marke hat noch keine eigenen Figuren.",
        "schild": "Schild: {schild}",
        "ohne_schild": "ohne Schild",
        "freigabe": "Für andere Marken freigegeben",
        "gewaehlt_1": "von 1 anderen Marke gewählt",
        "gewaehlt_n": "von {n} anderen Marken gewählt",
        "loeschen_ja": "Ja, löschen",
        "loeschen": "Löschen",
        "vorschlaege_titel": "Vorschläge des Agenten",
        "v_wozu": "Wozu: {text}",
        "v_preis": "Preis: {text}",
        "verwerfen": "Verwerfen",
        "neu_titel": "Neue Figur hochladen",
        "neu_hinweis": "Ein Bild (nur „Mund zu“) oder drei Bilder: Mund zu, halb offen und offen. PNG oder JPG, "
                       "quadratisch, bis 4 MB je Bild. Eine neue Figur gilt erst einmal nur für diese Marke.",
        "n_name": "Name",
        "n_zu": "Mund zu",
        "n_halb": "Mund halb offen (freiwillig)",
        "n_offen": "Mund offen (freiwillig)",
        "hochladen": "Hochladen",
        "m_gespeichert": "Das Video-Setup ist gespeichert.",
        "m_figur_neu": "Die Figur ist hochgeladen. Andere Marken sehen sie erst, wenn du sie freigibst.",
        "m_freigegeben": "Die Figur ist für andere Marken freigegeben.",
        "m_zurueckgenommen": "Die Freigabe ist zurückgenommen. Andere Marken, die die Figur gewählt hatten, sehen "
                             "einen Hinweis; ihre Videos laufen ohne Figur.",
        "m_geloescht": "Die Figur ist gelöscht.",
        "m_verworfen": "Der Vorschlag ist verworfen.",
        "zurueck": "Zurück zum Video-Setup",
        # Person als Figur (Plan 2026-12-24-avatar-lippen, Aufgabe 3)
        "figur_person": "{name} (eigene Person)",
        "p_titel": "Neue Person als Figur",
        "p_hinweis": f"Ein kurzer Clip der Person, MP4 oder MOV, bis {PERSON_MB} MB. Eine Person gilt nur für diese "
                     "Marke und lässt sich nicht für andere Marken freigeben. Videos mit ihr tragen das Kennzeichen "
                     "„KI-generiert“.",
        "p_name": "Name der Figur",
        "p_person": "Name der Person",
        "p_clip": "Clip (MP4 oder MOV)",
        "p_ausschnitt": "Welcher Teil des Clips",
        "a_anfang": "Anfang", "a_mitte": "Mitte", "a_ende": "Ende",
        "p_einwilligung": "Einwilligung",
        "e_eigene": "Das bin ich selbst.",
        "e_schriftlich": "Die Person hat schriftlich eingewilligt.",
        "p_bestaetigt": "Ich bestätige: Diese Person hat der Nutzung ihres Bildes für KI-erzeugte Videos zugestimmt.",
        "m_person_neu": "Die Person ist als Figur angelegt. Sie gilt nur für diese Marke.",
        "l_person": "Person: {person}",
        "l_eigene": "Eigene Einwilligung am {datum}",
        "l_schriftlich": "Schriftliche Einwilligung am {datum}",
        "widerrufen": "Einwilligung widerrufen und löschen",
        "videos_bleiben": "Fertige Videos mit dieser Person bleiben bestehen. Videos, die gerade in Arbeit sind, "
                          "behalten die schon gebauten Szenen mit der Person und werden damit fertig. Wer das nicht "
                          "will, verwirft solche Videos vorher.",
        "m_widerrufen_anderswo": "Die Einwilligung ist widerrufen und der Eintrag ist gelöscht. Der hochgeladene Clip "
                                 "liegt aber nicht an diesem Zugang und muss am anderen Zugang gelöscht werden. Bitte "
                                 "gib dem Betreiber Bescheid.",
        "m_widerrufen_blieb": "Die Einwilligung ist widerrufen und der Eintrag ist gelöscht. Der hochgeladene Clip "
                              "liegt aber noch an diesem Zugang: Er ließ sich nicht entfernen. Bitte versuche es "
                              "noch einmal oder lass ihn von Hand entfernen (Betreiber).",
        "f_person_zu_gross": f"Der Clip ist zu groß. Erlaubt sind bis zu {PERSON_MB} MB. Hochgeladen wurde nichts.",
        "f_firma": "Die Marke wurde inzwischen gewechselt. Bitte die Seite neu laden und noch einmal versuchen. "
                   "Geändert wurde nichts.",
        "f_bestaetigen": "Bitte bestätige das Löschen mit dem Kästchen. Gelöscht wurde nichts.",
        "f_vorschlag_weg": "Diesen Vorschlag gibt es nicht mehr offen. Bitte die Seite neu laden.",
        "f_zu_gross": "Das ist zu viel auf einmal. Erlaubt sind drei Bilder mit je bis zu 4 MB. Hochgeladen wurde "
                      "nichts.",
        "f_kaputt": "Das Hochladen kam nicht vollständig an. Hochgeladen wurde nichts. Bitte versuche es noch einmal.",
        # Ablehnungen der API: deutsch genau ihr Satz (die Konstanten aus api/video_setup.py, die Saetze aus 117)
        "g_leer": video_setup.FIGUR_LEER,
        "g_anzahl": video_setup.FIGUR_ANZAHL,
        "g_name": video_setup.FIGUR_NAME,
        "g_kein_bild": video_setup.FIGUR_KEIN_BILD,
        "g_kaputt": video_setup.FIGUR_KAPUTT,
        "g_zu_gross": video_setup.FIGUR_ZU_GROSS,
        "g_zu_breit": video_setup.FIGUR_ZU_BREIT,
        "g_nicht_quadratisch": video_setup.FIGUR_NICHT_QUADRATISCH,
        "g_ungleich": video_setup.FIGUR_UNGLEICH,
        "g_kennung": video_setup.FIGUR_KENNUNG,
        "g_vergeben": video_setup.FIGUR_VERGEBEN,
        "g_angaben": video_setup.FIGUR_ANGABEN,
        "g_ablage": video_setup.FIGUR_ABLAGE,
        "g_vorschlag": video_setup.VORSCHLAG_UNBEKANNT,
        "g_nicht_waehlbar": video_setup.FIGUR_NICHT_WAEHLBAR,
        "g_p_leer": video_setup.PERSON_LEER,
        "g_p_zu_gross": video_setup.PERSON_ZU_GROSS,
        "g_p_kein_video": video_setup.PERSON_KEIN_VIDEO,
        "g_p_name": video_setup.PERSON_NAME,
        "g_p_einwilligung": video_setup.PERSON_EINWILLIGUNG,
        "g_p_ausschnitt": video_setup.PERSON_AUSSCHNITT,
        "g_foliensatz": "Video-Setup: Unbekannter Foliensatz.",
        "g_entweder": "Video-Setup: Entweder eine Figur oder ohne Figur.",
        "g_stimme": "Video-Setup: Unbekannte Stimme.",
        "g_marke": "Unbekannte oder inaktive Marke",
        "g_nicht_eigen": "Figuren: Unbekannte Figur oder nicht die eigene.",
        "g_haus": "Figuren: Eine Figur des Hauses lässt sich nicht löschen.",
        "g_figuren_max": "Figuren: Höchstens 20 eigene Figuren je Marke.",
        "g_nicht_erreichbar": pult._NICHT_ERREICHBAR,
    },
    "en": {
        "titel": "Video",
        "wozu": "Set the slide set, figure and voice used for this brand's videos.",
        "nicht_eingerichtet": "The video setup is not set up on this version yet.",
        "nicht_lesbar": "The video setup cannot be read right now. Please reload later.",
        "foliensatz": "Slide set",
        "f_vorgabe": "as the computer sets it",
        "f_standard": "Plain",
        "f_erklaer": "Explainer frame with figure",
        "skill_werkbank": "The workbench only builds with the two house slide sets. If a skill is chosen, the "
                          "workbench uses the computer default.",
        "format_erklaervideo": "Explainer video", "format_reel": "Reel", "format_podcast": "Podcast",
        "figur": "Figure",
        "figur_vorgabe": "computer default",
        "figur_keine": "no figure",
        "figur_eigene": "{name} (own)",
        "figur_freigegeben": "{name} – shared",
        "stimme": "Voice",
        "stimme_profil": "as in the brand profile",
        "stimme_nicht_gemeldet": "{name} (not reported)",
        "hoerproben": "Voice samples",
        "probe": "Voice sample: {name}",
        "keine_stimmen": "The computer has not reported any voices yet.",
        "speichern": "Save",
        "ordner_titel": "Folders",
        "ordner_wer": "Folders are assigned by the operator.",
        "ordner_keiner": "No folder has been assigned to this brand yet.",
        "bild_ordner": "Images from: {namen}",
        "code_ordner": "Code from: {namen}",
        "ordner_leer": "none",
        "h_figur_nicht_mehr_erlaubt": "The chosen figure is no longer shared. Videos run without a figure until "
                                      "another one is chosen.",
        "h_foliensatz_nicht_gemeldet": "The computer no longer reports the chosen slide set. Videos use the computer "
                                       "default until it is reported again or another one is chosen.",
        "h_skill_nicht_gemeldet": "The computer no longer reports one of this brand's default skills. Videos of that "
                                  "format use the default until it is reported again.",
        "h_stimme_nicht_gemeldet": "The chosen voice is no longer in the account. Videos wait until another one is "
                                   "chosen.",
        "figuren_titel": "Figures of this brand",
        "figuren_leer": "This brand has no figures of its own yet.",
        "schild": "Label: {schild}",
        "ohne_schild": "no label",
        "freigabe": "Shared with other brands",
        "gewaehlt_1": "chosen by 1 other brand",
        "gewaehlt_n": "chosen by {n} other brands",
        "loeschen_ja": "Yes, delete",
        "loeschen": "Delete",
        "vorschlaege_titel": "Suggestions from the agent",
        "v_wozu": "Purpose: {text}",
        "v_preis": "Price: {text}",
        "verwerfen": "Discard",
        "neu_titel": "Upload a new figure",
        "neu_hinweis": "One image (only “mouth closed”) or three images: mouth closed, half open and open. PNG or JPG, "
                       "square, up to 4 MB per image. A new figure is for this brand only at first.",
        "n_name": "Name",
        "n_zu": "Mouth closed",
        "n_halb": "Mouth half open (optional)",
        "n_offen": "Mouth open (optional)",
        "hochladen": "Upload",
        "m_gespeichert": "The video setup is saved.",
        "m_figur_neu": "The figure is uploaded. Other brands only see it once you share it.",
        "m_freigegeben": "The figure is shared with other brands.",
        "m_zurueckgenommen": "Sharing is withdrawn. Other brands that had chosen the figure see a notice; their "
                             "videos run without a figure.",
        "m_geloescht": "The figure is deleted.",
        "m_verworfen": "The suggestion is discarded.",
        "zurueck": "Back to the video setup",
        "figur_person": "{name} (own person)",
        "p_titel": "Add a person as a figure",
        "p_hinweis": f"A short clip of the person, MP4 or MOV, up to {PERSON_MB} MB. A person is for this brand only "
                     "and cannot be shared with other brands. Videos with them carry the label “KI-generiert” "
                     "(AI-generated).",
        "p_name": "Figure name",
        "p_person": "Name of the person",
        "p_clip": "Clip (MP4 or MOV)",
        "p_ausschnitt": "Which part of the clip",
        "a_anfang": "Beginning", "a_mitte": "Middle", "a_ende": "End",
        "p_einwilligung": "Consent",
        "e_eigene": "This is me.",
        "e_schriftlich": "The person has given written consent.",
        "p_bestaetigt": "I confirm: this person has agreed to the use of their image for AI-generated videos.",
        "m_person_neu": "The person is added as a figure. It is for this brand only.",
        "l_person": "Person: {person}",
        "l_eigene": "Own consent on {datum}",
        "l_schriftlich": "Written consent on {datum}",
        "widerrufen": "Withdraw consent and delete",
        "videos_bleiben": "Finished videos with this person stay as they are. Videos still in progress keep the "
                          "scenes already built with the person and are finished with them. If you do not want that, "
                          "discard such videos first.",
        "m_widerrufen_anderswo": "The consent is withdrawn and the entry is deleted. The uploaded clip, however, is "
                                 "not stored at this access point and must be deleted at the other one. Please let "
                                 "the operator know.",
        "m_widerrufen_blieb": "The consent is withdrawn and the entry is deleted. The uploaded clip, however, is "
                              "still stored at this access point: it could not be removed. Please try again or have "
                              "it removed by hand (operator).",
        "f_person_zu_gross": f"The clip is too large. Up to {PERSON_MB} MB is allowed. Nothing was uploaded.",
        "f_firma": "The brand was switched in the meantime. Please reload the page and try again. Nothing was "
                   "changed.",
        "f_bestaetigen": "Please confirm the deletion with the box. Nothing was deleted.",
        "f_vorschlag_weg": "This suggestion is no longer open. Please reload the page.",
        "f_zu_gross": "That is too much at once. Three images of up to 4 MB each are allowed. Nothing was uploaded.",
        "f_kaputt": "The upload did not arrive completely. Nothing was uploaded. Please try again.",
        "g_leer": "Figures: An image is empty.",
        "g_anzahl": "Figures: One image or three images (closed, half open, open).",
        "g_name": "Figures: The name needs 1 to 60 characters.",
        "g_kein_bild": "Figures: Only PNG or JPG.",
        "g_kaputt": "Figures: An image is damaged.",
        "g_zu_gross": "Figures: An image is larger than 4 MB.",
        "g_zu_breit": "Figures: An image is wider or taller than 4096 pixels.",
        "g_nicht_quadratisch": "Figures: The images must be square.",
        "g_ungleich": "Figures: The three images must be the same size.",
        "g_kennung": "Figures: Invalid identifier.",
        "g_vergeben": "Figures: This identifier is already taken.",
        "g_angaben": "Figures: Invalid details.",
        "g_ablage": "Figures: The store for figures is not ready.",
        "g_vorschlag": "Figures: Unknown suggestion.",
        "g_nicht_waehlbar": "Video setup: This figure cannot be chosen for the brand.",
        "g_p_leer": "Figures: The clip is empty.",
        "g_p_zu_gross": "Figures: The clip is larger than 48 MB.",
        "g_p_kein_video": "Figures: Only MP4 or MOV.",
        "g_p_name": "Figures: The name of the person needs 1 to 80 characters.",
        "g_p_einwilligung": "Figures: Without confirmed consent, no person is saved.",
        "g_p_ausschnitt": "Figures: Unknown part of the clip.",
        "g_foliensatz": "Video setup: Unknown slide set.",
        "g_entweder": "Video setup: Either a figure or no figure.",
        "g_stimme": "Video setup: Unknown voice.",
        "g_marke": "Unknown or inactive brand",
        "g_nicht_eigen": "Figures: Unknown figure, or not one of this brand's own.",
        "g_haus": "Figures: A house figure cannot be deleted.",
        "g_figuren_max": "Figures: At most 20 own figures per brand.",
        "g_nicht_erreichbar": "The marketing database cannot be reached.",
    },
}


def tx(s: str, schluessel: str, **werte) -> str:
    """Text dieses Moduls ohne Kontext (POST-Wege), wie marke_unterlagen.tx."""
    return sprache.text(TEXTE, s, schluessel, **werte)


def grund(s: str, satz: str) -> str:
    """Ablehnungssatz der API in der Sprache der Seite (deutsch bleibt er, wie er ist); ein unbekannter Satz bleibt
    ebenso, wie er ist."""
    schluessel = next((k for k, w in TEXTE["de"].items() if k.startswith("g_") and w == satz), None)
    return tx(s, schluessel) if schluessel else satz


def setup_lesen(mandant: str) -> dict:
    """Das Setup der Marke fuer die Seite (video_setup.lesen): {setup, figuren, auswahl, eingerichtet}; mit 117 dazu
    personen (gibt es 121? video_setup.personen_eingerichtet; jeder Fehler heisst nein)."""
    stand = video_setup.lesen(mandant)
    if isinstance(stand, dict) and stand.get("eingerichtet") is True:
        try:
            stand["personen"] = video_setup.personen_eingerichtet() is True
        except Exception:  # noqa: BLE001 - die Seite bleibt, nur ohne Formular fuer Personen
            stand["personen"] = False
    return stand


def _dict(wert) -> dict:
    return wert if isinstance(wert, dict) else {}


def _liste(wert) -> list[dict]:
    return [x for x in wert if isinstance(x, dict)] if isinstance(wert, list) else []


def _text(wert) -> str:
    return wert if isinstance(wert, str) else ""


def _adresse(meldung: str) -> str:
    """Zurueck in den Abschnitt; die Meldung ist eines der festen Kennworte, nie etwas aus der Anfrage."""
    return f"{marke.SEITE}?{urllib.parse.urlencode([(ANKER, meldung)])}#{ANKER}"


def _zurueck(s: str) -> tuple[str, str]:
    return f"{marke.SEITE}#{ANKER}", tx(s, "zurueck")


def _abgelehnt(s: str, text: str, status: int = 422) -> Response:
    if status == 422:
        return huelle.abgelehnt(s, text, ziel=_zurueck(s))
    return huelle.fehlerseite(s, status, huelle.t(s, "f_eingabe_titel"), text, ziel=_zurueck(s))


def _absage(s: str, f: HTTPException) -> Response:
    """Ablehnung der API: unter 500 die Seite mit ihrem Satz (422); sonst 503 ohne ihren Text (nur der Satz der
    Ablage fuer Figuren ist einer fuer die Seite)."""
    detail = f.detail if isinstance(f.detail, str) else ""
    if f.status_code < 500:
        return _abgelehnt(s, grund(s, detail))
    text = grund(s, detail) if detail == video_setup.FIGUR_ABLAGE else huelle.t(s, "f_erreichbar_text")
    return huelle.fehlerseite(s, 503, huelle.t(s, "f_erreichbar_titel"), text, ziel=_zurueck(s))


# --- Hoerprobe ---------------------------------------------------------------------------------------------------

def probe_adresse(firma: str, kennung: str, jetzt: float | None = None) -> str | None:
    """Signierte Adresse der Hoerprobe einer Stimme des Kontos (wie medien.adresse, eigener Zweck); None bei
    ungueltiger Kennung oder ohne Schluessel. bis ist auf PROBE_FENSTER_S abgerundet."""
    if not medienablage.firma_ok(firma) or not video_setup.STIMME_MUSTER.fullmatch(kennung):
        return None
    ende = int(jetzt if jetzt is not None else time.time()) + medien.GUELTIG_S
    bis = str(ende - ende % PROBE_FENSTER_S)
    sig = medien._signatur(firma, kennung, bis, _PROBE_ZWECK)
    if not sig:
        return None
    return f"{WEG}/stimmprobe/{kennung}?" + urllib.parse.urlencode({"firma": firma, "bis": bis, "sig": sig})


def _nein(status: int) -> Response:
    return Response(status_code=status, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


async def stimmprobe(request: Request) -> Response:
    """GET /oberflaeche/marke/video/stimmprobe/{kennung}?firma=&bis=&sig= (ohne Bearer: die Signatur ist die
    Berechtigung). Reicht durch, was video_setup.stimmprobe_holen holt; jede Abweichung ohne Text."""
    kennung = str(request.path_params.get("kennung", ""))
    q = request.query_params
    firma = q.get("firma", "")
    if not video_setup.STIMME_MUSTER.fullmatch(kennung) or not medienablage.firma_ok(firma):
        return _nein(404)
    if not medien.signatur_ok(firma, kennung, q.get("bis", ""), q.get("sig", ""), zweck=_PROBE_ZWECK):
        return _nein(403)
    try:
        ton, typ = await run_in_threadpool(video_setup.stimmprobe_holen, kennung)
    except HTTPException as f:
        return _nein(404 if f.status_code < 500 else 503)
    return Response(ton, media_type=typ, headers={
        "Cache-Control": PROBE_CACHE, "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": medien.MEDIEN_CSP, "Content-Disposition": "inline"})


# --- Anzeige -----------------------------------------------------------------------------------------------------

def _kopf(k: Kontext) -> str:
    """CSRF und die Marke, fuer die diese Seite gebaut wurde (wie marke_unterlagen._kopf ohne Einrichtung)."""
    return f'{marke.csrf_feld()}<input type="hidden" name="firma" value="{e(str(k.firma or ""))}">'


def _option(wert: str, text: str, aktuell: str) -> str:
    return f'<option value="{e(wert)}"{" selected" if wert == aktuell else ""}>{e(text)}</option>'


def _meldung(k: Kontext) -> str:
    code = k.request.query_params.get(ANKER)
    if code not in MELDUNGEN:
        return ""
    klasse = "fehler" if code in WARNUNGEN else "erfolg"
    return f'<p class="{klasse}">{e(k.t(TEXTE, "m_" + code))}</p>'


def _hinweise(k: Kontext, setup: dict) -> str:
    roh = setup.get("hinweise")
    da = set(roh) if isinstance(roh, list) else set()
    return "".join(f'<p class="fehler">{e(k.t(TEXTE, "h_" + h))}</p>' for h in HINWEISE if h in da)


def _foliensatz(k: Kontext, setup: dict, auswahl: dict) -> str:
    """Auswahl: Vorgabe des Rechners, die beiden des Hauses, dann die gemeldeten Skills (Name, Format, wozu)."""
    aktuell = _text(setup.get("foliensatz"))
    optionen = [_option("", k.t(TEXTE, "f_vorgabe"), aktuell)]
    optionen += [_option(n, k.t(TEXTE, "f_" + n), aktuell) for n in video_setup.HAUS_FOLIENSAETZE]
    skills = [f for f in _liste(auswahl.get("foliensaetze"))
              if _text(f.get("name")) and f["name"] not in video_setup.HAUS_FOLIENSAETZE]
    for f in skills:
        fmt = _text(f.get("format"))
        teile = [f["name"], k.t(TEXTE, "format_" + fmt) if fmt in video_setup.FORMATE else fmt,
                 _text(f.get("fuehrt_zu"))]
        optionen.append(_option(f["name"], " · ".join(t for t in teile if t), aktuell))
    satz = f'<p class="meta">{e(k.t(TEXTE, "skill_werkbank"))}</p>' if skills else ""
    return (f'<label><span>{e(k.t(TEXTE, "foliensatz"))}</span> <select name="foliensatz">{"".join(optionen)}'
            f'</select></label>{satz}')


def _person(f: dict) -> bool:
    return f.get("art") == "person"


def _figur(k: Kontext, setup: dict, figuren: dict) -> str:
    """Auswahl: Vorgabe des Rechners, keine, die eigenen (eine Person als solche benannt), die waehlbaren fremden (nur
    "freigegeben", nie wessen; eine Person steht dort nie, die Datenbank gibt sie nicht frei)."""
    gewaehlt = _dict(setup.get("figur"))
    aktuell = OHNE if setup.get("ohne_figur") is True else _text(gewaehlt.get("kennung"))
    optionen = [_option("", k.t(TEXTE, "figur_vorgabe"), aktuell), _option(OHNE, k.t(TEXTE, "figur_keine"), aktuell)]
    for gruppe, schluessel in (("eigene", "figur_eigene"), ("waehlbar", "figur_freigegeben")):
        optionen += [_option(f["kennung"], k.t(TEXTE, "figur_person" if gruppe == "eigene" and _person(f)
                                               else schluessel, name=_text(f.get("name")) or f["kennung"]), aktuell)
                     for f in _liste(figuren.get(gruppe)) if _text(f.get("kennung"))]
    return (f'<label><span>{e(k.t(TEXTE, "figur"))}</span> <select name="figur">{"".join(optionen)}</select>'
            f'</label>')


def _stimme(k: Kontext, setup: dict, auswahl: dict) -> str:
    """Feld wie _foliensatz und _figur (Beschriftung und Auswahlliste): wie im Markenprofil, dann jede gemeldete Stimme
    des Kontos (konto:<kennung>) mit Name, Art und Sprache; eine doppelt gemeldete Kennung nur mit ihrem ersten
    Eintrag. Steht im Setup eine Stimme, die die Liste nicht kennt (ein Name aus dem Startskript), bleibt sie als
    eigene Option gewaehlt: Speichern behaelt sie; ihr Text ist der gespeicherte Wert mit dem Zusatz
    stimme_nicht_gemeldet, damit niemand sie fuer eine gemeldete haelt. Darunter in einem <details> je Stimme mit
    Hoerprobe Name und <audio> (ohne eine einzige Hoerprobe kein <details>), ohne gemeldete Stimmen der Satz
    keine_stimmen. Ohne Skript."""
    aktuell = _text(setup.get("stimme"))
    erste: dict[str, dict] = {}                     # je Kennung nur der erste Eintrag: nie zwei Optionen gewaehlt
    for s in _liste(auswahl.get("stimmen")):
        if video_setup.STIMME_MUSTER.fullmatch(_text(s.get("kennung"))):
            erste.setdefault(s["kennung"], s)
    stimmen = list(erste.values())
    optionen = [_option("", k.t(TEXTE, "stimme_profil"), aktuell)]
    if aktuell and aktuell not in {"konto:" + s["kennung"] for s in stimmen}:
        optionen.append(_option(aktuell, k.t(TEXTE, "stimme_nicht_gemeldet", name=aktuell), aktuell))
    zeilen = []
    for s in stimmen:
        name = _text(s.get("name")) or s["kennung"]
        beschriftung = " · ".join(t for t in (name, _text(s.get("art")), _text(s.get("sprache"))) if t)
        optionen.append(_option("konto:" + s["kennung"], beschriftung, aktuell))
        src = probe_adresse(str(k.firma or ""), s["kennung"]) if s.get("hoerprobe") is True else None
        if src:
            zeilen.append(f'<li><span>{e(name)}</span> <audio controls preload="none" src="{e(src)}" '
                          f'aria-label="{e(k.t(TEXTE, "probe", name=name))}"></audio></li>')
    teile = [f'<label><span>{e(k.t(TEXTE, "stimme"))}</span> <select name="stimme">{"".join(optionen)}</select>'
             f'</label>']
    if zeilen:
        teile.append(f'<details class="aufklapp"><summary>{e(k.t(TEXTE, "hoerproben"))}</summary>'
                     f'<ul class="stimmen">{"".join(zeilen)}</ul></details>')
    if not stimmen:
        teile.append(f'<p class="leer">{e(k.t(TEXTE, "keine_stimmen"))}</p>')
    return "".join(teile)


def _setup_formular(k: Kontext, kopf: str, stand: dict) -> str:
    setup, auswahl = _dict(stand.get("setup")), _dict(stand.get("auswahl"))
    return (f'<form method="post" action="{WEG}" class="editor">{kopf}'
            f'{_foliensatz(k, setup, auswahl)}{_figur(k, setup, _dict(stand.get("figuren")))}'
            f'{_stimme(k, setup, auswahl)}'
            f'<p class="knoepfe"><button type="submit">{e(k.t(TEXTE, "speichern"))}</button></p></form>')


def _ordner(k: Kontext, setup: dict) -> str:
    """Die zugeteilten Ordner, nur als Text: zuteilen kann nur der Betreiber."""
    listen = {}
    for art in ("bild_ordner", "code_ordner"):
        roh = setup.get(art)
        listen[art] = [n for n in roh if isinstance(n, str) and n] if isinstance(roh, list) else []
    teile = [f'<h3>{e(k.t(TEXTE, "ordner_titel"))}</h3>', f'<p class="meta">{e(k.t(TEXTE, "ordner_wer"))}</p>']
    if not any(listen.values()):
        teile.append(f'<p class="leer">{e(k.t(TEXTE, "ordner_keiner"))}</p>')
        return "".join(teile)
    for art, namen in listen.items():
        text = ", ".join(namen) or k.t(TEXTE, "ordner_leer")
        teile.append(f'<p class="meta">{e(k.t(TEXTE, art, namen=text))}</p>')
    return "".join(teile)


def _formular(k: Kontext, kopf: str, ziel: str, felder: str, knopf: str) -> str:
    return (f'<form method="post" action="{ziel}" class="anlegen">{kopf}{felder}'
            f'<button type="submit" class="leise">{e(k.t(TEXTE, knopf))}</button></form>')


def _eigene_figur(k: Kontext, kopf: str, f: dict) -> str:
    """Eine eigene Figur: Name, Schild, Zahl der anderen Marken (wenn freigegeben oder gewaehlt), Freigabe-Schalter
    (angehakt + Speichern) und Loeschen mit Bestaetigungs-Kaestchen (nur hochgeladene; die des Hauses nicht). Eine
    Person zeigt _eigene_person."""
    if _person(f):
        return _eigene_person(k, kopf, f)
    kennung = f["kennung"]
    schild = _text(f.get("schild"))
    teile = [k.t(TEXTE, "schild", schild=schild) if schild else k.t(TEXTE, "ohne_schild")]
    n = f.get("gewaehlt_von")
    n = n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 0
    freigegeben = f.get("freigegeben") is True
    if freigegeben or n > 0:
        teile.append(k.t(TEXTE, "gewaehlt_1") if n == 1 else k.t(TEXTE, "gewaehlt_n", n=n))
    feld = f'<input type="hidden" name="kennung" value="{e(kennung)}">'
    an = " checked" if freigegeben else ""
    aktionen = [_formular(k, kopf, f"{WEG}/figur/freigabe",
                          f'{feld}<label><input type="checkbox" name="freigegeben" value="an"{an}> '
                          f'{e(k.t(TEXTE, "freigabe"))}</label> ', "speichern")]
    if f.get("quelle") == "ablage":
        aktionen.append(_formular(k, kopf, f"{WEG}/figur/loeschen",
                                  f'{feld}<label><input type="checkbox" name="bestaetigt" value="an" required> '
                                  f'{e(k.t(TEXTE, "loeschen_ja"))}</label> ', "loeschen"))
    return (f'<li class="figur"><p class="titel">{e(_text(f.get("name")) or kennung)}</p>'
            f'<p class="meta">{e(" · ".join(teile))}</p><div class="marke-aktionen">{"".join(aktionen)}</div></li>')


def _eigene_person(k: Kontext, kopf: str, f: dict) -> str:
    """Eine eigene Person: Name der Figur, Schild, Name der Person, Art und Tag der Einwilligung. Kein Schalter zur
    Freigabe (eine Person wird nie freigegeben); Loeschen heisst hier Widerrufen, ueber dieselbe Route wie bei den
    Bildern (mit dem Feld art=person, damit die Route sagen kann, wo der Clip liegt), mit dem Satz, was mit fertigen
    Videos und Videos in Arbeit geschieht."""
    kennung = f["kennung"]
    schild = _text(f.get("schild"))
    teile = [k.t(TEXTE, "schild", schild=schild) if schild else k.t(TEXTE, "ohne_schild"),
             k.t(TEXTE, "l_person", person=_text(f.get("person")))]
    art = f.get("einwilligung_art")
    if art in video_setup.PERSON_ARTEN:
        teile.append(k.t(TEXTE, "l_" + art, datum=k.datum(f.get("einwilligung_am"))))
    feld = (f'<input type="hidden" name="kennung" value="{e(kennung)}">'
            '<input type="hidden" name="art" value="person">')
    widerrufen = _formular(k, kopf, f"{WEG}/figur/loeschen",
                           f'{feld}<label><input type="checkbox" name="bestaetigt" value="an" required> '
                           f'{e(k.t(TEXTE, "loeschen_ja"))}</label> ', "widerrufen")
    return (f'<li class="figur"><p class="titel">{e(_text(f.get("name")) or kennung)}</p>'
            f'<p class="meta">{e(" · ".join(teile))}</p><div class="marke-aktionen">{widerrufen}'
            f'<p class="meta">{e(k.t(TEXTE, "videos_bleiben"))}</p></div></li>')


def _vorschlag(k: Kontext, kopf: str, v: dict) -> str:
    teile = [k.t(TEXTE, schluessel, text=_text(v.get(feld)))
             for feld, schluessel in (("wozu", "v_wozu"), ("preis_hinweis", "v_preis")) if _text(v.get(feld))]
    meta = f'<p class="meta">{e(" · ".join(teile))}</p>' if teile else ""
    knopf = _formular(k, kopf, f"{WEG}/vorschlag", f'<input type="hidden" name="id" value="{e(str(v["id"]))}">',
                      "verwerfen")
    return (f'<li class="vorschlag"><p class="titel">{e(_text(v.get("beschreibung")))}</p>{meta}'
            f'<div class="marke-aktionen">{knopf}</div></li>')


def _figuren(k: Kontext, kopf: str, figuren: dict) -> str:
    """"Figuren dieser Marke": die eigenen, dann die offenen Vorschlaege des Agenten."""
    eigene = [f for f in _liste(figuren.get("eigene")) if _text(f.get("kennung"))]
    teile = [f'<h3>{e(k.t(TEXTE, "figuren_titel"))}</h3>']
    if eigene:
        teile.append(f'<ul class="unterlagen-liste">{"".join(_eigene_figur(k, kopf, f) for f in eigene)}</ul>')
    else:
        teile.append(f'<p class="leer">{e(k.t(TEXTE, "figuren_leer"))}</p>')
    vorschlaege = [v for v in _liste(figuren.get("vorschlaege")) if v.get("id")]
    if vorschlaege:
        teile.append(f'<h3>{e(k.t(TEXTE, "vorschlaege_titel"))}</h3>'
                     f'<ul class="unterlagen-liste">{"".join(_vorschlag(k, kopf, v) for v in vorschlaege)}</ul>')
    return "".join(teile)


def _hochladen_formular(k: Kontext, kopf: str) -> str:
    """Neue Figur: Name und ein Bild ("zu") oder drei (zu, halb, offen)."""
    dateien = "".join(
        f'<label><span>{e(k.t(TEXTE, "n_" + teil))}</span> <input type="file" name="{teil}" '
        f'accept="{FIGUR_ANNEHMEN}"{" required" if teil == "zu" else ""}></label>'
        for teil in video_setup.FIGUR_BILDER)
    return (f'<h3>{e(k.t(TEXTE, "neu_titel"))}</h3>'
            f'<form method="post" action="{WEG}/figur" enctype="multipart/form-data" class="editor">{kopf}'
            f'<p class="meta">{e(k.t(TEXTE, "neu_hinweis"))}</p>'
            f'<label><span>{e(k.t(TEXTE, "n_name"))}</span> '
            f'<input type="text" name="name" maxlength="{video_setup.NAME_MAX}" required></label>{dateien}'
            f'<p class="knoepfe"><button type="submit">{e(k.t(TEXTE, "hochladen"))}</button></p></form>')


def _person_formular(k: Kontext, kopf: str) -> str:
    """Neue Person: Name der Figur, Name der Person, Clip, Ausschnitt (immer einer, vorgewaehlt mitte), Art der
    Einwilligung (keine vorgewaehlt) und das Pflicht-Kaestchen der Bestaetigung."""
    ausschnitte = "".join(_option(a, k.t(TEXTE, "a_" + a), PERSON_AUSSCHNITT_VORGABE) for a in video_setup.AUSSCHNITTE)
    arten = "".join(f'<label><input type="radio" name="einwilligung_art" value="{e(a)}" required> '
                    f'{e(k.t(TEXTE, "e_" + a))}</label>' for a in video_setup.PERSON_ARTEN)
    return (f'<h3>{e(k.t(TEXTE, "p_titel"))}</h3>'
            f'<form method="post" action="{WEG}/person" enctype="multipart/form-data" class="editor">{kopf}'
            f'<p class="meta">{e(k.t(TEXTE, "p_hinweis"))}</p>'
            f'<label><span>{e(k.t(TEXTE, "p_name"))}</span> '
            f'<input type="text" name="name" maxlength="{video_setup.NAME_MAX}" required></label>'
            f'<label><span>{e(k.t(TEXTE, "p_person"))}</span> '
            f'<input type="text" name="person" maxlength="{video_setup.PERSON_NAME_MAX}" required></label>'
            f'<label><span>{e(k.t(TEXTE, "p_clip"))}</span> '
            f'<input type="file" name="clip" accept="{PERSON_ANNEHMEN}" required></label>'
            f'<label><span>{e(k.t(TEXTE, "p_ausschnitt"))}</span> <select name="ausschnitt">{ausschnitte}</select>'
            f'</label>'
            f'<fieldset><legend>{e(k.t(TEXTE, "p_einwilligung"))}</legend>{arten}</fieldset>'
            f'<label><input type="checkbox" name="bestaetigt" value="an" required> '
            f'{e(k.t(TEXTE, "p_bestaetigt"))}</label>'
            f'<p class="knoepfe"><button type="submit">{e(k.t(TEXTE, "hochladen"))}</button></p></form>')


async def abschnitt_html(k: Kontext) -> str:
    """Der Abschnitt fuer die gewaehlte Marke (k.firma). Fehlt 117: ein Satz ohne Formular. Nicht lesbar: ein Satz,
    die Seite bleibt (200). Das Formular fuer Personen nur, wenn es 121 gibt (stand["personen"] genau True)."""
    teile = [f'<h2>{e(k.t(TEXTE, "titel"))}</h2>', _meldung(k), f'<p class="meta">{e(k.t(TEXTE, "wozu"))}</p>']
    try:
        stand = await run_in_threadpool(setup_lesen, str(k.firma))
    except HTTPException:
        teile.append(f'<p class="fehler">{e(k.t(TEXTE, "nicht_lesbar"))}</p>')
        return _abschnitt(teile)
    if not isinstance(stand, dict) or stand.get("eingerichtet") is not True:
        teile.append(f'<p class="leer">{e(k.t(TEXTE, "nicht_eingerichtet"))}</p>')
        return _abschnitt(teile)
    kopf = _kopf(k)
    teile += [_hinweise(k, _dict(stand.get("setup"))), _setup_formular(k, kopf, stand),
              _ordner(k, _dict(stand.get("setup"))), _figuren(k, kopf, _dict(stand.get("figuren"))),
              _hochladen_formular(k, kopf)]
    if stand.get("personen") is True:
        teile.append(_person_formular(k, kopf))
    return _abschnitt(teile)


abschnitt = abschnitt_html           # Name aus dem Plan (Aufgabe 4); marke.bauen ruft wie bei den Unterlagen _html


def _abschnitt(teile: list[str]) -> str:
    return f'<section class="gruppe video" id="{ANKER}">{"".join(teile)}</section>'


# --- Formulare ---------------------------------------------------------------------------------------------------

def _marke_der_seite(s: str, form: dict, firma: str | None) -> Response | None:
    """Absage, wenn das Formular fuer eine andere Marke gezeigt wurde als die der Anfrage (wie
    marke_unterlagen._marke_der_seite). Fehlt das Feld, gilt das ebenso."""
    gezeigt = form.get("firma")
    if not isinstance(gezeigt, str) or not gezeigt or gezeigt != firma:
        return _abgelehnt(s, tx(s, "f_firma"))
    return None


async def _formular_lesen(request: Request) -> tuple[Response | None, str, dict, str]:
    """Zugang, Sprache, CSRF, Marke der Anfrage (huelle.formular_mit_firma) und die Gegenprobe des Feldes firma."""
    fehler, s, form, firma = await huelle.formular_mit_firma(request)
    if fehler is None:
        fehler = _marke_der_seite(s, form, firma)
    return fehler, s, form, str(firma or "")


def _wert(roh) -> str | None:
    return str(roh or "").strip() or None


async def speichern(request: Request) -> Response:
    """POST /oberflaeche/marke/video: Foliensatz, Figur (OHNE: ausdruecklich keine) und Stimme; leer heisst Vorgabe.
    Ordner gehen nie mit (die teilt der Betreiber zu)."""
    fehler, s, form, firma = await _formular_lesen(request)
    if fehler is not None:
        return fehler
    figur = _wert(form.get("figur"))
    werte = {"foliensatz": _wert(form.get("foliensatz")), "figur": None if figur == OHNE else figur,
             "ohne_figur": figur == OHNE, "stimme": _wert(form.get("stimme"))}
    try:
        await run_in_threadpool(video_setup.speichern, firma, werte, marke.VON)
    except HTTPException as f:
        return _absage(s, f)
    return RedirectResponse(_adresse("gespeichert"), status_code=303)


async def figur_hochladen(request: Request) -> Response:
    """POST /oberflaeche/marke/video/figur (mehrteilig): Feld name, Dateien zu, halb, offen. Nur "zu" gefuellt heisst
    ein Bild, alle drei gefuellt drei in dieser Reihenfolge; jede andere Zahl (auch zwei von drei) sagt die Seite mit
    dem Satz FIGUR_ANZAHL, ohne die API zu fragen. Gelesen wie das Hochladen der Unterlagen
    (marke_unterlagen.mehrteilig_lesen: Groesse vor dem Lesen, harte Grenze, CSRF)."""
    fehler, s, stuecke, felder = await marke_unterlagen.mehrteilig_lesen(request, FIGUR_KOERPER_MAX)
    if isinstance(fehler, Response):
        return fehler
    if fehler == marke_unterlagen.ZU_GROSS:
        return _abgelehnt(s, tx(s, "f_zu_gross"), status=413)
    if fehler == marke_unterlagen.KAPUTT:
        return _abgelehnt(s, tx(s, "f_kaputt"))
    fehler, firma = await marke_unterlagen.firma_lesen(request, s, felder)
    if fehler is None:
        fehler = _marke_der_seite(s, felder, firma)
    if fehler is not None:
        return fehler
    bilder: dict[str, bytes] = {}
    for t in stuecke:                       # ein leeres Dateifeld schickt der Browser trotzdem mit
        if t.name in video_setup.FIGUR_BILDER and t.dateiname is not None and not (t.dateiname == "" and not t.inhalt):
            bilder.setdefault(t.name, t.inhalt)
    if "zu" not in bilder or len(bilder) not in (1, len(video_setup.FIGUR_BILDER)):
        return _abgelehnt(s, grund(s, video_setup.FIGUR_ANZAHL))
    liste = [bilder["zu"]] if len(bilder) == 1 else [bilder[teil] for teil in video_setup.FIGUR_BILDER]
    try:
        await run_in_threadpool(video_setup.figur_anlegen, str(firma), felder.get("name", ""), liste, marke.VON)
    except HTTPException as f:
        return _absage(s, f)
    return RedirectResponse(_adresse("figur_neu"), status_code=303)


async def person_hochladen(request: Request) -> Response:
    """POST /oberflaeche/marke/video/person (mehrteilig): Felder name, person, einwilligung_art, bestaetigt,
    ausschnitt, Datei clip. Gelesen wie figur_hochladen (Groesse vor dem Lesen, harte Grenze PERSON_KOERPER_MAX, CSRF,
    Marke der Seite); zu gross sagt die Seite mit dem eigenen Satz f_person_zu_gross, nicht mit dem der Bilder. Ohne
    Clip sagt sie es mit dem Satz PERSON_LEER, ohne die API zu fragen. bestaetigt ist nur True, wenn das Kaestchen
    angehakt ankam (ein nicht angehaktes schickt der Browser gar nicht); was fehlt, geht leer an person_anlegen, die
    es mit ihrem Satz ablehnt. Geprueft wird dort und in der Datenbank (121)."""
    fehler, s, stuecke, felder = await marke_unterlagen.mehrteilig_lesen(request, PERSON_KOERPER_MAX)
    if isinstance(fehler, Response):
        return fehler
    if fehler == marke_unterlagen.ZU_GROSS:
        return _abgelehnt(s, tx(s, "f_person_zu_gross"), status=413)
    if fehler == marke_unterlagen.KAPUTT:
        return _abgelehnt(s, tx(s, "f_kaputt"))
    fehler, firma = await marke_unterlagen.firma_lesen(request, s, felder)
    if fehler is None:
        fehler = _marke_der_seite(s, felder, firma)
    if fehler is not None:
        return fehler
    clip = next((t.inhalt for t in stuecke if t.name == "clip" and t.dateiname is not None
                 and not (t.dateiname == "" and not t.inhalt)), None)   # leeres Dateifeld: keine Datei gewaehlt
    if clip is None:
        return _abgelehnt(s, grund(s, video_setup.PERSON_LEER))
    try:
        await run_in_threadpool(video_setup.person_anlegen, str(firma), felder.get("name", ""), clip,
                                felder.get("person", ""), felder.get("einwilligung_art", ""),
                                felder.get("bestaetigt") == "an", felder.get("ausschnitt", ""), marke.VON)
    except HTTPException as f:
        return _absage(s, f)
    return RedirectResponse(_adresse("person_neu"), status_code=303)


async def figur_freigabe(request: Request) -> Response:
    """Schalter einer eigenen Figur: angehakt (freigegeben=an) gibt frei, sonst zurueck (ein nicht angehaktes
    Kaestchen schickt der Browser gar nicht). Ob die Figur der Marke gehoert, prueft die Datenbank."""
    fehler, s, form, firma = await _formular_lesen(request)
    if fehler is not None:
        return fehler
    frei = form.get("freigegeben") == "an"
    try:
        await run_in_threadpool(video_setup.figur_freigabe, firma, str(form.get("kennung") or ""), frei, marke.VON)
    except HTTPException as f:
        return _absage(s, f)
    return RedirectResponse(_adresse("freigegeben" if frei else "zurueckgenommen"), status_code=303)


async def figur_loeschen(request: Request) -> Response:
    """Eigene Figur loeschen, nur mit angehaktem Bestaetigungs-Kaestchen. Der Widerruf einer Person (Feld art=person)
    geht ueber figur_loeschen_mit_ordner: lag ihr Clip nicht in der Ablage dieses Zugangs, sagt die Seite das
    (widerrufen_anderswo) und das Log warnt (feste Worte); lag er hier und liess sich nicht entfernen, sagt sie das
    (widerrufen_blieb; den Fehler mit Klasse loggt video_setup). Das Feld waehlt nur den Satz; geloescht wird in
    jedem Fall gleich (die Datenbank prueft Besitz und Art)."""
    fehler, s, form, firma = await _formular_lesen(request)
    if fehler is not None:
        return fehler
    if form.get("bestaetigt") != "an":
        return _abgelehnt(s, tx(s, "f_bestaetigen"))
    kennung = str(form.get("kennung") or "")
    zustand = video_setup.ORDNER_ENTFERNT
    try:
        if form.get("art") == "person":
            _, zustand = await run_in_threadpool(video_setup.figur_loeschen_mit_ordner, firma, kennung, marke.VON)
        else:
            await run_in_threadpool(video_setup.figur_loeschen, firma, kennung, marke.VON)
    except HTTPException as f:
        return _absage(s, f)
    if zustand == video_setup.ORDNER_BLIEB:
        return RedirectResponse(_adresse("widerrufen_blieb"), status_code=303)
    if zustand != video_setup.ORDNER_ENTFERNT:
        log.warning("Figuren: Einwilligung widerrufen, der Clip liegt nicht in der Ablage dieses Zugangs")
        return RedirectResponse(_adresse("widerrufen_anderswo"), status_code=303)
    return RedirectResponse(_adresse("geloescht"), status_code=303)


async def vorschlag(request: Request) -> Response:
    """Offenen Vorschlag des Agenten verwerfen (nur einen der Marke; sonst der Satz, dass es ihn nicht mehr gibt)."""
    fehler, s, form, firma = await _formular_lesen(request)
    if fehler is not None:
        return fehler
    try:
        offen = await run_in_threadpool(video_setup.vorschlag_stand, firma, str(form.get("id") or ""), "verworfen",
                                        marke.VON)
    except HTTPException as f:
        return _absage(s, f)
    if not offen:
        return _abgelehnt(s, tx(s, "f_vorschlag_weg"))
    return RedirectResponse(_adresse("verworfen"), status_code=303)
