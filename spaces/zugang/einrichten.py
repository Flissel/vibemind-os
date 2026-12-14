"""Befehle des Betreibers: erste Organisation mit Admin anlegen, vorhandenes Konto anhaengen.

    python -m spaces.zugang.einrichten organisation --kurzname <k> --name <n> --bereiche a,b \
        --admin-mail <mail> [--admin-konto <konto-kennung>] [--art ueber|marke]
    python -m spaces.zugang.einrichten marke <kurzname> <name>
    python -m spaces.zugang.einrichten mitglied-anhaengen --kurzname <k> --konto-kennung <uuid> \
        --mail <mail> [--admin]
    python -m spaces.zugang.einrichten einladung-neu --kurzname <k> --konto-kennung <uuid>

`--art` ist ohne Angabe `marke`. Es gibt hoechstens eine Organisation mit `--art ueber` (die
uebergeordnete). Der Kurzname einer Marke hat nur Kleinbuchstaben und Ziffern (2 bis 31 Zeichen, vorne
ein Buchstabe); der der uebergeordneten darf auch Bindestriche haben.

`marke` legt eine Marke ohne Mitglieder an, mit den Bereichen der uebergeordneten Organisation (hat
diese keine, bricht der Befehl ab). Deren
Admins arbeiten darin mit, solange die Marke die Mitarbeit nicht abschaltet.

Ohne --admin-konto entsteht ein neues Konto, und der Befehl gibt den Einladungs-Link aus (einmal,
48 Stunden). Ein vorhandenes Konto wird nur hier angehaengt, nie ueber die Verwaltungsseite: Wer
hier die Konto-Kennung nennt, hat Zugriff auf die Datenbank und weiss, wessen Konto es ist.

`einladung-neu` stellt einen Link aus, mit dem ein Mitglied sein Passwort neu setzt, auch wenn es
schon eins hat (vergessen). Die Verwaltungsseite kann das mit Absicht nicht: Ein solcher Link
uebergibt das Konto dem, der ihn oeffnet.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from typing import Callable, Sequence

from spaces.zugang import schluessel as schluessel_form
from spaces.zugang.regeln import bereich_gueltig
from spaces.zugang.speicher import ARTEN, MARKE_KURZNAME, GibtEsSchon, KurznameUngueltig, Org, Speicher
from spaces.zugang.supabase_auth import KontoGibtEsSchon, SupabaseAuth

_KURZNAME = re.compile(r"[a-z][a-z0-9-]{1,62}")
MARKE_UNGUELTIG = ("Ungueltiger Kurzname fuer eine Marke (klein, Buchstaben und Ziffern, ohne Bindestrich,"
                   " 2 bis 31 Zeichen, vorne ein Buchstabe)")
_KENNUNG = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_MAIL = re.compile(r"[^\s@\x00-\x1f\x7f]{1,64}@[^\s@\x00-\x1f\x7f]{1,255}")
_STEUERZEICHEN = re.compile(r"[\x00-\x1f\x7f]")
EINLADUNG_GILT_SEKUNDEN = 48 * 3600


class Abbruch(Exception):
    """Der Befehl aendert nichts und sagt, warum."""


def _pruefen(kurzname: str, mail: str, bereiche: Sequence[str] = (), konto: str | None = None) -> None:
    if not _KURZNAME.fullmatch(kurzname or ""):
        raise Abbruch("Ungueltiger Kurzname (klein, Buchstaben, Ziffern, Bindestrich, 2 bis 63 Zeichen)")
    if not _MAIL.fullmatch(mail or ""):
        raise Abbruch("Das ist keine Mail-Adresse")
    for bereich in bereiche:
        if not bereich_gueltig(bereich):
            raise Abbruch(f"Ungueltige Bereichs-Kennung: {bereich}")
    if konto is not None and not _KENNUNG.fullmatch(konto):
        raise Abbruch("Das ist keine Konto-Kennung")


def _name_pruefen(name: str) -> None:
    if not name.strip() or _STEUERZEICHEN.search(name) or len(name.strip()) > 200:
        raise Abbruch("Der Name fehlt oder ist ungueltig (1 bis 200 Zeichen, keine Steuerzeichen)")


def organisation_einrichten(speicher: Speicher, auth: SupabaseAuth, oeffentliche_adresse: str, kurzname: str,
                            name: str, bereiche: Sequence[str], admin_mail: str,
                            admin_konto: str | None = None, uhr: Callable[[], float] = time.time,
                            art: str = "marke") -> str | None:
    """Legt Organisation, ihre Regel und den ersten Admin an. Liefert den Einladungs-Link oder None."""
    admin_mail = admin_mail.strip().lower()
    _pruefen(kurzname, admin_mail, bereiche, admin_konto)
    if art not in ARTEN:
        raise Abbruch("Die Art ist 'ueber' oder 'marke'")
    if art == "marke" and not MARKE_KURZNAME.fullmatch(kurzname):
        raise Abbruch(MARKE_UNGUELTIG)
    _name_pruefen(name)
    if speicher.organisation(kurzname) is not None:
        raise Abbruch("Diesen Kurznamen gibt es schon")
    if art == "ueber" and speicher.ueber_organisation() is not None:
        raise Abbruch("Es gibt schon eine uebergeordnete Organisation")
    neu_angelegt = admin_konto is None
    if neu_angelegt:
        try:
            konto = auth.konto_anlegen(admin_mail)
        except KontoGibtEsSchon:
            raise Abbruch("Zu dieser Adresse gibt es schon ein Konto. Mit --admin-konto <kennung> anhaengen.") from None
    else:
        konto = admin_konto  # type: ignore[assignment]
    org = None
    try:
        org = speicher.organisation_anlegen(kurzname, name.strip(), art)
        speicher.regel_setzen(org.id, "organization", org.id, None, sorted(set(bereiche)), "")
        speicher.mitglied_anlegen(org.id, konto, admin_mail, True, not neu_angelegt)
        if not neu_angelegt:
            # Ein vorhandenes Konto hat seinen Besitzer schon. Das gilt in jeder Organisation, in
            # der es Mitglied ist: Sonst stellte ein Admin dort noch einen Link dafuer aus.
            speicher.mitglied_aktivieren(konto)
            return None
        wert, hash_wert = schluessel_form.einladung_erzeugen()
        jetzt = uhr()
        speicher.einladung_anlegen(org.id, konto, hash_wert, jetzt + EINLADUNG_GILT_SEKUNDEN, jetzt)
        return f"{oeffentliche_adresse}/einladung#{wert}"
    except Exception as fehler:
        if org is not None:
            speicher.organisation_loeschen(org.id)
        if neu_angelegt:
            auth.konto_loeschen(konto)
        if org is None and isinstance(fehler, GibtEsSchon):
            # zwischen Pruefung und Anlegen vergeben (Kurzname oder die eine uebergeordnete)
            raise Abbruch("Diesen Kurznamen oder die uebergeordnete Organisation gibt es schon") from None
        if org is None and isinstance(fehler, KurznameUngueltig):
            raise Abbruch(MARKE_UNGUELTIG if art == "marke" else "Ungueltiger Kurzname") from None
        raise


def marke_einrichten(speicher: Speicher, kurzname: str, name: str) -> Org:
    """Legt eine Marke ohne Mitglieder an, mit den Bereichen der uebergeordneten Organisation."""
    if not MARKE_KURZNAME.fullmatch(kurzname or ""):
        raise Abbruch(MARKE_UNGUELTIG)
    _name_pruefen(name)
    ueber = speicher.ueber_organisation()
    if ueber is None:
        raise Abbruch("Es gibt keine uebergeordnete Organisation (zuerst organisation --art ueber)")
    if speicher.organisation(kurzname) is not None:
        raise Abbruch("Diesen Kurznamen gibt es schon")
    bereiche = speicher.regel(ueber.id, "organization", ueber.id).bereiche or frozenset()
    if not bereiche:
        # Die Marke waere leer, und Einschraenkungen der uebergeordneten griffen in ihr nicht.
        raise Abbruch("Die uebergeordnete Organisation hat keine Bereiche (zuerst ihre Bereiche setzen)")
    try:
        org = speicher.organisation_anlegen(kurzname, name.strip(), "marke")
    except GibtEsSchon:
        raise Abbruch("Diesen Kurznamen gibt es schon") from None      # zwischen Pruefung und Anlegen vergeben
    except KurznameUngueltig:
        raise Abbruch(MARKE_UNGUELTIG) from None
    try:
        speicher.regel_setzen(org.id, "organization", org.id, None, sorted(bereiche), "")
    except Exception:
        speicher.organisation_loeschen(org.id)
        raise
    return org


def mitglied_anhaengen(speicher: Speicher, kurzname: str, konto_kennung: str, mail: str, admin: bool) -> str:
    """Haengt ein vorhandenes Konto an oder setzt einen Admin wieder ein. Liefert, was geschah."""
    mail = mail.strip().lower()
    _pruefen(kurzname, mail, konto=konto_kennung)
    org = speicher.organisation(kurzname)
    if org is None:
        raise Abbruch("Diese Organisation gibt es nicht")
    vorhanden = speicher.mitglied(org.id, konto_kennung)
    if vorhanden is None:
        speicher.mitglied_anlegen(org.id, konto_kennung, mail, admin, True)
        speicher.mitglied_aktivieren(konto_kennung)      # gilt fuer das Konto, nicht nur fuer diese Zeile
        return "angehaengt"
    if not admin:
        raise Abbruch("Dieses Konto ist schon Mitglied")
    speicher.mitglied_admin_setzen(org.id, konto_kennung, True)
    regel = speicher.regel(org.id, "member", konto_kennung)
    speicher.regel_setzen(org.id, "member", konto_kennung, False,
                          sorted(regel.bereiche) if regel.bereiche is not None else None, regel.meldung)
    return "als Admin eingesetzt und entsperrt"


def einladung_neu(speicher: Speicher, oeffentliche_adresse: str, kurzname: str, konto_kennung: str,
                  uhr: Callable[[], float] = time.time) -> str:
    """Stellt einem Mitglied einen Link zum Setzen des Passworts aus. Nur der Betreiber, nur hier."""
    _pruefen(kurzname, "x@example.invalid", konto=konto_kennung)
    org = speicher.organisation(kurzname)
    if org is None or speicher.mitglied(org.id, konto_kennung) is None:
        raise Abbruch("Dieses Mitglied gibt es in dieser Organisation nicht")
    wert, hash_wert = schluessel_form.einladung_erzeugen()
    jetzt = uhr()
    speicher.einladung_anlegen(org.id, konto_kennung, hash_wert, jetzt + EINLADUNG_GILT_SEKUNDEN, jetzt)
    return f"{oeffentliche_adresse}/einladung#{wert}"


def _argumente(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m spaces.zugang.einrichten")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    o = befehle.add_parser("organisation")
    o.add_argument("--kurzname", required=True)
    o.add_argument("--name", required=True)
    o.add_argument("--bereiche", default="")
    o.add_argument("--admin-mail", required=True)
    o.add_argument("--admin-konto")
    o.add_argument("--art", choices=ARTEN, default="marke")
    k = befehle.add_parser("marke")
    k.add_argument("kurzname")
    k.add_argument("name")
    m = befehle.add_parser("mitglied-anhaengen")
    m.add_argument("--kurzname", required=True)
    m.add_argument("--konto-kennung", required=True)
    m.add_argument("--mail", required=True)
    m.add_argument("--admin", action="store_true")
    e = befehle.add_parser("einladung-neu")
    e.add_argument("--kurzname", required=True)
    e.add_argument("--konto-kennung", required=True)
    return parser.parse_args(argv)


def ausfuehren(argv: Sequence[str], speicher: Speicher, auth: SupabaseAuth, oeffentliche_adresse: str,
               aus: Callable[[str], None] = print) -> int:
    a = _argumente(argv)
    try:
        if a.befehl == "organisation":
            bereiche = [b.strip() for b in a.bereiche.split(",") if b.strip()]
            link = organisation_einrichten(speicher, auth, oeffentliche_adresse, a.kurzname, a.name, bereiche,
                                           a.admin_mail, a.admin_konto, art=a.art)
            aus(f"Organisation {a.kurzname} angelegt.")
            if link is not None:
                aus("Einladung fuer den ersten Admin (gilt einmal und 48 Stunden):")
                aus(link)
        elif a.befehl == "marke":
            marke_einrichten(speicher, a.kurzname, a.name)
            aus(f"Marke {a.kurzname} angelegt, ohne Mitglieder, mit den Bereichen der uebergeordneten Organisation.")
        elif a.befehl == "einladung-neu":
            link = einladung_neu(speicher, oeffentliche_adresse, a.kurzname, a.konto_kennung)
            aus("Link zum Setzen des Passworts (gilt einmal und 48 Stunden):")
            aus(link)
        else:
            aus("Konto " + mitglied_anhaengen(speicher, a.kurzname, a.konto_kennung, a.mail, a.admin) + ".")
    except Abbruch as grund:
        aus(f"Abgebrochen, nichts geaendert: {grund}")
        return 1
    return 0


def main() -> int:
    import os

    import httpx
    from psycopg_pool import ConnectionPool

    from spaces.zugang.einstellungen import Einstellungen
    from spaces.zugang.speicher import PgSpeicher

    einstellungen = Einstellungen.aus_umgebung(os.environ)
    with ConnectionPool(einstellungen.dsn, min_size=1, max_size=1, open=True) as pool, httpx.Client() as client:
        auth = SupabaseAuth(einstellungen.supabase_url, einstellungen.supabase_schluessel, client)
        return ausfuehren(sys.argv[1:], PgSpeicher(pool), auth, einstellungen.oeffentliche_adresse)


if __name__ == "__main__":
    raise SystemExit(main())
