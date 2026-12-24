"""Freier Speicher der ersten Grafikkarte, gefragt bei der Bibliothek, die der Treiber mitbringt (NVML).

Das kostet keinen eigenen Speicher auf der Karte und startet kein Programm.
"""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
from typing import Any

LOG = logging.getLogger("desktop.sprache.karte")

_sperre = threading.Lock()
_nvml: Any = None


class _Speicher(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


def _oeffne() -> Any:
    if sys.platform == "win32":
        return ctypes.WinDLL("nvml.dll", winmode=0x800)     # nur aus System32, dort legt der Treiber sie ab
    return ctypes.CDLL("libnvidia-ml.so.1")


def frei_mib() -> int | None:
    """``None``: keine Karte, kein Treiber oder keine Antwort. Wirft nie."""
    global _nvml
    griff, speicher = ctypes.c_void_p(), _Speicher()
    try:
        with _sperre:
            if _nvml is None:
                nvml = _oeffne()
                if nvml.nvmlInit_v2():
                    return None
                _nvml = nvml
        if (_nvml.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(griff))
                or _nvml.nvmlDeviceGetMemoryInfo(griff, ctypes.byref(speicher))):
            return None
    except (OSError, AttributeError) as fehler:
        LOG.debug("Karte nicht lesbar (%s)", type(fehler).__name__)
        return None
    return int(speicher.free // 2**20)
