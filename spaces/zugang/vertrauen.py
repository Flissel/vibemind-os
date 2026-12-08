"""Vertrauen: gegen welche Wurzeln ein Dienst von VibeMind unter Windows TLS prueft.

Der Standard von Python (`ssl.create_default_context()`) laedt unter Windows zwei Speicher als
vertrauenswuerdig: ROOT (Wurzeln) und CA (Zwischenzertifikate). In CA legt Windows von sich aus Kopien
von Zwischenzertifikaten ab und laesst sie dort liegen, auch wenn sie ablaufen. OpenSSL 1.1 nimmt beim
Bau der Kette zuerst, was im eigenen Speicher liegt, und zieht so eine abgelaufene Kopie dem gueltigen
Zwischenzertifikat vor, das der Server mitschickt. Die Pruefung endet dann mit "certificate has expired",
obwohl die Kette des Servers gilt (gemessen am 30.09.2026 und am 08.12.2026). Die Kopie von Hand zu
entfernen hilft nur, bis Windows sie wieder ablegt.

`system_kontext()` liest deshalb unter Windows nur den Speicher ROOT. Ein Zwischenzertifikat gilt damit nur
noch, wenn der Server es mitschickt und es zu einer Wurzel fuehrt. Auf anderen Systemen aendert sich nichts.

Nur Standardbibliothek, damit jeder Dienst das Modul laden kann. Keine Meldung nennt ein Zertifikat.
"""
from __future__ import annotations

import logging
import ssl
import sys
import time

_log = logging.getLogger("zugang.vertrauen")

OHNE_WURZELN = "vertrauen: der Wurzelspeicher von Windows ist leer oder nicht lesbar, es gilt der Standard von Python"


def _gilt_noch(zertifikat: bytes, jetzt: float) -> bool:
    """False fuer ein Zertifikat, das sich nicht laden laesst oder abgelaufen ist.

    Eine abgelaufene Wurzel kann nichts mehr bestaetigen; liegt sie im Speicher, verstellt sie OpenSSL 1.1 nur
    den Weg zu einer gueltigen. Kennt OpenSSL zu einem ladbaren Zertifikat kein Ablaufdatum, bleibt es drin,
    wie beim Standard von Python.
    """
    probe = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:
        probe.load_verify_locations(cadata=zertifikat)
        angaben = probe.get_ca_certs()
        if not angaben:
            return True
        return ssl.cert_time_to_seconds(angaben[0]["notAfter"]) > jetzt
    except ssl.SSLError:
        return False
    except (KeyError, ValueError):
        return True


def _wurzeln_von_windows(jetzt: float) -> bytes:
    """Die Wurzeln aus ROOT, die fuer die Anmeldung eines Servers gelten und noch nicht abgelaufen sind,
    aneinandergehaengt (DER). Leer, wenn der Speicher nichts hergibt. Der Speicher CA wird nie gelesen."""
    zweck = ssl.Purpose.SERVER_AUTH.oid
    wurzeln = bytearray()
    try:
        eintraege = ssl.enum_certificates("ROOT")
    except OSError:  # auch PermissionError
        return b""
    for zertifikat, kodierung, gilt_fuer in eintraege:
        if kodierung != "x509_asn":
            continue
        if gilt_fuer is not True and zweck not in gilt_fuer:
            continue
        if _gilt_noch(zertifikat, jetzt):
            wurzeln.extend(zertifikat)
    return bytes(wurzeln)


def system_kontext() -> "ssl.SSLContext | None":
    """Der TLS-Kontext fuer https-Anfragen an andere Dienste.

    Unter Windows: wie der Standard von Python, aber nur mit den Wurzeln aus ROOT (`SSL_CERT_FILE` und
    `SSL_CERT_DIR` gelten weiter). Pruefung und Hostname sind an.

    Sonst None, und das heisst: Der Aufrufer gibt keinen Kontext an, es gilt der Standard von Python,
    unveraendert. So auch unter Windows, wenn ROOT leer oder nicht lesbar ist; dann steht eine Zeile im
    Log. Schlechter als der Standard wird es damit nie.

    Jeder Aufruf liest den Speicher neu; wer oft fragt, haelt den Kontext selbst.
    """
    if sys.platform != "win32":
        return None
    wurzeln = _wurzeln_von_windows(time.time())
    if not wurzeln:
        _log.warning(OHNE_WURZELN)
        return None
    # Mit `cadata` laedt create_default_context keinen Speicher des Systems, setzt aber alles andere wie sonst.
    kontext = ssl.create_default_context(cadata=wurzeln)
    kontext.set_default_verify_paths()
    return kontext
