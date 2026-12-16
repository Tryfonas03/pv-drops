"""Θέση ήλιου και ακτινοβολία καθαρού ουρανού (clear-sky).

Χρησιμοποιούνται για να «κανονικοποιηθεί» η φωτοβολταϊκή παραγωγή, ώστε η φυσική
πτώση του απογεύματος (δύση ηλίου) να μη μετρά ως drop, και για να υπολογιστεί ο
δείκτης καθαρού ουρανού k = GHI / GHI_clear (k≈1 καθαρός ουρανός, k≈0.2 πυκνά σύννεφα).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def solar_cos_zenith(times_utc: pd.DatetimeIndex, lat: float, lon: float) -> np.ndarray:
    """Συνημίτονο της ζενίθιας γωνίας του ήλιου (εξισώσεις NOAA, ακρίβεια ~0.5°)."""
    t = pd.DatetimeIndex(times_utc)
    if t.tz is None:
        raise ValueError("Οι χρόνοι πρέπει να έχουν ζώνη ώρας (UTC).")
    t = t.tz_convert("UTC")
    doy = t.dayofyear.to_numpy()
    hour = (t.hour + t.minute / 60 + t.second / 3600).to_numpy()
    gamma = 2 * np.pi / 365 * (doy - 1 + (hour - 12) / 24)
    eqtime = 229.18 * (0.000075 + 0.001868 * np.cos(gamma) - 0.032077 * np.sin(gamma)
                       - 0.014615 * np.cos(2 * gamma) - 0.040849 * np.sin(2 * gamma))
    decl = (0.006918 - 0.399912 * np.cos(gamma) + 0.070257 * np.sin(gamma)
            - 0.006758 * np.cos(2 * gamma) + 0.000907 * np.sin(2 * gamma)
            - 0.002697 * np.cos(3 * gamma) + 0.00148 * np.sin(3 * gamma))
    time_offset = eqtime + 4 * lon
    tst = hour * 60 + time_offset
    ha = np.radians(tst / 4 - 180)
    latr = np.radians(lat)
    cosz = np.sin(latr) * np.sin(decl) + np.cos(latr) * np.cos(decl) * np.cos(ha)
    return np.clip(cosz, -1, 1)


def sun_elevation_deg(times_utc: pd.DatetimeIndex, lat: float, lon: float) -> np.ndarray:
    return np.degrees(np.arcsin(solar_cos_zenith(times_utc, lat, lon)))


def clear_sky_ghi(times_utc: pd.DatetimeIndex, lat: float, lon: float) -> np.ndarray:
    """Ακτινοβολία καθαρού ουρανού GHI (W/m²), μοντέλο Haurwitz."""
    cosz = solar_cos_zenith(times_utc, lat, lon)
    ghi = np.zeros_like(cosz)
    up = cosz > 0.01
    ghi[up] = 1098.0 * cosz[up] * np.exp(-0.059 / cosz[up])
    return ghi
