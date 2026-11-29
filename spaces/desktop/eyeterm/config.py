"""Einstellungen fuer EyeTerm (Blick und Referenzpunkt).

Schlanke Fassung des alten ``config.py`` (vor ec98a0c6): nur Blick, Korrektur und Kamerabild.
Diktat, Sprache, Zwinkern, Panes und Deepfake-Erkennung sind nicht mehr dabei (Stufe E4, nicht
beschlossen). Standardmaessig aus: ``EYETERM_ENABLED=1`` schaltet ein.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Mapping, Optional


def eingeschaltet(env: Optional[Mapping[str, str]] = None) -> bool:
    u = os.environ if env is None else env
    return str(u.get("EYETERM_ENABLED", "")).strip().lower() in ("1", "true", "ja")


@dataclass
class GazeConfig:
    min_cutoff: float = 0.15
    beta: float = 0.001
    range_x_min: float = 0.25
    range_x_max: float = 0.75
    range_y_min: float = 0.30
    range_y_max: float = 0.65
    min_confidence: float = 0.8
    head_weight_min: float = 0.3
    head_weight_max: float = 0.7
    head_speed_threshold: float = 0.03


@dataclass
class KorrekturConfig:
    """Lernen der Blick-Korrektur aus Klicks: nur im Speicher, nur Zahlen."""
    accuracy_threshold: float = 0.95
    accuracy_off_threshold: float = 0.70
    accuracy_radius_frac: float = 0.05
    drift_threshold_frac: float = 0.07
    accuracy_min_clicks: int = 20
    grid_size: int = 5
    click_buffer_size: int = 500
    click_max_age_ms: int = 200
    click_max_residual_frac: float = 0.25


@dataclass
class StreamConfig:
    port: int = 8099


@dataclass
class AppConfig:
    gaze: GazeConfig = field(default_factory=GazeConfig)
    korrektur: KorrekturConfig = field(default_factory=KorrekturConfig)
    stream: StreamConfig = field(default_factory=StreamConfig)
    target_fps: int = 30
    camera_index: int = 0
    kamera_zeitgrenze_s: float = 10.0
    blick_haltbar_s: float = 1.0  # aelter = nicht mehr gueltig
    kalibrierung_ohne_gesicht_s: float = 5.0  # so lange ohne Gesicht: Kalibrierung abbrechen

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "AppConfig":
        u = os.environ if env is None else env
        cfg = cls()
        try:
            cfg.stream.port = int(u.get("EYETERM_STREAM_PORT") or cfg.stream.port)
            # EYETERM_CAMERA_INDEX steht so in der Root-.env; EYETERM_CAMERA als Kurzform
            cfg.camera_index = int(u.get("EYETERM_CAMERA_INDEX") or u.get("EYETERM_CAMERA")
                                   or cfg.camera_index)
        except ValueError:
            pass
        return cfg
