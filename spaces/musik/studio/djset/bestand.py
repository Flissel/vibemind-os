"""Bestand: die Song-Bibliothek ausserhalb des Repos.

Ablage unter einer Wurzel:
  eingang/      Ablage fuer neue Dateien; bleibt nach der Aufnahme unveraendert
  songs/        <id>.wav (umgewandelt) und <id>.json (ein Eintrag je Song)

Drei Produktregeln erzwingt dieses Modul:
- Ein Song ohne gueltige Herkunft kommt nie hinein (pruefe_herkunft).
- Aufgenommen wird nur ueber den blossen Dateinamen aus eingang/ - nie ueber
  einen Pfad, damit nichts ausserhalb des Eingangs gelesen wird.
- Dasselbe Audio wird nie zweimal aufgenommen (Pruefsumme der Eingangsdatei).

aufnehmen() ist alles-oder-nichts: Die Umwandlung laeuft in einen
Arbeitsordner, erst danach wandern WAV und JSON nach songs/. Scheitert etwas,
bleibt songs/ unveraendert.
"""

import hashlib
import math
import os
import re
import shutil
import tempfile
import unicodedata
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError, field_validator

from djset.capture import CaptureFailed, convert
from djset.contracts import TrackMeasurements
from djset.dsp.analyze import (
    beat_times,
    lokale_raster_messen,
    measure_track,
    tempo_abschnitte,
)
from djset.dsp.trennen import Trenner
from djset.dsp.woerter import Erkenner
from djset.render.stretch import RenderToolMissing
from djset.run import slugify
from djset.songtext import (
    Textzeile,
    Wortzeit,
    text_aus_datei,
    textzeilen_bilden,
    wortteile,
    zeilen_zuordnen,
)
from djset.watch import AUDIO_SUFFIXES

Herkunft = str  # geprueft durch pruefe_herkunft

_FESTE_HERKUNFT = ("suno-eigen", "eigen-aufgenommen")
_LIZENZ_PRAEFIX = "lizenz:"
_ID_MUSTER = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_SPRACHE_MUSTER = re.compile(r"[a-z]{2,3}")
SONGTEXT_MAX = 20_000  # Zeichen; ein langer Song hat rund 3000

# Diese Felder kamen spaeter dazu und stehen nur im Eintrag, wenn sie einen
# Wert haben: ein alter Eintrag wird so unveraendert zurueckgeschrieben.
_VIDEO_FELDER = (
    "songtext", "textzeilen", "wortzeiten", "wortzeiten_quelle", "schlaege", "sprache"
)


# Deutsche Umschrift vor dem Abstreifen der Akzente: NFKD allein machte aus
# "Ü" ein "U" (und run.slugify ohne Vorarbeit liess es ganz fallen - "Über den
# Wolken" wurde "ber-den-wolken").
_UMSCHRIFT = str.maketrans(
    {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss",
     "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ẞ": "SS"}
)


def song_id_aus_titel(titel: str) -> str:
    """Die Song-ID zu einem Titel: ae/oe/ue/ss umschreiben, uebrige Akzente
    abstreifen (NFKD, ohne die kombinierenden Zeichen), dann slugify.
    "Über den Wolken" wird "ueber-den-wolken", "Café" wird "cafe"."""
    umschrieben = titel.translate(_UMSCHRIFT)
    zerlegt = unicodedata.normalize("NFKD", umschrieben)
    ohne_akzente = "".join(
        zeichen for zeichen in zerlegt if not unicodedata.combining(zeichen)
    )
    return slugify(ohne_akzente)


class BestandFehler(RuntimeError):
    """Eine Aufnahme oder Abfrage im Bestand ist nicht zulaessig."""


def pruefe_herkunft(text: str) -> str:
    """Gibt text zurueck, wenn 'suno-eigen', 'eigen-aufgenommen' oder
    'lizenz:<nichtleer>'; sonst BestandFehler."""
    if text in _FESTE_HERKUNFT:
        return text
    if text.startswith(_LIZENZ_PRAEFIX) and text[len(_LIZENZ_PRAEFIX):].strip():
        return text
    raise BestandFehler(
        f"ungueltige Herkunft {text!r}: erlaubt sind 'suno-eigen', "
        "'eigen-aufgenommen' oder 'lizenz:<Angabe>'"
    )


class Stimmen(BaseModel):
    """Die getrennten Spuren eines Songs, Dateinamen unter songs/."""

    stimme: str  # <id>.stimme.wav
    begleitung: str  # <id>.begleitung.wav
    modell: str  # womit getrennt wurde, z.B. htdemucs


class SongEintrag(BaseModel):
    id: str  # song_id_aus_titel(titel), eindeutig im Bestand
    titel: str
    datei: str  # Dateiname unter songs/, immer <id>.wav
    herkunft: str
    suno_id: str | None = None
    aufgenommen_am: date
    pruefsumme: str  # sha256 der Eingangsdatei
    messung: TrackMeasurements | None = None
    # Tempo je Abschnitt (dsp.analyze.tempo_abschnitte). None: noch nicht
    # gemessen - Eintraege von vor dieser Pruefung; set holt es nach.
    tempo_abschnitte: list[float] | None = None
    # Stimme und Begleitung als eigene Dateien (Plan 1c). None: noch nicht
    # getrennt; set holt es nach, wenn Demucs bereitsteht.
    stimmen: Stimmen | None = None
    # Grundlage fuer Musikvideos (docs/SONG-FUER-VIDEO.md). None: nicht
    # vorhanden oder noch nicht gemessen; eine leere Liste ist ein Messergebnis.
    songtext: str | None = None  # roh, mit Abschnittsmarken
    textzeilen: list[Textzeile] | None = None  # immer da, wenn songtext da ist
    wortzeiten: list[Wortzeit] | None = None
    wortzeiten_quelle: Literal["stimme", "song"] | None = None
    schlaege: list[float] | None = None  # echte Schlagzeiten in Sekunden
    sprache: str | None = None  # des Songtexts, wie "de" oder "en"

    @field_validator("herkunft")
    @classmethod
    def _herkunft_gueltig(cls, herkunft: str) -> str:
        """Die Produktregel gilt auch beim Zuruecklesen: ein von Hand
        geaenderter Eintrag mit ungueltiger Herkunft kommt nicht ins Set.
        Als ValueError, damit pydantic daraus eine ValidationError macht und
        Bestand._lies den Song in der Meldung nennt."""
        try:
            return pruefe_herkunft(herkunft)
        except BestandFehler as fehler:
            raise ValueError(str(fehler)) from fehler

    def fehlt(self) -> list[str]:
        """Was einem Musikvideo noch fehlt. Gilt fuer `song_fuer_video` und
        die Song-Notiz gleichermassen."""
        return [
            feld for feld in ("songtext", "schlaege", "wortzeiten")
            if getattr(self, feld) is None
        ]


def pruefe_sprache(sprache: object) -> str:
    if isinstance(sprache, str) and _SPRACHE_MUSTER.fullmatch(sprache):
        return sprache
    raise BestandFehler(
        f"ungueltige Sprache {sprache!r}: erwartet wird ein Kuerzel wie 'de' oder 'en'"
    )


def _textzeilen(
    songtext: str | None, wortzeiten: list[Wortzeit] | None
) -> list[Textzeile] | None:
    if songtext is None:
        return None
    return zeilen_zuordnen(textzeilen_bilden(songtext), wortzeiten or [])


def _sha256(pfad: Path) -> str:
    digest = hashlib.sha256()
    with pfad.open("rb") as strom:
        for block in iter(lambda: strom.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _schreibe_atomar(ziel: Path, text: str, newline: str | None = None) -> None:
    """Erst in eine Nachbardatei, dann os.replace - wie Run.write_text."""
    handle, temporaer = tempfile.mkstemp(
        dir=ziel.parent, prefix=f"{ziel.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline=newline) as strom:
            strom.write(text)
        os.replace(temporaer, ziel)
    except BaseException:
        Path(temporaer).unlink(missing_ok=True)
        raise


class Bestand:
    def __init__(self, wurzel: Path) -> None:
        self.wurzel = wurzel
        self.eingang = wurzel / "eingang"
        self.songs = wurzel / "songs"
        self.eingang.mkdir(parents=True, exist_ok=True)
        self.songs.mkdir(parents=True, exist_ok=True)

    def _eingangsdatei(self, dateiname: str) -> Path:
        """Prueft den Namen, bevor das Dateisystem damit in Beruehrung kommt."""
        if (
            not dateiname
            or "/" in dateiname
            or "\\" in dateiname
            or ":" in dateiname
            or dateiname in (".", "..")
        ):
            raise BestandFehler(
                f"ungueltiger Dateiname {dateiname!r}: nur ein blosser Name "
                "aus dem Eingang ist erlaubt"
            )
        pfad = self.eingang / dateiname
        if pfad.suffix.lower() not in AUDIO_SUFFIXES:
            raise BestandFehler(
                f"{dateiname}: unbekannte Endung, erlaubt sind "
                f"{', '.join(AUDIO_SUFFIXES)}"
            )
        if not pfad.is_file() or pfad.resolve().parent != self.eingang.resolve():
            raise BestandFehler(f"{dateiname} liegt nicht als Datei im Eingang")
        return pfad

    def _json(self, song_id: str) -> Path:
        if not _ID_MUSTER.fullmatch(song_id):
            raise BestandFehler(f"ungueltige Song-ID {song_id!r}")
        return self.songs / f"{song_id}.json"

    def _schreibe(self, eintrag: SongEintrag) -> None:
        """Die eine Stelle, an der ein Eintrag auf die Platte kommt; deshalb
        haengt hier auch die Song-Notiz (wirft nie, ohne Schalter aus)."""
        leer = {name for name in _VIDEO_FELDER if getattr(eintrag, name) is None}
        _schreibe_atomar(
            self._json(eintrag.id), eintrag.model_dump_json(indent=2, exclude=leer)
        )
        # Traege, weil songnotiz.py seinerseits bestand importiert (Kreisimport).
        from djset.songnotiz import notiz_nachfuehren

        notiz_nachfuehren(eintrag)

    def _aendern(self, song_id: str, **felder: object) -> SongEintrag:
        """Liest den Eintrag erst jetzt: Messen und Trennen dauern Minuten, und
        was inzwischen dazukam (etwa ein Songtext), soll stehen bleiben."""
        aktualisiert = self.hole(song_id).model_copy(update=felder)
        self._schreibe(aktualisiert)
        return aktualisiert

    def aufnehmen(
        self,
        dateiname: str,
        titel: str,
        herkunft: str,
        heute: date,
        suno_id: str | None = None,
    ) -> SongEintrag:
        quelle = self._eingangsdatei(dateiname)
        pruefe_herkunft(herkunft)
        song_id = song_id_aus_titel(titel)
        if not song_id:
            raise BestandFehler(f"aus dem Titel {titel!r} ergibt sich keine ID")

        summe = _sha256(quelle)
        for vorhanden in self.alle():
            if vorhanden.pruefsumme == summe:
                raise BestandFehler(
                    f"dasselbe Audio ist schon aufgenommen als {vorhanden.id!r}"
                )
        if self._json(song_id).exists():
            raise BestandFehler(f"die ID {song_id!r} ist im Bestand schon vergeben")

        songtext = text_aus_datei(quelle)
        if songtext is not None and (
            len(songtext) > SONGTEXT_MAX or not textzeilen_bilden(songtext)
        ):
            songtext = None
        eintrag = SongEintrag(
            id=song_id,
            titel=titel,
            datei=f"{song_id}.wav",
            herkunft=herkunft,
            suno_id=suno_id,
            aufgenommen_am=heute,
            pruefsumme=summe,
            songtext=songtext,
            textzeilen=_textzeilen(songtext, None),
        )

        arbeit = Path(tempfile.mkdtemp(dir=self.wurzel, prefix=".aufnahme-"))
        try:
            fertig = arbeit / eintrag.datei
            try:
                convert(quelle, fertig)
            except (CaptureFailed, RenderToolMissing) as fehler:
                raise BestandFehler(f"Umwandlung gescheitert: {fehler}") from fehler
            wav = self.songs / eintrag.datei
            os.replace(fertig, wav)
            try:
                self._schreibe(eintrag)
            except BaseException:
                wav.unlink(missing_ok=True)
                raise
        finally:
            shutil.rmtree(arbeit, ignore_errors=True)
        return eintrag

    def messen(self, song_id: str) -> SongEintrag:
        pfad = self.pfad(song_id)
        messung = measure_track(pfad, song_id)
        return self._aendern(
            song_id, messung=messung, tempo_abschnitte=tempo_abschnitte(pfad)
        )

    def abschnitte_messen(self, song_id: str) -> SongEintrag:
        """Nur die Tempo-Abschnitte, fuer Eintraege, die schon eine Messung
        haben - die bleibt unberuehrt."""
        return self._aendern(
            song_id, tempo_abschnitte=tempo_abschnitte(self.pfad(song_id))
        )

    def raster_messen(self, song_id: str) -> SongEintrag:
        """Nur die lokalen Raster der Mischbereiche (Fund 3), fuer Messungen
        von vorher. Der Rest der Messung bleibt unberuehrt."""
        eintrag = self.hole(song_id)
        if eintrag.messung is None:
            raise ValueError(f"{song_id} ist noch nicht gemessen")
        beats = beat_times(self.pfad(song_id))
        messung = eintrag.messung.model_copy(
            update={"lokale_raster": lokale_raster_messen(beats, eintrag.messung)}
        )
        return self._aendern(song_id, messung=messung)

    def trennen(self, song_id: str, trenner: Trenner) -> SongEintrag:
        """Legt Stimme und Begleitung neben den Song.

        Alles-oder-nichts wie aufnehmen(): getrennt wird in einen
        Arbeitsordner, erst danach wandern beide Dateien nach songs/ und der
        Eintrag wird geschrieben. Die Messung bleibt unberuehrt.
        """
        quelle = self.pfad(song_id)
        stimmen = Stimmen(
            stimme=f"{song_id}.stimme.wav",
            begleitung=f"{song_id}.begleitung.wav",
            modell=trenner.modell,
        )
        arbeit = Path(tempfile.mkdtemp(dir=self.wurzel, prefix=".trennen-"))
        ziele = [self.songs / stimmen.stimme, self.songs / stimmen.begleitung]
        try:
            entwurf = [arbeit / stimmen.stimme, arbeit / stimmen.begleitung]
            try:
                trenner.trennen(quelle, entwurf[0], entwurf[1])
            except Exception as fehler:  # noqa: BLE001 - jede Trennstoerung endet gleich
                raise BestandFehler(
                    f"Trennen von {song_id} gescheitert: {fehler}"
                ) from fehler
            try:
                for von, nach in zip(entwurf, ziele):
                    os.replace(von, nach)
                aktualisiert = self._aendern(song_id, stimmen=stimmen)
            except BaseException:
                for ziel in ziele:
                    ziel.unlink(missing_ok=True)
                raise
        finally:
            shutil.rmtree(arbeit, ignore_errors=True)
        return aktualisiert

    def stimmen_pfade(self, song_id: str) -> tuple[Path, Path] | None:
        """(Stimme, Begleitung) oder None, wenn der Song nicht getrennt ist."""
        eintrag = self.hole(song_id)
        if eintrag.stimmen is None:
            return None
        pfade = (
            self.songs / eintrag.stimmen.stimme,
            self.songs / eintrag.stimmen.begleitung,
        )
        for pfad in pfade:
            if not pfad.is_file():
                raise BestandFehler(
                    f"{pfad.name} zu {song_id!r} ist eingetragen, fehlt aber unter songs/"
                )
        return pfade

    # ------------------------------------------------ Grundlage fuer Musikvideos

    def _text_aus_eingang(self, eintrag: SongEintrag) -> str:
        """Der Tag der urspruenglichen Eingangsdatei, gefunden an ihrer
        Pruefsumme. Fuer Songs, die vor dem Textfeld aufgenommen wurden."""
        for datei in sorted(self.eingang.iterdir()):
            if (
                datei.is_file()
                and datei.suffix.lower() in AUDIO_SUFFIXES
                and _sha256(datei) == eintrag.pruefsumme
            ):
                text = text_aus_datei(datei)
                if text is None:
                    raise BestandFehler(
                        f"die Eingangsdatei zu {eintrag.id!r} hat keinen Songtext im Tag"
                    )
                return text
        raise BestandFehler(
            f"die Eingangsdatei zu {eintrag.id!r} liegt nicht mehr im Eingang, "
            "der Songtext muss mitgegeben werden"
        )

    def songtext_nachtragen(
        self, song_id: str, text: str | None = None, sprache: str | None = None
    ) -> SongEintrag:
        """Setzt den Songtext; ohne `text` aus dem Tag der Eingangsdatei.

        Vorhandene Wortzeiten werden gleich neu zugeordnet. Nennt `sprache`
        eine andere als die gemessene, fallen sie weg: in der falschen Sprache
        gehoerte Woerter taugen nichts.
        """
        eintrag = self.hole(song_id)
        if sprache is not None:
            pruefe_sprache(sprache)
        if text is None:
            text = self._text_aus_eingang(eintrag)
        if len(text) > SONGTEXT_MAX:
            raise BestandFehler(f"der Songtext ist laenger als {SONGTEXT_MAX} Zeichen")
        if not textzeilen_bilden(text):
            raise BestandFehler("der Songtext enthaelt keine einzige Textzeile")
        felder: dict[str, object] = {"songtext": text}
        wortzeiten = eintrag.wortzeiten
        if sprache is not None and sprache != eintrag.sprache:
            wortzeiten = None
            felder |= {"sprache": sprache, "wortzeiten": None, "wortzeiten_quelle": None}
        return self._aendern(
            song_id, textzeilen=_textzeilen(text, wortzeiten), **felder
        )

    def schlaege_messen(self, song_id: str) -> SongEintrag:
        """Die echten Schlagzeiten, kein festes Raster."""
        zeiten = beat_times(self.pfad(song_id))
        return self._aendern(song_id, schlaege=[round(float(z), 3) for z in zeiten])

    def woerter_messen(
        self, song_id: str, erkenner: Erkenner, sprache: str | None = None
    ) -> SongEintrag:
        """Misst die Wortzeiten an der getrennten Stimme, sonst am ganzen Song,
        und ordnet sie den Textzeilen zu. Ohne `sprache` gilt die gespeicherte."""
        sprache = sprache if sprache is not None else self.hole(song_id).sprache
        if sprache is None:
            raise BestandFehler(f"Sprache fehlt: zu {song_id!r} ist keine eingetragen")
        pruefe_sprache(sprache)
        stimmen = self.stimmen_pfade(song_id)
        quelle = stimmen[0] if stimmen is not None else self.pfad(song_id)
        try:
            gehoert = erkenner(quelle, sprache)
        except Exception as fehler:  # noqa: BLE001 - jede Erkennerstoerung endet gleich
            raise BestandFehler(
                f"Wortzeiten von {song_id} nicht gemessen: {fehler}"
            ) from fehler
        # Notensymbole sind keine Woerter, und Zeiten ohne Sinn helfen keinem.
        wortzeiten = sorted(
            (
                Wortzeit(ab=round(ab, 3), bis=round(bis, 3), wort=wort)
                for ab, bis, wort in gehoert
                if wortteile(wort) and 0 <= ab <= bis and math.isfinite(bis)
            ),
            key=lambda wort: wort.ab,
        )
        return self._aendern(
            song_id,
            sprache=sprache,
            wortzeiten=wortzeiten,
            wortzeiten_quelle="stimme" if stimmen is not None else "song",
            textzeilen=_textzeilen(self.hole(song_id).songtext, wortzeiten),
        )

    def alle(self) -> list[SongEintrag]:
        return sorted(
            (self._lies(pfad) for pfad in self.songs.glob("*.json")),
            key=lambda eintrag: eintrag.id,
        )

    def hole(self, song_id: str) -> SongEintrag:
        pfad = self._json(song_id)
        if not pfad.is_file():
            raise BestandFehler(f"kein Song {song_id!r} im Bestand")
        return self._lies(pfad)

    def pfad(self, song_id: str) -> Path:
        eintrag = self.hole(song_id)
        wav = self.songs / eintrag.datei
        if not wav.is_file():
            raise BestandFehler(f"die WAV zu {song_id!r} fehlt unter songs/")
        return wav

    def _lies(self, pfad: Path) -> SongEintrag:
        try:
            return SongEintrag.model_validate_json(pfad.read_text(encoding="utf-8"))
        except (ValidationError, ValueError) as fehler:
            raise BestandFehler(
                f"{pfad.name} ist kein gueltiger Eintrag: {fehler}"
            ) from fehler
