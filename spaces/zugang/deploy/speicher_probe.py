"""Probe des Speichers gegen die echte Datenbank: laeuft das SQL von PgSpeicher dort wirklich?

Die Tests des Dienstes nutzen einen Speicher im Gedaechtnis. Diese Probe spielt jede Methode von
`Speicher` in einer eigenen Probe-Organisation durch und loescht sie wieder, auch wenn ein Schritt
scheitert. Die Konto-Kennungen sind erfunden; die Anmeldung der Supabase wird nicht beruehrt.

Uebergeordnete Organisation: Gibt es schon eine, prueft die Probe nur, dass keine zweite entsteht.
Gibt es keine, legt sie kurz eine Probe-Organisation mit art 'ueber' an (ohne Mitglieder und Regeln)
und loescht sie gleich wieder.

Teams, Kanaele und Codes (db/003): Nummer und Telegram-Kennung sind je Lauf frisch erfunden (Nummer
+490000 und sechs Zufallsziffern, Telegram-Kennung 9 und fuenfzehn Zufallsziffern) und fallen mit der
Probe-Organisation wieder weg.

Firmendaten (db/004): Eine Zeile mit erfundenem Inhalt, nur an der Probe-Organisation; sie faellt mit ihr weg.

Aufruf (im Abbild des Dienstes, liest ZUGANG_DSN_FILE; legt kurz Zeilen im Schema `zugang` an):
    python -m spaces.zugang.deploy.speicher_probe

Ausgabe je Schritt nur `ok <schritt>` oder `FEHLER <schritt>`, nie ein Wert aus der Datenbank.
"""
from __future__ import annotations

import os
import secrets
import sys
import time
import uuid
from typing import Callable

from spaces.zugang import schluessel as schluessel_form
from spaces.zugang.regeln import Regel
from spaces.zugang.speicher import Firmendaten, GibtEsSchon, Kanal, KontoIstAdmin, Speicher


def _doppelt(tun: Callable[[], object]) -> bool:
    try:
        tun()
    except GibtEsSchon:
        return True
    return False


def _ist_admin(tun: Callable[[], object]) -> bool:
    try:
        tun()
    except KontoIstAdmin:
        return True
    return False


def _ziffern(anzahl: int) -> str:
    return "".join(secrets.choice("0123456789") for _ in range(anzahl))


def probe(speicher: Speicher, uhr: Callable[[], float] = time.time) -> list[tuple[str, bool]]:
    """Liefert je Schritt (Name, ok). Bricht beim ersten Fehler ab und raeumt auf."""
    ergebnis: list[tuple[str, bool]] = []
    kurz = "probe" + secrets.token_hex(6)            # Marken-Kurzname: weder '-' noch '_'
    ueber_kurz = "probe-ueber-" + secrets.token_hex(6)
    k1, k2 = str(uuid.uuid4()), str(uuid.uuid4())
    hashes = [schluessel_form.hash_von(secrets.token_urlsafe(32)) for _ in range(8)]
    code_hashes = [schluessel_form.hash_von(secrets.token_urlsafe(32)) for _ in range(3)]
    team_hash = schluessel_form.hash_von(secrets.token_urlsafe(32))
    nummer, nummer2 = "+490000" + _ziffern(6), "+490000" + _ziffern(6)
    while nummer2 == nummer:
        nummer2 = "+490000" + _ziffern(6)
    telegram = "9" + _ziffern(15)
    jetzt = float(int(uhr()))
    org_id: str | None = None
    ueber_ids: list[str] = []       # Probe-Organisationen mit art 'ueber', die noch weg muessen

    def schritt(name: str, ok: bool) -> None:
        ergebnis.append((name, bool(ok)))
        if not ok:
            raise AssertionError(name)

    def ueber_anlegen(kurzname: str):
        neu = speicher.organisation_anlegen(kurzname, "Probe", "ueber")
        ueber_ids.append(neu.id)
        return neu

    try:
        org = speicher.organisation_anlegen(kurz, "Probe")
        org_id = org.id
        schritt("organisation anlegen und lesen", speicher.organisation(kurz) == org)
        schritt("organisation in der liste", org in speicher.organisationen())
        schritt("kurzname nur einmal", _doppelt(lambda: speicher.organisation_anlegen(kurz, "Probe")))
        schritt("neue organisation ist marke mit mitarbeit", org.art == "marke" and org.ueber_mitarbeit is True)
        speicher.ueber_mitarbeit_setzen(org.id, False)
        schritt("mitarbeit abschalten", speicher.organisation(kurz).ueber_mitarbeit is False)  # type: ignore[union-attr]
        speicher.ueber_mitarbeit_setzen(org.id, True)
        schritt("mitarbeit einschalten", speicher.organisation(kurz).ueber_mitarbeit is True)  # type: ignore[union-attr]

        vorhanden = speicher.ueber_organisation()
        schritt("uebergeordnete lesen", vorhanden is None or vorhanden.art == "ueber")
        if vorhanden is None:
            neu = ueber_anlegen(ueber_kurz)
            schritt("uebergeordnete anlegen und lesen", neu.art == "ueber" and speicher.ueber_organisation() == neu)
        schritt("nur eine uebergeordnete", _doppelt(lambda: ueber_anlegen(ueber_kurz + "-zwei")))
        for ueber_id in list(ueber_ids):
            speicher.organisation_loeschen(ueber_id)
            ueber_ids.remove(ueber_id)
        schritt("uebergeordnete wie vorher", speicher.ueber_organisation() == vorhanden)

        schritt("regel fehlt: leere vorgabe", speicher.regel(org.id, "organization", org.id) == Regel("organization"))
        schritt("bereich entfernen ohne regel legt keine an", speicher.org_bereich_entfernen(org.id, "custom-probe") is None
                and speicher.regel(org.id, "organization", org.id) == Regel("organization"))
        schritt("bereich eintragen ohne regel legt sie an",
                speicher.org_bereich_aufnehmen(org.id, "custom-probe") == ["custom-probe"]
                and speicher.regel(org.id, "organization", org.id)
                == Regel("organization", None, frozenset({"custom-probe"}), ""))
        speicher.regel_setzen(org.id, "organization", org.id, None, ["b", "a"], "")
        schritt("regel setzen und lesen", speicher.regel(org.id, "organization", org.id)
                == Regel("organization", None, frozenset({"a", "b"}), ""))
        neu = speicher.org_bereich_aufnehmen(org.id, "custom-probe")
        schritt("bereich eintragen", sorted(neu or []) == ["a", "b", "custom-probe"]
                and speicher.regel(org.id, "organization", org.id).bereiche == {"a", "b", "custom-probe"})
        neu = speicher.org_bereich_aufnehmen(org.id, "custom-probe")
        schritt("bereich doppelt eintragen: einmal drin", sorted(neu or []) == ["a", "b", "custom-probe"])
        neu = speicher.org_bereich_entfernen(org.id, "custom-probe")
        schritt("bereich entfernen", sorted(neu or []) == ["a", "b"]
                and speicher.regel(org.id, "organization", org.id).bereiche == {"a", "b"})
        schritt("fehlenden bereich entfernen", sorted(speicher.org_bereich_entfernen(org.id, "custom-probe") or [])
                == ["a", "b"])
        speicher.regel_setzen(org.id, "organization", org.id, None, None, "Probe")
        schritt("aus null entfernen bleibt null", speicher.org_bereich_entfernen(org.id, "custom-probe") is None
                and speicher.regel(org.id, "organization", org.id).bereiche is None)
        schritt("in null eintragen ergibt genau die kennung",
                speicher.org_bereich_aufnehmen(org.id, "custom-probe") == ["custom-probe"]
                and speicher.regel(org.id, "organization", org.id)
                == Regel("organization", None, frozenset({"custom-probe"}), "Probe"))
        speicher.regel_setzen(org.id, "organization", org.id, True, [], "Probe")
        schritt("regel ueberschreiben", speicher.regel(org.id, "organization", org.id)
                == Regel("organization", True, frozenset(), "Probe"))

        speicher.mitglied_anlegen(org.id, k1, "probe-1@example.invalid", True, False)
        speicher.mitglied_anlegen(org.id, k2, "probe-2@example.invalid", False, True)
        m1 = speicher.mitglied(org.id, k1)
        schritt("mitglied anlegen und lesen", m1 is not None and m1.admin and m1.mail == "probe-1@example.invalid")
        schritt("aktiviert nur wie angelegt", not m1.aktiviert and speicher.mitglied(org.id, k2).aktiviert)  # type: ignore[union-attr]
        speicher.mitglied_aktivieren(k1)
        schritt("aktivieren", speicher.mitglied(org.id, k1).aktiviert  # type: ignore[union-attr]
                and [m.aktiviert for m in speicher.mitglieder(org.id)] == [True, True])
        schritt("mitglied nur einmal", _doppelt(lambda: speicher.mitglied_anlegen(org.id, k1, "x@example.invalid", False, True)))
        schritt("mitglieder nach mail sortiert", [m.konto_kennung for m in speicher.mitglieder(org.id)] == [k1, k2])
        schritt("organisationen eines kontos", speicher.organisationen_von(k1) == [(org, True)])
        speicher.mitglied_admin_setzen(org.id, k1, False)
        schritt("admin setzen", speicher.mitglied(org.id, k1).admin is False)  # type: ignore[union-attr]
        speicher.regel_setzen(org.id, "member", k1, None, None, "")
        schritt("regel ohne eigene bereiche", speicher.regel(org.id, "member", k1).bereiche is None)

        t1 = speicher.team_anlegen(org.id, "probe-team", "Probe")
        schritt("team anlegen und lesen", speicher.team(org.id, "probe-team") == t1 and t1.name == "Probe")
        speicher.team_anlegen(org.id, "probe-zwei", "Probe 2")
        schritt("team in der liste", [t.kurzname for t in speicher.teams(org.id)] == ["probe-team", "probe-zwei"])
        schritt("team nur einmal", _doppelt(lambda: speicher.team_anlegen(org.id, "probe-team", "x")))
        speicher.team_umbenennen(org.id, "probe-team", "Probe neu")
        schritt("team umbenennen", speicher.team(org.id, "probe-team").name == "Probe neu")  # type: ignore[union-attr]
        speicher.team_mitglied_setzen(org.id, "probe-team", k1)
        speicher.team_mitglied_setzen(org.id, "probe-team", k1)
        speicher.team_mitglied_setzen(org.id, "probe-team", k2)
        schritt("team-mitglied setzen und doppelt", speicher.team_mitglieder(org.id, "probe-team") == sorted([k1, k2]))
        speicher.team_mitglied_entfernen(org.id, "probe-team", k2)
        schritt("team-mitglied entfernen", speicher.team_mitglieder(org.id, "probe-team") == [k1])

        speicher.kanal_setzen(org.id, k1, "whatsapp", nummer, jetzt)
        schritt("kanal setzen und lesen", speicher.kanaele(org.id) == [Kanal(org.id, k1, "whatsapp", nummer, jetzt)])
        speicher.kanal_setzen(org.id, k1, "whatsapp", nummer2, jetzt + 1)
        schritt("kanal ersetzen", speicher.kanaele(org.id) == [Kanal(org.id, k1, "whatsapp", nummer2, jetzt + 1)])
        schritt("kennung nur einmal", _doppelt(lambda: speicher.kanal_setzen(org.id, k2, "whatsapp", nummer2, jetzt))
                and [k.konto_kennung for k in speicher.kanaele(org.id)] == [k1])
        speicher.kanal_entfernen(org.id, k1, "whatsapp")
        schritt("kanal entfernen", speicher.kanaele(org.id) == [])
        speicher.kanal_setzen(org.id, k1, "whatsapp", nummer, jetzt)
        speicher.kanal_setzen(org.id, k2, "whatsapp", nummer2, jetzt)
        schritt("vergebene kennung laesst die eigene zeile stehen",
                _doppelt(lambda: speicher.kanal_setzen(org.id, k2, "whatsapp", nummer, jetzt + 1))
                and Kanal(org.id, k2, "whatsapp", nummer2, jetzt) in speicher.kanaele(org.id))
        speicher.kanal_entfernen(org.id, k2, "whatsapp")

        speicher.kanal_code_anlegen(org.id, k1, code_hashes[0], jetzt + 100, jetzt)
        c1 = speicher.kanal_code_nach_hash(org.id, code_hashes[0])
        schritt("code anlegen und lesen", c1 is not None and not c1.verbraucht and c1.konto_kennung == k1
                and abs(c1.gueltig_bis - (jetzt + 100)) < 1
                and speicher.kanal_code_nach_hash(str(uuid.uuid4()), code_hashes[0]) is None)
        speicher.kanal_code_anlegen(org.id, k1, code_hashes[1], jetzt + 100, jetzt)
        c2 = speicher.kanal_code_nach_hash(org.id, code_hashes[1])
        schritt("neuer code entwertet den alten", speicher.kanal_code_nach_hash(org.id, code_hashes[0]).verbraucht  # type: ignore[union-attr]
                and c2 is not None and not c2.verbraucht)
        schritt("telegram verknuepfen nur einmal",
                speicher.telegram_verknuepfen(org.id, c2.id, k1, telegram, jetzt)  # type: ignore[union-attr]
                and not speicher.telegram_verknuepfen(org.id, c2.id, k1, telegram, jetzt)  # type: ignore[union-attr]
                and Kanal(org.id, k1, "telegram", telegram, jetzt) in speicher.kanaele(org.id))
        speicher.kanal_code_anlegen(org.id, k2, code_hashes[2], jetzt + 100, jetzt)
        c3 = speicher.kanal_code_nach_hash(org.id, code_hashes[2])
        schritt("vergebene kennung laesst code offen",
                _doppelt(lambda: speicher.telegram_verknuepfen(org.id, c3.id, k2, telegram, jetzt))  # type: ignore[union-attr]
                and not speicher.kanal_code_nach_hash(org.id, code_hashes[2]).verbraucht)  # type: ignore[union-attr]

        s_team = speicher.schluessel_anlegen(org.id, "probe-team", team_hash, None, "probe-zwei")
        speicher.regel_setzen(org.id, "key", s_team.id, None, [], "")
        schritt("team-schluessel anlegen", s_team.team_auskunft == "probe-zwei" and s_team.konto_kennung is None
                and speicher.schluessel_nach_hash(team_hash) == s_team)
        speicher.team_loeschen(org.id, "probe-zwei")
        schritt("team loeschen nimmt team-schluessel mit", speicher.team(org.id, "probe-zwei") is None
                and speicher.schluessel_nach_hash(team_hash) is None
                and speicher.regel(org.id, "key", s_team.id) == Regel("key")
                and [t.kurzname for t in speicher.teams(org.id)] == ["probe-team"])

        s_org = speicher.schluessel_anlegen(org.id, "probe-org", hashes[0], None)
        s_m = speicher.schluessel_anlegen(org.id, "probe-mitglied", hashes[1], k1)
        schritt("schluessel anlegen", s_org.konto_kennung is None and s_m.konto_kennung == k1)
        schritt("hash nur einmal", _doppelt(lambda: speicher.schluessel_anlegen(org.id, "x", hashes[0], None)))
        schritt("schluessel ueber hash", speicher.schluessel_nach_hash(hashes[1]) == s_m)
        schritt("schluessel ueber id", speicher.schluessel_nach_id(org.id, s_org.id) == s_org)
        schritt("schluessel nur in seiner organisation", speicher.schluessel_nach_id(str(uuid.uuid4()), s_org.id) is None)
        schritt("schluessel-liste", {s.id for s in speicher.schluessel_liste(org.id)} == {s_org.id, s_m.id})
        speicher.regel_setzen(org.id, "key", s_m.id, False, ["a"], "")
        speicher.schluessel_widerrufen(org.id, s_org.id)
        schritt("widerrufen wirkt", speicher.schluessel_nach_hash(hashes[0]) is None
                and speicher.schluessel_nach_id(org.id, s_org.id) is None
                and [s.id for s in speicher.schluessel_liste(org.id)] == [s_m.id])

        speicher.einladung_anlegen(org.id, k1, hashes[2], jetzt + 100, jetzt)
        e1 = speicher.einladung_nach_hash(hashes[2])
        schritt("einladung anlegen und lesen", e1 is not None and not e1.verbraucht
                and abs(e1.gueltig_bis - (jetzt + 100)) < 1 and e1.konto_kennung == k1)
        speicher.einladung_anlegen(org.id, k1, hashes[3], jetzt + 100, jetzt)
        schritt("neue einladung entwertet die alte", speicher.einladung_nach_hash(hashes[2]).verbraucht)  # type: ignore[union-attr]
        e2 = speicher.einladung_nach_hash(hashes[3])
        schritt("einloesen nur einmal", speicher.einladung_verbrauchen(e2.id, jetzt)  # type: ignore[union-attr]
                and not speicher.einladung_verbrauchen(e2.id, jetzt))  # type: ignore[union-attr]
        schritt("freigeben", speicher.einladung_freigeben(e2.id, False)  # type: ignore[union-attr]
                and speicher.einladung_verbrauchen(e2.id, jetzt))  # type: ignore[union-attr]
        speicher.einladung_anlegen(org.id, k2, hashes[4], jetzt - 1, jetzt)
        e3 = speicher.einladung_nach_hash(hashes[4])
        schritt("abgelaufen laesst sich nicht einloesen", not speicher.einladung_verbrauchen(e3.id, jetzt))  # type: ignore[union-attr]
        speicher.einladung_anlegen(org.id, k1, hashes[5], jetzt + 100, jetzt)
        speicher.mitglied_admin_setzen(org.id, k1, False)                      # schon kein Admin: kein Wechsel
        schritt("unveraendert laesst die einladung stehen",
                not speicher.einladung_nach_hash(hashes[5]).verbraucht)  # type: ignore[union-attr]
        speicher.mitglied_admin_setzen(org.id, k1, True)
        schritt("admin-ernennung entwertet die einladung", speicher.einladung_nach_hash(hashes[5]).verbraucht  # type: ignore[union-attr]
                and speicher.mitglied(org.id, k1).admin)  # type: ignore[union-attr]
        schritt("ohne recht kein link fuer einen admin",
                _ist_admin(lambda: speicher.einladung_anlegen(org.id, k1, hashes[6], jetzt + 100, jetzt, nur_ohne_admin=True))
                and speicher.einladung_nach_hash(hashes[6]) is None)
        speicher.einladung_anlegen(org.id, k1, hashes[7], jetzt + 100, jetzt)
        e4 = speicher.einladung_nach_hash(hashes[7])
        speicher.einladung_verbrauchen(e4.id, jetzt)  # type: ignore[union-attr]
        schritt("dazwischen ernannt: nicht wieder freigeben",
                not speicher.einladung_freigeben(e4.id, False)  # type: ignore[union-attr]
                and speicher.einladung_nach_hash(hashes[7]).verbraucht)  # type: ignore[union-attr]
        schritt("schon vorher admin: wieder freigeben", speicher.einladung_freigeben(e4.id, True))  # type: ignore[union-attr]

        schritt("firmendaten lesen: ohne zeile nichts", speicher.firmendaten(org.id) is None)
        speicher.firmendaten_setzen(org.id, "Probe", "Zeile 1\nZeile 2", "probe@example.invalid", "Probe", "0", k1, jetzt)
        schritt("firmendaten setzen und lesen", speicher.firmendaten(org.id) == Firmendaten(
            org.id, "Probe", "Zeile 1\nZeile 2", "probe@example.invalid", "Probe", "0", jetzt))
        speicher.firmendaten_setzen(org.id, "Probe neu", "Zeile 1", "", "", "", k1, jetzt + 1)
        schritt("firmendaten ersetzen", speicher.firmendaten(org.id)
                == Firmendaten(org.id, "Probe neu", "Zeile 1", "", "", "", jetzt + 1))

        speicher.mitglied_loeschen(org.id, k1)
        schritt("mitglied loeschen nimmt alles mit", speicher.mitglied(org.id, k1) is None
                and speicher.schluessel_liste(org.id) == []
                and speicher.schluessel_nach_hash(hashes[1]) is None
                and speicher.regel(org.id, "key", s_m.id) == Regel("key")
                and speicher.regel(org.id, "member", k1) == Regel("member")
                and speicher.einladung_nach_hash(hashes[3]) is None
                and speicher.kanaele(org.id) == []
                and speicher.team_mitglieder(org.id, "probe-team") == []
                and speicher.kanal_code_nach_hash(org.id, code_hashes[1]) is None
                and speicher.mitglied(org.id, k2) is not None)

        speicher.organisation_loeschen(org.id)
        org_id = None
        schritt("organisation loeschen nimmt alles mit", speicher.organisation(kurz) is None
                and speicher.organisationen_von(k2) == [] and speicher.einladung_nach_hash(hashes[4]) is None
                and speicher.firmendaten(org.id) is None)
    except AssertionError:
        pass
    except Exception as fehler:  # noqa: BLE001 - die Probe meldet nur die Art des Fehlers
        ergebnis.append(("unerwarteter fehler: " + type(fehler).__name__, False))
    finally:
        reste = ueber_ids + ([org_id] if org_id is not None else [])
        if reste:
            try:
                for rest in reste:
                    speicher.organisation_loeschen(rest)
                ergebnis.append(("aufgeraeumt", True))
            except Exception:  # noqa: BLE001
                ergebnis.append(("aufraeumen (Probe-Organisation von Hand loeschen: kurzname beginnt mit probe)", False))
    return ergebnis


def main() -> int:
    from pathlib import Path

    from psycopg_pool import ConnectionPool

    from spaces.zugang.speicher import PgSpeicher

    pfad = os.environ.get("ZUGANG_DSN_FILE", "").strip()
    if not pfad:
        print("ZUGANG_DSN_FILE fehlt", file=sys.stderr)
        return 2
    dsn = Path(pfad).read_text(encoding="utf-8").strip()
    with ConnectionPool(dsn, min_size=1, max_size=1, open=True) as pool:
        ergebnis = probe(PgSpeicher(pool))
    for name, ok in ergebnis:
        print(("ok " if ok else "FEHLER ") + name)
    return 0 if ergebnis and all(ok for _, ok in ergebnis) else 1


if __name__ == "__main__":
    raise SystemExit(main())
