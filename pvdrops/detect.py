"""Εντοπισμός πτώσεων (drops) στη φωτοβολταϊκή παραγωγή.

Ορισμοί (ίδιοι με τον πίνακα της πτυχιακής):
    %Μεταβολή = (P_αρχή − P_ελάχιστο) / P_αρχή × 100

Δύο μέθοδοι:
  • "raw": ακριβώς ο παραπάνω τύπος στα MW. Πιάνει όμως και τη φυσική πτώση του απογεύματος.
  • "normalized" (προεπιλογή): πρώτα διαιρούμε την παραγωγή με την καμπύλη καθαρού ουρανού
    r(t) = P(t) / GHI_clear(t). Έτσι η δύση του ηλίου δεν φαίνεται ως πτώση, ενώ ένα σύννεφο
    φαίνεται. Το όριο % εφαρμόζεται στο r(t).

Για κάθε μέρα βρίσκουμε το ζεύγος (αρχή, ελάχιστο) με τη μεγαλύτερη πτώση μέσα σε ένα
μέγιστο παράθυρο (π.χ. 2 ώρες), το κρατάμε αν ξεπερνά το όριο, αφαιρούμε το διάστημα και
συνεχίζουμε (ώστε να βρεθούν και 2–3 πτώσεις την ίδια μέρα, όπως στις 17/08 και 20/05).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from .solar import clear_sky_ghi, sun_elevation_deg


@dataclass
class Drop:
    day: str
    start_local: pd.Timestamp
    min_local: pd.Timestamp
    recovery_local: pd.Timestamp | None
    mw_start: float
    mw_min: float
    drop_mw: float
    drop_pct_raw: float
    drop_pct_norm: float
    minutes_to_min: float
    duration_min: float | None       # από την αρχή μέχρι επαναφορά στο 50% της πτώσης
    ramp_mw_per_min: float

    @property
    def start_utc(self) -> pd.Timestamp:
        return self.start_local.tz_convert("UTC")

    @property
    def min_utc(self) -> pd.Timestamp:
        return self.min_local.tz_convert("UTC")

    def as_row(self) -> dict:
        d = asdict(self)
        d["start_utc"] = self.start_utc
        d["min_utc"] = self.min_utc
        return d


def find_drops(pv: pd.Series, lat: float, lon: float, threshold_pct: float = 30.0,
               method: str = "normalized", max_window_h: float = 2.0,
               min_sun_elev: float = 15.0, min_mw: float = 20.0,
               max_per_day: int = 3) -> list[Drop]:
    """Βρίσκει πτώσεις ≥ threshold_pct.

    pv: σειρά MW με δείκτη χρόνου με ζώνη ώρας (τοπική).
    min_sun_elev: αγνοούνται σημεία με ήλιο χαμηλότερα (πρωί/βράδυ).
    min_mw: αγνοούνται πτώσεις που ξεκινούν κάτω από αυτή την ισχύ.
    """
    pv = pv.dropna().sort_index()
    if pv.empty:
        return []
    utc = pv.index.tz_convert("UTC")
    elev = sun_elevation_deg(utc, lat, lon)
    cs = clear_sky_ghi(utc, lat, lon)
    steps = pv.index.to_series().diff().dropna()
    step_min = steps.median().total_seconds() / 60 if len(steps) else 15.0
    win = max(1, int(round(max_window_h * 60 / step_min)))

    drops: list[Drop] = []
    tz = pv.index.tz
    for day, dfi in pd.Series(range(len(pv)), index=pv.index).groupby(pv.index.date):
        idx = dfi.to_numpy()
        idx = idx[elev[idx] >= min_sun_elev]
        if len(idx) < 3:
            continue
        p = pv.to_numpy()[idx].astype(float)
        c = cs[idx]
        r = p / np.maximum(c, 1.0) if method == "normalized" else p.copy()
        used = np.zeros(len(idx), dtype=bool)
        for _ in range(max_per_day):
            best = None
            for i in range(len(idx) - 1):
                if used[i] or p[i] < min_mw or r[i] <= 0:
                    continue
                hi = min(len(idx), i + win + 1)
                seg = r[i + 1:hi]
                if seg.size == 0:
                    continue
                stop = np.argmax(used[i + 1:hi]) if used[i + 1:hi].any() else seg.size
                seg = seg[:stop]
                if seg.size == 0:
                    continue
                j = i + 1 + int(np.argmin(seg))
                drop = (r[i] - r[j]) / r[i] * 100
                if best is None or drop > best[0]:
                    best = (drop, i, j)
            if best is None or best[0] < threshold_pct:
                break
            drop_best, i, j = best
            # Αρχή της πτώσης = η τελευταία στιγμή πριν το ελάχιστο που δίνει (σχεδόν) την ίδια πτώση.
            for m in range(j - 1, i, -1):
                if not used[m] and r[m] > 0 and (r[m] - r[j]) / r[m] * 100 >= drop_best - 1.0:
                    i = m
                    break
            # Ανάκαμψη: πρώτο σημείο μετά το ελάχιστο που καλύπτει το 50% της πτώσης.
            target = r[j] + 0.5 * (r[i] - r[j])
            k = next((m for m in range(j + 1, len(idx)) if r[m] >= target), None)
            used[i:(k if k is not None else j) + 1] = True

            t_i, t_j = pv.index[idx[i]], pv.index[idx[j]]
            t_k = pv.index[idx[k]] if k is not None else None
            raw = (p[i] - p[j]) / p[i] * 100 if p[i] > 0 else np.nan
            rn = p / np.maximum(c, 1.0)
            norm = (rn[i] - rn[j]) / rn[i] * 100 if rn[i] > 0 else np.nan
            mins = (t_j - t_i).total_seconds() / 60
            drops.append(Drop(
                day=str(day), start_local=t_i.tz_convert(tz), min_local=t_j.tz_convert(tz),
                recovery_local=t_k.tz_convert(tz) if t_k is not None else None,
                mw_start=round(float(p[i]), 1), mw_min=round(float(p[j]), 1),
                drop_mw=round(float(p[i] - p[j]), 1),
                drop_pct_raw=round(float(raw), 2), drop_pct_norm=round(float(norm), 2),
                minutes_to_min=mins,
                duration_min=(t_k - t_i).total_seconds() / 60 if t_k is not None else None,
                ramp_mw_per_min=round(float((p[i] - p[j]) / mins), 2) if mins > 0 else np.nan,
            ))
    drops.sort(key=lambda d: d.start_local)
    return drops


def drops_table(drops: list[Drop]) -> pd.DataFrame:
    if not drops:
        return pd.DataFrame()
    rows = []
    for d in drops:
        rows.append({
            "Ημερομηνία": d.start_local.strftime("%d-%m-%Y"),
            "Από (τοπική ώρα)": d.start_local.strftime("%H:%M"),
            "Έως ελάχιστο": d.min_local.strftime("%H:%M"),
            "Από (UTC)": d.start_utc.strftime("%H:%M"),
            "Έως (UTC)": d.min_utc.strftime("%H:%M"),
            "MW αρχή": d.mw_start,
            "MW ελάχιστο": d.mw_min,
            "Πτώση MW": d.drop_mw,
            "% Μεταβολή": d.drop_pct_raw,
            "% (διορθ. για τον ήλιο)": d.drop_pct_norm,
            "Λεπτά έως ελάχιστο": d.minutes_to_min,
            "Διάρκεια έως 50% ανάκαμψη (λεπτά)": d.duration_min,
            "Ρυθμός (MW/λεπτό)": d.ramp_mw_per_min,
        })
    return pd.DataFrame(rows)
