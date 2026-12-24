"""Der schnelle Blick des Desktop-Space: aktives Programm, Fenstertitel, Monitor, Bedienelemente.

Ohne Texterkennung. Fenster, Programm und Monitor liest dieser Dienst selbst über die
Windows-Schnittstelle (user32/kernel32), die Bedienelemente kommen vom Desktop-Dienst.

Sperrliste: Ein Fenster von Passwort-Managern, Banking, privaten Browserfenstern oder mit
Anmeldefeldern liefert nur ``gesperrt``, nie Titel, Programm oder Elemente. Geprüft wird
zweimal: am Fenster, BEVOR der Desktop-Dienst nach Elementen gefragt wird, und an den
gelieferten Elementen (Anmeldefelder sieht man oft erst dort).
"""

from __future__ import annotations

import ctypes
import re
import sys
from typing import Any, Iterable, Mapping, Optional

# ─── Sperrliste ──────────────────────────────────────────────────────────────
# Woran ein Fenster erkannt wird, steht in ANZEIGE.md ("Blick: Sperrliste"), auch was durchrutscht.

# Programmdatei ohne ".exe", klein geschrieben; Treffer, wenn der Name mit dem Stamm beginnt.
GESPERRTE_PROGRAMME = (
    # Passwort-Manager
    "keepass", "1password", "bitwarden", "dashlane", "lastpass", "enpass", "roboform", "keeper",
    "nordpass", "protonpass", "passwordsafe", "pwsafe",
    # Banking-Programme
    "starmoney", "banking", "finanzmanager", "moneymoney", "hibiscus", "subsembly", "outbank",
    # Windows: Anmeldung, Kennwortabfrage, Benutzerkontensteuerung, Sperrbildschirm
    "credentialuibroker", "consent", "logonui", "lockapp", "credwiz",
)

# Teile des Fenstertitels, klein geschrieben.
GESPERRTE_TITELTEILE = (
    # private Browserfenster (Edge, Firefox, Brave, Opera, Vivaldi)
    "inprivate", "inkognito", "incognito", "privates surfen", "private browsing", "privates fenster",
    "private window", "privater modus", "private modus", "privat-modus",
    # Passwort-Manager und gespeicherte Kennwörter, auch im Browser
    "keepass", "1password", "bitwarden", "lastpass", "dashlane", "passwortmanager", "passwort-manager",
    "password manager", "passwords", "passwörter", "kennwörter", "kennwort", "passwort", "password",
    # Banking und Zahlungen
    "banking", "sparkasse", "volksbank", "raiffeisen", "postbank", "commerzbank", "deutsche bank",
    "comdirect", "ing-diba", "ing.de", "dkb", "n26", "consorsbank", "targobank", "hypovereinsbank",
    "santander", "revolut", "bunq", "trade republic", "scalable capital", "paypal", "klarna",
    "kontostand", "überweisung", "ueberweisung", "pushtan", "phototan", "chiptan", "sepa",
    # Anmeldung
    "anmelden", "anmeldung", "einloggen", "login", "log in", "sign in", "signin", "sign-in",
    "zwei-faktor", "two-factor", "2fa", "bestätigungscode", "verification code", "einmalcode",
    "windows-sicherheit", "windows security",
)

# Dateien mit Zugangsdaten (Lauf 50, 01.12.2026: Der Windows-Editor stellte beim Start einen Reiter
# ".env…credentials" wieder her; die Schleife haette dort gelesen und getippt). Gilt fuer den
# Fenstertitel UND fuer Namen von Bedienelementen: So sperrt auch ein nicht aktiver Reiter das
# ganze Fenster. Lieber zu weit als zu eng.
GESPERRTE_DATEITEILE = (
    "credential", "zugangsdaten", "secret", "token", "apikey", "api-key", "api_key", "api key",
    "schluessel", "schlüssel", "private key", "privatekey", "privater schl", "passwd", "htpasswd",
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "authorized_keys", "known_hosts",
    ".netrc", ".npmrc", ".pypirc", ".pgpass", ".git-credentials", "kubeconfig", "wallet",
    "seed phrase", "recovery code", "wiederherstellungscode", "tresor", "vault",
)
# Dateiendungen und ".env": nur als Endung bzw. Namensteil, nicht mitten im Wort
# (".environment" ist keine .env-Datei, ".keyboard" keine Schluesseldatei).
_ZUGANGSDATEI = re.compile(
    r"(?:^|[\\/\s\"'(\[*])\.env(?![a-z0-9])"
    r"|\.(?:env|pem|key|kdbx|kdb|pfx|p12|ppk|jks|keystore|asc|gpg|ovpn)(?![a-z0-9])"
)


# Arten von Bedienelementen, deren Name eine Datei oder ein Dokument nennt (Reiter, Listen, Baum, Titel).
DATEI_ELEMENTE = ("tabitem", "listitem", "treeitem", "dataitem", "document", "titlebar", "window")


def zugangsdatei(text: Any) -> bool:
    """Deutet dieser Titel oder Name auf eine Datei mit Zugangsdaten?"""
    klein = _klein(text)
    if not klein:
        return False
    return any(teil in klein for teil in GESPERRTE_DATEITEILE) or _ZUGANGSDATEI.search(klein) is not None


# In Namen oder Kennungen von Bedienelementen: ein Anmeldefeld. Kurze Wörter nur als ganzes Wort.
GESPERRTE_ELEMENTTEILE = (
    "passwort", "password", "kennwort", "passphrase", "sicherheitscode", "einmalcode", "one-time",
    "bestätigungscode", "verification code", "geheimzahl",
)
# Zahlungsfelder nur an Eingabefeldern: Edge hat in jeder Symbolleiste einen Knopf
# "Anzeigen Ihrer virtuellen Kartennummer", der sonst jedes Edge-Fenster sperrte (gemessen).
GESPERRTE_EINGABETEILE = ("kreditkarte", "card number", "kartennummer", "iban", "prüfziffer", "cvc", "cvv")
GESPERRTE_ELEMENTWOERTER = ("pin", "tan", "otp", "pwd", "passwd")

_WORT = re.compile(r"[a-z0-9äöüß]+")


def _klein(text: Any) -> str:
    return " ".join(str(text or "").lower().split())


def programm_gesperrt(programm: Any) -> bool:
    name = _klein(programm).removesuffix(".exe")
    return any(name.startswith(stamm) for stamm in GESPERRTE_PROGRAMME)


def titel_gesperrt(titel: Any) -> bool:
    text = _klein(titel)
    return any(teil in text for teil in GESPERRTE_TITELTEILE) or zugangsdatei(text)


def element_gesperrt(element: Mapping[str, Any]) -> bool:
    # Kurze Wörter ("PIN", "TAN") nur an Eingabefeldern: sonst sperrte "Pin to Quick access" den Explorer.
    # Kennwortfeld laut Bedienhilfe (UIA IsPassword): auch ohne Namen oder Kennung.
    if element.get("is_password") is True:
        return True
    art = _klein(element.get("control_type") or element.get("typ")).removesuffix("control")
    eingabe = art in ("edit", "combobox")
    for feld in ("name", "automation_id", "class_name"):
        text = _klein(element.get(feld))
        if not text:
            continue
        if any(teil in text for teil in GESPERRTE_ELEMENTTEILE):
            return True
        # Name eines Reiters, Listeneintrags oder Dokuments: eine Datei mit Zugangsdaten im Fenster.
        # Nur an Elementen, die Dateien oder Dokumente benennen: Ein Knopf "Token" in irgendeiner
        # Oberflaeche soll nicht jedes Fenster sperren.
        if feld == "name" and art in DATEI_ELEMENTE and zugangsdatei(text):
            return True
        if eingabe and any(teil in text for teil in GESPERRTE_EINGABETEILE):
            return True
        if eingabe and set(_WORT.findall(text)) & set(GESPERRTE_ELEMENTWOERTER):
            return True
    return False


def gesperrt(programm: Any, titel: Any, elemente: Iterable[Mapping[str, Any]] = ()) -> bool:
    """True, wenn dieses Fenster nichts von sich zeigen darf. Wirft nie; im Zweifel True."""
    try:
        if programm_gesperrt(programm) or titel_gesperrt(titel):
            return True
        return any(element_gesperrt(e) for e in elemente if isinstance(e, Mapping))
    except Exception:  # noqa: BLE001 - lieber zu viel sperren als zu viel zeigen
        return True


# ─── Fenster am eigenen Rechner (nur Windows) ────────────────────────────────


def programm_aus_pid(pid: Any) -> str:
    """Programmdatei ohne Pfad und ohne ".exe", klein; "" wenn nicht lesbar."""
    if sys.platform != "win32" or not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return ""
    try:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ""
        try:
            puffer = ctypes.create_unicode_buffer(1024)
            groesse = wintypes.DWORD(len(puffer))
            if not kernel32.QueryFullProcessImageNameW(handle, 0, puffer, ctypes.byref(groesse)):
                return ""
            pfad = puffer.value
        finally:
            kernel32.CloseHandle(handle)
        return pfad.replace("/", "\\").rsplit("\\", 1)[-1].lower().removesuffix(".exe")
    except Exception:  # noqa: BLE001
        return ""


def _monitor_nummer(user32: Any, hwnd: int) -> Optional[int]:
    """1-basiert in der Reihenfolge von EnumDisplayMonitors (wie mss, also wie desktop_screenshot)."""
    from ctypes import wintypes

    ziel = user32.MonitorFromWindow(wintypes.HWND(hwnd), 2)  # MONITOR_DEFAULTTONEAREST
    if not ziel:
        return None
    liste: list[int] = []
    rueckruf_typ = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
    )

    def sammeln(hmonitor, _hdc, _rect, _param):
        liste.append(int(hmonitor or 0))
        return True

    user32.EnumDisplayMonitors(None, None, rueckruf_typ(sammeln), 0)
    return liste.index(int(ziel)) + 1 if int(ziel) in liste else None


def _hauptfenster(user32: Any, dwmapi: Any, hwnd: Any) -> Optional[dict[str, Any]]:
    """Ein Fenster fuer ``sichtbare_fenster``; None, wenn es nicht in die Liste gehoert.

    Scheitert das Lesen, auch schon die Frage, ob es ein sichtbares Hauptfenster ist, gilt es als
    ``unlesbar``: Es kann sichtbar sein und etwas Gesperrtes zeigen.
    """
    from ctypes import wintypes

    if not hwnd:
        return None
    unlesbar = {"hwnd": int(hwnd), "titel": "", "programm": "", "unlesbar": True}
    try:
        griff = wintypes.HWND(hwnd)  # als Zahl lehnte ctypes eine Kennung ueber 32 Bit ab
        if not user32.IsWindowVisible(griff) or user32.GetWindow(griff, 4):  # GW_OWNER
            return None
        if user32.GetWindowLongPtrW(griff, -20) & 0x80:  # GWL_EXSTYLE, WS_EX_TOOLWINDOW
            return None
        if dwmapi is not None:
            verborgen = wintypes.DWORD()
            if dwmapi.DwmGetWindowAttribute(griff, 14, ctypes.byref(verborgen), 4) == 0 and verborgen.value:
                return None  # DWMWA_CLOAKED
        laenge = user32.GetWindowTextLengthW(griff)
        if laenge <= 0:
            return None
        puffer = ctypes.create_unicode_buffer(laenge + 1)
        if not user32.GetWindowTextW(griff, puffer, laenge + 1):
            return unlesbar  # es hat einen Titel, aber er kam nicht an
        if not puffer.value.strip():
            return None
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(griff, ctypes.byref(pid))
        return {"hwnd": int(hwnd), "titel": puffer.value, "programm": programm_aus_pid(int(pid.value))}
    except Exception:  # noqa: BLE001 - die Liste bleibt, das Fenster steht als unlesbar darin
        return unlesbar


def sichtbare_fenster() -> Optional[list[dict[str, Any]]]:
    """Alle sichtbaren Hauptfenster mit Titel, von oben nach unten: hwnd, titel, programm.

    Wie die Taskleiste: sichtbar, mit Titel, ohne Besitzer, kein Werkzeugfenster und nicht von
    Windows verborgen (DWM "cloaked", z. B. Apps auf einem anderen virtuellen Desktop).
    Ein Fenster, dessen Lesen scheitert, steht mit ``"unlesbar": True`` und ohne Titel und Programm in der Liste.
    ``None``, wenn die Liste nicht oder nicht vollstaendig lesbar ist. Die Sperrliste prueft der Aufrufer.
    """
    if sys.platform != "win32":
        return None
    try:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetWindow.restype = wintypes.HWND
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        try:
            dwmapi = ctypes.WinDLL("dwmapi")
        except OSError:
            dwmapi = None
        liste: list[dict[str, Any]] = []
        rueckruf_typ = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def sammeln(hwnd, _param):
            eintrag = _hauptfenster(user32, dwmapi, hwnd)
            if eintrag is not None:
                liste.append(eintrag)
            return True

        # 0 heisst: abgebrochen (sammeln bricht nie ab). Eine halbe Liste verschwiege Fenster.
        return liste if user32.EnumWindows(rueckruf_typ(sammeln), 0) else None
    except Exception:  # noqa: BLE001
        return None


def _echte_pixel(user32: Any) -> None:
    """Punkte in echten Bildschirmpixeln lesen, wie der Desktop-Dienst sie liefert und klickt.

    Ohne das rechnet Windows fuer einen Prozess ohne DPI-Angabe bei skalierter Anzeige um, und der
    gepruefte Punkt waere ein anderer als der geklickte. Schlaegt das fehl, bleibt es beim Stand.
    """
    try:
        user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    except Exception:  # noqa: BLE001
        pass


def fenster_mitte(hwnd: Any) -> Optional[tuple[int, int]]:
    """Die Mitte eines Fensters in echten Bildschirmpixeln. None, wenn nicht lesbar oder minimiert."""
    if sys.platform != "win32" or not isinstance(hwnd, int) or isinstance(hwnd, bool) or hwnd == 0:
        return None
    try:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        _echte_pixel(user32)
        if user32.IsIconic(wintypes.HWND(hwnd)):
            return None
        rand = wintypes.RECT()
        if not user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rand)):
            return None
        if rand.right - rand.left < 2 or rand.bottom - rand.top < 2:
            return None
        return int((rand.left + rand.right) // 2), int((rand.top + rand.bottom) // 2)
    except Exception:  # noqa: BLE001
        return None


def verdeckt_von(hwnd: Any) -> Optional[str]:
    """Programm des Fensters, das ueber der Mitte dieses Fensters liegt; None, wenn keines oder nicht lesbar.

    Ein Fenster, das "immer im Vordergrund" bleibt, kann ueber dem aktiven Fenster liegen: Tasten
    gehen dann trotzdem an das aktive Fenster, aber niemand sieht, was dort geschieht.
    Nur der Programmname, nie ein Titel.
    """
    mitte = fenster_mitte(hwnd)
    if mitte is None:
        return None
    unter = _unter_punkt(mitte[0], mitte[1])
    if not isinstance(unter, Mapping) or not isinstance(unter.get("hwnd"), int) or unter["hwnd"] == hwnd:
        return None
    return programm_kurz(unter.get("programm"))


def programm_kurz(programm: Any) -> str:
    """Programmname fuer Meldungen: nur einfache Zeichen, hoechstens 40; sonst eine neutrale Angabe."""
    name = str(programm or "").strip().lower()
    if name.endswith(".exe"):
        name = name[:-4]
    if name and len(name) <= 40 and all(z.isalnum() or z in "._-" for z in name) and name.isascii():
        return name
    return "einem anderen Programm"


def mauszeiger() -> Optional[tuple[int, int]]:
    """Wo die Maus gerade steht (dorthin geht ein Scrollen). None, wenn nicht lesbar."""
    if sys.platform != "win32":
        return None
    try:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        _echte_pixel(user32)
        punkt = wintypes.POINT()
        if not user32.GetCursorPos(ctypes.byref(punkt)):
            return None
        return int(punkt.x), int(punkt.y)
    except Exception:  # noqa: BLE001
        return None


def fenster_unter_punkt(x: int, y: int) -> Optional[dict[str, Any]]:
    """Das Hauptfenster unter einem Bildschirmpunkt: hwnd, titel, programm. None, wenn nicht lesbar.

    Nicht lesbar ist es auch, wenn es einen Titel hat, der nicht ankam: Er koennte etwas Gesperrtes nennen.

    Fuer die Sperrliste vor einem durchgereichten Klick: geprueft wird das Fenster, das den Klick
    bekaeme, nicht das gerade aktive.
    """
    unter = _unter_punkt(x, y)
    return None if unter is None or unter.get("unlesbar") else unter


def _unter_punkt(x: int, y: int) -> Optional[dict[str, Any]]:
    """Wie ``fenster_unter_punkt``, aber ein Fenster, dessen Titel nicht ankam, steht als ``unlesbar`` da."""
    if sys.platform != "win32":
        return None
    try:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        _echte_pixel(user32)
        user32.WindowFromPoint.restype = wintypes.HWND
        user32.WindowFromPoint.argtypes = [wintypes.POINT]
        user32.GetAncestor.restype = wintypes.HWND
        hwnd = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
        if not hwnd:
            return None
        hwnd = user32.GetAncestor(hwnd, 2) or hwnd  # GA_ROOT
        laenge = user32.GetWindowTextLengthW(hwnd)
        puffer = ctypes.create_unicode_buffer(max(laenge, 0) + 1)
        unlesbar = not user32.GetWindowTextW(hwnd, puffer, laenge + 1) and laenge > 0
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return {"hwnd": int(hwnd), "titel": puffer.value, "programm": programm_aus_pid(int(pid.value)),
                **({"unlesbar": True} if unlesbar else {})}
    except Exception:  # noqa: BLE001
        return None


def vordergrund() -> Optional[dict[str, Any]]:
    """Das aktive Fenster: hwnd, titel, pid, programm, monitor. None, wenn nicht lesbar.

    Hat es einen Titel, der nicht ankam, steht ``unlesbar`` dabei und ``titel`` ist leer: Das Programm bleibt so
    fuer die Sperrliste bekannt, aber wer handeln will, darf den leeren Titel nicht fuer geprueft halten.
    """
    if sys.platform != "win32":
        return None
    try:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.MonitorFromWindow.restype = wintypes.HMONITOR
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        griff = wintypes.HWND(hwnd)  # als Zahl lehnte ctypes eine Kennung ueber 32 Bit ab
        laenge = user32.GetWindowTextLengthW(griff)
        puffer = ctypes.create_unicode_buffer(laenge + 1)
        unlesbar = not user32.GetWindowTextW(griff, puffer, laenge + 1) and laenge > 0
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(griff, ctypes.byref(pid))
        try:
            monitor = _monitor_nummer(user32, int(hwnd))
        except Exception:  # noqa: BLE001
            monitor = None
        return {
            "hwnd": int(hwnd), "titel": puffer.value, "pid": int(pid.value),
            "programm": programm_aus_pid(int(pid.value)), "monitor": monitor,
            **({"unlesbar": True} if unlesbar else {}),
        }
    except Exception:  # noqa: BLE001
        return None
