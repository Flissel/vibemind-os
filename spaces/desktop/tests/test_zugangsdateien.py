"""Sperrliste: Dateien mit Zugangsdaten (Lauf 50, 01.12.2026).

Der Windows-Editor stellte beim Start einen Reiter mit einer Zugangsdaten-Datei wieder her. Solche
Fenster zeigen nichts von sich, und in ihnen wird nichts geklickt oder getippt. Alle Namen erfunden.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import blick  # noqa: E402

GESPERRT = [
    ".env", ".env.local", ".env.beispiel-credentials", "*.env – Editor", "C:\\ordner\\.env - Editor",
    "dienst.env – Editor", "server.pem – Editor", "tresor.kdbx", "zugang.pfx", "client.p12", "putty.ppk",
    "privat.key", "id_rsa", "id_ed25519.pub", "authorized_keys", "mein-token.txt", "secrets.yaml",
    "client_secret.json", "API Key Liste.txt", "api_key.txt", "Schlüssel.txt", "schluessel-alt.txt",
    "Zugangsdaten Kunde.docx – Word", "credentials.json", "wallet.dat", "htpasswd", ".netrc", ".npmrc",
    "kubeconfig", "Recovery Codes.txt", "vpn.ovpn",
]
FREI = [
    "eval-a.txt – Editor", "Notizen – Editor", "Environment.md", "umgebung.environment", "keyboard.txt",
    "monkey.txt", "Rechner", "Bericht Dezember.docx – Word", "Mappe1 – Excel", "tokyo.txt", "pemmikan.txt",
    "Spielwiese – Explorer", "Obstliste", "keynote-folien.txt", "envelope.txt", "Geheimer Entwurf – Editor", "",
]


class ZugangsdateienTests(unittest.TestCase):
    def test_namen_von_dateien_mit_zugangsdaten_sind_gesperrt(self) -> None:
        for name in GESPERRT:
            self.assertTrue(blick.zugangsdatei(name), name)
            self.assertTrue(blick.titel_gesperrt(name), name)
            self.assertTrue(blick.gesperrt("notepad.exe", name), name)

    def test_gewoehnliche_namen_bleiben_frei(self) -> None:
        for name in FREI:
            self.assertFalse(blick.zugangsdatei(name), name)
            self.assertFalse(blick.titel_gesperrt(name), name)

    def test_ein_nicht_aktiver_reiter_sperrt_das_ganze_fenster(self) -> None:
        # Fenstertitel ist die harmlose aktive Datei; der zweite Reiter ist die Zugangsdaten-Datei.
        elemente = [
            {"name": "eval-a.txt", "control_type": "TabItemControl"},
            {"name": ".env.beispiel-credentials", "control_type": "TabItemControl"},
        ]
        self.assertTrue(blick.gesperrt("notepad.exe", "eval-a.txt – Editor", elemente))
        self.assertFalse(blick.gesperrt("notepad.exe", "eval-a.txt – Editor", elemente[:1]))
        for art in ("ListItemControl", "TreeItemControl", "DataItemControl", "DocumentControl"):
            self.assertTrue(blick.gesperrt("explorer.exe", "Spielwiese", [{"name": "id_rsa", "control_type": art}]), art)

    def test_ein_knopf_oder_feld_mit_solchem_wort_sperrt_nicht_ueber_diese_regel(self) -> None:
        # Sonst sperrte ein Knopf "Token" oder ein Menue "Schlüssel" jede Oberflaeche.
        for art in ("ButtonControl", "MenuItemControl", "TextControl", "HyperlinkControl"):
            self.assertFalse(blick.element_gesperrt({"name": "Token anzeigen", "control_type": art}), art)
        # Eingabefelder bleiben bei ihren eigenen Regeln (Kennwort, PIN, Kartennummer).
        self.assertFalse(blick.element_gesperrt({"name": "Schlüsselwort suchen", "control_type": "EditControl"}))
        self.assertTrue(blick.element_gesperrt({"name": "Kennwort", "control_type": "EditControl"}))


if __name__ == "__main__":
    unittest.main()
